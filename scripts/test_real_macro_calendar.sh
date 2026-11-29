#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Real Macro Calendar (ForexFactory feed)
# Exercises:
#   1. Feed parsing: High/Medium kept, Low/Holiday dropped, release time converted to UTC, "USD CPI m/m" titles
#   2. Network failure returns [] - the synthetic calendar generator is gone
#   3. Ingestion stores each (title, release time) once and fills the actual value later
#   4. News-day regime and the +/-2h lockout react ONLY to USD HIGH events from the real calendar
#      (EUR HIGH events, generic crypto news and legacy synthetic MACRO_ECONOMIC rows are ignored)
#   5. Live feed smoke test (skipped with a warning if the network is unavailable)
#
# Runs inside a rolled-back DB transaction (no real data is modified).
# Usage: bash scripts/test_real_macro_calendar.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "======================================================================"
echo "📅 REAL MACRO CALENDAR TEST SUITE"
echo "======================================================================"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio, inspect, logging
from datetime import datetime, timedelta, timezone

logging.disable(logging.WARNING)

from sqlalchemy import select
from risk_test_harness import sandbox_session
from src.database.models import MarketIntelligenceArticle
from src.modules.scraper import multi_source_scraper as mss
from src.modules.scraper.service import ScraperService
from src.modules.risk.macro_sensor import MacroVolatilitySensor, macro_sensor


def sample_feed(release: datetime):
    et = release.astimezone(timezone(timedelta(hours=-5))).isoformat()
    return [
        {"title": "CPI m/m", "country": "USD", "date": et, "impact": "High", "forecast": "0.3%", "previous": "0.4%"},
        {"title": "Retail Sales m/m", "country": "USD", "date": et, "impact": "Medium", "forecast": "0.2%", "previous": "0.1%"},
        {"title": "Building Permits", "country": "USD", "date": et, "impact": "Low", "forecast": "", "previous": ""},
        {"title": "Bank Holiday", "country": "GBP", "date": et, "impact": "Holiday", "forecast": "", "previous": ""},
        {"title": "CPI Flash Estimate y/y", "country": "EUR", "date": et, "impact": "High", "forecast": "2.1%", "previous": "2.0%"},
    ]


def test_parse():
    release = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(hours=1)
    rows = mss.parse_forex_factory_events(sample_feed(release))
    titles = [r["title"] for r in rows]
    assert titles == ["USD CPI m/m", "USD Retail Sales m/m", "EUR CPI Flash Estimate y/y"], titles
    cpi = rows[0]
    assert cpi["category"] == "FOREX_FACTORY_CALENDAR" and cpi["impact_level"] == "HIGH"
    assert cpi["published_at"] == release, f"UTC conversion wrong: {cpi['published_at']} vs {release}"
    assert cpi["forex_forecast"] == "0.3%" and cpi["forex_actual"] is None
    print("✅ [1] Feed parsing keeps High/Medium, drops Low/Holiday, converts to UTC")


async def test_failure_returns_empty():
    src = inspect.getsource(mss.MultiSourceScraper.fetch_macro_economic_calendar)
    assert "date_offset_hours" not in src and "macro_feed" not in src, "synthetic calendar code must be gone"
    orig = mss.FOREX_FACTORY_WEEKLY_URL
    mss.FOREX_FACTORY_WEEKLY_URL = "http://127.0.0.1:9/unreachable.json"
    try:
        assert await mss.MultiSourceScraper(timeout=2.0).fetch_macro_economic_calendar() == []
    finally:
        mss.FOREX_FACTORY_WEEKLY_URL = orig
    print("✅ [2] Network failure returns [] (no synthetic events)")


async def test_ingest_dedupe():
    release = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(hours=3)
    feed = mss.parse_forex_factory_events(sample_feed(release))
    async with sandbox_session() as s:
        svc = ScraperService(session=s)
        async def empty(): return []
        calls = {"n": 0}
        async def calendar():
            calls["n"] += 1
            rows = [dict(r) for r in feed]
            if calls["n"] == 2:
                rows[0]["forex_actual"] = "0.5%"
            return rows
        svc.scraper.fetch_macro_economic_calendar = calendar
        for name in ("fetch_etf_flows", "fetch_mainstream_crypto_news", "fetch_onchain_flow_alerts", "fetch_dex_and_meme_signals"):
            setattr(svc.scraper, name, empty)
        await svc.ingest_all_sources()
        await svc.ingest_all_sources()
        rows = (await s.execute(select(MarketIntelligenceArticle).where(
            MarketIntelligenceArticle.category == "FOREX_FACTORY_CALENDAR",
            MarketIntelligenceArticle.published_at == release,
        ))).scalars().all()
        assert len(rows) == 3, f"each event must be stored once, got {len(rows)}"
        cpi = next(r for r in rows if r.title == "USD CPI m/m")
        assert cpi.forex_actual == "0.5%", "actual value filled in on a later fetch"
    print("✅ [3] Ingestion de-duplicates events and fills in the actual value later")


async def test_detectors():
    async with sandbox_session() as s:
        # The harness patches only the macro_sensor instance; the class methods below are the real detectors
        now = datetime.now(timezone.utc)
        in_1h = now + timedelta(hours=1)
        def art(title, cat, when, impact="HIGH"):
            return MarketIntelligenceArticle(category=cat, impact_level=impact, source_name="RiskTest", title=title,
                                             published_at=when, expires_at=when + timedelta(days=1))
        s.add_all([
            art("EUR CPI Flash Estimate y/y", "FOREX_FACTORY_CALENDAR", in_1h),
            art("Lịch Vĩ Mô: Non-Farm Employment Change (synthetic)", "MACRO_ECONOMIC", in_1h),
            art("FOMC hint sends BTC higher", "CRYPTO_NEWS", in_1h),
        ])
        await s.commit()
        detector = MacroVolatilitySensor()
        heads = await MacroVolatilitySensor.find_high_impact_macro_headlines(s, now)
        assert not any(h.startswith("EUR") or "synthetic" in h or "BTC" in h for h in heads), heads
        st = await detector.check_macro_market_condition(s)
        assert not st["is_storm_active"], f"non-USD / synthetic events must not lock trading: {st['trip_reason']}"

        s.add(art("USD CPI m/m", "FOREX_FACTORY_CALENDAR", in_1h))
        await s.commit()
        heads = await MacroVolatilitySensor.find_high_impact_macro_headlines(s, now)
        assert "USD CPI m/m" in heads, heads
        st = await MacroVolatilitySensor().check_macro_market_condition(s)
        assert st["is_storm_active"] and st["trip_reason"].startswith("HIGH_IMPACT_MACRO_NEWS"), st
    print("✅ [4] News-day and ±2h lockout react only to USD HIGH calendar events")


async def test_live_feed():
    rows = await mss.MultiSourceScraper(timeout=10.0).fetch_macro_economic_calendar()
    if not rows:
        print("⚠️  [5] Live ForexFactory feed unavailable (network?) - smoke test skipped")
        return
    usd_high = [r for r in rows if r["title"].startswith("USD ") and r["impact_level"] == "HIGH"]
    print(f"✅ [5] Live feed: {len(rows)} High/Medium events this week, {len(usd_high)} USD HIGH (e.g. {usd_high[0]['title'] if usd_high else '-'})")


async def main():
    test_parse()
    await test_failure_returns_empty()
    await test_ingest_dedupe()
    await test_detectors()
    await test_live_feed()
    print("🎉 ALL REAL MACRO CALENDAR TESTS PASSED")

asyncio.run(main())
EOF
