"""Read-only official news context for the two-stage model pipeline."""
from __future__ import annotations

import hashlib
import time
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from email.utils import parsedate_to_datetime

OFFICIAL_FEEDS = (
    ("Federal Reserve monetary policy", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
    ("Federal Reserve speeches", "https://www.federalreserve.gov/feeds/speeches_and_testimony.xml"),
)


@dataclass(frozen=True)
class Article:
    source: str
    title: str
    url: str
    published_at: int | None

    @property
    def key(self) -> str:
        return hashlib.sha256((self.url or self.title).encode()).hexdigest()[:16]


def _timestamp(value: str | None) -> int | None:
    try:
        return int(parsedate_to_datetime(value).timestamp()) if value else None
    except (TypeError, ValueError, OverflowError):
        return None


def parse_rss(source: str, payload: bytes) -> list[Article]:
    root = ET.fromstring(payload)
    items = []
    for node in root.findall(".//item"):
        title = (node.findtext("title") or "").strip()
        url = (node.findtext("link") or "").strip()
        if title and url:
            items.append(Article(source, title, url, _timestamp(node.findtext("pubDate"))))
    return items


class OfficialNews:
    def __init__(self, ttl: int = 90):
        self.ttl = ttl
        self._last_fetch = 0.0
        self._articles: list[Article] = []
        self._summary_cache: tuple[float, str] | None = None

    def refresh(self) -> list[Article]:
        if time.time() - self._last_fetch < self.ttl:
            return self._articles
        items = []
        for source, url in OFFICIAL_FEEDS:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Self-Evolving-Trader/1.0"})
                items.extend(parse_rss(source, urllib.request.urlopen(req, timeout=10).read(512_000)))
            except Exception:
                continue
        self._articles = sorted({x.key: x for x in items}.values(),
                                key=lambda x: x.published_at or 0, reverse=True)[:20]
        self._last_fetch = time.time()
        return self._articles

    def context(self, limit: int = 8) -> str:
        rows = self.refresh()[:limit]
        if not rows:
            return "新闻上下文：官方来源暂时没有可用更新。"
        return "新闻上下文（只读官方来源，按发布时间倒序）：\n" + "\n".join(
            f"- [{x.source}] {x.title} | {x.url} | published={x.published_at or 'unknown'}"
            for x in rows)

    def summary(self, model: str = "gpt-6.2-sol", effort: str = "low") -> str:
        """Ask the smaller model to summarize official headlines only."""
        if self._summary_cache and time.time() - self._summary_cache[0] < self.ttl:
            return self._summary_cache[1]
        context = self.context()
        from . import llm
        try:
            text, _ = llm.chat(
                "你是新闻整理器。只根据提供的官方标题，去重并提取事件、发布时间、可能影响的资产主题和不确定性。"
                "不要给交易建议，不要补充未提供的事实。用不超过 6 条项目符号输出。",
                context, max_tokens=800, temperature=0.1,
                model_override=model, reasoning_effort_override=effort)
        except Exception:
            text = context
        self._summary_cache = (time.time(), text)
        return text
