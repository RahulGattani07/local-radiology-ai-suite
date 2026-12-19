---
name: xray-regional-screening
description: >-
  Screen and report Plain Radiography (X-ray / CR / DX) studies across Chest
  (PA/AP/Lateral), Abdomen (Erect/Supine), Cervical/Dorsal/Lumbar Spine,
  Pelvis/Hip, and Extremities/Joints using mandatory technical adequacy checks,
  systematic positive catchers, confidence-gated escalation, and mandatory
  regional exclusions. Use when reporting or reviewing CR/DX DICOM radiographs
  or X-ray images, especially when <REPORTING_ROOT>\templates\xray\ has no matching template.
---

# Plain Radiography (X-Ray) Regional Screening & Exclusions

Follow `<REPORTING_ROOT>\.agents\rules\reporting-master.md` (zero PHI, crop/mask burned-in pixel banners before inspecting, `%TEMP%\agy_rad_ephemeral_<session>\` only, immediate cleanup) and pair with `key-slice-triage`. Check `<REPORTING_ROOT>\templates\xray\` first; if empty or lacking a matching file, construct `TECHNIQUE`, `FINDINGS`, and numbered `IMPRESSION` from the region reference linked below without modifying `<REPORTING_ROOT>\templates\`.

## 1. Image Prep & Mandatory Technical Adequacy Check (Pass 1)

Verify `PhotometricInterpretation` (`MONOCHROME1` vs `MONOCHROME2` and Presentation LUT polarity) so bone appears bright and air appears dark before rendering 1–2 full-aspect PNGs (`~1536–2048 px` long edge; never tiny tiles) into `%TEMP%`. Evaluate technical adequacy **first** and state clinically significant limitations in `TECHNIQUE` (e.g., AP supine magnification, rotated film, expiratory film):

| Check | Chest (PA/AP/Lat) | Abdomen (Erect/Supine) | Spine / Pelvis / Extremities |
|---|---|---|---|
| **Projection & Laterality** | PA vs AP, Erect vs Supine; verify `R`/`L` marker | Erect (free air / fluid levels) vs Supine; `R`/`L` | Minimum **2 orthogonal views** (AP + Lateral); oblique/special views when acquired |
| **Rotation** | Medial clavicles equidistant from spinous process | Symmetric iliac wings / obturator rings | True lateral (superimposed posterior margins / femoral condyles); symmetric pelvis |
| **Inspiration / Exposure** | `>=5–6` anterior ribs (or `9–10` posterior) above right diaphragm; thoracic spine faintly visible behind heart | Soft-tissue psoas/flank stripes discernible without burnout | Sharp cortical margins and trabecular detail; non-rotated joint spaces |
| **Coverage** | Lung apices to both costophrenic angles | Diaphragm domes (on erect) down to pubic symphysis / hernial orifices | C1–T1 junction on C-spine (flag if C7–T1 obscured); **joint above + joint below** for long bones |

## 2. Regional Screening Routing & Systematic Positive Catchers

Load **only** the single reference file matching the study region for systematic search checklists, classification triggers, and verbatim-ready mandatory pertinent negatives:

| Region | Systematic Positive Catchers & Classification Triggers | Reference |
|---|---|---|
| **Chest (PA / AP / Lateral)** | **Lines/tubes FIRST** (ETT `3–5 cm` above carina, CVC at cavoatrial junction, NGT below diaphragm in stomach, ICD position), **pneumothorax** (visceral pleural line / deep sulcus sign), **pleural effusion** (meniscus/blunted CP angle), consolidation/collapse (silhouette signs, fissure shift), pulmonary edema/ILD, nodule/mass/hilar fullness, **cardiomegaly** (`CTR >0.50` on PA) / widened mediastinum (`>8 cm`), **subdiaphragmatic free air**, rib/clavicle fractures | [chest-abdomen.md](./references/chest-abdomen.md) |
| **Abdomen (Erect / Supine)** | **Pneumoperitoneum** (erect subdiaphragmatic crescent; supine Rigler double-wall / falciform ligament signs), **bowel obstruction** (erect multiple air-fluid levels `>2.5 cm` / differential heights; supine small bowel `>3 cm` vs colon `>6 cm` / cecum `>9 cm`), **volvulus** (sigmoid coffee-bean sign), radiopaque calculi (KUB/gallstones/appendicolith), organomegaly, spine/pelvis lesions | [chest-abdomen.md](./references/chest-abdomen.md) |
| **Cervical / Dorsal / Lumbar Spine** | 4 parallel alignment lines (anterior/posterior vertebral, spinolaminal, spinous tips), predental space (`<=3 mm` adult / `<=5 mm` child), prevertebral soft tissue (`C2 <=7 mm`, `C6 <=22 mm`), compression wedge vs burst (posterior cortex/interpedicular widening), pedicle **"winking owl"** sign, disc space narrowing/endplate erosion, pars defect + **Meyerding** spondylolisthesis | [spine-pelvis-extremities.md](./references/spine-pelvis-extremities.md) |
| **Pelvis & Hip** | Pelvic ring arcs (iliopectineal, ilioischial, **Shenton line**, teardrop, symphysis `<=5 mm`, SI joints), femoral neck (**Garden**) / intertrochanteric fractures, lesser trochanter avulsion, hip dislocation, **femoral head AVN** (crescent sign/collapse), joint space narrowing/OA | [spine-pelvis-extremities.md](./references/spine-pelvis-extremities.md) |
| **Extremities & Joints** | **ABCs** (Alignment, Bone cortex/trabeculae, Cartilage/joint space, Soft tissues/fat pads); subtle catchers: elbow **sail / posterior fat pad sign**, knee **lipohemarthrosis / Segond**, ankle **Weber / medial clear space `<=4 mm`** + Maisonneuve check, shoulder **lightbulb / rim / Hill-Sachs**, wrist **Gilula arcs / scapholunate `>3 mm` / scaphoid**, calcaneus **Bohler angle (`20–40 deg`)**, **Salter-Harris I–V**, **AO-OTA** fracture characterization | [spine-pelvis-extremities.md](./references/spine-pelvis-extremities.md) |

## 3. Confidence-Gated Escalation Protocol

- **High Confidence (Technically Adequate Views + Clear Normal or Classic Finding)**:
  - Accept Pass 1 full-resolution radiograph inspection across all acquired views.
  - Preserve **every** mandatory pertinent negative/exclusion for the region from the linked reference.
  - **Skip** extra cropped zoom renders and **skip** `radiology-books` / `radiopaedia-browser` / web lookups.
- **Moderate / Low Confidence (Subtle Hairline Cortex, Overlapping Anatomy, Suboptimal Film, Complex Classification)**:
  - Trigger Pass 2 immediately:
    1. Render high-resolution **zoomed ROI crops** (for CXR apices/retrocardiac/costophrenic zones, subtle cortical buckle/impaction, or fat-pad displacement; consider contrast-stretched/inverted crop in `%TEMP%` for hairline fracture or visceral pleural edge).
    2. Cross-correlate every suspicious focus across orthogonal AP/Lateral/Oblique views.
    3. Verify classification criteria (`AO-OTA`, `Salter-Harris`, `Garden`, `Weber`, `Meyerding`, `Schatzker`) via `radiology-books`, `radiopaedia-browser` (local browser search on `radiopaedia.org`), or web search.
    4. Flag suboptimal coverage (`C7–T1 not seen`, `AP supine`, `single view only`) or occult fracture suspicion (`[Console verify / recommend repeat view or CT]`) in chat **outside** the report body.

## 4. Report Formatting & Validation Checklist

Before finalizing any X-ray report:
- [ ] Mandatory regional exclusions from `references/` are preserved completely and kept **non-bold**.
- [ ] All positive/abnormal findings in `FINDINGS` and abnormal numbered points in `IMPRESSION` are **bolded** (`**...**`).
- [ ] Zero DICOM metadata, pixel window values, Radiopaedia URLs, textbook citations, or AI meta-commentary appear inside the report text.
- [ ] `%TEMP%\agy_rad_ephemeral_<session>\` is deleted after drafting.
