#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Daily Trade Performance Evaluation & Reporting
# Exercises:
#   1. Python syntax validation across reporting, worker, models, and web modules
#   2. DailyTradeReportService unit tests with simulated mock trades (Profit & Loss)
#   3. Calculation of Win Rate, Net PnL, Best/Worst trade, and AI critique synthesis
#   4. Database persistence in daily_trade_reports table
#   5. REST API endpoints (/api/v1/reports/daily, /generate, /dates)
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
if [ ! -f "$PYTHON_BIN" ]; then
    PYTHON_BIN="python3"
fi

echo "======================================================================"
echo "📊 STARTING DAILY TRADE REVIEW & REPORTING MODULE TEST SUITE"
echo "======================================================================"

export PYTHONPATH="${PROJECT_ROOT}:${PYTHONPATH:-}"

# 1. Syntax Check
echo "🔍 [TEST 1/5] Checking Python syntax across reporting and related modules..."
"$PYTHON_BIN" -m py_compile \
    src/database/models.py \
    src/modules/reporting/service.py \
    src/modules/reporting/router.py \
    src/modules/worker/autonomous_worker.py \
    src/web/router.py
echo "✅ Test 1 PASSED: All reporting modules compiled cleanly."

# 2. Unit Test: Service evaluation logic with Mock Plans
echo "🧪 [TEST 2/5] Testing DailyTradeReportService calculation & evaluation logic..."
"$PYTHON_BIN" -c '
import asyncio
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from src.modules.reporting.service import DailyTradeReportService
from src.database.models import TrackedTradingPlan, DailyTradeReport

async def test_service():
    svc = DailyTradeReportService()
    test_date_str = "2026-11-20"
    base_dt = datetime(2026, 11, 20, 10, 0, 0, tzinfo=timezone.utc)

    # 1. Create simulated trades
    p1 = TrackedTradingPlan(
        id=101,
        plan_code="PLAN-PROFIT-01",
        symbol="BTC/USDT",
        title="Kế Hoạch Long BTC",
        direction="BULLISH",
        initial_price=Decimal("65000.0"),
        entry_low=Decimal("64800.0"),
        entry_high=Decimal("65200.0"),
        entry_executed_price=Decimal("65000.0"),
        take_profit_1=Decimal("68000.0"),
        stop_loss=Decimal("63500.0"),
        status="HIT_TP1",
        realized_pnl_pct=Decimal("4.62"),
        prediction_result="ACCURATE_WIN",
        holding_duration_seconds=3600,
        created_at=base_dt,
        closed_at=base_dt + timedelta(hours=1),
    )

    p2 = TrackedTradingPlan(
        id=102,
        plan_code="PLAN-LOSS-02",
        symbol="SOL/USDT",
        title="Kế Hoạch Long SOL",
        direction="BULLISH",
        initial_price=Decimal("150.0"),
        entry_low=Decimal("149.0"),
        entry_high=Decimal("151.0"),
        entry_executed_price=Decimal("150.0"),
        take_profit_1=Decimal("160.0"),
        stop_loss=Decimal("145.0"),
        status="HIT_STOP_LOSS",
        realized_pnl_pct=Decimal("-3.33"),
        prediction_result="INACCURATE_LOSS",
        holding_duration_seconds=1800,
        created_at=base_dt + timedelta(hours=2),
        closed_at=base_dt + timedelta(hours=2, minutes=30),
    )

    p3 = TrackedTradingPlan(
        id=103,
        plan_code="PLAN-ACTIVE-03",
        symbol="ETH/USDT",
        title="Kế Hoạch Long ETH",
        direction="BULLISH",
        initial_price=Decimal("3400.0"),
        entry_low=Decimal("3380.0"),
        entry_high=Decimal("3420.0"),
        entry_executed_price=Decimal("3400.0"),
        take_profit_1=Decimal("3600.0"),
        stop_loss=Decimal("3280.0"),
        status="ACTIVE",
        realized_pnl_pct=Decimal("0.0"),
        prediction_result="PENDING",
        holding_duration_seconds=7200,
        created_at=base_dt + timedelta(hours=3),
    )

    mock_session = AsyncMock()
    # Mock query 1: plans
    mock_res_plans = MagicMock()
    mock_res_plans.scalars.return_value.all.return_value = [p1, p2, p3]

    # Mock query 2: existing report check (None)
    mock_res_report = MagicMock()
    mock_res_report.scalar_one_or_none.return_value = None

    mock_session.execute.side_effect = [mock_res_plans, mock_res_report]

    report = await svc.generate_daily_report(mock_session, test_date_str)

    assert report["report_date"] == test_date_str
    assert report["total_trades"] == 3
    w_t = report["winning_trades"]
    l_t = report["losing_trades"]
    p_t = report["pending_trades"]
    wr = report["win_rate_pct"]
    assert w_t == 1, f"Expected 1 win, got {w_t}"
    assert l_t == 1, f"Expected 1 loss, got {l_t}"
    assert p_t == 1, f"Expected 1 pending, got {p_t}"
    assert wr == 50.0, f"Expected win rate 50.0%, got {wr}"
    expected_pnl = round(4.62 - 3.33, 2)
    assert abs(report["total_pnl_pct"] - expected_pnl) < 0.01
    assert report["best_trade_symbol"] == "BTC/USDT"
    assert report["worst_trade_symbol"] == "SOL/USDT"
    assert len(report["trade_details"]) == 3
    assert "ĐÁNH GIÁ TỔNG QUAN" in report["ai_summary_critique"]

    # Verify trades have proper outcome badges
    outcomes = [t["outcome"] for t in report["trade_details"]]
    assert "PROFIT" in outcomes
    assert "LOSS" in outcomes
    assert "RUNNING" in outcomes

asyncio.run(test_service())
'
echo "✅ Test 2 PASSED: Service correctly calculates win/loss, PnL, outcomes, and critique."

# 3. Database Integration Test
echo "💾 [TEST 3/5] Testing Live Database upsert and query for DailyTradeReport..."
"$PYTHON_BIN" -c '
import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from src.database.session import AsyncSessionLocal
from src.database.models import DailyTradeReport
from src.modules.reporting.service import daily_report_service

async def test_db():
    test_date = "2026-11-20"
    async with AsyncSessionLocal() as session:
        # Generate or query
        rep = await daily_report_service.generate_daily_report(session, test_date)
        assert rep["report_date"] == test_date
        assert "trade_details" in rep

        # Query by date
        fetched = await daily_report_service.get_report_by_date(session, test_date)
        assert fetched["report_date"] == test_date

        # Available dates
        dates = await daily_report_service.list_available_dates(session)
        assert test_date in dates

asyncio.run(test_db())
'
echo "✅ Test 3 PASSED: Live database persistence and date listing verified."

# 4. REST API Endpoint Tests
echo "🌐 [TEST 4/5] Testing REST API endpoints (/api/v1/reports/daily, /generate, /dates)..."
"$PYTHON_BIN" -c '
import asyncio
from httpx import AsyncClient, ASGITransport
from src.main import app

async def test_api():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Get dates
        r_dates = await client.get("/api/v1/reports/dates")
        assert r_dates.status_code == 200, f"Expected 200, got {r_dates.status_code}"
        dates = r_dates.json()
        assert isinstance(dates, list)

        # 2. Get daily report for 2026-11-20
        r_rep = await client.get("/api/v1/reports/daily?date=2026-11-20")
        assert r_rep.status_code == 200, f"Expected 200, got {r_rep.status_code}"
        data = r_rep.json()
        assert data["report_date"] == "2026-11-20"
        assert "winning_trades" in data
        assert "losing_trades" in data
        assert "total_pnl_pct" in data

        # 3. Force generate endpoint
        r_gen = await client.post("/api/v1/reports/daily/generate?date=2026-11-20")
        assert r_gen.status_code == 200, f"Expected 200, got {r_gen.status_code}"

        # 4. Invalid date format handling
        r_bad = await client.get("/api/v1/reports/daily?date=invalid-date")
        assert r_bad.status_code == 400

asyncio.run(test_api())
'
echo "✅ Test 4 PASSED: REST API endpoints returned valid responses and handled input validation."

# 5. Worker integration test
echo "🤖 [TEST 5/5] Testing Autonomous Worker Daily Report loop integration..."
"$PYTHON_BIN" -c '
from src.modules.worker.autonomous_worker import autonomous_worker

assert hasattr(autonomous_worker, "_run_daily_report_evaluation_loop")
assert hasattr(autonomous_worker, "_report_task")
assert autonomous_worker._last_announced_report_date is None
print("Worker daily reporting loop configured properly.")
'
echo "✅ Test 5 PASSED: Worker loop integration verified."

echo "======================================================================"
echo "🎉 ALL DAILY TRADE PERFORMANCE REPORT TESTS PASSED (5/5)!"
echo "======================================================================"
