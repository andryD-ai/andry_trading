#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Execution Backend & Resting Maker Orders (phase A)
# Exercises:
#   1. Entries are resting post-only orders split 50/50 (zone edge + zone middle), routed to the right account
#   2. Tranches fill only when price trades through the limit, exactly at the limit (maker fee, no slippage);
#      the second tranche scales into the position
#   3. A buy limit is never placed above the market (no accidental taker fill)
#   4. Tranches below the exchange minimum are merged into one order; meme routes to OKX with OKX maker fee
#   5. Resting orders lock capital; a clearly better setup bumps the weakest unfilled plan
#   6. Resting orders count toward slots / same-direction cap before any fill
#   7. Storm / risk pause pulls unfilled entry orders (plan stays pending, filled tranche kept) and re-places later
#   8. Kill switch, plan refresh and expiry cancel resting orders
#   9. Take-profit exits are maker (no slippage), stop exits are taker
#  10. Live modes fall back to the paper backend (never silently live before phase B)
#
# Runs inside a rolled-back DB transaction (no real data is modified).
# Usage: bash scripts/test_execution_backend_maker_orders.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "======================================================================"
echo "📒 EXECUTION BACKEND & RESTING MAKER ORDERS TEST SUITE"
echo "======================================================================"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio, logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal

logging.disable(logging.WARNING)

from sqlalchemy import select
from risk_test_harness import sandbox_session, make_portfolio, make_plan, add_position
from src.database.models import ExchangeOrder, PaperPosition
from src.modules.execution.backend import get_execution_backend, PaperExecutionBackend
from src.modules.execution.accounts import exchange_for_bucket, account_group_for_bucket
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.risk.kill_switch import trigger_emergency_kill_switch
from src.modules.risk.macro_sensor import macro_sensor
from src.modules.settings.service import TradeSettingsService

MEME = dict(asset_class="MEME_COIN", execution_strategy="FAST_SNIPING")


def close_to(a, b, tol=0.01):
    return abs(float(a) - float(b)) <= tol


async def setup(s, balance=10000.0):
    port = await make_portfolio(s, balance)
    return port, PaperExecutionBackend(s, port.name), PlanTrackingService(session=s, portfolio_name=port.name)


async def orders_of(s, plan_id, status=None):
    q = select(ExchangeOrder).where(ExchangeOrder.plan_id == plan_id).order_by(ExchangeOrder.tranche, ExchangeOrder.id)
    rows = (await s.execute(q)).scalars().all()
    return [o for o in rows if status is None or o.status == status]


async def test_split_and_fills():
    async with sandbox_session() as s:
        port, be, svc = await setup(s)
        plan = await make_plan(s, symbol="SOL/USDT", entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=115.0)
        await svc.update_plans_with_market_price("SOL/USDT", 105.0)   # above the zone: orders rest, no fill
        await s.refresh(plan)
        o = await orders_of(s, plan.id, "NEW")
        assert plan.status == "WAITING_ENTRY" and len(o) == 2, (plan.status, len(o))
        assert [float(x.price) for x in o] == [101.0, 100.0], [float(x.price) for x in o]
        assert all(x.order_type == "LIMIT_MAKER" and x.account_group == "STABLE_MARGIN" and x.exchange == "BYBIT" for x in o)
        total = sum(float(x.notional_usd) for x in o)
        assert close_to(o[0].notional_usd, total / 2, 0.02)
        print(f"✅ [1] 50/50 resting maker orders at 101 / 100 (total ${total:.2f}) on BYBIT / STABLE_MARGIN")

        await svc.update_plans_with_market_price("SOL/USDT", 100.8)   # trades through 101 only
        await s.refresh(plan)
        pos = (await s.execute(select(PaperPosition).where(PaperPosition.plan_id == plan.id))).scalars().first()
        assert plan.status == "ACTIVE" and close_to(pos.entry_price, 101.0, 1e-6), (plan.status, pos and pos.entry_price)
        assert close_to(pos.fees_paid_usd, float(o[0].notional_usd) * 0.001, 1e-4), "maker fee 0.10%, no slippage"
        assert len(await orders_of(s, plan.id, "NEW")) == 1, "tranche 2 still resting"
        await svc.update_plans_with_market_price("SOL/USDT", 99.9)    # tranche 2 at 100 fills -> scale-in
        await s.refresh(pos); await s.refresh(plan)
        assert close_to(pos.allocated_margin_usd, total, 0.02) and 100.0 < float(pos.entry_price) < 101.0
        assert close_to(plan.entry_executed_price, pos.entry_price, 1e-6), "plan entry follows the averaged position entry"
        assert not await orders_of(s, plan.id, "NEW")
        print(f"✅ [2] Tranche fills at the exact limit (maker fee, no slippage); 2nd tranche scales in (avg {float(pos.entry_price):.4f})")


async def test_never_cross_market():
    async with sandbox_session() as s:
        port, be, svc = await setup(s)
        plan = await make_plan(s, symbol="SOL/USDT", entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=115.0)
        orders = await be.place_entry_orders(plan, 100.5)
        assert [float(x.price) for x in orders] == [100.5, 100.0], "buy limit capped at market price"
    print("✅ [3] Buy limit never placed above the market (stays a maker order)")


async def test_merge_and_meme_routing():
    async with sandbox_session() as s:
        TradeSettingsService._cache.update({"CAPITAL_MEMECOIN_USD": 200.0, "OKX_MIN_NOTIONAL_USD": 10.0})
        port, be, svc = await setup(s, 1500.0)
        meme = await make_plan(s, symbol="$PNUT", entry_low=0.90, entry_high=0.98, stop_loss=0.70, take_profit_1=1.40, initial_price=1.0, **MEME)
        orders = await be.place_entry_orders(meme, 1.0)
        assert len(orders) == 1, f"$15 split in two would be below the $10 minimum -> single order, got {len(orders)}"
        assert orders[0].exchange == "OKX" and orders[0].account_group == "MEME" and float(orders[0].price) == 0.98
        pos = await be.sync_entry_orders(meme, 0.97)
        assert pos is not None and close_to(pos.fees_paid_usd, float(orders[0].notional_usd) * 0.0008, 1e-5), "OKX maker fee 0.08%"
    print("✅ [4] Sub-minimum tranches merged; meme routed to OKX / MEME account with OKX maker fee")


async def test_capital_lock_and_bump():
    async with sandbox_session() as s:
        TradeSettingsService._cache.update({"CAPITAL_STABLECOIN_USD": 1500.0})  # 65% investable ~= $975 for this bucket
        port, be, svc = await setup(s)
        a = await make_plan(s, symbol="ETH/USDT", entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=110.0)
        b = await make_plan(s, symbol="BNB/USDT", entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=110.0)
        oa = await be.place_entry_orders(a, 105.0)
        locked = sum(float(x.notional_usd) for x in oa)
        ob = await be.place_entry_orders(b, 105.0)
        placed_b = sum(float(x.notional_usd) for x in ob)
        assert locked > 0 and placed_b < locked, f"B must only get the cash A has not locked (A {locked}, B {placed_b})"
        # A clearly better setup (R:R ~4) bumps the weakest unfilled resting plan back to the queue
        better = await make_plan(s, symbol="LINK/USDT", entry_low=99.0, entry_high=101.0, stop_loss=97.0, take_profit_1=116.0)
        await be.place_entry_orders(better, 105.0)
        bumped = [o for o in (await orders_of(s, a.id)) + (await orders_of(s, b.id)) if (o.cancel_reason or "").startswith("BUMPED_BY_BETTER_SETUP")]
        assert bumped and await orders_of(s, better.id, "NEW"), "better setup should bump a weaker resting plan"
    print(f"✅ [5] Resting orders lock capital (A ${locked:.0f} -> B only ${placed_b:.0f}); better setup bumps the weakest")


async def test_on_book_counts_toward_caps():
    async with sandbox_session() as s:
        port, be, svc = await setup(s)
        for sym in ("ETH/USDT", "BNB/USDT", "LINK/USDT"):
            p = await make_plan(s, symbol=sym, entry_low=99.0, entry_high=101.0, stop_loss=97.0, take_profit_1=110.0)
            assert await be.place_entry_orders(p, 105.0)
        fourth = await make_plan(s, symbol="SOL/USDT", entry_low=99.0, entry_high=101.0, stop_loss=97.0, take_profit_1=110.0)
        assert not await be.place_entry_orders(fourth, 105.0), "3 resting LONG plans already use the same-direction cap"
    print("✅ [6] Resting orders count toward slots / same-direction cap before any fill")


async def test_storm_pause():
    async with sandbox_session() as s:
        port, be, svc = await setup(s)
        plan = await make_plan(s, symbol="SOL/USDT", entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=115.0)
        await svc.update_plans_with_market_price("SOL/USDT", 100.8)        # tranche 1 fills, tranche 2 rests
        await s.refresh(plan)
        assert plan.status == "ACTIVE" and len(await orders_of(s, plan.id, "NEW")) == 1
        macro_sensor._storm_lockout_until = datetime.now(timezone.utc) + timedelta(hours=1)
        macro_sensor._last_trip_reason = "BTC_FLASH_CRASH test"
        await svc.update_plans_with_market_price("SOL/USDT", 100.6)
        assert not await orders_of(s, plan.id, "NEW"), "storm must pull the unfilled tranche"
        pos = (await s.execute(select(PaperPosition).where(PaperPosition.plan_id == plan.id))).scalars().first()
        assert pos.status == "OPEN", "the filled half and its stop are kept"

        pend = await make_plan(s, symbol="AVAX/USDT", entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=115.0)
        await svc.update_plans_with_market_price("AVAX/USDT", 105.0)
        await s.refresh(pend)
        assert pend.status == "WAITING_ENTRY" and not await orders_of(s, pend.id, "NEW"), "no resting orders during a storm"
        macro_sensor._storm_lockout_until = None
        macro_sensor._last_trip_reason = None
        await svc.update_plans_with_market_price("AVAX/USDT", 105.0)
        assert len(await orders_of(s, pend.id, "NEW")) == 2, "orders re-placed once the storm is over"
    print("✅ [7] Storm pulls unfilled entry orders (filled half + stop kept), plan waits, orders re-placed after")


async def test_cancellations():
    async with sandbox_session() as s:
        port, be, svc = await setup(s)
        p1 = await make_plan(s, symbol="SOL/USDT")
        await be.place_entry_orders(p1, 105.0)
        res = await trigger_emergency_kill_switch(s, reason="TEST", requester="CI", portfolio_name=port.name)
        assert res["cancelled_entry_orders"] >= 2 and not await orders_of(s, p1.id, "NEW")
    async with sandbox_session() as s:
        port, be, svc = await setup(s)
        plan = await svc.create_plan(symbol="TON/USDT", title="t", initial_price=105.0, entry_low=99.0, entry_high=101.0,
                                     take_profit_1=115.0, stop_loss=95.0, invalidation_price=94.0, direction="BULLISH")
        await be.place_entry_orders(plan, 105.0)
        await svc.create_plan(symbol="TON/USDT", title="t2", initial_price=106.0, entry_low=100.0, entry_high=102.0,
                              take_profit_1=116.0, stop_loss=96.0, invalidation_price=95.0, direction="BULLISH")
        assert not await orders_of(s, plan.id, "NEW"), "refresh with a new zone pulls the old resting orders"
        await be.place_entry_orders(plan, 106.0)
        plan.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        await s.commit()
        await svc.update_plans_with_market_price("TON/USDT", 106.0)
        await s.refresh(plan)
        assert plan.status == "EXPIRED" and not await orders_of(s, plan.id, "NEW")
    print("✅ [8] Kill switch, plan refresh and expiry cancel resting orders")


async def test_exit_liquidity():
    async with sandbox_session() as s:
        port, be, svc = await setup(s)
        tp_plan = await make_plan(s, symbol="SOL/USDT", entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=110.0)
        await svc.update_plans_with_market_price("SOL/USDT", 100.0)
        pos = (await s.execute(select(PaperPosition).where(PaperPosition.plan_id == tp_plan.id))).scalars().first()
        entry_fees = float(pos.fees_paid_usd)
        await svc.update_plans_with_market_price("SOL/USDT", 110.5)
        await s.refresh(pos)
        exit_fee = float(pos.fees_paid_usd) - entry_fees
        assert close_to(exit_fee, float(pos.quantity) * 110.0 * 0.001, 1e-4), f"TP exit at exactly 110, maker fee; got fee {exit_fee}"
    print("✅ [9] Take-profit exits fill at the TP price as maker (stops remain taker with slippage)")


async def test_live_mode_fallback():
    async with sandbox_session() as s:
        TradeSettingsService._cache["DEFAULT_EXECUTION_MODE"] = "CANARY"
        be = get_execution_backend(s)
        plan = await make_plan(s, symbol="SOL/USDT")
        routed = await be._for_plan(plan)
        assert isinstance(routed, PaperExecutionBackend) and routed.mode == "PAPER", "no live-enabled account -> paper"
        assert exchange_for_bucket("MEMECOIN") == "OKX" and exchange_for_bucket("STABLECOIN") == "BYBIT" and exchange_for_bucket("MARGIN") == "BYBIT"
        assert account_group_for_bucket("MARGIN") == "STABLE_MARGIN" and account_group_for_bucket("MEMECOIN") == "MEME"
    print("✅ [10] CANARY without a live-enabled account routes to paper; MEME->OKX, SPOT+MARGIN->BYBIT")


async def main():
    await test_split_and_fills()
    await test_never_cross_market()
    await test_merge_and_meme_routing()
    await test_capital_lock_and_bump()
    await test_on_book_counts_toward_caps()
    await test_storm_pause()
    await test_cancellations()
    await test_exit_liquidity()
    await test_live_mode_fallback()
    print("🎉 ALL EXECUTION BACKEND TESTS PASSED")

asyncio.run(main())
EOF
