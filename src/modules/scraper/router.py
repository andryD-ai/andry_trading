"""API Router for multi-channel scraper (Macro, ETF, News, Meme signals) and retention management."""
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.session import get_db
from src.modules.scraper.service import ScraperService

router = APIRouter(prefix="/api/v1/scraper", tags=["Multi-Source Scraper & Data Retention"])


class PurgeRequest(BaseModel):
    max_days: Optional[int] = Field(None, example=3, description="Purge records older than N days (optional override)")


@router.get("/macro_and_etf")
async def get_macro_and_etf_news(
    category: Optional[str] = Query("ALL", description="ALL | MACRO_ECONOMIC | ETF_FLOW | CRYPTO_NEWS | ONCHAIN_FLOW"),
    impact: Optional[str] = Query("ALL", description="ALL | HIGH | MEDIUM | LOW"),
    only_high_value: bool = Query(False, description="Filter only high-value items"),
    date: Optional[str] = Query(None, description="Filter by published date YYYY-MM-DD (UTC+7)"),
    sort: str = Query("HOT", description="HOT | LATEST"),
    limit: int = Query(40, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Get scraped Macro economic calendar (ForexFactory), ETF flows, and mainstream news sorted by hotness."""
    service = ScraperService(session=db)
    await service.seed_demo_data_if_empty()
    articles = await service.get_macro_and_etf_news(
        category=category,
        impact_level=impact,
        only_high_value=only_high_value,
        date_str=date,
        sort_by=sort,
        limit=limit,
    )
    return {"articles": articles, "total": len(articles), "date": date}


@router.get("/upcoming_macro")
async def get_upcoming_macro_events(
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Get upcoming high-impact macro/ETF events and market forecast for investment planning."""
    service = ScraperService(session=db)
    await service.seed_demo_data_if_empty()
    return await service.get_upcoming_macro_and_forecast()


@router.get("/meme_signals")
async def get_meme_signals(
    network: Optional[str] = Query("ALL", description="ALL | SOLANA | BASE | ETHEREUM"),
    platform: Optional[str] = Query("ALL", description="Filter by platform e.g. Telegram, Reddit, 4chan, Twitter, Discord"),
    min_hype: int = Query(0, ge=0, le=100),
    only_with_ca: bool = Query(False, description="Filter only items with verified Contract Address"),
    limit: int = Query(40, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Get scraped DexScreener trending and social alpha meme signals with extracted CA."""
    service = ScraperService(session=db)
    await service.seed_demo_data_if_empty()
    signals = await service.get_meme_signals(
        network=network,
        platform=platform,
        min_hype=min_hype,
        only_with_ca=only_with_ca,
        limit=limit,
    )
    return {"signals": signals, "total": len(signals)}


@router.get("/community_directory")
async def get_community_alpha_directory(
    date: Optional[str] = Query(None, description="Filter signals by date YYYY-MM-DD (UTC+7)"),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Get active community alpha channels and top hot forum posts ranked by hotness and date."""
    service = ScraperService(session=db)
    await service.seed_demo_data_if_empty()
    res = await service.get_community_directory(date_str=date)
    return {
        "communities": res["communities"],
        "hot_posts": res["hot_posts"],
        "total": len(res["communities"]),
        "date": date,
    }


@router.get("/stats")
async def get_storage_and_retention_stats(
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Get database retention statistics and count of purgeable stale items."""
    service = ScraperService(session=db)
    await service.seed_demo_data_if_empty()
    return await service.get_retention_and_storage_stats()


@router.post("/trigger_ingest")
async def trigger_manual_ingest(
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Manually trigger scraping across all sources immediately."""
    service = ScraperService(session=db)
    res = await service.ingest_all_sources()
    return {"message": "Data ingestion completed successfully", "results": res}


@router.post("/purge_stale")
async def purge_stale_data(
    payload: Optional[PurgeRequest] = None,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Trigger data retention garbage collector to purge records older than N days (avoid DB junk)."""
    service = ScraperService(session=db)
    max_days = payload.max_days if payload else None
    res = await service.purge_expired_records(custom_max_days=max_days)
    return {
        "message": f"Dọn rác dữ liệu thành công! Đã xóa {res['total_purged']} bản ghi quá hạn",
        "details": res,
    }
