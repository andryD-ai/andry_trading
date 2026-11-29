#!/usr/bin/env bash
# ==============================================================================
# Test Script: Capital Reservation for WAITING_ENTRY + Non-BE Active Orders
# ==============================================================================
set -euo pipefail

PYTHON_BIN="/Users/alex/Documents/trading_warning/.venv/bin/python3"

echo "=== [1/2] Testing WAITING_ENTRY Capital Reservation & Global Slot Cap ==="
$PYTHON_BIN -c "
import asyncio, logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import text
from src.database.session import AsyncSessionLocal
from src.database.models import TrackedTradingPlan
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.execution.paper_simulator import PaperTradingSimulator
from src.modules.settings.service import TradeSettingsService

logging.getLogger('sqlalchemy.engine').setLevel(logging.WARNING)

async def main():
    async with AsyncSessionLocal() as s:
        await TradeSettingsService.load_cache(s)
        svc = PlanTrackingService(s)
        sim = PaperTradingSimulator(s)
        now = datetime.now(timezone.utc)

        # Insert 6 WAITING_ENTRY plans in STABLECOIN (hits MAX_OPEN_POSITIONS_NORMAL = 6)
        created_ids = []
        for i in range(6):
            p = TrackedTradingPlan(
                plan_code=f'TEST-WAIT-{i}',
                symbol=f'COIN{i}/USDT',
                title=f'Test Wait {i}',
                direction='BULLISH',
                timeframe='1h',
                initial_price=Decimal('100.0'),
                entry_low=Decimal('98.0'),
                entry_high=Decimal('99.0'),
                take_profit_1=Decimal('106.0'),
                stop_loss=Decimal('95.0'),
                invalidation_price=Decimal('94.0'),
                risk_reward_ratio=Decimal('2.0'),
                expires_at=now + timedelta(hours=12),
                status='WAITING_ENTRY',
                asset_class='MAINSTREAM_ALTCOIN',
                execution_strategy='SWING_TRADE',
                allocation_pct=Decimal('10.0'),
            )
            s.add(p)
            await s.flush()
            created_ids.append(p.id)
        await s.commit()

        # Verify get_portfolio_summary counts WAITING_ENTRY in used_margin_usd
        summary = await sim.get_portfolio_summary()
        stable_b = summary['buckets']['STABLECOIN']
        assert stable_b['pending_margin_usd'] > 0, f'Expected pending_margin_usd > 0, got {stable_b}'
        assert stable_b['used_margin_usd'] >= stable_b['pending_margin_usd'], f'Expected used_margin_usd >= pending_margin_usd, got {stable_b}'
        assert stable_b['waiting_orders_count'] >= 6, f'Expected waiting_orders_count >= 6, got {stable_b}'
        print(f'✅ Portfolio summary counts WAITING_ENTRY: pending={stable_b[\"pending_margin_usd\"]} USD, used={stable_b[\"used_margin_usd\"]} USD')

        # A 7th low-score plan must be blocked by global slot/capital cap
        allowed_low, _ = await svc.evaluate_capital_and_replace_if_needed(
            symbol='COIN_EXTRA/USDT',
            direction='BULLISH',
            asset_class='MAINSTREAM_ALTCOIN',
            execution_strategy='SWING_TRADE',
            allocation_pct=10.0,
            initial_price=100.0,
            entry_low=98.0,
            entry_high=99.0,
            stop_loss=85.0,
            risk_reward_ratio=1.5,
            take_profit_1=105.0,
        )
        assert allowed_low is False, 'Expected 7th low-score WAITING_ENTRY plan to be blocked!'
        print('✅ Global slot & capital reservation blocked 7th WAITING_ENTRY plan')

        # Cleanup test plans
        await s.execute(text('DELETE FROM tracked_trading_plans WHERE id = ANY(:ids)'), {'ids': created_ids})
        await s.commit()

asyncio.run(main())
"

echo "=== [2/2] Verifying No Test Rows Remain & Portfolio Initialized at \$1,500.00 ==="
$PYTHON_BIN -c "
import asyncio, logging
from sqlalchemy import text
from src.database.session import AsyncSessionLocal
logging.getLogger('sqlalchemy.engine').setLevel(logging.WARNING)
async def main():
    async with AsyncSessionLocal() as s:
        p = (await s.execute(text(\"SELECT initial_balance_usd, cash_balance_usd, realized_pnl_usd FROM portfolios WHERE name='DEFAULT_PAPER'\"))).fetchone()
        assert p and float(p.initial_balance_usd) == 1500.0
        cnt_test = (await s.execute(text(\"SELECT COUNT(*) FROM tracked_trading_plans WHERE plan_code LIKE 'TEST-WAIT-%'\"))).scalar()
        assert cnt_test == 0, f'Expected 0 TEST-WAIT rows, got {cnt_test}'
        print(f'✅ Verified clean state: initial=\${float(p.initial_balance_usd):.2f}, cash=\${float(p.cash_balance_usd):.2f}, 0 test rows')
asyncio.run(main())
"

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Waiting & Risk Capital Reservation!"
echo "=========================================================="
