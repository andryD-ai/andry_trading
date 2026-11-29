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

        total_articles += await self._upsert_calendar_events(macro_items)

        # Save Market Articles (real feeds are re-fetched often: store each item once)
        total_articles += await self._insert_new_articles(etf_items + news_items + flow_items)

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

    async def _upsert_calendar_events(self, macro_items: List[Dict[str, Any]]) -> int:
        """Store each calendar (title, release time) once; fill in forecast / actual when the feed updates them."""
        from src.modules.scraper.multi_source_scraper import MACRO_CALENDAR_CATEGORY
        inserted = 0
        for a in macro_items:
            existing = (await self.session.execute(
                select(MarketIntelligenceArticle).where(
                    MarketIntelligenceArticle.category == MACRO_CALENDAR_CATEGORY,
                    MarketIntelligenceArticle.title == a["title"],
                    MarketIntelligenceArticle.published_at == a["published_at"],
                )
            )).scalars().first()
            if existing:
                if a.get("forex_actual") and not existing.forex_actual:
                    existing.forex_actual = a["forex_actual"]
                if a.get("forex_forecast"):
                    existing.forex_forecast = a["forex_forecast"]
                continue
            self.session.add(MarketIntelligenceArticle(**a))
            inserted += 1
        return inserted

    async def _insert_new_articles(self, items: List[Dict[str, Any]]) -> int:
        """Insert feed items not stored yet (ETF by title, news / on-chain by source URL)."""
        inserted = 0
        seen = set()
        for a in items:
            if a.get("category") == "ETF_FLOW":
                key_col, key_val = MarketIntelligenceArticle.title, a["title"]
            else:
                key_col, key_val = MarketIntelligenceArticle.source_url, a.get("source_url")
            if not key_val or (a.get("category"), key_val) in seen:
                continue
            seen.add((a.get("category"), key_val))
            exists = (await self.session.execute(
                select(MarketIntelligenceArticle.id).where(
                    MarketIntelligenceArticle.category == a["category"], key_col == key_val
                ).limit(1)
            )).first()
            if exists:
                continue
            self.session.add(MarketIntelligenceArticle(**a))
            inserted += 1
        return inserted

    async def refresh_market_feeds(self, news: bool = True, onchain: bool = True, etf: bool = True) -> Dict[str, int]:
        """Periodic refresh of the real news / on-chain / ETF feeds (used by the worker)."""
        counts = {"news": 0, "onchain": 0, "etf": 0}
        if news:
            counts["news"] = await self._insert_new_articles(await self.scraper.fetch_mainstream_crypto_news())
        if onchain:
            counts["onchain"] = await self._insert_new_articles(await self.scraper.fetch_onchain_flow_alerts())
        if etf:
            counts["etf"] = await self._insert_new_articles(await self.scraper.fetch_etf_flows())
        await self.session.commit()
        logger.info("market_feeds_refreshed", **counts)
        return counts

    async def refresh_macro_calendar(self) -> int:
        """Calendar-only refresh (used hourly by the worker); returns the number of new events stored."""
        items = await self.scraper.fetch_macro_economic_calendar()
        inserted = await self._upsert_calendar_events(items)
        await self.session.commit()
        logger.info("macro_calendar_refreshed", fetched=len(items), inserted=inserted)
        return inserted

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
        date_str: Optional[str] = None,
        sort_by: str = "HOT",
        limit: int = 40,
    ) -> List[Dict[str, Any]]:
        """Retrieve macro, ETF, and news articles sorted by hotness and/or date."""
        from src.integrations.market_data.feeds import real_feed_filter
        query = select(MarketIntelligenceArticle).where(real_feed_filter()).order_by(desc(MarketIntelligenceArticle.published_at))
        if category and category.upper() != "ALL":
            if category.upper() == "MACRO_ECONOMIC":
                # The real calendar is stored as FOREX_FACTORY_CALENDAR
                from src.modules.scraper.multi_source_scraper import MACRO_CALENDAR_CATEGORY
                query = query.where(MarketIntelligenceArticle.category.in_(["MACRO_ECONOMIC", MACRO_CALENDAR_CATEGORY]))
            else:
                query = query.where(MarketIntelligenceArticle.category == category.upper())
        if impact_level and impact_level.upper() != "ALL":
            query = query.where(MarketIntelligenceArticle.impact_level == impact_level.upper())
        if only_high_value:
            query = query.where(MarketIntelligenceArticle.is_high_value.is_(True))

        if date_str and date_str.strip():
            try:
                vn_tz = timezone(timedelta(hours=7))
                d_from = datetime.strptime(date_str.strip(), "%Y-%m-%d").replace(
                    hour=0, minute=0, second=0, microsecond=0, tzinfo=vn_tz
                ).astimezone(timezone.utc)
                d_to = d_from + timedelta(days=1)
                query = query.where(
                    MarketIntelligenceArticle.published_at >= d_from,
                    MarketIntelligenceArticle.published_at < d_to,
                )
            except ValueError:
                pass

        query = query.limit(max(limit, 100))
        result = await self.session.execute(query)
        items = result.scalars().all()
        now = datetime.now(timezone.utc)

        output = []
        for i in items:
            days_left = max(int((i.expires_at - now).total_seconds() / 86400), 0) if i.expires_at else 0
            # Calculate hot_score (0 - 100) for ranking hottest -> least hot
            hot_score = 55.0 if i.impact_level == "HIGH" else (35.0 if i.impact_level == "MEDIUM" else 15.0)
            if i.is_high_value:
                hot_score += 20.0
            if i.etf_net_inflow_usd:
                abs_etf = abs(float(i.etf_net_inflow_usd))
                hot_score += 15.0 if abs_etf >= 100_000_000 else (10.0 if abs_etf >= 30_000_000 else 5.0)
            if i.flow_volume_usd:
                hot_score += 15.0 if float(i.flow_volume_usd) >= 50_000_000 else 8.0
            if i.published_at:
                age_hours = max(0.0, (now - i.published_at).total_seconds() / 3600.0)
                hot_score += max(0.0, 10.0 - min(age_hours / 4.0, 10.0))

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
                "hot_score": round(min(100.0, hot_score), 1),
                "published_at": i.published_at.isoformat() if i.published_at else None,
                "scraped_at": i.created_at.isoformat() if i.created_at else (i.published_at.isoformat() if i.published_at else None),
            })

        if (sort_by or "HOT").upper() == "HOT":
            output.sort(key=lambda x: (x["hot_score"], x["published_at"] or ""), reverse=True)

        return output[:limit]

    async def get_upcoming_macro_and_forecast(self) -> Dict[str, Any]:
        """Return upcoming high-impact macro/ETF calendar events and forward-looking market forecast for planning."""
        now_vn = datetime.now(timezone(timedelta(hours=7)))

        # Compute upcoming key macro dates dynamically relative to current date
        def _next_day(days_ahead: int, hour: int, minute: int = 0) -> datetime:
            return (now_vn + timedelta(days=days_ahead)).replace(hour=hour, minute=minute, second=0, microsecond=0)

        upcoming_events = [
            {
                "id": "up_etf_flow",
                "event_name": "Báo Cáo Dòng Tiền Spot BTC & ETH ETF Hàng Ngày",
                "category": "ETF_FLOW",
                "event_time": _next_day(0 if now_vn.hour < 21 else 1, 21, 30).isoformat(),
                "event_time_display": "21:30 hôm nay (UTC+7)" if now_vn.hour < 21 else "21:30 ngày mai (UTC+7)",
                "impact_level": "HIGH",
                "forecast": "+$180M ~ +$350M Inflow",
                "previous": "+$385.2M (BTC ETF)",
                "expected_impact": "Nếu dòng tiền tổ chức tiếp tục dương >$150M, BTC & ETH thường giữ xu hướng tăng bền vững.",
                "suggested_strategy": "SPOT_BULLISH",
            },
        ]

        # Real upcoming USD high-impact events from the ForexFactory calendar (no synthetic macro dates)
        from src.modules.scraper.multi_source_scraper import MACRO_CALENDAR_CATEGORY
        now_utc = datetime.now(timezone.utc)
        cal_rows = (await self.session.execute(
            select(MarketIntelligenceArticle).where(
                MarketIntelligenceArticle.category == MACRO_CALENDAR_CATEGORY,
                MarketIntelligenceArticle.impact_level == "HIGH",
                MarketIntelligenceArticle.title.like("USD %"),
                MarketIntelligenceArticle.published_at >= now_utc - timedelta(hours=1),
                MarketIntelligenceArticle.published_at <= now_utc + timedelta(days=14),
            ).order_by(MarketIntelligenceArticle.published_at).limit(8)
        )).scalars().all()
        for ev in cal_rows:
            ev_vn = ev.published_at.astimezone(timezone(timedelta(hours=7)))
            upcoming_events.append({
                "id": f"ff_{ev.id}",
                "event_name": ev.title,
                "category": "MACRO_ECONOMIC",
                "event_time": ev_vn.isoformat(),
                "event_time_display": f"{ev_vn.strftime('%d/%m')} • {ev_vn.strftime('%H:%M')} (UTC+7)",
                "impact_level": "HIGH",
                "forecast": ev.forex_forecast or "-",
                "previous": ev.forex_previous or "-",
                "actual": ev.forex_actual,
                "expected_impact": "Tin USD mức HIGH: không mở lệnh mới ±2h; chỉ chiến lược MACRO_NEWS được phép vào sau khi giá xác nhận hướng.",
                "suggested_strategy": "MACRO_NEWS",
            })

        # Synthesize forward-looking forecast from latest DB articles
        recent_articles = await self.get_macro_and_etf_news(limit=20)
        etf_inflows = [a["etf_net_inflow_usd"] for a in recent_articles if a.get("etf_net_inflow_usd") is not None]
        net_etf_sum = sum(etf_inflows) if etf_inflows else 0.0
        high_risk_cnt = sum(1 for a in recent_articles if a.get("impact_level") == "HIGH")

        if not etf_inflows:
            bias = "NEUTRAL"
            confidence = 0
            headline = "Chưa có dữ liệu dòng tiền ETF (cần SOSOVALUE_API_KEY) - không đưa ra dự báo xu hướng."
            plan_hint = "Lập kế hoạch theo kỹ thuật và quản trị rủi ro; xem lịch tin vĩ mô USD bên dưới."
        elif net_etf_sum > 50_000_000:
            bias = "BULLISH"
            confidence = 78
            headline = f"Xu hướng Tích Cực (Bullish): Dòng tiền Spot ETF mua ròng +${net_etf_sum / 1_000_000:.1f}M USD dẫn dắt thị trường."
            plan_hint = "Ưu tiên lập Plan LONG/Spot ở các nhịp điều chỉnh về hỗ trợ EMA20/EMA50 trên BTC, ETH, SOL; giữ 35% vốn dự phòng trước giờ ra tin PCE/NFP."
        elif net_etf_sum < -50_000_000:
            bias = "BEARISH"
            confidence = 72
            headline = f"Cảnh báo Thận Trọng (Bearish): Dòng tiền ETF đang rút ròng -${abs(net_etf_sum) / 1_000_000:.1f}M USD."
            plan_hint = "Hạn chế mở Long đuổi giá, ưu tiên giữ tỷ lệ tiền mặt cao hoặc lập Plan SHORT phòng thủ tại các vùng kháng cự."
        else:
            bias = "VOLATILE"
            confidence = 65
            headline = f"Thị trường Tích Lũy / Chờ Tin Vĩ Mô ({high_risk_cnt} tin High-Impact gần đây)."
            plan_hint = "Lập Plan Swing biên độ vừa phải, đặt SL chặt và hạn chế đòn bẩy lớn sát các mốc tin kinh tế Mỹ lúc 19:30."

        from src.integrations.macro.official_sources import OfficialMacroFetcher
        from src.modules.strategies.macro_actuals import last_status
        from src.integrations.market_data.feeds import RealMarketFeeds
        data_sources = {**OfficialMacroFetcher().key_status(), **RealMarketFeeds().key_status(), **last_status()}

        return {
            "generated_at": now_vn.isoformat(),
            "upcoming_events": upcoming_events,
            "macro_data_sources": data_sources,
            "forecast": {
                "bias": bias,
                "confidence_pct": confidence,
                "headline": headline,
                "actionable_plan_hint": plan_hint,
                "net_etf_flow_usd": net_etf_sum,
            },
        }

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

    async def get_community_directory(
        self,
        date_str: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Return directory of community channels ranked by hotness + top hot forum/alpha signals by date."""
        now_utc = datetime.now(timezone.utc)
        raw_dirs = self.scraper.get_community_alpha_directory()

        # Fetch matching MemeSocialSignals (optionally filtered by date in UTC+7)
        stmt_sig = select(MemeSocialSignal).order_by(desc(MemeSocialSignal.hype_score), desc(MemeSocialSignal.detected_at))
        if date_str and date_str.strip():
            try:
                vn_tz = timezone(timedelta(hours=7))
                d_from = datetime.strptime(date_str.strip(), "%Y-%m-%d").replace(
                    hour=0, minute=0, second=0, microsecond=0, tzinfo=vn_tz
                ).astimezone(timezone.utc)
                d_to = d_from + timedelta(days=1)
                stmt_sig = stmt_sig.where(
                    MemeSocialSignal.detected_at >= d_from,
                    MemeSocialSignal.detected_at < d_to,
                )
            except ValueError:
                pass
        stmt_sig = stmt_sig.limit(60)
        sigs = (await self.session.execute(stmt_sig)).scalars().all()

        # Rank top forum/alpha signals from hottest -> least hot with scraped_at
        hot_posts = []
        sig_count_by_plat: Dict[str, int] = {}
        max_hype_by_plat: Dict[str, float] = {}
        latest_ts_by_plat: Dict[str, str] = {}
        for s in sigs:
            plat_key = (s.source_platform or "").upper()
            sig_count_by_plat[plat_key] = sig_count_by_plat.get(plat_key, 0) + 1
            h_score = float(s.hype_score or 0.0)
            vel = float(s.velocity_pct or 0.0)
            mentions = int(s.mention_count_15m or 0)
            hot_score = round(min(100.0, h_score * 0.7 + min(vel / 10.0, 15.0) + min(mentions / 20.0, 15.0)), 1)
            if h_score > max_hype_by_plat.get(plat_key, 0.0):
                max_hype_by_plat[plat_key] = h_score
            if plat_key not in latest_ts_by_plat and s.detected_at:
                latest_ts_by_plat[plat_key] = s.detected_at.isoformat()

            hot_posts.append({
                "id": s.id,
                "token_symbol": s.token_symbol,
                "token_name": s.token_name,
                "network": s.network,
                "source_platform": s.source_platform,
                "source_url": s.source_url or s.dex_url,
                "raw_content": s.raw_content,
                "hype_score": s.hype_score,
                "velocity_pct": vel,
                "mention_count_15m": mentions,
                "hot_score": hot_score,
                "scraped_at": (s.created_at or s.detected_at or now_utc).isoformat(),
                "detected_at": s.detected_at.isoformat() if s.detected_at else None,
            })
        hot_posts.sort(key=lambda x: (x["hot_score"], x["detected_at"] or ""), reverse=True)

        # Enrich & sort directory channels from hottest -> least hot
        enriched_dirs = []
        for idx, c in enumerate(raw_dirs):
            plat_u = (c.get("platform") or "").upper()
            raw_rating = str(c.get("rating") or "8.0").split("/")[0].strip()
            try:
                rating = float(raw_rating)
            except ValueError:
                rating = 8.0
            prio = str(c.get("priority") or "")
            prio_bonus = 20.0 if "🔥" in prio else (10.0 if "⭐" in prio else 0.0)
            plat_hype_bonus = min(15.0, max_hype_by_plat.get(plat_u, 0.0) * 0.15)
            ch_hot = round(min(100.0, rating * 6.5 + prio_bonus + plat_hype_bonus), 1)
            item = dict(c)
            item["hot_score"] = ch_hot
            item["signals_count"] = sig_count_by_plat.get(plat_u, 0)
            item["scraped_at"] = latest_ts_by_plat.get(plat_u) or now_utc.isoformat()
            enriched_dirs.append(item)

        enriched_dirs.sort(key=lambda x: (x["hot_score"], x["signals_count"]), reverse=True)
        return {
            "communities": enriched_dirs,
            "hot_posts": hot_posts[:24],
            "date": date_str,
        }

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
