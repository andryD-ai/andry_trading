"""Binance Spot Authenticated Execution Adapter.
Supports HMAC-SHA256 signature, Binance Testnet / Live, entry-then-protect order placement,
open-order discovery/cancellation and emergency spot liquidation.
"""
import hashlib
import hmac
import math
import time
from typing import Any, Dict, Iterable, List, Optional

import httpx

from src.core.config import settings
from src.core.logging import get_logger

logger = get_logger("binance_execution")

# Quote / stable assets the liquidation never sells
STABLE_ASSETS = {"USDT", "USDC", "FDUSD", "BUSD", "TUSD", "DAI", "USDP"}

# Limit price buffer below/above the stop trigger so STOP_LOSS_LIMIT still fills when price gaps
SL_LIMIT_BUFFER = 0.015


class BinanceSpotExecutionAdapter:
    """Authenticated REST client for placing, managing and canceling spot orders on Binance."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        api_secret: Optional[str] = None,
        is_testnet: bool = True,
    ):
        self.api_key = api_key or getattr(settings, "binance_api_key", "")
        self.api_secret = api_secret or getattr(settings, "binance_api_secret", "")
        self.is_testnet = is_testnet
        self.base_url = "https://testnet.binance.vision" if is_testnet else "https://api.binance.com"

    @property
    def is_mock(self) -> bool:
        return (
            not self.api_key
            or not self.api_secret
            or self.api_key.startswith("MOCK_")
            or self.api_key.startswith("TEST_")
        )

    def _sign_query(self, params: Dict[str, Any]) -> str:
        """Create HMAC-SHA256 signature query string."""
        params["timestamp"] = int(time.time() * 1000)
        params["recvWindow"] = 5000
        query_string = "&".join(f"{k}={v}" for k, v in sorted(params.items()))
        signature = hmac.new(
            self.api_secret.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return f"{query_string}&signature={signature}"

    def _get_headers(self) -> Dict[str, str]:
        return {
            "X-MBX-APIKEY": self.api_key or "MOCK_TESTNET_KEY",
            "Content-Type": "application/x-www-form-urlencoded",
        }

    # ------------------------------------------------------------------ orders

    async def place_order_with_sl_guard(
        self,
        symbol: str,
        side: str,
        quantity: float,
        price: float,
        stop_loss_price: float,
        client_order_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Entry-then-protect flow for SPOT longs (a spot SELL stop cannot exist before the coins are owned):
        1. Entry as LIMIT IOC at `price` (fills immediately or cancels, no resting un-protected order).
        2. STOP_LOSS_LIMIT for exactly the filled quantity, limit price buffered beyond the trigger.
        3. If the stop cannot be placed, flatten the filled quantity with a MARKET sell immediately.
        """
        clean_symbol = symbol.replace("/", "").upper()
        cid = client_order_id or f"ORD_{int(time.time() * 1000)}"

        if side.upper() != "BUY":
            return {
                "success": False,
                "error": "SPOT_SHORT_NOT_SUPPORTED: spot account cannot open short positions",
                "entry_order": None,
                "sl_order": None,
            }
        if stop_loss_price <= 0 or stop_loss_price >= price:
            return {
                "success": False,
                "error": "INVALID_STOP_LOSS: stop must be below entry for a long",
                "entry_order": None,
                "sl_order": None,
            }

        logger.info("binance_entry_then_sl_started", symbol=clean_symbol, entry_price=price, sl_price=stop_loss_price)

        entry_params = {
            "symbol": clean_symbol,
            "side": "BUY",
            "type": "LIMIT",
            "quantity": quantity,
            "price": round(price, 8),
            "timeInForce": "IOC",
            "newClientOrderId": f"ENT_{cid}",
        }
        entry_resp = await self._send_signed_post("/api/v3/order", entry_params)
        if not entry_resp.get("success", False):
            return {
                "success": False,
                "error": f"ENTRY_FAILED: {entry_resp.get('error')}",
                "entry_order": None,
                "sl_order": None,
            }

        entry_data = entry_resp.get("data", {}) or {}
        filled_qty = float(entry_data.get("executedQty") or 0.0)
        if filled_qty <= 0:
            return {
                "success": False,
                "error": "ENTRY_NOT_FILLED: IOC order expired without fill",
                "entry_order": entry_data,
                "sl_order": None,
            }

        sl_params = {
            "symbol": clean_symbol,
            "side": "SELL",
            "type": "STOP_LOSS_LIMIT",
            "quantity": filled_qty,
            "stopPrice": round(stop_loss_price, 8),
            "price": round(stop_loss_price * (1.0 - SL_LIMIT_BUFFER), 8),
            "timeInForce": "GTC",
            "newClientOrderId": f"SL_{cid}",
        }
        sl_resp = await self._send_signed_post("/api/v3/order", sl_params)
        if not sl_resp.get("success", False):
            logger.error("binance_sl_failed_flattening_position", symbol=clean_symbol, error=sl_resp.get("error"))
            flatten = await self.market_sell(clean_symbol, filled_qty, client_order_id=f"FLAT_{cid}")
            return {
                "success": False,
                "error": f"SL_PLACEMENT_FAILED_POSITION_FLATTENED: {sl_resp.get('error')}",
                "entry_order": entry_data,
                "sl_order": None,
                "flatten_order": flatten.get("data"),
                "flatten_success": flatten.get("success", False),
            }

        logger.info(
            "binance_entry_then_sl_success",
            symbol=clean_symbol,
            filled_qty=filled_qty,
            entry_order_id=entry_data.get("orderId"),
            sl_order_id=(sl_resp.get("data") or {}).get("orderId"),
        )
        return {
            "success": True,
            "filled_qty": filled_qty,
            "entry_order": entry_data,
            "sl_order": sl_resp.get("data"),
        }

    async def market_sell(self, symbol: str, quantity: float, client_order_id: Optional[str] = None) -> Dict[str, Any]:
        params = {
            "symbol": symbol.replace("/", "").upper(),
            "side": "SELL",
            "type": "MARKET",
            "quantity": quantity,
        }
        if client_order_id:
            params["newClientOrderId"] = client_order_id
        return await self._send_signed_post("/api/v3/order", params)

    async def cancel_order(self, symbol: str, order_id: Any) -> Dict[str, Any]:
        """Cancel a specific order on Binance."""
        clean_symbol = symbol.replace("/", "").upper()
        params = {
            "symbol": clean_symbol,
            "orderId": order_id,
        }
        return await self._send_signed_delete("/api/v3/order", params)

    async def get_open_order_symbols(self) -> Optional[List[str]]:
        """All symbols that currently have open orders (None when the call failed)."""
        if self.is_mock:
            return []
        resp = await self._send_signed_get("/api/v3/openOrders", {})
        if not resp.get("success"):
            return None
        return sorted({o.get("symbol") for o in (resp.get("data") or []) if o.get("symbol")})

    async def cancel_all_open_orders(self, symbol: Optional[str] = None) -> Dict[str, Any]:
        """Cancel every open order (discovered across all symbols when none is given)."""
        t0 = time.time()
        if symbol:
            symbols_to_cancel = [symbol.replace("/", "").upper()]
        else:
            discovered = await self.get_open_order_symbols()
            symbols_to_cancel = discovered if discovered is not None else ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
        cancelled_counts = 0
        failed: List[str] = []

        for sym in symbols_to_cancel:
            resp = await self._send_signed_delete("/api/v3/openOrders", {"symbol": sym})
            if resp.get("success", False):
                cancelled_counts += 1
            else:
                failed.append(sym)

        elapsed = round(time.time() - t0, 3)
        logger.info("binance_all_orders_cancelled", symbols=symbols_to_cancel, failed=failed, elapsed_sec=elapsed)
        return {
            "success": not failed,
            "cancelled_symbols_count": cancelled_counts,
            "failed_symbols": failed,
            "elapsed_seconds": elapsed,
        }

    # --------------------------------------------------------------- account

    async def get_account_balances(self) -> Dict[str, Any]:
        """Non-zero spot balances: {"success", "balances": [{"asset", "free", "locked"}]}."""
        if self.is_mock:
            return {"success": True, "balances": []}
        resp = await self._send_signed_get("/api/v3/account", {})
        if not resp.get("success"):
            return {"success": False, "error": resp.get("error"), "balances": []}
        balances = []
        for b in (resp.get("data") or {}).get("balances", []):
            free = float(b.get("free") or 0.0)
            locked = float(b.get("locked") or 0.0)
            if free > 0 or locked > 0:
                balances.append({"asset": b.get("asset"), "free": free, "locked": locked})
        return {"success": True, "balances": balances}

    async def get_symbol_filters(self, symbol: str) -> Optional[Dict[str, float]]:
        """LOT_SIZE step / min qty and minimum notional for a symbol (None if not tradable)."""
        resp = await self._public_get("/api/v3/exchangeInfo", {"symbol": symbol})
        if not resp.get("success"):
            return None
        symbols = (resp.get("data") or {}).get("symbols") or []
        if not symbols or symbols[0].get("status") != "TRADING":
            return None
        out = {"step_size": 0.0, "min_qty": 0.0, "min_notional": 0.0}
        for f in symbols[0].get("filters", []):
            if f.get("filterType") == "LOT_SIZE":
                out["step_size"] = float(f.get("stepSize") or 0.0)
                out["min_qty"] = float(f.get("minQty") or 0.0)
            elif f.get("filterType") in ("MIN_NOTIONAL", "NOTIONAL"):
                out["min_notional"] = float(f.get("minNotional") or 0.0)
        return out

    async def get_price(self, symbol: str) -> float:
        resp = await self._public_get("/api/v3/ticker/price", {"symbol": symbol})
        if resp.get("success"):
            try:
                return float((resp.get("data") or {}).get("price") or 0.0)
            except (TypeError, ValueError):
                return 0.0
        return 0.0

    @staticmethod
    def round_down_to_step(qty: float, step: float) -> float:
        if step <= 0:
            return qty
        precision = max(0, int(round(-math.log10(step)))) if step < 1 else 0
        return round(math.floor(qty / step + 1e-9) * step, precision)

    async def liquidate_spot_balances(
        self,
        protected_assets: Iterable[str] = (),
        quote: str = "USDT",
        balances: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Emergency liquidation: MARKET-sell every free spot balance into `quote`,
        except stablecoins and operator-protected long-term holdings.
        Run cancel_all_open_orders() first so coins locked in orders become free.
        """
        protected = {a.strip().upper() for a in protected_assets if a and a.strip()}
        if balances is None:
            bal_resp = await self.get_account_balances()
            if not bal_resp.get("success"):
                return {"success": False, "error": bal_resp.get("error"), "sold": [], "skipped": [], "failed": []}
            balances = bal_resp["balances"]

        sold: List[Dict[str, Any]] = []
        skipped: List[Dict[str, Any]] = []
        failed: List[Dict[str, Any]] = []

        for b in balances:
            asset = str(b.get("asset") or "").upper()
            free = float(b.get("free") or 0.0)
            if not asset or free <= 0:
                continue
            if asset in STABLE_ASSETS or asset == quote.upper():
                continue
            if asset in protected:
                skipped.append({"asset": asset, "free": free, "reason": "PROTECTED"})
                continue

            symbol = f"{asset}{quote.upper()}"
            filters = await self.get_symbol_filters(symbol)
            if not filters:
                skipped.append({"asset": asset, "free": free, "reason": f"NO_{symbol}_MARKET"})
                continue
            qty = self.round_down_to_step(free, filters["step_size"])
            price = await self.get_price(symbol)
            if qty <= 0 or qty < filters["min_qty"] or (price > 0 and qty * price < filters["min_notional"]):
                skipped.append({"asset": asset, "free": free, "reason": "BELOW_MIN_ORDER_SIZE"})
                continue

            resp = await self.market_sell(symbol, qty, client_order_id=f"KILL_{asset}_{int(time.time() * 1000)}")
            if resp.get("success"):
                sold.append({"asset": asset, "symbol": symbol, "quantity": qty, "est_value_usd": round(qty * price, 2)})
            else:
                failed.append({"asset": asset, "symbol": symbol, "quantity": qty, "error": resp.get("error")})

        logger.critical("binance_emergency_liquidation_done", sold=len(sold), skipped=len(skipped), failed=len(failed))
        return {"success": not failed, "sold": sold, "skipped": skipped, "failed": failed}

    # ------------------------------------------------------------ transport

    async def _public_get(self, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                res = await client.get(f"{self.base_url}{path}", params=params)
                if res.status_code == 200:
                    return {"success": True, "data": res.json()}
                return {"success": False, "error": res.text, "status_code": res.status_code}
        except Exception as e:
            logger.error("binance_public_get_error", path=path, error=str(e))
            return {"success": False, "error": str(e)}

    async def _send_signed_get(self, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if self.is_mock:
            return {"success": True, "data": {}}
        try:
            signed_query = self._sign_query(dict(params))
            url = f"{self.base_url}{path}?{signed_query}"
            async with httpx.AsyncClient(timeout=3.0) as client:
                res = await client.get(url, headers=self._get_headers())
                if res.status_code == 200:
                    return {"success": True, "data": res.json()}
                return {"success": False, "error": res.text, "status_code": res.status_code}
        except Exception as e:
            logger.error("binance_signed_get_error", path=path, error=str(e))
            return {"success": False, "error": str(e)}

    async def _send_signed_post(self, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Send authenticated POST request to Binance API with mock fallback for testing."""
        if self.is_mock:
            # Deterministic mock: IOC / MARKET orders fill completely, resting orders stay NEW
            fills_now = params.get("type") == "MARKET" or params.get("timeInForce") == "IOC"
            return {
                "success": True,
                "data": {
                    "symbol": params.get("symbol"),
                    "orderId": int(time.time() * 1000),
                    "clientOrderId": params.get("newClientOrderId"),
                    "price": str(params.get("price")),
                    "origQty": str(params.get("quantity")),
                    "executedQty": str(params.get("quantity")) if fills_now else "0",
                    "status": "FILLED" if fills_now else "NEW",
                    "type": params.get("type"),
                    "side": params.get("side"),
                },
            }

        try:
            signed_query = self._sign_query(params)
            url = f"{self.base_url}{path}?{signed_query}"
            async with httpx.AsyncClient(timeout=3.0) as client:
                res = await client.post(url, headers=self._get_headers())
                if res.status_code == 200:
                    return {"success": True, "data": res.json()}
                return {"success": False, "error": res.text, "status_code": res.status_code}
        except Exception as e:
            logger.error("binance_signed_post_error", path=path, error=str(e))
            return {"success": False, "error": str(e)}

    async def _send_signed_delete(self, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Send authenticated DELETE request to Binance API."""
        if self.is_mock:
            return {"success": True, "data": {"status": "CANCELLED", "symbol": params.get("symbol")}}

        try:
            signed_query = self._sign_query(params)
            url = f"{self.base_url}{path}?{signed_query}"
            async with httpx.AsyncClient(timeout=3.0) as client:
                res = await client.delete(url, headers=self._get_headers())
                if res.status_code == 200:
                    return {"success": True, "data": res.json()}
                return {"success": False, "error": res.text, "status_code": res.status_code}
        except Exception as e:
            logger.error("binance_signed_delete_error", path=path, error=str(e))
            return {"success": False, "error": str(e)}


def build_execution_adapter() -> BinanceSpotExecutionAdapter:
    """Adapter honoring the BINANCE_USE_TESTNET trade setting."""
    from src.modules.settings.service import TradeSettingsService

    return BinanceSpotExecutionAdapter(is_testnet=TradeSettingsService.get_cached_bool("BINANCE_USE_TESTNET", True))


# Global Execution Adapter (testnet)
binance_execution = BinanceSpotExecutionAdapter(is_testnet=True)
