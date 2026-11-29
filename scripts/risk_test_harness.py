"""Shared harness for the risk hardening / sizing test scripts.

Every test runs inside one outer database transaction that is rolled back at the end:
application code may call session.commit() freely (commits become SAVEPOINT releases),
and no paper portfolio, plan or setting in the real database is changed.

Network-dependent inputs (Binance spread, macro news) are patched to deterministic values.
"""
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, Optional

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.models import PaperPosition, Portfolio, TrackedTradingPlan
from src.database.session import engine
from src.modules.settings.service import RISK_PROFILE_OVERRIDES, TradeSettingsService

TEST_SETTINGS: Dict[str, Any] = {
    **{k: TradeSettingsService.cast_value(v, TradeSettingsService.infer_data_type(v)) for k, v in RISK_PROFILE_OVERRIDES.items()},
    "CAPITAL_MEMECOIN_USD": 100000.0,
    "CAPITAL_STABLECOIN_USD": 100000.0,
    "CAPITAL_MARGIN_USD": 100000.0,
    "RESERVE_CAPITAL_PCT": 35.0,
    "MAX_WEIGHT_PER_ASSET_PCT": 15.0,
    "MAX_SINGLE_TRADE_SL_RISK_PCT": 1.5,
    "HIGH_VOLATILITY_1H_PCT": 1.8,
    "MAINSTREAM_SLIPPAGE_PCT": 0.05,
    "MEME_MAX_SLIPPAGE_PCT": 2.5,
    "MEME_WAITING_TTL_HOURS": 3.0,
    "MEME_MAX_SLOTS": 2,
    "VOLATILITY_BREAKEVEN_PROGRESS": 0.5,
    "CONSECUTIVE_LOSS_THROTTLE_COUNT": 2,
    "MANDATORY_STOP_LOSS": True,
    "MAX_ALLOWED_SPREAD_PCT": 0.15,
    "TRADING_MODE": "HYBRID_BOTH",
    "ALLOW_SHORT": True,
    "ACCURACY_FILTER_BUCKETS": "MEMECOIN,STABLECOIN,MARGIN",
    "DEFAULT_EXECUTION_MODE": "DRY_RUN",
    "KILL_SWITCH_PROTECTED_ASSETS": "",
    "ADVISORY_RSI_OVERSOLD": 30.0,
    "NEWS_DAY_MIN_SAFETY_SCORE": 72.0,
    "ELITE_OVERRIDE_MIN_SCORE": 78.0,
    "ELITE_OVERRIDE_SCORE_DELTA": 12.0,
}


class Patches:
    """Deterministic replacements for network / news inputs, adjustable per test."""

    spread_pct: Optional[float] = 0.01
    macro_headlines: list = []


def reset_risk_singletons() -> None:
    from src.modules.risk.circuit_breaker import circuit_breaker
    from src.modules.risk.macro_sensor import macro_sensor
    from src.modules.risk.risk_state import kill_switch_state

    circuit_breaker._is_manually_tripped = False
    circuit_breaker._tripped_at = None
    circuit_breaker._tripped_until = None
    circuit_breaker._trip_reason = None
    circuit_breaker._manual_override_until = None
    circuit_breaker._baseline_after = None
    macro_sensor._storm_lockout_until = None
    macro_sensor._last_trip_reason = None
    macro_sensor._btc_price_history = []
    kill_switch_state.update({"active": False, "reason": None, "activated_at": None})


def set_btc_range(pct: float, base: float = 100000.0) -> None:
    """Fill the macro sensor BTC 1h history with a high-low range of `pct` percent."""
    from src.modules.risk.macro_sensor import macro_sensor

    now_ts = datetime.now(timezone.utc).timestamp()
    macro_sensor._btc_price_history = [(now_ts - 600, base), (now_ts - 300, base * (1 + pct / 100.0))]


@asynccontextmanager
async def sandbox_session():
    from src.modules.risk import entry_gate
    from src.modules.risk.macro_sensor import macro_sensor

    orig_spread = entry_gate.fetch_spread_pct
    orig_headlines = macro_sensor.find_high_impact_macro_headlines

    async def fake_spread(symbol: str):
        return Patches.spread_pct

    async def fake_headlines(session, now=None):
        return list(Patches.macro_headlines)

    async with engine.connect() as conn:
        trans = await conn.begin()
        session = AsyncSession(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
        try:
            # Real pending/active plans must not consume the sandbox capital (rolled back afterwards)
            await session.execute(
                update(TrackedTradingPlan)
                .where(TrackedTradingPlan.status.in_(["WAITING_ENTRY", "ACTIVE", "TP1_PARTIAL"]))
                .values(status="EXPIRED")
            )
            await session.commit()
            await TradeSettingsService.load_cache(session)
            TradeSettingsService._cache.update(TEST_SETTINGS)
            reset_risk_singletons()
            Patches.spread_pct = 0.01
            Patches.macro_headlines = []
            entry_gate.fetch_spread_pct = fake_spread
            macro_sensor.find_high_impact_macro_headlines = fake_headlines
            yield session
        finally:
            entry_gate.fetch_spread_pct = orig_spread
            macro_sensor.find_high_impact_macro_headlines = orig_headlines
            reset_risk_singletons()
            await session.close()
            await trans.rollback()


async def make_portfolio(session: AsyncSession, balance: float = 10000.0) -> Portfolio:
    name = f"RISKTEST_{uuid.uuid4().hex[:8].upper()}"
    bal = Decimal(str(balance))
    p = Portfolio(
        name=name,
        initial_balance_usd=bal,
        cash_balance_usd=bal,
        realized_pnl_usd=Decimal("0"),
        unrealized_pnl_usd=Decimal("0"),
        total_equity_usd=bal,
        peak_equity_usd=bal,
        max_drawdown_pct=Decimal("0"),
        win_trades=0,
        loss_trades=0,
        total_trades=0,
        is_active=True,
    )
    session.add(p)
    await session.commit()
    await session.refresh(p)
    return p


async def make_plan(
    session: AsyncSession,
    symbol: str = "SOL/USDT",
    direction: str = "BULLISH",
    entry_low: float = 99.0,
    entry_high: float = 101.0,
    stop_loss: float = 95.0,
    take_profit_1: float = 110.0,
    take_profit_2: Optional[float] = None,
    status: str = "WAITING_ENTRY",
    asset_class: str = "MAINSTREAM_ALTCOIN",
    execution_strategy: str = "SWING_TRADE",
    initial_price: float = 100.0,
) -> TrackedTradingPlan:
    now = datetime.now(timezone.utc)
    rr = abs(take_profit_1 - (entry_low + entry_high) / 2) / max(abs((entry_low + entry_high) / 2 - stop_loss), 1e-9)
    plan = TrackedTradingPlan(
        plan_code=f"RISKTEST-{uuid.uuid4().hex[:10].upper()}",
        symbol=symbol,
        title=f"Risk test {symbol}",
        direction=direction,
        timeframe="1h",
        initial_price=Decimal(str(initial_price)),
        entry_low=Decimal(str(entry_low)),
        entry_high=Decimal(str(entry_high)),
        take_profit_1=Decimal(str(take_profit_1)),
        take_profit_2=Decimal(str(take_profit_2)) if take_profit_2 else None,
        stop_loss=Decimal(str(stop_loss)),
        invalidation_price=Decimal(str(stop_loss * (0.97 if direction == "BULLISH" else 1.03))),
        risk_reward_ratio=Decimal(str(round(rr, 2))),
        asset_class=asset_class,
        execution_strategy=execution_strategy,
        allocation_pct=Decimal("5.0"),
        expires_at=now + timedelta(hours=24),
        status=status,
        prediction_result="PENDING",
        realized_pnl_pct=Decimal("0"),
        holding_duration_seconds=0,
    )
    session.add(plan)
    await session.commit()
    await session.refresh(plan)
    return plan


async def add_position(
    session: AsyncSession,
    portfolio: Portfolio,
    symbol: str = "ETH/USDT",
    direction: str = "LONG",
    status: str = "OPEN",
    margin: float = 500.0,
    entry: float = 100.0,
    current: float = 100.0,
    stop: float = 95.0,
    realized: float = 0.0,
    unrealized: float = 0.0,
    closed_at: Optional[datetime] = None,
    plan_id: Optional[int] = None,
    bucket: str = "STABLECOIN",
) -> PaperPosition:
    pos = PaperPosition(
        portfolio_id=portfolio.id,
        plan_id=plan_id,
        symbol=symbol,
        direction=direction,
        quantity=Decimal(str(margin / entry)),
        entry_price=Decimal(str(entry)),
        current_price=Decimal(str(current)),
        stop_loss_price=Decimal(str(stop)),
        take_profit_price=Decimal(str(entry * (1.1 if direction == "LONG" else 0.9))),
        allocated_margin_usd=Decimal(str(margin)),
        capital_bucket=bucket,
        realized_pnl_usd=Decimal(str(realized)),
        unrealized_pnl_usd=Decimal(str(unrealized)),
        unrealized_pnl_pct=Decimal("0"),
        fees_paid_usd=Decimal("0"),
        status=status,
        opened_at=datetime.now(timezone.utc) - timedelta(hours=1),
        closed_at=closed_at,
    )
    if status == "OPEN":
        portfolio.cash_balance_usd -= Decimal(str(margin))
    session.add(pos)
    await session.commit()
    await session.refresh(pos)
    return pos


class _SandboxSessionContext:
    """Stand-in for `async with AsyncSessionLocal() as s:` that yields the sandbox session without closing it."""

    def __init__(self, session: AsyncSession):
        self._session = session

    async def __aenter__(self) -> AsyncSession:
        return self._session

    async def __aexit__(self, *exc) -> bool:
        return False


@asynccontextmanager
async def isolate_writes(session: AsyncSession, app: Any = None):
    """Route every stray database / file writer to the sandbox for the duration of the block.

    - FastAPI `get_db` dependency (when `app` is given) yields the sandbox session, so in-process
      route calls run inside the rolled-back transaction.
    - Code that opens its own `AsyncSessionLocal()` / `async_session_factory()` (e.g. the risk-lock
      persistence fallback) receives the sandbox session instead of a real connection.
    - Trade setting writes do not dump the runtime env file (env/.env.trade.setting).
    """
    import sys

    import src.database.session as db_session_mod
    from src.database.session import get_db, get_db_session

    orig_factory = db_session_mod.AsyncSessionLocal
    orig_dump = TradeSettingsService.__dict__["dump_to_env_file"]

    def fake_factory(*args, **kwargs):
        return _SandboxSessionContext(session)

    async def fake_get_db():
        yield session

    async def no_dump(cls, _session, target_path):
        from pathlib import Path
        return Path(target_path)

    patched = []
    for mod in list(sys.modules.values()):
        if mod is None or not getattr(mod, "__name__", "").startswith("src"):
            continue
        for attr in ("AsyncSessionLocal", "async_session_factory"):
            if getattr(mod, attr, None) is orig_factory:
                setattr(mod, attr, fake_factory)
                patched.append((mod, attr))
    TradeSettingsService.dump_to_env_file = classmethod(no_dump)
    prev_overrides = None
    if app is not None:
        prev_overrides = dict(app.dependency_overrides)
        app.dependency_overrides[get_db] = fake_get_db
        app.dependency_overrides[get_db_session] = fake_get_db
    try:
        yield session
    finally:
        for mod, attr in patched:
            setattr(mod, attr, orig_factory)
        for mod in list(sys.modules.values()):  # modules imported inside the block picked up the fake
            for attr in ("AsyncSessionLocal", "async_session_factory"):
                if mod is not None and getattr(mod, attr, None) is fake_factory:
                    setattr(mod, attr, orig_factory)
        TradeSettingsService.dump_to_env_file = orig_dump
        if app is not None:
            app.dependency_overrides.clear()
            app.dependency_overrides.update(prev_overrides or {})
