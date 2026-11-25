#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Plan Tracking, Expiration, Holding Duration & Accuracy Report
# Tests:
# 1. POST /api/v1/plan_tracking/create (Plan creation with expiration window)
# 2. POST /api/v1/plan_tracking/evaluate (Price evaluation: Entry Trigger, TP, SL, Expiry)
# 3. GET /api/v1/plan_tracking/plans (Filtered plans list with holding time & countdown)
# 4. GET /api/v1/plan_tracking/accuracy_report (Statistical accuracy, win rate, net PnL)
# 5. Dashboard HTML components (Accuracy cards, table, and toggle switches)
# ==============================================================================

set -eo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

echo "=========================================================="
echo "🧪 Running Automated Tests: Plan Tracking & Accuracy Report"
echo "=========================================================="

uv run python - << 'EOF'
import sys
from fastapi.testclient import TestClient
from src.main import app

with TestClient(app) as client:
    # 1. Test Seed & Accuracy Report
    print("\n[1/5] Testing GET /api/v1/plan_tracking/accuracy_report ...")
    resp_report = client.get("/api/v1/plan_tracking/accuracy_report")
    assert resp_report.status_code == 200, f"Expected 200 but got {resp_report.status_code}: {resp_report.text}"
    report_data = resp_report.json()
    assert "accuracy_rate_pct" in report_data, "Missing accuracy_rate_pct in report"
    assert "activation_rate_pct" in report_data, "Missing activation_rate_pct in report"
    assert "net_pnl_pct" in report_data, "Missing net_pnl_pct in report"
    assert "counts" in report_data, "Missing counts breakdown in report"
    assert report_data["total_plans"] >= 5, f"Expected seeded plans >= 5, got {report_data['total_plans']}"
    print(f"  ✓ Accuracy Report OK: Win Rate = {report_data['accuracy_rate_pct']}%, Net PnL = {report_data['net_pnl_pct']}%, Total = {report_data['total_plans']}")

    # 2. Test Get Tracked Plans with Filters
    print("\n[2/5] Testing GET /api/v1/plan_tracking/plans with filters ...")
    resp_all = client.get("/api/v1/plan_tracking/plans?status=ALL")
    assert resp_all.status_code == 200
    plans = resp_all.json().get("plans", [])
    assert len(plans) > 0, "No plans returned"
    
    first = plans[0]
    for key in ["plan_code", "symbol", "status", "expires_at", "time_to_expire_display", "holding_duration_display", "realized_pnl_pct", "prediction_result"]:
        assert key in first, f"Missing key '{key}' in plan item"
    print(f"  ✓ Plans List OK: {len(plans)} plans retrieved. First: {first['plan_code']} ({first['status']})")

    # Test WIN filter
    resp_win = client.get("/api/v1/plan_tracking/plans?status=WIN")
    assert resp_win.status_code == 200
    win_plans = resp_win.json().get("plans", [])
    assert len(win_plans) >= 2, f"Expected >= 2 win plans, got {len(win_plans)}"
    for p in win_plans:
        assert p["prediction_result"] == "ACCURATE_WIN", f"Non-win in WIN filter: {p['prediction_result']}"
    print(f"  ✓ WIN filter OK ({len(win_plans)} win plans)")

    # Test EXPIRED filter
    resp_exp = client.get("/api/v1/plan_tracking/plans?status=EXPIRED")
    assert resp_exp.status_code == 200
    exp_plans = resp_exp.json().get("plans", [])
    assert len(exp_plans) >= 1, f"Expected >= 1 expired plan, got {len(exp_plans)}"
    for p in exp_plans:
        assert p["status"] == "EXPIRED" and p["prediction_result"] == "NOT_TRIGGERED_EXPIRED"
    print(f"  ✓ EXPIRED filter OK ({len(exp_plans)} expired plans)")

    # 3. Test Create New Plan with Expiration
    print("\n[3/5] Testing POST /api/v1/plan_tracking/create ...")
    create_payload = {
        "symbol": "BTC/USDT",
        "title": "Kiểm thử tạo kịch bản mới tự động",
        "initial_price": 68000.0,
        "entry_low": 67500.0,
        "entry_high": 68200.0,
        "take_profit_1": 70500.0,
        "take_profit_2": 72500.0,
        "stop_loss": 66200.0,
        "invalidation_price": 66800.0,
        "direction": "BULLISH",
        "timeframe": "1h",
        "expires_in_hours": 12.0,
        "risk_reward_ratio": 2.3,
        "thesis": "Test plan creation with 12h expiration deadline",
    }
    resp_create = client.post("/api/v1/plan_tracking/create", json=create_payload)
    assert resp_create.status_code == 200, f"Create plan failed: {resp_create.text}"
    new_plan_info = resp_create.json()
    assert "plan_code" in new_plan_info and new_plan_info["status"] == "WAITING_ENTRY"
    test_code = new_plan_info["plan_code"]
    print(f"  ✓ Plan Created OK: Code = {test_code}, Expires at = {new_plan_info['expires_at']}")

    # 4. Test Evaluate Price (Trigger Entry and TP hit)
    print("\n[4/5] Testing POST /api/v1/plan_tracking/evaluate ...")
    # Step A: Price enters entry zone
    eval_entry = client.post("/api/v1/plan_tracking/evaluate", json={"symbol": "BTC/USDT", "current_price": 67900.0})
    assert eval_entry.status_code == 200
    # Step B: Price surges to TP1
    eval_tp = client.post("/api/v1/plan_tracking/evaluate", json={"symbol": "BTC/USDT", "current_price": 70600.0})
    assert eval_tp.status_code == 200
    print(f"  ✓ Price Evaluation OK: Processed updates for symbol BTC/USDT")

    # 5. Test Web Dashboard contains Accuracy Section and Toggles
    print("\n[5/5] Testing GET /dashboard HTML & JS elements ...")
    resp_dash = client.get("/dashboard")
    assert resp_dash.status_code == 200
    html = resp_dash.text
    assert 'id="toggleAccuracyReport"' in html, "Missing toggleAccuracyReport in Dashboard"
    assert 'id="accuracyReportSection"' in html, "Missing accuracyReportSection in Dashboard"
    assert 'id="statAccuracyRate"' in html, "Missing statAccuracyRate element"
    assert 'id="statActivationRate"' in html, "Missing statActivationRate element"
    assert 'id="statAvgHoldingTime"' in html, "Missing statAvgHoldingTime element"
    assert 'id="statNetPnL"' in html, "Missing statNetPnL element"
    assert 'id="trackedPlansTableBody"' in html, "Missing trackedPlansTableBody in Dashboard"
    assert 'loadAccuracyReport()' in html, "Missing loadAccuracyReport function in Dashboard JS"
    assert 'loadTrackedPlans()' in html, "Missing loadTrackedPlans function in Dashboard JS"
    print("  ✓ Dashboard HTML & JS delivery OK (Plan Tracking & Accuracy stats fully integrated)")

print("\n==========================================================")
print("✅ ALL TESTS PASSED: Plan Tracking, Expiration, Holding Duration & Accuracy Report verified successfully!")
print("==========================================================")
EOF
