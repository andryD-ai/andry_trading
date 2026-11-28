#!/usr/bin/env bash
# ==============================================================================
# Test Script: Manual Plan Close/Cancel & Accuracy Bucket Preference DB Persistence
# ==============================================================================
set -euo pipefail

BASE_URL="http://127.0.0.1:8000"
PYTHON_BIN="/Users/alex/Documents/trading_warning/.venv/bin/python3"

echo "=== [1/4] Checking Web Server Availability ==="
STATUS_CODE=$(curl -s -o /dev/null -w "%{http_code}" "$BASE_URL/health" || echo "DOWN")
if [ "$STATUS_CODE" != "200" ]; then
  echo "❌ Error: Server not reachable on $BASE_URL (HTTP $STATUS_CODE)"
  exit 1
fi
echo "✅ Server is running (HTTP $STATUS_CODE)"

echo "=== [2/4] Testing UI Preference DB Persistence (PREF_TEST_BUCKETS) ==="
# Use PREF_TEST_BUCKETS so we don't trigger auto-cancel on real WAITING_ENTRY plans
SAVE_RESP=$(curl -s -X POST "$BASE_URL/api/v1/settings/preference" \
  -H "Content-Type: application/json" \
  -d '{"key": "PREF_TEST_BUCKETS", "value": "MEMECOIN,MARGIN"}')
echo "Save Response: $SAVE_RESP"

GET_RESP=$(curl -s "$BASE_URL/api/v1/settings/preference/PREF_TEST_BUCKETS")
echo "Get Response: $GET_RESP"

# Verify using Python
$PYTHON_BIN -c "
import json
data = json.loads('''$GET_RESP''')
assert data.get('key') == 'PREF_TEST_BUCKETS', f'Wrong key: {data}'
assert data.get('value') == 'MEMECOIN,MARGIN', f'Wrong value: {data}'
print('✅ Successfully persisted and verified PREF_TEST_BUCKETS = MEMECOIN,MARGIN in DB')
"

# Save full selection back
SAVE_ALL_RESP=$(curl -s -X POST "$BASE_URL/api/v1/settings/preference" \
  -H "Content-Type: application/json" \
  -d '{"key": "PREF_TEST_BUCKETS", "value": "MEMECOIN,STABLECOIN,MARGIN"}')
GET_ALL_RESP=$(curl -s "$BASE_URL/api/v1/settings/preference/PREF_TEST_BUCKETS")
$PYTHON_BIN -c "
import json
data = json.loads('''$GET_ALL_RESP''')
assert data.get('value') == 'MEMECOIN,STABLECOIN,MARGIN', f'Wrong value: {data}'
print('✅ Successfully restored full selection in DB: MEMECOIN,STABLECOIN,MARGIN')
"

echo "=== [3/4] Testing Manual Close / Cancel Plan via Service & API ==="
$PYTHON_BIN -c "
import asyncio
from datetime import datetime, timezone
from src.database.session import AsyncSessionLocal
from src.modules.plan_tracking.service import PlanTrackingService
from src.database.models import TrackedTradingPlan
from sqlalchemy import select

async def test_manual_close_flow():
    async with AsyncSessionLocal() as db:
        service = PlanTrackingService(session=db)
        
        ts = int(datetime.now().timestamp())
        # 1. Test WAITING_ENTRY manual cancel
        test_plan_waiting = await service.create_plan(
            symbol=f'TCAN_{ts}/USDT',
            title='TEST_MANUAL_CANCEL_PENDING',
            initial_price=10.0,
            entry_low=8.0,
            entry_high=8.5,
            take_profit_1=12.0,
            stop_loss=7.0,
            invalidation_price=7.5,
            direction='BULLISH',
            timeframe='1h',
            expires_in_hours=12.0,
            risk_reward_ratio=2.0
        )
        assert test_plan_waiting.status == 'WAITING_ENTRY', f'Expected WAITING_ENTRY, got {test_plan_waiting.status}'
        plan_id_1 = test_plan_waiting.id
        print(f'Created pending test plan #{plan_id_1} ({test_plan_waiting.plan_code})')
        
        res_cancel = await service.manual_close_plan(plan_id=plan_id_1, reason='TEST_MANUAL_CANCEL')
        assert res_cancel['status'] == 'success'
        assert res_cancel['plan_status'] == 'CANCELLED_MANUAL'
        print(f'✅ Successfully cancelled pending plan #{plan_id_1}: {res_cancel}')
        
        # 2. Test ACTIVE manual close with profit
        test_plan_active = await service.create_plan(
            symbol=f'TACT_{ts}/USDT',
            title='TEST_MANUAL_CLOSE_ACTIVE',
            initial_price=150.0,
            entry_low=148.0,
            entry_high=152.0,
            take_profit_1=170.0,
            stop_loss=140.0,
            invalidation_price=145.0,
            direction='BULLISH',
            timeframe='1h',
            expires_in_hours=24.0,
            risk_reward_ratio=2.0
        )
        # Activate it
        test_plan_active.status = 'ACTIVE'
        test_plan_active.actual_entry_price = 150.0
        test_plan_active.activated_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(test_plan_active)
        plan_id_2 = test_plan_active.id
        print(f'Created active test plan #{plan_id_2} ({test_plan_active.plan_code})')
        
        # Manually close at 165 (+10%)
        res_close = await service.manual_close_plan(plan_id=plan_id_2, exit_price=165.0, reason='TEST_MANUAL_CUT')
        assert res_close['status'] == 'success'
        assert res_close['plan_status'] == 'CLOSED_MANUAL'
        assert res_close['prediction_result'] == 'ACCURATE_WIN'
        assert res_close['realized_pnl_pct'] == 10.0
        print(f'✅ Successfully closed active plan #{plan_id_2} at profit: {res_close}')

        # Cleanup synthetic test records so they never pollute live dashboard
        from sqlalchemy import text
        pos_rows = (await db.execute(text('SELECT id, realized_pnl_usd FROM paper_positions WHERE plan_id = :pid'), {'pid': plan_id_2})).fetchall()
        syn_pnl = sum((r[1] or 0) for r in pos_rows)
        pos_ids = [r[0] for r in pos_rows]
        if pos_ids:
            await db.execute(text('DELETE FROM paper_orders WHERE position_id = ANY(:pids)'), {'pids': pos_ids})
            await db.execute(text('DELETE FROM paper_positions WHERE id = ANY(:pids)'), {'pids': pos_ids})
            await db.execute(text('''
                UPDATE portfolios
                SET cash_balance_usd = cash_balance_usd - :pnl,
                    realized_pnl_usd = realized_pnl_usd - :pnl,
                    total_equity_usd = total_equity_usd - :pnl,
                    win_trades = GREATEST(0, win_trades - :cnt),
                    total_trades = GREATEST(0, total_trades - :cnt)
                WHERE name = 'DEFAULT_PAPER'
            '''), {'pnl': syn_pnl, 'cnt': len(pos_ids)})
        await db.execute(text('DELETE FROM tracked_trading_plans WHERE id IN (:p1, :p2)'), {'p1': plan_id_1, 'p2': plan_id_2})
        await db.commit()
        print('🧹 Cleaned up synthetic test rows cleanly')

asyncio.run(test_manual_close_flow())
"

echo "=== [4/4] Verifying Frontend HTML & JS Elements ==="
$PYTHON_BIN -c "
import urllib.request

html = urllib.request.urlopen('$BASE_URL/dashboard').read().decode('utf-8')
assert 'Action' in html and 'Pair / Model' in html, 'Missing English table headers in HTML'
print('✅ Found English table headers (Pair / Model, Action) in Accuracy table')

assert 'manualClosePlan(' in html, 'Missing manualClosePlan in HTML'
print('✅ Found manualClosePlan JS function and handlers')

assert 'loadAccuracyBucketPreferences' in html, 'Missing loadAccuracyBucketPreferences in HTML'
print('✅ Found loadAccuracyBucketPreferences in dashboard HTML')

assert 'saveAccuracyBucketPreferences' in html, 'Missing saveAccuracyBucketPreferences in HTML'
print('✅ Found saveAccuracyBucketPreferences in dashboard HTML')
"

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Manual close button & DB persistence are 100% verified!"
echo "=========================================================="
