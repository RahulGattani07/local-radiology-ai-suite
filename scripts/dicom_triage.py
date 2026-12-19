"""Fast, zero-PHI, allowlist-only DICOM triage helper for radiology reporting.

Pass 1 (default):
- Reads ONLY strictly allowlisted technical DICOM tags (`stop_before_pixels=True`).
- Auto-detects modality and routes (`MR`->`MRI`, `CT`->`CT`, `CR`/`DX`->`X-ray`, `US`->`USG`).
- Automatically skips localizers/scouts/calibration maps (and uncorrected GE `ORIG` duplicates).
- Writes compact zero-PHI JSON summary + evenly-sampled contact sheets into an ephemeral
  temp folder (`%TEMP%\\agy_rad_ephemeral_<session>\\`). Never writes inside `<REPORTING_ROOT>\\`.

Pass 2 (optional escalation flags):
- Target specific series (`--series 6,7`) with full-resolution key slices, optional normalized
  crop (`--crop 0.25,0.2,0.75,0.7`), and calibrated `--grid-mm 5` measurement overlay.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pydicom
from pydicom.errors import InvalidDicomError
from pydicom.multival import MultiValue
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(r"<REPORTING_ROOT>").resolve()

# Strict zero-PHI technical allowlist ONLY
TECH_ALLOWLIST = [
    "Modality",
    "BodyPartExamined",
    "SeriesDescription",
    "ProtocolName",
    "MagneticFieldStrength",
    "KVP",
    "XRayTubeCurrent",
    "SliceThickness",
    "SpacingBetweenSlices",
    "RepetitionTime",
    "EchoTime",
    "FlipAngle",
    "WindowCenter",
    "WindowWidth",
    "RescaleSlope",
    "RescaleIntercept",
    "PhotometricInterpretation",
    "TransferSyntaxUID",
    "Rows",
    "Columns",
    "NumberOfFrames",
    "InstanceNumber",
    "SeriesInstanceUID",
    "SeriesNumber",
    "ImageOrientationPatient",
    "ImagePositionPatient",
    "PixelSpacing",
    "ImageType",
    "SamplesPerPixel",
    "BurnedInAnnotation",
    "EchoNumbers",
    "AcquisitionNumber",
    "DiffusionBValue",
    "TriggerTime",
]

MODALITY_ROUTING = {
    "MR": "MRI",
    "CT": "CT",
    "CR": "X-ray",
    "DX": "X-ray",
    "US": "USG",
    "MG": "Mammography",
}

CT_WINDOW_PRESETS: dict[str, tuple[float, float]] = {
    "soft": (40.0, 400.0),
    "mediastinal": (40.0, 400.0),
    "lung": (-600.0, 1500.0),
    "bone": (400.0, 1800.0),
    "brain": (40.0, 80.0),
    "subdural": (75.0, 215.0),
    "stroke": (35.0, 35.0),
    "liver": (60.0, 150.0),
    "emphysema": (-850.0, 400.0),  # MinIP read: normal lung mid-grey, <-950 HU emphysema/bullae black
}

LOCALIZER_DESC_RE = re.compile(
    r"(^cal[\s_\-]|"
    r"\b(loc|localizer|scout|survey|topo|topogram|surview|calibration|asset[\s_\-]*cal|"
    r"scano|scanogram|3[\-\s]?pl|3[\-\s]?plane|smartprep|bolus[\s_\-]?track|"
    r"tracker|monitoring|dose[\s_\-]*(?:report|info|summary)|patient[\s_\-]*protocol|"
    r"exam[\s_\-]*summary|screen[\s_\-]*save)\b)",
    re.IGNORECASE,
)

CALIBRATION_ONLY_RE = re.compile(
    r"(^cal[\s_\-]|"
    r"\b(cal|calibration|asset|asset[\s_\-]*cal|pure|coil|shim|"
    r"smartprep|bolus[\s_\-]*track|"
    r"tracker|monitoring|dose[\s_\-]*(?:report|info|summary)|patient[\s_\-]*protocol|"
    r"exam[\s_\-]*summary|screen[\s_\-]*save)\b)",
    re.IGNORECASE,
)

THREE_PLANE_RE = re.compile(r"\b3[\-\s]?pl(?:ane)?\b", re.IGNORECASE)

RADIAL_THICK_RE = re.compile(
    r"\b(MRCP|MYELO(?:GRAM|GRAPHY)?|CHOLANG(?:IO|IOGRAM|IOGRAPHY)?|RADIAL|SLAB)\b",
    re.IGNORECASE,
)

SPINE_CONTEXT_RE = re.compile(
    r"(?:^|[^a-z0-9])(spine|spinal|cerv(?:ical)?|dors(?:al)?|thorac(?:ic)?|"
    r"lumb(?:ar|o|osacral)?|dorsolumbar|cervicodorsal|sacr(?:al|o|ococcygeal)?|"
    r"wss|whole[\s_\-]*spine|cvj|si[\s_\-]*j|conus|[cdl][\s_\-]*spine)(?:$|[^a-z0-9])",
    re.IGNORECASE,
)

MAX_TILES_PER_SHEET = 16


def _first_float(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, (list, tuple, MultiValue)):
        if not val:
            return None
        val = val[0]
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _float_list(val: Any) -> list[float] | None:
    if val is None:
        return None
    try:
        return [float(x) for x in val]
    except (TypeError, ValueError):
        return None


def _sanitize_slug(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", text.strip()).strip("_")
    return cleaned[:40] or "series"


def _validate_out_dir(out_dir: Path) -> Path:
    resolved = out_dir.resolve()
    if resolved == REPO_ROOT or REPO_ROOT in resolved.parents:
        raise ValueError(
            f"Refusing to write transient images inside {REPO_ROOT}. "
            r"Write ONLY to %TEMP%\agy_rad_ephemeral_<session>\."
        )
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def _infer_orientation(iop: list[float] | None, series_desc: str = "") -> tuple[str, np.ndarray | None, int, bool]:
    if not iop or len(iop) != 6:
        return "Unknown", None, -1, False
    row = np.array(iop[:3], dtype=np.float64)
    col = np.array(iop[3:6], dtype=np.float64)
    normal = np.cross(row, col)
    norm_len = float(np.linalg.norm(normal))
    if norm_len < 1e-6:
        return "Unknown", None, -1, False
    normal = normal / norm_len
    abs_n = np.abs(normal)
    idx = int(np.argmax(abs_n))

    desc_u = series_desc.upper()
    has_ax = bool(re.search(r"\b(AX|TRA)\b", desc_u))
    has_cor = bool(re.search(r"\bCOR\b", desc_u))
    has_sag = bool(re.search(r"\bSAG\b", desc_u))

    # Disambiguate ~45-degree oblique shoulder/hip coronal vs sagittal using SeriesDescription
    if abs_n[2] < 0.6 and abs(float(abs_n[0]) - float(abs_n[1])) < 0.25:
        if has_cor:
            idx = 1
        elif has_sag:
            idx = 0
    elif abs_n[2] >= 0.45 and has_ax and not (has_cor or has_sag):
        idx = 2

    base = ("Sagittal", "Coronal", "Axial")[idx]
    label = f"Oblique {base}" if abs_n[idx] < 0.96 else base

    is_mismatch = False
    if base == "Axial" and (has_cor or has_sag) and not has_ax:
        is_mismatch = True
    elif base == "Coronal" and (has_ax or has_sag) and not has_cor:
        is_mismatch = True
    elif base == "Sagittal" and (has_ax or has_cor) and not has_sag:
        is_mismatch = True

    return label, normal, idx, is_mismatch


def _direction_label(start_pos: list[float] | None, end_pos: list[float] | None, axis_idx: int) -> str:
    if start_pos is None or end_pos is None or axis_idx < 0:
        return ""
    delta = np.array(end_pos, dtype=np.float64) - np.array(start_pos, dtype=np.float64)
    if float(np.linalg.norm(delta)) < 1e-3:
        return ""
    sign = float(delta[axis_idx])
    if axis_idx == 0:
        return "R->L" if sign > 0 else "L->R"
    if axis_idx == 1:
        return "A->P" if sign > 0 else "P->A"
    return "I->S" if sign > 0 else "S->I"


def _select_ct_windows(ct_windows_arg: str, body_part: str, series_desc: str) -> list[str]:
    if ct_windows_arg.lower() != "auto":
        requested = [w.strip().lower() for w in ct_windows_arg.split(",") if w.strip()]
        valid = [w for w in requested if w in CT_WINDOW_PRESETS]
        return valid or ["soft", "lung", "bone"]

    ctx = f"{body_part} {series_desc}".upper().replace(".", "")
    if re.search(r"\b(HRCT|LUNG)\b", ctx) and not re.search(r"\b(MEDIAST|SOFT|ABDOM)\b", ctx):
        return ["lung"]
    if any(k in ctx for k in ("NECK", "THYROID", "LARYN", "PAROTID", "ORAL", "PHARYN")):
        return ["soft", "bone", "lung"]
    if any(k in ctx for k in ("HEAD", "BRAIN", "CRAN", "STROKE", "PNS", "SINUS", "ORBIT", "TEMPORAL")):
        return ["brain", "subdural", "stroke", "bone"]
    if any(k in ctx for k in ("CHEST", "THORAX", "LUNG", "HRCT", "CTPA", "PULM", "MEDIAST")):
        return ["lung", "soft", "bone"]
    if any(k in ctx for k in ("SPINE", "CERV", "DORS", "THORAC", "LUMB", "BONE", "SHOULDER", "KNEE", "HIP", "ELBOW", "WRIST", "ANKLE", "EXTREM")):
        return ["bone", "soft"]
    if any(k in ctx for k in ("ABDOM", "LIVER", "PANCREAS", "KIDNEY", "KUB", "PELVIS", "RENAL")):
        return ["soft", "liver", "bone"]
    return ["soft", "lung", "bone"]


def _filter_or_split_series(
    items: list[dict[str, Any]],
    study_body_part: str = "",
    study_protocol: str = "",
) -> tuple[list[tuple[list[dict[str, Any]], bool, str]], str | None]:
    """Evaluate localizer/calibration skipping and retain Coronal/Sagittal spine scouts.

    Returns (retained_subsets, skip_reason) where each retained subset is
    (subset_items, is_scout_retained, display_series_desc).
    """
    first = items[0]
    desc = first["series_desc"]
    if first["modality"] not in ("CT", "MR"):
        return [(items, False, desc)], None

    image_type = " ".join(first["image_type"]).upper()
    rows = first["rows"] or 0
    cols = first["cols"] or 0
    ps = first["pixel_spacing"]
    thick = first["slice_thickness"]

    if CALIBRATION_ONLY_RE.search(desc):
        return [], "calibration/protocol SeriesDescription"
    if rows and cols and rows <= 64 and cols <= 64 and not re.search(r"\b(DWI|ADC|DTI|ASL|PERF|SWI)\b", desc, re.IGNORECASE):
        return [], f"low-res calibration matrix ({rows}x{cols})"

    spine_ctx_text = f"{first['body_part']} {desc} {first['protocol']} {study_body_part} {study_protocol}"
    is_spine_study = bool(SPINE_CONTEXT_RE.search(spine_ctx_text))
    is_radial_thick = bool(RADIAL_THICK_RE.search(desc))

    normals = [it["normal"] for it in items if it["normal"] is not None]
    is_mixed_orient = (
        len(normals) >= 2
        and not is_radial_thick
        and min(abs(float(np.dot(normals[0], n))) for n in normals[1:]) < 0.35
    )
    is_3pl = bool(THREE_PLANE_RE.search(desc))

    if is_3pl or is_mixed_orient:
        if is_spine_study:
            cor_items = [it for it in items if it["orient_axis"] == 1]
            sag_items = [it for it in items if it["orient_axis"] == 0]
            retained: list[tuple[list[dict[str, Any]], bool, str]] = []
            if cor_items:
                retained.append((cor_items, True, f"{desc} - Coronal Scout" if desc else "Coronal Scout"))
            if sag_items:
                retained.append((sag_items, True, f"{desc} - Sagittal Scout" if desc else "Sagittal Scout"))
            if retained:
                return retained, None
        return [], "multi-plane localizer (mixed slice orientations)"

    is_scout = (
        ("LOCALIZER" in image_type or "SCOUT" in image_type)
        or bool(LOCALIZER_DESC_RE.search(desc))
        or bool(ps and thick and min(ps) >= 4.0 and thick >= 10.0 and not is_radial_thick)
    )
    if not is_scout:
        return [(items, False, desc)], None

    is_cor_or_sag = first["orient_axis"] in (0, 1) or bool(
        re.search(r"(?:^|[^a-z0-9])(cor(?:onal)?|sag(?:ittal)?|wss)(?:$|[^a-z0-9])", desc, re.IGNORECASE)
    )
    if is_spine_study and is_cor_or_sag:
        return [(items, True, desc)], None

    if "LOCALIZER" in image_type or "SCOUT" in image_type:
        return [], "localizer/scout ImageType"
    if LOCALIZER_DESC_RE.search(desc):
        return [], "localizer/calibration SeriesDescription"
    return [], f"coarse calibration grid (ps={ps[0]:.1f}mm, thick={thick:.1f}mm)"


def _compute_series_mr_window(
    sample_pairs: list[tuple[Path, int, int]],
    voi_mode: str = "auto",
) -> tuple[float, float] | None:
    """Compute a consistent series-level robust percentile (lo, hi) window for MR stacks lacking DICOM VOI."""
    if not sample_pairs:
        return None
    probe_path = sample_pairs[len(sample_pairs) // 2][0]
    try:
        probe_ds = pydicom.dcmread(probe_path, stop_before_pixels=True, specific_tags=["WindowCenter", "WindowWidth", "SamplesPerPixel"])
        if int(probe_ds.get("SamplesPerPixel", 1) or 1) > 1:
            return None
        wc = _first_float(probe_ds.get("WindowCenter"))
        ww = _first_float(probe_ds.get("WindowWidth"))
        if voi_mode != "percentile" and wc is not None and ww is not None and ww > 1.0:
            return None
    except Exception:
        return None

    n = len(sample_pairs)
    pick_idxs = np.unique(np.round(np.linspace(0, n - 1, min(8, n))).astype(int)).tolist()
    lows: list[float] = []
    highs: list[float] = []
    for idx in pick_idxs:
        dcm_path, frame_idx, _ = sample_pairs[idx]
        try:
            ds = pydicom.dcmread(dcm_path, force=False)
            num_frames = int(ds.get("NumberOfFrames", 1) or 1)
            if num_frames > 1:
                from pydicom.pixels import pixel_array as read_frame_array
                arr = read_frame_array(dcm_path, index=frame_idx, raw=False)
            else:
                arr = ds.pixel_array
            data = arr.astype(np.float32)
            slope = _first_float(ds.get("RescaleSlope"))
            intercept = _first_float(ds.get("RescaleIntercept"))
            if slope is not None and intercept is not None:
                data = data * slope + intercept
            p_lo, p_hi = np.percentile(data, (1.0, 99.5))
            if p_hi > p_lo:
                lows.append(float(p_lo))
                highs.append(float(p_hi))
        except Exception:
            continue
    if not lows or not highs:
        return None
    lo = float(np.median(lows))
    hi = float(np.percentile(highs, 85))
    return (lo, hi) if hi > lo else None


def _split_mixed_series(
    series_map: dict[str, list[dict[str, Any]]],
) -> dict[str, list[dict[str, Any]]]:
    """Split mixed echo/b-value/dynamic-phase stacks sharing a SeriesInstanceUID when slice positions overlap."""
    out: dict[str, list[dict[str, Any]]] = {}
    for uid, items in series_map.items():
        if len(items) < 4:
            out[uid] = items
            continue
        projs = [round(it["proj"], 1) for it in items if it["proj"] is not None]
        has_overlap = len(projs) >= 4 and len(set(projs)) < len(projs) * 0.85
        if not has_overlap:
            out[uid] = items
            continue

        buckets: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
        for it in items:
            key = (it.get("b_val"), it.get("echo_num"), it.get("acq_num"), it.get("trigger_time"))
            buckets[key].append(it)

        if len(buckets) <= 1 or len(buckets) > 12:
            out[uid] = items
            continue

        for b_idx, (key, sub_items) in enumerate(sorted(buckets.items(), key=lambda kv: str(kv[0])), start=1):
            b_val, echo_num, acq_num, trig = key
            tags: list[str] = []
            if b_val is not None:
                tags.append(f"b={int(b_val) if float(b_val).is_integer() else b_val}")
            if echo_num is not None and len({k[1] for k in buckets}) > 1:
                tags.append(f"E{int(echo_num) if float(echo_num).is_integer() else echo_num}")
            if acq_num is not None and len({k[2] for k in buckets}) > 1:
                tags.append(f"Acq{int(acq_num) if float(acq_num).is_integer() else acq_num}")
            if trig is not None and len({k[3] for k in buckets}) > 1:
                tags.append(f"T{int(trig)}")
            suffix = f" [{' '.join(tags)}]" if tags else f" [Sub{b_idx}]"
            for si in sub_items:
                si["series_desc"] = f"{si['series_desc']}{suffix}".strip()
                si["sub_idx"] = b_idx
            out[f"{uid}__sub{b_idx}"] = sub_items
    return out


def _render_pixel_to_rgb(
    dcm_path: Path,
    frame_idx: int,
    modality: str,
    window_override: tuple[float, float] | None = None,
    voi_mode: str = "auto",
    mask_top_px: int = 0,
    series_lohi_fallback: tuple[float, float] | None = None,
) -> Image.Image:
    ds = pydicom.dcmread(dcm_path, force=False)
    samples = int(ds.get("SamplesPerPixel", 1) or 1)
    photometric = str(ds.get("PhotometricInterpretation", "MONOCHROME2"))
    num_frames = int(ds.get("NumberOfFrames", 1) or 1)

    if num_frames > 1:
        from pydicom.pixels import pixel_array as read_frame_array
        arr = read_frame_array(dcm_path, index=frame_idx, raw=False)
    else:
        arr = ds.pixel_array

    if samples > 1 or photometric == "PALETTE COLOR":
        if photometric == "PALETTE COLOR":
            from pydicom.pixels import apply_color_lut
            arr = apply_color_lut(arr, ds)
        elif photometric.startswith("YBR") and num_frames == 1:
            from pydicom.pixels import convert_color_space
            arr = convert_color_space(arr, photometric, "RGB")
        arr_u8 = np.clip(arr, 0, 255).astype(np.uint8)
        img = Image.fromarray(arr_u8).convert("RGB")
    else:
        data = arr.astype(np.float32)
        slope = _first_float(ds.get("RescaleSlope"))
        intercept = _first_float(ds.get("RescaleIntercept"))
        if slope is not None and intercept is not None:
            data = data * slope + intercept

        if window_override is not None:
            wc, ww = window_override
            lo, hi = wc - ww / 2.0, wc + ww / 2.0
        else:
            wc = _first_float(ds.get("WindowCenter"))
            ww = _first_float(ds.get("WindowWidth"))
            if voi_mode == "percentile" or wc is None or ww is None or ww <= 1.0:
                if series_lohi_fallback is not None:
                    lo, hi = series_lohi_fallback
                else:
                    lo, hi = np.percentile(data, (0.5, 99.5))
                    if hi <= lo:
                        lo, hi = float(data.min()), float(data.max())
            else:
                lo, hi = wc - ww / 2.0, wc + ww / 2.0

        if hi <= lo:
            scaled = np.zeros_like(data, dtype=np.uint8)
        else:
            scaled = np.clip((data - lo) / (hi - lo) * 255.0, 0.0, 255.0).astype(np.uint8)

        if photometric == "MONOCHROME1":
            scaled = 255 - scaled

        img = Image.fromarray(scaled, mode="L").convert("RGB")

    burned = str(ds.get("BurnedInAnnotation", "")).upper() == "YES"
    img_type_str = " ".join(str(x) for x in (ds.get("ImageType") or [])).upper()
    default_mask = burned or modality.upper() in ("US", "CR", "DX") or "SECONDARY" in img_type_str
    if mask_top_px < 0:
        banner_px = 0
    else:
        banner_px = mask_top_px if mask_top_px > 0 else (max(24, int(img.height * 0.10)) if default_mask else 0)
    if banner_px > 0:
        draw = ImageDraw.Draw(img)
        draw.rectangle([(0, 0), (img.width, min(banner_px, img.height))], fill=(0, 0, 0))
    return img


def _load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for name in ("arial.ttf", "DejaVuSans.ttf", "consola.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _fit_tile(
    img: Image.Image,
    tile_size: int,
    pixel_spacing: list[float] | None = None,
    grid_mm: float = 0.0,
) -> Image.Image:
    if img.width == tile_size and img.height == tile_size:
        resized = img
        scale = 1.0
    else:
        scale = min(tile_size / img.width, tile_size / img.height)
        new_w = max(1, int(round(img.width * scale)))
        new_h = max(1, int(round(img.height * scale)))
        resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    if grid_mm > 0 and pixel_spacing and len(pixel_spacing) >= 2:
        scaled_ps = [pixel_spacing[0] / scale, pixel_spacing[1] / scale]
        resized = _overlay_mm_grid(resized, scaled_ps, grid_mm)

    if resized.width == tile_size and resized.height == tile_size:
        return resized
    canvas = Image.new("RGB", (tile_size, tile_size), (0, 0, 0))
    canvas.paste(resized, ((tile_size - resized.width) // 2, (tile_size - resized.height) // 2))
    return canvas


def _build_contact_sheet(
    tiles: list[tuple[Image.Image, str]],
    header_text: str,
    out_path: Path,
    tile_size: int,
    pixel_spacing: list[float] | None = None,
    grid_mm: float = 0.0,
) -> None:
    n = len(tiles)
    ncols = 1 if n == 1 else (2 if n <= 4 else (3 if n <= 9 else 4))
    nrows = (n + ncols - 1) // ncols
    header_h = 34
    pad = 4

    sheet_w = ncols * tile_size + (ncols + 1) * pad
    sheet_h = header_h + nrows * tile_size + (nrows + 1) * pad
    sheet = Image.new("RGB", (sheet_w, sheet_h), (18, 18, 22))
    draw = ImageDraw.Draw(sheet)

    header_font = _load_font(16)
    for fsize in (16, 13, 11):
        cand_font = _load_font(fsize)
        hb = draw.textbbox((0, 0), header_text, font=cand_font)
        header_font = cand_font
        if (hb[2] - hb[0]) <= sheet_w - 20:
            break
    tile_font = _load_font(15)
    draw.text((10, 8), header_text, fill=(235, 240, 245), font=header_font)

    for idx, (img, label) in enumerate(tiles):
        r = idx // ncols
        c = idx % ncols
        x0 = pad + c * (tile_size + pad)
        y0 = header_h + pad + r * (tile_size + pad)
        tile = _fit_tile(img, tile_size, pixel_spacing=pixel_spacing, grid_mm=grid_mm)
        sheet.paste(tile, (x0, y0))

        bbox = draw.textbbox((0, 0), label, font=tile_font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.rectangle([(x0 + 3, y0 + 3), (x0 + tw + 11, y0 + th + 9)], fill=(0, 0, 0))
        draw.text((x0 + 7, y0 + 5), label, fill=(255, 230, 120), font=tile_font)

    sheet.save(out_path, format="PNG", optimize=True)


def _overlay_mm_grid(img: Image.Image, pixel_spacing: list[float] | None, grid_mm: float) -> Image.Image:
    if not pixel_spacing or len(pixel_spacing) < 2 or grid_mm <= 0:
        return img
    step_y = grid_mm / pixel_spacing[0]
    step_x = grid_mm / pixel_spacing[1]
    if step_x < 4 or step_y < 4:
        return img
    out = img.copy()
    draw = ImageDraw.Draw(out)
    x = step_x
    while x < out.width:
        xi = int(round(x))
        draw.line([(xi, 0), (xi, out.height)], fill=(0, 180, 180), width=1)
        x += step_x
    y = step_y
    while y < out.height:
        yi = int(round(y))
        draw.line([(0, yi), (out.width, yi)], fill=(0, 180, 180), width=1)
        y += step_y
    return out


def _load_rescaled_array(dcm_path: Path, frame_idx: int = 0) -> tuple[np.ndarray, Any]:
    ds = pydicom.dcmread(dcm_path)
    arr = ds.pixel_array
    if arr.ndim == 3 and int(ds.get("NumberOfFrames", 1) or 1) > 1:
        arr = arr[min(frame_idx, arr.shape[0] - 1)]
    elif arr.ndim == 4:
        arr = arr[min(frame_idx, arr.shape[0] - 1)]
    if arr.ndim == 3:
        arr = arr.mean(axis=-1)
    data = arr.astype(np.float32)
    slope = _first_float(ds.get("RescaleSlope")) or 1.0
    intercept = _first_float(ds.get("RescaleIntercept")) or 0.0
    return data * slope + intercept, ds


def _scale_array_to_rgb(arr: np.ndarray, lo: float, hi: float) -> Image.Image:
    if hi <= lo:
        scaled = np.zeros_like(arr, dtype=np.uint8)
    else:
        scaled = np.clip((arr - lo) / (hi - lo) * 255.0, 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(scaled, mode="L").convert("RGB")


def _render_slab_projection_sheet(
    items: list[dict[str, Any]],
    mode: str,
    slab_mm: float,
    out_path: Path,
    series_num: int,
    series_desc: str,
    tile_size: int = 512,
    modality: str = "MR",
    window_override: tuple[float, float] | None = None,
) -> dict[str, Any] | None:
    """Render overlapping MIP or MinIP slab sheet (up to 16 slabs) for vessels/nodules/SWI."""
    n = len(items)
    if n < 4 or slab_mm <= 0:
        return None
    step_mm = items[0].get("spacing_between") or items[0].get("slice_thickness") or 1.5
    step_mm = max(0.3, float(step_mm))
    slab_slices = max(2, min(n, int(round(slab_mm / step_mm))))
    max_slabs = min(16, max(1, n - slab_slices + 1))
    starts = np.unique(np.round(np.linspace(0, max(0, n - slab_slices), max_slabs)).astype(int)).tolist()

    slab_arrays: list[tuple[np.ndarray, str]] = []
    for s_idx in starts:
        e_idx = min(n, s_idx + slab_slices)
        stack: list[np.ndarray] = []
        ref_shape: tuple[int, int] | None = None
        for it in items[s_idx:e_idx]:
            try:
                arr, _ = _load_rescaled_array(it["path"])
            except Exception:
                continue
            if ref_shape is None:
                ref_shape = arr.shape
            if arr.shape == ref_shape:
                stack.append(arr)
        if not stack:
            continue
        vol = np.stack(stack, axis=0)
        proj = np.max(vol, axis=0) if mode == "mip" else np.min(vol, axis=0)
        i0 = items[s_idx]["inst_num"] or (s_idx + 1)
        i1 = items[e_idx - 1]["inst_num"] or e_idx
        lbl = f"{'MIP' if mode == 'mip' else 'MinIP'} I{i0}-{i1}"
        slab_arrays.append((proj, lbl))

    if not slab_arrays:
        return None

    if window_override is not None and modality == "CT":
        wc, ww = window_override
        lo, hi = wc - ww / 2.0, wc + ww / 2.0
    else:
        pooled = np.concatenate([a.ravel()[:: max(1, a.size // 4096)] for a, _ in slab_arrays])
        pos = pooled[pooled > 0]
        ref = pos if pos.size > 64 else pooled
        lo, hi = float(np.percentile(ref, 0.5)), float(np.percentile(ref, 99.5))
        if hi <= lo:
            lo, hi = float(pooled.min()), float(pooled.max())

    tiles = [(_scale_array_to_rgb(a, lo, hi), lbl) for a, lbl in slab_arrays]
    hdr = f"S{series_num} | {series_desc} | {mode.upper()} {slab_mm:.0f}mm ({slab_slices} slices/slab, {len(tiles)} slabs)"
    _build_contact_sheet(tiles, hdr, out_path, tile_size=tile_size, pixel_spacing=items[0].get("pixel_spacing"), grid_mm=0.0)
    return {"mode": mode, "slab_mm": slab_mm, "slices_per_slab": slab_slices, "slab_count": len(tiles), "path": str(out_path)}


def _render_subtraction_series(
    pre_items: list[dict[str, Any]],
    post_items: list[dict[str, Any]],
    out_dir: Path,
    tile_size: int = 512,
) -> dict[str, Any] | None:
    """Deterministic pre- vs post-contrast subtraction sheets (Post_norm - Pre_norm >= 0)."""
    if not pre_items or not post_items:
        return None
    tol_mm = max(float(post_items[0].get("slice_thickness") or 3.0), 3.5)
    matched: list[tuple[dict[str, Any], dict[str, Any]]] = []
    use_proj = all(it.get("proj") is not None for it in pre_items) and all(it.get("proj") is not None for it in post_items)
    if use_proj:
        pre_projs = np.array([float(it["proj"]) for it in pre_items], dtype=np.float64)
        for post_it in post_items:
            dists = np.abs(pre_projs - float(post_it["proj"]))
            best_idx = int(np.argmin(dists))
            if float(dists[best_idx]) <= tol_mm:
                matched.append((pre_items[best_idx], post_it))
    elif len(pre_items) == len(post_items):
        matched = list(zip(pre_items, post_items))

    if not matched:
        return None

    if len(matched) > 32:
        idxs = np.unique(np.round(np.linspace(0, len(matched) - 1, 32)).astype(int)).tolist()
        matched = [matched[i] for i in idxs]

    diffs: list[tuple[np.ndarray, str]] = []
    for pre_it, post_it in matched:
        try:
            pre_arr, _ = _load_rescaled_array(pre_it["path"])
            post_arr, _ = _load_rescaled_array(post_it["path"])
        except Exception:
            continue
        if pre_arr.shape != post_arr.shape:
            pre_pil = Image.fromarray(pre_arr, mode="F").resize((post_arr.shape[1], post_arr.shape[0]), Image.Resampling.BILINEAR)
            pre_arr = np.asarray(pre_pil, dtype=np.float32)
        pre_pos = pre_arr[pre_arr > 0]
        post_pos = post_arr[post_arr > 0]
        pre_scale = float(np.percentile(pre_pos, 98.0)) if pre_pos.size > 32 else max(1.0, float(pre_arr.max()))
        post_scale = float(np.percentile(post_pos, 98.0)) if post_pos.size > 32 else max(1.0, float(post_arr.max()))
        if pre_scale <= 1e-6 or post_scale <= 1e-6:
            continue
        diff = np.clip((post_arr / post_scale) - (pre_arr / pre_scale), 0.0, None)
        inst_p = post_it["inst_num"] or 0
        diffs.append((diff, f"SUB I{inst_p}"))

    if not diffs:
        return None

    pooled = np.concatenate([d.ravel()[:: max(1, d.size // 4096)] for d, _ in diffs])
    pos = pooled[pooled > 0]
    lo = float(np.percentile(pos, 5.0)) if pos.size > 64 else 0.0
    hi = float(np.percentile(pos, 99.5)) if pos.size > 64 else max(1e-3, float(pooled.max()))
    tiles = [(_scale_array_to_rgb(d, lo, hi), lbl) for d, lbl in diffs]

    pre_sn = pre_items[0]["series_num"]
    post_sn = post_items[0]["series_num"]
    pages = [tiles[i : i + MAX_TILES_PER_SHEET] for i in range(0, len(tiles), MAX_TILES_PER_SHEET)]
    sheet_paths: list[str] = []
    for p_idx, page_tiles in enumerate(pages, 1):
        p_suf = f"_p{p_idx:02d}" if len(pages) > 1 else ""
        out_png = out_dir / f"SUB_S{post_sn:02d}_minus_S{pre_sn:02d}{p_suf}.png"
        hdr = f"SUBTRACTION S{post_sn} - S{pre_sn} | {post_items[0]['series_desc']} | P{p_idx}/{len(pages)} ({len(page_tiles)} tiles)"
        _build_contact_sheet(page_tiles, hdr, out_png, tile_size=tile_size, pixel_spacing=post_items[0].get("pixel_spacing"), grid_mm=0.0)
        sheet_paths.append(str(out_png))
    return {"pre_series": pre_sn, "post_series": post_sn, "matched_slices": len(diffs), "sheets": sheet_paths}


def _parse_slice_ref(ref: str) -> tuple[int, int] | None:
    m = re.match(r"^S?(\d+)[#:](\d+)$", ref.strip(), re.I)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def _find_slice_item(items: list[dict[str, Any]], inst_num: int) -> dict[str, Any] | None:
    for it in items:
        if it.get("inst_num") == inst_num:
            return it
    if 1 <= inst_num <= len(items):
        return items[inst_num - 1]
    return None


def _measure_roi_stats(series_lookup: dict[int, list[dict[str, Any]]], spec: str) -> dict[str, Any]:
    """Quantitative pixel readout (mean/SD/min/max/percentiles in HU or MR/ADC units) for S<sn>#<inst>:x0,y0,x1,y1."""
    parts = spec.rsplit(":", 1)
    if len(parts) != 2:
        return {"spec": spec, "ok": False, "error": "Expected format S<sn>#<inst>:x0,y0,x1,y1"}
    parsed = _parse_slice_ref(parts[0])
    coords = [c.strip() for c in parts[1].split(",") if c.strip()]
    if not parsed or len(coords) != 4:
        return {"spec": spec, "ok": False, "error": "Invalid series/slice or box coordinates"}
    sn, inst = parsed
    items = series_lookup.get(sn)
    if not items:
        return {"spec": spec, "ok": False, "error": f"Series S{sn} not found"}
    item = _find_slice_item(items, inst)
    if not item:
        return {"spec": spec, "ok": False, "error": f"Slice #{inst} not found in S{sn}"}
    try:
        x0, y0, x1, y1 = [float(c) for c in coords]
    except ValueError:
        return {"spec": spec, "ok": False, "error": "Non-numeric ROI box"}
    arr, _ = _load_rescaled_array(item["path"])
    h, w = arr.shape[:2]
    cx0 = max(0, min(w - 1, int(round(min(x0, x1) * w))))
    cx1 = max(cx0 + 1, min(w, int(round(max(x0, x1) * w))))
    cy0 = max(0, min(h - 1, int(round(min(y0, y1) * h))))
    cy1 = max(cy0 + 1, min(h, int(round(max(y0, y1) * h))))
    patch = arr[cy0:cy1, cx0:cx1]
    ps = item.get("pixel_spacing")
    area_mm2 = round(float(patch.size * ps[0] * ps[1]), 2) if (ps and len(ps) >= 2) else None
    units = "HU" if item.get("modality") == "CT" else "MR_signal_or_ADC"
    return {
        "spec": spec,
        "ok": True,
        "series_number": sn,
        "series_description": item.get("series_desc", ""),
        "instance_number": item.get("inst_num") or inst,
        "units": units,
        "pixel_count": int(patch.size),
        "area_mm2": area_mm2,
        "mean": round(float(np.mean(patch)), 2),
        "std": round(float(np.std(patch)), 2),
        "min": round(float(np.min(patch)), 2),
        "p10": round(float(np.percentile(patch, 10)), 2),
        "p50": round(float(np.percentile(patch, 50)), 2),
        "p90": round(float(np.percentile(patch, 90)), 2),
        "max": round(float(np.max(patch)), 2),
    }


def _compute_lps_point(item: dict[str, Any], norm_x: float, norm_y: float) -> np.ndarray | None:
    """Compute 3D DICOM LPS coordinate from normalized (x, y) in [0..1] on a slice."""
    ipp = item.get("ipp")
    iop = item.get("iop")
    ps = item.get("pixel_spacing")
    rows = int(item.get("rows") or 0)
    cols = int(item.get("cols") or 0)
    if not ipp or not iop or len(iop) != 6 or not ps or len(ps) < 2 or rows <= 0 or cols <= 0:
        return None
    row_vec = np.array(iop[:3], dtype=np.float64)
    col_vec = np.array(iop[3:6], dtype=np.float64)
    col_px = float(norm_x) * cols
    row_px = float(norm_y) * rows
    return np.array(ipp, dtype=np.float64) + (col_px * float(ps[1])) * row_vec + (row_px * float(ps[0])) * col_vec


def _project_lps_to_pixel(item: dict[str, Any], lps: np.ndarray) -> tuple[float, float, float] | None:
    """Project 3D LPS coordinate onto a target slice, returning (u_px, v_px, dist_to_plane_mm)."""
    ipp = item.get("ipp")
    iop = item.get("iop")
    ps = item.get("pixel_spacing")
    normal = item.get("normal")
    if not ipp or not iop or len(iop) != 6 or not ps or len(ps) < 2 or normal is None:
        return None
    row_vec = np.array(iop[:3], dtype=np.float64)
    col_vec = np.array(iop[3:6], dtype=np.float64)
    delta = lps - np.array(ipp, dtype=np.float64)
    dist_mm = abs(float(np.dot(delta, normal)))
    u_px = float(np.dot(delta, row_vec)) / float(ps[1])
    v_px = float(np.dot(delta, col_vec)) / float(ps[0])
    return u_px, v_px, dist_mm


def _draw_open_crosshair(img: Image.Image, u_px: float, v_px: float) -> Image.Image:
    out = img.copy()
    draw = ImageDraw.Draw(out)
    cx, cy = int(round(u_px)), int(round(v_px))
    gap, arm = 10, 26
    color = (0, 235, 255)
    draw.line([(cx - arm, cy), (cx - gap, cy)], fill=color, width=2)
    draw.line([(cx + gap, cy), (cx + arm, cy)], fill=color, width=2)
    draw.line([(cx, cy - arm), (cx, cy - gap)], fill=color, width=2)
    draw.line([(cx, cy + gap), (cx, cy + arm)], fill=color, width=2)
    return out


def _render_sync_point_sheets(
    diagnostic_groups: list[tuple[int, str, list[dict[str, Any]]]],
    spec: str,
    out_dir: Path,
    voi_mode: str,
    mask_top_px: int,
) -> dict[str, Any]:
    """Project a 3D LPS point from S<sn>#<inst>:x,y onto all orthogonal diagnostic series."""
    parts = spec.rsplit(":", 1)
    if len(parts) != 2:
        return {"ok": False, "spec": spec, "error": "Expected format S<sn>#<inst>:x,y"}
    parsed = _parse_slice_ref(parts[0])
    xy = [c.strip() for c in parts[1].split(",") if c.strip()]
    if not parsed or len(xy) != 2:
        return {"ok": False, "spec": spec, "error": "Invalid sync point specification"}
    src_sn, src_inst = parsed
    try:
        nx, ny = float(xy[0]), float(xy[1])
    except ValueError:
        return {"ok": False, "spec": spec, "error": "Non-numeric x,y"}

    src_item: dict[str, Any] | None = None
    for sn, _, items in diagnostic_groups:
        if sn == src_sn:
            src_item = _find_slice_item(items, src_inst)
            if src_item:
                break
    if not src_item:
        return {"ok": False, "spec": spec, "error": f"Source S{src_sn}#{src_inst} not found"}

    lps = _compute_lps_point(src_item, nx, ny)
    if lps is None:
        return {"ok": False, "spec": spec, "error": "Source slice missing IPP/IOP/PixelSpacing"}

    clean_tiles: list[tuple[Image.Image, str]] = []
    cross_tiles: list[tuple[Image.Image, str]] = []
    matches: list[dict[str, Any]] = []
    for sn, desc, items in diagnostic_groups:
        best: tuple[float, dict[str, Any], float, float] | None = None
        for it in items:
            proj_res = _project_lps_to_pixel(it, lps)
            if proj_res is None:
                continue
            u_px, v_px, dist_mm = proj_res
            if best is None or dist_mm < best[0]:
                best = (dist_mm, it, u_px, v_px)
        if best is None:
            continue
        dist_mm, best_it, u_px, v_px = best
        tol = max(float(best_it.get("slice_thickness") or 5.0) * 1.5, 6.0)
        if dist_mm > tol:
            continue
        if not (-20 <= u_px <= best_it["cols"] + 20 and -20 <= v_px <= best_it["rows"] + 20):
            continue
        img = _render_pixel_to_rgb(best_it["path"], 0, best_it["modality"], voi_mode=voi_mode, mask_top_px=mask_top_px)
        inst_b = best_it["inst_num"] or 0
        lbl = f"S{sn}#I{inst_b} ({best_it['orient_label'][:3]})"
        clean_tiles.append((img, lbl))
        cross_tiles.append((_draw_open_crosshair(img, u_px, v_px), lbl))
        matches.append(
            {
                "series_number": sn,
                "series_description": desc,
                "orientation": best_it["orient_label"],
                "instance_number": inst_b,
                "dist_mm": round(dist_mm, 2),
                "norm_x": round(u_px / max(1, best_it["cols"]), 4),
                "norm_y": round(v_px / max(1, best_it["rows"]), 4),
            }
        )
        if len(matches) >= 9:
            break

    if not clean_tiles:
        return {"ok": False, "spec": spec, "error": "No intersecting diagnostic slices found for LPS point"}

    clean_png = out_dir / f"SYNC_S{src_sn:02d}_I{src_inst}_clean.png"
    cross_png = out_dir / f"SYNC_S{src_sn:02d}_I{src_inst}_crosshair.png"
    hdr = f"3D LPS SYNC from S{src_sn}#I{src_inst} ({nx:.2f},{ny:.2f}) | LPS=({lps[0]:.1f},{lps[1]:.1f},{lps[2]:.1f})"
    _build_contact_sheet(clean_tiles, hdr + " | CLEAN", clean_png, tile_size=768)
    _build_contact_sheet(cross_tiles, hdr + " | CROSSHAIR", cross_png, tile_size=768)
    return {
        "ok": True,
        "source": spec,
        "lps_mm": [round(float(x), 2) for x in lps],
        "clean_sheet": str(clean_png),
        "crosshair_sheet": str(cross_png),
        "matches": matches,
    }


# ---------------------------------------------------------------------------
# Full-coverage helpers (2026-12 upgrade): every acquired slice is shown once,
# either as its own tile or inside a contiguous slab whose label lists the
# exact instance range it contains. Triage is an index, never a skip.
# ---------------------------------------------------------------------------

THIN_SPACING_MM = 2.5  # stacks spaced closer than this are shown as contiguous slabs


def _series_spacing_mm(items: list[dict[str, Any]]) -> float | None:
    """Median gap between consecutive slice positions along the slice normal."""
    projs = sorted(it["proj"] for it in items if it.get("proj") is not None)
    if len(projs) < 3:
        return items[0].get("spacing_between") or items[0].get("slice_thickness")
    gaps = np.diff(np.asarray(projs, dtype=np.float64))
    gaps = gaps[gaps > 1e-3]
    if gaps.size == 0:
        return items[0].get("spacing_between") or items[0].get("slice_thickness")
    return float(np.median(gaps))


def _series_z_range(items: list[dict[str, Any]]) -> tuple[float, float] | None:
    projs = [it["proj"] for it in items if it.get("proj") is not None]
    if len(projs) < 2:
        return None
    return float(min(projs)), float(max(projs))


def _find_covering_series(
    thin_key: str,
    thin_items: list[dict[str, Any]],
    candidates: dict[str, list[dict[str, Any]]],
) -> int | None:
    """Return the SeriesNumber of a thicker, fully rendered series of the same plane that
    spans >=85% of this thin stack (e.g. '5mm Chest' covering 'Thin For Rfmt').
    The nearest SeriesNumber wins so each contrast phase pairs with its own recon."""
    t0 = thin_items[0]
    tz = _series_z_range(thin_items)
    if tz is None or t0.get("normal") is None:
        return None
    t_len = max(1e-3, tz[1] - tz[0])
    best: tuple[int, int] | None = None
    for key, items in candidates.items():
        if key == thin_key:
            continue
        f = items[0]
        if f.get("modality") != t0.get("modality") or f.get("normal") is None:
            continue
        if f.get("orient_label") != t0.get("orient_label"):
            continue
        sp = _series_spacing_mm(items)
        if sp is None or sp < THIN_SPACING_MM or len(items) < 8:
            continue
        cz = _series_z_range(items)
        if cz is None:
            continue
        overlap = max(0.0, min(tz[1], cz[1]) - max(tz[0], cz[0]))
        if overlap / t_len < 0.85:
            continue
        # recon series usually follow their source series, so ties go to the later number
        dist = abs(int(f["series_num"]) - int(t0["series_num"])) * 2 + (0 if int(f["series_num"]) > int(t0["series_num"]) else 1)
        if best is None or dist < best[0]:
            best = (dist, int(f["series_num"]))
    return best[1] if best else None


def _load_ct_volume(items: list[dict[str, Any]], downsample: int = 1) -> tuple[np.ndarray, list[int]] | None:
    """Load a sorted single-frame CT stack as an HU volume (int16), optionally downsampled in-plane."""
    arrs: list[np.ndarray] = []
    insts: list[int] = []
    ref_shape: tuple[int, int] | None = None
    for idx, it in enumerate(items):
        try:
            arr, _ = _load_rescaled_array(it["path"])
        except Exception:
            continue
        if arr.ndim != 2:
            continue
        if ref_shape is None:
            ref_shape = arr.shape
        if arr.shape != ref_shape:
            continue
        if downsample > 1:
            h = (arr.shape[0] // downsample) * downsample
            w = (arr.shape[1] // downsample) * downsample
            arr = arr[:h, :w].reshape(h // downsample, downsample, w // downsample, downsample).mean(axis=(1, 3))
        arrs.append(np.clip(arr, -1024, 3071).astype(np.int16))
        insts.append(int(it["inst_num"] or (idx + 1)))
    if not arrs:
        return None
    return np.stack(arrs, axis=0), insts


def _project_slab(vol: np.ndarray, mode: str, axis: int = 0) -> np.ndarray:
    if mode == "mip":
        return vol.max(axis=axis).astype(np.float32)
    if mode == "minip":
        return vol.min(axis=axis).astype(np.float32)
    return vol.astype(np.float32).mean(axis=axis)


def _paginate_and_save(
    tiles: list[tuple[Image.Image, str]],
    header_base: str,
    out_stem: Path,
    tile_size: int,
    tiles_per_sheet: int,
    pixel_spacing: list[float] | None,
) -> list[str]:
    paths: list[str] = []
    pages = [tiles[i : i + tiles_per_sheet] for i in range(0, len(tiles), tiles_per_sheet)]
    for p_idx, page in enumerate(pages, 1):
        suffix = f"_p{p_idx:02d}" if len(pages) > 1 else ""
        hdr = f"{header_base} | P{p_idx}/{len(pages)}" if len(pages) > 1 else header_base
        out = out_stem.parent / f"{out_stem.name}{suffix}.png"
        _build_contact_sheet(page, hdr, out, tile_size=tile_size, pixel_spacing=pixel_spacing, grid_mm=0.0)
        paths.append(str(out))
    return paths


def _render_contiguous_slabs(
    vol: np.ndarray,
    insts: list[int],
    spacing_mm: float,
    slab_mm: float,
    mode: str,
    window: tuple[float, float],
    out_stem: Path,
    header_base: str,
    tile_size: int,
    tiles_per_sheet: int,
    pixel_spacing: list[float] | None,
    keep_slices: list[bool] | None = None,
) -> tuple[list[str], list[str]]:
    """Non-overlapping slabs that together contain 100% of the slices (no gaps)."""
    n = vol.shape[0]
    per = max(1, int(round(slab_mm / max(0.3, spacing_mm))))
    wc, ww = window
    lo, hi = wc - ww / 2.0, wc + ww / 2.0
    tiles: list[tuple[Image.Image, str]] = []
    labels: list[str] = []
    tag = {"mip": "MIP", "minip": "MinIP"}.get(mode, "AVG")
    for s in range(0, n, per):
        e = min(n, s + per)
        if keep_slices is not None and not any(keep_slices[s:e]):
            continue
        proj = _project_slab(vol[s:e], mode)
        lbl = f"{tag} I{insts[s]}-{insts[e - 1]}" if e - s > 1 else f"I{insts[s]}"
        tiles.append((_scale_array_to_rgb(proj, lo, hi), lbl))
        labels.append(lbl)
    if not tiles:
        return [], []
    scope = f"100% of {n} slices" if keep_slices is None else "only slabs containing lung"
    hdr = f"{header_base} | {tag} {slab_mm:.0f}mm contiguous slabs ({per} slices each, {len(tiles)} slabs = {scope})"
    return _paginate_and_save(tiles, hdr, out_stem, tile_size, tiles_per_sheet, pixel_spacing), labels


def _render_ct_mpr_sheets(
    vol: np.ndarray,
    spacing_mm: float,
    pixel_spacing: list[float] | None,
    downsample: int,
    windows: list[tuple[str, tuple[float, float]]],
    out_dir: Path,
    sn: int,
    slug: str,
    tile_size: int,
    tiles_per_sheet: int,
    sag_window_names: tuple[str, ...] = ("bone", "soft"),
    cor_window_names: tuple[str, ...] = ("soft", "lung"),
) -> list[str]:
    """Reformat an axial thin CT stack into sagittal (central 70 mm, spine/airway/sternum)
    and coronal (whole AP extent, contiguous) slab sheets when the scanner sent none."""
    if vol.shape[0] < 24 or not pixel_spacing:
        return []
    px = float(pixel_spacing[0]) * downsample
    nz, ny, nx = vol.shape
    z_scale = spacing_mm / px  # output rows per input slice so the image keeps true proportions
    out_h = max(8, int(round(nz * z_scale)))
    body = vol > -400
    cols_body = np.where(body.any(axis=(0, 1)))[0]
    rows_body = np.where(body.any(axis=(0, 2)))[0]
    if cols_body.size == 0 or rows_body.size == 0:
        return []
    # sagittal: centre on the posterior-midline bony mass (spine) when visible
    bone_cols = np.where((vol > 250).sum(axis=(0, 1)) > 0)[0]
    x_mid = int(np.median(bone_cols)) if bone_cols.size else int((cols_body[0] + cols_body[-1]) / 2)
    half = int(round(35.0 / px))
    xs0, xs1 = max(0, x_mid - half), min(nx, x_mid + half)
    sag_per = max(1, int(round(5.0 / px)))
    cor_n = 12
    y0, y1 = int(rows_body[0]), int(rows_body[-1]) + 1
    cor_per = max(1, int(np.ceil((y1 - y0) / cor_n)))
    win_lookup = dict(windows)
    for name in set(sag_window_names) | set(cor_window_names):
        if name not in win_lookup and name in CT_WINDOW_PRESETS:
            win_lookup[name] = CT_WINDOW_PRESETS[name]
    paths: list[str] = []

    def _img(slab2d: np.ndarray, wname: str) -> Image.Image:
        wc, ww = win_lookup[wname]
        im = _scale_array_to_rgb(slab2d, wc - ww / 2.0, wc + ww / 2.0)
        # flip so the head is at the top (stack is sorted along the slice normal)
        im = im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        return im.resize((im.width, out_h), Image.Resampling.LANCZOS)

    for wname in sag_window_names:
        if wname not in win_lookup:
            continue
        tiles = []
        for s in range(xs0, xs1, sag_per):
            e = min(xs1, s + sag_per)
            slab = vol[:, :, s:e].astype(np.float32).mean(axis=2)  # (nz, ny)
            tiles.append((_img(slab, wname), f"SAG x{s * px:.0f}-{e * px:.0f}mm"))
        hdr = f"S{sn} | AUTO SAGITTAL MPR (central {xs1 * px - xs0 * px:.0f} mm, 5 mm slabs) | W:{wname}"
        paths += _paginate_and_save(tiles, hdr, out_dir / f"S{sn:02d}_{slug}_mprSAG_{wname}", tile_size, tiles_per_sheet, None)
    for wname in cor_window_names:
        if wname not in win_lookup:
            continue
        tiles = []
        for s in range(y0, y1, cor_per):
            e = min(y1, s + cor_per)
            slab = vol[:, s:e, :].astype(np.float32).mean(axis=1)  # (nz, nx)
            tiles.append((_img(slab, wname), f"COR y{s * px:.0f}-{e * px:.0f}mm"))
        hdr = f"S{sn} | AUTO CORONAL MPR (whole AP extent, {len(tiles)} contiguous slabs) | W:{wname}"
        paths += _paginate_and_save(tiles, hdr, out_dir / f"S{sn:02d}_{slug}_mprCOR_{wname}", tile_size, tiles_per_sheet, None)
    return paths


def _slices_with_lung(vol: np.ndarray, pixel_spacing: list[float] | None, min_cm2: float = 4.0) -> list[bool]:
    """True for slices that contain aerated lung inside the body (used to limit apex slabs on neck CT)."""
    try:
        import cv2
    except Exception:
        return [True] * vol.shape[0]
    px_cm2 = (float(pixel_spacing[0]) * float(pixel_spacing[1]) / 100.0) if pixel_spacing else 0.01
    out: list[bool] = []
    for z in range(vol.shape[0]):
        sl = vol[z]
        air = ((sl < -400) & (sl > -990)).astype(np.uint8)
        n_lab, _, stats, _ = cv2.connectedComponentsWithStats(air, connectivity=4)
        h, w = air.shape
        found = False
        for lb in range(1, n_lab):
            x, y, bw, bh, area = stats[lb]
            if x == 0 or y == 0 or x + bw >= w or y + bh >= h:
                continue
            if area * px_cm2 >= min_cm2:
                found = True
                break
        out.append(found)
    return out


def _lung_attention_index(vol: np.ndarray, insts: list[int], spacing_mm: float, pixel_spacing: list[float] | None, downsample: int, min_lung_cm2: float = 40.0) -> list[dict[str, Any]]:
    """Deterministic 'where to look' hints for chest CT (never a diagnosis):
    low-attenuation area <-950 HU as % of lung (emphysema pattern) and the largest
    contiguous <-950 HU cluster per slice (bulla/bleb/cyst pattern)."""
    try:
        import cv2  # opencv-python-headless ships in the .venv
    except Exception:
        return []
    if not pixel_spacing:
        return []
    px_area_cm2 = (float(pixel_spacing[0]) * downsample) * (float(pixel_spacing[1]) * downsample) / 100.0
    hints: list[dict[str, Any]] = []
    for z in range(vol.shape[0]):
        sl = vol[z]
        air = (sl < -400).astype(np.uint8)
        n_lab, lab, stats, _ = cv2.connectedComponentsWithStats(air, connectivity=4)
        lung = np.zeros_like(air, dtype=bool)
        h, w = air.shape
        for lb in range(1, n_lab):
            x, y, bw, bh, area = stats[lb]
            touches = x == 0 or y == 0 or x + bw >= w or y + bh >= h
            if touches or area * px_area_cm2 < 2.0:
                continue
            comp = lab == lb
            # pure gas (bowel, stomach, trachea) is almost all <-950 HU; aerated lung is not
            if float((sl[comp] < -950).mean()) > 0.6:
                continue
            lung |= comp
        lung_px = int(lung.sum())
        if lung_px * px_area_cm2 < min_lung_cm2:
            continue
        laa = (sl < -950) & lung
        laa_pct = 100.0 * float(laa.sum()) / lung_px
        n2, _, st2, _ = cv2.connectedComponentsWithStats(laa.astype(np.uint8), connectivity=8)
        biggest = float(st2[1:, cv2.CC_STAT_AREA].max() * px_area_cm2) if n2 > 1 else 0.0
        if laa_pct >= 6.0 or biggest >= 1.0:
            hints.append({"instance": insts[z], "laa950_pct": round(laa_pct, 1), "largest_laa_cluster_cm2": round(biggest, 2)})
    # collapse consecutive slices into ranges so the hint list stays short
    ranges: list[dict[str, Any]] = []
    for h_ in hints:
        if ranges and abs(h_["instance"] - ranges[-1]["_last"]) <= 2:
            r = ranges[-1]
            r["_last"] = h_["instance"]
            r["instances"] = f"I{r['_first']}-{h_['instance']}"
            r["peak_laa950_pct"] = max(r["peak_laa950_pct"], h_["laa950_pct"])
            r["peak_cluster_cm2"] = max(r["peak_cluster_cm2"], h_["largest_laa_cluster_cm2"])
        else:
            ranges.append({"_first": h_["instance"], "_last": h_["instance"], "instances": f"I{h_['instance']}",
                           "peak_laa950_pct": h_["laa950_pct"], "peak_cluster_cm2": h_["largest_laa_cluster_cm2"]})
    for r in ranges:
        r.pop("_first", None)
        r.pop("_last", None)
    return ranges


def run_triage(args: argparse.Namespace) -> dict[str, Any]:
    input_path = Path(args.input).resolve()
    if not input_path.exists():
        raise FileNotFoundError(f"Input path does not exist: {input_path}")
    out_dir = _validate_out_dir(Path(args.out))

    candidates = [input_path] if input_path.is_file() else sorted(p for p in input_path.rglob("*") if p.is_file())
    series_map: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for fp in candidates:
        try:
            ds = pydicom.dcmread(fp, stop_before_pixels=True, specific_tags=TECH_ALLOWLIST)
        except (InvalidDicomError, OSError):
            continue

        if "Rows" not in ds or "Columns" not in ds:
            continue

        sn_raw = ds.get("SeriesNumber")
        series_num = int(sn_raw) if sn_raw is not None else 0
        series_desc = str(ds.get("SeriesDescription") or "").strip()
        series_uid = str(ds.get("SeriesInstanceUID") or f"{series_num}_{series_desc}")
        iop = _float_list(ds.get("ImageOrientationPatient"))
        ipp = _float_list(ds.get("ImagePositionPatient"))
        orient_label, normal, orient_axis, orient_mismatch = _infer_orientation(iop, series_desc)
        proj = float(np.dot(ipp, normal)) if (ipp is not None and normal is not None) else None

        series_map[series_uid].append(
            {
                "path": fp,
                "modality": str(ds.get("Modality") or "").strip().upper(),
                "body_part": str(ds.get("BodyPartExamined") or "").strip(),
                "protocol": str(ds.get("ProtocolName") or "").strip(),
                "field_strength": _first_float(ds.get("MagneticFieldStrength")),
                "kvp": _first_float(ds.get("KVP")),
                "series_num": series_num,
                "series_desc": series_desc,
                "orient_label": orient_label,
                "orient_axis": orient_axis,
                "orient_mismatch": orient_mismatch,
                "iop": iop,
                "normal": normal,
                "ipp": ipp,
                "proj": proj,
                "inst_num": int(ds.get("InstanceNumber") or 0),
                "slice_thickness": _first_float(ds.get("SliceThickness")),
                "spacing_between": _first_float(ds.get("SpacingBetweenSlices")),
                "pixel_spacing": _float_list(ds.get("PixelSpacing")),
                "tr_ms": _first_float(ds.get("RepetitionTime")),
                "te_ms": _first_float(ds.get("EchoTime")),
                "rows": int(ds.get("Rows") or 0),
                "cols": int(ds.get("Columns") or 0),
                "num_frames": int(ds.get("NumberOfFrames") or 1),
                "image_type": [str(x) for x in (ds.get("ImageType") or [])],
                "echo_num": _first_float(ds.get("EchoNumbers")),
                "acq_num": _first_float(ds.get("AcquisitionNumber")),
                "b_val": _first_float(ds.get("DiffusionBValue")),
                "trigger_time": _first_float(ds.get("TriggerTime")),
            }
        )

    if not series_map:
        raise RuntimeError("No readable DICOM image files found in input path.")

    series_map = _split_mixed_series(series_map)

    # Order series by SeriesNumber
    ordered_series = sorted(series_map.items(), key=lambda kv: (kv[1][0]["series_num"], kv[1][0]["series_desc"]))
    non_orig_keys = {
        (items[0]["series_num"], items[0]["series_desc"].upper())
        for _, items in ordered_series
        if not items[0]["series_desc"].upper().startswith("ORIG ")
    }

    target_series_filter: set[int] | None = None
    if args.series:
        target_series_filter = {int(s.strip()) for s in args.series.split(",") if s.strip()}

    slice_filter: set[int] | None = None
    if args.slices:
        slice_filter = {int(s.strip()) for s in args.slices.split(",") if s.strip()}

    crop_box: tuple[float, float, float, float] | None = None
    if args.crop:
        parts = [float(x.strip()) for x in args.crop.split(",")]
        if len(parts) != 4:
            raise ValueError("--crop / --roi-crop requires 4 comma-separated normalized values: x0,y0,x1,y1")
        if not (0.0 <= parts[0] < parts[2] <= 1.0 and 0.0 <= parts[1] < parts[3] <= 1.0):
            raise ValueError("--crop / --roi-crop requires 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1")
        crop_box = (parts[0], parts[1], parts[2], parts[3])

    first_item = ordered_series[0][1][0]
    modality = first_item["modality"]
    routed_modality = MODALITY_ROUTING.get(modality, modality or "Unknown")
    study_body_part = next((it[0]["body_part"] for _, it in ordered_series if it[0]["body_part"]), "")
    study_protocol = next((it[0]["protocol"] for _, it in ordered_series if it[0]["protocol"]), "")

    summary: dict[str, Any] = {
        "modality": modality,
        "routed_modality": routed_modality,
        "body_part_examined": study_body_part,
        "protocol_name": study_protocol,
        "magnetic_field_strength_t": next((it[0]["field_strength"] for _, it in ordered_series if it[0]["field_strength"]), None),
        "kvp": next((it[0]["kvp"] for _, it in ordered_series if it[0]["kvp"]), None),
        "output_dir": str(out_dir),
        "diagnostic_series": [],
        "skipped_series": [],
    }

    is_pass2 = bool(target_series_filter is not None or crop_box is not None or slice_filter is not None or args.grid_mm > 0)

    kept_series_lookup: dict[int, list[dict[str, Any]]] = {}
    kept_diagnostic_groups: list[tuple[int, str, list[dict[str, Any]]]] = []

    # Full-coverage pre-pass: which CT stacks are thin, and which thicker recon covers them.
    full_coverage = not (args.max_slices > 0) and slice_filter is None and target_series_filter is None
    ct_stack_candidates = {
        uid: its
        for uid, its in ordered_series
        if its and its[0]["modality"] == "CT" and len(its) >= 8 and not LOCALIZER_DESC_RE.search(its[0]["series_desc"] or "")
    }
    has_native_mpr = any(
        its[0]["orient_label"] in ("Sagittal", "Coronal", "SAG", "COR") or re.search(r"\b(SAG|COR)", its[0]["series_desc"] or "", re.I)
        for its in ct_stack_candidates.values()
    )
    mpr_done = False
    lung_apex_done = False
    study_ctx = " ".join([study_body_part, study_protocol] + [its[0]["series_desc"] for its in ct_stack_candidates.values()]).upper().replace(".", "")
    study_is_chest = bool(re.search(r"CHEST|THORAX|LUNG|HRCT|PULM|CTPA", study_ctx))
    tps_default = int(getattr(args, "tiles_per_sheet", 0) or 0) or (9 if modality == "CT" else MAX_TILES_PER_SHEET)
    summary["coverage_policy"] = (
        "FULL: every acquired slice is shown once (own tile, or inside a labelled contiguous slab, or inside a thicker "
        "recon of the same plane named in covered_by_series). Triage hints only say where to look first."
        if full_coverage
        else "SAMPLED/TARGETED (explicit --max-slices/--series/--slices): coverage is NOT complete; never use for normal exclusion."
    )
    summary["coverage_report"] = []
    summary["attention_hints"] = []

    for _, raw_items in ordered_series:
        first0 = raw_items[0]
        sn = first0["series_num"]
        raw_desc = first0["series_desc"]

        if target_series_filter is not None and sn not in target_series_filter:
            continue

        if target_series_filter is None and not args.include_localizers and len(ordered_series) > 1:
            if not args.include_orig and raw_desc.upper().startswith("ORIG ") and sn >= 40000:
                base_sn = sn % 10000
                base_desc = raw_desc[5:].strip().upper()
                if (base_sn, base_desc) in non_orig_keys:
                    summary["skipped_series"].append(
                        {
                            "series_number": sn,
                            "series_description": raw_desc,
                            "slice_count": len(raw_items),
                            "reason": f"uncorrected ORIG duplicate of S{base_sn}",
                        }
                    )
                    continue

            retained_subsets, skip_reason = _filter_or_split_series(
                raw_items,
                study_body_part=study_body_part,
                study_protocol=study_protocol,
            )
            if skip_reason:
                summary["skipped_series"].append(
                    {"series_number": sn, "series_description": raw_desc, "slice_count": len(raw_items), "reason": skip_reason}
                )
                continue
        else:
            retained_subsets = [(raw_items, False, raw_desc)]

        for items, is_scout_retained, desc in retained_subsets:
            first = items[0]
            # Sort anatomically along normal projection when available, else InstanceNumber
            items.sort(key=lambda x: (x["proj"] if x["proj"] is not None else float(x["inst_num"]), x["inst_num"]))
            kept_series_lookup.setdefault(sn, items)
            if not is_scout_retained:
                kept_diagnostic_groups.append((sn, desc, items))

            # Expand multiframe single-file series vs multi-file slices
            is_multiframe = len(items) == 1 and first["num_frames"] > 1
            total_slices = first["num_frames"] if is_multiframe else len(items)

            skull_base_pairs: list[tuple[Path, int, int]] = []
            if slice_filter is not None:
                if is_multiframe:
                    sample_pairs = [(items[0]["path"], f - 1, f) for f in sorted(slice_filter) if 1 <= f <= total_slices]
                else:
                    inst_matches = [
                        (it["path"], 0, it["inst_num"] or (idx + 1))
                        for idx, it in enumerate(items)
                        if it["inst_num"] > 0 and it["inst_num"] in slice_filter
                    ]
                    if inst_matches:
                        sample_pairs = inst_matches
                    else:
                        sample_pairs = [
                            (it["path"], 0, it["inst_num"] or (idx + 1))
                            for idx, it in enumerate(items)
                            if (idx + 1) in slice_filter
                        ]
            else:
                skull_base_extra_idxs: list[int] = []
                thin_ct = (
                    full_coverage
                    and first["modality"] == "CT"
                    and not is_multiframe
                    and total_slices >= 8
                    and (_series_spacing_mm(items) or 99.0) < THIN_SPACING_MM
                    and not args.all_slices
                )
                if args.all_slices or first["modality"] in ("CR", "DX", "MG"):
                    chosen_idxs = list(range(total_slices))
                elif thin_ct:
                    chosen_idxs = []  # rendered below as contiguous slabs (100% of slices)
                elif full_coverage:
                    chosen_idxs = list(range(total_slices))
                else:
                    is_skull_base_dense = False
                    if args.skull_base_dense:
                        is_skull_base_dense = True
                    elif first["modality"] in ("MR", "CT"):
                        desc_u = desc.upper()
                        has_contrast = bool(
                            re.search(
                                r"(?:\+\s*C\b|\bC\+|(?:^|[^A-Z0-9])(POST|GAD|GD|CE|CONTRAST)(?:$|[^A-Z0-9]))",
                                desc_u,
                            )
                        )
                        body_part_u = (first["body_part"] or summary["body_part_examined"] or "").upper()
                        is_brain = bool(re.search(r"\b(BRAIN|HEAD|CRAN|ORBIT|PITUITARY|IAC|PNS)\b", body_part_u))
                        if not is_brain and bool(re.search(r"\b(BRAIN|HEAD|CRAN|ORBIT|PITUITARY|IAC|PNS)\b", desc_u)):
                            is_brain = True

                        if is_brain and has_contrast and first["slice_thickness"] and first["slice_thickness"] <= 3.0:
                            is_skull_base_dense = True

                    if args.max_slices > 0:
                        eff_max_slices = args.max_slices
                    elif first["modality"] == "CT":
                        eff_max_slices = 24
                    else:
                        eff_max_slices = 48

                    if is_skull_base_dense and total_slices > eff_max_slices:
                        overview_n = min(32, eff_max_slices)
                        chosen_idxs = np.unique(
                            np.round(np.linspace(0, total_slices - 1, overview_n)).astype(int)
                        ).tolist()
                        sb_n = min(32, total_slices)
                        sb_start = max(0, (total_slices - sb_n) // 2)
                        skull_base_extra_idxs = list(range(sb_start, sb_start + sb_n))
                    else:
                        if total_slices <= eff_max_slices:
                            chosen_idxs = list(range(total_slices))
                        else:
                            chosen_idxs = np.unique(
                                np.round(np.linspace(0, total_slices - 1, eff_max_slices)).astype(int)
                            ).tolist()
                if is_multiframe:
                    sample_pairs = [(items[0]["path"], idx, idx + 1) for idx in chosen_idxs]
                    skull_base_pairs = [(items[0]["path"], idx, idx + 1) for idx in skull_base_extra_idxs]
                else:
                    sample_pairs = [
                        (items[idx]["path"], 0, items[idx]["inst_num"] or (idx + 1))
                        for idx in chosen_idxs
                    ]
                    skull_base_pairs = [
                        (items[idx]["path"], 0, items[idx]["inst_num"] or (idx + 1))
                        for idx in skull_base_extra_idxs
                    ]

            direction = _direction_label(items[0]["ipp"], items[-1]["ipp"], first["orient_axis"])
            orient_full = f"{first['orient_label']} ({direction})" if direction else first["orient_label"]
            ps = first["pixel_spacing"]
            thick = first["slice_thickness"]
            orient_mismatch = first["orient_mismatch"]

            series_entry: dict[str, Any] = {
                "series_number": sn,
                "series_description": desc,
                "orientation": orient_full,
                "orientation_mismatch": orient_mismatch,
                "slice_count": total_slices,
                "slice_thickness_mm": thick,
                "spacing_between_slices_mm": first["spacing_between"],
                "pixel_spacing_mm": [round(v, 4) for v in ps] if ps else None,
                "matrix": f"{first['rows']}x{first['cols']}",
                "is_scout_retained": is_scout_retained,
                "sampled_instances": [inst for _, _, inst in sample_pairs],
                "contact_sheets": [],
            }
            series_spacing = _series_spacing_mm(items) if not is_multiframe else None
            series_entry["measured_spacing_mm"] = round(series_spacing, 3) if series_spacing else None
            tps = tps_default

            if not args.json_only and sample_pairs:
                win_presets: list[tuple[str, tuple[float, float] | None]]
                if first["modality"] == "CT":
                    names = _select_ct_windows(args.ct_windows, summary["body_part_examined"], desc)
                    win_presets = [(w, CT_WINDOW_PRESETS[w]) for w in names]
                else:
                    win_presets = [("", None)]

                slug = _sanitize_slug(desc)
                if first.get("sub_idx"):
                    slug = f"{slug}_sub{first['sub_idx']}"
                thick_txt = f"{thick:.1f}mm" if thick else "?mm"
                ps_txt = f"{ps[0]:.2f}mm/px" if ps else "?mm/px"

                series_mr_lohi = (
                    _compute_series_mr_window(sample_pairs, voi_mode=args.voi)
                    if first["modality"] == "MR"
                    else None
                )
                for win_name, win_val in win_presets:
                    tiles: list[tuple[Image.Image, str]] = []
                    for dcm_path, frame_idx, inst_num in sample_pairs:
                        img = _render_pixel_to_rgb(
                            dcm_path,
                            frame_idx,
                            first["modality"],
                            window_override=win_val,
                            voi_mode=args.voi,
                            mask_top_px=args.mask_top_px,
                            series_lohi_fallback=series_mr_lohi,
                        )
                        if crop_box is not None:
                            x0, y0, x1, y1 = crop_box
                            cx0 = max(0, int(round(x0 * img.width)))
                            cy0 = max(0, int(round(y0 * img.height)))
                            cx1 = min(img.width, int(round(x1 * img.width)))
                            cy1 = min(img.height, int(round(y1 * img.height)))
                            if cx1 > cx0 and cy1 > cy0:
                                img = img.crop((cx0, cy0, cx1, cy1))
                        prefix = "F" if is_multiframe else "I"
                        tiles.append((img, f"{prefix}{inst_num}"))

                    win_suffix = f"_{win_name}" if win_name else ""
                    tag_suffix = "_pass2" if is_pass2 else ""
                    win_hdr = f" | W:{win_name}" if win_name else ""
                    scout_hdr = " | SCOUT" if is_scout_retained else ""
                    mismatch_hdr = " | ORIENT_MISMATCH!" if orient_mismatch else ""

                    pages = [tiles[i : i + tps] for i in range(0, len(tiles), tps)]
                    total_pages = len(pages)
                    for page_idx, page_tiles in enumerate(pages, 1):
                        page_suffix = f"_p{page_idx:02d}" if total_pages > 1 else ""
                        
                        if total_pages > 1:
                            hdr = (
                                f"S{sn} | {desc} | {orient_full} | P{page_idx}/{total_pages} "
                                f"({len(page_tiles)} tiles, {len(tiles)}/{total_slices} slices) | "
                                f"{thick_txt} | {ps_txt}{win_hdr}{scout_hdr}{mismatch_hdr}"
                            )
                        else:
                            hdr = f"S{sn} | {desc} | {orient_full} | {len(tiles)}/{total_slices} slices | {thick_txt} | {ps_txt}{win_hdr}{scout_hdr}{mismatch_hdr}"

                        if args.tile_size > 0:
                            eff_tile_size = args.tile_size
                        elif first["modality"] in ("CR", "DX", "MG"):
                            eff_tile_size = 1536
                        elif is_pass2:
                            native_max = max(max(im.width, im.height) for im, _ in page_tiles)
                            eff_tile_size = min(2048, max(768, native_max))
                        else:
                            eff_tile_size = 512

                        if args.pass2_clean_and_grid and args.grid_mm > 0:
                            out_png_clean = out_dir / f"S{sn:02d}_{slug}{win_suffix}{tag_suffix}{page_suffix}_clean.png"
                            _build_contact_sheet(
                                page_tiles,
                                hdr,
                                out_png_clean,
                                tile_size=eff_tile_size,
                                pixel_spacing=ps,
                                grid_mm=0.0,
                            )
                            series_entry["contact_sheets"].append(str(out_png_clean))

                            out_png_grid = out_dir / f"S{sn:02d}_{slug}{win_suffix}{tag_suffix}{page_suffix}_grid.png"
                            _build_contact_sheet(
                                page_tiles,
                                hdr,
                                out_png_grid,
                                tile_size=eff_tile_size,
                                pixel_spacing=ps,
                                grid_mm=args.grid_mm,
                            )
                            series_entry["contact_sheets"].append(str(out_png_grid))
                        else:
                            out_png = out_dir / f"S{sn:02d}_{slug}{win_suffix}{tag_suffix}{page_suffix}.png"
                            _build_contact_sheet(
                                page_tiles,
                                hdr,
                                out_png,
                                tile_size=eff_tile_size,
                                pixel_spacing=ps,
                                grid_mm=args.grid_mm,
                            )
                            series_entry["contact_sheets"].append(str(out_png))

                    if skull_base_pairs and not is_pass2:
                        sb_tiles: list[tuple[Image.Image, str]] = []
                        for dcm_path, frame_idx, inst_num in skull_base_pairs:
                            sb_img = _render_pixel_to_rgb(
                                dcm_path,
                                frame_idx,
                                first["modality"],
                                window_override=win_val,
                                voi_mode=args.voi,
                                mask_top_px=args.mask_top_px,
                                series_lohi_fallback=series_mr_lohi,
                            )
                            prefix = "F" if is_multiframe else "I"
                            sb_tiles.append((sb_img, f"{prefix}{inst_num}"))
                        sb_pages = [sb_tiles[i : i + MAX_TILES_PER_SHEET] for i in range(0, len(sb_tiles), MAX_TILES_PER_SHEET)]
                        for sb_idx, sb_page_tiles in enumerate(sb_pages, 1):
                            sb_suffix = f"_p{sb_idx:02d}" if len(sb_pages) > 1 else ""
                            sb_hdr = (
                                f"S{sn} | {desc} | SKULL-BASE CONSECUTIVE P{sb_idx}/{len(sb_pages)} "
                                f"({len(sb_page_tiles)} tiles) | {thick_txt} | {ps_txt}{win_hdr}{mismatch_hdr}"
                            )
                            sb_png = out_dir / f"S{sn:02d}_{slug}{win_suffix}_skullbase{sb_suffix}.png"
                            _build_contact_sheet(
                                sb_page_tiles,
                                sb_hdr,
                                sb_png,
                                tile_size=args.tile_size if args.tile_size > 0 else 512,
                                pixel_spacing=ps,
                                grid_mm=0.0,
                            )
                            series_entry["contact_sheets"].append(str(sb_png))

                # Auto or explicit overlapping MIP / MinIP slab sheets (3D-TOF MRA/MRV & SWI/GRE)
                if not is_multiframe and total_slices >= 12 and not is_pass2:
                    mip_mm = float(getattr(args, "mip_slab_mm", 0.0) or 0.0)
                    if mip_mm <= 0 and first["modality"] == "MR":
                        if re.search(r"\b(TOF|MRA|MRV|ANGIO|VENO)\b", desc, re.I) and not re.search(r"\bMIP\b", desc, re.I):
                            mip_mm = 10.0
                    if mip_mm > 0:
                        mip_png = out_dir / f"S{sn:02d}_{slug}_mip_{int(round(mip_mm))}mm.png"
                        mip_info = _render_slab_projection_sheet(
                            items,
                            mode="mip",
                            slab_mm=mip_mm,
                            out_path=mip_png,
                            series_num=sn,
                            series_desc=desc,
                            tile_size=args.tile_size if args.tile_size > 0 else 512,
                            modality=first["modality"],
                            window_override=win_presets[0][1] if win_presets else None,
                        )
                        if mip_info:
                            series_entry["contact_sheets"].append(str(mip_png))
                            series_entry["mip_slab"] = mip_info

                    minip_mm = float(getattr(args, "minip_slab_mm", 0.0) or 0.0)
                    if minip_mm <= 0 and first["modality"] == "MR":
                        if re.search(r"\b(SWI|SWAN|SUSCEPT|VENOUS[\s_\-]*BOLD)\b", desc, re.I) and not re.search(r"\bMINIP\b", desc, re.I):
                            minip_mm = 10.0
                    if minip_mm > 0:
                        minip_png = out_dir / f"S{sn:02d}_{slug}_minip_{int(round(minip_mm))}mm.png"
                        minip_info = _render_slab_projection_sheet(
                            items,
                            mode="minip",
                            slab_mm=minip_mm,
                            out_path=minip_png,
                            series_num=sn,
                            series_desc=desc,
                            tile_size=args.tile_size if args.tile_size > 0 else 512,
                            modality=first["modality"],
                            window_override=win_presets[0][1] if win_presets else None,
                        )
                        if minip_info:
                            series_entry["contact_sheets"].append(str(minip_png))
                            series_entry["minip_slab"] = minip_info

            if (
                not args.json_only
                and not is_pass2
                and full_coverage
                and first["modality"] == "CT"
                and not sample_pairs
                and not is_multiframe
                and total_slices >= 8
            ):
                slug_t = _sanitize_slug(desc)
                win_names = _select_ct_windows(args.ct_windows, summary["body_part_examined"], desc)
                key_uid = next((u for u, its in ct_stack_candidates.items() if its is items or (its and its[0]["path"] == items[0]["path"])), "")
                covering_sn = _find_covering_series(key_uid, items, ct_stack_candidates)
                loaded = _load_ct_volume(items, downsample=1)
                if loaded is not None:
                    vol, insts = loaded
                    sp = series_spacing or 1.0
                    slab_mm = float(getattr(args, "ct_slab_mm", 5.0) or 5.0)
                    stem = out_dir / f"S{sn:02d}_{slug_t}"
                    hdr0 = f"S{sn} | {desc} | {orient_full} | {total_slices} thin slices @ {sp:.2f} mm"
                    if covering_sn is not None:
                        series_entry["covered_by_series"] = covering_sn
                    else:
                        for wname in win_names:
                            paths, _ = _render_contiguous_slabs(
                                vol, insts, sp, slab_mm, "mean", CT_WINDOW_PRESETS[wname],
                                stem.parent / f"{stem.name}_{wname}_avg", hdr0 + f" | W:{wname}",
                                512, tps, ps,
                            )
                            series_entry["contact_sheets"] += paths
                    is_chest_ctx = bool(re.search(r"CHEST|THORAX|LUNG|HRCT|PULM", f"{summary['body_part_examined']} {desc}".upper().replace(".", "")))
                    is_chest_ctx = is_chest_ctx or study_is_chest
                    keep = None
                    do_lung = is_chest_ctx
                    if not is_chest_ctx and "lung" in win_names and not lung_apex_done:
                        keep = _slices_with_lung(vol, ps)
                        do_lung = any(keep)
                        lung_apex_done = True
                    if do_lung:
                        for mode, wkey in (("minip", "emphysema"), ("mip", "lung")):
                            paths, _ = _render_contiguous_slabs(
                                vol, insts, sp, slab_mm, mode, CT_WINDOW_PRESETS[wkey],
                                stem.parent / f"{stem.name}_lung_{mode}", hdr0 + f" | W:{wkey}",
                                512, tps, ps, keep_slices=keep,
                            )
                            series_entry["contact_sheets"] += paths
                        hints = _lung_attention_index(vol, insts, sp, ps, 1, min_lung_cm2=40.0 if is_chest_ctx else 8.0)
                        if hints:
                            summary["attention_hints"].append(
                                {
                                    "series_number": sn,
                                    "kind": "lung low-attenuation (<-950 HU) - check for emphysema / bulla / cyst / air trapping",
                                    "slices": hints,
                                }
                            )
                    if not has_native_mpr and not mpr_done and not getattr(args, "no_auto_mpr", False):
                        ds_f = 2 if vol.shape[1] >= 384 else 1
                        vol_ds = vol[:, ::ds_f, ::ds_f]
                        is_chest = study_is_chest
                        mpr_paths = _render_ct_mpr_sheets(
                            vol_ds, sp, ps, ds_f,
                            [(w, CT_WINDOW_PRESETS[w]) for w in win_names], out_dir, sn, slug_t, 512, tps,
                            sag_window_names=("bone", "soft"),
                            cor_window_names=("soft", "lung") if is_chest else ("soft", "bone"),
                        )
                        if mpr_paths:
                            series_entry["contact_sheets"] += mpr_paths
                            series_entry["auto_mpr"] = True
                            mpr_done = True
                    del vol

            shown = "own tiles" if series_entry["sampled_instances"] else ""
            if series_entry.get("covered_by_series") is not None:
                shown = f"covered by thicker recon S{series_entry['covered_by_series']} (+ lung slabs if chest); thin stack kept for Pass-2 zoom"
            elif not series_entry["sampled_instances"] and series_entry["contact_sheets"]:
                shown = "contiguous slabs (100% of slices)"
            complete = bool(shown) and (full_coverage or args.all_slices) and (
                not series_entry["sampled_instances"] or len(series_entry["sampled_instances"]) >= total_slices
            )
            summary["coverage_report"].append(
                {
                    "series_number": sn,
                    "series_description": desc,
                    "slices": total_slices,
                    "shown_as": shown or ("json only" if args.json_only else "NOT SHOWN"),
                    "complete": complete,
                    "sheet_count": len(series_entry["contact_sheets"]),
                }
            )
            summary["diagnostic_series"].append(series_entry)

    # Optional deterministic pre-vs-post contrast subtraction
    sub_arg = str(getattr(args, "subtract", "") or "").strip()
    if sub_arg and not args.json_only:
        parts = [p.strip() for p in sub_arg.split(",") if p.strip()]
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            pre_sn, post_sn = int(parts[0]), int(parts[1])
            pre_items = kept_series_lookup.get(pre_sn)
            post_items = kept_series_lookup.get(post_sn)
            if pre_items and post_items:
                sub_res = _render_subtraction_series(
                    pre_items,
                    post_items,
                    out_dir=out_dir,
                    tile_size=args.tile_size if args.tile_size > 0 else 512,
                )
                if sub_res:
                    summary["subtraction_sheets"] = sub_res

    # Optional quantitative ROI pixel readout (HU / ADC / MR signal)
    roi_arg = str(getattr(args, "measure_roi", "") or "").strip()
    if roi_arg:
        specs = [s.strip() for s in roi_arg.split(";") if s.strip()]
        summary["roi_measurements"] = [_measure_roi_stats(kept_series_lookup, sp) for sp in specs]

    # Optional 3D LPS orthogonal crosshair sync
    sync_arg = str(getattr(args, "sync_point", "") or "").strip()
    if sync_arg and not args.json_only:
        summary["sync_matches"] = _render_sync_point_sheets(
            kept_diagnostic_groups,
            spec=sync_arg,
            out_dir=out_dir,
            voi_mode=args.voi,
            mask_top_px=args.mask_top_px,
        )

    summary["coverage_complete"] = bool(summary["coverage_report"]) and all(r["complete"] for r in summary["coverage_report"])
    json_path = out_dir / "triage_summary.json"
    summary["summary_json"] = str(json_path)
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fast zero-PHI DICOM triage: compact technical JSON + evenly-sampled contact sheets in %TEMP%."
    )
    parser.add_argument("input", help="Path to DICOM study directory or file")
    parser.add_argument("--out", required=True, help=r"Ephemeral temp output directory (MUST NOT be inside <REPORTING_ROOT>)")
    parser.add_argument("--max-slices", type=int, default=0, help="LEGACY sampling: max evenly-spaced slices per series. 0 (default) = FULL coverage of every slice; >0 marks coverage incomplete")
    parser.add_argument("--tiles-per-sheet", type=int, default=0, help="Tiles per contact sheet (0 = auto: 9 for CT, 16 otherwise)")
    parser.add_argument("--ct-slab-mm", type=float, default=5.0, help="Contiguous slab thickness for thin CT stacks (every slice is inside exactly one slab)")
    parser.add_argument("--no-auto-mpr", action="store_true", help="Do not auto-reformat sagittal/coronal sheets from thin axial CT")
    parser.add_argument("--all-slices", action="store_true", help="Paginate 100%% of slices across 4x4 sheets even for >48 slice or CT stacks")
    parser.add_argument("--skull-base-dense", action="store_true", help="Auto-render consecutive central slices for thin post-contrast brains")
    parser.add_argument("--tile-size", type=int, default=0, help="Tile resolution in px per slice (default: 512 for CT/MR/US, 1536 for CR/DX, >=768 native for Pass 2)")
    parser.add_argument("--ct-windows", default="auto", help="CT presets: 'auto' or comma-separated (soft,lung,bone,brain,subdural,stroke,liver)")
    parser.add_argument("--voi", choices=("auto", "percentile"), default="auto", help="Windowing for MR/CR/DX (default: auto DICOM VOI with percentile fallback)")
    parser.add_argument("--mask-top-px", type=int, default=0, help="Top banner pixel height to mask in black (-1 disables default masking)")
    parser.add_argument("--include-localizers", action="store_true", help="Include localizer/calibration series")
    parser.add_argument("--include-orig", action="store_true", help="Include uncorrected GE ORIG duplicate series")
    parser.add_argument("--json-only", action="store_true", help="Output technical JSON summary only without rendering PNGs")
    # Pass 2 targeted escalation & PACS-grade deterministic options
    parser.add_argument("--series", default="", help="Pass 2: comma-separated series numbers to render")
    parser.add_argument("--slices", default="", help="Pass 2: comma-separated instance/frame numbers to render")
    parser.add_argument("--crop", "--roi-crop", dest="crop", default="", help="Pass 2: normalized ROI crop x0,y0,x1,y1 (0..1)")
    parser.add_argument("--grid-mm", type=float, default=0.0, help="Pass 2: overlay calibrated measurement grid in mm (e.g., 5)")
    parser.add_argument("--pass2-clean-and-grid", action="store_true", help="Pass 2: emit both _clean.png and _grid.png if grid_mm > 0")
    parser.add_argument("--mip-slab-mm", type=float, default=0.0, help="Render overlapping MIP slab sheet of this thickness in mm (0 = auto 10mm on 3D-TOF MRA/MRV)")
    parser.add_argument("--minip-slab-mm", type=float, default=0.0, help="Render overlapping MinIP slab sheet of this thickness in mm (0 = auto 10mm on SWI/GRE)")
    parser.add_argument("--subtract", default="", help="Render deterministic pre-vs-post contrast subtraction sheet: PRE_SN,POST_SN (e.g., 3,11)")
    parser.add_argument("--measure-roi", default="", help="Quantitative pixel readout (mean/SD HU or ADC/MR signal): S<sn>#<inst>:x0,y0,x1,y1 (semicolon-separated for multiple)")
    parser.add_argument("--sync-point", default="", help="3D LPS orthogonal crosshair sync across series: S<sn>#<inst>:x,y (normalized 0..1)")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    summary = run_triage(args)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
