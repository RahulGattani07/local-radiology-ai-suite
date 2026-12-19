"""Self-learning loop for the agy radiology reporting workflow (zero-PHI).

Runs automatically:
  * after every export   -> `record` (called from export_report.build_combined_docx)
  * at every task start  -> `sweep`  (reporting-master.md section 0)

What it learns from
  1. The radiologist's corrections: the exported draft's clinical body is snapshotted at
     export time. When the same .docx in drafts\\ is later edited and saved, or a signed
     version is dropped into <REPORTING_ROOT>\\finals\\ with the same file name, `sweep`
     diffs the two and logs every added / removed line:
       - line added by the radiologist that describes something abnormal -> MISS
       - abnormal line the radiologist removed                           -> OVERCALL
       - left/right or level swapped                                      -> LATERALITY/LEVEL
       - anything else                                                    -> PHRASING
  2. The workflow's own flags at export time: checker (local-verifier) flags, lint errors and
     [Console verify] notes found in the radiologist worksheet.

Outputs (no patient identifiers are ever written):
  state\\report_snapshots\\<hash>.md      clinical body at export time
  state\\learning_index.json              which exports have been processed
  state\\discrepancy_log.jsonl            same format as diff_final_report.py
  knowledge\\lessons.jsonl                one lesson per line
  knowledge\\LESSONS.md                   human/agy-readable summary, read at every task start
  knowledge\\CHANGELOG.md                 skill/template edits made when promoting lessons

Usage
  python learn_from_reports.py record --docx <exported.docx> [--body body.md ...] [--worksheet ws.md] [--modality CT --region chest]
  python learn_from_reports.py sweep
  python learn_from_reports.py rebuild
  python learn_from_reports.py promote-candidates
  python learn_from_reports.py add --modality CT --region neck --kind miss --text "C4-5 canal narrowing missed; spine line kept as normal"
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = REPO_ROOT / "state"
SNAP_DIR = STATE_DIR / "report_snapshots"
INDEX_PATH = STATE_DIR / "learning_index.json"
DISCREPANCY_LOG = STATE_DIR / "discrepancy_log.jsonl"
KNOWLEDGE_DIR = REPO_ROOT / "knowledge"
LESSONS_JSONL = KNOWLEDGE_DIR / "lessons.jsonl"
LESSONS_MD = KNOWLEDGE_DIR / "LESSONS.md"
DRAFTS_DIR = REPO_ROOT / "drafts"
FINALS_DIR = REPO_ROOT / "finals"
PROMOTE_AFTER = 3

SECTION_HEADS = ("TECHNIQUE:", "FINDINGS:", "IMPRESSION:", "CONCLUSION:", "LIMITATIONS:")
_PHI_LINE_RE = re.compile(
    r"^\s*(?:PATIENT\s*NAME|NAME|UHID|MRN|AGE\s*/?\s*SEX|REF(?:ERRED)?\.?\s*BY|DATE|STUDY\s*DATE|DR\.\s)",
    re.IGNORECASE,
)
_ABNORMAL_HINT_RE = re.compile(
    r"\b(seen|noted|present|measur\w*|mass|nodul\w*|lesion|thicken\w*|narrow\w*|stenos\w*|emphysem\w*|bulla\w*|"
    r"effusion|collapse|consolidat\w*|fractur\w*|calcif\w*|enlarg\w*|lymph\w*|herniat\w*|bulg\w*|protru\w*|"
    r"osteophyt\w*|spondyl\w*|cyst\w*|haemorrh\w*|hemorrh\w*|infarct\w*|oedema|edema|suspicious|suggest\w*|"
    r"likely|consistent with|degenerat\w*|atroph\w*|dilat\w*|thromb\w*|abscess|collection)\b",
    re.IGNORECASE,
)
_NEGATIVE_RE = re.compile(
    r"^\s*(no|normal|both .* (?:are|is) (?:normal|clear))\b|\b(?:is|are|appears?|appear) (?:normal|clear|unremarkable)\b"
    r"|\bunremarkable\b|\bno evidence\b|\.\s*no\b|\bwithin normal limits\b",
    re.IGNORECASE,
)
_SIDE_RE = re.compile(r"\b(right|left)\b", re.IGNORECASE)
_LEVEL_RE = re.compile(r"\b([cdtl]\d{1,2})\s*[-\u2013/]\s*([cdtls]?\d{1,2})\b", re.IGNORECASE)

# Light anatomy tags so lessons group by compartment (kept in sync with lint lexicon by intent, not import).
ANATOMY_TAGS = {
    "lungs": r"\b(lung|lobe|emphysem|bulla|pulmonary nodul|lung nodul|consolidat|ground[- ]glass|septal|interstiti|fibros|bronchiect|apical|apex)",
    "airways": r"\b(trachea|bronch|airway|laryn|pharyn|glott)",
    "pleura": r"\b(pleura|pneumothora|effusion)",
    "nodes": r"\b(lymph|node|nodal|\d[lr]\b|paratrache|subcarinal|hilar)",
    "heart-vessels": r"\b(heart|cardi|pericard|coronar|aort|carotid|jugular|embol|aneurysm)",
    "spine": r"\b(spine|spinal|vertebr|disc|canal|foramin|spondyl|osteophyt|listhesis|[cdtl]\d{1,2}\s*[-\u2013/])",
    "bones": r"\b(rib|stern|clavic|scapul|fractur|lytic|sclerotic|marrow|skull|calvari|mandib)",
    "thyroid-glands": r"\b(thyroid|parotid|submandibular|salivary)",
    "abdomen": r"\b(liver|hepat|gall|biliar|pancrea|splen|adrenal|kidney|renal|ureter|bladder|bowel|colon|appendi|ascites)",
    "brain": r"\b(brain|cerebr|cerebell|ventric|infarct|haemorrh|hemorrh|white matter|sulc|cistern)",
    "head-neck": r"\b(sinus|mastoid|orbit|nasopharyn|oropharyn|tonsil|neck space|retropharyn|parapharyn)",
    "pelvis-msk": r"\b(uter|ovar|prostat|hip|knee|shoulder|tendon|ligament|menisc|labr|cartilage)",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _key_for(docx_path: Path) -> str:
    # file names carry patient names, so snapshots are keyed by a hash only
    return hashlib.sha1(docx_path.name.lower().encode("utf-8")).hexdigest()[:16]


def _anatomy(text: str) -> list[str]:
    low = text.lower()
    return sorted(t for t, pat in ANATOMY_TAGS.items() if re.search(pat, low))


def _clean_line(line: str) -> str:
    t = re.sub(r"\s+", " ", line.replace("**", "")).strip()
    # bullets / numbering differ between the markdown body and the DOCX rendering
    t = re.sub(r"^(?:[-*\u2022\u25cf\u25aa\u2013]+|\d+[.)])\s*", "", t)
    return t


def _body_lines_from_text(text: str) -> list[str]:
    lines: list[str] = []
    in_clinical = False
    for raw in text.replace("\r\n", "\n").split("\n"):
        t = raw.strip()
        if not t or t.startswith("#"):
            continue
        if _PHI_LINE_RE.match(t):
            continue
        up = t.upper().strip("*")
        if up.startswith(SECTION_HEADS):
            in_clinical = True
            continue
        if up.startswith(("CAUTION", "NOTE:", "DR. ")):
            in_clinical = False
            continue
        if in_clinical:
            lines.append(_clean_line(t))
    return [ln for ln in lines if ln]


def _body_lines_from_docx(docx_path: Path) -> list[str]:
    from docx import Document  # python-docx is in the .venv

    doc = Document(str(docx_path))
    text = "\n".join(p.text or "" for p in doc.paragraphs)
    return _body_lines_from_text(text)


def _infer_modality_region(title_or_text: str) -> tuple[str, str]:
    up = title_or_text.upper()
    modality = "CT" if re.search(r"\bCT\b|HRCT|CTA", up) else "MRI" if re.search(r"\bMRI?\b|MRA|MRV", up) else "USG" if re.search(r"USG|ULTRASO", up) else "XR" if re.search(r"X-?RAY|\bXR\b|RADIOGRAPH", up) else "UNKNOWN"
    region = "unspecified"
    for name, pat in (
        ("chest", r"CHEST|THORA|LUNG|HRCT"), ("neck", r"NECK|THYROID|LARYN"), ("brain", r"BRAIN|HEAD|CRANI"),
        ("pns", r"PNS|SINUS"), ("abdomen-pelvis", r"ABDOM|PELVIS|KUB"), ("spine", r"SPINE|CERVICAL|LUMBAR|DORSAL|WSS"),
        ("msk", r"SHOULDER|KNEE|HIP|ANKLE|WRIST|ELBOW|THIGH"),
    ):
        if re.search(pat, up):
            region = name
            break
    return modality, region


def _append_jsonl(path: Path, rec: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def add_lesson(modality: str, region: str, kind: str, text: str, evidence: str = "", source: str = "manual") -> dict[str, Any]:
    rec = {
        "ts": _now(),
        "modality": (modality or "UNKNOWN").upper(),
        "region": (region or "unspecified").lower(),
        "kind": kind,
        "anatomy": _anatomy(text + " " + evidence),
        "text": text.strip()[:400],
        "evidence": evidence.strip()[:400],
        "source": source,
    }
    _append_jsonl(LESSONS_JSONL, rec)
    return rec


# ---------------------------------------------------------------------------
# record (after export)
# ---------------------------------------------------------------------------

def record_export(docx_path: str | Path, body_texts: list[str] | None = None, worksheet_path: str = "",
                  modality: str = "", region: str = "", title: str = "") -> dict[str, Any]:
    docx_p = Path(docx_path).resolve()
    key = _key_for(docx_p)
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    # Snapshot from the saved DOCX itself so the later diff compares like with like
    # (same extractor, same template tail). Body text is the fallback.
    lines: list[str] = []
    if docx_p.is_file():
        try:
            lines = _body_lines_from_docx(docx_p)
        except Exception:
            lines = []
    if not lines and body_texts:
        for bt in body_texts:
            lines += _body_lines_from_text(bt)
    (SNAP_DIR / f"{key}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if not modality or not region:
        m, r = _infer_modality_region(title or docx_p.stem)
        modality, region = modality or m, region or r
    idx = _read_json(INDEX_PATH, {})
    idx[key] = {
        "draft_name_hash": key,
        # folder only: the file name holds the patient name, so it is never stored
        "draft_dir": str(docx_p.parent),
        "exported_utc": _now(),
        "exported_mtime": docx_p.stat().st_mtime if docx_p.exists() else 0,
        "modality": modality.upper(),
        "region": region.lower(),
        "processed_mtime": docx_p.stat().st_mtime if docx_p.exists() else 0,
        "processed_final": "",
    }
    _write_json(INDEX_PATH, idx)

    self_flags = 0
    if worksheet_path and Path(worksheet_path).is_file():
        ws = Path(worksheet_path).read_text(encoding="utf-8", errors="ignore")
        for ln in ws.splitlines():
            s = ln.strip("-* \t")
            if not s:
                continue
            if re.search(r"\[Console verify\]|checker flag|verifier flag|lint error|\bFLAG\b", s, re.IGNORECASE):
                add_lesson(modality, region, "self_flag", _clean_line(s), source="worksheet")
                self_flags += 1
    rebuild_lessons_md()
    return {"snapshot": str(SNAP_DIR / f"{key}.md"), "lines": len(lines), "self_flags_logged": self_flags}


# ---------------------------------------------------------------------------
# sweep (task start): radiologist edits -> lessons
# ---------------------------------------------------------------------------

def _classify(removed: list[str], added: list[str]) -> list[tuple[str, str, str]]:
    """Return (kind, text, evidence) tuples."""
    out: list[tuple[str, str, str]] = []
    matched_added: set[int] = set()
    for r in removed:
        # best partner among added lines
        best_j, best_ratio = -1, 0.0
        for j, a in enumerate(added):
            if j in matched_added:
                continue
            ratio = difflib.SequenceMatcher(None, r.lower(), a.lower()).ratio()
            if ratio > best_ratio:
                best_j, best_ratio = j, ratio
        if best_j >= 0 and best_ratio >= 0.55:
            a = added[best_j]
            matched_added.add(best_j)
            rs, as_ = set(x.lower() for x in _SIDE_RE.findall(r)), set(x.lower() for x in _SIDE_RE.findall(a))
            rl, al = set(m[0].upper() + m[1].upper() for m in _LEVEL_RE.findall(r)), set(m[0].upper() + m[1].upper() for m in _LEVEL_RE.findall(a))
            if (rs and as_ and rs != as_) or (rl and al and rl != al):
                out.append(("laterality_level", f"Radiologist changed side/level: '{r}' -> '{a}'", ""))
            elif _NEGATIVE_RE.search(r) and not _NEGATIVE_RE.search(a) and _ABNORMAL_HINT_RE.search(a):
                out.append(("miss", f"Draft said normal, radiologist reported: '{a}'", f"draft line was: '{r}'"))
            elif _NEGATIVE_RE.search(a) and not _NEGATIVE_RE.search(r):
                out.append(("overcall", f"Radiologist downgraded to normal: '{a}'", f"draft line was: '{r}'"))
            else:
                out.append(("phrasing", f"Radiologist rewrote: '{r}' -> '{a}'", ""))
        else:
            if _NEGATIVE_RE.search(r):
                out.append(("false_normal", f"Radiologist deleted a normal line: '{r}'", ""))
            elif _ABNORMAL_HINT_RE.search(r):
                out.append(("overcall", f"Radiologist deleted finding: '{r}'", ""))
            else:
                out.append(("phrasing", f"Radiologist deleted line: '{r}'", ""))
    for j, a in enumerate(added):
        if j in matched_added:
            continue
        if _ABNORMAL_HINT_RE.search(a) and not _NEGATIVE_RE.search(a):
            # which deleted normal line covered this anatomy? (the false-normal that hid the miss)
            anat = set(_anatomy(a))
            hid = [r for r in removed if _NEGATIVE_RE.search(r) and anat & set(_anatomy(r))]
            ev = f"draft normal line removed: '{hid[0]}'" if hid else ""
            out.append(("miss", f"Radiologist added finding: '{a}'", ev))
        else:
            out.append(("phrasing", f"Radiologist added line: '{a}'", ""))
    return out


def sweep() -> dict[str, Any]:
    idx = _read_json(INDEX_PATH, {})
    # match files back to snapshots by name hash (names are never stored)
    finals: dict[str, Path] = {}
    if FINALS_DIR.exists():
        for p in FINALS_DIR.glob("*.docx"):
            if not p.name.startswith("~$"):
                finals[_key_for(p)] = p
    drafts_by_key: dict[str, Path] = {}
    for d in {meta.get("draft_dir") or str(DRAFTS_DIR) for meta in idx.values()}:
        dp = Path(d)
        if dp.is_dir():
            for p in dp.glob("*.docx"):
                if not p.name.startswith("~$"):
                    drafts_by_key.setdefault(_key_for(p), p)
    processed, lessons_added = 0, 0
    for key, meta in idx.items():
        snap = SNAP_DIR / f"{key}.md"
        if not snap.is_file():
            continue
        draft = drafts_by_key.get(key)
        candidate: Path | None = None
        final_match = finals.get(key)
        final_sig = hashlib.sha1(final_match.read_bytes()).hexdigest()[:16] if final_match else ""
        if final_match and final_sig != meta.get("processed_final"):
            candidate = final_match
        elif draft is not None and draft.stat().st_mtime > float(meta.get("processed_mtime") or 0) + 1:
            candidate = draft
        if candidate is None:
            continue
        try:
            final_lines = _body_lines_from_docx(candidate)
        except Exception:
            continue
        body_sig = hashlib.sha1("\n".join(final_lines).encode("utf-8")).hexdigest()[:16]
        if body_sig in (meta.get("processed_bodies") or []):
            # same corrected text already learnt from (e.g. final copied back over the draft)
            if candidate == draft:
                meta["processed_mtime"] = candidate.stat().st_mtime
            else:
                meta["processed_final"] = final_sig
            continue
        meta.setdefault("processed_bodies", []).append(body_sig)
        draft_lines = [ln for ln in snap.read_text(encoding="utf-8").splitlines() if ln.strip()]
        diff = list(difflib.unified_diff(draft_lines, final_lines, lineterm="", n=0))
        removed = [ln[1:].strip() for ln in diff if ln.startswith("-") and not ln.startswith("---")]
        added = [ln[1:].strip() for ln in diff if ln.startswith("+") and not ln.startswith("+++")]
        modality, region = meta.get("modality", "UNKNOWN"), meta.get("region", "unspecified")
        if removed or added:
            classified = _classify(removed, added)
            for kind, text, ev in classified:
                if kind == "phrasing" and len(text) < 40:
                    continue
                add_lesson(modality, region, kind, text, ev, source="radiologist_edit")
                lessons_added += 1
            cat = "miss_fn" if any(k == "miss" for k, _, _ in classified) else "phrasing"
            _append_jsonl(DISCREPANCY_LOG, {
                "timestamp_utc": _now(), "modality": modality, "region": region, "category": cat,
                "changed": True, "removed_from_draft": removed, "added_in_final": added,
                "notes": "auto sweep (learn_from_reports.py)",
            })
        if candidate == draft:
            meta["processed_mtime"] = candidate.stat().st_mtime
        else:
            meta["processed_final"] = final_sig
        processed += 1
    _write_json(INDEX_PATH, idx)
    rebuild_lessons_md()
    return {"exports_checked": len(idx), "edited_reports_processed": processed, "lessons_added": lessons_added}


# ---------------------------------------------------------------------------
# LESSONS.md
# ---------------------------------------------------------------------------

def _load_lessons() -> list[dict[str, Any]]:
    if not LESSONS_JSONL.is_file():
        return []
    out = []
    for raw in LESSONS_JSONL.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return out


def promote_candidates(lessons: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    lessons = lessons if lessons is not None else _load_lessons()
    groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for l in lessons:
        if l.get("kind") in ("phrasing",) or l.get("promoted"):
            continue
        for a in (l.get("anatomy") or ["general"]):
            groups[(l.get("modality", "?"), l.get("region", "?"), l.get("kind", "?"), a)].append(l)
    cands = []
    for (mod, reg, kind, anat), items in groups.items():
        if len(items) >= PROMOTE_AFTER:
            cands.append({"modality": mod, "region": reg, "kind": kind, "anatomy": anat, "count": len(items),
                          "examples": [i["text"] for i in items[-3:]]})
    return sorted(cands, key=lambda c: -c["count"])


def rebuild_lessons_md() -> Path:
    lessons = _load_lessons()
    KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    by_scope: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for l in lessons:
        by_scope[(l.get("modality", "UNKNOWN"), l.get("region", "unspecified"))].append(l)
    lines = [
        "# Lessons learnt (auto-generated by scripts/learn_from_reports.py - do not hand-edit; add with `learn_from_reports.py add`)",
        "",
        f"Updated {_now()} | {len(lessons)} lessons. Read at the start of every report. A lesson for your modality/region is a hard rule.",
        "",
        "## Standing rules (from the 2026-12 review of agy vs Astra on chest + neck CT)",
        "- CT chest: actively look for emphysema/bullae on the MinIP emphysema-window slabs; check the attention_hints ranges first.",
        "- CT chest/neck: check mediastinal and hilar nodes station by station, including calcified nodes (e.g. 4R), and say so.",
        "- CT chest: report interlobular septal thickening/reticulation if present; the 'no septal thickening' line needs ledger proof.",
        "- CT neck: read the AUTO SAGITTAL bone sheets level by level C2-C7 for disc-osteophyte complexes and canal narrowing.",
        "- CT neck: read the lung-apex slabs for emphysema/bulla and apical nodules.",
        "- Any normal template line that shares anatomy with a finding must be rewritten ('Apart from the above, ...') or removed.",
        "",
    ]
    cands = promote_candidates(lessons)
    if cands:
        lines += ["## Repeating mistakes - promote into skills now (see report-learning-loop)", ""]
        for c in cands:
            lines.append(f"- [{c['modality']}/{c['region']}] {c['kind'].upper()} in {c['anatomy']} x{c['count']}: e.g. {c['examples'][-1][:200]}")
        lines.append("")
    for (mod, reg), items in sorted(by_scope.items()):
        lines.append(f"## {mod} / {reg} ({len(items)})")
        counts = Counter(i.get("kind") for i in items)
        lines.append("Counts: " + ", ".join(f"{k} {v}" for k, v in counts.most_common()))
        for i in items[-15:][::-1]:
            anat = ",".join(i.get("anatomy") or [])
            ev = f" ({i['evidence'][:120]})" if i.get("evidence") else ""
            lines.append(f"- {i['ts'][:10]} {i['kind'].upper()} [{anat}] {i['text'][:240]}{ev}")
        lines.append("")
    LESSONS_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return LESSONS_MD


def main() -> int:
    ap = argparse.ArgumentParser(description="Zero-PHI self-learning loop for agy radiology reports")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--docx", required=True)
    r.add_argument("--body", action="append", default=[])
    r.add_argument("--worksheet", default="")
    r.add_argument("--modality", default="")
    r.add_argument("--region", default="")
    r.add_argument("--title", default="")
    sub.add_parser("sweep")
    sub.add_parser("rebuild")
    sub.add_parser("promote-candidates")
    a = sub.add_parser("add")
    a.add_argument("--modality", required=True)
    a.add_argument("--region", required=True)
    a.add_argument("--kind", required=True, choices=["miss", "overcall", "false_normal", "laterality_level", "phrasing", "self_flag", "process"])
    a.add_argument("--text", required=True)
    a.add_argument("--evidence", default="")
    m = sub.add_parser("mark-promoted")
    m.add_argument("--modality", required=True)
    m.add_argument("--region", required=True)
    m.add_argument("--anatomy", required=True)
    m.add_argument("--kind", required=True)
    args = ap.parse_args()

    if args.cmd == "record":
        bodies = [Path(b).read_text(encoding="utf-8", errors="ignore") for b in args.body if Path(b).is_file()]
        res = record_export(args.docx, bodies or None, args.worksheet, args.modality, args.region, args.title)
    elif args.cmd == "sweep":
        res = sweep()
    elif args.cmd == "rebuild":
        res = {"lessons_md": str(rebuild_lessons_md())}
    elif args.cmd == "promote-candidates":
        res = {"candidates": promote_candidates()}
    elif args.cmd == "add":
        res = add_lesson(args.modality, args.region, args.kind, args.text, args.evidence)
        rebuild_lessons_md()
    else:  # mark-promoted
        lessons = _load_lessons()
        n = 0
        for l in lessons:
            if (l.get("modality") == args.modality.upper() and l.get("region") == args.region.lower()
                    and l.get("kind") == args.kind and args.anatomy in (l.get("anatomy") or ["general"])):
                l["promoted"] = _now()
                n += 1
        LESSONS_JSONL.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lessons), encoding="utf-8")
        rebuild_lessons_md()
        res = {"marked": n}
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
