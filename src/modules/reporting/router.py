"""REST API endpoints for Daily Trade Review and Performance Reports."""
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.session import get_db
from src.modules.reporting.service import daily_report_service

router = APIRouter(prefix="/api/v1/reports", tags=["Daily Trade Reports"])


@router.get("/daily", response_model=Dict[str, Any])
async def get_daily_trade_report(
    date: Optional[str] = Query(None, description="Date in YYYY-MM-DD format. Defaults to yesterday."),
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieve or dynamically evaluate trading performance report for a specific date (1 day post-trade).
    Evaluates profit vs loss, win rate, net PnL, and AI critique.
    """
    if not date:
        # Default to yesterday
        yesterday = datetime.now(timezone.utc) - timedelta(days=1)
        date = yesterday.strftime("%Y-%m-%d")

    # Validate date format
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Expected YYYY-MM-DD.")

    report = await daily_report_service.get_report_by_date(db, date)
    return report


@router.post("/daily/generate", response_model=Dict[str, Any])
async def generate_daily_trade_report(
    date: str = Query(..., description="Target date in YYYY-MM-DD format to force evaluate and generate."),
    db: AsyncSession = Depends(get_db),
):
    """
    Force evaluate or regenerate the daily performance report for a given date.
    """
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Expected YYYY-MM-DD.")

    report = await daily_report_service.generate_daily_report(db, date)
    return report


@router.get("/dates", response_model=List[str])
async def get_available_report_dates(db: AsyncSession = Depends(get_db)):
    """
    Get a list of dates that have trading records or daily reports available for searching.
    """
    dates = await daily_report_service.list_available_dates(db)
    return dates
