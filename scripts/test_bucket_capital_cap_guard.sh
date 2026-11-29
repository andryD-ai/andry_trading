#!/usr/bin/env bash
# ==============================================================================
# Test Script: Meme Bucket Cap Guard (new meme setups blocked when the bucket is full)
#
# Current design: pending plans no longer reserve capital (capital is checked when the resting entry
# orders are placed), so the plan-level guard for the meme bucket is the meme slot cap
# (MEME_MAX_SLOTS = 2 open/pending meme plans). Existing plans must never be modified by the guard.
#
# Runs inside a rolled-back DB transaction (scripts/risk_test_harness.py) with its own seeded plans,
# so it no longer depends on (or touches) the real ACTIVE plans.
# Usage: bash scripts/test_bucket_capital_cap_guard.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "=== [1/2] Testing MEMECOIN Cap Guard Against Existing ACTIVE Meme Plans ==="
"$PYTHON_BIN" - <<'EOF'
import asyncio, logging
logging.disable(logging.WARNING)
from sqlalchemy import select
from risk_test_harness import sandbox_session, make_portfolio, make_plan, isolate_writes
from src.database.models import TrackedTradingPlan
from src.modules.plan_tracking.service import PlanTrackingService

NEW_MEME = dict(
    direction='BULLISH', asset_class='MEME_COIN', execution_strategy='FAST_SNIPING',
    allocation_pct=5.0, initial_price=0.01, entry_low=0.0098, entry_high=0.0102,
    stop_loss=0.009, risk_reward_ratio=2.5, take_profit_1=0.012,
)


async def test_cap():
    async with sandbox_session() as db, isolate_writes(db):
        port = await make_portfolio(db, 10000.0)
        pts = PlanTrackingService(session=db, portfolio_name=port.name)

        # One ACTIVE meme plan: a second meme slot is still free
        m1 = await make_plan(db, symbol='CAPMEME1/USDT', entry_low=0.0098, entry_high=0.0102, stop_loss=0.009,
                             take_profit_1=0.012, initial_price=0.01, status='ACTIVE',
                             asset_class='MEME_COIN', execution_strategy='FAST_SNIPING')
        allowed_free, _ = await pts.evaluate_capital_and_replace_if_needed(symbol='NEWMEME_CAP_TEST/USDT', **NEW_MEME)
        assert allowed_free is True, 'Expected a new meme setup to be accepted while a meme slot is free'
        print('✅ 1/2 meme slots used: new MEMECOIN setup accepted')

        m2 = await make_plan(db, symbol='CAPMEME2/USDT', entry_low=0.0098, entry_high=0.0102, stop_loss=0.009,
                             take_profit_1=0.012, initial_price=0.01, status='ACTIVE',
                             asset_class='MEME_COIN', execution_strategy='FAST_SNIPING')
        allowed, _ = await pts.evaluate_capital_and_replace_if_needed(symbol='NEWMEME_CAP_TEST/USDT', **NEW_MEME)
        assert allowed is False, 'Expected new MEMECOIN plan to be rejected when the meme bucket is full!'
        print('✅ Verified evaluate_capital_and_replace_if_needed blocks new MEMECOIN plans when the bucket cap is reached')

        # Existing ACTIVE plans were NOT deleted or modified
        rows = (await db.execute(select(TrackedTradingPlan).where(TrackedTradingPlan.id.in_([m1.id, m2.id])))).scalars().all()
        assert len(rows) == 2 and all(r.status == 'ACTIVE' for r in rows), [r.status for r in rows]
        print('✅ Verified the existing ACTIVE meme plans remain untouched')

asyncio.run(test_cap())
EOF

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Capital cap guard verified!"
echo "=========================================================="
