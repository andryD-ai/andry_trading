#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Phase C - Live Shorts (Bybit USDT Linear 1x ISOLATED)
# Uses sandbox_session + fake Bybit HTTP transport (no real network or DB writes).
# Exercises:
#   1. LIVE_SHORTS_ENABLED=false blocks both SWING_SHORT & MACRO_NEWS short
#   2. Non-Bybit client rejects live shorts (LIVE_SHORT_REQUIRES_BYBIT_LINEAR)
#   3. LIVE_SHORTS_ENABLED=true on Bybit forces ISOLATED_MARGIN + 1x leverage,
#      places linear PostOnly Sell with attached TP/SL, and enforces CANARY $15 cap
#      for both SWING_SHORT and MACRO_NEWS short
#   4. Fill, update_stop (trading-stop), and close_position (Buy Market reduceOnly)
#   5. Live funding rate drives _margin_carry_exit_reason
#   6. Reconciliation pauses symbol on missing / non-isolated / mismatched linear short
#   7. Kill switch closes linear shorts FIRST (even for protected assets)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "======================================================================"
echo "🩳 LIVE SHORTS (BYBIT LINEAR 1X ISOLATED) TEST SUITE (phase C)"
echo "======================================================================"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio, json, logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal

logging.disable(logging.WARNING)

from risk_test_harness import sandbox_session, make_plan, TEST_SETTINGS
from src.database.models import ExchangeAccount, PaperPosition
from src.integrations.exchanges.bybit import BybitSpotClient
from src.integrations.exchanges.okx import OKXSpotClient
from src.modules.execution.live_backend import LiveExecutionBackend, liquidate_live_account
from src.modules.execution.reconciliation import reconcile_account
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.risk.risk_state import symbol_paused
from src.modules.settings.service import TradeSettingsService


class FakeBybitTransport:
    def __init__(self):
        self.calls = []
        self.order_seq = 1
        self.linear_pos = None
        self.funding_rate = "0.0001"

    async def __call__(self, method, url, headers, body_str):
        path = url.split("?")[0].replace("https://api-testnet.bybit.com", "")
        body = json.loads(body_str) if body_str else {}
        self.calls.append((method, path, url, body))

        if path == "/v5/account/wallet-balance":
            return {"retCode": 0, "result": {"list": [{"coin": [{"coin": "USDT", "walletBalance": "1000", "locked": "0"}]}]}}
        if path == "/v5/market/instruments-info":
            return {"retCode": 0, "result": {"list": [{
                "lotSizeFilter": {"qtyStep": "0.001", "minOrderQty": "0.001", "minNotionalValue": "5", "basePrecision": "0.001", "minOrderAmt": "5"},
                "priceFilter": {"tickSize": "0.1"},
            }]}}
        if path == "/v5/account/set-margin-mode":
            return {"retCode": 0, "result": {}}
        if path == "/v5/position/set-leverage":
            return {"retCode": 0, "result": {}}
        if path == "/v5/order/create":
            oid = f"BYB_{self.order_seq}"
            self.order_seq += 1
            return {"retCode": 0, "result": {"orderId": oid, "orderLinkId": body.get("orderLinkId", "")}}
        if path == "/v5/order/realtime":
            return {"retCode": 0, "result": {"list": [{
                "orderId": "BYB_1",
                "orderLinkId": "CID1",
                "orderStatus": "Filled",
                "cumExecQty": "0.100",
                "avgPrice": "101.0",
            }]}}
        if path == "/v5/execution/list":
            return {"retCode": 0, "result": {"list": [{"execFee": "0.01", "feeCurrency": "USDT", "execPrice": "101.0"}]}}
        if path == "/v5/position/trading-stop":
            return {"retCode": 0, "result": {}}
        if path == "/v5/position/list":
            return {"retCode": 0, "result": {"list": ([self.linear_pos] if self.linear_pos else [])}}
        if path == "/v5/market/tickers":
            return {"retCode": 0, "result": {"list": [{"fundingRate": self.funding_rate}]}}
        if path == "/v5/order/cancel-all":
            return {"retCode": 0, "result": {"list": [{"orderId": "X"}]}}
        if path == "/v5/order/cancel":
            return {"retCode": 0, "result": {}}
        return {"retCode": 0, "result": {}}


def make_acct(exchange="BYBIT"):
    return ExchangeAccount(
        id=99, account_group="STABLE_MARGIN", exchange_name=exchange,
        label="TestAcct", api_key_encrypted="k", api_secret_encrypted="s",
        is_testnet=True, is_live_execution_enabled=True,
    )


async def main():
    # 1. LIVE_SHORTS_ENABLED=false blocks both SWING_SHORT & MACRO_NEWS short
    async with sandbox_session() as s:
        TradeSettingsService._cache["LIVE_SHORTS_ENABLED"] = False
        tr = FakeBybitTransport()
        client = BybitSpotClient("k", "s", environment="testnet", transport=tr)
        backend = LiveExecutionBackend(s, make_acct("BYBIT"), client=client, canary=True)
        p_swing = await make_plan(s, symbol="ETH/USDT", direction="BEARISH", execution_strategy="SWING_SHORT",
                                  initial_price=100.0, entry_low=101.0, entry_high=103.0, take_profit_1=90.0, stop_loss=105.0)
        p_news = await make_plan(s, symbol="BTC/USDT", direction="BEARISH", execution_strategy="MACRO_NEWS",
                                 initial_price=100.0, entry_low=101.0, entry_high=103.0, take_profit_1=90.0, stop_loss=105.0)
        ok1, r1 = await backend.entries_allowed(p_swing)
        ok2, r2 = await backend.entries_allowed(p_news)
        assert not ok1 and r1 == "LIVE_SHORTS_DISABLED"
        assert not ok2 and r2 == "LIVE_SHORTS_DISABLED"
        assert await backend.place_entry_orders(p_swing, 100.0) == []
    print("✅ [1] LIVE_SHORTS_ENABLED=false blocks both SWING_SHORT and MACRO_NEWS short")

    # 2. Non-Bybit client rejected
    async with sandbox_session() as s:
        TradeSettingsService._cache["LIVE_SHORTS_ENABLED"] = True
        okx = OKXSpotClient("k", "s", "p", demo=True)
        backend = LiveExecutionBackend(s, make_acct("OKX"), client=okx, canary=True)
        p_swing = await make_plan(s, symbol="ETH/USDT", direction="BEARISH", execution_strategy="SWING_SHORT",
                                  initial_price=100.0, entry_low=101.0, entry_high=103.0, take_profit_1=90.0, stop_loss=105.0)
        ok, r = await backend.entries_allowed(p_swing)
        assert not ok and r == "LIVE_SHORT_REQUIRES_BYBIT_LINEAR"
    print("✅ [2] Non-Bybit client rejects live shorts")

    # 3. SWING_SHORT & MACRO_NEWS short place ISOLATED 1x linear PostOnly Sell with CANARY $15 cap
    async with sandbox_session() as s:
        TradeSettingsService._cache["LIVE_SHORTS_ENABLED"] = True
        TradeSettingsService._cache["LIVE_CANARY_MAX_ORDER_USD"] = 15.0
        tr = FakeBybitTransport()
        client = BybitSpotClient("k", "s", environment="testnet", transport=tr)
        backend = LiveExecutionBackend(s, make_acct("BYBIT"), client=client, canary=True)

        for strat, sym in (("SWING_SHORT", "ETH/USDT"), ("MACRO_NEWS", "BTC/USDT")):
            p = await make_plan(s, symbol=sym, direction="BEARISH", execution_strategy=strat,
                                initial_price=100.0, entry_low=101.0, entry_high=103.0, take_profit_1=90.0, stop_loss=105.0)
            ok, reason = await backend.entries_allowed(p)
            assert ok, f"Expected {strat} short allowed, got {reason}"
            orders = await backend.place_entry_orders(p, 100.0)
            assert len(orders) >= 1 and orders[0].side == "SELL"
            assert orders[0].order_type == "LIMIT_MAKER_LINEAR_1X_ISO"
            assert sum(float(o.notional_usd) for o in orders) <= 15.05

        margin_calls = [b for (_, path, _, b) in tr.calls if path == "/v5/account/set-margin-mode"]
        lev_calls = [b for (_, path, _, b) in tr.calls if path == "/v5/position/set-leverage"]
        create_calls = [b for (_, path, _, b) in tr.calls if path == "/v5/order/create"]
        assert margin_calls and all(b["setMarginMode"] == "ISOLATED_MARGIN" for b in margin_calls)
        assert lev_calls and all(b["category"] == "linear" and b["buyLeverage"] == "1" and b["sellLeverage"] == "1" for b in lev_calls)
        assert create_calls and all(
            b["category"] == "linear" and b["side"] == "Sell" and b["timeInForce"] == "PostOnly"
            and "takeProfit" in b and "stopLoss" in b
            for b in create_calls
        )
    print("✅ [3] Both SWING_SHORT & MACRO_NEWS short enforce ISOLATED_MARGIN + 1x + linear PostOnly Sell + CANARY $15")

    # 4. Fill, update_stop (trading-stop), and close_position (Buy Market reduceOnly)
    async with sandbox_session() as s:
        TradeSettingsService._cache["LIVE_SHORTS_ENABLED"] = True
        tr = FakeBybitTransport()
        client = BybitSpotClient("k", "s", environment="testnet", transport=tr)
        backend = LiveExecutionBackend(s, make_acct("BYBIT"), client=client, canary=True)
        p = await make_plan(s, symbol="SOL/USDT", direction="BEARISH", execution_strategy="SWING_SHORT",
                            initial_price=100.0, entry_low=101.0, entry_high=103.0, take_profit_1=90.0, stop_loss=105.0)
        await backend.place_entry_orders(p, 100.0)
        pos = await backend.sync_entry_orders(p, 101.0)
        assert pos is not None and pos.direction == "SHORT"
        moved = await backend.update_stop(p, Decimal("100.5"))
        assert moved
        assert any(path == "/v5/position/trading-stop" and b.get("stopLoss") == "100.5" for _, path, _, b in tr.calls)
        await backend.close_position(p, 98.0, "MANUAL_CLOSE")
        assert any(
            path == "/v5/order/create" and b.get("category") == "linear" and b.get("side") == "Buy" and b.get("reduceOnly") is True
            for _, path, _, b in tr.calls
        )
    print("✅ [4] Fill, linear trading-stop amend, and reduceOnly Buy Market close verified")

    # 5. Real Bybit funding rate drives _margin_carry_exit_reason on LIVE_STABLE_MARGIN
    async with sandbox_session() as s:
        from sqlalchemy import delete
        await s.execute(delete(ExchangeAccount).where(ExchangeAccount.account_group == "STABLE_MARGIN"))
        TradeSettingsService._cache["LIVE_SHORTS_ENABLED"] = True
        TradeSettingsService._cache["DEFAULT_EXECUTION_MODE"] = "CANARY"
        acct = ExchangeAccount(
            account_group="STABLE_MARGIN", exchange_name="BYBIT",
            label="TestLiveAcct", api_key_encrypted="k", api_secret_encrypted="s",
            is_testnet=True, is_live_execution_enabled=True,
        )
        s.add(acct)
        await s.flush()
        tr = FakeBybitTransport()
        tr.funding_rate = "-0.02"  # shorts pay 2% per 8h -> 0.25%/hour
        client = BybitSpotClient("k", "s", environment="testnet", transport=tr)
        import src.modules.execution.live_backend as lb_mod
        orig_build = lb_mod.build_client
        lb_mod.build_client = lambda a: client
        try:
            svc = PlanTrackingService(session=s, portfolio_name="LIVE_STABLE_MARGIN")
            backend = LiveExecutionBackend(s, acct, client=client, canary=True)
            p = await make_plan(s, symbol="OP/USDT", direction="BEARISH", execution_strategy="SWING_SHORT",
                                initial_price=100.0, entry_low=101.0, entry_high=103.0, take_profit_1=90.0, stop_loss=105.0)
            await backend.place_entry_orders(p, 100.0)
            pos = await backend.sync_entry_orders(p, 101.0)
            pos.opened_at = datetime.now(timezone.utc) - timedelta(hours=30)
            await s.commit()
            # Price 100.5 -> small profit ($0.05 on 0.1 qty) while funding cost over 30h is much larger
            reason = await svc._margin_carry_exit_reason(p, Decimal("100.5"), datetime.now(timezone.utc))
            assert reason == "MARGIN_INTEREST_EROSION_EXIT", f"Expected MARGIN_INTEREST_EROSION_EXIT, got {reason}"
        finally:
            lb_mod.build_client = orig_build
    print("✅ [5] Real Bybit funding rate integrated into LIVE carry exit")

    # 6. Reconciliation pauses symbol if linear short is not ISOLATED 1x or missing
    async with sandbox_session() as s:
        TradeSettingsService._cache["LIVE_SHORTS_ENABLED"] = True
        tr = FakeBybitTransport()
        client = BybitSpotClient("k", "s", environment="testnet", transport=tr)
        backend = LiveExecutionBackend(s, make_acct("BYBIT"), client=client, canary=True)
        p = await make_plan(s, symbol="AVAX/USDT", direction="BEARISH", execution_strategy="SWING_SHORT",
                            initial_price=100.0, entry_low=101.0, entry_high=103.0, take_profit_1=90.0, stop_loss=105.0)
        await backend.place_entry_orders(p, 100.0)
        pos = await backend.sync_entry_orders(p, 101.0)
        tr.linear_pos = {"symbol": "AVAXUSDT", "side": "Sell", "size": str(pos.quantity), "avgPrice": "101.0", "leverage": "5", "tradeMode": 0, "unrealisedPnl": "0"}
        res = await reconcile_account(s, make_acct("BYBIT"), client=client)
        assert res["issues"] and symbol_paused("AVAX/USDT"), f"Expected AVAX/USDT paused on cross/5x mismatch: {res}"
    print("✅ [6] Reconciliation detects non-isolated/wrong-leverage linear short and pauses symbol")

    # 7. Kill switch closes linear shorts FIRST even for protected assets
    tr = FakeBybitTransport()
    tr.linear_pos = {"symbol": "BTCUSDT", "side": "Sell", "size": "0.15", "avgPrice": "60000", "leverage": "1", "tradeMode": 1, "unrealisedPnl": "0"}
    client = BybitSpotClient("k", "s", environment="testnet", transport=tr)
    liq = await liquidate_live_account(client, protected_assets=["BTC"])
    assert any(x["asset"] == "BTCUSDT:SHORT" for x in liq["sold"]), f"Expected BTCUSDT:SHORT closed despite protected_assets=['BTC']: {liq}"
    print("✅ [7] Kill switch closes linear short positions first (including protected assets)")

asyncio.run(main())
print("🎉 ALL LIVE SHORTS (BYBIT LINEAR 1X ISOLATED) TESTS PASSED!")
EOF
