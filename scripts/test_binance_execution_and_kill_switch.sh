#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Binance Execution Adapter & Emergency Kill Switch
# Exercises:
#   1. HMAC-SHA256 signature calculation and query construction
#   2. 2-Step SL-First order flow (SL placed first, Entry placed second)
#   3. SL failure capital protection (Entry aborted when SL fails)
#   4. Fast open orders cancellation
#   5. Emergency Kill Switch execution, positions liquidation, and freeze <= 2s
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_ROOT"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
if [ ! -f "$PYTHON_BIN" ]; then
    PYTHON_BIN="python3"
fi

echo "================================================================="
echo "  TEST SUITE: BINANCE EXECUTION & EMERGENCY KILL SWITCH"
echo "================================================================="

$PYTHON_BIN - << 'EOF'
import asyncio
import time
from unittest.mock import patch
from decimal import Decimal
from src.database.session import AsyncSessionLocal
from src.integrations.market.binance_execution import BinanceSpotExecutionAdapter
from src.modules.risk.kill_switch import trigger_emergency_kill_switch
from src.modules.execution.paper_simulator import PaperTradingSimulator
from src.modules.risk.circuit_breaker import circuit_breaker
from src.modules.risk.macro_sensor import macro_sensor

async def test_execution_and_kill_switch():
    # 1. Test HMAC-SHA256 Signing
    adapter = BinanceSpotExecutionAdapter(
        api_key="TEST_API_KEY",
        api_secret="TEST_API_SECRET_KEY_12345",
        is_testnet=True,
    )
    signed_query = adapter._sign_query({"symbol": "BTCUSDT", "side": "BUY", "quantity": 0.01})
    assert "timestamp=" in signed_query
    assert "signature=" in signed_query
    assert "symbol=BTCUSDT" in signed_query
    print("✅ [1/5] HMAC-SHA256 signature & query string creation: PASS")

    # 2. Test 2-Step SL-First Order Flow (Happy Path)
    res_order = await adapter.place_order_with_sl_guard(
        symbol="BTC/USDT",
        side="BUY",
        quantity=0.05,
        price=95000.0,
        stop_loss_price=92000.0,
    )
    assert res_order["success"] is True
    assert res_order["sl_order"] is not None
    assert res_order["entry_order"] is not None
    print("✅ [2/5] 2-Step SL-First order execution (SL confirmed -> Entry placed): PASS")

    # 3. Test Capital Protection on SL failure (Entry Aborted)
    with patch.object(adapter, "_send_signed_post", return_value={"success": False, "error": "Insufficient balance for SL"}):
        res_abort = await adapter.place_order_with_sl_guard(
            symbol="ETH/USDT",
            side="BUY",
            quantity=1.0,
            price=3400.0,
            stop_loss_price=3200.0,
        )
        assert res_abort["success"] is False
        assert "SL_FIRST_GUARD_ABORTED" in res_abort["error"]
        assert res_abort["entry_order"] is None
        print("✅ [3/5] Capital Protection: Entry aborted immediately when SL fails: PASS")

    # 4. Test Fast Open Orders Cancellation
    cancel_res = await adapter.cancel_all_open_orders()
    assert cancel_res["success"] is True
    assert cancel_res["elapsed_seconds"] < 2.0
    print(f"✅ [4/5] Exchange open orders cancellation ({cancel_res['elapsed_seconds']}s): PASS")

    # 5. Test Emergency Kill Switch <= 2.0 Seconds
    async with AsyncSessionLocal() as session:
        # Open a dummy paper position to verify liquidation
        sim = PaperTradingSimulator(session)
        portfolio = await sim.get_or_create_portfolio()
        from src.database.models import PaperPosition
        from datetime import datetime, timezone
        
        dummy_pos = PaperPosition(
            portfolio_id=portfolio.id,
            symbol="SOL/USDT",
            direction="LONG",
            quantity=Decimal("10.0"),
            entry_price=Decimal("200.0"),
            current_price=Decimal("200.0"),
            stop_loss_price=Decimal("180.0"),
            take_profit_price=Decimal("250.0"),
            allocated_margin_usd=Decimal("2000.0"),
            fees_paid_usd=Decimal("1.0"),
            status="OPEN",
            opened_at=datetime.now(timezone.utc),
        )
        session.add(dummy_pos)
        await session.commit()

        # Trigger Kill Switch
        t0 = time.time()
        kill_result = await trigger_emergency_kill_switch(
            session=session,
            reason="SYSTEM_TEST_KILL_SWITCH",
            requester="AUTOMATED_TEST",
        )
        t_total = time.time() - t0

        assert kill_result["status"] == "EMERGENCY_FROZEN"
        assert kill_result["is_under_2_seconds"] is True
        assert t_total < 2.0, f"Expected < 2s, took {t_total:.3f}s"
        assert kill_result["closed_positions_count"] >= 1
        assert circuit_breaker.is_paused is True
        assert macro_sensor._storm_lockout_until is not None
        print(f"✅ [5/5] Emergency Kill Switch executed in {kill_result['elapsed_seconds']}s (<= 2s standard), positions liquidated: PASS")

        # Restore normal state after test
        circuit_breaker.reset()
        macro_sensor.reset_sensor()
        await sim.reset_portfolio()

asyncio.run(test_execution_and_kill_switch())
EOF

echo "================================================================="
echo "  ALL 5 BINANCE EXECUTION & KILL SWITCH TESTS PASSED 100%!"
echo "================================================================="
