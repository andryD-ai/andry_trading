#!/usr/bin/env bash
# ==============================================================================
# Test Script: Dashboard Bucket Checkboxes Gate Live Auto-Trading & Preserve Orders
#
# Runs fully in-process (FastAPI app via httpx ASGITransport, no external server needed)
# inside a rolled-back DB transaction (scripts/risk_test_harness.py): no real data or setting
# (ACCURACY_FILTER_BUCKETS included) is modified.
# Usage: bash scripts/test_dashboard_bucket_trading_toggle.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

"$PYTHON_BIN" - <<'EOF'
import asyncio, logging
from datetime import datetime, timezone, timedelta
from decimal import Decimal

logging.disable(logging.WARNING)

import httpx
from sqlalchemy import text
from risk_test_harness import sandbox_session, make_portfolio, isolate_writes
from src.main import app
from src.database.models import TrackedTradingPlan
from src.modules.settings.service import TradeSettingsService
from src.modules.execution.paper_simulator import is_bucket_trading_enabled, PaperTradingSimulator
from src.modules.plan_tracking.service import PlanTrackingService


async def main():
    async with sandbox_session() as db, isolate_writes(db, app):
        print("=== [1/2] Testing Bucket Trading Gatekeeper (MEMECOIN / STABLECOIN / MARGIN) ===")
        port = await make_portfolio(db, 10000.0)

        # 1. Untick MEMECOIN -> keep only STABLECOIN,MARGIN
        await TradeSettingsService.set_setting(db, 'ACCURACY_FILTER_BUCKETS', 'STABLECOIN,MARGIN')
        assert is_bucket_trading_enabled('MEMECOIN') is False
        assert is_bucket_trading_enabled('STABLECOIN') is True
        assert is_bucket_trading_enabled('MARGIN') is True

        # PlanTrackingService capital gatekeeper must reject MEME_COIN
        pts = PlanTrackingService(session=db, portfolio_name=port.name)
        allowed, _ = await pts.evaluate_capital_and_replace_if_needed(
            symbol='PEPE/USDT', direction='BULLISH', asset_class='MEME_COIN',
            execution_strategy='FAST_SNIPING', allocation_pct=5.0, initial_price=0.00001,
            entry_low=0.000009, entry_high=0.000011, stop_loss=0.000008, risk_reward_ratio=2.5,
        )
        assert allowed is False, 'Expected MEME_COIN plan to be rejected when MEMECOIN is unticked!'

        # PaperTradingSimulator must skip execution when MEMECOIN is unticked
        dummy_plan = TrackedTradingPlan(
            id=999999, plan_code='TEST-GATE-MEME', symbol='PEPE/USDT', title='Test',
            direction='BULLISH', timeframe='1h', initial_price=Decimal('0.00001'),
            entry_low=Decimal('0.000009'), entry_high=Decimal('0.000011'),
            take_profit_1=Decimal('0.000015'), stop_loss=Decimal('0.000008'),
            invalidation_price=Decimal('0.000008'), asset_class='MEME_COIN',
            execution_strategy='FAST_SNIPING', allocation_pct=Decimal('5.0'),
        )
        sim = PaperTradingSimulator(db, portfolio_name=port.name)
        res = await sim.execute_plan_entry(dummy_plan, 0.00001)
        assert res is None, 'Expected execute_plan_entry to return None when MEMECOIN is unticked!'

        # 2. Untick ALL 3 -> all disabled
        await TradeSettingsService.set_setting(db, 'ACCURACY_FILTER_BUCKETS', '')
        assert is_bucket_trading_enabled('MEMECOIN') is False
        assert is_bucket_trading_enabled('STABLECOIN') is False
        assert is_bucket_trading_enabled('MARGIN') is False

        # 3. POST /api/v1/settings/preference auto-cancels WAITING_ENTRY plans of the disabled bucket
        test_wait = TrackedTradingPlan(
            plan_code='TEST-WAIT-CANCEL-MEME', symbol='TESTWAITMEME/USDT', title='Test Wait Cancel',
            direction='BULLISH', timeframe='1h', initial_price=Decimal('0.00001'),
            entry_low=Decimal('0.000009'), entry_high=Decimal('0.000011'),
            take_profit_1=Decimal('0.000015'), stop_loss=Decimal('0.000008'),
            invalidation_price=Decimal('0.000008'),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=12),
            status='WAITING_ENTRY', prediction_result='PENDING', asset_class='MEME_COIN',
            execution_strategy='FAST_SNIPING', allocation_pct=Decimal('5.0'),
        )
        db.add(test_wait)
        await db.commit()
        await db.refresh(test_wait)
        tw_id = test_wait.id

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.post('/api/v1/settings/preference', json={'key': 'ACCURACY_FILTER_BUCKETS', 'value': 'STABLECOIN,MARGIN'})
            assert r.status_code == 200, r.text
            resp = r.json()
            assert resp.get('cancelled_waiting_count', 0) >= 1, f'Expected cancelled_waiting_count >= 1, got {resp}'
            db.expire_all()
            reloaded = (await db.execute(text('SELECT status FROM tracked_trading_plans WHERE id = :id'), {'id': tw_id})).scalar()
            assert reloaded == 'CANCELLED_MANUAL', f'Expected CANCELLED_MANUAL, got {reloaded}'
            print(f'✅ Verified disabling MEMECOIN auto-cancelled WAITING_ENTRY plan #{tw_id}')
            print('✅ Verified bucket trading gatekeeper blocks disabled buckets at both plan & execution layers')

            print("=== [2/2] Checking UI Label & Empty-String Persistence Fix ===")
            html = (await client.get('/dashboard')).text
            assert 'BẬT/TẮT TRADE' in html, 'Missing updated toggle label in /dashboard'
            assert 'data.value !== null && data.value !== undefined' in html, 'Missing empty-string safe preference loader'
            print('✅ Dashboard UI toggle label & empty-string persistence verified')
    print('🔄 Sandbox rolled back: ACCURACY_FILTER_BUCKETS and plans untouched in the real DB')

asyncio.run(main())
EOF

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Dashboard checkboxes now control real trading!"
echo "=========================================================="
