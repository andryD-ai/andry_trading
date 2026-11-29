#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: OKX v5 live SPOT client (src/integrations/exchanges/okx.py)
# Exercises (fake transport, NO network calls):
#   - request signing (independent recomputation) and timestamp format, demo header
#   - venue symbol mapping, instrument rules parsing + SymbolRules rounding, fee sign conversion
#   - post-only entry with attached TP/SL (body fields, clOrdId <= 32 chars)
#   - post-only cancel (cancelSource 31) -> REJECTED, 51008 -> ExchangeError
#   - order fill parsing incl. base-currency fee conversion
#   - protective order discovery, move_stop amend / fallback / UNPROTECTED
#   - market sell body, 50011 retry, secrets never leaked in error messages
# Usage: bash scripts/test_okx_client.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PYTHONPATH:-}"

echo "======================================================================"
echo "🟦 OKX V5 SPOT CLIENT TEST SUITE"
echo "======================================================================"

"$PYTHON_BIN" - <<'EOF'
import asyncio, base64, hashlib, hmac, json, logging, re
from decimal import Decimal
from urllib.parse import urlsplit

logging.disable(logging.WARNING)

from src.integrations.exchanges.base import ExchangeError, ProtectiveOrders
from src.integrations.exchanges.okx import OKXSpotClient, attach_algo_client_id

KEY, SECRET, PASS = "key-ABC123xyz", "s3cr3t-SECRET-value", "pass-PHRASE-42"
n = 0

def ok(msg):
    global n
    n += 1
    print(f"✅ [{n}] {msg}")


class FakeOKX:
    """Records requests; routes (METHOD, path) -> handler(params, body) -> response dict (or list of them)."""
    def __init__(self):
        self.calls = []
        self.routes = {}

    def on(self, method, path, response):
        self.routes[(method, path)] = response

    async def __call__(self, method, url, headers, body):
        parts = urlsplit(url)
        params = dict(p.split("=", 1) for p in parts.query.split("&")) if parts.query else {}
        parsed = json.loads(body) if body else None
        self.calls.append({"method": method, "url": url, "path": parts.path, "query": parts.query,
                           "params": params, "headers": dict(headers), "body_str": body, "body": parsed})
        resp = self.routes.get((method, parts.path))
        if resp is None:
            raise AssertionError(f"unexpected request {method} {parts.path}")
        if isinstance(resp, list):  # sequence of responses
            r = resp.pop(0) if len(resp) > 1 else resp[0]
        else:
            r = resp
        return r(params, parsed) if callable(r) else r

    def last(self, path):
        return [c for c in self.calls if c["path"] == path][-1]


def okr(data):
    return {"code": "0", "msg": "", "data": data}

def err(code, scode=None, smsg="", msg="err"):
    data = [{"sCode": scode, "sMsg": smsg}] if scode else []
    return {"code": code, "msg": msg, "data": data}

def client(fake, demo=True):
    c = OKXSpotClient(KEY, SECRET, PASS, demo=demo, transport=fake)
    c.retry_backoff = 0.0
    return c

ORDER_ROW = lambda **kw: {"instId": "BTC-USDT", "ordId": "111", "clOrdId": "abc", "state": "live",
                          "accFillSz": "0", "avgPx": "", "fee": "0", "feeCcy": "BTC", "cancelSource": "", **kw}


async def main():
    # 1. signature + timestamp + headers
    fake = FakeOKX()
    fake.on("GET", "/api/v5/account/balance",
            okr([{"details": [{"ccy": "USDT", "availBal": "1234.5"}, {"ccy": "BTC", "availBal": "1"}]}]))
    c = client(fake)
    bal = await c.get_free_balance("USDT")
    assert bal == Decimal("1234.5"), bal
    call = fake.calls[-1]
    h = call["headers"]
    ts = h["OK-ACCESS-TIMESTAMP"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z", ts), ts
    prehash = ts + "GET" + "/api/v5/account/balance?ccy=USDT" + ""
    expected = base64.b64encode(hmac.new(SECRET.encode(), prehash.encode(), hashlib.sha256).digest()).decode()
    assert h["OK-ACCESS-SIGN"] == expected
    assert h["OK-ACCESS-KEY"] == KEY and h["OK-ACCESS-PASSPHRASE"] == PASS
    assert h["Content-Type"] == "application/json"
    assert call["url"].startswith("https://openapi.okx.com/api/v5/account/balance?ccy=USDT")
    ok("GET signature recomputed independently matches; ISO-8601 ms timestamp; balance parsed")

    # 2. POST signature includes body
    fake.on("POST", "/api/v5/trade/cancel-order", okr([{"ordId": "111", "sCode": "0", "sMsg": ""}]))
    assert await c.cancel_order("BTC/USDT", order_id="111") is True
    call = fake.last("/api/v5/trade/cancel-order")
    ts = call["headers"]["OK-ACCESS-TIMESTAMP"]
    pre = ts + "POST" + "/api/v5/trade/cancel-order" + call["body_str"]
    exp = base64.b64encode(hmac.new(SECRET.encode(), pre.encode(), hashlib.sha256).digest()).decode()
    assert call["headers"]["OK-ACCESS-SIGN"] == exp
    assert call["body"] == {"instId": "BTC-USDT", "ordId": "111"}
    ok("POST signature covers JSON body; cancel_order body correct")

    # 3. demo header
    assert fake.calls[0]["headers"].get("x-simulated-trading") == "1"
    fake2 = FakeOKX(); fake2.on("GET", "/api/v5/account/balance", okr([{"details": []}]))
    live = client(fake2, demo=False)
    assert await live.get_free_balance("USDT") == Decimal("0")
    assert "x-simulated-trading" not in fake2.calls[-1]["headers"]
    ok("x-simulated-trading: 1 present only when demo=True")

    # 4. venue symbol
    assert c.venue_symbol("BTC/USDT") == "BTC-USDT"
    assert c.venue_symbol("$pepe/usdt") == "PEPE-USDT"
    assert c.venue_symbol("ETHUSDT") == "ETH-USDT"
    assert c.exchange == "OKX"
    ok("venue symbol mapping (BTC/USDT -> BTC-USDT, strips $)")

    # 5. rules
    fake.on("GET", "/api/v5/public/instruments",
            okr([{"instId": "BTC-USDT", "tickSz": "0.1", "lotSz": "0.00000001", "minSz": "0.00001", "state": "live"}]))
    rules = await c.get_symbol_rules("BTC/USDT")
    assert rules.symbol == "BTC-USDT" and rules.tick_size == Decimal("0.1")
    assert rules.qty_step == Decimal("0.00000001") and rules.min_qty == Decimal("0.00001")
    assert rules.min_notional == Decimal("1")
    assert rules.round_price(65000.17, "BUY") == Decimal("65000.1")
    assert rules.round_price(65000.11, "SELL") == Decimal("65000.2")
    assert rules.round_qty(0.123456789) == Decimal("0.12345678")
    assert rules.valid(Decimal("0.00002"), Decimal("65000")) and not rules.valid(Decimal("0.000001"), Decimal("65000"))
    inst_call = fake.last("/api/v5/public/instruments")
    assert inst_call["params"] == {"instType": "SPOT", "instId": "BTC-USDT"}
    assert "OK-ACCESS-SIGN" not in inst_call["headers"]
    n_calls = len(fake.calls); await c.get_symbol_rules("BTC/USDT"); assert len(fake.calls) == n_calls
    ok("instrument rules parsed (tickSz/lotSz/minSz, min_notional=1), rounding correct, cached")

    # 6. fees
    fake.on("GET", "/api/v5/account/trade-fee", okr([{"instType": "SPOT", "maker": "-0.0008", "taker": "-0.001"}]))
    fees = await c.get_fee_rates("BTC/USDT")
    assert fees == {"maker": Decimal("0.0008"), "taker": Decimal("0.001")}, fees
    ok("fee sign conversion: -0.0008/-0.001 -> 0.0008/0.001")

    # 7. place entry with protection
    long_cl = "plan-1234_entry-ABCDEFGHIJKLMNOPQRSTUVWXYZ-9999"
    fake.on("POST", "/api/v5/trade/order", okr([{"ordId": "555", "clOrdId": "x", "sCode": "0", "sMsg": ""}]))
    fake.on("GET", "/api/v5/trade/order", okr([ORDER_ROW(ordId="555", state="live")]))
    st = await c.place_entry_with_protection("BTC/USDT", Decimal("65000.1"), Decimal("0.0015"), Decimal("67000"),
                                             Decimal("64000"), Decimal("63900.5"), long_cl)
    body = [x for x in fake.calls if x["path"] == "/api/v5/trade/order" and x["method"] == "POST"][-1]["body"]
    assert body["instId"] == "BTC-USDT" and body["tdMode"] == "cash" and body["side"] == "buy"
    assert body["ordType"] == "post_only" and body["px"] == "65000.1" and body["sz"] == "0.0015"
    assert re.fullmatch(r"[A-Za-z0-9]{1,32}", body["clOrdId"]), body["clOrdId"]
    algo = body["attachAlgoOrds"][0]
    assert re.fullmatch(r"[A-Za-z0-9]{1,32}", algo["attachAlgoClOrdId"])
    assert algo["attachAlgoClOrdId"] == attach_algo_client_id(long_cl)
    assert algo["tpTriggerPx"] == "67000" and algo["tpOrdPx"] == "67000"
    assert algo["slTriggerPx"] == "64000" and algo["slOrdPx"] == "63900.5"
    assert algo["tpTriggerPxType"] == "last" and algo["slTriggerPxType"] == "last"
    assert "tpOrdKind" not in algo
    assert st.status == "NEW" and st.order_id == "555"
    ok("place_entry_with_protection: post_only body, attachAlgoOrds TP/SL fields, ids alnum <= 32")

    # 8. post-only would cross -> REJECTED
    fake.on("GET", "/api/v5/trade/order", okr([ORDER_ROW(ordId="555", state="canceled", cancelSource="31")]))
    st = await c.place_entry_with_protection("BTC/USDT", Decimal("65000.1"), Decimal("0.0015"), Decimal("67000"),
                                             Decimal("64000"), Decimal("63900.5"), "e1")
    assert st.status == "REJECTED" and st.reject_reason == "POST_ONLY_WOULD_TAKE", st
    st = await c.get_order("BTC/USDT", order_id="555")
    assert st.status == "REJECTED"
    fake.on("GET", "/api/v5/trade/order", okr([ORDER_ROW(state="canceled", cancelSource="1")]))
    assert (await c.get_order("BTC/USDT", client_order_id="abc")).status == "CANCELED"
    assert fake.last("/api/v5/trade/order")["params"]["clOrdId"] == "abc"
    ok("post-only cancel (cancelSource 31) -> REJECTED/POST_ONLY_WOULD_TAKE; other cancel -> CANCELED")

    # 9. 51008 insufficient balance
    fake.on("POST", "/api/v5/trade/order", err("1", "51008", "Insufficient balance", "All operations failed"))
    try:
        await c.place_entry_with_protection("BTC/USDT", Decimal("65000"), Decimal("1"), Decimal("67000"),
                                            Decimal("64000"), Decimal("63900"), "e2")
        raise AssertionError("expected ExchangeError")
    except ExchangeError as e:
        assert e.code == "51008", e.code
    ok("sCode 51008 -> ExchangeError(code='51008')")

    # 10. fill parsing with base-currency fee
    fake.on("GET", "/api/v5/trade/order", okr([ORDER_ROW(state="filled", accFillSz="0.0015", avgPx="65000",
                                                          fee="-0.0000012", feeCcy="BTC")]))
    st = await c.get_order("BTC/USDT", order_id="111")
    assert st.status == "FILLED" and st.filled_qty == Decimal("0.0015") and st.avg_price == Decimal("65000")
    assert st.fee_quote == Decimal("0.078"), st.fee_quote
    fake.on("GET", "/api/v5/trade/order", okr([ORDER_ROW(state="partially_filled", accFillSz="0.001", avgPx="65000",
                                                          fee="-0.052", feeCcy="USDT")]))
    st = await c.get_order("BTC/USDT", order_id="111")
    assert st.status == "PARTIALLY_FILLED" and st.fee_quote == Decimal("0.052")
    ok("get_order fill parsing; base-ccy fee converted to quote via avgPx (0.0000012 BTC @65000 = 0.078)")

    # 11. find protective orders
    target = attach_algo_client_id("e1")
    seen_types = []
    def algo_pending(params, body):
        seen_types.append(params["ordType"])
        if params["ordType"] == "oco":
            return okr([{"algoId": "999", "algoClOrdId": "otherpr"},
                        {"algoId": "777", "algoClOrdId": target, "tpTriggerPx": "67000", "slTriggerPx": "64000"}])
        return okr([])
    fake.on("GET", "/api/v5/trade/orders-algo-pending", algo_pending)
    prot = await c.find_protective_orders("BTC/USDT", "e1")
    assert prot.stop_order_id == "777" and prot.stop_client_id == target
    assert prot.tp_order_id == "777" and prot.tp_client_id == target
    seen_types.clear()
    def cond_only(params, body):
        seen_types.append(params["ordType"])
        return okr([{"algoId": "888", "algoClOrdId": target}] if params["ordType"] == "conditional" else [])
    fake.on("GET", "/api/v5/trade/orders-algo-pending", cond_only)
    prot2 = await c.find_protective_orders("BTC/USDT", "e1")
    assert seen_types == ["oco", "conditional"] and prot2.stop_order_id == "888"
    fake.on("GET", "/api/v5/trade/orders-algo-pending", okr([]))
    assert (await c.find_protective_orders("BTC/USDT", "e1")).stop_order_id is None
    ok("find_protective_orders: matches algoClOrdId (oco then conditional), TP+SL share one algo")

    # 12. move_stop amend success
    fake.on("POST", "/api/v5/trade/amend-algos", okr([{"algoId": "777", "sCode": "0", "sMsg": ""}]))
    res = await c.move_stop("BTC/USDT", prot, Decimal("0.0015"), Decimal("65500"), Decimal("65400"))
    am = fake.last("/api/v5/trade/amend-algos")["body"]
    assert am == {"instId": "BTC-USDT", "algoId": "777", "newSlTriggerPx": "65500", "newSlOrdPx": "65400",
                  "cxlOnFail": False}, am
    assert res == prot
    ok("move_stop amend-algos success (newSlTriggerPx/newSlOrdPx, cxlOnFail=false)")

    # 13. move_stop fallback: amend fails -> cancel + new conditional
    fake.on("POST", "/api/v5/trade/amend-algos", err("1", "51279", "amend failed"))
    fake.on("POST", "/api/v5/trade/cancel-algos", okr([{"algoId": "777", "sCode": "0", "sMsg": ""}]))
    fake.on("POST", "/api/v5/trade/order-algo", lambda p, b: okr([{"algoId": "4242", "algoClOrdId": b["algoClOrdId"],
                                                                    "sCode": "0", "sMsg": ""}]))
    res = await c.move_stop("BTC/USDT", prot, Decimal("0.0015"), Decimal("65500"), Decimal("65400"))
    cx = fake.last("/api/v5/trade/cancel-algos")["body"]
    assert cx == [{"instId": "BTC-USDT", "algoId": "777"}], cx
    na = fake.last("/api/v5/trade/order-algo")["body"]
    assert na["ordType"] == "conditional" and na["side"] == "sell" and na["tdMode"] == "cash"
    assert na["sz"] == "0.0015" and na["slTriggerPx"] == "65500" and na["slOrdPx"] == "65400"
    assert re.fullmatch(r"[A-Za-z0-9]{1,32}", na["algoClOrdId"])
    assert res.stop_order_id == "4242" and res.stop_client_id == na["algoClOrdId"] and res.tp_order_id is None
    ok("move_stop fallback: amend fails -> cancel-algos + new conditional stop")

    # 14. both fail -> UNPROTECTED
    fake.on("POST", "/api/v5/trade/order-algo", err("1", "51000", "param error"))
    try:
        await c.move_stop("BTC/USDT", prot, Decimal("0.0015"), Decimal("65500"), Decimal("65400"))
        raise AssertionError("expected UNPROTECTED")
    except ExchangeError as e:
        assert e.code == "UNPROTECTED" and "UNPROTECTED" in str(e)
    ok("move_stop: amend and replacement both fail -> ExchangeError('UNPROTECTED')")

    # 15. cancel_protective_orders dedups the single OCO
    fake.on("POST", "/api/v5/trade/cancel-algos", okr([{"algoId": "777", "sCode": "0", "sMsg": ""}]))
    await c.cancel_protective_orders("BTC/USDT", prot)
    assert fake.last("/api/v5/trade/cancel-algos")["body"] == [{"instId": "BTC-USDT", "algoId": "777"}]
    ok("cancel_protective_orders cancels the shared OCO once")

    # 16. market sell
    fake.on("POST", "/api/v5/trade/order", okr([{"ordId": "666", "clOrdId": "flat1", "sCode": "0", "sMsg": ""}]))
    fake.on("GET", "/api/v5/trade/order", okr([ORDER_ROW(ordId="666", clOrdId="flat1", state="filled",
                                                          accFillSz="0.0015", avgPx="64000", fee="-0.096", feeCcy="USDT")]))
    st = await c.market_sell("BTC/USDT", Decimal("0.0015"), "flat-1")
    mb = [x for x in fake.calls if x["path"] == "/api/v5/trade/order" and x["method"] == "POST"][-1]["body"]
    assert mb == {"instId": "BTC-USDT", "tdMode": "cash", "side": "sell", "ordType": "market", "sz": "0.0015",
                  "tgtCcy": "base_ccy", "clOrdId": "flat1"}, mb
    assert st.status == "FILLED" and st.fee_quote == Decimal("0.096")
    ok("market_sell body (market, tgtCcy=base_ccy, sanitized clOrdId) and fill status")

    # 17. list open orders
    fake.on("GET", "/api/v5/trade/orders-pending", okr([ORDER_ROW(ordId="1"), ORDER_ROW(ordId="2", state="partially_filled", accFillSz="0.1", avgPx="1")]))
    orders = await c.list_open_orders("BTC/USDT")
    assert [o.order_id for o in orders] == ["1", "2"] and orders[1].status == "PARTIALLY_FILLED"
    assert fake.last("/api/v5/trade/orders-pending")["params"] == {"instType": "SPOT", "instId": "BTC-USDT"}
    ok("list_open_orders parses orders-pending")

    # 18. 50011 retry
    fake.on("GET", "/api/v5/account/trade-fee", [err("50011", msg="Too Many Requests"),
                                                okr([{"maker": "-0.0008", "taker": "-0.001"}])])
    before = len(fake.calls)
    assert (await c.get_fee_rates("BTC/USDT"))["maker"] == Decimal("0.0008")
    assert len(fake.calls) - before == 2
    fake.on("GET", "/api/v5/account/trade-fee", err("50011", msg="Too Many Requests"))
    before = len(fake.calls)
    try:
        await c.get_fee_rates("BTC/USDT"); raise AssertionError("expected error")
    except ExchangeError as e:
        assert e.code == "50011" and e.retryable
    assert len(fake.calls) - before == 3
    ok("rate limit 50011 retried (max 2 retries)")

    # 19. secrets redacted
    def leaky(params, body):
        return {"code": "50113", "msg": f"Invalid sign for key {KEY} secret {SECRET} pass {PASS}", "data": []}
    fake.on("GET", "/api/v5/account/balance", leaky)
    async def boom(method, url, headers, body):
        raise RuntimeError(f"connect failed headers={headers}")
    for cl, label in ((c, "api error"), (OKXSpotClient(KEY, SECRET, PASS, transport=boom), "transport error")):
        try:
            await cl.get_free_balance("USDT"); raise AssertionError("expected error")
        except ExchangeError as e:
            text = str(e) + repr(e.args)
            for s in (KEY, SECRET, PASS):
                assert s not in text, (label, text)
            assert "***" in text
    ok("secrets (key/secret/passphrase) never appear in raised error messages")


asyncio.run(main())
print("🎉 ALL OKX CLIENT TESTS PASSED")
EOF
