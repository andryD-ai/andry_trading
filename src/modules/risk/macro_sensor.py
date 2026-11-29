"""Macro Volatility & Market Storm Shield Sensor.
Detects BTC flash crashes (>= 3% in 60m) and high-impact macro news windows (+/- 2h).
"""
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import Dict, Any, List, Optional, Tuple
import re
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import MarketIntelligenceArticle, NewsArticle
from src.modules.settings.service import TradeSettingsService

logger = get_logger("macro_sensor")

# Scheduled macro events that reliably move crypto volatility
MACRO_EVENT_KEYWORDS = ("FOMC", "CPI", "NFP", "NON-FARM", "INTEREST RATE", "POWELL", "FED ", "FEDERAL FUNDS")


class MacroVolatilitySensor:
    """Real-time protective sensor detecting broad market turbulence and macro shockwaves."""

    def __init__(self):
        # In-memory rolling price tracker for BTC: list of (timestamp, price)
        self._btc_price_history: List[Tuple[float, float]] = []
        self._storm_lockout_until: Optional[datetime] = None
        self._last_trip_reason: Optional[str] = None
        self._last_alerted_trip_time: Optional[datetime] = None
        # Daily LLM-driven bucket weights & regime (updated once per day or on regime shift)
        self.daily_market_regime: str = "BALANCED"
        self.daily_bucket_weights: Dict[str, float] = {
            "STABLECOIN": 0.55,
            "MEMECOIN": 0.20,
            "MARGIN": 0.25,
        }
        self.daily_allocation_reason: str = "Mặc định cân bằng theo cấu hình danh mục."

    def record_btc_price(self, price: float, timestamp: Optional[float] = None):
        """Append BTC price to rolling 60-minute window."""
        now_ts = timestamp or datetime.now(timezone.utc).timestamp()
        self._btc_price_history.append((now_ts, price))

        # Evict data points older than 60 minutes (3600 seconds)
        cutoff = now_ts - 3600
        self._btc_price_history = [
            (ts, p) for ts, p in self._btc_price_history if ts >= cutoff
        ]

    def calculate_btc_1h_drop(self, current_price: float) -> Tuple[float, float]:
        """
        Calculate percentage drop from 1-hour peak.
        Returns (drop_pct, peak_price).
        """
        if not self._btc_price_history:
            return 0.0, current_price

        prices = [p for _, p in self._btc_price_history]
        peak_price = max(prices)
        if peak_price <= 0:
            return 0.0, current_price

        drop_pct = ((peak_price - current_price) / peak_price) * 100.0
        return max(0.0, round(drop_pct, 2)), peak_price

    async def check_macro_market_condition(
        self,
        session: AsyncSession,
        btc_current_price: Optional[float] = None,
        drop_threshold_pct: float = 3.0,
        macro_news_window_hours: float = 2.0,
    ) -> Dict[str, Any]:
        """
        Evaluate market volatility against BTC flash crash and High Impact Forex Calendar news.
        Returns status dictionary indicating if market storm lockout is active.
        """
        before = (self._storm_lockout_until, self._last_trip_reason)
        result = await self._check_macro_market_condition(
            session, btc_current_price, drop_threshold_pct, macro_news_window_hours
        )
        if (self._storm_lockout_until, self._last_trip_reason) != before:
            from src.modules.risk.risk_state import persist_risk_state
            await persist_risk_state(session)
        return result

    async def _check_macro_market_condition(
        self,
        session: AsyncSession,
        btc_current_price: Optional[float],
        drop_threshold_pct: float,
        macro_news_window_hours: float,
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)

        # 1. Check existing lockout cooldown
        if self._storm_lockout_until and now < self._storm_lockout_until:
            rem_min = int((self._storm_lockout_until - now).total_seconds() / 60)
            return {
                "is_storm_active": True,
                "trip_reason": self._last_trip_reason,
                "remaining_cooldown_minutes": rem_min,
                "lockout_until": self._storm_lockout_until.isoformat(),
                "btc_1h_drop_pct": 0.0,
                "macro_event_name": None,
            }

        # 2. Check BTC Flash Crash (>= 3.0% drop from 1h peak)
        btc_drop_pct = 0.0
        peak_price = 0.0
        if btc_current_price and btc_current_price > 0:
            self.record_btc_price(btc_current_price, now.timestamp())
            btc_drop_pct, peak_price = self.calculate_btc_1h_drop(btc_current_price)

            if btc_drop_pct >= drop_threshold_pct:
                self._storm_lockout_until = now + timedelta(hours=2)
                self._last_trip_reason = f"BTC_FLASH_CRASH (BTC giảm mạnh -{btc_drop_pct}% trong 60m từ ${peak_price:,.2f} về ${btc_current_price:,.2f})"
                logger.warning(
                    "macro_sensor_btc_flash_crash_tripped",
                    drop_pct=btc_drop_pct,
                    peak=peak_price,
                    curr=btc_current_price,
                )
                return {
                    "is_storm_active": True,
                    "trip_reason": self._last_trip_reason,
                    "remaining_cooldown_minutes": 120,
                    "lockout_until": self._storm_lockout_until.isoformat(),
                    "btc_1h_drop_pct": btc_drop_pct,
                    "macro_event_name": None,
                }

        # 3. Check High-Impact Forex Calendar Red News Window (+/- 2h)
        window_start = now - timedelta(hours=macro_news_window_hours)
        window_end = now + timedelta(hours=macro_news_window_hours)

        articles = await self.usd_high_impact_events(session, window_start, window_end)
        for art in articles:
            self._storm_lockout_until = window_end
            self._last_trip_reason = f"HIGH_IMPACT_MACRO_NEWS ({art.title} trong cửa sổ ±{macro_news_window_hours}h)"
            rem_min = max(1, int((self._storm_lockout_until - now).total_seconds() / 60))
            logger.warning("macro_sensor_macro_news_lockout_tripped", news_title=art.title)
            return {
                "is_storm_active": True,
                "trip_reason": self._last_trip_reason,
                "remaining_cooldown_minutes": rem_min,
                "lockout_until": self._storm_lockout_until.isoformat(),
                "btc_1h_drop_pct": btc_drop_pct,
                "macro_event_name": art.title,
            }

        # Clear active state if calm
        self._storm_lockout_until = None
        self._last_trip_reason = None
        return {
            "is_storm_active": False,
            "trip_reason": None,
            "remaining_cooldown_minutes": 0,
            "lockout_until": None,
            "btc_1h_drop_pct": btc_drop_pct,
            "macro_event_name": None,
        }

    def calculate_btc_1h_volatility_pct(self, current_price: Optional[float] = None) -> float:
        """Calculate total high-low percentage swing over the rolling 60-minute BTC window."""
        prices = [p for _, p in self._btc_price_history]
        if current_price and current_price > 0:
            prices.append(current_price)
        if len(prices) < 2:
            return 0.0
        min_p = min(prices)
        max_p = max(prices)
        if min_p <= 0:
            return 0.0
        return round(((max_p - min_p) / min_p) * 100.0, 2)

    async def evaluate_market_regime_limits(
        self,
        session: AsyncSession,
        btc_current_price: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Evaluate whether today is a high-impact news day or high-volatility market,
        returning dynamic concurrency limits and minimum safety score thresholds.
        """
        now = datetime.now(timezone.utc)
        if btc_current_price and btc_current_price > 0:
            self.record_btc_price(btc_current_price, now.timestamp())

        vol_state = self.volatility_state()
        btc_1h_vol = vol_state["btc_1h_volatility_pct"]
        high_vol_threshold = vol_state["threshold_pct"]
        max_normal = int(TradeSettingsService.get_cached_float("MAX_OPEN_POSITIONS_NORMAL", 5))
        max_extra_elite = int(TradeSettingsService.get_cached_float("MAX_OPEN_EXTRA_ELITE", 1))
        max_news_day = int(TradeSettingsService.get_cached_float("MAX_OPEN_POSITIONS_NEWS_DAY", 3))
        news_min_score = TradeSettingsService.get_cached_float("NEWS_DAY_MIN_SAFETY_SCORE", 72.0)
        risk_normal = TradeSettingsService.get_cached_float("RISK_PER_TRADE_PCT_NORMAL", 0.5)
        risk_volatile = TradeSettingsService.get_cached_float("RISK_PER_TRADE_PCT_VOLATILE", 0.25)
        sl_cap_normal = TradeSettingsService.get_cached_float("MAX_PORTFOLIO_SL_RISK_PCT", 3.0)
        sl_cap_volatile = TradeSettingsService.get_cached_float("MAX_PORTFOLIO_SL_RISK_PCT_VOLATILE", 1.5)

        headlines = await self.find_high_impact_macro_headlines(session, now)

        is_news_day = len(headlines) > 0
        is_storm = vol_state["is_storm"]
        is_high_vol = vol_state["is_high_volatility"]
        is_restricted = is_news_day or is_high_vol

        if is_high_vol:
            regime = "HIGH_VOLATILITY"
            if is_storm:
                reason = f"Khóa bão thị trường: {self._last_trip_reason or 'storm lockout'}"
            else:
                reason = f"Biến động BTC 1h đạt {btc_1h_vol:.2f}% (ngưỡng {high_vol_threshold:.2f}%)"
        elif is_news_day:
            regime = "NEWS_DAY"
            reason = f"Ngày có tin vĩ mô mức HIGH ({headlines[0][:60]})"
        else:
            regime = "NORMAL"
            reason = None

        return {
            "regime": regime,
            "is_news_day": is_news_day,
            "is_high_volatility": is_high_vol,
            "is_storm": is_storm,
            "is_restricted": is_restricted,
            # HIGH_VOLATILITY: no new entries (pending plans stay pending); NEWS_DAY: reduced risk, no meme
            "allow_new_entries": not is_high_vol,
            "allow_meme_entries": not is_restricted,
            "risk_per_trade_pct": risk_volatile if is_restricted else risk_normal,
            "max_portfolio_sl_risk_pct": sl_cap_volatile if is_restricted else sl_cap_normal,
            "reason": reason,
            "btc_1h_volatility_pct": btc_1h_vol,
            "max_open_positions": max_news_day if is_restricted else max_normal,
            "max_extra_elite_slots": 0 if is_restricted else max_extra_elite,
            "min_safety_score": news_min_score if is_restricted else 50.0,
            "news_headlines": headlines[:5],
            "daily_llm_regime": self.daily_market_regime,
            "daily_bucket_weights": dict(self.daily_bucket_weights),
        }

    def volatility_state(self) -> Dict[str, Any]:
        """Cheap in-memory volatility check (no DB): storm lockout or BTC 1h range above threshold."""
        now = datetime.now(timezone.utc)
        btc_1h_vol = self.calculate_btc_1h_volatility_pct()
        threshold = TradeSettingsService.get_cached_float("HIGH_VOLATILITY_1H_PCT", 1.8)
        is_storm = bool(self._storm_lockout_until and now < self._storm_lockout_until)
        return {
            "is_storm": is_storm,
            "is_high_volatility": is_storm or btc_1h_vol >= threshold,
            "btc_1h_volatility_pct": btc_1h_vol,
            "threshold_pct": threshold,
        }

    @staticmethod
    async def usd_high_impact_events(session: AsyncSession, start: datetime, end: datetime) -> List[MarketIntelligenceArticle]:
        """USD HIGH-impact events from the real ForexFactory calendar between start and end (by release time)."""
        stmt = select(MarketIntelligenceArticle).where(
            MarketIntelligenceArticle.category == "FOREX_FACTORY_CALENDAR",
            MarketIntelligenceArticle.impact_level == "HIGH",
            MarketIntelligenceArticle.title.like("USD %"),
            MarketIntelligenceArticle.published_at >= start,
            MarketIntelligenceArticle.published_at <= end,
        ).order_by(MarketIntelligenceArticle.published_at).limit(20)
        return list((await session.execute(stmt)).scalars().all())

    @classmethod
    async def find_high_impact_macro_headlines(cls, session: AsyncSession, now: Optional[datetime] = None) -> List[str]:
        """
        Today's USD HIGH-impact scheduled releases (CPI, NFP, FOMC, PCE...) from the real calendar.
        Generic crypto headlines and the legacy synthetic MACRO_ECONOMIC rows never flag a news day.
        """
        now = now or datetime.now(timezone.utc)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        rows = await cls.usd_high_impact_events(session, day_start, day_start + timedelta(hours=24))
        return [r.title for r in rows]

    def reset_sensor(self):
        """Manually clear storm lockout."""
        self._storm_lockout_until = None
        self._last_trip_reason = None
        self._btc_price_history.clear()
        logger.info("macro_sensor_manually_reset")


# Global Singleton
macro_sensor = MacroVolatilitySensor()
