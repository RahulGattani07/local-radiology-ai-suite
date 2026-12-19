---
name: medgemma-local-copilot
description: >-
  Offload manual inbox batch preparation, Pass-2 crop/assembly/lint/export automation
  (0 LLM tokens), the learning-loop catch-up, tight-ROI advisory second opinions and
  quoted clinical/criteria Q&A to local MedGemma 2 (medgemma-local MCP). Use when
  local_medgemma.enabled is true in <REPORTING_ROOT>\config\machine.json (the learning
  tools work either way).
---

# MedGemma 2 Local Co-Pilot & Offload Workflow

Use this skill alongside `reporting-master.md` and `laptop-medgemma-instructions.md`. The
MedGemma tools need `local_medgemma.enabled: true`; the deterministic and learning tools
do not call the model.

**MedGemma is advisory only.** It can point you to a slice to look at again or suggest a
differential. It can never confirm that something is normal, never replace reading the
sheets yourself, and never be the only source for a size cut-off or grade.

## Tool Surface (`medgemma-local` MCP)

| Task | Tool | Notes |
| :--- | :--- | :--- |
| **Start of every run** | `learning_catch_up()` | 0 tokens. Diffs earlier drafts against the radiologist's edits/finals, updates `knowledge/LESSONS.md`, returns lessons + repeat mistakes to promote. Read the result before reporting. |
| **Record a lesson by hand** | `learning_add_lesson(modality, region, kind, text, evidence)` | kind: miss, overcall, false_normal, laterality_level, phrasing, self_flag, process. No patient identifiers in text. |
| **After promoting a lesson** | `learning_mark_promoted(modality, region, anatomy, kind)` | Use after editing a skill/template per `report-learning-loop`. |
| **Verify backend / config** | `medgemma_health_check()` | Once per session. Ollama, `medgemma2:e4b`, `library_index.db`, doctor profile. |
| **Unpack, stage & full triage** | `local_batch_prepare(inbox_dir, session_id)` | 0 tokens. Unpacks ZIPs, local-only `patient.json`, multi-region slots, runs `dicom_triage.py` in full-coverage mode, `batch_manifest.json`. |
| **Pass-2 crops, book excerpts & lint** | `local_pass2_and_lint(..., ledger_path)` | 0 tokens. Paired `_clean.png` + `_grid.png` crops, library excerpts, lint. Pass `ledger_path` so unproven normal lines fail. |
| **Assemble body.md from patch** | `local_assemble_from_patch(template_rel_path, patch, out_body_path, triage_summary_path, ledger_path)` | 0 tokens. Patch keys: `abnormal_findings[{replace_line_contains: str or [str], replacement, add_text}]`, `normal_line_rewrites[{line_contains, new_text}]`, `remove_lines_containing[]`, `limitations[]`, `impression_points`, `measurements`. No finding is ever dropped. Lint fails on normal/abnormal contradictions and on `coverage_complete: false`. |
| **Export DOCX & audit** | `local_export_and_audit(batch_manifest_path, exports, doctor_profile, out_dir)` | 0 tokens. Each `exports[]` item may carry `worksheet_path` (saved as `<name>_WORKSHEET.md` next to the DOCX). Every export is snapshotted for the learning loop. |
| **Advisory second look** | `medgemma_visual_consult(image_paths, clinical_question, modality, body_part, image_labels)` | 1–2 tight, ungridded, labelled ROI crops. Returns JSON (`findings[{location, side, description, certainty}]`, `cannot_assess`, `differential`, `suggested_next_check`). Treat as "look here again", never as "normal". |
| **Clinical / criteria Q&A** | `medgemma_clinical_qa(question, search_query="<textbook terms>", book_filter="")` | Retrieves the best 3 library passages deterministically, then ONE model call (fast). Returns `passages` (book, PDF + printed page, excerpt) even if the model times out. Answers quote passages by label or say "NOT FOUND IN LIBRARY" + [unverified]. A deterministic check sets `verified`: false when a quote is not in the passages or misses a key term of the query (e.g. a part-solid row quoted for a solid nodule). Never use an unverified answer; read the passages or `read_book_pages` yourself. |

## Settings (config/machine.json → `local_medgemma`)
Deterministic decoding (`temperature 0`, `top_k 1`, fixed `seed`), `num_ctx 8192`, images
letterboxed to 896×896 (the model's native input), JSON-schema output for visual consults,
tool output capped at 3500 characters, at most 4 tool turns. Change these there, not in code.

## Guardrails
1. Never use MedGemma to decide which sheets or slices to skip. Every sheet is read directly via `read_file`.
2. Never delegate DICOM header sorting to an LLM loop; `local_batch_prepare` + `dicom_triage.py` do it.
3. A MedGemma "possible abnormality" must be checked on the images and either reported or explicitly ruled out in the worksheet.
4. Zero PHI: never pass names, UHIDs or DOBs into any prompt, lesson or `body.md`. Delete `%TEMP%\agy_rad_ephemeral_<session>\` after export and confirm in one line.
5. After `medgemma_mcp.py` or `radiology_books_mcp.py` changes, refresh both servers in the Plugins sidebar so the new tool schemas load.
