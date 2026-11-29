#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Breakeven-Free Slots, Pending Queue & Margin Carry Cost
# Uses the real small-account configuration: $1,500 total (Meme $200 / Stablecoin $1,000 / Margin $300).
# Exercises:
#   1. Positions with SL locked at fee-covered breakeven do NOT consume risk slots or the same-direction cap
#      (positions still at risk do); capital remains the natural limit
#   2. Margin positions count as risk-free only while SL also covers accrued borrow interest
#   3. Paper charges margin borrow interest on close and in unrealized PnL
#   4. Margin carry exits: held >= 72h, or (after 24h) interest >= 50% of open profit
#   5. Pending queue: up to 8 WAITING plans, no capital reserved; 9th only replaces a clearly weaker plan
#   6. Meme ticket at $1,500 = 1% NAV ($15) >= $10 exchange minimum, so meme trades can open
#   7. Versioned migration: v3 applies only v3 keys (a manual edit of a v2 key survives)
#
# Runs inside a rolled-back DB transaction (no real data is modified).
# Usage: bash scripts/test_breakeven_slots_queue_and_margin_carry.sh   (requires local Postgres from .env)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "======================================================================"
echo "🔓 BREAKEVEN SLOTS, PENDING QUEUE & MARGIN CARRY TEST SUITE (\$1,500 account)"
echo "======================================================================"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio, logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal

logging.disable(logging.WARNING)

from sqlalchemy import select
from risk_test_harness import sandbox_session, make_portfolio, make_plan, add_position
from src.database.models import TradeSetting, PaperPosition
from src.modules.execution.paper_simulator import PaperTradingSimulator, is_risk_free_position, accrued_margin_interest_usd
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.settings.service import TradeSettingsService, RISK_PROFILE_V2_OVERRIDES, RISK_PROFILE_V3_OVERRIDES

SMALL = {"CAPITAL_MEMECOIN_USD": 200.0, "CAPITAL_STABLECOIN_USD": 1000.0, "CAPITAL_MARGIN_USD": 300.0, "TRADING_CAPITAL_USD": 1500.0}
MEME = dict(asset_class="MEME_COIN", execution_strategy="FAST_SNIPING")


async def small_account(s):
    TradeSettingsService._cache.update(SMALL)
    port = await make_portfolio(s, 1500.0)
    return port, PaperTradingSimulator(s, portfolio_name=port.name), PlanTrackingService(session=s, portfolio_name=port.name)


def close_to(a, b, tol):
    return abs(float(a) - float(b)) <= tol


async def test_breakeven_frees_slots():
    async with sandbox_session() as s:
        port, sim, _ = await small_account(s)
        TradeSettingsService._cache["CAPITAL_STABLECOIN_USD"] = 1500.0  # enough cash to isolate slot logic
        # 5 LONG positions, SL locked above fee-covered breakeven (entry 100 -> SL 100.5)
        for i, sym in enumerate(("ETH/USDT", "BNB/USDT", "LINK/USDT", "ADA/USDT", "DOT/USDT")):
            await add_position(s, port, symbol=sym, margin=20.0, entry=100.0, current=104.0, stop=100.5)
        pos = await sim.execute_plan_entry(await make_plan(s, symbol="SOL/USDT", stop_loss=95.0), 100.0)
        assert pos is not None, "5 breakeven positions must not block a 6th (no slot / same-direction limit)"
    async with sandbox_session() as s:
        port, sim, _ = await small_account(s)
        TradeSettingsService._cache["CAPITAL_STABLECOIN_USD"] = 1500.0
        for sym in ("ETH/USDT", "BNB/USDT", "LINK/USDT"):
            await add_position(s, port, symbol=sym, margin=20.0, entry=100.0, current=99.0, stop=95.0)  # still at risk
        assert await sim.execute_plan_entry(await make_plan(s, symbol="SOL/USDT", stop_loss=95.0), 100.0) is None, \
            "3 at-risk LONGs must still block a 4th LONG"
        # SL exactly at entry is NOT enough: exit fee + slippage would still lose money
        p = await add_position(s, port, symbol="ADA/USDT", margin=20.0, entry=100.0, stop=100.0)
        assert not is_risk_free_position(p), "SL at raw entry does not cover exit costs"
    print("✅ [1] Breakeven-locked positions free their slot and same-direction quota; at-risk positions still count")


async def test_margin_risk_free_needs_interest():
    async with sandbox_session() as s:
        port, _, _ = await small_account(s)
        # SHORT at 100 with SL 99.75: covers exit cost 0.15%, plus 0.10% headroom
        fresh = await add_position(s, port, symbol="OP/USDT", direction="SHORT", margin=100.0, entry=100.0, stop=99.75, bucket="MARGIN")
        assert is_risk_free_position(fresh), "fresh margin short with SL below entry - costs is risk-free"
        fresh.opened_at = datetime.now(timezone.utc) - timedelta(hours=48)  # 48h x 0.0025% = 0.12% interest
        await s.commit()
        assert not is_risk_free_position(fresh), "after 48h the accrued interest is no longer covered -> counts as risk again"
        spot = await add_position(s, port, symbol="SOL/USDT", margin=100.0, entry=100.0, stop=100.25)
        spot.opened_at = datetime.now(timezone.utc) - timedelta(hours=48)
        await s.commit()
        assert is_risk_free_position(spot), "spot positions carry no borrow interest"
    print("✅ [2] Margin position is risk-free only while its SL also covers accrued borrow interest")


async def test_margin_interest_charged():
    async with sandbox_session() as s:
        port, sim, _ = await small_account(s)
        pos = await add_position(s, port, symbol="OP/USDT", direction="SHORT", margin=100.0, entry=100.0, current=100.0, stop=107.0, bucket="MARGIN")
        pos.opened_at = datetime.now(timezone.utc) - timedelta(hours=24)
        await s.commit()
        interest = accrued_margin_interest_usd(pos)
        assert close_to(interest, 100.0 * 0.000025 * 24, 1e-4), f"24h interest expected $0.06, got {interest}"
        await sim.update_positions_market_price("OP/USDT", 100.0)
        await s.refresh(pos)
        assert close_to(pos.unrealized_pnl_usd, -interest, 1e-3), f"unrealized must include interest, got {pos.unrealized_pnl_usd}"
        await sim.close_open_position(pos, 100.0, reason="TEST", portfolio=port)
        exit_fee_expected = 100.0 * 1.0005 * 0.001 + interest  # exit fee on notional + interest (qty=1)
        assert close_to(pos.fees_paid_usd, exit_fee_expected, 0.01), f"fees should include interest, got {pos.fees_paid_usd}"
    print(f"✅ [3] Margin borrow interest (${interest:.4f}/24h on $100) charged on close and shown in unrealized PnL")


async def test_margin_carry_exits():
    async def run(hours, close_price):
        async with sandbox_session() as s:
            port, sim, svc = await small_account(s)
            plan = await make_plan(s, symbol="OP/USDT", direction="BEARISH", entry_low=99.5, entry_high=100.5,
                                   stop_loss=105.0, take_profit_1=90.0, initial_price=100.0)
            await svc.update_plans_with_market_price("OP/USDT", 100.0)
            await s.refresh(plan)
            assert plan.status == "ACTIVE", plan.status
            pos = (await s.execute(select(PaperPosition).where(PaperPosition.plan_id == plan.id))).scalars().first()
            ago = datetime.now(timezone.utc) - timedelta(hours=hours)
            pos.opened_at = ago
            plan.activated_at = ago
            await s.commit()
            await svc.update_plans_with_market_price("OP/USDT", close_price)
            await s.refresh(plan); await s.refresh(pos)
            return plan.status, pos.status
    st, _ = await run(80, 99.0)
    assert st == "CLOSED_MANUAL", f"72h max hold must close, got {st}"
    st, _ = await run(30, 99.90)   # tiny profit (~$0.07) vs 30h of interest (~$0.11) -> erosion exit
    assert st == "CLOSED_MANUAL", f"interest >= 50% of profit after 24h must close, got {st}"
    st, _ = await run(10, 99.90)   # same tiny profit but only 10h -> keep (min 24h)
    assert st == "ACTIVE", f"no erosion exit before 24h, got {st}"
    st, _ = await run(30, 97.0)    # healthy profit -> keep
    assert st == "ACTIVE", f"healthy profitable short must stay open, got {st}"
    print("✅ [4] Margin carry exits: >=72h held, or interest >=50% of profit after 24h; healthy positions kept")


async def test_pending_queue():
    async with sandbox_session() as s:
        port, sim, svc = await small_account(s)
        syms = ["ETH/USDT", "BNB/USDT", "LINK/USDT", "ADA/USDT", "DOT/USDT", "AVAX/USDT", "NEAR/USDT"]
        created = {}
        for sym in syms:  # 7 pending plans, all in the Stablecoin bucket
            created[sym] = await make_plan(s, symbol=sym, stop_loss=95.0)
        args = dict(direction="BULLISH", asset_class="MAINSTREAM_ALTCOIN", execution_strategy="SWING_TRADE", allocation_pct=5.0,
                    initial_price=100.0, entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=110.0, risk_reward_ratio=2.0)
        eighth, _ = await svc.evaluate_capital_and_replace_if_needed(symbol="SOL/USDT", **args)
        assert eighth, "8th pending plan must be accepted even though 7 pending tickets exceed the bucket cash"
        await make_plan(s, symbol="SOL/USDT", stop_loss=95.0)
        weak, _ = await svc.evaluate_capital_and_replace_if_needed(symbol="TON/USDT", **args)
        assert not weak, "9th plan of equal quality must be rejected when the queue is full"
        better_args = dict(args, stop_loss=96.0, take_profit_1=115.0)  # R:R 3.75 vs 2.0
        better, replaced = await svc.evaluate_capital_and_replace_if_needed(symbol="APT/USDT", **better_args)
        assert better and replaced is not None and replaced.status == "REPLACED_BY_BETTER_SETUP", "clearly better setup replaces the weakest"
        # No capital reserved at fill time: with 8 pending plans, the first to trigger still gets a full ticket
        first = next(p for p in created.values() if p.id != replaced.id)
        pos = await sim.execute_plan_entry(first, 100.0)
        assert pos is not None and close_to(pos.allocated_margin_usd, 7.5 / 0.053, 0.5), f"expected ~$141.5, got {pos and pos.allocated_margin_usd}"
    print("✅ [5] Queue holds 8 pending plans without reserving cash; 9th only replaces a clearly weaker plan")


async def test_meme_ticket_small_account():
    async with sandbox_session() as s:
        port, sim, _ = await small_account(s)
        TradeSettingsService._cache["MEME_MAX_SLIPPAGE_PCT"] = 5.0  # value currently stored in the real DB
        meme = await make_plan(s, symbol="$PNUT", entry_low=0.99, entry_high=1.01, stop_loss=0.65, take_profit_1=1.60, initial_price=1.0, **MEME)
        pos = await sim.execute_plan_entry(meme, 1.0)
        assert pos is not None, "meme trade must open on a $1,500 account"
        assert close_to(pos.allocated_margin_usd, 15.0, 0.01), f"meme ticket expected $15 (1% NAV), got {pos.allocated_margin_usd}"
        worst = 15.0 * (0.35 + 0.102)
        assert worst / 1500.0 * 100 < 0.5, "worst-case meme loss stays under 0.5% NAV"
    print(f"✅ [6] Meme ticket on $1,500 = $15 (>= $10 minimum); worst case at 35% SL ≈ ${worst:.2f} ({worst/1500*100:.2f}% NAV)")


async def test_versioned_migration():
    async with sandbox_session() as s:
        rows = {r.key: r for r in (await s.execute(select(TradeSetting))).scalars().all()}
        rows["RISK_PROFILE_VERSION"].value = "2"
        rows["MAX_DAILY_LOSS_PCT"].value = "2.50"          # user edited a v2 key
        rows["MEME_MAX_TICKET_PCT_NAV"].value = "0.30"     # old v2 value
        await s.commit()
        assert await TradeSettingsService.apply_risk_profile_migration(s)
        assert (await TradeSettingsService.get_setting(s, "MAX_DAILY_LOSS_PCT")) == 2.5, "v3 must not overwrite v2 keys"
        assert (await TradeSettingsService.get_setting(s, "MEME_MAX_TICKET_PCT_NAV")) == 1.0
        for k, v in RISK_PROFILE_V3_OVERRIDES.items():
            got = await TradeSettingsService.get_setting(s, k)
            assert float(got) == float(v), f"{k}: expected {v}, got {got}"
        from src.modules.settings.service import RISK_PROFILE_VERSION
        assert (await TradeSettingsService.get_setting(s, "RISK_PROFILE_VERSION")) == RISK_PROFILE_VERSION
    print("✅ [7] Migrations after v2 apply only their own keys; manual edits of v2 keys survive")


async def main():
    await test_breakeven_frees_slots()
    await test_margin_risk_free_needs_interest()
    await test_margin_interest_charged()
    await test_margin_carry_exits()
    await test_pending_queue()
    await test_meme_ticket_small_account()
    await test_versioned_migration()
    print("🎉 ALL BREAKEVEN SLOT, QUEUE & MARGIN CARRY TESTS PASSED")

asyncio.run(main())
EOF
