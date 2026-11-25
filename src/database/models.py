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
    symbol: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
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
    """Individual coin subscribed in a watchlist."""
    __tablename__ = "watchlist_items"
    __table_args__ = (
        UniqueConstraint("watchlist_id", "symbol", name="uq_watchlist_symbol"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    watchlist_id: Mapped[int] = mapped_column(Integer, ForeignKey("watchlists.id", ondelete="CASCADE"), nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    alert_on_breakout: Mapped[bool] = mapped_column(Boolean, default=True)
    alert_on_volume_spike: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class UserCoinAdvisory(Base):
    """Synthesized Dual-Scenario predictive analysis for tracked coin."""
    __tablename__ = "user_coin_advisories"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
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
    value: Mapped[str] = mapped_column(String(512), nullable=False)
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
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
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



