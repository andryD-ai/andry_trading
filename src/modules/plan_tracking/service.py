"""Service for tracking advisory plans, checking activation, expiration, PnL and prediction accuracy."""
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import uuid
from typing import Dict, Any, List, Optional
import httpx
from sqlalchemy import select, update, desc, func
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import TrackedTradingPlan
from src.modules.execution.paper_simulator import PaperTradingSimulator

logger = get_logger("plan_tracking_service")


class PlanTrackingService:
    """Manages the lifecycle of predicted plans: activation, expiration, PnL, and accuracy."""

    def __init__(self, session: Optional[AsyncSession] = None):
        self._session = session

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("Database session not bound to PlanTrackingService")
        return self._session

    async def create_plan(
        self,
        symbol: str,
        title: str,
        initial_price: float,
        entry_low: float,
        entry_high: float,
        take_profit_1: float,
        stop_loss: float,
        invalidation_price: float,
        take_profit_2: Optional[float] = None,
        direction: str = "BULLISH",
        timeframe: str = "1h",
        expires_in_hours: float = 24.0,
        risk_reward_ratio: float = 2.0,
        thesis: Optional[str] = None,
        technical_reason: Optional[str] = None,
        sentiment_reason: Optional[str] = None,
        news_catalyst_reason: Optional[str] = None,
        news_sources_cited: Optional[str] = None,
        asset_class: str = "MAINSTREAM_ALTCOIN",
        execution_strategy: str = "SWING_TRADE",
        allocation_pct: Optional[float] = 5.0,
        take_profit_3: Optional[float] = None,
        onchain_flow_context: Optional[str] = None,
        etf_macro_context: Optional[str] = None,
        meme_hype_context: Optional[str] = None,
        update_if_open: bool = True,
    ) -> TrackedTradingPlan:
        """Register a newly generated plan into the tracking database, or update in-place if an open plan already exists."""
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(hours=expires_in_hours)

        if update_if_open:
            stmt_open = (
                select(TrackedTradingPlan)
                .where(
                    TrackedTradingPlan.symbol == symbol,
                    TrackedTradingPlan.status.in_(["WAITING_ENTRY", "ACTIVE"]),
                )
                .order_by(desc(TrackedTradingPlan.created_at))
            )
            existing = (await self.session.execute(stmt_open)).scalars().first()
            if existing:
                if existing.status == "WAITING_ENTRY":
                    existing.title = title
                    existing.direction = direction.upper()
                    existing.timeframe = timeframe
                    existing.initial_price = Decimal(str(round(initial_price, 8)))
                    existing.entry_low = Decimal(str(round(entry_low, 8)))
                    existing.entry_high = Decimal(str(round(entry_high, 8)))
                    existing.take_profit_1 = Decimal(str(round(take_profit_1, 8)))
                    existing.take_profit_2 = Decimal(str(round(take_profit_2, 8))) if take_profit_2 else None
                    existing.take_profit_3 = Decimal(str(round(take_profit_3, 8))) if take_profit_3 else None
                    existing.stop_loss = Decimal(str(round(stop_loss, 8)))
                    existing.invalidation_price = Decimal(str(round(invalidation_price, 8)))
                    existing.risk_reward_ratio = Decimal(str(round(risk_reward_ratio, 2)))
                    existing.asset_class = asset_class
                    existing.execution_strategy = execution_strategy
                    existing.allocation_pct = Decimal(str(round(allocation_pct, 2))) if allocation_pct else Decimal("5.0")
                    existing.thesis = thesis or existing.thesis
                    existing.technical_reason = technical_reason or existing.technical_reason
                    existing.sentiment_reason = sentiment_reason or existing.sentiment_reason
                    existing.news_catalyst_reason = news_catalyst_reason or existing.news_catalyst_reason
                    existing.news_sources_cited = news_sources_cited or existing.news_sources_cited
                    existing.onchain_flow_context = onchain_flow_context or existing.onchain_flow_context
                    existing.etf_macro_context = etf_macro_context or existing.etf_macro_context
                    existing.meme_hype_context = meme_hype_context or existing.meme_hype_context
                    existing.expires_at = expires_at
                    await self.session.commit()
                    await self.session.refresh(existing)
                    logger.info("trading_plan_updated_in_place", plan_code=existing.plan_code, symbol=symbol)
                    return existing
                else:
                    # ACTIVE plan currently running: skip creating duplicate, keep position
                    logger.info("trading_plan_already_active_skipped", plan_code=existing.plan_code, symbol=symbol)
                    return existing

        clean_prefix = symbol.replace("/", "").replace("$", "")[:4].upper()
        plan_code = f"PLAN-{clean_prefix}-{int(now.timestamp())}-{uuid.uuid4().hex[:4].upper()}"

        plan = TrackedTradingPlan(
            plan_code=plan_code,
            symbol=symbol,
            title=title,
            direction=direction.upper(),
            timeframe=timeframe,
            initial_price=Decimal(str(round(initial_price, 8))),
            entry_low=Decimal(str(round(entry_low, 8))),
            entry_high=Decimal(str(round(entry_high, 8))),
            take_profit_1=Decimal(str(round(take_profit_1, 8))),
            take_profit_2=Decimal(str(round(take_profit_2, 8))) if take_profit_2 else None,
            take_profit_3=Decimal(str(round(take_profit_3, 8))) if take_profit_3 else None,
            stop_loss=Decimal(str(round(stop_loss, 8))),
            invalidation_price=Decimal(str(round(invalidation_price, 8))),
            risk_reward_ratio=Decimal(str(round(risk_reward_ratio, 2))),
            asset_class=asset_class,
            execution_strategy=execution_strategy,
            allocation_pct=Decimal(str(round(allocation_pct, 2))) if allocation_pct else Decimal("5.0"),
            onchain_flow_context=onchain_flow_context,
            etf_macro_context=etf_macro_context,
            meme_hype_context=meme_hype_context,
            expires_at=expires_at,
            status="WAITING_ENTRY",
            prediction_result="PENDING",
            realized_pnl_pct=Decimal("0.0"),
            holding_duration_seconds=0,
            thesis=thesis or "Kịch bản phân tích kỹ thuật và định lượng tự động",
            technical_reason=technical_reason,
            sentiment_reason=sentiment_reason,
            news_catalyst_reason=news_catalyst_reason,
            news_sources_cited=news_sources_cited,
        )
        self.session.add(plan)
        await self.session.commit()
        await self.session.refresh(plan)
        logger.info("trading_plan_created", plan_code=plan.plan_code, symbol=symbol, expires_at=expires_at.isoformat())
        return plan

    async def update_plans_with_market_price(self, symbol: str, current_price: float) -> List[TrackedTradingPlan]:
        """Evaluate all active/waiting plans against current price to update status, expiration, and PnL."""
        now = datetime.now(timezone.utc)
        curr_dec = Decimal(str(round(current_price, 8)))

        # Fetch open plans for this symbol
        stmt = select(TrackedTradingPlan).where(
            TrackedTradingPlan.symbol == symbol,
            TrackedTradingPlan.status.in_(["WAITING_ENTRY", "ACTIVE"])
        )
        result = await self.session.execute(stmt)
        plans = result.scalars().all()
        updated = []

        for p in plans:
            # Case 1: Waiting Entry - check if expired
            if p.status == "WAITING_ENTRY":
                if now >= p.expires_at:
                    p.status = "EXPIRED"
                    p.prediction_result = "NOT_TRIGGERED_EXPIRED"
                    p.closed_at = now
                    p.realized_pnl_pct = Decimal("0.0")
                    p.holding_duration_seconds = 0
                    logger.info("plan_expired_untriggered", plan_code=p.plan_code)
                    updated.append(p)
                    continue

                # Check if invalidated before even entering
                if p.direction == "BULLISH" and p.invalidation_price and curr_dec <= p.invalidation_price:
                    p.status = "INVALIDATED"
                    p.prediction_result = "PRE_ENTRY_INVALIDATED"
                    p.closed_at = now
                    p.realized_pnl_pct = Decimal("0.0")
                    p.holding_duration_seconds = 0
                    logger.info("plan_invalidated_pre_entry", plan_code=p.plan_code)
                    updated.append(p)
                    continue
                elif p.direction == "BEARISH" and p.invalidation_price and curr_dec >= p.invalidation_price:
                    p.status = "INVALIDATED"
                    p.prediction_result = "PRE_ENTRY_INVALIDATED"
                    p.closed_at = now
                    p.realized_pnl_pct = Decimal("0.0")
                    p.holding_duration_seconds = 0
                    logger.info("plan_invalidated_pre_entry_bearish", plan_code=p.plan_code)
                    updated.append(p)
                    continue

                # Check if triggered into Entry Zone
                is_triggered = False
                if p.entry_low <= curr_dec <= p.entry_high:
                    is_triggered = True
                elif p.direction == "BULLISH" and curr_dec <= p.entry_high and curr_dec >= p.entry_low * Decimal("0.99"):
                    is_triggered = True
                elif p.direction == "BEARISH" and curr_dec >= p.entry_low and curr_dec <= p.entry_high * Decimal("1.01"):
                    is_triggered = True

                if is_triggered:
                    p.status = "ACTIVE"
                    p.activated_at = now
                    p.entry_executed_price = curr_dec
                    logger.info("plan_activated_into_entry", plan_code=p.plan_code, price=float(curr_dec), direction=p.direction)
                    try:
                        sim = PaperTradingSimulator(self.session)
                        await sim.execute_plan_entry(p, float(curr_dec))
                    except Exception as sim_err:
                        logger.warning("paper_simulator_entry_failed", error=str(sim_err), plan_code=p.plan_code)
                    updated.append(p)

            # Case 2: Active Plan - evaluate TP, SL, or current floating PnL
            elif p.status == "ACTIVE":
                entry_p = p.entry_executed_price or ((p.entry_low + p.entry_high) / Decimal("2"))
                duration_sec = int((now - (p.activated_at or now)).total_seconds())
                p.holding_duration_seconds = max(duration_sec, 60)

                closed_reason = None
                exit_price_val = None

                if p.direction == "BULLISH":
                    # Check TP2 Hit
                    if p.take_profit_2 and curr_dec >= p.take_profit_2:
                        p.status = "HIT_TP2"
                        p.prediction_result = "ACCURATE_WIN"
                        p.closed_at = now
                        p.realized_pnl_pct = ((p.take_profit_2 - entry_p) / entry_p) * Decimal("100")
                        closed_reason = "HIT_TP2"
                        exit_price_val = float(p.take_profit_2)
                        logger.info("plan_hit_tp2", plan_code=p.plan_code, pnl=float(p.realized_pnl_pct))
                    # Check TP1 Hit
                    elif curr_dec >= p.take_profit_1:
                        p.status = "HIT_TP1"
                        p.prediction_result = "ACCURATE_WIN"
                        p.closed_at = now
                        p.realized_pnl_pct = ((p.take_profit_1 - entry_p) / entry_p) * Decimal("100")
                        closed_reason = "HIT_TP1"
                        exit_price_val = float(p.take_profit_1)
                        logger.info("plan_hit_tp1", plan_code=p.plan_code, pnl=float(p.realized_pnl_pct))
                    # Check Stop Loss Hit
                    elif curr_dec <= p.stop_loss:
                        p.status = "HIT_STOP_LOSS"
                        p.prediction_result = "INACCURATE_LOSS"
                        p.closed_at = now
                        p.realized_pnl_pct = ((p.stop_loss - entry_p) / entry_p) * Decimal("100")
                        closed_reason = "HIT_STOP_LOSS"
                        exit_price_val = float(p.stop_loss)
                        logger.info("plan_hit_sl", plan_code=p.plan_code, pnl=float(p.realized_pnl_pct))
                    else:
                        # Floating PnL while active
                        p.realized_pnl_pct = ((curr_dec - entry_p) / entry_p) * Decimal("100")

                elif p.direction == "BEARISH":
                    # For Short/Bearish, profit is made when price drops below entry price
                    # Check TP2 Hit
                    if p.take_profit_2 and curr_dec <= p.take_profit_2:
                        p.status = "HIT_TP2"
                        p.prediction_result = "ACCURATE_WIN"
                        p.closed_at = now
                        p.realized_pnl_pct = ((entry_p - p.take_profit_2) / entry_p) * Decimal("100")
                        closed_reason = "HIT_TP2"
                        exit_price_val = float(p.take_profit_2)
                        logger.info("plan_hit_tp2_bearish", plan_code=p.plan_code, pnl=float(p.realized_pnl_pct))
                    # Check TP1 Hit
                    elif curr_dec <= p.take_profit_1:
                        p.status = "HIT_TP1"
                        p.prediction_result = "ACCURATE_WIN"
                        p.closed_at = now
                        p.realized_pnl_pct = ((entry_p - p.take_profit_1) / entry_p) * Decimal("100")
                        closed_reason = "HIT_TP1"
                        exit_price_val = float(p.take_profit_1)
                        logger.info("plan_hit_tp1_bearish", plan_code=p.plan_code, pnl=float(p.realized_pnl_pct))
                    # Check Stop Loss Hit (price rose above stop loss)
                    elif curr_dec >= p.stop_loss:
                        p.status = "HIT_STOP_LOSS"
                        p.prediction_result = "INACCURATE_LOSS"
                        p.closed_at = now
                        p.realized_pnl_pct = ((entry_p - p.stop_loss) / entry_p) * Decimal("100")
                        closed_reason = "HIT_STOP_LOSS"
                        exit_price_val = float(p.stop_loss)
                        logger.info("plan_hit_sl_bearish", plan_code=p.plan_code, pnl=float(p.realized_pnl_pct))
                    else:
                        # Floating PnL while active
                        p.realized_pnl_pct = ((entry_p - curr_dec) / entry_p) * Decimal("100")

                if closed_reason and exit_price_val:
                    try:
                        sim = PaperTradingSimulator(self.session)
                        await sim.close_position_by_plan(p.id, exit_price_val, reason=closed_reason)
                    except Exception as sim_close_err:
                        logger.warning("paper_simulator_close_failed", error=str(sim_close_err), plan_code=p.plan_code)
                else:
                    try:
                        sim = PaperTradingSimulator(self.session)
                        await sim.update_positions_market_price(symbol, float(curr_dec))
                    except Exception:
                        pass

                updated.append(p)

                updated.append(p)

        if updated:
            await self.session.commit()
        return updated

    async def get_all_plans(
        self,
        symbol: Optional[str] = None,
        status_filter: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """Fetch tracked plans formatted with humanized durations and remaining expiration times."""
        query = select(TrackedTradingPlan).order_by(desc(TrackedTradingPlan.created_at)).limit(limit)
        if symbol:
            query = query.where(TrackedTradingPlan.symbol == symbol)
        if status_filter and status_filter.upper() != "ALL":
            if status_filter.upper() == "WIN":
                query = query.where(TrackedTradingPlan.prediction_result == "ACCURATE_WIN")
            elif status_filter.upper() == "LOSS":
                query = query.where(TrackedTradingPlan.prediction_result == "INACCURATE_LOSS")
            elif status_filter.upper() == "EXPIRED":
                query = query.where(TrackedTradingPlan.status == "EXPIRED")
            elif status_filter.upper() == "ACTIVE":
                query = query.where(TrackedTradingPlan.status.in_(["WAITING_ENTRY", "ACTIVE"]))
            else:
                query = query.where(TrackedTradingPlan.status == status_filter.upper())

        result = await self.session.execute(query)
        plans = result.scalars().all()
        now = datetime.now(timezone.utc)

        output = []
        for p in plans:
            # Calculate remaining time to expire
            rem_sec = int((p.expires_at - now).total_seconds()) if p.expires_at else 0
            if rem_sec > 0 and p.status in ["WAITING_ENTRY"]:
                hours = rem_sec // 3600
                minutes = (rem_sec % 3600) // 60
                time_to_expire_str = f"Còn {hours}h {minutes}m"
                is_expired_flag = False
            else:
                time_to_expire_str = "Đã hết hạn"
                is_expired_flag = True

            # Calculate investment holding duration
            duration_sec = p.holding_duration_seconds or 0
            if p.status == "ACTIVE" and p.activated_at:
                duration_sec = int((now - p.activated_at).total_seconds())

            if duration_sec > 0:
                d_days = duration_sec // 86400
                d_hrs = (duration_sec % 86400) // 3600
                d_mins = (duration_sec % 3600) // 60
                if d_days > 0:
                    holding_str = f"{d_days} ngày {d_hrs}h {d_mins}m"
                elif d_hrs > 0:
                    holding_str = f"{d_hrs}h {d_mins}m"
                else:
                    holding_str = f"{d_mins} phút"
            else:
                holding_str = "Chưa vào lệnh"

            output.append({
                "id": p.id,
                "plan_code": p.plan_code,
                "symbol": p.symbol,
                "title": p.title,
                "direction": p.direction,
                "timeframe": p.timeframe,
                "initial_price": float(p.initial_price),
                "entry_low": float(p.entry_low),
                "entry_high": float(p.entry_high),
                "entry_executed_price": float(p.entry_executed_price) if p.entry_executed_price else None,
                "take_profit_1": float(p.take_profit_1),
                "take_profit_2": float(p.take_profit_2) if p.take_profit_2 else None,
                "take_profit_3": float(p.take_profit_3) if p.take_profit_3 else None,
                "stop_loss": float(p.stop_loss),
                "invalidation_price": float(p.invalidation_price),
                "risk_reward_ratio": float(p.risk_reward_ratio or 2.0),
                "asset_class": p.asset_class or "MAINSTREAM_ALTCOIN",
                "execution_strategy": p.execution_strategy or "SWING_TRADE",
                "allocation_pct": float(p.allocation_pct) if p.allocation_pct else 5.0,
                "onchain_flow_context": p.onchain_flow_context,
                "etf_macro_context": p.etf_macro_context,
                "meme_hype_context": p.meme_hype_context,
                "expires_at": p.expires_at.isoformat(),
                "time_to_expire_display": time_to_expire_str,
                "is_expired": is_expired_flag,
                "activated_at": p.activated_at.isoformat() if p.activated_at else None,
                "closed_at": p.closed_at.isoformat() if p.closed_at else None,
                "holding_duration_seconds": duration_sec,
                "holding_duration_display": holding_str,
                "status": p.status,
                "realized_pnl_pct": float(round(p.realized_pnl_pct or Decimal("0.0"), 2)),
                "prediction_result": p.prediction_result,
                "thesis": p.thesis,
                "technical_reason": p.technical_reason or "Phân tích cấu trúc EMA và động lượng RSI",
                "sentiment_reason": p.sentiment_reason or "Tâm lý thị trường ổn định, Orderbook hỗ trợ phe mua",
                "news_catalyst_reason": p.news_catalyst_reason or "Không có tin tức tiêu cực đột biến",
                "news_sources_cited": p.news_sources_cited or "CoinDesk, CoinTelegraph",
                "created_at": p.created_at.isoformat() if p.created_at else None,
            })
        return output

    async def get_accuracy_report(self) -> Dict[str, Any]:
        """Aggregate statistical metrics showing forecast accuracy, win/loss, expired vs triggered plans."""
        stmt = select(TrackedTradingPlan)
        result = await self.session.execute(stmt)
        all_plans = result.scalars().all()

        total = len(all_plans)
        if total == 0:
            return {
                "total_plans": 0,
                "accuracy_rate_pct": 0.0,
                "activation_rate_pct": 0.0,
                "net_pnl_pct": 0.0,
                "avg_holding_time_str": "0h 0m",
                "counts": {
                    "win": 0,
                    "loss": 0,
                    "active": 0,
                    "waiting": 0,
                    "expired": 0,
                    "invalidated": 0,
                }
            }

        wins = sum(1 for p in all_plans if p.prediction_result == "ACCURATE_WIN")
        losses = sum(1 for p in all_plans if p.prediction_result == "INACCURATE_LOSS")
        active = sum(1 for p in all_plans if p.status == "ACTIVE")
        waiting = sum(1 for p in all_plans if p.status == "WAITING_ENTRY")
        expired = sum(1 for p in all_plans if p.status == "EXPIRED")
        invalidated = sum(1 for p in all_plans if p.status == "INVALIDATED")

        # Plans that actually got triggered into the market (excluding expired without entry)
        triggered = wins + losses + active
        accuracy_rate = round((wins / triggered) * 100, 1) if triggered > 0 else 0.0
        activation_rate = round((triggered / total) * 100, 1) if total > 0 else 0.0

        # PnL aggregate
        net_pnl = sum(float(p.realized_pnl_pct or 0.0) for p in all_plans)
        
        # Average holding duration for triggered plans
        holding_times = [p.holding_duration_seconds for p in all_plans if (p.holding_duration_seconds or 0) > 0]
        avg_sec = int(sum(holding_times) / len(holding_times)) if holding_times else 0
        avg_hrs = avg_sec // 3600
        avg_mins = (avg_sec % 3600) // 60
        avg_holding_str = f"{avg_hrs}h {avg_mins}m" if avg_hrs > 0 else f"{avg_mins}m"

        return {
            "total_plans": total,
            "accuracy_rate_pct": accuracy_rate,
            "activation_rate_pct": activation_rate,
            "net_pnl_pct": round(net_pnl, 2),
            "avg_holding_time_str": avg_holding_str,
            "counts": {
                "win": wins,
                "loss": losses,
                "active": active,
                "waiting": waiting,
                "expired": expired,
                "invalidated": invalidated,
            }
        }

    async def seed_demo_plans_if_empty(self):
        """Seed a realistic set of past and active plans to verify reporting, win/loss, and expired plans."""
        stmt = select(func.count(TrackedTradingPlan.id))
        count = (await self.session.execute(stmt)).scalar() or 0
        if count > 0:
            return

        now = datetime.now(timezone.utc)
        seeds = [
            # 1. Closed Win (TP1 hit)
            TrackedTradingPlan(
                plan_code="PLAN-BTC-DEMO-WIN1",
                symbol="BTC/USDT",
                title="Kế Hoạch Mua Lướt Sóng Breakout BTC",
                direction="BULLISH",
                timeframe="1h",
                initial_price=Decimal("67200.00"),
                entry_low=Decimal("66800.00"),
                entry_high=Decimal("67400.00"),
                entry_executed_price=Decimal("67100.00"),
                take_profit_1=Decimal("69800.00"),
                take_profit_2=Decimal("71500.00"),
                stop_loss=Decimal("65500.00"),
                invalidation_price=Decimal("66000.00"),
                risk_reward_ratio=Decimal("2.4"),
                expires_at=now + timedelta(hours=18),
                activated_at=now - timedelta(hours=8),
                closed_at=now - timedelta(hours=2),
                holding_duration_seconds=21600,  # 6 hours
                status="HIT_TP1",
                realized_pnl_pct=Decimal("4.02"),
                prediction_result="ACCURATE_WIN",
                thesis="Cấu trúc Volume bùng nổ vượt kháng cự MA200",
            ),
            # 2. Closed Win (TP2 hit)
            TrackedTradingPlan(
                plan_code="PLAN-ETH-DEMO-WIN2",
                symbol="ETH/USDT",
                title="Sóng Tăng Nâng Cấp Mạng ETH",
                direction="BULLISH",
                timeframe="4h",
                initial_price=Decimal("3350.00"),
                entry_low=Decimal("3320.00"),
                entry_high=Decimal("3370.00"),
                entry_executed_price=Decimal("3340.00"),
                take_profit_1=Decimal("3500.00"),
                take_profit_2=Decimal("3620.00"),
                stop_loss=Decimal("3240.00"),
                invalidation_price=Decimal("3280.00"),
                risk_reward_ratio=Decimal("2.8"),
                expires_at=now + timedelta(hours=36),
                activated_at=now - timedelta(days=1, hours=4),
                closed_at=now - timedelta(hours=6),
                holding_duration_seconds=79200,  # 22 hours
                status="HIT_TP2",
                realized_pnl_pct=Decimal("8.38"),
                prediction_result="ACCURATE_WIN",
                thesis="Tích lũy mô hình Bull Flag khung 4h kết hợp dòng tiền mua ròng",
            ),
            # 3. Closed Loss (Stop Loss hit)
            TrackedTradingPlan(
                plan_code="PLAN-SOL-DEMO-LOSS",
                symbol="SOL/USDT",
                title="Bắt Sóng Hồi Hỗ Trợ Cứng SOL",
                direction="BULLISH",
                timeframe="1h",
                initial_price=Decimal("165.00"),
                entry_low=Decimal("162.00"),
                entry_high=Decimal("166.00"),
                entry_executed_price=Decimal("164.50"),
                take_profit_1=Decimal("176.00"),
                take_profit_2=Decimal("184.00"),
                stop_loss=Decimal("158.00"),
                invalidation_price=Decimal("160.00"),
                risk_reward_ratio=Decimal("2.1"),
                expires_at=now + timedelta(hours=12),
                activated_at=now - timedelta(hours=14),
                closed_at=now - timedelta(hours=9),
                holding_duration_seconds=18000,  # 5 hours
                status="HIT_STOP_LOSS",
                realized_pnl_pct=Decimal("-3.95"),
                prediction_result="INACCURATE_LOSS",
                thesis="Thử nghiệm bật nẩy tại Fibo 0.618 nhưng áp lực bán xả áp đảo",
            ),
            # 4. Expired Plan (Price never entered Entry Zone)
            TrackedTradingPlan(
                plan_code="PLAN-XRP-DEMO-EXPIRED",
                symbol="XRP/USDT",
                title="Kế Hoạch Mua Pullback Sâu XRP",
                direction="BULLISH",
                timeframe="1h",
                initial_price=Decimal("1.85"),
                entry_low=Decimal("1.62"),
                entry_high=Decimal("1.68"),
                take_profit_1=Decimal("1.98"),
                stop_loss=Decimal("1.54"),
                invalidation_price=Decimal("1.58"),
                expires_at=now - timedelta(hours=1),  # Expired 1 hour ago
                status="EXPIRED",
                prediction_result="NOT_TRIGGERED_EXPIRED",
                realized_pnl_pct=Decimal("0.0"),
                holding_duration_seconds=0,
                thesis="Chờ cú quét thanh khoản sâu nhưng giá bật tăng luôn không khớp",
            ),
            # 5. Active Plan currently running
            TrackedTradingPlan(
                plan_code="PLAN-BTC-CURRENT-ACTIVE",
                symbol="BTC/USDT",
                title="Lướt Sóng Xu Hướng Ngắn Hạn BTC",
                direction="BULLISH",
                timeframe="1h",
                initial_price=Decimal("68000.00"),
                entry_low=Decimal("67600.00"),
                entry_high=Decimal("68300.00"),
                entry_executed_price=Decimal("67950.00"),
                take_profit_1=Decimal("70500.00"),
                take_profit_2=Decimal("72000.00"),
                stop_loss=Decimal("66600.00"),
                invalidation_price=Decimal("67100.00"),
                risk_reward_ratio=Decimal("2.2"),
                expires_at=now + timedelta(hours=20),
                activated_at=now - timedelta(hours=3, minutes=15),
                status="ACTIVE",
                realized_pnl_pct=Decimal("1.85"),
                prediction_result="PENDING",
                thesis="Kế hoạch đang chạy theo đà tích lũy, chưa chạm TP hay SL",
            ),
            # 6. Waiting for Entry (Active countdown)
            TrackedTradingPlan(
                plan_code="PLAN-ETH-WAITING",
                symbol="ETH/USDT",
                title="Kế Hoạch Đón Vùng Gom Hàng ETH",
                direction="BULLISH",
                timeframe="1h",
                initial_price=Decimal("3420.00"),
                entry_low=Decimal("3360.00"),
                entry_high=Decimal("3390.00"),
                take_profit_1=Decimal("3580.00"),
                stop_loss=Decimal("3280.00"),
                invalidation_price=Decimal("3310.00"),
                expires_at=now + timedelta(hours=14),
                status="WAITING_ENTRY",
                prediction_result="PENDING",
                realized_pnl_pct=Decimal("0.0"),
                holding_duration_seconds=0,
                thesis="Đang chờ nhịp thoái lui test lại đường hỗ trợ EMA50",
            )
        ]
        self.session.add_all(seeds)
        await self.session.commit()
        logger.info("demo_tracked_plans_seeded", count=len(seeds))
