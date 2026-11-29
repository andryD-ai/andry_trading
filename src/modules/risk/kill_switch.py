"""Emergency Kill Switch & System Freeze Engine.

1. Freeze: persistent kill-switch lock + 24h circuit breaker + 24h storm lockout (blocks every entry path).
2. Cancel every WAITING_ENTRY plan so no pending order can fill after the freeze.
3. Close every open paper position at its last known price, booking realized PnL (losses are not erased).
4. Live exchange (CANARY / FULL_LIVE only): cancel all open orders, then MARKET-sell spot balances
   except stablecoins and KILL_SWITCH_PROTECTED_ASSETS (operator long-term holdings).
5. Telegram alert.
"""
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import PaperPosition, TrackedTradingPlan
from src.modules.execution.paper_simulator import PaperTradingSimulator
from src.modules.risk.circuit_breaker import circuit_breaker
from src.modules.risk.macro_sensor import macro_sensor
from src.modules.risk.risk_state import activate_kill_switch_lock, persist_risk_state
from src.modules.settings.service import TradeSettingsService

logger = get_logger("kill_switch")

LIVE_EXECUTION_MODES = {"CANARY", "FULL_LIVE"}


def protected_assets_from_settings() -> List[str]:
    raw = TradeSettingsService.get_cached_str("KILL_SWITCH_PROTECTED_ASSETS", "")
    return sorted({a.strip().upper() for a in raw.replace(";", ",").split(",") if a.strip()})


async def trigger_emergency_kill_switch(
    session: AsyncSession,
    reason: str = "MANUAL_OPERATOR_OVERRIDE",
    requester: str = "ADMIN",
    portfolio_name: str = "DEFAULT_PAPER",
    execution_adapter: Optional[Any] = None,
) -> Dict[str, Any]:
    t0 = time.time()
    now = datetime.now(timezone.utc)
    logger.critical("kill_switch_initiated", reason=reason, requester=requester)

    # 1. Freeze first so nothing new can open while we unwind
    circuit_breaker.trip(reason=f"KILL_SWITCH_EMERGENCY: {reason} by {requester}", cooldown_hours=24.0)
    macro_sensor._storm_lockout_until = now + timedelta(hours=24)
    macro_sensor._last_trip_reason = f"KILL_SWITCH_LOCKOUT: {reason}"
    await activate_kill_switch_lock(f"{reason} by {requester}", session)

    # 2. Pull every resting entry order, then cancel every pending plan
    from src.modules.execution.backend import get_execution_backend
    cancelled_entry_orders = await get_execution_backend(session, portfolio_name).cancel_all_entry_orders(f"KILL_SWITCH:{reason}")
    waiting = (
        await session.execute(select(TrackedTradingPlan).where(TrackedTradingPlan.status == "WAITING_ENTRY"))
    ).scalars().all()
    for wp in waiting:
        wp.status = "CANCELLED_MANUAL"
        wp.prediction_result = "KILL_SWITCH_CANCELLED"
        wp.closed_at = now
        wp.holding_duration_seconds = 0
    await session.commit()

    # 3. Close active plans + open paper positions at last price, booking realized PnL
    sim = PaperTradingSimulator(session, portfolio_name=portfolio_name)
    portfolio = await sim.get_or_create_portfolio()
    open_positions = (
        await session.execute(
            select(PaperPosition).where(PaperPosition.portfolio_id == portfolio.id, PaperPosition.status == "OPEN")
        )
    ).scalars().all()

    from src.modules.plan_tracking.service import PlanTrackingService

    plan_service = PlanTrackingService(session=session, portfolio_name=portfolio_name)
    closed_positions_count = 0
    kill_realized_pnl = 0.0
    for pos in open_positions:
        exit_price = float(pos.current_price or pos.entry_price)
        try:
            if pos.plan_id is not None:
                await plan_service.manual_close_plan(pos.plan_id, exit_price=exit_price, reason="KILL_SWITCH")
                await session.refresh(pos)
                if pos.status == "OPEN":
                    await sim.close_open_position(pos, exit_price, reason="KILL_SWITCH", portfolio=portfolio)
            else:
                await sim.close_open_position(pos, exit_price, reason="KILL_SWITCH", portfolio=portfolio)
            closed_positions_count += 1
            kill_realized_pnl += float(pos.realized_pnl_usd or 0.0)
        except Exception as exc:
            logger.error("kill_switch_position_close_failed", position_id=pos.id, symbol=pos.symbol, error=str(exc))

    # Active plans without a paper position (should not exist, but never leave them running)
    orphan_active = (
        await session.execute(select(TrackedTradingPlan).where(TrackedTradingPlan.status.in_(["ACTIVE", "TP1_PARTIAL"])))
    ).scalars().all()
    for ap in orphan_active:
        try:
            await plan_service.manual_close_plan(
                ap.id, exit_price=float(ap.entry_executed_price or ap.initial_price), reason="KILL_SWITCH"
            )
        except Exception as exc:
            logger.error("kill_switch_plan_close_failed", plan_id=ap.id, error=str(exc))

    # 4. Live exchange actions only when trading live
    exec_mode = TradeSettingsService.get_cached_str("DEFAULT_EXECUTION_MODE", "DRY_RUN").upper()
    protected = protected_assets_from_settings()
    exchange_result: Dict[str, Any] = {"cancelled_symbols_count": 0}
    liquidation: Dict[str, Any] = {"sold": [], "skipped": [], "failed": [], "executed": False}
    if exec_mode in LIVE_EXECUTION_MODES:
        if execution_adapter is not None:
            # Injected adapter (tests / legacy Binance adapter)
            exchange_result = await execution_adapter.cancel_all_open_orders()
            liquidation = await execution_adapter.liquidate_spot_balances(protected_assets=protected)
        else:
            # Every live-enabled Bybit / OKX account: cancel all orders, sell everything except protected / stables
            from src.database.models import ExchangeAccount
            from src.modules.execution.live_backend import SUPPORTED_LIVE_EXCHANGES, build_client, liquidate_live_account

            accounts = (await session.execute(
                select(ExchangeAccount).where(ExchangeAccount.is_live_execution_enabled.is_(True))
            )).scalars().all()
            for acct in accounts:
                if (acct.exchange_name or "").upper() not in SUPPORTED_LIVE_EXCHANGES:
                    continue
                try:
                    res = await liquidate_live_account(build_client(acct), protected)
                except Exception as exc:
                    res = {"sold": [], "skipped": [], "failed": [{"asset": acct.account_group, "error": str(exc)[:200]}]}
                for k in ("sold", "skipped", "failed"):
                    liquidation[k].extend(res.get(k, []))
                exchange_result["cancelled_symbols_count"] = exchange_result.get("cancelled_symbols_count", 0) + 1
        liquidation["executed"] = True

    await persist_risk_state(session)
    elapsed = round(time.time() - t0, 3)

    sold_txt = ", ".join(f"{s['asset']}" for s in liquidation.get("sold", [])) or "không có"
    failed_txt = ", ".join(f"{f['asset']}" for f in liquidation.get("failed", [])) or "không có"
    alert_msg = (
        f"🚨 <b>[KHẨN CẤP: KILL SWITCH ĐÃ KÍCH HOẠT!]</b> 🛑\n\n"
        f"• Người kích hoạt: <b>{requester}</b>\n"
        f"• Lý do: <b>{reason}</b>\n"
        f"• Thời gian phản ứng: <b>{elapsed}s</b>\n"
        f"• Lệnh chờ đã hủy: <b>{len(waiting)} kế hoạch</b>\n"
        f"• Vị thế giả lập đã đóng: <b>{closed_positions_count}</b> (PnL chốt: <b>${kill_realized_pnl:,.2f}</b>)\n"
        f"• Chế độ thực thi: <b>{exec_mode}</b>"
        + (
            f"\n• Sàn: hủy lệnh {exchange_result.get('cancelled_symbols_count', 0)} cặp | Đã bán: {sold_txt} | "
            f"Lỗi bán: {failed_txt} | Giữ nguyên (bảo vệ): {', '.join(protected) or 'không có'}"
            if liquidation.get("executed") else "\n• Sàn: DRY_RUN, không gửi lệnh thật"
        )
        + "\n• Trạng thái: <b>ĐÓNG BĂNG TOÀN BỘ (FROZEN) cho tới khi gỡ thủ công</b>\n\n"
        f"👉 <i>Gỡ trạng thái khẩn cấp sau khi kiểm tra: <code>/cb reset</code> trên Telegram.</i>"
    )
    try:
        import asyncio
        from src.modules.telegram.router import telegram_service
        asyncio.create_task(telegram_service.broadcast_alert(alert_msg))
    except Exception as e:
        logger.warning("kill_switch_telegram_broadcast_failed", error=str(e))

    logger.critical(
        "kill_switch_completed",
        elapsed_sec=elapsed,
        positions_closed=closed_positions_count,
        waiting_cancelled=len(waiting),
        live_liquidation=liquidation.get("executed"),
    )

    return {
        "status": "EMERGENCY_FROZEN",
        "reason": reason,
        "requester": requester,
        "elapsed_seconds": elapsed,
        "is_under_2_seconds": elapsed <= 2.0,
        "execution_mode": exec_mode,
        "cancelled_open_orders": exchange_result.get("cancelled_symbols_count", 0),
        "cancelled_waiting_plans": len(waiting),
        "cancelled_entry_orders": cancelled_entry_orders,
        "closed_positions_count": closed_positions_count,
        "realized_pnl_usd": round(kill_realized_pnl, 4),
        "live_liquidation": liquidation,
        "protected_assets": protected,
        "executed_at": now.isoformat(),
    }
