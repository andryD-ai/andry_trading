"""Market Health Guard & Adaptive Circuit Breaker.
Monitors recent trade performance, consecutive stop losses, and adverse market conditions
to automatically pause new trade signals and protect portfolio capital.
"""
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional, Tuple
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import TrackedTradingPlan
from src.modules.settings.service import TradeSettingService

logger = get_logger("risk_circuit_breaker")


class MarketHealthCircuitBreaker:
    """Monitors live trade outcomes to trip protective pause when market condition turns adverse."""

    def __init__(self):
        self._is_manually_tripped = False
        self._tripped_at: Optional[datetime] = None
        self._tripped_until: Optional[datetime] = None
        self._trip_reason: Optional[str] = None
        self._manual_override_until: Optional[datetime] = None
        self._baseline_after: Optional[datetime] = None

    @property
    def is_currently_paused(self) -> bool:
        """Check if circuit breaker is currently in active cooldown pause."""
        if self._is_manually_tripped:
            return True

        if self._tripped_until:
            now = datetime.now(timezone.utc)
            if now < self._tripped_until:
                return True
            else:
                # Cooldown expired naturally -> advance baseline so old trades don't re-trip immediately
                self._baseline_after = self._tripped_until
                self._tripped_until = None
                self._trip_reason = None

        return False

    @property
    def is_paused(self) -> bool:
        """Alias for is_currently_paused."""
        return self.is_currently_paused

    def trip(self, reason: str, cooldown_hours: float = 4.0) -> None:
        """Manually or algorithmically trip the circuit breaker."""
        now = datetime.now(timezone.utc)
        self._tripped_at = now
        self._tripped_until = now + timedelta(hours=cooldown_hours)
        self._trip_reason = reason
        logger.warning(
            "circuit_breaker_tripped",
            reason=reason,
            cooldown_hours=cooldown_hours,
            resumes_at=self._tripped_until.isoformat(),
        )

    def reset(self) -> None:
        """Clear active circuit breaker pause and resume normal trading operations."""
        now = datetime.now(timezone.utc)
        self._is_manually_tripped = False
        self._tripped_at = None
        self._tripped_until = None
        self._trip_reason = None
        self._manual_override_until = now + timedelta(minutes=30)
        self._baseline_after = now
        logger.info("circuit_breaker_manually_reset_by_admin", baseline_after=now.isoformat())

    async def evaluate_market_health(self, session: AsyncSession) -> Dict[str, Any]:
        """
        Evaluate recent closed plans from database against risk thresholds.
        Returns detailed metrics and triggers circuit breaker if conditions are breached.
        """
        now = datetime.now(timezone.utc)
        one_day_ago = now - timedelta(hours=24)

        # Ensure natural cooldown expiry updates _baseline_after before querying/evaluating
        _ = self.is_currently_paused

        # 1. Query closed plans from database
        stmt = (
            select(TrackedTradingPlan)
            .where(TrackedTradingPlan.status.in_(["HIT_TP1", "HIT_TP2", "HIT_STOP_LOSS"]))
            .order_by(desc(TrackedTradingPlan.closed_at), desc(TrackedTradingPlan.updated_at))
            .limit(20)
        )
        if self._baseline_after is not None:
            stmt = (
                select(TrackedTradingPlan)
                .where(
                    TrackedTradingPlan.status.in_(["HIT_TP1", "HIT_TP2", "HIT_STOP_LOSS"]),
                    TrackedTradingPlan.closed_at > self._baseline_after,
                )
                .order_by(desc(TrackedTradingPlan.closed_at), desc(TrackedTradingPlan.updated_at))
                .limit(20)
            )
        result = await session.execute(stmt)
        closed_plans: List[TrackedTradingPlan] = result.scalars().all()
        if self._baseline_after is not None:
            closed_plans = [
                p for p in closed_plans
                if (p.closed_at or p.updated_at) and (p.closed_at or p.updated_at) > self._baseline_after
            ]

        # 2. Count consecutive stop losses from most recent closed plan
        consecutive_sl = 0
        for p in closed_plans:
            if p.status == "HIT_STOP_LOSS":
                consecutive_sl += 1
            else:
                break

        # 3. Count daily stop losses (within rolling 24h)
        daily_sl_count = sum(
            1 for p in closed_plans
            if p.status == "HIT_STOP_LOSS" and (p.closed_at and p.closed_at >= one_day_ago)
        )

        # 4. Calculate recent win rate (last 10 closed plans)
        recent_10 = closed_plans[:10]
        total_recent = len(recent_10)
        recent_wins = sum(1 for p in recent_10 if p.status in ["HIT_TP1", "HIT_TP2"])
        recent_winrate = round((recent_wins / total_recent) * 100.0, 1) if total_recent > 0 else 100.0

        # 5. Fetch thresholds from DB
        max_consecutive_sl = int(await TradeSettingService.get_setting(session, "CIRCUIT_BREAKER_MAX_CONSECUTIVE_SL", 3))
        max_daily_sl = int(await TradeSettingService.get_setting(session, "CIRCUIT_BREAKER_MAX_DAILY_SL_COUNT", 5))
        min_winrate = float(await TradeSettingService.get_setting(session, "CIRCUIT_BREAKER_MIN_WINRATE_PCT", 30.0))
        cooldown_hours = float(await TradeSettingService.get_setting(session, "CIRCUIT_BREAKER_COOLDOWN_HOURS", 4.0))

        # Check if currently under manual override grace period
        in_override_period = bool(self._manual_override_until and now < self._manual_override_until)

        # 6. Evaluate if circuit breaker should trip
        should_trip = False
        breach_reason = ""

        if not in_override_period:
            if consecutive_sl >= max_consecutive_sl:
                should_trip = True
                breach_reason = f"Đã chạm ngưỡng {consecutive_sl} lệnh Stop Loss liên tiếp (Ngưỡng tối đa: {max_consecutive_sl})"
            elif daily_sl_count >= max_daily_sl:
                should_trip = True
                breach_reason = f"Đã chạm {daily_sl_count} lệnh Stop Loss trong 24h (Ngưỡng tối đa: {max_daily_sl})"
            elif total_recent >= 5 and recent_winrate < min_winrate:
                should_trip = True
                breach_reason = f"Tỷ lệ thắng 10 lệnh gần nhất chỉ đạt {recent_winrate}% (Dưới ngưỡng an toàn: {min_winrate}%)"

            if should_trip and not self.is_currently_paused:
                self.trip(reason=breach_reason, cooldown_hours=cooldown_hours)
                from src.modules.risk.risk_state import persist_risk_state
                await persist_risk_state(session)

        remaining_cooldown_min = 0
        if self._tripped_until and now < self._tripped_until:
            remaining_cooldown_min = max(int((self._tripped_until - now).total_seconds() // 60), 1)

        return {
            "status": "PAUSED" if self.is_currently_paused else "HEALTHY",
            "is_paused": self.is_currently_paused,
            "consecutive_sl": consecutive_sl,
            "max_consecutive_sl": max_consecutive_sl,
            "daily_sl_count": daily_sl_count,
            "max_daily_sl": max_daily_sl,
            "recent_winrate_pct": recent_winrate,
            "min_winrate_pct": min_winrate,
            "sample_size": total_recent,
            "trip_reason": self._trip_reason,
            "remaining_cooldown_minutes": remaining_cooldown_min,
            "resumes_at": self._tripped_until.isoformat() if self._tripped_until else None,
        }

    async def can_issue_new_trade(self, session: AsyncSession) -> Tuple[bool, Optional[str]]:
        """
        Gatekeeper check before generating new trade recommendations or plans.
        Returns:
            (True, None) if market conditions are healthy.
            (False, reason) if circuit breaker is active.
        """
        health = await self.evaluate_market_health(session)
        if health["is_paused"]:
            reason = (
                f"🛡️ <b>CHẾ ĐỘ PHÒNG THỦ ĐANG KÍCH HOẠT (CIRCUIT BREAKER)</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"• Lý do: {health.get('trip_reason') or 'Thị trường quá xấu'}\n"
                f"• Chuỗi thua gần nhất: <b>{health['consecutive_sl']} SL liên tiếp</b> (24h qua: {health['daily_sl_count']} SL)\n"
                f"• Thời gian tạm ngưng còn lại: <b>{health['remaining_cooldown_minutes']} phút</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"<i>Hệ thống tự động tạm dừng mở lệnh mới để bảo vệ vốn. Gõ /cb reset nếu muốn mở lại ngay.</i>"
            )
            return False, reason
        return True, None


# Global singleton instance
circuit_breaker = MarketHealthCircuitBreaker()
