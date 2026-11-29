#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: MACRO_NEWS Strategy (phase A2, paper)
# Uses the real small-account configuration ($1,500) and simulated 1m BTC candles around a USD CPI release.
# Exercises:
#   1. Number / surprise parsing (CPI hotter -> bearish, unemployment higher -> bullish, 210K, 0.3%)
#   2. No trade during the first 3 minutes (two-sided sweep) or while price stays inside the news range
#   3. Confirmed breakout -> one plan: entry at the broken edge (resting maker), stop at range mid,
#      TP1 = 1R, TP2 = 1.5R, notional capped at $40, risk <= 0.1%
#   4. Allowed through the macro-news window lock, but NOT through a BTC flash-crash storm; normal plans stay blocked
#   5. One trade per event; data surprise contradicting price -> event skipped; too-narrow range -> skipped
#   6. Management: fill on retest, 50% at 1R, a 1h trend reversal does not cancel/exit it, 60-minute time stop
#   7. Bearish breakout -> SHORT plan in the MARGIN bucket
#
# Runs inside a rolled-back DB transaction (no real data is modified).
# Usage: bash scripts/test_macro_news_strategy.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "======================================================================"
echo "📰 MACRO_NEWS STRATEGY TEST SUITE (\$1,500 account, paper)"
echo "======================================================================"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio, logging
from datetime import datetime, timedelta, timezone

logging.disable(logging.WARNING)

from sqlalchemy import select
from risk_test_harness import sandbox_session, make_portfolio, make_plan
from src.database.models import ExchangeOrder, MarketIntelligenceArticle, PaperPosition, TrackedTradingPlan
from src.modules.execution.backend import PaperExecutionBackend
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.risk.macro_sensor import macro_sensor
from src.modules.settings.service import TradeSettingsService
from src.modules.strategies.macro_news import Candle, MacroNewsStrategy, parse_macro_number, surprise_direction

SMALL = {"CAPITAL_MEMECOIN_USD": 200.0, "CAPITAL_STABLECOIN_USD": 1000.0, "CAPITAL_MARGIN_USD": 300.0}


def close_to(a, b, tol=1e-6):
    return abs(float(a) - float(b)) <= tol


def candles(release, closes_after, r_high=100.6, r_low=99.4):
    """3 sweep candles forming the news range, then 1m candles with the given closes."""
    out = [
        Candle(release, 100.6 if r_high == 100.6 else r_high, 99.9, 100.1),
        Candle(release + timedelta(minutes=1), 100.3, r_low, 99.6),
        Candle(release + timedelta(minutes=2), 100.2, 99.7, 100.0),
    ]
    for i, c in enumerate(closes_after):
        t = release + timedelta(minutes=3 + i)
        out.append(Candle(t, max(c, 100.0) + 0.05, min(c, 100.0) - 0.05, c))
    return out


async def setup(s, event_title="USD CPI m/m", actual=None, forecast="0.3%", minutes_ago=10, closes=(100.2, 100.9), narrow=False):
    TradeSettingsService._cache.update(SMALL)
    port = await make_portfolio(s, 1500.0)
    release = (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).replace(second=0, microsecond=0)
    s.add(MarketIntelligenceArticle(category="FOREX_FACTORY_CALENDAR", impact_level="HIGH", source_name="RiskTest",
                                    title=event_title, forex_actual=actual, forex_forecast=forecast,
                                    published_at=release, expires_at=release + timedelta(days=1)))
    await s.commit()
    if narrow:
        series = [Candle(release + timedelta(minutes=i), 100.02, 99.98, 100.0) for i in range(3)] + \
                 [Candle(release + timedelta(minutes=3), 100.2, 100.0, 100.18)]
    else:
        series = candles(release, list(closes))

    async def fetcher(symbol, start):
        return series
    return port, release, MacroNewsStrategy(s, portfolio_name=port.name, candle_fetcher=fetcher)


def test_parsing():
    assert parse_macro_number("0.3%") == 0.3 and parse_macro_number("210K") == 210000 and parse_macro_number("-1.2M") == -1.2e6
    assert surprise_direction("USD CPI m/m", "0.5%", "0.3%") == "BEARISH"
    assert surprise_direction("USD Unemployment Rate", "4.3%", "4.1%") == "BULLISH"
    assert surprise_direction("USD Non-Farm Employment Change", "150K", "180K") == "BULLISH"
    assert surprise_direction("USD CPI m/m", None, "0.3%") is None
    print("✅ [1] Macro number and surprise-direction parsing")


async def test_waits_and_breakout():
    async with sandbox_session() as s:
        port, release, strat = await setup(s, minutes_ago=2)
        assert await strat.run_once() is None, "no trade within the first 3 minutes"
    async with sandbox_session() as s:
        port, release, strat = await setup(s, closes=(100.2, 100.5, 100.3))
        assert await strat.run_once() is None, "price still inside the news range -> no trade"
    print("✅ [2] Stays out during the 3-minute two-sided sweep and while price is inside the news range")

    async with sandbox_session() as s:
        port, release, strat = await setup(s)
        plan = await strat.run_once()
        assert plan is not None and plan.direction == "BULLISH" and plan.execution_strategy == "MACRO_NEWS"
        assert close_to(plan.entry_high, 100.6) and close_to(plan.stop_loss, 100.0)
        assert close_to(plan.take_profit_1, 101.2) and close_to(plan.take_profit_2, 101.5)
        orders = (await s.execute(select(ExchangeOrder).where(ExchangeOrder.plan_id == plan.id, ExchangeOrder.status == "NEW"))).scalars().all()
        assert len(orders) == 1 and close_to(orders[0].price, 100.6) and orders[0].order_type == "LIMIT_MAKER"
        notional = float(orders[0].notional_usd)
        risk_usd = notional * (0.6 / 100.6 + 0.003)
        assert notional <= 40.0 + 1e-6 and risk_usd <= 1500 * 0.001 + 1e-6, (notional, risk_usd)
        print(f"✅ [3] Breakout -> BULLISH plan, resting maker buy at 100.60, SL 100.00, TP1 101.20 / TP2 101.50, ${notional:.0f} (risk ${risk_usd:.2f})")
        assert await strat.run_once() is None, "only one trade per event"


async def test_gate_exemptions():
    async with sandbox_session() as s:
        port, release, strat = await setup(s)
        macro_sensor._storm_lockout_until = datetime.now(timezone.utc) + timedelta(hours=2)
        macro_sensor._last_trip_reason = "HIGH_IMPACT_MACRO_NEWS (USD CPI m/m trong cửa sổ ±2.0h)"
        plan = await strat.run_once()
        orders = (await s.execute(select(ExchangeOrder).where(ExchangeOrder.plan_id == plan.id, ExchangeOrder.status == "NEW"))).scalars().all()
        assert orders, "MACRO_NEWS may trade through the macro-news window lock"
        be = PaperExecutionBackend(s, port.name)
        normal = await make_plan(s, symbol="SOL/USDT")
        assert not await be.place_entry_orders(normal, 105.0), "normal plans stay blocked in the macro window"
    async with sandbox_session() as s:
        port, release, strat = await setup(s)
        macro_sensor._storm_lockout_until = datetime.now(timezone.utc) + timedelta(hours=2)
        macro_sensor._last_trip_reason = "BTC_FLASH_CRASH (BTC giảm mạnh)"
        plan = await strat.run_once()
        orders = (await s.execute(select(ExchangeOrder).where(ExchangeOrder.plan_id == plan.id, ExchangeOrder.status == "NEW"))).scalars().all()
        assert not orders, "a BTC flash-crash storm blocks MACRO_NEWS too"
    print("✅ [4] Passes the macro-news window lock (normal plans blocked); blocked by a BTC flash-crash storm")


async def test_skips():
    async with sandbox_session() as s:
        port, release, strat = await setup(s, actual="0.5%", forecast="0.3%")   # hot CPI = bearish, price broke UP
        assert await strat.run_once() is None
        assert await strat.run_once() is None, "skipped event is not re-evaluated"
        n = (await s.execute(select(TrackedTradingPlan).where(TrackedTradingPlan.execution_strategy == "MACRO_NEWS"))).scalars().all()
        assert not n, "no plan rows are created for skipped events"
    async with sandbox_session() as s:
        port, release, strat = await setup(s, narrow=True)
        assert await strat.run_once() is None, "a news range narrower than costs is skipped"
    print("✅ [5] Surprise contradicting price -> skipped once; range too narrow for costs -> skipped")


async def test_management():
    async with sandbox_session() as s:
        port, release, strat = await setup(s)
        plan = await strat.run_once()
        svc = PlanTrackingService(session=s, portfolio_name=port.name)
        await svc.update_plans_with_market_price("BTC/USDT", 100.55, trend_regime="TRENDING_BEARISH", rsi_14=35.0)
        await s.refresh(plan)
        assert plan.status == "ACTIVE", f"retest fill expected even against the 1h trend, got {plan.status}"
        pos = (await s.execute(select(PaperPosition).where(PaperPosition.plan_id == plan.id))).scalars().first()
        full = float(pos.allocated_margin_usd)
        await svc.update_plans_with_market_price("BTC/USDT", 100.7, trend_regime="TRENDING_BEARISH", rsi_14=30.0)
        await s.refresh(plan)
        assert plan.status == "ACTIVE", "1h trend reversal must not exit a MACRO_NEWS trade"
        await svc.update_plans_with_market_price("BTC/USDT", 101.25)
        await s.refresh(plan); await s.refresh(pos)
        assert plan.status == "TP1_PARTIAL" and close_to(pos.allocated_margin_usd, full / 2, 0.01), (plan.status, pos.allocated_margin_usd)
        assert float(plan.stop_loss) > float(plan.entry_executed_price), "stop moved above entry after TP1"
        print("✅ [6a] Fills on retest, ignores 1h reversal, takes 50% at 1R and locks the stop above entry")

        plan.activated_at = datetime.now(timezone.utc) - timedelta(minutes=61)
        await s.commit()
        await svc.update_plans_with_market_price("BTC/USDT", 101.3)
        await s.refresh(plan)
        assert plan.status == "CLOSED_MANUAL", f"60-minute time stop expected, got {plan.status}"
        print("✅ [6b] 60-minute time stop closes the remaining position")


async def test_bearish():
    async with sandbox_session() as s:
        port, release, strat = await setup(s, closes=(99.8, 99.1))
        plan = await strat.run_once()
        assert plan is not None and plan.direction == "BEARISH" and close_to(plan.entry_low, 99.4) and close_to(plan.stop_loss, 100.0)
        orders = (await s.execute(select(ExchangeOrder).where(ExchangeOrder.plan_id == plan.id))).scalars().all()
        assert orders and orders[0].side == "SELL" and orders[0].capital_bucket == "MARGIN" and close_to(orders[0].price, 99.4)
    print("✅ [7] Bearish breakout -> SHORT plan (MARGIN bucket), resting maker sell at the broken range low")


async def main():
    test_parsing()
    await test_waits_and_breakout()
    await test_gate_exemptions()
    await test_skips()
    await test_management()
    await test_bearish()
    print("🎉 ALL MACRO_NEWS STRATEGY TESTS PASSED")

asyncio.run(main())
EOF
