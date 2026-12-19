---
name: key-slice-triage
description: >-
  Zero-PHI full-coverage reading of every CT/MRI slice (contact sheets, contiguous
  CT slabs, auto sagittal/coronal MPR, lung MinIP/MIP + attention hints), USG
  keyframes, the normal-proof ledger, and Pass 2 verification across DICOM, video,
  and key images. Triage only orders the reading; it never decides what is skipped. Use when inspecting MRI, CT, X-ray, or
  ultrasound studies from inbox or chat uploads before drafting clinical reports.
---

# Key-Slice Triage & Confidence-Gated Verification

Use this skill to read incoming imaging studies **in full** in **Pass 1** (every
slice, ordered so likely abnormal regions are read first), then run **Pass 2** on
every positive/equivocal finding and every high-miss compartment.

**Triage is an index, not a filter.** `attention_hints`, `select_priority_sheets`
and MedGemma flags tell you WHERE to look first and WHICH book/web terms to search.
They never decide that a slice, sheet, series or compartment can be skipped. Reuse the `pydicom` skill (and its `references/common_tags.md`
for `dcmread`, `apply_modality_lut`/`apply_voi_lut`, and LPS slice-normal sorting)
and obey `<REPORTING_ROOT>\.agents\rules\reporting-master.md` at every step.

## Mandatory Safety Boundary (Zero-PHI & Zero-Retention)

- **Python runtime**: Always run local scripts via `<REPORTING_ROOT>\.venv\Scripts\python.exe`.
- **DICOM metadata**: Read headers ONLY with `pydicom.dcmread(..., stop_before_pixels=True, specific_tags=[...])`
  using the strict technical allowlist (`Modality`, `BodyPartExamined`, `SeriesDescription`,
  `ProtocolName`, `MagneticFieldStrength`, `KVP`, `XRayTubeCurrent`, `SliceThickness`,
  `SpacingBetweenSlices`, `RepetitionTime`, `EchoTime`, `FlipAngle`, `WindowCenter`,
  `WindowWidth`, `RescaleSlope`, `RescaleIntercept`, `PhotometricInterpretation`,
  `TransferSyntaxUID`, `Rows`, `Columns`, `NumberOfFrames`, `InstanceNumber`, plus
  geometry/grouping tags `SeriesInstanceUID`, `SeriesNumber`, `ImageOrientationPatient`,
  `ImagePositionPatient`, `PixelSpacing`, and optional `EchoNumbers`/`AcquisitionNumber`
  solely as sort keys).
- **Never** call `print(ds)`, `repr(ds)`, `to_json()`, or read/log `PatientName`,
  `PatientID`, `PatientBirthDate`, `StudyDate`, `AccessionNumber`, or `InstitutionName`.
- **Mask burned-in PHI**: Crop top/bottom/corner text banners on US, CR/DX, and
  screen-save images before viewing them with `read_file`.
- **Ephemeral storage only**: Write ALL transient JSON summaries, contact sheets,
  keyframes, and Pass 2 crops strictly to `%TEMP%\agy_rad_ephemeral_<session>\`
  — **never** inside `<REPORTING_ROOT>\`. Delete the entire session folder immediately
  after drafting the report and confirm deletion in one brief line.

## Workflow Overview

> **3-Tier Swarm Model Alignment**: In orchestrated workflows (`radiology-orchestrator`), **`local-fast`** runs Tier 0 housekeeping and Tier 1 script/fetch work (Step 1 `dicom_triage.py` paginated `512 px` sheets, Pass-2 native-res crop/grid generation, reference fetching, and temp cleanup); **`local-primary`** (main worker) performs Step 2–3 full reading, Pass 2 and drafting; **`local-verifier`** runs as a separate checker subagent for the blinded verification in `report-quality-review` (falls back to `local-primary` only if local-verifier is unavailable, and says so).

### Step 1 — Route Input & Filter Non-Diagnostic Series

1. Check if `local_medgemma.enabled` is `true` in `<REPORTING_ROOT>\config\machine.json` when processing manual `<REPORTING_ROOT>\inbox\` studies: if so, use `medgemma-local-copilot` (`local_batch_prepare` → Cloud Tier-2/3 `read_file` → `local_pass2_and_lint`) to offload unpack/staging/lint deterministically (`0 LLM tokens`) while keeping full visual triage and verification in Cloud Tier-2/3.
2. Otherwise check if `<REPORTING_ROOT>\scripts\dicom_triage.py` exists; if present, inspect its
   `--help` output and use it for fast Pass 1 metadata + contact-sheet generation
   into `%TEMP%\agy_rad_ephemeral_<session>\`. Otherwise run the Python/`ffmpeg`
   pipeline in [references/modality-sampling-and-windows.md](./references/modality-sampling-and-windows.md).
2. **Route by input type**:
   - **DICOM folder/files**: Metadata-only scan first -> group by `SeriesInstanceUID`
     (splitting mixed echo/phase/b-value stacks) -> sort along slice normal ->
     route by `Modality` (`MR`->MRI, `CT`->CT, `CR`/`DX`->X-ray, `US`->USG).
   - **Video (`.mp4`/`.avi`/`.mov`) + stills (`.jpg`/`.png`)**: Route to `USG`.
3. **Auto-skip localizers, scouts, and calibration series** (CT/MR only, never
   skipping single-frame CR/DX/US or leaving zero series):
   - **Retain Coronal & Sagittal Spine Scouts**: When `BodyPartExamined`, `SeriesDescription`, or `ProtocolName` indicates spine/cervical/dorsal/lumbar/whole-spine, **retain** single-plane coronal or sagittal survey/scout series (`is_scout_retained: true`) so coronal scoliosis and sagittal vertebral level counting remain directly visible.
   - Skip 3-plane (`3-pl` / mixed `ImageOrientationPatient` clusters) localizers, `cal`/`calibration`/ASSET/PURE/coil/shim maps, bolus trackers, dose reports, protocol screens, `Rows <= 64 and Columns <= 64` non-DWI matrices, and uncorrected GE `ORIG` duplicates.

### Step 2 — Pass 1: Full-Coverage Reading (no slice is skipped)

Run `dicom_triage.py <dcm> --out <tmp>` with NO `--max-slices` (full coverage is the
default; `--max-slices` is legacy/debug and makes `coverage_complete` false).
Then check `triage_summary.json`:

- `coverage_complete` must be `true`. If false, read `coverage_report` and fix it
  (re-run without filters) before drafting. Lint fails otherwise.
- `coverage_report`: per series, how every slice is covered (rendered tiles, slabs,
  or `covered_by_series` = a same-plane thick recon already shows it).
- `attention_hints`: lung slice ranges with clustered < -950 HU (emphysema/bulla/
  cyst/pneumothorax candidates). Read these first; still read everything else.

What gets rendered (CT, MRI): labelled tiles `S<SeriesNumber>#<idx> [WINDOW]`
- **MRI**: every slice of every diagnostic series, `4x4` sheets at 512 px. Verify
  `orientation` (IOP) against `SeriesDescription`; check any `ORIENT_MISMATCH!` banner.
- **CT thick recon (>= 2.5 mm)**: every slice, per indicated window, `3x3` sheets.
- **CT thin stack (< 2.5 mm)**: covered by a same-plane thick recon, or rendered as
  contiguous 5 mm slabs (`--ct-slab-mm`). Chest adds MinIP slabs in the emphysema
  window (-850/400) and lung-window MIP slabs (nodules). Neck/non-chest studies that
  include lung get apex-only lung slabs.
- **Auto MPR**: when the scanner sent no sagittal/coronal, one sagittal (central
  70 mm, bone window: count C2-down / S1-up levels, disc-osteophyte, canal) and one
  coronal set are generated per study.
- **X-ray (CR/DX)**: 1–2 full-aspect views (~1536–2048 px), invert `MONOCHROME1`
  unless Presentation LUT reverses it.
- **USG**: crop burned-in headers; tile stills; video → 8–12 (max 16) keyframes.

Open **every** sheet with `read_file`, in this order: attention-hint sheets →
region high-miss compartments (see regional skill + `report-quality-review`) →
all remaining sheets. Keep a running worksheet (outside the report):

```
READ LOG   S3 [SOFT] p01-p08 read | S3 [LUNG] p01-p08 read | AUTO_SAG [BONE] p01 read ...
FINDINGS   RUL spiculated mass 31x28x25 mm  S3#34-38 [LUNG], AUTO_COR p03
LEDGER     {"entries":[{"line_contains":"pleural effusion","evidence":"S3#40-68 [SOFT] both bases clear"}, ...]}
```

### Step 3 — Normal-Proof Ledger & Mandatory Pass 2

1. **Ledger**: every normal template line you keep needs one ledger entry
   (`line_contains` = a phrase from that line, `evidence` = series/slice range/window
   that shows it). Save as `%TEMP%\agy_rad_ephemeral_<session>\ledger.json` and pass
   it as `ledger_path` to `local_assemble_from_patch` / `local_pass2_and_lint`.
   A normal line without proof FAILS lint. If you cannot prove it, delete the line
   or say what was not assessable in LIMITATIONS.
2. **Contradiction rule**: if a finding touches the same anatomy as a normal line
   (e.g. emphysema vs "lungs clear"; 4R node vs "no lymphadenopathy"; C4-5 disc
   vs "no disc/canal narrowing"), rewrite that normal line (`normal_line_rewrites`,
   e.g. "Apart from the above, ...") or remove it. Lint FAILS on contradictions.
3. **Pass 2 is mandatory** for: every positive or equivocal finding (measure in 3
   axes, second plane/window); every high-miss compartment of the region; every
   symptomatic pathway (`clinical_profile` focal symptoms → no "normal" without
   native-res crops; `PAUSE_FOR_CONFIRMATION` if drafted normal); and the protocols
   **Contrast Brain**, **Shoulder/MSK**, **Spine/WSS**, **MRV/MRA**.
4. Any size cut-off, grade or classification in the report → `reference-lookup`.

### Step 4 — Pass 2: Targeted Escalation (Native Resolution >= 768 px)

Execute all five targeted checks for the ambiguous ROI / symptomatic pathway / mandatory protocol:

1. **Targeted Native-Res Zoomed Crops (Ungridded First)**: Render consecutive slices `i-1, i, i+1` centered on the suspect region or symptomatic pathway via `dicom_triage.py --series ... --slices ... --roi-crop x0,y0,x1,y1 --pass2-clean-and-grid` at native full resolution (`>= 768 px`). Inspect ungridded (`_clean.png`) ROIs first so grid lines never obscure 2–3 mm dural/CN/labral lesions.
2. **Orthogonal & Cross-Sequence/Window Correlation**: Match the 3D spatial
   level across perpendicular planes (Ax ↔ Cor ↔ Sag using IOP-verified `orientation`, not trusting swapped `SeriesDescription` names) and verify signal across
   sequences (e.g., PD-FS vs long-TE T2-FS vs non-FS T1) or alternate CT windows
   (e.g., Lung/Bone/Stroke/Liver).
3. **Calibrated Measurement Grid (Separate Measurement Pass)**: Overlay a calibrated **5 mm** grid (`--grid-mm 5`, producing `_grid.png` alongside `_clean.png` when `--pass2-clean-and-grid` is set) from `PixelSpacing` whenever size governs grading (e.g., cuff tear AP x ML + retraction, meningioma/SOL axes, spinal canal/listhesis, `<10 mm` vs `>=10 mm`, stone size, midline shift). Flag uncalibrated views if absent.
4. **PACS-Grade Deterministic Helpers (`dicom_triage.py`)**:
   - **Pre- vs. Post-Contrast Subtraction**: Pass `--subtract <PRE_SN>,<POST_SN>` on Contrast Brain/Spine/MSK/Body studies to generate normalized `Post - Pre` subtraction sheets for subtle dural, cavernous sinus, or parenchymal enhancement.
   - **Overlapping MIP / MinIP Slabs**: Pass 1 auto-emits 10 mm MIP sheets on 3D-TOF MRA/MRV and 10 mm MinIP sheets on SWI/GRE (override via `--mip-slab-mm` / `--minip-slab-mm`, e.g., CT chest lung nodule MIP).
   - **Quantitative HU / ADC Readout**: Pass `--measure-roi S<sn>#<inst>:x0,y0,x1,y1` (even with `--json-only`) to get exact mean ± SD HU (fluid vs. blood vs. fat vs. calcification) or ADC/MR signal rather than eyeballing grayscale intensity.
   - **3D LPS Orthogonal Crosshair Sync**: Pass `--sync-point S<sn>#<inst>:x,y` to auto-project a suspect lesion across Axial, Coronal, and Sagittal series into paired `SYNC_*_clean.png` + `SYNC_*_crosshair.png` sheets.
5. **Grounded Evidence Verification (whenever a criterion/size/grade is used)**: follow `reference-lookup`: `find_in_library` → `read_book_pages` (PDF pages) → `radiopaedia-browser` → `search_web`. Quote the exact sentence in the worksheet.
6. **Hard Acquired-FOV & Console Verification Discipline**: Never report unacquired anatomy (e.g., cervical V1-V3 on intracranial-only COW MRA). Record unresolved visual ambiguities as `[Console verify]: ...` notes **strictly outside** `body.md` and `.docx`.

### Step 5 — Report Assembly & Cleanup Validation

Before concluding the turn, verify all checks pass:
0. **Coverage + ledger**: `coverage_complete: true`; every sheet in the read log;
   lint passed WITH `ledger_path` (0 contradictions, 0 unproven normal lines).
1. **Exclusions preserved only with proof**: every template negative that is kept
   has a ledger entry and is not contradicted by a finding; positive findings
   **bolded**, normal negatives non-bold.
2. **Zero technical/citation clutter**: Confirm zero DICOM tag dumps, series lists,
   Radiopaedia URLs, or `[Console verify]` notes leaked inside the clinical report
   body or exported `.docx`.
3. **Pass 2 accountability** (if triggered): Confirm every Pass 2 uncertainty is
   either resolved with orthogonal/window evidence or flagged in chat under `[Console verify]`.
4. **Worksheet + learning**: export with `--worksheet <tmp>\worksheet.md` (or
   `worksheet_path` in `local_export_and_audit`) so the read log, ledger, Pass-2
   notes and `[Console verify]` items are saved next to the DOCX as
   `<name>_WORKSHEET.md`, and the export is snapshotted for the learning loop.
5. **Zero-retention temp cleanup**: Recursively delete `%TEMP%\agy_rad_ephemeral_<session>\`
   and verify `Test-Path` / `os.path.exists` returns `False`, reporting deletion in
   one brief line.
