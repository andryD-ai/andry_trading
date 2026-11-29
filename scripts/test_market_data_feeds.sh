#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Real Market Data Feeds (ETF / news / on-chain)
# Exercises (sources simulated; live RSS + keyed APIs only in the smoke step):
#   1. RSS parsing: tracking params stripped, off-topic Decrypt items dropped, high-impact keywords, symbols
#   2. SoSoValue ETF summary: latest unsettled (null) day skipped, impact thresholds, title / amount
#   3. Etherscan classification: stablecoin into exchange, ETH out of exchange, same-exchange shuffles ignored,
#      below-threshold / other tokens ignored, duplicates by tx hash
#   4. mempool.space large BTC transactions; exchange wallet setting formats
#   5. No key -> no ETF / Etherscan request; keys sent correctly and redacted from logs
#   6. Ingestion stores each item once (ETF by title, news / on-chain by URL)
#   7. Legacy synthetic rows are filtered out of dashboards / context; forecast is NEUTRAL without real ETF data
#   8. Live smoke: RSS feeds reachable (and SoSoValue / Etherscan when keys are configured)
#
# Runs inside a rolled-back DB transaction (no real data is modified).
# Usage: bash scripts/test_market_data_feeds.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "======================================================================"
echo "📡 REAL MARKET DATA FEEDS TEST SUITE"
echo "======================================================================"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio, logging, time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

logging.disable(logging.WARNING)

from risk_test_harness import sandbox_session
from src.database.models import MarketIntelligenceArticle
from src.integrations.market_data import feeds as F
from src.modules.scraper.service import ScraperService

SOSO, ETHS = "SOSO-SECRET-KEY-1", "ETHERSCAN-SECRET-KEY-2"
BINANCE14 = "0x28c6c06298d514db089934071355e5743bf21d60"
BINANCE15 = "0x21a31ee1afc51d94c2efccaa2092ad1028285549"
COINBASE = "0xa9d1e08c7793af67e9d92fe308d5697fb81d3e43"
USDT = "0xdac17f958d2ee523a2206206994597c13d831ec7"


def test_rss():
    xml = """<rss><channel>
      <item><title>Bitcoin ETF approved by SEC </title><link>https://www.coindesk.com/a?utm_source=rss&amp;id=7</link>
        <pubDate>Sat, 28 Nov 2026 10:00:00 +0000</pubDate><description>&lt;p&gt;BTC jumps&lt;/p&gt;</description></item>
      <item><title>New AI model beats benchmark</title><link>https://decrypt.co/b</link><pubDate>Sat, 28 Nov 2026 09:00:00 +0000</pubDate></item>
    </channel></rss>"""
    rows = F.parse_rss(xml, "CoinDesk")
    assert len(rows) == 2 and rows[0]["source_url"] == "https://www.coindesk.com/a?id=7", rows[0]["source_url"]
    assert rows[0]["impact_level"] == "HIGH" and "BTC" in rows[0]["symbols_mentioned"] and rows[0]["summary"] == "BTC jumps"
    assert rows[0]["published_at"] == datetime(2026, 11, 28, 10, 0, tzinfo=timezone.utc)
    assert len(F.parse_rss(xml, "Decrypt")) == 1, "off-topic Decrypt items are dropped"
    print("✅ [1] RSS: tracking stripped, HTML removed, high-impact + symbols detected, off-topic Decrypt dropped")


def test_etf():
    payload = {"code": 0, "data": [
        {"date": "2026-11-28", "total_net_inflow": None},
        {"date": "2026-11-27", "total_net_inflow": "-412500000", "total_net_assets": "98700000000"},
        {"date": "2026-11-26", "total_net_inflow": "50000000"},
    ]}
    row = F.parse_etf_summary(payload, "BTC")
    assert row["etf_net_inflow_usd"] == Decimal("-412500000.0") and row["impact_level"] == "HIGH"
    assert "2026-11-27" in row["title"] and "-$412.5M" in row["title"] and row["source_name"] == "SoSoValue"
    small = F.parse_etf_summary({"data": {"list": [{"date": "2026-11-27", "total_net_inflow": 80e6}]}}, "ETH")
    assert small["impact_level"] == "LOW" and "Ethereum" in small["title"]
    print("✅ [2] ETF: unsettled day skipped, -$412.5M HIGH, nested list shapes handled")


def test_onchain():
    wallets = F.parse_exchange_wallets("")
    ts = str(int(time.time()))
    rows = [
        {"hash": "0x1", "from": "0xabc", "to": BINANCE14, "contractAddress": USDT, "value": str(25_000_000 * 10**6), "timeStamp": ts},
        {"hash": "0x1", "from": "0xabc", "to": BINANCE14, "contractAddress": USDT, "value": str(25_000_000 * 10**6), "timeStamp": ts},
        {"hash": "0x2", "from": COINBASE, "to": "0xdef", "contractAddress": "", "value": str(6000 * 10**18), "timeStamp": ts},
        {"hash": "0x3", "from": BINANCE14, "to": BINANCE15, "contractAddress": "", "value": str(90000 * 10**18), "timeStamp": ts},
        {"hash": "0x4", "from": "0xabc", "to": BINANCE14, "contractAddress": USDT, "value": str(2_000_000 * 10**6), "timeStamp": ts},
        {"hash": "0x5", "from": "0xabc", "to": BINANCE14, "contractAddress": "0xother", "value": str(10**30), "timeStamp": ts},
    ]
    out = {r["source_url"].rsplit("/", 1)[-1]: r for r in F.classify_transfers(rows, wallets, eth_price=3000.0, min_usd=10e6)}
    assert set(out) == {"0x1", "0x2"}, set(out)
    assert out["0x1"]["flow_direction"] == "STABLECOIN_INFLOW_PUMP" and out["0x1"]["to_entity"] == "Binance"
    assert out["0x2"]["flow_direction"] == "CEX_WITHDRAW_ACCUMULATION" and out["0x2"]["impact_level"] == "MEDIUM"
    btc = F.classify_btc_mempool([{"txid": "aa", "value": 600 * 10**8}, {"txid": "bb", "value": 10 * 10**8}], 60000.0, 500)
    assert len(btc) == 1 and btc[0]["flow_direction"] == "WHALE_SWAP"
    assert F.parse_exchange_wallets("OKX:0xAbC,Kraken:0xdef") == {"0xabc": "OKX", "0xdef": "Kraken"}
    assert F.parse_exchange_wallets('{"0xAAA": "Bybit"}') == {"0xaaa": "Bybit"}
    print("✅ [3] On-chain: USDT inflow / ETH withdrawal classified; internal shuffle, small, other tokens, duplicates ignored")
    print("✅ [4] mempool large BTC tx; wallet setting formats (Label:0x.. and JSON)")


async def test_keys():
    calls = []
    async def get(url, params=None, headers=None):
        calls.append((url, params, headers))
        if "sosovalue" in url:
            raise RuntimeError(f"boom {headers['x-soso-api-key']}")
        return {"result": []} if "etherscan" in url else []
    nokey = F.RealMarketFeeds("", "", http_get=get)
    assert await nokey.fetch_etf_flows() == [] and not calls, "no SoSoValue request without a key"
    await nokey.fetch_onchain_flows({"0x1": "X"}, 3000.0, 60000.0)
    assert all("etherscan" not in c[0] for c in calls), "no Etherscan request without a key"
    logged = []
    keyed = F.RealMarketFeeds(SOSO, ETHS, http_get=get)
    with patch.object(F.logger, "warning", lambda *a, **k: logged.append((a, k))):
        await keyed.fetch_etf_flows()
        await keyed.fetch_onchain_flows({"0x1": "X"}, 3000.0, 60000.0)
    assert any(c[2] and c[2].get("x-soso-api-key") == SOSO for c in calls)
    assert any(c[1] and c[1].get("apikey") == ETHS for c in calls if "etherscan" in c[0])
    assert logged and all(SOSO not in str(x) for x in logged), f"key leaked: {logged}"
    print("✅ [5] No key -> no request; keys sent in header / param and redacted from logs")


async def test_ingest_and_filter():
    async with sandbox_session() as s:
        now = datetime.now(timezone.utc)
        svc = ScraperService(session=s)
        news = [{"category": "CRYPTO_NEWS", "impact_level": "MEDIUM", "source_name": "CoinDesk", "source_url": "https://x/riskt-1",
                 "title": "RISKTEST news", "summary": "", "published_at": now, "expires_at": now + timedelta(days=2)}]
        etf = [{"category": "ETF_FLOW", "impact_level": "HIGH", "source_name": "SoSoValue", "source_url": "https://s",
                "title": "RISKTEST Spot Bitcoin ETF (US) 2026-11-27: dòng tiền ròng -$412.5M", "summary": "",
                "etf_net_inflow_usd": Decimal("-412500000"), "published_at": now, "expires_at": now + timedelta(days=2)}]
        async def f_news(): return [dict(x) for x in news]
        async def f_etf(): return [dict(x) for x in etf]
        async def f_none(): return []
        svc.scraper.fetch_mainstream_crypto_news = f_news
        svc.scraper.fetch_etf_flows = f_etf
        svc.scraper.fetch_onchain_flow_alerts = f_none
        c1 = await svc.refresh_market_feeds()
        c2 = await svc.refresh_market_feeds()
        assert c1["news"] == 1 and c1["etf"] == 1 and c2 == {"news": 0, "onchain": 0, "etf": 0}, (c1, c2)
        print("✅ [6] Each news / ETF item stored once across refreshes")

        s.add(MarketIntelligenceArticle(category="ETF_FLOW", impact_level="HIGH", source_name="Farside Investors / Bloomberg",
                                        source_url="https://farside.co.uk/btc/", title="RISKTEST legacy fake +$385.2M",
                                        etf_net_inflow_usd=Decimal("385200000"), published_at=now, expires_at=now + timedelta(days=2)))
        await s.commit()
        arts = await svc.get_macro_and_etf_news(limit=200)
        titles = {a["title"] for a in arts}
        assert "RISKTEST legacy fake +$385.2M" not in titles and any("RISKTEST Spot Bitcoin" in t for t in titles)
        print("✅ [7a] Legacy synthetic rows filtered out; real SoSoValue rows shown")
    async with sandbox_session() as s:
        from sqlalchemy import update
        await s.execute(update(MarketIntelligenceArticle).where(MarketIntelligenceArticle.category == "ETF_FLOW",
                                                                MarketIntelligenceArticle.source_name == "SoSoValue")
                        .values(category="ETF_FLOW_HIDDEN_FOR_TEST"))
        fc = (await ScraperService(session=s).get_upcoming_macro_and_forecast())["forecast"]
        assert fc["bias"] == "NEUTRAL" and fc["confidence_pct"] == 0, fc
        print("✅ [7b] No real ETF data -> forecast NEUTRAL (no fake bias)")


async def test_live():
    rows = await F.RealMarketFeeds("", "").fetch_news()
    if not rows:
        print("⚠️  [8] RSS feeds unreachable (network?) - live smoke skipped")
    else:
        srcs = sorted({r["source_name"] for r in rows})
        print(f"✅ [8a] Live RSS: {len(rows)} headlines from {', '.join(srcs)}")
    keyed = F.RealMarketFeeds()
    st = keyed.key_status()
    if st["sosovalue_key_configured"]:
        etf = await keyed.fetch_etf_flows()
        print(f"✅ [8b] Live SoSoValue: {[r['title'] for r in etf]}")
    if st["etherscan_key_configured"]:
        flows = await keyed.fetch_onchain_flows(F.parse_exchange_wallets(""), 3000.0, 0.0)
        print(f"✅ [8c] Live Etherscan reachable ({len(flows)} large flows in the latest transfers)")
    if not st["sosovalue_key_configured"] or not st["etherscan_key_configured"]:
        print("⚠️  [8] SOSOVALUE_API_KEY / ETHERSCAN_API_KEY not configured - keyed live checks skipped (docs/15_market_data_api_keys.md)")


async def main():
    test_rss()
    test_etf()
    test_onchain()
    await test_keys()
    await test_ingest_and_filter()
    await test_live()
    print("🎉 ALL MARKET DATA FEED TESTS PASSED")

asyncio.run(main())
EOF
