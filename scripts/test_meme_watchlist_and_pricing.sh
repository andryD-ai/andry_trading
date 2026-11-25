#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Meme Coin Price Aggregator & Watchlist Engine
# Tests:
# 1. OKX Spot Market API & DexScreener multi-exchange quote aggregation
# 2. Contract Address (CA) lookups for Solana and EVM meme tokens
# 3. Watchlist CRUD API: Add, List with live prices, Quote preview, Delete
# 4. Web Dashboard UI integration (Watchlist tab, search input, 1-click add)
# ==============================================================================

set -eo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

echo "=========================================================="
echo "🧪 Running Automated Tests: Meme Pricing & Watchlist Engine"
echo "=========================================================="

uv run python - << 'EOF'
import sys
import asyncio
from fastapi.testclient import TestClient
from src.main import app
from src.modules.market.meme_price_aggregator import MemePriceAggregator

aggregator = MemePriceAggregator(timeout=4.0)

async def test_aggregator():
    print("\n[1/5] Testing MemePriceAggregator (OKX & DexScreener) ...")
    
    # Test OKX Meme Ticker (DOGE or PEPE)
    quote_doge = await aggregator.fetch_token_quote("DOGE")
    assert quote_doge is not None, "Failed to get quote for DOGE"
    assert "price_usd" in quote_doge and quote_doge["price_usd"] > 0
    assert "source_exchange" in quote_doge
    print(f"  ✓ OKX/CEX Quote OK: {quote_doge['symbol']} @ ${quote_doge['price_usd']} (Source: {quote_doge['source_exchange']}, 24h: {quote_doge['change_24h_pct']}%)")

    # Test Solana Meme CA Quote (DexScreener)
    sol_ca = "7xKXtg2CW87d97TXJSDPBD5jBkheTqA83TZRuJosgAsU"
    quote_ca = await aggregator.fetch_token_quote(sol_ca)
    assert quote_ca is not None, f"Failed to get quote for CA {sol_ca}"
    assert quote_ca["price_usd"] > 0
    assert quote_ca["contract_address"] is not None
    print(f"  ✓ DexScreener CA Quote OK: {quote_ca['symbol']} ({quote_ca['token_name']}) @ ${quote_ca['price_usd']} (Network: {quote_ca['network']})")

asyncio.run(test_aggregator())

with TestClient(app) as client:
    # 2. Test GET /api/v1/watchlist/quote
    print("\n[2/5] Testing GET /api/v1/watchlist/quote ...")
    resp_quote = client.get("/api/v1/watchlist/quote?query=PEPE")
    assert resp_quote.status_code == 200, f"Quote failed: {resp_quote.text}"
    q = resp_quote.json().get("quote", {})
    assert "PEPE" in q.get("symbol", "")
    assert q.get("price_usd", 0) > 0
    print(f"  ✓ Quote Preview Endpoint OK: Found {q['symbol']} via {q['source_exchange']}")

    # 3. Test POST /api/v1/watchlist/add
    print("\n[3/5] Testing POST /api/v1/watchlist/add ...")
    # Add a CEX meme coin
    resp_add1 = client.post("/api/v1/watchlist/add", json={"query": "WIF"})
    assert resp_add1.status_code == 200, f"Add WIF failed: {resp_add1.text}"
    print("  ✓ Added Symbol 'WIF' to Watchlist")

    # Add an on-chain meme coin by CA
    test_ca = "A8C3xuqscfmyLrte3VMsqE4KzkTwGuy2S5mqdf26pump"
    resp_add2 = client.post("/api/v1/watchlist/add", json={"query": test_ca})
    assert resp_add2.status_code == 200, f"Add CA failed: {resp_add2.text}"
    print(f"  ✓ Added On-chain CA '{test_ca[:12]}...' to Watchlist")

    # 4. Test GET /api/v1/watchlist (verify live prices and items list)
    print("\n[4/5] Testing GET /api/v1/watchlist ...")
    resp_list = client.get("/api/v1/watchlist")
    assert resp_list.status_code == 200
    items = resp_list.json().get("items", [])
    assert len(items) >= 2, f"Expected at least 2 items, got {len(items)}"
    
    symbols_in_list = [it["symbol"] for it in items]
    print(f"  ✓ Watchlist retrieved: {len(items)} coins tracked -> {symbols_in_list[:5]}")
    for it in items[:3]:
        assert "price_usd" in it and it["price_usd"] is not None
        assert "source_exchange" in it
        assert "change_24h_pct" in it

    # Test DELETE /api/v1/watchlist/{symbol}
    resp_del = client.delete("/api/v1/watchlist/WIF")
    assert resp_del.status_code == 200, f"Delete failed: {resp_del.text}"
    print("  ✓ Delete item endpoint OK: Successfully deleted 'WIF' from Watchlist")

    # 5. Test Dashboard HTML contains Watchlist tab and interactive elements
    print("\n[5/5] Testing GET /dashboard HTML & JS elements ...")
    resp_dash = client.get("/dashboard")
    assert resp_dash.status_code == 200
    html = resp_dash.text
    assert 'id="mainTabWatchlist"' in html, "Missing mainTabWatchlist in Dashboard"
    assert 'id="watchlistSection"' in html, "Missing watchlistSection in Dashboard"
    assert 'id="watchlistSearchInput"' in html, "Missing watchlistSearchInput in Dashboard"
    assert 'id="watchlistTableBody"' in html, "Missing watchlistTableBody in Dashboard"
    assert 'loadWatchlistData()' in html, "Missing loadWatchlistData in Dashboard JS"
    assert 'quickPreviewQuote()' in html, "Missing quickPreviewQuote in Dashboard JS"
    print("  ✓ Dashboard HTML & JS delivery OK (Watchlist Tab & Meme price tracker integrated)")

print("\n==========================================================")
print("✅ ALL TESTS PASSED: Meme Pricing (OKX/DexScreener) & Watchlist verified successfully!")
print("==========================================================")
EOF
