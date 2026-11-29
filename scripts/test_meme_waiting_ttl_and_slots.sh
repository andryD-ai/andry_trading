#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Meme Waiting TTL & Meme Slot Cap
# Exercises:
#   1. New meme plans wait at most MEME_WAITING_TTL_HOURS (3h); mainstream keeps its own expiry (24h)
#   2. Refreshing an open plan (hourly re-analysis) never extends its expiry
#   3. A meme plan stuck for longer than the TTL expires even if expires_at was pushed forward
#      (mainstream plan of the same age keeps waiting)
#   4. Plan admission: at most MEME_MAX_SLOTS (2) meme plans; mainstream and same-symbol refresh unaffected
#   5. Simulator safety net: no new meme position when 2 meme positions are already open
#
# Runs inside a rolled-back DB transaction (no real data is modified).
# Usage: bash scripts/test_meme_waiting_ttl_and_slots.sh   (requires local Postgres from .env)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "======================================================================"
echo "⏱️  MEME WAITING TTL & SLOT CAP TEST SUITE"
echo "======================================================================"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio, logging
from datetime import datetime, timedelta, timezone

logging.disable(logging.WARNING)

from risk_test_harness import sandbox_session, make_portfolio, make_plan, add_position
from src.modules.execution.paper_simulator import PaperTradingSimulator
from src.modules.plan_tracking.service import PlanTrackingService

MEME = dict(asset_class="MEME_COIN", execution_strategy="FAST_SNIPING")


def hours_from_now(dt):
    return (dt - datetime.now(timezone.utc)).total_seconds() / 3600.0


async def create(svc, symbol, meme, hours, price=1.0):
    return await svc.create_plan(
        symbol=symbol, title=f"t {symbol}", initial_price=price,
        entry_low=price * 0.90, entry_high=price * 0.98, take_profit_1=price * 1.35, stop_loss=price * 0.80,
        invalidation_price=price * 0.78, direction="BULLISH", expires_in_hours=hours,
        **(MEME if meme else dict(asset_class="MAINSTREAM_ALTCOIN", execution_strategy="SWING_TRADE")),
    )


async def test_ttl_on_create_and_refresh():
    async with sandbox_session() as s:
        port = await make_portfolio(s)
        svc = PlanTrackingService(session=s, portfolio_name=port.name)
        meme = await create(svc, "$PNUT", True, 12.0)
        main = await create(svc, "TON/USDT", False, 24.0)
        assert 2.9 <= hours_from_now(meme.expires_at) <= 3.01, f"meme TTL should be 3h, got {hours_from_now(meme.expires_at):.2f}h"
        assert 23.9 <= hours_from_now(main.expires_at) <= 24.01, "mainstream keeps 24h"
        print("✅ [1] New meme plan waits max 3h; mainstream keeps 24h")

        # Simulate the plans being 1h from expiry, then the hourly re-analysis refreshes them
        for p in (meme, main):
            p.expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
        await s.commit()
        meme2 = await create(svc, "$PNUT", True, 12.0, price=1.05)
        main2 = await create(svc, "TON/USDT", False, 24.0, price=1.05)
        assert meme2.id == meme.id and main2.id == main.id, "refresh must update the same plan in place"
        assert hours_from_now(meme2.expires_at) <= 1.01, f"meme refresh extended expiry to {hours_from_now(meme2.expires_at):.2f}h"
        assert hours_from_now(main2.expires_at) <= 1.01, f"mainstream refresh extended expiry to {hours_from_now(main2.expires_at):.2f}h"
        assert abs(float(meme2.entry_high) - 1.05 * 0.98) < 1e-6, "refresh still updates the entry zone"
        print("✅ [2] Hourly refresh updates the analysis but never extends expiry")


async def test_stuck_meme_expires():
    async with sandbox_session() as s:
        port = await make_portfolio(s)
        svc = PlanTrackingService(session=s, portfolio_name=port.name)
        old = datetime.now(timezone.utc) - timedelta(hours=5)
        future = datetime.now(timezone.utc) + timedelta(hours=20)  # pushed forward by the old refresh bug
        meme = await make_plan(s, symbol="$PNUT", entry_low=0.90, entry_high=0.98, stop_loss=0.80, take_profit_1=1.35, initial_price=1.0, **MEME)
        main = await make_plan(s, symbol="TON/USDT")
        for p in (meme, main):
            p.created_at = old
            p.expires_at = future
        await s.commit()
        await svc.update_plans_with_market_price("$PNUT", 1.10)    # price ran away above the entry zone
        await svc.update_plans_with_market_price("TON/USDT", 105.0)
        await s.refresh(meme); await s.refresh(main)
        assert meme.status == "EXPIRED" and meme.prediction_result == "NOT_TRIGGERED_EXPIRED", meme.status
        assert main.status == "WAITING_ENTRY", f"5h-old mainstream plan must keep waiting, got {main.status}"
        print("✅ [3] Meme plan waiting 5h (> 3h TTL) expires despite a pushed-forward expires_at; mainstream keeps waiting")


async def test_meme_slot_cap():
    async with sandbox_session() as s:
        port = await make_portfolio(s)
        svc = PlanTrackingService(session=s, portfolio_name=port.name)
        for sym in ("$PNUT", "$LOBSTER"):
            await make_plan(s, symbol=sym, entry_low=0.90, entry_high=0.98, stop_loss=0.80, take_profit_1=1.35, initial_price=1.0, **MEME)

        def args(symbol, meme):
            base = dict(symbol=symbol, direction="BULLISH", allocation_pct=2.0, initial_price=1.0,
                        entry_low=0.90, entry_high=0.98, stop_loss=0.80, take_profit_1=1.35, risk_reward_ratio=2.5)
            return {**base, **(MEME if meme else dict(asset_class="MAINSTREAM_ALTCOIN", execution_strategy="SWING_TRADE"))}

        third, _ = await svc.evaluate_capital_and_replace_if_needed(**args("$MOONBASE", True))
        assert not third, "3rd meme plan must be rejected (cap 2)"
        refresh, _ = await svc.evaluate_capital_and_replace_if_needed(**args("$PNUT", True))
        assert refresh, "refreshing an existing meme plan must not count against itself"
        mainstream, _ = await svc.evaluate_capital_and_replace_if_needed(**args("TON/USDT", False))
        assert mainstream, "mainstream plans are unaffected by the meme cap"
        print("✅ [4] Max 2 meme plans in slots; same-symbol refresh and mainstream still allowed")


async def test_simulator_meme_cap():
    async with sandbox_session() as s:
        port = await make_portfolio(s)
        sim = PaperTradingSimulator(s, portfolio_name=port.name)
        for sym in ("$PNUT", "$LOBSTER"):
            await add_position(s, port, symbol=sym, margin=20.0, entry=1.0, stop=0.8, bucket="MEMECOIN")
        plan = await make_plan(s, symbol="$MOONBASE", entry_low=0.99, entry_high=1.01, stop_loss=0.88, take_profit_1=1.35, initial_price=1.0, **MEME)
        assert await sim.execute_plan_entry(plan, 1.0) is None, "3rd meme position must be blocked"
        main = await make_plan(s, symbol="SOL/USDT")
        assert await sim.execute_plan_entry(main, 100.0) is not None, "mainstream entry unaffected"
        print("✅ [5] Simulator blocks a 3rd open meme position; mainstream unaffected")


async def main():
    await test_ttl_on_create_and_refresh()
    await test_stuck_meme_expires()
    await test_meme_slot_cap()
    await test_simulator_meme_cap()
    print("🎉 ALL MEME WAITING TTL & SLOT CAP TESTS PASSED")

asyncio.run(main())
EOF
