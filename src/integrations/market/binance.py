"""Binance Spot Market Data Feed Adapter."""
from datetime import datetime, timezone
from typing import Dict, List, Optional
import httpx
from src.core.logging import get_logger
from src.integrations.market.base import BaseMarketFeedAdapter, StandardCandle

logger = get_logger("binance_feed")

TIMEFRAME_MAP = {
    "1s": "1s",
    "1m": "1m",
    "5m": "5m",
    "15m": "15m",
    "1h": "1h",
    "4h": "4h",
    "1d": "1d",
}


def normalize_to_usdt_pair(symbol: str) -> str:
    """
    Standardize any coin symbol strictly to <BASE>/USDT format.
    Enforces USDT as the sole quote currency across all price and analysis views.

    Examples:
      'BTC' -> 'BTC/USDT'
      'btc' -> 'BTC/USDT'
      'BTC/USDT' -> 'BTC/USDT'
      'BTCUSDT' -> 'BTC/USDT'
      'BTC-USDT' -> 'BTC/USDT'
      'ETH/BTC' -> 'ETH/USDT' (enforces USDT quote)
      'SOL/FDUSD' -> 'SOL/USDT'
    """
    clean = symbol.strip().upper().replace("-", "/")
    if "/" in clean:
        parts = clean.split("/")
        base = parts[0].strip()
        return f"{base}/USDT"
    elif clean.endswith("USDT") and len(clean) > 4:
        base = clean[:-4]
        return f"{base}/USDT"
    else:
        return f"{clean}/USDT"


class BinanceSpotMarketAdapter(BaseMarketFeedAdapter):
    """Fetch candles and live prices from Binance Spot REST API strictly on USDT pairs."""

    def __init__(self, base_url: str = "https://api.binance.com", timeout_seconds: float = 10.0):
        super().__init__()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout_seconds

    def _normalize_symbol(self, symbol: str) -> str:
        """Standardize symbol for Binance REST API strictly to <BASE>USDT (e.g. BTC -> BTCUSDT, ETH/BTC -> ETHUSDT)."""
        pair = normalize_to_usdt_pair(symbol)
        return pair.replace("/", "").upper()

    async def fetch_ticker_price(self, symbol: str) -> float:
        """Fetch current live price for a coin strictly against USDT."""
        formatted_symbol = self._normalize_symbol(symbol)
        url = f"{self.base_url}/api/v3/ticker/price"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.get(url, params={"symbol": formatted_symbol})
                response.raise_for_status()
                data = response.json()
                price = float(data["price"])
                logger.debug("binance_ticker_price_fetched", symbol=formatted_symbol, price=price)
                return price
            except httpx.HTTPError as exc:
                logger.error("binance_ticker_price_failed", symbol=formatted_symbol, error=str(exc))
                raise RuntimeError(f"Failed to fetch ticker price for {formatted_symbol}: {exc}") from exc

    async def fetch_multiple_usdt_prices(self, symbols: List[str]) -> Dict[str, float]:
        """Fetch live USDT prices for multiple symbols in a single batch call."""
        if not symbols:
            return {}
        normalized_map = {normalize_to_usdt_pair(s): self._normalize_symbol(s) for s in symbols}
        needed_binance_symbols = set(normalized_map.values())

        url = f"{self.base_url}/api/v3/ticker/price"
        prices: Dict[str, float] = {}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.get(url)
                response.raise_for_status()
                all_tickers = response.json()
                ticker_dict = {
                    t["symbol"]: float(t["price"])
                    for t in all_tickers
                    if t.get("symbol") in needed_binance_symbols and t.get("price") is not None
                }
                for std_pair, binance_sym in normalized_map.items():
                    if binance_sym in ticker_dict:
                        prices[std_pair] = ticker_dict[binance_sym]
            except Exception as exc:
                logger.warning("binance_batch_ticker_fallback", error=str(exc))
        return prices

    async def fetch_historical_candles(
        self,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 100,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
    ) -> List[StandardCandle]:
        """Fetch OHLCV klines from Binance API."""
        formatted_symbol = self._normalize_symbol(symbol)
        interval = TIMEFRAME_MAP.get(timeframe, "1h")

        params = {
            "symbol": formatted_symbol,
            "interval": interval,
            "limit": min(limit, 1000),
        }
        if start_time:
            params["startTime"] = int(start_time.timestamp() * 1000)
        if end_time:
            params["endTime"] = int(end_time.timestamp() * 1000)

        url = f"{self.base_url}/api/v3/klines"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.get(url, params=params)
                response.raise_for_status()
                raw_data = response.json()
            except httpx.HTTPError as exc:
                logger.error("binance_klines_fetch_failed", symbol=symbol, error=str(exc))
                raise RuntimeError(f"Failed to fetch candles for {symbol}: {exc}") from exc

        candles: List[StandardCandle] = []
        for row in raw_data:
            # row: [open_time, open, high, low, close, volume, close_time, quote_vol, trades_count, ...]
            dt = datetime.fromtimestamp(row[0] / 1000.0, tz=timezone.utc)
            candles.append(
                StandardCandle(
                    symbol=symbol,
                    timeframe=timeframe,
                    timestamp=dt,
                    open=float(row[1]),
                    high=float(row[2]),
                    low=float(row[3]),
                    close=float(row[4]),
                    volume=float(row[5]),
                    quote_volume=float(row[7]),
                    trades_count=int(row[8]),
                    is_closed=True,
                )
            )

        logger.info("binance_klines_fetched", symbol=symbol, count=len(candles))
        return candles
