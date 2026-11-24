"""Binance Spot Market Data Feed Adapter."""
from datetime import datetime, timezone
from typing import List, Optional
import httpx
from src.core.logging import get_logger
from src.integrations.market.base import BaseMarketFeedAdapter, StandardCandle

logger = get_logger("binance_feed")

TIMEFRAME_MAP = {
    "1m": "1m",
    "5m": "5m",
    "15m": "15m",
    "1h": "1h",
    "4h": "4h",
    "1d": "1d",
}

class BinanceSpotMarketAdapter(BaseMarketFeedAdapter):
    """Fetch candles from Binance Spot REST API."""

    def __init__(self, base_url: str = "https://api.binance.com", timeout_seconds: float = 10.0):
        super().__init__()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout_seconds

    def _normalize_symbol(self, symbol: str) -> str:
        """Standardize symbol for Binance (e.g. BTC/USDT -> BTCUSDT)."""
        return symbol.replace("/", "").replace("-", "").upper()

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
