# CT Chest, HRCT & CTPA Reference

## 1. Key-Slice & Multi-Window Sweep
- **Lung Window (`W 1500 / L -600`)**: Sample apices through posterior costophrenic sulci (16–20 slices + coronal/sagittal MPR). Check trachea/bronchi, fissures, peripheral subpleural zones, and apices.
- **Mediastinal Window (`W 350 / L 45`)**: Great vessels, heart/pericardium, mediastinal/hilar lymph nodes, esophagus, pleural space, chest wall, and visualized upper abdomen (liver, adrenals).
- **CTPA / Aortic Angio (`W 700 / L 120`)**: Trace main -> right/left -> lobar -> segmental -> subsegmental pulmonary arteries on thin slices; evaluate thoracic aorta root to diaphragmatic hiatus.
- **Bone Window (`W 2500 / L 450`)**: Ribs, sternum, clavicles, scapulae, and thoracic vertebrae (sagittal MPR for vertebral height).

## 2. High-Yield Positive Catchers & Grading Triggers
- **Pulmonary Embolism (CTPA)**: Intraluminal low-attenuation filling defect (polo-mint / railway-track sign), saddle/lobar/segmental/subsegmental level, pulmonary infarction (peripheral wedge Hampton hump), **RV strain signs** (**RV/LV basal diameter ratio >1.0** on 4-chamber/axial plane, interventricular septal flattening/bowing, IVC contrast reflux).
- **Acute Aortic Syndrome**: Intimal flap separating true/false lumens (Stanford A vs B), crescentic high-attenuation **intramural hematoma** on NCCT/CECT, penetrating atherosclerotic ulcer (PAU), pericardial/mediastinal hemorrhage.
- **Pleural & Airspace**: **Pneumothorax** (visceral pleural line with absent distal vascularity—check anterior non-dependent chest on supine scans), **pneumomediastinum**, pleural effusion (measure max thickness, loculation, split-pleura sign of empyema), consolidation/air bronchograms, tree-in-bud (endobronchial infection/TB), mosaic attenuation.
- **Interstitial Lung Disease (HRCT)**: Distribution (apical vs basal, subpleural vs bronchovascular) and pattern: **UIP** (basal/subpleural reticulation, traction bronchiectasis, honeycombing) vs **NSIP** (subpleural sparing, GGO/reticulation) vs **HP** (centrilobular GGO nodules + mosaic air-trapping).
- **Pulmonary Nodules**: Measure **mean diameter** `(long + short)/2` on thin lung-window slices.
  - **Lung-RADS v2022 (Screening LDCT)**: Solid baseline `<6 mm` (Cat 2), `6 to <8 mm` (Cat 3), `8 to <15 mm` (Cat 4A), `>=15 mm` (Cat 4B); Part-solid `>=6 mm` total with solid `<6 mm` (Cat 3), solid `6 to <8 mm` (Cat 4A), solid `>=8 mm` (Cat 4B); Pure GGN `<30 mm` (Cat 2), `>=30 mm` baseline (Cat 3); Cat 4X for spiculation/lymphadenopathy/doubling.
  - **Fleischner Society 2017 (Incidental, >=35 yrs, non-immunocompromised/non-cancer)**: Solid `<6 mm`, `6–8 mm`, `>8 mm` stratified by low vs high risk; subsolid `>=6 mm` persistent at 3–6 months.
- **Mediastinum & Nodes**: Short axis >10 mm (ATS/IASLC stations), thymic/anterior mediastinal mass, esophageal wall thickening, cardiomegaly/pericardial effusion/coronary calcification.

## 3. Mandatory Pertinent Negatives (Normal Baseline)
> **Source of truth is now `<REPORTING_ROOT>\templates\ct\ct_chest.md`** (one fact per line). The list below is kept for orientation; every line used needs ledger proof and must not share anatomy with a finding.
- **TECHNIQUE**: [HRCT / CECT / CT Pulmonary Angiography] of the chest was performed from the thoracic inlet to the upper abdomen [without / with IV contrast].
- **FINDINGS**:
  - Both lung fields are clear and normally aerated with no focal consolidation, ground-glass opacity, pulmonary nodule, mass, cavitation, or bronchiectasis.
  - No emphysema or bulla is seen (check MinIP emphysema-window slabs).
  - No interstitial septal thickening, honeycombing, or architectural distortion is seen.
  - The trachea and major central airways are normal in caliber and patent with no endobronchial lesion.
  - [If CTPA]: The main, right, left, lobar, segmental, and visualized subsegmental pulmonary arteries show homogeneous contrast opacification with no intraluminal filling defect to suggest pulmonary embolism. Right-to-left ventricular ratio is normal without septal bowing.
  - [If CECT]: The thoracic aorta and great vessels are normal in caliber and course with no aneurysm, intimal flap/dissection, or intramural hematoma.
  - The mediastinal compartments are unremarkable with no mass.
  - No enlarged or calcified mediastinal or hilar lymph nodes (checked station by station).
  - No coronary artery calcification.
  - The visualized thyroid lower poles are unremarkable.
  - The heart is normal in size without pericardial effusion or thickening.
  - Both pleural spaces are clear with no pleural effusion, thickening, or pneumothorax.
  - The ribs, sternum, clavicles and scapulae are unremarkable without fracture or focal lytic/sclerotic lesion.
  - The thoracic spine shows normal alignment with no significant degenerative change or collapse (AUTO_SAG).
  - The chest wall soft tissues are unremarkable.
  - Visualized upper abdominal organs (liver, spleen, adrenals) are unremarkable.
- **IMPRESSION**:
  1. [If CTPA]: No CT evidence of acute pulmonary embolism.
  2. No significant abnormality is detected on this CT scan of the chest.
