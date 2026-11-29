#!/usr/bin/env bash
# ==============================================================================
# Test Script: WAITING_ENTRY Pending Queue (no capital reservation) + Queue Cap
#
# Current design: pending WAITING_ENTRY plans do NOT reserve bucket capital (capital is locked only
# by resting entry orders / open positions); their estimated ticket is reported as informational
# pending margin, and the number of pending plans is capped by MAX_PENDING_PLANS (default 8).
#
# Part 1 runs inside a rolled-back DB transaction (scripts/risk_test_harness.py); part 2 is read-only.
# Usage: bash scripts/test_waiting_and_risk_capital_reservation.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "=== [1/2] Testing WAITING_ENTRY pending margin reporting & pending queue cap ==="
"$PYTHON_BIN" - <<'EOF'
import asyncio, logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal

logging.disable(logging.WARNING)

from risk_test_harness import sandbox_session, make_portfolio, isolate_writes
from src.database.models import TrackedTradingPlan
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.execution.paper_simulator import PaperTradingSimulator
from src.modules.settings.service import TradeSettingsService

EXTRA = dict(
    direction='BULLISH', asset_class='MAINSTREAM_ALTCOIN', execution_strategy='SWING_TRADE',
    allocation_pct=10.0, initial_price=100.0, entry_low=98.0, entry_high=99.0,
    stop_loss=95.0, risk_reward_ratio=2.0, take_profit_1=106.0,
)


async def main():
    async with sandbox_session() as s, isolate_writes(s):
        TradeSettingsService._cache['MAX_PENDING_PLANS'] = 8
        port = await make_portfolio(s, 10000.0)
        svc = PlanTrackingService(session=s, portfolio_name=port.name)
        sim = PaperTradingSimulator(s, portfolio_name=port.name)
        now = datetime.now(timezone.utc)

        def wait_plan(i):
            return TrackedTradingPlan(
                plan_code=f'TEST-WAIT-{i}', symbol=f'COIN{i}/USDT', title=f'Test Wait {i}',
                direction='BULLISH', timeframe='1h', initial_price=Decimal('100.0'),
                entry_low=Decimal('98.0'), entry_high=Decimal('99.0'), take_profit_1=Decimal('106.0'),
                stop_loss=Decimal('95.0'), invalidation_price=Decimal('94.0'), risk_reward_ratio=Decimal('2.0'),
                expires_at=now + timedelta(hours=12), status='WAITING_ENTRY',
                asset_class='MAINSTREAM_ALTCOIN', execution_strategy='SWING_TRADE', allocation_pct=Decimal('10.0'),
            )

        for i in range(7):
            s.add(wait_plan(i))
        await s.commit()

        # 7 pending < cap 8: a new setup is still accepted (pending plans hold no capital or slots)
        allowed_7, _ = await svc.evaluate_capital_and_replace_if_needed(symbol='COIN_EXTRA/USDT', **EXTRA)
        assert allowed_7 is True, 'Expected a new setup to be accepted while the pending queue has room'
        print('✅ 7 pending plans: new setup accepted (pending plans do not reserve capital)')

        s.add(wait_plan(7))
        await s.commit()

        summary = await sim.get_portfolio_summary()
        stable_b = summary['buckets']['STABLECOIN']
        assert stable_b['waiting_orders_count'] >= 8, f'Expected waiting_orders_count >= 8, got {stable_b}'
        assert stable_b['pending_margin_usd'] > 0, f'Expected informational pending_margin_usd > 0, got {stable_b}'
        assert stable_b['active_margin_usd'] == 0.0, stable_b
        # No reservation: available cash is the full bucket capital even with 8 pending plans
        assert stable_b['available_cash_usd'] == stable_b['allocated_capital_usd'], f'Pending plans must not lock cash: {stable_b}'
        print(f"✅ Summary reports pending={stable_b['pending_margin_usd']} USD (informational), available cash untouched")

        # Queue full (8/8): an equally-scored new setup cannot displace a pending plan -> rejected
        allowed_9, _ = await svc.evaluate_capital_and_replace_if_needed(symbol='COIN_EXTRA/USDT', **EXTRA)
        assert allowed_9 is False, 'Expected the 9th WAITING_ENTRY plan to be blocked by the pending queue cap!'
        print('✅ Pending queue cap (MAX_PENDING_PLANS=8) blocked the 9th WAITING_ENTRY plan')

asyncio.run(main())
EOF

echo "=== [2/2] Verifying no test rows reached the real DB (read-only) ==="
"$PYTHON_BIN" - <<'EOF'
import asyncio, logging
logging.disable(logging.WARNING)
from sqlalchemy import text
from src.database.session import engine

async def main():
    async with engine.connect() as c:
        cnt_test = (await c.execute(text("SELECT COUNT(*) FROM tracked_trading_plans WHERE plan_code LIKE 'TEST-WAIT-%'"))).scalar()
        assert cnt_test == 0, f'Expected 0 TEST-WAIT rows, got {cnt_test}'
        cnt_port = (await c.execute(text("SELECT COUNT(*) FROM portfolios WHERE name LIKE 'RISKTEST_%'"))).scalar()
        assert cnt_port == 0, f'Expected 0 RISKTEST portfolios, got {cnt_port}'
        print('✅ Verified clean state: 0 TEST-WAIT plans, 0 sandbox portfolios in the real DB')
    await engine.dispose()

asyncio.run(main())
EOF

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Waiting queue & capital reservation!"
echo "=========================================================="
