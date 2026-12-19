# MSK Pelvis & Lower Extremity Reference (Pass 2 Escalation)

Load this reference ONLY when Pass 1 reveals an equivocal or abnormal finding in `mri_pelvis_both_hips.md`, `mri_both_hips_screening.md`, `mri_knee.md`, `mri_ankle_leg.md`, or `mri_thigh.md`. Verify measurements against `PixelSpacing` and place console flags strictly in chat (`[Console verify]`).

---

## 1. Pelvis & Both Hips (`mri_pelvis_both_hips.md` & `mri_both_hips_screening.md`)

### Sequence & Plane Checklist
- **Coronal T1W + STIR** (`both_hips_screening` core): Bilateral femoral heads/necks, acetabular roofs, iliac wings, pubic rami, sacrum, sacroiliac joints, hip abductors.
- **Axial T2W/PDFS + Sagittal PDFS** (full `pelvis_both_hips`): Anterior/anterosuperior acetabular labrum, cam bump (alpha angle), gluteus medius/minimus footprint, iliopsoas, proximal hamstrings, quadratus femoris space, pelvic viscera/nodes.

### Grading & Positive-Finding Criteria
- **Femoral Head AVN (Ficat & Arlet / ARCO)**:
  - Band-like **T1-hypointense** geographic subchondral margin; **double-line sign** on T2 (outer low-signal sclerotic rim + inner bright granulation rim).
  - **Stage I–II / ARCO 1–2**: Marrow signal change without articular collapse; note % weight-bearing dome involvement (`<15%`, `15–30%`, `>30%`) and presence of **bone marrow edema** (predicts progression/pain).
  - **Stage III / ARCO 3**: Subchondral fracture/crescent or femoral head flattening/step-off.
  - **Stage IV / ARCO 4**: Secondary joint space narrowing and acetabular OA.
- **Subchondral Insufficiency Fracture (SIF) vs Transient Bone Marrow Edema (BMES)**:
  - **SIF**: Diffuse head/neck edema with a **thin, irregular, convex-to-cortex T1/T2-dark subchondral line** (no closed geographic necrotic zone).
  - **BMES**: Diffuse head/neck edema sparing subchondral plate, no focal necrotic band or fracture line.
- **FAI & Labrum**: Cam (`alpha angle >55–60°` on oblique axial/radial), Pincer (acetabular retroversion / protrusio / coxa profunda), labral tear ± **paralabral cyst**.
- **Extra-articular & Pelvic**: Occult sacral ala ("Honda" sign) / pubic ramus / femoral neck stress fracture (compression medial vs tension superolateral); **sacroiliitis** (ASAS STIR subchondral BME on ≥2 slices or ≥2 lesions); **GTPS** (gluteus medius/minimus tendinosis/tear + trochanteric bursitis); **ischiofemoral impingement** (narrowed IFS `<15 mm` / QFS `<10 mm` + quadratus femoris edema).

### Mandatory Template Exclusions
- **`mri_pelvis_both_hips.md`**:
  - Both hip joints normal; femoral heads normal spherical contour & marrow signal, **no AVN or subchondral collapse**.
  - **Acetabulum and acetabular labrum** normal bilaterally; joint spaces & articular cartilage preserved, **no hip joint effusion**.
  - Visualized **pelvic bones (iliac bones, pubic rami, ischial tuberosities) and proximal femora** normal marrow signal & intact cortex.
  - **Sacroiliac joints** preserved bilaterally with smooth articular margins and **no sacroiliitis**.
  - Surrounding **hip musculature (glutei, iliopsoas, obturators, pectineus, adductors) and major ligaments** normal.
  - **Pelvic viscera and neurovascular structures** unremarkable.
  - Impression explicitly notes: **no evidence of AVN, bone marrow edema, or joint effusion**.
- **`mri_both_hips_screening.md`**:
  - Hip joint spaces normal; both femoral heads & acetabula normal contour & marrow signal, **no evidence of AVN**.
  - Articular margins & cartilage intact **without erosion or significant joint effusion** on either side.
  - Both **sacroiliac joints** normal with **no marrow edema**.
  - Visualized pelvic bones, surrounding hip musculature, and pelvic soft tissue structures reveal no obvious abnormality.

---

## 2. Knee (`<REPORTING_ROOT>\templates\mri\mri_knee.md`)

### Sequence & Plane Checklist
- **Sagittal PDFS/T2W + T1W**: Medial/lateral meniscal horns (normal 2 consecutive peripheral "bow-tie" slices), ACL (parallel to Blumensaat line), PCL, quadriceps/patellar tendons, Hoffa fat pad, tibial/femoral cartilage & contusions.
- **Coronal PDFS/T2FS + T1W**: MCL (superficial/deep), LCL/PLC (biceps femoris, popliteus, arcuate), meniscal body extrusion (`>3 mm`), root attachments, intercondylar notch, weight-bearing condyles.
- **Axial PDFS/T2FS**: Patellar & trochlear cartilage, MPFL & medial/lateral retinacula, Baker's cyst (neck between medial head of gastrocnemius & semimembranosus), ITB, proximal tibiofibular joint.

### Grading & Positive-Finding Criteria
- **Meniscal Tears**: Linear intrameniscal signal unequivocally contacting superior or inferior articular surface on **≥2 consecutive slices** (or single slice with morphologic distortion/displaced fragment).
  - **Bucket-handle**: Absent bow-tie sign, **double PCL sign**, flipped anterior/notch fragment.
  - **Posterior root tear**: "Ghost meniscus" on sagittal + vertical radial defect on coronal/axial + **meniscal extrusion >3 mm**.
  - **Ramp lesion**: Vertical meniscocapsular separation at posterior horn of medial meniscus (PHMM).
  - Always check for **parameniscal cyst** (confirms tear).
- **Ligaments**:
  - **ACL**: Fiber discontinuity, horizontal/abnormal orientation, focal/diffuse T2 hyperintensity; secondary signs: **pivot-shift bone contusions** (mid-LFC + posterolateral tibial plateau), Segond fracture, anterior tibial translation `>7 mm`, buckled PCL.
  - **PCL**: AP thickness `>6–7 mm` or fiber disruption.
  - **MCL / LCL**: Grade **1** periligamentous edema, **2** partial tear, **3** complete disruption; if LCL torn, inspect entire **PLC** (popliteus, biceps femoris, PFL).
- **Cartilage (Modified Outerbridge)**: **I** focal signal/softening; **II** superficial fissuring/defect `<50%` depth; **III** deep defect `>50%` not exposing bone; **IV** full-thickness defect exposing subchondral bone (± marrow edema/cysts).
- **Patellar Instability**: **MPFL** tear/avulsion + kissing contusions of **medial patellar facet** and **lateral femoral condyle**.
- **Subchondral / Synovial**: **SIFK / SONK** (weight-bearing medial femoral condyle subchondral T1/T2 dark line + disproportionate marrow edema) vs **OCD** (lateral aspect of medial femoral condyle); **Baker's cyst** (note intact vs ruptured with calf fluid tracking).

### Mandatory Template Exclusions (`mri_knee.md`)
- Both **medial and lateral menisci** normal morphology & signal intensity, **no tear**.
- **ACL and PCL** intact and normal course/signal.
- **MCL and LCL complex** normal.
- **Iliotibial band, biceps femoris tendon, popliteus tendon, quadriceps tendon, patellar tendon, and patellar retinacula** intact and normal.
- **Patella** normal position; **patellofemoral and tibiofemoral articular cartilage** normal thickness and signal.
- **No joint effusion** and **no Baker's cyst**.
- **Distal femur, proximal tibia, proximal fibula, and patella** normal marrow signal, intact cortex, **no fracture or focal lesion**.
- Surrounding muscles, intermuscular fat planes, and neurovascular structures unremarkable.

---

## 3. Ankle & Distal Leg (`<REPORTING_ROOT>\templates\mri\mri_ankle_leg.md`)

### Sequence & Plane Checklist
- **Axial PDFS/T2FS + T1W**: **ATFL** (fibular tip to talar neck), **PTFL**, **AITFL/PITFL** (syndesmosis), **deltoid** superficial/deep, **Achilles**, medial flexors (`TP, FDL, FHL`), lateral peroneals (`PB, PL`), anterior extensors (`TA, EHL, EDL`), tarsal tunnel.
- **Coronal PDFS/T2FS + T1W**: **CFL** (deep to peroneals), **tibiotalar & subtalar** cartilage/talar dome OCD, **spring ligament**, **sinus tarsi**, plantar fascia origin.
- **Sagittal T1W + PDFS/T2FS**: **Achilles** tendon & retrocalcaneal bursa, **plantar fascia** (normal `≤4 mm`), **os trigonum / Stieda process** (posterior impingement), stress fractures (calcaneus, navicular, tibia, metatarsal bases).

### Grading & Positive-Finding Criteria
- **Ligaments**: Lateral sprain cascade (**ATFL -> CFL -> PTFL**); high ankle sprain (**AITFL/PITFL** + interosseous membrane); **deltoid** tear; Grade 1 (edema), 2 (partial), 3 (complete).
- **Tendons**:
  - **Achilles**: Midsubstance tendinosis (`>6 mm` fusiform thickening) vs partial/full tear (report **retraction gap** and **distance above calcaneal insertion**); Haglund triad (retrocalcaneal bursitis + insertional tendinopathy + calcaneal marrow edema).
  - **Peroneus brevis** longitudinal split tear ("C/chevron" wrapping around peroneus longus); **tibialis posterior** tenosynovitis/split/rupture.
- **Talar Dome OCD (Hepple / Anderson)**: Medial (deeper, posteromedial, atraumatic/chronic) vs lateral (shallow, anterolateral, traumatic). **Unstable** if T2-bright fluid rim encircles fragment, subchondral cysts `>5 mm`, or displaced osteochondral body.
- **Stress Fracture / Plantar Fasciitis**: T1-low linear fracture line + surrounding STIR edema; **plantar fasciitis** = proximal calcaneal insertion thickening `>4 mm` + perifascial/calcaneal edema.

### Mandatory Template Exclusions (`mri_ankle_leg.md`)
- **Lateral ligament complex (ATFL, CFL, and PTFL)**, **medial (deltoid) ligament complex (superficial and deep components)**, and **syndesmotic ligaments** intact and normal signal.
- **Achilles tendon, plantar fascia, flexor, extensor, and peroneal tendons** intact, **no tenosynovitis or tear**.
- **Ankle (tibiotalar) and subtalar joint spaces and articular cartilage** preserved, **no osteochondral injury or significant joint effusion**.
- **Distal tibia, distal fibula, talus, calcaneum, tarsal bones, and metatarsal bases** normal alignment, cortical outline, marrow signal, **without fracture, bone erosion, or marrow edema**.
- **Sinus tarsi**, surrounding muscles, subcutaneous soft tissues, and neurovascular bundles normal.

---

## 4. Thigh (`<REPORTING_ROOT>\templates\mri\mri_thigh.md`)

### Sequence & Plane Checklist
- **Axial STIR/T2FS + T1W**: Full cross-sectional screen of **anterior** (quadriceps, sartorius), **medial** (adductors, gracilis), and **posterior** (biceps femoris, semitendinosus, semimembranosus) compartments, deep fascia, femoral cortex/marrow, sciatic & femoral NV bundles.
- **Coronal STIR/T1W & Sagittal T2FS (+ CE T1FS if given)**: Craniocaudal lesion/tear extent, proximal hamstring/rectus femoris retraction gap, rim-enhancing abscess vs solid mass enhancement.

### Grading & Positive-Finding Criteria
- **Muscle Injury (BAMIC / Munich)**:
  - **Grade 1 / Structural minor**: Focal feathery interstitial/myofascial edema without fiber disruption.
  - **Grade 2 / Moderate partial**: Fiber discontinuity (`<50%` cross-sectional or focal myotendinous tear) + perifascial fluid/hematoma.
  - **Grade 3 / Complete**: Complete myotendinous/tendon avulsion + **retraction gap** (e.g., proximal hamstring or rectus femoris).
  - **Morel-Lavallée lesion**: Subcutaneous-fascial degloving fluid/blood collection over lateral/trochanteric thigh.
- **Infection vs Myositis**: **Pyomyositis/abscess** (focal fluid collection with restricted DWI / rim enhancement); **necrotizing fasciitis** (thickened `>3 mm` hyperintense deep fascia across multiple compartments ± soft-tissue gas blooms); **inflammatory myositis** (bilateral symmetric proximal edema ± T1 fatty atrophy).
- **Mass & Bone**:
  - **Lipoma** (uniform fat signal suppressing cleanly on FS, thin `≤2 mm` septa) vs **ALT/liposarcoma** (thick `>2 mm` septa, nodular non-fatty foci, deep location).
  - Any deep mass `>5 cm` with non-fatty enhancement warrants sarcoma staging (check NV encasement & bone invasion).
  - Femoral cortex/marrow: **stress fracture** (posteromedial cortex + endosteal/periosteal edema) vs marrow infiltration / osteomyelitis.

### Mandatory Template Exclusions (`mri_thigh.md`)
- **Anterior, medial, and posterior compartment muscles** of the [right / left] thigh: normal bulk, contour, and signal intensity, **no muscle tear, myositis, atrophy, or intramuscular collection**.
- **Intermuscular and subcutaneous fat planes** well preserved, **no soft-tissue edema, sinus tract, or focal mass lesion**.
- Visualized **femur** normal cortical outline and marrow signal intensity, **no evidence of marrow edema, fracture, or periosteal reaction**.
- Major **neurovascular bundles (femoral and sciatic nerves and femoral vessels)** normal.
