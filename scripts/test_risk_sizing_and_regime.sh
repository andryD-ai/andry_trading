#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Risk-Based Sizing & Market Regime (phase 2)
# Exercises:
#   1. Risk-based position size: loss at Stop Loss (incl. costs) = 0.5% equity, capped by asset weight
#   2. NEWS_DAY regime (HIGH-impact macro event): risk 0.25%, meme entries disabled
#   3. Only USD HIGH-impact events from the real calendar flag a news day; generic news / non-USD do not
#   4. Portfolio open SL risk cap (3% normal)
#   5. Same-direction cap (max 3 LONG), opposite direction still allowed
#   6. High volatility moves SL to fee-covered breakeven earlier (50% of the way to TP1)
#   7. Plan direction: short only in a downtrend with RSI 30-45; oversold / RSI>45 downtrend = stand aside;
#      SL = 2.0 ATR, TP1 = 2x SL distance
#   8. Meme ticket = min(MEME_MAX_ORDER_TICKET_USD, 0.3% NAV)
#   9. Consecutive-loss throttle halves risk
#
# Runs inside a rolled-back DB transaction (no real data is modified).
# Usage: bash scripts/test_risk_sizing_and_regime.sh   (requires local Postgres from .env)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "======================================================================"
echo "📐 RISK-BASED SIZING & MARKET REGIME TEST SUITE (phase 2)"
echo "======================================================================"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio, logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal

logging.disable(logging.WARNING)

from sqlalchemy import select
from risk_test_harness import sandbox_session, make_portfolio, make_plan, add_position, set_btc_range, reset_risk_singletons, Patches
from src.database.models import MarketIntelligenceArticle, PaperPosition
from src.modules.execution.paper_simulator import PaperTradingSimulator
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.risk.macro_sensor import MacroVolatilitySensor
from src.modules.settings.service import TradeSettingsService
from src.modules.ai.scenario_synthesizer import ScenarioSynthesizer


async def fresh(session, balance=10000.0):
    port = await make_portfolio(session, balance)
    return port, PaperTradingSimulator(session, portfolio_name=port.name), PlanTrackingService(session=session, portfolio_name=port.name)


def close_to(a, b, tol=0.6):
    return abs(float(a) - float(b)) <= tol


async def test_risk_based_size():
    async with sandbox_session() as s:
        port, sim, _ = await fresh(s)
        pos = await sim.execute_plan_entry(await make_plan(s, stop_loss=95.0), 100.0)
        expected = 50.0 / (0.05 + 0.003)  # 0.5% of 10k / (5% stop + 0.3% round-trip cost)
        assert close_to(pos.allocated_margin_usd, expected), f"expected {expected:.2f}, got {pos.allocated_margin_usd}"
        loss_at_sl = float(pos.allocated_margin_usd) * (0.05 + 0.003)
        assert close_to(loss_at_sl, 50.0, 0.1)
        pos2 = await sim.execute_plan_entry(await make_plan(s, symbol="AVAX/USDT", stop_loss=99.0, entry_low=99.5, entry_high=100.5), 100.0)
        assert close_to(pos2.allocated_margin_usd, 1500.0), f"tight stop must be capped at 15% weight, got {pos2.allocated_margin_usd}"
    print(f"✅ [1] Risk-based size: 5% stop -> ${expected:.2f} (loss at SL ≈ $50 = 0.5%), 1% stop -> capped $1500 (15% weight)")


async def test_news_day_regime():
    async with sandbox_session() as s:
        Patches.macro_headlines = ["FOMC Interest Rate Decision"]
        port, sim, _ = await fresh(s)
        pos = await sim.execute_plan_entry(await make_plan(s, stop_loss=95.0), 100.0)
        assert close_to(pos.allocated_margin_usd, 25.0 / 0.053), f"news day expects 0.25% risk, got {pos.allocated_margin_usd}"
        meme = await make_plan(s, symbol="PEPE/USDT", asset_class="MEME_COIN", execution_strategy="FAST_SNIPING",
                               entry_low=0.99, entry_high=1.01, stop_loss=0.88, take_profit_1=1.35, initial_price=1.0)
        assert await sim.execute_plan_entry(meme, 1.0) is None, "meme entries must be disabled on news day"
    print("✅ [2] NEWS_DAY: risk halved to 0.25%, meme entries disabled")


async def test_news_day_detection():
    async with sandbox_session() as s:
        now = datetime.now(timezone.utc)
        for title, cat in (
            ("RISKTEST SEC approves spot ETF", "CRYPTO_NEWS"),
            ("EUR RISKTEST CPI Flash Estimate", "FOREX_FACTORY_CALENDAR"),
            ("USD RISKTEST FOMC Statement", "FOREX_FACTORY_CALENDAR"),
        ):
            s.add(MarketIntelligenceArticle(category=cat, impact_level="HIGH", source_name="RiskTest", title=title,
                                            published_at=now, expires_at=now + timedelta(days=1)))
        await s.commit()
        headlines = await MacroVolatilitySensor.find_high_impact_macro_headlines(s, now)
        assert "USD RISKTEST FOMC Statement" in headlines
        assert "RISKTEST SEC approves spot ETF" not in headlines, "generic crypto news must not flag a news day"
        assert "EUR RISKTEST CPI Flash Estimate" not in headlines, "non-USD events must not flag a news day"
    print("✅ [3] Only USD HIGH-impact calendar events flag a news day")


async def test_portfolio_sl_cap():
    async with sandbox_session() as s:
        port, sim, _ = await fresh(s)
        await add_position(s, port, symbol="ETH/USDT", margin=1000.0, entry=100.0, stop=87.0)   # $130 risk
        await add_position(s, port, symbol="BNB/USDT", margin=1000.0, entry=100.0, stop=87.0)   # $130 risk
        blocked = await sim.execute_plan_entry(await make_plan(s, stop_loss=95.0), 100.0)        # +$47 > $300 cap
        assert blocked is None, "open SL risk 260 + 47 > 3% of 10k must block"
    print("✅ [4] Portfolio open SL risk capped at 3% of equity")


async def test_same_direction_cap():
    async with sandbox_session() as s:
        port, sim, _ = await fresh(s)
        for sym in ("ETH/USDT", "BNB/USDT", "LINK/USDT"):
            await add_position(s, port, symbol=sym, margin=100.0, entry=100.0, stop=95.0)
        assert await sim.execute_plan_entry(await make_plan(s, stop_loss=95.0), 100.0) is None, "4th LONG must be blocked"
        short = await make_plan(s, symbol="AVAX/USDT", direction="BEARISH", entry_low=99.0, entry_high=101.0, stop_loss=105.0, take_profit_1=90.0)
        assert await sim.execute_plan_entry(short, 100.0) is not None, "opposite direction must still be allowed"
    print("✅ [5] Max 3 positions in the same direction; opposite direction allowed")


async def test_volatility_breakeven():
    results = {}
    for high_vol in (False, True):
        async with sandbox_session() as s:
            port, sim, svc = await fresh(s)
            plan = await make_plan(s, stop_loss=95.0, take_profit_1=110.0)
            await svc.update_plans_with_market_price("SOL/USDT", 100.0)
            await s.refresh(plan)
            assert plan.status == "ACTIVE"
            if high_vol:
                set_btc_range(2.5)
            await svc.update_plans_with_market_price("SOL/USDT", 105.5)  # 55% of the way to TP1
            await s.refresh(plan)
            results[high_vol] = float(plan.stop_loss)
    assert results[False] == 95.0, f"normal regime should keep SL at 95 below 70% progress, got {results[False]}"
    assert close_to(results[True], 100.3, 0.001), f"high volatility should move SL to fee-covered BE 100.30, got {results[True]}"
    print(f"✅ [6] High volatility moves SL to fee-covered breakeven at 55% progress (normal: {results[False]}, volatile: {results[True]})")


def test_plan_direction():
    synth = ScenarioSynthesizer.__new__(ScenarioSynthesizer)
    def plan(regime, rsi, flows=None):
        return synth.generate_investment_plan(symbol="SOL/USDT", asset_class="MAINSTREAM_ALTCOIN", current_price=100.0,
                                              quant_features={"atr_14": 2.0, "market_regime": regime, "rsi_14": rsi}, onchain_flows=flows)
    oversold = plan("TRENDING_BEARISH", 25)
    assert oversold.action == "STAND_ASIDE", f"no short into oversold, got {oversold.action}"
    weak_rally = plan("TRENDING_BEARISH", 52)
    assert weak_rally.action == "STAND_ASIDE" and weak_rally.direction == "BEARISH", "no long against a downtrend"
    short = plan("TRENDING_BEARISH", 40)
    assert short.action == "SELL"
    mid = (short.entry_low + short.entry_high) / 2
    assert close_to(short.stop_loss - mid, 4.0, 0.01) and close_to(mid - short.take_profit_1, 8.0, 0.01), "SL 2 ATR, TP1 4 ATR"
    long_pullback = plan("TRENDING_BULLISH", 40, flows=[{"title": "Cảnh báo cá voi nạp sàn", "flow_direction": "INFLOW"}])
    assert long_pullback.action == "BUY" and long_pullback.direction == "BULLISH", "inflow alert alone must not flip to short"
    assert close_to(long_pullback.risk_reward_ratio, 2.0, 0.01)
    print("✅ [7] Short only in downtrend with RSI 30-45; oversold / weak-rally downtrend stand aside; SL 2 ATR, TP1 2R")


async def test_meme_ticket():
    async with sandbox_session() as s:
        port, sim, _ = await fresh(s)
        meme = await make_plan(s, symbol="PEPE/USDT", asset_class="MEME_COIN", execution_strategy="FAST_SNIPING",
                               entry_low=0.99, entry_high=1.01, stop_loss=0.88, take_profit_1=1.35, initial_price=1.0)
        pos = await sim.execute_plan_entry(meme, 1.0)
        assert pos is not None and close_to(pos.allocated_margin_usd, 20.0, 0.01), f"meme ticket min($20, 0.3% NAV=$30) = $20, got {pos and pos.allocated_margin_usd}"
        assert float(pos.entry_price) > 1.02, "meme entry must include 2.5% DEX slippage"
    print("✅ [8] Meme ticket = min($20, 0.3% NAV) with DEX slippage applied")


async def test_consecutive_loss_throttle():
    async with sandbox_session() as s:
        port, sim, _ = await fresh(s)
        now = datetime.now(timezone.utc)
        await add_position(s, port, symbol="ETH/USDT", status="CLOSED_SL", realized=-10.0, closed_at=now - timedelta(minutes=30))
        await add_position(s, port, symbol="BNB/USDT", status="CLOSED_SL", realized=-10.0, closed_at=now - timedelta(minutes=20))
        pos = await sim.execute_plan_entry(await make_plan(s, stop_loss=95.0), 100.0)
        equity = 10000.0 - 20.0
        assert close_to(pos.allocated_margin_usd, equity * 0.0025 / 0.053), f"2 losses in a row should halve risk, got {pos.allocated_margin_usd}"
    print("✅ [9] Two consecutive losses halve the next position's risk")


async def main():
    await test_risk_based_size()
    await test_news_day_regime()
    await test_news_day_detection()
    await test_portfolio_sl_cap()
    await test_same_direction_cap()
    await test_volatility_breakeven()
    test_plan_direction()
    await test_meme_ticket()
    await test_consecutive_loss_throttle()
    print("🎉 ALL RISK SIZING & REGIME TESTS PASSED")

asyncio.run(main())
EOF
