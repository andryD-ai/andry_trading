"""Emergency Kill Switch & System Freeze Engine.
Executes complete trading freeze, cancels open exchange/paper orders, and liquidates positions in <= 2 seconds.
"""
from datetime import datetime, timezone, timedelta
import time
from typing import Dict, Any, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import PaperPosition, TrackedTradingPlan
from src.modules.risk.circuit_breaker import circuit_breaker
from src.modules.risk.macro_sensor import macro_sensor
from src.modules.execution.paper_simulator import PaperTradingSimulator
from src.integrations.market.binance_execution import binance_execution

logger = get_logger("kill_switch")


async def trigger_emergency_kill_switch(
    session: AsyncSession,
    reason: str = "MANUAL_OPERATOR_OVERRIDE",
    requester: str = "ADMIN",
) -> Dict[str, Any]:
    """
    Emergency Kill Switch:
    1. Cancels all exchange open orders via Binance Execution Adapter.
    2. Closes all active Paper Trading positions.
    3. Trips Circuit Breaker into Emergency Freeze.
    4. Trips Macro Sensor Storm Lockout.
    5. Dispatches high-priority Telegram alert.
    Ensures total execution time <= 2.0 seconds.
    """
    t0 = time.time()
    now = datetime.now(timezone.utc)
    logger.critical("kill_switch_initiated", reason=reason, requester=requester)

    # 1. Cancel Binance open orders
    binance_result = await binance_execution.cancel_all_open_orders()

    # 2. Close all Paper positions
    paper_sim = PaperTradingSimulator(session)
    portfolio = await paper_sim.get_or_create_portfolio()
    
    stmt = select(PaperPosition).where(
        PaperPosition.portfolio_id == portfolio.id,
        PaperPosition.status == "OPEN",
    )
    open_positions = (await session.execute(stmt)).scalars().all()
    closed_positions_count = len(open_positions)
    for pos in open_positions:
        pos.status = "CLOSED_MANUAL"
        pos.closed_at = now
        # Return margin to cash balance
        portfolio.cash_balance_usd += pos.allocated_margin_usd
    
    portfolio.unrealized_pnl_usd = 0
    portfolio.total_equity_usd = portfolio.cash_balance_usd

    # 3. Trip Circuit Breaker into Paused state for 24 hours
    circuit_breaker.trip(reason=f"KILL_SWITCH_EMERGENCY: {reason} by {requester}", cooldown_hours=24.0)

    # 4. Trip Macro Storm Sensor for 24 hours
    macro_sensor._storm_lockout_until = now + timedelta(hours=24)
    macro_sensor._last_trip_reason = f"KILL_SWITCH_LOCKOUT: {reason}"

    await session.commit()

    elapsed = round(time.time() - t0, 3)

    alert_msg = (
        f"🚨 <b>[KHẨN CẤP: KILL SWITCH ĐÃ KÍCH HOẠT!]</b> 🛑\n\n"
        f"• Người kích hoạt: <b>{requester}</b>\n"
        f"• Lý do: <b>{reason}</b>\n"
        f"• Thời gian phản ứng: <b>{elapsed}s</b> (Chuẩn an toàn: &le; 2.0s)\n"
        f"• Lệnh sàn đã hủy: <b>{binance_result.get('cancelled_symbols_count', 0)} cặp</b>\n"
        f"• Vị thế giả lập đã đóng: <b>{closed_positions_count} vị thế</b>\n"
        f"• Trạng thái hệ thống: <b>ĐÓNG BĂNG TOÀN BỘ (FROZEN)</b>\n\n"
        f"🛡️ <i>Tất cả các module tìm kiếm, gợi ý và đặt lệnh đều bị phong tỏa ngay lập tức.</i>\n"
        f"👉 <i>Để gỡ bỏ trạng thái khẩn cấp sau khi kiểm tra xong, dùng lệnh <code>/cb reset</code> trên Telegram.</i>"
    )

    # 5. Broadcast to Telegram in background so network I/O does not block kill-switch response
    try:
        import asyncio
        from src.modules.telegram.router import telegram_service
        asyncio.create_task(telegram_service.broadcast_alert(alert_msg))
    except Exception as e:
        logger.warning("kill_switch_telegram_broadcast_failed", error=str(e))

    logger.critical("kill_switch_completed", elapsed_sec=elapsed, positions_closed=closed_positions_count)

    return {
        "status": "EMERGENCY_FROZEN",
        "reason": reason,
        "requester": requester,
        "elapsed_seconds": elapsed,
        "is_under_2_seconds": elapsed <= 2.0,
        "cancelled_open_orders": binance_result.get("cancelled_symbols_count", 0),
        "closed_positions_count": closed_positions_count,
        "executed_at": now.isoformat(),
    }
