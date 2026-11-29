#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Bybit V5 Spot Client (fake transport, no network)
# Exercises: signing (GET query / POST body), base URLs, symbol rules + rounding, fee rates, balances,
# post-only entry with attached Limit TP / SL, post-only cancel -> REJECTED, fills + base-currency fee,
# protective order discovery, stop amend and cancel+replace fallback, UNPROTECTED error, market sell,
# cancel-all for every order filter, error code mapping, secret redaction.
# Usage: bash scripts/test_bybit_client.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PYTHONPATH:-}"

echo "======================================================================"
echo "🟡 BYBIT V5 SPOT CLIENT TEST SUITE"
echo "======================================================================"

"$PYTHON_BIN" - <<'EOF'
import asyncio, hashlib, hmac, json
from decimal import Decimal
from urllib.parse import urlsplit, parse_qsl

from src.integrations.exchanges.base import ExchangeError, ProtectiveOrders
from src.integrations.exchanges.bybit import BybitSpotClient

KEY, SECRET = "BYBIT-KEY-XYZ", "BYBIT-SECRET-ABC"


class Fake:
    def __init__(self):
        self.calls, self.routes = [], {}

    def on(self, method, path, response):
        self.routes.setdefault((method, path), []).append(response)

    async def __call__(self, method, url, headers, body):
        parts = urlsplit(url)
        self.calls.append({"method": method, "path": parts.path, "query": parts.query, "headers": headers,
                           "body": json.loads(body) if body else None, "raw_body": body})
        queue = self.routes.get((method, parts.path)) or [{"retCode": 0, "result": {}}]
        resp = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(resp, Exception):
            raise resp
        return resp(self.calls[-1]) if callable(resp) else resp


def ok(result):
    return {"retCode": 0, "retMsg": "OK", "result": result}


async def main():
    f = Fake()
    c = BybitSpotClient(KEY, SECRET, environment="testnet", transport=f)
    assert c.base_url == "https://api-testnet.bybit.com" and BybitSpotClient(KEY, SECRET, "demo").base_url == "https://api-demo.bybit.com"
    assert BybitSpotClient(KEY, SECRET, "mainnet").base_url == "https://api.bybit.com" and c.venue_symbol("$pnut/usdt") == "PNUTUSDT"
    print("✅ [1] Base URLs (mainnet / testnet / demo) and venue symbols")

    f.on("GET", "/v5/market/instruments-info", ok({"list": [{"symbol": "SOLUSDT", "lotSizeFilter": {"basePrecision": "0.001", "minOrderAmt": "5"},
                                                             "priceFilter": {"tickSize": "0.01"}}]}))
    rules = await c.get_symbol_rules("SOL/USDT")
    call = f.calls[-1]
    expected_sig = hmac.new(SECRET.encode(), (call["headers"]["X-BAPI-TIMESTAMP"] + KEY + "5000" + call["query"]).encode(), hashlib.sha256).hexdigest()
    assert call["headers"]["X-BAPI-SIGN"] == expected_sig and dict(parse_qsl(call["query"])) == {"category": "spot", "symbol": "SOLUSDT"}
    assert rules.tick_size == Decimal("0.01") and rules.qty_step == Decimal("0.001") and rules.min_notional == Decimal("5")
    assert rules.round_price(100.019, "BUY") == Decimal("100.01") and rules.round_price(100.011, "SELL") == Decimal("100.02")
    assert rules.round_qty(1.23456) == Decimal("1.234")
    print("✅ [2] GET signing (ts+key+recv+query), symbol rules, buy rounds down / sell rounds up")

    f.on("GET", "/v5/account/fee-rate", ok({"list": [{"makerFeeRate": "0.001", "takerFeeRate": "0.001"}]}))
    assert (await c.get_fee_rates("SOL/USDT")) == {"maker": Decimal("0.001"), "taker": Decimal("0.001")}
    f.on("GET", "/v5/account/wallet-balance", ok({"list": [{"coin": [{"coin": "USDT", "walletBalance": "100", "locked": "30"},
                                                                     {"coin": "SOL", "walletBalance": "2", "locked": "0"}]}]}))
    assert await c.get_free_balance("USDT") == Decimal("70") and await c.get_total_balance("USDT") == Decimal("100")
    assert await c.list_balances() == {"USDT": Decimal("70"), "SOL": Decimal("2")}
    print("✅ [3] Fee rates, free vs total balance, all balances")

    f.on("POST", "/v5/order/create", ok({"orderId": "111", "orderLinkId": "P1T1abc"}))
    st = await c.place_entry_with_protection("SOL/USDT", Decimal("100.00"), Decimal("0.150"), Decimal("110.00"),
                                             Decimal("95.00"), Decimal("93.57"), "P1T1abc")
    call = f.calls[-1]
    b = call["body"]
    expected_sig = hmac.new(SECRET.encode(), (call["headers"]["X-BAPI-TIMESTAMP"] + KEY + "5000" + call["raw_body"]).encode(), hashlib.sha256).hexdigest()
    assert call["headers"]["X-BAPI-SIGN"] == expected_sig
    assert b["timeInForce"] == "PostOnly" and b["orderType"] == "Limit" and b["side"] == "Buy" and b["category"] == "spot"
    assert b["takeProfit"] == "110.00" and b["tpOrderType"] == "Limit" and b["tpLimitPrice"] == "110.00"
    assert b["stopLoss"] == "95.00" and b["slOrderType"] == "Limit" and b["slLimitPrice"] == "93.57"
    assert st.order_id == "111" and st.status == "NEW"
    print("✅ [4] POST signing (body), post-only entry with attached Limit TP and Limit SL")

    f.on("GET", "/v5/order/realtime", ok({"list": [{"orderId": "111", "orderLinkId": "P1T1abc", "orderStatus": "Cancelled",
                                                    "rejectReason": "EC_PostOnlyWillTakeLiquidity", "cumExecQty": "0"}]}))
    st = await c.get_order("SOL/USDT", order_id="111")
    assert st.status == "REJECTED" and st.reject_reason == "POST_ONLY_WOULD_TAKE"
    f.routes[("GET", "/v5/order/realtime")] = [ok({"list": [{"orderId": "112", "orderLinkId": "x", "orderStatus": "Filled",
                                                             "cumExecQty": "0.15", "avgPrice": "100", "rejectReason": "EC_NoError"}]})]
    f.on("GET", "/v5/execution/list", ok({"list": [{"execFee": "0.00015", "feeCurrency": "SOL", "execPrice": "100"}]}))
    st = await c.get_order("SOL/USDT", order_id="112")
    assert st.status == "FILLED" and st.filled_qty == Decimal("0.15") and st.avg_price == Decimal("100") and st.fee_quote == Decimal("0.015")
    print("✅ [5] Post-only cancel -> REJECTED; fill parsed, base-currency fee converted to quote")

    f.routes[("GET", "/v5/order/realtime")] = [ok({"list": [
        {"orderId": "201", "orderLinkId": "", "side": "Sell", "orderStatus": "Untriggered", "stopOrderType": "StopLoss"},
        {"orderId": "202", "orderLinkId": "", "side": "Sell", "orderStatus": "Untriggered", "stopOrderType": "TakeProfit"},
    ]})]
    prot = await c.find_protective_orders("SOL/USDT", "P1T1abc")
    assert prot.stop_order_id == "201" and prot.tp_order_id == "202"
    assert dict(parse_qsl(f.calls[-1]["query"]))["orderFilter"] == "tpslOrder"
    f.on("POST", "/v5/order/amend", ok({"orderId": "201"}))
    same = await c.move_stop("SOL/USDT", prot, Decimal("0.15"), Decimal("100.30"), Decimal("98.80"))
    assert same.stop_order_id == "201" and f.calls[-1]["body"]["triggerPrice"] == "100.30"
    print("✅ [6] Protective orders found via orderFilter=tpslOrder; stop amended in place")

    f.routes[("POST", "/v5/order/amend")] = [{"retCode": 170312, "retMsg": "cannot modify"}]
    f.routes[("POST", "/v5/order/cancel")] = [ok({"orderId": "201"})]
    f.routes[("POST", "/v5/order/create")] = [ok({"orderId": "301", "orderLinkId": "SLx"})]
    new = await c.move_stop("SOL/USDT", prot, Decimal("0.15"), Decimal("100.30"), Decimal("98.80"))
    created = f.calls[-1]["body"]
    assert new.stop_order_id == "301" and created["orderFilter"] == "tpslOrder" and created["triggerPrice"] == "100.30" and created["side"] == "Sell"
    assert new.tp_order_id == "202", "separate take-profit order is kept"
    f.routes[("POST", "/v5/order/create")] = [{"retCode": 170131, "retMsg": "Insufficient balance"}]
    try:
        await c.move_stop("SOL/USDT", prot, Decimal("0.15"), Decimal("100.30"), Decimal("98.80"))
        raise AssertionError("expected UNPROTECTED")
    except ExchangeError as exc:
        assert exc.code == "UNPROTECTED"
    print("✅ [7] Amend rejected -> cancel + new tpslOrder stop; replacement rejected -> UNPROTECTED")

    f.routes[("POST", "/v5/order/create")] = [ok({"orderId": "401"})]
    await c.market_sell("SOL/USDT", Decimal("0.15"), "KILLSOL1")
    mb = f.calls[-1]["body"]
    assert mb["orderType"] == "Market" and mb["marketUnit"] == "baseCoin" and mb["side"] == "Sell"
    f.on("POST", "/v5/order/cancel-all", ok({"list": [{"orderId": "a"}]}))
    n = await c.cancel_all_open_orders()
    filters = [x["body"]["orderFilter"] for x in f.calls if x["path"] == "/v5/order/cancel-all"]
    assert filters == ["Order", "tpslOrder", "StopOrder", "OcoOrder", "BidirectionalTpslOrder"] and n == 5
    print("✅ [8] Market sell in base coin; cancel-all over every spot order filter")

    f.routes[("POST", "/v5/order/create")] = [{"retCode": 170131, "retMsg": f"Insufficient balance key={KEY}"}]
    try:
        await c.place_entry_with_protection("SOL/USDT", Decimal("100"), Decimal("1"), Decimal("110"), Decimal("95"), Decimal("94"), "x")
        raise AssertionError("expected error")
    except ExchangeError as exc:
        assert exc.code == "170131" and KEY not in str(exc) and SECRET not in str(exc)
    async def boom(*a, **k):
        raise RuntimeError(f"connection reset {SECRET}")
    err_client = BybitSpotClient(KEY, SECRET, transport=boom)
    try:
        await err_client.get_fee_rates("SOL/USDT")
        raise AssertionError("expected error")
    except ExchangeError as exc:
        assert exc.retryable and SECRET not in str(exc)
    print("✅ [9] Error codes mapped (170131); key / secret redacted from errors")
    print("🎉 ALL BYBIT CLIENT TESTS PASSED")

asyncio.run(main())
EOF
