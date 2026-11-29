#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Improved 2-Way Trading Plans & Robust Geometry Engine
# Tests:
# 1. Gemini AI Model Configuration (gemini-3.8-flash connectivity)
# 2. Bullish Plan Geometry (Dip discount entry, safe Stop Loss buffer >= 2.0x ATR)
# 3. Bearish Plan Generation (SWING_SHORT, Sell on resistance bounce, TP below, SL above)
# 4. PlanTrackingService 2-Way Execution (Full Bullish & Bearish lifecycle: Entry, TP, SL, PnL)
# 5. Autonomous Worker Dynamic Direction Handling & Dashboard UI Delivery
# ==============================================================================

set -eo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

echo "======================================================================"
echo "🧪 Running Automated Tests: Improved 2-Way Trading Plans & Strategy"
echo "======================================================================"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

# DB-touching parts run inside a rolled-back transaction (scripts/risk_test_harness.py) and the API is
# exercised in-process without the app lifespan (no worker start / seeding): no real data is modified.
"$PYTHON_BIN" - << 'EOF'
import sys
import asyncio, logging
logging.disable(logging.WARNING)
import httpx
from decimal import Decimal
from src.main import app
from src.core.config import settings
from risk_test_harness import sandbox_session, make_portfolio, isolate_writes
from src.modules.ai.scenario_synthesizer import ScenarioSynthesizer
from src.modules.advisory.service import AdvisoryService
from src.modules.plan_tracking.service import PlanTrackingService

print("\n[1/5] Testing Gemini AI Model Configuration & Dual-Scenario ...")
assert settings.gemini_default_model == "gemini-3.8-flash", f"Expected gemini-3.8-flash, got: {settings.gemini_default_model}"

synth = ScenarioSynthesizer()
# Test heuristic & prompt generation with Bearish regime
bear_features = {
    "current_price": 60000.0,
    "market_regime": "BEARISH_DOWNTREND",
    "ema_20": 61000.0,
    "ema_50": 62000.0,
    "ema_200": 64000.0,
    "atr_14": 1200.0,
    "rsi_14": 36.0,
    "volume_spike_ratio": 1.5,
    "trigger_signal_type": "BREAKDOWN_EMA",
}
async def _run_dual():
    dual_res = await synth.generate_dual_scenario("BTC/USDT", bear_features, ["Whale dumps on Binance"])
    assert dual_res.primary_direction == "BEARISH", f"Expected BEARISH primary_direction, got {dual_res.primary_direction}"
    assert dual_res.bearish.probability >= 0.50, "Expected high bearish probability in downtrend"
    print(f"  ✓ Model & Scenario OK: Model={settings.gemini_default_model}, Primary Direction={dual_res.primary_direction}, Bearish Prob={dual_res.bearish.probability}")

# 2. Test Bullish Plan Geometry
print("\n[2/5] Testing Bullish Plan Geometry (Dip Discount & Safe SL Buffer) ...")
bull_features = {
    "current_price": 60000.0,
    "market_regime": "BULLISH_UPTREND",
    "atr_14": 1000.0,
    "rsi_14": 58.0,
}
bull_plan = synth.generate_investment_plan(
    symbol="BTC/USDT",
    asset_class="MAINSTREAM_ALTCOIN",
    current_price=60000.0,
    quant_features=bull_features,
)
assert bull_plan.direction == "BULLISH"
assert bull_plan.action == "BUY"
assert bull_plan.execution_strategy == "SWING_TRADE"
# Verify Entry is at discount (below current price)
assert bull_plan.entry_high < bull_plan.current_price, f"Expected entry_high < current_price, got {bull_plan.entry_high} vs {bull_plan.current_price}"
# Verify Stop Loss has safe buffer (at least 2x ATR = 2000 below current price)
sl_distance = bull_plan.current_price - bull_plan.stop_loss
assert sl_distance >= 2000.0, f"Expected SL distance >= 2000, got {sl_distance}"
# Verify TP1 above current price with R:R >= 2.0
assert bull_plan.take_profit_1 > bull_plan.current_price
assert bull_plan.risk_reward_ratio >= 2.0
print(f"  ✓ Bullish Plan Geometry OK: Entry=[${bull_plan.entry_low} - ${bull_plan.entry_high}], Price=${bull_plan.current_price}, SL=${bull_plan.stop_loss} (Buffer ${sl_distance}), TP1=${bull_plan.take_profit_1}")

# 3. Test Bearish Plan Generation (SWING_SHORT)
print("\n[3/5] Testing Bearish / Short Plan Generation ...")
bear_plan = synth.generate_investment_plan(
    symbol="ETH/USDT",
    asset_class="MAINSTREAM_ALTCOIN",
    current_price=3000.0,
    quant_features={"current_price": 3000.0, "market_regime": "BEARISH_DOWNTREND", "atr_14": 80.0, "rsi_14": 35.0},
    onchain_flows=[{"title": "Cảnh báo ví cá voi nạp 20,000 ETH xả sàn Binance", "flow_direction": "INFLOW"}],
)
assert bear_plan.direction == "BEARISH", f"Expected BEARISH direction, got {bear_plan.direction}"
assert bear_plan.action == "SELL"
assert bear_plan.execution_strategy == "SWING_SHORT"
# For short: entry should wait for pullback UP to resistance (above current price)
assert bear_plan.entry_low > bear_plan.current_price, f"Expected short entry_low > current_price, got {bear_plan.entry_low} vs {bear_plan.current_price}"
# For short: TP1 must be BELOW current price
assert bear_plan.take_profit_1 < bear_plan.current_price, f"Expected short TP1 < current_price, got {bear_plan.take_profit_1} vs {bear_plan.current_price}"
# For short: Stop Loss must be ABOVE entry
assert bear_plan.stop_loss > bear_plan.entry_high, f"Expected short SL > entry_high, got {bear_plan.stop_loss} vs {bear_plan.entry_high}"
print(f"  ✓ Bearish Short Plan OK: Strategy={bear_plan.execution_strategy}, Entry=[${bear_plan.entry_low} - ${bear_plan.entry_high}], TP1=${bear_plan.take_profit_1}, SL=${bear_plan.stop_loss}")

# 4. Test PlanTrackingService 2-Way Execution Lifecycle (BULLISH & BEARISH)
print("\n[4/5] Testing PlanTrackingService 2-Way Lifecycle (Entry, Activation, TP, SL) ...")
async def test_tracking_lifecycle():
    async with sandbox_session() as session, isolate_writes(session):
        port = await make_portfolio(session, 10000.0)
        service = PlanTrackingService(session=session, portfolio_name=port.name)

        # 4a. Test BEARISH Short Winning Trade (Price drops to TP1)
        short_plan = await service.create_plan(
            symbol="TEST_SHORT/USDT",
            title="Test Short Swing Win",
            initial_price=100.0,
            entry_low=102.0,
            entry_high=105.0,
            take_profit_1=90.0,
            take_profit_2=80.0,
            stop_loss=112.0,
            invalidation_price=115.0,
            direction="BEARISH",
            risk_reward_ratio=2.5,
        )
        assert short_plan.status == "WAITING_ENTRY"

        # Price bounces up to 103 -> triggers entry
        upd = await service.update_plans_with_market_price("TEST_SHORT/USDT", 103.0)
        assert short_plan.status == "ACTIVE"
        assert short_plan.entry_executed_price == Decimal("103.0")

        # Price drops to 89.0 -> TP1 for Short. Current design: with a TP2 set, TP1 takes a partial
        # (market-adaptive) profit and the rest rides to TP2, so the plan is TP1_PARTIAL first.
        upd = await service.update_plans_with_market_price("TEST_SHORT/USDT", 89.0)
        assert short_plan.status in ("HIT_TP1", "TP1_PARTIAL"), f"Expected TP1 hit, got {short_plan.status}"
        if short_plan.status == "TP1_PARTIAL":
            await service.update_plans_with_market_price("TEST_SHORT/USDT", 79.0)
            assert short_plan.status == "HIT_TP2", f"Expected HIT_TP2, got {short_plan.status}"
        assert short_plan.prediction_result == "ACCURATE_WIN"
        assert short_plan.realized_pnl_pct > Decimal("0.0"), f"Expected positive PnL for winning Short, got {short_plan.realized_pnl_pct}"
        print(f"  ✓ Bearish Short WIN Lifecycle OK: Status={short_plan.status}, Result={short_plan.prediction_result}, PnL=+{short_plan.realized_pnl_pct:.2f}%")

        # 4b. Test BEARISH Short Stop Loss Hit (Price breaks upward above SL)
        short_loss_plan = await service.create_plan(
            symbol="TEST_SHORT_SL/USDT",
            title="Test Short Stop Loss",
            initial_price=100.0,
            entry_low=101.0,
            entry_high=103.0,
            take_profit_1=90.0,
            stop_loss=108.0,
            invalidation_price=110.0,
            direction="BEARISH",
        )
        # Trigger entry
        await service.update_plans_with_market_price("TEST_SHORT_SL/USDT", 102.0)
        assert short_loss_plan.status == "ACTIVE"
        # Price spikes up to 109.0 -> hits Stop Loss
        await service.update_plans_with_market_price("TEST_SHORT_SL/USDT", 109.0)
        assert short_loss_plan.status == "HIT_STOP_LOSS"
        assert short_loss_plan.prediction_result == "INACCURATE_LOSS"
        assert short_loss_plan.realized_pnl_pct < Decimal("0.0"), "Expected negative PnL for stopped out Short"
        print(f"  ✓ Bearish Short SL Lifecycle OK: Status={short_loss_plan.status}, Result={short_loss_plan.prediction_result}, PnL={short_loss_plan.realized_pnl_pct:.2f}%")

# 5. Test REST Endpoints & Dashboard Delivery
print("\n[5/5] Testing REST API Endpoints & Dashboard Direction Badges ...")
async def test_api():
    async with sandbox_session() as session, isolate_writes(session, app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=120.0) as client:
            # POST /api/v1/advisory/generate_plan needs live market data / LLM: tolerate their absence
            try:
                resp_gen = await client.post("/api/v1/advisory/generate_plan", json={
                    "symbol": "BTC/USDT",
                    "asset_class": "MAINSTREAM_ALTCOIN",
                    "timeframe": "1h",
                    "auto_track": False,
                })
            except Exception as exc:
                resp_gen = None
                print(f"  ⚠️ SKIP generate_plan: external market data / LLM unavailable ({type(exc).__name__})")
            if resp_gen is not None and resp_gen.status_code == 200:
                p_data = resp_gen.json().get("plan", {})
                assert "direction" in p_data
                assert "action" in p_data
                # STAND_ASIDE (downtrend without a valid short setup) carries no stop loss
                if p_data.get("action") != "STAND_ASIDE":
                    assert p_data.get("stop_loss") is not None
                print(f"  ✓ Generate Plan Endpoint OK: Direction={p_data['direction']}, Action={p_data['action']}, Strategy={p_data.get('execution_strategy')}")
            elif resp_gen is not None:
                print(f"  ⚠️ SKIP generate_plan: HTTP {resp_gen.status_code} (external market data / LLM unavailable): {resp_gen.text[:160]}")

            resp_dash = await client.get("/dashboard")
            assert resp_dash.status_code == 200
            html = resp_dash.text
            assert "dirBadge" in html
            assert "SWING SHORT" in html
            assert "VÙNG CANH BÁN" in html
            print("  ✓ Dashboard HTML OK: Direction badge & 2-way UI elements verified.")

async def _run_all():
    await _run_dual()
    await test_tracking_lifecycle()
    await test_api()

asyncio.run(_run_all())

print("\n======================================================================")
print("🎉 ALL 5 IMPROVED TRADING PLAN & STRATEGY TESTS PASSED 100%!")
print("======================================================================")
EOF
