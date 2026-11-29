"""Account routing and exchange fee / order-size rules.

Capital buckets map to two real exchange accounts (see exchange_accounts.account_group):
- MEMECOIN              -> account group MEME          (default exchange: OKX)
- STABLECOIN and MARGIN -> account group STABLE_MARGIN (default exchange: BYBIT; spot + margin)

Paper and live execution use the same routing and fee schedule, so paper results reflect the
venue each trade would really go to.
"""
from decimal import Decimal
from typing import Optional

from src.modules.settings.service import TradeSettingsService

ACCOUNT_MEME = "MEME"
ACCOUNT_STABLE_MARGIN = "STABLE_MARGIN"

_DEFAULT_EXCHANGE = {ACCOUNT_MEME: "OKX", ACCOUNT_STABLE_MARGIN: "BYBIT"}
_EXCHANGE_SETTING = {ACCOUNT_MEME: "ACCOUNT_EXCHANGE_MEME", ACCOUNT_STABLE_MARGIN: "ACCOUNT_EXCHANGE_STABLE_MARGIN"}

# (maker setting, default %), (taker setting, default %)
_FEE_SETTINGS = {
    "BINANCE": (("BINANCE_MAKER_FEE_PCT", 0.10), ("SPOT_TAKER_FEE_PCT", 0.10)),
    "OKX": (("OKX_MAKER_FEE_PCT", 0.08), ("OKX_TAKER_FEE_PCT", 0.10)),
    "BYBIT": (("BYBIT_MAKER_FEE_PCT", 0.10), ("BYBIT_TAKER_FEE_PCT", 0.10)),
}
_MIN_NOTIONAL_SETTINGS = {"BINANCE": ("BINANCE_MIN_NOTIONAL_USD", 10.0), "OKX": ("OKX_MIN_NOTIONAL_USD", 5.0),
                          "BYBIT": ("BYBIT_MIN_NOTIONAL_USD", 5.0)}


def account_group_for_bucket(bucket: Optional[str]) -> str:
    return ACCOUNT_MEME if (bucket or "").upper() == "MEMECOIN" else ACCOUNT_STABLE_MARGIN


def exchange_for_account(account_group: str) -> str:
    key = _EXCHANGE_SETTING.get(account_group, "ACCOUNT_EXCHANGE_STABLE_MARGIN")
    return TradeSettingsService.get_cached_str(key, _DEFAULT_EXCHANGE.get(account_group, "BINANCE")).upper() or "BINANCE"


def exchange_for_bucket(bucket: Optional[str]) -> str:
    return exchange_for_account(account_group_for_bucket(bucket))


def fee_rate(exchange: str, liquidity: str) -> Decimal:
    """Fee per side as a fraction. liquidity: MAKER | TAKER."""
    maker, taker = _FEE_SETTINGS.get((exchange or "BINANCE").upper(), _FEE_SETTINGS["BINANCE"])
    key, default = maker if (liquidity or "").upper() == "MAKER" else taker
    return Decimal(str(max(0.0, TradeSettingsService.get_cached_float(key, default)) / 100.0))


def fee_rate_for_bucket(bucket: Optional[str], liquidity: str) -> Decimal:
    return fee_rate(exchange_for_bucket(bucket), liquidity)


def min_notional_usd(exchange: str) -> float:
    key, default = _MIN_NOTIONAL_SETTINGS.get((exchange or "BINANCE").upper(), _MIN_NOTIONAL_SETTINGS["BINANCE"])
    return max(0.0, TradeSettingsService.get_cached_float(key, default))


def liquidity_for_exit_reason(reason: Optional[str]) -> str:
    """Take-profit exits rest on the book as limit (maker) orders; stops / manual / risk exits are taker."""
    r = (reason or "").upper()
    return "MAKER" if (r.startswith("HIT_TP") and "TRAILING" not in r) or r.startswith("PARTIAL_TP") else "TAKER"
