"""OpenAI-compatible model requests with an explicit endpoint allowlist."""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

import httpx

from .model_security import (CODEX_CLI_BASE, DEFAULT_BASE, DEFAULT_MODEL,
                             allowed_domains, validate_base)
from . import codex_cli

logger = logging.getLogger(__name__)
BASE, MODEL = DEFAULT_BASE, DEFAULT_MODEL
_CFG_FILE = Path(__file__).resolve().parent.parent / "web" / ".model_cfg.json"
OVERRIDE_BASE = ""
OVERRIDE_MODEL = ""
OVERRIDE_KEY = ""
OVERRIDE_REASONING_EFFORT = ""
OVERRIDE_NEWS_MODEL = ""
OVERRIDE_NEWS_REASONING_EFFORT = ""


def _load_overrides() -> None:
    global OVERRIDE_BASE, OVERRIDE_MODEL, OVERRIDE_KEY, OVERRIDE_REASONING_EFFORT
    global OVERRIDE_NEWS_MODEL, OVERRIDE_NEWS_REASONING_EFFORT
    try:
        data = json.loads(_CFG_FILE.read_text(encoding="utf-8"))
        try:
            os.chmod(_CFG_FILE, 0o600)
        except OSError:
            pass
        raw_base = (data.get("base") or "").strip()
        OVERRIDE_BASE = validate_base(raw_base) if raw_base else ""
        OVERRIDE_MODEL = (data.get("model") or "").strip()
        OVERRIDE_KEY = (data.get("key") or "").strip()
        OVERRIDE_REASONING_EFFORT = (data.get("reasoning_effort") or "").strip()
        OVERRIDE_NEWS_MODEL = (data.get("news_model") or "").strip()
        OVERRIDE_NEWS_REASONING_EFFORT = (data.get("news_reasoning_effort") or "").strip()
    except (FileNotFoundError, json.JSONDecodeError, OSError, ValueError):
        OVERRIDE_BASE = OVERRIDE_MODEL = OVERRIDE_KEY = OVERRIDE_REASONING_EFFORT = ""
        OVERRIDE_NEWS_MODEL = OVERRIDE_NEWS_REASONING_EFFORT = ""


def set_overrides(base: str | None = None, model: str | None = None,
                  key: str | None = None, reasoning_effort: str | None = None,
                  news_model: str | None = None,
                  news_reasoning_effort: str | None = None) -> None:
    """Set model settings after validating the endpoint domain."""
    global OVERRIDE_BASE, OVERRIDE_MODEL, OVERRIDE_KEY, OVERRIDE_REASONING_EFFORT
    global OVERRIDE_NEWS_MODEL, OVERRIDE_NEWS_REASONING_EFFORT
    previous = _base()
    if base is not None:
        normalized = validate_base(base) if base.strip() else ""
        if (normalized or BASE).rstrip("/") != previous.rstrip("/"):
            OVERRIDE_KEY = ""
            OVERRIDE_MODEL = ""
        OVERRIDE_BASE = normalized
    if model is not None:
        OVERRIDE_MODEL = model.strip()
    if key is not None and key.strip():
        OVERRIDE_KEY = key.strip()
    if reasoning_effort is not None:
        effort = reasoning_effort.strip().lower()
        if effort not in {"", "low", "medium", "high"}:
            raise ValueError("推理强度必须是 low、medium 或 high")
        OVERRIDE_REASONING_EFFORT = effort
    if news_model is not None:
        OVERRIDE_NEWS_MODEL = news_model.strip()
    if news_reasoning_effort is not None:
        effort = news_reasoning_effort.strip().lower()
        if effort not in {"", "low", "medium", "high"}:
            raise ValueError("新闻推理强度必须是 low、medium 或 high")
        OVERRIDE_NEWS_REASONING_EFFORT = effort
    _CFG_FILE.parent.mkdir(parents=True, exist_ok=True)
    _CFG_FILE.write_text(json.dumps(
        {"base": OVERRIDE_BASE, "model": OVERRIDE_MODEL, "key": OVERRIDE_KEY,
         "reasoning_effort": OVERRIDE_REASONING_EFFORT,
         "news_model": OVERRIDE_NEWS_MODEL,
         "news_reasoning_effort": OVERRIDE_NEWS_REASONING_EFFORT},
        ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(_CFG_FILE, 0o600)


def _mask(key: str) -> str:
    if not key:
        return ""
    return "****" if len(key) <= 8 else key[:3] + "****" + key[-4:]


def _base() -> str:
    return validate_base(OVERRIDE_BASE or BASE)


def _model() -> str:
    return OVERRIDE_MODEL or MODEL


def _reasoning_effort() -> str:
    return OVERRIDE_REASONING_EFFORT or os.environ.get("CODEX_REASONING_EFFORT", "high").strip().lower()


def news_model() -> str:
    return OVERRIDE_NEWS_MODEL or os.environ.get("NEWS_MODEL", "gpt-6.2-sol").strip()


def news_reasoning_effort() -> str:
    return OVERRIDE_NEWS_REASONING_EFFORT or os.environ.get("NEWS_REASONING_EFFORT", "low").strip().lower()


def _key(base: str) -> str:
    if OVERRIDE_KEY and base.rstrip("/") == _base().rstrip("/"):
        return OVERRIDE_KEY
    value = os.environ.get("AI_API_KEY", "").strip()
    if not value:
        raise RuntimeError("请先设置 AI_API_KEY 或在设置页填写当前接口的 API Key")
    return value


def model_config() -> dict:
    base = _base()
    has_key = bool(OVERRIDE_KEY or os.environ.get("AI_API_KEY", "").strip())
    return {"base": base, "model": _model(),
            "key_mask": _mask(_key(base)) if has_key else "",
            "has_key": has_key,
            "is_custom": bool(OVERRIDE_BASE or OVERRIDE_MODEL or OVERRIDE_KEY),
            "allowed_domains": sorted(allowed_domains()),
            "reasoning_effort": _reasoning_effort(),
            "news_model": news_model(),
            "news_reasoning_effort": news_reasoning_effort(),
            "backend": "codex-cli" if base == CODEX_CLI_BASE else "http"}


_load_overrides()


def _post(payload: dict, base: str, retries: int = 3):
    base = validate_base(base)
    headers = {"content-type": "application/json", "authorization": f"Bearer {_key(base)}"}
    last = None
    for attempt in range(retries):
        try:
            response = httpx.post(f"{base}/chat/completions", headers=headers,
                                  json=payload, timeout=120)
            if response.status_code == 200:
                data = response.json()
                choice = data["choices"][0]
                message = choice["message"]
                return (message.get("content") or "", data.get("usage", {}),
                        choice.get("finish_reason"),
                        len(message.get("reasoning_content") or ""))
            last = f"HTTP {response.status_code}: {response.text[:200]}"
            if response.status_code in (429, 500, 502, 503, 524):
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(last)
        except httpx.RequestError as exc:
            last = f"网络错误: {exc}"
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"调用失败（重试{retries}次）: {last}")


def chat(system: str, user: str, max_tokens: int | None = 2048,
         temperature: float = 0.7, reasoning_effort: str = "low",
         retries: int = 3, *, diagnostics: dict | None = None,
         candidate_parser=None, model_override: str | None = None,
         reasoning_effort_override: str | None = None) -> tuple[str, dict]:
    selected_model = model_override or _model()
    selected_effort = reasoning_effort_override or reasoning_effort
    payload = {"model": selected_model, "messages": [
        {"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": temperature, "reasoning_effort": selected_effort}
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens
    base = _base()
    if base == CODEX_CLI_BASE:
        content = codex_cli.run(system, user, model=selected_model,
                                 reasoning_effort=reasoning_effort_override or _reasoning_effort())
        usage, finish, reasoning_chars = {}, "stop", 0
    else:
        content, usage, finish, reasoning_chars = _post(payload, base, retries)
    if not content.strip():
        raise RuntimeError("接口返回空内容")
    if diagnostics is not None:
        diagnostics.update(finish_reason=finish, termination="response",
                           reasoning_chars=reasoning_chars, content_chars=len(content))
    return content, usage


STREAM_SINK = None


def chat_stream(system: str, user: str, max_tokens: int | None = 2048,
                temperature: float = 0.3, reasoning_effort: str = "low",
                on_piece=None, *, diagnostics: dict | None = None,
                candidate_parser=None, model_override: str | None = None,
                reasoning_effort_override: str | None = None) -> tuple[str, dict]:
    sink = on_piece or STREAM_SINK
    selected_model = model_override or _model()
    selected_effort = reasoning_effort_override or reasoning_effort
    payload = {"model": selected_model, "messages": [
        {"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": temperature, "reasoning_effort": selected_effort,
        "stream": True, "stream_options": {"include_usage": True}}
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens
    base = _base()
    if base == CODEX_CLI_BASE:
        text = codex_cli.run(system, user, model=selected_model,
                              reasoning_effort=reasoning_effort_override or _reasoning_effort())
        if sink:
            sink(text, "content")
        if diagnostics is not None:
            diagnostics.update(finish_reason="stop", reasoning_chars=0,
                               content_chars=len(text), termination="response")
        return text, {}
    headers = {"content-type": "application/json", "authorization": f"Bearer {_key(base)}"}
    content, usage = [], {}
    diag = diagnostics if diagnostics is not None else {}
    diag.update(finish_reason=None, reasoning_chars=0, content_chars=0, termination="error")
    with httpx.stream("POST", f"{base}/chat/completions", headers=headers,
                      json=payload, timeout=180) as response:
        if response.status_code != 200:
            raise RuntimeError(f"HTTP {response.status_code}: {response.read()[:200]!r}")
        for line in response.iter_lines():
            if not line or not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                diag["termination"] = "done"
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            if chunk.get("usage"):
                usage = chunk["usage"]
            for choice in chunk.get("choices", []):
                if choice.get("finish_reason") is not None:
                    diag["finish_reason"] = choice["finish_reason"]
                delta = choice.get("delta") or {}
                reasoning = delta.get("reasoning_content")
                if reasoning:
                    diag["reasoning_chars"] += len(reasoning)
                    if sink:
                        sink(reasoning, "reasoning")
                text = delta.get("content")
                if text:
                    diag["content_chars"] += len(text)
                    content.append(text)
                    if sink:
                        sink(text, "content")
        else:
            diag["termination"] = "eof"
    return "".join(content), usage


def extract_json(text: str) -> dict:
    if not text:
        raise ValueError("模型返回空内容")
    start = text.find("{")
    if start == -1:
        raise ValueError(f"输出里找不到 JSON:\n{text[:300]}")
    end = text.rfind("}")
    frag = text[start:end + 1] if end > start else text[start:]
    frag = frag.replace("```json", "").replace("```", "")
    for candidate in (frag, _repair(frag)):
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            continue
    raise ValueError(f"JSON 解析失败:\n{text[:300]}")


def _repair(frag: str) -> str:
    fixed = frag.rstrip().rstrip(",")
    if fixed.count('"') % 2 == 1:
        fixed += '"'
    opens = fixed.count("{") - fixed.count("}")
    if opens > 0:
        fixed += "}" * opens
    return fixed
