"""Zero-PHI local tool registry for MedGemma 2 native tool calling.

Reuses ``scripts/dicom_triage.py`` for allowlist-only DICOM inspection and contact
sheet generation into ``%TEMP%``, and queries ``mcp_servers/data/library_index.db``
created by ``radiology_books_mcp.py``.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Any

import pydicom
from pydicom.errors import InvalidDicomError

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
MCP_DIR = REPO_ROOT / "mcp_servers"
TEMPLATES_DIR = REPO_ROOT / "templates"
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "machine.json"

for _p in (str(SCRIPTS_DIR), str(MCP_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import dicom_triage  # noqa: E402
import export_report  # noqa: E402
import radiology_books_mcp  # noqa: E402

SYMPTOM_GATE_RE = re.compile(
    r"\b(ptosis|diplopia|cranial\s+nerve|cn\s*(?:iii|iv|vi|vii|3|4|6|7)|"
    r"palsy|weakness|hemiparesis|paraparesis|quadriparesis|myelopathy|"
    r"radiculopathy|sciatica|numbness|ataxia|vertigo|seizure|trauma|rta|fall|"
    r"fracture|instability|cauda\s+equina|saddle|foot\s+drop|aphasia|stroke|tia)\b",
    re.IGNORECASE,
)

MANDATORY_PASS2_RE = re.compile(
    r"\b(contrast|ce[\s\-]*mri|\+c|gad|cect|shoulder|rotator\s+cuff|supraspinatus|"
    r"spine|cervical|dorsal|thoracic|lumbar|wss|whole\s+spine|mra|mrv|angio|venogram|tof|cow)\b",
    re.IGNORECASE,
)

SUPPORTED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def _ensure_temp_session_dir(session_id: str = "") -> Path:
    """Create a unique ephemeral session directory strictly inside %TEMP%."""
    temp_root = Path(tempfile.gettempdir()).resolve()
    clean_sid = re.sub(r"[^A-Za-z0-9_\-]+", "", session_id.strip()) or uuid.uuid4().hex[:10]
    out_dir = (temp_root / f"agy_rad_ephemeral_{clean_sid}").resolve()
    if REPO_ROOT.resolve() == out_dir or REPO_ROOT.resolve() in out_dir.parents:
        raise ValueError(f"Refusing to write transient files inside {REPO_ROOT}.")
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def validate_safe_image_paths(image_paths: list[str], max_images: int = 4) -> list[Path]:
    """Validate that input image paths exist, are supported images, and reside in %TEMP% or inbox/."""
    temp_root = Path(tempfile.gettempdir()).resolve()
    inbox_root = (REPO_ROOT / "inbox").resolve()
    validated: list[Path] = []
    for raw in image_paths[: max(1, int(max_images))]:
        p = Path(os.path.expandvars(raw)).resolve()
        if not p.is_file():
            raise FileNotFoundError(f"Image file not found: {p}")
        if p.suffix.lower() not in SUPPORTED_IMAGE_EXTS:
            raise ValueError(f"Unsupported image type ({p.suffix}) for {p.name}")
        in_temp = p == temp_root or temp_root in p.parents
        in_inbox = p == inbox_root or inbox_root in p.parents
        if not (in_temp or in_inbox):
            raise ValueError(
                f"Refusing image outside %TEMP% or inbox/: {p}. "
                "Generate zero-PHI sheets in %TEMP% first."
            )
        validated.append(p)
    return validated


def inspect_dicom_headers_zero_phi(study_path: str) -> str:
    """Inspect strictly allowlisted technical DICOM headers without generating PNGs or leaking PHI."""
    src = Path(os.path.expandvars(study_path)).resolve()
    if not src.exists():
        return json.dumps({"error": f"Path not found: {src}"})

    tmp_dir = _ensure_temp_session_dir(f"hdr_{uuid.uuid4().hex[:8]}")
    try:
        args = dicom_triage.build_parser().parse_args([str(src), "--out", str(tmp_dir), "--json-only"])
        summary = dicom_triage.run_triage(args)
        summary.pop("output_dir", None)
        summary.pop("summary_json", None)
        return json.dumps(summary, indent=2)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def run_pass1_triage_sheets(study_path: str, session_id: str = "", ct_windows: str = "auto") -> str:
    """Generate paginated zero-PHI Pass-1 contact sheets strictly inside %TEMP%."""
    src = Path(os.path.expandvars(study_path)).resolve()
    if not src.exists():
        return json.dumps({"error": f"Path not found: {src}"})

    out_dir = _ensure_temp_session_dir(session_id)
    args = dicom_triage.build_parser().parse_args(
        [str(src), "--out", str(out_dir), "--ct-windows", ct_windows or "auto"]
    )
    summary = dicom_triage.run_triage(args)
    return json.dumps(summary, indent=2)


def list_report_templates(modality: str = "") -> str:
    """List available Markdown clinical report templates under C:/Reporting/templates."""
    if not TEMPLATES_DIR.exists():
        return json.dumps({"error": f"Templates directory not found: {TEMPLATES_DIR}"})

    mod_clean = modality.strip().lower()
    mod_map = {"mr": "mri", "mri": "mri", "ct": "ct", "us": "usg", "usg": "usg", "cr": "xray", "dx": "xray", "xr": "xray"}
    target_sub = mod_map.get(mod_clean, mod_clean)

    results: list[str] = []
    for p in sorted(TEMPLATES_DIR.rglob("*.md")):
        rel = p.relative_to(TEMPLATES_DIR).as_posix()
        if target_sub and not rel.lower().startswith(f"{target_sub}/"):
            continue
        results.append(rel)

    return json.dumps({"templates_dir": str(TEMPLATES_DIR), "count": len(results), "templates": results}, indent=2)


def read_report_template(template_rel_path: str) -> str:
    """Read a clinical report template safely sandboxed inside C:/Reporting/templates."""
    rel = template_rel_path.strip().lstrip("/\\")
    target = (TEMPLATES_DIR / rel).resolve()
    if TEMPLATES_DIR.resolve() not in target.parents:
        return json.dumps({"error": "Template path must stay inside C:/Reporting/templates."})
    if not target.is_file():
        return json.dumps({"error": f"Template not found: {rel}"})
    return target.read_text(encoding="utf-8", errors="ignore")[:12000]


def list_library_books(category_filter: str = "") -> str:
    """List indexed books in C:/Reporting/library, optionally filtered by 'radiology books' or 'reference medical text'."""
    return radiology_books_mcp.list_library_books(category_filter=category_filter)


def search_textbook_indexes(query: str, book_filter: str = "", limit: int = 10) -> str:
    """Search local radiology textbook TOC/indexes in library_index.db."""
    return radiology_books_mcp.search_book_indexes(query=query, book_filter=book_filter, limit=min(20, max(1, int(limit))))


def search_textbook_pages(query: str, book_filter: str = "", limit: int = 8) -> str:
    """Search local radiology textbook full text in library_index.db."""
    return radiology_books_mcp.search_textbooks(query=query, book_filter=book_filter, limit=min(15, max(1, int(limit))))


def read_textbook_pages(book_filename: str, start_page: int, end_page: int) -> str:
    """Read exact pages (capped at 3 pages and 6000 chars for local model context) from an indexed textbook."""
    s_page = max(1, int(start_page))
    e_page = min(s_page + 1, max(s_page, int(end_page)))  # 2 pages max for the small local model
    return radiology_books_mcp.read_book_pages(
        book_filename=book_filename,
        start_page=s_page,
        end_page=e_page,
    )[:3500]


def evaluate_clinical_gates(
    clinical_history: str = "",
    modality: str = "",
    body_part: str = "",
    series_descriptions: list[str] | None = None,
) -> str:
    """Check Active Prove-Normal triggers, Mandatory Pass-2 protocols, and FOV boundaries."""
    hist = (clinical_history or "").strip()
    series_list = [str(s) for s in (series_descriptions or []) if s]
    combined_ctx = " ".join([modality, body_part, hist, *series_list])

    symptomatic_matches = sorted({m.group(0).lower() for m in SYMPTOM_GATE_RE.finditer(hist)})
    pass2_matches = sorted({m.group(0).lower() for m in MANDATORY_PASS2_RE.finditer(combined_ctx)})

    fov_warnings: list[str] = []
    joined_series = " | ".join(series_list).upper()
    if any(tok in joined_series for tok in ("TOF", "COW", "ANGIO", "MRA")) and not any(
        tok in joined_series for tok in ("NECK", "CAROTID", "ARCH", "2D-TOF", "CE-MRA")
    ):
        fov_warnings.append(
            "Intracranial MRA/TOF only: DO NOT report extracranial cervical vertebral arteries (V1-V3) or CCA/carotid bulb."
        )
    if modality.upper() in ("MR", "MRI") and not any(
        tok in joined_series for tok in ("+C", "GAD", "CE ", "POST", "CONTRAST")
    ):
        fov_warnings.append("No post-contrast (+C/GAD) series detected in series descriptions; verify plain vs contrast template.")

    return json.dumps(
        {
            "symptomatic_flag": bool(symptomatic_matches),
            "symptomatic_triggers": symptomatic_matches,
            "active_prove_normal_required": bool(symptomatic_matches),
            "mandatory_pass2_protocol": bool(pass2_matches),
            "mandatory_pass2_triggers": pass2_matches,
            "fov_warnings": fov_warnings,
        },
        indent=2,
    )


def get_library_stats() -> dict[str, Any]:
    """Return local library_index.db book count without triggering full reindex."""
    db_path = radiology_books_mcp.DB_PATH
    if not db_path.exists():
        return {"db_exists": False, "db_path": str(db_path), "book_count": 0}
    try:
        conn = sqlite3.connect(db_path)
        count = conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]
        conn.close()
        return {"db_exists": True, "db_path": str(db_path), "book_count": int(count)}
    except sqlite3.Error as exc:
        return {"db_exists": True, "db_path": str(db_path), "book_count": 0, "error": str(exc)}


_PATIENT_ALLOWLIST = [
    "PatientName",
    "PatientID",
    "PatientAge",
    "PatientSex",
    "ReferringPhysicianName",
    "StudyDate",
    "StudyDescription",
    "RequestedProcedureDescription",
    "ReasonForStudy",
]

_HIGH_YIELD_SHEET_RE = re.compile(
    r"(DWI|ADC|FLAIR|SWI|GRE|\+C|GAD|POST|CE[\s_\-]|TOF|MRV|ANGIO|"
    r"SAG[\s_\-]*T2|SAG[\s_\-]*STIR|AX[\s_\-]*T2|COR|OBL)",
    re.IGNORECASE,
)


def _extract_patient_json_local_only(study_dir: Path, out_patient_path: Path) -> bool:
    """Extract local-only patient header fields into %TEMP% for export_report.py; never return PHI."""
    for p in sorted(study_dir.rglob("*")):
        if not p.is_file() or p.suffix.lower() in {".zip", ".png", ".jpg", ".json", ".txt", ".md"}:
            continue
        try:
            ds = pydicom.dcmread(str(p), stop_before_pixels=True, specific_tags=_PATIENT_ALLOWLIST)
        except (InvalidDicomError, OSError, Exception):
            continue
        if not hasattr(ds, "PatientName") and not hasattr(ds, "StudyDate") and not hasattr(ds, "Modality"):
            # Probe at least Modality if allowlist had empty tags
            try:
                probe = pydicom.dcmread(str(p), stop_before_pixels=True, specific_tags=["Modality"])
                if not getattr(probe, "Modality", None):
                    continue
            except Exception:
                continue

        raw_name = str(getattr(ds, "PatientName", "") or "").replace("^", " ").strip()
        raw_name = re.sub(r"\s+", " ", raw_name)
        age = str(getattr(ds, "PatientAge", "") or "").strip()
        sex = str(getattr(ds, "PatientSex", "") or "").strip()
        age_sex = f"{age} / {sex}" if (age and sex) else (age or sex)
        ref_by = str(getattr(ds, "ReferringPhysicianName", "") or "").replace("^", " ").strip()
        ref_by = re.sub(r"\s+", " ", ref_by)
        raw_date = str(getattr(ds, "StudyDate", "") or "").strip()
        if re.fullmatch(r"\d{8}", raw_date):
            date_disp = f"{raw_date[6:8]}-{raw_date[4:6]}-{raw_date[0:4]}"
        else:
            date_disp = raw_date
        uhid = str(getattr(ds, "PatientID", "") or "").strip()
        clin = str(
            getattr(ds, "ReasonForStudy", "")
            or getattr(ds, "RequestedProcedureDescription", "")
            or ""
        ).strip()

        out_patient_path.parent.mkdir(parents=True, exist_ok=True)
        out_patient_path.write_text(
            json.dumps(
                {
                    "name": raw_name,
                    "age_sex": age_sex,
                    "ref_by": ref_by,
                    "date": date_disp,
                    "uhid": uhid,
                    "clinical_profile": clin,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return True
    return False


def _detect_scan_slots(summary: dict[str, Any]) -> list[str]:
    """Detect distinct anatomical scan slots in a study so multi-region studies are never skipped."""
    diag = summary.get("diagnostic_series") or []
    descs = " | ".join(
        f"{s.get('series_description', '')} {s.get('protocol_name', '')} {s.get('body_part_examined', '')}"
        for s in diag
    ).upper()
    study_ctx = f"{summary.get('body_part_examined', '')} {summary.get('protocol_name', '')} {descs}".upper()

    has_mrv = bool(re.search(r"\b(MRV|S_MRV|VENOGRAM|VENO)\b", study_ctx))
    has_neck_mra = bool(re.search(r"\b(NECK\s*MRA|CAROTID|2D[\s_\-]*TOF|ARCH|CE[\s_\-]*MRA)\b", study_ctx))
    has_brain_mra = bool(re.search(r"\b(MRA|ANGIO|3D[\s_\-]*TOF|TOF|COW)\b", study_ctx))
    has_pituitary = bool(re.search(r"\b(PITUITARY|SELLA)\b", study_ctx))
    has_orbits = bool(re.search(r"\b(ORBIT|ORBITS|OPTIC)\b", study_ctx))
    has_brain = bool(re.search(r"\b(BRAIN|HEAD|FLAIR|DWI|ADC|SWI|EP2D_DIFF|CEREBR)\b", study_ctx))
    has_wss = bool(re.search(r"\b(WSS|WHOLE[\s_\-]*SPINE)\b", study_ctx))
    has_cervical = bool(re.search(r"\b(CERVICAL|C[\s_\-]*SPINE)\b", study_ctx))
    has_dorsal = bool(re.search(r"\b(DORSAL|THORACIC|D[\s_\-]*SPINE|T[\s_\-]*SPINE)\b", study_ctx))
    has_lumbar = bool(re.search(r"\b(L[\s_\-]*S[\s_\-]*SPINE|LS[\s_\-]*SPINE|LUMBAR|L[\s_\-]*SPINE|LUMBOSACRAL)\b", study_ctx))
    has_shoulder = "SHOULDER" in study_ctx
    has_knee = "KNEE" in study_ctx
    has_hip = bool(re.search(r"\b(HIP|HIPS)\b", study_ctx))
    has_pelvis = bool(re.search(r"\b(PELVIS|PROSTATE|FISTULA|PERIANAL)\b", study_ctx))
    has_abdomen = bool(re.search(r"\b(ABDOMEN|MRCP|LIVER|PANCREAS|KUB)\b", study_ctx))

    slots: list[str] = []
    if has_mrv:
        slots.append("brain_mrv")
    elif has_brain_mra and has_neck_mra:
        slots.append("brain_neck_mra")
    elif has_brain_mra:
        slots.append("brain_mra")
    elif has_pituitary:
        slots.append("pituitary")
    elif has_orbits:
        slots.append("orbits")
    elif has_brain:
        slots.append("brain")

    if has_lumbar and has_wss:
        slots.append("lumbar_wss")
    elif has_cervical and has_wss:
        slots.append("cervical_wss")
    elif has_dorsal and has_wss:
        slots.append("dorsal_wss")
    elif has_lumbar:
        slots.append("lumbar")
    elif has_wss:
        slots.append("wss")
    else:
        if has_cervical:
            slots.append("cervical")
        if has_dorsal:
            slots.append("dorsal")

    for name, flag in (
        ("shoulder", has_shoulder),
        ("knee", has_knee),
        ("hip", has_hip),
        ("pelvis", has_pelvis),
        ("abdomen", has_abdomen),
    ):
        if flag:
            slots.append(name)

    return slots or ["primary"]


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> int:
    """Safely extract a zip archive into dest_dir with zip-slip protection."""
    dest_resolved = dest_dir.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            target = (dest_resolved / member.filename).resolve()
            if dest_resolved != target and dest_resolved not in target.parents:
                raise ValueError(f"Unsafe zip member path in {zip_path.name}: {member.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member, "r") as src_f, open(target, "wb") as dst_f:
                shutil.copyfileobj(src_f, dst_f)
            count += 1
    return count


def local_batch_prepare(inbox_dir: str = "C:/Reporting/inbox", session_id: str = "") -> str:
    """Deterministic zero-PHI batch unpacker, local patient.json stager, and Pass-1 triage manifest builder for manual inbox/ ONLY."""
    inbox_root = Path(os.path.expandvars(inbox_dir)).resolve()
    if not inbox_root.is_dir():
        return json.dumps({"error": f"Inbox directory not found: {inbox_root}"})

    sess_dir = _ensure_temp_session_dir(session_id or f"batch_{uuid.uuid4().hex[:8]}")
    zips = sorted(inbox_root.glob("*.zip"))
    study_dirs: dict[str, Path] = {}

    for zp in zips:
        slug = re.sub(r"_raw_dicom$", "", zp.stem, flags=re.IGNORECASE)
        target_dir = inbox_root / slug
        existing_files = [p for p in target_dir.rglob("*") if p.is_file()] if target_dir.exists() else []
        if not existing_files:
            _safe_extract_zip(zp, target_dir)
        study_dirs[slug] = target_dir

    for sub in sorted(inbox_root.iterdir()):
        if sub.is_dir() and sub.name not in study_dirs:
            if any(p.is_file() for p in sub.rglob("*")):
                study_dirs[sub.name] = sub

    studies_manifest: list[dict[str, Any]] = []
    expected_slot_count = 0

    for slug, sdir in sorted(study_dirs.items()):
        case_tmp = sess_dir / slug
        case_tmp.mkdir(parents=True, exist_ok=True)
        patient_json_path = case_tmp / "patient.json"
        has_patient = _extract_patient_json_local_only(sdir, patient_json_path)

        args = dicom_triage.build_parser().parse_args([str(sdir), "--out", str(case_tmp), "--ct-windows", "auto"])
        triage_sum = dicom_triage.run_triage(args)

        diag_series = triage_sum.get("diagnostic_series") or []
        total_sheets = sum(len(s.get("contact_sheets") or []) for s in diag_series)
        scan_slots = _detect_scan_slots(triage_sum)
        expected_slot_count += len(scan_slots)
        body_part_val = triage_sum.get("body_part_examined") or triage_sum.get("body_part") or ""
        modality_val = triage_sum.get("routed_modality") or triage_sum.get("modality") or ""
        series_descs = [str(s.get("series_description") or "") for s in diag_series]
        clin_hist = ""
        if has_patient and patient_json_path.is_file():
            try:
                clin_hist = str(json.loads(patient_json_path.read_text(encoding="utf-8-sig")).get("clinical_profile") or "")
            except Exception:
                clin_hist = ""
        gates = json.loads(
            evaluate_clinical_gates(
                clinical_history=clin_hist,
                modality=modality_val,
                body_part=body_part_val,
                series_descriptions=series_descs,
            )
        )

        studies_manifest.append(
            {
                "slug": slug,
                "study_dir": str(sdir),
                "triage_summary_json": str(case_tmp / "triage_summary.json"),
                "patient_json_path": str(patient_json_path) if has_patient else "",
                "modality": modality_val,
                "body_part": body_part_val,
                "diagnostic_series_count": len(diag_series),
                "total_contact_sheets": total_sheets,
                "scan_slots": scan_slots,
                "clinical_gates": gates,
                "series_descriptions": [
                    f"S{s.get('series_number')}: {s.get('series_description')}" for s in diag_series
                ],
            }
        )

    manifest = {
        "session_dir": str(sess_dir),
        "inbox_dir": str(inbox_root),
        "zip_count": len(zips),
        "study_count": len(studies_manifest),
        "expected_slot_count": expected_slot_count,
        "studies": studies_manifest,
    }
    manifest_path = sess_dir / "batch_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    return json.dumps(manifest, indent=2)


def select_priority_sheets(triage_summary: dict[str, Any], max_sheets: int = 0) -> list[str]:
    """Order ALL Pass-1 sheets by reading priority (high-yield first). This is a reading order,
    never a filter: max_sheets=0 (default) returns every sheet so nothing is skipped."""
    diag = triage_summary.get("diagnostic_series") or []
    scored: list[tuple[int, int, str]] = []
    for idx, ser in enumerate(diag):
        desc = f"{ser.get('series_description', '')} {ser.get('protocol_name', '')}"
        sheets = ser.get("contact_sheets") or []
        if not sheets:
            continue
        score = 10 if _HIGH_YIELD_SHEET_RE.search(desc) else 1
        if ser.get("is_scout_retained"):
            score = max(score, 5)
        for sp in sheets:
            scored.append((-score, idx, str(sp)))
    scored.sort()
    chosen: list[str] = []
    for _, _, sp in scored:
        if sp not in chosen and Path(sp).is_file():
            chosen.append(sp)
        if int(max_sheets) > 0 and len(chosen) >= int(max_sheets):
            break
    return chosen


def prefetch_textbook_context(queries: list[str], limit_per_query: int = 2) -> list[dict[str, str]]:
    """Fast deterministic BM25 textbook lookup from library_index.db (<0.2s, 0 LLM tokens)."""
    results: list[dict[str, str]] = []
    seen_q: set[str] = set()
    for raw_q in queries:
        q = (raw_q or "").strip()
        if not q or q.lower() in seen_q:
            continue
        seen_q.add(q.lower())
        txt = radiology_books_mcp.search_textbooks(query=q, book_filter="radiology books", limit=limit_per_query)
        if "No full-text matches" in txt:
            txt = radiology_books_mcp.search_textbooks(query=q, book_filter="", limit=limit_per_query)
        results.append({"query": q, "excerpt": txt[:2000]})
    return results


def _ensure_bold(text: str) -> str:
    s = (text or "").strip()
    if not s:
        return s
    if s.startswith("**") and s.endswith("**"):
        return s
    return f"**{s.strip('*').strip()}**"


def _strip_report_clutter(text: str) -> str:
    cleaned = re.sub(r"\bS\d+#\d+\b", "", text)
    cleaned = re.sub(r"https?://\S+", "", cleaned)
    cleaned = re.sub(r"\[Console verify\][^.\n]*\.?", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+([.,;:])", r"\1", cleaned)
    return re.sub(r" {2,}", " ", cleaned).strip()


# ---------------------------------------------------------------------------
# Contradiction & proof-of-normal checks (2026-12 upgrade)
# A template "normal" line may only stay if nothing abnormal was reported in the
# same anatomy, or if it explicitly carves the finding out ("apart from ...").
# ---------------------------------------------------------------------------

# subgroup -> (parent organ, regex). Two lines conflict when they share a subgroup, or when the
# normal line makes a global statement ("normal/unremarkable/clear") about the parent organ.
ANATOMY_LEXICON: dict[str, tuple[str, str]] = {
    "lung:generic": ("lungs", r"\b(lung|lungs|lung fields?|pulmonary parenchyma|parenchym\w*)\b"),
    "lung:nodule-mass": ("lungs", r"\b(nodules?|nodular|mass|masses|neoplas\w*|carcinom\w*|metasta\w*|granulom\w*)\b"),
    "lung:emphysema-cyst": ("lungs", r"\b(emphysem\w*|bulla\w*|bleb\w*|cyst\w*|pneumatocel\w*|cavit\w*)\b"),
    "lung:interstitium": ("lungs", r"\b(septal|interstiti\w*|reticul\w*|honeycomb\w*|fibros\w*|traction)\b"),
    "lung:airspace": ("lungs", r"\b(consolidat\w*|ground[- ]glass|ggo|collapse|atelecta\w*|opacit\w*)\b"),
    "airways": ("airways", r"\b(trachea\w*|bronchi\b|bronchus|bronchial|bronchiect\w*|endobronch\w*|tree[- ]in[- ]bud|airway\w*)\b"),
    "pleura": ("pleura", r"\b(pleura\w*|pneumothora\w*|effusion|empyema|hydrothora\w*)\b"),
    "nodes": ("nodes", r"\b(lymph|node|nodes|nodal|lymphadenopath\w*|paratrache\w*|subcarinal|prevascular|aortopulmonary|station\s*\d+[lr]?|\d[lr])\b"),
    "mediastinum": ("mediastinum", r"\b(mediastin\w*|thymus|thymic)\b"),
    "heart": ("heart", r"\b(heart|cardiac|cardiomegal\w*|pericardi\w*)\b"),
    "coronary-valves": ("heart", r"\b(coronar\w*|valv\w*)\b"),
    "aorta-vessels": ("vessels", r"\b(aort\w*|great vessels|pulmonary (?:arter\w*|trunk)|embol\w*|aneurysm\w*|dissection|carotid\w*|jugular|subclavian|brachiocephalic|ivc|svc|portal vein|hepatic veins?)\b"),
    "spine:alignment-bodies": ("spine", r"\b(alignment|listhesis|lordosis|kyphosis|scoliosis|vertebral body heights?|compression|collapse of)\b"),
    "spine:degenerative-canal": ("spine", r"\b(disc\w*|osteophyt\w*|spondyl\w*|canal|foramin\w*|uncovertebral|facet\w*|stenos\w*|narrowing)\b"),
    "spine:generic": ("spine", r"\b(spine|spinal|vertebra\w*|[cdtl]\d{1,2}\s*[-\u2013/]\s*[cdtls]?\d{1,2})\b"),
    "bones": ("bones", r"\b(rib|ribs|stern\w*|clavic\w*|scapul\w*|bones?|fractur\w*|lytic|sclerotic|marrow|calvari\w*|skull|mandib\w*|hyoid|pelvic bones)\b"),
    "thyroid": ("thyroid", r"\b(thyroid\w*|isthmus)\b"),
    "salivary": ("salivary", r"\b(parotid\w*|submandibular|sublingual|salivary)\b"),
    "pharynx-larynx": ("pharynx-larynx", r"\b(nasopharyn\w*|oropharyn\w*|hypopharyn\w*|pharyn\w*|laryn\w*|glott\w*|epiglott\w*|vocal|piriform|tonsil\w*|vallecul\w*|rosenmuller)\b"),
    "neck-spaces": ("neck-spaces", r"\b(parapharyngeal|retropharyngeal|prevertebral|masticator|carotid space|fat planes?|abscess|collection)\b"),
    "liver": ("liver", r"\b(liver|hepat\w*)\b"),
    "gallbladder-ducts": ("gallbladder", r"\b(gall\s*bladder|gallbladder|biliary|bile ducts?|cbd|cholecyst\w*|cholelith\w*)\b"),
    "pancreas": ("pancreas", r"\b(pancrea\w*)\b"),
    "spleen": ("spleen", r"\b(spleen|splenic|splenomegal\w*)\b"),
    "adrenals": ("adrenals", r"\b(adrenal\w*)\b"),
    "kidneys-ureters": ("kidneys", r"\b(kidney\w*|renal|ureter\w*|hydronephros\w*|calyc\w*|pelvicalyc\w*|perinephric)\b"),
    "bladder": ("bladder", r"\burinary bladder\b|\bbladder (?:wall|calcul\w*|is)\b"),
    "bowel": ("bowel", r"\b(bowel|colon\w*|intestin\w*|appendi\w*|stomach|gastric|duoden\w*|ileum|jejun\w*|rectum|rectal|sigmoid|oesophag\w*|esophag\w*)\b"),
    "peritoneum": ("peritoneum", r"\b(ascites|peritone\w*|free fluid|free air|pneumoperitone\w*|mesenter\w*)\b"),
    "pelvic-organs": ("pelvic organs", r"\b(uter\w*|ovar\w*|adnex\w*|prostat\w*|seminal|endometri\w*)\b"),
    # brain: location groups and pathology groups are separate so that, e.g., a corona radiata
    # infarct does not contradict "cerebellum and brainstem are unremarkable"
    # "umbrella" line (whole hemispheres / parenchyma) vs. specific supratentorial sites
    "brain:hemispheres": ("brain", r"\bcerebr(?:al|um)\b(?!\s+(?:arter\w*|vessels?|veins?|venous))|(?<!cerebellar )\b(hemispher\w*|supratentorial|brain parenchyma|grey[- ]white|gray[- ]white)\b"),
    "brain:white-matter": ("brain", r"\b(white matter|corona radiata|centrum semiovale|periventricular|internal capsules?|external capsules?|subcortical)\b"),
    "brain:deep-grey": ("brain", r"\b(basal ganglia|thalam\w*|caudate|lentiform|putamen|globus pallidus)\b"),
    "brain:corpus-callosum": ("brain", r"\b(corpus callosum|callosal|splenium|genu)\b"),
    "brain:cortex-lobes": ("brain", r"\b(cortex|cortical|grey matter|gray matter|(?:frontal|parietal|temporal|occipital|insular) lobes?|insula\w*|gyr\w*)\b"),
    "brain:sella": ("sella", r"\b(pituitar\w*|sella\w*|suprasellar|infundibul\w*|optic chiasm)\b"),
    "brain:infratentorial": ("brain", r"\bcerebell(?!opontine)\w*|\b(brainstem|brain stem|pons|pontine|medulla\w*|midbrain|posterior fossa)\b"),
    "brain:ischaemia": ("brain", r"\b(infarct\w*|ischaem\w*|ischem\w*|gliosis|lacun\w*|encephalomalac\w*)\b"),
    "brain:cpa-iac": ("brain", r"\b(cerebellopontine|internal auditory|iacs?|vestibulocochlear|cochlea\w*|cpa)\b"),
    "brain:vessels": ("brain vessels", r"\b(flow voids?|intracranial arter\w*|cerebral arter\w*|circle of willis|basilar|vertebral arter\w*|dural venous|venous sinus\w*)\b"),
    "brain:bleed": ("brain", r"\b(haemorrh\w*|hemorrh\w*|haematoma|hematoma|subdural|extradural|epidural|subarachnoid)\b"),
    "brain:csf-spaces": ("brain", r"\b(ventric\w*|sulc\w*|cistern\w*|hydroceph\w*|midline shift|atroph\w*)\b"),
    "brain:generic": ("brain", r"\bbrain\b(?!\s*stem)|\bintracranial\b(?!\s+(?:arter\w*|vessels?|venous|veins?|flow))"),
    "sinuses": ("sinuses", r"\b(sinus\b|sinuses|maxillary|ethmoid\w*|sphenoid\w*|frontal sinus\w*|ostiomeatal|turbinat\w*|septum)\b"),
    "mastoids-ear": ("mastoids", r"\b(mastoid\w*|middle ear|ossic\w*|tympan\w*)\b"),
    "orbits": ("orbits", r"\b(orbit\w*|globes?|optic)\b"),
    "soft-tissues": ("soft tissues", r"\b(soft tissues?|subcutaneous|chest wall|abdominal wall|breast\w*|axill\w*|hernia\w*)\b"),
}
_GLOBAL_NORMAL_RE = re.compile(r"\b(normal|unremarkable|clear|intact|no significant)\b", re.IGNORECASE)

_NORMAL_ASSERT_RE = re.compile(
    r"\b(normal|unremarkable|clear|intact|preserved|patent|no\b|not\s+(?:seen|enlarged|dilated)|without|absent|maintained|symmetric\w*|homogeneous|well[- ]aerated|well pneumatized)",
    re.IGNORECASE,
)
_CARVE_OUT_RE = re.compile(r"\b(apart from|except|other than|rest of|remaining|besides|as described|as above|otherwise)\b", re.IGNORECASE)
_SECTION_RE = re.compile(r"^\s*\**\s*(TECHNIQUE|FINDINGS|IMPRESSION|CONCLUSION|LIMITATIONS?|CLINICAL\s+(?:HISTORY|INDICATION)|COMPARISON)\s*:?\s*\**\s*$", re.IGNORECASE)


def _anatomy_groups(text: str) -> set[str]:
    low = text.lower()
    return {g for g, (_, pat) in ANATOMY_LEXICON.items() if re.search(pat, low, flags=re.IGNORECASE)}


_ACUTE_QUALIFIER_RE = re.compile(r"\b(acute|recent|fresh|new)\b", re.IGNORECASE)
_CHRONIC_FINDING_RE = re.compile(
    r"\b(chronic|old|remote|healed|sequel\w*|lacun\w*|gliosis|encephalomalac\w*|calcified)\b", re.IGNORECASE
)
# pathology-only groups that an "acute"-qualified normal line does not claim for chronic findings
_UMBRELLA_GROUPS = {
    "brain:hemispheres": {"brain:white-matter", "brain:deep-grey", "brain:corpus-callosum", "brain:cortex-lobes"},
}
_ACUTE_SENSITIVE_GROUPS = {"brain:ischaemia", "brain:bleed", "bones", "spine:alignment-bodies"}


def _lines_conflict(normal_line: str, ngroups: set[str], agroups: set[str], abnormal_line: str = "") -> list[str]:
    if (
        abnormal_line
        and _ACUTE_QUALIFIER_RE.search(normal_line)
        and _CHRONIC_FINDING_RE.search(abnormal_line)
        and not _ACUTE_QUALIFIER_RE.search(abnormal_line)
    ):
        # "No acute infarct" does not contradict "chronic lacunar infarct"
        ngroups = ngroups - _ACUTE_SENSITIVE_GROUPS
    specific = {g for g in ngroups & agroups if not g.endswith(":generic")}
    # an umbrella normal line ("both cerebral hemispheres are normal") covers its sub-sites
    for umbrella, children in _UMBRELLA_GROUPS.items():
        if umbrella in ngroups and agroups & children:
            specific.add(umbrella)
    if specific:
        return sorted(specific)
    # a global statement about an organ ("both lungs are normal", "spine unremarkable")
    # conflicts with any finding in that organ
    if _GLOBAL_NORMAL_RE.search(normal_line):
        specific_parents = {ANATOMY_LEXICON[g][0] for g in ngroups if ":" in g and not g.endswith(":generic")}
        nparents = {ANATOMY_LEXICON[g][0] for g in ngroups if g.endswith(":generic")} - specific_parents
        aparents = {ANATOMY_LEXICON[g][0] for g in agroups}
        shared = nparents & aparents
        if shared:
            return sorted(f"{p} (global normal statement)" for p in shared)
    return []


def _split_body_lines(text: str) -> list[tuple[str, str]]:
    """Return (section, line) pairs for non-empty body lines."""
    out: list[tuple[str, str]] = []
    section = ""
    for raw in text.replace("\r\n", "\n").split("\n"):
        ln = raw.strip()
        if not ln:
            continue
        m = _SECTION_RE.match(ln)
        if m:
            section = m.group(1).upper()
            continue
        if ln.startswith("#"):
            continue
        out.append((section, ln))
    return out


def find_normal_abnormal_contradictions(body_text: str) -> list[dict[str, Any]]:
    """Flag every non-bold 'normal' line that shares anatomy with a bold (abnormal) line
    and does not carve the finding out. These are exactly the errors seen when a
    template line like 'visualized cervical spine is unremarkable' survives next to
    a reported C4-5 canal narrowing."""
    lines = _split_body_lines(body_text)
    abnormal: list[tuple[str, set[str]]] = []
    normals: list[tuple[str, str, set[str]]] = []
    for section, ln in lines:
        if section not in ("FINDINGS", "IMPRESSION", ""):
            continue
        if "**" in ln:
            groups = _anatomy_groups(ln.replace("**", ""))
            if groups:
                abnormal.append((ln.replace("**", "").strip(), groups))
        elif _NORMAL_ASSERT_RE.search(ln) and not _CARVE_OUT_RE.search(ln):
            groups = _anatomy_groups(ln)
            if groups:
                normals.append((section, ln, groups))
    issues: list[dict[str, Any]] = []
    for section, nl, ngroups in normals:
        for ab, agroups in abnormal:
            shared = _lines_conflict(nl, ngroups, agroups, ab)
            if shared:
                issues.append(
                    {
                        "normal_line": nl,
                        "section": section or "FINDINGS",
                        "conflicts_with": ab,
                        "shared_anatomy": shared,
                        "fix": "Rewrite the normal line so it excludes the finding (e.g. 'Apart from the above, ...') or delete it.",
                    }
                )
                break
    return issues


def check_normal_proof_ledger(body_text: str, ledger: dict[str, Any] | list[Any] | None) -> list[str]:
    """Every surviving non-bold normal line in FINDINGS must have a ledger entry citing the
    series/slices (or slab labels) where it was actually checked. Ledger format:
    {"entries": [{"line_contains": "pleural spaces", "evidence": "S3 I1-68 soft; S2 MinIP I1-270"}]}"""
    entries = []
    if isinstance(ledger, dict):
        entries = ledger.get("entries") or []
    elif isinstance(ledger, list):
        entries = ledger
    keys = [
        (str(e.get("line_contains") or "").lower().strip(), str(e.get("evidence") or "").strip())
        for e in entries
        if isinstance(e, dict)
    ]
    missing: list[str] = []
    for section, ln in _split_body_lines(body_text):
        if section != "FINDINGS" or "**" in ln or not _NORMAL_ASSERT_RE.search(ln):
            continue
        low = ln.lower()
        ok = any(k and k in low and ev for k, ev in keys)
        if not ok:
            missing.append(ln)
    return missing


def assemble_report_from_patch(template_rel_path: str, patch: dict[str, Any]) -> str:
    """Deterministically merge a structured MedGemma JSON patch into a verbatim report template."""
    raw_tpl = read_report_template(template_rel_path)
    if raw_tpl.startswith("{"):
        try:
            err = json.loads(raw_tpl)
            if "error" in err:
                raise ValueError(err["error"])
        except json.JSONDecodeError:
            pass

    lines = raw_tpl.replace("\r\n", "\n").split("\n")
    out_lines: list[str] = []

    study_title = str(patch.get("study_title") or "").strip()
    abnormal_items = patch.get("abnormal_findings") or []
    replacements: list[tuple[str, str]] = []
    additions: list[str] = []
    removals: list[str] = [str(x).lower().strip() for x in (patch.get("remove_lines_containing") or []) if str(x).strip()]
    # Normal lines rewritten next to a finding (e.g. "Apart from the above, the thoracic cage is unremarkable.")
    rewrites: list[tuple[str, str]] = []
    for ov in patch.get("normal_line_rewrites") or []:
        if isinstance(ov, dict) and ov.get("line_contains") and ov.get("new_text"):
            rewrites.append((str(ov["line_contains"]).lower().strip(), _strip_report_clutter(str(ov["new_text"])).strip("*")))
    placed: set[int] = set()
    for item in abnormal_items:
        if not isinstance(item, dict):
            continue
        raw_needles = item.get("replace_line_contains") or []
        needles = [raw_needles] if isinstance(raw_needles, str) else list(raw_needles)
        needles = [str(n).strip() for n in needles if str(n).strip()]
        rep = _strip_report_clutter(str(item.get("replacement") or ""))
        add = _strip_report_clutter(str(item.get("add_text") or ""))
        if needles and rep:
            # first needle line gets the finding; any further needle lines are removed so no
            # stale normal sentence about the same anatomy survives
            replacements.append((needles[0].lower(), _ensure_bold(rep)))
            removals.extend(n.lower() for n in needles[1:])
        elif add:
            additions.append(_ensure_bold(add))

    measurements = patch.get("measurements") or {}
    impression_pts = patch.get("impression_points") or []

    in_impression = False
    in_limitations = False
    replaced_first_heading = False
    added_inserted = False
    lim_raw = patch.get("limitations")
    lim_lines = [lim_raw] if isinstance(lim_raw, str) else list(lim_raw or [])
    lim_lines = [_strip_report_clutter(str(x)).strip("*") for x in lim_lines if str(x).strip()]

    for line in lines:
        stripped = line.strip()
        if stripped.upper() in ("LIMITATIONS:", "LIMITATION:"):
            if additions and not added_inserted:
                out_lines.extend(additions)
                added_inserted = True
            in_limitations = True
            if lim_lines:
                out_lines.append("LIMITATIONS:")
                out_lines.extend(lim_lines)
            continue
        if in_limitations:
            if stripped.upper() in ("IMPRESSION:", "CONCLUSION:"):
                in_limitations = False
                if lim_lines:
                    out_lines.append("")
            elif not lim_lines and stripped and stripped.lower().rstrip(".") != "none":
                # keep the template's default limitation text (e.g. non-contrast KUB)
                if not out_lines or out_lines[-1].strip().upper() != "LIMITATIONS:":
                    out_lines.append("LIMITATIONS:")
                out_lines.append(line)
                continue
            else:
                continue
        if not replaced_first_heading and stripped.startswith("# "):
            replaced_first_heading = True
            if study_title:
                out_lines.append(f"# {study_title.upper()}")
                continue

        if stripped.upper() in ("IMPRESSION:", "CONCLUSION:"):
            if additions and not added_inserted:
                out_lines.extend(additions)
                added_inserted = True
            in_impression = True
            out_lines.append(line)
            if isinstance(impression_pts, list) and impression_pts:
                for idx, pt in enumerate(impression_pts, start=1):
                    if isinstance(pt, dict):
                        pt_txt = _strip_report_clutter(str(pt.get("text") or ""))
                        is_pos = bool(pt.get("abnormal", True))
                    else:
                        pt_txt = _strip_report_clutter(str(pt))
                        low = pt_txt.lower()
                        is_pos = not any(
                            neg in low
                            for neg in (
                                "no significant abnormality",
                                "no acute infarct",
                                "no evidence of",
                                "normal ",
                                "unremarkable",
                            )
                        )
                    if not pt_txt:
                        continue
                    pt_txt = re.sub(r"^\d+\.\s*", "", pt_txt).strip()
                    formatted = _ensure_bold(pt_txt) if is_pos else pt_txt.strip("*")
                    out_lines.append(f"{idx}. {formatted}")
                continue

        if in_impression and isinstance(impression_pts, list) and impression_pts:
            # Skip template default impression lines when explicit impression_pts provided
            continue

        # Apply line-level measurement table fills
        cur = line
        if isinstance(measurements, dict) and "|" in cur and "[__]" in cur:
            for lvl_key, vals in measurements.items():
                if str(lvl_key).lower() in cur.lower() and isinstance(vals, dict):
                    cells = cur.split("|")
                    ap = str(vals.get("ap") or "[__]")
                    tr = str(vals.get("trans") or vals.get("transverse") or "[__]")
                    ar = str(vals.get("area") or "[__]")
                    if len(cells) >= 5:
                        cells[2] = f" {ap} "
                        cells[3] = f" {tr} "
                        cells[4] = f" {ar} "
                        cur = "|".join(cells)

        # Apply findings, normal-line rewrites and removals. Every finding whose needle
        # matches is emitted (several findings may share one template line); the normal
        # line itself is replaced, rewritten or dropped - never left as it was.
        cur_low = cur.lower()
        hits = [(i, rep) for i, (needle, rep) in enumerate(replacements) if needle and needle in cur_low and i not in placed]
        rw = next((txt for needle, txt in rewrites if needle and needle in cur_low), None)
        if hits:
            for i, rep in hits:
                out_lines.append(rep)
                placed.add(i)
            if rw:
                out_lines.append(rw)
            continue
        if rw:
            out_lines.append(rw)
            continue
        if removals and any(r in cur_low for r in removals) and "**" not in cur:
            continue

        out_lines.append(cur)

    # a finding whose needle matched no template line is never dropped
    unplaced = [rep for i, (_, rep) in enumerate(replacements) if i not in placed]
    if unplaced:
        additions = unplaced + additions
        added_inserted = False
    if additions and not added_inserted:
        # put them at the end of FINDINGS (before LIMITATIONS/IMPRESSION) when possible
        idx = next((k for k, ln in enumerate(out_lines) if ln.strip().upper() in ("LIMITATIONS:", "IMPRESSION:", "CONCLUSION:")), None)
        if idx is None:
            out_lines.extend(additions)
        else:
            out_lines[idx:idx] = additions + [""]

    return "\n".join(out_lines).strip() + "\n"


def lint_report_body(
    body_path: str,
    template_rel_path: str = "",
    triage_summary_path: str = "",
    ledger_path: str = "",
) -> str:
    """Lint a clinical body.md for required sections, zero clutter, FOV compliance, and bolding hygiene."""
    bp = Path(os.path.expandvars(body_path)).resolve()
    if not bp.is_file():
        return json.dumps({"ok": False, "errors": [f"body.md not found: {bp}"]})

    text = bp.read_text(encoding="utf-8", errors="ignore")
    errors: list[str] = []
    warnings: list[str] = []

    for sec in ("TECHNIQUE:", "FINDINGS:", "IMPRESSION:"):
        if sec not in text.upper():
            errors.append(f"Missing required section header: {sec}")

    clutter_patterns = [
        (r"\bS\d+#\d+\b", "Leaked slice citation (S#)"),
        (r"https?://\S+", "Leaked URL inside clinical body"),
        (r"\bTransferSyntaxUID\b|\bSeriesInstanceUID\b", "Leaked DICOM tag inside clinical body"),
        (r"\[Console verify\]", "Leaked [Console verify] note inside clinical body"),
        (r"\b(UHID|MRN|PatientID)\s*:", "Potential PHI label inside clinical body"),
    ]
    for pat, msg in clutter_patterns:
        if re.search(pat, text, flags=re.IGNORECASE):
            errors.append(msg)

    if triage_summary_path:
        tp = Path(os.path.expandvars(triage_summary_path)).resolve()
        if tp.is_file():
            tsum = json.loads(tp.read_text(encoding="utf-8"))
            diag = tsum.get("diagnostic_series") or []
            joined_series = " | ".join(
                f"{s.get('series_description', '')} {s.get('protocol_name', '')}" for s in diag
            ).upper()
            if any(t in joined_series for t in ("TOF", "COW", "ANGIO", "MRA")) and not any(
                t in joined_series for t in ("NECK", "CAROTID", "ARCH", "2D-TOF", "CE-MRA")
            ):
                if re.search(r"\b(V1|V2|V3|carotid\s+bulb|common\s+carotid)\b", text, flags=re.IGNORECASE):
                    errors.append(
                        "Hard Acquired-FOV violation: intracranial-only MRA mentions cervical V1-V3/CCA/carotid bulb."
                    )

    preserved_ratio = 1.0
    if template_rel_path:
        tpl_raw = read_report_template(template_rel_path)
        if not tpl_raw.startswith("{"):
            tpl_lines = [
                ln.strip()
                for ln in tpl_raw.splitlines()
                if len(ln.strip()) > 20 and not ln.strip().startswith(("#", "|"))
            ]
            if tpl_lines:
                kept = sum(1 for ln in tpl_lines if ln in text)
                preserved_ratio = round(kept / len(tpl_lines), 2)
                if preserved_ratio < 0.25:
                    warnings.append(
                        f"Low verbatim template retention ({preserved_ratio}): confirm every compartment is still addressed "
                        "(by a finding or a proven normal line). Retention itself is not a goal."
                    )

    contradictions = find_normal_abnormal_contradictions(text)
    for c in contradictions:
        errors.append(
            f"Normal line contradicts a finding ({', '.join(c['shared_anatomy'])}): '{c['normal_line'][:140]}' vs '{c['conflicts_with'][:100]}'. {c['fix']}"
        )

    unproven: list[str] = []
    if ledger_path:
        lp = Path(os.path.expandvars(ledger_path)).resolve()
        if lp.is_file():
            try:
                unproven = check_normal_proof_ledger(text, json.loads(lp.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                errors.append(f"Normal-proof ledger is not valid JSON: {lp}")
        else:
            errors.append(f"Normal-proof ledger not found: {lp}")
        for ln in unproven:
            errors.append(f"Normal line has no slice evidence in the ledger: '{ln[:140]}'")
    else:
        warnings.append("No normal-proof ledger supplied: every normal line is unverified until a ledger cites where it was checked.")

    if triage_summary_path:
        tp2 = Path(os.path.expandvars(triage_summary_path)).resolve()
        if tp2.is_file():
            ts = json.loads(tp2.read_text(encoding="utf-8"))
            if ts.get("coverage_complete") is False:
                errors.append("Triage coverage is incomplete (sampled/targeted run). Re-run dicom_triage.py without --max-slices before reporting.")

    return json.dumps(
        {
            "ok": not errors,
            "errors": errors,
            "warnings": warnings,
            "preserved_template_ratio": preserved_ratio,
            "contradictions": contradictions,
            "unproven_normal_lines": unproven,
        },
        indent=2,
    )


def local_pass2_and_lint(
    study_path: str,
    out_dir: str,
    body_path: str,
    template_rel_path: str = "",
    crop_specs: list[dict[str, Any]] | None = None,
    textbook_queries: list[str] | None = None,
    triage_summary_path: str = "",
    ledger_path: str = "",
) -> str:
    """Run deterministic Pass-2 native-res crops, BM25 textbook pre-fetch, and body.md linter."""
    src = Path(os.path.expandvars(study_path)).resolve()
    out_p = Path(os.path.expandvars(out_dir)).resolve()
    temp_root = Path(tempfile.gettempdir()).resolve()
    if REPO_ROOT.resolve() == out_p or REPO_ROOT.resolve() in out_p.parents:
        return json.dumps({"error": f"Refusing Pass-2 output inside {REPO_ROOT}."})
    if temp_root not in out_p.parents and out_p != temp_root:
        return json.dumps({"error": f"Pass-2 output must stay inside %TEMP%: {out_p}"})

    rendered_crops: list[dict[str, Any]] = []
    for idx, spec in enumerate(crop_specs or [], start=1):
        if not isinstance(spec, dict):
            continue
        series_arg = str(spec.get("series") or "").strip()
        if not series_arg:
            continue
        crop_dir = out_p / f"pass2_{idx}"
        crop_dir.mkdir(parents=True, exist_ok=True)
        cmd_args = [
            str(src),
            "--out",
            str(crop_dir),
            "--series",
            series_arg,
            "--tile-size",
            str(int(spec.get("tile_size") or 768)),
        ]
        if spec.get("slices"):
            cmd_args.extend(["--slices", str(spec["slices"])])
        if spec.get("crop"):
            cmd_args.extend(["--crop", str(spec["crop"])])
        if spec.get("grid_mm"):
            cmd_args.extend(["--grid-mm", str(spec["grid_mm"]), "--pass2-clean-and-grid"])
        res = dicom_triage.run_triage(dicom_triage.build_parser().parse_args(cmd_args))
        sheets = [sh for s in (res.get("diagnostic_series") or []) for sh in (s.get("contact_sheets") or [])]
        rendered_crops.append({"series": series_arg, "sheets": sheets})

    textbook_excerpts = prefetch_textbook_context(textbook_queries or [])
    lint_result = json.loads(
        lint_report_body(
            body_path=body_path,
            template_rel_path=template_rel_path,
            triage_summary_path=triage_summary_path,
            ledger_path=ledger_path,
        )
    )
    return json.dumps(
        {
            "pass2_crops": rendered_crops,
            "textbook_excerpts": textbook_excerpts,
            "lint": lint_result,
        },
        indent=2,
    )


def local_export_and_audit(
    batch_manifest_path: str,
    exports: list[dict[str, Any]],
    doctor_profile: str = "",
    out_dir: str = "C:/Reporting/drafts",
) -> str:
    """Export single or combined DOCX files locally using patient.json and audit 1-to-1 batch completeness."""
    mpath = Path(os.path.expandvars(batch_manifest_path)).resolve()
    if not mpath.is_file():
        return json.dumps({"ok": False, "error": f"batch_manifest.json not found: {mpath}"})

    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    study_by_slug = {s["slug"]: s for s in (manifest.get("studies") or [])}
    cfg_path = Path(os.environ.get("REPORTING_CONFIG_PATH", str(DEFAULT_CONFIG_PATH)))
    doc_path = Path(os.path.expandvars(doctor_profile)).resolve() if doctor_profile else export_report.resolve_default_doctor_path(cfg_path)
    drafts_dir = Path(os.path.expandvars(out_dir)).resolve()
    drafts_dir.mkdir(parents=True, exist_ok=True)

    exported_items: list[dict[str, Any]] = []
    covered_slugs: set[str] = set()
    slot_warnings: list[str] = []
    errors: list[str] = []

    for item in exports:
        slug = str(item.get("slug") or "").strip()
        if slug not in study_by_slug:
            errors.append(f"Unknown slug in exports: {slug!r}")
            continue
        st = study_by_slug[slug]
        expected_slots = st.get("scan_slots") or ["primary"]
        p_path = Path(st["patient_json_path"]) if st.get("patient_json_path") else None
        patient_data = json.loads(p_path.read_text(encoding="utf-8-sig")) if (p_path and p_path.is_file()) else {}

        scans = item.get("scans")
        if isinstance(scans, list) and len(scans) >= 2:
            scans_spec: list[dict[str, Any]] = []
            missing_body = False
            for sc in scans:
                sc_title = str(sc.get("study_title") or "").strip()
                sc_body = str(sc.get("body_path") or "").strip()
                if not sc_body or not Path(os.path.expandvars(sc_body)).is_file():
                    errors.append(f"{slug}: body_path not found for scan '{sc_title}': {sc_body!r}")
                    missing_body = True
                    continue
                scans_spec.append(
                    {
                        "case_id": "",
                        "study_title": sc_title,
                        "body_path": sc_body,
                        "part_scanned": str(sc.get("part_scanned") or ""),
                        "modality_abbrev": str(sc.get("modality_abbrev") or ""),
                    }
                )
            if missing_body or len(scans_spec) < 2:
                continue
            combined_title = str(item.get("combined_study_title") or "").strip() or " + ".join(
                s["study_title"].upper() for s in scans_spec
            )
            out_path = export_report.resolve_combined_output_path("", drafts_dir, patient_data, scans_spec)
            # stdout belongs to the MCP stdio channel: route exporter prints to stderr.
            with contextlib.redirect_stdout(sys.stderr):
                export_report.build_combined_docx(
                    doctor_path=doc_path,
                    scans=scans_spec,
                    out_path=out_path,
                    combined_study_title=combined_title,
                    patient=patient_data,
                    template_path=export_report.DEFAULT_TEMPLATE,
                    word_layout="auto",
                    page_break_between_scans=True,
                    worksheet_path=str(item.get("worksheet_path") or ""),
                    learn=bool(item.get("learn", True)),
                )
            if len(scans_spec) < len(expected_slots):
                slot_warnings.append(
                    f"{slug}: exported {len(scans_spec)} scan(s) vs {len(expected_slots)} detected slots ({expected_slots})."
                )
            exported_items.append({"slug": slug, "docx_filename": out_path.name, "docx_path": str(out_path), "scan_count": len(scans_spec)})
            covered_slugs.add(slug)
        else:
            if len(expected_slots) > 1:
                slot_warnings.append(
                    f"{slug}: exported single scan while batch_manifest detected {len(expected_slots)} slots ({expected_slots})."
                )
            study_title = str(item.get("study_title") or "").strip()
            body_path = Path(os.path.expandvars(str(item.get("body_path") or ""))).resolve()
            if not body_path.is_file():
                errors.append(f"{slug}: body_path not found: {body_path}")
                continue
            out_path = export_report.resolve_output_path("", drafts_dir, patient_data, study_title)
            with contextlib.redirect_stdout(sys.stderr):
                export_report.build_docx(
                    doctor_path=doc_path,
                    body_path=body_path,
                    out_path=out_path,
                    study_title=study_title,
                    patient=patient_data,
                    template_path=export_report.DEFAULT_TEMPLATE,
                    word_layout="auto",
                    worksheet_path=str(item.get("worksheet_path") or ""),
                    learn=bool(item.get("learn", True)),
                )
            exported_items.append({"slug": slug, "docx_filename": out_path.name, "docx_path": str(out_path), "scan_count": 1})
            covered_slugs.add(slug)

    missing_slugs = [slug for slug in sorted(study_by_slug) if slug not in covered_slugs]
    return json.dumps(
        {
            "ok": not missing_slugs and not errors and not slot_warnings,
            "doctor_profile_used": doc_path.name,
            "expected_study_count": len(study_by_slug),
            "exported_count": len(exported_items),
            "missing_slugs": missing_slugs,
            "slot_warnings": slot_warnings,
            "errors": errors,
            "exported": exported_items,
        },
        indent=2,
    )


TOOL_HANDLERS: dict[str, Any] = {
    "inspect_dicom_headers_zero_phi": inspect_dicom_headers_zero_phi,
    "run_pass1_triage_sheets": run_pass1_triage_sheets,
    "list_report_templates": list_report_templates,
    "read_report_template": read_report_template,
    "list_library_books": list_library_books,
    "search_textbook_indexes": search_textbook_indexes,
    "search_textbook_pages": search_textbook_pages,
    "read_textbook_pages": read_textbook_pages,
    "evaluate_clinical_gates": evaluate_clinical_gates,
}

TRIAGE_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "inspect_dicom_headers_zero_phi",
            "description": "Inspect strictly zero-PHI technical DICOM headers (modality, body part, series descriptions, slice counts) without rendering images.",
            "parameters": {
                "type": "object",
                "properties": {
                    "study_path": {"type": "string", "description": "Local path to DICOM folder or file."}
                },
                "required": ["study_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_pass1_triage_sheets",
            "description": "Generate paginated Pass-1 contact sheets strictly inside %TEMP%/agy_rad_ephemeral_<session_id>.",
            "parameters": {
                "type": "object",
                "properties": {
                    "study_path": {"type": "string", "description": "Local path to DICOM folder or file."},
                    "session_id": {"type": "string", "description": "Optional short alphanumeric session ID."},
                    "ct_windows": {"type": "string", "description": "CT window preset list or 'auto'."},
                },
                "required": ["study_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_report_templates",
            "description": "List available clinical report Markdown templates in C:/Reporting/templates.",
            "parameters": {
                "type": "object",
                "properties": {
                    "modality": {"type": "string", "description": "Optional filter: mri, ct, usg, or xray."}
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_report_template",
            "description": "Read a specific report template file (relative path from templates/, e.g. 'mri/mri_brain_plain.md').",
            "parameters": {
                "type": "object",
                "properties": {
                    "template_rel_path": {"type": "string", "description": "Relative template path."}
                },
                "required": ["template_rel_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "evaluate_clinical_gates",
            "description": "Check Active Prove-Normal triggers, Mandatory Pass-2 protocols, and Acquired-FOV boundaries.",
            "parameters": {
                "type": "object",
                "properties": {
                    "clinical_history": {"type": "string"},
                    "modality": {"type": "string"},
                    "body_part": {"type": "string"},
                    "series_descriptions": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
    },
]

LIBRARY_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_library_books",
            "description": "List indexed books in C:/Reporting/library, showing subfolder tags like [radiology books] or [reference medical text].",
            "parameters": {
                "type": "object",
                "properties": {
                    "category_filter": {
                        "type": "string",
                        "description": "Optional subfolder/name filter, e.g. 'radiology books' or 'reference medical text'.",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_textbook_indexes",
            "description": "Search local radiology books and reference medical texts TOC/indexes for exact page numbers.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "book_filter": {
                        "type": "string",
                        "description": "Optional book filename or subfolder ('radiology books' or 'reference medical text').",
                    },
                    "limit": {"type": "integer"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_textbook_pages",
            "description": "BM25 full-text search across local indexed radiology books and reference medical texts.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "book_filter": {
                        "type": "string",
                        "description": "Optional book filename or subfolder ('radiology books' or 'reference medical text').",
                    },
                    "limit": {"type": "integer"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_textbook_pages",
            "description": "Read up to 5 pages from a local indexed textbook.",
            "parameters": {
                "type": "object",
                "properties": {
                    "book_filename": {"type": "string"},
                    "start_page": {"type": "integer"},
                    "end_page": {"type": "integer"},
                },
                "required": ["book_filename", "start_page", "end_page"],
            },
        },
    },
]


def execute_tool(name: str, arguments: dict[str, Any]) -> str:
    """Dispatch a MedGemma tool call safely to its local handler."""
    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        return json.dumps({"error": f"Unknown local tool: {name}"})
    result = handler(**arguments)
    return result if isinstance(result, str) else json.dumps(result)
