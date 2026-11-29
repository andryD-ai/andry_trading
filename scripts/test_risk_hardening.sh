#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Risk Hardening (phase 1)
# Exercises:
#   1. Risk profile v2 settings migration + example-file seeding of new keys
#   2. Unified entry gate: kill switch / circuit breaker / storm / high volatility block
#      pending entries (plan stays WAITING_ENTRY)
#   3. Daily loss, weekly loss and max drawdown limits block entries; DD half-size throttle
#   4. Kill switch: cancels pending plans, closes positions with REAL realized PnL,
#      stays frozen until reset; live liquidation skips protected assets & stablecoins
#   5. Protective lock state persists to DB and restores after a "restart"
#   6. Binance spot entry-then-SL flow, flatten on SL failure, short refused
#   7. Paper realism: spot fee 0.1%, bucket slippage, gap-aware stop-loss fill
#   8. Plan admission: computed R:R guard + stop-loss side validation
#   9. Meme plan text no longer claims an unchecked contract is safe
#
# Runs inside a rolled-back DB transaction (no real data is modified).
# Usage: bash scripts/test_risk_hardening.sh   (requires local Postgres from .env)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "======================================================================"
echo "🛡️  RISK HARDENING TEST SUITE (phase 1)"
echo "======================================================================"

"$PYTHON_BIN" -m py_compile \
    src/modules/risk/entry_gate.py src/modules/risk/risk_state.py src/modules/risk/kill_switch.py \
    src/modules/risk/macro_sensor.py src/modules/risk/circuit_breaker.py src/modules/risk/router.py \
    src/modules/execution/paper_simulator.py src/modules/plan_tracking/service.py \
    src/modules/settings/service.py src/integrations/market/binance_execution.py \
    src/modules/ai/scenario_synthesizer.py src/modules/worker/autonomous_worker.py src/main.py
echo "✅ [0] Syntax check passed"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio, logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, patch

logging.disable(logging.WARNING)

from sqlalchemy import select
from risk_test_harness import (
    sandbox_session, make_portfolio, make_plan, add_position, set_btc_range, reset_risk_singletons, Patches,
)
from src.database.models import TradeSetting, PaperPosition, TrackedTradingPlan
from src.modules.settings.service import TradeSettingsService, RISK_PROFILE_OVERRIDES, RISK_PROFILE_VERSION, DEFAULT_TRADE_SETTINGS
from src.modules.execution.paper_simulator import PaperTradingSimulator, taker_fee_rate, slippage_rate
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.risk.circuit_breaker import circuit_breaker
from src.modules.risk.macro_sensor import macro_sensor
from src.modules.risk import risk_state
from src.modules.risk.kill_switch import trigger_emergency_kill_switch
from src.integrations.market.binance_execution import BinanceSpotExecutionAdapter


async def fresh(session, balance=10000.0):
    port = await make_portfolio(session, balance)
    return port, PaperTradingSimulator(session, portfolio_name=port.name), PlanTrackingService(session=session, portfolio_name=port.name)


async def test_settings_migration():
    async with sandbox_session() as s:
        # Simulate a pre-v2 database: old values + version 1
        rows = {r.key: r for r in (await s.execute(select(TradeSetting))).scalars().all()}
        rows["MAX_DAILY_LOSS_PCT"].value = "3.00"
        rows["MAX_PORTFOLIO_SL_RISK_PCT"].value = "10.00"
        rows["ADVISORY_ATR_MULTIPLIER"].value = "3.50"
        ver = rows.get("RISK_PROFILE_VERSION")
        if ver:
            ver.value = "1"
        await s.commit()
        ran = await TradeSettingsService.apply_risk_profile_migration(s)
        assert ran, "migration should run for version < 2"
        rows = {r.key: r for r in (await s.execute(select(TradeSetting))).scalars().all()}
        for k, v in RISK_PROFILE_OVERRIDES.items():
            assert rows[k].value == v, f"{k}: expected {v}, got {rows[k].value}"
        assert rows["RISK_PROFILE_VERSION"].value == str(RISK_PROFILE_VERSION)
        # A later manual edit must survive a second load
        rows["MAX_DAILY_LOSS_PCT"].value = "2.50"
        await s.commit()
        assert not await TradeSettingsService.apply_risk_profile_migration(s), "migration must not run twice"
        assert (await TradeSettingsService.get_setting(s, "MAX_DAILY_LOSS_PCT")) == 2.5
        # Example-file seeding includes every canonical key (new keys can never be skipped)
        seeded = {i["key"] for i in TradeSettingsService.load_settings_from_example_file()}
        missing = {i["key"] for i in DEFAULT_TRADE_SETTINGS} - seeded
        assert not missing, f"seed source missing keys: {missing}"
    print("✅ [1] Risk profile v2 migration applied once; manual edits preserved; seeding complete")


async def test_gate_blocks_pending_entries():
    cases = {}
    async with sandbox_session() as s:
        port, sim, svc = await fresh(s)
        plan = await make_plan(s)

        # Kill switch lock
        risk_state.kill_switch_state["active"] = True
        assert await sim.execute_plan_entry(plan, 100.0) is None
        await svc.update_plans_with_market_price("SOL/USDT", 100.0)
        await s.refresh(plan)
        assert plan.status == "WAITING_ENTRY", f"kill switch: plan must stay pending, got {plan.status}"
        cases["kill_switch"] = True
        reset_risk_singletons()

        # Circuit breaker
        circuit_breaker.trip("test", cooldown_hours=1)
        assert await sim.execute_plan_entry(plan, 100.0) is None
        cases["circuit_breaker"] = True
        reset_risk_singletons()

        # Storm lockout (e.g. BTC flash crash)
        macro_sensor._storm_lockout_until = datetime.now(timezone.utc) + timedelta(hours=1)
        await svc.update_plans_with_market_price("SOL/USDT", 100.0)
        await s.refresh(plan)
        assert plan.status == "WAITING_ENTRY", f"storm: plan must stay pending, got {plan.status}"
        cases["storm"] = True
        reset_risk_singletons()

        # High volatility: BTC 1h range 2.5% >= 1.8%
        set_btc_range(2.5)
        assert await sim.execute_plan_entry(plan, 100.0) is None
        cases["high_volatility"] = True
        reset_risk_singletons()

        # Calm market: the same plan fills and becomes ACTIVE
        await svc.update_plans_with_market_price("SOL/USDT", 100.0)
        await s.refresh(plan)
        assert plan.status == "ACTIVE", f"calm market: plan should activate, got {plan.status}"
        cases["calm_fills"] = True
    print(f"✅ [2] Entry gate blocks pending fills on kill switch / CB / storm / high volatility; calm market fills: {cases}")


async def test_loss_limits():
    now = datetime.now(timezone.utc)
    async with sandbox_session() as s:
        port, sim, _ = await fresh(s)
        await add_position(s, port, status="CLOSED_SL", realized=-250.0, closed_at=now - timedelta(minutes=5))
        plan = await make_plan(s)
        assert await sim.execute_plan_entry(plan, 100.0) is None, "daily loss 2.5% >= 2% must block"
    async with sandbox_session() as s:
        port, sim, _ = await fresh(s)
        await add_position(s, port, status="CLOSED_SL", realized=-450.0, closed_at=now - timedelta(days=3))
        plan = await make_plan(s)
        assert await sim.execute_plan_entry(plan, 100.0) is None, "weekly loss 4.5% >= 4% must block"
    async with sandbox_session() as s:
        port, sim, _ = await fresh(s)
        port.peak_equity_usd = Decimal("12000")
        await s.commit()
        plan = await make_plan(s)
        assert await sim.execute_plan_entry(plan, 100.0) is None, "drawdown 16.7% >= 10% must block"
    async with sandbox_session() as s:
        port, sim, _ = await fresh(s)
        plan = await make_plan(s)
        normal = await sim.execute_plan_entry(plan, 100.0)
        assert normal is not None
        normal_size = float(normal.allocated_margin_usd)
    async with sandbox_session() as s:
        port, sim, _ = await fresh(s)
        port.peak_equity_usd = Decimal("10700")  # DD 6.5% -> half risk
        await s.commit()
        plan = await make_plan(s)
        half = await sim.execute_plan_entry(plan, 100.0)
        assert half is not None
        ratio = float(half.allocated_margin_usd) / normal_size
        assert 0.45 <= ratio <= 0.55, f"DD half-size expected ~0.5x, got {ratio:.3f}"
    print(f"✅ [3] Daily / weekly / drawdown limits block entries; DD 6.5% halves size ({normal_size:.2f} -> {normal_size*ratio:.2f})")


async def test_kill_switch():
    async with sandbox_session() as s:
        port, sim, svc = await fresh(s)
        waiting = await make_plan(s, symbol="AVAX/USDT")
        active = await make_plan(s, symbol="SOL/USDT")
        pos = await sim.execute_plan_entry(active, 100.0)
        assert pos is not None
        active.status = "ACTIVE"
        active.entry_executed_price = pos.entry_price
        await s.commit()
        await sim.update_positions_market_price("SOL/USDT", 96.0)  # losing position

        fake = AsyncMock()
        fake.cancel_all_open_orders.return_value = {"success": True, "cancelled_symbols_count": 2}
        fake.liquidate_spot_balances.return_value = {"success": True, "sold": [{"asset": "SOL"}], "skipped": [], "failed": []}
        TradeSettingsService._cache["DEFAULT_EXECUTION_MODE"] = "CANARY"
        TradeSettingsService._cache["KILL_SWITCH_PROTECTED_ASSETS"] = "btc, eth"
        res = await trigger_emergency_kill_switch(s, reason="TEST", requester="CI", portfolio_name=port.name, execution_adapter=fake)

        await s.refresh(waiting); await s.refresh(active); await s.refresh(pos)
        assert waiting.status == "CANCELLED_MANUAL" and waiting.prediction_result == "KILL_SWITCH_CANCELLED"
        assert active.status == "CLOSED_MANUAL", active.status
        assert pos.status != "OPEN"
        assert float(pos.realized_pnl_usd) < 0, f"kill switch must book the loss, got {pos.realized_pnl_usd}"
        assert res["realized_pnl_usd"] < 0
        fake.cancel_all_open_orders.assert_awaited_once()
        fake.liquidate_spot_balances.assert_awaited_once_with(protected_assets=["BTC", "ETH"])
        assert risk_state.is_kill_switch_active()

        # Frozen until reset, even after the 24h CB / storm timers would expire
        circuit_breaker._tripped_until = None
        macro_sensor._storm_lockout_until = None
        new_plan = await make_plan(s, symbol="LINK/USDT")
        assert await sim.execute_plan_entry(new_plan, 100.0) is None, "kill switch lock must block entries"
        await risk_state.clear_locks(s)
        assert await sim.execute_plan_entry(new_plan, 100.0) is not None, "entries resume after reset"

        # DRY_RUN never touches the exchange
        TradeSettingsService._cache["DEFAULT_EXECUTION_MODE"] = "DRY_RUN"
        fake2 = AsyncMock()
        await trigger_emergency_kill_switch(s, reason="TEST2", requester="CI", portfolio_name=port.name, execution_adapter=fake2)
        fake2.cancel_all_open_orders.assert_not_awaited()
        fake2.liquidate_spot_balances.assert_not_awaited()

    # Liquidation rules on the adapter itself
    adapter = BinanceSpotExecutionAdapter(api_key="REAL_LIKE", api_secret="x", is_testnet=True)
    sells = []
    async def fake_filters(symbol): return {"step_size": 0.001, "min_qty": 0.001, "min_notional": 5.0}
    async def fake_price(symbol): return {"ETHUSDT": 3000.0, "SOLUSDT": 150.0, "DOGEUSDT": 0.1}.get(symbol, 1.0)
    async def fake_sell(symbol, qty, client_order_id=None):
        sells.append((symbol, qty)); return {"success": True, "data": {}}
    with patch.object(adapter, "get_symbol_filters", fake_filters), patch.object(adapter, "get_price", fake_price), patch.object(adapter, "market_sell", fake_sell):
        liq = await adapter.liquidate_spot_balances(
            protected_assets=["BTC"],
            balances=[
                {"asset": "BTC", "free": 0.5}, {"asset": "USDT", "free": 1000}, {"asset": "FDUSD", "free": 50},
                {"asset": "ETH", "free": 1.23456}, {"asset": "SOL", "free": 10}, {"asset": "DOGE", "free": 20},
            ],
        )
    sold = {sym for sym, _ in sells}
    assert sold == {"ETHUSDT", "SOLUSDT"}, sold
    assert ("ETHUSDT", 1.234) in sells, f"quantity must round down to step: {sells}"
    assert any(x["asset"] == "BTC" and x["reason"] == "PROTECTED" for x in liq["skipped"])
    assert any(x["asset"] == "DOGE" and x["reason"] == "BELOW_MIN_ORDER_SIZE" for x in liq["skipped"])
    print("✅ [4] Kill switch cancels pending plans, books real PnL, stays frozen until reset; liquidation skips protected/stable/dust")


async def test_lock_persistence():
    async with sandbox_session() as s:
        circuit_breaker.trip("persist-test", cooldown_hours=2)
        macro_sensor._storm_lockout_until = datetime.now(timezone.utc) + timedelta(hours=1)
        macro_sensor._last_trip_reason = "STORM_TEST"
        await risk_state.activate_kill_switch_lock("KILL_TEST", s)
        reset_risk_singletons()  # simulate process restart
        assert not risk_state.is_kill_switch_active() and not circuit_breaker.is_currently_paused
        await risk_state.restore_risk_state(s)
        assert risk_state.is_kill_switch_active()
        assert circuit_breaker.is_currently_paused and circuit_breaker._trip_reason == "persist-test"
        assert macro_sensor.volatility_state()["is_storm"]
        await risk_state.clear_locks(s)
        reset_risk_singletons()
        await risk_state.restore_risk_state(s)
        assert not risk_state.is_kill_switch_active() and not circuit_breaker.is_currently_paused
    print("✅ [5] Lock state survives restart and reset is persisted")


async def test_binance_entry_then_sl():
    adapter = BinanceSpotExecutionAdapter(api_key="TEST_KEY", api_secret="TEST_SECRET", is_testnet=True)
    calls = []
    orig = adapter._send_signed_post
    async def spy(path, params):
        calls.append(dict(params)); return await orig(path, params)
    with patch.object(adapter, "_send_signed_post", spy):
        ok = await adapter.place_order_with_sl_guard("BTC/USDT", "BUY", 0.01, 95000.0, 92000.0)
    assert ok["success"] and ok["filled_qty"] == 0.01
    assert calls[0]["type"] == "LIMIT" and calls[0]["timeInForce"] == "IOC" and calls[0]["side"] == "BUY", calls[0]
    assert calls[1]["type"] == "STOP_LOSS_LIMIT" and calls[1]["quantity"] == 0.01, calls[1]
    assert calls[1]["price"] < calls[1]["stopPrice"], "SL limit must be buffered below the trigger"

    flat = []
    async def sl_fails(path, params):
        if params.get("type") == "STOP_LOSS_LIMIT":
            return {"success": False, "error": "SL rejected"}
        if params.get("type") == "MARKET":
            flat.append(params)
        return await orig(path, params)
    with patch.object(adapter, "_send_signed_post", sl_fails):
        bad = await adapter.place_order_with_sl_guard("ETH/USDT", "BUY", 1.0, 3400.0, 3200.0)
    assert not bad["success"] and "SL_PLACEMENT_FAILED_POSITION_FLATTENED" in bad["error"]
    assert flat and flat[0]["side"] == "SELL" and float(flat[0]["quantity"]) == 1.0
    short = await adapter.place_order_with_sl_guard("ETH/USDT", "SELL", 1.0, 3400.0, 3600.0)
    assert not short["success"] and "SPOT_SHORT_NOT_SUPPORTED" in short["error"]
    print("✅ [6] Binance spot: entry IOC first, SL for filled qty, flatten on SL failure, short refused")


async def test_paper_realism():
    async with sandbox_session() as s:
        assert float(taker_fee_rate()) == 0.001
        assert float(slippage_rate("MEMECOIN")) == 0.025 and float(slippage_rate("STABLECOIN")) == 0.0005
        port, sim, svc = await fresh(s)
        plan = await make_plan(s, stop_loss=95.0)
        await svc.update_plans_with_market_price("SOL/USDT", 100.0)
        await s.refresh(plan)
        assert plan.status == "ACTIVE"
        pos = (await s.execute(select(PaperPosition).where(PaperPosition.plan_id == plan.id))).scalars().first()
        assert abs(float(pos.fees_paid_usd) - float(pos.allocated_margin_usd) * 0.001) < 1e-6, "entry fee must be 0.1%"
        # Price gaps from 100 straight to 90 (stop at 95): fill at the observed 90, not at 95
        await svc.update_plans_with_market_price("SOL/USDT", 90.0)
        await s.refresh(plan); await s.refresh(pos)
        assert plan.status == "HIT_STOP_LOSS", plan.status
        assert float(plan.realized_pnl_pct) < -9.0, f"gap fill expected ~-10%, got {plan.realized_pnl_pct}"
        assert float(pos.realized_pnl_usd) < -0.09 * float(pos.allocated_margin_usd)
    print("✅ [7] Spot fee 0.1%/side, bucket slippage, gap-aware stop-loss fill")


async def test_plan_admission():
    async with sandbox_session() as s:
        port, sim, svc = await fresh(s)
        common = dict(symbol="SOL/USDT", direction="BULLISH", asset_class="MAINSTREAM_ALTCOIN", execution_strategy="SWING_TRADE",
                      allocation_pct=5.0, initial_price=100.0, entry_low=99.0, entry_high=101.0)
        low_rr, _ = await svc.evaluate_capital_and_replace_if_needed(**common, stop_loss=95.0, take_profit_1=106.0, risk_reward_ratio=3.0)
        assert not low_rr, "computed R:R 1.2 must be rejected even if 3.0 is claimed"
        bad_side, _ = await svc.evaluate_capital_and_replace_if_needed(**common, stop_loss=103.0, take_profit_1=110.0, risk_reward_ratio=2.0)
        assert not bad_side, "long with stop above entry must be rejected"
        good, _ = await svc.evaluate_capital_and_replace_if_needed(**common, stop_loss=95.0, take_profit_1=110.0, risk_reward_ratio=2.0)
        assert good, "R:R 2.0 setup should be accepted"
    print("✅ [8] Plan admission uses computed R:R and validates stop-loss side")


def test_meme_text():
    from src.modules.ai.scenario_synthesizer import ScenarioSynthesizer
    synth = ScenarioSynthesizer.__new__(ScenarioSynthesizer)
    res = synth.generate_investment_plan(symbol="$TEST", current_price=0.001, asset_class="MEME_COIN",
                                         meme_signal={"contract_address": "CA123"}, quote_info={})
    assert "đạt chuẩn an toàn" not in res.technical_reason and "CHƯA kiểm tra" in res.technical_reason, res.technical_reason
    print("✅ [9] Meme plan states the contract is unchecked instead of claiming it is safe")


async def test_kill_switch_survives_persist_failure():
    from src.modules.settings.service import TradeSettingsService as TSS
    async with sandbox_session() as s:
        port, sim, svc = await fresh(s)
        waiting = await make_plan(s, symbol="AVAX/USDT")
        orig = TSS.set_setting
        async def broken(*a, **k):
            raise RuntimeError("value too long for type character varying(512)")
        TSS.set_setting = broken
        try:
            res = await trigger_emergency_kill_switch(s, reason="X" * 400, requester="CI", portfolio_name=port.name)
        finally:
            TSS.set_setting = orig
        await s.refresh(waiting)
        assert res["status"] == "EMERGENCY_FROZEN" and waiting.status == "CANCELLED_MANUAL", (res["status"], waiting.status)
        assert risk_state.is_kill_switch_active()
    print("✅ [10] Kill switch completes even when persisting the lock state fails")


async def main():
    await test_settings_migration()
    await test_gate_blocks_pending_entries()
    await test_loss_limits()
    await test_kill_switch()
    await test_lock_persistence()
    await test_binance_entry_then_sl()
    await test_paper_realism()
    await test_plan_admission()
    test_meme_text()
    await test_kill_switch_survives_persist_failure()
    print("🎉 ALL RISK HARDENING TESTS PASSED")

asyncio.run(main())
EOF
status=${PIPESTATUS[0]}
exit $status
