#!/usr/bin/env bash
# ==============================================================================
# Test Script: Dashboard Bucket Checkboxes Gate Live Auto-Trading & Preserve Orders
# ==============================================================================
set -euo pipefail

PYTHON_BIN="/Users/alex/Documents/trading_warning/.venv/bin/python3"

echo "=== [1/2] Testing Bucket Trading Gatekeeper (MEMECOIN / STABLECOIN / MARGIN) ==="
$PYTHON_BIN -c "
import asyncio
from src.database.session import AsyncSessionLocal
from src.modules.settings.service import TradeSettingsService
from src.modules.execution.paper_simulator import is_bucket_trading_enabled, PaperTradingSimulator
from src.modules.plan_tracking.service import PlanTrackingService
from src.database.models import TrackedTradingPlan
from decimal import Decimal

async def test_gate():
    async with AsyncSessionLocal() as db:
        orig_val = await TradeSettingsService.get_setting(db, 'ACCURACY_FILTER_BUCKETS')
        try:
            # 1. Untick MEMECOIN -> keep only STABLECOIN,MARGIN
            await TradeSettingsService.set_setting(db, 'ACCURACY_FILTER_BUCKETS', 'STABLECOIN,MARGIN')
            assert is_bucket_trading_enabled('MEMECOIN') is False
            assert is_bucket_trading_enabled('STABLECOIN') is True
            assert is_bucket_trading_enabled('MARGIN') is True

            # PlanTrackingService capital gatekeeper must reject MEME_COIN
            pts = PlanTrackingService(session=db)
            allowed, _ = await pts.evaluate_capital_and_replace_if_needed(
                symbol='PEPE/USDT',
                direction='BULLISH',
                asset_class='MEME_COIN',
                execution_strategy='FAST_SNIPING',
                allocation_pct=5.0,
                initial_price=0.00001,
                entry_low=0.000009,
                entry_high=0.000011,
                stop_loss=0.000008,
                risk_reward_ratio=2.5,
            )
            assert allowed is False, 'Expected MEME_COIN plan to be rejected when MEMECOIN is unticked!'

            # PaperTradingSimulator must skip execution when MEMECOIN is unticked
            dummy_plan = TrackedTradingPlan(
                id=999999,
                plan_code='TEST-GATE-MEME',
                symbol='PEPE/USDT',
                title='Test',
                direction='BULLISH',
                timeframe='1h',
                initial_price=Decimal('0.00001'),
                entry_low=Decimal('0.000009'),
                entry_high=Decimal('0.000011'),
                take_profit_1=Decimal('0.000015'),
                stop_loss=Decimal('0.000008'),
                invalidation_price=Decimal('0.000008'),
                asset_class='MEME_COIN',
                execution_strategy='FAST_SNIPING',
                allocation_pct=Decimal('5.0'),
            )
            sim = PaperTradingSimulator(db)
            res = await sim.execute_plan_entry(dummy_plan, 0.00001)
            assert res is None, 'Expected PaperTradingSimulator.execute_plan_entry to return None when MEMECOIN is unticked!'

            # 2. Untick ALL 3 -> all disabled
            await TradeSettingsService.set_setting(db, 'ACCURACY_FILTER_BUCKETS', '')
            assert is_bucket_trading_enabled('MEMECOIN') is False
            assert is_bucket_trading_enabled('STABLECOIN') is False
            assert is_bucket_trading_enabled('MARGIN') is False

            # 3. Verify POST /api/v1/settings/preference auto-cancels WAITING_ENTRY plans of disabled bucket
            import urllib.request, json
            from datetime import datetime, timezone, timedelta
            from sqlalchemy import text
            test_wait = TrackedTradingPlan(
                plan_code='TEST-WAIT-CANCEL-MEME',
                symbol='TESTWAITMEME/USDT',
                title='Test Wait Cancel',
                direction='BULLISH',
                timeframe='1h',
                initial_price=Decimal('0.00001'),
                entry_low=Decimal('0.000009'),
                entry_high=Decimal('0.000011'),
                take_profit_1=Decimal('0.000015'),
                stop_loss=Decimal('0.000008'),
                invalidation_price=Decimal('0.000008'),
                expires_at=datetime.now(timezone.utc) + timedelta(hours=12),
                status='WAITING_ENTRY',
                prediction_result='PENDING',
                asset_class='MEME_COIN',
                execution_strategy='FAST_SNIPING',
                allocation_pct=Decimal('5.0'),
            )
            db.add(test_wait)
            await db.commit()
            await db.refresh(test_wait)
            tw_id = test_wait.id
            try:
                req = urllib.request.Request(
                    'http://127.0.0.1:8000/api/v1/settings/preference',
                    data=json.dumps({'key': 'ACCURACY_FILTER_BUCKETS', 'value': 'STABLECOIN,MARGIN'}).encode('utf-8'),
                    headers={'Content-Type': 'application/json'},
                    method='POST',
                )
                resp = json.loads(urllib.request.urlopen(req).read().decode('utf-8'))
                assert resp.get('cancelled_waiting_count', 0) >= 1, f'Expected cancelled_waiting_count >= 1, got {resp}'
                db.expire_all()
                reloaded = (await db.execute(text('SELECT status FROM tracked_trading_plans WHERE id = :id'), {'id': tw_id})).scalar()
                assert reloaded == 'CANCELLED_MANUAL', f'Expected CANCELLED_MANUAL, got {reloaded}'
                print(f'✅ Verified disabling MEMECOIN auto-cancelled WAITING_ENTRY plan #{tw_id}')
            finally:
                await db.execute(text('DELETE FROM tracked_trading_plans WHERE id = :id'), {'id': tw_id})
                await db.commit()

            print('✅ Verified bucket trading gatekeeper blocks disabled buckets at both plan & execution layers')
        finally:
            # Restore original setting untouched
            if orig_val is not None:
                await TradeSettingsService.set_setting(db, 'ACCURACY_FILTER_BUCKETS', orig_val)
            print(f'🔄 Restored ACCURACY_FILTER_BUCKETS={orig_val!r}')

asyncio.run(test_gate())
"

echo "=== [2/2] Checking UI Label & Empty-String Persistence Fix ==="
$PYTHON_BIN -c "
import urllib.request
html = urllib.request.urlopen('http://127.0.0.1:8000/dashboard').read().decode('utf-8')
assert 'BẬT/TẮT TRADE' in html, 'Missing updated toggle label in /dashboard'
assert 'data.value !== null && data.value !== undefined' in html, 'Missing empty-string safe preference loader'
print('✅ Dashboard UI toggle label & empty-string persistence verified')
"

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Dashboard checkboxes now control real trading!"
echo "=========================================================="
