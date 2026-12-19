---
name: structured-reporting
description: >-
  Structure radiology findings into zero-PHI body.md files aligned with
  <REPORTING_ROOT>\templates\<modality>\, standardize RADS classifications
  (BI-RADS, LI-RADS, PI-RADS, TI-RADS, O-RADS, Lung-RADS), and assemble
  unusual or unmapped studies cleanly.
---

# Structured Radiology Reporting

Use this skill when converting free-text notes into a clinical report, applying formal RADS categories, or structuring an unusual study lacking a direct file in `<REPORTING_ROOT>\templates\<modality>\`.

## Core Format Rules (`body.md`)
1. **Zero PHI & Zero Clutter**: Never include patient identifiers, dates, `S<Series>#<Slice>` citations, DICOM tags, Radiopaedia URLs, textbook citations, or `[Console verify]` notes inside `body.md` or exported `.docx`.
2. **Preserve Template Exclusions**: When a template exists in `<REPORTING_ROOT>\templates\<modality>\`, start from it verbatim and preserve every normal description and pertinent negative not contradicted by pathology.
3. **Bolding Standard**: **Bold only abnormal findings and positive impression points** (`**...**`). Leave normal findings, subheadings inline colons (unless explicitly bolded), and pertinent negatives non-bold.
4. **Canonical Section Order**:
   - `# <STUDY_TITLE>` (all caps)
   - `TECHNIQUE:` (brief protocol summary; contrast volume/route if CE; zero scanner/UID clutter)
   - `FINDINGS:` (compartment-organized paragraphs/bullets; bilateral paired comparisons; measurements in mm/cm)
   - `IMPRESSION:` (concise numbered points, clinically ranked; positive points **bolded**, negative conclusions unbolded)

## High-Yield Structuring Patterns
- **Contrast Brain / Cranial Neuropathy**: Always retain dedicated compartments for parenchyma/DWI/SWI, ventricles/cisterns, sellar/pituitary, **paired cavernous sinuses, Meckel's caves, orbital apices, tentorial leaflets, and visualized cranial nerves** (symmetric vs focal dural/pachymeningeal thickening/enhancement), paranasal sinuses, and mastoids.
- **Unmapped Studies (e.g., Mammography / Unusual Protocols)**: Build an explicit `FINDINGS:` compartment checklist covering every visualized organ/compartment within the **acquired FOV** only, plus explicit pertinent negatives and standard scoring (e.g., BI-RADS/TI-RADS/PI-RADS/LI-RADS/O-RADS with exact features + final category in `IMPRESSION`).

## Anti-Hedging Diagnostic Commit & Critical Alerts
- **Lead with the Primary Diagnosis**: Never default to vague hedging (*"signal abnormality, clinical correlation advised"*) when imaging features are characteristic. Lead `IMPRESSION` with the **single most likely diagnosis** anchored to physics/compartment criteria (DWI/ADC restriction, quantitative HU/ADC from `--measure-roi`, enhancement kinetics, anatomical compartment, age/sex). Give a ranked 2–3 item differential only when genuinely indeterminate.
- **Mandatory Standardized Grading**: Include formal grading wherever applicable — **Fazekas** (WMH), **ASPECTS** (acute MCA infarct), **Pfirrmann / MSU** (lumbar disc herniation/stenosis), **Patte + Goutallier** (rotator cuff retraction & fatty atrophy), **Bosniak 2019** (renal cysts), and **BI-RADS / PI-RADS / TI-RADS / LI-RADS / O-RADS / Lung-RADS**.
- **Critical / Urgent Finding Chat Banner (Strictly Outside `body.md`)**: Whenever a study demonstrates **acute infarct, intracranial hemorrhage, herniation/mass effect, acute cord compression/cauda equina, pulmonary embolism, aortic dissection/rupture, or tension pneumothorax**, emit a prominent `CRITICAL FINDING ALERT:` banner at the very top of your chat reply so the radiologist is notified immediately (never insert chat banners into `body.md` or `.docx`).
