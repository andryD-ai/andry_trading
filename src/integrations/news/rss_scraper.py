"""RSS and Web Scraper for market news feeds."""
from datetime import datetime, timezone
import xml.etree.ElementTree as ET
import re
from typing import List, Optional
from pydantic import BaseModel
import httpx
from src.core.logging import get_logger

logger = get_logger("news_scraper")

class ScrapedNewsItem(BaseModel):
    """Normalized article extracted from RSS feed."""
    source: str
    url: str
    title: str
    summary: str
    published_at: datetime
    symbols_mentioned: List[str]

KNOWN_SYMBOLS = ["BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "SUI", "PEPE", "ADA", "AVAX"]

class RSSNewsScraper:
    """Scrapes and parses RSS feeds from prominent crypto media."""

    DEFAULT_FEEDS = {
        "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss",
        "Cointelegraph": "https://cointelegraph.com/rss",
    }

    def __init__(self, timeout_seconds: float = 10.0):
        self.timeout = timeout_seconds

    def _extract_symbols(self, text: str) -> List[str]:
        """Detect mentioned coin symbols in title and description."""
        upper_text = text.upper()
        found = []
        for sym in KNOWN_SYMBOLS:
            # match symbol as distinct word or with $ prefix
            if re.search(rf"\b(\${sym}|{sym})\b", upper_text):
                found.append(sym)
        return found

    def _clean_html(self, raw_html: str) -> str:
        """Remove HTML tags and clean up whitespace."""
        clean = re.sub(r"<[^>]+>", " ", raw_html)
        return " ".join(clean.split())

    async def fetch_feed(self, source_name: str, feed_url: str, limit: int = 10) -> List[ScrapedNewsItem]:
        """Fetch and parse a single RSS feed."""
        headers = {"User-Agent": "TradingWarningBot/1.0"}
        async with httpx.AsyncClient(timeout=self.timeout, headers=headers, follow_redirects=True) as client:
            try:
                response = await client.get(feed_url)
                response.raise_for_status()
                content = response.content
            except Exception as exc:
                logger.warning("rss_fetch_failed", source=source_name, error=str(exc))
                return []

        items: List[ScrapedNewsItem] = []
        try:
            root = ET.fromstring(content)
            channel = root.find("channel")
            if channel is None:
                channel = root

            for item_elem in channel.findall("item")[:limit]:
                title = item_elem.findtext("title", default="").strip()
                link = item_elem.findtext("link", default="").strip()
                description = item_elem.findtext("description", default="").strip()
                pub_date_str = item_elem.findtext("pubDate", default="")

                cleaned_summary = self._clean_html(description)
                combined_text = f"{title} {cleaned_summary}"
                symbols = self._extract_symbols(combined_text)

                published_at = datetime.now(timezone.utc)
                if link and title:
                    items.append(
                        ScrapedNewsItem(
                            source=source_name,
                            url=link,
                            title=title,
                            summary=cleaned_summary[:500],
                            published_at=published_at,
                            symbols_mentioned=symbols,
                        )
                    )
        except Exception as exc:
            logger.warning("rss_parse_failed", source=source_name, error=str(exc))

        logger.info("rss_feed_scraped", source=source_name, count=len(items))
        return items

    async def fetch_all_latest_news(self, limit_per_source: int = 10) -> List[ScrapedNewsItem]:
        """Fetch articles across all configured sources."""
        all_news: List[ScrapedNewsItem] = []
        for name, url in self.DEFAULT_FEEDS.items():
            news = await self.fetch_feed(name, url, limit=limit_per_source)
            all_news.extend(news)
        return all_news
