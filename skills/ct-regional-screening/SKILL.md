---
name: ct-regional-screening
description: >-
  Screen and report CT and CTA studies across Brain, PNS/Temporal Bone, Neck,
  Chest/HRCT/CTPA, Abdomen/Pelvis (triphasic liver, trauma, bowel), KUB, and
  Spine/Extremities using modality-specific CT window presets, rapid key-slice
  full-coverage reading (every slice, slabs, auto MPR), high-yield positive
  catchers, mandatory Pass 2, ledger-proved regional normals, and the one-fact-per-line
  templates in <REPORTING_ROOT>\templates\ct\. Use when reporting or reviewing CT/CTA DICOM
  studies, especially when <REPORTING_ROOT>\templates\ct\ has no matching template.
---

# CT Regional Screening & Exclusions

Follow `<REPORTING_ROOT>\.agents\rules\reporting-master.md` (zero PHI, `%TEMP%\agy_rad_ephemeral_<session>\` only, immediate cleanup) and pair with `key-slice-triage` for scout/localizer skipping and Pass 1 rendering. Check `<REPORTING_ROOT>\templates\ct\` first; if empty or lacking a matching file, build `TECHNIQUE`, `FINDINGS`, and numbered `IMPRESSION` from the region reference linked below without modifying `<REPORTING_ROOT>\templates\`.

## 1. Required CT Windowing Presets (Width / Level in HU)

Convert stored pixels via `HU = pixel * RescaleSlope + RescaleIntercept` before windowing. Never evaluate brain, lung, or bone solely on a single soft-tissue window.

| Region | Pass 1 Required Windows (`W / L` HU) | Optional / Pass 2 Escalation Window |
|---|---|---|
| **Brain / CTA Head** | Brain `80 / 40`, Subdural/Blood `175 / 70`, Bone `3000 / 500` | Stroke hyperacute `40 / 40`; CTA vessel `650 / 180` |
| **PNS / Temporal Bone** | Sinus Soft `350 / 40`, Sinus Bone `2200 / 400` | Temporal Bone Ultra-sharp `4000 / 700` |
| **Neck / CTA Neck** | Neck Soft `350 / 45`, Bone `2500 / 450` | Vessel/Angio `650 / 180`; Lung apices `1500 / -600` |
| **Chest / HRCT / CTPA** | Lung `1500 / -600`, Mediastinal `350 / 45`, Bone `2500 / 450` | CTPA/Aorta `700 / 120`; Liver/Adrenal `150 / 60` |
| **Abdomen & Pelvis** | Soft `400 / 45`, Lung Bases `1500 / -600`, Bone `2500 / 450` | Triphasic Liver `150 / 70`; Angio/Blush `650 / 180` |
| **CT KUB / CTU** | Soft `400 / 45`, Bone `2500 / 450` | Excretory Urothelial `700 / 150`; Lung Bases `1500 / -600` |
| **Spine & Extremities** | Bone `2500 / 500`, Soft/Disc `350 / 45` | Fracture/3D MPR Bone `3000 / 600` |

## 2. Rapid Key-Slice Sampling (Pass 1)

1. **Skip non-diagnostic series**: Exclude `SCOUT`, `TOPOGRAM`, `SURVIEW`, `CAL`, and dose-report secondary captures.
2. **Select core kernels & phases**:
   - Standard NCCT/CECT: Prefer `3–5 mm` thick reconstructions (plus sagittal/coronal MPRs if provided) for Pass 1 when paired with `0.625–1.25 mm` thin stacks; reserve thin stacks for Pass 2 zooms or sub-millimeter temporal bone/CTPA review.
   - Multiphase (Triphasic Liver / Trauma / CTU): Sample matched Z-levels side-by-side across NCCT, arterial, portal venous, and delayed phases.
3. **Full coverage (no sampling)**: `dicom_triage.py` renders every thick-recon slice per indicated window, every thin-stack slice as contiguous 5 mm slabs (or marks it covered by a same-plane thick recon), auto sagittal/coronal MPR when none were sent, chest MinIP (emphysema window) + MIP slabs, and lung-apex slabs on neck studies. `coverage_complete` must be `true`. Read every sheet; `attention_hints` only set the order.

## 2b. Templates (one fact per line)

Use `<REPORTING_ROOT>\templates\ct\ct_<region>.md` (`ct_chest`, `ct_neck`, `ct_brain`, `ct_pns`, `ct_abdomen_pelvis`, `ct_kub`). Each normal fact is on its own line (e.g. emphysema/bullae, septal thickening, calcified nodes, coronary calcium, thyroid, spine degenerative change, lung apices) so a finding replaces exactly one line instead of contradicting a combined sentence. Every line you keep needs a ledger entry; anything not assessable goes in LIMITATIONS. If no template matches, build the body from the reference file's pertinent negatives, one per line.

## 3. Regional Screening Routing & High-Yield Positive Catchers

Load **only** the single reference file matching the study region for detailed compartment workflows and verbatim-ready mandatory pertinent negatives:

| Region | High-Yield Positive Catchers & Grading Triggers | Reference |
|---|---|---|
| **NCCT / CECT Brain (+ CTA/CTV)** | ICH/SAH/SDH/EDH, hyperdense MCA, loss of grey-white/insular ribbon (ASPECTS), midline shift/herniation, hydrocephalus, venous sinus thrombus, SOL, skull fractures | [neuro-ent-neck.md](./references/neuro-ent-neck.md) |
| **CT PNS & Temporal Bone** | Sinus opacification/air-fluid level (Lund-Mackay), hyperdense fungal disease/erosion, OMC obstruction, Keros/lamina papyracea breach, otomastoiditis/coalescent mastoiditis, scutum/ossicular erosion, tegmen/SCC dehiscence, temporal fracture | [neuro-ent-neck.md](./references/neuro-ent-neck.md) |
| **CT Neck** | Deep neck abscess/phlegmon (retropharyngeal/parapharyngeal/Ludwig), airway compromise, necrotic/pathologic nodes (levels I–VII), thyroid/salivary mass or sialolith, IJV/carotid thrombus or dissection | [neuro-ent-neck.md](./references/neuro-ent-neck.md) |
| **HRCT / CECT Chest & CTPA** | PE filling defects + RV/LV >1.0, aortic dissection/IMH, pneumothorax/pneumomediastinum, consolidation/GGO/tree-in-bud, ILD (UIP vs NSIP), nodules (Lung-RADS v2022 / Fleischner), pleural/pericardial effusion, nodes, rib fractures | [chest-cardiac.md](./references/chest-cardiac.md) |
| **CECT Abdomen & Pelvis** | Pneumoperitoneum (lung window), SBO/LBO transition & ischemia/pneumatosis, appendicitis/diverticulitis/pancreatitis (CTSI), cholecystitis, triphasic liver **LI-RADS** & PVT, **AAST** solid-organ trauma/blush, **Bosniak** renal cyst, AAA | [abdomen-pelvis-kub.md](./references/abdomen-pelvis-kub.md) |
| **CT KUB / CTU** | Stone size/location/mean HU, hydroureteronephrosis, perinephric stranding, ureteral rim sign vs phlebolith comet-tail, bladder calculus, CTU urothelial filling defect/wall thickening | [abdomen-pelvis-kub.md](./references/abdomen-pelvis-kub.md) |
| **CT Spine & Extremities** | C1–C2 (Jefferson/odontoid/hangman), burst retropulsion/Chance/facet lock (AO Spine/Denis), pars defect, intra-articular fractures (Schatzker/Sanders/pilon/scaphoid/acetabulum/AO-OTA), lipohemarthrosis, occult hip/pelvic fracture | [spine-extremities.md](./references/spine-extremities.md) |

## 4. Mandatory Pass 2 (no fast exit)

- Every scan: all sheets read, region high-miss compartments checked (see `report-quality-review` CT miss-hunter list), ledger entry for every kept normal line.
- Every positive/equivocal finding:
  1. Thin-slice native-res crops at the Z-range (`--series --slices --roi-crop --pass2-clean-and-grid`) and the orthogonal plane (AUTO_SAG / AUTO_COR or `--sync-point`).
  2. Escalation windows (stroke `40/40`, subdural `175/70`, lung `1500/-600` for free air, emphysema `400/-850` MinIP, bone `3000/600`).
  3. HU ROI (`--measure-roi`) when density decides the diagnosis; 3 dimensions via `PixelSpacing`.
  4. Any criterion or cut-off (Fleischner, Lung-RADS, LI-RADS, Bosniak, AAST, AO-OTA, ASPECTS, node short-axis) → `reference-lookup`, quote in worksheet.
  5. Unresolved items → `[Console verify]` in the worksheet, never in the report.
- MedGemma (`medgemma_visual_consult`) is advisory: it can point to a slice to re-check, never confirm a normal.

## 5. Report Formatting & Validation Checklist

Before finalizing any CT report:
- [ ] `coverage_complete: true`; lint passed with `ledger_path` (no contradictions, no unproven normal lines).
- [ ] Kept regional negatives are ledger-proved, non-bold, and none shares anatomy with a finding (rewrite "Apart from the above, ..." or remove).
- [ ] All positive/abnormal findings in `FINDINGS` and abnormal numbered points in `IMPRESSION` are **bolded** (`**...**`).
- [ ] Zero DICOM tags, HU window presets, Radiopaedia URLs, textbook citations, or AI meta-commentary appear inside the report text.
- [ ] `%TEMP%\agy_rad_ephemeral_<session>\` is deleted after drafting.
