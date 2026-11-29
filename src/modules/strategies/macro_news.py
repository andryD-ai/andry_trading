"""MACRO_NEWS strategy: one small, confirmed post-release trade per USD high-impact event.

Timeline around a release at T (times configurable in trade settings):
- T-2h .. T          : no new entries (existing macro-news lockout)
- T .. T+3m          : stay out while price sweeps both sides; the high/low of these candles is the "news range"
- T+3m .. T+20m      : a closed 1m candle beyond the range by >= MACRO_NEWS_BREAK_PCT confirms the direction
                       (if the feed has an actual value whose surprise points the other way, the event is skipped)
- entry              : resting post-only limit at the broken range edge (retest), lifetime 15m, never chased
- stop / targets     : stop at the range midpoint; 50% at 1R then stop to breakeven, rest at MACRO_NEWS_TP_R;
                       time stop 60m (enforced by plan tracking)
- size               : risk <= MACRO_NEWS_RISK_PCT and notional <= MACRO_NEWS_MAX_NOTIONAL_USD

Never straddles the release (two-sided orders are exactly what gets swept both ways).
"""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, List, Optional, Sequence, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import MarketIntelligenceArticle, TrackedTradingPlan
from src.modules.settings.service import TradeSettingsService

logger = get_logger("macro_news_strategy")

STRATEGY = "MACRO_NEWS"
SKIPPED_EVENTS_KEY = "MACRO_NEWS_SKIPPED_EVENTS"
# Risk distance below this (as % of price) would be eaten by round-trip costs (~0.25-0.3%)
MIN_RISK_DISTANCE_PCT = 0.25

# Surprise direction for crypto: +1 means "actual above forecast is bullish", -1 "actual above forecast is bearish"
SURPRISE_RULES = (
    ("UNEMPLOYMENT", +1),          # higher unemployment -> dovish -> bullish
    ("JOBLESS CLAIMS", +1),
    ("CPI", -1), ("PCE", -1), ("PPI", -1),   # hotter inflation -> hawkish -> bearish
    ("NON-FARM", -1), ("NFP", -1),           # stronger jobs -> hawkish -> bearish
    ("FEDERAL FUNDS", -1), ("RATE DECISION", -1),
)


@dataclass
class Candle:
    open_time: datetime
    high: float
    low: float
    close: float


CandleFetcher = Callable[[str, datetime], Awaitable[Sequence[Candle]]]


def parse_macro_number(raw: Optional[str]) -> Optional[float]:
    """'0.3%' -> 0.3, '210K' -> 210000, '-1.2M' -> -1200000; None when unparsable."""
    if not raw:
        return None
    m = re.match(r"^\s*([+-]?\d+(?:\.\d+)?)\s*([KMB%]?)", str(raw).upper())
    if not m:
        return None
    val = float(m.group(1))
    return val * {"K": 1e3, "M": 1e6, "B": 1e9}.get(m.group(2), 1.0)


def surprise_direction(title: str, actual: Optional[str], forecast: Optional[str]) -> Optional[str]:
    """Expected crypto direction from the data surprise (BULLISH / BEARISH), or None when unknown."""
    a, f = parse_macro_number(actual), parse_macro_number(forecast)
    if a is None or f is None or a == f:
        return None
    t = (title or "").upper()
    for key, sign in SURPRISE_RULES:
        if key in t:
            positive = (a > f) == (sign > 0)
            return "BULLISH" if positive else "BEARISH"
    return None


SURPRISE_THRESHOLD_SETTINGS = {
    "INFLATION": ("MACRO_SURPRISE_INFLATION_PP", 0.1),
    "PPI": ("MACRO_SURPRISE_PPI_PP", 0.2),
    "NFP": ("MACRO_SURPRISE_NFP_K", 50.0),
    "UNEMPLOYMENT": ("MACRO_SURPRISE_UNEMPLOYMENT_PP", 0.1),
    "GDP": ("MACRO_SURPRISE_GDP_PP", 0.5),
    "FED": ("MACRO_SURPRISE_FED_PP", 0.125),
}


def surprise_threshold(group: str) -> float:
    key, default = SURPRISE_THRESHOLD_SETTINGS.get(group, ("", 0.0))
    return TradeSettingsService.get_cached_float(key, default) if key else default


def surprise_assessment(events: Sequence[MarketIntelligenceArticle]) -> Tuple[str, Optional[str], str]:
    """
    ("STRONG", direction, note) when at least one release beats/misses its forecast by its threshold and all
    strong surprises point the same way; otherwise ("WEAK", None, note) - in line, unknown or mixed data.
    """
    from src.integrations.macro.official_sources import match_indicator

    strong_dirs = set()
    notes = []
    for ev in events:
        a, f = parse_macro_number(ev.forex_actual), parse_macro_number(ev.forex_forecast)
        if a is None or f is None:
            notes.append(f"{ev.title}: chưa có số")
            continue
        notes.append(f"{ev.title}: {ev.forex_actual} vs dự báo {ev.forex_forecast}")
        spec = match_indicator(ev.title)
        expected = surprise_direction(ev.title, ev.forex_actual, ev.forex_forecast)
        if spec is None or expected is None:
            continue
        thr = surprise_threshold(spec.surprise_group)
        if spec.unit == "K":
            diff = abs(a - f) / 1000.0   # parse_macro_number returns 210K as 210000
        else:
            diff = abs(a - f)
        if diff + 1e-9 >= thr:
            strong_dirs.add(expected)
    note = "; ".join(notes) if notes else "không có số liệu"
    if len(strong_dirs) == 1:
        return "STRONG", next(iter(strong_dirs)), note
    if len(strong_dirs) > 1:
        return "WEAK", None, note + " (số liệu trái chiều)"
    return "WEAK", None, note


def event_key(event: MarketIntelligenceArticle) -> str:
    return f"{STRATEGY}|{event.title}|{event.published_at.astimezone(timezone.utc).isoformat()}"


async def binance_1m_candles(symbol: str, start: datetime) -> List[Candle]:
    from src.integrations.market.binance import BinanceSpotMarketAdapter

    feed = BinanceSpotMarketAdapter()
    rows = await feed.fetch_historical_candles(symbol, timeframe="1m", limit=60, start_time=start)
    return [Candle(open_time=r.timestamp, high=r.high, low=r.low, close=r.close) for r in rows]


class MacroNewsStrategy:
    def __init__(self, session: AsyncSession, portfolio_name: str = "DEFAULT_PAPER",
                 candle_fetcher: Optional[CandleFetcher] = None):
        self.session = session
        self.portfolio_name = portfolio_name
        self.candle_fetcher = candle_fetcher or binance_1m_candles

    @staticmethod
    def settings() -> dict:
        g = TradeSettingsService.get_cached_float
        return {
            "enabled": TradeSettingsService.get_cached_bool("MACRO_NEWS_ENABLED", True),
            "symbol": TradeSettingsService.get_cached_str("MACRO_NEWS_SYMBOL", "BTC/USDT") or "BTC/USDT",
            "wait": g("MACRO_NEWS_WAIT_MINUTES", 3.0),
            "window": g("MACRO_NEWS_WINDOW_MINUTES", 20.0),
            "break_pct": g("MACRO_NEWS_BREAK_PCT", 0.15),
            "ttl": g("MACRO_NEWS_ENTRY_TTL_MINUTES", 15.0),
            "tp_r": g("MACRO_NEWS_TP_R", 1.5),
            "strong_wait": g("MACRO_NEWS_STRONG_WAIT_MINUTES", 1.0),
            "strong_break_pct": g("MACRO_NEWS_STRONG_BREAK_PCT", 0.10),
            "weak_size_factor": max(0.0, min(1.0, g("MACRO_NEWS_WEAK_SIZE_FACTOR", 0.5))),
        }

    async def _already_handled(self, key: str) -> bool:
        import json

        row = (await self.session.execute(
            select(TrackedTradingPlan.id).where(TrackedTradingPlan.news_sources_cited == key).limit(1)
        )).first()
        if row is not None:
            return True
        raw = await TradeSettingsService.get_setting(self.session, SKIPPED_EVENTS_KEY)
        try:
            return key in (json.loads(raw) if raw else [])
        except (TypeError, ValueError):
            return False

    async def run_once(self, now: Optional[datetime] = None) -> Optional[TrackedTradingPlan]:
        """Evaluate released events; create (and rest) at most one confirmed trade. Returns the plan if created."""
        from src.modules.risk.macro_sensor import MacroVolatilitySensor

        cfg = self.settings()
        if not cfg["enabled"]:
            return None
        now = now or datetime.now(timezone.utc)
        released = await MacroVolatilitySensor.usd_high_impact_events(
            self.session, now - timedelta(minutes=cfg["window"]), now - timedelta(minutes=min(cfg["wait"], cfg["strong_wait"]))
        )
        # Several releases at the same minute (e.g. CPI m/m + Core CPI) form one event: use the first per timestamp
        by_time = {}
        for ev in released:
            by_time.setdefault(ev.published_at, []).append(ev)
        for release_time in sorted(by_time):
            events = by_time[release_time]
            key = event_key(events[0])
            if await self._already_handled(key):
                continue
            plan = await self._evaluate_event(events, key, cfg, now)
            if plan is not None:
                return plan
        return None

    async def _evaluate_event(self, events: List[MarketIntelligenceArticle], key: str, cfg: dict,
                              now: datetime) -> Optional[TrackedTradingPlan]:
        release = events[0].published_at.astimezone(timezone.utc)
        try:
            candles = list(await self.candle_fetcher(cfg["symbol"], release))
        except Exception as exc:
            logger.warning("macro_news_candles_unavailable", error=str(exc))
            return None
        closed = sorted((c for c in candles if c.open_time + timedelta(minutes=1) <= now and c.open_time >= release),
                        key=lambda c: c.open_time)

        # Official actual vs forecast decides the mode:
        # STRONG  - a clear surprise: 1-minute news range, smaller break, full size; price must agree with the data
        # WEAK    - in line with forecast / no data (yet): 3-minute range, normal break, reduced size
        mode, data_direction, data_note = surprise_assessment(events)
        if mode == "STRONG":
            wait_min, brk_pct, size_factor = cfg["strong_wait"], cfg["strong_break_pct"], 1.0
        else:
            wait_min, brk_pct, size_factor = cfg["wait"], cfg["break_pct"], cfg["weak_size_factor"]
        if now < release + timedelta(minutes=wait_min) or size_factor <= 0:
            return None
        wait_end = release + timedelta(minutes=wait_min)
        range_candles = [c for c in closed if c.open_time < wait_end]
        after = [c for c in closed if c.open_time >= wait_end]
        if len(range_candles) < max(1, int(wait_min)) or not after:
            return None  # news range not formed yet / nothing closed after it

        r_high = max(c.high for c in range_candles)
        r_low = min(c.low for c in range_candles)
        last = after[-1]
        brk = brk_pct / 100.0
        if last.close >= r_high * (1 + brk):
            direction = "BULLISH"
        elif last.close <= r_low * (1 - brk):
            direction = "BEARISH"
        else:
            return None  # still inside / around the range: keep waiting

        # A clear data surprise must not contradict the confirmed price direction
        if mode == "STRONG" and data_direction != direction:
            logger.info("macro_news_skipped_surprise_conflict", event_title=events[0].title, expected=data_direction,
                        price_direction=direction, data=data_note)
            await self._mark_skipped(events[0], key, f"surprise {data_direction} vs price {direction}")
            return None

        mid = (r_high + r_low) / 2.0
        if direction == "BULLISH":
            entry = r_high
            risk = entry - mid
        else:
            entry = r_low
            risk = mid - entry
        if entry <= 0 or risk / entry * 100.0 < MIN_RISK_DISTANCE_PCT:
            logger.info("macro_news_skipped_range_too_narrow", range_pct=round((r_high - r_low) / entry * 100, 3))
            await self._mark_skipped(events[0], key, "news range too narrow for costs")
            return None
        sign = 1.0 if direction == "BULLISH" else -1.0
        tp1 = entry + sign * risk
        tp2 = entry + sign * risk * cfg["tp_r"]
        band = entry * 0.0005  # tiny zone so the limit sits exactly on the broken edge
        entry_low, entry_high = (entry - band, entry) if direction == "BULLISH" else (entry, entry + band)

        from src.modules.plan_tracking.service import PlanTrackingService

        svc = PlanTrackingService(session=self.session, portfolio_name=self.portfolio_name)
        titles = ", ".join(e.title for e in events)
        plan = await svc.create_plan(
            symbol=cfg["symbol"],
            title=f"Tin vĩ mô {titles[:90]}",
            initial_price=last.close,
            entry_low=entry_low,
            entry_high=entry_high,
            take_profit_1=tp1,
            take_profit_2=tp2,
            stop_loss=mid,
            invalidation_price=mid,
            direction=direction,
            timeframe="1m",
            expires_in_hours=cfg["ttl"] / 60.0,
            risk_reward_ratio=round(cfg["tp_r"], 2),
            thesis=(f"Sau tin {titles} [{mode}: {data_note}]: vùng tin {int(wait_min)} phút {r_low:.2f}-{r_high:.2f}, "
                    f"nến 1m đóng {last.close:.2f} xác nhận hướng {direction}. Chờ giá test lại mép vùng để vào (maker), "
                    f"SL giữa vùng, size {int(size_factor * 100)}% ngân sách tin vĩ mô."),
            technical_reason=f"Mode {mode}; news range {r_low:.2f}-{r_high:.2f}; break close {last.close:.2f} (>= {brk_pct}%).",
            news_catalyst_reason=titles,
            news_sources_cited=key,
            asset_class="MAINSTREAM_ALTCOIN",
            execution_strategy=STRATEGY,
            # allocation_pct = % of the MACRO_NEWS budget (100 = full, 50 = reduced); read by macro_news_size_caps()
            allocation_pct=round(size_factor * 100.0, 2),
            update_if_open=False,
        )
        from src.modules.execution.backend import get_execution_backend

        backend = get_execution_backend(self.session, self.portfolio_name)
        allowed, reason = await backend.entries_allowed(plan)
        if allowed:
            await backend.place_entry_orders(plan, last.close, **PlanTrackingService.macro_news_size_caps(plan))
        logger.info("macro_news_plan_created", plan_code=plan.plan_code, direction=direction, entry=entry,
                    stop=mid, tp1=tp1, tp2=tp2, gate_allowed=allowed, gate_reason=reason)
        return plan

    async def _mark_skipped(self, event: MarketIntelligenceArticle, key: str, why: str) -> None:
        """Remember a skipped event (internal setting, last 100 keys) so it is evaluated only once."""
        import json

        raw = await TradeSettingsService.get_setting(self.session, SKIPPED_EVENTS_KEY)
        try:
            keys = json.loads(raw) if raw else []
        except (TypeError, ValueError):
            keys = []
        if key not in keys:
            keys.append(key)
        await TradeSettingsService.set_setting(
            self.session, key=SKIPPED_EVENTS_KEY, value=json.dumps(keys[-100:], ensure_ascii=False),
            data_type="str", category="state", description="MACRO_NEWS events evaluated and skipped (internal)",
            auto_dump_runtime=False,
        )
        logger.info("macro_news_event_skipped", event_title=event.title, reason=why)
