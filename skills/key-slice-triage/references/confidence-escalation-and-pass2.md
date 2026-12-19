# Confidence-Gated Verification & Pass 2 Escalation Reference

Use this gate immediately after inspecting Pass 1 contact sheets (and full-aspect
X-ray/USG frames). The goal is **zero wasted work on obvious normals/classics**
and **high diagnostic precision on subtle or borderline cases**.

---

## 1. Confidence Decision Matrix

### There is no fast exit (2026-12 upgrade)

Every study is read in full: all contact sheets (`coverage_complete: true` in
`triage_summary.json`), every series, every window. "High confidence" now only
means fewer extra Pass-2 crops, never fewer slices read and never skipped checks.

Even for a confident normal study you must still:
1. Fill the normal-proof ledger: one entry per normal template line kept, citing
   the sheet/slice range that shows it (e.g. `S3#1-68 [LUNG] + MinIP slabs 1-14`).
2. Run every high-miss compartment check of the region (see `report-quality-review`
   CT/MRI miss-hunter list) with a ledger entry each.
3. Use `reference-lookup` for any size, grade or named criterion you put in the report.

### Active "Prove-Normal", Mandatory Pass-2 & Moderate / Low Confidence -> Trigger Pass 2

Escalate immediately if **ANY** of the following apply:

| Trigger Category | Concrete Clinical / Imaging Examples |
| :--- | :--- |
| **Active "Prove-Normal" Gate (Symptomatic Study)** | `clinical_profile` mentions **ptosis, diplopia, CN palsy, trauma, instability, radiculopathy, weakness, myelopathy**, or focal deficit -> **forbid** Pass-1 Normal fast-exit; force native full-res Pass-2 ROI crops (`>= 768 px`) of the symptomatic pathway (e.g., cavernous sinus + orbital apex + CN III/IV/VI for ptosis) AND **block auto-publish** (`PAUSE_FOR_CONFIRMATION`) if drafted as Normal. |
| **Mandatory Pass-2 Protocol** | **Contrast Brain** (pre- vs post-CE T1 symmetry + cavernous sinus/orbital apex/post-op bed), **Shoulder/MSK** (cuff tear size/retraction/Goutallier + Hill-Sachs/Bankart), **Spine/WSS** (3-plane alignment/retrolisthesis/scoliosis, extrusion vs protrusion, traversing vs exiting root, exact C2-down/S1-up level count), **MRV/MRA** (source-slice confirmation + Hard Acquired-FOV check). |
| **Subtle / Equivocal Finding** | Possible small rotator cuff / labral / meniscal tear; hairline cortical fracture; subtle subdural/SAH hyperdensity; early acute infarct (`DWI` vs shine-through); tiny ureteric stone vs phlebolith; trace free fluid |
| **Artifact vs. True Pathology** | **Magic-angle (`~55°`)** PD hyperintensity in supraspinatus/patellar tendon vs tendinosis; **peripheral fat-sat inhomogeneity** near FOV edge (e.g., ACJ/clavicle) vs marrow edema; **Gibbs/truncation** cord line vs syrinx; **pulsation/flow ghosting** vs thrombus; **beam-hardening** in posterior fossa/petrous ridge vs hemorrhage; **partial volume averaging** |
| **Borderline RADS / Grading** | Any score/grade threshold: **TI-RADS**, **BI-RADS**, **PI-RADS**, **O-RADS**, **LI-RADS**, **Lung-RADS**, **Bosniak**, **Fleischner**, **Fazekas**, **Modic**, **Pfirrmann**, **Ellman** (`<50%` vs `>50%` vs full-thickness cuff tear), **DeOrio-Cofield** (`<1 cm` vs `>=1 cm`), **Patte**, **Goutallier**, **Bigliani**, **AO/OTA**, **AAST**, **Parks / St James** |
| **Technical / Coverage Limit** | Motion blur, metal susceptibility artifact, missing phase/plane, uncalibrated `PixelSpacing`, incomplete FOV (never assert unacquired segments) |

---

## 2. Pass 2 Escalation Protocol (5 Steps)

### Step A — Targeted Native-Resolution ROI Crops (`>= 768 px`)
- Render slices `i-1, i, i+1` centered on the suspect region or symptomatic pathway (`S<SeriesNumber>#<idx>`) via `dicom_triage.py --series ... --slices ... --roi-crop x0,y0,x1,y1` at native full resolution (`>= 768 px`), saved as lossless PNGs in `%TEMP%\agy_rad_ephemeral_<session>\`.
- Never dump an entire 30–300 slice series individually when a targeted ROI crop suffices.

### Step B — Orthogonal Plane & Cross-Sequence / Window Correlation
- **MRI**: Verify any suspect finding in **>= 2 orthogonal planes** (using 3D
  `ImagePositionPatient` mapping to find the nearest perpendicular slice) AND
  cross-check across sequences:
  - *Magic-angle vs tendinosis/tear*: True fluid/tear persists as fluid-bright on
    **long-TE T2-FS**; magic-angle fades on long-TE T2 (`TE >= 60–80 ms`).
  - *True edema vs edge fat-sat failure*: True marrow edema shows corresponding
    **T1 hypointensity** on non-fat-sat T1 (`S_T1`); peripheral coil/fat-sat dropout
    retains normal fatty T1 hyperintensity.
  - *DWI ischemia vs T2 shine-through*: Cross-check **ADC dark drop** + **FLAIR/b0**.
- **CT**: Correlate Axial ↔ Sagittal/Coronal MPRs and toggle narrow/wide windows
  (e.g., Stroke `W:40 L:40` for subtle hypodensity; Subdural `W:180 L:70` against
  calvarium; Bone vs Soft Tissue for gas vs fat vs cortex).

### Step C — Calibrated `PixelSpacing` Measurement Grid
When grading or clinical thresholds depend on exact millimeters (e.g., `<10 mm`
tear, `>50%` thickness, AHI `7–14 mm`, node short-axis, stone size, midline shift):
- Overlay a calibrated **5 mm (or 10 mm) dashed grid / scale bar** directly onto
  the Pass 2 ROI crop using `PixelSpacing = [row_mm, col_mm]`:

```python
# Overlay calibrated 5 mm grid onto uint8 grayscale/RGB ROI array crop_arr
from PIL import Image, ImageDraw
row_mm, col_mm = float(pixel_spacing[0]), float(pixel_spacing[1])
px_step_y, px_step_x = 5.0 / row_mm, 5.0 / col_mm
# Draw crisp 1-px translucent/accent grid lines every px_step_x / px_step_y
# and label "Grid = 5 mm" in corner of the transient PNG inside %TEMP% only.
```

- If `PixelSpacing` is absent (e.g., secondary capture JPEG/PNG without DICOM
  calibration or external video), **never fabricate mm measurements** — rely on
  machine-burned ruler scale bars if visible or report qualitative proportions and
  add `[Console verify]` for exact caliper measurement.

### Step D — Grounded Literature & Criteria Lookup
Cross-check exact grading thresholds and differentials before finalizing:
1. **`radiology-books` MCP** (local, fast, primary):
   - Call `search_book_indexes(query=...)` -> `read_book_pages(book_filename=..., start_page=..., end_page=...)`,
     or `search_textbooks(query=...)`.
2. **`radiopaedia-browser` skill (`radiopaedia.org` via local `browser` subagent)** (supplementary, Moderate/Low Confidence only):
   - Follow [radiopaedia-browser](../../radiopaedia-browser/SKILL.md): invoke Local Agent's
     built-in `browser` subagent (`invoke_subagent` with `TypeName='browser'`,
     required `Role='Radiopaedia Reference Lookup'`, and default `Model='flash'`)
     to search `https://radiopaedia.org` in the local browser with a zero-PHI
     clinical query.
   - If the browser subagent encounters a CAPTCHA/anti-bot challenge, login wall,
     or timeout, **do not retry in a loop** — fall back immediately to `search_web`
     for Radiopaedia-aligned grading criteria.

### Step E — `[Console verify]` Flagging Discipline
- Whenever Pass 2 cannot definitively resolve a boundary (e.g., tiny intact bursal
  rim vs pinhole full-thickness tear; edge fat-sat dropout vs mild osteitis;
  vascular channel vs tiny subcortical cyst), state the favored interpretation +
  key differential cleanly in the clinical report **AND** append a concise
  `[Console verify]` note **strictly in chat outside the report block and never
  in the exported `.docx`**.
- Keep all MCP textbook page numbers, Radiopaedia URLs, and grading definitions
  in chat notes only — never inside the clinical report body.
