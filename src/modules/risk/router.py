"""REST API endpoints for Risk Management, Circuit Breaker, Macro Sensor, and Kill Switch."""
from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.session import get_db
from src.modules.risk.circuit_breaker import circuit_breaker
from src.modules.risk.macro_sensor import macro_sensor
from src.modules.risk.kill_switch import trigger_emergency_kill_switch

router = APIRouter(prefix="/api/v1/risk", tags=["Risk & Protection Engine"])


@router.get("/status", response_model=Dict[str, Any])
async def get_risk_status(
    db: AsyncSession = Depends(get_db),
):
    """
    Get unified risk and protective status:
    - Circuit Breaker (Consecutive SLs, win rate health, cooldown)
    - Macro Volatility Storm Sensor (BTC 1h drop %, Forex Calendar lockout)
    """
    from src.modules.risk.risk_state import kill_switch_state

    health = await circuit_breaker.evaluate_market_health(db)
    macro_status = await macro_sensor.check_macro_market_condition(db)

    is_overall_paused = (
        health.get("is_paused", False)
        or macro_status.get("is_storm_active", False)
        or bool(kill_switch_state.get("active"))
    )
    return {
        "is_trading_paused": is_overall_paused,
        "kill_switch": dict(kill_switch_state),
        "circuit_breaker": health,
        "macro_storm_sensor": macro_status,
    }


@router.post("/reset", response_model=Dict[str, Any])
async def reset_risk_locks(
    target: str = Query("ALL", description="Target lock to reset: CB, MACRO, or ALL"),
    db: AsyncSession = Depends(get_db),
):
    """
    Reset protective locks and restore normal trading operation.
    """
    from src.modules.risk.risk_state import clear_locks

    target = target.upper()
    targets = {"CB": ["CB"], "MACRO": ["MACRO"], "KILL": ["KILL"]}.get(target, ["CB", "MACRO", "KILL"])
    await clear_locks(db, targets)

    return {
        "status": "RESET_SUCCESS",
        "target": target,
        "message": f"Successfully cleared protective locks for {target}.",
    }


@router.post("/kill-switch", response_model=Dict[str, Any])
async def activate_kill_switch(
    reason: str = Query("EMERGENCY_DASHBOARD_TRIGGER", description="Reason for activating Kill Switch"),
    requester: str = Query("OPERATOR", description="Operator identity or username"),
    db: AsyncSession = Depends(get_db),
):
    """
    🚨 EMERGENCY KILL SWITCH:
    Cancels all open exchange orders, liquidates open paper positions, and freezes trading in <= 2 seconds.
    """
    result = await trigger_emergency_kill_switch(
        session=db,
        reason=reason,
        requester=requester,
    )
    return result
