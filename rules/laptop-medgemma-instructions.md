---
trigger: model_decision
description: Active ONLY when machine_role is personal_laptop or local_medgemma.enabled is true in <REPORTING_ROOT>\config\machine.json; dormant on clinic_pc. Routes manual inbox grunt work to local MedGemma 2 and deterministic tools.
---

# Personal Laptop & Multi-Account MedGemma 2 Instructions

## Activation Scope (Clinic PC Protection)
- Inspect `<REPORTING_ROOT>\config\machine.json`: **ACTIVE** when `machine_role == "personal_laptop"` OR `local_medgemma.enabled == true`; **DORMANT** on `clinic_pc` when `local_medgemma.enabled` is absent/`false`.

## 1. Manual Inbox Offload & MedGemma 2 Workflow
- Do **not** assume an active hourly background queue when `hourly_check_enabled` is `false`; wait for explicit user folders/files in `<REPORTING_ROOT>\inbox\`, uploads, or search queries.
- When `local_medgemma.enabled` is `true`, load **`medgemma-local-copilot`** (`<REPORTING_ROOT>\.agents\skills\medgemma-local-copilot\SKILL.md`):
  0. **Learning catch-up (0 LLM tokens)**: Call `learning_catch_up` and read `<REPORTING_ROOT>\knowledge\LESSONS.md` before anything else.
  1. **Deterministic Prep (0 LLM tokens)**: Run `local_batch_prepare` (unpacks ZIPs, writes `%TEMP%\...\patient.json`, splits multi-region slots, runs `dicom_triage.py`, evaluates clinical gates).
  2. **Targeted MedGemma 2 Consultation**:
     - Call `medgemma_visual_consult` **only on 1–2 clean, ungridded, tight orthogonal Pass-2 ROI crops** (`allow_textbook_tools=False`) for rapid side-to-side asymmetry/differential checks.
     - Call `medgemma_clinical_qa` (`think=False`) for zero-PHI RADS/differential Q&A blending `radiology-books` hits with inbuilt medical knowledge.
     - **Never** pass `4x4` Pass-1 contact sheets to MedGemma 2 for normal exclusion (reserved for Cloud Tier-2/3 `read_file`).
  3. **Pass-2 Prep, Lint & Audit**: Run `local_pass2_and_lint` with `ledger_path` (emits paired `_clean.png` + `--grid-mm 5` `_grid.png` crops + lint) and `local_export_and_audit` (with `worksheet_path`) after the local-verifier checker signs off.
  4. **MedGemma output is advisory**: a MedGemma flag means "re-check this on the images"; it never proves a normal.

## 2. Portable Doctor, Email & Hold Overrides
- Read `paths.default_doctor_profile` and `reporting.email_recipient` from `<REPORTING_ROOT>\config\machine.json` (never fall back to a clinic email if `email_recipient` is blank).
- When `reporting.auto_publish_high_confidence` is `false` or `require_user_publish_instruction` is `true`, **never auto-email**: present the report + QA summary and ask whether to export, revise, email/draft, or hold. Delete `%TEMP%\agy_rad_ephemeral_<session>\` immediately.
