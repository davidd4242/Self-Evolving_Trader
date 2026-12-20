"""Import official CFTC gold COT observations into a separate external card library."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "knowledge" / "cards_external" / "cftc_gold.jsonl"
API = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"
LEGACY_API = "https://publicreporting.cftc.gov/resource/6dca-aqww.json"
CRYPTO_MARKETS = ("BITCOIN", "MICRO BITCOIN", "Nano Bitcoin", "NANO BITCOIN PERP STYLE",
                  "ETHER CASH SETTLED", "MICRO ETHER", "NANO ETHER",
                  "NANO SOLANA", "NANO SOLANA PERP STYLE")


def number(row, key):
    try:
        return float(row.get(key) or 0)
    except (TypeError, ValueError):
        return 0.0


def fetch(limit: int = 2000, since: str = "2018-01-01") -> list[dict]:
    query = urllib.parse.urlencode({
        "$limit": min(max(int(limit), 1), 5000),
        "$order": "report_date_as_yyyy_mm_dd desc",
        "$where": f"contract_market_name = 'GOLD' AND report_date_as_yyyy_mm_dd >= '{since}T00:00:00.000'",
    })
    req = urllib.request.Request(API + "?" + query,
                                 headers={"User-Agent": "Self-Evolving-Trader/1.0"})
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read())


def to_cards(rows: list[dict]) -> list[dict]:
    rows = sorted(rows, key=lambda r: r.get("report_date_as_yyyy_mm_dd", ""))
    cards = []
    previous = None
    for row in rows:
        report_date = str(row.get("report_date_as_yyyy_mm_dd", ""))[:10]
        managed_long = number(row, "m_money_positions_long_all")
        managed_short = number(row, "m_money_positions_short_all")
        managed_net = managed_long - managed_short
        oi = number(row, "open_interest_all")
        net_change = None if previous is None else managed_net - previous
        cards.append({
            "card_id": f"cftc-gold-{report_date}",
            "source_type": "official_external",
            "source": "CFTC Public Reporting Environment",
            "source_url": API,
            "license_note": "Public official aggregate COT data; not individual trader advice.",
            "market": "GOLD futures",
            "report_date": report_date,
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "features": {"open_interest": oi, "managed_money_long": managed_long,
                         "managed_money_short": managed_short, "managed_money_net": managed_net,
                         "managed_money_net_change": net_change},
            "content": (f"CFTC GOLD COT {report_date}: managed money net position "
                        f"{managed_net:.0f} contracts, open interest {oi:.0f}. "
                        "This is aggregate positioning context, not an entry signal."),
            "validation": {"status": "external_context_only", "confidence": 0.5},
        })
        previous = managed_net
    return cards


def fetch_crypto(limit: int = 5000, since: str = "2018-01-01") -> list[dict]:
    quoted = ",".join("'" + x.replace("'", "''") + "'" for x in CRYPTO_MARKETS)
    query = urllib.parse.urlencode({
        "$limit": min(max(int(limit), 1), 5000),
        "$order": "report_date_as_yyyy_mm_dd asc",
        "$where": f"contract_market_name in ({quoted}) AND report_date_as_yyyy_mm_dd >= '{since}T00:00:00.000'",
    })
    req = urllib.request.Request(LEGACY_API + "?" + query,
                                 headers={"User-Agent": "Self-Evolving-Trader/1.0"})
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read())


def to_crypto_cards(rows: list[dict]) -> list[dict]:
    previous: dict[str, float] = {}
    cards = []
    for row in sorted(rows, key=lambda r: (r.get("contract_market_name", ""), r.get("report_date_as_yyyy_mm_dd", ""))):
        market = str(row.get("contract_market_name", "")).strip()
        report_date = str(row.get("report_date_as_yyyy_mm_dd", ""))[:10]
        long = number(row, "noncomm_positions_long_all")
        short = number(row, "noncomm_positions_short_all")
        net = long - short
        cards.append({
            "card_id": f"cftc-crypto-{market.lower().replace(' ', '-')}-{report_date}",
            "source_type": "official_external", "source": "CFTC Public Reporting Environment",
            "source_url": LEGACY_API,
            "license_note": "Public official aggregate COT data; not individual trader advice.",
            "market": market, "report_date": report_date,
            "features": {"open_interest": number(row, "open_interest_all"),
                         "noncommercial_long": long, "noncommercial_short": short,
                         "noncommercial_net": net,
                         "noncommercial_net_change": net - previous[market] if market in previous else None},
            "content": (f"CFTC {market} COT {report_date}: non-commercial net position {net:.0f} contracts. "
                        "This is aggregate crypto futures positioning context, not an entry signal."),
            "validation": {"status": "external_context_only", "confidence": 0.5},
        })
        previous[market] = net
    return cards


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    gold_cards = to_cards(fetch())
    crypto_cards = to_crypto_cards(fetch_crypto())
    for path, cards in ((OUT, gold_cards), (OUT.with_name("cftc_crypto.jsonl"), crypto_cards)):
        with path.open("w", encoding="utf-8") as fh:
            for card in cards:
                fh.write(json.dumps(card, ensure_ascii=False) + "\n")
    print(f"wrote {len(gold_cards)} gold and {len(crypto_cards)} crypto external cards")


if __name__ == "__main__":
    main()
