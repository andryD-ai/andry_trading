"""API Router for tracking system plans, checking PnL, duration, and accuracy metrics."""
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.session import get_db
from src.modules.auth.dependencies import require_user
from src.modules.plan_tracking.service import PlanTrackingService

router = APIRouter(
    prefix="/api/v1/plan_tracking",
    tags=["Plan Tracking & Accuracy"],
    dependencies=[Depends(require_user)],
)


class CreatePlanRequest(BaseModel):
    symbol: str = Field(..., example="BTC/USDT")
    title: str = Field(..., example="Kế hoạch lướt sóng BTC")
    initial_price: float = Field(..., example=68000.0)
    entry_low: float = Field(..., example=67500.0)
    entry_high: float = Field(..., example=68200.0)
    take_profit_1: float = Field(..., example=70500.0)
    stop_loss: float = Field(..., example=66500.0)
    invalidation_price: float = Field(..., example=67000.0)
    take_profit_2: Optional[float] = Field(None, example=72000.0)
    direction: str = Field("BULLISH", example="BULLISH")
    timeframe: str = Field("1h", example="1h")
    expires_in_hours: float = Field(24.0, example=24.0, description="Plan expiration validity window in hours")
    risk_reward_ratio: float = Field(2.0, example=2.2)
    thesis: Optional[str] = Field(None, example="Breakout mô hình tích lũy")
    technical_reason: Optional[str] = Field(None, example="RSI bật nẩy từ vùng 48, EMA20 vượt EMA50")
    sentiment_reason: Optional[str] = Field(None, example="Chỉ số Tham lam đạt 62, Orderbook phe mua áp đảo")
    news_catalyst_reason: Optional[str] = Field(None, example="Dòng tiền ETF vào ròng 250 triệu USD")
    news_sources_cited: Optional[str] = Field(None, example="CoinDesk, Bloomberg")


class PriceEvaluationRequest(BaseModel):
    symbol: str = Field(..., example="BTC/USDT")
    current_price: float = Field(..., example=69850.0)


@router.get("/plans")
async def get_tracked_plans(
    symbol: Optional[str] = Query(None, description="Filter by symbol, e.g. BTC/USDT"),
    status: Optional[str] = Query("ALL", description="Filter: ALL, ACTIVE, WIN, LOSS, EXPIRED, WAITING_ENTRY"),
    date_from: Optional[str] = Query(None, description="Start date YYYY-MM-DD (UTC+7)"),
    date_to: Optional[str] = Query(None, description="End date YYYY-MM-DD (UTC+7)"),
    search: Optional[str] = Query(None, description="Search keyword for symbol, plan_code, or model/strategy"),
    limit: int = Query(1000, ge=0, le=5000, description="Max plans to return (0 = all)"),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Get list of tracked plans with execution status, PnL, expiration countdown, and holding duration."""
    service = PlanTrackingService(session=db)
    plans = await service.get_all_plans(
        symbol=symbol,
        status_filter=status,
        limit=limit,
        date_from=date_from,
        date_to=date_to,
        search=search,
    )
    return {
        "plans": plans,
        "total": len(plans),
        "date_from": date_from,
        "date_to": date_to,
    }


@router.get("/accuracy_report")
async def get_accuracy_report(
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Get overall accuracy report: win rate, activation rate, PnL, and average holding time."""
    service = PlanTrackingService(session=db)
    report = await service.get_accuracy_report()
    return report


@router.post("/create")
async def create_tracked_plan(
    payload: CreatePlanRequest,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Register a new predicted plan with expiration deadline for continuous tracking."""
    service = PlanTrackingService(session=db)
    plan = await service.create_plan(
        symbol=payload.symbol,
        title=payload.title,
        initial_price=payload.initial_price,
        entry_low=payload.entry_low,
        entry_high=payload.entry_high,
        take_profit_1=payload.take_profit_1,
        stop_loss=payload.stop_loss,
        invalidation_price=payload.invalidation_price,
        take_profit_2=payload.take_profit_2,
        direction=payload.direction,
        timeframe=payload.timeframe,
        expires_in_hours=payload.expires_in_hours,
        risk_reward_ratio=payload.risk_reward_ratio,
        thesis=payload.thesis,
        technical_reason=payload.technical_reason,
        sentiment_reason=payload.sentiment_reason,
        news_catalyst_reason=payload.news_catalyst_reason,
        news_sources_cited=payload.news_sources_cited,
    )
    return {
        "message": "Plan registered for live tracking successfully",
        "plan_code": plan.plan_code,
        "expires_at": plan.expires_at.isoformat(),
        "status": plan.status,
    }


@router.post("/evaluate")
async def evaluate_plans_endpoint(
    payload: PriceEvaluationRequest,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Manually or worker-triggered evaluation of plans against current market price."""
    service = PlanTrackingService(session=db)
    updated = await service.update_plans_with_market_price(
        symbol=payload.symbol,
        current_price=payload.current_price,
    )
    return {
        "symbol": payload.symbol,
        "evaluated_price": payload.current_price,
        "updated_plans_count": len(updated),
        "updated_plan_codes": [p.plan_code for p in updated],
    }


class ManualClosePlanRequest(BaseModel):
    plan_id: int = Field(..., description="ID của kế hoạch cần cắt lệnh")
    exit_price: Optional[float] = Field(None, description="Giá thoát lệnh tùy chọn (mặc định lấy giá thị trường)")
    reason: Optional[str] = Field("MANUAL_CLOSE", description="Lý do cắt lệnh")


@router.post("/close_plan")
async def manual_close_plan_endpoint(
    payload: ManualClosePlanRequest,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Manually close an active plan position or cancel a pending plan order directly."""
    service = PlanTrackingService(session=db)
    try:
        res = await service.manual_close_plan(
            plan_id=payload.plan_id,
            exit_price=payload.exit_price,
            reason=payload.reason or "MANUAL_CLOSE",
        )
        return res
    except ValueError as val_err:
        raise HTTPException(status_code=404, detail=str(val_err))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi khi cắt lệnh: {exc}")
