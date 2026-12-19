"""Export clean radiology provisional reports to print-ready multi-page A4 DOCX.

Formatting & clinical highlighting standards enforced by this exporter and base template:
- Page size: Standard A4 (210 mm x 297 mm) enforced across all document sections.
- Main study heading (e.g., "CT CHEST", "MRI SCAN OF RIGHT SHOULDER JOINT"): 15 pt, bold, underlined.
- Patient identifiers (NAME, AGE / SEX, REF. BY, DATE, Clinical profile): 14 pt, left-aligned;
  blank fields in T0 use clean space without spaced underscores (running Page-2+ header at 8.5 pt
  uses space padding when blank).
- Section headings (TECHNIQUE:, FINDINGS:, IMPRESSION:, etc.) and sub-headings: 14 pt, bold.
- Major body text (paragraphs, bullets, inline labels, tables): 12 pt with 1.25 line spacing.
- IMPRESSION integrity: Entire IMPRESSION: section (heading + every point/sub-line) stays together
  on one single page and on the SAME final page as the bottom signature/caution table (T1).
- Bottom signature & caution block (T1): right-side center-aligned doctor name/designation/reg block
  (Times New Roman 11 pt bold) with generous wet-signature/stamp space above ({{DOCTOR_NAME}}),
  positioned above the full-width left-aligned 3-point caution on the final page ONLY, kept intact
  across page breaks and bottom-aligned via Word COM pagination (with pure-python-docx fallback).
- Clinical bolding convention in report Markdown input:
  * FINDINGS: Wrap all positive/abnormal findings in **bold**; keep normal descriptions/negatives non-bold.
  * IMPRESSION: Wrap all positive/abnormal points in **bold**; keep ONLY negative findings and exclusions non-bold.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Mm, Pt

DEFAULT_TEMPLATE = Path(r"<REPORTING_ROOT>\templates\provisional_report_base.docx")
DEFAULT_DOCTOR = Path(r"<REPORTING_ROOT>\doctors\dr_sample.json")
DEFAULT_CONFIG_PATH = Path(r"<REPORTING_ROOT>\config\machine.json")
DEFAULT_DB = Path(r"<REPORTING_ROOT>\state\cases.db")
DEFAULT_DRAFTS_DIR = Path(r"<REPORTING_ROOT>\drafts")


def resolve_default_doctor_path(config_path: Path = DEFAULT_CONFIG_PATH) -> Path:
    """Resolve default doctor profile from machine.json when present, else fallback."""
    if config_path.exists():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8-sig"))
            raw_doc = (data.get("paths") or {}).get("default_doctor_profile")
            if isinstance(raw_doc, str) and raw_doc.strip():
                candidate = Path(os.path.expandvars(raw_doc.strip()))
                if candidate.exists():
                    return candidate
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
    return DEFAULT_DOCTOR

ALLOWED_MODALITY_ABBREVS = ("MRI", "CT", "USG", "XR")

SECTION_HEADERS = {
    "CLINICAL HISTORY:",
    "CLINICAL INDICATION:",
    "TECHNIQUE:",
    "COMPARISON:",
    "FINDINGS:",
    "OBSERVATIONS:",
    "IMPRESSION:",
    "CONCLUSION:",
    "RECOMMENDATIONS:",
    "LIMITATIONS:",
}

IMPRESSION_HEADERS = {"IMPRESSION:", "CONCLUSION:"}

MODALITY_EXACT_MAP = {
    "MR": "MRI",
    "MRI": "MRI",
    "MRA": "MRI",
    "MRV": "MRI",
    "MRCP": "MRI",
    "CT": "CT",
    "NCCT": "CT",
    "CECT": "CT",
    "HRCT": "CT",
    "CTA": "CT",
    "CTPA": "CT",
    "CTV": "CT",
    "US": "USG",
    "USG": "USG",
    "ULTRASOUND": "USG",
    "SONOGRAPHY": "USG",
    "DOPPLER": "USG",
    "CR": "XR",
    "DX": "XR",
    "XR": "XR",
    "XRAY": "XR",
    "X-RAY": "XR",
    "X RAY": "XR",
    "RADIOGRAPH": "XR",
}

HONORIFIC_RE = re.compile(
    r"^(?:MR|MRS|MS|MISS|DR|SH|SMT|SHRI|MASTER|BABY|SMT\.|MR\.|MRS\.|MS\.|DR\.|SH\.)\.?\s+",
    re.IGNORECASE,
)

RESERVED_WIN_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def _set_table_grid_borders(table, color="AAAAAA", sz="4") -> None:
    """Apply clean thin grid borders to an injected clinical data table."""
    tbl_pr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideV w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f"</w:tblBorders>"
    )
    tbl_pr.append(borders)


def _keep_row_together(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:cantSplit")) is None:
        tr_pr.append(OxmlElement("w:cantSplit"))


def _enforce_a4_page_size(doc: Document) -> None:
    """Enforce standard A4 (210 mm x 297 mm) on all document sections."""
    for section in doc.sections:
        section.page_width = Mm(210)
        section.page_height = Mm(297)


def _format_study_date(raw_date: str) -> str:
    s = (raw_date or "").strip()
    if re.fullmatch(r"\d{8}", s):
        return f"{s[6:8]}-{s[4:6]}-{s[0:4]}"
    return s


def _pick_col(row_dict: dict[str, Any], candidates: tuple[str, ...]) -> str:
    for key in candidates:
        if key in row_dict and row_dict[key] is not None:
            val = str(row_dict[key]).strip()
            if val:
                return val
    return ""


def load_patient_from_db(db_path: Path, case_id: str) -> dict[str, str]:
    """Read local-only patient identifiers for case_id from SQLite cases.db."""
    if not db_path.exists():
        raise FileNotFoundError(f"Cases database not found: {db_path}")

    uri = f"file:{db_path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        tables = [
            r["name"]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            ).fetchall()
        ]
        ordered_tables = (["cases"] if "cases" in tables else []) + [
            t for t in tables if t != "cases"
        ]
        target_table = None
        for tbl in ordered_tables:
            cols = {
                r["name"]
                for r in conn.execute(f'PRAGMA table_info("{tbl}")').fetchall()
            }
            if "case_id" in cols:
                target_table = tbl
                break

        if not target_table:
            raise RuntimeError(f"No table with column 'case_id' found in {db_path}")

        row = conn.execute(
            f'SELECT * FROM "{target_table}" WHERE case_id = ? LIMIT 1',
            (case_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"case_id '{case_id}' not found in {db_path} ({target_table})")

        d = {k: row[k] for k in row.keys()}
    finally:
        conn.close()

    age_sex = _pick_col(d, ("age_sex", "patient_age_sex"))
    if not age_sex:
        age = _pick_col(d, ("patient_age", "age"))
        sex = _pick_col(d, ("patient_sex", "sex"))
        if age and sex:
            age_sex = f"{age} / {sex}"
        else:
            age_sex = age or sex

    study_date = _pick_col(d, ("study_date_display", "date"))
    if not study_date:
        study_date = _format_study_date(_pick_col(d, ("study_date",)))

    return {
        "name": _pick_col(d, ("patient_name", "name", "patient_display_name")),
        "patient_filename_base": _pick_col(
            d, ("patient_filename_base", "filename_base", "patient_name_clean", "clean_patient_name")
        ),
        "age_sex": age_sex,
        "ref_by": _pick_col(
            d, ("ref_by", "referring_physician", "referring_physician_name", "referred_by")
        ),
        "date": study_date,
        "uhid": _pick_col(d, ("uhid", "patient_id")),
        "clinical_profile": _pick_col(
            d, ("clinical_profile", "clinical_history", "indication")
        ),
        "part_scanned": _pick_col(d, ("part_scanned", "body_part", "body_part_examined")),
        "modality_abbrev": _pick_col(d, ("modality_abbrev", "modality")),
        "study_title": _pick_col(d, ("study_title", "study_description")),
    }


def normalize_modality_abbrev(raw_modality: str = "", study_title: str = "") -> str:
    """Strictly normalize modality abbreviation to MRI, CT, USG, or XR."""
    for candidate in (raw_modality or "",):
        token = candidate.strip().upper()
        if token in MODALITY_EXACT_MAP:
            return MODALITY_EXACT_MAP[token]

    combined = f"{raw_modality} {study_title}".upper()
    if re.search(r"\b(MRI|MR|MRA|MRV|MRCP)\b", combined):
        return "MRI"
    if re.search(r"\b(HRCT|CECT|NCCT|CTPA|CTA|CTV|CT)\b", combined):
        return "CT"
    if re.search(r"\b(USG|ULTRASOUND|DOPPLER|SONOGRAPHY|US)\b", combined):
        return "USG"
    if re.search(r"\b(X[\s\-]?RAY|XR|CR|DX|RADIOGRAPH)\b", combined):
        return "XR"

    raise ValueError(
        f"Cannot resolve strict modality abbreviation (MRI/CT/USG/XR) from "
        f"modality={raw_modality!r}, study={study_title!r}"
    )


def sanitize_filename_component(text: str) -> str:
    """Sanitize a filename segment for Windows and replace spaces with underscores cleanly."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", (text or "").strip())
    cleaned = re.sub(r"[\s.,;]+", "_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("._ ")
    if cleaned.upper() in RESERVED_WIN_NAMES:
        cleaned = f"{cleaned}_File"
    return cleaned


def clean_patient_filename_base(patient: dict[str, Any]) -> str:
    """Extract clean filename-safe patient name without honorific prefixes."""
    base = (patient.get("patient_filename_base") or "").strip()
    if not base:
        raw_name = (patient.get("name") or "").replace("^", " ").strip()
        while True:
            stripped = HONORIFIC_RE.sub("", raw_name).strip()
            if stripped == raw_name:
                break
            raw_name = stripped
        base = raw_name
    return sanitize_filename_component(base) or "Patient"


def derive_part_scanned(patient: dict[str, Any], study_title: str) -> str:
    """Resolve clean PartScanned segment from patient metadata or study title."""
    part = (patient.get("part_scanned") or "").strip()
    if not part:
        cleaned = (study_title or "").strip()
        cleaned = re.sub(r"\([^)]*\)", " ", cleaned)
        cleaned = re.sub(
            r"\b(MRI|MR|MRA|MRV|MRCP|HRCT|CECT|NCCT|CTPA|CTA|CT|USG|ULTRASOUND|DOPPLER|X[\s\-]?RAY|XR|CR|DX|SCAN|STUDY|OF|WITH|WITHOUT|PLAIN|CONTRAST)\b",
            " ",
            cleaned,
            flags=re.IGNORECASE,
        )
        words = [w for w in re.split(r"[\s_\-/]+", cleaned) if w]
        part = "_".join(w.capitalize() if w.islower() else w for w in words)
    return sanitize_filename_component(part) or "Study"


def resolve_output_path(
    out_arg: str,
    auto_dir: Path,
    patient: dict[str, Any],
    study_title: str,
) -> Path:
    """Resolve explicit --out or auto-named <PatientName>_<PartScanned>_<ModalityAbbrev>.docx."""
    if out_arg:
        looks_like_dir = out_arg.endswith(("\\", "/")) or Path(out_arg).is_dir()
        if not looks_like_dir:
            return Path(out_arg)
        target_dir = Path(out_arg)
    else:
        target_dir = auto_dir

    patient_seg = clean_patient_filename_base(patient)
    part_seg = derive_part_scanned(patient, study_title)
    mod_abbrev = normalize_modality_abbrev(patient.get("modality_abbrev") or "", study_title)
    if mod_abbrev not in ALLOWED_MODALITY_ABBREVS:
        raise ValueError(f"Invalid modality abbreviation: {mod_abbrev}")

    stem = "_".join(seg for seg in (patient_seg, part_seg, mod_abbrev) if seg)
    candidate = target_dir / f"{stem}.docx"
    suffix = 2
    while candidate.exists():
        candidate = target_dir / f"{stem}_{suffix}.docx"
        suffix += 1
    return candidate


def resolve_combined_output_path(
    out_arg: str,
    auto_dir: Path,
    patient: dict[str, Any],
    scans: list[dict[str, Any]],
) -> Path:
    """Resolve explicit --out or auto-named combined multi-scan filename."""
    if out_arg:
        looks_like_dir = out_arg.endswith(("\\", "/")) or Path(out_arg).is_dir()
        if not looks_like_dir:
            return Path(out_arg)
        target_dir = Path(out_arg)
    else:
        target_dir = auto_dir

    patient_seg = clean_patient_filename_base(patient)
    scan_parts: list[tuple[str, str]] = []
    for sc in scans:
        sc_meta = {
            "part_scanned": sc.get("part_scanned") or "",
            "modality_abbrev": sc.get("modality_abbrev") or "",
        }
        sc_title = sc.get("study_title") or ""
        p_seg = derive_part_scanned(sc_meta, sc_title)
        m_seg = normalize_modality_abbrev(sc_meta["modality_abbrev"], sc_title)
        scan_parts.append((p_seg, m_seg))

    unique_mods = list(dict.fromkeys(m for _, m in scan_parts))
    if len(unique_mods) == 1:
        parts_joined = "_".join(dict.fromkeys(p for p, _ in scan_parts if p))
        stem = "_".join(seg for seg in (patient_seg, parts_joined, unique_mods[0]) if seg)
    else:
        segs = [f"{p}_{m}" for p, m in scan_parts if p]
        stem = "_".join(seg for seg in (patient_seg, *segs) if seg)

    if len(stem) > 150:
        stem = stem[:150].rstrip("_")

    candidate = target_dir / f"{stem}.docx"
    suffix = 2
    while candidate.exists():
        candidate = target_dir / f"{stem}_{suffix}.docx"
        suffix += 1
    return candidate


def _add_combined_exam_row_to_t0(doc: Document, combined_study_title: str) -> None:
    """Append an EXAMINATION row to the shared patient header table (T0) for multi-scan reports."""
    if not doc.tables or not combined_study_title.strip():
        return
    t0 = doc.tables[0]
    row = t0.add_row()
    _keep_row_together(row)

    c0 = row.cells[0]
    p0 = c0.paragraphs[0]
    p0.paragraph_format.space_before = Pt(2)
    p0.paragraph_format.space_after = Pt(2)
    r0 = p0.add_run("EXAMINATION")
    r0.bold = True
    r0.font.name = "Arial"
    r0.font.size = Pt(14.0)

    if len(row.cells) >= 3:
        c1 = row.cells[1].merge(row.cells[2])
    else:
        c1 = row.cells[1]
    p1 = c1.paragraphs[0]
    p1.paragraph_format.space_before = Pt(2)
    p1.paragraph_format.space_after = Pt(2)
    r_colon = p1.add_run(":  ")
    r_colon.font.name = "Arial"
    r_colon.font.size = Pt(14.0)
    r_val = p1.add_run(combined_study_title.strip().upper())
    r_val.bold = True
    r_val.font.name = "Arial"
    r_val.font.size = Pt(14.0)


def _replace_in_paragraph(paragraph, replacements: dict[str, str]) -> bool:
    """Replace placeholder tokens in a paragraph while preserving run formatting."""
    full_text = paragraph.text
    if not full_text or "{{" not in full_text:
        return False

    matched_any = False
    for key, val in replacements.items():
        if key not in paragraph.text:
            continue
        matched_any = True
        replaced_in_run = False
        for run in paragraph.runs:
            if key in run.text:
                run.text = run.text.replace(key, val)
                replaced_in_run = True
        if not replaced_in_run:
            new_text = paragraph.text.replace(key, val)
            if paragraph.runs:
                paragraph.runs[0].text = new_text
                for extra in paragraph.runs[1:]:
                    extra.text = ""
            else:
                paragraph.text = new_text
    return matched_any


def _iter_section_headers_footers(doc: Document):
    for section in doc.sections:
        for hf in (
            section.header,
            section.first_page_header,
            section.even_page_header,
            section.footer,
            section.first_page_footer,
            section.even_page_footer,
        ):
            if hf is not None:
                yield hf


def _replace_all_placeholders(
    doc: Document,
    replacements: dict[str, str],
    hf_replacements: dict[str, str],
    wet_signature_lines: int,
) -> None:
    """Populate patient & doctor placeholders and enforce T1 signature/caution keep rules."""
    for p in doc.paragraphs:
        _replace_in_paragraph(p, replacements)

    sig_space_before = Pt(max(70, wet_signature_lines * 17))

    for tbl in doc.tables:
        is_sig_table = any(
            "{{DOCTOR_NAME}}" in p.text or "Note- 1." in p.text
            for row in tbl.rows
            for cell in row.cells
            for p in cell.paragraphs
        )
        for r_idx, row in enumerate(tbl.rows):
            seen_cells: set[int] = set()
            for cell in row.cells:
                if id(cell._tc) in seen_cells:
                    continue
                seen_cells.add(id(cell._tc))
                for p_idx, p in enumerate(cell.paragraphs):
                    if "{{DOCTOR_NAME}}" in p.text:
                        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                        p.paragraph_format.keep_together = True
                        p.paragraph_format.keep_with_next = True
                        p.paragraph_format.space_before = sig_space_before
                        p.paragraph_format.space_after = Pt(14)
                    elif is_sig_table and r_idx == 0:
                        p.paragraph_format.keep_together = True
                        p.paragraph_format.keep_with_next = True
                    elif is_sig_table and r_idx > 0:
                        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                        p.paragraph_format.keep_together = True
                        p.paragraph_format.keep_with_next = (
                            r_idx < len(tbl.rows) - 1 or p_idx < len(cell.paragraphs) - 1
                        )
                    _replace_in_paragraph(p, replacements)
            if is_sig_table:
                _keep_row_together(row)

    for hf in _iter_section_headers_footers(doc):
        for p in hf.paragraphs:
            _replace_in_paragraph(p, hf_replacements)
        for tbl in hf.tables:
            for row in tbl.rows:
                seen_cells = set()
                for cell in row.cells:
                    if id(cell._tc) in seen_cells:
                        continue
                    seen_cells.add(id(cell._tc))
                    for p in cell.paragraphs:
                        _replace_in_paragraph(p, hf_replacements)


def _add_inline_formatted_runs(
    paragraph,
    text: str,
    font_name: str = "Arial",
    font_size: float = 12.0,
    default_bold: bool = False,
) -> None:
    """Render **bold** inline segments cleanly without leaving raw asterisks."""
    parts = re.split(r"(\*\*.*?\*\*)", text)
    for part in parts:
        if not part:
            continue
        is_bold = part.startswith("**") and part.endswith("**") and len(part) > 4
        clean = part[2:-2] if is_bold else part.replace("**", "")
        run = paragraph.add_run(clean)
        run.bold = is_bold or default_bold
        run.font.name = font_name
        run.font.size = Pt(font_size)


def _insert_markdown_table(
    doc: Document,
    anchor_p,
    table_lines: list[str],
    keep_with_next_all: bool = False,
) -> None:
    """Parse a Markdown pipe table and insert it right before anchor_p."""
    parsed_rows = []
    for raw in table_lines:
        stripped = raw.strip().strip("|")
        cells = [c.strip() for c in stripped.split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) or not c for c in cells):
            continue
        parsed_rows.append(cells)

    if not parsed_rows:
        return

    num_cols = max(len(r) for r in parsed_rows)
    tbl = doc.add_table(rows=len(parsed_rows), cols=num_cols)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(tbl)

    for r_idx, row_vals in enumerate(parsed_rows):
        row = tbl.rows[r_idx]
        _keep_row_together(row)
        for c_idx in range(num_cols):
            val = row_vals[c_idx] if c_idx < len(row_vals) else ""
            cell = row.cells[c_idx]
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(3.0)
            p.paragraph_format.space_after = Pt(3.0)
            p.paragraph_format.line_spacing = 1.15
            if r_idx == 0 or keep_with_next_all:
                p.paragraph_format.keep_with_next = True
            _add_inline_formatted_runs(
                p,
                val,
                font_name="Arial",
                font_size=12.0,
                default_bold=(r_idx == 0),
            )

    anchor_p._p.addprevious(tbl._tbl)


def _configure_spacer_paragraph(spacer_p) -> None:
    """Turn the {{REPORT_BODY}} anchor into a clean 1-pt spacer right before T1."""
    for run in list(spacer_p.runs):
        run.text = ""
    spacer_p.text = ""
    r = spacer_p.add_run("")
    r.font.size = Pt(1.0)
    pf = spacer_p.paragraph_format
    pf.space_before = Pt(0.0)
    pf.space_after = Pt(0.0)
    pf.line_spacing = Pt(1.0)
    pf.keep_together = True
    pf.keep_with_next = True


def _inject_scans_at_placeholder(
    doc: Document,
    scans: list[dict[str, str]],
    page_break_between_scans: bool = True,
) -> None:
    """Insert one or more formatted scan sections before {{REPORT_BODY}}, leaving spacer."""
    anchor_p = None
    for p in doc.paragraphs:
        if "{{REPORT_BODY}}" in p.text:
            anchor_p = p
            break

    def new_para(text: str = ""):
        if anchor_p is not None:
            return anchor_p.insert_paragraph_before(text)
        return doc.add_paragraph(text)

    for scan_idx, scan in enumerate(scans):
        study_title = (scan.get("study_title") or "").strip()
        body_text = (scan.get("body_text") or "").strip()
        is_last_scan = scan_idx == len(scans) - 1

        # Study Title (15 pt bold underlined)
        tp = new_para()
        tp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if scan_idx > 0 and page_break_between_scans:
            tp.paragraph_format.page_break_before = True
        tp.paragraph_format.space_before = Pt(18 if (scan_idx > 0 and not page_break_between_scans) else 10)
        tp.paragraph_format.space_after = Pt(10)
        tp.paragraph_format.keep_with_next = True
        tr = tp.add_run(study_title.upper())
        tr.bold = True
        tr.underline = True
        tr.font.name = "Arial"
        tr.font.size = Pt(15.0)

        raw_lines = body_text.splitlines()
        idx = 0
        while idx < len(raw_lines) and not raw_lines[idx].strip():
            idx += 1
        if idx < len(raw_lines) and raw_lines[idx].strip().startswith("#"):
            idx += 1

        in_impression = False
        impression_paras = []

        while idx < len(raw_lines):
            line = raw_lines[idx].strip()
            if not line:
                idx += 1
                continue

            if line.startswith("|") and "|" in line[1:]:
                tbl_lines = []
                while idx < len(raw_lines) and raw_lines[idx].strip().startswith("|"):
                    tbl_lines.append(raw_lines[idx].strip())
                    idx += 1
                if anchor_p is not None:
                    _insert_markdown_table(doc, anchor_p, tbl_lines, keep_with_next_all=in_impression)
                continue

            clean_heading = line.lstrip("# ").strip().strip("*").strip()
            if not clean_heading:
                idx += 1
                continue

            p = new_para()
            p.paragraph_format.space_before = Pt(3.0)
            p.paragraph_format.space_after = Pt(6.0)
            p.paragraph_format.line_spacing = 1.25

            upper = clean_heading.upper().rstrip(":") + ":"
            is_major_header = upper in SECTION_HEADERS or clean_heading.upper() in SECTION_HEADERS
            is_sub_heading = (
                not is_major_header
                and clean_heading.endswith(":")
                and len(clean_heading) <= 48
                and not clean_heading[0].isdigit()
                and ":" not in clean_heading[:-1]
            )
            is_bullet = line.startswith("- ") or line.startswith("* ")
            body_line = line[2:].strip() if is_bullet else line

            if is_major_header:
                in_impression = upper in IMPRESSION_HEADERS
                p.paragraph_format.space_before = Pt(12)
                p.paragraph_format.space_after = Pt(5)
                p.paragraph_format.keep_together = True
                p.paragraph_format.keep_with_next = True
                r = p.add_run(upper)
                r.bold = True
                r.font.name = "Arial"
                r.font.size = Pt(14.0)
            elif is_sub_heading:
                p.paragraph_format.space_before = Pt(9)
                p.paragraph_format.space_after = Pt(4)
                p.paragraph_format.keep_with_next = True
                if in_impression:
                    p.paragraph_format.keep_together = True
                r = p.add_run(clean_heading)
                r.bold = True
                r.font.name = "Arial"
                r.font.size = Pt(14.0)
            elif ":" in body_line and len(body_line.split(":", 1)[0]) <= 36 and body_line and not body_line[0].isdigit() and ("**" in body_line.split(":", 1)[0] or body_line.split(":", 1)[0].strip("* ") in ["Findings", "Impression", "Conclusion", "Note", "Clinical profile"]):
                if is_bullet:
                    p.paragraph_format.left_indent = Inches(0.25)
                    r_bul = p.add_run("• ")
                    r_bul.font.name = "Arial"
                    r_bul.font.size = Pt(12.0)
                label, rest = body_line.split(":", 1)
                r_lbl = p.add_run(label.strip("* ") + ":")
                r_lbl.bold = True
                r_lbl.font.name = "Arial"
                r_lbl.font.size = Pt(12.0)
                _add_inline_formatted_runs(p, rest, font_name="Arial", font_size=12.0)
            elif is_bullet:
                p.paragraph_format.left_indent = Inches(0.25)
                _add_inline_formatted_runs(p, "• " + body_line, font_name="Arial", font_size=12.0)
            else:
                _add_inline_formatted_runs(p, line, font_name="Arial", font_size=12.0)

            # Keep every paragraph inside IMPRESSION: together on one page; tie final scan to T1
            if in_impression:
                p.paragraph_format.keep_together = True
                p.paragraph_format.keep_with_next = True
                impression_paras.append(p)

            idx += 1

        # For non-final scans, release keep_with_next on the final IMPRESSION paragraph
        # so the scan's IMPRESSION stays intact without chaining onto the next scan's break.
        if not is_last_scan and impression_paras:
            impression_paras[-1].paragraph_format.keep_with_next = False

    if anchor_p is not None:
        _configure_spacer_paragraph(anchor_p)


def _inject_body_at_placeholder(doc: Document, body_text: str, study_title: str) -> None:
    """Insert formatted study title + clinical body before {{REPORT_BODY}}, leaving spacer."""
    _inject_scans_at_placeholder(
        doc,
        [{"study_title": study_title, "body_text": body_text}],
        page_break_between_scans=False,
    )


def _find_impression_heading_word(wdoc, limit_pos: int):
    """Locate the IMPRESSION:/CONCLUSION: paragraph before limit_pos in Word COM."""
    rng = wdoc.Range(0, limit_pos)
    paras = rng.Paragraphs
    for idx in range(paras.Count, 0, -1):
        txt = paras(idx).Range.Text.strip().upper().rstrip(":")
        if txt in ("IMPRESSION", "CONCLUSION"):
            return paras(idx)
    return None


def _measure_t1_state(wdoc, t1, imp_para) -> dict[str, Any]:
    """Measure final-page layout positions in Word COM."""
    wdoc.Repaginate()
    total_pages = int(wdoc.ComputeStatistics(2))  # wdStatisticPages

    t1_top_rng = t1.Rows(1).Range
    t1_top_rng.Collapse(1)  # wdCollapseStart
    t1_top_page = int(t1_top_rng.Information(3))  # wdActiveEndPageNumber

    last_cell = t1.Rows(t1.Rows.Count).Cells(1)
    last_p = last_cell.Range.Paragraphs(last_cell.Range.Paragraphs.Count).Range
    if last_p.End - last_p.Start >= 2:
        last_char = wdoc.Range(last_p.End - 2, last_p.End - 1)
    else:
        last_char = last_p.Duplicate
        last_char.Collapse(1)

    t1_bot_page = int(last_char.Information(3))
    t1_last_y = float(last_char.Information(6))  # wdVerticalPositionRelativeToPage

    sec = last_char.Sections(1)
    printable_bottom = float(sec.PageSetup.PageHeight) - float(sec.PageSetup.BottomMargin)

    imp_page = int(imp_para.Range.Information(3)) if imp_para is not None else t1_top_page

    return {
        "total_pages": total_pages,
        "imp_page": imp_page,
        "t1_top_page": t1_top_page,
        "t1_bot_page": t1_bot_page,
        "t1_last_y": t1_last_y,
        "printable_bottom": printable_bottom,
    }


def _align_signature_block_word_com(out_path: Path) -> bool:
    """Adjust the spacer paragraph via Word COM so T1 sits flush near the final-page bottom."""
    try:
        import pythoncom
        import win32com.client
    except ImportError:
        return False

    pythoncom.CoInitialize()
    word = None
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0

        wdoc = word.Documents.Open(
            str(out_path.resolve()),
            ReadOnly=False,
            AddToRecentFiles=False,
        )
        try:
            if wdoc.Tables.Count < 2:
                wdoc.Close(False)
                return False

            t1 = wdoc.Tables(wdoc.Tables.Count)
            pre_paras = wdoc.Range(0, t1.Range.Start).Paragraphs
            if pre_paras.Count == 0:
                wdoc.Close(False)
                return False

            spacer = pre_paras(pre_paras.Count)
            if spacer.Range.Text.strip():
                wdoc.Close(False)
                return False

            imp_para = _find_impression_heading_word(wdoc, t1.Range.Start)
            base = _measure_t1_state(wdoc, t1, imp_para)

            # Only push T1 down when IMPRESSION and T1 already share the final page cleanly
            same_final_page = (
                base["imp_page"] == base["t1_top_page"] == base["t1_bot_page"] == base["total_pages"]
            )
            if not same_final_page:
                wdoc.Close(False)
                return True

            # Leave ~16 pt from top of "Note- 3." line to bottom margin (~3-5 pt below text descent)
            target_last_y = base["printable_bottom"] - 16.0
            gap = target_last_y - base["t1_last_y"]

            if gap > 4.0:
                spacer_pf = spacer.Range.ParagraphFormat

                def fits_at(space_pt: float) -> tuple[bool, dict[str, Any]]:
                    spacer_pf.SpaceBefore = round(max(0.0, space_pt), 1)
                    st = _measure_t1_state(wdoc, t1, imp_para)
                    ok = (
                        st["total_pages"] == base["total_pages"]
                        and st["imp_page"] == base["total_pages"]
                        and st["t1_top_page"] == base["total_pages"]
                        and st["t1_bot_page"] == base["total_pages"]
                    )
                    return ok, st

                candidate = round(gap - 2.0, 1)
                ok, st = fits_at(candidate)
                if ok:
                    extra = (target_last_y - st["t1_last_y"]) - 1.5
                    if extra > 2.0:
                        ok2, _ = fits_at(candidate + extra)
                        if not ok2:
                            fits_at(candidate)
                else:
                    # Binary search down to maximum safe space that never spills T1 or IMPRESSION
                    lo, hi = 0.0, candidate
                    best = 0.0
                    for _ in range(10):
                        mid = (lo + hi) / 2.0
                        mid_ok, _ = fits_at(mid)
                        if mid_ok:
                            best = mid
                            lo = mid
                        else:
                            hi = mid
                    fits_at(best)

                wdoc.Save()
            wdoc.Close(False)
            return True
        finally:
            try:
                word.Quit(False)
            except Exception:
                pass
    except Exception as exc:
        print(f"Word COM pagination fallback (pure python-docx used): {exc}", file=sys.stderr)
        return False
    finally:
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


def build_combined_docx(
    doctor_path: Path,
    scans: list[dict[str, Any]],
    out_path: Path,
    combined_study_title: str,
    patient: dict[str, Any],
    template_path: Path = DEFAULT_TEMPLATE,
    word_layout: str = "auto",
    page_break_between_scans: bool = True,
    worksheet_path: str = "",
    learn: bool = True,
) -> None:
    """Clone base DOCX template, populate shared T0 header + multiple scan sections + unified T1.

    After saving: copies the reading worksheet (slice evidence / ledger / limitations)
    to <out_stem>_WORKSHEET.md and snapshots the exported text for the learning loop
    (scripts/learn_from_reports.py). Neither step can fail the export.
    """
    if not scans:
        raise ValueError("build_combined_docx requires at least one scan.")

    doc_cfg = json.loads(doctor_path.read_text(encoding="utf-8-sig"))
    resolved_scans: list[dict[str, str]] = []
    for idx_sc, sc in enumerate(scans, 1):
        btext = sc.get("body_text")
        if btext is None:
            raw_bpath = str(sc.get("body_path") or "").strip()
            if not raw_bpath:
                raise ValueError(f"Scan #{idx_sc} is missing both 'body_text' and 'body_path'.")
            bpath = Path(raw_bpath)
            if not bpath.is_file():
                raise FileNotFoundError(f"Scan #{idx_sc} body_path not found: {bpath}")
            btext = bpath.read_text(encoding="utf-8-sig").strip()
        resolved_scans.append(
            {
                "study_title": (sc.get("study_title") or "").strip(),
                "body_text": str(btext).strip(),
            }
        )

    if not template_path.exists():
        raise FileNotFoundError(f"Base DOCX template not found: {template_path}")

    doc = Document(template_path)
    _enforce_a4_page_size(doc)

    hospital_title = (doc_cfg.get("hospital_title") or "").strip()
    hospital_subtitle = (doc_cfg.get("hospital_subtitle") or "").strip()
    raw_cautions = doc_cfg.get("cautions") or []
    cautions_text = "\n".join(str(c).strip() for c in raw_cautions if str(c).strip())
    wet_signature_lines = int(doc_cfg.get("wet_signature_lines", 4))

    header_title = (combined_study_title or "").strip().upper()
    if not header_title:
        header_title = " + ".join(
            dict.fromkeys(s["study_title"].upper() for s in resolved_scans if s["study_title"])
        )

    replacements = {
        "{{PATIENT_NAME}}": patient.get("name") or "",
        "{{AGE_SEX}}": patient.get("age_sex") or "",
        "{{REF_BY}}": patient.get("ref_by") or "",
        "{{DATE}}": patient.get("date") or "",
        "{{UHID}}": patient.get("uhid") or "",
        "{{CLINICAL_PROFILE}}": patient.get("clinical_profile") or "",
        "{{STUDY_TITLE}}": header_title,
        "{{DOCTOR_NAME}}": doc_cfg["doctor_name"],
        "{{DESIGNATION}}": doc_cfg["designation"],
        "{{REG_NO}}": doc_cfg["reg_no"],
        "{{HOSPITAL_TITLE}}": hospital_title,
        "{{HOSPITAL_SUBTITLE}}": hospital_subtitle,
        "{{CAUTIONS}}": cautions_text,
    }
    hf_replacements = {
        **replacements,
        "{{PATIENT_NAME}}": patient.get("name") or "                ",
        "{{AGE_SEX}}": patient.get("age_sex") or "                ",
        "{{DATE}}": patient.get("date") or "            ",
    }

    _replace_all_placeholders(doc, replacements, hf_replacements, wet_signature_lines)
    if len(resolved_scans) > 1:
        _add_combined_exam_row_to_t0(doc, header_title)
    _inject_scans_at_placeholder(
        doc,
        resolved_scans,
        page_break_between_scans=page_break_between_scans if len(resolved_scans) > 1 else False,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out_path)

    mode = word_layout.lower()
    if mode in ("auto", "on"):
        used_com = _align_signature_block_word_com(out_path)
        if mode == "on" and not used_com:
            raise RuntimeError("Word COM pagination was explicitly requested (--word-layout on) but failed.")

    print(f"Saved report: {out_path}")
    _post_export_hooks(out_path, resolved_scans, header_title, worksheet_path, learn)


def _post_export_hooks(
    out_path: Path,
    resolved_scans: list[dict[str, str]],
    header_title: str,
    worksheet_path: str,
    learn: bool,
) -> None:
    """Worksheet copy + learning-loop snapshot. Never raises (export must not fail here)."""
    ws_target = ""
    if worksheet_path:
        try:
            src = Path(os.path.expandvars(worksheet_path))
            if src.is_file():
                dst = out_path.with_name(out_path.stem + "_WORKSHEET.md")
                dst.write_text(src.read_text(encoding="utf-8-sig"), encoding="utf-8")
                ws_target = str(dst)
                print(f"Saved worksheet: {dst}")
            else:
                print(f"Worksheet not found (skipped): {src}", file=sys.stderr)
        except Exception as exc:  # pragma: no cover
            print(f"Worksheet copy failed (export kept): {exc}", file=sys.stderr)
    if not learn or os.environ.get("REPORTING_NO_LEARN") == "1":
        return
    try:
        scripts_dir = str(Path(__file__).resolve().parent)
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import learn_from_reports  # type: ignore

        learn_from_reports.record_export(
            out_path,
            body_texts=[s["body_text"] for s in resolved_scans],
            worksheet_path=ws_target,
            title=header_title,
        )
        print("Learning loop: export snapshot recorded.")
    except Exception as exc:  # pragma: no cover
        print(f"Learning loop snapshot failed (export kept): {exc}", file=sys.stderr)


def build_docx(
    doctor_path: Path,
    body_path: Path,
    out_path: Path,
    study_title: str,
    patient: dict[str, Any],
    template_path: Path = DEFAULT_TEMPLATE,
    word_layout: str = "auto",
    worksheet_path: str = "",
    learn: bool = True,
) -> None:
    """Clone base DOCX template, populate fields, inject body, and run pagination pass."""
    build_combined_docx(
        doctor_path=doctor_path,
        scans=[{"study_title": study_title, "body_path": str(body_path)}],
        out_path=out_path,
        combined_study_title=study_title,
        patient=patient,
        template_path=template_path,
        word_layout=word_layout,
        page_break_between_scans=False,
        worksheet_path=worksheet_path,
        learn=learn,
    )


def _merge_patient_fields(base: dict[str, Any], extra: dict[str, Any], overwrite: bool = False) -> None:
    for k, v in extra.items():
        if v is not None and str(v).strip():
            sval = str(v).strip()
            if k == "clinical_profile" and not overwrite and str(base.get(k) or "").strip():
                existing = str(base[k]).strip()
                existing_parts = [p.strip() for p in existing.split(";") if p.strip()]
                if sval.lower() not in {p.lower() for p in existing_parts}:
                    base[k] = f"{existing}; {sval}"
            elif overwrite or not str(base.get(k) or "").strip():
                base[k] = v


def _derive_scan_title(explicit_title: str, db_meta: dict[str, str]) -> str:
    title = (explicit_title or "").strip()
    if not title:
        title = (db_meta.get("study_title") or "").strip()
    if not title and db_meta.get("part_scanned"):
        mod = normalize_modality_abbrev(db_meta.get("modality_abbrev") or "", "")
        title = f"{mod} {db_meta['part_scanned']}"
    return title


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export clean single-scan or combined multi-scan radiology report to multi-page A4 DOCX."
    )
    resolved_default_doctor = resolve_default_doctor_path()
    parser.add_argument(
        "--doctor",
        default=str(resolved_default_doctor),
        help=f"Path to doctor JSON profile (default: {resolved_default_doctor})",
    )
    parser.add_argument("--body", default="", help="Path to plain-text/MD clinical report body (single-scan mode)")
    parser.add_argument(
        "--manifest",
        default="",
        help="Path to JSON manifest for multi-scan combined DOCX export",
    )
    parser.add_argument(
        "--case-ids",
        action="append",
        default=[],
        help="Comma-separated or repeatable case IDs for combined multi-scan export",
    )
    parser.add_argument(
        "--bodies",
        action="append",
        default=[],
        help="Repeatable paths to clinical report body Markdown files (matches --case-ids / --studies)",
    )
    parser.add_argument(
        "--studies",
        action="append",
        default=[],
        help="Repeatable study titles for multi-scan export (optional if derivable from --case-ids)",
    )
    parser.add_argument(
        "--combined-study",
        default="",
        help="Optional combined examination title override for shared T0 header and running header",
    )
    parser.add_argument(
        "--page-break-between-scans",
        dest="page_break_between_scans",
        action="store_true",
        default=None,
        help="Insert a clean page break between scans in combined multi-scan DOCX (default: enabled)",
    )
    parser.add_argument(
        "--no-page-break-between-scans",
        dest="page_break_between_scans",
        action="store_false",
        help="Keep scans flowing continuously without page breaks between scans (overrides manifest)",
    )
    parser.add_argument(
        "--out",
        default="",
        help="Optional output .docx path or directory. When omitted, auto-names in --auto-dir.",
    )
    parser.add_argument(
        "--auto-dir",
        default=str(DEFAULT_DRAFTS_DIR),
        help=f"Directory for auto-named drafts when --out is omitted (default: {DEFAULT_DRAFTS_DIR})",
    )
    parser.add_argument(
        "--study",
        default="",
        help="Study title (e.g. 'MRI BRAIN (PLAIN)'). Optional if derivable from --case-id.",
    )
    parser.add_argument("--case-id", default="", help="Case ID in local SQLite cases.db to auto-fill patient identifiers")
    parser.add_argument(
        "--db",
        default=str(DEFAULT_DB),
        help=f"Path to SQLite cases database (default: {DEFAULT_DB})",
    )
    parser.add_argument("--patient-json", default="{}", help="Optional local-only JSON string for patient fields")
    parser.add_argument("--patient-file", default="", help="Optional path to local-only JSON file for patient fields")
    parser.add_argument(
        "--template",
        default=str(DEFAULT_TEMPLATE),
        help=f"Path to base .docx template (default: {DEFAULT_TEMPLATE})",
    )
    parser.add_argument(
        "--word-layout",
        choices=("auto", "on", "off"),
        default="auto",
        help="Word COM final-page bottom-alignment pass (default: auto with pure-python-docx fallback)",
    )
    parser.add_argument(
        "--worksheet",
        default="",
        help="Reading worksheet (slice evidence, normal-proof ledger, limitations); copied next to the DOCX as <name>_WORKSHEET.md",
    )
    parser.add_argument(
        "--no-learn",
        action="store_true",
        help="Skip the learning-loop snapshot (default: every export is snapshotted for scripts/learn_from_reports.py)",
    )
    args = parser.parse_args()

    db_path = Path(args.db)
    cli_patient = (
        json.loads(Path(args.patient_file).read_text(encoding="utf-8-sig"))
        if args.patient_file
        else json.loads(args.patient_json)
    )

    is_multi_mode = bool(args.manifest or args.bodies or args.case_ids)

    if not is_multi_mode:
        if not args.body:
            parser.error("--body is required (or use --manifest / --bodies for multi-scan export).")

        patient_data: dict[str, Any] = {}
        if args.case_id:
            patient_data.update(load_patient_from_db(db_path, args.case_id))
        _merge_patient_fields(patient_data, cli_patient, overwrite=True)

        study_title = _derive_scan_title(args.study, patient_data)
        if not study_title:
            parser.error("--study is required unless --case-id provides study_title/part_scanned.")

        out_path = resolve_output_path(args.out, Path(args.auto_dir), patient_data, study_title)

        build_docx(
            doctor_path=Path(args.doctor),
            body_path=Path(args.body),
            out_path=out_path,
            study_title=study_title,
            patient=patient_data,
            template_path=Path(args.template),
            word_layout=args.word_layout,
            worksheet_path=args.worksheet,
            learn=not args.no_learn,
        )
        return

    # Multi-scan combined DOCX mode (--manifest or --bodies/--case-ids/--studies)
    patient_data = {}
    scans_spec: list[dict[str, Any]] = []
    combined_title = (args.combined_study or "").strip()
    page_break = True if args.page_break_between_scans is None else bool(args.page_break_between_scans)

    if args.manifest:
        manifest_path = Path(args.manifest).resolve()
        mdata = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        if not combined_title:
            combined_title = str(mdata.get("combined_study_title") or "").strip()
        if args.page_break_between_scans is None and "page_break_between_scans" in mdata:
            page_break = bool(mdata["page_break_between_scans"])
        for entry in mdata.get("scans") or []:
            cid = str(entry.get("case_id") or "").strip()
            db_meta = load_patient_from_db(db_path, cid) if cid else {}
            if db_meta:
                _merge_patient_fields(patient_data, db_meta, overwrite=False)
            title = _derive_scan_title(str(entry.get("study_title") or ""), db_meta)
            if not title:
                parser.error(f"Manifest scan entry missing study_title (case_id={cid!r}).")
            raw_bpath = str(entry.get("body_path") or "").strip()
            if raw_bpath:
                bp = Path(raw_bpath)
                if not bp.is_absolute():
                    bp = (manifest_path.parent / bp).resolve()
                resolved_bpath = str(bp)
            else:
                resolved_bpath = ""
            scans_spec.append(
                {
                    "case_id": cid,
                    "study_title": title,
                    "body_path": resolved_bpath,
                    "body_text": entry.get("body_text"),
                    "part_scanned": entry.get("part_scanned") or db_meta.get("part_scanned") or "",
                    "modality_abbrev": entry.get("modality_abbrev") or db_meta.get("modality_abbrev") or "",
                }
            )
        if isinstance(mdata.get("patient"), dict):
            _merge_patient_fields(patient_data, mdata["patient"], overwrite=True)
    else:
        flat_cids: list[str] = []
        for raw_cid in args.case_ids:
            for part in raw_cid.split(","):
                p = part.strip()
                if p:
                    flat_cids.append(p)
        bodies = list(args.bodies)
        studies = list(args.studies)
        if not bodies:
            parser.error("--bodies is required when using --case-ids without --manifest.")
        if flat_cids and len(flat_cids) != len(bodies):
            parser.error(f"--case-ids count ({len(flat_cids)}) must match --bodies count ({len(bodies)}).")
        if studies and len(studies) != len(bodies):
            parser.error(f"--studies count ({len(studies)}) must match --bodies count ({len(bodies)}).")

        for idx, bpath in enumerate(bodies):
            cid = flat_cids[idx] if idx < len(flat_cids) else ""
            db_meta = load_patient_from_db(db_path, cid) if cid else {}
            if db_meta:
                _merge_patient_fields(patient_data, db_meta, overwrite=False)
            explicit_title = studies[idx] if idx < len(studies) else ""
            title = _derive_scan_title(explicit_title, db_meta)
            if not title:
                parser.error(f"Scan #{idx + 1} missing study title (provide --studies or --case-ids).")
            scans_spec.append(
                {
                    "case_id": cid,
                    "study_title": title,
                    "body_path": bpath,
                    "part_scanned": db_meta.get("part_scanned") or "",
                    "modality_abbrev": db_meta.get("modality_abbrev") or "",
                }
            )

    _merge_patient_fields(patient_data, cli_patient, overwrite=True)

    if not scans_spec:
        parser.error("No scans provided for export.")

    if not combined_title:
        combined_title = " + ".join(
            dict.fromkeys(s["study_title"].upper() for s in scans_spec if s.get("study_title"))
        )

    if len(scans_spec) == 1:
        out_path = resolve_output_path(args.out, Path(args.auto_dir), patient_data, scans_spec[0]["study_title"])
    else:
        out_path = resolve_combined_output_path(args.out, Path(args.auto_dir), patient_data, scans_spec)

    build_combined_docx(
        doctor_path=Path(args.doctor),
        scans=scans_spec,
        out_path=out_path,
        combined_study_title=combined_title,
        patient=patient_data,
        template_path=Path(args.template),
        word_layout=args.word_layout,
        page_break_between_scans=page_break,
        worksheet_path=args.worksheet,
        learn=not args.no_learn,
    )


if __name__ == "__main__":
    main()
