---
name: usg-regional-screening
description: >-
  Screen and report Ultrasound (USG) and Doppler studies across Abdomen/Pelvis,
  KUB, Thyroid/Neck (ACR TI-RADS), Breast (BI-RADS), Obstetrics/Gynecology
  (O-RADS/ectopic/biometry), Scrotal/Testicular, MSK/Soft Tissue, and Vascular
  Doppler using optimal keyframe/still selection, high-yield positive catchers,
  confidence-gated escalation, and mandatory regional exclusions. Use when
  reporting USG video clips (.mp4/.avi/.mov), still images (.jpg/.png), or US
  DICOM studies, especially when <REPORTING_ROOT>\templates\usg\ has no matching template.
---

# Ultrasound (USG) & Doppler Regional Screening & Exclusions

Follow `<REPORTING_ROOT>\.agents\rules\reporting-master.md` (zero PHI, crop/mask burned-in header banners before inspecting, `%TEMP%\agy_rad_ephemeral_<session>\` only, immediate cleanup) and pair with `key-slice-triage`. Check `<REPORTING_ROOT>\templates\usg\` first; if empty or lacking a matching file, construct `TECHNIQUE`, `FINDINGS`, and numbered `IMPRESSION` from the region reference linked below without modifying `<REPORTING_ROOT>\templates\`.

## 1. Video Keyframe, Still & Doppler Selection (Pass 1)

1. **Cine Video Clips (`.mp4`, `.avi`, `.mov`) & Multi-frame US DICOMs**:
   - Extract **8–12 (max 16) representative keyframes** per clip/sweep using uniform stride + scene-change fallback via FFmpeg/OpenCV into `%TEMP%\agy_rad_ephemeral_<session>\` ONLY, cropped of patient header banners and tiled into 1–2 sheets.
   - **Prioritize caliper-frozen and Doppler frames**: Frozen measurement frames (`L/W/H`, CBD, renal length, endometrium, fetal CRL/BPD/HC/AC/FL, PSV/EDV/RI/PI) carry highest diagnostic signal; combine with sweep frames to verify dynamic signs (stone mobility, Murphy sign, bowel compressibility, Valsalva reflux, venous compression, cord whirlpool).
2. **Still Images (`.jpg`, `.png`, single-frame US DICOMs)**:
   - Group by transducer/depth (`Curvilinear 3–5 MHz` deep organs/OB vs `Linear 7–15 MHz` thyroid/breast/scrotal/MSK/vascular vs `TVS/TRUS`) and on-screen anatomical annotations.
   - Inspect grayscale morphology first, then Color/Power Doppler and Spectral Doppler traces.
3. **Artifact & Doppler Guardrails**:
   - **True pathology vs artifact**: Look for acoustic shadowing (calculi/calcification), posterior enhancement (simple fluid/cyst), twinkle artifact (calculi), vs edge shadowing, reverberation/comet-tail (colloid/cholesterol polyps), and mirror-image artifact.
   - **Doppler reliability**: Verify arterial Doppler angle `<=60 deg`, appropriate PRF/scale (avoid low-PRF aliasing mimicking high velocity, or high-PRF masking low-flow venous/testicular/ovarian torsion signals), and sufficient color gain without bleed.

## 2. Regional Screening Routing & High-Yield Positive Catchers

Load **only** the single reference file matching the study region for detailed checklists, RADS criteria, and verbatim-ready mandatory pertinent negatives:

| Region | High-Yield Positive Catchers & Grading Triggers | Reference |
|---|---|---|
| **USG Abdomen & Pelvis** | Fatty liver (Grade I–III), cirrhosis/nodular surface/ascites/PV thrombus, cholelithiasis/acute cholecystitis (wall `>3 mm`, Murphy, pericholecystic fluid), CBD `>6–7 mm`, pancreatitis, appendicitis (`>6 mm` non-compressible), intussusception/free fluid | [abdomen-kub-gyne-obs.md](./references/abdomen-kub-gyne-obs.md) |
| **USG KUB** | Nephrolithiasis (shadow + twinkle), hydronephrosis (**SFU Grade 1–4**) & UVJ stone/jets, cortical cyst vs solid mass, bladder wall trabeculation/mass/calculi, pre-void & **PVR** volume, prostate volume/median lobe | [abdomen-kub-gyne-obs.md](./references/abdomen-kub-gyne-obs.md) |
| **USG Obstetrics & Gynecology** | Early pregnancy/ectopic (IUP sac+yolk sac+CRL+FHR vs empty uterus + adnexal ring/hemoperitoneum), 1st–3rd trimester biometry/AFI/placenta/cervix, fibroids/adenomyosis/endometrium, **O-RADS US v2022** adnexal cysts (1–5), **ovarian torsion** (enlarged ovary, whirlpool, absent flow) | [abdomen-kub-gyne-obs.md](./references/abdomen-kub-gyne-obs.md) |
| **USG Thyroid & Neck** | Diffuse thyroiditis/hypervascularity, nodules scored via **ACR TI-RADS** (composition, echogenicity, taller-than-wide, margin, echogenic foci -> TR1–TR5 + FNA thresholds), parathyroid adenoma, salivary sialolith/parotitis, pathologic nodes (loss of fatty hilum, necrosis, microcalcifications) | [neck-breast-scrotal.md](./references/neck-breast-scrotal.md) |
| **USG Breast & Axilla** | Solid/cystic masses scored via **BI-RADS** (orientation parallel vs non-parallel, margin, echo pattern, posterior features, Doppler), duct ectasia/intraductal mass, abscess/mastitis, axillary nodal cortical thickening (`>3 mm`) | [neck-breast-scrotal.md](./references/neck-breast-scrotal.md) |
| **USG Scrotal / Testicular** | **Testicular torsion** (absent/reduced intratesticular flow, spermatic cord whirlpool — **STAT**), epididymo-orchitis, hydrocele/hematocele/pyocele, varicocele (`>2–3 mm` + Valsalva reflux), intratesticular mass vs epididymal cyst, microlithiasis | [neck-breast-scrotal.md](./references/neck-breast-scrotal.md) |
| **USG MSK & Soft Tissue** | Joint effusion/synovitis/Baker cyst, tendon tear (partial vs full-thickness)/tenosynovitis, carpal tunnel median nerve CSA (`>10–12 mm2`), abscess (swirling fluid) vs cellulitis (cobblestoning), lipoma/ganglion/foreign body | [msk-vascular-doppler.md](./references/msk-vascular-doppler.md) |
| **USG Vascular Doppler** | **Carotid** (NASCET `<50%`/`50–69%`/`>=70%` PSV/EDV/ICA:CCA ratio, subclavian steal), **DVT** (non-compressible vein + thrombus), **Limb Arterial** (triphasic vs monophasic tardus-parvus, `>2x` PSV step-up, pseudoaneurysm yin-yang), **Renal/Portal/OB** (RAR `>=3.5`, intrarenal RI, hepatopetal/hepatofugal flow, UA/MCA AEDF/REDF) | [msk-vascular-doppler.md](./references/msk-vascular-doppler.md) |

## 3. Confidence-Gated Escalation Protocol

- **High Confidence (Clear Normal or Unambiguous Classic Finding)**:
  - Accept Pass 1 stills/keyframes (all anatomical compartments clearly visualized, Doppler waveforms/compression views adequate).
  - Preserve **every** mandatory pertinent negative/exclusion for the region from the linked reference.
  - **Skip** dense frame re-extraction and **skip** `radiology-books` / `radiopaedia-browser` / web lookups.
- **Moderate / Low Confidence (Equivocal RADS, Torsion/Ectopic/DVT Borderline, Limited Acoustic Window)**:
  - Trigger Pass 2 immediately:
    1. Extract dense keyframes (every `0.5–1 s` or full sweep burst) around the suspicious clip segment into `%TEMP%` and inspect zoomed ROI crops (checking acoustic shadows, color box angle, PRF aliasing, and caliper marks).
    2. Verify exact **ACR TI-RADS**, **BI-RADS**, **O-RADS US v2022**, **SFU hydronephrosis**, or **NASCET/SRU carotid** thresholds via `radiology-books`, `radiopaedia-browser` (local browser search on `radiopaedia.org`), or web search.
    3. Explicitly note acoustic limitations (bowel gas, obesity, limited compression/Doppler angle) or equivocal findings as `[Console verify / clinical rescan]` in chat **outside** the report body.

## 4. Report Formatting & Validation Checklist

Before finalizing any USG report:
- [ ] Mandatory regional exclusions from `references/` are preserved completely and kept **non-bold**.
- [ ] All positive/abnormal findings in `FINDINGS` and abnormal numbered points in `IMPRESSION` are **bolded** (`**...**`).
- [ ] Zero raw file names, FFmpeg parameters, Radiopaedia URLs, textbook citations, or AI meta-commentary appear inside the report text.
- [ ] `%TEMP%\agy_rad_ephemeral_<session>\` is deleted after drafting.
