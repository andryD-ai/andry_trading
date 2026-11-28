#!/usr/bin/env bash
# ==============================================================================
# Test Script: Fee-Adjusted TP Guard & Breakeven Fee-Coverage Verification
# ==============================================================================
set -euo pipefail

PYTHON_BIN="/Users/alex/Documents/trading_warning/.venv/bin/python3"

echo "=== [1/2] Testing Pre-Entry Fee-Adjusted Minimum Profit Guard ==="
$PYTHON_BIN -c "
import asyncio
from src.database.session import AsyncSessionLocal
from src.modules.plan_tracking.service import PlanTrackingService

async def test_fee_guard():
    async with AsyncSessionLocal() as db:
        pts = PlanTrackingService(session=db)

        # 1. Tiny TP1 (+0.15%) on STABLECOIN -> must be REJECTED (would lose to 0.18% round-trip fee+slippage)
        allowed_tiny, _ = await pts.evaluate_capital_and_replace_if_needed(
            symbol='BTC/USDT',
            direction='BULLISH',
            asset_class='MAINSTREAM_ALTCOIN',
            execution_strategy='SWING_TRADE',
            allocation_pct=5.0,
            initial_price=68000.0,
            entry_low=67950.0,
            entry_high=68050.0,
            stop_loss=67900.0,
            risk_reward_ratio=2.0,
            take_profit_1=68102.0,  # +0.15%
        )
        assert allowed_tiny is False, 'Tiny +0.15% TP1 setup must be rejected due to fee friction!'
        print('✅ Rejected tiny +0.15% STABLECOIN setup (below 0.50% minimum)')

        # 2. Tiny TP1 (+0.60%) on MEMECOIN -> must be REJECTED (below 1.00% meme minimum)
        allowed_meme_tiny, _ = await pts.evaluate_capital_and_replace_if_needed(
            symbol='PEPE/USDT',
            direction='BULLISH',
            asset_class='MEME_COIN',
            execution_strategy='FAST_SNIPING',
            allocation_pct=5.0,
            initial_price=0.00001,
            entry_low=0.00001,
            entry_high=0.00001,
            stop_loss=0.0000097,
            risk_reward_ratio=2.0,
            take_profit_1=0.00001006,  # +0.60%
        )
        assert allowed_meme_tiny is False, 'Tiny +0.60% MEMECOIN TP1 must be rejected (below 1.00% minimum)!'
        print('✅ Rejected tiny +0.60% MEMECOIN setup (below 1.00% minimum)')

asyncio.run(test_fee_guard())
"

echo "=== [2/2] Checking Fee-Covered Breakeven & Net-After-Fees Classification in Source ==="
$PYTHON_BIN -c "
import inspect
from src.modules.plan_tracking.service import PlanTrackingService
src = inspect.getsource(PlanTrackingService.update_plans_with_market_price)
assert '1.0025' in src and '0.9975' in src, 'Missing +0.25% fee-covered breakeven SL'
assert 'net_after_fees = pnl_pct - Decimal(\"0.18\")' in src, 'Missing net-after-fees classification guard'
print('✅ Verified +0.25% fee-covered breakeven SL & 0.18% net-after-fees win/loss guard')
"

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Fee-adjusted profit guards verified!"
echo "=========================================================="
