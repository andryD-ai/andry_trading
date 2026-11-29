"""OKX v5 live SPOT client (long-only, tdMode="cash").

Implements :class:`LiveSpotClient` on top of the OKX v5 REST API.

Key behaviours
--------------
* Signing: Base64(HMAC_SHA256(secret, timestamp + METHOD + requestPath[?query] + body)), ISO-8601 UTC
  timestamp with milliseconds. Demo trading uses the same base URL plus ``x-simulated-trading: 1``.
* Entry: post-only limit BUY with an attached TP/SL algo (``attachAlgoOrds``). On SPOT the TP must be
  conditional (trigger + order price). The attached algo only materialises after the parent fills
  completely, as a standalone algo whose ``algoClOrdId`` equals our ``attachAlgoClOrdId``. TP and SL live in
  ONE algo (OCO), so ``ProtectiveOrders`` carries the same id for stop and take-profit.
* A post-only order that would cross is accepted and then cancelled with ``cancelSource == "31"``; it is
  reported as ``REJECTED`` / ``POST_ONLY_WOULD_TAKE``.
* OKX publishes no explicit minimum notional for spot; ``min_notional`` is a conservative
  ``Decimal("1")`` USDT and ``min_qty`` is the instrument ``minSz``.
* Fees from ``/account/trade-fee`` are negative for charges; they are returned as positive fractions.
  Order fees in the base asset (typical for buys) are converted to quote using the average fill price.
* Requests failing with code 50011 (rate limit) are retried at most twice with a short backoff.
* Secrets (api key / secret / passphrase) are redacted from every error message.

TODO (unverified against the live venue, designed defensively):
* Behaviour of the attached TP/SL when the parent is PARTIALLY filled and then cancelled. Per the docs the
  attachment is only created after a complete fill, so a partial fill + cancel may leave the filled part
  unprotected: callers must check ``find_protective_orders`` and protect/flatten residual positions.
* Real regular-tier fee rates: always read from ``get_fee_rates`` rather than hard-coding.
* ``move_stop`` fallback replaces the OCO with a stop-only conditional algo; the take-profit is not
  re-created (``tp_*`` ids are cleared in the returned ``ProtectiveOrders``).
"""
import asyncio
import base64
import hashlib
import hmac
import json
import re
import secrets as _secrets
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Awaitable, Callable, Dict, List, Optional
from urllib.parse import urlencode

from src.core.logging import get_logger
from src.integrations.exchanges.base import (
    ExchangeError,
    LiveSpotClient,
    OrderState,
    ProtectiveOrders,
    SymbolRules,
)

logger = get_logger("okx_client")

DEFAULT_BASE_URL = "https://openapi.okx.com"
OKX_MIN_NOTIONAL = Decimal("1")  # OKX has no explicit spot min notional; conservative USDT floor
RATE_LIMIT_CODE = "50011"
MAX_RATE_LIMIT_RETRIES = 2
POST_ONLY_CANCEL_SOURCE = "31"

Transport = Callable[[str, str, Dict[str, str], str], Awaitable[Dict[str, Any]]]

_STATE_MAP = {
    "live": "NEW",
    "partially_filled": "PARTIALLY_FILLED",
    "filled": "FILLED",
    "canceled": "CANCELED",
    "mmp_canceled": "CANCELED",
}


def _dec(value: Any, default: Optional[Decimal] = Decimal("0")) -> Optional[Decimal]:
    if value is None or value == "":
        return default
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return default


def _fmt(value: Decimal) -> str:
    """Decimal -> plain string (no exponent)."""
    d = Decimal(str(value))
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def sanitize_client_id(client_id: str, max_len: int = 32) -> str:
    """OKX clOrdId / algoClOrdId: alphanumeric only, at most 32 chars."""
    cleaned = re.sub(r"[^A-Za-z0-9]", "", client_id or "")
    if not cleaned:
        cleaned = "c" + _secrets.token_hex(8)
    return cleaned[:max_len]


def attach_algo_client_id(entry_client_order_id: str) -> str:
    """Deterministic attachAlgoClOrdId derived from the entry clOrdId (so it can be found after the fill)."""
    return sanitize_client_id(entry_client_order_id)[:30] + "pr"


class OKXSpotClient(LiveSpotClient):
    exchange = "OKX"

    def __init__(self, api_key: str, api_secret: str, passphrase: str, demo: bool = True,
                 base_url: Optional[str] = None, transport: Optional[Transport] = None,
                 timeout: float = 8.0):
        self._api_key = api_key or ""
        self._api_secret = api_secret or ""
        self._passphrase = passphrase or ""
        self.demo = demo
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout
        self._transport = transport
        self._http = None
        self._rules_cache: Dict[str, SymbolRules] = {}
        self.retry_backoff = 0.25  # seconds; doubled per retry

    # ------------------------------------------------------------------ helpers
    def _redact(self, text: Any) -> str:
        out = str(text)
        for s in (self._api_secret, self._passphrase, self._api_key):
            if s:
                out = out.replace(s, "***")
        return out

    def _error(self, message: str, code: Optional[str] = None, retryable: bool = False) -> ExchangeError:
        return ExchangeError(self._redact(message), code=code, retryable=retryable)

    @staticmethod
    def _timestamp() -> str:
        now = datetime.now(timezone.utc)
        return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"

    def sign(self, timestamp: str, method: str, request_path: str, body: str = "") -> str:
        prehash = f"{timestamp}{method.upper()}{request_path}{body}"
        mac = hmac.new(self._api_secret.encode(), prehash.encode(), hashlib.sha256)
        return base64.b64encode(mac.digest()).decode()

    def venue_symbol(self, symbol: str) -> str:
        s = (symbol or "").strip().lstrip("$").upper()
        s = s.replace("/", "-").replace("_", "-")
        if "-" not in s and s.endswith("USDT") and len(s) > 4:
            s = s[:-4] + "-USDT"
        return s

    @staticmethod
    def _base_quote(inst_id: str):
        parts = inst_id.split("-")
        return (parts[0], parts[1]) if len(parts) >= 2 else (inst_id, "USDT")

    async def _default_transport(self, method: str, url: str, headers: Dict[str, str], body: str) -> Dict[str, Any]:
        import httpx

        if self._http is None:
            self._http = httpx.AsyncClient(timeout=self.timeout)
        resp = await self._http.request(method, url, headers=headers, content=body or None)
        try:
            return resp.json()
        except ValueError:
            raise self._error(f"OKX HTTP {resp.status_code}: non-JSON response",
                              code=f"HTTP{resp.status_code}", retryable=resp.status_code >= 500)

    async def close(self) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def _request(self, method: str, path: str, params: Optional[Dict[str, Any]] = None,
                       body: Any = None, signed: bool = True) -> List[Dict[str, Any]]:
        method = method.upper()
        request_path = path
        if params:
            clean = {k: v for k, v in params.items() if v is not None and v != ""}
            if clean:
                request_path = f"{path}?{urlencode(clean)}"
        body_str = json.dumps(body, separators=(",", ":")) if body is not None else ""
        transport = self._transport or self._default_transport

        attempt = 0
        while True:
            headers = {"Content-Type": "application/json"}
            if signed:
                ts = self._timestamp()
                headers.update({
                    "OK-ACCESS-KEY": self._api_key,
                    "OK-ACCESS-SIGN": self.sign(ts, method, request_path, body_str),
                    "OK-ACCESS-TIMESTAMP": ts,
                    "OK-ACCESS-PASSPHRASE": self._passphrase,
                })
            if self.demo:
                headers["x-simulated-trading"] = "1"
            try:
                resp = await transport(method, self.base_url + request_path, headers, body_str)
            except ExchangeError as exc:
                raise self._error(str(exc), code=exc.code, retryable=exc.retryable) from None
            except Exception as exc:  # network / timeout
                raise self._error(f"OKX transport error on {method} {path}: {exc!r}",
                                  code="TRANSPORT", retryable=True) from None

            if not isinstance(resp, dict):
                raise self._error(f"OKX unexpected response on {method} {path}", code="BAD_RESPONSE")
            code = str(resp.get("code", ""))
            data = resp.get("data") or []
            if code == "0":
                # single-order endpoints may still flag per-item failures
                for item in data:
                    if isinstance(item, dict) and str(item.get("sCode", "0")) not in ("0", ""):
                        raise self._error(f"OKX {path} item error {item.get('sCode')}: {item.get('sMsg', '')}",
                                          code=str(item.get("sCode")))
                return data

            item_code, item_msg = None, ""
            for item in data:
                if isinstance(item, dict) and str(item.get("sCode", "0")) not in ("0", ""):
                    item_code, item_msg = str(item.get("sCode")), item.get("sMsg", "")
                    break
            err_code = item_code or code
            if err_code == RATE_LIMIT_CODE and attempt < MAX_RATE_LIMIT_RETRIES:
                attempt += 1
                await asyncio.sleep(self.retry_backoff * attempt)
                continue
            msg = item_msg or resp.get("msg", "")
            raise self._error(f"OKX {method} {path} failed {err_code}: {msg}", code=err_code,
                              retryable=err_code == RATE_LIMIT_CODE)

    def _parse_order(self, row: Dict[str, Any]) -> OrderState:
        inst_id = row.get("instId", "")
        base, quote = self._base_quote(inst_id)
        state = str(row.get("state", ""))
        status = _STATE_MAP.get(state, "UNKNOWN")
        filled = _dec(row.get("accFillSz"))
        avg = _dec(row.get("avgPx"), None)
        if avg is not None and avg == 0:
            avg = None
        reject_reason = None
        cancel_source = str(row.get("cancelSource", "") or "")
        if status == "CANCELED" and cancel_source == POST_ONLY_CANCEL_SOURCE and filled == 0:
            status, reject_reason = "REJECTED", "POST_ONLY_WOULD_TAKE"

        fee = _dec(row.get("fee"))  # negative = charged, positive = rebate
        fee_ccy = str(row.get("feeCcy", "") or "").upper()
        fee_quote = Decimal("0")
        if fee:
            if fee_ccy == quote.upper() or not fee_ccy:
                fee_quote = -fee
            elif fee_ccy == base.upper():
                if avg is not None:
                    fee_quote = -fee * avg
                else:
                    logger.warning(f"OKX order {row.get('ordId')}: base fee without avgPx, fee not converted")
            else:
                logger.warning(f"OKX order {row.get('ordId')}: fee in unsupported ccy {fee_ccy}, ignored")
        return OrderState(
            order_id=str(row.get("ordId", "")),
            client_order_id=str(row.get("clOrdId", "")),
            status=status,
            filled_qty=filled,
            avg_price=avg,
            fee_quote=fee_quote,
            reject_reason=reject_reason,
            raw=row,
        )

    # ------------------------------------------------------------- market info
    async def get_symbol_rules(self, symbol: str) -> SymbolRules:
        inst_id = self.venue_symbol(symbol)
        if inst_id in self._rules_cache:
            return self._rules_cache[inst_id]
        data = await self._request("GET", "/api/v5/public/instruments",
                                   {"instType": "SPOT", "instId": inst_id}, signed=False)
        if not data:
            raise self._error(f"OKX instrument {inst_id} not found", code="SYMBOL_NOT_FOUND")
        row = data[0]
        if str(row.get("state", "live")) != "live":
            raise self._error(f"OKX instrument {inst_id} not live (state={row.get('state')})",
                              code="SYMBOL_NOT_TRADING")
        rules = SymbolRules(
            symbol=inst_id,
            tick_size=_dec(row.get("tickSz")),
            qty_step=_dec(row.get("lotSz")),
            min_qty=_dec(row.get("minSz")),
            min_notional=OKX_MIN_NOTIONAL,
        )
        if rules.tick_size <= 0 or rules.qty_step <= 0:
            raise self._error(f"OKX instrument {inst_id} has invalid tick/lot size", code="BAD_RULES")
        self._rules_cache[inst_id] = rules
        return rules

    async def get_fee_rates(self, symbol: str) -> Dict[str, Decimal]:
        inst_id = self.venue_symbol(symbol)
        data = await self._request("GET", "/api/v5/account/trade-fee", {"instType": "SPOT", "instId": inst_id})
        if not data:
            raise self._error(f"OKX trade-fee empty for {inst_id}", code="NO_FEE")
        row = data[0]
        # OKX: negative = charged, positive = rebate -> return the charge as a positive fraction
        return {"maker": -_dec(row.get("maker")), "taker": -_dec(row.get("taker"))}

    async def get_free_balance(self, asset: str) -> Decimal:
        ccy = asset.strip().lstrip("$").upper()
        data = await self._request("GET", "/api/v5/account/balance", {"ccy": ccy})
        if not data:
            return Decimal("0")
        for d in data[0].get("details") or []:
            if str(d.get("ccy", "")).upper() == ccy:
                return _dec(d.get("availBal"))
        return Decimal("0")

    async def get_total_balance(self, asset: str) -> Decimal:
        """Cash balance incl. amounts frozen by open orders (cashBal)."""
        ccy = asset.strip().lstrip("$").upper()
        data = await self._request("GET", "/api/v5/account/balance", {"ccy": ccy})
        if not data:
            return Decimal("0")
        for d in data[0].get("details") or []:
            if str(d.get("ccy", "")).upper() == ccy:
                return _dec(d.get("cashBal") or d.get("eq"))
        return Decimal("0")

    # ------------------------------------------------------------------ orders
    async def place_entry_with_protection(self, symbol: str, price: Decimal, qty: Decimal, take_profit: Decimal,
                                          stop_trigger: Decimal, stop_limit: Decimal,
                                          client_order_id: str) -> OrderState:
        inst_id = self.venue_symbol(symbol)
        cl_id = sanitize_client_id(client_order_id)
        body = {
            "instId": inst_id,
            "tdMode": "cash",
            "side": "buy",
            "ordType": "post_only",
            "px": _fmt(price),
            "sz": _fmt(qty),
            "clOrdId": cl_id,
            "attachAlgoOrds": [{
                "attachAlgoClOrdId": attach_algo_client_id(cl_id),
                "tpTriggerPx": _fmt(take_profit),
                "tpOrdPx": _fmt(take_profit),
                "tpTriggerPxType": "last",
                "slTriggerPx": _fmt(stop_trigger),
                "slOrdPx": _fmt(stop_limit),
                "slTriggerPxType": "last",
            }],
        }
        data = await self._request("POST", "/api/v5/trade/order", body=body)
        row = data[0] if data else {}
        state = OrderState(order_id=str(row.get("ordId", "")), client_order_id=str(row.get("clOrdId") or cl_id),
                           status="NEW", raw=row)
        # A crossing post-only is accepted then cancelled asynchronously: check once (best effort).
        try:
            return await self.get_order(symbol, order_id=state.order_id or None, client_order_id=cl_id)
        except ExchangeError as exc:
            logger.warning(f"OKX post-place status check failed for {cl_id}: {exc}")
            return state

    async def get_order(self, symbol: str, order_id: Optional[str] = None,
                        client_order_id: Optional[str] = None) -> OrderState:
        inst_id = self.venue_symbol(symbol)
        if not order_id and not client_order_id:
            raise self._error("get_order needs order_id or client_order_id", code="BAD_ARGS")
        params = {"instId": inst_id}
        if order_id:
            params["ordId"] = order_id
        else:
            params["clOrdId"] = sanitize_client_id(client_order_id)
        data = await self._request("GET", "/api/v5/trade/order", params)
        if not data:
            return OrderState(order_id=order_id or "", client_order_id=client_order_id or "", status="UNKNOWN")
        return self._parse_order(data[0])

    async def cancel_order(self, symbol: str, order_id: Optional[str] = None,
                           client_order_id: Optional[str] = None) -> bool:
        inst_id = self.venue_symbol(symbol)
        if not order_id and not client_order_id:
            raise self._error("cancel_order needs order_id or client_order_id", code="BAD_ARGS")
        body: Dict[str, Any] = {"instId": inst_id}
        if order_id:
            body["ordId"] = order_id
        else:
            body["clOrdId"] = sanitize_client_id(client_order_id)
        await self._request("POST", "/api/v5/trade/cancel-order", body=body)
        return True

    async def find_protective_orders(self, symbol: str, entry_client_order_id: str) -> ProtectiveOrders:
        inst_id = self.venue_symbol(symbol)
        target = attach_algo_client_id(sanitize_client_id(entry_client_order_id))
        for ord_type in ("oco", "conditional"):
            data = await self._request("GET", "/api/v5/trade/orders-algo-pending",
                                       {"ordType": ord_type, "instType": "SPOT", "instId": inst_id})
            for row in data:
                if str(row.get("algoClOrdId", "")) == target:
                    algo_id = str(row.get("algoId", "")) or None
                    has_tp = bool(row.get("tpTriggerPx"))
                    return ProtectiveOrders(stop_order_id=algo_id, stop_client_id=target,
                                            tp_order_id=algo_id if has_tp or ord_type == "oco" else None,
                                            tp_client_id=target if has_tp or ord_type == "oco" else None)
        return ProtectiveOrders()

    async def move_stop(self, symbol: str, protective: ProtectiveOrders, qty: Decimal,
                        stop_trigger: Decimal, stop_limit: Decimal) -> ProtectiveOrders:
        inst_id = self.venue_symbol(symbol)
        amend: Dict[str, Any] = {"instId": inst_id, "newSlTriggerPx": _fmt(stop_trigger),
                                 "newSlOrdPx": _fmt(stop_limit), "cxlOnFail": False}
        if protective.stop_order_id:
            amend["algoId"] = protective.stop_order_id
        elif protective.stop_client_id:
            amend["algoClOrdId"] = protective.stop_client_id
        else:
            amend = {}
        if amend:
            try:
                await self._request("POST", "/api/v5/trade/amend-algos", body=amend)
                return protective
            except ExchangeError as exc:
                logger.warning(f"OKX amend-algos failed ({exc.code}); replacing stop for {inst_id}")
            try:
                await self.cancel_protective_orders(symbol, protective)
            except ExchangeError as exc:
                # State uncertain (old algo may or may not exist): let the caller flatten.
                raise self._error(f"UNPROTECTED: cancel of old stop failed ({exc.code}): {exc}",
                                  code="UNPROTECTED") from None

        base_id = protective.stop_client_id or protective.stop_order_id or "stop"
        new_cl = sanitize_client_id(base_id)[:24] + "r" + _secrets.token_hex(3)[:6]
        body = {"instId": inst_id, "tdMode": "cash", "side": "sell", "ordType": "conditional",
                "sz": _fmt(qty), "slTriggerPx": _fmt(stop_trigger), "slOrdPx": _fmt(stop_limit),
                "slTriggerPxType": "last", "algoClOrdId": new_cl}
        try:
            data = await self._request("POST", "/api/v5/trade/order-algo", body=body)
        except ExchangeError as exc:
            raise self._error(f"UNPROTECTED: replacement stop failed ({exc.code}): {exc}",
                              code="UNPROTECTED") from None
        row = data[0] if data else {}
        return ProtectiveOrders(stop_order_id=str(row.get("algoId", "")) or None,
                                stop_client_id=str(row.get("algoClOrdId") or new_cl))

    async def cancel_protective_orders(self, symbol: str, protective: ProtectiveOrders) -> None:
        inst_id = self.venue_symbol(symbol)
        items: List[Dict[str, str]] = []
        seen = set()
        for algo_id, cl_id in ((protective.stop_order_id, protective.stop_client_id),
                               (protective.tp_order_id, protective.tp_client_id)):
            key = algo_id or cl_id
            if not key or key in seen:
                continue
            seen.add(key)
            items.append({"instId": inst_id, "algoId": algo_id} if algo_id
                         else {"instId": inst_id, "algoClOrdId": cl_id})
        if items:
            await self._request("POST", "/api/v5/trade/cancel-algos", body=items)

    async def market_sell(self, symbol: str, qty: Decimal, client_order_id: str) -> OrderState:
        inst_id = self.venue_symbol(symbol)
        cl_id = sanitize_client_id(client_order_id)
        body = {"instId": inst_id, "tdMode": "cash", "side": "sell", "ordType": "market",
                "sz": _fmt(qty), "tgtCcy": "base_ccy", "clOrdId": cl_id}
        data = await self._request("POST", "/api/v5/trade/order", body=body)
        row = data[0] if data else {}
        state = OrderState(order_id=str(row.get("ordId", "")), client_order_id=str(row.get("clOrdId") or cl_id),
                           status="NEW", raw=row)
        try:
            return await self.get_order(symbol, order_id=state.order_id or None, client_order_id=cl_id)
        except ExchangeError as exc:
            logger.warning(f"OKX market sell status check failed for {cl_id}: {exc}")
            return state

    async def list_open_orders(self, symbol: Optional[str] = None) -> List[OrderState]:
        params: Dict[str, Any] = {"instType": "SPOT"}
        if symbol:
            params["instId"] = self.venue_symbol(symbol)
        data = await self._request("GET", "/api/v5/trade/orders-pending", params)
        return [self._parse_order(r) for r in data]

    async def list_balances(self) -> Dict[str, Decimal]:
        data = await self._request("GET", "/api/v5/account/balance")
        out: Dict[str, Decimal] = {}
        for d in (data[0].get("details") or []) if data else []:
            free = _dec(d.get("availBal"))
            if free > 0:
                out[str(d.get("ccy", "")).upper()] = free
        return out

    async def cancel_all_open_orders(self) -> int:
        n = 0
        try:
            pending = await self._request("GET", "/api/v5/trade/orders-pending", {"instType": "SPOT"})
            items = [{"instId": r.get("instId"), "ordId": r.get("ordId")} for r in pending if r.get("ordId")]
            for i in range(0, len(items), 20):
                await self._request("POST", "/api/v5/trade/cancel-batch-orders", body=items[i:i + 20])
                n += len(items[i:i + 20])
        except ExchangeError as exc:
            logger.warning("okx_cancel_all_orders_failed", error=str(exc))
        for ord_type in ("oco", "conditional"):
            try:
                algos = await self._request("GET", "/api/v5/trade/orders-algo-pending", {"instType": "SPOT", "ordType": ord_type})
                items = [{"instId": a.get("instId"), "algoId": a.get("algoId")} for a in algos if a.get("algoId")]
                for i in range(0, len(items), 10):
                    await self._request("POST", "/api/v5/trade/cancel-algos", body=items[i:i + 10])
                    n += len(items[i:i + 10])
            except ExchangeError as exc:
                logger.warning("okx_cancel_all_algos_failed", ord_type=ord_type, error=str(exc))
        return n

