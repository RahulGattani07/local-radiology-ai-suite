"""Zero-PHI signed-report discrepancy logger for closed-loop radiology QA.

Compares an AI-generated provisional `.docx` against the finalized attending `.docx`,
extracting ONLY the clinical body sections (`TECHNIQUE:`, `FINDINGS:`, `IMPRESSION:`)
while discarding all header tables (`T0` patient demographics) and signature blocks (`T1`).

Logs structured zero-PHI diffs to `<REPORTING_ROOT>\state\discrepancy_log.jsonl` and
supports `--summary` to aggregate recurring misses/overcalls by modality and region.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from docx import Document

DEFAULT_LOG_PATH = Path(r"<REPORTING_ROOT>\state\discrepancy_log.jsonl")
VALID_CATEGORIES = (
    "miss_fn",
    "overcall_fp",
    "laterality_level",
    "diagnosis_upgrade",
    "phrasing",
    "no_change",
)

# Defensive PHI scrub patterns applied on top of table exclusion
_PHI_LINE_RE = re.compile(
    r"^\s*(?:PATIENT\s*NAME|NAME|UHID|MRN|AGE\s*/?\s*SEX|REF(?:ERRED)?\.?\s*BY|DATE|STUDY\s*DATE|DR\.\s+HARI)\b",
    re.IGNORECASE,
)


def extract_clinical_sections(docx_path: Path) -> list[str]:
    """Extract zero-PHI clinical body paragraphs (`TECHNIQUE`/`FINDINGS`/`IMPRESSION`) from a .docx."""
    doc = Document(str(docx_path))
    lines: list[str] = []
    in_clinical = False
    for para in doc.paragraphs:
        txt = re.sub(r"\s+", " ", para.text or "").strip()
        if not txt:
            continue
        if _PHI_LINE_RE.match(txt):
            continue
        upper = txt.upper()
        if upper.startswith(("TECHNIQUE:", "FINDINGS:", "IMPRESSION:")):
            in_clinical = True
        if upper.startswith(("CAUTION:", "NOTE:", "DR. ")):
            in_clinical = False
            continue
        if in_clinical:
            lines.append(txt)
    return lines


def compute_clinical_diff(draft_lines: list[str], final_lines: list[str]) -> dict[str, Any]:
    """Compute zero-PHI unified diff plus added/removed clinical lines."""
    diff_lines = list(
        difflib.unified_diff(
            draft_lines,
            final_lines,
            fromfile="ai_draft",
            tofile="attending_final",
            lineterm="",
            n=1,
        )
    )
    removed = [ln[1:].strip() for ln in diff_lines if ln.startswith("-") and not ln.startswith("---")]
    added = [ln[1:].strip() for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++")]
    return {
        "changed": bool(removed or added),
        "removed_from_draft": removed,
        "added_in_final": added,
        "unified_diff": diff_lines,
    }


def append_log_entry(
    log_path: Path,
    modality: str,
    region: str,
    category: str,
    diff_result: dict[str, Any],
    notes: str = "",
) -> dict[str, Any]:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "modality": modality.strip().upper() or "UNKNOWN",
        "region": region.strip().lower() or "unspecified",
        "category": category if category in VALID_CATEGORIES else "phrasing",
        "changed": diff_result["changed"],
        "removed_from_draft": diff_result["removed_from_draft"],
        "added_in_final": diff_result["added_in_final"],
        "notes": notes.strip(),
    }
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def summarize_log(log_path: Path) -> dict[str, Any]:
    if not log_path.is_file():
        return {"total_entries": 0, "by_category": {}, "by_modality_region": {}}
    by_cat: Counter[str] = Counter()
    by_mod_reg: dict[str, Counter[str]] = defaultdict(Counter)
    total = 0
    for raw in log_path.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            rec = json.loads(raw)
        except json.JSONDecodeError:
            continue
        total += 1
        cat = str(rec.get("category") or "phrasing")
        key = f"{rec.get('modality', 'UNKNOWN')}/{rec.get('region', 'unspecified')}"
        by_cat[cat] += 1
        by_mod_reg[key][cat] += 1
    return {
        "total_entries": total,
        "by_category": dict(by_cat),
        "by_modality_region": {k: dict(v) for k, v in sorted(by_mod_reg.items())},
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Zero-PHI AI draft vs attending final .docx discrepancy logger.")
    p.add_argument("--draft", help="Path to AI provisional .docx")
    p.add_argument("--final", help="Path to finalized attending .docx")
    p.add_argument("--modality", default="", help="Modality tag (e.g., MRI, CT, USG, XRAY)")
    p.add_argument("--region", default="", help="Region tag (e.g., brain, lumbar_spine, shoulder)")
    p.add_argument("--category", choices=VALID_CATEGORIES, default="phrasing", help="Discrepancy category")
    p.add_argument("--notes", default="", help="Short zero-PHI teaching note (e.g., 'missed subtle pars defect')")
    p.add_argument("--log", default=str(DEFAULT_LOG_PATH), help="JSONL log path")
    p.add_argument("--no-write", action="store_true", help="Print diff JSON without appending to JSONL log")
    p.add_argument("--summary", action="store_true", help="Print aggregated summary of existing discrepancy log")
    return p


def main() -> int:
    args = build_parser().parse_args()
    log_path = Path(args.log)
    if args.summary:
        print(json.dumps(summarize_log(log_path), indent=2))
        return 0
    if not args.draft or not args.final:
        print("Error: --draft and --final are required unless --summary is set.", file=sys.stderr)
        return 2
    draft_lines = extract_clinical_sections(Path(args.draft))
    final_lines = extract_clinical_sections(Path(args.final))
    diff_res = compute_clinical_diff(draft_lines, final_lines)
    cat = "no_change" if not diff_res["changed"] else args.category
    if not args.no_write:
        entry = append_log_entry(
            log_path=log_path,
            modality=args.modality,
            region=args.region,
            category=cat,
            diff_result=diff_res,
            notes=args.notes,
        )
        print(json.dumps({"logged": True, "log_path": str(log_path), "entry": entry}, indent=2))
    else:
        print(json.dumps({"logged": False, "diff": diff_res}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
