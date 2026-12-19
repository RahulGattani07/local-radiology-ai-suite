---
name: mri-spine-screening
description: >-
  Fast sequence/key-slice selection, red-flag and grading catchers, exact
  spinal canal measurement formats, mandatory pertinent negatives, and
  confidence-gated escalation for MRI Cervical, Dorsal, Lumbo-Sacral,
  Cervicodorsal, Dorsolumbar, Whole-Spine Screening, Sacro-Iliac (SI) Joints,
  and Sacrococcygeal studies. Use when triaging spine/SI MRI studies or drafting
  reports from the 10 spine templates in <REPORTING_ROOT>\templates\mri\.
---

# MRI Spine & Sacro-Iliac Screening

Screen spine and sacro-iliac MRI studies rapidly by scanning midline/parasagittal T2/STIR/T1 first, correlating axial T2/GRE at abnormal disc or cord levels, preserving exact template measurements and pertinent negatives, and escalating only on equivocal or positive findings.

## 1. Optimal Key-Slice & Sequence Selection (Pass 1)

Skip 3-plane calibration/ASSET maps, **but RETAIN coronal and sagittal spine scouts/surveys** (`is_scout_retained: true` in `dicom_triage.py`) so scoliosis and vertebral level counting remain directly visible. Inspect paginated `512 px` contact sheets (every slice of every series; full coverage is the default) per diagnostic series in this order:

| Template (`<REPORTING_ROOT>\templates\mri\`) | Pass-1 Priority Sequences & Planes | Key Anatomical Focus |
|---|---|---|
| `mri_cervical_spine.md` | 1. **Sag T2 + Sag STIR** → 2. **Sag T1** → 3. **Ax T2 / T2\* GRE** | CVJ/tonsils, C2–T1 discs, cord caliber/T2 signal, marrow, axial canal/foramina; **AP table C1–C7** |
| `mri_cervical_with_whole_spine_screening.md` | 1. **Cervical Sag T2/STIR/T1 + Ax T2** → 2. **Whole-spine Sag T2** | Full cervical compartments + dorsal/lumbar vertebral height, discs, dorsal cord, conus |
| `mri_cervicodorsal_spine.md` | 1. **Sag T2 + Sag STIR** → 2. **Sag T1** | CVJ/atlanto-axial region, C1–upper dorsal discs, cervicodorsal cord signal, facets |
| `mri_dorsal_spine.md` | 1. **Sag T2 + Sag STIR** → 2. **Sag T1** → 3. **Ax T2** (targeted levels) | Dorsal kyphosis, thoracic disc herniation (calcified/migrated), cord signal, paraspinal soft tissues |
| `mri_dorsolumbar_spine.md` | 1. **Sag T2 + Sag STIR** → 2. **Sag T1** → 3. **Ax T2 (D6–S2)** | Lower dorsal cord, conus/cauda/filum, disc/marrow pathology; **AP table D7–D8 to L5–S1** |
| `mri_lumbar_spine.md` | 1. **Sag T2 + Sag STIR** → 2. **Sag T1** → 3. **Ax T2 (L1–S1)** | Lordosis/listhesis, conus level, discs, lateral recesses/foramina, SI joints; **AP/Trans/Area table** |
| `mri_lumbar_with_whole_spine_screening.md` | 1. **Lumbar Sag T2/STIR/T1 + Ax T2** → 2. **Cervicodorsal Sag T2** | Full lumbar compartments (**L1–L5 AP line**) + cervical/dorsal alignment, discs, cord |
| `mri_whole_spine_screening.md` | 1. **Sag T2 + Sag STIR (Cervical, Dorsal, Lumbar stations)** | Multi-level alignment, marrow replacement/collapse, tandem disc herniations, cord/conus |
| `mri_si_joints.md` | 1. **Oblique Coronal STIR + T1** → 2. **Oblique Axial STIR + T1/T2** | Subchondral BME on STIR (ASAS 2-slice rule), T1 erosions/fat metaplasia/sclerosis/ankylosis |
| `mri_sacrococcygeal.md` | 1. **Sag STIR + Sag T1/T2** → 2. **Ax STIR/T2** (± Post-CE T1FS) | Sacrum/coccyx fracture/lesion, intergluteal cleft sinus/abscess, pelvic floor, bladder/nodes |

## 2. Quick Positive-Finding Catchers & Grading Triggers

- **Mandatory 3-Plane Alignment & Curvature Audit (Never Leave Template Defaults Unverified)**:
  - Check **sagittal cervical/lumbar lordosis** (**straightening** vs maintained) and inspect EVERY level — especially **L5–S1** — for **retrolisthesis / anterolisthesis** along the posterior vertebral body line on midline/parasagittal T2 & T1.
  - Inspect the **retained coronal spine scout/localizer** (`is_scout_retained: true`) for **scoliosis** (convexity side + apex). Never leave template defaults *"lordosis well maintained / alignment normal with no spondylolisthesis"* without slice verification.
- **Disc Extrusion/Migration vs Protrusion & Traversing vs Exiting Root Distinction**:
  - Classify disc contour accurately: **bulge** vs **protrusion** (base wider than dome) vs **extrusion with cranial/caudal migration** (dome wider than neck or migrates above/below endplate) vs **sequestration**. Grade desiccation (**Pfirrmann I–V**) and central lumbar stenosis (**Schizas A–D**).
  - Explicitly separate **traversing** (subarticular / lateral recess, e.g., L5 root at L4–5) vs **exiting** (neural foraminal, e.g., L4 root at L4–5) nerve root compression/impingement on **axial + parasagittal T2** slices.
- **Exact Vertebral Level Counting & Incidental Catchers (Zero Level Drift)**:
  - Count sequentially from **C2 downward** (cervical/cervicodorsal/WSS) and from **S1 upward** (lumbar/dorsolumbar/WSS, noting lumbosacral transitional anatomy & conus level) to pinpoint **D1 / D11 / L1 / L3** vertebral **hemangiomas** (T1↑ + T2↑, suppressed on STIR) and **Schmorl's nodes** without level drift (`D11` vs `L3`).
  - Explicitly inspect **lower dorsal (D9–D12) ligamentum flavum hypertrophy** and posterior cord indentation on every LS+WSS, dorsolumbar, or WSS study.
  - When a patient has both **LS Spine + WSS**, merge into ONE combined `.docx` and enforce **zero cross-report drift** across levels, alignment, and measurements.
- **Cervical / Dorsal / Lumbo-Sacral Canal & Alignment Grades**: Grade spondylolisthesis via **Meyerding (I–V)** and distinguish **lytic (pars defect)** vs **degenerative (facet OA)**. Classify endplates via **Modic (I edema, II fatty, III sclerotic)**. Check cervical canal AP diameter (<10 mm severe / cord flattening / **T2 myelomalacia**).
- **Cord & Conus Emergencies**: Check **conus termination** (normal T12–L1 / L1–L2; <L2–L3 raises tethered cord), **cerebellar tonsillar ectopia** (CVJ), **myelomalacia** (focal intramedullary T2↑ + T1↓ at compression level), epidural hematoma/abscess, and **cauda equina compression** (nerve root clumping/CSF obliteration).
- **Infection vs Marrow Lesion**: **Spondylodiscitis** = contiguous endplate erosion + fluid-bright T2/STIR disc & marrow edema + paraspinal/epidural phlegmon/abscess (subligamentous spread favors TB). **Malignancy** = posterior vertebral body/pedicle involvement with spared disc and convex posterior cortex (**T1 dark marrow**).
- **Sacro-Iliac & Sacrococcygeal**: Active sacroiliitis requires **ASAS criteria** (subchondral STIR BME on ≥2 consecutive slices or ≥2 lesions on 1 slice); correlate T1 for chronic erosions/fat metaplasia/ankylosis. On sacrococcygeal MRI, check **intergluteal pilonidal sinus/abscess**, **sacral insufficiency fracture (Honda-pattern marrow edema)**, and presacral/chordoma masses.

## 3. Mandatory Standard Exclusions & Template Fidelity

- **Rule**: Start from the exact matching template in `<REPORTING_ROOT>\templates\mri\`. Preserve **all** normal descriptions, pertinent negatives, and level-specific canal measurement placeholders/tables unless abnormal.
- **Clinical Formatting**: **Bold only positive/abnormal findings** (`**...**`) in Findings and Impression; keep normal descriptions and pertinent negatives non-bold. Never include DICOM tags, sequence tables, Radiopaedia URLs, or AI commentary in the report/DOCX.
- **Exact Checklists & Grading Tables**: Read the references before finalizing:
  - All 10 spine/SI/sacrococcygeal per-template exclusions & measurement tables: [spine-templates-exclusions.md](./references/spine-templates-exclusions.md).
  - Detailed Modic, Pfirrmann, Schizas, Meyerding, ASAS, and red-flag differentiators: [spine-grading-and-red-flags.md](./references/spine-grading-and-red-flags.md).

## 4. Confidence-Gated & Mandatory Spine Pass-2 Rule

- **Mandatory Pass-2 Calibrated Verification (All Spine / WSS Studies)**: Always run Pass-2 native-res (`>= 768 px`) ROI + `--grid-mm 5` checks on `local-verifier` (or `local-primary` under fallback) before finalizing any Spine/WSS report:
  1. Render targeted high-res zoomed crops at every abnormal disc/cord/listhesis/SI level (`L5–S1` alignment, migrated extrusions, traversing vs exiting roots, lower dorsal ligamentum flavum, hemangiomas) and cross-check Sag T1 vs STIR vs Axial T2/GRE + retained Coronal Scout (scoliosis).
  2. Measure canal AP/transverse/area using DICOM `PixelSpacing` (`--grid-mm 5`) for the template table, verify exact C2-down / S1-up vertebral counts, and enforce zero cross-report drift on LS+WSS combined studies. Cross-check grading via `radiology-books` MCP, `radiopaedia-browser`, or `search_web` when Moderate/Low Confidence.
  3. Flag unresolved ambiguities (e.g., partial-volume cord CSF pulsation artifact vs myelomalacia, single-slice SIJ BME, or subtle pars defect) as `[Console verify]` in chat **outside** the report body. Symptomatic spine studies drafted as Normal MUST pause (`PAUSE_FOR_CONFIRMATION`).
