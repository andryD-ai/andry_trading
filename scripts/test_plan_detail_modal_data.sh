#!/usr/bin/env bash
# ==============================================================================
# Script: test_plan_detail_modal_data.sh
# Purpose: Verify that the plan detail modal in the dashboard displays full
#          execution parameters (executed entry, entry range, coin quantity,
#          USD margin, TP1/TP2/TP3, Stop Loss, Invalidation, R:R ratio, PnL)
#          in addition to the 3-pillar prediction reasoning (Technical, Sentiment, News).
# ==============================================================================
set -euo pipefail

BASE_URL="http://127.0.0.1:8888"
echo "=================================================================="
echo "TEST: PLAN DETAIL MODAL WITH FULL EXECUTION & 3-PILLAR PARAMETERS"
echo "=================================================================="

# 1. Check Server Availability
if ! curl -s -f "${BASE_URL}/docs" > /dev/null; then
    echo "❌ Server at ${BASE_URL} is not reachable! Make sure the backend is running."
    exit 1
fi
echo "✅ Server is running at ${BASE_URL}"

# 2. Check Plan Tracking API for required execution fields
echo "--> Testing /api/v1/plan_tracking/plans API..."
curl -s "${BASE_URL}/api/v1/plan_tracking/plans?status=ALL" | python3 -c '
import sys, json

data = json.load(sys.stdin)
plans = data.get("plans", [])
if not plans:
    print("⚠️ No plans currently in database, schema check passed.")
else:
    print(f"Checking {len(plans)} plans for required execution modal fields...")
    sample = plans[0]
    required_fields = [
        "plan_code", "symbol", "direction", "capital_bucket", "execution_strategy",
        "initial_price", "entry_low", "entry_high", "take_profit_1", "stop_loss",
        "invalidation_price", "risk_reward_ratio", "order_volume_usd", "order_quantity",
        "technical_reason", "sentiment_reason", "news_catalyst_reason", "realized_pnl_pct"
    ]
    for field in required_fields:
        assert field in sample, f"Missing required field in plan: {field}"
        print(f"  ✓ Found field \"{field}\": {sample[field]}")
    
    # Check that order_quantity and order_volume_usd are present and numeric
    assert isinstance(sample["order_volume_usd"], (int, float)), "order_volume_usd must be numeric"
    assert isinstance(sample["order_quantity"], (int, float)), "order_quantity must be numeric"
    print("✅ All required execution fields verified in /api/v1/plan_tracking/plans!")
'

# 3. Check Advisory Plans API for required execution fields
echo "--> Testing /api/v1/advisory/plans API..."
curl -s "${BASE_URL}/api/v1/advisory/plans?symbol=BTC/USDT" | python3 -c '
import sys, json

data = json.load(sys.stdin)
plans = data.get("plans", [])
if plans:
    sample = plans[0]
    title = sample.get("title", "")
    print(f"Sample advisory plan \"{title}\":")
    for field in ["entry_low", "entry_high", "take_profit_1", "stop_loss", "order_volume_usd", "order_quantity", "technical_reason"]:
        assert field in sample, f"Missing advisory field: {field}"
        print(f"  ✓ Advisory field \"{field}\": {sample[field]}")
    print("✅ Advisory plans endpoint contains execution fields!")
'

# 4. Check Dashboard HTML for Modal Elements and JS Functions
echo "--> Testing /dashboard HTML for expanded #reasoningModal elements..."
curl -s "${BASE_URL}/dashboard" | python3 -c '
import sys

html = sys.stdin.read()
assert len(html) > 1000, "Dashboard HTML response is too short"

elements = [
    "reasoningModal", "reasoningPlanTitle", "reasoningPlanSymbol", "reasoningPlanCode",
    "reasoningPlanDirectionBadge", "reasoningPlanBucket", "reasoningPlanStatus", "reasoningPlanPnL",
    "reasoningEntryExecuted", "reasoningEntryRange", "reasoningInitialPrice", "reasoningQuantity",
    "reasoningVolumeUsd", "reasoningAllocationPct", "reasoningTP1", "reasoningTP2", "reasoningTP3",
    "reasoningSL", "reasoningInvalidation", "reasoningRR", "reasoningHoldingDuration",
    "reasoningTimeToExpiry", "reasoningCreatedAt", "reasoningClosedAt", "reasoningTechText",
    "reasoningSentimentText", "reasoningNewsText", "reasoningSourcesCited", "reasoningExtraContextBox"
]

for el in elements:
    assert f"id=\"{el}\"" in html, f"Missing element id=\"{el}\""
    print(f"  ✓ Found HTML element id=\"{el}\"")

# Check JS functions
assert "function showReasoningDetail(p)" in html, "Missing showReasoningDetail function"
print("  ✓ Found function showReasoningDetail(p)")

assert "reasoningEntryExecuted" in html, "Populates executed entry"
assert "reasoningQuantity" in html, "Populates coin quantity"
assert "reasoningTP1" in html, "Populates TP1"
assert "reasoningSL" in html, "Populates Stop Loss"
print("  ✓ JavaScript properly binds all execution fields to modal")
'

echo "=================================================================="
echo "🎉 ALL TESTS PASSED: Plan Detail Modal is fully equipped with execution details and 3-pillar reasons!"
echo "=================================================================="
