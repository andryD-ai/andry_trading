"""SQLAlchemy ORM models for instruments, candles, news, and advisories."""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional, List
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from src.database.base import Base, TimestampMixin

class Instrument(Base, TimestampMixin):
    """Financial trading pair or asset specification."""
    __tablename__ = "instruments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    base_asset: Mapped[str] = mapped_column(String(16), nullable=False)
    quote_asset: Mapped[str] = mapped_column(String(16), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(16), nullable=False, default="CRYPTO_SPOT")
    exchange: Mapped[str] = mapped_column(String(32), nullable=False, default="BINANCE")
    price_precision: Mapped[int] = mapped_column(Integer, default=2)
    quantity_precision: Mapped[int] = mapped_column(Integer, default=4)
    min_quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal("0.0001"))
    min_notional: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal("5.0"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)

class MarketCandle(Base):
    """OHLCV candlestick data."""
    __tablename__ = "market_candles"
    __table_args__ = (
        UniqueConstraint("instrument_id", "timeframe", "bucket", name="uq_candle_timeframe"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    instrument_id: Mapped[int] = mapped_column(Integer, ForeignKey("instruments.id"), nullable=False, index=True)
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    bucket: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    open: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    high: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    low: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    volume: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    quote_volume: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal("0.0"))
    trades_count: Mapped[int] = mapped_column(Integer, default=0)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=True)

class NewsArticle(Base, TimestampMixin):
    """Normalized news item gathered from scrapers or RSS."""
    __tablename__ = "news_articles"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    external_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    url: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    symbols_mentioned: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    sentiment_score: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 4), nullable=True)
    impact_level: Mapped[str] = mapped_column(String(16), default="MEDIUM")
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)

class Watchlist(Base, TimestampMixin):
    """Custom user-defined watchlist."""
    __tablename__ = "watchlists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), default="Default Watchlist")
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=True)

class WatchlistItem(Base):
    """Individual coin or meme token subscribed in a watchlist."""
    __tablename__ = "watchlist_items"
    __table_args__ = (
        UniqueConstraint("watchlist_id", "symbol", name="uq_watchlist_symbol"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    watchlist_id: Mapped[int] = mapped_column(Integer, ForeignKey("watchlists.id", ondelete="CASCADE"), nullable=False)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    token_name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    network: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    contract_address: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    source_exchange: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    cached_price_usd: Mapped[Optional[Decimal]] = mapped_column(Numeric(36, 18), nullable=True)
    cached_change_24h_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(8, 4), nullable=True)
    volume_24h_usd: Mapped[Optional[Decimal]] = mapped_column(Numeric(36, 18), nullable=True)
    liquidity_usd: Mapped[Optional[Decimal]] = mapped_column(Numeric(36, 18), nullable=True)
    alert_on_breakout: Mapped[bool] = mapped_column(Boolean, default=True)
    alert_on_volume_spike: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class UserCoinAdvisory(Base):
    """Synthesized Dual-Scenario predictive analysis for tracked coin."""
    __tablename__ = "user_coin_advisories"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    trigger_signal_type: Mapped[str] = mapped_column(String(64), nullable=False)
    current_price: Mapped[Decimal] = mapped_column(Numeric(36, 18), nullable=False)

    # Bullish scenario
    bullish_probability: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    bullish_entry_low: Mapped[Decimal] = mapped_column(Numeric(36, 18), nullable=False)
    bullish_entry_high: Mapped[Decimal] = mapped_column(Numeric(36, 18), nullable=False)
    bullish_tp1: Mapped[Decimal] = mapped_column(Numeric(36, 18), nullable=False)
    bullish_tp2: Mapped[Optional[Decimal]] = mapped_column(Numeric(36, 18), nullable=True)
    bullish_risk_reward_ratio: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 2), nullable=True)
    bullish_thesis: Mapped[str] = mapped_column(Text, nullable=False)

    # Downside risks & Defense
    bearish_risks_summary: Mapped[str] = mapped_column(Text, nullable=False)
    invalidation_price: Mapped[Decimal] = mapped_column(Numeric(36, 18), nullable=False)
    mandatory_stop_loss: Mapped[Decimal] = mapped_column(Numeric(36, 18), nullable=False)
    worst_case_drawdown_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)

    # Actionable advice
    actionable_advice: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="DELIVERED")
    delivered_via: Mapped[str] = mapped_column(String(16), default="TELEGRAM")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)

class TradeSetting(Base, TimestampMixin):
    """Dynamically configurable trading & risk parameters stored in DB."""
    __tablename__ = "trade_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)  # TEXT: JSON state (lock state, wallet lists) can exceed 512 chars
    data_type: Mapped[str] = mapped_column(String(16), nullable=False, default="str")  # float, int, bool, str
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="general", index=True)
    description: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)

class User(Base, TimestampMixin):
    """User account with Role-Based Access Control (RBAC)."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    email: Mapped[Optional[str]] = mapped_column(String(128), unique=True, nullable=True)
    hashed_password: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="USER", index=True)  # ADMIN | USER
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)

class TrackedTradingPlan(Base, TimestampMixin):
    """System-generated trading plans tracked for execution, validity expiration, PnL, and accuracy."""
    __tablename__ = "tracked_trading_plans"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    plan_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    symbol: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False, default="BULLISH")  # BULLISH | BEARISH
    timeframe: Mapped[str] = mapped_column(String(16), nullable=False, default="1h")
    
    initial_price: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    entry_low: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    entry_high: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    entry_executed_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 8), nullable=True)
    
    take_profit_1: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    take_profit_2: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 8), nullable=True)
    stop_loss: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    invalidation_price: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    risk_reward_ratio: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 2), default=Decimal("2.0"))

    # Plan Lifecycle & Expiration
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    activated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    holding_duration_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=0)

    # Status: WAITING_ENTRY | ACTIVE | HIT_TP1 | HIT_TP2 | HIT_STOP_LOSS | EXPIRED | INVALIDATED
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="WAITING_ENTRY", index=True)
    
    # Realized / Unrealized Performance
    realized_pnl_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(8, 4), default=Decimal("0.0"))
    
    # Accuracy Categorization: PENDING | ACCURATE_WIN | INACCURATE_LOSS | NOT_TRIGGERED_EXPIRED | PRE_ENTRY_INVALIDATED
    prediction_result: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    thesis: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # 3-Pillar Reasoning for full transparency (Kỹ thuật, Tâm lý, Nguồn tin)
    technical_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sentiment_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    news_catalyst_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    news_sources_cited: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON or comma-separated list of cited sources

    # Investment Strategy & Multi-Pillar Context
    asset_class: Mapped[str] = mapped_column(String(32), nullable=False, default="MAINSTREAM_ALTCOIN", index=True)  # MEME_COIN | MAINSTREAM_ALTCOIN
    execution_strategy: Mapped[str] = mapped_column(String(32), nullable=False, default="SWING_TRADE")  # FAST_SNIPING | SWING_TRADE | DCA_ACCUMULATION
    allocation_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 2), nullable=True, default=Decimal("5.0"))  # Suggested capital allocation (% of NAV)
    take_profit_3: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 8), nullable=True)  # Extended Moonbag target
    onchain_flow_context: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # Whale CEX Inflow/Outflow summary
    etf_macro_context: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # Forex and Institutional ETF summary
    meme_hype_context: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # Hype score, CA, and volume velocity summary

class MarketIntelligenceArticle(Base, TimestampMixin):
    """Scraped news, Macro economic releases (ForexFactory), and Institutional ETF flows with retention policies."""
    __tablename__ = "market_intelligence_articles"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # MACRO_ECONOMIC | ETF_FLOW | CRYPTO_NEWS | INSTITUTIONAL
    impact_level: Mapped[str] = mapped_column(String(16), nullable=False, default="LOW", index=True)  # HIGH (Red) | MEDIUM (Orange) | LOW
    source_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    full_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # Archived full text / article content
    symbols_mentioned: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    
    # Specific fields for ETF, ForexFactory and On-chain CEX Inflow/Outflow
    etf_net_inflow_usd: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2), nullable=True)  # In USD
    flow_direction: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # CEX_DEPOSIT_DUMP_RISK | CEX_WITHDRAW_ACCUMULATION | STABLECOIN_INFLOW_PUMP | WHALE_SWAP
    flow_volume_usd: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 2), nullable=True)
    from_entity: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    to_entity: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    forex_actual: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    forex_forecast: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    forex_previous: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    
    # Retention & Value Scoring (Xóa tin quá N ngày nếu là tin rác / thường)
    is_high_value: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    retention_days: Mapped[int] = mapped_column(Integer, default=3)  # Số ngày lưu trữ trước khi tự động xóa
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)

class MemeSocialSignal(Base, TimestampMixin):
    """Scraped on-chain trending tokens (DexScreener/Pump.fun) and social fandoms with CA extraction & retention."""
    __tablename__ = "meme_social_signals"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    token_symbol: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    token_name: Mapped[str] = mapped_column(String(128), nullable=False)
    network: Mapped[str] = mapped_column(String(32), nullable=False, default="SOLANA", index=True)  # SOLANA | BASE | ETHEREUM | BSC
    contract_address: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)  # Extracted CA
    dex_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    source_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)  # Proof / citation link to forum, TG message, or post
    
    # Social & Volume Velocity
    source_platform: Mapped[str] = mapped_column(String(64), nullable=False, index=True)  # DEXSCREENER | TWITTER_FEEDS | REDDIT_ALPHA
    raw_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    mention_count_15m: Mapped[int] = mapped_column(Integer, default=1)
    velocity_pct: Mapped[float] = mapped_column(Numeric(8, 2), default=0.0)
    hype_score: Mapped[int] = mapped_column(Integer, default=50, index=True)  # 1 to 100
    narrative_category: Mapped[str] = mapped_column(String(64), default="GENERAL_MEME")
    
    # Retention & Potential (Tránh rác, dọn dẹp sau N ngày nếu không có tiềm năng)
    is_high_value: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    retention_days: Mapped[int] = mapped_column(Integer, default=2)  # Mặc định tin meme rác xóa sau 2 ngày
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)


class DailyTradeReport(Base, TimestampMixin):
    """Daily evaluation and post-mortem report assessing all trades executed 1 day prior."""
    __tablename__ = "daily_trade_reports"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    report_date: Mapped[str] = mapped_column(String(10), unique=True, nullable=False, index=True)  # YYYY-MM-DD
    total_trades: Mapped[int] = mapped_column(Integer, default=0)
    winning_trades: Mapped[int] = mapped_column(Integer, default=0)
    losing_trades: Mapped[int] = mapped_column(Integer, default=0)
    pending_trades: Mapped[int] = mapped_column(Integer, default=0)
    win_rate_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal("0.0"))
    total_pnl_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=Decimal("0.0"))
    best_trade_symbol: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    best_trade_pnl_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(8, 4), nullable=True)
    worst_trade_symbol: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    worst_trade_pnl_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(8, 4), nullable=True)
    trade_details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON-serialized list of evaluated trade objects
    ai_summary_critique: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # Detailed synthesis & post-mortem review
    status: Mapped[str] = mapped_column(String(32), default="FINALIZED", index=True)  # FINALIZED | PRELIMINARY


class Portfolio(Base, TimestampMixin):
    """Virtual portfolio managing virtual capital NAV ($10,000 USD default), equity and drawdown."""
    __tablename__ = "portfolios"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, default="DEFAULT_PAPER")
    initial_balance_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), default=Decimal("10000.0000"))
    cash_balance_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), default=Decimal("10000.0000"))
    realized_pnl_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), default=Decimal("0.0000"))
    unrealized_pnl_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), default=Decimal("0.0000"))
    total_equity_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), default=Decimal("10000.0000"))
    peak_equity_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), default=Decimal("10000.0000"))
    max_drawdown_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=Decimal("0.0000"))
    win_trades: Mapped[int] = mapped_column(Integer, default=0)
    loss_trades: Mapped[int] = mapped_column(Integer, default=0)
    total_trades: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)


class PaperPosition(Base, TimestampMixin):
    """Simulated trading position tracking real-time entry, fees, and floating PnL."""
    __tablename__ = "paper_positions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    portfolio_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("portfolios.id"), nullable=False, index=True)
    plan_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    symbol: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    direction: Mapped[str] = mapped_column(String(16), nullable=False, default="LONG")  # LONG | SHORT
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    entry_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    current_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    stop_loss_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    take_profit_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    allocated_margin_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    capital_bucket: Mapped[str] = mapped_column(String(32), default="STABLECOIN", index=True)  # MEMECOIN | STABLECOIN | MARGIN
    realized_pnl_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), default=Decimal("0.0000"))
    unrealized_pnl_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), default=Decimal("0.0000"))
    unrealized_pnl_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=Decimal("0.0000"))
    fees_paid_usd: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal("0.0000"))
    status: Mapped[str] = mapped_column(String(32), default="OPEN", index=True)  # OPEN | CLOSED_TP | CLOSED_SL | CLOSED_MANUAL
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class PaperOrder(Base, TimestampMixin):
    """Execution order ledger recording simulated fills, slippage, and exchange fees."""
    __tablename__ = "paper_orders"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    portfolio_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("portfolios.id"), nullable=False, index=True)
    position_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    symbol: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    side: Mapped[str] = mapped_column(String(16), nullable=False)  # BUY | SELL
    order_type: Mapped[str] = mapped_column(String(32), default="MARKET")  # MARKET | LIMIT | STOP_LOSS
    price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    slippage_pct: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("0.0005"))  # 0.05%
    executed_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    notional_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    fee_usd: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal("0.0000"))  # 0.04% Taker / 0.02% Maker
    status: Mapped[str] = mapped_column(String(32), default="FILLED")  # FILLED | CANCELLED
    client_order_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    reason: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)


class TokenSecurityAudit(Base, TimestampMixin):
    """On-chain anti-rug and honeypot security audit for meme/dex tokens."""
    __tablename__ = "token_security_audits"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    contract_address: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    network: Mapped[str] = mapped_column(String(32), default="solana")
    is_mint_revoked: Mapped[bool] = mapped_column(Boolean, default=True)
    is_freeze_disabled: Mapped[bool] = mapped_column(Boolean, default=True)
    lp_burned_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal("100.00"))
    buy_tax_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal("0.00"))
    sell_tax_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal("0.00"))
    top10_holder_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal("15.00"))
    safety_score: Mapped[int] = mapped_column(Integer, default=100)  # 0 - 100
    is_honeypot: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(32), default="SAFE", index=True)  # SAFE | WARNING | DANGEROUS | HONEYPOT
    audit_details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class ExchangeOrder(Base, TimestampMixin):
    """
    Order ledger shared by paper and live execution (one row per exchange order).
    Paper mirrors exchange semantics: resting post-only entries lock capital until filled or canceled.
    """
    __tablename__ = "exchange_orders"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    execution_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="PAPER", index=True)  # PAPER | LIVE
    account_group: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # STABLE_MARGIN | MEME
    exchange: Mapped[str] = mapped_column(String(32), nullable=False)  # BINANCE | OKX
    portfolio_name: Mapped[str] = mapped_column(String(64), nullable=False, default="DEFAULT_PAPER", index=True)
    plan_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    position_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    capital_bucket: Mapped[str] = mapped_column(String(32), nullable=False, default="STABLECOIN", index=True)
    purpose: Mapped[str] = mapped_column(String(16), nullable=False, default="ENTRY", index=True)  # ENTRY | TP | SL | EXIT
    tranche: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    symbol: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    side: Mapped[str] = mapped_column(String(8), nullable=False)  # BUY | SELL
    order_type: Mapped[str] = mapped_column(String(32), nullable=False, default="LIMIT_MAKER")
    price: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    notional_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="NEW", index=True)  # NEW | FILLED | CANCELED | REJECTED
    filled_qty: Mapped[Decimal] = mapped_column(Numeric(28, 10), default=Decimal("0"))
    avg_fill_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 8), nullable=True)
    fee_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal("0"))
    client_order_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    exchange_order_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    cancel_reason: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    filled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class ExchangeAccount(Base, TimestampMixin):
    """Encrypted real exchange API credentials separated into STABLE_MARGIN and MEME accounts (Admin only)."""
    __tablename__ = "exchange_accounts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    account_group: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)  # STABLE_MARGIN | MEME
    exchange_name: Mapped[str] = mapped_column(String(32), nullable=False)  # BINANCE | BYBIT | OKX | GATE
    label: Mapped[str] = mapped_column(String(128), default="Primary Account")
    api_key_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    api_secret_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    passphrase_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_testnet: Mapped[bool] = mapped_column(Boolean, default=True)
    is_live_execution_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    capabilities_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_balance_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_connection_status: Mapped[str] = mapped_column(String(32), default="UNVERIFIED")
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_tested_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)





