#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Depth of Market (DOM) and Liquidity Heatmap
# Tests backend endpoints (/api/v1/market/dom, /api/v1/market/liquidity_heatmap)
# and dashboard frontend delivery containing toggles and DOM/Heatmap cards.
# ==============================================================================

set -eo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

echo "=========================================================="
echo "🧪 Running Automated Tests: DOM & Liquidity Heatmap"
echo "=========================================================="

uv run python - << 'EOF'
import sys
from fastapi.testclient import TestClient
from src.main import app

with TestClient(app) as client:
    # 1. Test DOM (Depth of Market) Endpoint
    print("\n[1/4] Testing GET /api/v1/market/dom ...")
    resp_dom = client.get("/api/v1/market/dom?symbol=BTC/USDT&depth_levels=10")
    assert resp_dom.status_code == 200, f"Expected 200 but got {resp_dom.status_code}: {resp_dom.text}"
    dom_data = resp_dom.json()
    assert "asks_ladder" in dom_data, "Missing asks_ladder in DOM response"
    assert "bids_ladder" in dom_data, "Missing bids_ladder in DOM response"
    assert "spread" in dom_data, "Missing spread in DOM response"
    assert "best_bid" in dom_data and "best_ask" in dom_data, "Missing best bid/ask"
    assert len(dom_data["asks_ladder"]) > 0, "Empty asks ladder"
    assert len(dom_data["bids_ladder"]) > 0, "Empty bids ladder"
    
    first_bid = dom_data["bids_ladder"][0]
    assert "price" in first_bid and "size" in first_bid and "pct" in first_bid, "Missing DOM ladder fields"
    print(f"  ✓ DOM OK - Symbol: {dom_data['symbol']}, Spread: ${dom_data['spread']}, Levels: {len(dom_data['bids_ladder'])} bids / {len(dom_data['asks_ladder'])} asks")

    # 2. Test Liquidity Heatmap Endpoint
    print("\n[2/4] Testing GET /api/v1/market/liquidity_heatmap ...")
    resp_hm = client.get("/api/v1/market/liquidity_heatmap?symbol=BTC/USDT&range_pct=4.0")
    assert resp_hm.status_code == 200, f"Expected 200 but got {resp_hm.status_code}: {resp_hm.text}"
    hm_data = resp_hm.json()
    assert "bands" in hm_data, "Missing bands in Liquidity Heatmap response"
    assert "high_liquidity_clusters" in hm_data, "Missing high_liquidity_clusters"
    assert "current_price" in hm_data, "Missing current_price"
    assert len(hm_data["bands"]) > 0, "Empty heatmap bands"
    
    first_band = hm_data["bands"][0]
    for key in ["price", "delta_pct", "liquidity_m_usd", "intensity_pct", "pool_type", "heat_color"]:
        assert key in first_band, f"Missing key {key} in heatmap band"
    print(f"  ✓ Liquidity Heatmap OK - Bands: {len(hm_data['bands'])}, Clusters: {len(hm_data['high_liquidity_clusters'])}, Ref Price: ${hm_data['current_price']}")

    # 3. Test Web Dashboard contains new DOM and Heatmap elements
    print("\n[3/4] Testing GET /dashboard HTML components ...")
    resp_dash = client.get("/dashboard")
    assert resp_dash.status_code == 200, f"Dashboard returned status {resp_dash.status_code}"
    html = resp_dash.text
    
    # Check for toggles
    assert 'id="toggleDOM"' in html, "Missing toggleDOM checkbox in Dashboard"
    assert 'id="toggleHeatmap"' in html, "Missing toggleHeatmap checkbox in Dashboard"
    
    # Check for cards
    assert 'id="domCard"' in html, "Missing domCard in Dashboard"
    assert 'id="heatmapCard"' in html, "Missing heatmapCard in Dashboard"
    assert 'id="domAsksList"' in html, "Missing domAsksList container"
    assert 'id="domBidsList"' in html, "Missing domBidsList container"
    assert 'id="heatmapBandsList"' in html, "Missing heatmapBandsList container"
    
    # Check for JS functions
    assert 'loadDOM()' in html, "Missing loadDOM JS function"
    assert 'loadHeatmap()' in html, "Missing loadHeatmap JS function"
    assert 'toggleDOMLayer' in html, "Missing toggleDOMLayer function"
    assert 'toggleHeatmapLayer' in html, "Missing toggleHeatmapLayer function"
    print("  ✓ Dashboard HTML & JS delivery OK (DOM Ladder & Liquidity Heatmap properly integrated)")

    # 4. Test alternate symbol (e.g. ETH/USDT)
    print("\n[4/4] Testing DOM & Heatmap with alternate symbol (ETH/USDT) ...")
    eth_dom = client.get("/api/v1/market/dom?symbol=ETH/USDT").json()
    eth_hm = client.get("/api/v1/market/liquidity_heatmap?symbol=ETH/USDT").json()
    assert eth_dom["symbol"] == "ETH/USDT"
    assert eth_hm["symbol"] == "ETH/USDT"
    print(f"  ✓ Alternate symbol test passed: ETH Ref Price = ${eth_hm['current_price']}")

print("\n==========================================================")
print("✅ ALL TESTS PASSED: DOM & Liquidity Heatmap successfully verified!")
print("==========================================================")
EOF
