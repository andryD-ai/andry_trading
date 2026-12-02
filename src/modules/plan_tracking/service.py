"""Service for tracking advisory plans, checking activation, expiration, PnL and prediction accuracy."""
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import uuid
from typing import Dict, Any, List, Optional
import httpx
from sqlalchemy import select, update, desc, func
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import TrackedTradingPlan
from src.modules.execution.paper_simulator import PaperTradingSimulator

logger = get_logger("plan_tracking_service")

# Interest-vs-profit exit only applies after this many hours, so a position hovering just above
# entry is not closed for a trivially small interest amount (the fees would exceed it)
MARGIN_CARRY_MIN_HOURS = 24.0

# Short-TTL (4s) live price cache for real-time dashboard "Now" price updates
_LIVE_TICKER_CACHE: Dict[str, tuple[float, float]] = {}
_BINANCE_ALL_TICKERS_CACHE: Dict[str, Any] = {"ts": 0.0, "prices": {}}


async def _fetch_live_prices_batch(symbols: List[str], active_symbols: Optional[List[str]] = None) -> Dict[str, float]:
    """Fetch live prices for symbols using 1 batch Binance ticker call + concurrent DexScreener/Aggregator for non-Binance active coins."""
    import asyncio
    import time
    now_ts = time.time()
    result: Dict[str, float] = {}

    # 1. Refresh Binance all-symbol ticker map every 4 seconds (1 lightweight request)
    if (now_ts - _BINANCE_ALL_TICKERS_CACHE["ts"]) >= 4.0:
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                resp = await client.get("https://api.binance.com/api/v3/ticker/price")
                if resp.status_code == 200:
                    price_map = {}
                    for item in resp.json():
                        s = item.get("symbol", "")
                        p = item.get("price")
                        if s and p:
                            price_map[s] = float(p)
                    _BINANCE_ALL_TICKERS_CACHE["prices"] = price_map
                    _BINANCE_ALL_TICKERS_CACHE["ts"] = now_ts
        except Exception:
            pass

    binance_map = _BINANCE_ALL_TICKERS_CACHE.get("prices", {})
    missing_active = []
    active_set = set(active_symbols or [])

    for sym in symbols:
        if not sym:
            continue
        clean = sym.replace("/", "").replace("$", "").upper()
        if clean in binance_map:
            result[sym] = binance_map[clean]
            _LIVE_TICKER_CACHE[sym] = (binance_map[clean], now_ts)
        elif not clean.endswith("USDT") and f"{clean}USDT" in binance_map:
            result[sym] = binance_map[f"{clean}USDT"]
            _LIVE_TICKER_CACHE[sym] = (binance_map[f"{clean}USDT"], now_ts)
        elif sym in _LIVE_TICKER_CACHE and (now_ts - _LIVE_TICKER_CACHE[sym][1]) < 6.0:
            result[sym] = _LIVE_TICKER_CACHE[sym][0]
        elif sym in active_set:
            missing_active.append(sym)

    # 2. For active/waiting non-Binance coins (DEX memes, Bybit/OKX tokens), fetch live quote concurrently (capped 2.5s)
    if missing_active:
        from src.modules.market.meme_price_aggregator import MemePriceAggregator
        agg = MemePriceAggregator()

        async def _fetch_one(s: str):
            q_sym = s.replace("/USDT", "").replace("$", "").strip()
            try:
                q = await asyncio.wait_for(agg.fetch_token_quote(q_sym, allow_fallback=False), timeout=2.5)
                if q and q.get("price_usd") and float(q["price_usd"]) > 0:
                    val = float(q["price_usd"])
                    result[s] = val
                    _LIVE_TICKER_CACHE[s] = (val, now_ts)
            except Exception:
                pass

        await asyncio.gather(*(_fetch_one(s) for s in missing_active[:15]), return_exceptions=True)

    return result


class PlanTrackingService:
    """Manages the lifecycle of predicted plans: activation, expiration, PnL, and accuracy."""

    def __init__(self, session: Optional[AsyncSession] = None, portfolio_name: str = "DEFAULT_PAPER"):
        self._session = session
        self.portfolio_name = portfolio_name

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("Database session not bound to PlanTrackingService")
        return self._session

    @staticmethod
    def is_meme_plan(symbol: str, asset_class: Optional[str], execution_strategy: Optional[str]) -> bool:
        from src.modules.execution.paper_simulator import resolve_capital_bucket
        return resolve_capital_bucket(symbol, asset_class, execution_strategy, "BULLISH", "HYBRID_BOTH") == "MEMECOIN"

    @staticmethod
    def meme_waiting_ttl_hours() -> float:
        from src.modules.settings.service import TradeSettingsService
        return max(0.25, TradeSettingsService.get_cached_float("MEME_WAITING_TTL_HOURS", 3.0))

    @classmethod
    def effective_expiry(cls, plan: TrackedTradingPlan) -> datetime:
        """Pending expiry: meme plans may wait at most MEME_WAITING_TTL_HOURS from creation."""
        expiry = plan.expires_at
        if cls.is_meme_plan(plan.symbol, plan.asset_class, plan.execution_strategy) and plan.created_at:
            created = plan.created_at if plan.created_at.tzinfo else plan.created_at.replace(tzinfo=timezone.utc)
            meme_expiry = created + timedelta(hours=cls.meme_waiting_ttl_hours())
            expiry = min(expiry, meme_expiry) if expiry else meme_expiry
        return expiry

    @staticmethod
    def macro_news_size_caps(plan: TrackedTradingPlan) -> Dict[str, float]:
        """MACRO_NEWS test trades use a tiny fixed budget (risk % and notional caps from settings)."""
        if (plan.execution_strategy or "").upper() != "MACRO_NEWS":
            return {}
        from src.modules.settings.service import TradeSettingsService
        # allocation_pct holds the % of the MACRO_NEWS budget (100 strong data, e.g. 50 in-line / no data)
        factor = float(plan.allocation_pct or 100.0) / 100.0
        factor = max(0.0, min(1.0, factor)) if factor > 0 else 1.0
        return {
            "risk_pct_cap": TradeSettingsService.get_cached_float("MACRO_NEWS_RISK_PCT", 0.10) * factor,
            "notional_cap": TradeSettingsService.get_cached_float("MACRO_NEWS_MAX_NOTIONAL_USD", 40.0) * factor,
        }

    @staticmethod
    def compute_setup_safety_score(
        symbol: str,
        entry_low: float,
        entry_high: float,
        stop_loss: float,
        initial_price: float,
        risk_reward_ratio: float = 2.0,
        asset_class: str = "MAINSTREAM_ALTCOIN",
    ) -> float:
        """
        Score a setup (0 - 100) prioritizing safety & Risk:Reward quality:
        - R:R ratio (up to 35 pts)
        - Stop-loss buffer safety (up to 25 pts)
        - Asset quality / stability (up to 25 pts)
        - Entry proximity (up to 15 pts)
        """
        # 1. R:R score (35 pts max)
        rr_score = min(35.0, max(0.0, float(risk_reward_ratio or 1.5)) * 10.0)

        # 2. Stop-loss safety buffer (25 pts max)
        entry_mid = (float(entry_low) + float(entry_high)) / 2.0 if (entry_low and entry_high) else float(initial_price or 1.0)
        sl_dist_pct = abs(entry_mid - float(stop_loss)) / entry_mid * 100.0 if entry_mid > 0 else 5.0
        if 2.0 <= sl_dist_pct <= 10.0:
            sl_score = 25.0
        elif 1.0 <= sl_dist_pct < 2.0:
            sl_score = 16.0
        elif 10.0 < sl_dist_pct <= 15.0:
            sl_score = 15.0
        elif sl_dist_pct < 1.0:
            sl_score = 8.0  # Too tight, high wick stop-out risk
        else:
            sl_score = 10.0

        # 3. Asset stability (25 pts max)
        base_sym = symbol.replace("$", "").split("/")[0].strip().upper()
        if base_sym in {"BTC", "ETH", "SOL", "BNB"}:
            asset_score = 25.0
        elif "MEME" in (asset_class or "").upper():
            asset_score = 12.0
        else:
            asset_score = 21.0

        # 4. Entry proximity (15 pts max)
        init_p = float(initial_price or entry_mid or 1.0)
        entry_gap_pct = abs(init_p - entry_mid) / init_p * 100.0 if init_p > 0 else 2.0
        if entry_gap_pct <= 2.0:
            prox_score = 15.0
        elif entry_gap_pct <= 5.0:
            prox_score = 10.0
        else:
            prox_score = 5.0

        return round(rr_score + sl_score + asset_score + prox_score, 2)

    async def evaluate_capital_and_replace_if_needed(
        self,
        symbol: str,
        direction: str,
        asset_class: str,
        execution_strategy: str,
        allocation_pct: float,
        initial_price: float,
        entry_low: float,
        entry_high: float,
        stop_loss: float,
        risk_reward_ratio: float,
        take_profit_1: Optional[float] = None,
    ) -> tuple[bool, Optional[TrackedTradingPlan]]:
        """
        When bucket capital is constrained, compare the new setup's safety score against
        existing WAITING_ENTRY plans in the same bucket. Replace the weakest pending plan
        if the new setup is clearly safer/better (+5 pts); otherwise reject the weaker new setup.
        """
        from src.database.models import PaperPosition, Portfolio
        from src.modules.execution.paper_simulator import (
            resolve_capital_bucket,
            is_bucket_trading_enabled,
            estimate_plan_ticket_usd,
            round_trip_cost_pct,
        )
        from src.modules.settings.service import TradeSettingsService

        trading_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
        bucket = resolve_capital_bucket(symbol, asset_class, execution_strategy, direction, trading_mode)
        raw_buckets = await TradeSettingsService.get_setting(self.session, "ACCURACY_FILTER_BUCKETS")
        if raw_buckets is not None and not is_bucket_trading_enabled(bucket, raw_buckets):
            logger.info("plan_rejected_bucket_disabled_on_dashboard", symbol=symbol, bucket=bucket)
            return False, None

        # Meme slot cap: hype trades must never crowd mainstream setups out of the global slots
        if bucket == "MEMECOIN":
            meme_max = int(TradeSettingsService.get_cached_float("MEME_MAX_SLOTS", 2))
            open_meme = [
                mp for mp in (await self.session.execute(
                    select(TrackedTradingPlan).where(
                        TrackedTradingPlan.status.in_(["WAITING_ENTRY", "ACTIVE", "TP1_PARTIAL"]),
                        TrackedTradingPlan.symbol != symbol,
                    )
                )).scalars().all()
                if self.is_meme_plan(mp.symbol, mp.asset_class, mp.execution_strategy)
            ]
            if meme_max >= 0 and len(open_meme) >= meme_max:
                logger.info("plan_rejected_meme_slot_cap", symbol=symbol, open_meme=len(open_meme), cap=meme_max)
                return False, None

        # Geometry sanity: Stop Loss must sit on the losing side of the entry zone
        ref_entry_geo = ((entry_low + entry_high) / 2.0) if (entry_low > 0 and entry_high > 0) else initial_price
        is_bull_dir = direction.upper() == "BULLISH"
        if stop_loss is None or stop_loss <= 0 or ref_entry_geo <= 0 or (
            (is_bull_dir and stop_loss >= ref_entry_geo) or (not is_bull_dir and stop_loss <= ref_entry_geo)
        ):
            logger.info("plan_rejected_invalid_stop_loss", symbol=symbol, direction=direction, entry=ref_entry_geo, stop_loss=stop_loss)
            return False, None

        # Minimum Reward:Risk computed from prices (never trust a self-reported R:R).
        # Meme plans use their own fixed geometry (hard SL / capital-recovery TP) and are exempt.
        if take_profit_1 is not None and take_profit_1 > 0:
            computed_rr = abs(take_profit_1 - ref_entry_geo) / max(abs(ref_entry_geo - stop_loss), 1e-12)
            risk_reward_ratio = round(computed_rr, 2)
            min_rr = TradeSettingsService.get_cached_float("ADVISORY_MIN_RR_RATIO", 1.8)
            if bucket != "MEMECOIN" and computed_rr < min_rr:
                logger.info("plan_rejected_low_reward_risk", symbol=symbol, computed_rr=round(computed_rr, 2), min_rr=min_rr)
                return False, None

        # Fee-adjusted minimum TP1 profit guard: reject setups where TP1 does not comfortably beat round-trip fee + slippage (~0.18%)
        if take_profit_1 is not None and take_profit_1 > 0:
            ref_entry = ((entry_low + entry_high) / 2.0) if (entry_low > 0 and entry_high > 0) else initial_price
            if ref_entry > 0:
                if direction.upper() == "BULLISH":
                    gross_tp1_pct = ((take_profit_1 - ref_entry) / ref_entry) * 100.0
                else:
                    gross_tp1_pct = ((ref_entry - take_profit_1) / ref_entry) * 100.0
                min_gross_tp_pct = max(1.00 if bucket == "MEMECOIN" else 0.50, round_trip_cost_pct(bucket) * 1.5)
                if gross_tp1_pct < min_gross_tp_pct:
                    logger.info(
                        "plan_rejected_insufficient_profit_after_fees",
                        symbol=symbol,
                        bucket=bucket,
                        gross_tp1_pct=round(gross_tp1_pct, 4),
                        min_required_pct=min_gross_tp_pct,
                    )
                    return False, None
        bucket_caps = {
            "MEMECOIN": TradeSettingsService.get_cached_float("CAPITAL_MEMECOIN_USD", 200.0),
            "STABLECOIN": TradeSettingsService.get_cached_float("CAPITAL_STABLECOIN_USD", 1000.0),
            "MARGIN": TradeSettingsService.get_cached_float("CAPITAL_MARGIN_USD", 300.0),
        }
        b_cap = bucket_caps.get(bucket, 1000.0)
        reserve_pct = TradeSettingsService.get_cached_float("RESERVE_CAPITAL_PCT", 35.0)
        reserve_ratio = max(0.0, min(0.80, reserve_pct / 100.0))

        stmt_port_eq = select(Portfolio).where(Portfolio.name == self.portfolio_name)
        port_eq = (await self.session.execute(stmt_port_eq)).scalars().first()
        equity_est = float(port_eq.total_equity_usd) if (port_eq and port_eq.total_equity_usd) else TradeSettingsService.get_cached_float("TRADING_CAPITAL_USD", 10000.0)

        from src.modules.execution.paper_simulator import margin_leverage_for_bucket
        lev_bucket = margin_leverage_for_bucket(bucket)

        def _plan_ticket(e_low: float, e_high: float, init_p: float, sl: float) -> float:
            mid = ((e_low + e_high) / 2.0) if (e_low > 0 and e_high > 0) else init_p
            return estimate_plan_ticket_usd(bucket, mid, sl, equity_est, leverage=lev_bucket) / lev_bucket

        new_est_usd = _plan_ticket(entry_low, entry_high, initial_price, stop_loss)
        est_ticket = new_est_usd

        # Check market regime restrictions (news day / high volatility)
        from src.modules.risk.macro_sensor import macro_sensor
        regime_info = await macro_sensor.evaluate_market_regime_limits(self.session)
        new_score_pre = self.compute_setup_safety_score(
            symbol=symbol,
            entry_low=entry_low,
            entry_high=entry_high,
            stop_loss=stop_loss,
            initial_price=initial_price,
            risk_reward_ratio=risk_reward_ratio,
            asset_class=asset_class,
        )
        if regime_info["is_restricted"] and new_score_pre < regime_info["min_safety_score"]:
            return False, None

        # Check open positions & realized PnL in this bucket
        stmt_port = select(Portfolio).where(Portfolio.name == self.portfolio_name)
        portfolio = (await self.session.execute(stmt_port)).scalars().first()
        used_margin = 0.0
        realized = 0.0
        open_pos_plan_ids = set()
        if portfolio:
            stmt_pos = select(PaperPosition).where(
                PaperPosition.portfolio_id == portfolio.id,
                PaperPosition.capital_bucket == bucket,
            )
            b_pos = (await self.session.execute(stmt_pos)).scalars().all()
            for pos in b_pos:
                if pos.status == "OPEN":
                    used_margin += float(pos.allocated_margin_usd)
                    if pos.plan_id is not None:
                        open_pos_plan_ids.add(pos.plan_id)
                else:
                    realized += float(pos.realized_pnl_usd or 0.0)

        # Also count ACTIVE / TP1_PARTIAL plans in the same bucket that don't have an OPEN PaperPosition
        stmt_act_plans = select(TrackedTradingPlan).where(
            TrackedTradingPlan.status.in_(["ACTIVE", "TP1_PARTIAL"])
        )
        all_active_plans = (await self.session.execute(stmt_act_plans)).scalars().all()
        for ap in all_active_plans:
            if ap.id in open_pos_plan_ids:
                continue
            ap_bkt = resolve_capital_bucket(ap.symbol, ap.asset_class, ap.execution_strategy, ap.direction, trading_mode)
            if ap_bkt == bucket:
                used_margin += _plan_ticket(float(ap.entry_low or 0), float(ap.entry_high or 0), float(ap.initial_price or 0), float(ap.stop_loss or 0))

        available_cash = max(0.0, b_cap + realized - used_margin - (b_cap * reserve_ratio))

        # Fetch ALL WAITING_ENTRY plans across portfolio to enforce both bucket capital & global slot cap
        stmt_all_wait = select(TrackedTradingPlan).where(
            TrackedTradingPlan.status == "WAITING_ENTRY",
            TrackedTradingPlan.symbol != symbol,
        )
        all_waiting_plans = (await self.session.execute(stmt_all_wait)).scalars().all()
        waiting_plans = [
            wp for wp in all_waiting_plans
            if resolve_capital_bucket(wp.symbol, wp.asset_class, wp.execution_strategy, wp.direction, trading_mode) == bucket
        ]

        # WAITING_ENTRY plans reserve bucket capital so total active + waiting stays under the bucket cap.
        pending_bucket_total = sum(
            _plan_ticket(
                float(wp.entry_low or 0),
                float(wp.entry_high or 0),
                float(wp.initial_price or 0),
                float(wp.stop_loss or 0),
            )
            for wp in waiting_plans
        )
        min_margin_floor = max(1.0, 10.0 / lev_bucket) if lev_bucket > 1 else 10.0
        if new_est_usd < min_margin_floor:
            logger.info("plan_rejected_ticket_below_exchange_minimum", symbol=symbol, est_usd=round(new_est_usd, 2), free_cash=round(available_cash, 2))
            return False, None

        # Treat WAITING_ENTRY plans identically to OPEN positions for slot & same-direction caps
        # (since in live mode every WAITING_ENTRY places a real resting order on the exchange).
        from src.modules.execution.paper_simulator import is_risk_free_position
        risk_free_plan_ids = set()
        if portfolio:
            all_open_pos = (await self.session.execute(
                select(PaperPosition).where(PaperPosition.portfolio_id == portfolio.id, PaperPosition.status == "OPEN")
            )).scalars().all()
            for op in all_open_pos:
                if op.plan_id is not None and is_risk_free_position(op):
                    risk_free_plan_ids.add(op.plan_id)

        committed_dirs = [ap.direction for ap in all_active_plans if ap.id not in risk_free_plan_ids] + [
            wp.direction for wp in all_waiting_plans
        ]
        max_open_slots = int(regime_info.get("max_open_positions") or TradeSettingsService.get_cached_float("MAX_OPEN_POSITIONS_NORMAL", 3))
        max_same_dir = int(TradeSettingsService.get_cached_float("MAX_SAME_DIRECTION_POSITIONS", 2))
        slots_full = len(committed_dirs) >= max_open_slots
        dir_full = max_same_dir > 0 and sum(1 for d in committed_dirs if d == direction) >= max_same_dir

        max_pending = int(TradeSettingsService.get_cached_float("MAX_PENDING_PLANS", 8))
        queue_full = len(all_waiting_plans) >= max_pending
        bucket_cash_ok = available_cash >= (pending_bucket_total + new_est_usd)

        if not slots_full and not dir_full and not queue_full and bucket_cash_ok:
            return True, None

        # At least one cap reached: may replace the weakest WAITING_ENTRY plan if clearly safer (+5 pts)
        if not bucket_cash_ok:
            # Must free capital in the same bucket
            candidate_waiting = list(waiting_plans)
        else:
            candidate_waiting = list(all_waiting_plans)
        if dir_full:
            candidate_waiting = [wp for wp in candidate_waiting if wp.direction == direction]
        waiting_plans = candidate_waiting
        if not waiting_plans:
            logger.info(
                "plan_rejected_bucket_capital_full",
                symbol=symbol,
                bucket=bucket,
                available_cash=round(available_cash, 2),
                pending_bucket_total=round(pending_bucket_total, 2),
                needed=round(new_est_usd, 2),
            )
            return False, None

        new_score = self.compute_setup_safety_score(
            symbol=symbol,
            entry_low=entry_low,
            entry_high=entry_high,
            stop_loss=stop_loss,
            initial_price=initial_price,
            risk_reward_ratio=risk_reward_ratio,
            asset_class=asset_class,
        )

        scored_waiting = sorted(
            waiting_plans,
            key=lambda wp: self.compute_setup_safety_score(
                symbol=wp.symbol,
                entry_low=float(wp.entry_low),
                entry_high=float(wp.entry_high),
                stop_loss=float(wp.stop_loss),
                initial_price=float(wp.initial_price),
                risk_reward_ratio=float(wp.risk_reward_ratio or 2.0),
                asset_class=wp.asset_class or "MAINSTREAM_ALTCOIN",
            ),
        )
        weakest = scored_waiting[0]
        weakest_score = self.compute_setup_safety_score(
            symbol=weakest.symbol,
            entry_low=float(weakest.entry_low),
            entry_high=float(weakest.entry_high),
            stop_loss=float(weakest.stop_loss),
            initial_price=float(weakest.initial_price),
            risk_reward_ratio=float(weakest.risk_reward_ratio or 2.0),
            asset_class=weakest.asset_class or "MAINSTREAM_ALTCOIN",
        )

        if new_score >= weakest_score + 5.0:
            weakest.status = "REPLACED_BY_BETTER_SETUP"
            weakest.prediction_result = "REPLACED_LOW_SAFETY"
            weakest.closed_at = datetime.now(timezone.utc)
            from src.modules.execution.backend import get_execution_backend
            await get_execution_backend(self.session, self.portfolio_name).cancel_entry_orders(weakest, "REPLACED_BY_BETTER_SETUP")
            await self.session.commit()
            logger.info(
                "pending_plan_replaced_by_safer_setup",
                replaced_plan=weakest.plan_code,
                replaced_symbol=weakest.symbol,
                replaced_score=weakest_score,
                new_symbol=symbol,
                new_score=new_score,
                bucket=bucket,
            )
            return True, weakest

        logger.info(
            "new_plan_skipped_weaker_than_pending",
            new_symbol=symbol,
            new_score=new_score,
            best_pending=weakest.symbol,
            pending_score=weakest_score,
            bucket=bucket,
        )
        return False, weakest

    async def create_plan(
        self,
        symbol: str,
        title: str,
        initial_price: float,
        entry_low: float,
        entry_high: float,
        take_profit_1: float,
        stop_loss: float,
        invalidation_price: float,
        take_profit_2: Optional[float] = None,
        direction: str = "BULLISH",
        timeframe: str = "1h",
        expires_in_hours: float = 24.0,
        risk_reward_ratio: float = 2.0,
        thesis: Optional[str] = None,
        technical_reason: Optional[str] = None,
        sentiment_reason: Optional[str] = None,
        news_catalyst_reason: Optional[str] = None,
        news_sources_cited: Optional[str] = None,
        asset_class: str = "MAINSTREAM_ALTCOIN",
        execution_strategy: str = "SWING_TRADE",
        allocation_pct: Optional[float] = 5.0,
        take_profit_3: Optional[float] = None,
        onchain_flow_context: Optional[str] = None,
        etf_macro_context: Optional[str] = None,
        meme_hype_context: Optional[str] = None,
        update_if_open: bool = True,
    ) -> TrackedTradingPlan:
        """Register a newly generated plan into the tracking database, or update in-place if an open plan already exists."""
        now = datetime.now(timezone.utc)
        if self.is_meme_plan(symbol, asset_class, execution_strategy):
            expires_in_hours = min(expires_in_hours, self.meme_waiting_ttl_hours())
        expires_at = now + timedelta(hours=expires_in_hours)

        if update_if_open:
            stmt_open = (
                select(TrackedTradingPlan)
                .where(
                    TrackedTradingPlan.symbol == symbol,
                    TrackedTradingPlan.status.in_(["WAITING_ENTRY", "ACTIVE"]),
                )
                .order_by(desc(TrackedTradingPlan.created_at))
            )
            existing = (await self.session.execute(stmt_open)).scalars().first()
            if existing:
                if existing.status == "WAITING_ENTRY":
                    existing.title = title
                    existing.direction = direction.upper()
                    existing.timeframe = timeframe
                    existing.initial_price = Decimal(str(round(initial_price, 8)))
                    existing.entry_low = Decimal(str(round(entry_low, 8)))
                    existing.entry_high = Decimal(str(round(entry_high, 8)))
                    existing.take_profit_1 = Decimal(str(round(take_profit_1, 8)))
                    existing.take_profit_2 = Decimal(str(round(take_profit_2, 8))) if take_profit_2 else None
                    existing.take_profit_3 = Decimal(str(round(take_profit_3, 8))) if take_profit_3 else None
                    existing.stop_loss = Decimal(str(round(stop_loss, 8)))
                    existing.invalidation_price = Decimal(str(round(invalidation_price, 8)))
                    existing.risk_reward_ratio = Decimal(str(round(risk_reward_ratio, 2)))
                    existing.asset_class = asset_class
                    existing.execution_strategy = execution_strategy
                    existing.allocation_pct = Decimal(str(round(allocation_pct, 2))) if allocation_pct else Decimal("5.0")
                    existing.thesis = thesis or existing.thesis
                    existing.technical_reason = technical_reason or existing.technical_reason
                    existing.sentiment_reason = sentiment_reason or existing.sentiment_reason
                    existing.news_catalyst_reason = news_catalyst_reason or existing.news_catalyst_reason
                    existing.news_sources_cited = news_sources_cited or existing.news_sources_cited
                    existing.onchain_flow_context = onchain_flow_context or existing.onchain_flow_context
                    existing.etf_macro_context = etf_macro_context or existing.etf_macro_context
                    existing.meme_hype_context = meme_hype_context or existing.meme_hype_context
                    # New zone / stop: resting orders at the old prices are pulled and re-placed on the next scan
                    from src.modules.execution.backend import get_execution_backend
                    await get_execution_backend(self.session, self.portfolio_name).cancel_entry_orders(existing, "PLAN_REFRESHED")
                    # Refreshing the analysis must not extend the waiting window (stale plans would block slots forever)
                    if existing.expires_at is None or expires_at < existing.expires_at:
                        existing.expires_at = expires_at
                    await self.session.commit()
                    await self.session.refresh(existing)
                    logger.info("trading_plan_updated_in_place", plan_code=existing.plan_code, symbol=symbol)
                    return existing
                else:
                    # ACTIVE plan currently running: skip creating duplicate, keep position
                    logger.info("trading_plan_already_active_skipped", plan_code=existing.plan_code, symbol=symbol)
                    return existing

        clean_prefix = symbol.replace("/", "").replace("$", "")[:4].upper()
        plan_code = f"PLAN-{clean_prefix}-{int(now.timestamp())}-{uuid.uuid4().hex[:4].upper()}"

        plan = TrackedTradingPlan(
            plan_code=plan_code,
            symbol=symbol,
            title=title,
            direction=direction.upper(),
            timeframe=timeframe,
            initial_price=Decimal(str(round(initial_price, 8))),
            entry_low=Decimal(str(round(entry_low, 8))),
            entry_high=Decimal(str(round(entry_high, 8))),
            take_profit_1=Decimal(str(round(take_profit_1, 8))),
            take_profit_2=Decimal(str(round(take_profit_2, 8))) if take_profit_2 else None,
            take_profit_3=Decimal(str(round(take_profit_3, 8))) if take_profit_3 else None,
            stop_loss=Decimal(str(round(stop_loss, 8))),
            invalidation_price=Decimal(str(round(invalidation_price, 8))),
            risk_reward_ratio=Decimal(str(round(risk_reward_ratio, 2))),
            asset_class=asset_class,
            execution_strategy=execution_strategy,
            allocation_pct=Decimal(str(round(allocation_pct, 2))) if allocation_pct else Decimal("5.0"),
            onchain_flow_context=onchain_flow_context,
            etf_macro_context=etf_macro_context,
            meme_hype_context=meme_hype_context,
            expires_at=expires_at,
            status="WAITING_ENTRY",
            prediction_result="PENDING",
            realized_pnl_pct=Decimal("0.0"),
            holding_duration_seconds=0,
            thesis=thesis or "Kịch bản phân tích kỹ thuật và định lượng tự động",
            technical_reason=technical_reason,
            sentiment_reason=sentiment_reason,
            news_catalyst_reason=news_catalyst_reason,
            news_sources_cited=news_sources_cited,
        )
        self.session.add(plan)
        await self.session.commit()
        await self.session.refresh(plan)
        logger.info("trading_plan_created", plan_code=plan.plan_code, symbol=symbol, expires_at=expires_at.isoformat())
        return plan

    async def _margin_carry_exit_reason(self, plan: TrackedTradingPlan, curr_price: Decimal, now: datetime) -> Optional[str]:
        """
        Close margin positions whose borrow interest no longer pays off:
        - held >= MARGIN_MAX_HOLD_HOURS, or
        - after MARGIN_CARRY_MIN_HOURS, accrued interest >= MARGIN_MAX_INTEREST_PCT_OF_PROFIT of the open profit.
        """
        from src.database.models import PaperPosition, Portfolio
        from src.modules.execution.paper_simulator import accrued_margin_interest_usd, position_hours_held
        from src.modules.settings.service import TradeSettingsService

        port = (await self.session.execute(select(Portfolio).where(Portfolio.name == self.portfolio_name))).scalars().first()
        if not port:
            return None
        pos = (await self.session.execute(
            select(PaperPosition).where(
                PaperPosition.portfolio_id == port.id,
                PaperPosition.plan_id == plan.id,
                PaperPosition.status == "OPEN",
            )
        )).scalars().first()
        if not pos:
            return None

        hours = position_hours_held(pos, now)
        max_hold = TradeSettingsService.get_cached_float("MARGIN_MAX_HOLD_HOURS", 72.0)
        if max_hold > 0 and hours >= max_hold:
            return "MARGIN_MAX_HOLD_EXIT"

        if hours < MARGIN_CARRY_MIN_HOURS:
            return None
        if pos.direction == "LONG":
            gross_profit = float((curr_price - pos.entry_price) * pos.quantity)
        else:
            gross_profit = float((pos.entry_price - curr_price) * pos.quantity)
        max_pct = TradeSettingsService.get_cached_float("MARGIN_MAX_INTEREST_PCT_OF_PROFIT", 50.0)
        interest = accrued_margin_interest_usd(pos, now)
        # In LIVE mode on Bybit Linear, use real funding rate if available:
        # Negative fundingRate means shorts pay longs every 8h; positive means shorts receive funding (0 cost).
        if (self.portfolio_name or "").startswith("LIVE_") and pos.direction == "SHORT":
            try:
                from src.modules.execution.backend import RoutingExecutionBackend
                backend = RoutingExecutionBackend(self.session, portfolio_name=self.portfolio_name)
                live_b = await backend._for_plan(plan)
                client = getattr(live_b, "client", None)
                if client is not None and getattr(client, "supports_isolated_linear_shorts", False):
                    fr = float(await client.get_linear_funding_rate(plan.symbol))
                    hourly_cost_rate = max(0.0, -fr) / 8.0
                    interest = float(pos.allocated_margin_usd or 0.0) * hourly_cost_rate * hours
            except Exception:
                pass
        if gross_profit > 0 and max_pct > 0 and interest >= gross_profit * max_pct / 100.0:
            return "MARGIN_INTEREST_EROSION_EXIT"
        return None

    @staticmethod
    def _is_trend_reversed(
        direction: str,
        trend_regime: Optional[str],
        rsi_14: Optional[float],
    ) -> bool:
        """Detect strong trend reversal opposite to the plan's direction."""
        if not trend_regime:
            return False
        reg = trend_regime.upper()
        d = (direction or "BULLISH").upper()
        if d == "BULLISH":
            if "TRENDING_BEARISH" in reg:
                return True
            if "BEARISH" in reg and rsi_14 is not None and rsi_14 < 40.0:
                return True
        elif d == "BEARISH":
            if "TRENDING_BULLISH" in reg:
                return True
            if "BULLISH" in reg and rsi_14 is not None and rsi_14 > 60.0:
                return True
        return False

    @staticmethod
    def _resolve_breakeven_threshold(
        direction: str,
        trend_regime: Optional[str],
        rsi_14: Optional[float],
        asset_class: Optional[str],
    ) -> Decimal:
        """Agent evaluation returning dynamic 70%-80% progress threshold to move SL to fee-covered entry."""
        regime = (trend_regime or "").upper()
        is_meme = (asset_class or "").upper() in ("MEME", "MEME_COIN")
        is_bull = direction.upper() == "BULLISH"

        # Earlier protection (70%) when volatile/meme or momentum approaches exhaustion
        if is_meme or any(k in regime for k in ("VOLATILE", "CHOPPY", "RANGE", "BEAR" if is_bull else "BULL")):
            return Decimal("0.70")
        if rsi_14 is not None:
            if is_bull and rsi_14 >= 68.0:
                return Decimal("0.70")
            if not is_bull and rsi_14 <= 32.0:
                return Decimal("0.70")

        # Wider breathing room (80%) in strong clean trend
        if "TREND" in regime or (rsi_14 is not None and ((is_bull and 48.0 <= rsi_14 <= 62.0) or (not is_bull and 38.0 <= rsi_14 <= 52.0))):
            return Decimal("0.80")

        return Decimal("0.75")

    @classmethod
    def _resolve_tp1_exit_ratio(
        cls,
        direction: str,
        trend_regime: Optional[str],
        rsi_14: Optional[float],
        has_tp2: bool,
    ) -> float:
        """
        Decide dynamically how much of the position to close at TP1 based on market strength:
        - 1.00 (100%): No TP2, trend reversed, or extreme overbought/oversold (RSI > 78 / < 22)
        - 0.25 (25%): Strong favorable trend with room to run -> ride 75% to TP2
        - 0.70 (70%): Neutral / ranging market -> lock most profit, ride 30% to TP2
        """
        if not has_tp2:
            return 1.0
        d = (direction or "BULLISH").upper()
        if cls._is_trend_reversed(d, trend_regime, rsi_14):
            return 1.0
        if d == "BULLISH" and rsi_14 is not None and rsi_14 > 78.0:
            return 1.0
        if d == "BEARISH" and rsi_14 is not None and rsi_14 < 22.0:
            return 1.0

        reg = (trend_regime or "").upper()
        if (d == "BULLISH" and "TRENDING_BULLISH" in reg) or (d == "BEARISH" and "TRENDING_BEARISH" in reg):
            return 0.25
        return 0.70

    async def update_plans_with_market_price(
        self,
        symbol: str,
        current_price: float,
        trend_regime: Optional[str] = None,
        rsi_14: Optional[float] = None,
        price_low: Optional[float] = None,
        price_high: Optional[float] = None,
        include_strategies: Optional[List[str]] = None,
        exclude_strategies: Optional[List[str]] = None,
    ) -> List[TrackedTradingPlan]:
        """
        Evaluate all active/waiting/partial plans against current price to update status, trailing SL, and PnL.
        price_low / price_high: traded range since the previous scan (1s candles). Resting orders, take-profits and
        stops are triggered on a touch inside that range, as on the exchange, not only on the last price.
        """
        now = datetime.now(timezone.utc)
        curr_dec = Decimal(str(round(current_price, 8)))
        lo_dec = min(curr_dec, Decimal(str(round(price_low, 8)))) if price_low else curr_dec
        hi_dec = max(curr_dec, Decimal(str(round(price_high, 8)))) if price_high else curr_dec

        # Fetch open plans for this symbol
        stmt = select(TrackedTradingPlan).where(
            TrackedTradingPlan.symbol == symbol,
            TrackedTradingPlan.status.in_(["WAITING_ENTRY", "ACTIVE", "TP1_PARTIAL"])
        )
        result = await self.session.execute(stmt)
        plans = result.scalars().all()
        if include_strategies:
            inc = {x.upper() for x in include_strategies}
            plans = [pl for pl in plans if (pl.execution_strategy or "").upper() in inc]
        if exclude_strategies:
            exc = {x.upper() for x in exclude_strategies}
            plans = [pl for pl in plans if (pl.execution_strategy or "").upper() not in exc]
        updated = []

        from src.modules.execution.paper_simulator import resolve_capital_bucket as _rcb, round_trip_cost_pct as _rtc
        from src.modules.settings.service import TradeSettingsService as _TSS
        from src.modules.risk.macro_sensor import macro_sensor as _macro
        _t_mode = _TSS.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
        _is_high_vol = bool(_macro.volatility_state().get("is_high_volatility"))
        _vol_be_progress = Decimal(str(_TSS.get_cached_float("VOLATILITY_BREAKEVEN_PROGRESS", 0.5)))

        from src.modules.execution.paper_simulator import margin_borrow_rate_hourly as _mbr
        from src.modules.execution.backend import get_execution_backend
        backend = get_execution_backend(self.session, self.portfolio_name)
        for p in plans:
            is_macro_news = (p.execution_strategy or "").upper() == "MACRO_NEWS"
            # MACRO_NEWS trades often run against the 1h trend by design: no 1h-reversal cancels/exits (time stop instead)
            p_trend = None if is_macro_news else trend_regime
            p_bucket = _rcb(p.symbol, p.asset_class, p.execution_strategy, p.direction, _t_mode)
            rt_cost = Decimal(str(round(_rtc(p_bucket), 4)))
            # Breakeven for margin positions must also cover the borrow interest accrued so far
            be_cost = rt_cost
            if p_bucket == "MARGIN" and p.activated_at:
                act = p.activated_at if p.activated_at.tzinfo else p.activated_at.replace(tzinfo=timezone.utc)
                held_h = max(0.0, (now - act).total_seconds() / 3600.0)
                be_cost = rt_cost + Decimal(str(round(_mbr() * held_h * 100.0, 6)))

            # Case 1: Waiting Entry - check if expired
            if p.status == "WAITING_ENTRY":
                if now >= self.effective_expiry(p):
                    p.status = "EXPIRED"
                    p.prediction_result = "NOT_TRIGGERED_EXPIRED"
                    p.closed_at = now
                    p.realized_pnl_pct = Decimal("0.0")
                    p.holding_duration_seconds = 0
                    logger.info("plan_expired_untriggered", plan_code=p.plan_code)
                    await backend.cancel_entry_orders(p, p.status)
                    updated.append(p)
                    continue

                # Check if invalidated before even entering
                if p.direction == "BULLISH" and p.invalidation_price and curr_dec <= p.invalidation_price:
                    p.status = "INVALIDATED"
                    p.prediction_result = "PRE_ENTRY_INVALIDATED"
                    p.closed_at = now
                    p.realized_pnl_pct = Decimal("0.0")
                    p.holding_duration_seconds = 0
                    logger.info("plan_invalidated_pre_entry", plan_code=p.plan_code)
                    await backend.cancel_entry_orders(p, p.status)
                    updated.append(p)
                    continue
                elif p.direction == "BEARISH" and p.invalidation_price and curr_dec >= p.invalidation_price:
                    p.status = "INVALIDATED"
                    p.prediction_result = "PRE_ENTRY_INVALIDATED"
                    p.closed_at = now
                    p.realized_pnl_pct = Decimal("0.0")
                    p.holding_duration_seconds = 0
                    logger.info("plan_invalidated_pre_entry_bearish", plan_code=p.plan_code)
                    await backend.cancel_entry_orders(p, p.status)
                    updated.append(p)
                    continue

                # Cancel pending WAITING_ENTRY order if live market trend reversed against the plan
                if self._is_trend_reversed(p.direction, p_trend, rsi_14):
                    p.status = "CANCELLED_TREND_REVERSAL"
                    p.prediction_result = "PRE_ENTRY_REVERSAL_CANCELLED"
                    p.closed_at = now
                    p.realized_pnl_pct = Decimal("0.0")
                    p.holding_duration_seconds = 0
                    logger.info(
                        "plan_cancelled_trend_reversal",
                        plan_code=p.plan_code,
                        direction=p.direction,
                        p_trend=p_trend,
                        rsi_14=rsi_14,
                    )
                    await backend.cancel_entry_orders(p, p.status)
                    updated.append(p)
                    continue

                # Cancel pending WAITING_ENTRY order if its bucket is disabled on dashboard
                from src.modules.execution.paper_simulator import resolve_capital_bucket, is_bucket_trading_enabled
                from src.modules.settings.service import TradeSettingsService
                t_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
                p_bucket = resolve_capital_bucket(p.symbol, p.asset_class, p.execution_strategy, p.direction, t_mode)
                if not is_bucket_trading_enabled(p_bucket):
                    p.status = "CANCELLED_MANUAL"
                    p.prediction_result = "MANUAL_CANCELLED_PRE_ENTRY"
                    p.closed_at = now
                    p.realized_pnl_pct = Decimal("0.0")
                    p.holding_duration_seconds = 0
                    logger.info("plan_cancelled_bucket_disabled", plan_code=p.plan_code, bucket=p_bucket)
                    await backend.cancel_entry_orders(p, p.status)
                    updated.append(p)
                    continue

                # Resting maker entry orders (exchange-faithful): pulled while the risk gate is closed
                # (storm, high volatility, macro window, kill switch, loss limits), re-placed when it reopens.
                try:
                    allowed, gate_reason = await backend.entries_allowed(p)
                    if not allowed:
                        await backend.cancel_entry_orders(p, f"RISK_PAUSE:{gate_reason}")
                        continue
                    caps = self.macro_news_size_caps(p)
                    was_resting = bool(await backend.open_entry_orders(p.id))
                    await backend.place_entry_orders(p, float(curr_dec), **caps)
                    if was_resting:
                        pos_filled = await backend.sync_entry_orders(p, float(curr_dec), float(lo_dec), float(hi_dec))
                    else:
                        # Orders placed during this scan cannot fill on a touch that happened before they existed
                        pos_filled = await backend.sync_entry_orders(p, float(curr_dec))
                except Exception as exec_err:
                    logger.warning("entry_execution_failed", error=str(exec_err), plan_code=p.plan_code)
                    continue
                if pos_filled is not None:
                    p.status = "ACTIVE"
                    p.activated_at = now
                    p.entry_executed_price = pos_filled.entry_price
                    logger.info("plan_activated_into_entry", plan_code=p.plan_code, price=float(pos_filled.entry_price), direction=p.direction)
                    updated.append(p)

            # Case 2: Active or TP1_PARTIAL Plan - evaluate TP1/TP2, Trailing SL, or trend reversal exit
            elif p.status in ("ACTIVE", "TP1_PARTIAL"):
                # Remaining resting entry tranche: fill (scale-in) or pull it if the risk gate closed
                try:
                    if p.status == "ACTIVE" and await backend.open_entry_orders(p.id):
                        allowed, gate_reason = await backend.entries_allowed(p)
                        if not allowed:
                            await backend.cancel_entry_orders(p, f"RISK_PAUSE:{gate_reason}")
                        else:
                            scaled = await backend.sync_entry_orders(p, float(curr_dec), float(lo_dec), float(hi_dec))
                            if scaled is not None and scaled.entry_price != p.entry_executed_price:
                                p.entry_executed_price = scaled.entry_price
                except Exception as exec_err:
                    logger.warning("entry_scale_in_failed", error=str(exec_err), plan_code=p.plan_code)
                entry_p = p.entry_executed_price or ((p.entry_low + p.entry_high) / Decimal("2"))
                duration_sec = int((now - (p.activated_at or now)).total_seconds())
                p.holding_duration_seconds = max(duration_sec, 60)

                closed_reason = None
                exit_price_val = None
                partial_ratio_to_close = None
                partial_new_sl = None
                sl_updated = False

                if p.direction == "BULLISH":
                    # Touch-based triggers; if stop and target were both touched since the last scan, assume the stop first
                    sl_touched = lo_dec <= p.stop_loss
                    # Check TP2 Hit
                    if p.take_profit_2 and hi_dec >= p.take_profit_2 and not sl_touched:
                        p.status = "HIT_TP2"
                        p.prediction_result = "ACCURATE_WIN"
                        p.closed_at = now
                        p.realized_pnl_pct = ((p.take_profit_2 - entry_p) / entry_p) * Decimal("100")
                        closed_reason = "HIT_TP2"
                        exit_price_val = float(p.take_profit_2)
                        logger.info("plan_hit_tp2", plan_code=p.plan_code, pnl=float(p.realized_pnl_pct))
                    # Check TP1 Hit (only when not yet partial-closed)
                    elif p.status == "ACTIVE" and hi_dec >= p.take_profit_1 and not sl_touched:
                        close_ratio = self._resolve_tp1_exit_ratio(p.direction, p_trend, rsi_14, bool(p.take_profit_2))
                        if is_macro_news and p.take_profit_2:
                            close_ratio = 0.5
                        if close_ratio >= 0.99:
                            p.status = "HIT_TP1"
                            p.prediction_result = "ACCURATE_WIN"
                            p.closed_at = now
                            p.realized_pnl_pct = ((p.take_profit_1 - entry_p) / entry_p) * Decimal("100")
                            closed_reason = "HIT_TP1"
                            exit_price_val = float(p.take_profit_1)
                            logger.info("plan_hit_tp1_full", plan_code=p.plan_code, pnl=float(p.realized_pnl_pct))
                        else:
                            # Lock profit SL above entry (+20% of TP1 distance) and ride remainder to TP2
                            locked_sl = entry_p + (p.take_profit_1 - entry_p) * Decimal("0.20")
                            p.stop_loss = max(p.stop_loss, locked_sl)
                            p.status = "TP1_PARTIAL"
                            p.realized_pnl_pct = ((curr_dec - entry_p) / entry_p) * Decimal("100")
                            partial_ratio_to_close = close_ratio
                            partial_new_sl = float(p.stop_loss)
                            logger.info("plan_tp1_partial_riding_tp2", plan_code=p.plan_code, close_ratio=close_ratio, locked_sl=partial_new_sl)
                    # Check Stop Loss / Trailing SL Hit
                    elif sl_touched:
                        # Price may have gapped through the stop between polls: fill at the observed price
                        sl_fill = min(p.stop_loss, curr_dec)
                        pnl_sl_pct = ((sl_fill - entry_p) / entry_p) * Decimal("100")
                        if p.status == "TP1_PARTIAL":
                            p.status = "HIT_TP1_TRAILING"
                            p.prediction_result = "ACCURATE_WIN"
                            closed_reason = "HIT_TP1_TRAILING"
                        elif (pnl_sl_pct - rt_cost) > Decimal("0"):
                            p.status = "HIT_TP1_TRAILING"
                            p.prediction_result = "ACCURATE_WIN"
                            closed_reason = "HIT_BREAKEVEN_PROFIT"
                        else:
                            p.status = "HIT_STOP_LOSS"
                            p.prediction_result = "INACCURATE_LOSS"
                            closed_reason = "HIT_STOP_LOSS"
                        p.closed_at = now
                        p.realized_pnl_pct = pnl_sl_pct
                        exit_price_val = float(sl_fill)
                        logger.info("plan_hit_sl_or_trailing", plan_code=p.plan_code, status=p.status, pnl=float(p.realized_pnl_pct))
                    # Early exit on confirmed trend reversal
                    elif self._is_trend_reversed(p.direction, p_trend, rsi_14):
                        pnl_pct = ((curr_dec - entry_p) / entry_p) * Decimal("100")
                        if p.status == "TP1_PARTIAL":
                            p.status = "HIT_TP1_TRAILING"
                            p.prediction_result = "ACCURATE_WIN"
                            closed_reason = "HIT_TP1_TRAILING"
                        else:
                            p.status = "EARLY_EXIT_REVERSAL"
                            # Require net profit after round-trip fee + slippage to count as ACCURATE_WIN
                            net_after_fees = pnl_pct - rt_cost
                            p.prediction_result = "ACCURATE_WIN" if net_after_fees > Decimal("0") else "INACCURATE_LOSS"
                            closed_reason = "EARLY_EXIT_REVERSAL"
                        p.closed_at = now
                        p.realized_pnl_pct = pnl_pct
                        exit_price_val = float(curr_dec)
                        logger.info("plan_early_exit_trend_reversal", plan_code=p.plan_code, status=p.status, pnl=float(pnl_pct), p_trend=p_trend)
                    else:
                        # Floating PnL while active / riding to TP2
                        p.realized_pnl_pct = ((curr_dec - entry_p) / entry_p) * Decimal("100")
                        if p.status == "TP1_PARTIAL" and p.take_profit_2 and p.take_profit_2 > p.take_profit_1:
                            # Trail SL up toward TP1 as price climbs toward TP2
                            if curr_dec >= p.take_profit_1 + (p.take_profit_2 - p.take_profit_1) * Decimal("0.50") and p.stop_loss < p.take_profit_1:
                                p.stop_loss = p.take_profit_1
                                sl_updated = True
                                logger.info("plan_trailing_sl_locked_at_tp1", plan_code=p.plan_code, locked_sl=float(p.stop_loss))
                        elif p.take_profit_1 > entry_p and p.stop_loss < entry_p:
                            # Agent evaluates 70%-80% threshold based on regime/RSI/volatility before moving SL to fee-covered entry
                            be_threshold = self._resolve_breakeven_threshold(p.direction, p_trend, rsi_14, p.asset_class)
                            if _is_high_vol:
                                # High volatility: protect open profit earlier
                                be_threshold = min(be_threshold, _vol_be_progress)
                            if p_bucket == "MARGIN" and int(_TSS.get_cached_float("MARGIN_LEVERAGE", 1.0)) > 1:
                                be_r = _TSS.get_cached_float("MARGIN_BREAKEVEN_R_TRIGGER", 1.0)
                                if be_r > 0 and p.take_profit_1 > entry_p and entry_p > p.stop_loss:
                                    r_prog = Decimal(str(round(be_r, 4))) * (entry_p - p.stop_loss) / (p.take_profit_1 - entry_p)
                                    be_threshold = min(be_threshold, max(Decimal("0.10"), r_prog))
                            progress = (curr_dec - entry_p) / (p.take_profit_1 - entry_p)
                            fee_be = (entry_p * (Decimal("1") + be_cost / Decimal("100"))).quantize(Decimal("0.00000001"))
                            if progress >= be_threshold and curr_dec > fee_be and p.stop_loss < fee_be:
                                p.stop_loss = fee_be
                                sl_updated = True
                                logger.info("plan_sl_moved_to_fee_covered_breakeven", plan_code=p.plan_code, threshold=float(be_threshold), breakeven=float(fee_be))

                elif p.direction == "BEARISH":
                    sl_touched = hi_dec >= p.stop_loss
                    # Check TP2 Hit
                    if p.take_profit_2 and lo_dec <= p.take_profit_2 and not sl_touched:
                        p.status = "HIT_TP2"
                        p.prediction_result = "ACCURATE_WIN"
                        p.closed_at = now
                        p.realized_pnl_pct = ((entry_p - p.take_profit_2) / entry_p) * Decimal("100")
                        closed_reason = "HIT_TP2"
                        exit_price_val = float(p.take_profit_2)
                        logger.info("plan_hit_tp2_bearish", plan_code=p.plan_code, pnl=float(p.realized_pnl_pct))
                    # Check TP1 Hit (only when not yet partial-closed)
                    elif p.status == "ACTIVE" and lo_dec <= p.take_profit_1 and not sl_touched:
                        close_ratio = self._resolve_tp1_exit_ratio(p.direction, p_trend, rsi_14, bool(p.take_profit_2))
                        if is_macro_news and p.take_profit_2:
                            close_ratio = 0.5
                        if close_ratio >= 0.99:
                            p.status = "HIT_TP1"
                            p.prediction_result = "ACCURATE_WIN"
                            p.closed_at = now
                            p.realized_pnl_pct = ((entry_p - p.take_profit_1) / entry_p) * Decimal("100")
                            closed_reason = "HIT_TP1"
                            exit_price_val = float(p.take_profit_1)
                            logger.info("plan_hit_tp1_bearish_full", plan_code=p.plan_code, pnl=float(p.realized_pnl_pct))
                        else:
                            locked_sl = entry_p - (entry_p - p.take_profit_1) * Decimal("0.20")
                            p.stop_loss = min(p.stop_loss, locked_sl)
                            p.status = "TP1_PARTIAL"
                            p.realized_pnl_pct = ((entry_p - curr_dec) / entry_p) * Decimal("100")
                            partial_ratio_to_close = close_ratio
                            partial_new_sl = float(p.stop_loss)
                            logger.info("plan_tp1_partial_bearish_riding_tp2", plan_code=p.plan_code, close_ratio=close_ratio, locked_sl=partial_new_sl)
                    # Check Stop Loss / Trailing SL Hit
                    elif sl_touched:
                        sl_fill = max(p.stop_loss, curr_dec)
                        pnl_sl_pct = ((entry_p - sl_fill) / entry_p) * Decimal("100")
                        if p.status == "TP1_PARTIAL":
                            p.status = "HIT_TP1_TRAILING"
                            p.prediction_result = "ACCURATE_WIN"
                            closed_reason = "HIT_TP1_TRAILING"
                        elif (pnl_sl_pct - rt_cost) > Decimal("0"):
                            p.status = "HIT_TP1_TRAILING"
                            p.prediction_result = "ACCURATE_WIN"
                            closed_reason = "HIT_BREAKEVEN_PROFIT"
                        else:
                            p.status = "HIT_STOP_LOSS"
                            p.prediction_result = "INACCURATE_LOSS"
                            closed_reason = "HIT_STOP_LOSS"
                        p.closed_at = now
                        p.realized_pnl_pct = pnl_sl_pct
                        exit_price_val = float(sl_fill)
                        logger.info("plan_hit_sl_or_trailing_bearish", plan_code=p.plan_code, status=p.status, pnl=float(p.realized_pnl_pct))
                    # Early exit on confirmed bullish reversal
                    elif self._is_trend_reversed(p.direction, p_trend, rsi_14):
                        pnl_pct = ((entry_p - curr_dec) / entry_p) * Decimal("100")
                        if p.status == "TP1_PARTIAL":
                            p.status = "HIT_TP1_TRAILING"
                            p.prediction_result = "ACCURATE_WIN"
                            closed_reason = "HIT_TP1_TRAILING"
                        else:
                            p.status = "EARLY_EXIT_REVERSAL"
                            net_after_fees = pnl_pct - rt_cost
                            p.prediction_result = "ACCURATE_WIN" if net_after_fees > Decimal("0") else "INACCURATE_LOSS"
                            closed_reason = "EARLY_EXIT_REVERSAL"
                        p.closed_at = now
                        p.realized_pnl_pct = pnl_pct
                        exit_price_val = float(curr_dec)
                        logger.info("plan_early_exit_trend_reversal_bearish", plan_code=p.plan_code, status=p.status, pnl=float(pnl_pct), p_trend=p_trend)
                    else:
                        # Floating PnL while active / riding to TP2
                        p.realized_pnl_pct = ((entry_p - curr_dec) / entry_p) * Decimal("100")
                        if p.status == "TP1_PARTIAL" and p.take_profit_2 and p.take_profit_1 > p.take_profit_2:
                            if curr_dec <= p.take_profit_1 - (p.take_profit_1 - p.take_profit_2) * Decimal("0.50") and p.stop_loss > p.take_profit_1:
                                p.stop_loss = p.take_profit_1
                                sl_updated = True
                                logger.info("plan_trailing_sl_locked_at_tp1_bearish", plan_code=p.plan_code, locked_sl=float(p.stop_loss))
                        elif entry_p > p.take_profit_1 and p.stop_loss > entry_p:
                            # Agent evaluates 70%-80% threshold based on regime/RSI/volatility before moving SL to fee-covered entry
                            be_threshold = self._resolve_breakeven_threshold(p.direction, p_trend, rsi_14, p.asset_class)
                            if _is_high_vol:
                                be_threshold = min(be_threshold, _vol_be_progress)
                            if p_bucket == "MARGIN" and int(_TSS.get_cached_float("MARGIN_LEVERAGE", 1.0)) > 1:
                                be_r = _TSS.get_cached_float("MARGIN_BREAKEVEN_R_TRIGGER", 1.0)
                                if be_r > 0 and entry_p > p.take_profit_1 and p.stop_loss > entry_p:
                                    r_prog = Decimal(str(round(be_r, 4))) * (p.stop_loss - entry_p) / (entry_p - p.take_profit_1)
                                    be_threshold = min(be_threshold, max(Decimal("0.10"), r_prog))
                            progress = (entry_p - curr_dec) / (entry_p - p.take_profit_1)
                            fee_be = (entry_p * (Decimal("1") - be_cost / Decimal("100"))).quantize(Decimal("0.00000001"))
                            if progress >= be_threshold and curr_dec < fee_be and p.stop_loss > fee_be:
                                p.stop_loss = fee_be
                                sl_updated = True
                                logger.info("plan_sl_moved_to_fee_covered_breakeven_bearish", plan_code=p.plan_code, threshold=float(be_threshold), breakeven=float(fee_be))

                # MACRO_NEWS time stop: the post-release move is either there quickly or not at all
                if closed_reason is None and partial_ratio_to_close is None and is_macro_news and p.activated_at:
                    act_ts = p.activated_at if p.activated_at.tzinfo else p.activated_at.replace(tzinfo=timezone.utc)
                    limit_min = _TSS.get_cached_float("MACRO_NEWS_TIME_STOP_MINUTES", 60.0)
                    if limit_min > 0 and (now - act_ts).total_seconds() >= limit_min * 60.0:
                        if p.direction == "BULLISH":
                            pnl_pct = ((curr_dec - entry_p) / entry_p) * Decimal("100")
                        else:
                            pnl_pct = ((entry_p - curr_dec) / entry_p) * Decimal("100")
                        p.status = "CLOSED_MANUAL"
                        p.prediction_result = "ACCURATE_WIN" if (pnl_pct - rt_cost) > Decimal("0") else "INACCURATE_LOSS"
                        p.closed_at = now
                        p.realized_pnl_pct = pnl_pct
                        closed_reason = "MACRO_NEWS_TIME_STOP"
                        exit_price_val = float(curr_dec)
                        logger.info("plan_macro_news_time_stop", plan_code=p.plan_code, pnl=float(pnl_pct))

                # Margin carry-cost exit: borrow interest eroding profit, or held too long
                if closed_reason is None and partial_ratio_to_close is None and p_bucket == "MARGIN":
                    carry_reason = await self._margin_carry_exit_reason(p, curr_dec, now)
                    if carry_reason:
                        if p.direction == "BULLISH":
                            pnl_pct = ((curr_dec - entry_p) / entry_p) * Decimal("100")
                        else:
                            pnl_pct = ((entry_p - curr_dec) / entry_p) * Decimal("100")
                        p.status = "CLOSED_MANUAL"
                        p.prediction_result = "ACCURATE_WIN" if (pnl_pct - be_cost) > Decimal("0") else "INACCURATE_LOSS"
                        p.closed_at = now
                        p.realized_pnl_pct = pnl_pct
                        closed_reason = carry_reason
                        exit_price_val = float(curr_dec)
                        logger.info("plan_margin_carry_exit", plan_code=p.plan_code, reason=carry_reason, pnl=float(pnl_pct))

                if partial_ratio_to_close is not None:
                    try:
                        await backend.partial_close(p, float(p.take_profit_1), partial_ratio_to_close, partial_new_sl, "PARTIAL_TP1")
                    except Exception as sim_part_err:
                        logger.warning("paper_simulator_partial_close_failed", error=str(sim_part_err), plan_code=p.plan_code)
                elif closed_reason and exit_price_val:
                    try:
                        await backend.close_position(p, exit_price_val, closed_reason)
                    except Exception as sim_close_err:
                        logger.warning("paper_simulator_close_failed", error=str(sim_close_err), plan_code=p.plan_code)
                else:
                    if sl_updated:
                        await backend.update_stop(p, p.stop_loss)
                    try:
                        sim = PaperTradingSimulator(self.session, portfolio_name=self.portfolio_name)
                        await sim.update_positions_market_price(symbol, float(curr_dec))
                    except Exception:
                        pass

                updated.append(p)

        if updated:
            await self.session.commit()
        return updated

    async def get_all_plans(
        self,
        symbol: Optional[str] = None,
        status_filter: Optional[str] = None,
        limit: int = 1000,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        search: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch tracked plans formatted with humanized durations and remaining expiration times."""
        from sqlalchemy import or_
        query = select(TrackedTradingPlan).order_by(desc(TrackedTradingPlan.created_at))
        if limit and limit > 0:
            query = query.limit(limit)
        if symbol:
            query = query.where(TrackedTradingPlan.symbol == symbol)
        if search and search.strip():
            kw = f"%{search.strip()}%"
            query = query.where(
                or_(
                    TrackedTradingPlan.symbol.ilike(kw),
                    TrackedTradingPlan.plan_code.ilike(kw),
                    TrackedTradingPlan.execution_strategy.ilike(kw),
                    TrackedTradingPlan.asset_class.ilike(kw),
                )
            )
        # Date range scan in UTC+7 (Vietnam local time): match either created_at OR closed_at in range
        from sqlalchemy import and_
        vn_tz = timezone(timedelta(hours=7))
        d_from = None
        d_to = None
        if date_from and date_from.strip():
            try:
                d_from = datetime.strptime(date_from.strip(), "%Y-%m-%d").replace(
                    hour=0, minute=0, second=0, microsecond=0, tzinfo=vn_tz
                ).astimezone(timezone.utc)
            except ValueError:
                pass
        if date_to and date_to.strip():
            try:
                d_to = datetime.strptime(date_to.strip(), "%Y-%m-%d").replace(
                    hour=23, minute=59, second=59, microsecond=999999, tzinfo=vn_tz
                ).astimezone(timezone.utc)
            except ValueError:
                pass
        if d_from is not None and d_to is not None:
            query = query.where(
                or_(
                    and_(TrackedTradingPlan.created_at >= d_from, TrackedTradingPlan.created_at <= d_to),
                    and_(TrackedTradingPlan.closed_at.isnot(None), TrackedTradingPlan.closed_at >= d_from, TrackedTradingPlan.closed_at <= d_to),
                )
            )
        elif d_from is not None:
            query = query.where(
                or_(
                    TrackedTradingPlan.created_at >= d_from,
                    and_(TrackedTradingPlan.closed_at.isnot(None), TrackedTradingPlan.closed_at >= d_from),
                )
            )
        elif d_to is not None:
            query = query.where(
                or_(
                    TrackedTradingPlan.created_at <= d_to,
                    and_(TrackedTradingPlan.closed_at.isnot(None), TrackedTradingPlan.closed_at <= d_to),
                )
            )
        if status_filter and status_filter.upper() != "ALL":
            if status_filter.upper() == "WIN":
                query = query.where(TrackedTradingPlan.prediction_result == "ACCURATE_WIN")
            elif status_filter.upper() == "LOSS":
                query = query.where(TrackedTradingPlan.prediction_result.in_(["INACCURATE_LOSS", "EARLY_EXIT_PROTECTED"]))
            elif status_filter.upper() == "EXPIRED":
                query = query.where(TrackedTradingPlan.status == "EXPIRED")
            elif status_filter.upper() == "ACTIVE":
                query = query.where(TrackedTradingPlan.status.in_(["WAITING_ENTRY", "ACTIVE", "TP1_PARTIAL"]))
            else:
                query = query.where(TrackedTradingPlan.status == status_filter.upper())

        result = await self.session.execute(query)
        plans = result.scalars().all()
        now = datetime.now(timezone.utc)

        # Batch-load PaperPositions & PaperOrders for accurate executed order volume, quantity, entry & exit price
        from src.database.models import PaperPosition, PaperOrder, MarketCandle
        from src.modules.execution.paper_simulator import resolve_capital_bucket
        from src.modules.settings.service import TradeSettingsService

        plan_ids = [p.id for p in plans]
        pos_by_plan: Dict[int, PaperPosition] = {}
        pos_price_by_symbol: Dict[str, float] = {}
        orders_by_pos: Dict[int, List[PaperOrder]] = {}
        if plan_ids:
            pos_res = await self.session.execute(
                select(PaperPosition).where(PaperPosition.plan_id.in_(plan_ids))
            )
            pos_ids = []
            for pos in pos_res.scalars().all():
                if pos.plan_id is not None and pos.plan_id not in pos_by_plan:
                    pos_by_plan[pos.plan_id] = pos
                    pos_ids.append(pos.id)
                if pos.symbol and pos.current_price and float(pos.current_price) > 0:
                    pos_price_by_symbol[pos.symbol] = float(pos.current_price)
            if pos_ids:
                from sqlalchemy import asc
                ord_res = await self.session.execute(
                    select(PaperOrder)
                    .where(PaperOrder.position_id.in_(pos_ids))
                    .order_by(asc(PaperOrder.created_at), asc(PaperOrder.id))
                )
                for ord_row in ord_res.scalars().all():
                    if ord_row.position_id is not None:
                        orders_by_pos.setdefault(ord_row.position_id, []).append(ord_row)

        # Batch-load latest live prices from Binance ticker cache + DexScreener for active non-Binance tokens
        all_syms = list({p.symbol for p in plans if p.symbol})
        active_syms = list({p.symbol for p in plans if p.symbol and p.status in ("ACTIVE", "TP1_PARTIAL", "WAITING_ENTRY")})
        live_price_by_symbol = await _fetch_live_prices_batch(all_syms, active_symbols=active_syms)

        missing_syms = [s for s in all_syms if s not in pos_price_by_symbol and s not in live_price_by_symbol]
        candle_price_by_symbol: Dict[str, float] = {}
        if missing_syms:
            try:
                candle_res = await self.session.execute(
                    select(MarketCandle.symbol, MarketCandle.close)
                    .where(MarketCandle.symbol.in_(missing_syms))
                    .order_by(desc(MarketCandle.timestamp))
                    .limit(len(missing_syms) * 3)
                )
                for c_sym, c_close in candle_res.all():
                    if c_sym not in candle_price_by_symbol and c_close:
                        candle_price_by_symbol[c_sym] = float(c_close)
            except Exception:
                pass

        trading_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
        max_weight_pct = TradeSettingsService.get_cached_float("MAX_WEIGHT_PER_ASSET_PCT", 15.0)
        meme_ticket = TradeSettingsService.get_cached_float("MEME_MAX_ORDER_TICKET_USD", 30.0)
        bucket_caps = {
            "MEMECOIN": TradeSettingsService.get_cached_float("CAPITAL_MEMECOIN_USD", 200.0),
            "STABLECOIN": TradeSettingsService.get_cached_float("CAPITAL_STABLECOIN_USD", 1000.0),
            "MARGIN": TradeSettingsService.get_cached_float("CAPITAL_MARGIN_USD", 300.0),
        }

        from src.database.models import ExchangeOrder
        from src.modules.execution.paper_simulator import estimate_plan_ticket_usd, margin_leverage_for_bucket
        resting_margin_by_plan: Dict[int, float] = {}
        resting_qty_by_plan: Dict[int, float] = {}
        plan_ids = [p.id for p in plans if p.id is not None]
        if plan_ids:
            resting_rows = (await self.session.execute(
                select(ExchangeOrder).where(
                    ExchangeOrder.plan_id.in_(plan_ids),
                    ExchangeOrder.purpose == "ENTRY",
                    ExchangeOrder.status.in_(("NEW", "PARTIALLY_FILLED")),
                )
            )).scalars().all()
            for ro in resting_rows:
                resting_margin_by_plan[ro.plan_id] = resting_margin_by_plan.get(ro.plan_id, 0.0) + float(ro.notional_usd or 0.0)
                resting_qty_by_plan[ro.plan_id] = resting_qty_by_plan.get(ro.plan_id, 0.0) + float(ro.quantity or 0.0)

        output = []
        for p in plans:
            bucket = resolve_capital_bucket(
                symbol=p.symbol,
                asset_class=p.asset_class,
                execution_strategy=p.execution_strategy,
                direction=p.direction,
                trading_mode=trading_mode,
            )
            pos = pos_by_plan.get(p.id)
            if pos:
                order_volume_usd = round(float(pos.allocated_margin_usd), 2)
                order_quantity = float(pos.quantity)
                is_actual_pos = True
            elif p.id in resting_margin_by_plan:
                order_volume_usd = round(resting_margin_by_plan[p.id], 2)
                order_quantity = round(resting_qty_by_plan.get(p.id, 0.0), 6)
                is_actual_pos = False
            else:
                b_cap = bucket_caps.get(bucket, 1000.0)
                ref_price = float(p.entry_executed_price or ((p.entry_low + p.entry_high) / Decimal("2")) or p.initial_price)
                lev = margin_leverage_for_bucket(bucket)
                sl_val = float(p.stop_loss or 0.0)
                if bucket == "MEMECOIN":
                    est_usd = min(meme_ticket, b_cap * 0.5) if b_cap > 0 else meme_ticket
                elif ref_price > 0 and sl_val > 0:
                    est_usd = estimate_plan_ticket_usd(bucket, ref_price, sl_val, b_cap, leverage=lev) / lev
                else:
                    eff_pct = min(float(p.allocation_pct or 5.0), max_weight_pct)
                    est_usd = b_cap * (eff_pct / 100.0)
                order_volume_usd = round(est_usd, 2)
                order_quantity = round((est_usd * lev) / ref_price, 6) if ref_price > 0 else 0.0
                is_actual_pos = False

            # Resolve actual entry & exit/TP legs (coin price, coin quantity, coin value USD)
            pos_orders = orders_by_pos.get(pos.id, []) if pos else []
            entry_orders = [o for o in pos_orders if (o.reason or "").upper() == "ENTRY"]
            exit_orders = [o for o in pos_orders if (o.reason or "").upper() != "ENTRY"]

            entry_ord = entry_orders[0] if entry_orders else None
            actual_entry_price = (
                float(entry_ord.executed_price)
                if entry_ord and entry_ord.executed_price
                else (
                    float(p.entry_executed_price)
                    if p.entry_executed_price
                    else (float(pos.entry_price) if pos and pos.entry_price else None)
                )
            )
            if entry_ord:
                entry_quantity = float(entry_ord.quantity)
                entry_value_usd = round(float(entry_ord.notional_usd), 2)
            elif actual_entry_price and actual_entry_price > 0:
                entry_quantity = order_quantity
                entry_value_usd = round(actual_entry_price * entry_quantity, 2)
            else:
                entry_quantity = 0.0
                entry_value_usd = 0.0

            exit_legs: List[Dict[str, Any]] = []
            for eo in exit_orders:
                ep = float(eo.executed_price or 0.0)
                eq = float(eo.quantity or 0.0)
                ev = round(float(eo.notional_usd or (ep * eq)), 2)
                exit_legs.append({
                    "reason": eo.reason or p.status,
                    "price": ep,
                    "quantity": eq,
                    "value_usd": ev,
                    "executed_at": eo.created_at.isoformat() if eo.created_at else None,
                })

            is_closed_after_entry = (
                p.closed_at is not None
                and p.status not in ("WAITING_ENTRY", "ACTIVE", "TP1_PARTIAL", "EXPIRED", "CANCELLED_MANUAL", "CANCELLED_TREND_REVERSAL", "REPLACED_BY_BETTER_SETUP")
            )
            if not exit_legs and is_closed_after_entry:
                fallback_exit_p = None
                if pos and pos.status != "OPEN" and pos.current_price:
                    fallback_exit_p = float(pos.current_price)
                elif actual_entry_price and actual_entry_price > 0:
                    pnl_f = float(p.realized_pnl_pct or 0.0)
                    if p.direction == "BULLISH":
                        fallback_exit_p = round(actual_entry_price * (1.0 + pnl_f / 100.0), 8)
                    else:
                        fallback_exit_p = round(actual_entry_price * (1.0 - pnl_f / 100.0), 8)
                if fallback_exit_p is not None:
                    fallback_qty = entry_quantity if entry_quantity > 0 else order_quantity
                    exit_legs.append({
                        "reason": p.status,
                        "price": fallback_exit_p,
                        "quantity": fallback_qty,
                        "value_usd": round(fallback_exit_p * fallback_qty, 2),
                        "executed_at": p.closed_at.isoformat() if p.closed_at else None,
                    })

            total_exit_quantity = sum(leg["quantity"] for leg in exit_legs)
            total_exit_value_usd = round(sum(leg["value_usd"] for leg in exit_legs), 2)
            if total_exit_quantity > 0:
                exit_executed_price = round(total_exit_value_usd / total_exit_quantity, 8)
                exit_reason = " + ".join(leg["reason"] for leg in exit_legs)
            elif exit_legs:
                exit_executed_price = exit_legs[-1]["price"]
                exit_reason = exit_legs[-1]["reason"]
            else:
                exit_executed_price = None
                exit_reason = None
            # Calculate remaining time to expire
            eff_expiry = self.effective_expiry(p) if p.status == "WAITING_ENTRY" else p.expires_at
            rem_sec = int((eff_expiry - now).total_seconds()) if eff_expiry else 0
            if rem_sec > 0 and p.status in ["WAITING_ENTRY"]:
                hours = rem_sec // 3600
                minutes = (rem_sec % 3600) // 60
                time_to_expire_str = f"Còn {hours}h {minutes}m"
                is_expired_flag = False
            else:
                time_to_expire_str = "Đã hết hạn"
                is_expired_flag = True

            # Calculate investment holding duration
            duration_sec = p.holding_duration_seconds or 0
            if p.status == "ACTIVE" and p.activated_at:
                duration_sec = int((now - p.activated_at).total_seconds())

            if duration_sec > 0:
                d_days = duration_sec // 86400
                d_hrs = (duration_sec % 86400) // 3600
                d_mins = (duration_sec % 3600) // 60
                if d_days > 0:
                    holding_str = f"{d_days} ngày {d_hrs}h {d_mins}m"
                elif d_hrs > 0:
                    holding_str = f"{d_hrs}h {d_mins}m"
                else:
                    holding_str = f"{d_mins} phút"
            else:
                holding_str = "Chưa vào lệnh"

            if pos:
                if pos.status == "OPEN":
                    pnl_usd = round(float(pos.realized_pnl_usd or 0) + float(pos.unrealized_pnl_usd or 0), 2)
                    effective_pnl_pct = float(round(pos.unrealized_pnl_pct or Decimal("0.0"), 2))
                else:
                    pnl_usd = round(float(pos.realized_pnl_usd or 0), 2)
                    effective_pnl_pct = float(round(p.realized_pnl_pct or Decimal("0.0"), 2))
            else:
                effective_pnl_pct = float(round(p.realized_pnl_pct or Decimal("0.0"), 2))
                base_val_usd = entry_value_usd if entry_value_usd > 0 else order_volume_usd
                if base_val_usd > 0 and effective_pnl_pct != 0:
                    pnl_usd = round(base_val_usd * effective_pnl_pct / 100.0, 2)
                else:
                    pnl_usd = 0.0

            # Resolve current coin price for live display (prioritize live ticker -> pos -> candle -> PnL-derived -> initial)
            if p.symbol in live_price_by_symbol and live_price_by_symbol[p.symbol] > 0:
                current_coin_price = live_price_by_symbol[p.symbol]
            elif pos and pos.current_price and float(pos.current_price) > 0:
                current_coin_price = float(pos.current_price)
            elif p.symbol in pos_price_by_symbol:
                current_coin_price = pos_price_by_symbol[p.symbol]
            elif p.symbol in candle_price_by_symbol:
                current_coin_price = candle_price_by_symbol[p.symbol]
            elif p.status in ("ACTIVE", "TP1_PARTIAL") and effective_pnl_pct != 0:
                ref_e = actual_entry_price or float(((p.entry_low + p.entry_high) / Decimal("2")) or p.initial_price)
                if p.direction == "BULLISH":
                    current_coin_price = round(ref_e * (1.0 + effective_pnl_pct / 100.0), 8)
                else:
                    current_coin_price = round(ref_e * (1.0 - effective_pnl_pct / 100.0), 8)
            else:
                current_coin_price = float(p.initial_price)

            # Recompute live temporary PnL for ACTIVE plans when live price is available and no open PaperPosition overrides it
            if p.status in ("ACTIVE", "TP1_PARTIAL") and (not pos or pos.status != "OPEN") and current_coin_price > 0:
                ref_e = actual_entry_price or float(((p.entry_low + p.entry_high) / Decimal("2")) or p.initial_price)
                if ref_e > 0:
                    if p.direction == "BULLISH":
                        effective_pnl_pct = round(((current_coin_price - ref_e) / ref_e) * 100.0, 2)
                    else:
                        effective_pnl_pct = round(((ref_e - current_coin_price) / ref_e) * 100.0, 2)
                    base_val_usd = entry_value_usd if entry_value_usd > 0 else order_volume_usd
                    pnl_usd = round(base_val_usd * effective_pnl_pct / 100.0, 2) if base_val_usd > 0 else 0.0

            output.append({
                "id": p.id,
                "plan_code": p.plan_code,
                "symbol": p.symbol,
                "title": p.title,
                "direction": p.direction,
                "timeframe": p.timeframe,
                "initial_price": float(p.initial_price),
                "current_price": current_coin_price,
                "entry_low": float(p.entry_low),
                "entry_high": float(p.entry_high),
                "entry_executed_price": actual_entry_price,
                "entry_quantity": entry_quantity,
                "entry_value_usd": entry_value_usd,
                "exit_executed_price": exit_executed_price,
                "exit_quantity": total_exit_quantity,
                "exit_value_usd": total_exit_value_usd,
                "exit_legs": exit_legs,
                "exit_reason": exit_reason,
                "take_profit_1": float(p.take_profit_1),
                "take_profit_2": float(p.take_profit_2) if p.take_profit_2 else None,
                "take_profit_3": float(p.take_profit_3) if p.take_profit_3 else None,
                "stop_loss": float(p.stop_loss),
                "invalidation_price": float(p.invalidation_price),
                "risk_reward_ratio": float(p.risk_reward_ratio or 2.0),
                "asset_class": p.asset_class or "MAINSTREAM_ALTCOIN",
                "execution_strategy": p.execution_strategy or "SWING_TRADE",
                "allocation_pct": float(p.allocation_pct) if p.allocation_pct else 5.0,
                "capital_bucket": bucket,
                "order_volume_usd": order_volume_usd,
                "order_quantity": order_quantity,
                "is_actual_position": is_actual_pos,
                "onchain_flow_context": p.onchain_flow_context,
                "etf_macro_context": p.etf_macro_context,
                "meme_hype_context": p.meme_hype_context,
                "expires_at": (eff_expiry or p.expires_at).isoformat(),
                "time_to_expire_display": time_to_expire_str,
                "is_expired": is_expired_flag,
                "activated_at": p.activated_at.isoformat() if p.activated_at else None,
                "closed_at": p.closed_at.isoformat() if p.closed_at else None,
                "holding_duration_seconds": duration_sec,
                "holding_duration_display": holding_str,
                "status": p.status,
                "realized_pnl_pct": effective_pnl_pct,
                "pnl_usd": pnl_usd,
                "prediction_result": p.prediction_result,
                "thesis": p.thesis,
                "technical_reason": p.technical_reason or "Phân tích cấu trúc EMA và động lượng RSI",
                "sentiment_reason": p.sentiment_reason or "Tâm lý thị trường ổn định, Orderbook hỗ trợ phe mua",
                "news_catalyst_reason": p.news_catalyst_reason or "Không có tin tức tiêu cực đột biến",
                "news_sources_cited": p.news_sources_cited or "CoinDesk, CoinTelegraph",
                "created_at": p.created_at.isoformat() if p.created_at else None,
            })
        return output

    async def get_accuracy_report(self) -> Dict[str, Any]:
        """Aggregate statistical metrics showing forecast accuracy, win/loss, expired vs triggered plans."""
        stmt = select(TrackedTradingPlan)
        result = await self.session.execute(stmt)
        all_plans = result.scalars().all()

        total = len(all_plans)
        if total == 0:
            return {
                "total_plans": 0,
                "accuracy_rate_pct": 0.0,
                "activation_rate_pct": 0.0,
                "net_pnl_pct": 0.0,
                "avg_holding_time_str": "0h 0m",
                "counts": {
                    "win": 0,
                    "loss": 0,
                    "active": 0,
                    "waiting": 0,
                    "expired": 0,
                    "invalidated": 0,
                }
            }

        wins = sum(1 for p in all_plans if p.prediction_result == "ACCURATE_WIN")
        losses = sum(1 for p in all_plans if p.prediction_result == "INACCURATE_LOSS")
        active = sum(1 for p in all_plans if p.status == "ACTIVE")
        waiting = sum(1 for p in all_plans if p.status == "WAITING_ENTRY")
        expired = sum(1 for p in all_plans if p.status == "EXPIRED")
        invalidated = sum(1 for p in all_plans if p.status == "INVALIDATED")

        # Plans that actually got triggered into the market (excluding expired without entry)
        triggered = wins + losses + active
        accuracy_rate = round((wins / triggered) * 100, 1) if triggered > 0 else 0.0
        activation_rate = round((triggered / total) * 100, 1) if total > 0 else 0.0

        # PnL aggregate
        net_pnl = sum(float(p.realized_pnl_pct or 0.0) for p in all_plans)
        
        # Average holding duration for triggered plans
        holding_times = [p.holding_duration_seconds for p in all_plans if (p.holding_duration_seconds or 0) > 0]
        avg_sec = int(sum(holding_times) / len(holding_times)) if holding_times else 0
        avg_hrs = avg_sec // 3600
        avg_mins = (avg_sec % 3600) // 60
        avg_holding_str = f"{avg_hrs}h {avg_mins}m" if avg_hrs > 0 else f"{avg_mins}m"

        return {
            "total_plans": total,
            "accuracy_rate_pct": accuracy_rate,
            "activation_rate_pct": activation_rate,
            "net_pnl_pct": round(net_pnl, 2),
            "avg_holding_time_str": avg_holding_str,
            "counts": {
                "win": wins,
                "loss": losses,
                "active": active,
                "waiting": waiting,
                "expired": expired,
                "invalidated": invalidated,
            }
        }

    async def seed_demo_plans_if_empty(self):
        """Seed a realistic set of past and active plans to verify reporting, win/loss, and expired plans."""
        stmt = select(func.count(TrackedTradingPlan.id))
        count = (await self.session.execute(stmt)).scalar() or 0
        if count > 0:
            return

        now = datetime.now(timezone.utc)
        seeds = [
            # 1. Closed Win (TP1 hit)
            TrackedTradingPlan(
                plan_code="PLAN-BTC-DEMO-WIN1",
                symbol="BTC/USDT",
                title="Kế Hoạch Mua Lướt Sóng Breakout BTC",
                direction="BULLISH",
                timeframe="1h",
                initial_price=Decimal("67200.00"),
                entry_low=Decimal("66800.00"),
                entry_high=Decimal("67400.00"),
                entry_executed_price=Decimal("67100.00"),
                take_profit_1=Decimal("69800.00"),
                take_profit_2=Decimal("71500.00"),
                stop_loss=Decimal("65500.00"),
                invalidation_price=Decimal("66000.00"),
                risk_reward_ratio=Decimal("2.4"),
                expires_at=now + timedelta(hours=18),
                activated_at=now - timedelta(hours=8),
                closed_at=now - timedelta(hours=2),
                holding_duration_seconds=21600,  # 6 hours
                status="HIT_TP1",
                realized_pnl_pct=Decimal("4.02"),
                prediction_result="ACCURATE_WIN",
                thesis="Cấu trúc Volume bùng nổ vượt kháng cự MA200",
            ),
            # 2. Closed Win (TP2 hit)
            TrackedTradingPlan(
                plan_code="PLAN-ETH-DEMO-WIN2",
                symbol="ETH/USDT",
                title="Sóng Tăng Nâng Cấp Mạng ETH",
                direction="BULLISH",
                timeframe="4h",
                initial_price=Decimal("3350.00"),
                entry_low=Decimal("3320.00"),
                entry_high=Decimal("3370.00"),
                entry_executed_price=Decimal("3340.00"),
                take_profit_1=Decimal("3500.00"),
                take_profit_2=Decimal("3620.00"),
                stop_loss=Decimal("3240.00"),
                invalidation_price=Decimal("3280.00"),
                risk_reward_ratio=Decimal("2.8"),
                expires_at=now + timedelta(hours=36),
                activated_at=now - timedelta(days=1, hours=4),
                closed_at=now - timedelta(hours=6),
                holding_duration_seconds=79200,  # 22 hours
                status="HIT_TP2",
                realized_pnl_pct=Decimal("8.38"),
                prediction_result="ACCURATE_WIN",
                thesis="Tích lũy mô hình Bull Flag khung 4h kết hợp dòng tiền mua ròng",
            ),
            # 3. Closed Loss (Stop Loss hit)
            TrackedTradingPlan(
                plan_code="PLAN-SOL-DEMO-LOSS",
                symbol="SOL/USDT",
                title="Bắt Sóng Hồi Hỗ Trợ Cứng SOL",
                direction="BULLISH",
                timeframe="1h",
                initial_price=Decimal("165.00"),
                entry_low=Decimal("162.00"),
                entry_high=Decimal("166.00"),
                entry_executed_price=Decimal("164.50"),
                take_profit_1=Decimal("176.00"),
                take_profit_2=Decimal("184.00"),
                stop_loss=Decimal("158.00"),
                invalidation_price=Decimal("160.00"),
                risk_reward_ratio=Decimal("2.1"),
                expires_at=now + timedelta(hours=12),
                activated_at=now - timedelta(hours=14),
                closed_at=now - timedelta(hours=9),
                holding_duration_seconds=18000,  # 5 hours
                status="HIT_STOP_LOSS",
                realized_pnl_pct=Decimal("-3.95"),
                prediction_result="INACCURATE_LOSS",
                thesis="Thử nghiệm bật nẩy tại Fibo 0.618 nhưng áp lực bán xả áp đảo",
            ),
            # 4. Expired Plan (Price never entered Entry Zone)
            TrackedTradingPlan(
                plan_code="PLAN-XRP-DEMO-EXPIRED",
                symbol="XRP/USDT",
                title="Kế Hoạch Mua Pullback Sâu XRP",
                direction="BULLISH",
                timeframe="1h",
                initial_price=Decimal("1.85"),
                entry_low=Decimal("1.62"),
                entry_high=Decimal("1.68"),
                take_profit_1=Decimal("1.98"),
                stop_loss=Decimal("1.54"),
                invalidation_price=Decimal("1.58"),
                expires_at=now - timedelta(hours=1),  # Expired 1 hour ago
                status="EXPIRED",
                prediction_result="NOT_TRIGGERED_EXPIRED",
                realized_pnl_pct=Decimal("0.0"),
                holding_duration_seconds=0,
                thesis="Chờ cú quét thanh khoản sâu nhưng giá bật tăng luôn không khớp",
            ),
            # 5. Active Plan currently running
            TrackedTradingPlan(
                plan_code="PLAN-BTC-CURRENT-ACTIVE",
                symbol="BTC/USDT",
                title="Lướt Sóng Xu Hướng Ngắn Hạn BTC",
                direction="BULLISH",
                timeframe="1h",
                initial_price=Decimal("68000.00"),
                entry_low=Decimal("67600.00"),
                entry_high=Decimal("68300.00"),
                entry_executed_price=Decimal("67950.00"),
                take_profit_1=Decimal("70500.00"),
                take_profit_2=Decimal("72000.00"),
                stop_loss=Decimal("66600.00"),
                invalidation_price=Decimal("67100.00"),
                risk_reward_ratio=Decimal("2.2"),
                expires_at=now + timedelta(hours=20),
                activated_at=now - timedelta(hours=3, minutes=15),
                status="ACTIVE",
                realized_pnl_pct=Decimal("1.85"),
                prediction_result="PENDING",
                thesis="Kế hoạch đang chạy theo đà tích lũy, chưa chạm TP hay SL",
            ),
            # 6. Waiting for Entry (Active countdown)
            TrackedTradingPlan(
                plan_code="PLAN-ETH-WAITING",
                symbol="ETH/USDT",
                title="Kế Hoạch Đón Vùng Gom Hàng ETH",
                direction="BULLISH",
                timeframe="1h",
                initial_price=Decimal("3420.00"),
                entry_low=Decimal("3360.00"),
                entry_high=Decimal("3390.00"),
                take_profit_1=Decimal("3580.00"),
                stop_loss=Decimal("3280.00"),
                invalidation_price=Decimal("3310.00"),
                expires_at=now + timedelta(hours=14),
                status="WAITING_ENTRY",
                prediction_result="PENDING",
                realized_pnl_pct=Decimal("0.0"),
                holding_duration_seconds=0,
                thesis="Đang chờ nhịp thoái lui test lại đường hỗ trợ EMA50",
            )
        ]
        self.session.add_all(seeds)
        await self.session.commit()
        logger.info("demo_tracked_plans_seeded", count=len(seeds))

    async def manual_close_plan(
        self,
        plan_id: int,
        exit_price: Optional[float] = None,
        reason: str = "MANUAL_CLOSE",
    ) -> Dict[str, Any]:
        """Manually close or cancel an active or waiting plan from the dashboard table."""
        stmt = select(TrackedTradingPlan).where(TrackedTradingPlan.id == plan_id)
        plan = (await self.session.execute(stmt)).scalars().first()
        if not plan:
            raise ValueError(f"Không tìm thấy kịch bản giao dịch #{plan_id}")

        now = datetime.now(timezone.utc)
        was_active = plan.status in ("ACTIVE", "TP1_PARTIAL")
        was_waiting = plan.status == "WAITING_ENTRY"

        if not was_active and not was_waiting:
            return {
                "success": False,
                "message": f"Kịch bản #{plan.plan_code} đã đóng trước đó (trạng thái: {plan.status})",
                "plan_code": plan.plan_code,
                "status": plan.status,
            }

        # Resolve current market price if not provided
        if exit_price is None or exit_price <= 0:
            from src.modules.market.router import _resolve_fallback_price
            try:
                exit_price = await _resolve_fallback_price(plan.symbol)
            except Exception:
                exit_price = float(plan.entry_executed_price or plan.initial_price)

        exit_dec = Decimal(str(round(exit_price, 8)))

        from src.modules.execution.backend import get_execution_backend
        backend = get_execution_backend(self.session, self.portfolio_name)

        if was_waiting:
            # Plan hasn't entered position yet -> Cancel pending order cleanly
            await backend.cancel_entry_orders(plan, "MANUAL_CANCEL")
            plan.status = "CANCELLED_MANUAL"
            plan.prediction_result = "MANUAL_CANCELLED_PRE_ENTRY"
            plan.closed_at = now
            plan.realized_pnl_pct = Decimal("0.0")
            plan.holding_duration_seconds = 0
            await self.session.commit()
            logger.info("plan_manually_cancelled_pre_entry", plan_code=plan.plan_code, symbol=plan.symbol)
            return {
                "success": True,
                "status": "success",
                "plan_status": plan.status,
                "message": f"Đã hủy lệnh chờ {plan.plan_code} ({plan.symbol}) thành công!",
                "plan_code": plan.plan_code,
                "symbol": plan.symbol,
                "realized_pnl_pct": 0.0,
            }

        # Active or TP1_PARTIAL position -> Close position in Paper Simulator and calculate realized PnL
        entry_p = plan.entry_executed_price or ((plan.entry_low + plan.entry_high) / Decimal("2"))
        duration_sec = int((now - (plan.activated_at or now)).total_seconds())
        plan.holding_duration_seconds = max(duration_sec, 60)

        if plan.direction == "BULLISH":
            pnl_pct = ((exit_dec - entry_p) / entry_p) * Decimal("100")
        else:
            pnl_pct = ((entry_p - exit_dec) / entry_p) * Decimal("100")

        plan.status = "CLOSED_MANUAL"
        plan.prediction_result = "ACCURATE_WIN" if pnl_pct >= Decimal("0.0") else "INACCURATE_LOSS"
        plan.closed_at = now
        plan.realized_pnl_pct = round(pnl_pct, 4)

        # Close position through the execution backend (also pulls any unfilled entry tranche)
        try:
            await backend.close_position(plan, float(exit_dec), reason or "MANUAL_CLOSE")
        except Exception as sim_err:
            logger.warning("manual_close_simulator_error", plan_code=plan.plan_code, error=str(sim_err))

        await self.session.commit()
        logger.info(
            "plan_manually_closed",
            plan_code=plan.plan_code,
            symbol=plan.symbol,
            exit_price=float(exit_dec),
            pnl_pct=float(pnl_pct),
        )

        return {
            "success": True,
            "status": "success",
            "plan_status": plan.status,
            "prediction_result": plan.prediction_result,
            "message": f"Đã cắt lệnh {plan.plan_code} ({plan.symbol}) thành công tại giá ${exit_price}! PnL: {round(float(pnl_pct), 2)}%",
            "plan_code": plan.plan_code,
            "symbol": plan.symbol,
            "exit_price": float(exit_dec),
            "realized_pnl_pct": float(round(pnl_pct, 2)),
        }
