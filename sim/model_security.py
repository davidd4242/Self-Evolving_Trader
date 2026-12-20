"""Model endpoint validation.

Only explicitly approved HTTPS host names may receive prompts or API keys.
Additional hosts can be approved with ``AI_ALLOWED_MODEL_DOMAINS`` as a
comma-separated list. There are no hidden fallback providers or embedded
credentials.
"""
from __future__ import annotations

import os
from urllib.parse import urlsplit

DEFAULT_BASE = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"
CODEX_CLI_BASE = "codex-cli://local"
DEFAULT_ALLOWED_DOMAINS = frozenset({"api.deepseek.com"})


def allowed_domains() -> frozenset[str]:
    extra = {item.strip().lower().rstrip(".") for item in
             os.environ.get("AI_ALLOWED_MODEL_DOMAINS", "").split(",") if item.strip()}
    return frozenset(DEFAULT_ALLOWED_DOMAINS | extra)


def validate_base(base: str) -> str:
    """Return a normalized approved base URL or raise ``ValueError``."""
    if not isinstance(base, str) or not base.strip():
        raise ValueError("模型接口地址不能为空")
    value = base.strip().rstrip("/")
    if value == CODEX_CLI_BASE:
        return value
    parsed = urlsplit(value)
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme != "https":
        raise ValueError("模型接口必须使用 HTTPS")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("模型接口地址不能包含凭据、查询参数或片段")
    if parsed.port not in (None, 443):
        raise ValueError("模型接口不允许自定义端口")
    if host not in allowed_domains():
        raise ValueError(f"模型接口域名不在白名单中：{host or '缺失'}")
    return value
