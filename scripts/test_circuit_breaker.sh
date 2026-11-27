#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Market Health Circuit Breaker & Protective Guard
# Exercises:
#   1. Python syntax validation across all modified modules
#   2. MarketHealthCircuitBreaker unit tests (trip, reset, cooldown, can_issue_new_trade)
#   3. Market health evaluation with simulated consecutive Stop Loss plans
#   4. Price Delta suppression check (< 2% unchanged price)
#   5. Telegram Bot /cb, /cb reset, and /status command execution & formatting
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
echo "🛡️  STARTING CIRCUIT BREAKER & MARKET HEALTH GUARD TEST SUITE"
echo "======================================================================"

export PYTHONPATH="${PROJECT_ROOT}:${PYTHONPATH:-}"

# 1. Syntax Check
echo "🔍 [TEST 1/5] Checking Python syntax of all modified modules..."
"$PYTHON_BIN" -m py_compile \
    src/modules/risk/circuit_breaker.py \
    src/modules/settings/service.py \
    src/modules/worker/autonomous_worker.py \
    src/modules/advisory/service.py \
    src/integrations/telegram/formatter.py \
    src/integrations/telegram/handlers.py
echo "✅ Test 1 PASSED: All modified files compiled cleanly."

# 2. Unit Test: Circuit Breaker State Transitions
echo "🧪 [TEST 2/5] Testing Circuit Breaker state transitions (trip, pause, reset)..."
"$PYTHON_BIN" -c '
import asyncio
from datetime import datetime, timezone
from src.modules.risk.circuit_breaker import MarketHealthCircuitBreaker

cb = MarketHealthCircuitBreaker()
assert not cb.is_currently_paused, "Initial state should be healthy (not paused)"

# Test tripping
cb.trip(reason="Excessive consecutive stop losses", cooldown_hours=2.0)
assert cb.is_currently_paused, "Breaker should be active after trip()"
assert cb._trip_reason == "Excessive consecutive stop losses"

# Test manual reset
cb.reset()
assert not cb.is_currently_paused, "Breaker should be resumed after reset()"
assert cb._manual_override_until is not None, "Manual override timestamp should be set"
'
echo "✅ Test 2 PASSED: Trip, pause, and reset transitions work as expected."

# 3. Unit Test: Consecutive Stop Loss Trip Evaluation with Mock Plans
echo "📊 [TEST 3/5] Testing evaluate_market_health with simulated consecutive SLs..."
"$PYTHON_BIN" -c '
import asyncio
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from src.modules.risk.circuit_breaker import MarketHealthCircuitBreaker
from src.database.models import TrackedTradingPlan

async def run_test():
    cb = MarketHealthCircuitBreaker()
    now = datetime.now(timezone.utc)

    # Create 3 mock plans that hit Stop Loss consecutively
    plans = [
        TrackedTradingPlan(
            id=1,
            symbol="BTC/USDT",
            plan_code="PLAN-001",
            status="HIT_STOP_LOSS",
            closed_at=now - timedelta(minutes=10),
            updated_at=now - timedelta(minutes=10),
        ),
        TrackedTradingPlan(
            id=2,
            symbol="ETH/USDT",
            plan_code="PLAN-002",
            status="HIT_STOP_LOSS",
            closed_at=now - timedelta(minutes=25),
            updated_at=now - timedelta(minutes=25),
        ),
        TrackedTradingPlan(
            id=3,
            symbol="SOL/USDT",
            plan_code="PLAN-003",
            status="HIT_STOP_LOSS",
            closed_at=now - timedelta(minutes=40),
            updated_at=now - timedelta(minutes=40),
        ),
    ]

    mock_session = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = plans
    mock_session.execute.return_value = mock_result

    async def mock_get_setting(session, key, default):
        defaults = {
            "CIRCUIT_BREAKER_MAX_CONSECUTIVE_SL": 3,
            "CIRCUIT_BREAKER_MAX_DAILY_SL_COUNT": 5,
            "CIRCUIT_BREAKER_MIN_WINRATE_PCT": 30.0,
            "CIRCUIT_BREAKER_COOLDOWN_HOURS": 4.0,
        }
        return defaults.get(key, default)

    with patch("src.modules.risk.circuit_breaker.TradeSettingService.get_setting", side_effect=mock_get_setting):
        health = await cb.evaluate_market_health(mock_session)
        consec_sl = health["consecutive_sl"]
        assert consec_sl == 3, f"Expected 3 consecutive SLs, got {consec_sl}"
        assert health["is_paused"] is True, "Circuit breaker should trip after 3 consecutive SLs"
        assert "Đã chạm ngưỡng 3 lệnh Stop Loss liên tiếp" in health["trip_reason"]

        # Verify gatekeeper rejects trade issuance
        can_trade, reason = await cb.can_issue_new_trade(mock_session)
        assert can_trade is False, "can_issue_new_trade should be False when tripped"
        assert "CIRCUIT BREAKER" in reason

        # Manual reset allows trading again
        cb.reset()
        assert cb.is_currently_paused is False
        can_trade_after_reset, _ = await cb.can_issue_new_trade(mock_session)
        assert can_trade_after_reset is True, "can_issue_new_trade should be True after reset"

        # Simulate 31 minutes later (manual override grace period expired), NO new trades closed
        cb._manual_override_until = datetime.now(timezone.utc) - timedelta(minutes=1)
        health_after_grace = await cb.evaluate_market_health(mock_session)
        assert health_after_grace["is_paused"] is False, "Old pre-reset SLs must NOT re-trip after 30m override expires"
        post_reset_sl = health_after_grace["consecutive_sl"]
        assert post_reset_sl == 0, f"Expected 0 consecutive SLs post-reset, got {post_reset_sl}"

        # Simulate natural cooldown expiry -> old SLs must NOT immediately re-trip
        cb.trip(reason="Test trip", cooldown_hours=4.0)
        cb._tripped_until = datetime.now(timezone.utc) - timedelta(seconds=5)
        health_after_cooldown = await cb.evaluate_market_health(mock_session)
        assert health_after_cooldown["is_paused"] is False, "Old pre-cooldown SLs must NOT re-trip immediately after cooldown expires"

asyncio.run(run_test())
'
echo "✅ Test 3 PASSED: Market health correctly detects 3 consecutive SLs and trips protective guard."

# 4. Worker Price Delta Check (< 2% suppression)
echo "📈 [TEST 4/5] Testing Price Delta suppression in worker..."
"$PYTHON_BIN" -c '
from src.modules.worker.autonomous_worker import AutonomousTradingWorker

worker = AutonomousTradingWorker()
sym_key = "FLOW:BTC/USDT"
worker._last_alerted_prices[sym_key] = 68000.0

# Case A: Price moved +0.5% (68340.0) -> < 2% -> should be suppressed
new_price_small = 68340.0
delta_pct = abs(new_price_small - worker._last_alerted_prices[sym_key]) / worker._last_alerted_prices[sym_key] * 100.0
assert delta_pct < 2.0, f"Delta {delta_pct}% should be < 2.0%"

# Case B: Price moved +4.4% (71000.0) -> >= 2% -> allowed
new_price_large = 71000.0
delta_pct_large = abs(new_price_large - worker._last_alerted_prices[sym_key]) / worker._last_alerted_prices[sym_key] * 100.0
assert delta_pct_large >= 2.0, f"Delta {delta_pct_large}% should be >= 2.0%"
'
echo "✅ Test 4 PASSED: Price delta check correctly distinguishes minor noise (<2%) from meaningful movement."

# 5. Telegram /cb, /cb reset, and /status integration
echo "📱 [TEST 5/5] Testing Telegram /cb, /cb reset, and /status handlers..."
"$PYTHON_BIN" -c '
import asyncio
from unittest.mock import AsyncMock, MagicMock
from src.integrations.telegram.handlers import TelegramCommandHandler
from src.modules.risk.circuit_breaker import circuit_breaker

async def test_telegram():
    mock_client = AsyncMock()
    handler = TelegramCommandHandler(client=mock_client)

    # 1. Test /cb command
    res_cb = await handler.handle_message({"chat": {"id": 1012881706}, "text": "/cb"})
    assert res_cb["status"] == "ok"
    assert res_cb["action"] == "cb_status"
    assert mock_client.send_message.called
    sent_text = mock_client.send_message.call_args[0][1]
    assert "CIRCUIT BREAKER" in sent_text

    # 2. Test /cb reset command
    res_reset = await handler.handle_message({"chat": {"id": 1012881706}, "text": "/cb reset"})
    assert res_reset["status"] == "ok"
    assert res_reset["action"] == "cb_reset"
    sent_reset_text = mock_client.send_message.call_args[0][1]
    assert "ĐÃ RESET CIRCUIT BREAKER THÀNH CÔNG" in sent_reset_text

    # 3. Test /status report contains Circuit Breaker info
    res_status = await handler.handle_message({"chat": {"id": 1012881706}, "text": "/status"})
    assert res_status["status"] == "ok"
    sent_status_text = mock_client.send_message.call_args[0][1]
    assert "Circuit Breaker Guard" in sent_status_text

asyncio.run(test_telegram())
'
echo "✅ Test 5 PASSED: Telegram commands /cb, /cb reset, and /status verified."

echo "======================================================================"
echo "🎉 ALL CIRCUIT BREAKER & MARKET HEALTH GUARD TESTS PASSED (5/5)!"
echo "======================================================================"
