---
name: radiant-dicom-matcher
description: >-
  Index RadiAnt local DICOM storage strictly read-only into <REPORTING_ROOT>\state\cases.db,
  query today's zero-PHI reporting queue, perform on-demand patient name/UHID lookup,
  split multi-region studies into per-template report units (case_id), detect priors,
  and stage isolated DICOMs into %TEMP% for zero-PHI triage and export_report.py --case-id auto-fill.
---

# RadiAnt DICOM Matcher & Local Index

Use `<REPORTING_ROOT>\scripts\radiant_index.py` via `<REPORTING_ROOT>\.venv\Scripts\python.exe` to index and match exported patient case folders inside current year-labelled folders under `<DICOM_ARCHIVE_DIR>` (e.g., `<DICOM_ARCHIVE_DIR>\2026\...`, ignoring `.zip` files unless no extracted folder exists; `/path/to/user\OneDrive\Documents\RadiAntDB\RadiAnt.rdvdata\storage` only when `include_radiant_storage: true` or `--include-radiant-storage` is passed) into `<REPORTING_ROOT>\state\cases.db`.

## Safety & Zero-PHI Boundary

- **Strictly Read-Only on Source DICOMs**: Never write, rename, move, edit, delete, or lock any file in `<DICOM_ARCHIVE_DIR>\` or `/path/to/user\OneDrive\Documents\RadiAntDB\`, and never touch `RadiAnt.rdvdb`. `.zip` files are skipped whenever a sibling extracted folder exists (optional `%TEMP%` read-only fallback only if no folder exists). Cloud-only OneDrive placeholders are skipped without triggering downloads.
- **Local-Only PHI vs. Zero-PHI Drafting**:
  - `cases.db` stores local-only patient identifiers (`name`, `uhid`, `age_sex`, `ref_by`, `date`, `clinical_profile` populated from `ReasonForStudy`, `RequestedProcedureDescription`, `AdmittingDiagnosesDescription`, and `PatientComments`) strictly for local `search` lookup and `export_report.py --case-id` auto-fill. When DICOM history tags are blank on Contrast Brain/Orbits/Spine/Shoulder, capture external prompt/referral history separately or trigger the Blank-History Precautionary Gate.
  - Note: Always rely on IOP-computed `orientation` (`ORIENT_MISMATCH!` flag in `dicom_triage.py`) rather than raw `SeriesDescription` labels (`COR` vs `SAG`) on composite/MPR series.
  - `queue --json` and `show --zero-phi` emit **zero PHI**.
  - Never pass patient names, UHIDs, or DOBs into `dicom_triage.py`, contact sheets, logs, or clinical drafting prompts.

## CLI Reference

Always invoke with `<REPORTING_ROOT>\.venv\Scripts\python.exe <REPORTING_ROOT>\scripts\radiant_index.py <command>`:

| Command | Purpose | Key Flags |
|---|---|---|
| `sync` | Incremental read-only scan of exported case folders in `<DICOM_ARCHIVE_DIR>\2026` (skipping `.zip` when folders exist; optional `--include-radiant-storage`), multi-region splitting, new-series re-queue, and 2-tier prior matching. | `--json`, `--storage`, `--include-radiant-storage`, `--no-zip-fallback`, `--db`, `--date YYYYMMDD` |
| `queue` | Return **zero-PHI** list of unreported (`status='queued'`) units where `StudyDate == today` and all study files are stable (`>= 180s`). Add `--group-by-patient` to group same-day currently-queued scans for the same patient (across different scan numbers/`StudyInstanceUID`s and multi-region splits) into patient groups. | `--group-by-patient`, `--json`, `--date YYYYMMDD`, `--stability-sec 180` |
| `search` | On-demand local patient lookup (handles `LAST^FIRST`, `MR/MRS/DR/SH/SMT` prefixes, and token-normalized matching). | `--name "..."`, `--uhid "..."`, `--limit 20`, `--json` |
| `show` | Inspect full series breakdown, matched template, stability, priors, and local patient fields for one `case_id`. | `--case-id <id>`, `--zero-phi`, `--json` |
| `stage` | Read-only copy ONLY the `.dcm` files for `<case_id>` into `%TEMP%\agy_rad_ephemeral_<session>\dcm` (refuses `<REPORTING_ROOT>\` and `RadiAntDB`). Use this before `dicom_triage.py` because RadiAnt bucket folders (`000\003`) mix multiple studies and multi-region series. | `--case-id <id>`, `--out "%TEMP%\agy_rad_ephemeral_<session>\dcm"`, `--json` |
| `mark-status` | Update status (`queued`, `dispatched`, `in_progress`, `drafted`, `reported`, `skipped`) for one `--case-id` or comma-separated `--case-ids`. Snapshots `reported_series_json` for `dispatched`/`drafted`/`reported` so new series arriving later today auto-requeue. | `--case-id <id>`, `--case-ids "<id1>,<id2>"`, `--status <st>`, `--draft-path <path>`, `--conversation-id <id>` |

## On-Demand Name Lookup & Reporting Workflow

When the radiologist asks to report a specific patient (e.g., *"report Ramesh Sharma's MRI"*):

1. **Refresh & Lookup**:
   - `<REPORTING_ROOT>\.venv\Scripts\python.exe <REPORTING_ROOT>\scripts\radiant_index.py sync --json`
   - `<REPORTING_ROOT>\.venv\Scripts\python.exe <REPORTING_ROOT>\scripts\radiant_index.py search --name "Ramesh Sharma" --json`
   - Pick the matching `case_id` (if a single visit had Brain + Spine, two separate `case_id`s are returned—confirm or report each unit separately).
2. **Check Priors & Stage Isolated DICOMs (Zero-PHI)**:
   - Run `show --case-id <case_id> --zero-phi --json` to check `template_path`, `screening_skill`, and `prior_studies` (`possible prior - verify` flags Tier-2 name+sex/age matches for radiologist confirmation).
   - Stage only that `case_id`'s DICOMs into `%TEMP%\agy_rad_ephemeral_<session>\dcm`:
     `<REPORTING_ROOT>\.venv\Scripts\python.exe <REPORTING_ROOT>\scripts\radiant_index.py stage --case-id <case_id> --out "%TEMP%\agy_rad_ephemeral_<session>\dcm"`
3. **Triage & Draft (Zero-PHI)**:
   - Run `dicom_triage.py "%TEMP%\agy_rad_ephemeral_<session>\dcm" --out "%TEMP%\agy_rad_ephemeral_<session>"` and inspect contact sheets per `key-slice-triage` and the matched regional screening skill.
   - Draft the zero-PHI clinical body markdown from `template_path` (preserving all pertinent negatives) into `%TEMP%\agy_rad_ephemeral_<session>\body.md`.
4. **Local DOCX Export & Cleanup**:
   - Export via `export_report.py --case-id <case_id> --body "%TEMP%\agy_rad_ephemeral_<session>\body.md" --study "<STUDY_TITLE>"` (auto-fills patient header locally from `cases.db` and names `<PatientName>_<PartScanned>_<ModalityAbbrev>.docx` in `<REPORTING_ROOT>\drafts\`).
   - Mark status: `radiant_index.py mark-status --case-id <case_id> --status drafted --draft-path "<exported_docx>"`.
   - Immediately delete `%TEMP%\agy_rad_ephemeral_<session>\` and confirm deletion.

## Multi-Region Splitting, Same-Patient Grouping & Re-Queue Rules

- **Multi-region studies**: Distinct anatomical regions within one `StudyInstanceUID` (e.g., Brain + Cervical Spine, or Left Knee + Right Knee) split into independent `case_id`s (`<YYYYMMDD>_<uid8>_<bucket>`). Composite protocols (`C SPINE WSS`, `LS SPINE WSS`, `BRAIN MRV`, `BRAIN S MRA + NECK ANGIO`) stay unified under their composite template.
- **Same-sync multi-scan patient grouping (`queue --group-by-patient`)**: When multiple scans for the same patient are currently `queued` together in the same sync (whether across different scan numbers/`StudyInstanceUID`s or multi-region splits), they group into a single `patient_group` using:
  1. Exact non-generic `UHID`/`PatientID` first (`exact_uhid`), or
  2. Exact normalized `Name + Age/Sex` (`name_age_sex`), raising `group_verify_flag` if ambiguous (missing UHID on one scan or incomplete demographics).
  - Export grouped scans into **ONE combined `.docx`** via `export_report.py --manifest <manifest.json>` (shared `T0` header listing combined scan names & types, per-scan 15 pt headings, unified `T1` signature on the final page).
  - **Later-cycle arrivals**: Scans already `dispatched`, `drafted`, or `reported` in an earlier hourly cycle are excluded from `status='queued'`, so a second scan arriving in a later hourly cycle is reported separately without mutating the already-dispatched report.
- **New-series re-triggering**: If `status` is `dispatched`, `drafted`, or `reported` on today's study and a brand-new `SeriesInstanceUID` arrives on a later `sync`, the `case_id` automatically flips back to `queued` with `requeued_count += 1`.
