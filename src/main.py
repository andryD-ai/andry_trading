"""FastAPI application entrypoint."""
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import structlog
import asyncio
from src.core.config import settings
from src.core.logging import setup_logging, get_logger
from src.core.exceptions import TradingWarningException
from src.database.base import Base
from src.database.session import engine, async_session_factory
from src.database import models
from src.database.redis import init_redis, close_redis
from src.modules.auth.router import router as auth_router
from src.modules.auth.service import AuthService
from src.modules.market.router import router as market_router
from src.modules.settings.router import router as settings_router
from src.modules.settings.service import TradeSettingsService
from src.modules.advisory.router import router as advisory_router
from src.modules.market.watchlist_router import router as watchlist_router
from src.modules.plan_tracking.router import router as plan_tracking_router
from src.modules.scraper.router import router as scraper_router
from src.modules.telegram.router import router as telegram_router, telegram_service
from src.modules.reporting.router import router as reports_router
from src.modules.execution.router import router as execution_router
from src.modules.security.router import router as security_router
from src.modules.risk.router import router as risk_router
from src.modules.exchange_accounts.router import router as exchange_accounts_router
from src.modules.worker.autonomous_worker import autonomous_worker
from src.web.router import router as web_router

from src.core.log_cleaner import clean_expired_logs, run_periodic_log_cleanup

setup_logging(
    log_level=settings.log_level,
    json_logs=(settings.environment == "pro"),
    log_dir=settings.log_dir,
    retention_days=settings.log_retention_days,
)
logger = get_logger("app")

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle events management."""
    logger.info("app_starting", env=settings.environment)

    # 1. Run initial log cleanup for files older than retention policy (5 days)
    try:
        clean_res = clean_expired_logs(log_dir=settings.log_dir, max_age_days=settings.log_retention_days)
        if clean_res["deleted_files"] > 0:
            logger.info("startup_expired_logs_cleaned", deleted=clean_res["deleted_files"])
    except Exception as exc:
        logger.warning("startup_log_cleanup_failed", error=str(exc))

    # 2. Launch background periodic log cleanup task
    cleaner_task = asyncio.create_task(
        run_periodic_log_cleanup(
            log_dir=settings.log_dir,
            max_age_days=settings.log_retention_days,
            interval_hours=24.0,
        )
    )
    
    # Auto-sync database tables in dev mode
    if settings.environment == "dev":
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
                # Auto-sync columns for watchlist_items if needed
                for col_sql in [
                    "ALTER TABLE watchlist_items ALTER COLUMN symbol TYPE VARCHAR(64);",
                    "ALTER TABLE watchlist_items ADD COLUMN IF NOT EXISTS token_name VARCHAR(128);",
                    "ALTER TABLE watchlist_items ADD COLUMN IF NOT EXISTS network VARCHAR(32);",
                    "ALTER TABLE watchlist_items ADD COLUMN IF NOT EXISTS contract_address VARCHAR(128);",
                    "ALTER TABLE watchlist_items ADD COLUMN IF NOT EXISTS source_exchange VARCHAR(64);",
                    "ALTER TABLE watchlist_items ADD COLUMN IF NOT EXISTS cached_price_usd NUMERIC(36, 18);",
                    "ALTER TABLE watchlist_items ADD COLUMN IF NOT EXISTS cached_change_24h_pct NUMERIC(8, 4);",
                    "ALTER TABLE watchlist_items ADD COLUMN IF NOT EXISTS volume_24h_usd NUMERIC(36, 18);",
                    "ALTER TABLE watchlist_items ADD COLUMN IF NOT EXISTS liquidity_usd NUMERIC(36, 18);",
                    "ALTER TABLE market_intelligence_articles ADD COLUMN IF NOT EXISTS full_content TEXT;",
                    "ALTER TABLE market_intelligence_articles ADD COLUMN IF NOT EXISTS flow_direction VARCHAR(32);",
                    "ALTER TABLE market_intelligence_articles ADD COLUMN IF NOT EXISTS flow_volume_usd NUMERIC(24, 2);",
                    "ALTER TABLE market_intelligence_articles ADD COLUMN IF NOT EXISTS from_entity VARCHAR(128);",
                    "ALTER TABLE market_intelligence_articles ADD COLUMN IF NOT EXISTS to_entity VARCHAR(128);",
                    "ALTER TABLE meme_social_signals ADD COLUMN IF NOT EXISTS source_url VARCHAR(512);",
                    "ALTER TABLE tracked_trading_plans ADD COLUMN IF NOT EXISTS asset_class VARCHAR(32) DEFAULT 'MAINSTREAM_ALTCOIN';",
                    "ALTER TABLE tracked_trading_plans ADD COLUMN IF NOT EXISTS execution_strategy VARCHAR(32) DEFAULT 'SWING_TRADE';",
                    "ALTER TABLE tracked_trading_plans ADD COLUMN IF NOT EXISTS allocation_pct NUMERIC(6, 2) DEFAULT 5.0;",
                    "ALTER TABLE tracked_trading_plans ADD COLUMN IF NOT EXISTS take_profit_3 NUMERIC(24, 8);",
                    "ALTER TABLE tracked_trading_plans ADD COLUMN IF NOT EXISTS onchain_flow_context TEXT;",
                    "ALTER TABLE tracked_trading_plans ADD COLUMN IF NOT EXISTS etf_macro_context TEXT;",
                    "ALTER TABLE tracked_trading_plans ADD COLUMN IF NOT EXISTS meme_hype_context TEXT;",
                    "ALTER TABLE paper_positions ADD COLUMN IF NOT EXISTS capital_bucket VARCHAR(32) DEFAULT 'STABLECOIN';",
                    "ALTER TABLE paper_positions ADD COLUMN IF NOT EXISTS realized_pnl_usd NUMERIC(16, 4) DEFAULT 0.0000;",
                ]:
                    try:
                        from sqlalchemy import text
                        await conn.execute(text(col_sql))
                    except Exception:
                        pass
            logger.info("database_schema_synced")

            # Seed default users & settings
            async with async_session_factory() as seed_session:
                await AuthService.seed_default_users(seed_session)
                await TradeSettingsService.seed_from_example_if_empty(seed_session)
            logger.info("default_users_and_settings_seeded")
        except Exception as exc:
            logger.warning("database_schema_sync_failed", error=str(exc))

    # Order ledger table (paper + live execution) must exist in every environment
    try:
        from src.database.models import ExchangeOrder
        async with engine.begin() as conn:
            await conn.run_sync(lambda sync_conn: ExchangeOrder.__table__.create(sync_conn, checkfirst=True))
    except Exception as exc:
        logger.error("exchange_orders_table_create_failed", error=str(exc))
    # trade_settings.value widened to TEXT (persisted lock state / JSON settings can exceed 512 chars)
    try:
        from sqlalchemy import text as _sql_text
        async with engine.begin() as conn:
            await conn.execute(_sql_text("ALTER TABLE trade_settings ALTER COLUMN value TYPE TEXT"))
    except Exception as exc:
        logger.warning("trade_settings_value_widen_skipped", error=str(exc))

    # Load risk parameters into the hot cache and restore persisted protective locks (all environments)
    try:
        from src.modules.risk.risk_state import restore_risk_state
        async with async_session_factory() as risk_session:
            await TradeSettingsService.load_cache(risk_session)
            await restore_risk_state(risk_session)
        logger.info("risk_settings_and_locks_restored")
    except Exception as exc:
        logger.error("risk_settings_restore_failed", error=str(exc))

    # Initialize redis
    try:
        await init_redis()
    except Exception as exc:
        logger.warning("redis_connection_failed_at_startup", error=str(exc))

    # Initialize Telegram Bot Command Menu if configured
    try:
        await telegram_service.initialize_commands_menu()
    except Exception as exc:
        logger.warning("telegram_commands_init_skipped", error=str(exc))

    # In dev mode, auto-start Telegram polling worker for real-time interaction
    polling_task = None
    if settings.environment == "dev" and telegram_service.client.is_configured:
        logger.info("starting_telegram_polling_in_dev_mode")
        polling_task = asyncio.create_task(telegram_service.start_polling(poll_interval=1.0))

    # Auto-start autonomous trading background worker
    try:
        await autonomous_worker.start()
    except Exception as exc:
        logger.warning("autonomous_worker_start_failed", error=str(exc))

    yield

    # Cleanup resources
    autonomous_worker.stop()
    if cleaner_task:
        cleaner_task.cancel()
    if polling_task:
        telegram_service.stop_polling()
        polling_task.cancel()
    await close_redis()
    logger.info("app_stopped")

app = FastAPI(
    title="Trading-Warning Platform API",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.environment != "pro" else None,
    redoc_url=None,
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.environment == "dev" else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(TradingWarningException)
async def custom_exception_handler(request: Request, exc: TradingWarningException):
    """Normalize domain exceptions into consistent API responses."""
    return JSONResponse(
        status_code=400,
        content={"error": exc.code, "message": exc.message}
    )

app.include_router(web_router)
app.include_router(auth_router)
app.include_router(market_router)
app.include_router(watchlist_router)
app.include_router(settings_router)
app.include_router(advisory_router)
app.include_router(plan_tracking_router)
app.include_router(scraper_router)
app.include_router(telegram_router)
app.include_router(reports_router)
app.include_router(execution_router)
app.include_router(security_router)
app.include_router(risk_router)
app.include_router(exchange_accounts_router)

@app.get("/health")
async def health_check():
    """System health check endpoint."""
    return {
        "status": "healthy",
        "service": "trading-warning",
        "environment": settings.environment,
    }
