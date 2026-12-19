# Local Radiology AI Suite

A **zero-PHI, local-first radiology AI workflow suite** combining FastMCP servers, local MedGemma 2 inference (via Ollama), read-only RadiAnt DICOM indexing, multi-modality triage and `.docx` report generation, closed-loop QA diffing, and 17 domain-specific clinical agent skills.

Designed to run **100% locally** with zero cloud LLM dependencies and zero Protected Health Information (PHI) ever leaving your machine.

## Architecture

```mermaid
flowchart LR
    A["Local DICOM Storage (Read-Only)"] --> B["radiant_index.py (SQLite Zero-PHI Queue)"]
    B --> C["dicom_triage.py (Slabs, Contact Sheets, MPR, Masking)"]
    C --> D["medgemma_mcp.py (Local MedGemma 2 via Ollama)"]
    E["Local Medical Textbooks (PDF)"] --> F["radiology_books_mcp.py (PyMuPDF + SQLite FTS5)"]
    F --> D
    G["17 Clinical Skills + Markdown Templates"] --> D
    D --> H["export_report.py (Print-Ready A4 DOCX)"]
    H --> I["Attending Finalized DOCX"]
    I --> J["diff_final_report.py + learn_from_reports.py (Zero-PHI QA Loop)"]
    J --> G
```

## What's Inside

### 1. Local MCP Servers (`mcp_servers/`)
- **`radiology_books_mcp.py`** — PyMuPDF-backed FastMCP server that incrementally indexes local medical textbooks into SQLite FTS5 for instant table-of-contents lookup and full-text citation search.
- **`medgemma_mcp.py`** — Local MedGemma 2 FastMCP server for zero-PHI radiology workflow sorting, Pass-2 prep/linting, and tight-ROI clinical co-piloting.
- **`medgemma_local_tools.py`** — Zero-PHI local tool registry for MedGemma 2 native tool calling (reusing `dicom_triage.py` allowlist-only DICOM inspection).
- **`medgemma_client.py`** — Local HTTP client targeting Ollama (`/api/chat`) with an optional localhost OpenAI-compatible server fallback (e.g., llama.cpp / LM Studio).

### 2. DICOM Triage, Automation & QA Pipeline (`scripts/`)
- **`dicom_triage.py`** — Allowlist-only, zero-PHI DICOM triage engine supporting USG, MRI, CT, and CR/DX: paginated contact sheets, contiguous CT slabs, auto sagittal/coronal MPR, MinIP/MIP, and radiograph collimation masking (`--mask-top-px`).
- **`radiant_index.py`** — Strictly read-only RadiAnt DICOM storage indexer, multi-region study splitter, and local case matcher backed by SQLite.
- **`hourly_radiant_check.py`** — Lockfile-guarded polling script for stable queued studies, temporary directory hygiene, and local workflow dispatch.
- **`export_report.py`** — Converts structured zero-PHI Markdown reports into print-ready multi-page A4 `.docx` documents with clinical bolding conventions and intact impression/signature pagination.
- **`diff_final_report.py`** — Zero-PHI QA utility that diffs AI-generated provisional `.docx` drafts against finalized attending `.docx` reports.
- **`learn_from_reports.py`** — Closed-loop self-improvement engine that aggregates anonymized discrepancy patterns into `knowledge/LESSONS.md`.
- **`test_medgemma_mcp.py`** — Automated offline (and optional `--live`) test suite using synthetic data.

### 3. Clinical Agent Skills, Rules & Templates (`skills/`, `rules/`, `templates/`)
- **7 Modality & Regional Screening Skills:** `ct-regional-screening`, `mri-neuro-screening`, `mri-spine-screening`, `mri-msk-screening`, `mri-body-pelvis-screening`, `usg-regional-screening`, `xray-regional-screening` (with regional reference sheets).
- **5 DICOM & Local-AI Workflow Skills:** `key-slice-triage`, `medgemma-local-copilot`, `pydicom`, `radiant-dicom-matcher`, `radiology-orchestrator`.
- **5 Reporting, QA & Reference Skills:** `structured-reporting`, `report-quality-review`, `report-learning-loop`, `reference-lookup`, `radiopaedia-browser`.
- **Structured Templates:** Zero-PHI CT and MRI Markdown reporting templates (`templates/ct/`, `templates/mri/`).

## Zero-PHI & Local-First Guarantees
1. **Strict DICOM tag allowlist:** Only non-identifying technical metadata (modality, series description, slice geometry, windowing) is exposed to triage and model tools.
2. **Read-only on source archives:** Source DICOM directories are never modified, renamed, or locked.
3. **Zero cloud dependencies:** All inference runs locally via Ollama (`medgemma2:e4b` / `medgemma2`) or a localhost server (`127.0.0.1`).
4. **Strict `.gitignore`:** Patient folders (`inbox/`, `drafts/`, `finals/`), clinician profiles (`doctors/`), SQLite indexes (`*.db`), DICOMs (`*.dcm`), and copyrighted textbooks (`library/`) are excluded from version control.

## Quick Start

```bash
# 1. Clone the repository and create a virtual environment
git clone <YOUR_REPO_URL>
cd local-radiology-ai-suite
python -m venv .venv
.venv\Scripts\activate   # or: source .venv/bin/activate

# 2. Install local-only dependencies
pip install -r requirements.txt

# 3. Configure local paths (never commit config/machine.json)
cp config/machine.example.json config/machine.json
cp config/mcp_config.example.json config/mcp_config.json

# 4. Pull local MedGemma via Ollama
ollama pull medgemma2:e4b

# 5. Run offline synthetic tests
python scripts/test_medgemma_mcp.py
```

See [`docs/LOCAL_MEDGEMMA_GUIDE.md`](docs/LOCAL_MEDGEMMA_GUIDE.md) for full local setup and MCP server registration details.

## Disclaimer
This repository is a local workflow and drafting aid for educational and engineering demonstration purposes. It is not a certified medical device, does not autonomously diagnose disease, and all clinical reports require independent review and sign-off by a qualified radiologist.

## License
MIT License — see [`LICENSE`](LICENSE).
