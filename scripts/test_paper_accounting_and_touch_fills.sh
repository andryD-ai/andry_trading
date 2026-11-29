#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Paper Accounting & Touch-Based Fills
# Exercises:
#   1. Partial take-profit then final close: every fee is counted exactly once in realized PnL
#   2. A resting entry fills when the traded range touched the limit, even if the last price bounced back
#   3. Orders placed during a scan never fill on a touch that happened before they existed
#   4. Take-profit triggers on the traded high (stop on the traded low), filled at the target price
#   5. Stop and target both touched since the last scan -> the stop is assumed first (conservative)
#   6. Strategy filters: the main scan skips MACRO_NEWS plans, the macro loop handles only them
#   7. Worker traded-range helper (1s candles): min/max since last scan; unknown for first scan / DEX tokens
#
# Runs inside a rolled-back DB transaction (no real data is modified).
# Usage: bash scripts/test_paper_accounting_and_touch_fills.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "======================================================================"
echo "🧾 PAPER ACCOUNTING & TOUCH-BASED FILLS TEST SUITE"
echo "======================================================================"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio, logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

logging.disable(logging.WARNING)

from sqlalchemy import select
from risk_test_harness import sandbox_session, make_portfolio, make_plan
from src.database.models import ExchangeOrder, PaperPosition
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.worker.autonomous_worker import AutonomousTradingWorker


def close_to(a, b, tol=1e-6):
    return abs(float(a) - float(b)) <= tol


async def setup(s):
    port = await make_portfolio(s, 10000.0)
    return port, PlanTrackingService(session=s, portfolio_name=port.name)


async def pos_of(s, plan_id):
    return (await s.execute(select(PaperPosition).where(PaperPosition.plan_id == plan_id))).scalars().first()


async def test_partial_accounting():
    async with sandbox_session() as s:
        port, svc = await setup(s)
        plan = await make_plan(s, symbol="SOL/USDT", entry_low=99.0, entry_high=100.0, stop_loss=95.0,
                               take_profit_1=105.0, take_profit_2=110.0)
        await svc.update_plans_with_market_price("SOL/USDT", 100.0)          # single maker fill at 100
        pos = await pos_of(s, plan.id)
        qty0 = float(pos.quantity)
        await svc.update_plans_with_market_price("SOL/USDT", 105.2)          # TP1 partial (70% in a neutral market)
        await s.refresh(plan); await s.refresh(pos)
        assert plan.status == "TP1_PARTIAL"
        qty_rest = float(pos.quantity)
        await svc.update_plans_with_market_price("SOL/USDT", 110.5)          # TP2 closes the rest
        await s.refresh(pos)
        gross = (qty0 - qty_rest) * (105.0 - 100.0) + qty_rest * (110.0 - 100.0)
        fees = float(pos.fees_paid_usd)
        expected_fees = qty0 * 100.0 * 0.001 + (qty0 - qty_rest) * 105.0 * 0.001 + qty_rest * 110.0 * 0.001
        assert close_to(fees, expected_fees, 1e-4), f"total fees {fees} vs {expected_fees}"
        assert close_to(pos.realized_pnl_usd, gross - fees, 1e-3), f"realized {pos.realized_pnl_usd} vs gross-fees {gross - fees}"
    print(f"✅ [1] Partial TP + final close: realized = gross - fees, each fee once (fees ${fees:.4f})")


async def test_touch_fill():
    async with sandbox_session() as s:
        port, svc = await setup(s)
        plan = await make_plan(s, symbol="SOL/USDT", entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=115.0)
        await svc.update_plans_with_market_price("SOL/USDT", 105.0, price_low=100.0, price_high=105.5)
        await s.refresh(plan)
        assert plan.status == "WAITING_ENTRY", "orders placed this scan must not fill on the earlier dip to 100"
        print("✅ [3] Orders placed during a scan ignore touches from before they existed")
        await svc.update_plans_with_market_price("SOL/USDT", 103.0, price_low=100.9, price_high=103.5)
        await s.refresh(plan)
        pos = await pos_of(s, plan.id)
        assert plan.status == "ACTIVE" and close_to(pos.entry_price, 101.0), "touch of 101 within the range must fill tranche 1"
        left = (await s.execute(select(ExchangeOrder).where(ExchangeOrder.plan_id == plan.id, ExchangeOrder.status == "NEW"))).scalars().all()
        assert len(left) == 1 and close_to(left[0].price, 100.0), "tranche 2 at 100 was not touched (low 100.9)"
    print("✅ [2] Resting entry fills on a touch inside the traded range although the last price bounced to 103")


async def test_tp_touch_and_conservative():
    async with sandbox_session() as s:
        port, svc = await setup(s)
        plan = await make_plan(s, symbol="SOL/USDT", entry_low=99.0, entry_high=100.0, stop_loss=95.0, take_profit_1=105.0)
        await svc.update_plans_with_market_price("SOL/USDT", 100.0)
        await svc.update_plans_with_market_price("SOL/USDT", 104.0, price_low=103.0, price_high=105.1)
        await s.refresh(plan)
        assert plan.status == "HIT_TP1" and close_to(plan.realized_pnl_pct, 5.0, 1e-4), (plan.status, plan.realized_pnl_pct)
    print("✅ [4] Take-profit triggered by the traded high (last price 104), filled at 105")
    async with sandbox_session() as s:
        port, svc = await setup(s)
        plan = await make_plan(s, symbol="SOL/USDT", entry_low=99.0, entry_high=100.0, stop_loss=95.0, take_profit_1=105.0)
        await svc.update_plans_with_market_price("SOL/USDT", 100.0)
        await svc.update_plans_with_market_price("SOL/USDT", 100.0, price_low=94.9, price_high=105.2)
        await s.refresh(plan)
        # The dip to 94.9 also passes tranche 2 at 99.5 (it fills first, as on the exchange): average entry 99.75
        expected = (95.0 - 99.75) / 99.75 * 100.0
        assert plan.status == "HIT_STOP_LOSS" and close_to(plan.realized_pnl_pct, expected, 1e-3), (plan.status, plan.realized_pnl_pct)
    print(f"✅ [5] Stop and target both touched -> stop assumed first (tranche 2 filled on the dip, exit 95, {expected:.2f}%)")


async def test_strategy_filters():
    async with sandbox_session() as s:
        port, svc = await setup(s)
        normal = await make_plan(s, symbol="BTC/USDT", entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=115.0)
        macro = await make_plan(s, symbol="BTC/USDT", entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=115.0,
                                execution_strategy="MACRO_NEWS")
        macro.allocation_pct = 100  # MACRO_NEWS plans store the % of the news budget here (100 = full)
        await s.commit()
        await svc.update_plans_with_market_price("BTC/USDT", 100.0, exclude_strategies=["MACRO_NEWS"])
        await s.refresh(normal); await s.refresh(macro)
        assert normal.status == "ACTIVE" and macro.status == "WAITING_ENTRY"
        await svc.update_plans_with_market_price("BTC/USDT", 100.0, include_strategies=["MACRO_NEWS"])
        await s.refresh(macro)
        assert macro.status == "ACTIVE"
    print("✅ [6] Main scan skips MACRO_NEWS plans; macro loop evaluates only them")


async def test_range_helper():
    calls = []
    async def fetch(symbol, timeframe="1h", limit=100, start_time=None, end_time=None):
        calls.append((symbol, timeframe, limit))
        return [SimpleNamespace(low=99.5, high=100.4), SimpleNamespace(low=99.1, high=100.9)]
    stub = SimpleNamespace(advisory_service=SimpleNamespace(market=SimpleNamespace(fetch_historical_candles=fetch)))
    now = datetime.now(timezone.utc)
    lo, hi = await AutonomousTradingWorker._traded_range_since(stub, "BTC/USDT", now - timedelta(seconds=30), now)
    assert (lo, hi) == (99.1, 100.9) and calls[-1][1] == "1s" and calls[-1][2] == 32
    assert await AutonomousTradingWorker._traded_range_since(stub, "BTC/USDT", None, now) == (None, None)
    assert await AutonomousTradingWorker._traded_range_since(stub, "$PNUT", now - timedelta(seconds=30), now) == (None, None)
    print("✅ [7] Traded range from 1s candles since the last scan; unknown on first scan / for DEX tokens")


async def main():
    await test_partial_accounting()
    await test_touch_fill()
    await test_tp_touch_and_conservative()
    await test_strategy_filters()
    await test_range_helper()
    print("🎉 ALL PAPER ACCOUNTING & TOUCH FILL TESTS PASSED")

asyncio.run(main())
EOF
