"""Local API authentication for the live dashboard."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from pathlib import Path


_TOKEN_FILE = Path(__file__).resolve().with_name(".api_token")


def _load_token() -> str:
    configured = os.environ.get("TRADER_API_TOKEN", "").strip()
    if configured:
        return configured
    try:
        token = _TOKEN_FILE.read_text(encoding="utf-8").strip()
        if len(token) >= 32:
            return token
    except OSError:
        pass
    token = secrets.token_urlsafe(32)
    try:
        _TOKEN_FILE.write_text(token + "\n", encoding="utf-8")
        os.chmod(_TOKEN_FILE, 0o600)
    except OSError:
        pass
    return token


API_TOKEN = _load_token()


def authorized(header: str | None, cookie: str | None) -> bool:
    supplied = ""
    if header and header.lower().startswith("bearer "):
        supplied = header[7:].strip()
    elif cookie:
        supplied = cookie.strip()
    return bool(supplied) and hmac.compare_digest(
        hashlib.sha256(supplied.encode()).digest(),
        hashlib.sha256(API_TOKEN.encode()).digest(),
    )
