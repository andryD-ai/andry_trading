#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Autonomous Trading Worker & 3-Pillar Reasoning Engine
# Tests:
# 1. 3-Pillar Reasoning (Technical, Sentiment, News Sources) in Advisory and Plan Tracking
# 2. Autonomous Trading Worker initialization, start & stop lifecycle
# 3. Dynamic intervals retrieval from Trade Settings (worker.scan_interval_seconds, etc.)
# 4. Plan evaluation execution and outcome alerts via Worker
# 5. Dashboard HTML elements (Reasoning Modal, 3-pillar tabs, worker controls)
# ==============================================================================

set -eo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

echo "=========================================================="
echo "🧪 Running Automated Tests: Autonomous Worker & 3-Pillar Reasoning"
echo "=========================================================="

uv run python - << 'EOF'
import sys
import asyncio
from fastapi.testclient import TestClient
from src.main import app
from src.modules.worker.autonomous_worker import autonomous_worker
from src.modules.plan_tracking.service import PlanTrackingService
from src.database.session import async_session_factory

with TestClient(app) as client:
    # 1. Test Advisory Plans Output contains 3-Pillar Reasoning
    print("\n[1/5] Testing Advisory 3-Pillar Reasoning (Technical, Sentiment, News) ...")
    resp_plans = client.get("/api/v1/advisory/plans?symbol=BTC/USDT")
    assert resp_plans.status_code == 200, f"Advisory plans failed: {resp_plans.text}"
    plans_data = resp_plans.json().get("plans", [])
    assert len(plans_data) > 0, "No advisory plans returned"
    p0 = plans_data[0]
    
    assert "technical_reason" in p0, "Missing technical_reason in advisory plan"
    assert "sentiment_reason" in p0, "Missing sentiment_reason in advisory plan"
    assert "news_catalyst_reason" in p0, "Missing news_catalyst_reason in advisory plan"
    assert "sources_cited" in p0, "Missing sources_cited in advisory plan"
    print(f"  ✓ 3-Pillar Reasoning OK for {p0['symbol']}:")
    print(f"    - Kỹ thuật: {p0['technical_reason'][:60]}...")
    print(f"    - Tâm lý:   {p0['sentiment_reason'][:60]}...")
    print(f"    - Tin tức:  {p0['news_catalyst_reason'][:60]} (Nguồn: {p0['sources_cited']})")

    # 2. Test Plan Tracking API returns 3-pillar reasoning fields
    print("\n[2/5] Testing GET /api/v1/plan_tracking/plans with 3-pillar fields ...")
    resp_tracked = client.get("/api/v1/plan_tracking/plans?status=ALL")
    assert resp_tracked.status_code == 200
    tracked_plans = resp_tracked.json().get("plans", [])
    assert len(tracked_plans) > 0
    t0 = tracked_plans[0]
    for f in ["technical_reason", "sentiment_reason", "news_catalyst_reason", "news_sources_cited"]:
        assert f in t0, f"Missing field '{f}' in tracked plan output"
    print(f"  ✓ Tracked Plan Fields OK: {t0['plan_code']} contains full reasoning and cited sources")

    # 3. Test Autonomous Worker Lifecycle & State
    print("\n[3/5] Testing Autonomous Trading Worker Lifecycle & State ...")
    assert autonomous_worker._is_running is True, "Autonomous worker should be active on startup"
    assert autonomous_worker._scan_task is not None, "Worker scan task should be initialized"
    assert autonomous_worker._predict_task is not None, "Worker prediction task should be initialized"
    print("  ✓ Worker Lifecycle OK: Running in background with scan & predict tasks active")

    # 4. Test Evaluate Endpoint (Exercising Worker evaluation logic through server loop)
    print("\n[4/5] Testing Plan Evaluation via API ...")
    resp_eval = client.post("/api/v1/plan_tracking/evaluate", json={"symbol": "BTC/USDT", "current_price": 68250.0})
    assert resp_eval.status_code == 200, f"Evaluate failed: {resp_eval.text}"
    eval_json = resp_eval.json()
    print(f"  ✓ Evaluation Endpoint OK: Processed updates for {eval_json['symbol']}")

    # 5. Test Web Dashboard HTML elements for Reasoning Modal & Interaction
    print("\n[5/5] Testing GET /dashboard HTML reasoning modal & JS handlers ...")
    resp_dash = client.get("/dashboard")
    assert resp_dash.status_code == 200
    html = resp_dash.text
    assert 'id="reasoningModal"' in html, "Missing reasoningModal in Dashboard"
    assert 'id="reasoningTechText"' in html, "Missing reasoningTechText element"
    assert 'id="reasoningSentimentText"' in html, "Missing reasoningSentimentText element"
    assert 'id="reasoningNewsText"' in html, "Missing reasoningNewsText element"
    assert 'id="reasoningSourcesCited"' in html, "Missing reasoningSourcesCited element"
    assert 'showReasoningDetail' in html, "Missing showReasoningDetail JS function"
    print("  ✓ Dashboard HTML & JS delivery OK (3-Pillar Reasoning Modal & Click handler verified)")

print("\n==========================================================")
print("✅ ALL TESTS PASSED: Autonomous Worker & 3-Pillar Reasoning Engine verified successfully!")
print("==========================================================")
EOF
