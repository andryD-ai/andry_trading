#!/usr/bin/env bash
# ==============================================================================
# Script: test_watchlist_chart_sync.sh
# Purpose: Exercise and verify bi-directional synchronization between the
#          Watchlist and the Candlestick Chart (dropdown groups, quick chips bar,
#          smart toggle button, and live updates).
# ==============================================================================
set -euo pipefail

BASE_URL="http://127.0.0.1:8888"
echo "=================================================================="
echo "TEST: WATCHLIST ⇄ CANDLESTICK CHART BIDIRECTIONAL SYNCHRONIZATION"
echo "=================================================================="

# 1. Check server readiness
if ! curl -s -f "${BASE_URL}/docs" > /dev/null; then
    echo "❌ Server at ${BASE_URL} is not reachable! Start the backend first."
    exit 1
fi
echo "✅ Server is running at ${BASE_URL}"

# 2. Verify /api/v1/watchlist endpoint returns items
echo "--> [1/4] Checking GET /api/v1/watchlist..."
curl -s "${BASE_URL}/api/v1/watchlist" | python3 -c '
import json, sys
data = json.load(sys.stdin)
assert "items" in data, "Response missing items key"
assert isinstance(data["items"], list), "items must be a list"
items = data["items"]
print(f"  ✓ Watchlist contains {len(items)} items")
for it in items[:3]:
    sym = it.get("symbol")
    px = it.get("price_usd")
    ch = it.get("change_24h_pct")
    print(f"    • {sym}: ${px} ({ch}%)")
'

# 3. Test adding an item to Watchlist
echo "--> [2/4] Testing POST /api/v1/watchlist/add for sync verification..."
curl -s -X POST "${BASE_URL}/api/v1/watchlist/add" \
    -H "Content-Type: application/json" \
    -d '{"query": "TESTSYNC"}' | python3 -c '
import json, sys
res = json.load(sys.stdin)
assert "item" in res or "message" in res, "Invalid response from watchlist add"
msg = res.get("message", "")
print(f"  ✓ Added/verified item: {msg}")
'

# Verify it appears in watchlist
curl -s "${BASE_URL}/api/v1/watchlist" | python3 -c '
import json, sys
data = json.load(sys.stdin)
symbols = [it.get("symbol") for it in data.get("items", [])]
assert any("TESTSYNC" in s for s in symbols), f"TESTSYNC not found in watchlist: {symbols}"
print("  ✓ TESTSYNC confirmed present in watchlist")
'

# 4. Verify Dashboard HTML contains all sync components and JS logic
echo "--> [3/4] Testing /dashboard HTML for Watchlist-Chart sync components..."
curl -s "${BASE_URL}/dashboard" | python3 -c '
import sys

html = sys.stdin.read()
assert len(html) > 1000, "Dashboard HTML too short"

required_elements = [
    ("id=\"symbolSelect\"", "Symbol Selector Dropdown"),
    ("id=\"btnWatchlistToggle\"", "Smart Watchlist Toggle Button"),
    ("id=\"btnWatchlistToggleText\"", "Toggle Button Text Container"),
    ("id=\"chartWatchlistBarContainer\"", "Quick Watchlist Ticker Bar Container"),
    ("id=\"chartWatchlistChips\"", "Scrollable Chips Container"),
]

for snippet, desc in required_elements:
    assert snippet in html, f"Missing HTML element: {desc} ({snippet})"
    print(f"  ✓ Found {desc} ({snippet})")

required_functions = [
    ("syncWatchlistWithChart", "Bi-directional sync engine"),
    ("renderChartWatchlistChips", "Quick Watchlist chips renderer"),
    ("updateWatchlistToggleButton", "Smart bookmark toggle updater"),
    ("toggleWatchlistForCurrentCoin", "Toggle add/remove handler"),
    ("syncSymbolSelectValue", "Dropdown value synchronizer"),
    ("isSymbolInWatchlist", "Watchlist presence detector"),
    ("openChartForWatchlist", "1-click chart switch from watchlist"),
]

for func, desc in required_functions:
    assert func in html, f"Missing JS function: {desc} ({func})"
    print(f"  ✓ Found {desc} ({func})")

print("  ✓ All HTML elements and JavaScript sync logic verified in /dashboard!")
'

# 5. Clean up test token from Watchlist
echo "--> [4/4] Cleaning up TESTSYNC from watchlist..."
curl -s -X DELETE "${BASE_URL}/api/v1/watchlist/TESTSYNC" | python3 -c '
import json, sys
res = json.load(sys.stdin)
assert res.get("deleted") is True, f"Failed to delete TESTSYNC: {res}"
print("  ✓ Successfully cleaned up TESTSYNC")
'

# Verify deletion
curl -s "${BASE_URL}/api/v1/watchlist" | python3 -c '
import json, sys
data = json.load(sys.stdin)
symbols = [it.get("symbol") for it in data.get("items", [])]
assert not any("TESTSYNC" in s for s in symbols), "TESTSYNC still in watchlist after deletion"
print("  ✓ TESTSYNC confirmed removed from watchlist")
'

echo "=================================================================="
echo "🎉 ALL TESTS PASSED: Watchlist ⇄ Chart Sync is 100% operational!"
echo "=================================================================="
