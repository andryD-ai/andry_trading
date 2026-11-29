#!/usr/bin/env bash
set -eo pipefail

# ==============================================================================
# Test Suite: Single-Alert & In-Place Plan Modification Per Coin
# ==============================================================================

echo "======================================================================"
echo "🧪 Running Automated Tests: Single-Alert & In-Place Modification Per Coin"
echo "======================================================================"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

# Runs inside a rolled-back DB transaction (scripts/risk_test_harness.py): no real data is modified.
"$PYTHON_BIN" - << 'EOF'
import asyncio, logging
logging.disable(logging.WARNING)
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import select, func

from risk_test_harness import sandbox_session, make_portfolio, isolate_writes
from src.database.models import TrackedTradingPlan
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.worker.autonomous_worker import autonomous_worker

async def run_tests():
    print("\n[1/3] Testing Autonomous Worker Alert Deduplication & In-Place Update ...")
    autonomous_worker.recent_broadcasted_alerts.clear()

    # Alert 1 for PEPE
    alert_1 = {
        "id": "alert_pepe_1",
        "symbol": "PEPE",
        "token_name": "Pepe",
        "action": "BUY",
        "asset_class": "MEME",
        "current_price": 0.0000100,
        "entry_range": "$0.0000090 - $0.0000098",
        "take_profit_1": 0.0000150,
        "stop_loss": 0.0000075,
        "risk_reward_ratio": 2.5,
        "suggested_allocation_pct": 2.0,
        "invalidation_condition": "Thanh khoản pool bị rút",
        "trigger_headline": "Hype 85/100",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "plan_payload": {"symbol": "PEPE"},
    }
    autonomous_worker._upsert_recent_alert(alert_1)
    assert len(autonomous_worker.recent_broadcasted_alerts) == 1
    assert autonomous_worker.recent_broadcasted_alerts[0]["current_price"] == 0.0000100

    # Alert 2 for PEPE (Subsequent scan with higher price & updated entry)
    alert_2 = {
        "id": "alert_pepe_2",
        "symbol": "PEPE",
        "token_name": "Pepe",
        "action": "BUY",
        "asset_class": "MEME",
        "current_price": 0.0000125,
        "entry_range": "$0.0000110 - $0.0000120",
        "take_profit_1": 0.0000185,
        "stop_loss": 0.0000090,
        "risk_reward_ratio": 2.5,
        "suggested_allocation_pct": 2.0,
        "invalidation_condition": "Thanh khoản pool bị rút",
        "trigger_headline": "Hype 92/100 (Tăng tốc)",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "plan_payload": {"symbol": "PEPE"},
    }
    autonomous_worker._upsert_recent_alert(alert_2)

    # Must NOT create a second card; must update in-place
    assert len(autonomous_worker.recent_broadcasted_alerts) == 1, f"Expected 1 alert for PEPE, got {len(autonomous_worker.recent_broadcasted_alerts)}"
    updated_card = autonomous_worker.recent_broadcasted_alerts[0]
    assert updated_card["current_price"] == 0.0000125, f"Expected updated price 0.0000125, got {updated_card['current_price']}"
    assert updated_card.get("is_updated") is True, "Expected is_updated=True"
    print("  ✓ Worker Alert Dedup OK: Exactly 1 alert card maintained and modified in-place.")

    # -------------------------------------------------------------
    # [2/3] Testing PlanTrackingService In-Place Plan Modification
    # -------------------------------------------------------------
    print("\n[2/3] Testing PlanTrackingService In-Place Plan Modification (WAITING_ENTRY) ...")
    test_sym = "DEDUP/USDT"
    async with sandbox_session() as session, isolate_writes(session):
        port = await make_portfolio(session, 10000.0)
        service = PlanTrackingService(session=session, portfolio_name=port.name)

        # Remove leftovers for the test symbol (inside the rolled-back transaction only)
        stmt_del = select(TrackedTradingPlan).where(TrackedTradingPlan.symbol == test_sym)
        existing_rows = (await session.execute(stmt_del)).scalars().all()
        for r in existing_rows:
            await session.delete(r)
        await session.commit()

        # Create first plan
        plan_v1 = await service.create_plan(
            symbol=test_sym,
            title="Kế Hoạch Ban Đầu DEDUP",
            initial_price=100.0,
            entry_low=95.0,
            entry_high=98.0,
            take_profit_1=115.0,
            stop_loss=90.0,
            invalidation_price=88.0,
            direction="BULLISH",
            update_if_open=True,
        )
        original_code = plan_v1.plan_code
        print(f"  ✓ Initial Plan Created: Code={original_code}, Price={plan_v1.initial_price}")

        # Scan runs again 10 minutes later -> generates updated plan for same coin
        plan_v2 = await service.create_plan(
            symbol=test_sym,
            title="Kế Hoạch Cập Nhật DEDUP",
            initial_price=105.0,
            entry_low=99.0,
            entry_high=102.0,
            take_profit_1=120.0,
            stop_loss=94.0,
            invalidation_price=92.0,
            direction="BULLISH",
            update_if_open=True,
        )

        assert plan_v2.plan_code == original_code, f"Expected same plan_code {original_code}, got {plan_v2.plan_code}"
        assert float(plan_v2.initial_price) == 105.0, f"Expected updated initial_price 105.0, got {plan_v2.initial_price}"
        assert float(plan_v2.entry_low) == 99.0, f"Expected updated entry_low 99.0, got {plan_v2.entry_low}"

        # Verify DB row count is strictly 1
        count_stmt = select(func.count(TrackedTradingPlan.id)).where(TrackedTradingPlan.symbol == test_sym)
        count = (await session.execute(count_stmt)).scalar()
        assert count == 1, f"Expected exactly 1 plan row in DB for {test_sym}, found {count}"
        print(f"  ✓ In-Place Plan Modification OK: Exactly 1 plan maintained; updated price to {plan_v2.initial_price}.")

        # -------------------------------------------------------------
        # [3/3] Testing Protection of ACTIVE Positions
        # -------------------------------------------------------------
        print("\n[3/3] Testing Protection of ACTIVE Positions (No Duplicate When In-Trade) ...")
        # Activate plan v2
        plan_v2.status = "ACTIVE"
        plan_v2.entry_executed_price = Decimal("100.50")
        await session.commit()

        # Scan runs again while trade is active
        plan_v3 = await service.create_plan(
            symbol=test_sym,
            title="Kế Hoạch Mới Khi Đang Chạy Lệnh",
            initial_price=110.0,
            entry_low=102.0,
            entry_high=105.0,
            take_profit_1=125.0,
            stop_loss=96.0,
            invalidation_price=94.0,
            update_if_open=True,
        )
        assert plan_v3.plan_code == original_code
        assert plan_v3.status == "ACTIVE"
        assert float(plan_v3.entry_executed_price) == 100.50, "Active entry executed price was corrupted!"

        count_after = (await session.execute(count_stmt)).scalar()
        assert count_after == 1, f"Expected 1 plan, got {count_after}"
        print("  ✓ Active Trade Protection OK: Position kept intact without duplicate plan insertion.")

        # No cleanup needed: the sandbox transaction is rolled back.

if __name__ == "__main__":
    asyncio.run(run_tests())
EOF

echo ""
echo "======================================================================"
echo "🎉 ALL DEDUP & IN-PLACE MODIFICATION TESTS PASSED 100%!"
echo "======================================================================"
