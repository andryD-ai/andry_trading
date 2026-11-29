#!/usr/bin/env bash
# ==============================================================================
# Test Suite: Market-Adaptive Partial TP1 -> Ride to TP2 & Trailing Stop Loss
# Location: scripts/test_dynamic_tp_and_trailing.sh
# Invocation: bash scripts/test_dynamic_tp_and_trailing.sh
# ==============================================================================
set -eo pipefail

echo "================================================================="
echo "  TEST SUITE: DYNAMIC MARKET-ADAPTIVE TP1 & TRAILING SL TO TP2"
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
from sqlalchemy import select, text
from risk_test_harness import sandbox_session, make_portfolio, isolate_writes
from src.database.models import PaperPosition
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
            print("--- [1/4] Testing Strong Trend at TP1 -> Close 25%, Trail SL & Ride 75% to TP2 ---")
            p1 = await service.create_plan(
                symbol="TESTTP1/USDT", title="Strong Trend Ride TP2", initial_price=100.0,
                entry_low=98.0, entry_high=102.0, take_profit_1=110.0, take_profit_2=125.0,
                stop_loss=92.0, invalidation_price=90.0, direction="BULLISH", allocation_pct=10.0,
            )
            created_ids.append(p1.id)
            await service.update_plans_with_market_price("TESTTP1/USDT", 100.0, trend_regime="TRENDING_BULLISH", rsi_14=55.0)
            assert p1.status == "ACTIVE"

            pos_before = (await session.execute(select(PaperPosition).where(PaperPosition.plan_id == p1.id))).scalars().first()
            orig_qty = float(pos_before.quantity)

            # Hit TP1 (110.0) in strong TRENDING_BULLISH (RSI 64) -> should close only 25%, keep 75% riding
            await service.update_plans_with_market_price("TESTTP1/USDT", 110.0, trend_regime="TRENDING_BULLISH", rsi_14=64.0)
            assert p1.status == "TP1_PARTIAL", f"Expected TP1_PARTIAL, got {p1.status}"
            assert float(p1.stop_loss) > 100.0, f"Expected trailing SL locked above entry (100.0), got {p1.stop_loss}"

            await session.refresh(pos_before)
            assert abs(float(pos_before.quantity) - orig_qty * 0.75) < 0.001, f"Expected 75% remaining qty, got {pos_before.quantity}"
            assert pos_before.status == "OPEN"

            # Now price climbs to 118.0 (past 50% between TP1 and TP2) -> SL trails up to TP1 (110.0)
            await service.update_plans_with_market_price("TESTTP1/USDT", 118.0, trend_regime="TRENDING_BULLISH", rsi_14=68.0)
            assert float(p1.stop_loss) == 110.0, f"Expected SL trailed to TP1 (110.0), got {p1.stop_loss}"

            # Now price hits TP2 (125.0) -> closes remaining 75%
            await service.update_plans_with_market_price("TESTTP1/USDT", 125.0, trend_regime="TRENDING_BULLISH", rsi_14=72.0)
            assert p1.status == "HIT_TP2"
            await session.refresh(pos_before)
            assert pos_before.status == "CLOSED_TP"
            assert float(pos_before.realized_pnl_usd) > 0
            print(f"✅ [1/4] Strong trend 25% TP1 -> Trail SL -> 75% TP2 (+${float(pos_before.realized_pnl_usd):.2f}): PASS")

            print("--- [2/4] Testing Neutral/Ranging Market at TP1 -> Close 70%, Ride 30% -> Trend Reversal Trailing Exit ---")
            p2 = await service.create_plan(
                symbol="TESTTP2/USDT", title="Neutral TP1 Trailing Exit", initial_price=100.0,
                entry_low=98.0, entry_high=102.0, take_profit_1=110.0, take_profit_2=125.0,
                stop_loss=92.0, invalidation_price=90.0, direction="BULLISH", allocation_pct=10.0,
            )
            created_ids.append(p2.id)
            await service.update_plans_with_market_price("TESTTP2/USDT", 100.0, trend_regime="RANGING_ACCUMULATION", rsi_14=52.0)
            pos2 = (await session.execute(select(PaperPosition).where(PaperPosition.plan_id == p2.id))).scalars().first()
            margin_before = float(pos2.allocated_margin_usd)
            await service.update_plans_with_market_price("TESTTP2/USDT", 110.0, trend_regime="RANGING_ACCUMULATION", rsi_14=60.0)
            assert p2.status == "TP1_PARTIAL"

            await session.refresh(pos2)
            # Neutral closes 70%, leaves 30%. Size is risk-based now (not allocation_pct), so compare
            # against the opened margin instead of a fixed $30.
            assert abs(float(pos2.allocated_margin_usd) - margin_before * 0.30) < 0.01 * margin_before, f"Expected 30% remaining margin, got {pos2.allocated_margin_usd} of {margin_before}"

            # Trend reverses at 107.0 while riding 30% -> exits remaining with profit (HIT_TP1_TRAILING)
            await service.update_plans_with_market_price("TESTTP2/USDT", 107.0, trend_regime="TRENDING_BEARISH", rsi_14=38.0)
            assert p2.status == "HIT_TP1_TRAILING", f"Expected HIT_TP1_TRAILING, got {p2.status}"
            assert p2.prediction_result == "ACCURATE_WIN"
            print("✅ [2/4] Neutral 70% TP1 -> 30% trailing exit on reversal: PASS")

            print("--- [3/4] Testing Overheated/Weak Market at TP1 (RSI > 78) -> Close 100% Immediately ---")
            p3 = await service.create_plan(
                symbol="TESTTP3/USDT", title="Overheated 100% TP1", initial_price=100.0,
                entry_low=98.0, entry_high=102.0, take_profit_1=110.0, take_profit_2=125.0,
                stop_loss=92.0, invalidation_price=90.0, direction="BULLISH", allocation_pct=10.0,
            )
            created_ids.append(p3.id)
            await service.update_plans_with_market_price("TESTTP3/USDT", 100.0, trend_regime="TRENDING_BULLISH", rsi_14=55.0)
            await service.update_plans_with_market_price("TESTTP3/USDT", 110.0, trend_regime="TRENDING_BULLISH", rsi_14=81.0)
            assert p3.status == "HIT_TP1", f"Expected full 100% close HIT_TP1 on RSI > 78, got {p3.status}"
            print("✅ [3/4] Overheated RSI > 78 -> 100% close at TP1: PASS")

            print("--- [4/4] Testing Bearish Short Dynamic TP1 -> Trail SL -> TP2 ---")
            p4 = await service.create_plan(
                symbol="TESTTP4/USDT", title="Bearish Short Ride TP2", initial_price=100.0,
                entry_low=99.0, entry_high=101.0, take_profit_1=90.0, take_profit_2=80.0,
                stop_loss=108.0, invalidation_price=110.0, direction="BEARISH", allocation_pct=10.0,
            )
            created_ids.append(p4.id)
            await service.update_plans_with_market_price("TESTTP4/USDT", 100.0, trend_regime="TRENDING_BEARISH", rsi_14=42.0)
            await service.update_plans_with_market_price("TESTTP4/USDT", 90.0, trend_regime="TRENDING_BEARISH", rsi_14=32.0)
            assert p4.status == "TP1_PARTIAL"
            assert float(p4.stop_loss) < 100.0, f"Expected Short SL trailed below entry (100.0), got {p4.stop_loss}"
            await service.update_plans_with_market_price("TESTTP4/USDT", 80.0, trend_regime="TRENDING_BEARISH", rsi_14=25.0)
            assert p4.status == "HIT_TP2"
            print("✅ [4/4] Bearish Short dynamic TP1 -> Trail SL -> TP2: PASS")

asyncio.run(run_tests())
EOF

echo "================================================================="
echo "  ALL 4 DYNAMIC MARKET-ADAPTIVE TP1 & TRAILING SL TESTS PASSED!"
echo "================================================================="
