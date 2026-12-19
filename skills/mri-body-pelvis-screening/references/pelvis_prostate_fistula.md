# Pelvis, Prostate & Fistulogram Reference (Pass 2 Escalation)

Load this reference ONLY when Pass 1 reveals an equivocal or abnormal finding in `mri_pelvis_female.md`, `mri_prostate.md`, or `mri_fistulogram.md`. Verify measurements against `PixelSpacing` and place `[Console verify]` notes strictly in chat.

---

## 1. Female Pelvis (`<REPORTING_ROOT>\templates\mri\mri_pelvis_female.md`)

### Sequence & Plane Checklist
- **Sagittal T2W**: Uterine orientation (`anteverted / retroverted`), endometrial stripe thickness, **junctional zone (JZ)** thickness (`normal ≤8 mm`), cervical fibrous stroma, pouch of Douglas, bladder dome/base, vagina.
- **Axial & Oblique Coronal/Axial T2W (orthogonal to uterus/cervix)**: Fibroid mapping, myometrial invasion depth, parametrial fat, ovaries/follicles, fallopian tubes, pelvic/para-aortic lymph nodes.
- **Axial T1W + T1FS**: Mandatory discriminator for T1-bright ovarian lesions (**endometrioma** remains bright on T1FS + shows **T2 shading**; **mature cystic teratoma/dermoid** drops completely on T1FS!).
- **STIR / T2FS + DWI/ADC (+ DCE if contrast)**: Pelvic free fluid, DIE nodules/tethering, O-RADS solid tissue TIC, SI joints & pelvic bones.

### Grading & Positive-Finding Criteria
- **Uterus & Cervix**:
  - **Adenomyosis**: Focal/diffuse JZ thickening `≥12 mm` (`8–12 mm` indeterminate) + punctate T2-bright (and occasional T1-bright) myometrial cysts.
  - **Leiomyomas (FIGO 0–8)**: Submucous (**0** intracavitary pedunculated, **1** `<50%` intramural, **2** `≥50%` intramural); Other (**3** contacts endometrium 100% intramural, **4** intramural, **5** subserosal `≥50%` intramural, **6** subserosal `<50%` intramural, **7** subserosal pedunculated, **8** cervical/parasitic).
  - **Endometrial Carcinoma**: Evaluate `<50%` vs `≥50%` myometrial invasion, cervical stromal invasion, adnexal/nodal spread (note DWI + DCE best for invasion depth).
  - **Cervical Carcinoma**: Intact T2-dark cervical stromal ring excludes parametrial invasion (high NPV); disrupted ring + irregular soft-tissue extension into parametrium/vagina/bladder/rectum -> stage & measure max tumor size.
- **Adnexa (O-RADS MRI Score 1–5)**:
  - **1**: Normal ovaries (follicles/corpus luteum `≤3 cm` premenopausal).
  - **2**: Almost certainly benign (`PPV <0.5%`): unilocular smooth cyst, classic fat-containing lesion (dermoid) without enhancing solid tissue, classic endometrioma without enhancing solid tissue, homogeneously **T2-dark AND DWI-dark** solid lesion (fibroma/thecoma), non-enhancing dilated tube.
  - **3**: Low risk (`~5%`): multilocular cyst without enhancing solid tissue, proteinaceous/hemorrhagic cyst with smooth walls/septa, OR solid tissue with **low-risk TIC** (gradual slow rise slower than myometrium, no shoulder/plateau).
  - **4**: Intermediate risk (`~50%`): solid tissue with **intermediate-risk TIC** (moderate rise ≤ myometrium reaching plateau), OR large lipid-rich mass with solid tissue; (without DCE: solid tissue enhancement ≤ myometrium at 30–40 s).
  - **5**: High risk (`~90%`): solid tissue with **high-risk TIC** (steep early wash-in faster/earlier than myometrium), OR peritoneal/omental implants; (without DCE: enhancement > myometrium at 30–40 s).
- **Deep Infiltrating Endometriosis (DIE)**: T2-dark fibrotic plaques/nodules (± T1FS-bright microfoci) tethering torus uterinus, uterosacral ligaments, rectovaginal septum, rectosigmoid wall, or bladder dome.

### Mandatory Template Exclusions (`mri_pelvis_female.md`)
- **Uterus**: normal size, position `[anteverted / retroverted]`, and signal intensity; **endometrial thickness** within normal limits; **junctional zone** normal thickness and well maintained; **no focal myometrial mass lesion or adenomyosis**.
- **Cervix**: normal morphology with **preserved T2-hypointense fibrous stroma**.
- **Both ovaries**: normal size, shape, position, and signal intensity, **without any focal mass or complex cystic lesion**; **no evidence of hydrosalpinx**.
- **No free fluid** in the **pouch of Douglas or pelvic cavity**.
- **Urinary bladder**: well distended, normal wall thickness, **no focal mass lesion or diverticula**.
- **Major pelvic blood vessels** normal caliber; **no pelvic lymphadenopathy**.
- Visualized **bowel loops, hip joints, sacroiliac joints, and pelvic bones** normal.

---

## 2. Prostate mpMRI (`<REPORTING_ROOT>\templates\mri\mri_prostate.md`)

### Sequence & Plane Checklist
- **High-Res Axial, Coronal & Sagittal T2W**: Measure `AP × TR × CC × 0.52 = Volume (cc)` (compute PSA density if PSA given). Inspect PZ (T2-bright crescent), TZ ("organized chaos" encapsulated BPH nodules), CZ (symmetric T2-dark mustache at base), capsule, neurovascular bundles (NVB), seminal vesicles.
- **Axial High-b DWI (b ≥1400 s/mm²) + ADC Map**: Dominant PZ sequence. Correlate EVERY bright DWI / dark ADC focus directly with T2W anatomy to rule out rectal-gas susceptibility distortion or benign extruded BPH nodule.
- **Axial DCE T1FS**: Used ONLY to decide if a **PZ PI-RADS 3** lesion upgrades to **PI-RADS 4** (focal, earlier/contemporaneous enhancement matching the DWI/T2 abnormality).
- **Large-FOV Axial T1W / STIR**: Check **post-biopsy hemorrhage** (T1-bright -> causes false-positive T2 dark/DWI), obturator/iliac/presacral lymph nodes, and pelvic bones.

### PI-RADS v2.1 Scoring & Staging Criteria
- **Peripheral Zone (PZ — DWI Dominant)**:
  - **1**: Normal DWI/ADC.
  - **2**: Linear/wedge-shaped or diffuse mild ADC hypointensity / high-b DWI hyperintensity (no focal rounded mass).
  - **3**: Focal mild/moderate ADC hypointensity AND/OR focal mild/moderate high-b DWI hyperintensity (may be markedly abnormal on one, NOT both). **Check DCE**: `DCE(-)` = **PI-RADS 3**; `DCE(+ focal early)` = **upgrade to PI-RADS 4**.
  - **4**: Focal **markedly hypointense ADC AND markedly hyperintense high-b DWI**, `<15 mm` in greatest dimension, confined to prostate.
  - **5**: Same as 4, **`≥15 mm`** in greatest dimension **OR** definite **extraprostatic extension (EPE) / invasive behavior**.
- **Transition Zone (TZ — T2W Dominant)**:
  - **1**: Normal TZ OR typical completely encapsulated round BPH nodule.
  - **2**: Mostly encapsulated nodule, OR homogeneous circumscribed nodule without encapsulation ("atypical nodule"), OR homogeneous mildly hypointense area between nodules.
  - **3**: Heterogeneous signal intensity with obscured margins (non-circumscribed) that does not qualify as 4 or 5.
  - **4**: Lenticular or non-circumscribed, homogeneous, moderately hypointense ("erased charcoal"), **`<15 mm`** in greatest dimension.
  - **5**: Same as 4, **`≥15 mm`** **OR** definite EPE / invasive behavior.
  - **TZ DWI Upgrade Rules**:
    - **"2 + 1" Rule**: T2W score **2** + DWI score **≥4 (4 or 5)** -> **Final PI-RADS 3**.
    - **"3 + 1" Rule**: T2W score **3** + DWI score **5** -> **Final PI-RADS 4** *(if DWI ≤4, remains PI-RADS 3)*.
- **Staging Check**: **EPE** (curvilinear capsular contact `≥10 mm`, capsular bulge/irregularity, obliteration of rectoprostatic angle, direct periprostatic fat/NVB invasion); **SVI** (contiguous low T2 / restricted diffusion tracking into seminal vesicles); bladder neck/rectal wall invasion; pelvic nodes (`>8 mm` short axis round); osseous metastases.

### Mandatory Template Exclusions (`mri_prostate.md`)
- **Prostate gland**: normal size and volume (`[__] x [__] x [__] mm; volume ~[__] cc`).
- **Peripheral zone, transition zone, and central zone**: preserved zonal anatomy and normal signal intensity; **no focal T2-hypointense, diffusion-restricting, or early-enhancing lesion (no PI-RADS ≥3 lesion)**.
- **Prostatic capsule** intact and well defined; **neurovascular bundles and periprostatic fat planes** well preserved; **periprostatic venous plexus** normal bilaterally.
- **Both seminal vesicles**: normal size, symmetry, and preserved T2 hyperintensity.
- **Urinary bladder**: well distended, normal wall thickness, **no intraluminal mass lesion**.
- **Major pelvic blood vessels** normal caliber; **no abnormally enlarged pelvic lymph nodes**.
- **No suspicious osseous lesion** in visualized pelvic bones; **no free fluid** within pelvis.

---

## 3. Perianal Fistulogram (`<REPORTING_ROOT>\templates\mri\mri_fistulogram.md`)

### Sequence & Plane Checklist
- **Oblique Axial T2W + T2FS/STIR** (angled perpendicular to anal canal): Identify mucosal/submucosal layer, internal anal sphincter (IAS), intersphincteric fat plane, external anal sphincter (EAS), puborectalis, and ischiorectal/ischioanal fossae.
- **Oblique Coronal T2W + T2FS/STIR** (angled parallel to anal canal): Map craniocaudal extent, relation to **levator ani / puborectalis** (**infralevator vs supralevator**), and trans-levator extension.
- **Sagittal T2W + Axial T1W (± Post-Contrast T1FS)**: Anterior/posterior tracts (rectovaginal septum, presacral space); active granulation/pus (**T2/STIR-bright + peripheral rim enhancement**) vs healed fibrotic scar (**T1-dark & T2-dark, non-enhancing**).

### Classification & Reporting Checklist
- **Clockface Convention (Anal Canal, Patient Supine)**: **12 o'clock** = anterior (perineal body/vagina/scrotum), **6 o'clock** = posterior (natal cleft/coccyx), **3 o'clock** = left, **9 o'clock** = right. Always report **clockface position** + **distance from anal verge (cm)** of internal opening.
- **Parks Classification** (relation of primary tract to EAS):
  - **Intersphincteric**: Between IAS and EAS (never crosses EAS).
  - **Transsphincteric**: Traverses EAS into ischiorectal/ischioanal fossa.
  - **Suprasphincteric**: Ascends in intersphincteric space over puborectalis, then descends through levator ani into ischiorectal fossa.
  - **Extrasphincteric**: Tracks from rectum directly through levator ani into ischiorectal fossa, bypassing sphincter complex entirely.
- **St. James's University Hospital MRI Classification**:
  - **Grade 1**: Simple linear intersphincteric fistula (no secondary tract/abscess).
  - **Grade 2**: Intersphincteric fistula **with abscess or secondary tract** (e.g., horseshoe).
  - **Grade 3**: Simple **transsphincteric** fistula (no abscess/secondary tract).
  - **Grade 4**: Transsphincteric fistula **with abscess or secondary tract** in ischiorectal/ischioanal fossa.
  - **Grade 5**: **Supralevator and translevator** disease (breaches/traverses levator plate).
- **Mandatory Positive Details**: Primary tract activity (active vs fibrotic), internal & external opening sites, secondary branches/horseshoe extensions, abscess dimensions & compartment, levator/sphincter integrity, rectovaginal involvement, and rectal inflammation (Crohn's).

### Mandatory Template Exclusions (`mri_fistulogram.md`)
- **Anal canal, internal anal sphincter, external anal sphincter, and intersphincteric plane**: normal morphology and signal intensity.
- **No abnormal T2/STIR-hyperintense perianal sinus tract, fistulous communication, internal mucosal opening, or external cutaneous opening**.
- Both **ischiorectal and ischioanal fossae** symmetric and normal with preserved fat planes; **no perianal, intersphincteric, or supralevator abscess collection**.
- **Levator ani muscles and pelvic floor** intact.
- **Urinary bladder** well distended, normal wall thickness; pelvic viscera normal.
- **No abnormally enlarged pelvic or inguinal lymph nodes**; **no free fluid** within lower pelvis.
- Visualized **hip joints and sacroiliac joints** bilaterally normal.
