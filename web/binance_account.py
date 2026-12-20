"""Read-only Binance account adapter.

This module intentionally exposes no order, cancel, transfer or withdrawal
method. Credentials are read only from environment variables and never saved.
"""
from __future__ import annotations

import hashlib
import hmac
import getpass
import os
import subprocess
import time
from urllib.parse import urlencode

import httpx


SPOT_BASE = "https://api.binance.com"
FUTURES_BASE = "https://fapi.binance.com"


class BinanceAccountError(RuntimeError):
    pass


def configured() -> bool:
    return bool(_credential("key") and _credential("secret"))


def _credential(kind: str) -> str:
    env_name = "BINANCE_API_KEY" if kind == "key" else "BINANCE_API_SECRET"
    value = os.environ.get(env_name, "").strip()
    if value:
        return value
    service = f"com.daviday.self-evolving-trader.binance.{kind}"
    try:
        result = subprocess.run(
            ["security", "find-generic-password", "-a", getpass.getuser(), "-s", service, "-w"],
            capture_output=True, text=True, timeout=5, check=False)
        return result.stdout.strip() if result.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def store_credentials(api_key: str, api_secret: str) -> None:
    """Store credentials in the current user's macOS Keychain."""
    if not api_key.strip() or not api_secret.strip():
        raise ValueError("API Key 和 Secret 不能为空")
    account = getpass.getuser()
    for kind, value in (("key", api_key.strip()), ("secret", api_secret.strip())):
        service = f"com.daviday.self-evolving-trader.binance.{kind}"
        result = subprocess.run(
            ["security", "add-generic-password", "-U", "-a", account, "-s", service, "-w"],
            input=f"{value}\n{value}\n", capture_output=True, text=True, timeout=5, check=False)
        if result.returncode != 0:
            raise RuntimeError("无法写入 macOS Keychain")


def _signed_get(base: str, path: str, params: dict | None = None) -> dict | list:
    key = _credential("key")
    secret = _credential("secret")
    if not key or not secret:
        raise BinanceAccountError("未配置 Binance 只读 API Key")
    query = dict(params or {})
    query.update(timestamp=int(time.time() * 1000), recvWindow=5000)
    encoded = urlencode(query)
    signature = hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    url = f"{base}{path}?{encoded}&signature={signature}"
    try:
        response = httpx.get(url, headers={"X-MBX-APIKEY": key}, timeout=10)
        if response.status_code != 200:
            raise BinanceAccountError(f"Binance 账户接口返回 HTTP {response.status_code}")
        data = response.json()
    except BinanceAccountError:
        raise
    except (httpx.HTTPError, ValueError) as exc:
        raise BinanceAccountError("Binance 账户接口暂时不可用") from exc
    if isinstance(data, dict) and data.get("code", 0) < 0:
        raise BinanceAccountError("Binance 拒绝了账户请求")
    return data


def spot_account() -> dict:
    data = _signed_get(SPOT_BASE, "/api/v3/account")
    return {"accountType": data.get("accountType"),
            "canTrade": bool(data.get("canTrade")),
            "canWithdraw": bool(data.get("canWithdraw")),
            "canDeposit": bool(data.get("canDeposit")),
            "balances": [b for b in data.get("balances", [])
                         if float(b.get("free", 0) or 0) or float(b.get("locked", 0) or 0)]}


def futures_account() -> dict:
    data = _signed_get(FUTURES_BASE, "/fapi/v2/account")
    return {"feeTier": data.get("feeTier"), "canTrade": bool(data.get("canTrade")),
            "totalWalletBalance": data.get("totalWalletBalance"),
            "availableBalance": data.get("availableBalance"),
            "assets": [a for a in data.get("assets", []) if float(a.get("walletBalance", 0) or 0)],
            "positions": [p for p in data.get("positions", []) if float(p.get("positionAmt", 0) or 0)]}
