"""Load external context cards without treating them as trade outcomes."""
from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXTERNAL_DIR = ROOT / "knowledge" / "cards_external"


def _markets(symbol: str) -> tuple[str, ...]:
    s = symbol.upper()
    if "BTC" in s:
        return ("BITCOIN", "MICRO BITCOIN", "Nano Bitcoin")
    if "ETH" in s:
        return ("ETHER CASH SETTLED", "MICRO ETHER", "NANO ETHER")
    # SOL COT direction validation was negative, so keep its cards archived
    # but do not inject them into the decision context.
    if "XAU" in s or "GOLD" in s or "PAXG" in s:
        return ("GOLD",)
    return ()


def context(symbol: str, limit: int = 6) -> str:
    wanted = set(_markets(symbol))
    if not wanted:
        return ""
    rows = []
    for path in EXTERNAL_DIR.glob("cftc_*.jsonl"):
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                card = json.loads(line)
                if card.get("market") in wanted:
                    rows.append(card)
        except (OSError, ValueError):
            continue
    rows.sort(key=lambda x: x.get("report_date", ""), reverse=True)
    rows = rows[:limit]
    if not rows:
        return ""
    return "外部市场背景卡（官方聚合数据，仅作背景，不是交易信号）：\n" + "\n".join(
        f"- {x.get('market')} {x.get('report_date')}: {x.get('content')}"
        for x in rows)
