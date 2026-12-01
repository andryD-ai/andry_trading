"""Paper Trading Simulator Engine managing virtual NAV, order fills, fees, slippage, and equity."""
from datetime import datetime, timezone
from decimal import Decimal
import uuid
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional, Tuple
from sqlalchemy import select, update, desc, func
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import Portfolio, PaperPosition, PaperOrder, TrackedTradingPlan
from src.modules.settings.service import TradeSettingsService

logger = get_logger("paper_simulator")

# Exchange fee & slippage fallbacks (live values come from trade settings, see helpers below)
MAKER_FEE_RATE = Decimal("0.0010")  # 0.10% Binance spot
TAKER_FEE_RATE = Decimal("0.0010")  # 0.10% Binance spot
DEFAULT_SLIPPAGE_RATE = Decimal("0.0005")  # 0.05%


def taker_fee_rate() -> Decimal:
    """Spot taker fee per side as a fraction (SPOT_TAKER_FEE_PCT, default 0.10%)."""
    pct = TradeSettingsService.get_cached_float("SPOT_TAKER_FEE_PCT", 0.10)
    return Decimal(str(max(0.0, pct) / 100.0))


def slippage_rate(bucket: Optional[str]) -> Decimal:
    """Expected slippage per side as a fraction: DEX meme tokens use MEME_MAX_SLIPPAGE_PCT."""
    if (bucket or "").upper() == "MEMECOIN":
        pct = TradeSettingsService.get_cached_float("MEME_MAX_SLIPPAGE_PCT", 2.5)
    else:
        pct = TradeSettingsService.get_cached_float("MAINSTREAM_SLIPPAGE_PCT", 0.05)
    return Decimal(str(max(0.0, pct) / 100.0))


def round_trip_cost_pct(bucket: Optional[str]) -> float:
    """Total entry + exit cost (fees + slippage) in percent of notional."""
    return float((taker_fee_rate() + slippage_rate(bucket)) * Decimal("2") * Decimal("100"))


def margin_leverage_for_bucket(bucket: Optional[str]) -> int:
    """Isolated leverage multiplier for MARGIN bucket (1..10); other buckets remain 1x."""
    if (bucket or "").upper() != "MARGIN":
        return 1
    return max(1, min(10, int(TradeSettingsService.get_cached_float("MARGIN_LEVERAGE", 1.0))))


def margin_borrow_rate_hourly() -> float:
    """Borrow interest per hour as a fraction of notional (MARGIN_BORROW_RATE_HOURLY_PCT)."""
    return max(0.0, TradeSettingsService.get_cached_float("MARGIN_BORROW_RATE_HOURLY_PCT", 0.0025)) / 100.0


def position_hours_held(pos: PaperPosition, now: Optional[datetime] = None) -> float:
    now = now or datetime.now(timezone.utc)
    opened = pos.opened_at or now
    if opened.tzinfo is None:
        opened = opened.replace(tzinfo=timezone.utc)
    return max(0.0, (now - opened).total_seconds() / 3600.0)


def position_notional_usd(pos: PaperPosition) -> float:
    """Actual position notional at entry (margin * leverage), falling back to allocated_margin_usd."""
    entry_notional = float(pos.entry_price or 0.0) * float(pos.quantity or 0.0)
    if entry_notional > 0.0:
        return entry_notional
    return float(pos.allocated_margin_usd or 0.0)


def accrued_margin_interest_usd(pos: PaperPosition, now: Optional[datetime] = None) -> float:
    """Borrow interest accrued so far on a MARGIN bucket position (0 for spot buckets)."""
    if (pos.capital_bucket or "").upper() != "MARGIN":
        return 0.0
    return position_notional_usd(pos) * margin_borrow_rate_hourly() * position_hours_held(pos, now)


def is_risk_free_position(pos: PaperPosition, now: Optional[datetime] = None) -> bool:
    """
    True when the stop loss already locks in breakeven after exit fee + slippage
    (and, for margin positions, the borrow interest accrued so far).
    Such positions no longer consume risk slots, the same-direction cap or the SL risk budget.
    """
    entry = float(pos.entry_price or 0.0)
    sl = float(pos.stop_loss_price or 0.0)
    if entry <= 0 or sl <= 0:
        return False
    from src.modules.execution.accounts import fee_rate_for_bucket
    buffer = float(fee_rate_for_bucket(pos.capital_bucket, "TAKER") + slippage_rate(pos.capital_bucket))
    if (pos.capital_bucket or "").upper() == "MARGIN":
        buffer += margin_borrow_rate_hourly() * position_hours_held(pos, now)
    if pos.direction == "LONG":
        return sl >= entry * (1.0 + buffer)
    return sl <= entry * (1.0 - buffer)


def estimate_plan_ticket_usd(
    bucket: str,
    entry_price: float,
    stop_loss: float,
    equity_usd: float,
    risk_pct: Optional[float] = None,
    leverage: int = 1,
) -> float:
    """
    Risk-based notional: the amount whose loss at Stop Loss (incl. round-trip costs)
    equals risk_pct of equity, capped by the per-asset margin weight and meme ticket limits.
    """
    if risk_pct is None:
        risk_pct = TradeSettingsService.get_cached_float("RISK_PER_TRADE_PCT_NORMAL", 0.5)
    entry_f = float(entry_price or 0.0)
    sl_f = float(stop_loss or 0.0)
    lev = max(1, int(leverage))
    if entry_f <= 0 or sl_f <= 0 or equity_usd <= 0 or risk_pct <= 0:
        return 0.0
    sl_dist = max(abs(entry_f - sl_f) / entry_f, 0.005)
    per_unit_loss = sl_dist + round_trip_cost_pct(bucket) / 100.0
    notional = (equity_usd * risk_pct / 100.0) / per_unit_loss

    max_weight_pct = TradeSettingsService.get_cached_float("MAX_WEIGHT_PER_ASSET_PCT", 15.0)
    notional = min(notional, (equity_usd * max_weight_pct / 100.0) * lev)
    if (bucket or "").upper() == "MEMECOIN":
        meme_usd_cap = TradeSettingsService.get_cached_float("MEME_MAX_ORDER_TICKET_USD", 20.0)
        meme_pct_cap = TradeSettingsService.get_cached_float("MEME_MAX_TICKET_PCT_NAV", 0.30)
        notional = min(notional, meme_usd_cap, equity_usd * meme_pct_cap / 100.0)
    return round(max(0.0, notional), 2)

# Canonical Memecoin base tickers (any pair with these base tokens routes to MEMECOIN bucket, NOT STABLECOIN)
MEMECOIN_BASE_TICKERS = {
    "PEPE", "DOGE", "SHIB", "WIF", "BONK", "FLOKI", "BOME", "MEME",
    "POPCAT", "BRETT", "MOG", "NEIRO", "TURBO", "PENGU", "PNUT", "ACT", "GOAT", "SPX",
}

MAINSTREAM_BASE_TICKERS = {
    "BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "AVAX", "TON", "DOT", "LINK",
    "LTC", "SUI", "APT", "ARB", "OP", "NEAR", "ATOM", "TRX", "BCH", "UNI", "AAVE", "MNT",
}


def resolve_capital_bucket(
    symbol: str,
    asset_class: Optional[str],
    execution_strategy: Optional[str],
    direction: str,
    trading_mode: str,
) -> str:
    """
    Classify a trade into one of 3 isolated capital buckets:
    - MEMECOIN: All meme coins (including meme/USDT pairs and DEX meme tokens)
    - MARGIN: Margin x1 trades (Short positions or trades when mode == MARGIN_1X)
    - STABLECOIN: Large-cap / mainstream Spot USDT Long trades (excluding memecoins)
    """
    base_sym = symbol.replace("$", "").split("/")[0].strip().upper()
    if base_sym in MAINSTREAM_BASE_TICKERS:
        is_meme = False
    else:
        is_meme = (
            "MEME" in (asset_class or "").upper()
            or "SNIP" in (execution_strategy or "").upper()
            or base_sym in MEMECOIN_BASE_TICKERS
            or symbol.strip().startswith("$")
        )
    if is_meme:
        return "MEMECOIN"
    if direction.upper() in ("BEARISH", "SHORT") or trading_mode.upper() == "MARGIN_1X":
        return "MARGIN"
    return "STABLECOIN"


def is_bucket_trading_enabled(bucket: str, raw_pref: Optional[str] = None) -> bool:
    """Return True if the given capital bucket is enabled on the dashboard (ACCURACY_FILTER_BUCKETS)."""
    from src.modules.settings.service import TradeSettingsService

    if raw_pref is None:
        raw_pref = TradeSettingsService.get_cached_str("ACCURACY_FILTER_BUCKETS", "MEMECOIN,STABLECOIN,MARGIN")
    enabled = {b.strip().upper() for b in str(raw_pref).split(",") if b.strip()}
    return bucket.upper() in enabled


@dataclass
class EntrySizing:
    allocated_usd: Decimal
    bucket: str
    is_bullish: bool
    regime: Dict[str, Any] = field(default_factory=dict)


class PaperTradingSimulator:
    """Virtual exchange execution and NAV portfolio tracking engine."""

    def __init__(self, session: Optional[AsyncSession] = None, portfolio_name: str = "DEFAULT_PAPER"):
        self._session = session
        self.portfolio_name = portfolio_name

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("Database session not bound to PaperTradingSimulator")
        return self._session

    async def get_or_create_portfolio(self, name: Optional[str] = None) -> Portfolio:
        """Fetch active portfolio or initialize fresh $10,000 USD virtual fund."""
        port_name = name or self.portfolio_name
        stmt = select(Portfolio).where(Portfolio.name == port_name)
        res = await self.session.execute(stmt)
        portfolio = res.scalars().first()

        if not portfolio:
            portfolio = Portfolio(
                name=port_name,
                initial_balance_usd=Decimal("10000.0000"),
                cash_balance_usd=Decimal("10000.0000"),
                realized_pnl_usd=Decimal("0.0000"),
                unrealized_pnl_usd=Decimal("0.0000"),
                total_equity_usd=Decimal("10000.0000"),
                peak_equity_usd=Decimal("10000.0000"),
                max_drawdown_pct=Decimal("0.0000"),
                win_trades=0,
                loss_trades=0,
                total_trades=0,
                is_active=True,
            )
            self.session.add(portfolio)
            await self.session.commit()
            await self.session.refresh(portfolio)
            logger.info("paper_portfolio_initialized", name=port_name, initial_balance=10000.0)

        return portfolio

    async def execute_plan_entry(
        self,
        plan: TrackedTradingPlan,
        current_price: float,
        portfolio_name: Optional[str] = None,
    ) -> Optional[PaperPosition]:
        """Immediate (taker) entry at current price: size with every risk check, then fill with fee + slippage."""
        portfolio = await self.get_or_create_portfolio(portfolio_name or self.portfolio_name)
        existing_pos = await self.get_open_position_for_plan(plan.id, portfolio)
        if existing_pos:
            return existing_pos
        sizing, _reason = await self.size_new_entry(plan, float(current_price), portfolio=portfolio)
        if sizing is None:
            return None
        return await self.fill_entry(plan, float(current_price), sizing.allocated_usd, "TAKER", sizing.bucket, portfolio)

    async def get_open_position_for_plan(self, plan_id: int, portfolio: Optional[Portfolio] = None) -> Optional[PaperPosition]:
        portfolio = portfolio or await self.get_or_create_portfolio()
        return (await self.session.execute(
            select(PaperPosition).where(
                PaperPosition.portfolio_id == portfolio.id,
                PaperPosition.plan_id == plan_id,
                PaperPosition.status == "OPEN",
            )
        )).scalars().first()

    async def size_new_entry(
        self,
        plan: TrackedTradingPlan,
        ref_price: float,
        portfolio: Optional[Portfolio] = None,
        risk_pct_cap: Optional[float] = None,
        notional_cap: Optional[float] = None,
    ) -> Tuple[Optional[EntrySizing], str]:
        """
        Every pre-trade check + risk-based size for a new entry at ref_price.
        Capital, slots, same-direction and SL-risk budgets also count resting (ON_BOOK) entry orders of
        other plans, exactly like an exchange that has already locked their balance.
        Returns (sizing, "OK") or (None, reason_code).
        """
        from src.database.models import ExchangeOrder

        portfolio = portfolio or await self.get_or_create_portfolio()
        trading_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
        allow_short = TradeSettingsService.get_cached_bool("ALLOW_SHORT", True)
        if trading_mode == "SPOT_STABLECOIN":
            allow_short = False

        is_bullish = plan.direction.upper() == "BULLISH"
        if not is_bullish and not allow_short:
            logger.info("paper_entry_skipped_short_disabled", symbol=plan.symbol, trading_mode=trading_mode)
            return None, "SHORT_DISABLED"

        bucket = resolve_capital_bucket(plan.symbol, plan.asset_class, plan.execution_strategy, plan.direction, trading_mode)
        is_meme = bucket == "MEMECOIN"
        if not is_bucket_trading_enabled(bucket):
            logger.info("paper_entry_skipped_bucket_disabled_on_dashboard", symbol=plan.symbol, bucket=bucket)
            return None, "BUCKET_DISABLED"
        if is_meme and trading_mode == "MARGIN_1X":
            logger.info("paper_entry_skipped_meme_not_supported_in_margin_only", symbol=plan.symbol)
            return None, "MEME_NOT_IN_MARGIN_MODE"

        # Mandatory Stop Loss on the correct side of the entry price
        entry_f = float(ref_price or 0.0)
        sl_price_f = float(plan.stop_loss or 0.0)
        sl_valid = sl_price_f > 0 and entry_f > 0 and (
            (is_bullish and sl_price_f < entry_f) or (not is_bullish and sl_price_f > entry_f)
        )
        if TradeSettingsService.get_cached_bool("MANDATORY_STOP_LOSS", True) and not sl_valid:
            logger.warning("paper_entry_blocked_invalid_stop_loss", symbol=plan.symbol, direction=plan.direction,
                           entry=entry_f, stop_loss=sl_price_f)
            return None, "INVALID_STOP_LOSS"

        # Unified risk gate: kill switch, circuit breaker, storm/high-volatility, daily/weekly loss, drawdown
        from src.modules.risk.entry_gate import evaluate_entry_gate
        gate = await evaluate_entry_gate(self.session, portfolio, is_meme=is_meme, symbol=plan.symbol,
                                         strategy=plan.execution_strategy)
        if not gate.allowed:
            return None, f"GATE:{gate.reason}"
        if not is_meme:
            from src.modules.risk import entry_gate as _entry_gate
            spread_ok, _spread = await _entry_gate.check_spread_allowed(plan.symbol)
            if not spread_ok:
                return None, "SPREAD_TOO_HIGH"
        regime_info = gate.regime
        equity_f = max(float(gate.equity_usd or 0.0), 1.0)

        # Resting entry orders of other plans (capital already locked on the exchange)
        on_book_orders = (await self.session.execute(
            select(ExchangeOrder).where(
                ExchangeOrder.portfolio_name == portfolio.name,
                ExchangeOrder.purpose == "ENTRY",
                ExchangeOrder.status == "NEW",
                ExchangeOrder.plan_id != plan.id,
            )
        )).scalars().all()
        on_book_by_plan: Dict[int, List[Any]] = {}
        for o in on_book_orders:
            on_book_by_plan.setdefault(o.plan_id, []).append(o)
        reserved_bucket = sum((o.notional_usd for o in on_book_orders if o.capital_bucket == bucket), Decimal("0"))
        reserved_total = sum((o.notional_usd for o in on_book_orders), Decimal("0"))

        # Bucket capital & available cash
        bucket_cap_map = {
            "MEMECOIN": Decimal(str(TradeSettingsService.get_cached_float("CAPITAL_MEMECOIN_USD", 500.0))),
            "STABLECOIN": Decimal(str(TradeSettingsService.get_cached_float("CAPITAL_STABLECOIN_USD", 6500.0))),
            "MARGIN": Decimal(str(TradeSettingsService.get_cached_float("CAPITAL_MARGIN_USD", 3000.0))),
        }
        bucket_cap = bucket_cap_map[bucket]
        if bucket_cap <= Decimal("0.0"):
            bucket_cap = portfolio.total_equity_usd

        bucket_positions = (await self.session.execute(
            select(PaperPosition).where(PaperPosition.portfolio_id == portfolio.id, PaperPosition.capital_bucket == bucket)
        )).scalars().all()
        used_margin = sum((p.allocated_margin_usd for p in bucket_positions if p.status == "OPEN"), Decimal("0.0"))
        bucket_realized = sum((p.realized_pnl_usd for p in bucket_positions if p.status != "OPEN"), Decimal("0.0"))

        # Reserve capital (25-50%, default 35%) stays untouched in cash
        reserve_pct = Decimal(str(TradeSettingsService.get_cached_float("RESERVE_CAPITAL_PCT", 35.0)))
        reserve_ratio = max(Decimal("0.0"), min(Decimal("0.80"), reserve_pct / Decimal("100.0")))
        bucket_reserved = bucket_cap * reserve_ratio
        bucket_deployable_cash = max(Decimal("0.0"), bucket_cap + bucket_realized - used_margin - reserved_bucket - bucket_reserved)
        portfolio_reserved = Decimal(str(equity_f)) * reserve_ratio
        portfolio_deployable_cash = max(Decimal("0.0"), portfolio.cash_balance_usd - reserved_total - portfolio_reserved)

        # Risk-based position size: loss at Stop Loss (incl. fees + slippage) = risk_pct of equity
        risk_pct = gate.risk_per_trade_pct * gate.size_multiplier
        if risk_pct_cap is not None:
            risk_pct = min(risk_pct, risk_pct_cap)

        # Soft Drawdown Throttle: halve risk after N consecutive losses until next win
        throttle_count = int(TradeSettingsService.get_cached_float("CONSECUTIVE_LOSS_THROTTLE_COUNT", 2))
        recent_closed = (await self.session.execute(
            select(PaperPosition)
            .where(PaperPosition.portfolio_id == portfolio.id,
                   PaperPosition.status.in_(("CLOSED_TP", "CLOSED_SL", "CLOSED_MANUAL")))
            .order_by(desc(PaperPosition.closed_at))
            .limit(max(throttle_count, 1))
        )).scalars().all()
        consec_losses = 0
        for cp in recent_closed:
            if float(cp.realized_pnl_usd or 0.0) < 0.0:
                consec_losses += 1
            else:
                break
        if consec_losses >= throttle_count > 0:
            risk_pct *= 0.5

        lev = margin_leverage_for_bucket(bucket)
        target_notional = estimate_plan_ticket_usd(bucket, entry_f, sl_price_f, equity_f, risk_pct, leverage=lev)
        if notional_cap is not None:
            target_notional = min(target_notional, notional_cap * lev)

        # Absolute single-trade SL risk ceiling
        sl_dist_pct = max(abs(entry_f - sl_price_f) / entry_f, 0.005) if sl_valid else 0.04
        max_single_risk_pct = TradeSettingsService.get_cached_float("MAX_SINGLE_TRADE_SL_RISK_PCT", 1.5)
        max_single_notional = (equity_f * (max_single_risk_pct / 100.0)) / sl_dist_pct
        target_margin = min(target_notional, max_single_notional) / lev

        all_open = (await self.session.execute(
            select(PaperPosition).where(PaperPosition.portfolio_id == portfolio.id, PaperPosition.status == "OPEN")
        )).scalars().all()
        open_plan_ids = {op.plan_id for op in all_open if op.plan_id is not None}
        on_book_plans: Dict[int, TrackedTradingPlan] = {}
        if on_book_by_plan:
            for bp in (await self.session.execute(
                select(TrackedTradingPlan).where(TrackedTradingPlan.id.in_(list(on_book_by_plan.keys())))
            )).scalars().all():
                on_book_plans[bp.id] = bp

        # Per-asset weight cap including exposure already held or resting in the same symbol
        symbol_exposure = sum(float(op.allocated_margin_usd or 0.0) for op in all_open if op.symbol == plan.symbol)
        symbol_exposure += sum(float(o.notional_usd) for o in on_book_orders if o.symbol == plan.symbol)
        max_weight_pct = TradeSettingsService.get_cached_float("MAX_WEIGHT_PER_ASSET_PCT", 15.0)
        weight_room = equity_f * max_weight_pct / 100.0 - symbol_exposure

        allocated_f = min(target_margin, weight_room, float(bucket_deployable_cash), float(portfolio_deployable_cash))
        allocated_usd = Decimal(str(round(max(0.0, allocated_f), 2)))

        from src.modules.execution.accounts import exchange_for_bucket, min_notional_usd
        min_order = max(10.0, min_notional_usd(exchange_for_bucket(bucket))) if not is_meme else min_notional_usd(exchange_for_bucket(bucket))
        min_margin = max(1.0, min_order / lev) if lev > 1 else min_order
        if allocated_usd < Decimal(str(round(min_margin, 2))):
            logger.warning(
                "paper_entry_skipped_insufficient_deployable_cash",
                symbol=plan.symbol, bucket=bucket, target=target_margin, leverage=lev, weight_room=round(weight_room, 2),
                bucket_deployable=float(bucket_deployable_cash), portfolio_deployable=float(portfolio_deployable_cash),
                reserved_on_book=float(reserved_total),
            )
            return None, "INSUFFICIENT_CAPITAL"

        # Committed exposure = positions still at risk + resting entry orders of plans with no position yet
        risk_open = [op for op in all_open if not is_risk_free_position(op)]
        committed_dirs: List[str] = [op.direction for op in risk_open]
        committed_buckets: List[str] = [(op.capital_bucket or "").upper() for op in all_open]
        open_sl_risk_usd = 0.0
        for op in risk_open:
            op_entry = float(op.entry_price or 0.0)
            op_sl = float(op.stop_loss_price or 0.0)
            op_sl_dist = abs(op_entry - op_sl) / op_entry if (op_entry > 0 and op_sl > 0) else 0.04
            open_sl_risk_usd += position_notional_usd(op) * op_sl_dist
        for pid, orders in on_book_by_plan.items():
            bp = on_book_plans.get(pid)
            if bp is None:
                continue
            for o in orders:
                o_price = float(o.price)
                o_sl = float(bp.stop_loss or 0.0)
                o_dist = abs(o_price - o_sl) / o_price if (o_price > 0 and o_sl > 0) else 0.04
                o_lev = margin_leverage_for_bucket(o.capital_bucket)
                open_sl_risk_usd += float(o.notional_usd) * o_lev * o_dist
            if pid not in open_plan_ids:
                committed_dirs.append("LONG" if bp.direction.upper() == "BULLISH" else "SHORT")
                committed_buckets.append((orders[0].capital_bucket or "").upper())

        new_trade_sl_risk_usd = float(allocated_usd) * lev * sl_dist_pct
        max_port_sl_risk_pct = gate.max_portfolio_sl_risk_pct or TradeSettingsService.get_cached_float("MAX_PORTFOLIO_SL_RISK_PCT", 3.0)
        max_port_sl_risk_usd = equity_f * (max_port_sl_risk_pct / 100.0)
        if (open_sl_risk_usd + new_trade_sl_risk_usd) > max_port_sl_risk_usd:
            logger.warning("paper_entry_blocked_portfolio_sl_risk_cap", symbol=plan.symbol, open_risk_usd=round(open_sl_risk_usd, 2),
                           new_risk_usd=round(new_trade_sl_risk_usd, 2), cap_usd=round(max_port_sl_risk_usd, 2))
            return None, "PORTFOLIO_SL_RISK_CAP"

        # Correlation cap: crypto assets move with BTC, so cap same-direction positions in absolute terms
        direction_candidate = "LONG" if is_bullish else "SHORT"
        max_same_dir = int(TradeSettingsService.get_cached_float("MAX_SAME_DIRECTION_POSITIONS", 3))
        same_dir = sum(1 for d in committed_dirs if d == direction_candidate)
        if max_same_dir > 0 and same_dir >= max_same_dir:
            logger.warning("paper_entry_blocked_direction_correlation_cap", symbol=plan.symbol, direction=direction_candidate,
                           same_dir=same_dir, cap=max_same_dir)
            return None, "DIRECTION_CAP"

        # Meme slot cap (safety net; plan admission enforces the same cap on pending plans)
        if is_meme:
            meme_max = int(TradeSettingsService.get_cached_float("MEME_MAX_SLOTS", 2))
            open_meme = sum(1 for b in committed_buckets if b == "MEMECOIN")
            if meme_max >= 0 and open_meme >= meme_max:
                logger.warning("paper_entry_blocked_meme_slot_cap", symbol=plan.symbol, open_meme=open_meme, cap=meme_max)
                return None, "MEME_SLOT_CAP"

        # Market regime slot limits (news day / elite override). Breakeven-locked positions do not occupy slots.
        max_pos = regime_info["max_open_positions"]
        extra_elite = regime_info["max_extra_elite_slots"]
        committed_slots = len(committed_dirs)
        if committed_slots >= (max_pos + extra_elite):
            logger.warning("paper_entry_blocked_hard_position_cap", symbol=plan.symbol, open_count=committed_slots, cap=max_pos + extra_elite)
            return None, "SLOT_CAP"
        if committed_slots >= max_pos:
            if extra_elite <= 0:
                logger.warning("paper_entry_blocked_restricted_regime_cap", symbol=plan.symbol, regime=regime_info["regime"],
                               open_count=committed_slots, cap=max_pos)
                return None, "SLOT_CAP"
            rr = float(plan.risk_reward_ratio or 2.0)
            est_score = min(100.0, 50.0 + rr * 12.0)
            elite_min = TradeSettingsService.get_cached_float("ELITE_OVERRIDE_MIN_SCORE", 78.0)
            elite_delta = TradeSettingsService.get_cached_float("ELITE_OVERRIDE_SCORE_DELTA", 12.0)
            if est_score < elite_min or est_score < (62.0 + elite_delta):
                logger.warning("paper_entry_blocked_elite_threshold_not_met", symbol=plan.symbol, score=est_score,
                               required=max(elite_min, 62.0 + elite_delta))
                return None, "SLOT_CAP"

        return EntrySizing(allocated_usd=allocated_usd, bucket=bucket, is_bullish=is_bullish, regime=regime_info), "OK"

    async def fill_entry(
        self,
        plan: TrackedTradingPlan,
        fill_price: float,
        notional_usd: Decimal,
        liquidity: str,
        bucket: str,
        portfolio: Optional[Portfolio] = None,
    ) -> PaperPosition:
        """
        Book an entry fill. MAKER fills (resting limit orders) execute exactly at the limit price;
        TAKER fills pay slippage. A second tranche of the same plan scales into the open position.
        """
        from src.modules.execution.accounts import fee_rate_for_bucket

        portfolio = portfolio or await self.get_or_create_portfolio()
        is_bullish = plan.direction.upper() == "BULLISH"
        px = Decimal(str(round(float(fill_price), 8)))
        slip = slippage_rate(bucket) if liquidity.upper() == "TAKER" else Decimal("0")
        exec_price = px * (Decimal("1.0") + slip) if is_bullish else px * (Decimal("1.0") - slip)
        margin = Decimal(str(notional_usd))
        lev = Decimal(str(margin_leverage_for_bucket(bucket)))
        notional = margin * lev
        quantity = notional / exec_price
        fee_usd = notional * fee_rate_for_bucket(bucket, liquidity)

        portfolio.cash_balance_usd -= (margin + fee_usd)
        side = "BUY" if is_bullish else "SELL"
        order_code = f"ORD-{plan.symbol.replace('/', '').replace('$', '')[:4]}-{int(datetime.now(timezone.utc).timestamp())}-{uuid.uuid4().hex[:4].upper()}"
        self.session.add(PaperOrder(
            portfolio_id=portfolio.id,
            symbol=plan.symbol,
            side=side,
            order_type="LIMIT_MAKER" if liquidity.upper() == "MAKER" else "MARKET",
            price=px,
            slippage_pct=slip,
            executed_price=exec_price,
            quantity=quantity,
            notional_usd=notional,
            fee_usd=fee_usd,
            status="FILLED",
            client_order_id=order_code,
            reason=f"ENTRY_PLAN_{plan.plan_code}",
        ))

        position = await self.get_open_position_for_plan(plan.id, portfolio)
        if position is not None:
            # Scale-in (second tranche): weighted average entry, same plan stop / target
            total_qty = position.quantity + quantity
            position.entry_price = ((position.entry_price * position.quantity) + (exec_price * quantity)) / total_qty
            position.quantity = total_qty
            position.allocated_margin_usd = position.allocated_margin_usd + margin
            position.fees_paid_usd = (position.fees_paid_usd or Decimal("0")) + fee_usd
            position.current_price = px
        else:
            portfolio.total_trades += 1
            position = PaperPosition(
                portfolio_id=portfolio.id,
                plan_id=plan.id,
                symbol=plan.symbol,
                direction="LONG" if is_bullish else "SHORT",
                quantity=quantity,
                entry_price=exec_price,
                current_price=px,
                stop_loss_price=plan.stop_loss,
                take_profit_price=plan.take_profit_1,
                allocated_margin_usd=margin,
                capital_bucket=bucket,
                realized_pnl_usd=Decimal("0.0000"),
                unrealized_pnl_usd=Decimal("0.0000"),
                unrealized_pnl_pct=Decimal("0.0000"),
                fees_paid_usd=fee_usd,
                status="OPEN",
                opened_at=datetime.now(timezone.utc),
            )
            self.session.add(position)
        await self.session.commit()
        await self.session.refresh(position)
        logger.info("paper_position_filled", symbol=plan.symbol, liquidity=liquidity, notional=float(notional),
                    exec_price=float(exec_price), fee=float(fee_usd), position_margin=float(position.allocated_margin_usd))
        return position

    async def update_positions_market_price(self, symbol: str, current_price: float) -> List[PaperPosition]:
        """Update floating PnL and total NAV equity for all open positions matching symbol."""
        portfolio = await self.get_or_create_portfolio()
        curr_dec = Decimal(str(round(current_price, 8)))

        stmt = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.symbol == symbol,
            PaperPosition.status == "OPEN",
        )
        positions = (await self.session.execute(stmt)).scalars().all()
        to_liquidate: List[PaperPosition] = []
        for pos in positions:
            pos.current_price = curr_dec
            if pos.direction == "LONG":
                gross_unpnl = (curr_dec - pos.entry_price) * pos.quantity
                pct = ((curr_dec - pos.entry_price) / pos.entry_price) * Decimal("100")
            else:
                gross_unpnl = (pos.entry_price - curr_dec) * pos.quantity
                pct = ((pos.entry_price - curr_dec) / pos.entry_price) * Decimal("100")

            pos.unrealized_pnl_usd = gross_unpnl - Decimal(str(round(accrued_margin_interest_usd(pos), 8)))
            pos.unrealized_pnl_pct = pct
            if pos.allocated_margin_usd > Decimal("0") and pos.unrealized_pnl_usd <= -(pos.allocated_margin_usd * Decimal("0.95")):
                to_liquidate.append(pos)

        for liq_pos in to_liquidate:
            logger.warning("paper_position_isolated_liquidation", symbol=liq_pos.symbol, margin=float(liq_pos.allocated_margin_usd),
                           unpnl=float(liq_pos.unrealized_pnl_usd), price=current_price)
            await self.close_open_position(liq_pos, current_price, reason="LIQUIDATED_ISOLATED", portfolio=portfolio)

        # Recompute total equity and portfolio unrealized PnL
        stmt_all_open = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.status == "OPEN",
        )
        all_open = (await self.session.execute(stmt_all_open)).scalars().all()
        total_open_margin = sum((p.allocated_margin_usd for p in all_open), Decimal("0.0"))
        total_open_unpnl = sum((p.unrealized_pnl_usd for p in all_open), Decimal("0.0"))

        portfolio.unrealized_pnl_usd = total_open_unpnl
        portfolio.total_equity_usd = portfolio.cash_balance_usd + total_open_margin + total_open_unpnl

        # Track peak and drawdown
        if portfolio.total_equity_usd > portfolio.peak_equity_usd:
            portfolio.peak_equity_usd = portfolio.total_equity_usd

        if portfolio.peak_equity_usd > Decimal("0.0"):
            dd = ((portfolio.peak_equity_usd - portfolio.total_equity_usd) / portfolio.peak_equity_usd) * Decimal("100")
            portfolio.max_drawdown_pct = max(portfolio.max_drawdown_pct, dd)

        await self.session.commit()
        return positions

    async def close_position_by_plan(
        self,
        plan_id: int,
        exit_price: float,
        reason: str = "TAKE_PROFIT",
    ) -> Optional[PaperPosition]:
        """Close an open position associated with a plan when TP or SL is triggered."""
        portfolio = await self.get_or_create_portfolio()
        stmt = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.plan_id == plan_id,
            PaperPosition.status == "OPEN",
        )
        pos = (await self.session.execute(stmt)).scalars().first()
        if not pos:
            # Check if there is already a closed position for this plan
            stmt_closed = select(PaperPosition).where(
                PaperPosition.portfolio_id == portfolio.id,
                PaperPosition.plan_id == plan_id,
            )
            already_closed = (await self.session.execute(stmt_closed)).scalars().first()
            if already_closed:
                return already_closed

            # If open position record was missing, recover from TrackedTradingPlan to execute fill
            stmt_plan = select(TrackedTradingPlan).where(TrackedTradingPlan.id == plan_id)
            plan = (await self.session.execute(stmt_plan)).scalars().first()
            if plan:
                curr_p = float(plan.entry_executed_price or plan.initial_price)
                pos = await self.execute_plan_entry(plan, curr_p)
                if not pos:
                    return None
            else:
                return None

        return await self.close_open_position(pos, exit_price, reason=reason, portfolio=portfolio)

    async def close_open_position(
        self,
        pos: PaperPosition,
        exit_price: float,
        reason: str = "MANUAL_CLOSE",
        portfolio: Optional[Portfolio] = None,
    ) -> PaperPosition:
        """Close a specific open position at exit_price, booking realized PnL, fees and slippage."""
        portfolio = portfolio or await self.get_or_create_portfolio()
        exit_dec = Decimal(str(round(exit_price, 8)))
        from src.modules.execution.accounts import fee_rate_for_bucket, liquidity_for_exit_reason
        exit_liquidity = liquidity_for_exit_reason(reason)
        exit_slip = slippage_rate(pos.capital_bucket) if exit_liquidity == "TAKER" else Decimal("0")
        exit_fee_rate = fee_rate_for_bucket(pos.capital_bucket, exit_liquidity)

        # Slippage on exit
        if pos.direction == "LONG":
            exec_exit = exit_dec * (Decimal("1.0") - exit_slip)
            exit_side = "SELL"
            gross_pnl = (exec_exit - pos.entry_price) * pos.quantity
        else:
            exec_exit = exit_dec * (Decimal("1.0") + exit_slip)
            exit_side = "BUY"
            gross_pnl = (pos.entry_price - exec_exit) * pos.quantity

        exit_notional = exec_exit * pos.quantity
        # Margin borrow interest is charged together with the exit fee
        exit_fee = exit_notional * exit_fee_rate + Decimal(str(round(accrued_margin_interest_usd(pos), 8)))

        # fees_paid_usd also holds exit fees of earlier partial closes, which were already deducted from the
        # realized PnL of those partials: only the remaining entry fee + this exit fee belong to this close.
        prior_partial_exit_fees = (await self.session.execute(
            select(func.coalesce(func.sum(PaperOrder.fee_usd), 0)).where(
                PaperOrder.position_id == pos.id,
                PaperOrder.reason.like("%PCT"),
            )
        )).scalar() or Decimal("0")
        remaining_entry_fees = max(Decimal("0"), (pos.fees_paid_usd or Decimal("0")) - Decimal(str(prior_partial_exit_fees)))
        net_pnl = gross_pnl - remaining_entry_fees - exit_fee
        # Reported total fees = every entry fill + every partial exit + this exit (from the order ledger)
        total_trade_fees = pos.fees_paid_usd + exit_fee
        if prior_partial_exit_fees and pos.plan_id is not None:
            plan_code = (await self.session.execute(
                select(TrackedTradingPlan.plan_code).where(TrackedTradingPlan.id == pos.plan_id)
            )).scalar()
            if plan_code:
                entry_fees_total = (await self.session.execute(
                    select(func.coalesce(func.sum(PaperOrder.fee_usd), 0)).where(
                        PaperOrder.portfolio_id == pos.portfolio_id,
                        PaperOrder.reason == f"ENTRY_PLAN_{plan_code}",
                    )
                )).scalar() or Decimal("0")
                if entry_fees_total:
                    total_trade_fees = Decimal(str(entry_fees_total)) + Decimal(str(prior_partial_exit_fees)) + exit_fee

        # Return capital + gross pnl - exit fee (incl. borrow interest) to cash balance;
        # isolated margin caps realized loss at the position's collateral + entry fees.
        returned_cash = pos.allocated_margin_usd + gross_pnl - exit_fee
        if returned_cash < Decimal("0.0"):
            net_pnl = max(net_pnl, -(pos.allocated_margin_usd + remaining_entry_fees))
        portfolio.cash_balance_usd += max(Decimal("0.0"), returned_cash)
        portfolio.realized_pnl_usd += net_pnl

        if net_pnl >= Decimal("0.0"):
            portfolio.win_trades += 1
            status = "CLOSED_TP"
        else:
            portfolio.loss_trades += 1
            status = "CLOSED_SL" if any(k in reason.upper() for k in ("SL", "STOP", "LOSS", "LIQUIDAT")) else "CLOSED_MANUAL"

        pos.status = status
        pos.closed_at = datetime.now(timezone.utc)
        pos.fees_paid_usd = total_trade_fees
        pos.realized_pnl_usd = (pos.realized_pnl_usd or Decimal("0.0")) + net_pnl
        pos.unrealized_pnl_usd = Decimal("0.0")

        # Record exit order
        order_code = f"ORD-EXIT-{pos.symbol.replace('/', '')[:4]}-{int(datetime.now(timezone.utc).timestamp())}-{uuid.uuid4().hex[:4].upper()}"
        exit_order = PaperOrder(
            portfolio_id=portfolio.id,
            position_id=pos.id,
            symbol=pos.symbol,
            side=exit_side,
            order_type="MARKET",
            price=exit_dec,
            slippage_pct=exit_slip,
            executed_price=exec_exit,
            quantity=pos.quantity,
            notional_usd=exit_notional,
            fee_usd=exit_fee,
            status="FILLED",
            client_order_id=order_code,
            reason=reason,
        )
        self.session.add(exit_order)

        # Update total equity
        stmt_all_open = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.status == "OPEN",
        )
        all_open = (await self.session.execute(stmt_all_open)).scalars().all()
        total_open_margin = sum((p.allocated_margin_usd for p in all_open), Decimal("0.0"))
        total_open_unpnl = sum((p.unrealized_pnl_usd for p in all_open), Decimal("0.0"))
        portfolio.unrealized_pnl_usd = total_open_unpnl
        portfolio.total_equity_usd = portfolio.cash_balance_usd + total_open_margin + total_open_unpnl

        await self.session.commit()
        await self.session.refresh(pos)

        logger.info(
            "paper_position_closed",
            symbol=pos.symbol,
            reason=reason,
            net_pnl=float(net_pnl),
            status=status,
            portfolio_equity=float(portfolio.total_equity_usd),
        )
        return pos

    async def partial_close_position_by_plan(
        self,
        plan_id: int,
        exit_price: float,
        close_ratio: float,
        new_stop_loss: Optional[float] = None,
        reason: str = "PARTIAL_TP1",
    ) -> Optional[PaperPosition]:
        """Partially close an open position (e.g. 25% or 70% at TP1) and trail SL for the remaining runner."""
        if close_ratio >= 0.99:
            return await self.close_position_by_plan(plan_id, exit_price, reason=reason)
        if close_ratio <= 0.0:
            return None

        portfolio = await self.get_or_create_portfolio()
        stmt = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.plan_id == plan_id,
            PaperPosition.status == "OPEN",
        )
        pos = (await self.session.execute(stmt)).scalars().first()
        if not pos:
            return None

        ratio_dec = Decimal(str(round(close_ratio, 4)))
        exit_dec = Decimal(str(round(exit_price, 8)))
        from src.modules.execution.accounts import fee_rate_for_bucket, liquidity_for_exit_reason
        exit_liquidity = liquidity_for_exit_reason(reason)
        exit_slip = slippage_rate(pos.capital_bucket) if exit_liquidity == "TAKER" else Decimal("0")
        exit_fee_rate = fee_rate_for_bucket(pos.capital_bucket, exit_liquidity)
        close_qty = pos.quantity * ratio_dec
        close_margin = pos.allocated_margin_usd * ratio_dec
        entry_fee_portion = pos.fees_paid_usd * ratio_dec

        if pos.direction == "LONG":
            exec_exit = exit_dec * (Decimal("1.0") - exit_slip)
            exit_side = "SELL"
            gross_pnl = (exec_exit - pos.entry_price) * close_qty
        else:
            exec_exit = exit_dec * (Decimal("1.0") + exit_slip)
            exit_side = "BUY"
            gross_pnl = (pos.entry_price - exec_exit) * close_qty

        exit_notional = exec_exit * close_qty
        # Borrow interest accrued on the closed portion of a margin position
        exit_fee = exit_notional * exit_fee_rate + Decimal(str(round(accrued_margin_interest_usd(pos) * float(ratio_dec), 8)))
        net_pnl = gross_pnl - entry_fee_portion - exit_fee

        returned_cash = close_margin + gross_pnl - exit_fee
        portfolio.cash_balance_usd += max(Decimal("0.0"), returned_cash)
        portfolio.realized_pnl_usd += net_pnl

        pos.quantity = pos.quantity - close_qty
        pos.allocated_margin_usd = pos.allocated_margin_usd - close_margin
        pos.fees_paid_usd = (pos.fees_paid_usd - entry_fee_portion) + exit_fee
        pos.realized_pnl_usd = (pos.realized_pnl_usd or Decimal("0.0")) + net_pnl
        pos.current_price = exit_dec
        if new_stop_loss is not None:
            pos.stop_loss_price = Decimal(str(round(new_stop_loss, 8)))

        if pos.direction == "LONG":
            pos.unrealized_pnl_usd = (exit_dec - pos.entry_price) * pos.quantity
            pos.unrealized_pnl_pct = ((exit_dec - pos.entry_price) / pos.entry_price) * Decimal("100")
        else:
            pos.unrealized_pnl_usd = (pos.entry_price - exit_dec) * pos.quantity
            pos.unrealized_pnl_pct = ((pos.entry_price - exit_dec) / pos.entry_price) * Decimal("100")

        order_code = f"ORD-PART-{pos.symbol.replace('/', '')[:4]}-{int(datetime.now(timezone.utc).timestamp())}-{uuid.uuid4().hex[:4].upper()}"
        partial_order = PaperOrder(
            portfolio_id=portfolio.id,
            position_id=pos.id,
            symbol=pos.symbol,
            side=exit_side,
            order_type="MARKET",
            price=exit_dec,
            slippage_pct=exit_slip,
            executed_price=exec_exit,
            quantity=close_qty,
            notional_usd=exit_notional,
            fee_usd=exit_fee,
            status="FILLED",
            client_order_id=order_code,
            reason=f"{reason}_{int(close_ratio * 100)}PCT",
        )
        self.session.add(partial_order)

        stmt_all_open = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.status == "OPEN",
        )
        all_open = (await self.session.execute(stmt_all_open)).scalars().all()
        total_open_margin = sum((p.allocated_margin_usd for p in all_open), Decimal("0.0"))
        total_open_unpnl = sum((p.unrealized_pnl_usd for p in all_open), Decimal("0.0"))
        portfolio.unrealized_pnl_usd = total_open_unpnl
        portfolio.total_equity_usd = portfolio.cash_balance_usd + total_open_margin + total_open_unpnl

        await self.session.commit()
        await self.session.refresh(pos)
        logger.info(
            "paper_position_partial_closed",
            symbol=pos.symbol,
            close_ratio=close_ratio,
            partial_net_pnl=float(net_pnl),
            new_stop_loss=new_stop_loss,
        )
        return pos

    async def get_portfolio_summary(self) -> Dict[str, Any]:
        """Return formatted summary of virtual NAV, per-bucket PnL (MEMECOIN/STABLECOIN/MARGIN), and combined totals."""
        portfolio = await self.get_or_create_portfolio()

        # Reconcile any closed TrackedTradingPlan that lacks a PaperPosition record in DEFAULT_PAPER (or test sandbox)
        # Ensures no trade loss or win (e.g. meme -10% stop loss) is dropped from the profile
        if portfolio.name == "DEFAULT_PAPER" or "SANDBOX" in portfolio.name:
            try:
                stmt_closed_plans = select(TrackedTradingPlan).where(
                    TrackedTradingPlan.status.in_([
                        "HIT_STOP_LOSS", "HIT_TP1", "HIT_TP2", "HIT_TP1_TRAILING", "EARLY_EXIT_REVERSAL"
                    ])
                )
                if portfolio.name != "DEFAULT_PAPER":
                    stmt_closed_plans = stmt_closed_plans.where(TrackedTradingPlan.symbol.startswith("NEGTEST"))
                closed_plans = (await self.session.execute(stmt_closed_plans)).scalars().all()
                
                stmt_existing_plan_ids = select(PaperPosition.plan_id).where(
                    PaperPosition.portfolio_id == portfolio.id,
                    PaperPosition.plan_id.isnot(None),
                )
                existing_plan_ids = set((await self.session.execute(stmt_existing_plan_ids)).scalars().all())

                reconciled_any = False
                for cp in closed_plans:
                    if cp.id not in existing_plan_ids:
                        trading_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
                        cp_bucket = resolve_capital_bucket(
                            symbol=cp.symbol,
                            asset_class=cp.asset_class,
                            execution_strategy=cp.execution_strategy,
                            direction=cp.direction,
                            trading_mode=trading_mode,
                        )
                        ticket_usd = Decimal(str(TradeSettingsService.get_cached_float("MEME_MAX_ORDER_TICKET_USD", 30.0))) if cp_bucket == "MEMECOIN" else Decimal("65.0")
                        entry_p = cp.entry_executed_price or ((cp.entry_low + cp.entry_high) / Decimal("2"))
                        entry_p = max(entry_p, Decimal("0.00000001"))
                        qty = ticket_usd / entry_p
                        pnl_pct = Decimal(str(cp.realized_pnl_pct or 0.0))
                        fees = ticket_usd * Decimal("0.001")
                        net_pnl_usd = (ticket_usd * (pnl_pct / Decimal("100.0"))) - fees
                        is_loss = (pnl_pct < 0 or "SL" in cp.status)
                        pos_status = "CLOSED_SL" if is_loss else "CLOSED_TP"
                        exit_p = cp.stop_loss if is_loss else (cp.take_profit_1 or entry_p)

                        rec_pos = PaperPosition(
                            portfolio_id=portfolio.id,
                            plan_id=cp.id,
                            symbol=cp.symbol,
                            direction="LONG" if cp.direction.upper() == "BULLISH" else "SHORT",
                            quantity=qty,
                            entry_price=entry_p,
                            current_price=exit_p,
                            stop_loss_price=cp.stop_loss,
                            take_profit_price=cp.take_profit_1,
                            allocated_margin_usd=ticket_usd,
                            capital_bucket=cp_bucket,
                            realized_pnl_usd=Decimal(str(round(float(net_pnl_usd), 4))),
                            unrealized_pnl_usd=Decimal("0.0"),
                            unrealized_pnl_pct=Decimal("0.0"),
                            fees_paid_usd=fees,
                            status=pos_status,
                            opened_at=cp.activated_at or cp.created_at,
                            closed_at=cp.closed_at or datetime.now(timezone.utc),
                        )
                        self.session.add(rec_pos)
                        reconciled_any = True
                        logger.info("reconciled_closed_plan_into_paper_position", plan_code=cp.plan_code, bucket=cp_bucket, net_pnl=float(net_pnl_usd))

                if reconciled_any:
                    await self.session.commit()
            except Exception as rec_err:
                logger.warning("portfolio_reconciliation_warning", error=str(rec_err))

        # Fetch all positions for accurate per-bucket breakdown
        stmt_all = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
        ).order_by(desc(PaperPosition.opened_at))
        all_positions = (await self.session.execute(stmt_all)).scalars().all()

        open_positions = [p for p in all_positions if p.status == "OPEN"]
        closed_positions = [p for p in all_positions if p.status in ("CLOSED_TP", "CLOSED_SL", "CLOSED_MANUAL")]

        # Configured capital per bucket
        cap_meme = TradeSettingsService.get_cached_float("CAPITAL_MEMECOIN_USD", 500.0)
        cap_stable = TradeSettingsService.get_cached_float("CAPITAL_STABLECOIN_USD", 6500.0)
        cap_margin = TradeSettingsService.get_cached_float("CAPITAL_MARGIN_USD", 3000.0)
        bucket_caps = {
            "MEMECOIN": cap_meme,
            "STABLECOIN": cap_stable,
            "MARGIN": cap_margin,
        }

        trading_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
        reserve_pct = TradeSettingsService.get_cached_float("RESERVE_CAPITAL_PCT", 35.0)
        reserve_ratio = max(0.0, min(0.80, reserve_pct / 100.0))
        est_equity = float(portfolio.total_equity_usd or portfolio.initial_balance_usd or 0.0)

        from src.database.models import ExchangeOrder
        trading_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
        est_equity = float(portfolio.total_equity_usd or portfolio.initial_balance_usd or 0.0)

        waiting_plans_all = (await self.session.execute(
            select(TrackedTradingPlan).where(TrackedTradingPlan.status == "WAITING_ENTRY")
        )).scalars().all()
        resting_orders_all = (await self.session.execute(
            select(ExchangeOrder).where(
                ExchangeOrder.portfolio_name == portfolio.name,
                ExchangeOrder.purpose == "ENTRY",
                ExchangeOrder.status.in_(["NEW", "PARTIALLY_FILLED"]),
            )
        )).scalars().all()

        buckets_summary: Dict[str, Dict[str, Any]] = {}
        for b_name, b_cap in bucket_caps.items():
            b_open = [p for p in open_positions if (p.capital_bucket or "STABLECOIN").upper() == b_name]
            b_closed = [p for p in all_positions if p.status in ("CLOSED_TP", "CLOSED_SL", "CLOSED_MANUAL") and (p.capital_bucket or "STABLECOIN").upper() == b_name]
            b_waiting = [
                wp for wp in waiting_plans_all
                if resolve_capital_bucket(wp.symbol, wp.asset_class, wp.execution_strategy, wp.direction, trading_mode) == b_name
            ]
            b_resting = [
                eo for eo in resting_orders_all
                if (eo.capital_bucket or "STABLECOIN").upper() == b_name
            ]

            used_margin = sum(float(p.allocated_margin_usd) for p in b_open)
            resting_margin = sum(
                float(eo.notional_usd or 0.0) * (
                    max(0.0, (float(eo.quantity or 0.0) - float(eo.filled_qty or 0.0)) / float(eo.quantity))
                    if float(eo.quantity or 0.0) > 0 else 1.0
                )
                for eo in b_resting
            )
            resting_plan_ids = {eo.plan_id for eo in b_resting if eo.plan_id is not None}
            pending_margin = round(sum(
                estimate_plan_ticket_usd(
                    b_name,
                    float((wp.entry_low + wp.entry_high) / Decimal("2")) if (wp.entry_low and wp.entry_high) else float(wp.initial_price or 0.0),
                    float(wp.stop_loss or 0.0),
                    est_equity,
                )
                for wp in b_waiting
                if wp.id not in resting_plan_ids
            ), 2)
            invested_and_placed = round(used_margin + resting_margin + pending_margin, 2)

            unrealized = sum(float(p.unrealized_pnl_usd) for p in b_open)
            realized = sum(float(p.realized_pnl_usd or 0.0) for p in b_closed)
            net_profit = round(realized + unrealized, 4)
            # Active positions + resting orders + WAITING_ENTRY plans all count against invested/available capital
            avail_cash = round(max(0.0, b_cap + realized - invested_and_placed), 4)
            curr_equity = round(b_cap + net_profit, 4)
            b_roi = round((net_profit / b_cap * 100.0), 2) if b_cap > 0 else 0.0
            b_wins = sum(1 for p in b_closed if float(p.realized_pnl_usd or 0.0) >= 0.0)
            b_losses = sum(1 for p in b_closed if float(p.realized_pnl_usd or 0.0) < 0.0)
            b_total_closed = b_wins + b_losses
            b_winrate = round((b_wins / b_total_closed * 100.0), 2) if b_total_closed > 0 else 0.0

            buckets_summary[b_name] = {
                "allocated_capital_usd": round(b_cap, 2),
                "used_margin_usd": invested_and_placed,
                "active_margin_usd": round(used_margin, 2),
                "resting_margin_usd": round(resting_margin, 2),
                "pending_margin_usd": pending_margin,
                "waiting_orders_count": len(b_waiting),
                "available_cash_usd": round(avail_cash, 2),
                "realized_pnl_usd": round(realized, 4),
                "unrealized_pnl_usd": round(unrealized, 4),
                "net_profit_usd": net_profit,
                "current_equity_usd": round(curr_equity, 2),
                "roi_pct": b_roi,
                "open_positions_count": len(b_open),
                "win_trades": b_wins,
                "loss_trades": b_losses,
                "win_rate_pct": b_winrate,
            }

        combined_wins = sum(b["win_trades"] for b in buckets_summary.values())
        combined_losses = sum(b["loss_trades"] for b in buckets_summary.values())
        combined_realized = round(sum(b["realized_pnl_usd"] for b in buckets_summary.values()), 4)
        combined_unrealized = round(sum(b["unrealized_pnl_usd"] for b in buckets_summary.values()), 4)
        combined_net_profit = round(combined_realized + combined_unrealized, 4)
        combined_used_margin = round(sum(b["used_margin_usd"] for b in buckets_summary.values()), 2)

        total_closed = combined_wins + combined_losses
        winrate = round((combined_wins / total_closed * 100), 2) if total_closed > 0 else 0.0

        # Synchronize portfolio DB record with accurate aggregated PnL and trade counts
        portfolio.realized_pnl_usd = Decimal(str(combined_realized))
        portfolio.unrealized_pnl_usd = Decimal(str(combined_unrealized))
        portfolio.win_trades = combined_wins
        portfolio.loss_trades = combined_losses
        portfolio.total_trades = total_closed + len(open_positions)
        portfolio.total_equity_usd = portfolio.initial_balance_usd + portfolio.realized_pnl_usd + portfolio.unrealized_pnl_usd
        portfolio.cash_balance_usd = max(Decimal("0.0"), portfolio.total_equity_usd - sum((p.allocated_margin_usd for p in open_positions), Decimal("0.0")) - portfolio.unrealized_pnl_usd)
        await self.session.commit()

        init_bal = float(portfolio.initial_balance_usd)
        roi_pct = round(((float(portfolio.total_equity_usd) - init_bal) / init_bal * 100), 2) if init_bal > 0 else 0.0
        combined_net_profit = round(combined_realized + combined_unrealized, 4)
        combined_used_margin = round(sum(b["used_margin_usd"] for b in buckets_summary.values()), 2)

        # Compute worst-case SL risk (excluding free-rolled positions where SL >= Entry)
        open_sl_risk_usd = 0.0
        free_rolled_count = 0
        for op in open_positions:
            op_entry = float(op.entry_price or 0.0)
            op_sl = float(op.stop_loss_price or 0.0)
            if is_risk_free_position(op):
                free_rolled_count += 1
            else:
                op_sl_dist = abs(op_entry - op_sl) / op_entry if (op_entry > 0 and op_sl > 0) else 0.04
                open_sl_risk_usd += float(op.allocated_margin_usd or 0.0) * op_sl_dist

        reserve_pct = TradeSettingsService.get_cached_float("RESERVE_CAPITAL_PCT", 35.0)
        max_sl_risk_pct = TradeSettingsService.get_cached_float("MAX_PORTFOLIO_SL_RISK_PCT", 10.0)
        total_eq_f = float(portfolio.total_equity_usd or 1500.0)
        reserve_usd = round(total_eq_f * (reserve_pct / 100.0), 2)
        open_sl_risk_pct = round((open_sl_risk_usd / total_eq_f) * 100.0, 2) if total_eq_f > 0 else 0.0

        from src.modules.risk.macro_sensor import macro_sensor
        regime_info = await macro_sensor.evaluate_market_regime_limits(self.session)

        return {
            "portfolio_name": portfolio.name,
            "initial_balance_usd": init_bal,
            "cash_balance_usd": float(portfolio.cash_balance_usd),
            "total_equity_usd": float(portfolio.total_equity_usd),
            "unrealized_pnl_usd": combined_unrealized,
            "realized_pnl_usd": combined_realized,
            "net_profit_usd": combined_net_profit,
            "roi_pct": roi_pct,
            "peak_equity_usd": float(portfolio.peak_equity_usd),
            "max_drawdown_pct": float(portfolio.max_drawdown_pct),
            "total_trades": portfolio.total_trades,
            "win_trades": portfolio.win_trades,
            "loss_trades": portfolio.loss_trades,
            "win_rate_pct": winrate,
            "open_positions_count": len(open_positions),
            "buckets": buckets_summary,
            "risk_budget": {
                "reserve_capital_pct": reserve_pct,
                "reserve_capital_usd": reserve_usd,
                "open_sl_risk_usd": round(open_sl_risk_usd, 2),
                "open_sl_risk_pct": open_sl_risk_pct,
                "max_portfolio_sl_risk_pct": max_sl_risk_pct,
                "free_rolled_positions_count": free_rolled_count,
                "market_regime": regime_info["regime"],
                "regime_reason": regime_info["reason"],
                "max_open_positions": regime_info["max_open_positions"],
                "max_extra_elite_slots": regime_info["max_extra_elite_slots"],
                "daily_llm_regime": regime_info["daily_llm_regime"],
                "daily_bucket_weights": regime_info["daily_bucket_weights"],
            },
            "combined": {
                "total_capital_usd": round(sum(bucket_caps.values()), 2),
                "used_margin_usd": combined_used_margin,
                "realized_pnl_usd": round(combined_realized, 4),
                "unrealized_pnl_usd": round(combined_unrealized, 4),
                "net_profit_usd": combined_net_profit,
                "total_equity_usd": float(portfolio.total_equity_usd),
                "roi_pct": roi_pct,
                "win_trades": portfolio.win_trades,
                "loss_trades": portfolio.loss_trades,
                "win_rate_pct": winrate,
            },
            "open_positions": [
                {
                    "id": p.id,
                    "plan_id": p.plan_id,
                    "symbol": p.symbol,
                    "direction": p.direction,
                    "capital_bucket": p.capital_bucket or "STABLECOIN",
                    "quantity": float(p.quantity),
                    "entry_price": float(p.entry_price),
                    "current_price": float(p.current_price),
                    "allocated_margin_usd": float(p.allocated_margin_usd),
                    "unrealized_pnl_usd": float(p.unrealized_pnl_usd),
                    "unrealized_pnl_pct": float(p.unrealized_pnl_pct),
                    "fees_paid_usd": float(p.fees_paid_usd),
                    "status": p.status,
                    "opened_at": p.opened_at.isoformat() if p.opened_at else None,
                }
                for p in open_positions
            ],
            "recent_closed_positions": [
                {
                    "id": p.id,
                    "symbol": p.symbol,
                    "direction": p.direction,
                    "capital_bucket": p.capital_bucket or "STABLECOIN",
                    "entry_price": float(p.entry_price),
                    "current_price": float(p.current_price),
                    "allocated_margin_usd": float(p.allocated_margin_usd),
                    "realized_pnl_usd": float(p.realized_pnl_usd or 0.0),
                    "status": p.status,
                    "fees_paid_usd": float(p.fees_paid_usd),
                    "closed_at": p.closed_at.isoformat() if p.closed_at else None,
                }
                for p in closed_positions
            ],
        }

    async def reset_portfolio(self, initial_balance: float = 10000.0) -> Portfolio:
        """Reset virtual portfolio back to clean $10,000 USD balance."""
        portfolio = await self.get_or_create_portfolio()
        portfolio.initial_balance_usd = Decimal(str(initial_balance))
        portfolio.cash_balance_usd = Decimal(str(initial_balance))
        portfolio.realized_pnl_usd = Decimal("0.0000")
        portfolio.unrealized_pnl_usd = Decimal("0.0000")
        portfolio.total_equity_usd = Decimal(str(initial_balance))
        portfolio.peak_equity_usd = Decimal(str(initial_balance))
        portfolio.max_drawdown_pct = Decimal("0.0000")
        portfolio.win_trades = 0
        portfolio.loss_trades = 0
        portfolio.total_trades = 0

        # Preserve all historical positions (never delete trading history); mark OPEN ones as CLOSED_RESET
        from sqlalchemy import update
        await self.session.execute(
            update(PaperPosition)
            .where(
                PaperPosition.portfolio_id == portfolio.id,
                PaperPosition.status == "OPEN",
            )
            .values(
                status="CLOSED_RESET",
                closed_at=datetime.now(timezone.utc),
            )
        )

        await self.session.commit()
        await self.session.refresh(portfolio)
        logger.info("paper_portfolio_reset_success", initial_balance=initial_balance)
        return portfolio
