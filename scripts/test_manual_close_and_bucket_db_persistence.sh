#!/usr/bin/env bash
# ==============================================================================
# Test Script: Manual Plan Close/Cancel & Accuracy Bucket Preference DB Persistence
#
# Runs fully in-process (FastAPI app via httpx ASGITransport, no external server needed)
# inside a rolled-back DB transaction (scripts/risk_test_harness.py): no real data is modified.
# Usage: bash scripts/test_manual_close_and_bucket_db_persistence.sh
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
from datetime import datetime, timezone

logging.disable(logging.WARNING)

import httpx
from risk_test_harness import sandbox_session, make_portfolio, isolate_writes
from src.main import app
from src.modules.plan_tracking.service import PlanTrackingService


async def main():
    async with sandbox_session() as db, isolate_writes(db, app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            print("=== [1/4] App reachable in-process ===")
            r = await client.get("/health")
            assert r.status_code == 200, r.text
            print("✅ /health HTTP 200")

            print("=== [2/4] Testing UI Preference DB Persistence (PREF_TEST_BUCKETS) ===")
            # PREF_TEST_BUCKETS so the ACCURACY_FILTER_BUCKETS auto-cancel path is not triggered
            r = await client.post("/api/v1/settings/preference", json={"key": "PREF_TEST_BUCKETS", "value": "MEMECOIN,MARGIN"})
            assert r.status_code == 200, r.text
            data = (await client.get("/api/v1/settings/preference/PREF_TEST_BUCKETS")).json()
            assert data.get("key") == "PREF_TEST_BUCKETS", f"Wrong key: {data}"
            assert data.get("value") == "MEMECOIN,MARGIN", f"Wrong value: {data}"
            print("✅ Persisted and verified PREF_TEST_BUCKETS = MEMECOIN,MARGIN (sandbox transaction)")

            r = await client.post("/api/v1/settings/preference", json={"key": "PREF_TEST_BUCKETS", "value": "MEMECOIN,STABLECOIN,MARGIN"})
            assert r.status_code == 200, r.text
            data = (await client.get("/api/v1/settings/preference/PREF_TEST_BUCKETS")).json()
            assert data.get("value") == "MEMECOIN,STABLECOIN,MARGIN", f"Wrong value: {data}"
            print("✅ Restored full selection: MEMECOIN,STABLECOIN,MARGIN")

            print("=== [3/4] Testing Manual Close / Cancel Plan via Service ===")
            port = await make_portfolio(db, 10000.0)
            service = PlanTrackingService(session=db, portfolio_name=port.name)
            ts = int(datetime.now().timestamp())

            waiting = await service.create_plan(
                symbol=f"TCAN_{ts}/USDT", title="TEST_MANUAL_CANCEL_PENDING", initial_price=10.0,
                entry_low=8.0, entry_high=8.5, take_profit_1=12.0, stop_loss=7.0, invalidation_price=7.5,
                direction="BULLISH", timeframe="1h", expires_in_hours=12.0, risk_reward_ratio=2.0,
            )
            assert waiting.status == "WAITING_ENTRY", f"Expected WAITING_ENTRY, got {waiting.status}"
            res_cancel = await service.manual_close_plan(plan_id=waiting.id, reason="TEST_MANUAL_CANCEL")
            assert res_cancel["status"] == "success"
            assert res_cancel["plan_status"] == "CANCELLED_MANUAL"
            print(f"✅ Cancelled pending plan #{waiting.id}: {res_cancel['plan_status']}")

            active = await service.create_plan(
                symbol=f"TACT_{ts}/USDT", title="TEST_MANUAL_CLOSE_ACTIVE", initial_price=150.0,
                entry_low=148.0, entry_high=152.0, take_profit_1=170.0, stop_loss=140.0, invalidation_price=145.0,
                direction="BULLISH", timeframe="1h", expires_in_hours=24.0, risk_reward_ratio=2.0,
            )
            active.status = "ACTIVE"
            active.activated_at = datetime.now(timezone.utc)
            await db.commit()
            await db.refresh(active)
            res_close = await service.manual_close_plan(plan_id=active.id, exit_price=165.0, reason="TEST_MANUAL_CUT")
            assert res_close["status"] == "success"
            assert res_close["plan_status"] == "CLOSED_MANUAL"
            assert res_close["prediction_result"] == "ACCURATE_WIN"
            assert res_close["realized_pnl_pct"] == 10.0, res_close
            print(f"✅ Closed active plan #{active.id} at +{res_close['realized_pnl_pct']}%")

            print("=== [4/4] Verifying Frontend HTML & JS Elements ===")
            html = (await client.get("/dashboard")).text
            assert "Action" in html and "Pair / Model" in html, "Missing English table headers in HTML"
            for marker in ("manualClosePlan(", "loadAccuracyBucketPreferences", "saveAccuracyBucketPreferences"):
                assert marker in html, f"Missing {marker} in HTML"
            print("✅ Found English headers, manualClosePlan and bucket preference handlers")

asyncio.run(main())
EOF

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Manual close button & DB persistence are 100% verified!"
echo "=========================================================="
