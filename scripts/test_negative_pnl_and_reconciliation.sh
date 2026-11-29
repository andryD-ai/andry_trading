#!/usr/bin/env bash
# =================================================================
# Test Suite: Negative PnL Accounting & Portfolio Reconciliation
# Verifies:
# 1. Closed trades with loss (e.g. meme -10% stop loss) are counted as negative PnL.
# 2. Per-bucket metrics (MEMECOIN) show negative realized PnL and increment loss_trades.
# 3. Overall portfolio totals (combined net profit, ROI, loss_trades) reflect negative PnL.
# 4. Auto-reconciliation ensures closed plans in TrackedTradingPlan are never omitted from profile.
# 5. Runs inside a rolled-back DB transaction (scripts/risk_test_harness.py): no real data is modified.
# =================================================================
set -eo pipefail

echo "================================================================="
echo "  TEST SUITE: NEGATIVE PNL ACCOUNTING & PORTFOLIO RECONCILIATION"
echo "================================================================="

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

export PYTHONPATH="$ROOT_DIR:$ROOT_DIR/scripts"
PYTHON_BIN="$ROOT_DIR/.venv/bin/python"

if [ ! -f "$PYTHON_BIN" ]; then
    PYTHON_BIN="python3"
fi

$PYTHON_BIN -c "
import asyncio, logging
logging.disable(logging.WARNING)
from decimal import Decimal
from datetime import datetime, timezone
from sqlalchemy import select, delete

from risk_test_harness import sandbox_session, make_portfolio, isolate_writes
from src.database.models import TrackedTradingPlan, PaperPosition, Portfolio, PaperOrder
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.execution.paper_simulator import PaperTradingSimulator

async def run_tests():
    # Rolled-back sandbox transaction: no real portfolio / plan rows are written.
    async with sandbox_session() as session, isolate_writes(session):
        print('--- [1/3] Testing Isolated Portfolio Setup with Negative Meme SL Trade ---')
        port = await make_portfolio(session, 1000.0)
        # Reconciliation only runs for DEFAULT_PAPER or portfolios whose name contains SANDBOX
        port.name = port.name + '_SANDBOX'
        await session.commit()
        test_port_name = port.name
        sim = PaperTradingSimulator(session, portfolio_name=test_port_name)
        # Sandbox defaults give each bucket \$100k; use a realistic meme bucket so the bucket ROI is visibly negative
        from src.modules.settings.service import TradeSettingsService
        TradeSettingsService._cache['CAPITAL_MEMECOIN_USD'] = 500.0

        # Create a test meme plan with -10% SL
        plan_service = PlanTrackingService(session, portfolio_name=test_port_name)
        meme_plan = await plan_service.create_plan(
            symbol='NEGTEST/USDT',
            title='Test Meme Loss -10%',
            initial_price=1.00,
            entry_low=0.98,
            entry_high=1.02,
            take_profit_1=1.50,
            stop_loss=0.90,  # -10% drop
            invalidation_price=0.88,
            direction='BULLISH',
            execution_strategy='FAST_SNIPING',
            asset_class='MEME_COIN',
            expires_in_hours=24.0,
        )

        # Simulate Entry
        entry_price = 1.00
        meme_plan.status = 'ACTIVE'
        meme_plan.activated_at = datetime.now(timezone.utc)
        pos = await sim.execute_plan_entry(meme_plan, entry_price)
        assert pos is not None, 'Expected paper position to open'
        assert pos.capital_bucket == 'MEMECOIN', f'Expected MEMECOIN bucket, got {pos.capital_bucket}'
        print(f'  ✓ Meme position opened: margin=\${pos.allocated_margin_usd}, bucket={pos.capital_bucket}')

        # Simulate Stop Loss hit at 0.90 (-10%)
        exit_price = 0.90
        closed_pos = await sim.close_position_by_plan(meme_plan.id, exit_price, reason='STOP_LOSS')
        assert closed_pos is not None, 'Expected position to close'
        assert closed_pos.status == 'CLOSED_SL', f'Expected status CLOSED_SL, got {closed_pos.status}'
        assert float(closed_pos.realized_pnl_usd) < 0.0, f'Expected negative realized PnL, got {closed_pos.realized_pnl_usd}'
        print(f'  ✓ Meme position closed at SL: realized_pnl=\${float(closed_pos.realized_pnl_usd):.4f}')

        print('--- [2/3] Verifying Portfolio Summary Reflects Negative PnL & Loss Counts ---')
        summary = await sim.get_portfolio_summary()
        assert summary['realized_pnl_usd'] < 0.0, f'Expected portfolio realized PnL < 0, got {summary[\"realized_pnl_usd\"]}'
        assert summary['loss_trades'] == 1, f'Expected 1 loss trade, got {summary[\"loss_trades\"]}'
        assert summary['win_trades'] == 0, f'Expected 0 win trades, got {summary[\"win_trades\"]}'
        assert summary['total_equity_usd'] < 1000.0, f'Expected total equity < 1000, got {summary[\"total_equity_usd\"]}'

        meme_bkt = summary['buckets']['MEMECOIN']
        assert meme_bkt['loss_trades'] == 1, f'Expected 1 loss trade in MEMECOIN bucket, got {meme_bkt[\"loss_trades\"]}'
        assert meme_bkt['realized_pnl_usd'] < 0.0, f'Expected negative realized PnL in MEMECOIN bucket, got {meme_bkt[\"realized_pnl_usd\"]}'
        assert meme_bkt['net_profit_usd'] < 0.0, f'Expected negative net profit in MEMECOIN bucket, got {meme_bkt[\"net_profit_usd\"]}'
        assert meme_bkt['roi_pct'] < 0.0, f'Expected negative ROI in MEMECOIN bucket, got {meme_bkt[\"roi_pct\"]}'
        print(f'  ✓ MEMECOIN bucket accurately shows negative profit: \${meme_bkt[\"net_profit_usd\"]:.4f} (ROI: {meme_bkt[\"roi_pct\"]}%, {meme_bkt[\"win_trades\"]}W/{meme_bkt[\"loss_trades\"]}L)')

        print('--- [3/3] Verifying Auto-Reconciliation From TrackedTradingPlan ---')
        # Simulate edge case where a position record is removed but TrackedTradingPlan exists
        await session.execute(delete(PaperPosition).where(PaperPosition.portfolio_id == port.id))
        await session.commit()
        # Mark plan as HIT_STOP_LOSS with -10% PnL
        meme_plan.status = 'HIT_STOP_LOSS'
        meme_plan.realized_pnl_pct = Decimal('-10.0000')
        meme_plan.closed_at = datetime.now(timezone.utc)
        await session.commit()

        # Re-fetch summary — auto-reconciliation should reconstruct the missing closed position
        rec_summary = await sim.get_portfolio_summary()
        assert rec_summary['realized_pnl_usd'] < 0.0, 'Reconciliation failed to record negative PnL'
        assert rec_summary['loss_trades'] >= 1, 'Reconciliation failed to record loss trade'
        assert rec_summary['buckets']['MEMECOIN']['loss_trades'] >= 1, 'Reconciliation failed for MEMECOIN bucket'
        print('  ✓ Auto-reconciliation successfully recovered closed trade into portfolio without data loss')

        # No cleanup needed: the sandbox transaction is rolled back.

    print('\n🎉 ALL NEGATIVE PNL ACCOUNTING & RECONCILIATION TESTS PASSED 100%!')

asyncio.run(run_tests())
"
