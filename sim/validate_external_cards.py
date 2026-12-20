"""Validate external CFTC positioning cards as directional context.

This is an audit report, not a new trading strategy. It uses a deliberately
simple protocol: a positive weekly non-commercial net-position change is a
long directional signal, a negative change is short, entered after the COT
Friday publication window and held for seven daily bars. It does not merge
results into the formal win/loss card library.
"""
from __future__ import annotations

import json
import statistics
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "knowledge" / "cards_external" / "cftc_crypto.jsonl"
OUT = ROOT / "knowledge" / "cards_external" / "validation_report.json"
SIGNALS_OUT = ROOT / "knowledge" / "cards_external" / "validated_external_signals.jsonl"
BINANCE = "https://api.binance.com/api/v3/klines"
SYMBOLS = {"BITCOIN": "BTCUSDT", "ETHER": "ETHUSDT", "SOLANA": "SOLUSDT"}


def symbol_for(market: str) -> str | None:
    m = market.upper()
    for key, symbol in SYMBOLS.items():
        if key in m:
            return symbol
    return None


def daily_klines(symbol: str, start: date, end: date) -> dict[date, float]:
    result: dict[date, float] = {}
    cursor = int(datetime.combine(start, datetime.min.time(), timezone.utc).timestamp() * 1000)
    end_ms = int(datetime.combine(end + timedelta(days=1), datetime.min.time(), timezone.utc).timestamp() * 1000)
    while cursor < end_ms:
        params = urllib.parse.urlencode({"symbol": symbol, "interval": "1d",
                                         "startTime": cursor, "endTime": end_ms, "limit": 1000})
        req = urllib.request.Request(BINANCE + "?" + params,
                                     headers={"User-Agent": "Self-Evolving-Trader/1.0"})
        with urllib.request.urlopen(req, timeout=30) as response:
            rows = json.loads(response.read())
        if not rows:
            break
        for row in rows:
            d = datetime.fromtimestamp(row[0] / 1000, timezone.utc).date()
            result[d] = float(row[4])
        cursor = int(rows[-1][0]) + 86400000
        if len(rows) < 1000:
            break
        time.sleep(.2)
    return result


def main():
    cards = [json.loads(line) for line in INPUT.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_symbol: dict[str, list[dict]] = {}
    for card in cards:
        symbol = symbol_for(card.get("market", ""))
        change = (card.get("features") or {}).get("noncommercial_net_change")
        if symbol and isinstance(change, (int, float)) and change != 0:
            by_symbol.setdefault(symbol, []).append(card)
    signals = []
    summary = {"protocol": "CFTC net-position-change direction, entry after Friday publication window, 7 daily bars hold",
               "source": "CFTC official COT + Binance public daily klines",
               "warning": "Directional validation only; not a formal trading card or profitability proof.",
               "markets": {}}
    for symbol, rows in by_symbol.items():
        dates = [date.fromisoformat(str(x["report_date"])[:10]) for x in rows]
        prices = daily_klines(symbol, min(dates), max(dates) + timedelta(days=14))
        returns = []
        wins = 0
        for card in rows:
            report = date.fromisoformat(str(card["report_date"])[:10])
            entry_date = report + timedelta(days=3)  # publication window after Tuesday report date
            entry_candidates = sorted(d for d in prices if d >= entry_date)
            if not entry_candidates:
                continue
            entry_date = entry_candidates[0]
            exit_date = entry_date + timedelta(days=7)
            exit_candidates = sorted(d for d in prices if d >= exit_date)
            if not exit_candidates:
                continue
            exit_date = exit_candidates[0]
            direction = 1 if card["features"]["noncommercial_net_change"] > 0 else -1
            ret = direction * (prices[exit_date] / prices[entry_date] - 1.0)
            returns.append(ret)
            wins += ret > 0
            signals.append({"card_id": card["card_id"], "market": card["market"], "symbol": symbol,
                            "signal": "long" if direction > 0 else "short",
                            "entry_date": entry_date.isoformat(), "exit_date": exit_date.isoformat(),
                            "return_pct": round(ret * 100, 6), "positive": ret > 0,
                            "source_type": "validated_external"})
        summary["markets"][symbol] = {"samples": len(returns), "hit_rate": round(wins / len(returns), 6) if returns else None,
                                      "mean_return_pct": round(statistics.mean(returns) * 100, 6) if returns else None,
                                      "median_return_pct": round(statistics.median(returns) * 100, 6) if returns else None}
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    with SIGNALS_OUT.open("w", encoding="utf-8") as fh:
        for row in signals:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
