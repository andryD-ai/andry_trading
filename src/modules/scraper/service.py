"""Service orchestrating multi-channel scraping, storage, and automated retention cleanup (purging stale news/signals)."""
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
from sqlalchemy import select, delete, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import MarketIntelligenceArticle, MemeSocialSignal
from src.modules.scraper.multi_source_scraper import MultiSourceScraper

logger = get_logger("scraper_service")


class ScraperService:
    """Coordinates scraping jobs, storage, and automated retention garbage collection."""

    def __init__(self, session: Optional[AsyncSession] = None):
        self._session = session
        self.scraper = MultiSourceScraper()

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("Database session not bound to ScraperService")
        return self._session

    async def ingest_all_sources(self) -> Dict[str, int]:
        """Run scraping across Macro Calendar, ETF flows, Crypto News, On-chain CEX Flows, and Meme Signals, saving to DB."""
        # 1. Fetch from all sources
        macro_items = await self.scraper.fetch_macro_economic_calendar()
        etf_items = await self.scraper.fetch_etf_flows()
        news_items = await self.scraper.fetch_mainstream_crypto_news()
        flow_items = await self.scraper.fetch_onchain_flow_alerts()
        meme_signals = await self.scraper.fetch_dex_and_meme_signals()

        total_articles = 0
        total_memes = 0

        # Save Market Articles
        for a in macro_items + etf_items + news_items + flow_items:
            art = MarketIntelligenceArticle(**a)
            self.session.add(art)
            total_articles += 1

        # Save Meme Signals
        for m in meme_signals:
            sig = MemeSocialSignal(**m)
            self.session.add(sig)
            total_memes += 1

        await self.session.commit()
        logger.info("ingestion_completed", articles_count=total_articles, meme_signals_count=total_memes)
        return {
            "articles_ingested": total_articles,
            "meme_signals_ingested": total_memes,
        }

    async def purge_expired_records(self, custom_max_days: Optional[int] = None) -> Dict[str, int]:
        """Purge data older than their retention policy (or older than custom_max_days) to keep DB clean."""
        now = datetime.now(timezone.utc)
        logger.info("data_retention_purge_started", custom_max_days=custom_max_days)

        if custom_max_days is not None and custom_max_days > 0:
            threshold = now - timedelta(days=custom_max_days)
            # Delete articles published older than custom_max_days
            stmt_art = delete(MarketIntelligenceArticle).where(
                MarketIntelligenceArticle.published_at < threshold
            )
            # Delete meme signals detected older than custom_max_days
            stmt_meme = delete(MemeSocialSignal).where(
                MemeSocialSignal.detected_at < threshold
            )
        else:
            # Standard expiration based on expires_at policy
            stmt_art = delete(MarketIntelligenceArticle).where(
                MarketIntelligenceArticle.expires_at <= now,
                MarketIntelligenceArticle.is_high_value.is_(False)
            )
            stmt_meme = delete(MemeSocialSignal).where(
                MemeSocialSignal.expires_at <= now,
                MemeSocialSignal.is_high_value.is_(False)
            )

        res_art = await self.session.execute(stmt_art)
        res_meme = await self.session.execute(stmt_meme)
        await self.session.commit()

        purged_art = res_art.rowcount or 0
        purged_meme = res_meme.rowcount or 0

        logger.info("data_retention_purge_completed", purged_articles=purged_art, purged_meme_signals=purged_meme)
        return {
            "purged_articles": purged_art,
            "purged_meme_signals": purged_meme,
            "total_purged": purged_art + purged_meme,
        }

    async def get_macro_and_etf_news(
        self,
        category: Optional[str] = None,
        impact_level: Optional[str] = None,
        only_high_value: bool = False,
        limit: int = 40,
    ) -> List[Dict[str, Any]]:
        """Retrieve macro, ETF, and news articles with formatting."""
        query = select(MarketIntelligenceArticle).order_by(desc(MarketIntelligenceArticle.published_at)).limit(limit)
        if category and category.upper() != "ALL":
            query = query.where(MarketIntelligenceArticle.category == category.upper())
        if impact_level and impact_level.upper() != "ALL":
            query = query.where(MarketIntelligenceArticle.impact_level == impact_level.upper())
        if only_high_value:
            query = query.where(MarketIntelligenceArticle.is_high_value.is_(True))

        result = await self.session.execute(query)
        items = result.scalars().all()
        now = datetime.now(timezone.utc)

        output = []
        for i in items:
            days_left = max(int((i.expires_at - now).total_seconds() / 86400), 0) if i.expires_at else 0
            output.append({
                "id": i.id,
                "category": i.category,
                "impact_level": i.impact_level,
                "source_name": i.source_name,
                "source_url": i.source_url,
                "title": i.title,
                "summary": i.summary,
                "full_content": i.full_content,
                "symbols_mentioned": i.symbols_mentioned,
                "etf_net_inflow_usd": float(i.etf_net_inflow_usd) if i.etf_net_inflow_usd else None,
                "forex_actual": i.forex_actual,
                "forex_forecast": i.forex_forecast,
                "forex_previous": i.forex_previous,
                "flow_direction": i.flow_direction,
                "flow_volume_usd": float(i.flow_volume_usd) if i.flow_volume_usd else None,
                "from_entity": i.from_entity,
                "to_entity": i.to_entity,
                "is_high_value": i.is_high_value,
                "retention_days": i.retention_days,
                "days_until_purge": days_left,
                "published_at": i.published_at.isoformat() if i.published_at else None,
            })
        return output

    async def get_meme_signals(
        self,
        network: Optional[str] = None,
        platform: Optional[str] = None,
        min_hype: int = 0,
        only_with_ca: bool = False,
        limit: int = 40,
    ) -> List[Dict[str, Any]]:
        """Retrieve trending on-chain tokens and viral fandoms."""
        query = select(MemeSocialSignal).order_by(desc(MemeSocialSignal.detected_at)).limit(limit)
        if network and network.upper() != "ALL":
            query = query.where(MemeSocialSignal.network == network.upper())
        if platform and platform.upper() != "ALL":
            query = query.where(MemeSocialSignal.source_platform.ilike(f"%{platform}%"))
        if min_hype > 0:
            query = query.where(MemeSocialSignal.hype_score >= min_hype)
        if only_with_ca:
            query = query.where(MemeSocialSignal.contract_address.isnot(None))

        result = await self.session.execute(query)
        items = result.scalars().all()
        now = datetime.now(timezone.utc)

        output = []
        for s in items:
            days_left = max(int((s.expires_at - now).total_seconds() / 86400), 0) if s.expires_at else 0
            output.append({
                "id": s.id,
                "token_symbol": s.token_symbol,
                "token_name": s.token_name,
                "network": s.network,
                "contract_address": s.contract_address,
                "dex_url": s.dex_url,
                "source_url": s.source_url or s.dex_url,
                "source_platform": s.source_platform,
                "raw_content": s.raw_content,
                "mention_count_15m": s.mention_count_15m,
                "velocity_pct": float(s.velocity_pct or 0.0),
                "hype_score": s.hype_score,
                "narrative_category": s.narrative_category,
                "is_high_value": s.is_high_value,
                "retention_days": s.retention_days,
                "days_until_purge": days_left,
                "detected_at": s.detected_at.isoformat() if s.detected_at else None,
            })
        return output

    def get_community_directory(self) -> List[Dict[str, Any]]:
        """Return directory of active Telegram, Reddit, 4chan, Twitter, Discord, and Farcaster channels."""
        return self.scraper.get_community_alpha_directory()

    async def get_retention_and_storage_stats(self) -> Dict[str, Any]:
        """Get summary statistics of active, high-value, and purgeable items."""
        cnt_art = (await self.session.execute(select(func.count(MarketIntelligenceArticle.id)))).scalar() or 0
        cnt_meme = (await self.session.execute(select(func.count(MemeSocialSignal.id)))).scalar() or 0

        high_art = (await self.session.execute(
            select(func.count(MarketIntelligenceArticle.id)).where(MarketIntelligenceArticle.is_high_value.is_(True))
        )).scalar() or 0

        high_meme = (await self.session.execute(
            select(func.count(MemeSocialSignal.id)).where(MemeSocialSignal.is_high_value.is_(True))
        )).scalar() or 0

        now = datetime.now(timezone.utc)
        expired_art = (await self.session.execute(
            select(func.count(MarketIntelligenceArticle.id)).where(MarketIntelligenceArticle.expires_at <= now, MarketIntelligenceArticle.is_high_value.is_(False))
        )).scalar() or 0

        return {
            "total_articles": cnt_art,
            "high_value_articles": high_art,
            "total_meme_signals": cnt_meme,
            "high_value_meme_signals": high_meme,
            "purgeable_stale_records": expired_art,
            "system_retention_policy": "Tin rác xóa sau 24h - 48h; Tin tiềm năng lưu trữ 7 - 30 ngày",
        }

    async def seed_demo_data_if_empty(self):
        """Seed initial dataset if tables are empty to verify views immediately."""
        cnt = (await self.session.execute(select(func.count(MarketIntelligenceArticle.id)))).scalar() or 0
        if cnt == 0:
            await self.ingest_all_sources()
