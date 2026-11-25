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
