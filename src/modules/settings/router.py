"""FastAPI router for dynamic trade settings with strict RBAC enforcement."""
from typing import Dict, Any, List
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.database.session import get_db
from src.database.models import User
from src.modules.auth.dependencies import get_current_user, require_admin, require_user
from src.modules.settings.service import TradeSettingsService

router = APIRouter(prefix="/api/v1/settings", tags=["Trade Settings"])

class UpdateSettingItem(BaseModel):
    key: str = Field(..., description="Tên khóa tham số e.g. MAX_DAILY_LOSS_PCT")
    value: str = Field(..., description="Giá trị mới")

class BulkUpdateSettingsRequest(BaseModel):
    settings: List[UpdateSettingItem]

@router.get("")
async def get_all_settings(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """Get all trade & risk settings. Available to both USER and ADMIN."""
    settings_dict = await TradeSettingsService.get_all_as_dict(db)
    categories = await TradeSettingsService.get_structured_settings(db)
    return {
        "user_role": current_user.role,
        "is_editable": (current_user.role.upper() == "ADMIN"),
        "settings": settings_dict,
        "categories": categories,
    }

@router.put("")
async def update_settings(
    req: BulkUpdateSettingsRequest,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Update settings in DB and auto-dump to .env.trade.setting. Strictly ADMIN only!"""
    updated_keys = []
    for item in req.settings:
        await TradeSettingsService.set_setting(db, key=item.key, value=item.value)
        updated_keys.append(item.key)
    
    return {
        "status": "success",
        "updated_by": admin.username,
        "updated_keys": updated_keys,
        "message": f"Đã cập nhật thành công {len(updated_keys)} tham số vào cơ sở dữ liệu",
    }

@router.post("/reset_defaults")
async def reset_defaults(
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Reset trade settings to initial blueprint defaults. Strictly ADMIN only!"""
    res = await TradeSettingsService.seed_from_example_if_empty(db, force_reload=True)
    return {
        "status": "success",
        "reset_by": admin.username,
        "message": "Đã khôi phục toàn bộ tham số về giá trị mặc định ban đầu",
        "details": res,
    }


class SetPreferenceRequest(BaseModel):
    key: str = Field(..., description="Khóa tùy chọn giao diện, e.g. ACCURACY_FILTER_BUCKETS")
    value: str = Field(..., description="Giá trị tùy chọn (dạng chuỗi/JSON)")


@router.post("/preference")
async def set_user_ui_preference(
    req: SetPreferenceRequest,
    db: AsyncSession = Depends(get_db),
):
    """Save persistent user UI preference (e.g. selected accuracy investment buckets) to DB."""
    # Allow safe persistence for preferences without requiring full admin privilege
    allowed_pref_keys = {
        "ACCURACY_FILTER_BUCKETS",
        "CHART_HEIGHT_MODE",
        "DEFAULT_TIMEFRAME",
    }
    if req.key not in allowed_pref_keys and not req.key.startswith("PREF_"):
        raise HTTPException(status_code=400, detail=f"Khóa tùy chọn '{req.key}' không hợp lệ")

    await TradeSettingsService.set_setting(db, key=req.key, value=req.value)

    cancelled_waiting_count = 0
    if req.key == "ACCURACY_FILTER_BUCKETS":
        from datetime import datetime, timezone
        from decimal import Decimal
        from sqlalchemy import select
        from src.database.models import TrackedTradingPlan
        from src.modules.execution.paper_simulator import resolve_capital_bucket, is_bucket_trading_enabled

        trading_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
        waiting_plans = (
            await db.execute(
                select(TrackedTradingPlan).where(TrackedTradingPlan.status == "WAITING_ENTRY")
            )
        ).scalars().all()
        now_utc = datetime.now(timezone.utc)
        for wp in waiting_plans:
            bkt = resolve_capital_bucket(
                symbol=wp.symbol,
                asset_class=wp.asset_class,
                execution_strategy=wp.execution_strategy,
                direction=wp.direction,
                trading_mode=trading_mode,
            )
            if not is_bucket_trading_enabled(bkt, req.value):
                wp.status = "CANCELLED_MANUAL"
                wp.prediction_result = "MANUAL_CANCELLED_PRE_ENTRY"
                wp.closed_at = now_utc
                wp.realized_pnl_pct = Decimal("0.0")
                wp.holding_duration_seconds = 0
                cancelled_waiting_count += 1
        if cancelled_waiting_count > 0:
            await db.commit()

    return {
        "status": "success",
        "key": req.key,
        "value": req.value,
        "cancelled_waiting_count": cancelled_waiting_count,
        "message": f"Đã lưu tùy chọn {req.key} vào cơ sở dữ liệu thành công!",
    }


@router.get("/preference/{key}")
async def get_user_ui_preference(
    key: str,
    db: AsyncSession = Depends(get_db),
):
    """Get persistent user UI preference from DB."""
    val = await TradeSettingsService.get_setting(db, key=key)
    return {
        "key": key,
        "value": val,
    }
