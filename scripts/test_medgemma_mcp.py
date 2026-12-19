"""Automated offline and optional --live tests for medgemma-local MCP & laptop configs."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
MCP_DIR = REPO_ROOT / "mcp_servers"
SCRIPTS_DIR = REPO_ROOT / "scripts"

for _p in (str(MCP_DIR), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import export_report  # noqa: E402
import medgemma_client  # noqa: E402
import medgemma_local_tools  # noqa: E402
import medgemma_mcp  # noqa: E402
import radiology_books_mcp  # noqa: E402


class _MockBackendState:
    def __init__(self) -> None:
        self.ollama_calls: list[dict] = []
        self.openai_calls: list[dict] = []


def _make_mock_handler(state: _MockBackendState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:  # noqa: A003
            return

        def _send_json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/api/tags":
                self._send_json(200, {"models": [{"name": "medgemma2:e4b"}]})
                return
            if self.path == "/v1/models":
                self._send_json(200, {"data": [{"id": "medgemma2:e4b"}]})
                return
            self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8")
            data = json.loads(raw)

            if self.path == "/api/chat":
                state.ollama_calls.append(data)
                if len(state.ollama_calls) == 1:
                    self._send_json(
                        200,
                        {
                            "model": "medgemma2:e4b",
                            "message": {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [
                                    {
                                        "function": {
                                            "name": "list_report_templates",
                                            "arguments": {"modality": "mri"},
                                        }
                                    }
                                ],
                            },
                        },
                    )
                else:
                    self._send_json(
                        200,
                        {
                            "model": "medgemma2:e4b",
                            "message": {
                                "role": "assistant",
                                "content": json.dumps({"status": "ok", "routed_modality": "MRI"}),
                            },
                        },
                    )
                return

            if self.path == "/v1/chat/completions":
                state.openai_calls.append(data)
                if len(state.openai_calls) == 1:
                    self._send_json(
                        200,
                        {
                            "model": "medgemma2:e4b",
                            "choices": [
                                {
                                    "message": {
                                        "role": "assistant",
                                        "content": "",
                                        "tool_calls": [
                                            {
                                                "id": "call_1",
                                                "type": "function",
                                                "function": {
                                                    "name": "evaluate_clinical_gates",
                                                    "arguments": json.dumps(
                                                        {
                                                            "clinical_history": "ptosis",
                                                            "modality": "MRI",
                                                            "body_part": "BRAIN",
                                                            "series_descriptions": ["3D TOF COW"],
                                                        }
                                                    ),
                                                },
                                            }
                                        ],
                                    }
                                }
                            ],
                        },
                    )
                else:
                    self._send_json(
                        200,
                        {
                            "model": "medgemma2:e4b",
                            "choices": [
                                {
                                    "message": {
                                        "role": "assistant",
                                        "content": "Consult complete with FOV and Prove-Normal gate verified.",
                                    }
                                }
                            ],
                        },
                    )
                return

            self._send_json(404, {"error": "unknown endpoint"})

    return Handler


class MedGemmaLocalTests(unittest.TestCase):
    def test_laptop_example_configs_are_account_agnostic(self) -> None:
        raw = (REPO_ROOT / "config" / "machine.laptop.example.json").read_text(encoding="utf-8")
        self.assertNotIn("C:\\\\Users\\\\HP", raw)
        self.assertNotIn("bharatvyas4u41", raw)
        cfg = json.loads(raw)
        self.assertEqual(cfg["machine_role"], "personal_laptop")
        self.assertFalse(cfg["hourly_check_enabled"])
        self.assertFalse(cfg["startup_launch_enabled"])
        self.assertFalse(cfg["reporting"]["auto_publish_high_confidence"])
        self.assertTrue(cfg["reporting"]["require_user_publish_instruction"])
        self.assertEqual(cfg["reporting"]["email_recipient"], "")
        self.assertIn("local_user", cfg["paths"]["radiant_storage_dir"].lower())
        self.assertTrue(cfg["paths"]["default_doctor_profile"].endswith("dr_sample.json"))
        self.assertTrue(cfg["local_medgemma"]["enabled"])

        mcp_raw = (REPO_ROOT / "config" / "mcp_config.laptop.example.json").read_text(encoding="utf-8")
        mcp_cfg = json.loads(mcp_raw)
        self.assertIn("radiology-books", mcp_cfg["mcpServers"])
        self.assertIn("medgemma-local", mcp_cfg["mcpServers"])

    def test_export_report_doctor_resolution_from_machine_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_file = Path(td) / "machine.json"
            cfg_file.write_text(
                json.dumps({"paths": {"default_doctor_profile": str(REPO_ROOT / "doctors" / "dr_sample.json")}}),
                encoding="utf-8",
            )
            resolved = export_report.resolve_default_doctor_path(cfg_file)
            self.assertEqual(resolved.name, "dr_sample.json")

        # Clinic PC live machine.json must remain intact and resolve Clinic doctor
        clinic_resolved = export_report.resolve_default_doctor_path()
        self.assertEqual(clinic_resolved.name, "dr_sample.json")

    def test_local_tools_templates_gates_and_security(self) -> None:
        tpl_res = json.loads(medgemma_local_tools.list_report_templates("mri"))
        self.assertGreater(tpl_res["count"], 5)
        self.assertIn("mri/mri_brain_plain.md", tpl_res["templates"])

        traversal = json.loads(medgemma_local_tools.read_report_template("../config/machine.json"))
        self.assertIn("error", traversal)

        gates = json.loads(
            medgemma_local_tools.evaluate_clinical_gates(
                clinical_history="Right 3rd nerve palsy with ptosis",
                modality="MRI",
                body_part="BRAIN",
                series_descriptions=["AXIAL DWI", "3D TOF COW"],
            )
        )
        self.assertTrue(gates["symptomatic_flag"])
        self.assertTrue(gates["active_prove_normal_required"])
        self.assertTrue(gates["mandatory_pass2_protocol"])
        self.assertTrue(any("V1-V3" in w for w in gates["fov_warnings"]))

        with self.assertRaises(ValueError):
            medgemma_local_tools.validate_safe_image_paths([str(REPO_ROOT / "config" / "machine.json")])

    def test_two_folder_library_indexing_and_filtering(self) -> None:
        orig_books_dir = radiology_books_mcp.BOOKS_DIR
        orig_db_path = radiology_books_mcp.DB_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                lib_root = Path(td) / "library"
                rad_dir = lib_root / "radiology books"
                med_dir = lib_root / "reference medical text"
                rad_dir.mkdir(parents=True)
                med_dir.mkdir(parents=True)
                (rad_dir / "rad_guide.md").write_text(
                    "# Bosniak Cyst Classification\nBosniak IIF cyst requires follow-up MRI or CT.\n",
                    encoding="utf-8",
                )
                (med_dir / "med_ref.md").write_text(
                    "# Renal Cell Carcinoma Management\nPartial nephrectomy is preferred for T1a tumors.\n",
                    encoding="utf-8",
                )

                radiology_books_mcp.BOOKS_DIR = lib_root
                radiology_books_mcp.DB_PATH = Path(td) / "library_index.db"

                summary = radiology_books_mcp.reindex_library()
                self.assertIn("Newly indexed: 2", summary)

                all_books = medgemma_local_tools.list_library_books()
                self.assertIn("[radiology books] rad_guide.md", all_books)
                self.assertIn("[reference medical text] med_ref.md", all_books)

                only_med = medgemma_local_tools.list_library_books("reference medical text")
                self.assertIn("med_ref.md", only_med)
                self.assertNotIn("rad_guide.md", only_med)

                rad_hits = medgemma_local_tools.search_textbook_pages("Bosniak", book_filter="radiology books")
                self.assertIn("rad_guide.md", rad_hits)
                med_miss = medgemma_local_tools.search_textbook_pages("Bosniak", book_filter="reference medical text")
                self.assertIn("No full-text matches", med_miss)

                idx_hits = medgemma_local_tools.search_textbook_indexes("Nephrectomy", book_filter="reference medical text")
                self.assertIn("No TOC/Index matches", idx_hits)
                idx_rad = medgemma_local_tools.search_textbook_indexes("Bosniak 2019 IIF III criteria", book_filter="radiology books")
                self.assertIn("rad_guide.md", idx_rad)

                page_txt = medgemma_local_tools.read_textbook_pages("med_ref.md", 1, 1)
                self.assertIn("Partial nephrectomy", page_txt)

                empty_cat = radiology_books_mcp.list_library_books("nonexistent_category_xyz")
                self.assertIn("No indexed books matching", empty_cat)
        finally:
            radiology_books_mcp.BOOKS_DIR = orig_books_dir
            radiology_books_mcp.DB_PATH = orig_db_path

    def test_fastmcp_registers_expected_tools(self) -> None:
        tool_names = {t.name for t in medgemma_mcp.mcp._tool_manager.list_tools()}
        self.assertEqual(
            tool_names,
            {
                "medgemma_health_check",
                "local_batch_prepare",
                "local_pass2_and_lint",
                "local_assemble_from_patch",
                "medgemma_visual_consult",
                "medgemma_clinical_qa",
                "local_export_and_audit",
                "learning_catch_up",
                "learning_add_lesson",
                "learning_mark_promoted",
            },
        )

    def test_json_slot_patch_assembler_and_body_linter(self) -> None:
        patch = {
            "study_title": "MRI SCAN OF BRAIN (WITHOUT CONTRAST)",
            "confidence": "Moderate",
            "abnormal_findings": [
                {
                    "replace_line_contains": "normal signal intensity",
                    "replacement": "Small chronic lacunar infarct in left corona radiata S2#5.",
                }
            ],
            "impression_points": [
                {"text": "Chronic lacunar infarct in left corona radiata.", "abnormal": True},
                {"text": "No acute infarct or intracranial hemorrhage.", "abnormal": False},
            ],
        }
        body = medgemma_local_tools.assemble_report_from_patch("mri/mri_brain_plain.md", patch)
        self.assertIn("**Small chronic lacunar infarct in left corona radiata.**", body)
        self.assertNotIn("S2#5", body)
        self.assertIn("The cerebellum and brainstem are unremarkable.", body)
        self.assertIn("1. **Chronic lacunar infarct in left corona radiata.**", body)
        self.assertIn("2. No acute infarct or intracranial hemorrhage.", body)

        with tempfile.TemporaryDirectory() as td:
            bp = Path(td) / "body.md"
            bp.write_text(body, encoding="utf-8")
            lint_ok = json.loads(
                medgemma_local_tools.lint_report_body(
                    body_path=str(bp),
                    template_rel_path="mri/mri_brain_plain.md",
                )
            )
            self.assertTrue(lint_ok["ok"])

            # Verify FOV violation & leaked slice tag detection
            ts_path = Path(td) / "triage_summary.json"
            ts_path.write_text(
                json.dumps({"diagnostic_series": [{"series_number": 4, "series_description": "3D TOF COW", "protocol_name": "MRA COW"}]}),
                encoding="utf-8",
            )
            bp.write_text(body + "\nRight cervical V1-V3 hypoplasia noted S4#12.\n", encoding="utf-8")
            lint_bad = json.loads(
                medgemma_local_tools.lint_report_body(
                    body_path=str(bp),
                    template_rel_path="mri/mri_brain_plain.md",
                    triage_summary_path=str(ts_path),
                )
            )
            self.assertFalse(lint_bad["ok"])
            self.assertTrue(any("S#" in e for e in lint_bad["errors"]))
            self.assertTrue(any("Hard Acquired-FOV" in e for e in lint_bad["errors"]))

            orig_load = medgemma_mcp._load_config
            try:
                medgemma_mcp._load_config = lambda: {"local_medgemma": {"enabled": True}}
                out_bp = Path(td) / "assembled_body.md"
                mcp_res = json.loads(
                    medgemma_mcp.local_assemble_from_patch(
                        template_rel_path="mri/mri_brain_plain.md",
                        patch=patch,
                        out_body_path=str(out_bp),
                    )
                )
                self.assertTrue(mcp_res["ok"])
                self.assertTrue(out_bp.is_file())
            finally:
                medgemma_mcp._load_config = orig_load

    def test_empty_model_synthesis_falls_back_to_tool_summary(self) -> None:
        class AlwaysEmptyClient(medgemma_client.LocalMedGemmaClient):
            def __init__(self) -> None:
                super().__init__({"provider": "ollama"})
                self.n = 0

            def chat(self, messages, tools=None):
                self.n += 1
                if self.n == 1:
                    return medgemma_client.NormalizedResponse(
                        content="",
                        tool_calls=[
                            medgemma_client.NormalizedToolCall(
                                id="c1", name="list_report_templates", arguments={"modality": "mri"}
                            )
                        ],
                        model="medgemma2:e4b",
                    )
                return medgemma_client.NormalizedResponse(content="", tool_calls=[], model="medgemma2:e4b")

        res = medgemma_client.run_tool_loop(
            client=AlwaysEmptyClient(),
            messages=[{"role": "user", "content": "List MRI templates"}],
            tools=medgemma_local_tools.TRIAGE_TOOL_SCHEMAS,
            tool_executor=medgemma_local_tools.execute_tool,
            max_turns=3,
        )
        self.assertTrue(res["fallback_synthesis"])
        self.assertIn("list_report_templates", res["content"])

    def test_visual_consult_roi_mock(self) -> None:
        class FakeVisualHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args) -> None:  # noqa: A003
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                payload = {
                    "model": "medgemma2:e4b",
                    "message": {
                        "role": "assistant",
                        "content": "Right cavernous sinus asymmetric thickening vs normal left side.",
                    },
                }
                b = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeVisualHandler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        orig_load = medgemma_mcp._load_config
        out_dir = Path(tempfile.gettempdir()) / "agy_test_visual_consult"
        out_dir.mkdir(parents=True, exist_ok=True)
        img_tmp = out_dir / "roi_clean.png"
        try:
            Image.new("RGB", (64, 64), color=(100, 100, 100)).save(img_tmp)
            medgemma_mcp._load_config = lambda: {
                "machine_role": "personal_laptop",
                "local_medgemma": {
                    "enabled": True,
                    "provider": "ollama",
                    "ollama_base_url": f"http://127.0.0.1:{port}",
                    "model": "medgemma2:e4b",
                    "think": False,
                },
            }
            res = json.loads(
                medgemma_mcp.medgemma_visual_consult(
                    image_paths=[str(img_tmp)],
                    clinical_question="Compare right vs left cavernous sinus.",
                    modality="MRI",
                    body_part="BRAIN",
                    allow_textbook_tools=False,
                )
            )
            self.assertIn("cavernous sinus", res["content"].lower())
        finally:
            medgemma_mcp._load_config = orig_load
            server.shutdown()
            server.server_close()
            if img_tmp.exists():
                img_tmp.unlink()
            if out_dir.exists():
                out_dir.rmdir()

    def test_detect_scan_slots_and_audit_completeness(self) -> None:
        brain_wss = {
            "diagnostic_series": [
                {"series_description": "AX FLAIR BRAIN", "protocol_name": "BRAIN", "body_part_examined": "BRAIN"},
                {"series_description": "SAG T2 WSS", "protocol_name": "WSS", "body_part_examined": "SPINE"},
            ]
        }
        self.assertEqual(medgemma_local_tools._detect_scan_slots(brain_wss), ["brain", "wss"])

        lumbar_only = {
            "diagnostic_series": [
                {"series_description": "SAG T2W_TSE LUMBAR", "protocol_name": "L-SPINE", "body_part_examined": "LSPINE"},
            ]
        }
        self.assertEqual(medgemma_local_tools._detect_scan_slots(lumbar_only), ["lumbar"])

        with tempfile.TemporaryDirectory() as td:
            mpath = Path(td) / "batch_manifest.json"
            mpath.write_text(
                json.dumps(
                    {
                        "studies": [
                            {"slug": "01_Case_A", "patient_json_path": "", "scan_slots": ["brain"]},
                            {"slug": "02_Case_B", "patient_json_path": "", "scan_slots": ["brain", "wss"]},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            bp = Path(td) / "body.md"
            bp.write_text("# MRI BRAIN\nTECHNIQUE:\nPlain\nFINDINGS:\nNormal.\nIMPRESSION:\n1. Normal.\n", encoding="utf-8")
            audit_incomplete = json.loads(
                medgemma_local_tools.local_export_and_audit(
                    batch_manifest_path=str(mpath),
                    exports=[{"slug": "01_Case_A", "study_title": "MRI BRAIN (PLAIN)", "body_path": str(bp)}],
                    out_dir=td,
                )
            )
            self.assertFalse(audit_incomplete["ok"])
            self.assertEqual(audit_incomplete["missing_slugs"], ["02_Case_B"])

    def test_ollama_and_openai_compat_tool_calling_loops(self) -> None:
        state = _MockBackendState()
        server = ThreadingHTTPServer(("127.0.0.1", 0), _make_mock_handler(state))
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        tmp_img = Path(tempfile.gettempdir()) / "agy_test_medgemma_sheet.png"
        try:
            Image.new("RGB", (64, 64), color=(128, 128, 128)).save(tmp_img)

            # 1. Ollama provider test
            oll_client = medgemma_client.LocalMedGemmaClient(
                {
                    "provider": "ollama",
                    "ollama_base_url": f"http://127.0.0.1:{port}",
                    "model": "medgemma2:e4b",
                }
            )
            health = oll_client.check_health()
            self.assertTrue(health["ok"])
            self.assertTrue(health["model_present"])

            oll_res = medgemma_client.run_tool_loop(
                client=oll_client,
                messages=[{"role": "user", "content": "List MRI templates"}],
                tools=medgemma_local_tools.TRIAGE_TOOL_SCHEMAS,
                tool_executor=medgemma_local_tools.execute_tool,
                max_turns=4,
            )
            self.assertEqual(len(oll_res["tool_trace"]), 1)
            self.assertEqual(oll_res["tool_trace"][0]["tool"], "list_report_templates")
            self.assertTrue(oll_res["tool_trace"][0]["ok"])
            self.assertIn("MRI", oll_res["content"])
            self.assertEqual(state.ollama_calls[0]["options"]["num_ctx"], 6144)

            # 1b. Duplicate call guard + empty-content synthesis fallback test
            exec_counts = {"n": 0}

            def counting_exec(name: str, args: dict) -> str:
                exec_counts["n"] += 1
                return medgemma_local_tools.execute_tool(name, args)

            class EmptyThenSynthClient(medgemma_client.LocalMedGemmaClient):
                def __init__(self) -> None:
                    super().__init__({"provider": "ollama"})
                    self.step = 0

                def chat(self, messages, tools=None):
                    self.step += 1
                    if self.step <= 2:
                        return medgemma_client.NormalizedResponse(
                            content="",
                            tool_calls=[
                                medgemma_client.NormalizedToolCall(
                                    id=f"c{self.step}",
                                    name="list_report_templates",
                                    arguments={"modality": "ct"},
                                )
                            ],
                            model="medgemma2:e4b",
                        )
                    if self.step == 3:
                        return medgemma_client.NormalizedResponse(content="", tool_calls=[], model="medgemma2:e4b")
                    return medgemma_client.NormalizedResponse(
                        content="Synthesized CT template answer.", tool_calls=[], model="medgemma2:e4b"
                    )

            synth_res = medgemma_client.run_tool_loop(
                client=EmptyThenSynthClient(),
                messages=[{"role": "user", "content": "Check CT templates"}],
                tools=medgemma_local_tools.TRIAGE_TOOL_SCHEMAS,
                tool_executor=counting_exec,
                max_turns=4,
            )
            self.assertEqual(exec_counts["n"], 1)
            self.assertEqual(len(synth_res["tool_trace"]), 2)
            self.assertIn("Duplicate tool call skipped", synth_res["tool_trace"][1]["output_preview"])
            self.assertEqual(synth_res["content"], "Synthesized CT template answer.")

            # 2. local-compatible multimodal + tool-calling test
            safe_imgs = medgemma_local_tools.validate_safe_image_paths([str(tmp_img)])
            oai_client = medgemma_client.LocalMedGemmaClient(
                {
                    "provider": "local_compat",
                    "local_compat_base_url": f"http://127.0.0.1:{port}/v1",
                    "model": "medgemma2:e4b",
                }
            )
            oai_health = oai_client.check_health()
            self.assertTrue(oai_health["ok"])

            oai_res = medgemma_client.run_tool_loop(
                client=oai_client,
                messages=[
                    {
                        "role": "user",
                        "content": "Check clinical gates for this image.",
                        "image_paths": [str(p) for p in safe_imgs],
                    }
                ],
                tools=medgemma_local_tools.TRIAGE_TOOL_SCHEMAS,
                tool_executor=medgemma_local_tools.execute_tool,
                max_turns=4,
            )
            self.assertEqual(len(oai_res["tool_trace"]), 1)
            self.assertEqual(oai_res["tool_trace"][0]["tool"], "evaluate_clinical_gates")
            self.assertIn("Prove-Normal", oai_res["content"])
            # Verify multimodal image_url was serialized in first Local-Compat request
            first_user_msg = state.openai_calls[0]["messages"][0]
            self.assertIsInstance(first_user_msg["content"], list)
            self.assertEqual(first_user_msg["content"][1]["type"], "image_url")
        finally:
            server.shutdown()
            server.server_close()
            if tmp_img.exists():
                tmp_img.unlink()

    def test_dicom_triage_pacs_helpers(self) -> None:
        import numpy as np
        import dicom_triage

        # Brain CT auto-windows must include both subdural and stroke
        head_wins = dicom_triage._select_ct_windows("auto", "BRAIN", "NCCT HEAD")
        self.assertIn("subdural", head_wins)
        self.assertIn("stroke", head_wins)

        # 3D LPS coordinate round-trip projection math
        item = {
            "ipp": [-100.0, -120.0, 40.0],
            "iop": [1.0, 0.0, 0.0, 0.0, 1.0, 0.0],
            "normal": np.array([0.0, 0.0, 1.0], dtype=np.float64),
            "pixel_spacing": [0.5, 0.5],
            "rows": 256,
            "cols": 256,
        }
        lps = dicom_triage._compute_lps_point(item, 0.5, 0.25)
        self.assertIsNotNone(lps)
        proj = dicom_triage._project_lps_to_pixel(item, lps)
        self.assertIsNotNone(proj)
        u_px, v_px, dist_mm = proj
        self.assertAlmostEqual(u_px, 128.0, places=3)
        self.assertAlmostEqual(v_px, 64.0, places=3)
        self.assertAlmostEqual(dist_mm, 0.0, places=4)

    def test_diff_final_report_zero_phi(self) -> None:
        from docx import Document
        import diff_final_report

        with tempfile.TemporaryDirectory() as td:
            draft_p = Path(td) / "draft.docx"
            final_p = Path(td) / "final.docx"
            log_p = Path(td) / "discrepancy_log.jsonl"

            d1 = Document()
            t1 = d1.add_table(rows=1, cols=2)
            t1.cell(0, 0).text = "PATIENT NAME: SECRET_PHI_NAME"
            t1.cell(0, 1).text = "UHID: 999888777"
            d1.add_paragraph("FINDINGS:")
            d1.add_paragraph("No acute infarct seen.")
            d1.add_paragraph("IMPRESSION:")
            d1.add_paragraph("1. Normal MRI brain.")
            d1.save(str(draft_p))

            d2 = Document()
            t2 = d2.add_table(rows=1, cols=2)
            t2.cell(0, 0).text = "PATIENT NAME: SECRET_PHI_NAME"
            t2.cell(0, 1).text = "UHID: 999888777"
            d2.add_paragraph("FINDINGS:")
            d2.add_paragraph("Tiny acute lacunar infarct in left corona radiata.")
            d2.add_paragraph("IMPRESSION:")
            d2.add_paragraph("1. Acute lacunar infarct in left corona radiata.")
            d2.save(str(final_p))

            draft_lines = diff_final_report.extract_clinical_sections(draft_p)
            final_lines = diff_final_report.extract_clinical_sections(final_p)
            joined = " ".join(draft_lines + final_lines)
            self.assertNotIn("SECRET_PHI_NAME", joined)
            self.assertNotIn("999888777", joined)

            diff_res = diff_final_report.compute_clinical_diff(draft_lines, final_lines)
            self.assertTrue(diff_res["changed"])
            self.assertTrue(any("lacunar infarct" in x for x in diff_res["added_in_final"]))

            diff_final_report.append_log_entry(
                log_path=log_p,
                modality="MRI",
                region="brain",
                category="miss_fn",
                diff_result=diff_res,
                notes="tiny DWI lacune",
            )
            summary = diff_final_report.summarize_log(log_p)
            self.assertEqual(summary["total_entries"], 1)
            self.assertEqual(summary["by_category"].get("miss_fn"), 1)


def run_live_smoke() -> int:
    print("=== LIVE CHECK: medgemma_health_check ===")
    health_raw = medgemma_mcp.medgemma_health_check()
    print(health_raw)
    health = json.loads(health_raw)
    if not health.get("backend", {}).get("ok"):
        print("Live backend unreachable. Start Ollama or check local_medgemma in config/machine.json.")
        return 1
    if not health.get("backend", {}).get("model_present"):
        print("Configured MedGemma 2 model not found. Run: ollama pull medgemma2:e4b")
        return 1

    print("\n=== LIVE CHECK: medgemma_clinical_qa (with library tool calling) ===")
    qa_raw = medgemma_mcp.medgemma_clinical_qa(
        "Summarize Bosniak 2019 cystic renal mass categories concisely.",
        use_library_tools=True,
    )
    print(qa_raw)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Test medgemma-local MCP server and laptop configuration.")
    parser.add_argument("--live", action="store_true", help="Run live smoke test against local Ollama/MedGemma 2.")
    args, remaining = parser.parse_known_args()

    if args.live:
        return run_live_smoke()

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(MedGemmaLocalTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
