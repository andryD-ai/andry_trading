"""Common interface for live spot exchange clients (Bybit, OKX).

The live execution backend only talks to this interface, so trading logic never depends on a venue.
All prices / quantities cross the boundary as Decimal strings already rounded to the venue rules.
"""
import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import ROUND_DOWN, Decimal
from typing import Any, Dict, List, Optional


@dataclass
class SymbolRules:
    symbol: str             # venue symbol, e.g. BTCUSDT (Bybit) / BTC-USDT (OKX)
    tick_size: Decimal      # price increment
    qty_step: Decimal       # base quantity increment
    min_qty: Decimal        # minimum base quantity
    min_notional: Decimal   # minimum order value in quote (USDT)

    def round_price(self, price: float, side: str) -> Decimal:
        """Round to tick: buy limits round down, sell limits round up (never worse than intended)."""
        p = Decimal(str(price))
        steps = p / self.tick_size
        steps = steps.to_integral_value(rounding=ROUND_DOWN) if side.upper() == "BUY" else Decimal(math.ceil(steps))
        return (steps * self.tick_size).quantize(self.tick_size)

    def round_qty(self, qty: float) -> Decimal:
        q = Decimal(str(qty))
        return ((q / self.qty_step).to_integral_value(rounding=ROUND_DOWN) * self.qty_step).quantize(self.qty_step)

    def valid(self, qty: Decimal, price: Decimal) -> bool:
        return qty >= self.min_qty and qty * price >= self.min_notional


@dataclass
class OrderState:
    """Normalized order status. status: NEW | PARTIALLY_FILLED | FILLED | CANCELED | REJECTED | UNKNOWN."""
    order_id: str
    client_order_id: str
    status: str
    filled_qty: Decimal = Decimal("0")
    avg_price: Optional[Decimal] = None
    fee_quote: Decimal = Decimal("0")
    reject_reason: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ProtectiveOrders:
    """Identifiers of the stop / take-profit protecting a filled position (venue specific)."""
    stop_order_id: Optional[str] = None
    stop_client_id: Optional[str] = None
    tp_order_id: Optional[str] = None
    tp_client_id: Optional[str] = None


@dataclass
class LinearPosition:
    """Normalized isolated linear perpetual position snapshot."""
    symbol: str
    side: str               # "Sell" | "Buy" | ""
    size: Decimal
    avg_price: Decimal
    leverage: Decimal
    is_isolated: bool
    unrealized_pnl: Decimal = Decimal("0")
    funding_rate: Decimal = Decimal("0")


class ExchangeError(Exception):
    def __init__(self, message: str, code: Optional[str] = None, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class LiveSpotClient(ABC):
    """Exchange client used by the live execution backend (spot longs + optional isolated 1x linear shorts)."""

    exchange: str = ""
    supports_isolated_linear_shorts: bool = False

    @abstractmethod
    def venue_symbol(self, symbol: str) -> str:
        """'BTC/USDT' -> venue symbol."""

    @abstractmethod
    async def get_symbol_rules(self, symbol: str) -> SymbolRules: ...

    @abstractmethod
    async def get_fee_rates(self, symbol: str) -> Dict[str, Decimal]:
        """{'maker': Decimal, 'taker': Decimal} as fractions."""

    @abstractmethod
    async def get_free_balance(self, asset: str) -> Decimal: ...

    async def get_total_balance(self, asset: str) -> Decimal:
        """Free + locked in open orders (used by reconciliation). Venues override when they expose it."""
        return await self.get_free_balance(asset)

    @abstractmethod
    async def place_entry_with_protection(self, symbol: str, price: Decimal, qty: Decimal, take_profit: Decimal,
                                          stop_trigger: Decimal, stop_limit: Decimal, client_order_id: str) -> OrderState:
        """Post-only limit BUY with take-profit and stop attached (activated by the venue on fill)."""

    @abstractmethod
    async def get_order(self, symbol: str, order_id: Optional[str] = None,
                        client_order_id: Optional[str] = None) -> OrderState: ...

    @abstractmethod
    async def cancel_order(self, symbol: str, order_id: Optional[str] = None,
                           client_order_id: Optional[str] = None) -> bool: ...

    @abstractmethod
    async def find_protective_orders(self, symbol: str, entry_client_order_id: str) -> ProtectiveOrders:
        """Locate the stop / take-profit created for a filled entry."""

    @abstractmethod
    async def move_stop(self, symbol: str, protective: ProtectiveOrders, qty: Decimal,
                        stop_trigger: Decimal, stop_limit: Decimal) -> ProtectiveOrders:
        """Amend (or cancel + replace) the stop. Raises ExchangeError if the position is left unprotected."""

    @abstractmethod
    async def cancel_protective_orders(self, symbol: str, protective: ProtectiveOrders) -> None: ...

    @abstractmethod
    async def market_sell(self, symbol: str, qty: Decimal, client_order_id: str) -> OrderState: ...

    @abstractmethod
    async def list_open_orders(self, symbol: Optional[str] = None) -> List[OrderState]: ...

    async def list_balances(self) -> Dict[str, Decimal]:
        """{asset: free quantity} for every non-zero spot balance (kill-switch liquidation)."""
        raise NotImplementedError

    async def cancel_all_open_orders(self) -> int:
        """Cancel every open spot order incl. TP / SL / conditional orders. Returns the number cancelled (best effort)."""
        raise NotImplementedError

    # ------------------------------------------------------------------ optional isolated 1x linear short methods

    async def ensure_isolated_1x_short(self, symbol: str, leverage: int = 1) -> None:
        raise NotImplementedError

    async def get_linear_symbol_rules(self, symbol: str) -> SymbolRules:
        raise NotImplementedError

    async def place_linear_short_with_protection(
        self, symbol: str, price: Decimal, qty: Decimal,
        take_profit: Decimal, stop_trigger: Decimal, client_order_id: str,
    ) -> OrderState:
        raise NotImplementedError

    async def get_linear_order(self, symbol: str, order_id: Optional[str] = None,
                               client_order_id: Optional[str] = None) -> OrderState:
        raise NotImplementedError

    async def cancel_linear_order(self, symbol: str, order_id: Optional[str] = None,
                                  client_order_id: Optional[str] = None) -> bool:
        raise NotImplementedError

    async def amend_linear_tpsl(self, symbol: str, take_profit: Optional[Decimal] = None,
                                stop_loss: Optional[Decimal] = None) -> bool:
        raise NotImplementedError

    async def close_linear_short_market(self, symbol: str, qty: Decimal, client_order_id: str) -> OrderState:
        raise NotImplementedError

    async def get_linear_position(self, symbol: str) -> Optional[LinearPosition]:
        raise NotImplementedError

    async def list_linear_positions(self) -> List[LinearPosition]:
        return []

    async def get_linear_funding_rate(self, symbol: str) -> Decimal:
        return Decimal("0")

    async def cancel_all_linear_orders(self) -> int:
        return 0
