#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Binance Execution Adapter & Emergency Kill Switch
# Exercises:
#   1. HMAC-SHA256 signature calculation and query construction
#   2. Spot entry-then-protect flow (IOC entry filled -> STOP_LOSS_LIMIT for filled qty)
#   3. SL failure protection (filled quantity flattened with a MARKET sell)
#   4. Fast open orders cancellation
#   5. Emergency Kill Switch: freeze, position closed with PnL, <= 2s
#
# The kill switch part runs inside a rolled-back DB transaction (scripts/risk_test_harness.py),
# so real pending/active plans and the DEFAULT_PAPER portfolio are never touched.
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

echo "======================================================================"
echo "🚀 STARTING BINANCE EXECUTION & KILL SWITCH TEST SUITE"
echo "======================================================================"

$PYTHON_BIN - << 'EOF'
import asyncio
import time
from unittest.mock import patch
from risk_test_harness import sandbox_session, make_portfolio, add_position
from src.integrations.market.binance_execution import BinanceSpotExecutionAdapter
from src.modules.risk.kill_switch import trigger_emergency_kill_switch
from src.modules.risk.circuit_breaker import circuit_breaker
from src.modules.risk.macro_sensor import macro_sensor
from src.modules.risk import risk_state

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

    # 2. Entry-then-protect flow (happy path)
    res_order = await adapter.place_order_with_sl_guard(
        symbol="BTC/USDT",
        side="BUY",
        quantity=0.05,
        price=95000.0,
        stop_loss_price=92000.0,
    )
    assert res_order["success"] is True
    assert res_order["entry_order"] is not None
    assert res_order["sl_order"] is not None
    assert res_order["filled_qty"] == 0.05
    print("✅ [2/5] Spot entry (IOC) filled -> Stop Loss placed for filled quantity: PASS")

    # 3. SL failure -> filled position flattened
    orig_post = adapter._send_signed_post
    async def sl_rejected(path, params):
        if params.get("type") == "STOP_LOSS_LIMIT":
            return {"success": False, "error": "Insufficient balance for SL"}
        return await orig_post(path, params)
    with patch.object(adapter, "_send_signed_post", sl_rejected):
        res_abort = await adapter.place_order_with_sl_guard(
            symbol="ETH/USDT",
            side="BUY",
            quantity=1.0,
            price=3400.0,
            stop_loss_price=3200.0,
        )
        assert res_abort["success"] is False
        assert "SL_PLACEMENT_FAILED_POSITION_FLATTENED" in res_abort["error"]
        assert res_abort["flatten_success"] is True
        print("✅ [3/5] Capital Protection: position flattened immediately when SL fails: PASS")

    # 4. Fast open orders cancellation
    cancel_res = await adapter.cancel_all_open_orders()
    assert cancel_res["success"] is True
    assert cancel_res["elapsed_seconds"] < 2.0
    print(f"✅ [4/5] Exchange open orders cancellation ({cancel_res['elapsed_seconds']}s): PASS")

    # 5. Emergency Kill Switch <= 2.0 seconds (sandboxed DB)
    # Pre-load modules the running app already has in memory, so the timing measures the kill switch itself
    import src.modules.telegram.router  # noqa: F401
    import src.modules.plan_tracking.service  # noqa: F401
    async with sandbox_session() as session:
        port = await make_portfolio(session)
        await add_position(session, port, symbol="SOL/USDT", margin=2000.0, entry=200.0, current=190.0, stop=180.0)

        t0 = time.time()
        kill_result = await trigger_emergency_kill_switch(
            session=session,
            reason="SYSTEM_TEST_KILL_SWITCH",
            requester="AUTOMATED_TEST",
            portfolio_name=port.name,
        )
        t_total = time.time() - t0

        assert kill_result["status"] == "EMERGENCY_FROZEN"
        assert kill_result["is_under_2_seconds"] is True
        assert t_total < 2.0, f"Expected < 2s, took {t_total:.3f}s"
        assert kill_result["closed_positions_count"] >= 1
        assert kill_result["realized_pnl_usd"] < 0, "losing position must book its loss"
        assert circuit_breaker.is_paused is True
        assert macro_sensor._storm_lockout_until is not None
        assert risk_state.is_kill_switch_active()
        print(f"✅ [5/5] Emergency Kill Switch executed in {kill_result['elapsed_seconds']}s, position closed with PnL ${kill_result['realized_pnl_usd']}: PASS")

asyncio.run(test_execution_and_kill_switch())
EOF

echo "======================================================================"
echo "🎉 ALL BINANCE EXECUTION & KILL SWITCH TESTS PASSED SUCCESSFULLY!"
echo "======================================================================"
