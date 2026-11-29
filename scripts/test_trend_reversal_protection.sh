#!/usr/bin/env bash
# ==============================================================================
# Test Suite: Trend Reversal Early Exit, Pending Order Cancellation & Breakeven Lock
# Location: scripts/test_trend_reversal_protection.sh
# Invocation: bash scripts/test_trend_reversal_protection.sh
# ==============================================================================
set -eo pipefail

echo "================================================================="
echo "  TEST SUITE: TREND REVERSAL PROTECTION & BREAKEVEN LOCK"
echo "================================================================="

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

export PYTHONPATH="$ROOT_DIR:$ROOT_DIR/scripts"
PYTHON_BIN="$ROOT_DIR/.venv/bin/python"
if [ ! -f "$PYTHON_BIN" ]; then
    PYTHON_BIN="python3"
fi

"$PYTHON_BIN" - << 'EOF'
import asyncio, logging
logging.disable(logging.WARNING)
from sqlalchemy import text
from risk_test_harness import sandbox_session, make_portfolio, isolate_writes
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.execution.paper_simulator import PaperTradingSimulator
from src.modules.settings.service import TradeSettingsService

async def run_tests():
    # Rolled-back sandbox transaction with its own portfolio: DEFAULT_PAPER and real plans are never touched.
    async with sandbox_session() as session, isolate_writes(session):
        port = await make_portfolio(session, 1500.0)
        service = PlanTrackingService(session=session, portfolio_name=port.name)
        sim = PaperTradingSimulator(session, portfolio_name=port.name)
        created_ids = []

        if True:
            print("--- [1/4] Testing WAITING_ENTRY cancellation when trend reverses ---")
            p1 = await service.create_plan(
                symbol="TESTREV1/USDT",
                title="Test Long Pending Reversal",
                initial_price=102.0,
                entry_low=95.0,
                entry_high=100.0,
                take_profit_1=120.0,
                stop_loss=90.0,
                invalidation_price=85.0,
                direction="BULLISH",
                allocation_pct=5.0,
            )
            created_ids.append(p1.id)
            updated1 = await service.update_plans_with_market_price(
                "TESTREV1/USDT", 98.0, trend_regime="TRENDING_BEARISH", rsi_14=32.0
            )
            assert len(updated1) == 1
            assert updated1[0].status == "CANCELLED_TREND_REVERSAL", f"Expected CANCELLED_TREND_REVERSAL, got {updated1[0].status}"
            print("✅ [1/4] WAITING_ENTRY cancelled on trend reversal (not entered): PASS")

            print("--- [2/4] Testing ACTIVE early exit on trend reversal (avoiding full SL) ---")
            p2 = await service.create_plan(
                symbol="TESTREV2/USDT",
                title="Test Long Active Reversal",
                initial_price=100.0,
                entry_low=98.0,
                entry_high=102.0,
                take_profit_1=120.0,
                stop_loss=90.0,
                invalidation_price=85.0,
                direction="BULLISH",
                allocation_pct=5.0,
            )
            created_ids.append(p2.id)
            # Trigger entry at 100.0 in Bullish regime
            await service.update_plans_with_market_price("TESTREV2/USDT", 100.0, trend_regime="TRENDING_BULLISH", rsi_14=56.0)
            assert p2.status == "ACTIVE"

            # Now trend reverses to TRENDING_BEARISH at 97.0 (still above SL 90.0)
            await service.update_plans_with_market_price("TESTREV2/USDT", 97.0, trend_regime="TRENDING_BEARISH", rsi_14=35.0)
            assert p2.status == "EARLY_EXIT_REVERSAL", f"Expected EARLY_EXIT_REVERSAL, got {p2.status}"
            assert float(p2.realized_pnl_pct) > -5.0, f"Expected early exit loss smaller than -10% SL, got {p2.realized_pnl_pct}"
            print(f"✅ [2/4] ACTIVE early exit on trend reversal ({float(p2.realized_pnl_pct):.2f}% vs -10% SL): PASS")

            print("--- [3/4] Testing fee-covered Breakeven Lock at 70-80% progress to TP1 ---")
            p3 = await service.create_plan(
                symbol="TESTREV3/USDT",
                title="Test Breakeven Lock",
                initial_price=100.0,
                entry_low=98.0,
                entry_high=102.0,
                take_profit_1=120.0,
                stop_loss=90.0,
                invalidation_price=85.0,
                direction="BULLISH",
                allocation_pct=5.0,
            )
            created_ids.append(p3.id)
            await service.update_plans_with_market_price("TESTREV3/USDT", 100.0, trend_regime="TRENDING_BULLISH", rsi_14=55.0)
            assert p3.status == "ACTIVE"
            # Current design: the breakeven threshold is 70-80% of the way to TP1 (80% in a clean trend) and the
            # SL moves to a fee-covered breakeven entry*(1+0.30%), not the raw entry. 112 (60%) must not move it yet.
            await service.update_plans_with_market_price("TESTREV3/USDT", 112.0, trend_regime="TRENDING_BULLISH", rsi_14=62.0)
            assert float(p3.stop_loss) == 90.0, f"SL must not move at 60% progress, got {p3.stop_loss}"
            # Price moves to 117.0 (85% of 100 -> 120)
            await service.update_plans_with_market_price("TESTREV3/USDT", 117.0, trend_regime="TRENDING_BULLISH", rsi_14=62.0)
            entry3 = float(p3.entry_executed_price or 100.0)
            expected_be = entry3 * 1.003
            assert abs(float(p3.stop_loss) - expected_be) < 1e-6, f"Expected SL moved to fee-covered breakeven {expected_be}, got {p3.stop_loss}"
            print(f"✅ [3/4] Fee-covered breakeven SL lock ({float(p3.stop_loss):.4f}) at >= 80% TP1 progress: PASS")

            print("--- [4/4] Testing BEARISH Short WAITING_ENTRY cancelled on Bullish reversal ---")
            p4 = await service.create_plan(
                symbol="TESTREV4/USDT",
                title="Test Bearish Pending Reversal",
                initial_price=100.0,
                entry_low=101.0,
                entry_high=103.0,
                take_profit_1=85.0,
                stop_loss=110.0,
                invalidation_price=112.0,
                direction="BEARISH",
                allocation_pct=5.0,
            )
            created_ids.append(p4.id)
            await service.update_plans_with_market_price("TESTREV4/USDT", 102.0, trend_regime="TRENDING_BULLISH", rsi_14=68.0)
            assert p4.status == "CANCELLED_TREND_REVERSAL", f"Expected CANCELLED_TREND_REVERSAL, got {p4.status}"
            print("✅ [4/4] Bearish Short pending order cancelled on Bullish reversal: PASS")

asyncio.run(run_tests())
EOF

echo "================================================================="
echo "  ALL 4 TREND REVERSAL PROTECTION TESTS PASSED 100%!"
echo "================================================================="
