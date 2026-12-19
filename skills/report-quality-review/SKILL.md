---
name: report-quality-review
description: >-
  Independent blinded image-grounded radiology report verification and quality
  audit (slice citations, IOP plane swap check, FOV gating, blank-history gate,
  completeness, and discrepancy/addendum QA). Use before report publication or
  when auditing report quality.
---

# Report Quality Review & Blinded Verifier Audit

Use this skill during Step 4 of `radiology-orchestrator` prior to `.docx` publication, or whenever conducting a discrepancy/completeness quality audit on drafted radiology reports.

## Independent Blinded Image-Grounded Verifier Audit (Mandatory 2-Step Gate)

Execute on every drafted scan (and across all scans in a multi-scan combined report) as a
**separate subagent on `local-verifier`** (the checker). It must not be the same
context that drafted the report: give it the triage summary path, the sheets folder, the
regional skill name and `knowledge/LESSONS.md`, and only after Step 4A the draft `body.md`.
Fall back to `local-primary` only if local-verifier is unavailable, and say so in chat.

### Step 4-0 — Coverage & Lint Gate (hard fail)
- `triage_summary.json` → `coverage_complete` is `true`; the drafter's read log lists every sheet.
- `local_pass2_and_lint` / `lint_report_body` with `ledger_path` → `ok: true`, `contradictions: []`, `unproven_normal_lines: []`.
- Every lesson in `knowledge/LESSONS.md` for this modality/region was checked (name each in the QA notes).

### Step 4A — Draft-Blinded "Corner-of-the-Film" Miss-Hunter Pass (Anti-Anchoring)
**BEFORE opening `body.md`**, open and visually inspect the Pass-1 contact sheets (and any MIP/MinIP/subtraction sheets) via `read_file` and emit a concise 6-bullet internal checklist covering **only** high-miss compartments:
- **Edges of FOV**: lung apices/bases, adrenal/renal/liver edges, soft tissues, orbits/nasopharynx.
- **Marrow & Bone**: focal marrow replacement, compression fractures, pars interarticularis defects, bony Bankart/Hill-Sachs.
- **Vessels & Flow Voids**: dural venous sinuses, ICA/basilar flow voids, aneurysms on MIP, dissection flaps.
- **Posterior Fossa / CPA / Skull Base**: cavernous sinuses, Meckel's caves, tentorial margins, cerebellar tonsils, IACs.
- **Paranasal Sinuses & Mastoids**: mucosal thickening, air-fluid levels, mastoid effusion.
- **Alignment & Acute Collections**: thin subdural hematomas (on subdural window), listhesis, cord signal/compression.

**CT miss-hunter (from the 2026-12 agy vs Astra review; check each, cite slices):**
- **Chest**: emphysema / bullae on the MinIP emphysema-window slabs (start at `attention_hints`); interlobular septal thickening / reticulation; every nodule (lung-window MIP slabs) with 3 dimensions; mediastinal + hilar nodes station by station incl. calcified nodes (2R/4R/7/10R/10L, AP window); coronary artery calcification; thyroid lower poles; upper abdomen (adrenals, liver dome); thoracic spine on AUTO_SAG (degenerative change, collapse); ribs/sternum on bone window.
- **Neck**: C2–C7 level by level on AUTO_SAG bone (disc-osteophyte complexes, canal/foraminal narrowing, listhesis); lung apices (apex slabs: emphysema, bulla, nodule); thyroid both lobes + isthmus; all nodal levels I–VII incl. retropharyngeal; larynx/pre-epiglottic/paraglottic fat; salivary glands; airway.
- **Brain**: subdural window over convexities; posterior fossa beam-hardening vs bleed; sinuses/mastoids; orbits; calvarium on bone window.
- **Any CT**: edges of the FOV on every window; incidental findings in included organs; dimensions in 3 axes for every mass/node reported.

### Step 4B — Diff Against `body.md` & Full Image-Grounded Audit
Now open `body.md` alongside the Pass-1 sheets and Pass-2 crops (`_clean.png` ungridded first, `_grid.png` / `SYNC_*_crosshair.png` second) and resolve every discrepancy from Step 4A:

1. **Mandatory Direct Image Inspection (`read_file`)**: Never proofread text in isolation; verify every Step 4A bullet and every claim in `body.md` directly against pixels (and `--measure-roi` HU/ADC values when tissue density or diffusion restriction is decisive).
2. **IOP Swap & Consecutive Skull-Base 3D MPR Audit**:
   - Verify true `ImageOrientationPatient` plane (`orientation` / `ORIENT_MISMATCH!` flag in `triage_summary.json`) rather than trusting scanner `SeriesDescription` (`AX`/`COR`/`SAG`) labels.
   - On Contrast Brain / Orbits / Pituitary, verify that **consecutive** (`--skull-base-dense`) `<= 3 mm` CE-MPR slices (and `--subtract` pre-vs-post maps when pre-CE T1 is acquired) through both cavernous sinuses, Meckel's caves, tentorial free margins, orbital apices, and cisterns were inspected (not stride-skipped).
3. **Blank-History Precautionary Gate**: Flag if DICOM clinical history tags are blank on Contrast Brain, Orbits, Pituitary, Spine, or Shoulder and external history was not confirmed — block auto-publish (`PAUSE_FOR_CONFIRMATION`) on any Normal conclusion without confirmed history.
4. **Internal Slice-Citation Evidence Log (Zero-Clutter Boundary)**: Build an internal verification log kept strictly in chat/QA notes (**NEVER inside `body.md` or `.docx`**) citing `S<Series>#<Slice>` for **every positive finding AND every high-risk negative compartment**:
   - Example: `Right cavernous sinus / tentorial free margin / orbital apex: S1100#198-202, S1102#176-186 (true Coronal)`
   - Example: `L5–S1 alignment / retrolisthesis: S2#8`
   - Example: `Supraspinatus footprint & Goutallier bulk: S3#10, S5#7`
5. **Hard Acquired-FOV Coverage Gate**: Inspect `diagnostic_series` descriptions and slice extent before sign-off; **strictly forbid asserting normality OR pathology for unacquired anatomy** (e.g., cervical `V1–V3`/CCA on intracranial-only 3D-TOF COW).
6. **Laterality, Measurements, Levels & Zero-Drift**:
   - Verify Right/Left/Bilateral matches images, title, `FINDINGS`, and `IMPRESSION`.
   - Confirm measurements (mm/cm), vertebral counts (C2 down / S1 up), nerve root assignments, and RADS/grading scores match calibrated images and show **zero cross-report drift** across combined scans (e.g., LS Spine + WSS).
7. **Exclusions, Bolding & Zero-Clutter Hygiene**:
   - Every kept template negative has ledger proof AND does not share anatomy with a finding (else it must be rewritten "Apart from the above, ..." or removed). Never keep a negative just because it is in the template.
   - LIMITATIONS states anything not assessable (unacquired anatomy, artefact, no contrast); it is omitted when there is nothing to say.
   - Positive/abnormal findings and positive impression points **bolded** (`**...**`); normal negatives non-bold. Zero PHI, DICOM tags, Radiopaedia URLs, textbook citations, `S#` tags, or `[Console verify]` flags inside `body.md`/`.docx`.
8. **Final Verdict**:
   - **`PASS_HIGH_CONFIDENCE` (Auto-Publish Eligible)**: ALL scans rated High Confidence, all mandatory Pass-2 / skull-base checks completed, NOT a symptomatic or unconfirmed blank-history study drafted as Normal, zero verifier/`[Console verify]`/FOV/`group_verify_flag`/`prior_verify_flag` issues.
   - **`PAUSE_FOR_CONFIRMATION` (Radiologist Sign-Off Required)**: Any Moderate/Low Confidence scan, symptomatic Normal, unconfirmed blank-history Contrast Brain/Spine/MSK, or any flagged ambiguity. Save `.docx` as `drafted` and present exact flags + QA summary for confirmation.

## Self-Check Feedback Into Learning
Every checker flag that changed the draft is written to the worksheet as `checker flag: <pattern, no PHI>`.
At export these become `self_flag` lessons (`learn_from_reports.record_export`), so the drafter is warned next time.

## Discrepancy & Completeness QA Audit (Ad-Hoc Review)
When reviewing past or batched reports for discrepancies, addenda, or turnaround QA, emit a concise zero-PHI audit summarizing: missing pertinent negatives, laterality/level errors, unverified FOV claims, and formatting/bolding violations.
