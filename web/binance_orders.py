"""Safety-gated Binance order adapter.

The live order gate is deliberately closed. This module validates and previews
an order request without sending it to Binance. Enabling real order submission
requires a separate audited change and an explicit runtime arming step.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import math
import os
import re
import time
from urllib.parse import urlencode

import httpx


class LiveOrdersDisabled(RuntimeError):
    pass


@dataclass(frozen=True)
class OrderPreview:
    symbol: str
    side: str
    order_type: str
    quantity: float
    price: float | None
    reduce_only: bool


def status() -> dict:
    enabled = (os.environ.get("BINANCE_LIVE_ORDERS", "") == "1" and
               os.environ.get("BINANCE_LIVE_CONFIRM", "") == "I_UNDERSTAND_REAL_TRADING")
    return {"enabled": enabled, "mode": "live" if enabled else "preview_only",
            "reason": "已启用真实订单接口" if enabled else "真实订单闸门关闭，等待安全审计和显式启用"}


def preview(*, symbol: str, side: str, order_type: str, quantity: float,
            price: float | None = None, reduce_only: bool = False) -> dict:
    symbol = symbol.strip().upper()
    side = side.strip().upper()
    order_type = order_type.strip().upper()
    if not re.fullmatch(r"[A-Z0-9_]{3,20}", symbol):
        raise ValueError("无效的 Binance 品种")
    if side not in {"BUY", "SELL"}:
        raise ValueError("side 必须是 BUY 或 SELL")
    if order_type not in {"LIMIT", "MARKET", "STOP", "STOP_MARKET"}:
        raise ValueError("不支持的订单类型")
    if not math.isfinite(float(quantity)) or float(quantity) <= 0:
        raise ValueError("quantity 必须是正数")
    if order_type == "LIMIT":
        if price is None or not math.isfinite(float(price)) or float(price) <= 0:
            raise ValueError("LIMIT 订单必须有正数 price")
    return {"enabled": False, "mode": "preview_only", "order": {
        "symbol": symbol, "side": side, "type": order_type,
        "quantity": float(quantity), "price": float(price) if price is not None else None,
        "reduceOnly": bool(reduce_only)},
        "message": "只生成预览，未向 Binance 发送请求"}


def _signed_post(*, market: str, params: dict) -> dict:
    if not status()["enabled"]:
        raise LiveOrdersDisabled("真实 Binance 下单已禁用，先完成安全审计和显式启用")
    key = os.environ.get("BINANCE_API_KEY", "").strip()
    secret = os.environ.get("BINANCE_API_SECRET", "").strip()
    if not key or not secret:
        raise LiveOrdersDisabled("未配置 Binance API Key/Secret")
    if market not in {"spot", "futures"}:
        raise ValueError("market 必须是 spot 或 futures")
    base = "https://api.binance.com" if market == "spot" else "https://fapi.binance.com"
    path = "/api/v3/order" if market == "spot" else "/fapi/v1/order"
    query = dict(params, timestamp=int(time.time() * 1000), recvWindow=5000)
    encoded = urlencode(query)
    signature = hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    try:
        response = httpx.post(f"{base}{path}", params={**query, "signature": signature},
                              headers={"X-MBX-APIKEY": key}, timeout=10)
        if response.status_code != 200:
            raise LiveOrdersDisabled("Binance 拒绝了真实订单请求")
        data = response.json()
    except LiveOrdersDisabled:
        raise
    except (httpx.HTTPError, ValueError) as exc:
        raise LiveOrdersDisabled("Binance 真实订单接口暂时不可用") from exc
    if isinstance(data, dict) and data.get("code", 0) < 0:
        raise LiveOrdersDisabled("Binance 返回了订单错误")
    return data


def submit(*, market: str, symbol: str, side: str, order_type: str,
           quantity: float, price: float | None = None,
           reduce_only: bool = False, confirmation: str = "") -> dict:
    """Submit a real order only when both environment gates and confirmation match."""
    if confirmation != "I_CONFIRM_THIS_ORDER":
        raise LiveOrdersDisabled("缺少逐单确认，真实订单未发送")
    preview_data = preview(symbol=symbol, side=side, order_type=order_type,
                           quantity=quantity, price=price, reduce_only=reduce_only)
    params = {"symbol": preview_data["order"]["symbol"], "side": preview_data["order"]["side"],
              "type": preview_data["order"]["type"], "quantity": preview_data["order"]["quantity"]}
    if price is not None:
        params["price"] = preview_data["order"]["price"]
    if order_type.upper() == "LIMIT":
        params["timeInForce"] = "GTC"
    if market == "futures" and reduce_only:
        params["reduceOnly"] = "true"
    return _signed_post(market=market, params=params)
