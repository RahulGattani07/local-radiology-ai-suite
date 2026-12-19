# Step-by-Step Guide: Running `<REPORTING_ROOT>` + Local MedGemma 2 on a Local Workstation

This guide is pre-configured for your personal laptop setup:
- **Windows User**: `local_user` (`/path/to/user\`)
- **Drive Letters**: Same (`<REPORTING_ROOT>` and `<DICOM_ARCHIVE_DIR>`)
- **Doctor Profile**: Dr. Attending Radiologist (`<REPORTING_ROOT>\doctors\dr_sample.json`)
- **Email Recipient**: Not required (`email_recipient: ""`, `auto_publish_high_confidence: false`, `require_user_publish_instruction: true`)
- **Local Model**: MedGemma 2 (`medgemma2:e4b` via Ollama, with optional `local_compat` batch-file fallback)

---

## Part 1 — Download the Update Bundle from Google Drive

From the shared Google Drive folder **`local_user mri dicom`**, download:
1. `Reporting_Laptop_MedGemma_Update.zip` (contains `.agents/`, `mcp_servers/`, `scripts/`, `templates/`, `doctors/`, `config/`, and `LAPTOP_MEDGEMMA_GUIDE.md` — **no** Clinic PC `state/`, `drafts/`, `.venv/`, or `library_index.db`)
2. `SETUP_ON_LAPTOP.ps1` (also inside `scripts\` inside the ZIP)

> Your existing `<REPORTING_ROOT>\library\` folder on the laptop (including your `radiology books\` and `reference medical text\` subfolders) is preserved untouched. `reindex_library()` indexes both subfolders recursively and tags results so MedGemma 2 and Local Agent can filter by `radiology books` or `reference medical text`.

---

## Part 2 — One-Command Setup on a Local Workstation

Open **PowerShell** on the laptop (assuming you downloaded both files to `/path/to/user\Downloads\`):

```powershell
powershell.exe -ExecutionPolicy Bypass -File "/path/to/user\Downloads\SETUP_ON_LAPTOP.ps1" -ZipPath "/path/to/user\Downloads\Reporting_Laptop_MedGemma_Update.zip"
```

What `SETUP_ON_LAPTOP.ps1` does automatically:
1. Extracts `Reporting_Laptop_MedGemma_Update.zip` into `<REPORTING_ROOT>\`.
2. Creates/verifies `<REPORTING_ROOT>\.venv` and installs all required Python packages (`pydicom`, `pylibjpeg*`, `python-docx`, `pillow`, `numpy`, `opencv-python-headless`, `pymupdf`, `"mcp<2"`, `httpx`, `pydantic`, `pywin32`).
3. Copies `<REPORTING_ROOT>\config\machine.laptop.example.json` to `<REPORTING_ROOT>\config\machine.json` with:
   - `"machine_role": "personal_laptop"`
   - `"hourly_check_enabled": false` and `"startup_launch_enabled": false`
   - `"radiant_storage_dir": "/path/to/user\\OneDrive\\Documents\\RadiAntDB\\RadiAnt.rdvdata\\storage"`
   - `"default_doctor_profile": "<REPORTING_ROOT>\\doctors\\dr_sample.json"`
   - `"auto_publish_high_confidence": false`, `"require_user_publish_instruction": true`, `"email_recipient": ""`
   - `"local_medgemma.enabled": true` (`ollama`, `medgemma2:e4b`)
4. Merges `radiology-books` and `medgemma-local` into `/path/to/user\.local-agent\config\mcp_config.json` (preserving any existing MCP servers and creating a `.bak` backup if needed).
5. Indexes your laptop's `<REPORTING_ROOT>\library\` folder into `<REPORTING_ROOT>\mcp_servers\data\library_index.db`.
6. Runs offline verification tests (`test_medgemma_mcp.py`).

---

## Part 3 — Install Ollama & Pull MedGemma 2 Locally

1. **Install Ollama for Windows** from [https://ollama.com/download](https://ollama.com/download) and ensure Ollama is running.
2. **Pull MedGemma 2 (4B E4B)**:
   ```powershell
   ollama pull medgemma2:e4b
   ollama list
   ```
   *(If your laptop has 24–32+ GB RAM / 16+ GB VRAM and you want the 26B MoE model instead, run `ollama pull medgemma2:26b` and set `"model": "medgemma2:26b"` in `<REPORTING_ROOT>\config\machine.json`.)*
3. **Verify live MedGemma 2 tool calling + library access**:
   ```powershell
   <REPORTING_ROOT>\.venv\Scripts\python.exe <REPORTING_ROOT>\scripts\test_medgemma_mcp.py --live
   ```

### Optional: Using Your Existing Browser-UI Batch File Server
If your existing batch file runs an local-compatible server (such as `llama-server.exe` on `http://127.0.0.1:8080/v1` with `--jinja` tool calling), edit `<REPORTING_ROOT>\config\machine.json`:
```json
"local_medgemma": {
  "enabled": true,
  "provider": "local_compat",
  "local_compat_base_url": "http://127.0.0.1:8080/v1",
  "model": "medgemma2:e4b"
}
```

---

## Part 4 — Open in Local Agent Under Your Laptop Account

1. Launch Local Agent and sign in with your laptop account.
2. Open workspace folder **`<REPORTING_ROOT>`**.
   - All skills and custom instructions in `<REPORTING_ROOT>\.agents\` (including `medgemma-local-copilot` and `laptop-medgemma-instructions.md`) load automatically.
   - Because `email_recipient` is empty and not required, you do **not** need to install or connect the Gmail plugin unless you decide to email reports later.
3. Verify passive mode (should show `"enabled": false`):
   ```powershell
   <REPORTING_ROOT>\.venv\Scripts\python.exe <REPORTING_ROOT>\scripts\hourly_radiant_check.py --json
   ```

---

## Part 5 — Daily Manual Reporting Prompts

1. Drop a study folder/file into `<REPORTING_ROOT>\inbox\` (or give Local Agent any local DICOM/USG path).
2. Example prompt:
   > *"Sort and report the study at `<REPORTING_ROOT>\inbox\case1` using local MedGemma 2 first. Clinical history: [zero-PHI indication]. Show me the provisional report and wait for my instruction before exporting DOCX."*
3. When you review the provisional report, tell Local Agent what to do next (e.g., *"Export DOCX to drafts/"*, *"Revise impression #1"*, or *"Hold"*).
