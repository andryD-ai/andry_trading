"""Unified pre-entry risk gate.

Every new position (pending plan fill, meme radar instant entry, periodic auto entry)
goes through PaperTradingSimulator.size_new_entry (resting maker orders via the execution backend, or
immediate execute_plan_entry), which calls evaluate_entry_gate()
first. The gate blocks entries on emergency locks, dangerous market regimes and
portfolio loss limits, and returns the risk budget to use for sizing.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import PaperPosition, Portfolio
from src.modules.settings.service import TradeSettingsService

logger = get_logger("entry_gate")

COUNTED_CLOSED_STATUSES = ("CLOSED_TP", "CLOSED_SL", "CLOSED_MANUAL")


@dataclass
class EntryGateResult:
    allowed: bool
    reason: Optional[str]
    regime: Dict[str, Any] = field(default_factory=dict)
    risk_per_trade_pct: float = 0.0
    max_portfolio_sl_risk_pct: float = 0.0
    size_multiplier: float = 1.0
    equity_usd: float = 0.0
    metrics: Dict[str, Any] = field(default_factory=dict)


def _f(val: Any) -> float:
    try:
        return float(val or 0.0)
    except (TypeError, ValueError):
        return 0.0


async def compute_loss_metrics(session: AsyncSession, portfolio: Portfolio) -> Dict[str, float]:
    """
    Portfolio equity, daily / weekly loss and drawdown, computed from positions.
    - daily loss  = realized PnL closed since 00:00 UTC + current unrealized PnL of open positions
    - weekly loss = realized PnL closed in the last 7 days + current unrealized PnL
    Both are expressed as % of the equity before those losses.
    """
    now = datetime.now(timezone.utc)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = now - timedelta(days=7)

    positions = (
        await session.execute(select(PaperPosition).where(PaperPosition.portfolio_id == portfolio.id))
    ).scalars().all()

    realized_all = 0.0
    realized_today = 0.0
    realized_week = 0.0
    unrealized = 0.0
    for p in positions:
        pnl = _f(p.realized_pnl_usd)
        if p.status == "OPEN":
            realized_all += pnl  # partial take-profits already banked on a still-open position
            unrealized += _f(p.unrealized_pnl_usd)
            continue
        if p.status not in COUNTED_CLOSED_STATUSES:
            continue
        realized_all += pnl
        closed_at = p.closed_at
        if closed_at is not None and closed_at.tzinfo is None:
            closed_at = closed_at.replace(tzinfo=timezone.utc)
        if closed_at and closed_at >= day_start:
            realized_today += pnl
        if closed_at and closed_at >= week_start:
            realized_week += pnl

    initial = _f(portfolio.initial_balance_usd) or 1.0
    equity = initial + realized_all + unrealized
    day_change = realized_today + unrealized
    week_change = realized_week + unrealized
    day_basis = max(equity - day_change, 1.0)
    week_basis = max(equity - week_change, 1.0)

    peak = max(_f(portfolio.peak_equity_usd), equity, initial)
    if Decimal(str(round(peak, 4))) > (portfolio.peak_equity_usd or Decimal("0")):
        portfolio.peak_equity_usd = Decimal(str(round(peak, 4)))
    drawdown_pct = max(0.0, (peak - equity) / peak * 100.0) if peak > 0 else 0.0

    return {
        "equity_usd": round(equity, 4),
        "peak_equity_usd": round(peak, 4),
        "realized_today_usd": round(realized_today, 4),
        "realized_week_usd": round(realized_week, 4),
        "unrealized_usd": round(unrealized, 4),
        "daily_loss_pct": round(max(0.0, -day_change) / day_basis * 100.0, 4),
        "weekly_loss_pct": round(max(0.0, -week_change) / week_basis * 100.0, 4),
        "drawdown_pct": round(drawdown_pct, 4),
    }


async def fetch_spread_pct(symbol: str) -> Optional[float]:
    """Current Binance bid/ask spread in % for a CEX pair (None when unavailable)."""
    import httpx

    clean = symbol.replace("/", "").replace("$", "").upper()
    if not clean.endswith("USDT"):
        clean = f"{clean}USDT"
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get("https://api.binance.com/api/v3/ticker/bookTicker", params={"symbol": clean})
            if resp.status_code != 200:
                return None
            data = resp.json()
            bid = float(data.get("bidPrice") or 0.0)
            ask = float(data.get("askPrice") or 0.0)
            if bid <= 0 or ask <= 0:
                return None
            return (ask - bid) / ((ask + bid) / 2.0) * 100.0
    except Exception:
        return None


async def check_spread_allowed(symbol: str) -> tuple[bool, Optional[float]]:
    """Reject when the live spread exceeds MAX_ALLOWED_SPREAD_PCT; unknown spread is allowed (logged)."""
    max_spread = TradeSettingsService.get_cached_float("MAX_ALLOWED_SPREAD_PCT", 0.15)
    if max_spread <= 0:
        return True, None
    spread = await fetch_spread_pct(symbol)
    if spread is None:
        logger.info("entry_spread_unavailable_skipped", symbol=symbol)
        return True, None
    if spread > max_spread:
        logger.warning("entry_gate_blocked", symbol=symbol, reason=f"SPREAD_TOO_HIGH: {spread:.4f}% > {max_spread:.4f}%")
        return False, spread
    return True, spread


async def evaluate_entry_gate(
    session: AsyncSession,
    portfolio: Portfolio,
    is_meme: bool = False,
    symbol: Optional[str] = None,
    strategy: Optional[str] = None,
) -> EntryGateResult:
    """Decide whether a new position may be opened now, and with which risk budget."""
    from src.modules.risk.circuit_breaker import circuit_breaker
    from src.modules.risk.macro_sensor import macro_sensor
    from src.modules.risk.risk_state import is_kill_switch_active, kill_switch_state

    def _block(reason: str, **extra) -> EntryGateResult:
        logger.warning("entry_gate_blocked", symbol=symbol, reason=reason, **extra)
        return EntryGateResult(allowed=False, reason=reason, **{k: v for k, v in extra.items() if k in ("regime", "metrics")})

    # 1. Emergency locks
    if is_kill_switch_active():
        return _block(f"KILL_SWITCH_ACTIVE: {kill_switch_state.get('reason')}")
    if circuit_breaker.is_currently_paused:
        return _block(f"CIRCUIT_BREAKER_PAUSED: {circuit_breaker._trip_reason}")

    # 2. Market regime (storm / high volatility / macro news day)
    regime = await macro_sensor.evaluate_market_regime_limits(session)
    if not regime.get("allow_new_entries", True):
        # MACRO_NEWS trades exist precisely for the post-release move: they may pass the macro-news window
        # and the BTC 1h volatility lock, but never a BTC flash-crash storm or a kill-switch lockout.
        storm_reason = macro_sensor._last_trip_reason or ""
        macro_news_exempt = (strategy or "").upper() == "MACRO_NEWS" and (
            not regime.get("is_storm") or storm_reason.startswith("HIGH_IMPACT_MACRO_NEWS")
        )
        if not macro_news_exempt:
            return _block(f"HIGH_VOLATILITY_NO_NEW_ENTRIES: {regime.get('reason')}", regime=regime)
    if is_meme and not regime.get("allow_meme_entries", True):
        return _block(f"MEME_DISABLED_IN_{regime.get('regime')}", regime=regime)

    # 3. Portfolio loss limits
    metrics = await compute_loss_metrics(session, portfolio)
    max_daily = TradeSettingsService.get_cached_float("MAX_DAILY_LOSS_PCT", 2.0)
    max_weekly = TradeSettingsService.get_cached_float("MAX_WEEKLY_LOSS_PCT", 4.0)
    max_dd = TradeSettingsService.get_cached_float("MAX_DRAWDOWN_PCT", 10.0)
    half_dd = TradeSettingsService.get_cached_float("DRAWDOWN_HALF_SIZE_PCT", 6.0)

    if max_daily > 0 and metrics["daily_loss_pct"] >= max_daily:
        return _block(f"MAX_DAILY_LOSS_EXCEEDED: {metrics['daily_loss_pct']:.2f}% >= {max_daily:.2f}%", regime=regime, metrics=metrics)
    if max_weekly > 0 and metrics["weekly_loss_pct"] >= max_weekly:
        return _block(f"MAX_WEEKLY_LOSS_EXCEEDED: {metrics['weekly_loss_pct']:.2f}% >= {max_weekly:.2f}%", regime=regime, metrics=metrics)
    if max_dd > 0 and metrics["drawdown_pct"] >= max_dd:
        return _block(f"MAX_DRAWDOWN_EXCEEDED: {metrics['drawdown_pct']:.2f}% >= {max_dd:.2f}%", regime=regime, metrics=metrics)

    size_multiplier = 1.0
    if half_dd > 0 and metrics["drawdown_pct"] >= half_dd:
        size_multiplier = 0.5

    return EntryGateResult(
        allowed=True,
        reason=None,
        regime=regime,
        risk_per_trade_pct=float(regime.get("risk_per_trade_pct", 0.5)),
        max_portfolio_sl_risk_pct=float(regime.get("max_portfolio_sl_risk_pct", 3.0)),
        size_multiplier=size_multiplier,
        equity_usd=metrics["equity_usd"],
        metrics=metrics,
    )
