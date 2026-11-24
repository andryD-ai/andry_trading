"""FastAPI application entrypoint."""
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import structlog
from src.core.config import settings
from src.core.logging import setup_logging, get_logger
from src.core.exceptions import TradingWarningException
from src.database.redis import init_redis, close_redis
from src.modules.advisory.router import router as advisory_router

setup_logging(log_level=settings.log_level, json_logs=(settings.environment == "production"))
logger = get_logger("app")

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle events management."""
    logger.info("app_starting", env=settings.environment)
    # Initialize redis
    try:
        await init_redis()
    except Exception as exc:
        logger.warning("redis_connection_failed_at_startup", error=str(exc))
    yield
    # Cleanup resources
    await close_redis()
    logger.info("app_stopped")

app = FastAPI(
    title="Trading-Warning Platform API",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.environment != "production" else None,
    redoc_url=None,
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.environment == "development" else [],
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

app.include_router(advisory_router)

@app.get("/health")
async def health_check():
    """System health check endpoint."""
    return {
        "status": "healthy",
        "service": "trading-warning",
        "environment": settings.environment,
    }
