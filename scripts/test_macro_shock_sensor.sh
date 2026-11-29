#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Macro Volatility Shock Sensor
# Exercises:
#   1. Normal calm market conditions (no storm, trading permitted)
#   2. BTC Flash Crash detection (>= 3.0% drop in rolling 60 minutes)
#   3. Active cooldown retention across evaluation cycles
#   4. High-impact macro economic calendar news window (+/- 2h FOMC / CPI)
#   5. Sensor manual reset functionality
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_ROOT"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
if [ ! -f "$PYTHON_BIN" ]; then
    PYTHON_BIN="python3"
fi

export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "================================================================="
echo "  TEST SUITE: MACRO VOLATILITY & MARKET SHOCK SENSOR"
echo "================================================================="

# Runs inside a rolled-back DB transaction (scripts/risk_test_harness.py): no real data is modified.
$PYTHON_BIN - << 'EOF'
import asyncio, logging
logging.disable(logging.WARNING)
from datetime import datetime, timezone, timedelta
from risk_test_harness import sandbox_session, isolate_writes
from src.modules.risk.macro_sensor import MacroVolatilitySensor
from src.database.models import MarketIntelligenceArticle
from sqlalchemy import delete

async def test_macro_sensor():
    async with sandbox_session() as session, isolate_writes(session):
        # Deterministic calendar: hide real calendar rows inside the rolled-back transaction so a real
        # upcoming USD event cannot turn the "calm" baseline into a storm.
        await session.execute(delete(MarketIntelligenceArticle).where(MarketIntelligenceArticle.category == "FOREX_FACTORY_CALENDAR"))
        await session.commit()
        sensor = MacroVolatilitySensor()
        sensor.reset_sensor()

        now = datetime.now(timezone.utc)

        # 1. Test Calm Market Baseline
        sensor.record_btc_price(90000.0, now.timestamp() - 1800)
        res_calm = await sensor.check_macro_market_condition(session, btc_current_price=89800.0)
        assert res_calm["is_storm_active"] is False, f"Expected calm, got {res_calm}"
        assert res_calm["btc_1h_drop_pct"] < 3.0
        print(f"✅ [1/5] Calm market baseline (Drop: {res_calm['btc_1h_drop_pct']}%, Storm: False): PASS")

        # 2. Test BTC Flash Crash (Price drops from 100,000 to 96,000 = -4.0% >= 3.0%)
        sensor.reset_sensor()
        sensor.record_btc_price(100000.0, now.timestamp() - 1200)
        res_crash = await sensor.check_macro_market_condition(session, btc_current_price=96000.0)
        assert res_crash["is_storm_active"] is True, f"Expected storm active, got {res_crash}"
        assert "BTC_FLASH_CRASH" in res_crash["trip_reason"]
        assert res_crash["btc_1h_drop_pct"] == 4.0
        assert res_crash["remaining_cooldown_minutes"] > 0
        print(f"✅ [2/5] BTC Flash Crash triggered (Drop: -{res_crash['btc_1h_drop_pct']}%, Reason: {res_crash['trip_reason'][:30]}...): PASS")

        # 3. Test Cooldown Persistence
        res_persist = await sensor.check_macro_market_condition(session)
        assert res_persist["is_storm_active"] is True
        assert res_persist["remaining_cooldown_minutes"] > 0
        print(f"✅ [3/5] Cooldown retention across cycles (Remaining: {res_persist['remaining_cooldown_minutes']} min): PASS")

        # 4. Test High-Impact Macro Economic Event Window (+/- 2h)
        sensor.reset_sensor()
        # Insert high impact event
        test_article = MarketIntelligenceArticle(
            title="USD FOMC Statement",
            summary="HIGH IMPACT RED FOLDER: Federal Reserve Interest Rate Decision Expected Today.",
            full_content="The Federal Open Market Committee rate decision release.",
            source_name="FOREX_FACTORY",
            source_url="https://forexfactory.com/calendar/test-fomc",
            category="FOREX_FACTORY_CALENDAR",
            impact_level="HIGH",
            published_at=now + timedelta(minutes=30),  # In 30 minutes!
            expires_at=now + timedelta(days=2),
        )
        session.add(test_article)
        await session.commit()

        res_news = await sensor.check_macro_market_condition(session)
        assert res_news["is_storm_active"] is True, f"Expected news lockout, got {res_news}"
        assert "FOMC" in (res_news.get("macro_event_name") or "") or "HIGH_IMPACT" in (res_news.get("trip_reason") or "")
        print(f"✅ [4/5] High-Impact Macro Event lockout (Event: {res_news['macro_event_name']}): PASS")

        # Remove the test article again (inside the sandbox) before the reset check
        await session.delete(test_article)
        await session.commit()

        # 5. Test Manual Reset
        sensor.reset_sensor()
        res_reset = await sensor.check_macro_market_condition(session)
        assert res_reset["is_storm_active"] is False
        assert res_reset["remaining_cooldown_minutes"] == 0
        print(f"✅ [5/5] Sensor manual reset restored trading: PASS")

asyncio.run(test_macro_sensor())
EOF

echo "================================================================="
echo "  ALL 5 MACRO VOLATILITY SENSOR TESTS PASSED 100%!"
echo "================================================================="
