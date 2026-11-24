"""Base market data adapter abstractions."""
from abc import ABC, abstractmethod
from datetime import datetime
from typing import AsyncGenerator, List, Optional
from pydantic import BaseModel

class StandardCandle(BaseModel):
    """Normalized OHLCV candle item."""
    symbol: str
    timeframe: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    quote_volume: float = 0.0
    trades_count: int = 0
    is_closed: bool = True

class BaseMarketFeedAdapter(ABC):
    """Abstract interface for market feeds."""

    def __init__(self, config: Optional[dict] = None):
        self.config = config or {}
        self.is_connected = False

    @abstractmethod
    async def fetch_historical_candles(
        self,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 100,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
    ) -> List[StandardCandle]:
        """Fetch historical candlesticks from exchange."""
        pass
