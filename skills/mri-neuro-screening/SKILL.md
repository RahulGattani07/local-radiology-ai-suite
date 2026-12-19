---
name: mri-neuro-screening
description: >-
  Fast sequence/key-slice selection, high-yield red-flag catchers, mandatory
  pertinent negatives, and confidence-gated escalation for MRI Brain (plain,
  contrast, screening, CPA/IAC, MRA COW, MRA Brain & Neck, MRV, Epilepsy,
  MRS), Pituitary, Orbits, and Neck studies. Use when triaging neuro MRI
  studies or drafting reports from the 12 neuro/head-neck templates in
  <REPORTING_ROOT>\templates\mri\.
---

# MRI Neuro & Head/Neck Screening

Screen neuro MRI series rapidly by prioritizing the highest-yield diagnostic sequences first, preserving every template pertinent negative untouched on normal compartments, and escalating only on equivocal or abnormal findings.

## 1. Optimal Key-Slice & Sequence Selection (Pass 1)

Skip 3-plane calibration/ASSET maps. Inspect paginated `512 px` contact sheets (every slice of every series; full coverage is the default) per diagnostic series in the priority order below:

| Template (`<REPORTING_ROOT>\templates\mri\`) | Pass-1 Priority Sequences & Planes | Key Anatomical Targets / Slices |
|---|---|---|
| `mri_brain_plain.md` | 1. **Ax DWI/ADC** → 2. **Ax FLAIR** → 3. **Ax SWI/T2\*** → 4. **Ax T2 / Sag T1** | Cortex/deep nuclei, basal cisterns, CPA/IAC, midline corpus callosum/pituitary, mastoids |
| `mri_brain_contrast.md` | 1. **Ax DWI/ADC & FLAIR** → 2. **Post-CE T1 (Ax/Cor/Sag)** vs **Pre-T1** (verify true IOP plane against swapped `SeriesDescription`; inspect consecutive central skull-base MPR slices) → 3. **SWI** | Parenchyma, ependyma, leptomeninges, cavernous sinuses, tentorial leaflets, orbital apices, CN III–VI, IAC/CPA, skull base |
| `mri_brain_screening.md` | 1. **Ax DWI/ADC** → 2. **Ax FLAIR** | Parenchyma, ventricles/cisterns, midline shift, major ICA/basilar flow voids, orbits/sinuses |
| `mri_brain_cp_angle_iac.md` | 1. **3D CISS/FIESTA (Ax/Cor)** → 2. **Post-CE T1FS** (if CE) → 3. **DWI + FLAIR** | IAC width/CSF, CN VII–VIII, CN V root entry zones, cochlea/vestibule/SCCs, CPA cistern |
| `mri_brain_mr_angiography.md` | 1. **3D-TOF COW MIPs + source partitions** → 2. **DWI/ADC + FLAIR + GRE** | ICA termini, A1/A2/ACom, M1/M2, PCom, V4/basilar/PCA bifurcations; parenchymal stroke/bleed |
| `mri_brain_mr_venography.md` | 1. **2D-TOF MRV MIPs + source** → 2. **Sag/Ax T1 + FLAIR + SWI/GRE** | SSS, ISS, straight sinus, torcular, transverse/sigmoid sinuses, internal cerebral/Galen/IJV |
| `mri_brain_neck_angiography.md` | 1. **3D-TOF COW + Neck 2D-TOF/CE-MRA MIPs & source** → 2. **DWI + FLAIR** | Arch/great-vessel origins, CCA/carotid bulbs/cervical ICA/ECA, V1–V4, basilar, COW |
| `mri_brain_seizure_protocol.md` | 1. **Oblique Coronal thin T2 & FLAIR** (⊥ hippocampus) → 2. **Thin 3D T1/IR** → 3. **DWI/SWI** | Hippocampal volume/architecture/T2 signal, temporal horns, cortex/GM-WM junction, ventricles |
| `mri_brain_spectroscopy.md` | 1. **MRS spectrum (short 30–35 ms & int 135–144 ms TE)** + **voxel scout** → 2. **Contralateral control** | Cho (3.2), Cr (3.0), NAA (2.0), mI (3.56), Lac/Lip (0.9–1.3 ppm; inverted at int TE) |
| `mri_pituitary.md` | 1. **Dynamic CE Coronal T1** (early frames) → 2. **Thin Cor/Sag T1 & T2** → 3. **Whole-brain FLAIR/DWI** | Anterior lobe homogeneity, posterior bright spot, stalk midline, optic chiasm, cavernous ICA |
| `mri_orbits.md` | 1. **Cor & Ax STIR/T2FS** → 2. **Pre/Post-CE T1FS** → 3. **DWI + T1** | Globes/retina-choroid-sclera, optic nerves (intraorbital/canalicular/prechiasmatic), EOMs, fat, apex |
| `mri_neck.md` | 1. **Ax & Cor STIR / T2FS** → 2. **Ax T1** → 3. **DWI + Post-CE T1FS** (if CE) | Mucosal airway, deep neck fat spaces, larynx, parotid/submandibular, thyroid, nodes, vessels |

## 2. Quick Positive-Finding Catchers & Grading Triggers

- **Acute Stroke / Hemorrhage**: Focal cortical/subcortical **DWI hyperintensity + low ADC** (vascular territory); blooming on **SWI/T2\*** (parenchymal ICH, microbleeds, SAH sulcal FLAIR/SWI). Note mass effect, midline shift (mm), and herniation (subfalcine, uncal, tonsillar).
- **WM Disease / Masses**: Grade periventricular and deep WMH via **Fazekas (0–3)** when clinically relevant. On CE brain, assess ring/nodular/leptomeningeal/ependymal enhancement and **DWI** (restricted abscess center vs necrotic tumor).
- **CPA / IAC & Cranial Nerves**: Separate **vestibular schwannoma** (intracanalicular expansion, acute dural angle, **Koos Grade I–IV**) from **meningioma** (broad dural base/tail, obtuse angle) and **epidermoid** (marked **DWI restriction**). Check **CN V root entry zone** for vascular loop compression/displacement and inner ear fluid signal loss on CISS/FIESTA.
- **Cavernous Sinus, Tentorium, Orbital Apex & Cranial Nerves (Mandatory on Every Brain / Contrast Brain / Orbits)**: Compare **pre- vs post-contrast T1 coronal and axial symmetry** (verifying IOP `orientation` rather than trusting `SeriesDescription` MPR plane labels) across both cavernous sinuses (lateral wall convexity/dural thickening/enhancement), Meckel's caves, **tentorial free margins, petroclinoid ligaments, anterior clinoid processes** (focal 2–3 mm enhancing dural plaques/pachymeningitis), superior orbital fissures, orbital apices, and cisternal CN III/IV/VI course. Look specifically for **T2-iso/hypointense fibrocollagenous granulomas** or asymmetric dural thickening along the oculomotor triangle (neurosarcoidosis, Tolosa–Hunt syndrome, IgG4-related pachymeningitis, lymphoma, or meningioma). Whenever **ptosis, diplopia, ophthalmoplegia, or cranial nerve palsy** is in `clinical_profile` (or clinical history is blank on Contrast Brain), **forbid** Pass-1 Normal fast-exit and run ungridded Pass-2 native-res ROI crops (`_clean.png` first, `--grid-mm 5` second) across consecutive central skull-base slices.
- **Craniotomy Defect & Post-Op Bed Differentiator**: On any post-operative brain MRI, explicitly distinguish **subgaleal CSF pseudomeningocele** (homogeneous CSF-signal fluid extending through the dural/calvarial defect without cortical sulci/gyri) vs **brain parenchymal herniation** (brain cortex/WM protruding through or into the craniotomy defect). Measure any residual/recurrent extra-axial mass (e.g., meningioma) in 3 axes, and systematically document adjacent **vasogenic edema** (FLAIR/T2), **dural tail**, **falcine/midline bowing or shift (mm)**, **mass effect**, and **ventricular dilatation / ex-vacuo enlargement**.
- **MRA / MRV Pitfalls & Hard Acquired-FOV Gate**:
  - Confirm every suspected stenosis, occlusion, or aneurysm on **source slices** (never MIP alone). **Hard MRA FOV Gate**: inspect `diagnostic_series` before reporting—if only intracranial 3D-TOF COW was acquired, restrict vertebral artery assessment strictly to intracranial **V4** segments and **never** assert cervical vertebral artery (`V1–V3`), CCA, or carotid bulb hypoplasia/normality.
  - **MRV & Anterior 1/3 SSS Check**: Inspect 2D-TOF/CE-MRV **source slices** alongside Sag/Ax T1, FLAIR, and SWI/GRE across the entire **anterior 1/3, middle, and posterior SSS**, transverse/sigmoid sinuses, and deep veins; confirm focal narrowing/attenuation of the **anterior 1/3 SSS** and separate congenital hypoplasia/aplasia vs arachnoid granulation vs true attenuation/thrombosis (never downplay without source-slice verification).
- **Parenchymal Lacunes & Extracranial Compartment Audit**: Verify chronic/acute lacunes directly on axial FLAIR/T2/DWI/T1 slices with exact anatomical localization (**corona radiata / centrum semiovale / basal ganglia** vs **cerebellum / brainstem**—never transpose), and systematically inspect **mastoid air cells**, **paranasal sinuses**, and **nasal septum (DNS)** on every brain MRI.
- **Epilepsy**: Check **medial temporal sclerosis (MTS)** triad (hippocampal atrophy + T2/FLAIR hyperintensity + loss of internal digitations ± temporal horn dilatation) and **focal cortical dysplasia** (cortical thickening, blurred GM–WM junction, transmantle FLAIR sign).
- **MRS**: Tumor pattern = **↑Cho, ↓NAA**, elevated Cho/Cr & Cho/NAA ± lipid/lactate; ischemia/necrosis = **↓all metabolites + lactate doublet (1.3 ppm)**; abscess = amino acids (0.9), acetate (1.9), succinate (2.4).
- **Pituitary**: **Microadenoma (<10 mm)** = delayed/hypoenhancing focus on early dynamic frames; **macroadenoma (≥10 mm)** = suprasellar/chiasmal compression + **Knosp Grade (0–4)** cavernous sinus invasion; check **posterior bright spot** and stalk deviation.
- **Orbits**: Optic neuritis = unilateral/bilateral **T2FS↑ + optic nerve enhancement**; **thyroid eye disease** = tendon-sparing EOM enlargement ("I'M SLOW") vs **idiopathic orbital inflammation** (tendon-involving); check **globe/uveal mass** and **orbital apex/cavernous sinus**.
- **Neck**: Check **fat-plane obliteration/displacement** across pharyngeal mucosal, parapharyngeal, carotid, masticator, prevertebral, and retropharyngeal spaces; flag **nodal short-axis enlargement** (≥10 mm; retropharyngeal >5–8 mm), central necrosis, extranodal spread, salivary calculus/mass, or thyroid lesion.

## 3. Mandatory Standard Exclusions & Formatting Invariants

- **Rule**: Start from the matching template in `<REPORTING_ROOT>\templates\mri\`. Preserve **all** normal compartment statements and pertinent negatives verbatim unless abnormal.
- **Clinical Formatting**: **Bold only positive/abnormal findings** (`**...**`) in Findings and Impression; keep normal descriptions and pertinent negatives non-bold. Never emit DICOM tags, sequence tables, Radiopaedia URLs, or AI notes in the report/DOCX.
- **Complete Per-Template Checklists**: Read the relevant reference before finalizing any report:
  - For all 9 brain protocols (`mri_brain_*.md`): see [brain-exclusions-and-grading.md](./references/brain-exclusions-and-grading.md).
  - For `mri_pituitary.md`, `mri_orbits.md`, and `mri_neck.md`: see [head-neck-orbits-pituitary.md](./references/head-neck-orbits-pituitary.md).

## 4. Confidence-Gated & Mandatory Pass-2 Escalation Rule

- **No fast exit (2026-12 upgrade)**: even an asymptomatic plain brain is read on every slice of every sequence (`coverage_complete: true`), and every normal template line needs a normal-proof ledger entry (`key-slice-triage`). Clear normals simply need no extra Pass-2 crops beyond the region checklist.
- **Mandatory Pass-2 & Symptomatic "Prove-Normal" Escalation**: Always run Pass-2 native-res (`>= 768 px`) ROI crops / pre-vs-post-CE / source-slice checks (on `local-verifier` or `local-primary`) for **Contrast Brain**, **MRA/MRV**, **post-op craniotomy beds**, and any study with focal symptoms (ptosis, diplopia, CN palsy, weakness):
  1. Generate targeted high-resolution zoomed crops and correlate orthogonal planes / complementary sequences (e.g., MRA/MRV source partitions, ADC map vs DWI, pre- vs post-contrast T1 coronal/axial cavernous sinus & orbital apex, FLAIR vs T2).
  2. Verify grading criteria (Fazekas, Koos, Knosp, stroke/herniation, MRS ratios) via `radiology-books` MCP (`search_book_indexes` → `read_book_pages`), `radiopaedia-browser` (local browser search on `radiopaedia.org`), or `search_web` fallback (Moderate/Low Confidence only).
  3. Add `[Console verify]` notes in chat **outside** the report body for any unresolved ambiguity (e.g., subtle dural tail, borderline hippocampal asymmetry, MRV slow flow vs partial thrombus). Symptomatic studies drafted as Normal MUST pause (`PAUSE_FOR_CONFIRMATION`).
