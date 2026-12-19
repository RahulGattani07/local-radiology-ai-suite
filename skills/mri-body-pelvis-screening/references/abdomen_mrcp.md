# Abdomen & MRCP Reference (Pass 2 Escalation)

Load this reference ONLY when Pass 1 reveals an equivocal or abnormal finding in `mri_abdomen.md` or `mri_mrcp.md`. Always verify lesion sizes using `PixelSpacing` and place `[Console verify]` notes strictly in chat.

---

## 1. MRI Abdomen (`<REPORTING_ROOT>\templates\mri\mri_abdomen.md`)

### Sequence & Plane Checklist
- **Axial DWI (low + high b-value, e.g., b=800) + ADC**: Fastest lesion detector across liver, pancreas, kidneys, adrenals, peritoneum, and nodes.
- **Axial T2W + T2FS + Coronal T2W (HASTE)**: Distinguishes simple fluid/cysts/hemangiomas (markedly T2-bright) from solid cellular lesions (mild-moderate T2); assesses biliary/pancreatic ducts, hydronephrosis, and free fluid.
- **Axial T1W Dual-Echo (In-phase / Opposed-phase) + T1FS**:
  - **Hepatic steatosis**: Diffuse or focal signal drop on opposed-phase.
  - **Adrenal adenoma**: Quantitative/visual signal drop on opposed-phase (`SII >16.5%` = lipid-rich adenoma).
  - **Normal pancreas**: Intrinsically hyperintense on unenhanced **T1FS**; focal T1FS hypointensity flags pancreatitis or adenocarcinoma.
  - **T1-bright lesions**: Hemorrhage, proteinaceous/mucinous cyst, melanin, fat (verify suppression on T1FS).
- **Dynamic Post-Contrast T1FS (if CEMRI)**: Late arterial (APHE), portal venous (60–70 s), delayed (3–5 min) for washout/capsule/centripetal fill-in.

### Grading & Positive-Finding Criteria
- **LI-RADS v2018 (applicable ONLY in cirrhosis, chronic HBV, or prior/current HCC)**:
  - **Major Features**: Non-rim arterial phase hyperenhancement (**APHE**), **size** (`<10 mm`, `10–19 mm`, `≥20 mm`), non-peripheral **washout**, **enhancing capsule**, **threshold growth** (`≥50%` in `≤6 mo`).
  - **Categories**: **LR-1** definitely benign (simple cyst, classic hemangioma), **LR-2** probably benign, **LR-3** intermediate, **LR-4** probably HCC, **LR-5** definitely HCC (e.g., non-rim APHE + `≥20 mm` + ≥1 of washout/capsule/growth, OR `10–19 mm` + APHE + ≥2 of those or washout alone per table—check exact cell if borderline!), **LR-M** probably/definitely malignant not HCC-specific (targetoid rim APHE, peripheral washout, delayed central enhancement), **LR-TIV** tumor in vein.
- **Benign vs Malignant Liver (Non-cirrhotic)**:
  - **Simple cyst**: Markedly T2-bright, T1-dark, no enhancement, no restriction.
  - **Hemangioma**: Markedly T2-bright ("lightbulb"), peripheral nodular discontinuous arterial enhancement with centripetal fill-in matching blood pool.
  - **FNH**: Isointense T1/T2, bright central scar on T2 (delayed scar enhancement), avid homogeneous APHE, fades to isointense without washout.
- **Renal Cysts (Bosniak v2019 on MRI)**:
  - **I**: Thin (`≤2 mm`), smooth wall, simple fluid (T2-bright, T1-dark), no septa/calcification/enhancement.
  - **II**: `≤3` thin (`≤2 mm`) smooth septa, OR homogeneous T1-bright non-enhancing cyst `≤3 cm` (or markedly T2-bright / non-enhancing).
  - **IIF**: Smooth minimally thickened (`3 mm`) wall/septa, OR `≥4` thin (`≤2 mm`) septa, OR non-enhancing T1-bright/heterogeneous cyst `>3 cm` needing follow-up.
  - **III**: Thick (`≥4 mm`) or irregular (`≤3 mm` convex protrusions) enhancing wall/septa.
  - **IV**: Enhancing nodule (`≥4 mm` obtuse margin, or any acute-margin enhancing convex protrusion).

### Mandatory Template Exclusions (`mri_abdomen.md`)
- **Liver**: normal size, smooth margins, normal parenchymal signal intensity, **no focal intra-hepatic lesion**; **portobiliary radicles** normal caliber and distribution; **portal vein** normal flow void and caliber.
- **Gallbladder**: well distended, **no hypointensities within it to suggest calculi**, normal wall thickness, **no mass lesion**.
- **Common bile duct**: normal course and caliber, **no intraluminal filling defects**.
- **Pancreas**: normal size & signal intensity, **no focal intra or peripancreatic lesion**; **pancreatic duct** normal caliber; **intrapancreatic portion of the CBD and peripancreatic fat** normal.
- **Spleen**: normal size & parenchymal signal intensity, **no focal lesion**; **splenic vein** normal.
- **Both adrenal glands**: well identified, normal location, size, and shape, **no focal lesion**.
- **Both kidneys**: normal shape, size, and location; normal cortical signal intensity & uniform thickness; **no evidence of hydronephrosis or mass lesion**; **perinephric spaces** normal bilaterally.
- **No significant retroperitoneal lymphadenopathy or free fluid**.

---

## 2. MRCP (`<REPORTING_ROOT>\templates\mri\mri_mrcp.md`)

### Sequence & Plane Checklist
- **3D Respiratory-Triggered Coronal Oblique MRCP — Thin Source Slices FIRST**: Always review individual thin slices before MIP; MIP averages bright bile over small calculi and obscures them!
- **2D Thick-Slab Coronal/Radial MRCP**: Quick global map of biliary tree, cystic duct insertion, pancreas divisum, and gross strictures.
- **Axial T2W (HASTE/T2FS) & Axial T1W/T1FS**: Confirms dependent CBD calculus vs non-dependent pneumobilia vs central T2 flow-void artifact (flow void disappears or shifts on thin axial/steady-state images); evaluates gallbladder wall/pericholecystic fluid, pancreatic head mass, and nodes.

### Positive-Finding Catchers & Grading Triggers
- **Calculus vs Artifact / Pneumobilia**:
  - **Stone**: Dependent (posterior) T2-dark filling defect surrounded by a meniscus of bright bile on thin axial T2 + 3D MRCP source.
  - **Pneumobilia**: Rises to non-dependent (anterior) aspect with fluid-gas level.
  - **Pitfalls**: Central flow void artifact, duodenal diverticulum, surgical clips, pulsatile hepatic artery impression on CHD.
- **Biliary Caliber & Strictures**:
  - Normal CBD `≤6–7 mm` (allow up to `1 mm/decade` >60 yrs and up to `10 mm` post-cholecystectomy without obstruction).
  - **Benign stricture / papillary stenosis**: Smooth gradual tapering without mass.
  - **Malignant stricture / Double-Duct Sign**: Abrupt shouldered cutoff + simultaneous **CBD + MPD** dilatation -> interrogate pancreatic head/ampulla on T1FS, DWI, and thin axial T2!
  - **Bismuth-Corlette** (perihilar cholangiocarcinoma): Type I (below confluence), II (reaches confluence), IIIa/IIIb (involves right/left hepatic duct), IV (bilateral secondary radicles/multifocal).
  - **Todani Choledochal Cyst**: Type I (fusiform/saccular CBD), II (diverticulum), III (choledochocele), IV (intra+extrahepatic or multiple extrahepatic), V (Caroli—central dot sign).
  - **PSC**: Multifocal short strictures alternating with mild dilatation ("beaded" IHBR/EHBR).
- **Pancreatic Duct & Cystic Lesions**:
  - Normal MPD `≤3 mm` (head), `≤2 mm` (body/tail).
  - **Pancreas divisum**: Dominant dorsal duct of Santorini draining independently into minor papilla; ventral duct short/isolated.
  - **IPMN**: Cystic lesion clearly communicating with MPD (side-branch) or diffuse/segmental MPD dilatation (`≥5 mm` worrisome; `≥10 mm` or enhancing mural nodule `≥5 mm` or obstructive jaundice = high-risk stigmata).

### Mandatory Template Exclusions (`mri_mrcp.md`)
- **Gallbladder**: well distended, normal wall thickness; **no intraluminal T2-hypointense filling defect (calculus) or pericholecystic fluid/fat stranding**.
- **Cystic duct**: normal insertion and caliber.
- **Intrahepatic biliary radicles (IHBR)**: **not dilated**.
- **Common hepatic duct (CHD) and common bile duct (CBD)**: normal course and caliber throughout with **smooth tapering at the ampulla** and **no intraluminal calculus, stricture, or mass lesion**.
- **Main pancreatic duct**: normal course and caliber, **no dilatation, stricture, or intraductal filling defect**.
- **Liver**: normal size, contour, and signal intensity, **no focal lesion**.
- **Pancreas, spleen, and visualized kidneys** normal.
- **No significant peripancreatic or retroperitoneal lymphadenopathy or free fluid**.
