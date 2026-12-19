"""Local MedGemma 2 MCP server for zero-PHI radiology workflow sorting and clinical co-piloting."""

from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from medgemma_client import LocalMedGemmaClient, run_tool_loop
from medgemma_local_tools import (
    LIBRARY_TOOL_SCHEMAS,
    assemble_report_from_patch as _assemble_report_from_patch_impl,
    execute_tool,
    get_library_stats,
    lint_report_body as _lint_report_body_impl,
    local_batch_prepare as _local_batch_prepare_impl,
    local_export_and_audit as _local_export_and_audit_impl,
    local_pass2_and_lint as _local_pass2_and_lint_impl,
    validate_safe_image_paths,
)

mcp = FastMCP("medgemma-local")

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "machine.json"


def _load_config() -> dict[str, Any]:
    """Load machine.json configuration using REPORTING_CONFIG_PATH when set."""
    cfg_path = Path(os.environ.get("REPORTING_CONFIG_PATH", str(DEFAULT_CONFIG_PATH)))
    if not cfg_path.exists():
        return {}
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _get_medgemma_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    role = str(cfg.get("machine_role") or "").strip().lower()
    defaults: dict[str, Any] = {
        "enabled": role != "clinic_pc",
        "provider": "ollama",
        "ollama_base_url": "http://127.0.0.1:11434",
        "local_compat_base_url": "http://127.0.0.1:8080/v1",
        "model": "medgemma2:e4b",
        "fallback_model": "medgemma2",
        "timeout_sec": 300,
        "max_tool_turns": 6,
        "max_images_per_call": 2,
        "temperature": 0.1,
        "num_ctx": 6144,
        "visual_num_ctx": 4096,
        "num_predict": 1280,
        "keep_alive": "15m",
    }
    raw = cfg.get("local_medgemma")
    if isinstance(raw, dict):
        defaults.update(raw)
    return defaults


def _require_enabled(cfg: dict[str, Any]) -> dict[str, Any]:
    settings = _get_medgemma_settings(cfg)
    if not settings.get("enabled", True):
        raise RuntimeError(
            "local_medgemma.enabled is false in machine.json. "
            "Enable it on your laptop config before calling medgemma-local."
        )
    return settings


@mcp.tool()
def medgemma_health_check() -> str:
    """
    Check local MedGemma 2 backend connectivity, configured model availability,
    machine.json role/doctor settings, and local library_index.db readiness.
    """
    cfg = _load_config()
    settings = _get_medgemma_settings(cfg)
    client = LocalMedGemmaClient(settings)
    backend_status = client.check_health()
    lib_stats = get_library_stats()

    raw_doc = str(((cfg.get("paths") or {}).get("default_doctor_profile")) or "").strip()
    doc_path = Path(os.path.expandvars(raw_doc)) if raw_doc else None

    return json.dumps(
        {
            "machine_role": cfg.get("machine_role", "unknown"),
            "local_medgemma_enabled": bool(settings.get("enabled", True)),
            "backend": backend_status,
            "library_index": lib_stats,
            "doctor_profile_configured": str(doc_path) if doc_path else "",
            "doctor_profile_exists": bool(doc_path and doc_path.exists()),
            "auto_publish_high_confidence": (cfg.get("reporting") or {}).get("auto_publish_high_confidence"),
            "email_recipient_configured": bool(str((cfg.get("reporting") or {}).get("email_recipient") or "").strip()),
        },
        indent=2,
    )


@mcp.tool()
def local_batch_prepare(
    inbox_dir: str = "C:/Reporting/inbox",
    session_id: str = "",
) -> str:
    """
    Deterministic zero-PHI manual inbox batch preparer (0 LLM tokens):
    unpacks ZIP archives in inbox/, extracts local-only patient.json in %TEMP%,
    detects multi-region scan slots, runs Pass-1 dicom_triage.py, and emits
    batch_manifest.json so zero patients or body regions are skipped.
    """
    _require_enabled(_load_config())
    return _local_batch_prepare_impl(inbox_dir=inbox_dir, session_id=session_id)


@mcp.tool()
def local_pass2_and_lint(
    study_path: str,
    out_dir: str,
    body_path: str,
    template_rel_path: str = "",
    crop_specs: list[dict[str, Any]] | None = None,
    textbook_queries: list[str] | None = None,
    triage_summary_path: str = "",
    ledger_path: str = "",
) -> str:
    """
    Deterministic Pass-2 helper (0 LLM tokens): renders targeted native-res
    (--tile-size 768 --grid-mm 5 --roi-crop) PNGs into %TEMP%, pre-fetches
    BM25 textbook excerpts from library_index.db, and runs body.md linting.
    """
    _require_enabled(_load_config())
    return _local_pass2_and_lint_impl(
        study_path=study_path,
        out_dir=out_dir,
        body_path=body_path,
        template_rel_path=template_rel_path,
        crop_specs=crop_specs,
        textbook_queries=textbook_queries,
        triage_summary_path=triage_summary_path,
        ledger_path=ledger_path,
    )


@mcp.tool()
def local_export_and_audit(
    batch_manifest_path: str,
    exports: list[dict[str, Any]],
    doctor_profile: str = "",
    out_dir: str = "C:/Reporting/drafts",
) -> str:
    """
    Deterministic DOCX exporter & completeness auditor (0 LLM tokens):
    builds single or combined multi-scan DOCX reports with local patient.json
    and configured doctor profile, and verifies 1-to-1 coverage against
    batch_manifest.json so zero patients or body regions are skipped.
    Each exports[] item may carry worksheet_path (copied next to the DOCX as
    <name>_WORKSHEET.md) and learn (default true: snapshot for the learning loop).
    """
    _require_enabled(_load_config())
    return _local_export_and_audit_impl(
        batch_manifest_path=batch_manifest_path,
        exports=exports,
        doctor_profile=doctor_profile,
        out_dir=out_dir,
    )


@mcp.tool()
def local_assemble_from_patch(
    template_rel_path: str,
    patch: dict[str, Any],
    out_body_path: str,
    triage_summary_path: str = "",
    ledger_path: str = "",
) -> str:
    """
    Deterministic template patch assembler + linter (0 LLM tokens). Patch keys:
    study_title, abnormal_findings[{replace_line_contains: str|[str], replacement, add_text}],
    normal_line_rewrites[{line_contains, new_text}], remove_lines_containing[str],
    impression_points, measurements. Lint FAILS if any normal line contradicts a finding
    or (when ledger_path is given) lacks slice evidence. Merges a compact
    abnormal-only JSON patch into a verbatim C:/Reporting/templates/<modality> template,
    writes body.md strictly inside %TEMP%, and runs lint_report_body automatically.
    """
    _require_enabled(_load_config())
    import tempfile

    out_p = Path(os.path.expandvars(out_body_path)).resolve()
    temp_root = Path(tempfile.gettempdir()).resolve()
    if REPO_ROOT.resolve() == out_p or REPO_ROOT.resolve() in out_p.parents:
        return json.dumps({"ok": False, "error": f"Refusing to write body.md inside {REPO_ROOT}."})
    if temp_root not in out_p.parents and out_p != temp_root:
        return json.dumps({"ok": False, "error": f"body.md output must stay inside %TEMP%: {out_p}"})

    body_text = _assemble_report_from_patch_impl(template_rel_path=template_rel_path, patch=patch)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(body_text, encoding="utf-8")
    lint_res = json.loads(
        _lint_report_body_impl(
            body_path=str(out_p),
            template_rel_path=template_rel_path,
            triage_summary_path=triage_summary_path,
            ledger_path=ledger_path,
        )
    )
    return json.dumps({"ok": bool(lint_res.get("ok")), "body_path": str(out_p), "lint": lint_res}, indent=2)


VISUAL_SCHEMA = {
    "type": "object",
    "properties": {
        "image_quality": {"type": "string"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "tile_or_image": {"type": "string"},
                    "location": {"type": "string"},
                    "side": {"type": "string", "enum": ["right", "left", "bilateral", "midline", "unknown"]},
                    "description": {"type": "string"},
                    "certainty": {"type": "string", "enum": ["definite", "probable", "possible"]},
                },
                "required": ["location", "description", "certainty"],
            },
        },
        "cannot_assess": {"type": "array", "items": {"type": "string"}},
        "differential": {"type": "array", "items": {"type": "string"}},
        "suggested_next_check": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["image_quality", "findings", "cannot_assess"],
}


@mcp.tool()
def medgemma_visual_consult(
    image_paths: list[str],
    clinical_question: str,
    modality: str = "",
    body_part: str = "",
    allow_textbook_tools: bool = False,
    image_labels: list[str] | None = None,
) -> str:
    """
    Advisory local second look (MedGemma 2) on 1-2 zero-PHI images in %TEMP% or inbox/.
    Best inputs: tight, ungridded Pass-2 ROI crops or ONE 2x2/3x3 sheet. It returns a JSON
    list of POSSIBLE abnormalities only. It can add a finding for the main reader to check;
    it can never clear anatomy as normal (its silence means nothing).
    """
    cfg = _load_config()
    settings = _require_enabled(cfg)
    max_imgs = int(settings.get("max_images_per_call") or 2)
    safe_paths = validate_safe_image_paths(image_paths, max_images=max_imgs)

    vis_settings = dict(settings)
    vis_settings["num_ctx"] = int(settings.get("visual_num_ctx") or 8192)
    client = LocalMedGemmaClient(vis_settings)
    labels = image_labels or [p.name for p in safe_paths]
    system_prompt = (
        "You are a careful radiology second reader. Your only job is to FIND possible abnormalities "
        "in the images you are given, so a senior reader can check them.\n"
        "Rules:\n"
        "1. Look at every tile/region systematically: top-left to bottom-right, edges of the field of view included.\n"
        "2. List anything that might be abnormal, even if subtle. Prefer a false alarm over a miss.\n"
        "3. Give location (organ, lobe/segment or level, and the tile label) and side. Image left is patient right on axial images.\n"
        "4. Never state that anything is normal. If an area is not shown or too poor to judge, put it in cannot_assess.\n"
        "5. Never invent measurements. Only describe what is visible.\n"
        "Answer ONLY with JSON matching the schema."
    )
    user_prompt = (
        f"Modality: {modality or 'unspecified'} | Body part: {body_part or 'unspecified'}\n"
        f"Images (in order): {', '.join(labels)}\n"
        f"Question from the main reader: {clinical_question}"
    )
    tools = LIBRARY_TOOL_SCHEMAS if allow_textbook_tools else []
    if not tools:
        client.response_schema = VISUAL_SCHEMA
    try:
        result = run_tool_loop(
            client=client,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt, "image_paths": [str(p) for p in safe_paths]},
            ],
            tools=tools,
            tool_executor=execute_tool,
            max_turns=int(settings.get("max_tool_turns") or 4),
        )
    except Exception as exc:
        # a timeout must come back as a result, not crash the MCP call
        return json.dumps(
            {"ok": False, "advisory_only": True, "error": f"MedGemma call failed ({type(exc).__name__}: {exc}). Read the crops yourself."},
            indent=2,
        )
    try:
        result["parsed"] = json.loads(result.get("content") or "")
    except (json.JSONDecodeError, TypeError):
        result["parsed"] = None
    result["advisory_only"] = "MedGemma can add findings to check; it can never clear anatomy as normal."
    return json.dumps(result, indent=2)


def _check_qa_grounding(answer: str, passages: list[dict[str, Any]], key_query: str) -> dict[str, Any]:
    """Deterministic check of a MedGemma answer: every quote must exist in a passage, and every key
    term of the query must appear in the quoted text (catches e.g. a part-solid row quoted for a solid
    nodule question). Returns verified + the reasons it failed."""
    import difflib

    def norm(t: str) -> str:
        return re.sub(r"\s+", " ", t.replace("\u2013", "-").replace("\u2014", "-")).strip().lower()

    if "not found in library" in answer.lower():
        return {"verified": False, "grounding": "model reported NOT FOUND IN LIBRARY"}
    quotes = [q for pair in re.findall(r'"([^"]{15,})"|\u201c([^\u201d]{15,})\u201d', answer) for q in pair if q]
    if not quotes:
        return {"verified": False, "grounding": "no quoted sentence in the answer"}
    corpus = [norm(p.get("excerpt") or "") for p in passages]
    unmatched = []
    for q in quotes:
        nq = norm(q).strip(" .")
        found = False
        for c in corpus:
            if nq in c:
                found = True
                break
            m = difflib.SequenceMatcher(None, c, nq, autojunk=False).find_longest_match(0, len(c), 0, len(nq))
            if m.size >= 0.85 * len(nq):
                found = True
                break
        if not found:
            unmatched.append(q[:160])
    generic = {"follow", "follow-up", "findings", "finding", "define", "defines", "criteria", "ct", "mri", "imaging", "features"}
    raw_terms = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]*", key_query)
    try:
        import radiology_books_mcp

        stop = radiology_books_mcp._STOPWORDS
    except Exception:  # pragma: no cover
        stop = set()
    raw_terms = [t for t in raw_terms if t.lower() not in stop and t.lower() not in generic and len(t) >= 3]
    quote_tokens = re.findall(r"[a-z0-9][a-z0-9\-]*", norm(" ".join(quotes)))
    passage_tokens = set(re.findall(r"[a-z0-9][a-z0-9\-]*", " ".join(corpus)))
    missing = []
    for t in raw_terms:
        tl = t.lower()
        if any(tok == tl or tok.startswith(tl) for tok in quote_tokens):
            continue
        # a named scheme (Fleischner, Bosniak...) is often only in the table title: enough if it is in the passage
        if t[:1].isupper() and tl in passage_tokens:
            continue
        missing.append(tl)
    verified = not unmatched and not missing
    out: dict[str, Any] = {"verified": verified}
    if unmatched:
        out["quotes_not_in_passages"] = unmatched
    if missing:
        out["key_terms_missing_from_quotes"] = missing
    if not verified:
        out["grounding"] = "quote(s) not found in the passages or not about the asked item; treat the answer as unverified"
    return out


@mcp.tool()
def medgemma_clinical_qa(
    question: str,
    use_library_tools: bool = True,
    search_query: str = "",
    book_filter: str = "",
) -> str:
    """
    Zero-PHI local clinical / criteria / grading Q&A with MedGemma 2, grounded in the local
    library. Retrieval is deterministic (best 3 book passages, no tool loop) and the model is
    called ONCE, so it stays fast on a laptop. Pass search_query with the textbook terms
    (e.g. "Fleischner solid nodule follow-up") for better hits; book_filter narrows the books.
    Always returns the passages used, even if the model times out, so they can be read directly.
    """
    import time

    cfg = _load_config()
    settings = _require_enabled(cfg)
    client = LocalMedGemmaClient(settings)
    t0 = time.monotonic()

    passages: list[dict[str, Any]] = []
    retrieval_error = ""
    if use_library_tools:
        try:
            import radiology_books_mcp

            passages = radiology_books_mcp.retrieve_passages(search_query or question, book_filter=book_filter, max_pages=3)
        except Exception as exc:  # pragma: no cover
            retrieval_error = f"{type(exc).__name__}: {exc}"

    if passages:
        blocks = []
        for i, p in enumerate(passages, 1):
            pr = f", printed p.{p['printed_page']}" if p.get("printed_page") else ""
            blocks.append(f"[{i}] {p['book']} - PDF p.{p['pdf_page']}{pr}\n{p['excerpt']}")
        context = "LIBRARY EXCERPTS:\n\n" + "\n\n".join(blocks)
    else:
        context = "LIBRARY EXCERPTS: none found."

    system_prompt = (
        "You are a zero-PHI radiology reference assistant. Use the library excerpts given.\n"
        "Answer in this order: (1) the answer in 1-3 lines; (2) the exact sentence(s) or table row(s) you relied on, "
        "copied word for word in double quotes, each followed by its label like [1]; (3) if the excerpts do not contain "
        "the answer, write 'NOT FOUND IN LIBRARY' and then answer from general knowledge, marking that part [unverified].\n"
        "Only quote text about exactly the same thing the question asks (same lesion type, e.g. solid vs part-solid vs "
        "ground-glass; same size range; same risk group; same modality). A row about a neighbouring category is NOT an "
        "answer: write NOT FOUND IN LIBRARY instead.\n"
        "Never invent quotes, page numbers or book names."
    )
    result: dict[str, Any] = {
        "passages": passages,
        "retrieval_error": retrieval_error,
        "advisory_only": True,
    }
    try:
        resp = client.chat(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"{context}\n\nQUESTION: {question}"},
            ],
            tools=None,
        )
        result["content"] = (resp.content or "").strip()
        result["model"] = resp.model
        result["ok"] = bool(result["content"])
        result.update(_check_qa_grounding(result["content"], passages, search_query or question))
        if not result.get("verified"):
            result["content"] = "[UNVERIFIED - read the passages before using this]\n" + result["content"]
    except Exception as exc:
        result["ok"] = False
        result["error"] = (
            f"MedGemma call failed ({type(exc).__name__}: {exc}). The library passages above are still valid: "
            "read them (or read_book_pages on those PDF pages) instead."
        )
    result["seconds"] = round(time.monotonic() - t0, 1)
    return json.dumps(result, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Learning loop (zero-PHI; no MedGemma needed, so not gated on local_medgemma.enabled)
# ---------------------------------------------------------------------------

def _learner():
    import contextlib
    import sys

    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    with contextlib.redirect_stdout(sys.stderr):
        import learn_from_reports  # type: ignore
    return learn_from_reports


@mcp.tool()
def learning_catch_up() -> str:
    """
    Run at the START of every reporting task (0 LLM tokens). Diffs every exported draft
    against the radiologist's edited/signed version (drafts folder edited in place, or the same
    file name dropped into C:/Reporting/finals), logs misses / overcalls / false normals /
    side-level swaps into knowledge/lessons.jsonl, rebuilds knowledge/LESSONS.md and returns
    the lessons summary plus any mistakes repeated >= 3 times that must be promoted into
    skills/templates (see the report-learning-loop skill).
    """
    L = _learner()
    res = L.sweep()
    res["promote_candidates"] = L.promote_candidates()
    res["lessons_md_path"] = str(L.LESSONS_MD)
    try:
        res["lessons_md"] = L.LESSONS_MD.read_text(encoding="utf-8")[:6000]
    except OSError:
        res["lessons_md"] = ""
    return json.dumps(res, indent=2, ensure_ascii=False)


@mcp.tool()
def learning_add_lesson(modality: str, region: str, kind: str, text: str, evidence: str = "") -> str:
    """
    Record one lesson by hand (0 LLM tokens). kind: miss | overcall | false_normal |
    laterality_level | phrasing | self_flag | process. Text must contain NO patient
    identifiers (no names, UHID, dates of birth) - describe the error pattern only,
    e.g. "C4-5 canal narrowing missed; spine normal line kept".
    """
    L = _learner()
    if kind not in ("miss", "overcall", "false_normal", "laterality_level", "phrasing", "self_flag", "process"):
        return json.dumps({"ok": False, "error": f"unknown kind {kind!r}"})
    rec = L.add_lesson(modality, region, kind, text, evidence, source="agy")
    L.rebuild_lessons_md()
    return json.dumps({"ok": True, "lesson": rec}, ensure_ascii=False)


@mcp.tool()
def learning_mark_promoted(modality: str, region: str, anatomy: str, kind: str) -> str:
    """
    After a repeated mistake has been written into a skill/template/rule (with a
    knowledge/CHANGELOG.md entry), mark those lessons promoted so they stop being listed.
    """
    L = _learner()
    lessons = L._load_lessons()
    n = 0
    for l in lessons:
        if (l.get("modality") == modality.upper() and l.get("region") == region.lower()
                and l.get("kind") == kind and anatomy in (l.get("anatomy") or ["general"])):
            l["promoted"] = L._now()
            n += 1
    L.LESSONS_JSONL.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lessons), encoding="utf-8")
    L.rebuild_lessons_md()
    return json.dumps({"ok": True, "marked": n})


if __name__ == "__main__":
    mcp.run(transport="stdio")
