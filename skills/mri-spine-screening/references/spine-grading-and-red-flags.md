# Spine & Sacro-Iliac MRI: Grading Criteria & Red-Flag Reference

Escalate to these criteria only when Pass-1 screening reveals abnormal or equivocal findings. Verify borderline grades against `radiology-books` MCP when needed.

## 1. Disc & Degenerative Nomenclature (Fardon / Pfirrmann / Modic)
- **Pfirrmann Disc Degeneration (Sag T2)**:
  - **I**: Homogeneous hyperintense, normal height.
  - **II**: Inhomogeneous hyperintense with horizontal dark intranuclear cleft, normal height.
  - **III**: Inhomogeneous intermediate grey, indistinct nuclear-annular border, normal/slightly decreased height.
  - **IV**: Inhomogeneous hypointense dark grey, lost nuclear-annular border, normal/moderately decreased height.
  - **V**: Hypointense black disc with collapsed disc space.
- **Disc Contour & Location**:
  - **Bulge**: Circumferential >25% (>90°) extension beyond ring apophysis (symmetrical vs asymmetrical).
  - **Protrusion**: Focal (<25% / <90°) or broad-based (25–50%), base wider than herniated dome.
  - **Extrusion**: Dome wider than neck in any plane, or **cranial/caudal migration** beyond the adjacent vertebral endplate (inspect sagittal T2 behind vertebral body margins so migrated extrusions are not undercalled as protrusions).
  - **Sequestration**: Free fragment with complete loss of continuity with parent disc.
  - **Axial Zones & Root Distinction**: Central → Subarticular (lateral recess) → Foraminal (subpedicular) → Extraforaminal (far lateral). **Explicitly distinguish traversing nerve root** (subarticular/lateral recess compression, e.g., L5 root at L4–5) **vs exiting nerve root** (neural foraminal compression, e.g., L4 root at L4–5) on axial + parasagittal T2 slices.
- **Modic Endplate Changes**:
  - **Type I** (Fibrovascular / active inflammation): **T1↓, T2/STIR↑**.
  - **Type II** (Fatty marrow conversion): **T1↑, T2↑, STIR↓**.
  - **Type III** (Subchondral sclerosis): **T1↓, T2↓, STIR↓**.

## 2. Canal Stenosis & Listhesis
- **Schizas Lumbar Central Canal Grading (Axial T2)**:
  - **Grade A**: CSF clearly visible inside dural sac; rootlets occupy <50% area (A1–A4 by rootlet distribution).
  - **Grade B**: Rootlets occupy entire dural sac but remain individualized with visible intervening CSF ("marbled").
  - **Grade C**: No CSF visible; rootlets packed tightly and indistinguishable; posterior epidural fat may persist.
  - **Grade D**: Extreme stenosis; no CSF, indistinguishable rootlets, and obliterated posterior epidural fat.
- **Cervical Canal**: Note AP diameter (<10 mm severe stenosis), loss of anterior/posterior CSF reserve, **cord flattening/indentation**, and intramedullary T2↑ (**myelomalacia** vs reversible edema). Watch for **OPLL** (low-signal retrovertebral band on T1/T2).
- **3-Plane Alignment, Retrolisthesis & Scoliosis Check**:
  - **Sagittal Alignment**: Check for straightening of cervical/lumbar lordosis and trace the posterior vertebral body line across every level—especially **L5–S1**—for subtle **retrolisthesis** or anterolisthesis before keeping template defaults.
  - **Coronal Scoliosis**: Inspect the retained coronal spine scout/localizer (`is_scout_retained: true`) for lateral curvature (convexity direction and apex level).
- **Exact Level Counting & Dorsal Ligamentum Flavum Catcher**:
  - Count sequentially from **C2 downward** and **S1 upward** to assign exact vertebral levels for **hemangiomas** (`D1 / D11 / L1 / L3` — T1↑/T2↑, dark on STIR) and **Schmorl's nodes** without cross-region level drift (`D11` vs `L3`).
  - Always inspect **lower dorsal (D9–D12) ligamentum flavum hypertrophy** and posterior dural/cord indentation on WSS, dorsolumbar, and LS+WSS studies.
- **Meyerding Spondylolisthesis**: Anterior (or posterior = retrolisthesis) translation relative to subjacent endplate: **I** (<25%), **II** (25–50%), **III** (50–75%), **IV** (75–100%), **V** (>100% spondyloptosis). Differentiate **pars interarticularis defect (spondylolysis)** from degenerative facet arthrosis.

## 3. High-Yield Non-Degenerative Red Flags
- **Spondylodiscitis vs Modic I**:
  - *Spondylodiscitis*: Fluid-bright T2/STIR **disc**, irregular **endplate cortical erosion** on T1, contiguous marrow edema, and **paraspinal/epidural phlegmon or rim-enhancing abscess** (check subligamentous multi-level spread & psoas abscess for TB).
  - *Modic I*: Desiccated T2-dark disc (usually), intact cortical endplates, no paraspinal abscess.
- **Metastasis vs Benign Osteoporotic Fracture**:
  - *Malignant*: Diffuse T1-hypointense marrow replacement extending into **pedicles/posterior elements**, convex posterior vertebral margin, soft-tissue epidural/paraspinal mass, spares intervertebral discs.
  - *Benign Osteoporotic*: Band-like marrow edema parallel to fractured endplate, preserved normal fatty marrow elsewhere, intravertebral vacuum cleft, retropulsed posterosuperior bone fragment.
- **Sacroiliitis (ASAS MRI Criteria)**:
  - **Active Sacroiliitis**: Subchondral **bone marrow edema (BME)** on STIR/T2FS (or CE-T1FS) highly suggestive of SpA, present on **≥2 consecutive slices** OR **≥2 separate BME lesions on a single slice**. Synovitis/capsulitis/enthesitis alone without subchondral BME does not meet active ASAS criteria.
  - **Chronic Structural Lesions (T1)**: Subchondral erosions, periarticular fat metaplasia (backfill), subchondral sclerosis (osteitis condensans ilii tends to be triangular/anterior-inferior iliac with minimal/no erosions), and bony ankylosis.
- **Sacrococcygeal Catchers**:
  - **Pilonidal Sinus / Abscess**: STIR-bright subcutaneous tract in natal cleft tracking toward coccyx without intradural communication (confirm coccygeal osteomyelitis absence on T1).
  - **Sacral Insufficiency Fracture**: Vertical sacral ala STIR↑/T1↓ marrow lines ± transverse component ("Honda sign").
  - **Chordoma / Presacral Mass**: Midline destructive sacral lesion with markedly T2-bright lobulated mucinous signal and anterior presacral displacement.
