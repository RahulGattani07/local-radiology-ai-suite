"""Lockfile-guarded hourly DICOM check for Local Agent /automation cron.

Workflow:
1. Load `<REPORTING_ROOT>\\config\\machine.json` and exit cleanly when `hourly_check_enabled`
   is `false` (unless `--force` is passed) so personal laptops stay passive.
2. Acquire exclusive OS lockfile (`<REPORTING_ROOT>\\state\\hourly_check.lock`) via
   `msvcrt.locking` + stale-PID inspection so overlapping runs never occur.
3. Run `radiant_index.py sync` (scanning exported case folders in 2026-labelled folders under
   `<DICOM_ARCHIVE_DIR>`, skipping `.zip` files unless no extracted folder exists, and skipping
   `RadiAntDB` unless `include_radiant_storage` is `true`) and `radiant_index.py queue --group-by-patient --json`
   to refresh `<REPORTING_ROOT>\\state\\cases.db` and fetch zero-PHI queued, stable (>= 3 min),
   today's `StudyDate` report units grouped by patient (same-sync multi-scan grouping).
4. Sweep stale `%TEMP%\\agy_rad_ephemeral_*` directories (> 2 hours old) and
   verify zero image files exist inside `<REPORTING_ROOT>\\` (excluding `.venv`).
5. When >= 1 new queued patient groups exist:
   - Optionally fire a non-blocking zero-PHI Windows toast notification (unless
     `--no-toast`, `--no-trigger`, or `--dry-run`).
   - When `--dispatch` is passed (and not `--dry-run` / `--no-trigger`), create
     ONE patient-level orchestrated Local Agent conversation per patient group via
     `ConversationService/CreateConversation` with 3-tier Swarm/Boost model routing
     and Neon-to-Hydrogen quota fallback (`quota_mode`: `auto` | `neon` | `hydrogen`,
     using `local-fast` / `local-primary`
     / `local-primary` / `local-verifier`),
     strictly zero-PHI prompt instructions, and combined multi-scan `.docx` support,
     then mark all `case_id`s in the group `dispatched` in `cases.db`.
6. Emit a strictly zero-PHI JSON summary to stdout (`--json`) and rotating log
   at `<REPORTING_ROOT>\\state\\logs\\hourly_check.log`.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import logging
import msvcrt
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

PYTHON_EXE = Path(r"<REPORTING_ROOT>\.venv\Scripts\python.exe")
RADIANT_INDEX_SCRIPT = Path(r"<REPORTING_ROOT>\scripts\radiant_index.py")
REPO_ROOT = Path(r"<REPORTING_ROOT>")
DEFAULT_CONFIG_PATH = Path(r"<REPORTING_ROOT>\config\machine.json")
DEFAULT_DB = Path(r"<REPORTING_ROOT>\state\cases.db")
DEFAULT_LOCK_PATH = Path(r"<REPORTING_ROOT>\state\hourly_check.lock")
DEFAULT_LOG_PATH = Path(r"<REPORTING_ROOT>\state\logs\hourly_check.log")
DEFAULT_DOCTOR_PROFILE = Path(r"<REPORTING_ROOT>\doctors\dr_sample.json")
DEFAULT_EMAIL_RECIPIENT = ""
VALID_QUOTA_MODES = {"auto", "neon", "hydrogen"}
DEFAULT_MODEL_ROUTING_PRIMARY = {
    "menial_housekeeping": "local-fast",
    "fetch_and_triage": "local-fast",
    "clinical_draft": "local-primary",
    "escalation_verify_publish": "local-verifier",
}
DEFAULT_MODEL_ROUTING_HYDROGEN_FALLBACK = {
    "menial_housekeeping": "local-fast",
    "fetch_and_triage": "local-fast",
    "clinical_draft": "local-primary",
    "escalation_verify_publish": "local-primary",
}
DEFAULT_MODEL_ROUTING = dict(DEFAULT_MODEL_ROUTING_PRIMARY)


def load_machine_config(config_path: Path) -> dict[str, Any]:
    """Load portable machine.json config with safe defaults if missing."""
    defaults: dict[str, Any] = {
        "machine_role": "clinic_pc",
        "hourly_check_enabled": True,
        "startup_launch_enabled": True,
        "quota_mode": "auto",
        "paths": {
            "repo_root": str(REPO_ROOT),
            "include_radiant_storage": False,
            "dicom_archive_dir": r"<DICOM_ARCHIVE_DIR>",
            "dicom_archive_days": 14,
            "use_zip_fallback": True,
            "db_path": str(DEFAULT_DB),
            "lock_file": str(DEFAULT_LOCK_PATH),
            "hourly_log_file": str(DEFAULT_LOG_PATH),
            "default_doctor_profile": str(DEFAULT_DOCTOR_PROFILE),
        },
        "reporting": {
            "stability_sec": 180,
            "multi_scan_page_break": True,
            "auto_publish_high_confidence": True,
            "email_recipient": DEFAULT_EMAIL_RECIPIENT,
        },
        "model_routing_primary": dict(DEFAULT_MODEL_ROUTING_PRIMARY),
        "model_routing_hydrogen_fallback": dict(DEFAULT_MODEL_ROUTING_HYDROGEN_FALLBACK),
    }
    if not config_path.exists():
        return defaults
    try:
        loaded = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return defaults
    if not isinstance(loaded, dict):
        return defaults
    merged = dict(defaults)
    for k, v in loaded.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = {**merged[k], **v}
        else:
            merged[k] = v
    # Backward compatibility if a config only defines legacy "model_routing"
    if isinstance(loaded.get("model_routing"), dict) and "model_routing_primary" not in loaded:
        merged["model_routing_primary"] = {**DEFAULT_MODEL_ROUTING_PRIMARY, **loaded["model_routing"]}
    return merged


def resolve_quota_routing(
    cfg: dict[str, Any],
    db_path: Path,
    cli_quota_mode: str = "",
) -> dict[str, Any]:
    """Resolve active 3-tier Swarm model routing profile from quota_mode & fallback state."""
    raw_mode = (cli_quota_mode or str(cfg.get("quota_mode") or "auto")).strip().lower()
    configured_mode = raw_mode if raw_mode in VALID_QUOTA_MODES else "auto"

    primary_models = {
        **DEFAULT_MODEL_ROUTING_PRIMARY,
        **(cfg.get("model_routing_primary") or cfg.get("model_routing") or {}),
    }
    fallback_models = {
        **DEFAULT_MODEL_ROUTING_HYDROGEN_FALLBACK,
        **(cfg.get("model_routing_hydrogen_fallback") or {}),
    }

    fallback_reason = ""
    if configured_mode == "hydrogen":
        effective_mode = "hydrogen"
        fallback_reason = "quota_mode=hydrogen"
    elif configured_mode == "neon":
        effective_mode = "neon"
    else:
        env_quota_mode = os.environ.get("AGY_QUOTA_MODE", "").strip().lower()
        env_neon_exhausted = os.environ.get("AGY_NEON_QUOTA_EXHAUSTED", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        flag_file = db_path.parent / "neon_quota_exhausted.flag"
        cfg_fallback = bool(cfg.get("neon_fallback_active", False))

        if env_quota_mode == "hydrogen":
            effective_mode = "hydrogen"
            fallback_reason = "AGY_QUOTA_MODE=hydrogen"
        elif env_quota_mode == "neon":
            effective_mode = "neon"
        elif env_neon_exhausted:
            effective_mode = "hydrogen"
            fallback_reason = "AGY_NEON_QUOTA_EXHAUSTED"
        elif flag_file.exists():
            effective_mode = "hydrogen"
            fallback_reason = "neon_quota_exhausted.flag"
        elif cfg_fallback:
            effective_mode = "hydrogen"
            fallback_reason = "neon_fallback_active"
        else:
            effective_mode = "auto"

    fallback_active = effective_mode == "hydrogen"
    active_profile = "model_routing_hydrogen_fallback" if fallback_active else "model_routing_primary"
    active_models = fallback_models if fallback_active else primary_models
    coordinator_model = active_models["fetch_and_triage"] if fallback_active else None

    return {
        "configured_quota_mode": configured_mode,
        "effective_quota_mode": effective_mode,
        "active_profile": active_profile,
        "fallback_active": fallback_active,
        "fallback_reason": fallback_reason,
        "coordinator_model": coordinator_model,
        "active_models": active_models,
        "primary_models": primary_models,
        "fallback_models": fallback_models,
    }

TEMP_EPHEMERAL_PREFIX = "agy_rad_ephemeral_"
STALE_TEMP_MAX_AGE_SEC = 7200  # 2 hours
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
PRUNE_DIRS = {".venv", ".git", "__pycache__"}

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
STILL_ACTIVE = 259


def _is_pid_alive(pid: int) -> bool:
    """Check whether a Windows PID is currently alive."""
    if pid <= 0:
        return False
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        # Access denied (err 5) means the process exists under another token;
        # invalid parameter (err 87) means it does not exist.
        err = ctypes.get_last_error()
        return err == 5
    try:
        exit_code = ctypes.c_ulong()
        if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return exit_code.value == STILL_ACTIVE
        return False
    finally:
        kernel32.CloseHandle(handle)


class ExclusiveLock:
    """Non-blocking exclusive Windows lockfile using msvcrt.locking + PID metadata."""

    def __init__(self, lock_path: Path) -> None:
        self.lock_path = lock_path
        self._fh: Any = None
        self.acquired = False
        self.holder_pid: int | None = None
        self.holder_alive: bool | None = None

    def acquire(self) -> bool:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.lock_path, "a+b")
        try:
            fh.seek(0)
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                try:
                    fh.seek(1)
                    raw = fh.read(512).decode("utf-8", errors="ignore").strip()
                except OSError:
                    raw = ""
                if raw:
                    try:
                        meta = json.loads(raw)
                        pid_val = int(meta.get("pid", 0))
                        if pid_val > 0:
                            self.holder_pid = pid_val
                            self.holder_alive = _is_pid_alive(pid_val)
                    except (ValueError, TypeError, json.JSONDecodeError):
                        pass
                fh.close()
                self.acquired = False
                return False

            # Acquired byte-range lock on byte 0: store PID metadata starting at byte 1
            # so contending processes can read holder PID without hitting the mandatory lock.
            fh.seek(0)
            fh.truncate(0)
            payload = b" " + json.dumps(
                {
                    "pid": os.getpid(),
                    "started_at": datetime.now().isoformat(timespec="seconds"),
                }
            ).encode("utf-8")
            fh.write(payload)
            fh.flush()
            fh.seek(0)
            self._fh = fh
            self.acquired = True
            return True
        except Exception:
            fh.close()
            raise

    def release(self) -> None:
        if self._fh is not None:
            try:
                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            try:
                self._fh.close()
            except OSError:
                pass
            self._fh = None
            self.acquired = False

    def __enter__(self) -> "ExclusiveLock":
        self.acquire()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.release()


def setup_logger(log_path: Path) -> logging.Logger:
    """Configure a bounded rotating zero-PHI logger."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("hourly_radiant_check")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    handler = RotatingFileHandler(
        log_path,
        maxBytes=1_000_000,
        backupCount=5,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")
    )
    logger.addHandler(handler)
    return logger


def _run_radiant_index(args: list[str]) -> dict[str, Any]:
    """Run radiant_index.py via the reporting venv and parse JSON output."""
    cmd = [str(PYTHON_EXE), str(RADIANT_INDEX_SCRIPT), *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"radiant_index.py {' '.join(args[:1])} failed (rc={proc.returncode}): {err_msg[:300]}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"radiant_index.py returned invalid JSON: {exc}") from exc


def sweep_stale_temp(max_age_sec: int = STALE_TEMP_MAX_AGE_SEC, dry_run: bool = False) -> list[str]:
    """Remove stale %TEMP%\\agy_rad_ephemeral_* directories older than max_age_sec."""
    temp_root = Path(tempfile.gettempdir())
    now = time.time()
    swept: list[str] = []
    if not temp_root.exists():
        return swept

    for entry in sorted(temp_root.iterdir()):
        if not entry.is_dir() or not entry.name.startswith(TEMP_EPHEMERAL_PREFIX):
            continue
        try:
            newest_mtime = entry.stat().st_mtime
            for root, dirs, files in os.walk(entry):
                for name in files:
                    try:
                        m = Path(root, name).stat().st_mtime
                        if m > newest_mtime:
                            newest_mtime = m
                    except OSError:
                        pass
                for name in dirs:
                    try:
                        m = Path(root, name).stat().st_mtime
                        if m > newest_mtime:
                            newest_mtime = m
                    except OSError:
                        pass
            age_sec = now - newest_mtime
        except OSError:
            continue

        if age_sec > max_age_sec:
            swept.append(str(entry))
            if not dry_run:
                shutil.rmtree(entry, ignore_errors=True)
    return swept


def find_reporting_images(repo_root: Path = REPO_ROOT) -> list[str]:
    """Verify zero image files exist inside <REPORTING_ROOT>\\ (excluding .venv/.git/__pycache__)."""
    found: list[str] = []
    if not repo_root.exists():
        return found
    for root, dirs, files in os.walk(repo_root):
        dirs[:] = [d for d in dirs if d not in PRUNE_DIRS]
        for fname in files:
            if Path(fname).suffix.lower() in IMAGE_EXTENSIONS:
                found.append(str(Path(root) / fname))
    return sorted(found)


def fire_zero_phi_toast(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Fire a non-blocking zero-PHI Windows desktop toast notification."""
    count = len(cases)
    noun = "study" if count == 1 else "studies"
    labels = [
        f"{c.get('modality_abbrev') or c.get('modality', '')} {c.get('part_scanned', '')}".strip()
        for c in cases[:3]
    ]
    label_text = ", ".join(lbl for lbl in labels if lbl)
    if count > 3:
        label_text = f"{label_text}, +{count - 3} more"

    title = "Radiology Reporting Queue"
    body = f"{count} new imaging {noun} queued for reporting"
    if label_text:
        body = f"{body} ({label_text})"

    # Escape XML special characters cleanly.
    def _xml_esc(s: str) -> str:
        return (
            s.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace("'", "&apos;")
        )

    ps_script = f"""
$ErrorActionPreference = 'Stop'
$title = '{_xml_esc(title).replace("'", "''")}'
$body  = '{_xml_esc(body).replace("'", "''")}'
try {{
    [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
    [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
    $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
    $xml.LoadXml("<toast><visual><binding template='ToastGeneric'><text>$title</text><text>$body</text></binding></visual></toast>")
    $appId = '{{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}}\\WindowsPowerShell\\v1.0\\powershell.exe'
    $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
    [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
}} catch {{
    try {{
        Add-Type -AssemblyName System.Windows.Forms | Out-Null
        Add-Type -AssemblyName System.Drawing | Out-Null
        $n = New-Object System.Windows.Forms.NotifyIcon
        $n.Icon = [System.Drawing.SystemIcons]::Information
        $n.BalloonTipTitle = '{title.replace("'", "''")}'
        $n.BalloonTipText = '{body.replace("'", "''")}'
        $n.Visible = $true
        $n.ShowBalloonTip(5000)
        Start-Sleep -Seconds 2
        $n.Dispose()
    }} catch {{}}
}}
""".strip()

    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        return {"sent": True, "method": "winrt_toast_async", "error": None}
    except Exception as exc:
        return {"sent": False, "method": "winrt_toast_async", "error": type(exc).__name__}


def _load_local_case_meta(db_path: Path, case_id: str) -> dict[str, Any]:
    """Read local-only case metadata from cases.db for conversation title & status check."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            """
            SELECT case_id, name, part_scanned, modality_abbrev, study_title,
                   template_path, screening_skill, date, has_priors,
                   prior_verify_flag, prior_summary, status
            FROM cases
            WHERE case_id = ?
            """,
            (case_id,),
        ).fetchone()
        return dict(row) if row is not None else {}
    finally:
        conn.close()


def _build_zero_phi_group_prompt(
    group: dict[str, Any],
    cfg: dict[str, Any],
    routing_info: dict[str, Any] | None = None,
) -> str:
    """Build strictly zero-PHI orchestrated Local Agent prompt for a patient group (1 or more scans)."""
    gid = group["group_id"]
    cases = group.get("cases") or []
    is_multi = len(cases) > 1
    combined_title = group.get("combined_study_title") or ""
    date_disp = group.get("study_date_display") or ""
    group_verify_flag = (group.get("group_verify_flag") or "").strip()

    if routing_info is None:
        routing_info = resolve_quota_routing(cfg, DEFAULT_DB)

    models = routing_info["active_models"]
    fb_models = routing_info["fallback_models"]
    effective_mode = routing_info["effective_quota_mode"]
    fallback_reason = routing_info.get("fallback_reason") or ""

    m_menial = models.get("menial_housekeeping", DEFAULT_MODEL_ROUTING_PRIMARY["menial_housekeeping"])
    m_fetch = models.get("fetch_and_triage", DEFAULT_MODEL_ROUTING_PRIMARY["fetch_and_triage"])
    m_draft = models.get("clinical_draft", DEFAULT_MODEL_ROUTING_PRIMARY["clinical_draft"])
    m_high = models.get("escalation_verify_publish", DEFAULT_MODEL_ROUTING_PRIMARY["escalation_verify_publish"])

    fb_menial = fb_models.get("menial_housekeeping", DEFAULT_MODEL_ROUTING_HYDROGEN_FALLBACK["menial_housekeeping"])
    fb_fetch = fb_models.get("fetch_and_triage", DEFAULT_MODEL_ROUTING_HYDROGEN_FALLBACK["fetch_and_triage"])
    fb_draft = fb_models.get("clinical_draft", DEFAULT_MODEL_ROUTING_HYDROGEN_FALLBACK["clinical_draft"])
    fb_high = fb_models.get("escalation_verify_publish", DEFAULT_MODEL_ROUTING_HYDROGEN_FALLBACK["escalation_verify_publish"])

    reporting_cfg = cfg.get("reporting") or {}
    email_to = reporting_cfg.get("email_recipient") or DEFAULT_EMAIL_RECIPIENT
    page_break = bool(reporting_cfg.get("multi_scan_page_break", True))
    auto_pub = bool(reporting_cfg.get("auto_publish_high_confidence", True))
    doctor_profile = (cfg.get("paths") or {}).get("default_doctor_profile") or str(DEFAULT_DOCTOR_PROFILE)

    session_root = f"%TEMP%\\agy_rad_ephemeral_{gid}"
    case_ids_csv = ",".join(c["case_id"] for c in cases)

    scan_lines: list[str] = []
    for idx, c in enumerate(cases, 1):
        cid = c["case_id"]
        mod = c.get("modality_abbrev") or c.get("modality") or ""
        part = c.get("part_scanned") or ""
        title = c.get("study_title") or f"{mod} {part}".strip()
        tpl = c.get("template_path") or "(select matching template in <REPORTING_ROOT>\\templates\\)"
        skill = c.get("screening_skill") or "(select matching regional screening skill)"
        prior_line = f"Priors: {'Yes' if c.get('has_priors') else 'No'}"
        if c.get("prior_verify_flag"):
            prior_line += f" [{c['prior_verify_flag']}]"
        if c.get("prior_summary"):
            prior_line += f" — {c['prior_summary']}"
        focal_list = c.get("focal_symptoms") or []
        focal_line = (
            f"\n     - **Focal Symptoms (Active Prove-Normal Gate TRIGGERED)**: {', '.join(focal_list)} — FORBID Pass-1 Normal fast-exit; force Pass-2 native-res ROI crops"
            if (c.get("has_focal_symptoms") or focal_list)
            else ""
        )
        scan_lines.append(
            f"  {idx}. `{cid}` | {mod} {part} ({title})\n"
            f"     - Template: `{tpl}` | Screening Skill: `{skill}`\n"
            f"     - {prior_line}{focal_line}"
        )

    header_block = (
        f"Orchestrate {'combined multi-scan' if is_multi else 'single-scan'} radiology reporting "
        f"for patient group `{gid}` ({len(cases)} scan{'s' if is_multi else ''}).\n"
        f"- Combined Examination: {combined_title}\n"
        f"- Study Date: {date_disp}\n"
        f"- Match Type: {group.get('group_match_type', 'single')}"
        + (f" | **VERIFY FLAG: {group_verify_flag}**" if group_verify_flag else "")
        + "\n- Scans in this group:\n"
        + "\n".join(scan_lines)
    )

    if effective_mode == "hydrogen":
        quota_policy_block = (
            f"### Quota Mode: `hydrogen` (Hydrogen Fallback Active{f' — {fallback_reason}' if fallback_reason else ''})\n"
            f"- Neon quota fallback is active: route menial housekeeping (`mark-status`, `%TEMP%` cleanup, simple status checks) to `{fb_menial}`, "
            f"staging/triage/crops and standard Pass-1 clinical drafting to `{fb_fetch}` / `{fb_draft}`, and **ALL Moderate/Low confidence Pass-2 escalation, "
            f"blinded image-grounded Verifier audit, and final publication to `{fb_high}`**."
        )
    elif effective_mode == "neon":
        quota_policy_block = (
            "### Quota Mode: `neon` (Neon Primary)\n"
            f"- Use `{m_high}` (`local-verifier`) for all Moderate/Low confidence Pass-2 escalation, blinded image-grounded Verifier audit, and publication."
        )
    else:
        quota_policy_block = (
            "### Quota Mode: `auto` (Live Quota Check & Automatic Neon-to-Hydrogen Fallback)\n"
            "- **Check Live Quota First**: Before spawning Neon subagents (and immediately if any Neon call fails/throttles mid-Swarm), run `swarm{action:\"models\"}` "
            "(and/or `swarm{action:\"model\"}`) to inspect remaining Neon vs Hydrogen quota.\n"
            "- **Automatic Mid-Swarm Fallback**: Whenever Neon quota is exhausted or near zero, immediately switch to `model_routing_hydrogen_fallback`: "
            f"`menial_housekeeping` (`mark-status`, temp cleanup, simple status checks) -> `{fb_menial}`; "
            f"`fetch_and_triage` & standard `clinical_draft` -> `{fb_fetch}` / `{fb_draft}`; "
            f"`escalation_verify_publish` (ALL Moderate/Low confidence Pass-2 escalation, complex reasoning, blinded image-grounded Verifier audit, and final publication) -> `{fb_high}`.\n"
            f"- While Neon quota remains healthy, use `{m_high}` (`local-verifier`) for all Moderate/Low confidence Pass-2 escalation, verification, and publication."
        )

    if is_multi:
        export_step = (
            f"4. **Combined Single-DOCX Export**: Write a zero-PHI manifest `{session_root}\\manifest.json` listing all {len(cases)} scans "
            f"(with `case_id`, `study_title`, `body_path`, `combined_study_title: \"{combined_title}\"`, `page_break_between_scans: {str(page_break).lower()}`), "
            f"enforce **zero cross-report drift** (identical levels, alignment, and measurements if LS Spine + WSS are combined), "
            f"then export ONE combined `.docx` (shared T0 header with combined scan names/types, per-scan 15 pt headings, unified T1 signature on final page):\n"
            f"   `<REPORTING_ROOT>\\.venv\\Scripts\\python.exe <REPORTING_ROOT>\\scripts\\export_report.py --manifest \"{session_root}\\manifest.json\" --doctor \"{doctor_profile}\"`"
        )
    else:
        c0 = cases[0]
        cid0 = c0["case_id"]
        title0 = c0.get("study_title") or combined_title
        export_step = (
            f"4. **Local DOCX Export** (auto-fills patient header locally from `cases.db`):\n"
            f"   `<REPORTING_ROOT>\\.venv\\Scripts\\python.exe <REPORTING_ROOT>\\scripts\\export_report.py --case-id {cid0} --body \"{session_root}\\{cid0}\\body.md\" --study \"{title0}\" --doctor \"{doctor_profile}\"`"
        )

    return (
        f"{header_block}\n\n"
        "Load `<REPORTING_ROOT>\\.agents\\skills\\radiology-orchestrator\\SKILL.md` and obey "
        "`<REPORTING_ROOT>\\.agents\\rules\\reporting-master.md` strictly (zero-PHI triage & drafting).\n\n"
        "## 3-Tier Swarm/Boost Model Routing\n"
        f"- **`{m_menial}`** (Menial Housekeeping): DB `mark-status`, simple status checks, `%TEMP%` cleanup.\n"
        f"- **`{m_fetch}`** (Fetch & Triage Worker): `radiant_index.py show --zero-phi` & `stage`, Pass-1 `dicom_triage.py` (paginated 512 px sheets + retained coronal/sagittal spine scouts), Pass-2 native-res ROI crops & reference lookups (`radiology-books` MCP / `radiopaedia-browser` / `search_web`).\n"
        f"- **`{m_draft}`** (Clinical Drafter — run in parallel per scan when >= 2 scans): Pass-1 contact-sheet reading, regional screening checklists, zero-PHI clinical body drafting from exact templates preserving all pertinent negatives and bolding conventions.\n"
        f"- **`{m_high}`** (Escalation, Blinded Verifier & Publisher): Moderate/Low confidence Pass-2 escalation (plus mandatory Pass-2 triggers for Contrast Brain, Shoulder/MSK, Spine/WSS, MRV/MRA, and symptomatic studies), **blinded image-grounded Verifier audit** (must inspect contact sheets & Pass-2 crops via `read_file`, log internal `S<Series>#<Slice>` citations outside `body.md`/DOCX, and enforce Hard Acquired-FOV Coverage Gate), and final confidence-gated publication.\n\n"
        f"{quota_policy_block}\n\n"
        "## Execution Sequence\n"
        f"1. **Stage & Triage (`{m_fetch}`)**: For each `case_id` in `{case_ids_csv}`, inspect zero-PHI metadata, stage isolated DICOMs into `{session_root}\\<case_id>\\dcm`, and run `dicom_triage.py` into `{session_root}\\<case_id>`.\n"
        f"2. **Pass-1 Reading & Drafting (`{m_draft}`)**: Read paginated 512 px contact sheets with `key-slice-triage` + each scan's regional screening skill, draft `{session_root}\\<case_id>\\body.md`, and assign confidence (`High` / `Moderate` / `Low`). **Active Prove-Normal Gate**: If `clinical_profile` contains focal symptoms (ptosis, diplopia, CN palsy, trauma, instability, radiculopathy, weakness, myelopathy), High-Confidence Normal fast-exit is **FORBIDDEN** — force Pass-2 native-res ROI crops.\n"
        f"3. **Pass-2 Escalation & Blinded Image-Grounded Verifier (`{m_high}`)**: Escalate all Moderate/Low confidence scans, symptomatic studies, and mandatory Pass-2 protocols (Contrast Brain, Shoulder/MSK, Spine/WSS, MRV/MRA) using `{m_fetch}` for native-res ROI crops/references. Then run the blinded Verifier audit directly inspecting the rendered PNGs via `read_file`, verifying `S<Series>#<Slice>` citations (chat/audit only) and Hard Acquired-FOV limits.\n"
        f"{export_step}\n"
        f"5. **Confidence-Gated Publication (`{m_high}`, auto_publish={auto_pub})**:\n"
        f"   - **Auto-Publish** ONLY if ALL scans pass Verifier with **High Confidence** AND **zero flags** (no `[Console verify]`, no verifier flags, no group/prior verify flags, and NOT a symptomatic study drafted as Normal): email saved `.docx` to `{email_to}` via `gmail` skill (creating a Gmail draft if `AGY_UNATTENDED` blocks sending) and run `radiant_index.py mark-status --case-ids \"{case_ids_csv}\" --status reported --draft-path \"<exported_docx_path>\"` (`{m_menial}`).\n"
        f"   - **Pause for Confirmation** if ANY scan is Moderate/Low Confidence, OR a symptomatic study is drafted as Normal, OR ANY flag is present: mark `drafted` via `radiant_index.py mark-status --case-ids \"{case_ids_csv}\" --status drafted --draft-path \"<exported_docx_path>\"` (`{m_menial}`), create a Gmail draft if unattended, and present a concise clinical + QA summary with exact flags for radiologist sign-off.\n"
        f"6. **Zero-Retention Cleanup (`{m_menial}`)**: Delete `{session_root}` immediately and confirm deletion."
    )


def _dispatch_patient_groups(
    groups: list[dict[str, Any]],
    db_path: Path,
    cfg: dict[str, Any],
    ls_address: str,
    csrf_token: str,
    project_id: str,
    dry_run: bool,
    logger: logging.Logger,
    routing_info: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str | None]:
    """Dispatch one orchestrated Local Agent conversation per queued patient group."""
    if routing_info is None:
        routing_info = resolve_quota_routing(cfg, db_path)

    result: dict[str, Any] = {
        "enabled": True,
        "dry_run": dry_run,
        "quota_mode": routing_info["configured_quota_mode"],
        "effective_quota_mode": routing_info["effective_quota_mode"],
        "active_profile": routing_info["active_profile"],
        "active_model_routing": routing_info["active_models"],
        "coordinator_model": routing_info["coordinator_model"],
        "dispatched_count": 0,
        "would_dispatch_count": 0,
        "dispatched_case_count": 0,
        "would_dispatch_case_count": 0,
        "dispatched_groups": [],
        "dispatched_cases": [],
        "errors": [],
    }

    if not groups:
        return result, None

    if not dry_run and (not ls_address or not csrf_token):
        err = "LOCAL_ORCHESTRATOR_ADDRESS or LOCAL_ORCHESTRATOR_TOKEN not set"
        logger.warning("Dispatch skipped: %s", err)
        result["errors"].append({"group_id": None, "case_id": None, "error": err})
        return result, err

    first_error: str | None = None
    for grp in groups:
        gid = grp["group_id"]
        raw_cases = grp.get("cases") or []
        queued_cases: list[dict[str, Any]] = []
        patient_name = ""

        for case in raw_cases:
            cid = case["case_id"]
            local_meta = _load_local_case_meta(db_path, cid) if db_path.exists() else {}
            if local_meta and local_meta.get("status") != "queued":
                logger.info("Skipping already-non-queued case_id=%s (status=%s)", cid, local_meta.get("status"))
                continue
            if not patient_name and local_meta.get("name"):
                patient_name = str(local_meta["name"]).strip()
            merged_info = {**case, **{k: v for k, v in local_meta.items() if k != "name" and v not in (None, "")}}
            queued_cases.append(merged_info)

        if not queued_cases:
            continue

        if len(queued_cases) < len(raw_cases):
            active_titles = [
                (c.get("study_title") or f"{c.get('modality_abbrev', '')} {c.get('part_scanned', '')}".strip()).strip()
                for c in queued_cases
            ]
            active_combined_title = " + ".join(dict.fromkeys(t for t in active_titles if t))
        else:
            active_combined_title = grp.get("combined_study_title") or ""

        active_group = {
            **grp,
            "cases": queued_cases,
            "case_ids": [c["case_id"] for c in queued_cases],
            "scan_count": len(queued_cases),
            "combined_study_title": active_combined_title,
        }
        parts = list(dict.fromkeys((c.get("part_scanned") or "").strip() for c in queued_cases if (c.get("part_scanned") or "").strip()))
        mods = list(dict.fromkeys((c.get("modality_abbrev") or "").strip() for c in queued_cases if (c.get("modality_abbrev") or "").strip()))
        part_label = " + ".join(parts) if parts else "Study"
        mod_label = "/".join(mods)
        conv_title = (
            f"{patient_name} - {part_label} {mod_label}".strip()
            if patient_name
            else f"{gid} - {part_label} {mod_label}".strip()
        )

        prompt_text = _build_zero_phi_group_prompt(active_group, cfg, routing_info=routing_info)
        payload: dict[str, Any] = {
            "title": conv_title,
            "tags": ["radiant-report", "radiology-orchestrator"] + (["multi-scan"] if len(queued_cases) > 1 else []),
            "prompt": [{"text": prompt_text}],
        }
        if routing_info.get("coordinator_model"):
            payload["model"] = routing_info["coordinator_model"]
        if project_id:
            payload["projectId"] = project_id

        cids = [c["case_id"] for c in queued_cases]
        if dry_run:
            result["would_dispatch_count"] += 1
            result["would_dispatch_case_count"] += len(cids)
            result["dispatched_groups"].append(
                {
                    "group_id": gid,
                    "case_ids": cids,
                    "scan_count": len(cids),
                    "combined_study_title": active_group.get("combined_study_title") or "",
                    "conversation_id": None,
                    "model": payload.get("model"),
                    "effective_quota_mode": routing_info["effective_quota_mode"],
                    "status": "dry_run_ready",
                    "prompt_len": len(prompt_text),
                    "prompt_preview": prompt_text,
                }
            )
            for cid in cids:
                result["dispatched_cases"].append(
                    {
                        "case_id": cid,
                        "group_id": gid,
                        "conversation_id": None,
                        "model": payload.get("model"),
                        "status": "dry_run_ready",
                        "prompt_len": len(prompt_text),
                    }
                )
            logger.info("Dry-run dispatch payload validated for group_id=%s cases=%s", gid, cids)
            continue

        try:
            resp = _post_create_conversation(ls_address, csrf_token, payload)
            conv_id = str((resp.get("conversation") or {}).get("id") or "")
            mark_args = [
                "mark-status",
                "--case-ids",
                ",".join(cids),
                "--status",
                "dispatched",
                "--db",
                str(db_path),
                "--json",
            ]
            if conv_id:
                mark_args.extend(["--conversation-id", conv_id])
            _run_radiant_index(mark_args)

            result["dispatched_count"] += 1
            result["dispatched_case_count"] += len(cids)
            result["dispatched_groups"].append(
                {
                    "group_id": gid,
                    "case_ids": cids,
                    "scan_count": len(cids),
                    "combined_study_title": active_group.get("combined_study_title") or "",
                    "conversation_id": conv_id,
                    "model": payload.get("model"),
                    "effective_quota_mode": routing_info["effective_quota_mode"],
                    "status": "dispatched",
                }
            )
            for cid in cids:
                result["dispatched_cases"].append(
                    {
                        "case_id": cid,
                        "group_id": gid,
                        "conversation_id": conv_id,
                        "model": payload.get("model"),
                        "status": "dispatched",
                    }
                )
            logger.info("Dispatched group_id=%s conversation_id=%s cases=%s", gid, conv_id or "none", cids)
        except urllib.error.HTTPError as exc:
            err_code = f"HTTP_{exc.code}"
            logger.error("Dispatch failed for group_id=%s: %s", gid, err_code)
            result["errors"].append({"group_id": gid, "case_ids": cids, "error": err_code})
            if first_error is None:
                first_error = f"{gid}: {err_code}"
        except urllib.error.URLError as exc:
            err_code = f"URLError_{type(exc.reason).__name__}"
            logger.error("Dispatch failed for group_id=%s: %s", gid, err_code)
            result["errors"].append({"group_id": gid, "case_ids": cids, "error": err_code})
            if first_error is None:
                first_error = f"{gid}: {err_code}"
        except Exception as exc:
            err_code = type(exc).__name__
            logger.error("Dispatch failed for group_id=%s: %s", gid, err_code)
            result["errors"].append({"group_id": gid, "case_ids": cids, "error": err_code})
            if first_error is None:
                first_error = f"{gid}: {err_code}"

    return result, first_error


def _post_create_conversation(
    ls_address: str,
    csrf_token: str,
    payload: dict[str, Any],
    timeout_sec: float = 10.0,
) -> dict[str, Any]:
    """Call Local Agent ConversationService/CreateConversation over local HTTP+JSON."""
    url = f"http://{ls_address}/product.v1.ConversationService/CreateConversation"
    body_bytes = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body_bytes,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-local-orchestrator-token": csrf_token,
        },
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout_sec) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def _sanitize_queue_cases(raw_cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return strictly zero-PHI case summaries for stdout."""
    clean: list[dict[str, Any]] = []
    for c in raw_cases:
        clean.append(
            {
                "case_id": c["case_id"],
                "modality": c.get("modality") or c.get("modality_abbrev") or "",
                "modality_abbrev": c.get("modality_abbrev") or "",
                "part_scanned": c.get("part_scanned") or "",
                "study_title": c.get("study_title") or "",
                "template_path": c.get("template_path") or "",
                "screening_skill": c.get("screening_skill") or "",
                "study_date_display": c.get("study_date_display") or c.get("date") or "",
                "series_count": c.get("series_count", 0),
                "diagnostic_series_count": c.get("diagnostic_series_count", 0),
                "file_count": c.get("file_count", 0),
                "age_since_last_write_sec": c.get("age_since_last_write_sec"),
                "has_priors": bool(c.get("has_priors")),
                "prior_match_type": c.get("prior_match_type") or "none",
                "prior_match_status": c.get("prior_match_status") or "none",
                "prior_verify_flag": c.get("prior_verify_flag") or "",
                "has_focal_symptoms": bool(c.get("has_focal_symptoms")),
                "focal_symptoms": list(c.get("focal_symptoms") or []),
                "status": c.get("status") or "queued",
                "requeued_count": c.get("requeued_count", 0),
            }
        )
    return clean


def _sanitize_queue_groups(raw_groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return strictly zero-PHI patient group summaries for stdout."""
    clean_groups: list[dict[str, Any]] = []
    for g in raw_groups:
        clean_groups.append(
            {
                "group_id": g["group_id"],
                "study_date_display": g.get("study_date_display") or "",
                "is_multi_scan": bool(g.get("is_multi_scan")),
                "scan_count": int(g.get("scan_count") or len(g.get("cases") or [])),
                "case_ids": list(g.get("case_ids") or []),
                "study_uids": list(g.get("study_uids") or []),
                "combined_study_title": g.get("combined_study_title") or "",
                "combined_part_scanned": g.get("combined_part_scanned") or "",
                "modalities": list(g.get("modalities") or []),
                "group_match_type": g.get("group_match_type") or "single",
                "group_verify_flag": g.get("group_verify_flag") or "",
                "has_any_priors": bool(g.get("has_any_priors")),
                "has_any_verify_flags": bool(g.get("has_any_verify_flags")),
                "has_any_focal_symptoms": any(bool(c.get("has_focal_symptoms")) for c in (g.get("cases") or [])),
                "cases": _sanitize_queue_cases(g.get("cases") or []),
            }
        )
    return clean_groups


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Hourly zero-PHI RadiAnt queue check, patient grouping, temp hygiene, toast, and orchestrated Local Agent dispatch."
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help=f"Path to portable machine.json config (default: {DEFAULT_CONFIG_PATH})")
    parser.add_argument("--force", action="store_true", help="Run even when hourly_check_enabled is false in machine.json")
    parser.add_argument("--json", action="store_true", help="Emit zero-PHI JSON summary to stdout")
    parser.add_argument("--dry-run", action="store_true", help="Safe test mode: no toast, no CreateConversation, no DB status mutation, no temp deletion")
    parser.add_argument("--no-toast", action="store_true", help="Suppress Windows desktop toast notification")
    parser.add_argument("--no-trigger", action="store_true", help="Suppress both toast notification and Local Agent dispatch")
    parser.add_argument("--dispatch", action="store_true", help="Create one orchestrated Local Agent conversation per newly queued patient group when env credentials exist")
    parser.add_argument("--db", default="", help=f"Path to SQLite cases database (default from config or {DEFAULT_DB})")
    parser.add_argument("--lock-file", default="", help=f"Path to lockfile (default from config or {DEFAULT_LOCK_PATH})")
    parser.add_argument("--log-file", default="", help=f"Path to rotating log file (default from config or {DEFAULT_LOG_PATH})")
    parser.add_argument("--date", default="", help="Optional YYYYMMDD StudyDate override for sync/queue")
    parser.add_argument("--stability-sec", type=int, default=None, help="Import stability window in seconds (default from config or 180)")
    parser.add_argument("--skip-sync", action="store_true", help="Skip radiant_index.py sync step (useful for synthetic DB tests)")
    parser.add_argument("--ls-address", default="", help="Optional Local Agent LS address override (default: LOCAL_ORCHESTRATOR_ADDRESS env)")
    parser.add_argument(
        "--quota-mode",
        choices=("auto", "neon", "hydrogen"),
        default="",
        help="Optional override for quota_mode in machine.json ('auto', 'neon', or 'hydrogen')",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    cfg_path = Path(args.config)
    cfg = load_machine_config(cfg_path)
    paths_cfg = cfg.get("paths") or {}
    reporting_cfg = cfg.get("reporting") or {}

    db_path = Path(args.db or paths_cfg.get("db_path") or DEFAULT_DB)
    lock_path = Path(args.lock_file or paths_cfg.get("lock_file") or DEFAULT_LOCK_PATH)
    log_path = Path(args.log_file or paths_cfg.get("hourly_log_file") or DEFAULT_LOG_PATH)
    stability_sec = int(args.stability_sec if args.stability_sec is not None else reporting_cfg.get("stability_sec", 180))
    routing_info = resolve_quota_routing(cfg, db_path, cli_quota_mode=args.quota_mode)
    logger = setup_logger(log_path)

    now_iso = datetime.now().isoformat(timespec="seconds")

    if not cfg.get("hourly_check_enabled", True) and not args.force:
        msg = f"hourly_check_enabled is false in {cfg_path}; exiting cleanly (pass --force to override)."
        logger.info(msg)
        out = {
            "timestamp": now_iso,
            "enabled": False,
            "machine_role": cfg.get("machine_role", "unknown"),
            "dry_run": args.dry_run,
            "locked": False,
            "quota": {
                "configured_mode": routing_info["configured_quota_mode"],
                "effective_mode": routing_info["effective_quota_mode"],
                "active_profile": routing_info["active_profile"],
                "fallback_active": routing_info["fallback_active"],
                "fallback_reason": routing_info["fallback_reason"],
                "coordinator_model": routing_info["coordinator_model"],
                "active_models": routing_info["active_models"],
            },
            "queued_count": 0,
            "group_count": 0,
            "groups": [],
            "cases": [],
            "dispatch_error": None,
            "skipped_reason": "hourly_check_enabled is false in machine.json",
            "message": msg,
        }
        if args.json:
            print(json.dumps(out, indent=2))
        else:
            print(msg)
        return 0

    with ExclusiveLock(lock_path) as lock:
        if not lock.acquired:
            msg = (
                f"Lock held by PID={lock.holder_pid} (alive={lock.holder_alive}); exiting cleanly."
                if lock.holder_pid
                else "Lock already held by another process; exiting cleanly."
            )
            logger.info(msg)
            out = {
                "timestamp": now_iso,
                "enabled": True,
                "dry_run": args.dry_run,
                "locked": True,
                "holder_pid": lock.holder_pid,
                "queued_count": 0,
                "group_count": 0,
                "groups": [],
                "cases": [],
                "dispatch_error": None,
                "message": msg,
            }
            if args.json:
                print(json.dumps(out, indent=2))
            else:
                print(msg)
            return 0

        logger.info(
            "Hourly check started (dry_run=%s, dispatch=%s, role=%s, quota_mode=%s, effective_quota=%s)",
            args.dry_run,
            args.dispatch,
            cfg.get("machine_role"),
            routing_info["configured_quota_mode"],
            routing_info["effective_quota_mode"],
        )

        sync_summary: dict[str, Any] = {"skipped": True}
        if not args.skip_sync:
            sync_args = ["sync", "--config", str(cfg_path), "--db", str(db_path), "--json"]
            if args.date:
                sync_args.extend(["--date", args.date])
            sync_summary = _run_radiant_index(sync_args)
            src_meta = sync_summary.get("source") or {}
            logger.info(
                "Sync complete: parsed=%s cached=%s studies=%s cases=%s zip_skipped=%s zip_fallback=%s include_radiant=%s elapsed=%.3fs",
                sync_summary.get("parsed_files"),
                sync_summary.get("cached_skipped"),
                sync_summary.get("total_studies"),
                sync_summary.get("total_cases"),
                src_meta.get("zip_skipped_with_folder", 0),
                src_meta.get("zip_fallback_extracted", 0),
                src_meta.get("include_radiant_storage", False),
                float(sync_summary.get("elapsed_sec") or 0.0),
            )

        queue_args = [
            "queue",
            "--db",
            str(db_path),
            "--stability-sec",
            str(stability_sec),
            "--group-by-patient",
            "--json",
        ]
        if args.date:
            queue_args.extend(["--date", args.date])
        queue_data = _run_radiant_index(queue_args)
        cases = _sanitize_queue_cases(queue_data.get("cases") or [])
        groups = _sanitize_queue_groups(queue_data.get("groups") or [])
        queued_count = len(cases)
        group_count = len(groups)
        logger.info(
            "Queue check: cases=%d groups=%d group_ids=%s",
            queued_count,
            group_count,
            [g["group_id"] for g in groups],
        )

        swept_dirs = sweep_stale_temp(dry_run=args.dry_run)
        if swept_dirs:
            logger.info("Stale temp dirs (%s): %s", "dry-run candidates" if args.dry_run else "swept", swept_dirs)

        repo_root = Path(paths_cfg.get("repo_root") or REPO_ROOT)
        reporting_images = find_reporting_images(repo_root)
        if reporting_images:
            logger.warning("Unexpected images inside %s: count=%d", repo_root, len(reporting_images))

        toast_info: dict[str, Any] = {"sent": False, "method": "none", "error": None}
        if queued_count > 0 and not args.dry_run and not args.no_toast and not args.no_trigger:
            toast_info = fire_zero_phi_toast(cases)
            logger.info("Toast notification: sent=%s error=%s", toast_info["sent"], toast_info["error"])

        dispatch_info: dict[str, Any] = {
            "enabled": bool(args.dispatch and not args.no_trigger),
            "dry_run": args.dry_run,
            "quota_mode": routing_info["configured_quota_mode"],
            "effective_quota_mode": routing_info["effective_quota_mode"],
            "active_profile": routing_info["active_profile"],
            "active_model_routing": routing_info["active_models"],
            "coordinator_model": routing_info["coordinator_model"],
            "dispatched_count": 0,
            "would_dispatch_count": 0,
            "dispatched_case_count": 0,
            "would_dispatch_case_count": 0,
            "dispatched_groups": [],
            "dispatched_cases": [],
            "errors": [],
        }
        dispatch_error: str | None = None
        if args.dispatch and not args.no_trigger:
            ls_address = (args.ls_address or os.environ.get("LOCAL_ORCHESTRATOR_ADDRESS", "")).strip()
            csrf_token = os.environ.get("LOCAL_ORCHESTRATOR_TOKEN", "").strip()
            project_id = os.environ.get("LOCAL_ORCHESTRATOR_PROJECT_ID", "").strip()
            dispatch_info, dispatch_error = _dispatch_patient_groups(
                groups=groups,
                db_path=db_path,
                cfg=cfg,
                ls_address=ls_address,
                csrf_token=csrf_token,
                project_id=project_id,
                dry_run=args.dry_run,
                logger=logger,
                routing_info=routing_info,
            )

        summary = {
            "timestamp": now_iso,
            "enabled": True,
            "machine_role": cfg.get("machine_role", "clinic_pc"),
            "dry_run": args.dry_run,
            "locked": False,
            "quota": {
                "configured_mode": routing_info["configured_quota_mode"],
                "effective_mode": routing_info["effective_quota_mode"],
                "active_profile": routing_info["active_profile"],
                "fallback_active": routing_info["fallback_active"],
                "fallback_reason": routing_info["fallback_reason"],
                "coordinator_model": routing_info["coordinator_model"],
                "active_models": routing_info["active_models"],
            },
            "sync": sync_summary,
            "queued_count": queued_count,
            "group_count": group_count,
            "groups": groups,
            "cases": cases,
            "stale_temp_swept": swept_dirs,
            "reporting_images_count": len(reporting_images),
            "reporting_images_found": reporting_images,
            "toast": toast_info,
            "dispatch": dispatch_info,
            "dispatch_error": dispatch_error,
        }

        if args.json:
            print(json.dumps(summary, indent=2))
        else:
            print(
                f"Queued groups: {group_count} (cases: {queued_count}) | "
                f"Stale temp swept: {len(swept_dirs)} | Images in <REPORTING_ROOT>: {len(reporting_images)}"
            )
            for g in groups:
                flag = f" [{g['group_verify_flag']}]" if g["group_verify_flag"] else ""
                print(
                    f"  - {g['group_id']} | scans={g['scan_count']} | {g['combined_study_title']} | "
                    f"{g['study_date_display']} | match={g['group_match_type']}{flag}"
                )
        return 0


if __name__ == "__main__":
    sys.exit(main())
