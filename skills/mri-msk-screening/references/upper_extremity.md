# MSK Upper Extremity Reference (Pass 2 Escalation)

Load this reference ONLY when Pass 1 reveals an equivocal or abnormal finding in `mri_shoulder.md`, `mri_elbow.md`, or `mri_wrist.md`. Verify measurements against `PixelSpacing` and place any console checks in chat only (`[Console verify]`).

---

## 1. Shoulder (`<REPORTING_ROOT>\templates\mri\mri_shoulder.md`)

### Sequence & Plane Checklist
- **Oblique Coronal PDFS + T2FS**: Supraspinatus/infraspinatus footprint & musculotendinous junction, acromiohumeral interval (AHI normal `7–14 mm`; `<7 mm` suggests superior migration), SASD bursa, AC joint, superior labrum/biceps anchor, suprascapular/spinoglenoid notch.
- **Oblique Sagittal T1W + PDFS + T2W**: Cuff muscle bulk & fatty infiltration (Y-view medial scapular slices on T1), Bigliani acromion shape (lateral slices), AP tear width, rotator interval (CHL/SGHL), LHBT pulley.
- **Axial PDFS + T2* GRE (MERGE)**: Anterior/posterior/inferior glenoid labrum, subscapularis tendon & lesser tuberosity, LHBT within bicipital groove, posterolateral humeral head (Hill-Sachs on superior-most 2–3 slices above coracoid), quadrilateral space.

### Mandatory Shoulder Tear Extent, Retraction & Instability Audit (Always Execute)
- **Full-Thickness vs. Partial Cuff Tear Measurement**: Always overlay `--grid-mm 5` on Oblique Coronal + Oblique Sagittal PDFS/T2FS to measure **AP × mediolateral tear size (mm)**. Confirm whether fluid traverses the **entire articular-to-bursal tendon thickness** with **medial tendon retraction** (**Patte Stage 1–3**) and grade **supraspinatus/infraspinatus fatty atrophy (Goutallier 0–4)** on **Oblique Sagittal T1** (Y-view). Never label a retracted full-thickness gap as a "low-grade partial tear".
- **Anterior Instability Triad Check**: Never leave *"glenoid labrum unremarkable"* by template default. Systematically inspect:
  1. **Posterosuperior/posterolateral humeral head** (superior-most 2–3 axial slices above the coracoid) for **Hill-Sachs** impaction flattening, cortical step-off, or marrow edema.
  2. **Anteroinferior labroligamentous complex** (3–6 o'clock on Axial PDFS/MERGE & Coronal PDFS) for **Bankart / bony Bankart / ALPSA / Perthes** detachment and anteroinferior glenoid rim blunting/edema.

### Grading & Positive-Finding Criteria
- **Magic-Angle Artifact vs Tendinosis**: Increased signal at ~55° to B0 (distal supraspinatus critical zone) on short-TE PD that **normalizes/fades on long-TE T2FS** = magic angle; true tendinosis shows tendon thickening/intermediate signal persisting on T2.
- **Partial-Thickness Cuff Tear (Ellman)**: Fluid-bright signal on T2FS reaching one surface:
  - Location: **A** articular, **B** bursal, **C** intratendinous.
  - Depth: **Grade 1** (`<3 mm` or `<25%`), **Grade 2** (`3–6 mm` or `25–50%`), **Grade 3** (`>6 mm` or `>50%`).
- **Full-Thickness Cuff Tear (DeOrio & Cofield / Patte)**: Fluid-bright defect traversing articular-to-bursal surface on ≥1 slice:
  - Size: **Small** (`<1 cm`), **Medium** (`1–3 cm`), **Large** (`3–5 cm`), **Massive** (`>5 cm` or ≥2 tendons).
  - Retraction (**Patte**): Stage **1** (proximal stump near footprint), **2** (humeral head level), **3** (glenoid level).
- **Muscle Fatty Infiltration (Goutallier on Sag T1)**: **0** none, **1** few fatty streaks, **2** muscle > fat, **3** muscle = fat, **4** fat > muscle.
- **Acromion (Bigliani on Sag T1/T2)**: Type **I** flat, **II** smoothly curved, **III** anterior hook, **IV** convex.
- **Adhesive Capsulitis**: CHL thickening (`>4 mm`), axillary pouch/IGHL thickening + edema (`>4 mm`), obliteration of subcoracoid fat triangle.
- **Instability & Labrum**: Distinguish sublabral foramen/recess (smooth, <2 mm, superior/anterosuperior, curves medially) from **SLAP** (irregular, laterally curved, >3 mm, extends posterior to biceps anchor) and **Bankart / ALPSA / Perthes / HAGL**. Check posterior bare-area pseudocysts vs true infraspinatus footprint cysts.

### Mandatory Template Exclusions (`mri_shoulder.md`)
- Rotator cuff tendons (`supraspinatus, infraspinatus, subscapularis, and teres minor`) intact, normal contour & signal intensity, **no tear or tendinosis**; muscle bellies **normal bulk with no fatty atrophy**.
- Intra-articular and extra-articular **long head of the biceps tendon** intact, normally positioned within bicipital groove, **without tenosynovitis**.
- Morphology of **acromion and acromioclavicular joint** normal, **no significant subacromial impingement**.
- **Glenoid labrum and biceps-labral anchor** normal configuration, **no tear or paralabral cyst**.
- **Glenohumeral joint space and articular cartilage** maintained; humeral head and glenoid in normal apposition; **no glenohumeral joint effusion, subacromial-subdeltoid bursitis, or subcoracoid bursitis**.
- **Humeral head, glenoid, and visualized scapula** normal marrow signal intensity and intact cortex.
- Surrounding **muscles and neurovascular bundles** unremarkable.

---

## 2. Elbow (`<REPORTING_ROOT>\templates\mri\mri_elbow.md`)

### Sequence & Plane Checklist
- **Coronal PDFS/STIR + T1W**: Anterior bundle of UCL (sublime tubercle to medial epicondyle), RCL & LUCL (lateral epicondyle to radial neck/supinator crest), common flexor/extensor origins, trochlea/capitellum cartilage.
- **Axial PDFS/T2FS + T1W**: Cubital tunnel & ulnar nerve, distal biceps tendon radial tuberosity insertion & bicipitoradial bursa, annular ligament, PIN/radial nerve, anterior/posterior joint recesses.
- **Sagittal T1W + PDFS**: Triceps tendon & olecranon bursa, brachialis insertion on coronoid, anterior capitellum OCD, anterior/posterior fat pad elevation.

### Grading & Positive-Finding Criteria
- **Epicondylitis (Lateral/Medial)**: ECRB (common extensor) or pronator teres/FCR (common flexor) tendinosis -> partial tear -> full-thickness tear; **always check LUCL** in severe lateral epicondylitis.
- **Collateral Ligaments**: **UCL** partial undersurface tear ("T-sign" fluid tracking along sublime tubercle) vs full tear; **LUCL** tear in posterolateral rotatory instability (PLRI).
- **Distal Biceps**: Tendinosis/bicipitoradial bursitis vs partial tear vs complete rupture (measure retraction distance; intact lacertus fibrosus limits proximal migration).
- **Capitellar OCD**: Unstable criteria = T2-bright fluid rim undermining fragment, subchondral cysts, or articular cartilage breach / loose body.
- **Cubital Tunnel**: Ulnar nerve enlargement/T2 hyperintensity, fascicular loss, anterior subluxation over medial epicondyle, or mass/anconeus epitrochlearis.

### Mandatory Template Exclusions (`mri_elbow.md`)
- **Distal humerus (trochlea and capitellum), proximal radius (head and neck), and proximal ulna (olecranon and coronoid process)**: normal alignment, cortical outline, marrow signal intensity, **without fracture, contusion, or focal lesion**.
- **Elbow and proximal radioulnar joint spaces and articular cartilage** normal; **no joint effusion**.
- **Medial (ulnar) and lateral (radial) collateral ligament complexes** intact and normal signal intensity.
- **Common flexor and common extensor tendon origins** normal, **no tendinosis or tear**.
- **Distal biceps brachii tendon, brachialis insertion, and triceps tendon** intact and unremarkable.
- Visualized muscles, intermuscular fat planes, subcutaneous soft tissues, and **neurovascular bundles (including the cubital tunnel/ulnar nerve)** normal.

---

## 3. Wrist (`<REPORTING_ROOT>\templates\mri\mri_wrist.md`)

### Sequence & Plane Checklist
- **Coronal PDFS/T2FS + T1W**: TFCC (central disc, foveal/styloid attachments), scapholunate (SLL) & lunotriquetral (LTL) ligaments (dorsal/membranous/volar), carpal marrow (scaphoid, lunate), ulnar variance, DRUJ.
- **Axial PDFS/T2FS + T1W**: Carpal tunnel (median nerve flattening/edema, hook of hamate, flexor tendons), Guyon's canal (ulnar nerve/artery), extensor compartments 1–6 (1st APL/EPB; 6th ECU in ulnar groove), ganglion cysts.
- **Sagittal T1W + PDFS**: Scapholunate angle (normal `30–60°`), radiolunate angle (normal `-15° to +15°`), scaphoid flexion/humpback, extensor/flexor rupture gaps.

### Grading & Positive-Finding Criteria
- **TFCC Tears (Palmer Classification)**:
  - **Class 1 (Traumatic)**: **1A** central avascular disc perforation; **1B** ulnar avulsion (fovea/styloid ± ulnar styloid fracture -> DRUJ instability); **1C** distal ulnolunate/ulnotriquetral avulsion; **1D** radial sigmoid-notch avulsion.
  - **Class 2 (Degenerative / Ulnocarpal Impaction)**: **2A** TFCC wear/thinning; **2B** + lunate/ulnar chondromalacia; **2C** + TFCC central perforation; **2D** + LTL tear; **2E** + ulnocarpal & DRUJ OA.
- **Carpal Instability & AVN**:
  - **SLL tear** -> **DISI** (dorsal lunate tilt, SL angle `>60°`, widened SL gap `>3 mm`). **LTL tear** -> **VISI** (volar lunate tilt, SL angle `<30°`).
  - **Scaphoid fracture / AVN**: T1-low fracture line; proximal pole AVN = diffuse T1 hypointensity + T2 hypointensity (sclerosis/necrosis).
  - **Kienböck disease**: Lunate T1 hypointensity + variable T2 edema -> collapse (**Lichtman** MRI staging).
- **Tendons & Tunnels**: **De Quervain** (1st compartment sheath fluid/thickening), **ECU tenosynovitis/subluxation**, **carpal tunnel syndrome** (median nerve CSA `>10–15 mm²`, palmar bowing of flexor retinaculum, T2 hyperintensity).

### Mandatory Template Exclusions (`mri_wrist.md`)
- **Distal radius, distal ulna, carpal bones, and visualized metacarpal bases**: normal alignment and marrow signal intensity; **no fracture, avascular necrosis, bone erosion, or destruction**.
- **Radiocarpal, distal radioulnar, intercarpal, and carpometacarpal joints** unremarkable, **no joint effusion or ganglionic cyst**.
- **Triangular fibrocartilage complex (TFCC)** and **scapholunate/lunotriquetral interosseous ligaments** intact.
- **Flexor and extensor tendons and tendon sheaths** normal contour/signal, **no tenosynovitis**.
- **Carpal tunnel and Guyon's canal (median and ulnar nerves)** unremarkable.
- Surrounding muscles, subcutaneous soft tissues, and neurovascular bundles normal.
