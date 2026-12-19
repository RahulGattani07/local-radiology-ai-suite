# Modality Sampling, Localizer Filtering & Windowing Reference

Use `<REPORTING_ROOT>\.venv\Scripts\python.exe` with `pydicom` (`stop_before_pixels=True`,
allowlist `specific_tags`) for all DICOM inspection. Refer to the `pydicom` skill
(`references/common_tags.md`) for `apply_modality_lut`, `apply_voi_lut`, and
`ImageOrientationPatient`/`ImagePositionPatient` normal-projection sorting.

---

## 1. Automated Non-Diagnostic Series Exclusion (CT & MRI)

Evaluate each grouped series BEFORE decoding pixels. Skip a series automatically
only when it matches a rule below AND skipping does not leave zero series in the
study (never auto-skip single-image `CR`, `DX`, `MG`, or `US` acquisitions):

| Exclusion Rule | Technical Check (Allowlist Tags Only) | Safety Exception (Do NOT Skip) |
| :--- | :--- | :--- |
| **Scout / Localizer / Cal Name** | `SeriesDescription` or `ProtocolName` matches calibration/ASSET/PURE/coil/shim/smartprep/bolus/tracker/monitoring/dose-report/protocol/3-plane | **Retain** single-plane Coronal/Sagittal Spine Scouts (`is_scout_retained: true`) when `BodyPartExamined`/`SeriesDescription`/`ProtocolName` indicates spine/WSS; also retain explicit `MRCP`, `MIP`, `MPR` |
| **Multi-Plane Localizer** | Rounded `ImageOrientationPatient` vectors (`round(v, 2)`) cluster into **> 1 distinct plane** inside a single series (true 3-plane localizer) | Never skip if separated sub-stacks are clearly multi-angle radial MRCP |
| **Calibration Matrix** | `Rows <= 64` and `Columns <= 64` in `CT`/`MR` | Never skip `DWI`, `ADC`, `DTI`, `ASL`, `PERF`, or `SWI` by matrix size |
| **Sparse Scout Gap** | `CT`/`MR` with `1 <= slice_count <= 3` and `SpacingBetweenSlices > 15` mm | **Retain** Coronal/Sagittal Spine Scouts (`is_scout_retained: true`) and 1–4 slice thick-slab series matching `MRCP`, `CHOLANG`, `SLAB`, `THICK`, `MYELO`, `RADIAL` |
| **Redundant Thin Pass-1 Stack** | Identical contrast phase & plane exists as both `<= 1.25 mm` thin and `3–5 mm` thick CT series | Hold the thin stack for **Pass 2**; triage the `3–5 mm` (or MPR) series in Pass 1 |

### Sub-Grouping Shared-UID Series

Before sampling, check if a single `SeriesInstanceUID` interleaves multiple echoes,
phases, or diffusion b-values (`EchoNumbers`, `AcquisitionNumber`, or distinct
`ImagePositionPatient` repeats). Split into sub-stacks and render the highest
diagnostic yield sub-stack first (e.g., `b-max` + `ADC` before `b0` on DWI;
portal venous + arterial before delayed on multiphasic CT).

---

## 2. Pass 1 Sampling Budgets & Tile Layout

Label every contact-sheet tile in the top-left corner with `S<SeriesNumber>#<1-based_idx>`
(and window tag for CT, e.g. `S2#14 [LUNG]`) so Pass 2 targets exact slice indices.

| Modality / Stack Type | Pass 1 Sample Budget | Grid / Layout | Notes |
| :--- | :--- | :--- | :--- |
| **MRI (any slice count, incl. 3D)** | **All `N` slices (`100%`)**, every series | Paginated `4x4` sheets (16 tiles/sheet, **512 px/tile**) | Full coverage is the default. `--max-slices N` is a LEGACY debug option only and makes `coverage_complete` false, which fails lint |
| **CT thick recon (`>= 2.5 mm`)** | **All `N` slices (`100%`)** per indicated window | Paginated `3x3` sheets (9 tiles/sheet, 512 px/tile) | This is the primary read |
| **CT thin stack (`< 2.5 mm`)** | **Every slice, as contiguous slabs** | 5 mm slabs (`--ct-slab-mm`), mean for soft/bone; chest also gets MinIP (emphysema window -850/400) + MIP (lung) slabs | If a same-plane thick recon covers >= 85% of its z-range, the thin stack is marked `covered_by_series` and kept for Pass 2 crops. Nothing is sampled out |
| **CT auto MPR** | Sagittal (central 70 mm, 5 mm slabs) + coronal (12 slabs) | Generated once per study when the scanner sent none (`--no-auto-mpr` to disable) | Read sagittal bone for spine levels; coronal for lungs/neck symmetry |
| **CT lung attention index** | Automatic on chest / lung-containing series | `attention_hints` in `triage_summary.json`: slice ranges with clustered < -950 HU lung | Hints set reading ORDER only; never skip unhinted slices |
| **X-ray (`CR` / `DX`)** | **All projections** (1–2 views) | Individual images (`1536–2048 px` long edge) | Never shrink diagnostic radiographs into tiny contact tiles |
| **USG Stills (`<= 4`)** | All stills | Individual cropped images or `2x2` sheet (`512 px/tile`) | Crop burned-in patient header first |
| **USG Stills (`> 4`)** | All stills (batches of 16) | Paginated `4x4` sheets (`512 px/tile`) | Crop burned-in patient header per still |
| **USG Video / Multi-frame** | **8–12 (max 16)** keyframes | 1 sheet (`4x3` / `4x4` at `512 px/tile`) | Extracted into `%TEMP%` only |
| **Pass-2 ROI / Targeted** | Targeted slices `i-1, i, i+1` (`--roi-crop`, `--grid-mm 5`) | Native full resolution (`>= 768 px/tile`) | `_pass2` PNGs in `%TEMP%` only |

---

## 3. Window & Polarity Presets

### CT Hounsfield Unit (HU) Window Rules

Convert raw pixels via `hu = raw * RescaleSlope + RescaleIntercept` before applying
`(center, width)` clamping `[center - width/2, center + width/2]`.

| Region / Protocol | Required Pass 1 Window(s) | Center (`L`) / Width (`W`) HU | Escalate Window in Pass 2 If Needed |
| :--- | :--- | :--- | :--- |
| **NCCT / CECT Brain** | Brain + Bone | Brain `L:40 / W:80`; Bone `L:500–600 / W:2500–2800` | Subdural `L:70 / W:160–200`; Stroke `L:40 / W:40` |
| **CT PNS / Temporal Bone** | Bone + Soft Tissue | Temporal `L:700 / W:4000`; PNS Bone `L:500 / W:2500`; Soft `L:40 / W:350` | Narrow soft tissue for orbital/intracranial extension |
| **CT Neck** | Soft Tissue + Bone | Soft `L:40–50 / W:350–400`; Bone `L:400 / W:2000` | Angio `L:100 / W:700` for carotid/jugular |
| **CT Chest / HRCT / CTPA** | Lung + Mediastinal | Lung `L:-600 / W:1500`; Mediastinum `L:40 / W:400` | CTPA `L:100 / W:700`; Bone `L:450 / W:2000` |
| **CT Abdomen / Pelvis / KUB** | Soft Tissue (+ Liver if multiphasic) | Soft `L:40–50 / W:400`; Liver `L:70 / W:150` | Lung base `L:-600 / W:1500`; Bone `L:400 / W:1800` |
| **CT Spine / MSK** | Bone + Soft Tissue | Bone `L:450–500 / W:2000–2500`; Soft `L:40 / W:350` | Narrow disc/hematoma `L:50 / W:200` |

### MRI & X-ray Display Normalization

- **MRI**: Try `apply_voi_lut` when `WindowCenter`/`WindowWidth` are present and
  non-degenerate; if absent or clipped/washed out on fat-suppressed/GRE series,
  fall back to robust volume or per-slice `1st–99.5th` percentile contrast scaling.
- **CR / DX**: If `PhotometricInterpretation == "MONOCHROME1"` and no Presentation
  LUT reverses polarity, invert intensities (`max - val`) so bone/metal are bright
  and air is dark. Mask outer collimator margins or corner burned-in labels.

---

## 4. USG Video Keyframe Extraction (`%TEMP%` Only)

Ultrasound cine sweeps vary slowly across frames, so pure high-threshold scene
detection often yields too few frames. Use a **uniform sweep stride** (8–12 frames)
supplemented by scene-change detection when switching views/Doppler, and **always
crop burned-in patient headers** (`crop=iw:ih*0.86:0:ih*0.14`, adjusting if labels
sit along bottom/side borders).

### Primary: `ffprobe` + `ffmpeg` (Single Contact Sheet in `%TEMP%`)

```powershell
$sess = "$env:TEMP\agy_rad_ephemeral_<session>"
New-Item -ItemType Directory -Force -Path $sess | Out-Null

$dur = [double](ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "<video_path>")
$fps = [Math]::Max(0.25, [Math]::Min(4.0, 12.0 / [Math]::Max($dur, 1.0)))

ffmpeg -hide_banner -loglevel error -i "<video_path>" `
  -vf "fps=$fps,crop=iw:ih*0.86:0:ih*0.14,scale=512:-1,tile=4x3" `
  -frames:v 1 "$sess\usg_sweep_sheet.png"
```

- For multi-clip USG studies or clips with abrupt view changes/color Doppler toggles,
  also check scene transitions (`select='gt(scene,0.18)+eq(n,0)'`, capped at 12–16
  frames) and merge into a `4x4` sheet in `$sess`.
- Inspect `$sess\usg_sweep_sheet.png` via `read_file`. If a suspicious lesion is
  seen in tile `k`, extract only `[k-1, k, k+1]` at full cropped resolution into
  `$sess` for Pass 2 inspection.

### Fallback: OpenCV (`cv2` via `<REPORTING_ROOT>\.venv\Scripts\python.exe`)

If `ffmpeg` fails on a proprietary codec or multi-frame `US` DICOM (`NumberOfFrames > 1`),
decode frames via `cv2.VideoCapture` (or `pydicom.pixels.iter_pixels` for DICOM),
sample `np.linspace(0, n_frames - 1, min(12, n_frames), dtype=int)`, crop top
`int(0.14 * h)` rows (plus any side PHI margin), tile onto a PIL `4x3` grid, and
save exclusively inside `%TEMP%\agy_rad_ephemeral_<session>\`.
