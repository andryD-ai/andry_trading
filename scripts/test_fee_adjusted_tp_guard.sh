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

echo "=== [2/2] Checking Fee-Covered Breakeven, Near-TP Trail & DB Persistence ==="
$PYTHON_BIN -c "
import asyncio, inspect
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from sqlalchemy import text
from src.database.session import AsyncSessionLocal
from src.database.models import TrackedTradingPlan
from src.modules.plan_tracking.service import PlanTrackingService

src = inspect.getsource(PlanTrackingService.update_plans_with_market_price)
assert 'Decimal(\"1\") + be_cost' in src and 'Decimal(\"1\") - be_cost' in src, 'Missing round-trip-cost breakeven SL'
assert 'net_after_fees = pnl_pct - rt_cost' in src, 'Missing net-after-fees classification guard'
assert 'HIT_BREAKEVEN_PROFIT' in src, 'Missing HIT_BREAKEVEN_PROFIT classification'

assert PlanTrackingService._resolve_breakeven_threshold('BULLISH', 'VOLATILE', 70.0, 'MEME_COIN') == Decimal('0.70')
assert PlanTrackingService._resolve_breakeven_threshold('BULLISH', 'TRENDING', 55.0, 'MAINSTREAM_ALTCOIN') == Decimal('0.80')
assert PlanTrackingService._resolve_breakeven_threshold('BULLISH', None, None, 'MAINSTREAM_ALTCOIN') == Decimal('0.75')

async def test_trailing_sl():
    async with AsyncSessionLocal() as db:
        pts = PlanTrackingService(session=db)
        p = TrackedTradingPlan(
            plan_code='TEST-TRAIL-SL-BE',
            symbol='TESTTRAIL/USDT',
            title='Test Trail SL',
            direction='BULLISH',
            timeframe='1h',
            initial_price=Decimal('100.0'),
            entry_low=Decimal('99.0'),
            entry_high=Decimal('101.0'),
            entry_executed_price=Decimal('100.0'),
            take_profit_1=Decimal('110.0'),
            stop_loss=Decimal('95.0'),
            invalidation_price=Decimal('94.0'),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=12),
            activated_at=datetime.now(timezone.utc),
            status='ACTIVE',
            prediction_result='PENDING',
            asset_class='MAINSTREAM_ALTCOIN',
            execution_strategy='SWING_TRADE',
        )
        db.add(p)
        await db.commit()
        await db.refresh(p)
        pid = p.id
        try:
            # 1. At 60% progress (106.0) -> SL MUST stay at original 95.0 (no premature move)
            await pts.update_plans_with_market_price('TESTTRAIL/USDT', 106.0)
            await db.refresh(p)
            assert float(p.stop_loss) == 95.0, f'Expected SL to stay 95.0 at 60%, got {p.stop_loss}'
            print(f'✅ At 60% to TP1: SL kept at original {p.stop_loss} (no premature sweep)')

            # 2. At 78% progress (107.8, >75% toward TP1=110) -> SL moves to fee-covered entry 100.30
            #    (spot round-trip cost = 2 x (0.10% fee + 0.05% slippage) = 0.30%)
            await pts.update_plans_with_market_price('TESTTRAIL/USDT', 107.8)
            await db.refresh(p)
            assert float(p.stop_loss) == 100.3, f'Expected breakeven SL 100.30 at 78%, got {p.stop_loss}'
            print(f'✅ At 78% to TP1 (>75%): SL moved to fee-covered entry {p.stop_loss}')
        finally:
            await db.execute(text('DELETE FROM tracked_trading_plans WHERE id = :id'), {'id': pid})
            await db.commit()

asyncio.run(test_trailing_sl())
print('✅ Verified round-trip-cost breakeven SL (+0.30%), near-TP trailing SL & net-after-fees guard')
"

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Fee-adjusted profit guards verified!"
echo "=========================================================="
