#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Official Macro Actual Values (BLS / BEA / Fed) + MACRO_NEWS data modes
# Exercises (all publisher responses simulated, no network unless keys are configured for step 8):
#   1. Indicator mapping and reference period (previous month / previous quarter, January rollover)
#   2. BLS: CPI m/m and y/y from index levels, NFP change, unemployment level; last month's data is never used
#   3. BEA: PCE / Core PCE m/m lines and GDP q/q
#   4. Fed: FOMC statement upper bound incl. fractions ("3-3/4 to 4 percent")
#   5. Missing key -> no request, source skipped; API keys are redacted from logs
#   6. Poller stores the actual on the calendar row once; GDP revisions wait for a changed value
#   7. Strategy modes: strong surprise + price agrees -> early, full size; strong surprise vs price -> skip;
#      in line / no data / mixed data -> price-only after 3 minutes with 50% size
#   8. Live API smoke test (only when BLS_API_KEY / BEA_API_KEY are configured)
#
# Runs inside a rolled-back DB transaction (no real data is modified).
# Usage: bash scripts/test_macro_actual_data.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "======================================================================"
echo "🏛️  OFFICIAL MACRO ACTUAL VALUES TEST SUITE"
echo "======================================================================"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio, logging
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

logging.disable(logging.WARNING)

from sqlalchemy import select
from risk_test_harness import sandbox_session, make_portfolio
from src.database.models import ExchangeOrder, MarketIntelligenceArticle
from src.integrations.macro import official_sources as osrc
from src.integrations.macro.official_sources import OfficialMacroFetcher, match_indicator, expected_period
from src.modules.strategies import macro_actuals
from src.modules.strategies.macro_news import Candle, MacroNewsStrategy, surprise_assessment
from src.modules.settings.service import TradeSettingsService

SMALL = {"CAPITAL_MEMECOIN_USD": 200.0, "CAPITAL_STABLECOIN_USD": 1000.0, "CAPITAL_MARGIN_USD": 300.0}
FAKE_BLS, FAKE_BEA = "BLSKEY-SECRET-123", "BEAKEY-SECRET-456"


def bls_payload(series_values):
    """series_values: {(year, month): value}"""
    data = [{"year": str(y), "period": f"M{m:02d}", "value": str(v)} for (y, m), v in sorted(series_values.items(), reverse=True)]
    return {"status": "REQUEST_SUCCEEDED", "Results": {"series": [{"seriesID": "X", "data": data}]}}


def test_mapping():
    assert match_indicator("USD CPI m/m").series == "CUSR0000SA0"
    assert match_indicator("USD Core PCE Price Index m/m").bea_line == "excluding food and energy"
    assert match_indicator("USD Prelim GDP q/q").frequency == "Q"
    assert match_indicator("USD FOMC Statement") is None
    assert expected_period(datetime(2026, 12, 10, 13, 30, tzinfo=timezone.utc), "M") == "2026M11"
    assert expected_period(datetime(2027, 1, 15, 13, 30, tzinfo=timezone.utc), "M") == "2026M12"
    assert expected_period(datetime(2026, 10, 29, 12, 30, tzinfo=timezone.utc), "Q") == "2026Q3"
    print("✅ [1] Indicator mapping and reference periods (incl. January rollover)")


async def test_bls():
    release = datetime(2026, 12, 10, 13, 30, tzinfo=timezone.utc)
    responses = {}
    async def post(url, json):
        assert json["registrationkey"] == FAKE_BLS
        return responses[json["seriesid"][0]]
    f = OfficialMacroFetcher(FAKE_BLS, FAKE_BEA, http_post=post)
    responses["CUSR0000SA0"] = bls_payload({(2026, 11): 330.330, (2026, 10): 329.0, (2025, 11): 321.0})
    v = await f.fetch(match_indicator("USD CPI m/m"), release)
    assert v.display == "0.4%" and v.period == "2026M11", v
    responses["CUUR0000SA0"] = bls_payload({(2026, 11): 330.0, (2026, 10): 329.0, (2025, 11): 321.0})
    v = await f.fetch(match_indicator("USD CPI y/y"), release)
    assert v.display == "2.8%", v
    responses["CES0000000001"] = bls_payload({(2026, 11): 160210.0, (2026, 10): 160000.0})
    v = await f.fetch(match_indicator("USD Non-Farm Employment Change"), release)
    assert v.display == "210K" and v.value == 210, v
    responses["LNS14000000"] = bls_payload({(2026, 11): 4.2, (2026, 10): 4.1})
    assert (await f.fetch(match_indicator("USD Unemployment Rate"), release)).display == "4.2%"
    responses["CUSR0000SA0"] = bls_payload({(2026, 10): 329.0, (2026, 9): 328.0})   # November not published yet
    assert await f.fetch(match_indicator("USD CPI m/m"), release) is None, "last month's number must never be used"
    print("✅ [2] BLS: CPI m/m 0.4%, y/y 2.8%, NFP 210K, unemployment 4.2%; unpublished month -> None")


async def test_bea():
    pce_release = datetime(2026, 12, 23, 13, 30, tzinfo=timezone.utc)
    gdp_release = datetime(2026, 10, 29, 12, 30, tzinfo=timezone.utc)
    async def get(url, params=None):
        assert params["UserID"] == FAKE_BEA
        if params["TableName"] == "T20807":
            return {"BEAAPI": {"Results": {"Data": [
                {"TimePeriod": "2026M11", "LineNumber": "1", "LineDescription": "PCE price index", "DataValue": "0.2"},
                {"TimePeriod": "2026M11", "LineNumber": "25", "LineDescription": "PCE excluding food and energy", "DataValue": "0.3"},
                {"TimePeriod": "2026M10", "LineNumber": "1", "LineDescription": "PCE price index", "DataValue": "0.1"},
            ]}}}
        return {"BEAAPI": {"Results": {"Data": [{"TimePeriod": "2026Q3", "LineNumber": "1", "LineDescription": "Gross domestic product", "DataValue": "3.1"}]}}}
    f = OfficialMacroFetcher(FAKE_BLS, FAKE_BEA, http_get=get)
    assert (await f.fetch(match_indicator("USD PCE Price Index m/m"), pce_release)).display == "0.2%"
    assert (await f.fetch(match_indicator("USD Core PCE Price Index m/m"), pce_release)).display == "0.3%"
    assert (await f.fetch(match_indicator("USD Advance GDP q/q"), gdp_release)).display == "3.1%"
    print("✅ [3] BEA: PCE 0.2%, Core PCE 0.3%, GDP q/q 3.1%")


async def test_fed():
    release = datetime(2026, 12, 16, 19, 0, tzinfo=timezone.utc)
    # Same layout as the real feed: link / pubDate wrapped in CDATA, other items before the statement
    rss = ("<rss><channel><item><title>Minutes of the Board&#39;s discount rate meetings</title>"
           "<link><![CDATA[https://www.federalreserve.gov/m.htm]]></link><pubDate><![CDATA[Wed, 16 Dec 2026 19:00:00 GMT]]></pubDate></item>"
           "<item><title>Federal Reserve issues FOMC statement</title><link><![CDATA[https://www.federalreserve.gov/x.htm]]></link>"
           "<pubDate><![CDATA[Wed, 16 Dec 2026 19:00:00 GMT]]></pubDate></item></channel></rss>")
    page = "<p>the Committee decided to lower the target range for the federal funds rate to 3-3/4 to 4 percent.</p>"
    async def get(url, params=None):
        assert url in (osrc.FED_RSS_URL, "https://www.federalreserve.gov/x.htm"), url
        return rss if url == osrc.FED_RSS_URL else page
    v = await OfficialMacroFetcher("", "", http_get=get).fetch(match_indicator("USD Federal Funds Rate"), release)
    assert v.display == "4.00%" and v.source == "FED", v
    assert osrc.parse_fed_statement_upper_bound("maintain the target range for the federal funds rate at 4-1/4 to 4-1/2 percent") == 4.5
    print("✅ [4] Fed statement parsed (3-3/4 to 4 percent -> upper bound 4.00%), no key needed")


async def test_keys_and_redaction():
    calls = {"n": 0}
    async def post(url, json):
        calls["n"] += 1
        raise RuntimeError(f"HTTP 500 for request with key {json['registrationkey']}")
    no_key = OfficialMacroFetcher("", "", http_post=post)
    assert not no_key.can_fetch(match_indicator("USD CPI m/m")) and await no_key.fetch(match_indicator("USD CPI m/m"), datetime.now(timezone.utc)) is None
    assert calls["n"] == 0, "no request may be sent without a key"
    f = OfficialMacroFetcher(FAKE_BLS, FAKE_BEA, http_post=post)
    logged = []
    with patch.object(osrc.logger, "warning", lambda *a, **k: logged.append((a, k))):
        assert await f.fetch(match_indicator("USD CPI m/m"), datetime.now(timezone.utc)) is None
    assert logged and all(FAKE_BLS not in str(x) for x in logged), f"key leaked in log: {logged}"
    print("✅ [5] Missing key -> no request; API key redacted from error logs")


async def test_poller():
    macro_actuals.reset_state()
    async with sandbox_session() as s:
        now = datetime.now(timezone.utc)
        cpi = MarketIntelligenceArticle(category="FOREX_FACTORY_CALENDAR", impact_level="HIGH", source_name="RiskTest",
                                        title="USD CPI m/m", forex_forecast="0.3%", published_at=now - timedelta(minutes=1),
                                        expires_at=now + timedelta(days=1))
        gdp = MarketIntelligenceArticle(category="FOREX_FACTORY_CALENDAR", impact_level="HIGH", source_name="RiskTest",
                                        title="USD Prelim GDP q/q", forex_forecast="3.0%", published_at=now + timedelta(minutes=2),
                                        expires_at=now + timedelta(days=1))
        s.add_all([cpi, gdp]); await s.commit()
        calls = {"cpi": 0}
        class Fake(OfficialMacroFetcher):
            async def fetch(self, spec, release, now=None):
                if spec.series == "CUSR0000SA0":
                    calls["cpi"] += 1
                    return osrc.ActualValue(0.5, "0.5%", "2026M11", "BLS", spec.series)
                return osrc.ActualValue(2.8, "2.8%", "2026Q3", "BEA", spec.series)
        fake = Fake(FAKE_BLS, FAKE_BEA)
        assert await macro_actuals.poll_actual_values(s, now, fake) == 1
        await s.refresh(cpi)
        assert cpi.forex_actual == "0.5%" and "BLS CUSR0000SA0" in (cpi.full_content or "")
        await macro_actuals.poll_actual_values(s, now + timedelta(seconds=30), fake)
        assert calls["cpi"] == 1, "stored actual is not fetched again"
        # GDP revision: pre-release snapshot 2.8, same value right after release -> wait; after 3 min accept
        macro_actuals._last_poll.clear()
        assert await macro_actuals.poll_actual_values(s, now + timedelta(minutes=2, seconds=30), fake) == 0
        await s.refresh(gdp); assert gdp.forex_actual is None, "unchanged revision value must not be taken at once"
        macro_actuals._last_poll.clear()
        assert await macro_actuals.poll_actual_values(s, now + timedelta(minutes=5, seconds=30), fake) == 1
        await s.refresh(gdp); assert gdp.forex_actual == "2.8%"
    print("✅ [6] Poller stores actual + source once; GDP revisions wait for a change / grace period")


def candles_strong_down(release):
    return [Candle(release, 100.3, 99.7, 99.8), Candle(release + timedelta(minutes=1), 99.8, 99.4, 99.5)]


def candles_weak_up(release):
    return [Candle(release, 100.6, 99.9, 100.1), Candle(release + timedelta(minutes=1), 100.3, 99.4, 99.6),
            Candle(release + timedelta(minutes=2), 100.2, 99.7, 100.0), Candle(release + timedelta(minutes=3), 100.3, 100.0, 100.2),
            Candle(release + timedelta(minutes=4), 100.95, 100.0, 100.9)]


async def run_strategy(events, series, minutes_after):
    async with sandbox_session() as s:
        TradeSettingsService._cache.update(SMALL)
        port = await make_portfolio(s, 1500.0)
        release = (datetime.now(timezone.utc) - timedelta(minutes=30)).replace(second=0, microsecond=0)
        for title, actual, forecast in events:
            s.add(MarketIntelligenceArticle(category="FOREX_FACTORY_CALENDAR", impact_level="HIGH", source_name="RiskTest",
                                            title=title, forex_actual=actual, forex_forecast=forecast,
                                            published_at=release, expires_at=release + timedelta(days=1)))
        await s.commit()
        candles = series(release)
        async def fetcher(symbol, start):
            return candles
        strat = MacroNewsStrategy(s, portfolio_name=port.name, candle_fetcher=fetcher)
        plan = await strat.run_once(now=release + timedelta(minutes=minutes_after, seconds=10))
        notional = None
        if plan is not None:
            o = (await s.execute(select(ExchangeOrder).where(ExchangeOrder.plan_id == plan.id))).scalars().all()
            notional = sum(float(x.notional_usd) for x in o)
            return plan.direction, float(plan.allocation_pct), notional
        return None


async def test_strategy_modes():
    hot_cpi = [("USD CPI m/m", "0.5%", "0.3%")]          # clear upside surprise -> bearish for crypto
    strong = await run_strategy(hot_cpi, candles_strong_down, 2)
    assert strong is not None and strong[0] == "BEARISH" and strong[1] == 100.0 and strong[2] <= 40.0 + 1e-6, strong
    print(f"✅ [7a] Strong surprise + price agrees: entered at T+2m (1-minute range), full size ${strong[2]:.0f}")

    conflict = await run_strategy(hot_cpi, candles_weak_up, 5)
    assert conflict is None, "strong surprise against the price move must be skipped"
    print("✅ [7b] Strong surprise but price moves the other way -> skipped")

    inline = [("USD CPI m/m", "0.3%", "0.3%")]
    assert await run_strategy(inline, candles_weak_up, 2) is None, "in-line data waits for the 3-minute range"
    weak = await run_strategy(inline, candles_weak_up, 5)
    assert weak is not None and weak[0] == "BULLISH" and weak[1] == 50.0 and weak[2] <= 20.0 + 1e-6, weak
    nodata = await run_strategy([("USD CPI m/m", None, "0.3%")], candles_weak_up, 5)
    assert nodata is not None and nodata[1] == 50.0 and nodata[2] <= 20.0 + 1e-6, nodata
    mode, _, _ = surprise_assessment([type("E", (), {"title": "USD CPI m/m", "forex_actual": "0.5%", "forex_forecast": "0.3%"})(),
                                      type("E", (), {"title": "USD Unemployment Rate", "forex_actual": "4.4%", "forex_forecast": "4.1%"})()])
    assert mode == "WEAK", "mixed strong surprises (bearish CPI, bullish unemployment) -> price-only"
    print(f"✅ [7c] In line / no data / mixed data -> price-only after 3 min, reduced size (${weak[2]:.0f} = 50%)")


async def test_live_smoke():
    f = OfficialMacroFetcher()
    status = f.key_status()
    if not status["bls_key_configured"] and not status["bea_key_configured"]:
        print("⚠️  [8] BLS_API_KEY / BEA_API_KEY not configured - live API smoke test skipped (see docs/14_macro_actual_data_api_keys.md)")
        return
    if status["bls_key_configured"]:
        year = datetime.now(timezone.utc).year
        data = await f._post(osrc.BLS_URL, {"seriesid": ["CUSR0000SA0"], "startyear": str(year - 1), "endyear": str(year), "registrationkey": f.bls_api_key})
        assert data.get("status") == "REQUEST_SUCCEEDED", f.redact(str(data.get("message")))
        print("✅ [8a] BLS key works (REQUEST_SUCCEEDED)")
    if status["bea_key_configured"]:
        data = await f._get(osrc.BEA_URL, params={"UserID": f.bea_api_key, "method": "GETDATASETLIST", "ResultFormat": "JSON"})
        assert "Error" not in str((data or {}).get("BEAAPI", {}).get("Results", {}))[:200], "BEA key rejected"
        print("✅ [8b] BEA key works (dataset list returned)")


async def main():
    test_mapping()
    await test_bls()
    await test_bea()
    await test_fed()
    await test_keys_and_redaction()
    await test_poller()
    await test_strategy_modes()
    await test_live_smoke()
    print("🎉 ALL OFFICIAL MACRO ACTUAL VALUE TESTS PASSED")

asyncio.run(main())
EOF
