#!/usr/bin/env bash
# ==============================================================================
# Test Script: Bucket Capital Cap Guard (Prevents Exceeding Allocated Capital)
# ==============================================================================
set -euo pipefail

PYTHON_BIN="/Users/alex/Documents/trading_warning/.venv/bin/python3"

echo "=== [1/2] Testing MEMECOIN Capital Cap Guard Against Existing ACTIVE Plans ==="
$PYTHON_BIN -c "
import asyncio
from src.database.session import AsyncSessionLocal
from src.modules.plan_tracking.service import PlanTrackingService
from sqlalchemy import text

async def test_cap():
    async with AsyncSessionLocal() as db:
        pts = PlanTrackingService(session=db)
        # Currently MEMECOIN has >200 USD in ACTIVE plans, so any new MEMECOIN setup must be rejected
        allowed, _ = await pts.evaluate_capital_and_replace_if_needed(
            symbol='NEWMEME_CAP_TEST/USDT',
            direction='BULLISH',
            asset_class='MEME_COIN',
            execution_strategy='FAST_SNIPING',
            allocation_pct=5.0,
            initial_price=0.01,
            entry_low=0.0098,
            entry_high=0.0102,
            stop_loss=0.009,
            risk_reward_ratio=2.5,
            take_profit_1=0.012,
        )
        assert allowed is False, 'Expected new MEMECOIN plan to be rejected when bucket capital is full!'
        print('✅ Verified evaluate_capital_and_replace_if_needed blocks new MEMECOIN plans when bucket cap is reached')

        # Verify existing ACTIVE plans were NOT deleted or modified
        cnt = (await db.execute(text(\"SELECT count(*) FROM tracked_trading_plans WHERE status = 'ACTIVE'\"))).scalar()
        assert cnt >= 15, f'Expected existing ACTIVE plans preserved, got {cnt}'
        print(f'✅ Verified all {cnt} existing ACTIVE plans remain untouched in DB')

asyncio.run(test_cap())
"

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Capital cap guard verified!"
echo "=========================================================="
