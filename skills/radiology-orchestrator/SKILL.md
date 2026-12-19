---
name: radiology-orchestrator
description: >-
  End-to-end Swarm/Boost radiology reporting orchestrator coordinating model routing
  (local-fast housekeeping, local-primary main reader/drafter,
  local-verifier independent checker), full-coverage reading (no slice
  skipping, no fast exit), Active Prove-Normal & Mandatory Pass-2 gates, blinded
  image-grounded verification with slice citations and FOV gating, same-day
  same-patient multi-scan grouping into a single combined DOCX, and zero-PHI /
  zero-retention compliance.
---

# Radiology Reporting Orchestrator (Swarm + Boost)

Use this skill whenever orchestrating an automated hourly RadiAnt queue run, a multi-scan same-patient case, or a full end-to-end reporting pipeline from DICOM discovery through verified publication. Always obey `<REPORTING_ROOT>\.agents\rules\reporting-master.md` and read portable settings from `<REPORTING_ROOT>\config\machine.json`.

## 0. Start of every run (learning loop)

1. Call `learning_catch_up` (medgemma-local MCP) or run `<REPORTING_ROOT>\.venv\Scripts\python.exe <REPORTING_ROOT>\scripts\learn_from_reports.py sweep`.
2. Read `<REPORTING_ROOT>\knowledge\LESSONS.md`. Lessons for the current modality/region are hard rules for this run.
3. If it lists "Repeating mistakes - promote into skills now", follow `report-learning-loop` before reporting.

## 1. 3-Tier Swarm Model Routing & Quota Fallback

Read `quota_mode` (`"auto"` | `"neon"` | `"hydrogen"`), `model_routing_primary`, and `model_routing_hydrogen_fallback` from `<REPORTING_ROOT>\config\machine.json`.

- **Auto Quota Check (`quota_mode: "auto"`)**: At the start of orchestration (and immediately if any Neon call fails or throttles mid-Swarm), check `swarm{action:"models"}` (and/or `swarm{action:"model"}`). Whenever Neon quota is exhausted or near zero, switch automatically to `model_routing_hydrogen_fallback`.

| Stage | Primary (Neon Available) | Hydrogen Fallback (`quota_mode: "hydrogen"` or Neon Exhausted) | Responsibilities |
| :--- | :--- | :--- | :--- |
| **Tier 0 — Menial Housekeeping** | `local-fast` | `local-fast` | `radiant_index.py sync`, `mark-status`, simple queue/status checks, and `%TEMP%` cleanup. |
| **Tier 1 — Fetch, Triage & Crops Worker** | `local-fast` | `local-fast` | `radiant_index.py show --zero-phi` & `stage`, Pass-1 paginated `dicom_triage.py` (`512 px` sheets + coronal/sagittal spine scouts), Pass-2 native-res ROI crops (`--series` / `--slices` / `--roi-crop` / `--grid-mm 5`), and reference fetching (`radiology-books` MCP, `radiopaedia-browser`, `search_web`). |
| **Tier 2 — Clinical Reader & Drafter (MAIN WORKER)** | `local-primary` | `local-primary` | Pass-1 visual inspection of paginated contact sheets using `key-slice-triage` + matched regional screening skill; initial zero-PHI clinical body drafting from exact `<REPORTING_ROOT>\templates\<modality>\` templates; per-scan confidence rating (`High` / `Moderate` / `Low`) and ROI flagging. |
| **Tier 3 — Escalation, Blinded Verifier & Publisher (CHECKER, separate subagent)** | `local-verifier` | `local-primary` (only if local-verifier is unavailable; say so in chat) | ALL Moderate/Low confidence Pass-2 escalation, mandatory Pass-2 protocol checks, **blinded image-grounded Verifier audit** (must inspect contact sheets & Pass-2 crops via `read_file`), Hard Acquired-FOV Coverage Gate, cross-scan consistency, and confidence-gated publication. |

> **Parallel Swarm Boost**: When a patient group contains `>= 2` scans in the same sync (e.g., `MRI LUMBAR SPINE` + `MRI WHOLE SPINE SCREENING`), dispatch Tier 1 staging/triage and Tier 2 Pass-1 clinical drafting **in parallel per `case_id`**, then converge all scan drafts into a single Tier 3 (`local-verifier` or `local-primary`) Verifier & Publisher pass enforcing **zero cross-report drift**.
>
> **Local Manual-Inbox Offload (`local_medgemma.enabled == true`)**: For manual `<REPORTING_ROOT>\inbox\` batches on machines where `local_medgemma.enabled` is `true` in `<REPORTING_ROOT>\config\machine.json`, load `medgemma-local-copilot`: delegate ZIP unpacking, `patient.json` extraction, multi-region slot detection, and Pass-1 triage (`local_batch_prepare` + `dicom_triage.py`) plus Pass-2 crop/BM25/lint prep (`local_pass2_and_lint`) deterministically (`0 LLM tokens`). Cloud Tier 2/3 still inspects ALL paginated Pass-1 sheets directly via `read_file` (never use `4x4` sheets with MedGemma 2), while `medgemma_visual_consult` (`allow_textbook_tools=False`) may be called on 1–2 tight ungridded Pass-2 orthogonal ROIs for a rapid local symmetry second opinion before Tier-3 Blinded Verification and `local_export_and_audit`.

## 2. End-to-End Sequence

### Step 1 — Sync, Patient Grouping & Zero-PHI Staging (`local-fast`)
1. On clinic PC (`hourly_check_enabled: true`), `hourly_radiant_check.py --dispatch` runs hourly via cron/automation, refreshes `cases.db` read-only, and groups currently-`queued` same-day stable (`>= 180s`) scans by patient (`radiant_index.py queue --group-by-patient --json`):
   - **Same-sync grouping**: Multiple scans for the same patient present together in the same sync (across different scan numbers/`StudyInstanceUID`s AND multi-region splits) merge into one `patient_group` using exact non-generic `UHID`/`PatientID` first, then exact normalized `Name + Age/Sex` (raising `group_verify_flag` if ambiguous).
   - **Later-cycle arrival**: If a patient's second scan arrives in a later hourly cycle after the first scan is already `dispatched`/`drafted`/`reported`, it is reported separately rather than mutating the already-dispatched report.
2. For each `case_id` in the patient group:
   - Run `radiant_index.py show --case-id <cid> --zero-phi --json`.
   - Stage isolated DICOMs into `%TEMP%\agy_rad_ephemeral_<group_id>\<cid>\dcm`.
   - Run `dicom_triage.py "%TEMP%\agy_rad_ephemeral_<group_id>\<cid>\dcm" --out "%TEMP%\agy_rad_ephemeral_<group_id>\<cid>"`.

### Step 2 — Pass-1 Contact-Sheet Reading & Active "Prove-Normal" Gate (`local-primary`)
For each scan (in parallel when multi-scan):
1. Load `key-slice-triage` + the scan's matched regional screening skill.
2. Inspect ALL paginated `512 px` Pass-1 contact sheets (`_p01.png`, `_p02.png`, plus retained coronal/sagittal spine scouts `is_scout_retained: true`) and check every mandatory positive catcher and template exclusion.
3. **Active "Prove-Normal" & Blank-History Precautionary Gates**:
   - Check `clinical_profile` (plus any external user/referral text) for focal symptoms (ptosis, diplopia, cranial nerve palsy, trauma, instability, radiculopathy, weakness, myelopathy).
   - If focal symptoms are present—or if DICOM clinical history tags are blank on **Contrast Brain, Orbits, Pituitary, Spine, or Shoulder**—**High-Confidence Normal fast-exit on Pass 1 is FORBIDDEN**. Force targeted ungridded (`_clean.png`) Pass-2 native full-resolution ROI crops (`>= 768 px`) across consecutive skull-base/symptomatic slices (`PAUSE_FOR_CONFIRMATION` if normal with focal symptoms or unconfirmed blank history).
   - Verify IOP-computed `orientation` against `SeriesDescription` (`ORIENT_MISMATCH!` warning) before mapping axial/coronal/sagittal anatomy.
4. **Mandatory Pass-2 Protocol Triggers**: Always flag **Contrast Brain**, **Shoulder/MSK**, **Spine/WSS**, and **MRV/MRA** studies for targeted Pass-2 native-res ROI / pre-vs-post-CE / orthogonal / calibrated `--grid-mm 5` checks on Tier 3 (`local-verifier` / `local-primary`).
5. **Hard Acquired-FOV Coverage Check**: Inspect `diagnostic_series` descriptions & slice extent in `triage_summary.json` before drafting — strictly forbid asserting normality or pathology for unacquired anatomy (e.g., do NOT mention cervical vertebral arteries `V1–V3` if only intracranial 3D-TOF COW was acquired).
6. Draft `%TEMP%\agy_rad_ephemeral_<group_id>\<cid>\body.md` strictly from `template_path`:
   - Preserve ALL mandatory normal descriptions and explicit pertinent negatives.
   - **Bold** all positive/abnormal findings (`**...**`) and positive impression points; keep normal findings and negative exclusions non-bold.
   - Zero PHI, zero DICOM metadata dumps, zero URLs/citations, zero `S#` slice tags inside `body.md`.
7. Emit a structured handoff note: `confidence` (`High` / `Moderate` / `Low`), `symptomatic_flag` (`bool`), `mandatory_pass2_protocol` (`bool`), `suspect_rois` (if any), internal `S<Series>#<Slice>` evidence citations, and `draft_path` (`body.md`).

### Step 3 — Confidence-Gated & Mandatory Pass-2 Escalation (Tier 1 + Tier 3: `local-verifier` / `local-primary` fallback)
- **No fast exit (2026-12 upgrade)**: every scan is read in full (all contact sheets, `coverage_complete: true`) and every positive / equivocal finding and every high-miss compartment of the region checklist goes through Pass 2. A clean normal study still needs a complete normal-proof ledger (see `key-slice-triage`). Reference lookups (`reference-lookup` skill) are required whenever a size, grade or criterion is stated.
- **Pass-2 Escalation Required (Moderate / Low Confidence, Symptomatic Study, OR Mandatory Pass-2 Protocol)**:
  1. Tier 1 (`local-fast`) generates targeted Pass-2 native-resolution (`>= 768 px`) zoomed crops (`--series ... --slices i-1,i,i+1 --roi-crop ... --grid-mm 5 --pass2-clean-and-grid` so `_clean.png` ungridded detection crops and `_grid.png` measurement crops are both available), orthogonal planes, pre-vs-post-contrast comparisons, or alternate CT windows, and fetches criteria from local `radiology-books` MCP first (then `radiopaedia-browser` / `search_web` ONLY if Moderate/Low Confidence). When `local_medgemma.enabled` is `true`, `medgemma_visual_consult` (`allow_textbook_tools=False`) may also run on 1–2 tight ungridded orthogonal ROIs as a fast local asymmetry check.
  2. Tier 3 (`local-verifier` or `local-primary`) synthesizes the Pass-2 visual + guideline evidence, updates the scan's `body.md`, and records any unresolved visual ambiguity strictly outside the report as `[Console verify]: ...`.

### Step 4 — Blinded Image-Grounded Verifier Audit (Tier 3: `local-verifier` / `local-primary` fallback)
Run the independent blinded audit checklist in `report-quality-review` across every scan in the group:
1. **Direct Image Inspection (`read_file`, Mandatory)**: The Verifier **MUST directly open and inspect the rendered contact sheets & Pass-2 crops via `read_file`** alongside `body.md` (never just proofread text).
2. **Internal Slice-Citation Evidence Log (Zero-Clutter Boundary)**: Build an internal evidence log (kept strictly in chat / Pass-2 audit notes, NEVER inside `body.md` or `.docx`) citing `S<Series>#<Slice>` for EVERY positive finding AND EVERY high-risk negative compartment (e.g., `Right cavernous sinus / orbital apex: S6#14, S9#18`; `L5–S1 alignment: S2#8`; `Supraspinatus footprint & Goutallier bulk: S3#10, S5#7`).
3. **Hard Acquired-FOV Coverage Gate**: Verify every vascular segment, spinal level, and organ claimed in `body.md` was actually covered in `diagnostic_series`; reject any claim about unacquired anatomy.
4. **Laterality, Measurements & Levels**: Confirm Right/Left/Bilateral, mm/cm sizes, vertebral level counts (C2 down / S1 up), and RADS/grading scores match the inspected images across `FINDINGS` and `IMPRESSION`.
5. **Mandatory Exclusions & Cross-Scan Zero-Drift**: Confirm required template pertinent negatives are preserved and overlapping anatomy / combined LS Spine + WSS measurements and levels have **zero cross-report drift**.
6. **Formatting & Identity/Symptomatic Gate**: Positive findings/impressions **bolded**, negatives non-bold, zero PHI/technical/citation clutter in `body.md`; check `group_verify_flag`, `prior_verify_flag`, and confirm **symptomatic studies drafted as Normal are NEVER auto-published**.

Emit a clear Verifier Verdict:
- `PASS_HIGH_CONFIDENCE` (ALL scans High Confidence + Pass-2 requirements satisfied + **zero** verifier flags + **zero** `[Console verify]` flags + **zero** unresolved patient/prior verify flags + **NOT** a symptomatic study drafted as Normal)
- `PAUSE_FOR_CONFIRMATION` (ANY scan Moderate/Low Confidence, OR a symptomatic study drafted as Normal, OR ANY flag raised)

### Step 5 — Single or Combined `.docx` Export & Confidence-Gated Publication (Tier 3 Publisher + Tier 0 `mark-status`)
1. **Export `.docx` locally** (auto-fills real patient header locally from `cases.db`):
   - **Single scan**:
     ```powershell
     <REPORTING_ROOT>\.venv\Scripts\python.exe <REPORTING_ROOT>\scripts\export_report.py --case-id <cid> --body "%TEMP%\agy_rad_ephemeral_<group_id>\<cid>\body.md" --study "<STUDY_TITLE>"
     ```
   - **Multi-scan (2+ scans in same patient group -> ONE combined `.docx`)**:
     Write `%TEMP%\agy_rad_ephemeral_<group_id>\manifest.json`:
     ```json
     {
       "combined_study_title": "MRI BRAIN (PLAIN) + MRI CERVICAL SPINE",
       "page_break_between_scans": true,
       "scans": [
         {"case_id": "<cid_1>", "study_title": "MRI BRAIN (PLAIN)", "body_path": "...\\<cid_1>\\body.md"},
         {"case_id": "<cid_2>", "study_title": "MRI CERVICAL SPINE", "body_path": "...\\<cid_2>\\body.md"}
       ]
     }
     ```
     Run:
     ```powershell
     <REPORTING_ROOT>\.venv\Scripts\python.exe <REPORTING_ROOT>\scripts\export_report.py --manifest "%TEMP%\agy_rad_ephemeral_<group_id>\manifest.json"
     ```
     This produces ONE `.docx` with a shared `T0` header (including an `EXAMINATION` row listing the combined scan names & types), clearly separated per-scan 15 pt bold underlined headings (`TECHNIQUE:`, `FINDINGS:`, `IMPRESSION:`), and one unified `T1` doctor signature & caution block on the final page.

2. **Confidence-Gated Publish Gate**:
   - **If Verifier Verdict == `PASS_HIGH_CONFIDENCE` (and `auto_publish_high_confidence: true`)**:
     1. Load `gmail` skill and email the saved `.docx` to `reporting.email_recipient` from `<REPORTING_ROOT>\config\machine.json` (skipping auto-email if blank) with subject `"provisional report of <patient name> <modality> <region(s) scanned> done on <scan date>"` (or create a Gmail draft via `gmail mutate create-draft` if `AGY_UNATTENDED` blocks direct send).
     2. Mark all `case_id`s in the group as `reported`:
        `<REPORTING_ROOT>\.venv\Scripts\python.exe <REPORTING_ROOT>\scripts\radiant_index.py mark-status --case-ids "<cid1>,<cid2>" --status reported --draft-path "<exported_docx>"`
   - **If Verifier Verdict == `PAUSE_FOR_CONFIRMATION`**:
     1. Keep the provisional `.docx` in `<REPORTING_ROOT>\drafts\` and mark all `case_id`s as `drafted`:
        `<REPORTING_ROOT>\.venv\Scripts\python.exe <REPORTING_ROOT>\scripts\radiant_index.py mark-status --case-ids "<cid1>,<cid2>" --status drafted --draft-path "<exported_docx>"`
     2. If running unattended (`AGY_UNATTENDED`), create a Gmail draft with the `.docx` attachment (do NOT send).
     3. Present a concise clinical + QA summary in chat listing the exact confidence level and every flag (`[Console verify]`, verifier flag, ambiguous patient/prior flag) and ask for explicit radiologist confirmation before emailing and marking `reported`.

### Step 6 — Mandatory Zero-Retention Cleanup (`local-fast`)
- Immediately delete `%TEMP%\agy_rad_ephemeral_<group_id>\` recursively, verify it no longer exists, and confirm deletion in one brief line.
