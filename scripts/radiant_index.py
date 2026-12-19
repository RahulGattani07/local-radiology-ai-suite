"""Read-only RadiAnt DICOM indexer, multi-region case splitter, and local case matcher.

Strictly READ-ONLY against /path/to/user\\OneDrive\\Documents\\RadiAntDB\\RadiAnt.rdvdata\\storage.
Never touches RadiAnt.rdvdb and never renames, moves, edits, deletes, or locks any RadiAnt file.
Stores local-only patient identifiers in <REPORTING_ROOT>\\state\\cases.db for local lookup
and export_report.py --case-id auto-fill while keeping `queue --json` strictly zero-PHI.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pydicom
from pydicom.errors import InvalidDicomError

DEFAULT_CONFIG_PATH = Path(r"<REPORTING_ROOT>\config\machine.json")
DEFAULT_STORAGE_DIR = Path.home() / "OneDrive" / "Documents" / "RadiAntDB" / "RadiAnt.rdvdata" / "storage"
DEFAULT_DICOM_ARCHIVE_DIR = Path(r"<DICOM_ARCHIVE_DIR>")
DEFAULT_ARCHIVE_DAYS = 14
DATED_FOLDER_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
YEAR_LABEL_RE = re.compile(r"(?<!\d)(20\d{2})(?!\d)")
ZIP_CACHE_DIRNAME = "agy_rad_zip_cache"
DEFAULT_DB_PATH = Path(r"<REPORTING_ROOT>\state\cases.db")
DEFAULT_TEMPLATES_DIR = Path(r"<REPORTING_ROOT>\templates")
REPO_ROOT = Path(r"<REPORTING_ROOT>").resolve()


def _load_machine_paths(config_path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """Load optional path overrides from portable config/machine.json."""
    if not config_path.exists():
        return {}
    try:
        data = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    if isinstance(data, dict) and isinstance(data.get("paths"), dict):
        return data["paths"]
    return {}

# Windows OneDrive Files On-Demand / offline placeholder flags:
# FILE_ATTRIBUTE_OFFLINE (0x1000) | FILE_ATTRIBUTE_RECALL_ON_OPEN (0x40000) | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS (0x400000)
CLOUD_PLACEHOLDER_MASK = 0x1000 | 0x40000 | 0x400000
DEFAULT_STABILITY_SEC = 180

# Strict tag allowlist passed to pydicom.dcmread(..., stop_before_pixels=True, specific_tags=...)
INDEX_TAGS = [
    "StudyInstanceUID",
    "SeriesInstanceUID",
    "SOPInstanceUID",
    "SeriesNumber",
    "InstanceNumber",
    "Modality",
    "StudyDate",
    "StudyTime",
    "StudyDescription",
    "BodyPartExamined",
    "SeriesDescription",
    "ProtocolName",
    "PatientName",
    "PatientID",
    "PatientAge",
    "PatientSex",
    "PatientBirthDate",
    "ReferringPhysicianName",
    "ImageType",
    "Rows",
    "Columns",
    "SliceThickness",
    "SpacingBetweenSlices",
    "ReasonForStudy",
    "RequestedProcedureDescription",
    "AdmittingDiagnosesDescription",
    "PatientComments",
]

MODALITY_TO_ABBREV = {
    "MR": "MRI",
    "CT": "CT",
    "CR": "XR",
    "DX": "XR",
    "US": "USG",
    "MG": "MG",
}

ABBREV_TO_TEMPLATE_DIR = {
    "MRI": "mri",
    "CT": "ct",
    "USG": "usg",
    "XR": "xray",
}

ABBREV_TO_SKILL = {
    "MRI": "mri-neuro-screening",
    "CT": "ct-regional-screening",
    "USG": "usg-regional-screening",
    "XR": "xray-regional-screening",
}

GENERIC_PATIENT_IDS = {
    "",
    "0",
    "NA",
    "N/A",
    "NONE",
    "NULL",
    "NIL",
    "UNKNOWN",
    "UNK",
    "TEST",
    "DUMMY",
    "TEMP",
    "NOID",
    "-",
    ".",
}

SALUTATION_TOKENS = {
    "MR",
    "MRS",
    "MS",
    "MISS",
    "MASTER",
    "MSTR",
    "DR",
    "SH",
    "SHRI",
    "SMT",
    "KM",
    "KUMARI",
    "BABY",
    "B/O",
    "BO",
    "SO",
    "S/O",
    "WO",
    "W/O",
    "DO",
    "D/O",
}

LOCALIZER_RE = re.compile(
    r"(^cal[\s_\-]|"
    r"\b(loc|localizer|scout|topo|topogram|surview|calibration|asset[\s_\-]*cal|"
    r"scano|scanogram|3[\-\s]?pl|3[\-\s]?plane|smartprep|bolus[\s_\-]?track|"
    r"tracker|monitoring|dose[\s_\-]*(?:report|info|summary)|patient[\s_\-]*protocol|"
    r"exam[\s_\-]*summary|screen[\s_\-]*save|pasted[\s_\-]*images)\b)",
    re.IGNORECASE,
)

# Noise tokens stripped when deriving clean PascalCase part_scanned from raw descriptions
EXAM_NOISE_RE = re.compile(
    r"\b(?:e\+\d+|mri|mr|ct|usg|xr|x[\-\s]?ray|scan|of|plain|with|without|study|protocol|rsh|rghs|adapter|fast|routine)\b",
    re.IGNORECASE,
)

FOCAL_SYMPTOM_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ptosis", re.compile(r"\bptosis\b", re.IGNORECASE)),
    ("diplopia", re.compile(r"\bdiplopia\b", re.IGNORECASE)),
    ("cranial_nerve_palsy", re.compile(r"\b(cn\s*(?:iii|iv|v|vi|vii|viii|3|4|5|6|7|8)?\s*palsy|cranial\s*nerve|ophthalmoplegia|facial\s*palsy|bell'?s|trigeminal)\b", re.IGNORECASE)),
    ("trauma", re.compile(r"\b(trauma|rta|road\s*traffic|injury|fracture|fall)\b", re.IGNORECASE)),
    ("instability", re.compile(r"\b(instability|dislocation|subluxation)\b", re.IGNORECASE)),
    ("radiculopathy", re.compile(r"\b(radiculopathy|sciatica|radiating\s*pain)\b", re.IGNORECASE)),
    ("weakness", re.compile(r"\b(weakness|hemiparesis|paraparesis|quadriparesis|monoparesis|foot\s*drop)\b", re.IGNORECASE)),
    ("myelopathy", re.compile(r"\b(myelopathy|cord\s*compression)\b", re.IGNORECASE)),
    ("numbness", re.compile(r"\b(numbness|paresthesia|paraesthesia|tingling)\b", re.IGNORECASE)),
    ("vision_loss", re.compile(r"\b(vision\s*loss|visual\s*loss|diminution\s*of\s*vision|hemianopia|scotoma)\b", re.IGNORECASE)),
    ("seizure", re.compile(r"\b(seizure|seizures|epilepsy|convulsion)\b", re.IGNORECASE)),
    ("vertigo", re.compile(r"\b(vertigo|ataxia|gait\s*imbalance)\b", re.IGNORECASE)),
    ("hearing_loss", re.compile(r"\b(hearing\s*loss|snhl|tinnitus)\b", re.IGNORECASE)),
    ("post_op", re.compile(r"\b(post[\s\-]?op(?:erative)?|craniotomy|follow[\s\-]?up\s*(?:tumor|meningioma|resection))\b", re.IGNORECASE)),
)


def extract_focal_symptoms(clinical_profile: str, study_description: str = "") -> list[str]:
    """Extract standardized zero-PHI focal symptom tags from local clinical_profile/study_description."""
    combined = f"{clinical_profile or ''} {study_description or ''}".strip()
    if not combined:
        return []
    found: list[str] = []
    for label, pat in FOCAL_SYMPTOM_PATTERNS:
        if pat.search(combined):
            found.append(label)
    return found


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _today_yyyymmdd() -> str:
    return datetime.now().strftime("%Y%m%d")


def _safe_str(val: Any) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _safe_int(val: Any) -> int | None:
    if val is None:
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _is_generic_pid(pid: str) -> bool:
    cleaned = pid.strip().upper()
    if cleaned in GENERIC_PATIENT_IDS:
        return True
    if cleaned and set(cleaned) <= {"0", "-", "."}:
        return True
    return False


def _strip_salutation_tokens(tokens: list[str]) -> list[str]:
    out = list(tokens)
    while out and out[0].strip(".,").upper() in SALUTATION_TOKENS:
        out.pop(0)
    return out


def parse_patient_name(raw_name: str) -> tuple[str, str, str]:
    """Return (clean_title_name, patient_filename_base, patient_name_norm)."""
    raw = _safe_str(raw_name)
    if not raw:
        return "", "", ""

    if "^" in raw:
        # DICOM PN: Family^Given^Middle^Prefix^Suffix
        parts = [p.strip() for p in raw.split("^")]
        family = parts[0] if len(parts) > 0 else ""
        given = parts[1] if len(parts) > 1 else ""
        middle = parts[2] if len(parts) > 2 else ""

        fam_toks = _strip_salutation_tokens([t for t in re.split(r"[\s.,]+", family) if t])
        giv_toks = _strip_salutation_tokens([t for t in re.split(r"[\s.,]+", given) if t])
        mid_toks = _strip_salutation_tokens([t for t in re.split(r"[\s.,]+", middle) if t])

        # Handle clinics that enter MR^FIRST^LAST instead of LAST^FIRST
        if not fam_toks and (giv_toks or mid_toks):
            ordered_toks = giv_toks + mid_toks
        else:
            ordered_toks = giv_toks + mid_toks + fam_toks
    else:
        raw_toks = [t for t in re.split(r"[\s.,]+", raw) if t]
        ordered_toks = _strip_salutation_tokens(raw_toks)

    if not ordered_toks:
        ordered_toks = [t for t in re.split(r"[\s^.,]+", raw) if t]

    clean_tokens = [re.sub(r"[^A-Za-z0-9]", "", t) for t in ordered_toks]
    clean_tokens = [t for t in clean_tokens if t]
    if not clean_tokens:
        return "", "", ""

    clean_name = " ".join(t.capitalize() for t in clean_tokens)
    filename_base = "_".join(t.capitalize() for t in clean_tokens)
    filename_base = re.sub(r'[<>:"/\\|?*]+', "_", filename_base).strip("_")
    name_norm = " ".join(sorted(t.lower() for t in clean_tokens))
    return clean_name, filename_base, name_norm


def parse_referring_physician(raw_ref: str) -> str:
    """Convert DICOM ReferringPhysicianName to clean Title Case."""
    raw = _safe_str(raw_ref)
    if not raw:
        return ""
    if "^" in raw:
        parts = [p.strip() for p in raw.split("^")]
        family = parts[0] if len(parts) > 0 else ""
        given = parts[1] if len(parts) > 1 else ""
        middle = parts[2] if len(parts) > 2 else ""
        prefix = parts[3] if len(parts) > 3 else ""
        toks = [t for t in [prefix, given, middle, family] if t]
        joined = " ".join(toks)
    else:
        joined = raw
    words = [w.strip(", ") for w in re.split(r"\s+", joined) if w.strip(", ")]
    if not words:
        return ""
    formatted = []
    for w in words:
        wu = w.rstrip(".").upper()
        if wu == "DR":
            formatted.append("Dr.")
        else:
            formatted.append(w.capitalize())
    return " ".join(formatted)


def format_study_date(raw_date: str) -> tuple[str, str]:
    """Return (display_dd_mm_yyyy, raw_yyyymmdd)."""
    cleaned = re.sub(r"[^0-9]", "", _safe_str(raw_date))
    if len(cleaned) >= 8:
        raw8 = cleaned[:8]
        try:
            dt = datetime.strptime(raw8, "%Y%m%d")
            return dt.strftime("%d-%m-%Y"), raw8
        except ValueError:
            return "", raw8
    return "", cleaned


def _parse_yyyymmdd(raw_date: str) -> date | None:
    cleaned = re.sub(r"[^0-9]", "", _safe_str(raw_date))
    if len(cleaned) < 8:
        return None
    try:
        return datetime.strptime(cleaned[:8], "%Y%m%d").date()
    except ValueError:
        return None


def compute_age_sex(
    raw_age: str,
    raw_sex: str,
    raw_dob: str,
    raw_study_date: str,
) -> tuple[str, float | None, str]:
    """Return (age_sex_display e.g. '45 Y / M', age_years, normalized_sex)."""
    sex = _safe_str(raw_sex).upper()[:1]
    if sex not in {"M", "F", "O"}:
        sex = ""

    age_str = ""
    age_years: float | None = None

    m = re.match(r"^0*(\d+)\s*([YMWD])?$", _safe_str(raw_age).upper())
    if m:
        num = int(m.group(1))
        unit = m.group(2) or "Y"
        if num > 0:
            age_str = f"{num} {unit}"
            if unit == "Y":
                age_years = float(num)
            elif unit == "M":
                age_years = round(num / 12.0, 2)
            elif unit == "W":
                age_years = round(num / 52.0, 2)
            else:
                age_years = round(num / 365.25, 2)

    if not age_str:
        dob_dt = _parse_yyyymmdd(raw_dob)
        ref_dt = _parse_yyyymmdd(raw_study_date) or date.today()
        if dob_dt and ref_dt and ref_dt >= dob_dt:
            days = (ref_dt - dob_dt).days
            years = ref_dt.year - dob_dt.year - ((ref_dt.month, ref_dt.day) < (dob_dt.month, dob_dt.day))
            if years >= 1:
                age_str = f"{years} Y"
                age_years = float(years)
            elif days >= 30:
                months = max(1, days // 30)
                age_str = f"{months} M"
                age_years = round(months / 12.0, 2)
            else:
                age_str = f"{days} D"
                age_years = round(days / 365.25, 2)

    if age_str and sex:
        display = f"{age_str} / {sex}"
    elif age_str:
        display = age_str
    elif sex:
        display = sex
    else:
        display = ""

    return display, age_years, sex


def _clean_typo_text(text: str) -> str:
    t = text.upper()
    t = re.sub(r"\bSPIEN\b", "SPINE", t)
    t = re.sub(r"\bL\s*S\b", "LS", t)
    t = re.sub(r"\bC\s+SPINE\b", "CERVICAL SPINE", t)
    t = re.sub(r"\bD\s+SPINE\b", "DORSAL SPINE", t)
    t = re.sub(r"\bLS\s+SPINE\b", "LUMBAR SPINE", t)
    t = re.sub(r"\bDL\s+SPINE\b", "DORSOLUMBAR SPINE", t)
    t = re.sub(r"\bCD\s+SPINE\b", "CERVICODORSAL SPINE", t)
    return t


def _extract_laterality(text: str) -> str:
    u = text.upper()
    has_rt = bool(re.search(r"\b(RT|RIGHT)\b", u))
    has_lt = bool(re.search(r"\b(LT|LEFT)\b", u))
    has_bi = bool(re.search(r"\b(BILAT|BILATERAL|BOTH)\b", u))
    if has_bi or (has_rt and has_lt):
        return "Bilateral"
    if has_rt:
        return "Rt"
    if has_lt:
        return "Lt"
    return ""


def _is_localizer_series(series_desc: str, image_type: str, rows: int | None, cols: int | None) -> bool:
    if "LOCALIZER" in image_type.upper() or "SCOUT" in image_type.upper():
        return True
    if LOCALIZER_RE.search(series_desc):
        return True
    if rows and cols and rows <= 64 and cols <= 64:
        if not re.search(r"\b(DWI|ADC|DTI|ASL|PERF|SWI|MRS)\b", series_desc, re.IGNORECASE):
            return True
    return False


def _classify_series_region(
    modality_abbrev: str,
    series_desc: str,
    protocol_name: str,
    body_part: str,
    study_desc: str,
) -> tuple[str, str]:
    """Return (region_bucket, laterality) for a single series.

    Prioritizes explicit series-level signals (`series_desc`, `protocol_name`),
    then `study_desc`, and only uses `body_part` when neither specifies a region
    (preventing GE scanner stray BodyPartExamined tags like CSPINE on LS Spine
    Myelography/TOP-MID-BOT stations from causing false splits).
    """
    ser_prot_txt = _clean_typo_text(f"{series_desc} {protocol_name}")
    study_txt = _clean_typo_text(study_desc)
    bp_txt = _clean_typo_text(body_part)
    lat = _extract_laterality(ser_prot_txt) or _extract_laterality(study_txt)

    def match_text(txt: str) -> str:
        if not txt.strip():
            return ""
        # Whole-spine multi-station slabs (TOP/MID/BOT) must match WSS before C/L spine keywords
        if re.search(r"\bSAG\s+T2\s+(?:TOP|MID|BOT)\b", txt):
            return "spine_wss_signal"

        # Specific MSK joints first
        if re.search(r"\bSHOULDER\b", txt):
            return "shoulder"
        if re.search(r"\bELBOW\b", txt):
            return "elbow"
        if re.search(r"\b(WRIST|HAND|SCAPHOID|TFCC)\b", txt):
            return "wrist"
        if re.search(r"\bKNEE\b", txt):
            return "knee"
        if re.search(r"\b(ANKLE|FOOT|CALCANE|ACHILLES)\b", txt):
            return "ankle"
        if re.search(r"\b(THIGH|FEMUR)\b", txt):
            return "thigh"
        if re.search(r"\b(HIP|HIPS)\b", txt):
            return "hips"

        # Spine & Sacrum/SIJ
        if re.search(r"\b(SI\s*JOINT|SIJ|SACRO[\s\-]?ILIAC)\b", txt):
            return "si_joints"
        if re.search(r"\b(SACROCOCCYGEAL|SACRUM|COCCYX|PILONIDAL)\b", txt):
            return "sacrococcygeal"
        if re.search(r"\b(CERVICODORSAL|C[\-\s]?D\s*SPINE)\b", txt):
            return "spine_cervicodorsal"
        if re.search(r"\b(DORSOLUMBAR|D[\-\s]?L\s*SPINE)\b", txt):
            return "spine_dorsolumbar"
        if re.search(r"\b(CERVICAL|CSPINE|C[\-\s]?SPINE)\b", txt):
            return "spine_cervical"
        if re.search(r"\b(DORSAL|THORACIC|TSPINE|DSPINE)\b", txt):
            return "spine_dorsal"
        if re.search(r"\b(LUMBAR|LUMBOSACRAL|LSPINE|LS\s*SPINE)\b", txt):
            return "spine_lumbar"
        if re.search(r"\b(WSS|WHOLE\s*SPINE)\b", txt):
            return "spine_wss_signal"

        # Chest / Body / Pelvis (checked before generic DWI/brain keywords so abdominal/pelvic DWI never splits into brain_head)
        if re.search(r"\b(CHEST|THORAX|LUNG|HRCT|CTPA|MEDIAST)\b", txt):
            return "chest"
        if re.search(r"\b(KUB|UROGRAM|CTU|RENAL\s+STONE)\b", txt):
            return "kub"
        if re.search(r"\b(FISTUL|PERIANAL)\b", txt):
            return "fistulogram"
        if re.search(r"\b(PROSTATE|MPMRI)\b", txt):
            return "prostate"
        if re.search(r"\b(MRCP|CHOLANG|ABDOM|LIVER|PANCREA|SPLEEN)\b", txt):
            return "abdomen"
        if re.search(r"\b(PELVIS|UTERUS|OVAR|GYN|OBSTET|OBS)\b", txt):
            return "pelvis"

        # Neuro / Head & Neck
        if re.search(r"\b(ORBIT|OPTIC)\b", txt):
            return "brain_head"
        if re.search(r"\b(PITUITARY|SELLA)\b", txt):
            return "brain_head"
        if re.search(r"\b(PNS|SINUS|TEMPORAL|MASTOID)\b", txt) and modality_abbrev == "CT":
            return "pns_temporal"
        if re.search(r"\bNECK\s+ANGIO\b", txt):
            return "brain_head"
        if re.search(r"\b(NECK|LARYNX|PAROTID|THYROID|PHARYNX|FACE|FACIAL)\b", txt) and not re.search(r"\b(BRAIN|HEAD|MRA|ANGIO)\b", txt):
            return "neck"
        if re.search(
            r"\b(BRAIN|HEAD|CRAN|FLAIR|SWI|MRV|VENO|MRA|TOF|COW|MRS|SPECTRO|SEIZURE|EPILEPSY|HIPPOCAMP|CPA|IAC|TRIGEMINAL|TRICKS)\b",
            txt,
        ):
            return "brain_head"

        return ""

    # 1) SeriesDescription + ProtocolName first
    region = match_text(ser_prot_txt)
    # 2) Fallback to StudyDescription (if not multi-region)
    if not region:
        region = match_text(study_txt)
    # 3) Fallback to BodyPartExamined only if still unresolved
    if not region:
        region = match_text(bp_txt)

    if region == "spine_wss_signal":
        # Attach WSS slabs to cervical or lumbar if the study/protocol specifies one
        if re.search(r"\b(CERVICAL|CSPINE)\b", f"{ser_prot_txt} {study_txt}"):
            region = "spine_cervical"
        elif re.search(r"\b(LUMBAR|LSPINE|LS\s*SPINE|LUMBOSACRAL)\b", f"{ser_prot_txt} {study_txt}"):
            region = "spine_lumbar"
        else:
            region = "spine_whole"

    if not region and bp_txt == "SPINE":
        region = "spine_lumbar"
    if not region and bp_txt == "HEAD":
        region = "brain_head"
    if not region and bp_txt == "EXTREMITY":
        region = match_text(study_txt) or "extremity"

    if not region:
        region = "general"

    if region in {"shoulder", "elbow", "wrist", "knee", "ankle", "thigh"} and lat in {"Rt", "Lt"}:
        bucket = f"{region}_{lat.lower()}"
    else:
        bucket = region

    return bucket, lat


def _read_template_title(template_path: Path) -> str:
    try:
        for line in template_path.read_text(encoding="utf-8-sig").splitlines():
            s = line.strip()
            if s.startswith("#"):
                return s.lstrip("#").strip().upper()
    except OSError:
        pass
    return ""


def _resolve_template_and_part(
    modality_abbrev: str,
    region_bucket: str,
    laterality: str,
    series_list: list[dict[str, Any]],
    study_desc: str,
    body_part: str,
    patient_sex: str,
    templates_dir: Path,
) -> tuple[str, str, str, str]:
    """Return (part_scanned_pascal, study_title, template_path_str, screening_skill)."""
    combined_ser = _clean_typo_text(
        " ".join(
            f"{s['series_description']} {s['protocol_name']} {s['body_part_examined']}"
            for s in series_list
        )
    )
    study_clean = _clean_typo_text(study_desc)
    all_text = f"{study_clean} {combined_ser}".strip()

    mod_dir = templates_dir / ABBREV_TO_TEMPLATE_DIR.get(modality_abbrev, modality_abbrev.lower())
    template_file = ""
    part_scanned = ""
    study_title = ""
    skill = ABBREV_TO_SKILL.get(modality_abbrev, "key-slice-triage")

    base_region = region_bucket
    if region_bucket.endswith("_rt"):
        base_region = region_bucket[:-3]
        laterality = laterality or "Rt"
    elif region_bucket.endswith("_lt"):
        base_region = region_bucket[:-3]
        laterality = laterality or "Lt"

    if modality_abbrev == "MRI":
        if base_region == "brain_head":
            skill = "mri-neuro-screening"
            has_neck_angio = bool(re.search(r"\bNECK\s+ANGIO\b", all_text)) or (
                re.search(r"\bMRA\b", all_text) and re.search(r"\bNECK\b", all_text)
            )
            has_mra = bool(re.search(r"\b(MRA|TOF|COW|ANGIO)\b", all_text))
            has_mrv = bool(re.search(r"\b(MRV|VENO|VENOGRAM|INHANCE)\b", all_text))
            has_mrs = bool(re.search(r"\b(MRS|SPECTRO)\b", all_text))
            has_seizure = bool(re.search(r"\b(SEIZURE|EPILEPSY)\b", all_text))
            has_pit = bool(re.search(r"\b(PITUITARY|SELLA)\b", all_text))
            has_orbit = bool(re.search(r"\b(ORBIT|OPTIC)\b", all_text))
            has_cpa = bool(re.search(r"\b(CPA|IAC|CP\s*ANGLE|TRIGEMINAL)\b", all_text))
            has_contrast = bool(re.search(r"(\bGD\b|\bGAD\b|\bCONTRAST\b|\+\s*C\b|\bTRICKS\b)", all_text))
            has_screen = bool(re.search(r"\b(SCREEN|SCREENING)\b", study_clean)) or (
                re.search(r"\bBRAIN\s+S\b", study_clean) and not has_mra and not has_mrv
            )

            if has_pit:
                template_file, part_scanned = "mri_pituitary.md", "Pituitary"
            elif has_orbit:
                template_file, part_scanned = "mri_orbits.md", "Orbits"
            elif has_neck_angio:
                template_file, part_scanned = "mri_brain_neck_angiography.md", "BrainNeckMRA"
            elif has_mrv:
                template_file, part_scanned = "mri_brain_mr_venography.md", "BrainMRV"
            elif has_mra:
                template_file, part_scanned = "mri_brain_mr_angiography.md", "BrainMRA"
            elif has_mrs:
                template_file, part_scanned = "mri_brain_spectroscopy.md", "BrainMRS"
            elif has_seizure:
                template_file, part_scanned = "mri_brain_seizure_protocol.md", "BrainSeizure"
            elif has_cpa:
                template_file, part_scanned = "mri_brain_cp_angle_iac.md", "BrainCpaIac"
            elif has_contrast:
                template_file, part_scanned = "mri_brain_contrast.md", "BrainContrast"
            elif has_screen:
                template_file, part_scanned = "mri_brain_screening.md", "BrainScreening"
            else:
                template_file, part_scanned = "mri_brain_plain.md", "Brain"

        elif base_region == "neck":
            skill = "mri-neuro-screening"
            template_file, part_scanned = "mri_neck.md", "Neck"

        elif base_region.startswith("spine_") or base_region in {"si_joints", "sacrococcygeal"}:
            skill = "mri-spine-screening"
            has_wss = bool(re.search(r"\b(WSS|WHOLE\s*SPINE|SAG\s+T2\s+(?:TOP|MID|BOT))\b", all_text))
            if base_region == "si_joints":
                template_file, part_scanned = "mri_si_joints.md", "SIJoints"
            elif base_region == "sacrococcygeal":
                template_file, part_scanned = "mri_sacrococcygeal.md", "Sacrococcygeal"
            elif base_region == "spine_cervicodorsal":
                template_file, part_scanned = "mri_cervicodorsal_spine.md", "CervicodorsalSpine"
            elif base_region == "spine_dorsolumbar":
                template_file, part_scanned = "mri_dorsolumbar_spine.md", "DorsolumbarSpine"
            elif base_region == "spine_cervical":
                if has_wss:
                    template_file, part_scanned = "mri_cervical_with_whole_spine_screening.md", "CervicalSpineWSS"
                else:
                    template_file, part_scanned = "mri_cervical_spine.md", "CervicalSpine"
            elif base_region == "spine_dorsal":
                template_file, part_scanned = "mri_dorsal_spine.md", "DorsalSpine"
            elif base_region == "spine_lumbar":
                if has_wss:
                    template_file, part_scanned = "mri_lumbar_with_whole_spine_screening.md", "LumbarSpineWSS"
                else:
                    template_file, part_scanned = "mri_lumbar_spine.md", "LumbarSpine"
            else:
                template_file, part_scanned = "mri_whole_spine_screening.md", "WholeSpineScreening"

        elif base_region in {"abdomen", "pelvis", "prostate", "fistulogram"}:
            skill = "mri-body-pelvis-screening"
            if base_region == "fistulogram":
                template_file, part_scanned = "mri_fistulogram.md", "Fistulogram"
            elif base_region == "prostate":
                template_file, part_scanned = "mri_prostate.md", "Prostate"
            elif base_region == "pelvis" or (patient_sex == "F" and "PELVIS" in all_text):
                template_file, part_scanned = "mri_pelvis_female.md", "PelvisFemale"
            elif re.search(r"\b(MRCP|CHOLANG)\b", all_text):
                template_file, part_scanned = "mri_mrcp.md", "MRCP"
            else:
                template_file, part_scanned = "mri_abdomen.md", "Abdomen"

        elif base_region in {"shoulder", "elbow", "wrist", "hips", "knee", "ankle", "thigh"}:
            skill = "mri-msk-screening"
            lat_prefix = laterality if laterality in {"Rt", "Lt"} else ""
            if base_region == "shoulder":
                template_file, part_scanned = "mri_shoulder.md", f"{lat_prefix}Shoulder"
            elif base_region == "elbow":
                template_file, part_scanned = "mri_elbow.md", f"{lat_prefix}Elbow"
            elif base_region == "wrist":
                template_file, part_scanned = "mri_wrist.md", f"{lat_prefix}Wrist"
            elif base_region == "hips":
                if re.search(r"\bSCREEN", all_text):
                    template_file, part_scanned = "mri_both_hips_screening.md", "BothHipsScreening"
                else:
                    template_file, part_scanned = "mri_pelvis_both_hips.md", "PelvisBothHips"
            elif base_region == "knee":
                template_file, part_scanned = "mri_knee.md", f"{lat_prefix}Knee"
            elif base_region == "ankle":
                template_file, part_scanned = "mri_ankle_leg.md", f"{lat_prefix}Ankle"
            elif base_region == "thigh":
                template_file, part_scanned = "mri_thigh.md", f"{lat_prefix}Thigh"

    # Fallback part_scanned for CT/USG/XR or unmatched MRI
    if not part_scanned:
        part_map = {
            "brain_head": "Brain",
            "pns_temporal": "PnsTemporalBone",
            "neck": "Neck",
            "chest": "Chest",
            "abdomen": "Abdomen",
            "kub": "KUB",
            "pelvis": "Pelvis",
            "spine_cervical": "CervicalSpine",
            "spine_dorsal": "DorsalSpine",
            "spine_lumbar": "LumbarSpine",
            "spine_whole": "WholeSpine",
            "shoulder": f"{laterality}Shoulder" if laterality in {"Rt", "Lt"} else "Shoulder",
            "knee": f"{laterality}Knee" if laterality in {"Rt", "Lt"} else "Knee",
            "ankle": f"{laterality}Ankle" if laterality in {"Rt", "Lt"} else "Ankle",
            "wrist": f"{laterality}Wrist" if laterality in {"Rt", "Lt"} else "Wrist",
            "elbow": f"{laterality}Elbow" if laterality in {"Rt", "Lt"} else "Elbow",
            "hips": "PelvisHips",
        }
        part_scanned = part_map.get(base_region, "")
        if modality_abbrev == "CT" and base_region == "chest":
            if "CTPA" in all_text or "PULMONARY" in all_text:
                part_scanned = "CTPA"
            elif "HRCT" in all_text:
                part_scanned = "HrctChest"

    if not part_scanned:
        # Derive clean PascalCase from StudyDescription -> BodyPartExamined -> SeriesDescription
        raw_src = study_clean or _clean_typo_text(body_part) or (series_list[0]["series_description"] if series_list else "")
        cleaned = EXAM_NOISE_RE.sub(" ", raw_src)
        toks = [re.sub(r"[^A-Za-z0-9]", "", t) for t in cleaned.split()]
        toks = [t for t in toks if t]
        part_scanned = "".join(t.capitalize() for t in toks) or "Study"

    # Match template file if present in <REPORTING_ROOT>\templates\<mod>\
    tpath_str = ""
    if template_file and (mod_dir / template_file).exists():
        tpath = mod_dir / template_file
        tpath_str = str(tpath)
        study_title = _read_template_title(tpath)
    elif mod_dir.exists():
        # Dynamic scan for newly added templates in ct/usg/xray/mri
        slug = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", part_scanned).lower()
        for cand in sorted(mod_dir.glob("*.md")):
            if slug and slug in cand.stem.lower():
                tpath_str = str(cand)
                study_title = _read_template_title(cand)
                break

    if not study_title:
        spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", part_scanned).upper()
        study_title = f"{modality_abbrev} {spaced}".strip()

    return part_scanned, study_title, tpath_str, skill


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS indexed_files (
            file_path TEXT PRIMARY KEY,
            file_size INTEGER NOT NULL,
            file_mtime REAL NOT NULL,
            file_attrs INTEGER NOT NULL DEFAULT 0,
            is_local INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'ok',
            study_uid TEXT NOT NULL DEFAULT '',
            series_uid TEXT NOT NULL DEFAULT '',
            series_number INTEGER,
            instance_number INTEGER,
            modality TEXT NOT NULL DEFAULT '',
            sop_uid TEXT NOT NULL DEFAULT '',
            indexed_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_files_study ON indexed_files(study_uid);
        CREATE INDEX IF NOT EXISTS idx_files_series ON indexed_files(series_uid);

        CREATE TABLE IF NOT EXISTS studies (
            study_uid TEXT PRIMARY KEY,
            modality TEXT NOT NULL,
            modality_abbrev TEXT NOT NULL,
            study_date_raw TEXT NOT NULL DEFAULT '',
            study_time_raw TEXT NOT NULL DEFAULT '',
            date TEXT NOT NULL DEFAULT '',
            study_description TEXT NOT NULL DEFAULT '',
            body_part_examined TEXT NOT NULL DEFAULT '',
            name TEXT NOT NULL DEFAULT '',
            name_raw TEXT NOT NULL DEFAULT '',
            patient_name_norm TEXT NOT NULL DEFAULT '',
            patient_filename_base TEXT NOT NULL DEFAULT '',
            uhid TEXT NOT NULL DEFAULT '',
            age_sex TEXT NOT NULL DEFAULT '',
            patient_age_years REAL,
            patient_sex TEXT NOT NULL DEFAULT '',
            patient_birth_date TEXT NOT NULL DEFAULT '',
            ref_by TEXT NOT NULL DEFAULT '',
            clinical_profile TEXT NOT NULL DEFAULT '',
            max_file_mtime REAL NOT NULL DEFAULT 0,
            file_count INTEGER NOT NULL DEFAULT 0,
            series_count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_studies_date ON studies(study_date_raw);
        CREATE INDEX IF NOT EXISTS idx_studies_uhid ON studies(uhid);
        CREATE INDEX IF NOT EXISTS idx_studies_name_norm ON studies(patient_name_norm);

        CREATE TABLE IF NOT EXISTS series (
            series_uid TEXT PRIMARY KEY,
            study_uid TEXT NOT NULL,
            series_number INTEGER,
            series_description TEXT NOT NULL DEFAULT '',
            protocol_name TEXT NOT NULL DEFAULT '',
            body_part_examined TEXT NOT NULL DEFAULT '',
            modality TEXT NOT NULL DEFAULT '',
            image_type TEXT NOT NULL DEFAULT '',
            rows INTEGER,
            columns INTEGER,
            slice_thickness REAL,
            spacing_between_slices REAL,
            file_count INTEGER NOT NULL DEFAULT 0,
            max_file_mtime REAL NOT NULL DEFAULT 0,
            is_localizer INTEGER NOT NULL DEFAULT 0,
            region_bucket TEXT NOT NULL DEFAULT '',
            case_id TEXT NOT NULL DEFAULT ''
        );

        CREATE INDEX IF NOT EXISTS idx_series_study ON series(study_uid);
        CREATE INDEX IF NOT EXISTS idx_series_case ON series(case_id);

        CREATE TABLE IF NOT EXISTS cases (
            case_id TEXT PRIMARY KEY,
            study_uid TEXT NOT NULL,
            region_bucket TEXT NOT NULL,
            modality_abbrev TEXT NOT NULL,
            part_scanned TEXT NOT NULL,
            study_title TEXT NOT NULL DEFAULT '',
            template_path TEXT NOT NULL DEFAULT '',
            screening_skill TEXT NOT NULL DEFAULT '',
            name TEXT NOT NULL DEFAULT '',
            name_raw TEXT NOT NULL DEFAULT '',
            patient_name_norm TEXT NOT NULL DEFAULT '',
            patient_filename_base TEXT NOT NULL DEFAULT '',
            uhid TEXT NOT NULL DEFAULT '',
            age_sex TEXT NOT NULL DEFAULT '',
            patient_sex TEXT NOT NULL DEFAULT '',
            patient_birth_date TEXT NOT NULL DEFAULT '',
            patient_age_years REAL,
            ref_by TEXT NOT NULL DEFAULT '',
            date TEXT NOT NULL DEFAULT '',
            study_date_raw TEXT NOT NULL DEFAULT '',
            clinical_profile TEXT NOT NULL DEFAULT '',
            series_count INTEGER NOT NULL DEFAULT 0,
            diagnostic_series_count INTEGER NOT NULL DEFAULT 0,
            file_count INTEGER NOT NULL DEFAULT 0,
            series_uids_json TEXT NOT NULL DEFAULT '[]',
            reported_series_json TEXT NOT NULL DEFAULT '[]',
            max_file_mtime REAL NOT NULL DEFAULT 0,
            has_priors INTEGER NOT NULL DEFAULT 0,
            prior_match_type TEXT NOT NULL DEFAULT 'none',
            prior_verify_flag TEXT NOT NULL DEFAULT '',
            prior_case_ids_json TEXT NOT NULL DEFAULT '[]',
            prior_summary TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'queued',
            requeued_count INTEGER NOT NULL DEFAULT 0,
            draft_path TEXT NOT NULL DEFAULT '',
            dispatched_conversation_id TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_cases_status_date ON cases(status, study_date_raw);
        CREATE INDEX IF NOT EXISTS idx_cases_study ON cases(study_uid);
        CREATE INDEX IF NOT EXISTS idx_cases_uhid ON cases(uhid);
        CREATE INDEX IF NOT EXISTS idx_cases_name_norm ON cases(patient_name_norm);
        """
    )
    cols = {r[1] for r in conn.execute("PRAGMA table_info(indexed_files)").fetchall()}
    if "sop_uid" not in cols:
        conn.execute("ALTER TABLE indexed_files ADD COLUMN sop_uid TEXT NOT NULL DEFAULT ''")
    conn.commit()


def _entry_recent_mtime(entry: os.DirEntry[str]) -> float:
    """Return max mtime of a directory and its immediate subdirectories."""
    try:
        best = float(entry.stat(follow_symlinks=False).st_mtime)
    except OSError:
        best = 0.0
    try:
        with os.scandir(entry.path) as it:
            for child in it:
                try:
                    if child.is_dir(follow_symlinks=False):
                        mt = float(child.stat(follow_symlinks=False).st_mtime)
                        if mt > best:
                            best = mt
                except OSError:
                    continue
    except OSError:
        pass
    return best


def _resolve_recent_dated_dirs(
    archive_root: Path,
    max_age_days: int = DEFAULT_ARCHIVE_DAYS,
    ref_date: date | None = None,
) -> tuple[list[Path], list[Path]]:
    """Return (scan_dirs, zip_search_dirs) inside current/future year-labelled folders under <DICOM_ARCHIVE_DIR>.

    Descends into year-labelled containers (e.g. `2026`, `2026\\2026`, `MRI 2026`) where year >= cutoff_date.year,
    collecting recent DD.MM.YYYY folders and directly-exported case folders while skipping older years (e.g. 2025).
    """
    if not archive_root.exists():
        return [], []
    anchor = ref_date or date.today()
    cutoff_date = anchor - timedelta(days=max_age_days)
    cutoff_ts = time.time() - (max_age_days * 86400)
    matched: list[Path] = []
    zip_containers: list[Path] = []

    def _walk(cur: Path, depth: int) -> None:
        if depth > 3:
            return
        try:
            with os.scandir(cur) as it:
                entries = sorted(
                    (e for e in it if e.is_dir(follow_symlinks=False)),
                    key=lambda e: e.name,
                )
        except OSError:
            return
        for entry in entries:
            m = DATED_FOLDER_RE.match(entry.name)
            if m:
                day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
                try:
                    fdate = date(year, month, day)
                except ValueError:
                    fdate = None
                mtime = _entry_recent_mtime(entry)
                if (fdate is not None and fdate >= cutoff_date) or (fdate is None and mtime >= cutoff_ts):
                    p = Path(entry.path)
                    matched.append(p)
                    zip_containers.append(p)
                continue

            ym = YEAR_LABEL_RE.search(entry.name)
            if ym:
                yr = int(ym.group(1))
                if yr >= cutoff_date.year:
                    zip_containers.append(Path(entry.path))
                    _walk(Path(entry.path), depth + 1)
                continue

            if depth >= 1:
                mtime = _entry_recent_mtime(entry)
                if mtime >= cutoff_ts:
                    matched.append(Path(entry.path))

    _walk(archive_root, 0)
    return matched, zip_containers


def _has_dcm_files(folder: Path) -> bool:
    """Return True if folder exists and contains at least one .dcm file."""
    if not folder.is_dir():
        return False
    for _ in _iter_dcm_entries(folder):
        return True
    return False


def _resolve_zip_fallback_dirs(
    zip_containers: list[Path],
    max_age_days: int = DEFAULT_ARCHIVE_DAYS,
    use_zip_fallback: bool = True,
) -> tuple[list[Path], dict[str, int]]:
    """Skip .zip archives whenever a matching case folder exists; extract to %TEMP% ONLY if necessary."""
    cutoff_ts = time.time() - (max_age_days * 86400)
    cache_root = Path(tempfile.gettempdir()) / ZIP_CACHE_DIRNAME
    active_cache_dirs: list[Path] = []
    active_cache_names: set[str] = set()
    stats = {
        "zip_skipped_with_folder": 0,
        "zip_skipped_no_folder": 0,
        "zip_fallback_extracted": 0,
    }

    seen_zips: set[str] = set()
    for container in zip_containers:
        if not container.is_dir():
            continue
        try:
            with os.scandir(container) as it:
                zip_entries = sorted(
                    (
                        e
                        for e in it
                        if e.is_file(follow_symlinks=False) and e.name.lower().endswith(".zip")
                    ),
                    key=lambda e: e.name,
                )
        except OSError:
            continue

        for zentry in zip_entries:
            zpath = Path(zentry.path)
            zkey = str(zpath).lower()
            if zkey in seen_zips:
                continue
            seen_zips.add(zkey)

            try:
                st = zentry.stat(follow_symlinks=False)
            except OSError:
                continue
            if float(st.st_mtime) < cutoff_ts:
                continue

            sibling_folder = zpath.with_suffix("")
            if _has_dcm_files(sibling_folder):
                stats["zip_skipped_with_folder"] += 1
                continue

            if not use_zip_fallback:
                stats["zip_skipped_no_folder"] += 1
                continue

            cache_key = hashlib.sha1(
                f"{zkey}|{st.st_size}|{st.st_mtime:.3f}".encode("utf-8")
            ).hexdigest()[:14]
            target_dir = cache_root / cache_key
            active_cache_names.add(cache_key)

            if _has_dcm_files(target_dir):
                active_cache_dirs.append(target_dir)
                continue

            try:
                with zipfile.ZipFile(zpath, "r") as zf:
                    dcm_members = [
                        info
                        for info in zf.infolist()
                        if not info.is_dir() and info.filename.lower().endswith(".dcm")
                    ]
                    if not dcm_members:
                        continue
                    target_dir.mkdir(parents=True, exist_ok=True)
                    resolved_target = target_dir.resolve()
                    for idx, info in enumerate(dcm_members, 1):
                        safe_name = Path(info.filename).name
                        if not safe_name:
                            continue
                        dst = (target_dir / f"{idx:05d}_{safe_name}").resolve()
                        if resolved_target not in dst.parents:
                            continue
                        with zf.open(info, "r") as src_fh, open(dst, "wb") as dst_fh:
                            shutil.copyfileobj(src_fh, dst_fh)
                if _has_dcm_files(target_dir):
                    active_cache_dirs.append(target_dir)
                    stats["zip_fallback_extracted"] += 1
            except (OSError, zipfile.BadZipFile):
                continue

    # Prune stale zip cache directories no longer active
    if cache_root.is_dir():
        try:
            for child in cache_root.iterdir():
                if child.is_dir() and child.name not in active_cache_names:
                    try:
                        if (time.time() - child.stat().st_mtime) > (max_age_days * 86400):
                            shutil.rmtree(child, ignore_errors=True)
                    except OSError:
                        pass
        except OSError:
            pass

    return active_cache_dirs, stats


def _resolve_default_sources(
    today_override: str | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    include_radiant_override: bool | None = None,
    use_zip_fallback_override: bool | None = None,
) -> tuple[list[Path], dict[str, Any]]:
    """Resolve active DICOM source directories and source/zip metadata from machine.json."""
    paths_cfg = _load_machine_paths(config_path)
    raw_storage = str(paths_cfg.get("radiant_storage_dir") or "").strip()
    storage_dir = Path(os.path.expandvars(raw_storage)) if raw_storage else DEFAULT_STORAGE_DIR
    raw_archive = str(paths_cfg.get("dicom_archive_dir") or "").strip()
    archive_dir = Path(os.path.expandvars(raw_archive)) if raw_archive else DEFAULT_DICOM_ARCHIVE_DIR
    try:
        archive_days = int(paths_cfg.get("dicom_archive_days", DEFAULT_ARCHIVE_DAYS))
    except (TypeError, ValueError):
        archive_days = DEFAULT_ARCHIVE_DAYS

    if include_radiant_override is not None:
        include_radiant = include_radiant_override
    else:
        include_radiant = bool(paths_cfg.get("include_radiant_storage", False))

    if use_zip_fallback_override is not None:
        use_zip_fallback = use_zip_fallback_override
    else:
        use_zip_fallback = bool(paths_cfg.get("use_zip_fallback", True))

    dirs: list[Path] = []
    if include_radiant and storage_dir.exists():
        dirs.append(storage_dir)

    ref_date = _parse_yyyymmdd(today_override) if today_override else None
    archive_dirs, zip_containers = _resolve_recent_dated_dirs(
        archive_dir,
        max_age_days=archive_days,
        ref_date=ref_date,
    )
    dirs.extend(archive_dirs)

    zip_dirs, zip_stats = _resolve_zip_fallback_dirs(
        zip_containers,
        max_age_days=archive_days,
        use_zip_fallback=use_zip_fallback,
    )
    dirs.extend(zip_dirs)

    if not dirs and include_radiant:
        dirs = [storage_dir]

    meta = {
        "include_radiant_storage": include_radiant,
        "radiant_storage_dir": str(storage_dir),
        "dicom_archive_dir": str(archive_dir),
        "dicom_archive_days": archive_days,
        "use_zip_fallback": use_zip_fallback,
        "source_dirs": [str(d) for d in dirs],
        **zip_stats,
    }
    return dirs, meta


def _default_storage_dirs(
    today_override: str | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
) -> list[Path]:
    """Return configured active DICOM directories."""
    dirs, _ = _resolve_default_sources(today_override=today_override, config_path=config_path)
    return dirs


def _fetch_series_file_paths(conn: sqlite3.Connection, ser_uids: list[str]) -> list[str]:
    """Return ordered local DICOM paths for series_uids, deduplicating identical SOPInstanceUIDs."""
    if not ser_uids:
        return []
    ph = ",".join("?" for _ in ser_uids)
    rows = conn.execute(
        f"""
        SELECT file_path, sop_uid
        FROM indexed_files
        WHERE series_uid IN ({ph}) AND status = 'ok' AND is_local = 1
        ORDER BY series_number ASC, instance_number ASC, file_path ASC
        """,
        ser_uids,
    ).fetchall()
    seen_sops: set[str] = set()
    out: list[str] = []
    for row in rows:
        fpath = row[0]
        sop = (row[1] or "").strip()
        if sop:
            if sop in seen_sops:
                continue
            seen_sops.add(sop)
        out.append(fpath)
    return out


def _iter_dcm_entries(storage_dir: Path):
    """Fast recursive os.scandir generator yielding DirEntry for .dcm files."""
    stack = [str(storage_dir)]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False) and entry.name.lower().endswith(".dcm"):
                            yield entry
                    except OSError:
                        continue
        except OSError:
            continue


def _read_dicom_metadata_readonly(file_path: str) -> pydicom.Dataset | None:
    """Strictly read-only metadata parse using stop_before_pixels=True and specific_tags."""
    try:
        return pydicom.dcmread(file_path, stop_before_pixels=True, specific_tags=INDEX_TAGS)
    except InvalidDicomError:
        try:
            ds = pydicom.dcmread(file_path, stop_before_pixels=True, force=True, specific_tags=INDEX_TAGS)
            if _safe_str(ds.get("StudyInstanceUID")) and _safe_str(ds.get("Modality")):
                return ds
            return None
        except Exception:
            return None
    except OSError:
        return None


def _make_case_id(study_date_raw: str, study_uid: str, region_bucket: str) -> str:
    uid_hash = hashlib.sha1(study_uid.encode("utf-8")).hexdigest()[:8]
    date_part = study_date_raw[:8] if len(study_date_raw) >= 8 else "nodate"
    slug = re.sub(r"[^a-z0-9_]+", "_", region_bucket.lower()).strip("_") or "study"
    return f"{date_part}_{uid_hash}_{slug}"


def _recompute_priors(conn: sqlite3.Connection) -> None:
    """Compute two-tier prior matches across all cases in cases.db."""
    rows = conn.execute(
        """
        SELECT c.case_id, c.study_uid, c.study_date_raw, c.part_scanned, c.modality_abbrev,
               c.uhid, c.patient_name_norm, c.patient_sex, c.patient_birth_date, c.patient_age_years,
               s.study_time_raw
        FROM cases c
        JOIN studies s ON s.study_uid = c.study_uid
        ORDER BY c.study_date_raw DESC, s.study_time_raw DESC
        """
    ).fetchall()

    by_pid: dict[str, list[sqlite3.Row]] = defaultdict(list)
    by_name: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for r in rows:
        pid = _safe_str(r["uhid"]).upper()
        if not _is_generic_pid(pid):
            by_pid[pid].append(r)
        nm = _safe_str(r["patient_name_norm"])
        if nm:
            by_name[nm].append(r)

    updates: list[tuple[int, str, str, str, str, str]] = []
    case_label_by_id = {
        r["case_id"]: f"{r['date'] or r['study_date_raw']} {r['part_scanned']} {r['modality_abbrev']}"
        for r in conn.execute("SELECT case_id, date, study_date_raw, part_scanned, modality_abbrev FROM cases").fetchall()
    }
    for r in rows:
        cid = r["case_id"]
        suid = r["study_uid"]
        sdate = r["study_date_raw"] or ""
        stime = r["study_time_raw"] or ""
        pid = _safe_str(r["uhid"]).upper()
        nm = _safe_str(r["patient_name_norm"])
        sex = _safe_str(r["patient_sex"])
        dob = _safe_str(r["patient_birth_date"])
        age = r["patient_age_years"]

        def is_prior(cand: sqlite3.Row) -> bool:
            if cand["study_uid"] == suid:
                return False
            cdate = cand["study_date_raw"] or ""
            ctime = cand["study_time_raw"] or ""
            if sdate and cdate:
                if cdate < sdate:
                    return True
                if cdate == sdate and ctime and stime and ctime < stime:
                    return True
                return False
            return bool(cdate)

        # Tier 1: Exact non-generic PatientID match
        exact_matches: list[str] = []
        if not _is_generic_pid(pid):
            for cand in by_pid.get(pid, []):
                if is_prior(cand):
                    exact_matches.append(cand["case_id"])

        if exact_matches:
            labels = ", ".join(case_label_by_id.get(x, x) for x in exact_matches[:3])
            summary = f"{len(exact_matches)} exact-ID prior(s): {labels}"
            updates.append((1, "exact_id", "", json.dumps(exact_matches), summary, cid))
            continue

        # Tier 2: Normalized PatientName + matching Sex/DOB (or Age +-2 yrs)
        name_matches: list[str] = []
        if nm:
            for cand in by_name.get(nm, []):
                if not is_prior(cand):
                    continue
                csex = _safe_str(cand["patient_sex"])
                cdob = _safe_str(cand["patient_birth_date"])
                cage = cand["patient_age_years"]

                if sex and csex and sex != csex:
                    continue

                dob_match = bool(dob and cdob and dob == cdob)
                age_match = False
                if age is not None and cage is not None:
                    year_gap = 0.0
                    if len(sdate) >= 4 and len(cand["study_date_raw"] or "") >= 4:
                        try:
                            year_gap = float(int(sdate[:4]) - int(cand["study_date_raw"][:4]))
                        except ValueError:
                            year_gap = 0.0
                    if abs(age - cage) <= 2.0 or abs((age - cage) - year_gap) <= 2.0:
                        age_match = True

                # Require Sex/DOB or Age +-2 yrs agreement when available
                if dob and cdob and not dob_match:
                    continue
                if dob_match or age_match or (sex and csex and sex == csex and age is None and cage is None):
                    name_matches.append(cand["case_id"])

        if name_matches:
            labels = ", ".join(case_label_by_id.get(x, x) for x in name_matches[:3])
            summary = f"possible prior - verify ({len(name_matches)}): {labels}"
            updates.append((1, "name_verify", "possible prior - verify", json.dumps(name_matches), summary, cid))
        else:
            updates.append((0, "none", "", "[]", "", cid))

    conn.executemany(
        """
        UPDATE cases
        SET has_priors = ?, prior_match_type = ?, prior_verify_flag = ?, prior_case_ids_json = ?, prior_summary = ?
        WHERE case_id = ?
        """,
        updates,
    )


def sync_index(
    storage_dir: Path | list[Path] | None,
    db_path: Path,
    templates_dir: Path,
    today_override: str | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    include_radiant_override: bool | None = None,
    use_zip_fallback_override: bool | None = None,
) -> dict[str, Any]:
    """Incrementally index exported 2026 case folders under <DICOM_ARCHIVE_DIR> (and optional RadiAntDB) into cases.db."""
    t0 = time.perf_counter()
    source_meta: dict[str, Any] = {}
    if storage_dir is None:
        storage_dirs, source_meta = _resolve_default_sources(
            today_override=today_override,
            config_path=config_path,
            include_radiant_override=include_radiant_override,
            use_zip_fallback_override=use_zip_fallback_override,
        )
    elif isinstance(storage_dir, list):
        storage_dirs = storage_dir
    else:
        storage_dirs = [storage_dir]

    existing_dirs = [d for d in storage_dirs if d.exists()]
    if not existing_dirs and storage_dir is not None:
        raise FileNotFoundError(f"No DICOM storage directories found: {storage_dirs}")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    init_db(conn)

    now_iso = _now_iso()
    today_raw = today_override or _today_yyyymmdd()

    # Preload cached file stats for O(1) incremental comparison
    cached: dict[str, tuple[int, float, int, str, str, str]] = {}
    for r in conn.execute(
        "SELECT file_path, file_size, file_mtime, is_local, status, study_uid, series_uid FROM indexed_files"
    ):
        cached[r["file_path"]] = (
            r["file_size"],
            r["file_mtime"],
            r["is_local"],
            r["status"],
            r["study_uid"],
            r["series_uid"],
        )

    seen_paths: set[str] = set()
    affected_studies: set[str] = set()
    new_or_updated_studies_meta: dict[str, dict[str, Any]] = {}
    series_meta: dict[str, dict[str, Any]] = {}
    file_upserts: list[tuple[Any, ...]] = []

    stats = {
        "scanned_files": 0,
        "cached_skipped": 0,
        "cloud_placeholders": 0,
        "parsed_files": 0,
        "invalid_dicom": 0,
        "removed_files": 0,
        "affected_studies": 0,
        "total_studies": 0,
        "total_cases": 0,
        "requeued_cases": 0,
    }

    for sdir in existing_dirs:
        for entry in _iter_dcm_entries(sdir):
            fpath = entry.path
            seen_paths.add(fpath)
            stats["scanned_files"] += 1

            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue

            fsize = int(st.st_size)
            fmtime = float(st.st_mtime)
            fattrs = int(getattr(st, "st_file_attributes", 0))
            is_local = 0 if (fattrs & CLOUD_PLACEHOLDER_MASK) else 1

            prev = cached.get(fpath)
            if prev is not None:
                p_size, p_mtime, p_local, p_status, p_suid, p_seruid = prev
                if p_size == fsize and abs(p_mtime - fmtime) < 1e-5 and p_local == is_local:
                    stats["cached_skipped"] += 1
                    if p_local == 0:
                        stats["cloud_placeholders"] += 1
                    continue
                if p_suid:
                    affected_studies.add(p_suid)

            if is_local == 0:
                stats["cloud_placeholders"] += 1
                file_upserts.append((fpath, fsize, fmtime, fattrs, 0, "cloud_placeholder", "", "", None, None, "", "", now_iso))
                continue

            ds = _read_dicom_metadata_readonly(fpath)
            if ds is None:
                stats["invalid_dicom"] += 1
                file_upserts.append((fpath, fsize, fmtime, fattrs, 1, "invalid_dicom", "", "", None, None, "", "", now_iso))
                continue

            suid = _safe_str(ds.get("StudyInstanceUID"))
            seruid = _safe_str(ds.get("SeriesInstanceUID"))
            sopuid = _safe_str(ds.get("SOPInstanceUID"))
            mod = _safe_str(ds.get("Modality")).upper()
            if not suid or not seruid or not mod:
                stats["invalid_dicom"] += 1
                file_upserts.append((fpath, fsize, fmtime, fattrs, 1, "invalid_dicom", suid, seruid, None, None, mod, sopuid, now_iso))
                continue

            snum = _safe_int(ds.get("SeriesNumber"))
            inum = _safe_int(ds.get("InstanceNumber"))
            stats["parsed_files"] += 1
            affected_studies.add(suid)

            file_upserts.append((fpath, fsize, fmtime, fattrs, 1, "ok", suid, seruid, snum, inum, mod, sopuid, now_iso))

            if suid not in new_or_updated_studies_meta:
                new_or_updated_studies_meta[suid] = {
                    "modality": mod,
                    "study_date": _safe_str(ds.get("StudyDate")),
                    "study_time": _safe_str(ds.get("StudyTime")),
                    "study_description": _safe_str(ds.get("StudyDescription")),
                    "body_part": _safe_str(ds.get("BodyPartExamined")),
                    "patient_name": _safe_str(ds.get("PatientName")),
                    "patient_id": _safe_str(ds.get("PatientID")),
                    "patient_age": _safe_str(ds.get("PatientAge")),
                    "patient_sex": _safe_str(ds.get("PatientSex")),
                    "patient_birth_date": _safe_str(ds.get("PatientBirthDate")),
                    "ref_by": _safe_str(ds.get("ReferringPhysicianName")),
                }

            if seruid not in series_meta:
                img_type = " ".join(str(x) for x in (ds.get("ImageType") or []))
                series_meta[seruid] = {
                    "study_uid": suid,
                    "series_number": snum,
                    "series_description": _safe_str(ds.get("SeriesDescription")),
                    "protocol_name": _safe_str(ds.get("ProtocolName")),
                    "body_part_examined": _safe_str(ds.get("BodyPartExamined")),
                    "modality": mod,
                    "image_type": img_type,
                    "rows": _safe_int(ds.get("Rows")),
                    "columns": _safe_int(ds.get("Columns")),
                    "slice_thickness": _safe_float(ds.get("SliceThickness")),
                    "spacing_between_slices": _safe_float(ds.get("SpacingBetweenSlices")),
                }

    # Handle deleted files from active storage roots (plus disabled RadiAntDB / stale zip cache rows)
    storage_prefixes = [
        str(d) if str(d).endswith(os.sep) else str(d) + os.sep
        for d in existing_dirs
    ]
    prune_prefixes = list(storage_prefixes)
    if storage_dir is None:
        if not source_meta.get("include_radiant_storage") and source_meta.get("radiant_storage_dir"):
            rdir = str(source_meta["radiant_storage_dir"])
            prune_prefixes.append(rdir if rdir.endswith(os.sep) else rdir + os.sep)
        zip_cache_prefix = str(Path(tempfile.gettempdir()) / ZIP_CACHE_DIRNAME) + os.sep
        prune_prefixes.append(zip_cache_prefix)

    deleted_paths: list[tuple[str]] = []
    for old_path, (_, _, _, _, old_suid, _) in cached.items():
        if any(old_path.startswith(pfx) for pfx in prune_prefixes) and old_path not in seen_paths:
            deleted_paths.append((old_path,))
            if old_suid:
                affected_studies.add(old_suid)

    stats["removed_files"] = len(deleted_paths)
    stats["affected_studies"] = len(affected_studies)

    with conn:
        if file_upserts:
            conn.executemany(
                """
                INSERT INTO indexed_files (
                    file_path, file_size, file_mtime, file_attrs, is_local, status,
                    study_uid, series_uid, series_number, instance_number, modality, sop_uid, indexed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(file_path) DO UPDATE SET
                    file_size=excluded.file_size,
                    file_mtime=excluded.file_mtime,
                    file_attrs=excluded.file_attrs,
                    is_local=excluded.is_local,
                    status=excluded.status,
                    study_uid=excluded.study_uid,
                    series_uid=excluded.series_uid,
                    series_number=excluded.series_number,
                    instance_number=excluded.instance_number,
                    modality=excluded.modality,
                    sop_uid=excluded.sop_uid,
                    indexed_at=excluded.indexed_at
                """,
                file_upserts,
            )

        if deleted_paths:
            conn.executemany("DELETE FROM indexed_files WHERE file_path = ?", deleted_paths)

        # Update metadata for newly seen or updated studies & series
        for suid in affected_studies:
            agg_rows = conn.execute(
                """
                SELECT series_uid, COUNT(*) AS cnt, MAX(file_mtime) AS max_mt,
                       MIN(series_number) AS sn, MAX(modality) AS mod
                FROM indexed_files
                WHERE study_uid = ? AND status = 'ok' AND is_local = 1
                GROUP BY series_uid
                """,
                (suid,),
            ).fetchall()

            if not agg_rows:
                conn.execute("DELETE FROM series WHERE study_uid = ?", (suid,))
                conn.execute("DELETE FROM cases WHERE study_uid = ?", (suid,))
                conn.execute("DELETE FROM studies WHERE study_uid = ?", (suid,))
                continue

            existing_study = conn.execute("SELECT * FROM studies WHERE study_uid = ?", (suid,)).fetchone()
            meta = new_or_updated_studies_meta.get(suid)
            if meta is not None:
                mod = meta["modality"]
                mod_abbrev = MODALITY_TO_ABBREV.get(mod, mod)
                disp_date, raw_date = format_study_date(meta["study_date"])
                raw_time = meta["study_time"]
                study_desc = meta["study_description"]
                body_part = meta["body_part"]
                name_raw = meta["patient_name"]
                clean_name, fname_base, name_norm = parse_patient_name(name_raw)
                uhid = meta["patient_id"]
                age_sex, age_years, sex = compute_age_sex(
                    meta["patient_age"], meta["patient_sex"], meta["patient_birth_date"], raw_date
                )
                dob = meta["patient_birth_date"]
                ref_by = parse_referring_physician(meta["ref_by"])
                clinical_profile = existing_study["clinical_profile"] if existing_study else ""
            elif existing_study is not None:
                mod = existing_study["modality"]
                mod_abbrev = existing_study["modality_abbrev"]
                disp_date = existing_study["date"]
                raw_date = existing_study["study_date_raw"]
                raw_time = existing_study["study_time_raw"]
                study_desc = existing_study["study_description"]
                body_part = existing_study["body_part_examined"]
                name_raw = existing_study["name_raw"]
                clean_name = existing_study["name"]
                fname_base = existing_study["patient_filename_base"]
                name_norm = existing_study["patient_name_norm"]
                uhid = existing_study["uhid"]
                age_sex = existing_study["age_sex"]
                age_years = existing_study["patient_age_years"]
                sex = existing_study["patient_sex"]
                dob = existing_study["patient_birth_date"]
                ref_by = existing_study["ref_by"]
                clinical_profile = existing_study["clinical_profile"]
            else:
                continue

            study_max_mtime = max(float(r["max_mt"]) for r in agg_rows)
            study_file_count = sum(int(r["cnt"]) for r in agg_rows)
            study_series_count = len(agg_rows)

            conn.execute(
                """
                INSERT INTO studies (
                    study_uid, modality, modality_abbrev, study_date_raw, study_time_raw, date,
                    study_description, body_part_examined, name, name_raw, patient_name_norm,
                    patient_filename_base, uhid, age_sex, patient_age_years, patient_sex,
                    patient_birth_date, ref_by, clinical_profile, max_file_mtime, file_count,
                    series_count, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(study_uid) DO UPDATE SET
                    modality=excluded.modality,
                    modality_abbrev=excluded.modality_abbrev,
                    study_date_raw=excluded.study_date_raw,
                    study_time_raw=excluded.study_time_raw,
                    date=excluded.date,
                    study_description=excluded.study_description,
                    body_part_examined=excluded.body_part_examined,
                    name=excluded.name,
                    name_raw=excluded.name_raw,
                    patient_name_norm=excluded.patient_name_norm,
                    patient_filename_base=excluded.patient_filename_base,
                    uhid=excluded.uhid,
                    age_sex=excluded.age_sex,
                    patient_age_years=excluded.patient_age_years,
                    patient_sex=excluded.patient_sex,
                    patient_birth_date=excluded.patient_birth_date,
                    ref_by=excluded.ref_by,
                    max_file_mtime=excluded.max_file_mtime,
                    file_count=excluded.file_count,
                    series_count=excluded.series_count,
                    updated_at=excluded.updated_at
                """,
                (
                    suid, mod, mod_abbrev, raw_date, raw_time, disp_date,
                    study_desc, body_part, clean_name, name_raw, name_norm,
                    fname_base, uhid, age_sex, age_years, sex,
                    dob, ref_by, clinical_profile, study_max_mtime, study_file_count,
                    study_series_count, now_iso,
                ),
            )

            # Build complete series info list for this study
            existing_series_rows = {
                sr["series_uid"]: dict(sr)
                for sr in conn.execute("SELECT * FROM series WHERE study_uid = ?", (suid,)).fetchall()
            }
            active_series: list[dict[str, Any]] = []
            for r in agg_rows:
                seruid = r["series_uid"]
                sm = series_meta.get(seruid) or existing_series_rows.get(seruid) or {}
                sdesc = _safe_str(sm.get("series_description"))
                pname = _safe_str(sm.get("protocol_name"))
                sbp = _safe_str(sm.get("body_part_examined")) or body_part
                itype = _safe_str(sm.get("image_type"))
                rows_px = _safe_int(sm.get("rows"))
                cols_px = _safe_int(sm.get("columns"))
                is_loc = 1 if _is_localizer_series(sdesc, itype, rows_px, cols_px) else 0
                bucket, lat = _classify_series_region(mod_abbrev, sdesc, pname, sbp, study_desc)

                active_series.append(
                    {
                        "series_uid": seruid,
                        "study_uid": suid,
                        "series_number": _safe_int(sm.get("series_number")) if sm.get("series_number") is not None else r["sn"],
                        "series_description": sdesc,
                        "protocol_name": pname,
                        "body_part_examined": sbp,
                        "modality": _safe_str(sm.get("modality")) or mod,
                        "image_type": itype,
                        "rows": rows_px,
                        "columns": cols_px,
                        "slice_thickness": _safe_float(sm.get("slice_thickness")),
                        "spacing_between_slices": _safe_float(sm.get("spacing_between_slices")),
                        "file_count": int(r["cnt"]),
                        "max_file_mtime": float(r["max_mt"]),
                        "is_localizer": is_loc,
                        "region_bucket": bucket,
                        "laterality": lat,
                    }
                )

            # Consolidate diagnostic buckets so localizers never spawn a separate report unit
            diag_buckets = {s["region_bucket"] for s in active_series if not s["is_localizer"]}
            if not diag_buckets:
                diag_buckets = {s["region_bucket"] for s in active_series}

            # If multiple spine buckets appear together in a WSS-labeled study, keep WSS combined
            if "spine_cervical" in diag_buckets and "spine_whole" in diag_buckets:
                for s in active_series:
                    if s["region_bucket"] == "spine_whole":
                        s["region_bucket"] = "spine_cervical"
                diag_buckets.discard("spine_whole")
            elif "spine_lumbar" in diag_buckets and "spine_whole" in diag_buckets:
                for s in active_series:
                    if s["region_bucket"] == "spine_whole":
                        s["region_bucket"] = "spine_lumbar"
                diag_buckets.discard("spine_whole")

            # Determine dominant bucket for attaching localizers / generic series
            bucket_counts = Counter(s["region_bucket"] for s in active_series if not s["is_localizer"])
            primary_bucket = bucket_counts.most_common(1)[0][0] if bucket_counts else next(iter(diag_buckets))

            bucket_series: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for s in active_series:
                b = s["region_bucket"]
                if s["is_localizer"] and b not in diag_buckets:
                    b = primary_bucket
                    s["region_bucket"] = b
                elif not s["is_localizer"] and b == "general" and len(diag_buckets) > 1:
                    non_gen = [x for x in diag_buckets if x != "general"]
                    if len(non_gen) == 1:
                        b = non_gen[0]
                        s["region_bucket"] = b
                bucket_series[b].append(s)

            # Remove obsolete series rows for this study
            active_ser_uids = {s["series_uid"] for s in active_series}
            for old_ser_uid in existing_series_rows:
                if old_ser_uid not in active_ser_uids:
                    conn.execute("DELETE FROM series WHERE series_uid = ?", (old_ser_uid,))

            # Existing cases for this study
            existing_cases = {
                cr["case_id"]: dict(cr)
                for cr in conn.execute("SELECT * FROM cases WHERE study_uid = ?", (suid,)).fetchall()
            }
            new_case_ids: set[str] = set()

            for bucket, slist in bucket_series.items():
                case_id = _make_case_id(raw_date, suid, bucket)
                new_case_ids.add(case_id)
                lat_vals = [s["laterality"] for s in slist if s["laterality"]]
                lat = Counter(lat_vals).most_common(1)[0][0] if lat_vals else ""

                part_scanned, study_title, tpath_str, skill = _resolve_template_and_part(
                    mod_abbrev,
                    bucket,
                    lat,
                    slist,
                    study_desc,
                    body_part,
                    sex,
                    templates_dir,
                )

                ser_uids_sorted = sorted(s["series_uid"] for s in slist)
                ser_uids_json = json.dumps(ser_uids_sorted)
                diag_cnt = sum(1 for s in slist if not s["is_localizer"])
                fcnt = sum(s["file_count"] for s in slist)

                prev_case = existing_cases.get(case_id)
                if prev_case is None:
                    status = "queued"
                    reported_json = "[]"
                    requeued_cnt = 0
                    draft_path = ""
                    created_at = now_iso
                else:
                    status = prev_case["status"]
                    reported_json = prev_case["reported_series_json"] or "[]"
                    requeued_cnt = int(prev_case["requeued_count"] or 0)
                    draft_path = prev_case["draft_path"] or ""
                    created_at = prev_case["created_at"]

                    # Re-queue today's already-dispatched/drafted/reported case ONLY if brand-new SeriesInstanceUIDs arrive
                    if raw_date == today_raw and status in {"dispatched", "drafted", "reported", "in_progress"}:
                        prev_reported = set(json.loads(reported_json))
                        if set(ser_uids_sorted) - prev_reported:
                            status = "queued"
                            requeued_cnt += 1
                            stats["requeued_cases"] += 1

                conn.execute(
                    """
                    INSERT INTO cases (
                        case_id, study_uid, region_bucket, modality_abbrev, part_scanned,
                        study_title, template_path, screening_skill, name, name_raw,
                        patient_name_norm, patient_filename_base, uhid, age_sex, patient_sex,
                        patient_birth_date, patient_age_years, ref_by, date, study_date_raw,
                        clinical_profile, series_count, diagnostic_series_count, file_count,
                        series_uids_json, reported_series_json, max_file_mtime, status,
                        requeued_count, draft_path, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(case_id) DO UPDATE SET
                        modality_abbrev=excluded.modality_abbrev,
                        part_scanned=excluded.part_scanned,
                        study_title=excluded.study_title,
                        template_path=excluded.template_path,
                        screening_skill=excluded.screening_skill,
                        name=excluded.name,
                        name_raw=excluded.name_raw,
                        patient_name_norm=excluded.patient_name_norm,
                        patient_filename_base=excluded.patient_filename_base,
                        uhid=excluded.uhid,
                        age_sex=excluded.age_sex,
                        patient_sex=excluded.patient_sex,
                        patient_birth_date=excluded.patient_birth_date,
                        patient_age_years=excluded.patient_age_years,
                        ref_by=excluded.ref_by,
                        date=excluded.date,
                        study_date_raw=excluded.study_date_raw,
                        series_count=excluded.series_count,
                        diagnostic_series_count=excluded.diagnostic_series_count,
                        file_count=excluded.file_count,
                        series_uids_json=excluded.series_uids_json,
                        max_file_mtime=excluded.max_file_mtime,
                        status=excluded.status,
                        requeued_count=excluded.requeued_count,
                        updated_at=excluded.updated_at
                    """,
                    (
                        case_id, suid, bucket, mod_abbrev, part_scanned,
                        study_title, tpath_str, skill, clean_name, name_raw,
                        name_norm, fname_base, uhid, age_sex, sex,
                        dob, age_years, ref_by, disp_date, raw_date,
                        clinical_profile, len(slist), diag_cnt, fcnt,
                        ser_uids_json, reported_json, study_max_mtime, status,
                        requeued_cnt, draft_path, created_at, now_iso,
                    ),
                )

                for s in slist:
                    conn.execute(
                        """
                        INSERT INTO series (
                            series_uid, study_uid, series_number, series_description, protocol_name,
                            body_part_examined, modality, image_type, rows, columns, slice_thickness,
                            spacing_between_slices, file_count, max_file_mtime, is_localizer,
                            region_bucket, case_id
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(series_uid) DO UPDATE SET
                            series_number=excluded.series_number,
                            series_description=excluded.series_description,
                            protocol_name=excluded.protocol_name,
                            body_part_examined=excluded.body_part_examined,
                            modality=excluded.modality,
                            image_type=excluded.image_type,
                            rows=excluded.rows,
                            columns=excluded.columns,
                            slice_thickness=excluded.slice_thickness,
                            spacing_between_slices=excluded.spacing_between_slices,
                            file_count=excluded.file_count,
                            max_file_mtime=excluded.max_file_mtime,
                            is_localizer=excluded.is_localizer,
                            region_bucket=excluded.region_bucket,
                            case_id=excluded.case_id
                        """,
                        (
                            s["series_uid"], suid, s["series_number"], s["series_description"], s["protocol_name"],
                            s["body_part_examined"], s["modality"], s["image_type"], s["rows"], s["columns"],
                            s["slice_thickness"], s["spacing_between_slices"], s["file_count"], s["max_file_mtime"],
                            s["is_localizer"], bucket, case_id,
                        ),
                    )

            # Remove obsolete cases for this study if splitting consolidated
            for old_cid in existing_cases:
                if old_cid not in new_case_ids:
                    conn.execute("DELETE FROM cases WHERE case_id = ?", (old_cid,))

        if affected_studies or deleted_paths:
            _recompute_priors(conn)

    stats["total_studies"] = conn.execute("SELECT COUNT(*) FROM studies").fetchone()[0]
    stats["total_cases"] = conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
    stats["queued_today"] = conn.execute(
        """
        SELECT COUNT(*) FROM cases
        WHERE status = 'queued' AND study_date_raw = ? AND (? - max_file_mtime) >= ?
        """,
        (today_raw, time.time(), DEFAULT_STABILITY_SEC),
    ).fetchone()[0]
    if source_meta:
        stats["source"] = source_meta
    stats["elapsed_sec"] = round(time.perf_counter() - t0, 3)
    conn.close()
    return stats


def _prior_zero_phi_list(conn: sqlite3.Connection, prior_ids_json: str) -> list[dict[str, Any]]:
    ids = json.loads(prior_ids_json or "[]")
    if not ids:
        return []
    placeholders = ",".join("?" for _ in ids)
    rows = conn.execute(
        f"""
        SELECT case_id, date, study_date_raw, modality_abbrev, part_scanned, status
        FROM cases
        WHERE case_id IN ({placeholders})
        ORDER BY study_date_raw DESC
        """,
        ids,
    ).fetchall()
    return [
        {
            "case_id": r["case_id"],
            "date": r["date"],
            "modality_abbrev": r["modality_abbrev"],
            "part_scanned": r["part_scanned"],
            "status": r["status"],
        }
        for r in rows
    ]


def _build_zero_phi_case_item(
    conn: sqlite3.Connection,
    r: sqlite3.Row,
    now_ts: float,
) -> dict[str, Any]:
    keys = r.keys() if hasattr(r, "keys") else ()
    clin_prof = r["clinical_profile"] if "clinical_profile" in keys else ""
    study_desc = r["study_description"] if "study_description" in keys else ""
    focal_symptoms = extract_focal_symptoms(clin_prof, study_desc)
    return {
        "case_id": r["case_id"],
        "modality": r["modality_abbrev"],
        "modality_abbrev": r["modality_abbrev"],
        "part_scanned": r["part_scanned"],
        "study_title": r["study_title"],
        "template_path": r["template_path"],
        "screening_skill": r["screening_skill"],
        "date": r["date"],
        "study_date_display": r["date"],
        "series_count": r["series_count"],
        "diagnostic_series_count": r["diagnostic_series_count"],
        "file_count": r["file_count"],
        "age_since_last_write_sec": int(max(0.0, now_ts - float(r["max_file_mtime"]))),
        "has_priors": bool(r["has_priors"]),
        "prior_match_type": r["prior_match_type"],
        "prior_match_status": r["prior_match_type"],
        "prior_verify_flag": r["prior_verify_flag"],
        "prior_summary": r["prior_summary"],
        "prior_studies": _prior_zero_phi_list(conn, r["prior_case_ids_json"]),
        "has_focal_symptoms": bool(focal_symptoms),
        "focal_symptoms": focal_symptoms,
        "status": r["status"],
        "requeued_count": r["requeued_count"],
    }


def _demographics_compatible(a: sqlite3.Row, b: sqlite3.Row) -> bool:
    """Return True if two rows do not conflict on sex, DOB, or age (+-1 yr)."""
    sex_a, sex_b = _safe_str(a["patient_sex"]), _safe_str(b["patient_sex"])
    if sex_a and sex_b and sex_a != sex_b:
        return False
    dob_a, dob_b = _safe_str(a["patient_birth_date"]), _safe_str(b["patient_birth_date"])
    if dob_a and dob_b and dob_a != dob_b:
        return False
    age_a, age_b = a["patient_age_years"], b["patient_age_years"]
    if age_a is not None and age_b is not None and abs(float(age_a) - float(age_b)) > 1.0:
        return False
    return True


def _demographics_exact_complete(rows: list[sqlite3.Row]) -> bool:
    """Return True if every row has matching non-empty sex AND matching exact DOB or age."""
    sexes = {_safe_str(r["patient_sex"]) for r in rows}
    if "" in sexes or len(sexes) != 1:
        return False
    dobs = {_safe_str(r["patient_birth_date"]) for r in rows}
    if "" not in dobs and len(dobs) == 1:
        return True
    ages = [r["patient_age_years"] for r in rows]
    if all(a is not None for a in ages):
        if max(float(a) for a in ages) - min(float(a) for a in ages) <= 0.01:
            return True
    return False


def get_grouped_queue(
    db_path: Path,
    target_date: str | None = None,
    stability_sec: int = DEFAULT_STABILITY_SEC,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (zero_phi_cases, zero_phi_patient_groups) for currently-queued stable cases.

    Groups same-day currently-queued scans (across different StudyInstanceUIDs / scan numbers
    AND multi-region splits) belonging to the same patient into one patient group.
    Scans already dispatched/drafted/reported in an earlier cycle are excluded by status='queued',
    so later-arriving scans are naturally reported separately without mutating prior reports.
    """
    if not db_path.exists():
        return [], []
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    today_raw = target_date or _today_yyyymmdd()
    now_ts = time.time()

    rows = conn.execute(
        """
        SELECT c.case_id, c.study_uid, c.region_bucket, c.modality_abbrev, c.part_scanned, c.study_title,
               c.template_path, c.screening_skill, c.date, c.study_date_raw, c.series_count,
               c.diagnostic_series_count, c.file_count, c.series_uids_json, c.max_file_mtime,
               c.clinical_profile, s.study_description,
               c.has_priors, c.prior_match_type, c.prior_verify_flag, c.prior_case_ids_json,
               c.prior_summary, c.status, c.requeued_count,
               c.uhid, c.patient_name_norm, c.patient_sex, c.patient_birth_date, c.patient_age_years
        FROM cases c
        LEFT JOIN studies s ON s.study_uid = c.study_uid
        WHERE c.status = 'queued'
          AND c.study_date_raw = ?
          AND (? - c.max_file_mtime) >= ?
        ORDER BY c.max_file_mtime ASC, c.case_id ASC
        """,
        (today_raw, now_ts, stability_sec),
    ).fetchall()

    if not rows:
        conn.close()
        return [], []

    case_item_by_id: dict[str, dict[str, Any]] = {}
    all_cases: list[dict[str, Any]] = []
    for r in rows:
        item = _build_zero_phi_case_item(conn, r, now_ts)
        case_item_by_id[r["case_id"]] = item
        all_cases.append(item)
    conn.close()

    # Cluster rows in memory using local-only demographics (NEVER emitted in zero-PHI output).
    uhid_buckets: dict[str, list[sqlite3.Row]] = {}
    uhid_mixed_flag: dict[str, bool] = {}
    no_uhid_rows: list[sqlite3.Row] = []

    for r in rows:
        pid = _safe_str(r["uhid"]).upper()
        if not _is_generic_pid(pid):
            uhid_buckets.setdefault(pid, []).append(r)
        else:
            no_uhid_rows.append(r)

    # Attempt safe attachment of no-UHID rows to an unambiguous UHID bucket if exact name + compatible demographics
    remaining_no_uhid: list[sqlite3.Row] = []
    for r in no_uhid_rows:
        nm = _safe_str(r["patient_name_norm"])
        if nm and uhid_buckets:
            cand_pids: list[str] = []
            for pid, b_rows in uhid_buckets.items():
                if any(_safe_str(br["patient_name_norm"]) == nm for br in b_rows) and all(
                    _demographics_compatible(r, br) for br in b_rows
                ):
                    cand_pids.append(pid)
            if len(cand_pids) == 1:
                uhid_buckets[cand_pids[0]].append(r)
                uhid_mixed_flag[cand_pids[0]] = True
                continue
        remaining_no_uhid.append(r)

    raw_clusters: list[tuple[str, str, list[sqlite3.Row]]] = []
    for pid, b_rows in uhid_buckets.items():
        # Guard against reused/mistyped UHID across different StudyInstanceUIDs with conflicting demographics
        sub_uhid: list[list[sqlite3.Row]] = []
        for r in b_rows:
            placed = False
            for sc in sub_uhid:
                if any(m["study_uid"] == r["study_uid"] for m in sc) or all(
                    _demographics_compatible(r, m) for m in sc
                ):
                    sc.append(r)
                    placed = True
                    break
            if not placed:
                sub_uhid.append([r])

        for sc in sub_uhid:
            if len(sc) == 1:
                raw_clusters.append(("single", "", sc))
                continue
            non_empty_names = [
                set(_safe_str(m["patient_name_norm"]).split())
                for m in sc
                if _safe_str(m["patient_name_norm"])
            ]
            name_mismatch = False
            if len(non_empty_names) >= 2:
                first_toks = non_empty_names[0]
                if any(not (first_toks & toks) for toks in non_empty_names[1:]):
                    name_mismatch = True

            if uhid_mixed_flag.get(pid) and any(_is_generic_pid(_safe_str(m["uhid"])) for m in sc):
                raw_clusters.append(
                    (
                        "mixed_uhid_name_verify",
                        "patient group matched by name/age-sex (missing UHID on one scan) - verify",
                        sc,
                    )
                )
            elif name_mismatch:
                raw_clusters.append(
                    (
                        "uhid_name_mismatch_verify",
                        "same UHID with differing patient name across scans - verify",
                        sc,
                    )
                )
            else:
                raw_clusters.append(("exact_uhid", "", sc))

    # Group remaining no-UHID rows by normalized name + compatible demographics (or study_uid if unnamed)
    by_name: dict[str, list[sqlite3.Row]] = defaultdict(list)
    unnamed_by_study: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for r in remaining_no_uhid:
        nm = _safe_str(r["patient_name_norm"])
        if nm:
            by_name[nm].append(r)
        else:
            unnamed_by_study[r["study_uid"]].append(r)

    for _nm, n_rows in by_name.items():
        sub_clusters: list[list[sqlite3.Row]] = []
        for r in n_rows:
            placed = False
            for sc in sub_clusters:
                if all(_demographics_compatible(r, member) for member in sc):
                    sc.append(r)
                    placed = True
                    break
            if not placed:
                sub_clusters.append([r])
        for sc in sub_clusters:
            if len(sc) == 1:
                raw_clusters.append(("single", "", sc))
            elif len({m["study_uid"] for m in sc}) == 1:
                raw_clusters.append(("same_study_split", "", sc))
            elif _demographics_exact_complete(sc):
                raw_clusters.append(("name_age_sex", "", sc))
            else:
                raw_clusters.append(
                    (
                        "name_age_sex_verify",
                        "ambiguous patient match (name without full exact age/sex or UHID) - verify",
                        sc,
                    )
                )

    for _suid, s_rows in unnamed_by_study.items():
        if len(s_rows) == 1:
            raw_clusters.append(("single", "", s_rows))
        else:
            raw_clusters.append(("same_study_split", "", s_rows))

    # Order clusters deterministically by earliest file mtime then first case_id
    raw_clusters.sort(key=lambda c: (min(float(r["max_file_mtime"]) for r in c[2]), c[2][0]["case_id"]))

    groups: list[dict[str, Any]] = []
    for match_type, verify_flag, c_rows in raw_clusters:
        c_rows_sorted = sorted(c_rows, key=lambda r: (float(r["max_file_mtime"]), r["case_id"]))
        g_cases = [case_item_by_id[r["case_id"]] for r in c_rows_sorted]
        case_ids = [c["case_id"] for c in g_cases]
        study_uids = list(dict.fromkeys(r["study_uid"] for r in c_rows_sorted))

        titles = [c["study_title"] or f"{c['modality_abbrev']} {c['part_scanned']}".strip() for c in g_cases]
        dedup_titles = list(dict.fromkeys(t.strip() for t in titles if t.strip()))
        combined_title = " + ".join(dedup_titles) if dedup_titles else ""

        parts = list(dict.fromkeys(c["part_scanned"] for c in g_cases if c.get("part_scanned")))
        combined_part = "_".join(parts) if parts else "Study"
        modalities = list(dict.fromkeys(c["modality_abbrev"] for c in g_cases if c.get("modality_abbrev")))
        date_disp = next((c["study_date_display"] for c in g_cases if c.get("study_date_display")), "")

        gid_hash = hashlib.sha1("|".join(sorted(case_ids)).encode("utf-8")).hexdigest()[:8]
        group_id = f"grp_{today_raw}_{gid_hash}"

        groups.append(
            {
                "group_id": group_id,
                "study_date_display": date_disp,
                "is_multi_scan": len(g_cases) > 1,
                "scan_count": len(g_cases),
                "case_ids": case_ids,
                "study_uids": study_uids,
                "combined_study_title": combined_title,
                "combined_part_scanned": combined_part,
                "modalities": modalities,
                "group_match_type": match_type,
                "group_verify_flag": verify_flag,
                "has_any_priors": any(bool(c.get("has_priors")) for c in g_cases),
                "has_any_verify_flags": bool(verify_flag)
                or any(bool(c.get("prior_verify_flag")) for c in g_cases),
                "cases": g_cases,
            }
        )

    return all_cases, groups


def get_queue(
    db_path: Path,
    target_date: str | None = None,
    stability_sec: int = DEFAULT_STABILITY_SEC,
) -> list[dict[str, Any]]:
    """Return zero-PHI automated reporting queue for target_date (default today) and stable studies."""
    items, _ = get_grouped_queue(db_path, target_date=target_date, stability_sec=stability_sec)
    return items


def search_cases(
    db_path: Path,
    name_query: str = "",
    uhid_query: str = "",
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Local-only on-demand patient lookup by name or UHID."""
    if not db_path.exists():
        return []
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    all_rows = conn.execute(
        """
        SELECT case_id, study_uid, modality_abbrev, part_scanned, study_title, template_path,
               name, name_raw, patient_name_norm, uhid, age_sex, ref_by, date, study_date_raw,
               series_count, diagnostic_series_count, file_count, prior_match_type,
               prior_verify_flag, status, draft_path
        FROM cases
        ORDER BY study_date_raw DESC, updated_at DESC
        """
    ).fetchall()

    q_name_clean, _, q_name_norm = parse_patient_name(name_query) if name_query else ("", "", "")
    q_tokens = set(q_name_norm.split()) if q_name_norm else set()
    q_sub = re.sub(r"[^a-z0-9 ]+", " ", name_query.lower()).strip()
    q_uhid = uhid_query.strip().upper()

    matches: list[dict[str, Any]] = []
    for r in all_rows:
        if q_uhid:
            if q_uhid not in _safe_str(r["uhid"]).upper():
                continue
        if name_query:
            cand_norm = _safe_str(r["patient_name_norm"])
            cand_name = _safe_str(r["name"]).lower()
            cand_raw = _safe_str(r["name_raw"]).lower()
            cand_tokens = set(cand_norm.split())
            token_match = bool(q_tokens) and q_tokens.issubset(cand_tokens)
            sub_match = (q_sub in cand_name) or (q_sub in cand_raw) or (q_name_clean.lower() in cand_name if q_name_clean else False)
            if not (token_match or sub_match):
                continue

        matches.append(
            {
                "case_id": r["case_id"],
                "name": r["name"],
                "uhid": r["uhid"],
                "age_sex": r["age_sex"],
                "ref_by": r["ref_by"],
                "date": r["date"],
                "modality_abbrev": r["modality_abbrev"],
                "part_scanned": r["part_scanned"],
                "study_title": r["study_title"],
                "template_path": r["template_path"],
                "series_count": r["series_count"],
                "diagnostic_series_count": r["diagnostic_series_count"],
                "file_count": r["file_count"],
                "prior_match_type": r["prior_match_type"],
                "prior_verify_flag": r["prior_verify_flag"],
                "status": r["status"],
                "draft_path": r["draft_path"],
            }
        )
        if len(matches) >= limit:
            break

    conn.close()
    return matches


def show_case(
    db_path: Path,
    case_id: str,
    zero_phi: bool = False,
    stability_sec: int = DEFAULT_STABILITY_SEC,
) -> dict[str, Any]:
    """Show full technical and (unless --zero-phi) local patient details for a case_id."""
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    r = conn.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
    if r is None:
        conn.close()
        raise KeyError(f"case_id not found: {case_id}")

    ser_rows = conn.execute(
        """
        SELECT series_uid, series_number, series_description, protocol_name,
               body_part_examined, file_count, is_localizer, slice_thickness, rows, columns
        FROM series
        WHERE case_id = ?
        ORDER BY series_number ASC, series_description ASC
        """,
        (case_id,),
    ).fetchall()

    ser_uids = json.loads(r["series_uids_json"] or "[]")
    files_list = _fetch_series_file_paths(conn, ser_uids)

    now_ts = time.time()
    age_sec = int(max(0.0, now_ts - float(r["max_file_mtime"])))

    study_row = conn.execute("SELECT study_description FROM studies WHERE study_uid = ?", (r["study_uid"],)).fetchone()
    study_desc = study_row["study_description"] if study_row else ""
    focal_symptoms = extract_focal_symptoms(r["clinical_profile"], study_desc)

    out: dict[str, Any] = {
        "case_id": r["case_id"],
        "study_uid": r["study_uid"],
        "region_bucket": r["region_bucket"],
        "modality_abbrev": r["modality_abbrev"],
        "part_scanned": r["part_scanned"],
        "study_title": r["study_title"],
        "template_path": r["template_path"],
        "screening_skill": r["screening_skill"],
        "date": r["date"],
        "study_date_raw": r["study_date_raw"],
        "series_count": r["series_count"],
        "diagnostic_series_count": r["diagnostic_series_count"],
        "file_count": r["file_count"],
        "is_stable": age_sec >= stability_sec,
        "age_since_last_write_sec": age_sec,
        "has_priors": bool(r["has_priors"]),
        "prior_match_type": r["prior_match_type"],
        "prior_verify_flag": r["prior_verify_flag"],
        "prior_summary": r["prior_summary"],
        "prior_studies": _prior_zero_phi_list(conn, r["prior_case_ids_json"]),
        "has_focal_symptoms": bool(focal_symptoms),
        "focal_symptoms": focal_symptoms,
        "status": r["status"],
        "requeued_count": r["requeued_count"],
        "draft_path": r["draft_path"],
        "dispatched_conversation_id": r["dispatched_conversation_id"],
        "series": [dict(s) for s in ser_rows],
    }

    if not zero_phi:
        out["files"] = files_list
        out["patient"] = {
            "name": r["name"],
            "name_raw": r["name_raw"],
            "patient_filename_base": r["patient_filename_base"],
            "uhid": r["uhid"],
            "age_sex": r["age_sex"],
            "ref_by": r["ref_by"],
            "date": r["date"],
            "clinical_profile": r["clinical_profile"],
        }

    conn.close()
    return out


def stage_case_dicoms(db_path: Path, case_id: str, out_dir: Path) -> dict[str, Any]:
    """Copy (read-only on RadiAnt) ONLY the DICOM files for case_id into an ephemeral %TEMP% folder."""
    resolved = out_dir.resolve()
    if resolved == REPO_ROOT or REPO_ROOT in resolved.parents:
        raise ValueError(
            f"Refusing to stage DICOMs inside {REPO_ROOT}. Stage ONLY into %TEMP%\\agy_rad_ephemeral_<session>\\."
        )
    if "radiantdb" in str(resolved).lower():
        raise ValueError("Refusing to write inside RadiAntDB.")

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    case_row = conn.execute("SELECT case_id, series_uids_json FROM cases WHERE case_id = ?", (case_id,)).fetchone()
    if case_row is None:
        conn.close()
        raise KeyError(f"case_id not found: {case_id}")

    ser_uids = json.loads(case_row["series_uids_json"] or "[]")
    if not ser_uids:
        conn.close()
        raise RuntimeError(f"No series found for case_id: {case_id}")

    file_paths = _fetch_series_file_paths(conn, ser_uids)
    conn.close()

    resolved.mkdir(parents=True, exist_ok=True)
    copied = 0
    for idx, fpath in enumerate(file_paths, 1):
        src = Path(fpath)
        if src.exists():
            dst = resolved / f"{idx:05d}_{src.name}"
            shutil.copyfile(src, dst)
            copied += 1

    return {"case_id": case_id, "staged_dir": str(resolved), "files_copied": copied}


def mark_status(
    db_path: Path,
    case_id: str,
    status: str,
    draft_path: str = "",
    conversation_id: str = "",
) -> dict[str, Any]:
    """Update reporting status (and snapshot reported_series_json when dispatched/drafted/reported)."""
    valid_statuses = {"queued", "dispatched", "in_progress", "drafted", "reported", "skipped"}
    if status not in valid_statuses:
        raise ValueError(f"Invalid status '{status}'. Must be one of: {sorted(valid_statuses)}")

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT case_id, series_uids_json, draft_path, dispatched_conversation_id FROM cases WHERE case_id = ?",
        (case_id,),
    ).fetchone()
    if row is None:
        conn.close()
        raise KeyError(f"case_id not found: {case_id}")

    now_iso = _now_iso()
    new_draft = draft_path or row["draft_path"] or ""
    new_conv = conversation_id or row["dispatched_conversation_id"] or ""
    reported_json = row["series_uids_json"] if status in {"dispatched", "drafted", "reported"} else None

    with conn:
        if reported_json is not None:
            conn.execute(
                """
                UPDATE cases
                SET status = ?, draft_path = ?, dispatched_conversation_id = ?, reported_series_json = ?, updated_at = ?
                WHERE case_id = ?
                """,
                (status, new_draft, new_conv, reported_json, now_iso, case_id),
            )
        else:
            conn.execute(
                """
                UPDATE cases
                SET status = ?, draft_path = ?, dispatched_conversation_id = ?, updated_at = ?
                WHERE case_id = ?
                """,
                (status, new_draft, new_conv, now_iso, case_id),
            )
    conn.close()
    return {
        "case_id": case_id,
        "status": status,
        "draft_path": new_draft,
        "dispatched_conversation_id": new_conv,
        "updated_at": now_iso,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only RadiAnt DICOM indexer and case matcher.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sync = sub.add_parser("sync", help="Incremental read-only scan of <DICOM_ARCHIVE_DIR> 2026 case folders (and optional RadiAntDB) into cases.db")
    p_sync.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Optional machine.json config path")
    p_sync.add_argument("--storage", action="append", default=None, help="DICOM storage directory (repeatable; defaults to <DICOM_ARCHIVE_DIR> 2026 folders per machine.json)")
    p_sync.add_argument("--include-radiant-storage", action="store_true", default=None, help="Also scan RadiAntDB storage root (disabled by default)")
    p_sync.add_argument("--no-zip-fallback", action="store_true", help="Do not extract .zip files even when no sibling folder exists")
    p_sync.add_argument("--db", default="", help="SQLite cases.db path (default from config/machine.json or <REPORTING_ROOT>\\state\\cases.db)")
    p_sync.add_argument("--templates", default="", help="Templates root directory (default from config/machine.json or <REPORTING_ROOT>\\templates)")
    p_sync.add_argument("--date", default="", help="Override today's YYYYMMDD for queued_today metric")
    p_sync.add_argument("--json", action="store_true", help="Output JSON")

    p_queue = sub.add_parser("queue", help="List zero-PHI stable unreported cases for today")
    p_queue.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite cases.db path")
    p_queue.add_argument("--date", default="", help="Target StudyDate YYYYMMDD (default: today)")
    p_queue.add_argument("--stability-sec", type=int, default=DEFAULT_STABILITY_SEC, help="Min seconds since last write")
    p_queue.add_argument("--group-by-patient", action="store_true", help="Group same-day currently-queued scans by patient (zero-PHI)")
    p_queue.add_argument("--json", action="store_true", help="Output JSON")

    p_search = sub.add_parser("search", help="On-demand local patient lookup by name or UHID")
    p_search.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite cases.db path")
    p_search.add_argument("--name", default="", help="Patient name query (supports 'First Last' or 'LAST^FIRST')")
    p_search.add_argument("--uhid", default="", help="Patient UHID / ID query")
    p_search.add_argument("--limit", type=int, default=20, help="Max results")
    p_search.add_argument("--json", action="store_true", help="Output JSON")

    p_show = sub.add_parser("show", help="Show full case details by case_id")
    p_show.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite cases.db path")
    p_show.add_argument("--case-id", required=True, help="Target case_id")
    p_show.add_argument("--stability-sec", type=int, default=DEFAULT_STABILITY_SEC, help="Stability threshold in seconds")
    p_show.add_argument("--zero-phi", action="store_true", help="Omit patient identifiers")
    p_show.add_argument("--json", action="store_true", help="Output JSON")

    p_stage = sub.add_parser("stage", help="Copy case_id DICOMs (read-only) into an ephemeral %%TEMP%% folder for triage")
    p_stage.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite cases.db path")
    p_stage.add_argument("--case-id", required=True, help="Target case_id")
    p_stage.add_argument("--out", required=True, help="Ephemeral %%TEMP%% output directory")
    p_stage.add_argument("--json", action="store_true", help="Output JSON")

    p_mark = sub.add_parser("mark-status", help="Update case status and optional draft_path")
    p_mark.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite cases.db path")
    p_mark.add_argument("--case-id", default="", help="Target case_id")
    p_mark.add_argument("--case-ids", default="", help="Optional comma-separated list of case_ids to update together")
    p_mark.add_argument("--status", required=True, choices=["queued", "dispatched", "in_progress", "drafted", "reported", "skipped"])
    p_mark.add_argument("--draft-path", default="", help="Optional exported DOCX path")
    p_mark.add_argument("--conversation-id", default="", help="Optional Local Agent conversation ID")
    p_mark.add_argument("--json", action="store_true", help="Output JSON")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "sync":
        cfg_path = Path(args.config)
        paths_cfg = _load_machine_paths(cfg_path)
        db_target = Path(args.db or paths_cfg.get("db_path") or DEFAULT_DB_PATH)
        tpl_target = Path(args.templates or paths_cfg.get("templates_dir") or DEFAULT_TEMPLATES_DIR)
        storage_arg = [Path(s) for s in args.storage] if args.storage else None
        res = sync_index(
            storage_arg,
            db_target,
            tpl_target,
            today_override=args.date or None,
            config_path=cfg_path,
            include_radiant_override=True if args.include_radiant_storage else None,
            use_zip_fallback_override=False if args.no_zip_fallback else None,
        )
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "queue":
        items, groups = get_grouped_queue(Path(args.db), target_date=args.date or None, stability_sec=args.stability_sec)
        if args.group_by_patient:
            if args.json:
                print(
                    json.dumps(
                        {
                            "count": len(items),
                            "group_count": len(groups),
                            "groups": groups,
                            "cases": items,
                        },
                        indent=2,
                    )
                )
            else:
                if not groups:
                    print("No queued stable patient groups for target date.")
                for grp in groups:
                    flag = f" [{grp['group_verify_flag']}]" if grp["group_verify_flag"] else ""
                    print(
                        f"{grp['group_id']} | {grp['study_date_display']} | scans={grp['scan_count']} | "
                        f"{grp['combined_study_title']} | match={grp['group_match_type']}{flag}"
                    )
                    for it in grp["cases"]:
                        prior = f" | prior:{it['prior_match_type']}" if it["prior_match_type"] != "none" else ""
                        print(f"    - {it['case_id']} | {it['modality_abbrev']} {it['part_scanned']}{prior}")
            return 0

        if args.json:
            print(json.dumps({"count": len(items), "cases": items}, indent=2))
        else:
            if not items:
                print("No queued stable cases for target date.")
            for it in items:
                prior = f" | prior:{it['prior_match_type']}" if it["prior_match_type"] != "none" else ""
                if it["prior_verify_flag"]:
                    prior += f" ({it['prior_verify_flag']})"
                print(
                    f"{it['case_id']} | {it['date']} | {it['modality_abbrev']} {it['part_scanned']} | "
                    f"series={it['diagnostic_series_count']}/{it['series_count']}{prior}"
                )
        return 0

    if args.command == "search":
        if not args.name and not args.uhid:
            parser.error("search requires --name or --uhid")
        items = search_cases(Path(args.db), name_query=args.name, uhid_query=args.uhid, limit=args.limit)
        if args.json:
            print(json.dumps({"count": len(items), "cases": items}, indent=2))
        else:
            if not items:
                print("No matching cases found.")
            for it in items:
                flag = f" [{it['prior_verify_flag']}]" if it["prior_verify_flag"] else ""
                print(
                    f"{it['case_id']} | {it['date']} | {it['name']} ({it['age_sex']}) | "
                    f"UHID:{it['uhid']} | {it['modality_abbrev']} {it['part_scanned']} | {it['status']}{flag}"
                )
        return 0

    if args.command == "show":
        data = show_case(Path(args.db), args.case_id, zero_phi=args.zero_phi, stability_sec=args.stability_sec)
        print(json.dumps(data, indent=2))
        return 0

    if args.command == "stage":
        data = stage_case_dicoms(Path(args.db), args.case_id, Path(args.out))
        print(json.dumps(data, indent=2))
        return 0

    if args.command == "mark-status":
        target_ids: list[str] = []
        if args.case_id:
            target_ids.append(args.case_id.strip())
        if args.case_ids:
            for cid in args.case_ids.split(","):
                c = cid.strip()
                if c and c not in target_ids:
                    target_ids.append(c)
        if not target_ids:
            parser.error("mark-status requires --case-id or --case-ids")
        if len(target_ids) == 1:
            data = mark_status(
                Path(args.db),
                target_ids[0],
                args.status,
                draft_path=args.draft_path,
                conversation_id=args.conversation_id,
            )
            print(json.dumps(data, indent=2))
        else:
            results = [
                mark_status(
                    Path(args.db),
                    cid,
                    args.status,
                    draft_path=args.draft_path,
                    conversation_id=args.conversation_id,
                )
                for cid in target_ids
            ]
            print(json.dumps({"count": len(results), "updated": results}, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
