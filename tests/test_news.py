from sim.news import parse_rss
from sim.import_external_cards import to_cards


def test_parse_official_rss_preserves_source_url_and_time():
    payload = b'''<?xml version="1.0"?><rss><channel><item>
      <title>Policy statement</title><link>https://www.federalreserve.gov/example</link>
      <pubDate>Mon, 21 Dec 2026 14:30:00 GMT</pubDate>
    </item></channel></rss>'''
    rows = parse_rss("Federal Reserve", payload)
    assert len(rows) == 1
    assert rows[0].source == "Federal Reserve"
    assert rows[0].url.endswith("/example")
    assert rows[0].published_at is not None


def test_external_cot_cards_are_separate_context_cards():
    rows = [{"report_date_as_yyyy_mm_dd": "2026-01-06T00:00:00.000",
             "contract_market_name": "GOLD", "open_interest_all": "100",
             "m_money_positions_long_all": "60", "m_money_positions_short_all": "40"}]
    card = to_cards(rows)[0]
    assert card["source_type"] == "official_external"
    assert card["validation"]["status"] == "external_context_only"
    assert card["features"]["managed_money_net"] == 20
