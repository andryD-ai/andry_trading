#!/bin/bash
set -e

BASE_URL="http://127.0.0.1:8888"
echo "=================================================================="
echo "TEST: PLAN ILLUSTRATION STABILITY & CHART VIEWPORT PERSISTENCE"
echo "=================================================================="

# 1. Test candles endpoint returns 100% deterministic data on consecutive calls
echo "--> [1/3] Testing consecutive candles calls return stable, non-jumping candles..."
C1=$(curl -s "${BASE_URL}/api/v1/market/candles?symbol=%24YUMA/USDT&timeframe=1h&limit=10")
sleep 1
C2=$(curl -s "${BASE_URL}/api/v1/market/candles?symbol=%24YUMA/USDT&timeframe=1h&limit=10")

LAST1=$(echo "$C1" | python3 -c 'import sys, json; print(json.load(sys.stdin)["candles"][-1]["close"])')
LAST2=$(echo "$C2" | python3 -c 'import sys, json; print(json.load(sys.stdin)["candles"][-1]["close"])')
TIME1=$(echo "$C1" | python3 -c 'import sys, json; print(json.load(sys.stdin)["candles"][-1]["time"])')
TIME2=$(echo "$C2" | python3 -c 'import sys, json; print(json.load(sys.stdin)["candles"][-1]["time"])')

if [ "$LAST1" == "$LAST2" ] && [ "$TIME1" == "$TIME2" ]; then
  echo "  ✓ Candles timestamps and prices are completely stable between polling calls: close=$LAST1, time=$TIME1"
else
  echo "  ❌ Candles changed between calls: ($LAST1, $TIME1) vs ($LAST2, $TIME2)"
  exit 1
fi

# 2. Check /dashboard for stability logic
echo "--> [2/3] Verifying plan illustration persistence and fitContent gating in /dashboard..."
DASH=$(curl -s "${BASE_URL}/dashboard")

if echo "$DASH" | grep -q "shouldFitChartContent"; then
  echo "  ✓ Found shouldFitChartContent gating (prevents fitContent zoom reset every 4s)"
else
  echo "  ❌ Missing shouldFitChartContent gating"
  exit 1
fi

if echo "$DASH" | grep -q "reapplyCurrentPlanOverlay"; then
  echo "  ✓ Found reapplyCurrentPlanOverlay (preserves drawn plan lines during candle updates)"
else
  echo "  ❌ Missing reapplyCurrentPlanOverlay"
  exit 1
fi

if echo "$DASH" | grep -q "currentSelectedPlan = plan;"; then
  echo "  ✓ Found currentSelectedPlan state persistence"
else
  echo "  ❌ Missing currentSelectedPlan state persistence"
  exit 1
fi

# 3. Test existing test suites
echo "--> [3/3] Running previous test suites to ensure zero regressions..."
./scripts/test_chart_coin_switch_and_compact_dropdown.sh > /dev/null
echo "  ✓ test_chart_coin_switch_and_compact_dropdown.sh passed"
./scripts/test_watchlist_chart_sync.sh > /dev/null
echo "  ✓ test_watchlist_chart_sync.sh passed"

echo "=================================================================="
echo "🎉 ALL TESTS PASSED: Plan Illustration is completely stable & fixed!"
echo "=================================================================="
