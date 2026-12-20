from sim.news import parse_rss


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
