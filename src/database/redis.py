"""Async Redis client wrapper and pool management."""
from typing import Optional
import redis.asyncio as aioredis
from src.core.config import settings
from src.core.logging import get_logger

logger = get_logger("redis")
_redis_client: Optional[aioredis.Redis] = None

async def init_redis() -> aioredis.Redis:
    """Initialize Redis async client."""
    global _redis_client
    if _redis_client is None:
        _redis_client = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
        )
        logger.info("redis_initialized", url=settings.redis_url)
    return _redis_client

async def close_redis() -> None:
    """Safely close Redis connection."""
    global _redis_client
    if _redis_client is not None:
        await _redis_client.close()
        _redis_client = None
        logger.info("redis_closed")

def get_redis() -> aioredis.Redis:
    """Retrieve initialized Redis client."""
    if _redis_client is None:
        raise RuntimeError("Redis client is not initialized. Call init_redis() first.")
    return _redis_client
