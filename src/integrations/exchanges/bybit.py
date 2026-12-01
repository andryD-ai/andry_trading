"""Bybit V5 spot client (Unified Trading Account), long-only.

Verified against the official V5 docs (2026-11):
- Signing: hex HMAC_SHA256(secret, timestamp + apiKey + recvWindow + (queryString | jsonBody)).
- Entry: POST /v5/order/create category=spot, orderType=Limit, timeInForce=PostOnly, with attached
  takeProfit / stopLoss (tpOrderType / slOrderType = Limit, tpLimitPrice / slLimitPrice).
- A PostOnly order that would take is accepted then Cancelled with rejectReason EC_PostOnlyWillTakeLiquidity.
- Stops after fill are tpsl orders (orderFilter=tpslOrder).

Not verified in the docs (handled defensively, must be checked on testnet / demo before CANARY):
- attached TP/SL behaviour on a partial fill; whether the attached TP+SL become one bidirectional order;
- amending an attached stop after fill (we try amend first, then cancel + new tpslOrder, else raise UNPROTECTED).
"""
import hashlib
import hmac
import json
import time
from decimal import Decimal
from typing import Any, Awaitable, Callable, Dict, List, Optional
from urllib.parse import urlencode

import httpx

from src.core.logging import get_logger
from src.integrations.exchanges.base import (
    ExchangeError,
    LinearPosition,
    LiveSpotClient,
    OrderState,
    ProtectiveOrders,
    SymbolRules,
)

logger = get_logger("bybit_client")

BASE_URLS = {
    "mainnet": "https://api.bybit.com",
    "testnet": "https://api-testnet.bybit.com",
    "demo": "https://api-demo.bybit.com",
}
RECV_WINDOW = "5000"
_STATUS_MAP = {
    "New": "NEW", "Untriggered": "NEW", "Triggered": "NEW", "Created": "NEW",
    "PartiallyFilled": "PARTIALLY_FILLED",
    "Filled": "FILLED",
    "Cancelled": "CANCELED", "Deactivated": "CANCELED", "PartiallyFilledCanceled": "CANCELED",
    "Rejected": "REJECTED",
}
Transport = Callable[[str, str, Dict[str, str], str], Awaitable[Dict[str, Any]]]


class BybitSpotClient(LiveSpotClient):
    exchange = "BYBIT"
    supports_isolated_linear_shorts = True

    def __init__(self, api_key: str, api_secret: str, environment: str = "testnet",
                 base_url: Optional[str] = None, transport: Optional[Transport] = None, timeout: float = 8.0):
        self.api_key = api_key or ""
        self.api_secret = api_secret or ""
        self.environment = environment if environment in BASE_URLS else "testnet"
        self.base_url = (base_url or BASE_URLS[self.environment]).rstrip("/")
        self.timeout = timeout
        self._transport = transport

    # ------------------------------------------------------------------ transport

    def _redact(self, text: str) -> str:
        out = str(text)
        for secret in (self.api_key, self.api_secret):
            if secret:
                out = out.replace(secret, "***")
        return out

    def sign(self, timestamp: str, payload: str) -> str:
        return hmac.new(self.api_secret.encode(), f"{timestamp}{self.api_key}{RECV_WINDOW}{payload}".encode(),
                        hashlib.sha256).hexdigest()

    async def _request(self, method: str, path: str, params: Optional[Dict[str, Any]] = None,
                       body: Optional[Dict[str, Any]] = None, retries: int = 2) -> Dict[str, Any]:
        ts = str(int(time.time() * 1000))
        query = urlencode({k: v for k, v in (params or {}).items() if v is not None}) if method == "GET" else ""
        body_str = json.dumps(body, separators=(",", ":")) if body is not None else ""
        headers = {
            "X-BAPI-API-KEY": self.api_key,
            "X-BAPI-TIMESTAMP": ts,
            "X-BAPI-RECV-WINDOW": RECV_WINDOW,
            "X-BAPI-SIGN": self.sign(ts, query if method == "GET" else body_str),
            "Content-Type": "application/json",
        }
        url = f"{self.base_url}{path}" + (f"?{query}" if query else "")
        try:
            if self._transport:
                data = await self._transport(method, url, headers, body_str)
            else:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    resp = await client.request(method, url, headers=headers, content=body_str or None)
                    data = resp.json()
        except Exception as exc:
            raise ExchangeError(self._redact(f"{type(exc).__name__}: {exc}"), retryable=True) from None
        code = str(data.get("retCode", ""))
        if code == "0":
            return data.get("result") or {}
        if code == "10006" and retries > 0:  # rate limited
            import asyncio
            await asyncio.sleep(0.5)
            return await self._request(method, path, params, body, retries - 1)
        raise ExchangeError(self._redact(f"Bybit {path} retCode={code}: {data.get('retMsg')}"), code=code)

    # ------------------------------------------------------------------ interface

    def venue_symbol(self, symbol: str) -> str:
        return symbol.replace("$", "").replace("/", "").replace("-", "").upper()

    async def get_symbol_rules(self, symbol: str) -> SymbolRules:
        vs = self.venue_symbol(symbol)
        res = await self._request("GET", "/v5/market/instruments-info", {"category": "spot", "symbol": vs})
        items = res.get("list") or []
        if not items:
            raise ExchangeError(f"Bybit symbol {vs} not found", code="SYMBOL")
        it = items[0]
        lot, price = it.get("lotSizeFilter") or {}, it.get("priceFilter") or {}
        step = Decimal(str(lot.get("basePrecision") or "0.000001"))
        return SymbolRules(
            symbol=vs,
            tick_size=Decimal(str(price.get("tickSize") or "0.01")),
            qty_step=step,
            min_qty=step,
            min_notional=Decimal(str(lot.get("minOrderAmt") or "5")),
        )

    async def get_fee_rates(self, symbol: str) -> Dict[str, Decimal]:
        res = await self._request("GET", "/v5/account/fee-rate", {"category": "spot", "symbol": self.venue_symbol(symbol)})
        it = (res.get("list") or [{}])[0]
        return {"maker": abs(Decimal(str(it.get("makerFeeRate") or "0.001"))),
                "taker": abs(Decimal(str(it.get("takerFeeRate") or "0.001")))}

    async def get_free_balance(self, asset: str) -> Decimal:
        res = await self._request("GET", "/v5/account/wallet-balance", {"accountType": "UNIFIED", "coin": asset.upper()})
        for acct in res.get("list") or []:
            for c in acct.get("coin") or []:
                if str(c.get("coin", "")).upper() == asset.upper():
                    wallet = Decimal(str(c.get("walletBalance") or "0"))
                    locked = Decimal(str(c.get("locked") or "0"))
                    return max(Decimal("0"), wallet - locked)
        return Decimal("0")

    async def get_total_balance(self, asset: str) -> Decimal:
        res = await self._request("GET", "/v5/account/wallet-balance", {"accountType": "UNIFIED", "coin": asset.upper()})
        for acct in res.get("list") or []:
            for c in acct.get("coin") or []:
                if str(c.get("coin", "")).upper() == asset.upper():
                    return Decimal(str(c.get("walletBalance") or "0"))
        return Decimal("0")

    async def place_entry_with_protection(self, symbol: str, price: Decimal, qty: Decimal, take_profit: Decimal,
                                          stop_trigger: Decimal, stop_limit: Decimal, client_order_id: str) -> OrderState:
        body = {
            "category": "spot", "symbol": self.venue_symbol(symbol), "side": "Buy", "orderType": "Limit",
            "qty": str(qty), "price": str(price), "timeInForce": "PostOnly", "orderLinkId": client_order_id[:36],
            "takeProfit": str(take_profit), "tpOrderType": "Limit", "tpLimitPrice": str(take_profit),
            "stopLoss": str(stop_trigger), "slOrderType": "Limit", "slLimitPrice": str(stop_limit),
        }
        res = await self._request("POST", "/v5/order/create", body=body)
        return OrderState(order_id=str(res.get("orderId", "")), client_order_id=str(res.get("orderLinkId", client_order_id)),
                          status="NEW", raw=res)

    async def _executions_fee_quote(self, symbol: str, order_id: str, category: str = "spot") -> Decimal:
        res = await self._request("GET", "/v5/execution/list", {"category": category, "symbol": self.venue_symbol(symbol),
                                                                "orderId": order_id, "limit": 100})
        total = Decimal("0")
        quote = "USDT"
        for ex in res.get("list") or []:
            fee = abs(Decimal(str(ex.get("execFee") or "0")))
            ccy = str(ex.get("feeCurrency") or quote).upper()
            total += fee if ccy == quote else fee * Decimal(str(ex.get("execPrice") or "0"))
        return total

    def _parse_order(self, it: Dict[str, Any]) -> OrderState:
        raw_status = str(it.get("orderStatus", ""))
        status = _STATUS_MAP.get(raw_status, "UNKNOWN")
        reason = it.get("rejectReason") or None
        if reason == "EC_PostOnlyWillTakeLiquidity":
            status, reason = "REJECTED", "POST_ONLY_WOULD_TAKE"
        filled = Decimal(str(it.get("cumExecQty") or "0"))
        avg = it.get("avgPrice")
        return OrderState(
            order_id=str(it.get("orderId", "")), client_order_id=str(it.get("orderLinkId", "")), status=status,
            filled_qty=filled, avg_price=Decimal(str(avg)) if avg not in (None, "", "0") else None,
            reject_reason=reason if reason not in ("EC_NoError", "") else None, raw=it,
        )

    async def get_order(self, symbol: str, order_id: Optional[str] = None,
                        client_order_id: Optional[str] = None) -> OrderState:
        params = {"category": "spot", "symbol": self.venue_symbol(symbol), "orderId": order_id, "orderLinkId": client_order_id}
        items = (await self._request("GET", "/v5/order/realtime", params)).get("list") or []
        if not items:
            items = (await self._request("GET", "/v5/order/history", params)).get("list") or []
        if not items:
            return OrderState(order_id=order_id or "", client_order_id=client_order_id or "", status="UNKNOWN")
        state = self._parse_order(items[0])
        if state.filled_qty > 0 and state.order_id:
            state.fee_quote = await self._executions_fee_quote(symbol, state.order_id)
        return state

    async def cancel_order(self, symbol: str, order_id: Optional[str] = None,
                           client_order_id: Optional[str] = None) -> bool:
        try:
            await self._request("POST", "/v5/order/cancel", body={
                "category": "spot", "symbol": self.venue_symbol(symbol),
                **({"orderId": order_id} if order_id else {"orderLinkId": client_order_id}),
            })
            return True
        except ExchangeError as exc:
            if exc.code == "170213":  # order does not exist (already filled / cancelled)
                return False
            raise

    async def find_protective_orders(self, symbol: str, entry_client_order_id: str) -> ProtectiveOrders:
        items = (await self._request("GET", "/v5/order/realtime", {
            "category": "spot", "symbol": self.venue_symbol(symbol), "orderFilter": "tpslOrder", "openOnly": 0,
        })).get("list") or []
        prot = ProtectiveOrders()
        for it in items:
            if str(it.get("side")) != "Sell" or _STATUS_MAP.get(str(it.get("orderStatus")), "") not in ("NEW",):
                continue
            kind = str(it.get("stopOrderType", ""))
            if kind in ("StopLoss", "PartialStopLoss", "tpslOrder", "OcoOrder", "BidirectionalTpslOrder") and not prot.stop_order_id:
                prot.stop_order_id, prot.stop_client_id = str(it.get("orderId")), str(it.get("orderLinkId") or "")
            if kind in ("TakeProfit", "PartialTakeProfit", "OcoOrder", "BidirectionalTpslOrder") and not prot.tp_order_id:
                prot.tp_order_id, prot.tp_client_id = str(it.get("orderId")), str(it.get("orderLinkId") or "")
        return prot

    async def move_stop(self, symbol: str, protective: ProtectiveOrders, qty: Decimal,
                        stop_trigger: Decimal, stop_limit: Decimal) -> ProtectiveOrders:
        vs = self.venue_symbol(symbol)
        if protective.stop_order_id:
            try:
                await self._request("POST", "/v5/order/amend", body={
                    "category": "spot", "symbol": vs, "orderId": protective.stop_order_id,
                    "triggerPrice": str(stop_trigger), "price": str(stop_limit),
                })
                return protective
            except ExchangeError as exc:
                logger.warning("bybit_stop_amend_failed_replacing", code=exc.code, error=str(exc))
                try:
                    await self._request("POST", "/v5/order/cancel", body={
                        "category": "spot", "symbol": vs, "orderId": protective.stop_order_id, "orderFilter": "tpslOrder"})
                except ExchangeError:
                    pass
        link = f"SL{int(time.time() * 1000)}"
        try:
            res = await self._request("POST", "/v5/order/create", body={
                "category": "spot", "symbol": vs, "side": "Sell", "orderType": "Limit", "qty": str(qty),
                "price": str(stop_limit), "triggerPrice": str(stop_trigger), "orderFilter": "tpslOrder", "orderLinkId": link,
            })
        except ExchangeError as exc:
            raise ExchangeError(f"UNPROTECTED: new stop rejected ({exc})", code="UNPROTECTED") from None
        # A bidirectional TP+SL order (if that is what Bybit created) is gone now: the take-profit is managed by the bot
        same = protective.tp_order_id == protective.stop_order_id
        return ProtectiveOrders(stop_order_id=str(res.get("orderId")), stop_client_id=link,
                                tp_order_id=None if same else protective.tp_order_id,
                                tp_client_id=None if same else protective.tp_client_id)

    async def cancel_protective_orders(self, symbol: str, protective: ProtectiveOrders) -> None:
        vs = self.venue_symbol(symbol)
        for oid in {protective.stop_order_id, protective.tp_order_id} - {None}:
            try:
                await self._request("POST", "/v5/order/cancel", body={
                    "category": "spot", "symbol": vs, "orderId": oid, "orderFilter": "tpslOrder"})
            except ExchangeError as exc:
                if exc.code != "170213":
                    raise

    async def market_sell(self, symbol: str, qty: Decimal, client_order_id: str) -> OrderState:
        res = await self._request("POST", "/v5/order/create", body={
            "category": "spot", "symbol": self.venue_symbol(symbol), "side": "Sell", "orderType": "Market",
            "qty": str(qty), "marketUnit": "baseCoin", "orderLinkId": client_order_id[:36],
        })
        return OrderState(order_id=str(res.get("orderId", "")), client_order_id=client_order_id, status="NEW", raw=res)

    async def list_open_orders(self, symbol: Optional[str] = None) -> List[OrderState]:
        params = {"category": "spot", "openOnly": 0}
        if symbol:
            params["symbol"] = self.venue_symbol(symbol)
        items = (await self._request("GET", "/v5/order/realtime", params)).get("list") or []
        return [self._parse_order(it) for it in items]

    async def list_balances(self) -> Dict[str, Decimal]:
        res = await self._request("GET", "/v5/account/wallet-balance", {"accountType": "UNIFIED"})
        out: Dict[str, Decimal] = {}
        for acct in res.get("list") or []:
            for c in acct.get("coin") or []:
                free = Decimal(str(c.get("walletBalance") or "0")) - Decimal(str(c.get("locked") or "0"))
                if free > 0:
                    out[str(c.get("coin", "")).upper()] = free
        return out

    async def cancel_all_open_orders(self) -> int:
        n = 0
        for flt in ("Order", "tpslOrder", "StopOrder", "OcoOrder", "BidirectionalTpslOrder"):
            try:
                res = await self._request("POST", "/v5/order/cancel-all", body={"category": "spot", "orderFilter": flt})
                n += len(res.get("list") or [])
            except ExchangeError as exc:
                logger.warning("bybit_cancel_all_failed", order_filter=flt, error=str(exc))
        return n

    # ------------------------------------------------------------------ isolated 1x linear perpetual shorts

    async def ensure_isolated_1x_short(self, symbol: str, leverage: int = 1) -> None:
        """Force account margin mode to ISOLATED_MARGIN and symbol leverage to `leverage` (1..10, never cross)."""
        vs = self.venue_symbol(symbol)
        lev = str(max(1, min(10, int(leverage))))
        try:
            await self._request("POST", "/v5/account/set-margin-mode", body={"setMarginMode": "ISOLATED_MARGIN"})
        except ExchangeError as exc:
            # 110026 / already ISOLATED_MARGIN is fine; any other failure blocks entry
            if "ISOLATED" not in str(exc).upper() and exc.code not in ("110026", "3400045"):
                raise
        try:
            await self._request("POST", "/v5/position/set-leverage", body={
                "category": "linear", "symbol": vs, "buyLeverage": lev, "sellLeverage": lev,
            })
        except ExchangeError as exc:
            if exc.code != "110043":  # leverage not modified
                raise

    async def get_linear_symbol_rules(self, symbol: str) -> SymbolRules:
        vs = self.venue_symbol(symbol)
        res = await self._request("GET", "/v5/market/instruments-info", {"category": "linear", "symbol": vs})
        items = res.get("list") or []
        if not items:
            raise ExchangeError(f"Bybit linear symbol {vs} not found", code="SYMBOL")
        it = items[0]
        lot, price = it.get("lotSizeFilter") or {}, it.get("priceFilter") or {}
        step = Decimal(str(lot.get("qtyStep") or "0.001"))
        min_qty = Decimal(str(lot.get("minOrderQty") or step))
        return SymbolRules(
            symbol=vs,
            tick_size=Decimal(str(price.get("tickSize") or "0.01")),
            qty_step=step,
            min_qty=min_qty,
            min_notional=Decimal(str(lot.get("minNotionalValue") or "5")),
        )

    async def place_linear_short_with_protection(
        self, symbol: str, price: Decimal, qty: Decimal,
        take_profit: Decimal, stop_trigger: Decimal, client_order_id: str,
    ) -> OrderState:
        body = {
            "category": "linear",
            "symbol": self.venue_symbol(symbol),
            "side": "Sell",
            "orderType": "Limit",
            "qty": str(qty),
            "price": str(price),
            "timeInForce": "PostOnly",
            "positionIdx": 0,
            "orderLinkId": client_order_id[:36],
            "takeProfit": str(take_profit),
            "stopLoss": str(stop_trigger),
            "tpslMode": "Full",
        }
        res = await self._request("POST", "/v5/order/create", body=body)
        return OrderState(
            order_id=str(res.get("orderId", "")),
            client_order_id=str(res.get("orderLinkId", client_order_id)),
            status="NEW",
            raw=res,
        )

    async def get_linear_order(self, symbol: str, order_id: Optional[str] = None,
                               client_order_id: Optional[str] = None) -> OrderState:
        params = {"category": "linear", "symbol": self.venue_symbol(symbol), "orderId": order_id, "orderLinkId": client_order_id}
        items = (await self._request("GET", "/v5/order/realtime", params)).get("list") or []
        if not items:
            items = (await self._request("GET", "/v5/order/history", params)).get("list") or []
        if not items:
            return OrderState(order_id=order_id or "", client_order_id=client_order_id or "", status="UNKNOWN")
        state = self._parse_order(items[0])
        if state.filled_qty > 0 and state.order_id:
            state.fee_quote = await self._executions_fee_quote(symbol, state.order_id, category="linear")
        return state

    async def cancel_linear_order(self, symbol: str, order_id: Optional[str] = None,
                                  client_order_id: Optional[str] = None) -> bool:
        try:
            await self._request("POST", "/v5/order/cancel", body={
                "category": "linear", "symbol": self.venue_symbol(symbol),
                **({"orderId": order_id} if order_id else {"orderLinkId": client_order_id}),
            })
            return True
        except ExchangeError as exc:
            if exc.code in ("110001", "170213"):
                return False
            raise

    async def amend_linear_tpsl(self, symbol: str, take_profit: Optional[Decimal] = None,
                                stop_loss: Optional[Decimal] = None) -> bool:
        body: Dict[str, Any] = {
            "category": "linear",
            "symbol": self.venue_symbol(symbol),
            "positionIdx": 0,
            "tpslMode": "Full",
        }
        if take_profit is not None:
            body["takeProfit"] = str(take_profit)
        if stop_loss is not None:
            body["stopLoss"] = str(stop_loss)
        await self._request("POST", "/v5/position/trading-stop", body=body)
        return True

    async def close_linear_short_market(self, symbol: str, qty: Decimal, client_order_id: str) -> OrderState:
        res = await self._request("POST", "/v5/order/create", body={
            "category": "linear",
            "symbol": self.venue_symbol(symbol),
            "side": "Buy",
            "orderType": "Market",
            "qty": str(qty),
            "reduceOnly": True,
            "positionIdx": 0,
            "orderLinkId": client_order_id[:36],
        })
        return OrderState(order_id=str(res.get("orderId", "")), client_order_id=client_order_id, status="NEW", raw=res)

    def _parse_linear_position(self, it: Dict[str, Any]) -> Optional[LinearPosition]:
        size = Decimal(str(it.get("size") or "0"))
        if size <= 0:
            return None
        # Unified ISOLATED_MARGIN returns tradeMode=1 (isolated) or isIsolated=True
        is_iso = it.get("tradeMode") in (1, "1") or bool(it.get("isIsolated", True))
        return LinearPosition(
            symbol=str(it.get("symbol") or ""),
            side=str(it.get("side") or ""),
            size=size,
            avg_price=Decimal(str(it.get("avgPrice") or "0")),
            leverage=Decimal(str(it.get("leverage") or "1")),
            is_isolated=is_iso,
            unrealized_pnl=Decimal(str(it.get("unrealisedPnl") or "0")),
        )

    async def get_linear_position(self, symbol: str) -> Optional[LinearPosition]:
        res = await self._request("GET", "/v5/position/list", {"category": "linear", "symbol": self.venue_symbol(symbol)})
        for it in res.get("list") or []:
            pos = self._parse_linear_position(it)
            if pos:
                return pos
        return None

    async def list_linear_positions(self) -> List[LinearPosition]:
        res = await self._request("GET", "/v5/position/list", {"category": "linear", "settleCoin": "USDT"})
        out: List[LinearPosition] = []
        for it in res.get("list") or []:
            pos = self._parse_linear_position(it)
            if pos:
                out.append(pos)
        return out

    async def get_linear_funding_rate(self, symbol: str) -> Decimal:
        res = await self._request("GET", "/v5/market/tickers", {"category": "linear", "symbol": self.venue_symbol(symbol)})
        items = res.get("list") or []
        if not items:
            return Decimal("0")
        return Decimal(str(items[0].get("fundingRate") or "0"))

    async def cancel_all_linear_orders(self) -> int:
        try:
            res = await self._request("POST", "/v5/order/cancel-all", body={"category": "linear", "settleCoin": "USDT"})
            return len(res.get("list") or [])
        except ExchangeError as exc:
            logger.warning("bybit_cancel_all_linear_failed", error=str(exc))
            return 0

