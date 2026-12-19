---
name: report-learning-loop
description: >-
  Catch-up and self-improvement loop for the reporting workflow. Runs at the start of
  every reporting task (learning_catch_up / learn_from_reports.py sweep), reads
  knowledge/LESSONS.md, and promotes mistakes that repeat 3 or more times into the
  matching skill, reference or template (backup + changelog). Use at task start, after
  every export, and whenever the user corrects a report.
---

# Report Learning Loop

The workflow learns from three sources, all zero-PHI (file names are stored only as hashes):
1. **Radiologist corrections**: each export is snapshotted automatically. When the radiologist edits the DOCX in `<REPORTING_ROOT>\drafts\` or drops the signed version into `<REPORTING_ROOT>\finals\` (same file name), the next catch-up diffs the two and logs every change as `miss`, `overcall`, `false_normal`, `laterality_level` or `phrasing`.
2. **The checker's own flags**: lines in the worksheet starting `checker flag:`, `lint error`, `[Console verify]` become `self_flag` lessons at export.
3. **Direct feedback in chat**: when the user says a report was wrong, record it with `learning_add_lesson` (describe the error pattern only, no names/UHID/dates).

## At the start of every reporting task
1. Call `learning_catch_up()` (medgemma-local MCP). Without MCP: `<REPORTING_ROOT>\.venv\Scripts\python.exe <REPORTING_ROOT>\scripts\learn_from_reports.py sweep`.
2. Read `<REPORTING_ROOT>\knowledge\LESSONS.md`. Every lesson for this modality/region is a hard rule for this report; list the ones you applied in the worksheet (`LESSONS APPLIED: ...`).
3. If the result has `promote_candidates`, promote them (below) before reporting.

## After every export (automatic)
`export_report.py` / `local_export_and_audit` record the snapshot and worksheet flags. Nothing to do unless the export printed `Learning loop snapshot failed`; then run `learn_from_reports.py record --docx <path> --worksheet <ws>` by hand.

## Promoting a repeated mistake (>= 3 occurrences)
1. Pick the narrowest place that would have prevented it:
   - wrong/missing normal line → `<REPORTING_ROOT>\templates\<modality>\...` (split the line, add the missing fact, one fact per line);
   - missed compartment/check → the regional skill's checklist and the miss-hunter list in `report-quality-review`;
   - wrong criterion → the regional reference file, with the book quote from `reference-lookup`;
   - process error (skipped step, wrong tool) → `reporting-master.md` or the relevant skill.
2. Back up the file first: copy to `<REPORTING_ROOT>\backups\learning\<YYYY-MM-DD>\<same relative path>`.
3. Make the smallest edit that fixes the pattern. **Never** weaken a safety gate: do not remove coverage, ledger, lint, zero-PHI, checker or pause rules, and do not add fast exits.
4. Append to `<REPORTING_ROOT>\knowledge\CHANGELOG.md`: date, lesson (modality/region/kind/anatomy, count), file changed, one-line summary of the edit.
5. Call `learning_mark_promoted(modality, region, anatomy, kind)` (or `learn_from_reports.py mark-promoted ...`).
6. If agy's skill generator (`/run-skill-generator`) is available and the fix needs a new skill rather than an edit, generate it, then review it against this checklist before saving. Tell the user what changed in one line.

## Useful commands
```
python scripts\learn_from_reports.py sweep               # catch-up
python scripts\learn_from_reports.py promote-candidates  # repeats >= 3
python scripts\learn_from_reports.py add --modality CT --region neck --kind miss --text "C4-5 canal narrowing missed; spine line kept as normal"
python scripts\learn_from_reports.py rebuild             # regenerate LESSONS.md
```
