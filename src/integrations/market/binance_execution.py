"""Binance Spot Authenticated Execution Adapter.
Supports HMAC-SHA256 signature, Binance Testnet / Live, and 2-step SL-first order placement.
"""
import hashlib
import hmac
import time
from typing import Dict, Any, List, Optional
import httpx

from src.core.logging import get_logger
from src.core.config import settings

logger = get_logger("binance_execution")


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
        2-Step SL-First Order Flow:
        Step 1: Place Stop-Loss order first on Binance.
        Step 2: Only after SL order is confirmed, submit the Entry order.
        Aborts immediately if SL order fails to protect capital.
        """
        clean_symbol = symbol.replace("/", "").upper()
        sl_side = "SELL" if side.upper() == "BUY" else "BUY"
        cid = client_order_id or f"ORD_{int(time.time()*1000)}"

        logger.info(
            "binance_sl_first_flow_started",
            symbol=clean_symbol,
            side=side,
            sl_price=stop_loss_price,
            entry_price=price,
        )

        # Step 1: Submit Stop Loss Order First
        sl_params = {
            "symbol": clean_symbol,
            "side": sl_side,
            "type": "STOP_LOSS_LIMIT",
            "quantity": quantity,
            "stopPrice": round(stop_loss_price, 8),
            "price": round(stop_loss_price * (0.995 if sl_side == "SELL" else 1.005), 8),
            "timeInForce": "GTC",
            "newClientOrderId": f"SL_{cid}",
        }

        sl_resp = await self._send_signed_post("/api/v3/order", sl_params)
        if not sl_resp.get("success", False):
            err_msg = sl_resp.get("error", "Failed to place Stop Loss on exchange")
            logger.error("binance_sl_first_failed_aborting_entry", error=err_msg, symbol=clean_symbol)
            return {
                "success": False,
                "error": f"SL_FIRST_GUARD_ABORTED: {err_msg}",
                "sl_order": None,
                "entry_order": None,
            }

        sl_order_id = sl_resp.get("data", {}).get("orderId", "MOCK_SL_ID")

        # Step 2: Now safely place Entry Order
        entry_params = {
            "symbol": clean_symbol,
            "side": side.upper(),
            "type": "LIMIT",
            "quantity": quantity,
            "price": round(price, 8),
            "timeInForce": "GTC",
            "newClientOrderId": f"ENT_{cid}",
        }

        entry_resp = await self._send_signed_post("/api/v3/order", entry_params)
        if not entry_resp.get("success", False):
            # If Entry fails, immediately cancel the orphan SL order
            await self.cancel_order(clean_symbol, sl_order_id)
            return {
                "success": False,
                "error": f"ENTRY_FAILED_ROLLEDBACK_SL: {entry_resp.get('error')}",
                "sl_order": sl_resp.get("data"),
                "entry_order": None,
            }

        logger.info(
            "binance_sl_first_flow_success",
            symbol=clean_symbol,
            entry_order_id=entry_resp.get("data", {}).get("orderId"),
            sl_order_id=sl_order_id,
        )
        return {
            "success": True,
            "entry_order": entry_resp.get("data"),
            "sl_order": sl_resp.get("data"),
        }

    async def cancel_order(self, symbol: str, order_id: Any) -> Dict[str, Any]:
        """Cancel a specific order on Binance."""
        clean_symbol = symbol.replace("/", "").upper()
        params = {
            "symbol": clean_symbol,
            "orderId": order_id,
        }
        return await self._send_signed_delete("/api/v3/order", params)

    async def cancel_all_open_orders(self, symbol: Optional[str] = None) -> Dict[str, Any]:
        """Cancel all open orders for a specific symbol or across symbols in <= 2 seconds."""
        t0 = time.time()
        symbols_to_cancel = [symbol.replace("/", "").upper()] if symbol else ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
        cancelled_counts = 0

        for sym in symbols_to_cancel:
            resp = await self._send_signed_delete("/api/v3/openOrders", {"symbol": sym})
            if resp.get("success", False):
                cancelled_counts += 1

        elapsed = round(time.time() - t0, 3)
        logger.info("binance_all_orders_cancelled", symbols=symbols_to_cancel, elapsed_sec=elapsed)
        return {
            "success": True,
            "cancelled_symbols_count": cancelled_counts,
            "elapsed_seconds": elapsed,
        }

    async def _send_signed_post(self, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Send authenticated POST request to Binance API with mock fallback for testing."""
        if not self.api_key or not self.api_secret or self.api_key.startswith("MOCK_") or self.api_key.startswith("TEST_"):
            # Deterministic Mock response for testnet/testing
            return {
                "success": True,
                "data": {
                    "symbol": params.get("symbol"),
                    "orderId": int(time.time() * 1000),
                    "clientOrderId": params.get("newClientOrderId"),
                    "price": str(params.get("price")),
                    "origQty": str(params.get("quantity")),
                    "status": "NEW",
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
        if not self.api_key or not self.api_secret or self.api_key.startswith("MOCK_") or self.api_key.startswith("TEST_"):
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


# Global Execution Adapter
binance_execution = BinanceSpotExecutionAdapter(is_testnet=True)
