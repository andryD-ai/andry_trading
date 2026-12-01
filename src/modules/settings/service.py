"""Service for managing trade and risk parameters stored dynamically in the Database."""
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.logging import get_logger
from src.database.models import TradeSetting

logger = get_logger("trade_settings")

# Canonical default trade parameters as specified by user & system specs
DEFAULT_TRADE_SETTINGS: List[Dict[str, Any]] = [
    # Global Pre-Trade Risk Defaults
    {
        "key": "MAX_DAILY_LOSS_PCT",
        "value": "2.00",
        "data_type": "float",
        "category": "risk",
        "description": "Daily loss limit (% of start-of-day equity, realized today + open unrealized); blocks new entries until next UTC day",
    },
    {
        "key": "MAX_DRAWDOWN_PCT",
        "value": "10.00",
        "data_type": "float",
        "category": "risk",
        "description": "Hard stop: drawdown from peak equity (%) at which all new entries are blocked",
    },
    {
        "key": "MAX_WEIGHT_PER_ASSET_PCT",
        "value": "15.00",
        "data_type": "float",
        "category": "risk",
        "description": "Maximum position sizing weight allocated to any single asset (%)",
    },
    {
        "key": "MAX_ALLOWED_SPREAD_PCT",
        "value": "0.15",
        "data_type": "float",
        "category": "risk",
        "description": "Maximum bid-ask spread permitted before order rejection (%)",
    },
    {
        "key": "MANDATORY_STOP_LOSS",
        "value": "true",
        "data_type": "bool",
        "category": "risk",
        "description": "Enforce mandatory stop-loss on all trade entries",
    },
    {
        "key": "CIRCUIT_BREAKER_MAX_CONSECUTIVE_SL",
        "value": "3",
        "data_type": "int",
        "category": "risk",
        "description": "Maximum consecutive stoploss hits before activating defensive pause",
    },
    {
        "key": "CIRCUIT_BREAKER_MAX_DAILY_SL_COUNT",
        "value": "5",
        "data_type": "int",
        "category": "risk",
        "description": "Maximum total stoploss hits in rolling 24 hours before pausing new trades",
    },
    {
        "key": "CIRCUIT_BREAKER_MIN_WINRATE_PCT",
        "value": "30.00",
        "data_type": "float",
        "category": "risk",
        "description": "Minimum winrate threshold across recent 10 trades before throttling (%)",
    },
    {
        "key": "CIRCUIT_BREAKER_COOLDOWN_HOURS",
        "value": "4.00",
        "data_type": "float",
        "category": "risk",
        "description": "Duration to freeze new trade entries when circuit breaker is tripped (hours)",
    },

    # Meme Coin Fund Defaults (Isolated)
    {
        "key": "MEME_PORTFOLIO_TOTAL_CAP",
        "value": "500.00",
        "data_type": "float",
        "category": "meme",
        "description": "Isolated balance ceiling for high-risk meme tokens (USD)",
    },
    {
        "key": "MEME_MAX_ORDER_TICKET_USD",
        "value": "20.00",
        "data_type": "float",
        "category": "meme",
        "description": "Hard dollar cap per individual meme coin entry order",
    },
    {
        "key": "MEME_CAPITAL_RECOVERY_PROFIT_PCT",
        "value": "35.00",
        "data_type": "float",
        "category": "meme",
        "description": "Profit threshold to trigger initial capital withdrawal (%)",
    },
    {
        "key": "MEME_HARD_STOP_LOSS_PCT",
        "value": "12.00",
        "data_type": "float",
        "category": "meme",
        "description": "Maximum loss percentage before liquidation on meme coins (%)",
    },
    {
        "key": "MEME_TRAILING_STOP_MOONBAG_PCT",
        "value": "20.00",
        "data_type": "float",
        "category": "meme",
        "description": "Trailing stop percentage applied to remaining moonbag tokens (%)",
    },
    {
        "key": "MEME_MAX_SLIPPAGE_PCT",
        "value": "2.50",
        "data_type": "float",
        "category": "meme",
        "description": "Maximum slippage tolerance for DEX/on-chain meme swaps (%)",
    },

    # Execution & Exchange Defaults
    {
        "key": "BINANCE_USE_TESTNET",
        "value": "true",
        "data_type": "bool",
        "category": "execution",
        "description": "Target Binance Testnet instead of mainnet live orderbook",
    },
    {
        "key": "DEFAULT_EXECUTION_MODE",
        "value": "DRY_RUN",
        "data_type": "str",
        "category": "execution",
        "description": "Execution safety mode: DRY_RUN, CANARY, or FULL_LIVE",
    },
    {
        "key": "TRADING_CAPITAL_USD",
        "value": "10000.00",
        "data_type": "float",
        "category": "execution",
        "description": "Total configured investment capital (USD = Memecoin + Stablecoin + Margin)",
    },
    {
        "key": "CAPITAL_MEMECOIN_USD",
        "value": "500.00",
        "data_type": "float",
        "category": "execution",
        "description": "Dedicated capital for Memecoin bucket (USD)",
    },
    {
        "key": "CAPITAL_STABLECOIN_USD",
        "value": "6500.00",
        "data_type": "float",
        "category": "execution",
        "description": "Dedicated capital for Spot Stablecoin (Mainstream/Large Caps) bucket (USD)",
    },
    {
        "key": "CAPITAL_MARGIN_USD",
        "value": "3000.00",
        "data_type": "float",
        "category": "execution",
        "description": "Dedicated capital for Margin x1 bucket (USD)",
    },
    {
        "key": "CAPITAL_STRATEGY",
        "value": "BALANCED",
        "data_type": "str",
        "category": "execution",
        "description": "Capital allocation strategy: CONSERVATIVE, BALANCED, AGGRESSIVE, or CUSTOM",
    },
    {
        "key": "TRADING_MODE",
        "value": "HYBRID_BOTH",
        "data_type": "str",
        "category": "execution",
        "description": "Trading mode: SPOT_STABLECOIN, MARGIN_1X, or HYBRID_BOTH",
    },
    {
        "key": "ALLOW_SHORT",
        "value": "true",
        "data_type": "bool",
        "category": "execution",
        "description": "Allow Short positions (requires MARGIN_1X or HYBRID_BOTH)",
    },
    {
        "key": "LLM_DAILY_ALLOCATION_ENABLED",
        "value": "true",
        "data_type": "bool",
        "category": "execution",
        "description": "Allow LLM to dynamically adjust daily bucket weights (Bullish/Bearish/Altcoin)",
    },
    {
        "key": "DAILY_LLM_MARKET_REGIME",
        "value": "BALANCED",
        "data_type": "str",
        "category": "execution",
        "description": "Daily market regime selected by LLM (BULLISH, BEARISH, ALTCOIN_SEASON, VOLATILE, BALANCED)",
    },

    # Capital-Agnostic Risk Budget & Adaptive Position Limits
    {
        "key": "RESERVE_CAPITAL_PCT",
        "value": "35.00",
        "data_type": "float",
        "category": "risk",
        "description": "Untouchable cash reserve percentage (recommended 25-50%) never deployed into trades",
    },
    {
        "key": "MAX_PORTFOLIO_SL_RISK_PCT",
        "value": "3.00",
        "data_type": "float",
        "category": "risk",
        "description": "Max worst-case portfolio loss (%) if all open positions hit Stop Loss simultaneously (normal regime)",
    },
    {
        "key": "MAX_SINGLE_TRADE_SL_RISK_PCT",
        "value": "1.50",
        "data_type": "float",
        "category": "risk",
        "description": "Absolute ceiling for per-trade SL risk (% of equity); risk-based sizing uses RISK_PER_TRADE_PCT_*",
    },
    {
        "key": "BASE_ORDER_SIZE_PCT_OF_INVESTABLE",
        "value": "10.00",
        "data_type": "float",
        "category": "risk",
        "description": "Deprecated: order size is now risk-based (RISK_PER_TRADE_PCT_*); kept for backward compatibility",
    },
    {
        "key": "MAX_OPEN_POSITIONS_NORMAL",
        "value": "5",
        "data_type": "int",
        "category": "risk",
        "description": "Max concurrent open positions in normal market conditions",
    },
    {
        "key": "MAX_OPEN_EXTRA_ELITE",
        "value": "1",
        "data_type": "int",
        "category": "risk",
        "description": "Extra slots unlocked for elite setups beating active average (normal market only)",
    },
    {
        "key": "MAX_OPEN_POSITIONS_NEWS_DAY",
        "value": "3",
        "data_type": "int",
        "category": "risk",
        "description": "Strict max concurrent open positions on high-impact macro news days",
    },
    {
        "key": "MAX_SAME_DIRECTION_RATIO",
        "value": "0.60",
        "data_type": "float",
        "category": "risk",
        "description": "Max ratio of open positions allowed in the same direction (anti-correlation cap)",
    },
    {
        "key": "ELITE_OVERRIDE_MIN_SCORE",
        "value": "78.00",
        "data_type": "float",
        "category": "risk",
        "description": "Minimum setup safety score (0-100) to unlock elite extra slots",
    },
    {
        "key": "ELITE_OVERRIDE_SCORE_DELTA",
        "value": "12.00",
        "data_type": "float",
        "category": "risk",
        "description": "Minimum score advantage over active positions average to unlock elite extra slots",
    },
    {
        "key": "HIGH_VOLATILITY_1H_PCT",
        "value": "1.80",
        "data_type": "float",
        "category": "risk",
        "description": "BTC 1h volatility threshold (%) to trigger defensive slot tightening",
    },
    {
        "key": "NEWS_DAY_MIN_SAFETY_SCORE",
        "value": "72.00",
        "data_type": "float",
        "category": "risk",
        "description": "Minimum safety score required to enter new trades on news days or high volatility",
    },
    {
        "key": "CONSECUTIVE_LOSS_THROTTLE_COUNT",
        "value": "2",
        "data_type": "int",
        "category": "risk",
        "description": "Consecutive SL hits before halving new order size (50%) until next win",
    },

    # Risk-Based Sizing, Loss Limits & Regime Controls (risk profile v2)
    {
        "key": "RISK_PER_TRADE_PCT_NORMAL",
        "value": "0.50",
        "data_type": "float",
        "category": "risk",
        "description": "Equity (%) lost if a trade hits its Stop Loss, in normal market regime (risk-based sizing)",
    },
    {
        "key": "RISK_PER_TRADE_PCT_VOLATILE",
        "value": "0.25",
        "data_type": "float",
        "category": "risk",
        "description": "Equity (%) risked per trade on high-impact macro news days",
    },
    {
        "key": "MAX_PORTFOLIO_SL_RISK_PCT_VOLATILE",
        "value": "1.50",
        "data_type": "float",
        "category": "risk",
        "description": "Max combined open Stop Loss risk (%) on high-impact macro news days",
    },
    {
        "key": "MAX_WEEKLY_LOSS_PCT",
        "value": "4.00",
        "data_type": "float",
        "category": "risk",
        "description": "Rolling 7-day loss limit (%) that blocks new entries",
    },
    {
        "key": "DRAWDOWN_HALF_SIZE_PCT",
        "value": "6.00",
        "data_type": "float",
        "category": "risk",
        "description": "Drawdown from peak (%) at which new position risk is halved",
    },
    {
        "key": "MAX_SAME_DIRECTION_POSITIONS",
        "value": "3",
        "data_type": "int",
        "category": "risk",
        "description": "Max open positions in the same direction (crypto assets are treated as BTC-correlated)",
    },
    {
        "key": "VOLATILITY_BREAKEVEN_PROGRESS",
        "value": "0.50",
        "data_type": "float",
        "category": "risk",
        "description": "During high volatility, move SL to fee-covered breakeven once price covers this fraction of the way to TP1",
    },
    {
        "key": "MEME_MAX_TICKET_PCT_NAV",
        "value": "1.00",
        "data_type": "float",
        "category": "meme",
        "description": "Max meme order notional as % of total equity (also capped by MEME_MAX_ORDER_TICKET_USD)",
    },
    {
        "key": "MEME_WAITING_TTL_HOURS",
        "value": "3.00",
        "data_type": "float",
        "category": "meme",
        "description": "Max hours a meme plan may wait for entry (counted from creation, never extended by plan refresh)",
    },
    {
        "key": "MEME_MAX_SLOTS",
        "value": "2",
        "data_type": "int",
        "category": "meme",
        "description": "Max meme plans occupying slots at once (WAITING_ENTRY + ACTIVE + TP1_PARTIAL)",
    },
    {
        "key": "MAX_PENDING_PLANS",
        "value": "8",
        "data_type": "int",
        "category": "risk",
        "description": "Max WAITING_ENTRY plans in the queue (no capital is reserved; capital, slots and risk are checked at fill time)",
    },
    {
        "key": "MARGIN_BORROW_RATE_HOURLY_PCT",
        "value": "0.0025",
        "data_type": "float",
        "category": "execution",
        "description": "Margin borrow interest (% of position notional per hour) charged on MARGIN bucket positions in paper",
    },
    {
        "key": "MARGIN_MAX_INTEREST_PCT_OF_PROFIT",
        "value": "50.00",
        "data_type": "float",
        "category": "risk",
        "description": "Close a profitable margin position once accrued borrow interest reaches this % of its open profit",
    },
    {
        "key": "MARGIN_MAX_HOLD_HOURS",
        "value": "72.00",
        "data_type": "float",
        "category": "risk",
        "description": "Close a margin position after holding this many hours (borrow interest keeps accruing)",
    },
    {
        "key": "MARGIN_LEVERAGE",
        "value": "1",
        "data_type": "int",
        "category": "risk",
        "description": "Isolated leverage multiplier for MARGIN bucket positions (1..10); STABLECOIN and MEMECOIN remain 1x",
    },
    {
        "key": "MARGIN_SL_MIN_PCT",
        "value": "1.50",
        "data_type": "float",
        "category": "risk",
        "description": "Minimum stop-loss distance (% of entry price) when MARGIN_LEVERAGE > 1 to avoid noise stop-outs",
    },
    {
        "key": "MARGIN_SL_MAX_PCT",
        "value": "4.50",
        "data_type": "float",
        "category": "risk",
        "description": "Maximum stop-loss distance (% of entry price) when MARGIN_LEVERAGE > 1 to stay safely inside isolated liquidation",
    },
    {
        "key": "MARGIN_BREAKEVEN_R_TRIGGER",
        "value": "1.00",
        "data_type": "float",
        "category": "risk",
        "description": "Move stop-loss to entry breakeven once unrealized profit reaches this R-multiple when MARGIN_LEVERAGE > 1 (0 disables)",
    },
    {
        "key": "ENTRY_SPLIT_ENABLED",
        "value": "true",
        "data_type": "bool",
        "category": "execution",
        "description": "Split each entry 50/50: tranche 1 at the near edge of the entry zone, tranche 2 at the zone middle",
    },
    {
        "key": "ACCOUNT_EXCHANGE_MEME",
        "value": "OKX",
        "data_type": "str",
        "category": "execution",
        "description": "Exchange used by the MEME account group (meme bucket)",
    },
    {
        "key": "ACCOUNT_EXCHANGE_STABLE_MARGIN",
        "value": "BYBIT",
        "data_type": "str",
        "category": "execution",
        "description": "Exchange used by the STABLE_MARGIN account group (spot + margin buckets)",
    },
    {
        "key": "BINANCE_MAKER_FEE_PCT",
        "value": "0.10",
        "data_type": "float",
        "category": "execution",
        "description": "Binance spot maker fee (%) for resting limit fills",
    },
    {
        "key": "OKX_MAKER_FEE_PCT",
        "value": "0.08",
        "data_type": "float",
        "category": "execution",
        "description": "OKX spot maker fee (%) for resting limit fills",
    },
    {
        "key": "OKX_TAKER_FEE_PCT",
        "value": "0.10",
        "data_type": "float",
        "category": "execution",
        "description": "OKX spot taker fee (%)",
    },
    {
        "key": "BINANCE_MIN_NOTIONAL_USD",
        "value": "10.00",
        "data_type": "float",
        "category": "execution",
        "description": "Binance minimum order value (USD); smaller tranches are merged",
    },
    {
        "key": "OKX_MIN_NOTIONAL_USD",
        "value": "5.00",
        "data_type": "float",
        "category": "execution",
        "description": "OKX minimum order value (USD); smaller tranches are merged",
    },
    {
        "key": "MACRO_NEWS_ENABLED",
        "value": "true",
        "data_type": "bool",
        "category": "risk",
        "description": "Enable the MACRO_NEWS strategy (one confirmed post-release trade per USD high-impact event)",
    },
    {
        "key": "MACRO_NEWS_SYMBOL",
        "value": "BTC/USDT",
        "data_type": "str",
        "category": "risk",
        "description": "Symbol traded by the MACRO_NEWS strategy",
    },
    {
        "key": "MACRO_NEWS_MAX_NOTIONAL_USD",
        "value": "40.00",
        "data_type": "float",
        "category": "risk",
        "description": "Max notional per MACRO_NEWS test trade (USD)",
    },
    {
        "key": "MACRO_NEWS_RISK_PCT",
        "value": "0.10",
        "data_type": "float",
        "category": "risk",
        "description": "Max equity risk per MACRO_NEWS trade (%)",
    },
    {
        "key": "MACRO_NEWS_WAIT_MINUTES",
        "value": "3.00",
        "data_type": "float",
        "category": "risk",
        "description": "Minutes after the release to stay out while price sweeps both sides (defines the news range)",
    },
    {
        "key": "MACRO_NEWS_WINDOW_MINUTES",
        "value": "20.00",
        "data_type": "float",
        "category": "risk",
        "description": "Minutes after the release during which a confirmed breakout may be traded",
    },
    {
        "key": "MACRO_NEWS_BREAK_PCT",
        "value": "0.15",
        "data_type": "float",
        "category": "risk",
        "description": "A 1m close must exceed the news range by this % to confirm direction",
    },
    {
        "key": "MACRO_NEWS_ENTRY_TTL_MINUTES",
        "value": "15.00",
        "data_type": "float",
        "category": "risk",
        "description": "Resting retest entry order lifetime (minutes)",
    },
    {
        "key": "MACRO_NEWS_TIME_STOP_MINUTES",
        "value": "60.00",
        "data_type": "float",
        "category": "risk",
        "description": "Close a MACRO_NEWS position after this many minutes",
    },
    {
        "key": "MACRO_NEWS_TP_R",
        "value": "1.50",
        "data_type": "float",
        "category": "risk",
        "description": "MACRO_NEWS final take-profit in R (50% is taken at 1R, then stop to breakeven)",
    },
    {
        "key": "MACRO_NEWS_STRONG_WAIT_MINUTES",
        "value": "1.00",
        "data_type": "float",
        "category": "risk",
        "description": "Clear data surprise: news range uses only this many minutes after the release",
    },
    {
        "key": "MACRO_NEWS_STRONG_BREAK_PCT",
        "value": "0.10",
        "data_type": "float",
        "category": "risk",
        "description": "Clear data surprise: break beyond the news range needed to confirm (%)",
    },
    {
        "key": "MACRO_NEWS_WEAK_SIZE_FACTOR",
        "value": "0.50",
        "data_type": "float",
        "category": "risk",
        "description": "In-line data / no data: fraction of the MACRO_NEWS budget used (price-only trade)",
    },
    {
        "key": "MACRO_SURPRISE_INFLATION_PP",
        "value": "0.10",
        "data_type": "float",
        "category": "risk",
        "description": "CPI / PCE / hourly earnings: actual minus forecast (pp) counted as a clear surprise",
    },
    {
        "key": "MACRO_SURPRISE_PPI_PP",
        "value": "0.20",
        "data_type": "float",
        "category": "risk",
        "description": "PPI: actual minus forecast (pp) counted as a clear surprise",
    },
    {
        "key": "MACRO_SURPRISE_NFP_K",
        "value": "50.00",
        "data_type": "float",
        "category": "risk",
        "description": "Non-Farm Payrolls: actual minus forecast (thousand jobs) counted as a clear surprise",
    },
    {
        "key": "MACRO_SURPRISE_UNEMPLOYMENT_PP",
        "value": "0.10",
        "data_type": "float",
        "category": "risk",
        "description": "Unemployment rate: actual minus forecast (pp) counted as a clear surprise",
    },
    {
        "key": "MACRO_SURPRISE_GDP_PP",
        "value": "0.50",
        "data_type": "float",
        "category": "risk",
        "description": "GDP q/q: actual minus forecast (pp) counted as a clear surprise",
    },
    {
        "key": "MACRO_SURPRISE_FED_PP",
        "value": "0.125",
        "data_type": "float",
        "category": "risk",
        "description": "Fed funds upper bound: difference from forecast (pp) counted as a clear surprise",
    },
    {
        "key": "ONCHAIN_EXCHANGE_WALLETS",
        "value": "",
        "data_type": "str",
        "category": "execution",
        "description": "Exchange hot wallets to watch on Ethereum: JSON {\"0xaddr\": \"Label\"} or Label:0xaddr,... (empty = built-in list)",
    },
    {
        "key": "ONCHAIN_MIN_FLOW_USD",
        "value": "10000000",
        "data_type": "float",
        "category": "risk",
        "description": "Minimum USD value of an exchange wallet transfer to record as an on-chain flow",
    },
    {
        "key": "ONCHAIN_MIN_BTC_TX",
        "value": "500",
        "data_type": "float",
        "category": "risk",
        "description": "Minimum BTC amount of a mempool transaction to record as a large BTC transfer",
    },
    {
        "key": "LIVE_CANARY_MAX_ORDER_USD",
        "value": "15.00",
        "data_type": "float",
        "category": "execution",
        "description": "CANARY live mode: maximum value of any single live entry order (USD)",
    },
    {
        "key": "LIVE_CANARY_MAX_ORDERS_PER_DAY",
        "value": "5",
        "data_type": "int",
        "category": "execution",
        "description": "CANARY live mode: maximum live entry orders per UTC day",
    },
    {
        "key": "LIVE_PARTIAL_FILL_MAX_SECONDS",
        "value": "60",
        "data_type": "float",
        "category": "execution",
        "description": "Live: cancel the rest of a partially filled entry after this many seconds so the filled part gets its stop",
    },
    {
        "key": "LIVE_SHORTS_ENABLED",
        "value": "false",
        "data_type": "bool",
        "category": "execution",
        "description": "Allow live short trades via Bybit USDT linear perpetuals (ISOLATED_MARGIN 1x only); default off",
    },
    {
        "key": "BYBIT_MAKER_FEE_PCT",
        "value": "0.10",
        "data_type": "float",
        "category": "execution",
        "description": "Bybit spot maker fee (%) for resting limit fills (live reads the real rate from the account)",
    },
    {
        "key": "BYBIT_TAKER_FEE_PCT",
        "value": "0.10",
        "data_type": "float",
        "category": "execution",
        "description": "Bybit spot taker fee (%)",
    },
    {
        "key": "BYBIT_MIN_NOTIONAL_USD",
        "value": "5.00",
        "data_type": "float",
        "category": "execution",
        "description": "Bybit minimum order value (USD); smaller tranches are merged",
    },
    {
        "key": "SPOT_TAKER_FEE_PCT",
        "value": "0.10",
        "data_type": "float",
        "category": "execution",
        "description": "Spot taker fee (%) applied per side in paper simulation",
    },
    {
        "key": "MAINSTREAM_SLIPPAGE_PCT",
        "value": "0.05",
        "data_type": "float",
        "category": "execution",
        "description": "Expected slippage (%) per side for CEX mainstream pairs (meme uses MEME_MAX_SLIPPAGE_PCT)",
    },
    {
        "key": "KILL_SWITCH_PROTECTED_ASSETS",
        "value": "",
        "data_type": "str",
        "category": "execution",
        "description": "Comma-separated assets the live kill switch must never sell (long-term holdings), e.g. BTC,ETH",
    },

    # Advisory & Signal Trigger Defaults
    {
        "key": "ADVISORY_MIN_RR_RATIO",
        "value": "1.80",
        "data_type": "float",
        "category": "advisory",
        "description": "Minimum Reward-to-Risk ratio (computed from prices) required to accept a non-meme setup",
    },
    {
        "key": "ADVISORY_ATR_MULTIPLIER",
        "value": "2.00",
        "data_type": "float",
        "category": "advisory",
        "description": "ATR multiplier for stop-loss distance from entry (TP1 = 2x SL distance)",
    },
    {
        "key": "ADVISORY_RSI_OVERSOLD",
        "value": "30.00",
        "data_type": "float",
        "category": "advisory",
        "description": "RSI threshold below which market is considered oversold",
    },
    {
        "key": "ADVISORY_RSI_OVERBOUGHT",
        "value": "70.00",
        "data_type": "float",
        "category": "advisory",
        "description": "RSI threshold above which market is considered overbought",
    },
    {
        "key": "ADVISORY_VOLUME_SPIKE_THRESHOLD",
        "value": "1.80",
        "data_type": "float",
        "category": "advisory",
        "description": "Volume ratio over 20-period moving average to trigger volume spike alert",
    },
]


# Risk profile v2: risk-based sizing with tighter portfolio loss limits.
# Applied once over existing DB values (see TradeSettingService.apply_risk_profile_migration).
RISK_PROFILE_V2_OVERRIDES: Dict[str, str] = {
    "MAX_DAILY_LOSS_PCT": "2.00",
    "MAX_DRAWDOWN_PCT": "10.00",
    "MAX_PORTFOLIO_SL_RISK_PCT": "3.00",
    "MAX_OPEN_POSITIONS_NORMAL": "5",
    "MAX_OPEN_EXTRA_ELITE": "1",
    "MAX_OPEN_POSITIONS_NEWS_DAY": "3",
    "MEME_MAX_ORDER_TICKET_USD": "20.00",
    "ADVISORY_MIN_RR_RATIO": "1.80",
    "ADVISORY_ATR_MULTIPLIER": "2.00",
    "RISK_PER_TRADE_PCT_NORMAL": "0.50",
    "RISK_PER_TRADE_PCT_VOLATILE": "0.25",
    "MAX_PORTFOLIO_SL_RISK_PCT_VOLATILE": "1.50",
    "MAX_WEEKLY_LOSS_PCT": "4.00",
    "DRAWDOWN_HALF_SIZE_PCT": "6.00",
    "MAX_SAME_DIRECTION_POSITIONS": "3",
    "MEME_MAX_TICKET_PCT_NAV": "0.30",
    "SPOT_TAKER_FEE_PCT": "0.10",
}
# v3: small-account ($1,500) meme ticket above the $10 exchange minimum, margin carry cost, pending queue
RISK_PROFILE_V3_OVERRIDES: Dict[str, str] = {
    "MEME_MAX_TICKET_PCT_NAV": "1.00",
    "MARGIN_BORROW_RATE_HOURLY_PCT": "0.0025",
    "MARGIN_MAX_INTEREST_PCT_OF_PROFIT": "50.00",
    "MARGIN_MAX_HOLD_HOURS": "72.00",
    "MAX_PENDING_PLANS": "8",
}
# v4: primary live venues are Bybit (spot + margin account) and OKX (meme account)
RISK_PROFILE_V4_OVERRIDES: Dict[str, str] = {
    "ACCOUNT_EXCHANGE_STABLE_MARGIN": "BYBIT",
    "ACCOUNT_EXCHANGE_MEME": "OKX",
}
# Each version is applied once, in order; later manual edits are never overwritten again
RISK_PROFILE_MIGRATIONS: Dict[int, Dict[str, str]] = {
    2: RISK_PROFILE_V2_OVERRIDES,
    3: RISK_PROFILE_V3_OVERRIDES,
    4: RISK_PROFILE_V4_OVERRIDES,
}
RISK_PROFILE_VERSION = max(RISK_PROFILE_MIGRATIONS)
# Current target value of every migrated key (latest version wins)
RISK_PROFILE_OVERRIDES: Dict[str, str] = {}
for _v in sorted(RISK_PROFILE_MIGRATIONS):
    RISK_PROFILE_OVERRIDES.update(RISK_PROFILE_MIGRATIONS[_v])


class TradeSettingService:
    """Manages reading, caching, updating, and exporting DB-backed trade parameters."""

    RUNTIME_ENV_PATH = Path("env/.env.trade.setting")
    EXAMPLE_ENV_PATH = Path("env/.env.trade.setting.example")

    # In-memory Hot-Reload Cache
    _cache: Dict[str, Any] = {}
    _cache_metadata: Dict[str, Dict[str, Any]] = {}
    _is_cache_loaded: bool = False

    @classmethod
    def cast_value(cls, val_str: str, data_type: str) -> Any:
        """Parse raw string value into python typed object."""
        dt = data_type.lower()
        if dt in ("float", "decimal"):
            return float(val_str)
        if dt == "int":
            return int(val_str)
        if dt in ("bool", "boolean"):
            return val_str.lower() in ("true", "1", "yes", "on")
        return str(val_str)

    @classmethod
    def infer_data_type(cls, val_str: str) -> str:
        """Infer type string from literal."""
        val = val_str.strip().lower()
        if val in ("true", "false"):
            return "bool"
        try:
            int(val_str)
            return "int"
        except ValueError:
            pass
        try:
            float(val_str)
            return "float"
        except ValueError:
            pass
        return "str"

    @classmethod
    async def load_cache(cls, session: AsyncSession) -> Dict[str, Any]:
        """Preload all settings from DB into in-memory hot-reload cache."""
        stmt = select(TradeSetting)
        result = await session.execute(stmt)
        rows = result.scalars().all()

        existing_keys = {r.key for r in rows}
        default_keys = {item["key"] for item in DEFAULT_TRADE_SETTINGS}
        if not rows or not default_keys.issubset(existing_keys):
            await cls.seed_default_settings(session, auto_dump_runtime=False, force_reload=False)
        migrated = await cls.apply_risk_profile_migration(session)
        if migrated or not rows or not default_keys.issubset(existing_keys):
            stmt = select(TradeSetting)
            result = await session.execute(stmt)
            rows = result.scalars().all()

        cls._cache.clear()
        cls._cache_metadata.clear()
        for r in rows:
            typed_val = cls.cast_value(r.value, r.data_type)
            cls._cache[r.key] = typed_val
            cls._cache_metadata[r.key] = {
                "key": r.key,
                "value": r.value,
                "typed_value": typed_val,
                "data_type": r.data_type,
                "category": r.category,
                "description": r.description or "",
            }

        cls._is_cache_loaded = True
        logger.info("trade_settings_hot_cache_loaded", count=len(cls._cache))
        return cls._cache

    @classmethod
    def get_cached(cls, key: str, default: Any = None) -> Any:
        """Fetch parameter value with zero-latency O(1) from in-memory cache."""
        return cls._cache.get(key, default)

    @classmethod
    def get_cached_float(cls, key: str, default: float = 0.0) -> float:
        """Type-safe float retrieval from in-memory hot-cache."""
        val = cls._cache.get(key)
        if val is None:
            return default
        try:
            return float(val)
        except (ValueError, TypeError):
            return default

    @classmethod
    def get_cached_bool(cls, key: str, default: bool = False) -> bool:
        """Type-safe boolean retrieval from in-memory hot-cache."""
        val = cls._cache.get(key)
        if val is None:
            return default
        if isinstance(val, bool):
            return val
        return str(val).lower() in ("true", "1", "yes", "on")

    @classmethod
    def get_cached_str(cls, key: str, default: str = "") -> str:
        """Type-safe string retrieval from in-memory hot-cache."""
        val = cls._cache.get(key)
        if val is None:
            return default
        return str(val)

    @classmethod
    def get_cached_int(cls, key: str, default: int = 0) -> int:
        """Type-safe integer retrieval from in-memory hot-cache."""
        val = cls._cache.get(key)
        if val is None:
            return default
        try:
            return int(val)
        except (ValueError, TypeError):
            return default

    @classmethod
    def load_settings_from_example_file(cls, example_path: Optional[Path] = None) -> List[Dict[str, Any]]:
        """Parse .env.trade.setting.example into structured setting definitions."""
        target = example_path or cls.EXAMPLE_ENV_PATH
        canonical_map = {item["key"]: item for item in DEFAULT_TRADE_SETTINGS}
        if not target.exists():
            return DEFAULT_TRADE_SETTINGS

        items: List[Dict[str, Any]] = []
        current_category = "general"
        current_description: Optional[str] = None

        for line in target.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue

            # Header / category detection
            if line.startswith("#"):
                comment = line.lstrip("#").strip()
                if "risk defaults" in comment.lower() or "pre-trade risk" in comment.lower():
                    current_category = "risk"
                elif "meme coin" in comment.lower() or "meme fund" in comment.lower():
                    current_category = "meme"
                elif "execution" in comment.lower() or "exchange" in comment.lower():
                    current_category = "execution"
                elif "advisory" in comment.lower() or "signal trigger" in comment.lower():
                    current_category = "advisory"
                elif not comment.startswith("="):
                    current_description = comment
                continue

            if "=" in line:
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip()
                
                # Deterministic category assignment
                cat = current_category
                if k in canonical_map:
                    cat = canonical_map[k]["category"]
                elif k.startswith("MEME_"):
                    cat = "meme"
                elif k.startswith("ADVISORY_"):
                    cat = "advisory"
                elif k.startswith("BINANCE_") or "EXECUTION" in k:
                    cat = "execution"
                elif k.startswith("MAX_") or "STOP_LOSS" in k:
                    cat = "risk"

                desc = current_description or (canonical_map.get(k, {}).get("description"))

                items.append({
                    "key": k,
                    "value": v,
                    "data_type": cls.infer_data_type(v),
                    "category": cat,
                    "description": desc,
                })
                current_description = None

        if not items:
            return DEFAULT_TRADE_SETTINGS

        # Append canonical defaults missing from the example file so new keys always get seeded
        present = {it["key"] for it in items}
        for canonical in DEFAULT_TRADE_SETTINGS:
            if canonical["key"] not in present:
                items.append(dict(canonical))
        return items

    @classmethod
    async def apply_risk_profile_migration(cls, session: AsyncSession) -> bool:
        """
        One-time overwrite of stored risk parameters to the current risk profile.
        Guarded by RISK_PROFILE_VERSION so later manual edits are never overwritten again.
        Returns True when the migration ran.
        """
        stmt = select(TradeSetting).where(TradeSetting.key == "RISK_PROFILE_VERSION")
        version_row = (await session.execute(stmt)).scalar_one_or_none()
        try:
            current_version = int(version_row.value) if version_row else 0
        except (TypeError, ValueError):
            current_version = 0
        if current_version >= RISK_PROFILE_VERSION:
            return False

        canonical_map = {item["key"]: item for item in DEFAULT_TRADE_SETTINGS}
        pending: Dict[str, str] = {}
        for ver in sorted(RISK_PROFILE_MIGRATIONS):
            if ver > current_version:
                pending.update(RISK_PROFILE_MIGRATIONS[ver])
        rows = {
            r.key: r
            for r in (
                await session.execute(select(TradeSetting).where(TradeSetting.key.in_(list(pending.keys()))))
            ).scalars().all()
        }
        for key, value in pending.items():
            meta = canonical_map.get(key, {})
            row = rows.get(key)
            if row is None:
                session.add(TradeSetting(
                    key=key,
                    value=value,
                    data_type=meta.get("data_type", cls.infer_data_type(value)),
                    category=meta.get("category", "risk"),
                    description=meta.get("description"),
                ))
            else:
                row.value = value
                if meta.get("description"):
                    row.description = meta["description"]

        if version_row is None:
            session.add(TradeSetting(
                key="RISK_PROFILE_VERSION",
                value=str(RISK_PROFILE_VERSION),
                data_type="int",
                category="general",
                description="Applied risk profile migration version (internal)",
            ))
        else:
            version_row.value = str(RISK_PROFILE_VERSION)
        await session.commit()
        logger.warning(
            "risk_profile_migration_applied",
            from_version=current_version,
            to_version=RISK_PROFILE_VERSION,
            keys=list(pending.keys()),
        )
        return True

    @classmethod
    async def seed_default_settings(
        cls,
        session: AsyncSession,
        example_path: Optional[Path] = None,
        auto_dump_runtime: bool = True,
        force_reload: bool = False,
    ) -> int:
        """
        Seed trade settings on first run when DB has no data.
        If force_reload=True, resets all existing parameters to blueprint defaults.
        Reads from .env.trade.setting.example and seeds into database.
        Optionally dumps out to runtime env/.env.trade.setting.
        """
        stmt = select(TradeSetting)
        result = await session.execute(stmt)
        existing = {row.key: row for row in result.scalars().all()}

        seed_source = cls.load_settings_from_example_file(example_path)

        inserted_or_updated = 0
        for item in seed_source:
            k = item["key"]
            if k in existing:
                if force_reload:
                    row = existing[k]
                    row.value = item["value"]
                    row.data_type = item["data_type"]
                    row.category = item["category"]
                    row.description = item.get("description")
                    inserted_or_updated += 1
            else:
                new_setting = TradeSetting(
                    key=k,
                    value=item["value"],
                    data_type=item["data_type"],
                    category=item["category"],
                    description=item.get("description"),
                )
                session.add(new_setting)
                inserted_or_updated += 1

        if inserted_or_updated > 0:
            await session.commit()
            logger.info("seeded_trade_settings_from_example", count=inserted_or_updated, forced=force_reload)
            if auto_dump_runtime:
                await cls.dump_to_env_file(session, cls.RUNTIME_ENV_PATH)

        # Always reload in-memory cache
        await cls.load_cache(session)
        return inserted_or_updated

    @classmethod
    async def get_all_settings(cls, session: AsyncSession) -> Dict[str, Any]:
        """Fetch all trade settings directly from DB. If empty, seeds from example file first."""
        stmt = select(TradeSetting)
        result = await session.execute(stmt)
        rows = result.scalars().all()

        if not rows:
            # First cold start: Table is empty, seed from example file and create runtime env
            await cls.seed_default_settings(session)
            stmt = select(TradeSetting)
            result = await session.execute(stmt)
            rows = result.scalars().all()

        settings_dict: Dict[str, Any] = {}
        for r in rows:
            settings_dict[r.key] = cls.cast_value(r.value, r.data_type)
        return settings_dict

    @classmethod
    async def get_setting(cls, session: AsyncSession, key: str, default: Any = None) -> Any:
        """Retrieve a single typed setting directly from the database."""
        stmt = select(TradeSetting).where(TradeSetting.key == key)
        result = await session.execute(stmt)
        row = result.scalar_one_or_none()
        if row is None:
            # Check if seeding needed
            stmt_count = select(TradeSetting).limit(1)
            any_row = (await session.execute(stmt_count)).scalar_one_or_none()
            if any_row is None:
                await cls.seed_default_settings(session)
                row = (await session.execute(stmt)).scalar_one_or_none()

        if row is None:
            return default
        return cls.cast_value(row.value, row.data_type)

    @classmethod
    async def set_setting(
        cls,
        session: AsyncSession,
        key: str,
        value: Any,
        data_type: Optional[str] = None,
        category: Optional[str] = None,
        description: Optional[str] = None,
        auto_dump_runtime: bool = True,
    ) -> TradeSetting:
        """
        Insert or update a trade setting in DB, and automatically sync
        the change to the runtime ./env/.env.trade.setting file.
        """
        stmt = select(TradeSetting).where(TradeSetting.key == key)
        result = await session.execute(stmt)
        row = result.scalar_one_or_none()

        val_str = str(value)
        if isinstance(value, bool):
            val_str = "true" if value else "false"

        if row:
            row.value = val_str
            if description:
                row.description = description
            if category:
                row.category = category
            if data_type:
                row.data_type = data_type
        else:
            dt = data_type or ("bool" if isinstance(value, bool) else "float" if isinstance(value, float) else "str")
            cat = category or "general"
            row = TradeSetting(
                key=key,
                value=val_str,
                data_type=dt,
                category=cat,
                description=description,
            )
            session.add(row)

        await session.commit()
        await session.refresh(row)
        
        # Hot-Reload: immediately update in-memory cache
        typed_val = cls.cast_value(val_str, row.data_type)
        cls._cache[key] = typed_val
        cls._cache_metadata[key] = {
            "key": key,
            "value": val_str,
            "typed_value": typed_val,
            "data_type": row.data_type,
            "category": row.category,
            "description": row.description or "",
        }
        logger.info("trade_setting_updated_and_hot_reloaded", key=key, value=val_str, typed=typed_val)

        if auto_dump_runtime:
            await cls.dump_to_env_file(session, cls.RUNTIME_ENV_PATH)

        return row

    @classmethod
    async def get_structured_settings(cls, session: AsyncSession) -> Dict[str, List[Dict[str, Any]]]:
        """Fetch all trade settings grouped by category with complete schema metadata."""
        if not cls._is_cache_loaded or not cls._cache:
            await cls.load_cache(session)

        categories: Dict[str, List[Dict[str, Any]]] = {
            "risk": [],
            "meme": [],
            "execution": [],
            "advisory": [],
            "general": [],
        }
        for k in sorted(cls._cache_metadata.keys()):
            item = cls._cache_metadata[k]
            cat = (item.get("category") or "general").lower()
            categories.setdefault(cat, []).append(item)

        return categories

    get_all_as_dict = get_all_settings
    seed_from_example_if_empty = seed_default_settings

    @classmethod
    async def dump_to_env_file(cls, session: AsyncSession, target_path: str | Path) -> Path:
        """
        Dump all current trade parameters from DB into a formatted .env file.
        Organizes parameters by category with helpful comments.
        """
        stmt = select(TradeSetting).order_by(TradeSetting.category, TradeSetting.key)
        result = await session.execute(stmt)
        rows = result.scalars().all()

        if not rows:
            await cls.seed_default_settings(session)
            stmt = select(TradeSetting).order_by(TradeSetting.category, TradeSetting.key)
            result = await session.execute(stmt)
            rows = result.scalars().all()

        target = Path(target_path)
        target.parent.mkdir(parents=True, exist_ok=True)

        # Categorize
        categorized: Dict[str, List[TradeSetting]] = {}
        for r in rows:
            cat = r.category.lower()
            categorized.setdefault(cat, []).append(r)

        category_titles = {
            "risk": "Global Pre-Trade Risk Defaults",
            "meme": "Meme Coin Fund Defaults (Isolated)",
            "execution": "Exchange & Trade Execution Defaults",
            "advisory": "Advisory & Signal Trigger Defaults",
            "general": "General System & Trade Settings",
        }

        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        lines = [
            "# ==============================================================================",
            "# Trade & Risk Parameter Configuration (Dumped from Database)",
            f"# Last Synced / Dumped: {now_utc}",
            "# Edit directly in DB or reload via TradeSettingService.load_from_env_file()",
            "# ==============================================================================",
            "",
        ]

        ordered_categories = ["risk", "meme", "execution", "advisory"]
        for cat in list(categorized.keys()):
            if cat not in ordered_categories:
                ordered_categories.append(cat)

        for cat in ordered_categories:
            items = categorized.get(cat, [])
            if not items:
                continue

            title = category_titles.get(cat, f"{cat.capitalize()} Settings")
            lines.append(f"# {title}")
            for item in sorted(items, key=lambda x: x.key):
                if item.description:
                    lines.append(f"# {item.description}")
                lines.append(f"{item.key}={item.value}")
            lines.append("")

        content = "\n".join(lines).strip() + "\n"
        target.write_text(content, encoding="utf-8")
        logger.info("trade_settings_dumped", file_path=str(target), parameters_count=len(rows))
        return target

TradeSettingsService = TradeSettingService
