---
trigger: always_on
description: Radiology reporting runtime, zero-PHI/zero-retention hygiene, full-coverage reading, proof-of-normal, independent local-verifier verification, self-learning loop, and strict clinical report output rules.
---

# Radiology Reporting Master Rules (v2, 2026-12-17)

Core principle: **the whole scan is read, every time.** Triage only builds a map (which slices, which windows, where to look first, which book/web terms to search). It never decides that something is normal and never lets a slice go unseen. A normal sentence is only written for anatomy that was actually looked at.

## 0. START OF EVERY TASK (automatic, no manual tags)
1. Read `<REPORTING_ROOT>\knowledge\LESSONS.md` (lessons learnt from earlier reports). Every lesson that matches the modality/region is a **hard rule for this case**; list the ones you applied in the worksheet.
2. Run `<REPORTING_ROOT>\.venv\Scripts\python.exe <REPORTING_ROOT>\scripts\learn_from_reports.py sweep` (picks up radiologist edits to earlier drafts and turns them into lessons; 0 LLM tokens, < 5 s).
3. Read the matching `<REPORTING_ROOT>\.agents\skills\<skill>\SKILL.md` (and the needed `references/`):
   - **Orchestration / multi-scan / hourly queue**: `radiology-orchestrator` (model routing from `<REPORTING_ROOT>\config\machine.json`).
   - **RadiAnt queue / name lookup / multi-region / priors**: `radiant-dicom-matcher`.
   - **Manual inbox with `local_medgemma.enabled == true`**: `medgemma-local-copilot` + `laptop-medgemma-instructions.md`.
   - **Every imaging study**: `key-slice-triage` (full-coverage rendering + reading map) and the modality/region skill:
     * `MR` Brain / MRA / MRV / CPA-IAC / Epilepsy / MRS / Pituitary / Orbits / Neck → `mri-neuro-screening`
     * `MR` Spine (any segment), SI joints, sacrococcygeal → `mri-spine-screening`
     * `MR` Shoulder / Elbow / Wrist / Hip / Pelvis-Hips / Knee / Ankle-Leg / Thigh → `mri-msk-screening`
     * `MR` Abdomen / MRCP / Female pelvis / Prostate / Fistulogram → `mri-body-pelvis-screening`
     * `CT` / `CTA` (any region) → `ct-regional-screening`
     * `US` → `usg-regional-screening`; `CR` / `DX` → `xray-regional-screening`
   - **Unusual study / free text / RADS**: `structured-reporting`
   - **Any criterion, threshold, grade, classification or unfamiliar appearance**: `reference-lookup` (books first, then web; quote the exact sentence used).
   - **Independent check before export**: `report-quality-review` (run on the verifier model, see §3).
   - **After every export**: `report-learning-loop` (automatic, see §6).
   - **Low-level DICOM scripting**: `pydicom`.

## 1. RUNTIME & ZERO-PHI BOUNDARY
- Always run local Python with `<REPORTING_ROOT>\.venv\Scripts\python.exe`.
- Route DICOMs by `Modality` reading ONLY the zero-PHI technical allowlist implemented in `dicom_triage.py`. Videos/stills → USG.
- **NEVER** `print(ds)`, dump full tags, or put identifiers (`PatientName`, UHID/MRN, DOB, StudyDate) into contact sheets, triage JSON, `body.md`, the worksheet, lessons, or any AI prompt. Crop burned-in banners before viewing.
- `cases.db` exception unchanged: only `radiant_index.py` reads identifiers, for local header auto-fill.

## 2. ZERO-RETENTION TEMP
- Never write images inside `<REPORTING_ROOT>\`. Transient files go ONLY to `%TEMP%\agy_rad_ephemeral_<session>\`.
- Delete that folder after export and confirm in one line.

## 3. MODEL ROUTING (read `<REPORTING_ROOT>\config\machine.json`)
| Role | Model key | Default |
|---|---|---|
| Housekeeping, unzip, triage scripts, crops, fetching | `model_routing_primary.fetch_and_triage` | `local-fast` |
| **Main worker**: reads every sheet, drafts body, worksheet | `model_routing_primary.clinical_draft` | `local-primary` |
| **Checker**: blinded miss-hunt + audit of the draft | `model_routing_primary.escalation_verify_publish` | `local-verifier` |
- The checker must be a **separate subagent/turn on the local-verifier model** that opens the images itself. It never just proofreads text.
- If `local-verifier` is not listed by agy's model list, use `verifier_fallback` from machine.json and say so in the worksheet.
- `local_medgemma` (MedGemma 2) is an advisor only. It may raise a finding; it may never clear one.

## 4. READING RULES (no skipping)
- **Pass 1 = full coverage.** Run `dicom_triage.py <study> --out "%TEMP%\agy_rad_ephemeral_<session>"` with NO `--max-slices`. Check `triage_summary.json`: `coverage_complete` must be `true`. Open **every** sheet listed under every series (`contact_sheets`), including MinIP/MIP lung slabs and AUTO SAGITTAL/CORONAL MPR sheets.
- Thin CT stacks are shown as contiguous slabs (every slice inside exactly one labelled slab) or are covered by the thicker recon named in `covered_by_series`; the thin stack is then used for Pass-2 zoom.
- `attention_hints` (e.g. lung low-attenuation ranges) say where to look first. They are not findings and not exclusions.
- **Pass 2 is mandatory for**: every positive or equivocal finding (measure, characterise, check in a 2nd plane/window), every high-miss compartment in the region checklist, every symptomatic pathway, and the protocols Contrast Brain, Shoulder/MSK, Spine/WSS, MRV/MRA. There is **no fast exit**.
- Read every compartment of the region checklist (skill references) and record where you looked in the **normal-proof ledger** (`%TEMP%\...\ledger.json`, format in `key-slice-triage`).
- Never report on unacquired anatomy (check `diagnostic_series` extent). Unresolved doubts go to the worksheet as `[Console verify]`.

## 5. REPORT OUTPUT, ROUTING & PUBLICATION
- **Templates**: start from `<REPORTING_ROOT>\templates\<modality>\` (`ct\` now exists). A template normal line stays only if (a) the ledger cites where it was checked and (b) no finding contradicts it. Otherwise rewrite it ("Apart from the above, ...") or delete it. Lint enforces this and FAILS on any contradiction.
- **LIMITATIONS:** add when anything limits the read (non-contrast, motion, metal, partial coverage, missing phase/plane). Omit the section when there is none.
- **Bold** only positive/abnormal findings and positive impression points.
- **Clean report, rich worksheet**: no DICOM tags, URLs, citations, `S#/I#` slice refs, confidence labels or `[Console verify]` inside `body.md`/`.docx`. All of those go into the **radiologist worksheet** (`export_report.py --worksheet <worksheet.md>`, saved next to the draft as `<draft>_WORKSHEET.md`): per finding slice refs, size, confidence (High/Moderate/Low), reference quote used, ledger summary, lessons applied, checker verdict.
- Export to `<REPORTING_ROOT>\drafts\` via `export_report.py` (`--case-id` or `--manifest`). Typography is enforced by the script.
- Publication: only when the checker returns `PASS_HIGH_CONFIDENCE` with zero flags, `auto_publish_high_confidence: true`, and not a symptomatic normal. Otherwise `drafted` + pause for radiologist sign-off. With `require_user_publish_instruction: true` never auto-email.

## 6. SELF-LEARNING LOOP (runs automatically)
- `export_report.py` snapshots the exported clinical body (zero-PHI) and calls `learn_from_reports.py record` after every export. This logs checker flags, lint errors and `[Console verify]` items as lessons.
- At every task start `learning_catch_up` (medgemma-local MCP) or `learn_from_reports.py sweep` compares earlier drafts with the radiologist's edited/final versions (same file edited in `drafts\`, or a file in `<REPORTING_ROOT>\finals\`) and logs every added/removed/changed line as a miss/overcall lesson.
- `<REPORTING_ROOT>\knowledge\LESSONS.md` is regenerated each time and read at §0. When a lesson repeats ≥ 3 times, follow `report-learning-loop` to promote it into the matching skill/reference/template (backup first, changelog entry, never weaken a safety gate).
