#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Unified Scraper & Data Retention Engine
# Tests:
# 1. Contract Address (CA) Extraction Regex (Solana Base58 & EVM 0x)
# 2. Multi-source Ingestion: Macro Calendar, Spot ETF Flows, Mainstream News, DEX Trending
# 3. Value-based retention filtering (is_high_value flag & retention_days)
# 4. Automated Purge Garbage Collection (purging records older than N days)
# 5. Dashboard UI endpoints & Scraper Center rendering
# ==============================================================================

set -eo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

echo "=========================================================="
echo "🧪 Running Automated Tests: Unified Scraper & Data Retention"
echo "=========================================================="

uv run python - << 'EOF'
import sys
from fastapi.testclient import TestClient
from src.main import app
from src.modules.scraper.contract_extractor import extract_contract_address

# 1. Test Contract Address (CA) Extraction
print("\n[1/5] Testing Contract Address (CA) Extraction Regex ...")
sol_text = "Check out $CHILLGUY on Solana! CA: 7xKXtg2CW87d97TXJSDPBD5jBkheTqA83TZRuJosgAsU 100% burned"
evm_text = "New token on Base contract is 0x6982508145454Ce325dDbE47a25d4ec3d2311933 buy tax 0%"
noise_text = "Just chatting about Bitcoin and visiting website https://example.com/image.png"

sol_ca = extract_contract_address(sol_text)
assert sol_ca is not None and sol_ca["network"] == "SOLANA"
assert sol_ca["contract_address"] == "7xKXtg2CW87d97TXJSDPBD5jBkheTqA83TZRuJosgAsU"

evm_ca = extract_contract_address(evm_text)
assert evm_ca is not None and evm_ca["network"] == "EVM"
assert evm_ca["contract_address"].lower() == "0x6982508145454ce325ddbe47a25d4ec3d2311933"

noise_ca = extract_contract_address(noise_text)
assert noise_ca is None, f"Expected None for noise text, got {noise_ca}"
print("  ✓ CA Extraction OK: Successfully extracted Solana Base58 and EVM Hex addresses")

with TestClient(app) as client:
    # 2. Test Manual Data Ingestion across all sources
    print("\n[2/5] Testing POST /api/v1/scraper/trigger_ingest ...")
    resp_ingest = client.post("/api/v1/scraper/trigger_ingest")
    assert resp_ingest.status_code == 200, f"Ingest failed: {resp_ingest.text}"
    res = resp_ingest.json().get("results", {})
    assert res.get("articles_ingested", 0) > 0, "No articles ingested"
    assert res.get("meme_signals_ingested", 0) > 0, "No meme signals ingested"
    print(f"  ✓ Ingestion OK: Ingested {res['articles_ingested']} articles (Macro/ETF/News) and {res['meme_signals_ingested']} meme signals")

    # 3. Test Macro Calendar & ETF Flows API
    print("\n[3/5] Testing GET /api/v1/scraper/macro_and_etf ...")
    resp_macro = client.get("/api/v1/scraper/macro_and_etf?category=ALL")
    assert resp_macro.status_code == 200
    articles = resp_macro.json().get("articles", [])
    assert len(articles) > 0
    
    categories_found = set(a["category"] for a in articles)
    assert "MACRO_ECONOMIC" in categories_found, "Missing MACRO_ECONOMIC in results"
    assert "ETF_FLOW" in categories_found, "Missing ETF_FLOW in results"
    assert "ONCHAIN_FLOW" in categories_found, "Missing ONCHAIN_FLOW in results"
    
    # Check retention fields, citation source URLs, and archived full content
    for a in articles:
        assert "retention_days" in a and "is_high_value" in a and "days_until_purge" in a
        assert a.get("source_url") and a["source_url"].startswith("http"), f"Missing citation source_url for article: {a['title']}"
        assert a.get("full_content"), f"Missing archived full_content for article: {a['title']}"

    # Specifically check ONCHAIN_FLOW items (Telegram CEX Inflow/Outflow alerts)
    resp_onchain = client.get("/api/v1/scraper/macro_and_etf?category=ONCHAIN_FLOW")
    assert resp_onchain.status_code == 200
    flows = resp_onchain.json().get("articles", [])
    assert len(flows) >= 3, f"Expected at least 3 onchain flow alerts, found {len(flows)}"
    for f in flows:
        assert f.get("flow_direction") in ["CEX_DEPOSIT_DUMP_RISK", "CEX_WITHDRAW_ACCUMULATION", "STABLECOIN_INFLOW_PUMP", "WHALE_SWAP"]
        assert f.get("flow_volume_usd") and f["flow_volume_usd"] > 0
        assert f.get("from_entity") and f.get("to_entity")
        assert f.get("source_url") and "t.me" in f["source_url"]
    print(f"  ✓ On-Chain CEX Flow Alerts OK: Retrieved {len(flows)} flow alerts with CEX routing and proof URLs")
    print(f"  ✓ Macro & ETF API OK: Retrieved {len(articles)} items with verified proof URLs and full archived content")

    # 4. Test Meme Signals & Dex Trending API (with Platform filter)
    print("\n[4/6] Testing GET /api/v1/scraper/meme_signals ...")
    resp_meme = client.get("/api/v1/scraper/meme_signals?only_with_ca=true")
    assert resp_meme.status_code == 200
    signals = resp_meme.json().get("signals", [])
    assert len(signals) > 0, "No meme signals with CA found"
    
    for s in signals:
        assert s["contract_address"] is not None
        assert "hype_score" in s and "velocity_pct" in s
        assert s.get("source_url") and s["source_url"].startswith("http"), f"Missing proof source_url for meme: {s['token_symbol']}"
        assert s.get("raw_content"), f"Missing archived raw_content for meme: {s['token_symbol']}"
    print(f"  ✓ Meme Signals API OK: Retrieved {len(signals)} tokens with verified CA, citation URLs, and archived post text")

    # Test filtering by platform
    resp_plat = client.get("/api/v1/scraper/meme_signals?platform=Telegram")
    assert resp_plat.status_code == 200
    tg_signals = resp_plat.json().get("signals", [])
    for tgs in tg_signals:
        assert "Telegram" in tgs["source_platform"]
    print(f"  ✓ Platform Filtering OK: Filtered {len(tg_signals)} signals originating from Telegram")

    # 5. Test Monitored Community Alpha Directory (Forums & Groups)
    print("\n[5/6] Testing GET /api/v1/scraper/community_directory ...")
    resp_comm = client.get("/api/v1/scraper/community_directory")
    assert resp_comm.status_code == 200
    communities = resp_comm.json().get("communities", [])
    assert len(communities) >= 5, f"Expected at least 5 tracked communities, found {len(communities)}"
    
    platforms_found = set(c["platform"] for c in communities)
    assert "TELEGRAM" in platforms_found
    assert "REDDIT" in platforms_found
    assert "4CHAN" in platforms_found
    assert "TWITTER" in platforms_found
    print(f"  ✓ Monitored Community Directory OK: Scanned {len(communities)} communities across {platforms_found}")

    # 6. Test Retention Stats & Purge Functionality
    print("\n[6/6] Testing Retention Stats & Purge Stale Data ...")
    resp_stats = client.get("/api/v1/scraper/stats")
    assert resp_stats.status_code == 200
    stats = resp_stats.json()
    assert stats["total_articles"] > 0
    assert "high_value_articles" in stats
    print(f"  ✓ Storage Stats OK: Total Articles = {stats['total_articles']}, High-Value = {stats['high_value_articles']}")

    # Test Purge older than 100 days (should be safe and return counts)
    resp_purge = client.post("/api/v1/scraper/purge_stale", json={"max_days": 100})
    assert resp_purge.status_code == 200
    purge_json = resp_purge.json()
    assert "details" in purge_json
    print(f"  ✓ Purge Functionality OK: Successfully executed retention cleanup")

    # Test Dashboard HTML contains Scraper Center elements
    resp_dash = client.get("/dashboard")
    assert resp_dash.status_code == 200
    html = resp_dash.text
    assert 'id="toggleScraperCenter"' in html, "Missing toggleScraperCenter in Dashboard"
    assert 'id="scraperCenterSection"' in html, "Missing scraperCenterSection in Dashboard"
    assert 'id="macroNewsContainer"' in html, "Missing macroNewsContainer in Dashboard"
    assert 'id="memeSignalsTableBody"' in html, "Missing memeSignalsTableBody in Dashboard"
    assert 'id="scraperTabCommunity"' in html, "Missing scraperTabCommunity in Dashboard"
    assert 'id="communityDirectoryContainer"' in html, "Missing communityDirectoryContainer in Dashboard"
    assert 'quickPurgeDays(' in html, "Missing quickPurgeDays in Dashboard JS"
    assert 'loadMacroNews()' in html, "Missing loadMacroNews in Dashboard JS"
    assert 'id="archivedContentModal"' in html, "Missing archivedContentModal in Dashboard HTML"
    assert 'openArticleArchiveModal(' in html, "Missing openArticleArchiveModal in Dashboard JS"
    assert 'openMemeArchiveModal(' in html, "Missing openMemeArchiveModal in Dashboard JS"
    assert 'copyArchivedContent()' in html, "Missing copyArchivedContent in Dashboard JS"
    assert 'btnMacroOnchain' in html, "Missing btnMacroOnchain in Dashboard HTML"
    assert 'filterMacroCategory(' in html, "Missing filterMacroCategory in Dashboard JS"
    print("  ✓ Dashboard HTML & JS delivery OK (Scraper Center, Community Directory, CEX Flows, Archived Content Modal & Proof Links fully integrated)")

print("\n==========================================================")
print("✅ ALL TESTS PASSED: Unified Scraper & Data Retention Engine successfully verified!")
print("==========================================================")
EOF
