"""Dual-backend HTTP client for local MedGemma 2 (Ollama primary, local-compatible fallback).

Supports native tool calling and multimodal base64 image inputs using ``httpx``.
"""

from __future__ import annotations

import base64
import io
import json
import mimetypes
import os
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

import httpx
from PIL import Image

try:
    import msvcrt
except ImportError:
    msvcrt = None  # type: ignore[assignment]

_OLLAMA_THREAD_LOCK = threading.Lock()
_OLLAMA_LOCK_FILE = Path(tempfile.gettempdir()) / "agy_medgemma_ollama.lock"
MAX_IMAGE_LONG_EDGE_PX = 896


@contextmanager
def _ollama_concurrency_guard(timeout_sec: float = 240.0) -> Iterator[None]:
    """Serialize local Ollama inference across threads and processes with crash-safe OS locking."""
    with _OLLAMA_THREAD_LOCK:
        deadline = time.monotonic() + max(10.0, timeout_sec)
        if msvcrt is not None:
            fh = None
            locked = False
            try:
                fh = open(_OLLAMA_LOCK_FILE, "a+b")
                while time.monotonic() < deadline:
                    try:
                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                        locked = True
                        break
                    except OSError:
                        time.sleep(0.25)
                yield
            finally:
                if fh is not None:
                    if locked:
                        try:
                            fh.seek(0)
                            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                        except OSError:
                            pass
                    try:
                        fh.close()
                    except OSError:
                        pass
            return

        acquired = False
        while time.monotonic() < deadline:
            try:
                fd = os.open(str(_OLLAMA_LOCK_FILE), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, f"{os.getpid()}".encode("ascii"))
                os.close(fd)
                acquired = True
                break
            except FileExistsError:
                try:
                    age = time.time() - _OLLAMA_LOCK_FILE.stat().st_mtime
                    if age > max(300.0, timeout_sec + 30.0):
                        _OLLAMA_LOCK_FILE.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                time.sleep(0.25)
            except OSError:
                break
        try:
            yield
        finally:
            if acquired:
                try:
                    _OLLAMA_LOCK_FILE.unlink(missing_ok=True)
                except OSError:
                    pass


@dataclass
class NormalizedToolCall:
    """Normalized function/tool call emitted by either Ollama or local-compatible APIs."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class NormalizedResponse:
    """Normalized chat turn output from a local LLM backend."""

    content: str
    tool_calls: list[NormalizedToolCall] = field(default_factory=list)
    model: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


def _encode_image_b64(image_path: str | Path, max_long_edge: int = MAX_IMAGE_LONG_EDGE_PX) -> tuple[str, str]:
    """Read an image file, downscale if exceeding max_long_edge, and return (base64_str, mime_type)."""
    path = Path(image_path)
    mime, _ = mimetypes.guess_type(str(path))
    if not mime or not mime.startswith("image/"):
        mime = "image/png"
    if max_long_edge > 0:
        try:
            with Image.open(path) as img:
                img = img.convert("RGB")
                w, h = img.size
                # MedGemma's vision encoder works on a fixed square (896x896). A non-square crop
                # would be squashed and distort anatomy, so letterbox onto a black square first.
                side = max(w, h)
                if w != h:
                    canvas = Image.new("RGB", (side, side), (0, 0, 0))
                    canvas.paste(img, ((side - w) // 2, (side - h) // 2))
                    img = canvas
                if side != max_long_edge:
                    img = img.resize((max_long_edge, max_long_edge), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                return base64.b64encode(buf.getvalue()).decode("ascii"), "image/png"
        except Exception:
            pass
    data = path.read_bytes()
    return base64.b64encode(data).decode("ascii"), mime


def _parse_arguments(raw_args: Any) -> dict[str, Any]:
    """Parse tool arguments safely whether already a dict or a JSON string."""
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str):
        text = raw_args.strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        except json.JSONDecodeError:
            return {"raw": text}
    return {}


class LocalMedGemmaClient:
    """HTTP client talking to Ollama (/api/chat) or an local-compatible (/v1/chat/completions) server."""

    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        cfg = cfg or {}
        self.provider = str(cfg.get("provider") or "ollama").strip().lower()
        self.ollama_base_url = str(cfg.get("ollama_base_url") or "http://127.0.0.1:11434").rstrip("/")
        self.local_compat_base_url = str(cfg.get("local_compat_base_url") or "http://127.0.0.1:8080/v1").rstrip("/")
        self.model = str(cfg.get("model") or "medgemma2:e4b").strip()
        self.fallback_model = str(cfg.get("fallback_model") or "medgemma2").strip()
        self.timeout_sec = float(cfg.get("timeout_sec") or 180.0)
        self.temperature = float(cfg.get("temperature") if cfg.get("temperature") is not None else 0.1)
        self.num_ctx = int(cfg.get("num_ctx") or 6144)
        self.visual_num_ctx = int(cfg.get("visual_num_ctx") or 4096)
        self.num_predict = int(cfg.get("num_predict") or 1280)
        self.keep_alive = str(cfg.get("keep_alive") or "15m").strip()
        self.think = bool(cfg.get("think", False))
        self.top_k = int(cfg.get("top_k") or 1)
        self.seed = int(cfg.get("seed") or 7)
        self.tool_output_char_cap = int(cfg.get("tool_output_char_cap") or 3500)
        self.image_long_edge_px = int(cfg.get("image_long_edge_px") or MAX_IMAGE_LONG_EDGE_PX)
        # optional JSON schema for structured answers (Ollama "format"); set per call
        self.response_schema: dict[str, Any] | None = None
        self.api_key = str(cfg.get("api_key") or "local-medgemma").strip()

    def check_health(self) -> dict[str, Any]:
        """Probe the configured local backend and report reachability and available models."""
        if self.provider == "local_compat":
            url = f"{self.local_compat_base_url}/models"
            try:
                with httpx.Client(timeout=10.0, trust_env=False) as client:
                    resp = client.get(url, headers={"Authorization": f"Bearer {self.api_key}"})
                    resp.raise_for_status()
                    data = resp.json()
                models = [str(m.get("id") or "") for m in (data.get("data") or []) if m.get("id")]
                return {
                    "ok": True,
                    "provider": "local_compat",
                    "base_url": self.local_compat_base_url,
                    "configured_model": self.model,
                    "available_models": models,
                    "model_present": (self.model in models) or not models,
                }
            except Exception as exc:
                return {
                    "ok": False,
                    "provider": "local_compat",
                    "base_url": self.local_compat_base_url,
                    "configured_model": self.model,
                    "error": str(exc),
                }

        url = f"{self.ollama_base_url}/api/tags"
        try:
            with httpx.Client(timeout=10.0, trust_env=False) as client:
                resp = client.get(url)
                resp.raise_for_status()
                data = resp.json()
            models = [str(m.get("name") or "") for m in (data.get("models") or []) if m.get("name")]
            has_primary = self._matches_ollama_model(self.model, models)
            has_fallback = bool(self.fallback_model) and self._matches_ollama_model(self.fallback_model, models)
            return {
                "ok": True,
                "provider": "ollama",
                "base_url": self.ollama_base_url,
                "configured_model": self.model,
                "fallback_model": self.fallback_model,
                "available_models": models,
                "model_present": has_primary or has_fallback,
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider": "ollama",
                "base_url": self.ollama_base_url,
                "configured_model": self.model,
                "error": str(exc),
            }

    @staticmethod
    def _matches_ollama_model(target: str, available: list[str]) -> bool:
        target_l = target.lower()
        for name in available:
            nl = name.lower()
            if nl == target_l or nl == f"{target_l}:latest":
                return True
        return False

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> NormalizedResponse:
        """Send one chat completion turn to the active local backend."""
        if self.provider == "local_compat":
            return self._chat_local_compat(messages, tools)
        return self._chat_ollama(messages, tools)

    def _chat_ollama(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> NormalizedResponse:
        ollama_msgs: list[dict[str, Any]] = []
        for msg in messages:
            m_copy: dict[str, Any] = {"role": msg["role"], "content": msg.get("content", "")}
            if msg.get("tool_name"):
                m_copy["tool_name"] = msg["tool_name"]
            if msg.get("tool_calls"):
                m_copy["tool_calls"] = msg["tool_calls"]
            if msg.get("image_paths"):
                m_copy["images"] = [_encode_image_b64(p, self.image_long_edge_px)[0] for p in msg["image_paths"]]
            ollama_msgs.append(m_copy)

        models_to_try = [self.model]
        if self.fallback_model and self.fallback_model != self.model:
            models_to_try.append(self.fallback_model)

        last_exc: Exception | None = None
        for idx, model_name in enumerate(models_to_try):
            payload: dict[str, Any] = {
                "model": model_name,
                "messages": ollama_msgs,
                "stream": False,
                "think": getattr(self, "think", False),
                "keep_alive": getattr(self, "keep_alive", "15m"),
                "options": {
                    "temperature": self.temperature,
                    "top_k": self.top_k,
                    "seed": self.seed,
                    "repeat_penalty": 1.05,
                    "num_ctx": self.num_ctx,
                    "num_predict": getattr(self, "num_predict", 1280),
                },
            }
            if tools:
                payload["tools"] = tools
            elif self.response_schema:
                payload["format"] = self.response_schema

            try:
                with _ollama_concurrency_guard(self.timeout_sec):
                    with httpx.Client(timeout=self.timeout_sec, trust_env=False) as client:
                        resp = client.post(f"{self.ollama_base_url}/api/chat", json=payload)
                        if resp.status_code == 404 and idx < len(models_to_try) - 1:
                            continue
                        resp.raise_for_status()
                        data = resp.json()
                return self._normalize_ollama_response(data, model_name)
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                if exc.response is not None and exc.response.status_code == 404 and idx < len(models_to_try) - 1:
                    continue
                raise
            except Exception as exc:
                last_exc = exc
                raise

        if last_exc:
            raise last_exc
        raise RuntimeError("No Ollama model candidates succeeded.")

    @staticmethod
    def _normalize_ollama_response(data: dict[str, Any], model_name: str) -> NormalizedResponse:
        msg = data.get("message") or {}
        content = str(msg.get("content") or "")
        calls: list[NormalizedToolCall] = []
        for idx, raw_call in enumerate(msg.get("tool_calls") or []):
            fn = raw_call.get("function") or {}
            name = str(fn.get("name") or "").strip()
            if not name:
                continue
            call_id = str(raw_call.get("id") or f"call_{idx}_{name}")
            calls.append(
                NormalizedToolCall(
                    id=call_id,
                    name=name,
                    arguments=_parse_arguments(fn.get("arguments")),
                )
            )
        return NormalizedResponse(
            content=content,
            tool_calls=calls,
            model=str(data.get("model") or model_name),
            raw=data,
        )

    def _chat_local_compat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> NormalizedResponse:
        oai_msgs: list[dict[str, Any]] = []
        for msg in messages:
            role = msg["role"]
            if role == "tool":
                oai_msgs.append(
                    {
                        "role": "tool",
                        "tool_call_id": msg.get("tool_call_id") or msg.get("tool_name") or "tool_call",
                        "content": str(msg.get("content") or ""),
                    }
                )
                continue

            if msg.get("image_paths"):
                parts: list[dict[str, Any]] = [{"type": "text", "text": str(msg.get("content") or "")}]
                for img_path in msg["image_paths"]:
                    b64, mime = _encode_image_b64(img_path, self.image_long_edge_px)
                    parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})
                oai_msgs.append({"role": role, "content": parts})
                continue

            entry: dict[str, Any] = {"role": role, "content": msg.get("content", "")}
            if msg.get("compat_tool_calls"):
                entry["tool_calls"] = msg["compat_tool_calls"]
            oai_msgs.append(entry)

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": oai_msgs,
            "temperature": self.temperature,
            "max_tokens": self.num_predict,
            "seed": self.seed,
        }
        if tools:
            payload["tools"] = tools
        elif self.response_schema:
            payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": self.response_schema}}

        headers = {"Authorization": f"Bearer {self.api_key}"}
        with httpx.Client(timeout=self.timeout_sec, trust_env=False) as client:
            resp = client.post(f"{self.local_compat_base_url}/chat/completions", json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        choices = data.get("choices") or []
        if not choices:
            return NormalizedResponse(content="", model=self.model, raw=data)

        msg = choices[0].get("message") or {}
        content = str(msg.get("content") or "")
        calls: list[NormalizedToolCall] = []
        for idx, raw_call in enumerate(msg.get("tool_calls") or []):
            fn = raw_call.get("function") or {}
            name = str(fn.get("name") or "").strip()
            if not name:
                continue
            call_id = str(raw_call.get("id") or f"call_{idx}_{name}")
            calls.append(
                NormalizedToolCall(
                    id=call_id,
                    name=name,
                    arguments=_parse_arguments(fn.get("arguments")),
                )
            )
        return NormalizedResponse(
            content=content,
            tool_calls=calls,
            model=str(data.get("model") or self.model),
            raw=data,
        )


def run_tool_loop(
    client: LocalMedGemmaClient,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    tool_executor: Callable[[str, dict[str, Any]], str],
    max_turns: int = 8,
) -> dict[str, Any]:
    """Execute a bounded native tool-calling conversation loop and return content + trace."""
    convo = list(messages)
    trace: list[dict[str, Any]] = []
    seen_calls: set[tuple[str, str]] = set()
    used_model = client.model
    effective_max = max(1, int(max_turns))

    def _build_trace_fallback(reason: str) -> str:
        lines = [f"Local tool-call synthesis fallback ({reason}):"]
        for idx, item in enumerate(trace, start=1):
            preview = str(item.get("output_preview") or "").strip()
            if "Duplicate tool call skipped" in preview:
                continue
            lines.append(f"{idx}. [{item.get('tool')}] {preview}")
        return "\n".join(lines)

    def _synthesize_if_empty(candidate: NormalizedResponse, turns_used: int, exhausted: bool = False) -> dict[str, Any]:
        text = (candidate.content or "").strip()
        fallback_used = False
        if not text and trace:
            synth_convo = list(convo) + [
                {
                    "role": "user",
                    "content": (
                        "Synthesize a clear, concise final answer now blending the tool results above with your inbuilt medical knowledge. "
                        "Cite exact book names and page numbers from the tool outputs. Do not call any tools."
                    ),
                }
            ]
            synth_resp = client.chat(synth_convo, tools=None)
            text = (synth_resp.content or "").strip()
            turns_used += 1
        if not text and trace:
            text = _build_trace_fallback("empty model output after synthesis")
            fallback_used = True
        out: dict[str, Any] = {
            "content": text,
            "model": candidate.model or used_model,
            "tool_trace": trace,
            "turns": turns_used,
        }
        if exhausted:
            out["max_turns_reached"] = True
        if fallback_used:
            out["fallback_synthesis"] = True
        return out

    for turn_idx in range(effective_max):
        # On the final budget turn, if tools already ran, force a tool-free synthesis answer.
        allow_tools_this_turn = bool(tools) and not (turn_idx == effective_max - 1 and trace)
        if not allow_tools_this_turn and tools and trace:
            convo.append(
                {
                    "role": "user",
                    "content": (
                        "Tool budget reached. Provide your complete final answer now using ONLY "
                        "the retrieved tool results above, citing exact sources/pages."
                    ),
                }
            )
        resp = client.chat(convo, tools=tools if allow_tools_this_turn else None)
        used_model = resp.model or used_model

        if not resp.tool_calls:
            return _synthesize_if_empty(resp, len(trace) + 1, exhausted=False)

        raw_msg = resp.raw.get("message") if isinstance(resp.raw, dict) else None
        assistant_msg: dict[str, Any] = {
            "role": "assistant",
            "content": resp.content,
            "tool_calls": [
                {
                    "function": {"name": tc.name, "arguments": tc.arguments},
                }
                for tc in resp.tool_calls
            ],
            "compat_tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
                }
                for tc in resp.tool_calls
            ],
        }
        if isinstance(raw_msg, dict) and raw_msg.get("tool_calls"):
            assistant_msg["tool_calls"] = raw_msg["tool_calls"]
        convo.append(assistant_msg)

        for tc in resp.tool_calls:
            call_sig = (tc.name, json.dumps(tc.arguments, sort_keys=True))
            if call_sig in seen_calls:
                tool_output = json.dumps(
                    {
                        "note": "Duplicate tool call skipped; reuse the earlier result above, refine your query, or answer directly."
                    }
                )
                ok = True
            else:
                seen_calls.add(call_sig)
                try:
                    tool_output = tool_executor(tc.name, tc.arguments)
                    ok = True
                except Exception as exc:
                    tool_output = json.dumps({"error": str(exc)})
                    ok = False

            trace.append(
                {
                    "tool": tc.name,
                    "arguments": tc.arguments,
                    "ok": ok,
                    "output_preview": tool_output[:600],
                }
            )
            cap = int(getattr(client, "tool_output_char_cap", 3500) or 3500)
            if len(tool_output) > cap:
                # keep the small local model inside its context window; say that it was cut
                tool_output = tool_output[:cap] + f"\n[...cut at {cap} chars; ask for fewer pages if more is needed]"
            convo.append(
                {
                    "role": "tool",
                    "tool_name": tc.name,
                    "tool_call_id": tc.id,
                    "content": tool_output,
                }
            )

    # Final synthesis turn without tools if max_turns exhausted
    convo.append(
        {
            "role": "user",
            "content": (
                "Provide your complete final answer now blending the tool results above with your inbuilt medical knowledge. "
                "Cite exact book names and page numbers. Do not call any tools."
            ),
        }
    )
    final_resp = client.chat(convo, tools=None)
    return _synthesize_if_empty(final_resp, effective_max + 1, exhausted=True)
