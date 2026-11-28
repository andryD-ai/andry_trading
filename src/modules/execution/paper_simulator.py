"""Paper Trading Simulator Engine managing virtual NAV, order fills, fees, slippage, and equity."""
from datetime import datetime, timezone
from decimal import Decimal
import uuid
from typing import Dict, Any, List, Optional
from sqlalchemy import select, update, desc, func
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import Portfolio, PaperPosition, PaperOrder, TrackedTradingPlan
from src.modules.settings.service import TradeSettingsService

logger = get_logger("paper_simulator")

# Exchange fee & slippage constants
MAKER_FEE_RATE = Decimal("0.0002")  # 0.02%
TAKER_FEE_RATE = Decimal("0.0004")  # 0.04%
DEFAULT_SLIPPAGE_RATE = Decimal("0.0005")  # 0.05%

# Canonical Memecoin base tickers (any pair with these base tokens routes to MEMECOIN bucket, NOT STABLECOIN)
MEMECOIN_BASE_TICKERS = {
    "PEPE", "DOGE", "SHIB", "WIF", "BONK", "FLOKI", "BOME", "MEME",
    "POPCAT", "BRETT", "MOG", "NEIRO", "TURBO", "PENGU", "PNUT", "ACT", "GOAT", "SPX",
}


def resolve_capital_bucket(
    symbol: str,
    asset_class: Optional[str],
    execution_strategy: Optional[str],
    direction: str,
    trading_mode: str,
) -> str:
    """
    Classify a trade into one of 3 isolated capital buckets:
    - MEMECOIN: All meme coins (including meme/USDT pairs and DEX meme tokens)
    - MARGIN: Margin x1 trades (Short positions or trades when mode == MARGIN_1X)
    - STABLECOIN: Large-cap / mainstream Spot USDT Long trades (excluding memecoins)
    """
    base_sym = symbol.replace("$", "").split("/")[0].strip().upper()
    is_meme = (
        "MEME" in (asset_class or "").upper()
        or "SNIP" in (execution_strategy or "").upper()
        or base_sym in MEMECOIN_BASE_TICKERS
        or symbol.strip().startswith("$")
    )
    if is_meme:
        return "MEMECOIN"
    if direction.upper() in ("BEARISH", "SHORT") or trading_mode.upper() == "MARGIN_1X":
        return "MARGIN"
    return "STABLECOIN"


def is_bucket_trading_enabled(bucket: str, raw_pref: Optional[str] = None) -> bool:
    """Return True if the given capital bucket is enabled on the dashboard (ACCURACY_FILTER_BUCKETS)."""
    from src.modules.settings.service import TradeSettingsService

    if raw_pref is None:
        raw_pref = TradeSettingsService.get_cached_str("ACCURACY_FILTER_BUCKETS", "MEMECOIN,STABLECOIN,MARGIN")
    enabled = {b.strip().upper() for b in str(raw_pref).split(",") if b.strip()}
    return bucket.upper() in enabled


class PaperTradingSimulator:
    """Virtual exchange execution and NAV portfolio tracking engine."""

    def __init__(self, session: Optional[AsyncSession] = None, portfolio_name: str = "DEFAULT_PAPER"):
        self._session = session
        self.portfolio_name = portfolio_name

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("Database session not bound to PaperTradingSimulator")
        return self._session

    async def get_or_create_portfolio(self, name: Optional[str] = None) -> Portfolio:
        """Fetch active portfolio or initialize fresh $10,000 USD virtual fund."""
        port_name = name or self.portfolio_name
        stmt = select(Portfolio).where(Portfolio.name == port_name)
        res = await self.session.execute(stmt)
        portfolio = res.scalars().first()

        if not portfolio:
            portfolio = Portfolio(
                name=port_name,
                initial_balance_usd=Decimal("10000.0000"),
                cash_balance_usd=Decimal("10000.0000"),
                realized_pnl_usd=Decimal("0.0000"),
                unrealized_pnl_usd=Decimal("0.0000"),
                total_equity_usd=Decimal("10000.0000"),
                peak_equity_usd=Decimal("10000.0000"),
                max_drawdown_pct=Decimal("0.0000"),
                win_trades=0,
                loss_trades=0,
                total_trades=0,
                is_active=True,
            )
            self.session.add(portfolio)
            await self.session.commit()
            await self.session.refresh(portfolio)
            logger.info("paper_portfolio_initialized", name=port_name, initial_balance=10000.0)

        return portfolio

    async def execute_plan_entry(
        self,
        plan: TrackedTradingPlan,
        current_price: float,
        portfolio_name: str = "DEFAULT_PAPER",
    ) -> Optional[PaperPosition]:
        """Simulate market entry fill with fee and slippage when a plan triggers entry."""
        portfolio = await self.get_or_create_portfolio(portfolio_name)

        # Check if an open position for this plan already exists
        stmt_existing = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.plan_id == plan.id,
            PaperPosition.status == "OPEN",
        )
        existing_pos = (await self.session.execute(stmt_existing)).scalars().first()
        if existing_pos:
            return existing_pos

        curr_dec = Decimal(str(round(current_price, 8)))

        trading_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
        allow_short = TradeSettingsService.get_cached_bool("ALLOW_SHORT", True)
        if trading_mode == "SPOT_STABLECOIN":
            allow_short = False

        # Direction and mode guardrails
        is_bullish = plan.direction.upper() == "BULLISH"
        if not is_bullish and not allow_short:
            logger.info("paper_entry_skipped_short_disabled", symbol=plan.symbol, trading_mode=trading_mode)
            return None

        bucket = resolve_capital_bucket(
            symbol=plan.symbol,
            asset_class=plan.asset_class,
            execution_strategy=plan.execution_strategy,
            direction=plan.direction,
            trading_mode=trading_mode,
        )
        is_meme = bucket == "MEMECOIN"

        if not is_bucket_trading_enabled(bucket):
            logger.info("paper_entry_skipped_bucket_disabled_on_dashboard", symbol=plan.symbol, bucket=bucket)
            return None

        if is_meme and trading_mode == "MARGIN_1X":
            logger.info("paper_entry_skipped_meme_not_supported_in_margin_only", symbol=plan.symbol)
            return None

        # Resolve dedicated bucket capital & available bucket cash
        bucket_cap_map = {
            "MEMECOIN": Decimal(str(TradeSettingsService.get_cached_float("CAPITAL_MEMECOIN_USD", 500.0))),
            "STABLECOIN": Decimal(str(TradeSettingsService.get_cached_float("CAPITAL_STABLECOIN_USD", 6500.0))),
            "MARGIN": Decimal(str(TradeSettingsService.get_cached_float("CAPITAL_MARGIN_USD", 3000.0))),
        }
        bucket_cap = bucket_cap_map[bucket]
        if bucket_cap <= Decimal("0.0"):
            # Fallback to portfolio total if settings cache hasn't been populated yet
            bucket_cap = portfolio.total_equity_usd

        stmt_bucket_pos = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.capital_bucket == bucket,
        )
        bucket_positions = (await self.session.execute(stmt_bucket_pos)).scalars().all()
        used_margin = sum((p.allocated_margin_usd for p in bucket_positions if p.status == "OPEN"), Decimal("0.0"))
        bucket_realized = sum((p.realized_pnl_usd for p in bucket_positions if p.status != "OPEN"), Decimal("0.0"))
        bucket_available_cash = max(Decimal("0.0"), bucket_cap + bucket_realized - used_margin)

        # Reserve capital (25-50%, default 35%) stays untouched in cash
        reserve_pct = Decimal(str(TradeSettingsService.get_cached_float("RESERVE_CAPITAL_PCT", 35.0)))
        reserve_ratio = max(Decimal("0.0"), min(Decimal("0.80"), reserve_pct / Decimal("100.0")))
        investable_ratio = Decimal("1.0") - reserve_ratio

        bucket_reserved = bucket_cap * reserve_ratio
        bucket_investable_cap = bucket_cap * investable_ratio
        bucket_deployable_cash = max(Decimal("0.0"), bucket_cap + bucket_realized - used_margin - bucket_reserved)

        portfolio_reserved = portfolio.total_equity_usd * reserve_ratio
        portfolio_deployable_cash = max(Decimal("0.0"), portfolio.cash_balance_usd - portfolio_reserved)

        # Conservative equal-weight ticket size (capital-agnostic across any account size)
        base_order_pct = TradeSettingsService.get_cached_float("BASE_ORDER_SIZE_PCT_OF_INVESTABLE", 10.0)
        inv_f = float(bucket_investable_cap)
        # Sub-linear scaling when capital is large so extra dry powder remains for later setups
        scale_factor = 1.0 if inv_f <= 2000.0 else max(0.5, (2000.0 / inv_f) ** 0.25)
        target_usd = Decimal(str(round(inv_f * (base_order_pct / 100.0) * scale_factor, 2)))
        if is_meme:
            meme_ticket = Decimal(str(TradeSettingsService.get_cached_float("MEME_MAX_ORDER_TICKET_USD", 30.0)))
            target_usd = min(target_usd, meme_ticket) if target_usd > Decimal("0.0") else meme_ticket

        # Soft Drawdown Throttle: halve order size after N consecutive SL losses until next win
        throttle_count = int(TradeSettingsService.get_cached_float("CONSECUTIVE_LOSS_THROTTLE_COUNT", 2))
        stmt_recent_closed = (
            select(PaperPosition)
            .where(PaperPosition.portfolio_id == portfolio.id, PaperPosition.status != "OPEN")
            .order_by(desc(PaperPosition.closed_at))
            .limit(max(throttle_count, 1))
        )
        recent_closed = (await self.session.execute(stmt_recent_closed)).scalars().all()
        consec_losses = 0
        for cp in recent_closed:
            if float(cp.realized_pnl_usd or 0.0) < 0.0:
                consec_losses += 1
            else:
                break
        if consec_losses >= throttle_count > 0:
            target_usd = (target_usd * Decimal("0.5")).quantize(Decimal("0.01"))

        # Single-trade SL risk cap (<= MAX_SINGLE_TRADE_SL_RISK_PCT of total equity)
        total_eq_f = float(portfolio.total_equity_usd or 1500.0)
        sl_price_f = float(plan.stop_loss or 0.0)
        entry_f = float(current_price or 1.0)
        sl_dist_pct = abs(entry_f - sl_price_f) / entry_f if (sl_price_f > 0 and entry_f > 0) else 0.04
        sl_dist_pct = max(sl_dist_pct, 0.005)

        max_single_risk_pct = TradeSettingsService.get_cached_float("MAX_SINGLE_TRADE_SL_RISK_PCT", 1.5)
        max_single_margin = Decimal(str(round((total_eq_f * (max_single_risk_pct / 100.0)) / sl_dist_pct, 2)))
        allocated_usd = min(target_usd, max_single_margin)

        # Must have enough deployable cash without touching the 25-50% reserve
        if allocated_usd < Decimal("10.0000") or bucket_deployable_cash < allocated_usd or portfolio_deployable_cash < allocated_usd:
            logger.warning(
                "paper_entry_skipped_insufficient_deployable_cash",
                symbol=plan.symbol,
                bucket=bucket,
                needed=float(allocated_usd),
                bucket_deployable=float(bucket_deployable_cash),
                portfolio_deployable=float(portfolio_deployable_cash),
            )
            return None

        # Portfolio-wide risk budget & dynamic concurrency check
        stmt_all_open = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.status == "OPEN",
        )
        all_open = (await self.session.execute(stmt_all_open)).scalars().all()

        # Worst-case SL risk across all non-free-rolled open positions (TP1_PARTIAL / SL >= Entry is exempt!)
        open_sl_risk_usd = 0.0
        for op in all_open:
            op_entry = float(op.entry_price or 0.0)
            op_sl = float(op.stop_loss_price or 0.0)
            is_free_rolled = False
            if op_entry > 0 and op_sl > 0:
                if op.direction == "LONG" and op_sl >= op_entry:
                    is_free_rolled = True
                elif op.direction == "SHORT" and op_sl <= op_entry:
                    is_free_rolled = True
            if not is_free_rolled:
                op_sl_dist = abs(op_entry - op_sl) / op_entry if (op_entry > 0 and op_sl > 0) else 0.04
                open_sl_risk_usd += float(op.allocated_margin_usd or 0.0) * op_sl_dist

        new_trade_sl_risk_usd = float(allocated_usd) * sl_dist_pct
        max_port_sl_risk_pct = TradeSettingsService.get_cached_float("MAX_PORTFOLIO_SL_RISK_PCT", 10.0)
        max_port_sl_risk_usd = total_eq_f * (max_port_sl_risk_pct / 100.0)
        if (open_sl_risk_usd + new_trade_sl_risk_usd) > max_port_sl_risk_usd:
            logger.warning(
                "paper_entry_blocked_portfolio_sl_risk_cap",
                symbol=plan.symbol,
                open_risk_usd=round(open_sl_risk_usd, 2),
                new_risk_usd=round(new_trade_sl_risk_usd, 2),
                cap_usd=round(max_port_sl_risk_usd, 2),
            )
            return None

        # Anti-correlation direction cap
        direction_candidate = "LONG" if is_bullish else "SHORT"
        max_dir_ratio = TradeSettingsService.get_cached_float("MAX_SAME_DIRECTION_RATIO", 0.70)
        if len(all_open) >= 3:
            same_dir = sum(1 for op in all_open if op.direction == direction_candidate)
            if (same_dir + 1) / (len(all_open) + 1) > max_dir_ratio:
                logger.warning(
                    "paper_entry_blocked_direction_correlation_cap",
                    symbol=plan.symbol,
                    direction=direction_candidate,
                    same_dir=same_dir,
                    total_open=len(all_open),
                )
                return None

        # Market regime limits (news day / high volatility / elite override)
        from src.modules.risk.macro_sensor import macro_sensor
        regime_info = await macro_sensor.evaluate_market_regime_limits(self.session)
        max_pos = regime_info["max_open_positions"]
        extra_elite = regime_info["max_extra_elite_slots"]
        if len(all_open) >= (max_pos + extra_elite):
            logger.warning("paper_entry_blocked_hard_position_cap", symbol=plan.symbol, open_count=len(all_open), cap=max_pos + extra_elite)
            return None
        if len(all_open) >= max_pos:
            if extra_elite <= 0:
                logger.warning("paper_entry_blocked_restricted_regime_cap", symbol=plan.symbol, regime=regime_info["regime"], open_count=len(all_open), cap=max_pos)
                return None
            # Only allow if this plan is an elite setup (> ELITE_OVERRIDE_MIN_SCORE and +delta over active avg)
            rr = float(plan.risk_reward_ratio or 2.0)
            est_score = min(100.0, 50.0 + rr * 12.0)
            elite_min = TradeSettingsService.get_cached_float("ELITE_OVERRIDE_MIN_SCORE", 78.0)
            elite_delta = TradeSettingsService.get_cached_float("ELITE_OVERRIDE_SCORE_DELTA", 12.0)
            if est_score < elite_min or est_score < (62.0 + elite_delta):
                logger.warning("paper_entry_blocked_elite_threshold_not_met", symbol=plan.symbol, score=est_score, required=max(elite_min, 62.0 + elite_delta))
                return None

        direction = "LONG" if is_bullish else "SHORT"

        if is_bullish:
            # Slippage makes buy price slightly higher
            exec_price = curr_dec * (Decimal("1.0") + DEFAULT_SLIPPAGE_RATE)
            side = "BUY"
        else:
            # Slippage makes short sell price slightly lower
            exec_price = curr_dec * (Decimal("1.0") - DEFAULT_SLIPPAGE_RATE)
            side = "SELL"

        quantity = allocated_usd / exec_price
        fee_usd = allocated_usd * TAKER_FEE_RATE

        # Deduct cash
        portfolio.cash_balance_usd -= (allocated_usd + fee_usd)
        portfolio.total_trades += 1

        # Record entry order
        order_code = f"ORD-{plan.symbol.replace('/', '')[:4]}-{int(datetime.now(timezone.utc).timestamp())}-{uuid.uuid4().hex[:4].upper()}"
        entry_order = PaperOrder(
            portfolio_id=portfolio.id,
            symbol=plan.symbol,
            side=side,
            order_type="MARKET",
            price=curr_dec,
            slippage_pct=DEFAULT_SLIPPAGE_RATE,
            executed_price=exec_price,
            quantity=quantity,
            notional_usd=allocated_usd,
            fee_usd=fee_usd,
            status="FILLED",
            client_order_id=order_code,
            reason=f"ENTRY_PLAN_{plan.plan_code}",
        )
        self.session.add(entry_order)
        await self.session.flush()

        # Open Position
        position = PaperPosition(
            portfolio_id=portfolio.id,
            plan_id=plan.id,
            symbol=plan.symbol,
            direction=direction,
            quantity=quantity,
            entry_price=exec_price,
            current_price=curr_dec,
            stop_loss_price=plan.stop_loss,
            take_profit_price=plan.take_profit_1,
            allocated_margin_usd=allocated_usd,
            capital_bucket=bucket,
            realized_pnl_usd=Decimal("0.0000"),
            unrealized_pnl_usd=Decimal("0.0000"),
            unrealized_pnl_pct=Decimal("0.0000"),
            fees_paid_usd=fee_usd,
            status="OPEN",
            opened_at=datetime.now(timezone.utc),
        )
        self.session.add(position)
        await self.session.commit()
        await self.session.refresh(position)

        logger.info(
            "paper_position_opened",
            symbol=plan.symbol,
            direction=direction,
            allocated_usd=float(allocated_usd),
            exec_price=float(exec_price),
            fee=float(fee_usd),
        )
        return position

    async def update_positions_market_price(self, symbol: str, current_price: float) -> List[PaperPosition]:
        """Update floating PnL and total NAV equity for all open positions matching symbol."""
        portfolio = await self.get_or_create_portfolio()
        curr_dec = Decimal(str(round(current_price, 8)))

        stmt = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.symbol == symbol,
            PaperPosition.status == "OPEN",
        )
        positions = (await self.session.execute(stmt)).scalars().all()
        for pos in positions:
            pos.current_price = curr_dec
            if pos.direction == "LONG":
                gross_unpnl = (curr_dec - pos.entry_price) * pos.quantity
                pct = ((curr_dec - pos.entry_price) / pos.entry_price) * Decimal("100")
            else:
                gross_unpnl = (pos.entry_price - curr_dec) * pos.quantity
                pct = ((pos.entry_price - curr_dec) / pos.entry_price) * Decimal("100")

            pos.unrealized_pnl_usd = gross_unpnl
            pos.unrealized_pnl_pct = pct

        # Recompute total equity and portfolio unrealized PnL
        stmt_all_open = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.status == "OPEN",
        )
        all_open = (await self.session.execute(stmt_all_open)).scalars().all()
        total_open_margin = sum((p.allocated_margin_usd for p in all_open), Decimal("0.0"))
        total_open_unpnl = sum((p.unrealized_pnl_usd for p in all_open), Decimal("0.0"))

        portfolio.unrealized_pnl_usd = total_open_unpnl
        portfolio.total_equity_usd = portfolio.cash_balance_usd + total_open_margin + total_open_unpnl

        # Track peak and drawdown
        if portfolio.total_equity_usd > portfolio.peak_equity_usd:
            portfolio.peak_equity_usd = portfolio.total_equity_usd

        if portfolio.peak_equity_usd > Decimal("0.0"):
            dd = ((portfolio.peak_equity_usd - portfolio.total_equity_usd) / portfolio.peak_equity_usd) * Decimal("100")
            portfolio.max_drawdown_pct = max(portfolio.max_drawdown_pct, dd)

        await self.session.commit()
        return positions

    async def close_position_by_plan(
        self,
        plan_id: int,
        exit_price: float,
        reason: str = "TAKE_PROFIT",
    ) -> Optional[PaperPosition]:
        """Close an open position associated with a plan when TP or SL is triggered."""
        portfolio = await self.get_or_create_portfolio()
        stmt = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.plan_id == plan_id,
            PaperPosition.status == "OPEN",
        )
        pos = (await self.session.execute(stmt)).scalars().first()
        if not pos:
            # Check if there is already a closed position for this plan
            stmt_closed = select(PaperPosition).where(
                PaperPosition.portfolio_id == portfolio.id,
                PaperPosition.plan_id == plan_id,
            )
            already_closed = (await self.session.execute(stmt_closed)).scalars().first()
            if already_closed:
                return already_closed

            # If open position record was missing, recover from TrackedTradingPlan to execute fill
            stmt_plan = select(TrackedTradingPlan).where(TrackedTradingPlan.id == plan_id)
            plan = (await self.session.execute(stmt_plan)).scalars().first()
            if plan:
                curr_p = float(plan.entry_executed_price or plan.initial_price)
                pos = await self.execute_plan_entry(plan, curr_p)
                if not pos:
                    return None
            else:
                return None

        exit_dec = Decimal(str(round(exit_price, 8)))

        # Slippage on exit
        if pos.direction == "LONG":
            exec_exit = exit_dec * (Decimal("1.0") - DEFAULT_SLIPPAGE_RATE)
            exit_side = "SELL"
            gross_pnl = (exec_exit - pos.entry_price) * pos.quantity
        else:
            exec_exit = exit_dec * (Decimal("1.0") + DEFAULT_SLIPPAGE_RATE)
            exit_side = "BUY"
            gross_pnl = (pos.entry_price - exec_exit) * pos.quantity

        exit_notional = exec_exit * pos.quantity
        exit_fee = exit_notional * TAKER_FEE_RATE

        total_trade_fees = pos.fees_paid_usd + exit_fee
        net_pnl = gross_pnl - total_trade_fees

        # Return capital + gross pnl - exit fee to cash balance
        returned_cash = pos.allocated_margin_usd + gross_pnl - exit_fee
        portfolio.cash_balance_usd += max(Decimal("0.0"), returned_cash)
        portfolio.realized_pnl_usd += net_pnl

        if net_pnl >= Decimal("0.0"):
            portfolio.win_trades += 1
            status = "CLOSED_TP"
        else:
            portfolio.loss_trades += 1
            status = "CLOSED_SL" if any(k in reason.upper() for k in ("SL", "STOP", "LOSS")) else "CLOSED_MANUAL"

        pos.status = status
        pos.closed_at = datetime.now(timezone.utc)
        pos.fees_paid_usd = total_trade_fees
        pos.realized_pnl_usd = (pos.realized_pnl_usd or Decimal("0.0")) + net_pnl
        pos.unrealized_pnl_usd = Decimal("0.0")

        # Record exit order
        order_code = f"ORD-EXIT-{pos.symbol.replace('/', '')[:4]}-{int(datetime.now(timezone.utc).timestamp())}-{uuid.uuid4().hex[:4].upper()}"
        exit_order = PaperOrder(
            portfolio_id=portfolio.id,
            position_id=pos.id,
            symbol=pos.symbol,
            side=exit_side,
            order_type="MARKET",
            price=exit_dec,
            slippage_pct=DEFAULT_SLIPPAGE_RATE,
            executed_price=exec_exit,
            quantity=pos.quantity,
            notional_usd=exit_notional,
            fee_usd=exit_fee,
            status="FILLED",
            client_order_id=order_code,
            reason=reason,
        )
        self.session.add(exit_order)

        # Update total equity
        stmt_all_open = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.status == "OPEN",
        )
        all_open = (await self.session.execute(stmt_all_open)).scalars().all()
        total_open_margin = sum((p.allocated_margin_usd for p in all_open), Decimal("0.0"))
        total_open_unpnl = sum((p.unrealized_pnl_usd for p in all_open), Decimal("0.0"))
        portfolio.unrealized_pnl_usd = total_open_unpnl
        portfolio.total_equity_usd = portfolio.cash_balance_usd + total_open_margin + total_open_unpnl

        await self.session.commit()
        await self.session.refresh(pos)

        logger.info(
            "paper_position_closed",
            symbol=pos.symbol,
            reason=reason,
            net_pnl=float(net_pnl),
            status=status,
            portfolio_equity=float(portfolio.total_equity_usd),
        )
        return pos

    async def partial_close_position_by_plan(
        self,
        plan_id: int,
        exit_price: float,
        close_ratio: float,
        new_stop_loss: Optional[float] = None,
        reason: str = "PARTIAL_TP1",
    ) -> Optional[PaperPosition]:
        """Partially close an open position (e.g. 25% or 70% at TP1) and trail SL for the remaining runner."""
        if close_ratio >= 0.99:
            return await self.close_position_by_plan(plan_id, exit_price, reason=reason)
        if close_ratio <= 0.0:
            return None

        portfolio = await self.get_or_create_portfolio()
        stmt = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.plan_id == plan_id,
            PaperPosition.status == "OPEN",
        )
        pos = (await self.session.execute(stmt)).scalars().first()
        if not pos:
            return None

        ratio_dec = Decimal(str(round(close_ratio, 4)))
        exit_dec = Decimal(str(round(exit_price, 8)))
        close_qty = pos.quantity * ratio_dec
        close_margin = pos.allocated_margin_usd * ratio_dec
        entry_fee_portion = pos.fees_paid_usd * ratio_dec

        if pos.direction == "LONG":
            exec_exit = exit_dec * (Decimal("1.0") - DEFAULT_SLIPPAGE_RATE)
            exit_side = "SELL"
            gross_pnl = (exec_exit - pos.entry_price) * close_qty
        else:
            exec_exit = exit_dec * (Decimal("1.0") + DEFAULT_SLIPPAGE_RATE)
            exit_side = "BUY"
            gross_pnl = (pos.entry_price - exec_exit) * close_qty

        exit_notional = exec_exit * close_qty
        exit_fee = exit_notional * TAKER_FEE_RATE
        net_pnl = gross_pnl - entry_fee_portion - exit_fee

        returned_cash = close_margin + gross_pnl - exit_fee
        portfolio.cash_balance_usd += max(Decimal("0.0"), returned_cash)
        portfolio.realized_pnl_usd += net_pnl

        pos.quantity = pos.quantity - close_qty
        pos.allocated_margin_usd = pos.allocated_margin_usd - close_margin
        pos.fees_paid_usd = (pos.fees_paid_usd - entry_fee_portion) + exit_fee
        pos.realized_pnl_usd = (pos.realized_pnl_usd or Decimal("0.0")) + net_pnl
        pos.current_price = exit_dec
        if new_stop_loss is not None:
            pos.stop_loss_price = Decimal(str(round(new_stop_loss, 8)))

        if pos.direction == "LONG":
            pos.unrealized_pnl_usd = (exit_dec - pos.entry_price) * pos.quantity
            pos.unrealized_pnl_pct = ((exit_dec - pos.entry_price) / pos.entry_price) * Decimal("100")
        else:
            pos.unrealized_pnl_usd = (pos.entry_price - exit_dec) * pos.quantity
            pos.unrealized_pnl_pct = ((pos.entry_price - exit_dec) / pos.entry_price) * Decimal("100")

        order_code = f"ORD-PART-{pos.symbol.replace('/', '')[:4]}-{int(datetime.now(timezone.utc).timestamp())}-{uuid.uuid4().hex[:4].upper()}"
        partial_order = PaperOrder(
            portfolio_id=portfolio.id,
            position_id=pos.id,
            symbol=pos.symbol,
            side=exit_side,
            order_type="MARKET",
            price=exit_dec,
            slippage_pct=DEFAULT_SLIPPAGE_RATE,
            executed_price=exec_exit,
            quantity=close_qty,
            notional_usd=exit_notional,
            fee_usd=exit_fee,
            status="FILLED",
            client_order_id=order_code,
            reason=f"{reason}_{int(close_ratio * 100)}PCT",
        )
        self.session.add(partial_order)

        stmt_all_open = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.status == "OPEN",
        )
        all_open = (await self.session.execute(stmt_all_open)).scalars().all()
        total_open_margin = sum((p.allocated_margin_usd for p in all_open), Decimal("0.0"))
        total_open_unpnl = sum((p.unrealized_pnl_usd for p in all_open), Decimal("0.0"))
        portfolio.unrealized_pnl_usd = total_open_unpnl
        portfolio.total_equity_usd = portfolio.cash_balance_usd + total_open_margin + total_open_unpnl

        await self.session.commit()
        await self.session.refresh(pos)
        logger.info(
            "paper_position_partial_closed",
            symbol=pos.symbol,
            close_ratio=close_ratio,
            partial_net_pnl=float(net_pnl),
            new_stop_loss=new_stop_loss,
        )
        return pos

    async def get_portfolio_summary(self) -> Dict[str, Any]:
        """Return formatted summary of virtual NAV, per-bucket PnL (MEMECOIN/STABLECOIN/MARGIN), and combined totals."""
        portfolio = await self.get_or_create_portfolio()

        # Reconcile any closed TrackedTradingPlan that lacks a PaperPosition record in DEFAULT_PAPER (or test sandbox)
        # Ensures no trade loss or win (e.g. meme -10% stop loss) is dropped from the profile
        if portfolio.name == "DEFAULT_PAPER" or "SANDBOX" in portfolio.name:
            try:
                stmt_closed_plans = select(TrackedTradingPlan).where(
                    TrackedTradingPlan.status.in_([
                        "HIT_STOP_LOSS", "HIT_TP1", "HIT_TP2", "HIT_TP1_TRAILING", "EARLY_EXIT_REVERSAL"
                    ])
                )
                if portfolio.name != "DEFAULT_PAPER":
                    stmt_closed_plans = stmt_closed_plans.where(TrackedTradingPlan.symbol.startswith("NEGTEST"))
                closed_plans = (await self.session.execute(stmt_closed_plans)).scalars().all()
                
                stmt_existing_plan_ids = select(PaperPosition.plan_id).where(
                    PaperPosition.portfolio_id == portfolio.id,
                    PaperPosition.plan_id.isnot(None),
                )
                existing_plan_ids = set((await self.session.execute(stmt_existing_plan_ids)).scalars().all())

                reconciled_any = False
                for cp in closed_plans:
                    if cp.id not in existing_plan_ids:
                        trading_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
                        cp_bucket = resolve_capital_bucket(
                            symbol=cp.symbol,
                            asset_class=cp.asset_class,
                            execution_strategy=cp.execution_strategy,
                            direction=cp.direction,
                            trading_mode=trading_mode,
                        )
                        ticket_usd = Decimal(str(TradeSettingsService.get_cached_float("MEME_MAX_ORDER_TICKET_USD", 30.0))) if cp_bucket == "MEMECOIN" else Decimal("65.0")
                        entry_p = cp.entry_executed_price or ((cp.entry_low + cp.entry_high) / Decimal("2"))
                        entry_p = max(entry_p, Decimal("0.00000001"))
                        qty = ticket_usd / entry_p
                        pnl_pct = Decimal(str(cp.realized_pnl_pct or 0.0))
                        fees = ticket_usd * Decimal("0.001")
                        net_pnl_usd = (ticket_usd * (pnl_pct / Decimal("100.0"))) - fees
                        is_loss = (pnl_pct < 0 or "SL" in cp.status)
                        pos_status = "CLOSED_SL" if is_loss else "CLOSED_TP"
                        exit_p = cp.stop_loss if is_loss else (cp.take_profit_1 or entry_p)

                        rec_pos = PaperPosition(
                            portfolio_id=portfolio.id,
                            plan_id=cp.id,
                            symbol=cp.symbol,
                            direction="LONG" if cp.direction.upper() == "BULLISH" else "SHORT",
                            quantity=qty,
                            entry_price=entry_p,
                            current_price=exit_p,
                            stop_loss_price=cp.stop_loss,
                            take_profit_price=cp.take_profit_1,
                            allocated_margin_usd=ticket_usd,
                            capital_bucket=cp_bucket,
                            realized_pnl_usd=Decimal(str(round(float(net_pnl_usd), 4))),
                            unrealized_pnl_usd=Decimal("0.0"),
                            unrealized_pnl_pct=Decimal("0.0"),
                            fees_paid_usd=fees,
                            status=pos_status,
                            opened_at=cp.activated_at or cp.created_at,
                            closed_at=cp.closed_at or datetime.now(timezone.utc),
                        )
                        self.session.add(rec_pos)
                        reconciled_any = True
                        logger.info("reconciled_closed_plan_into_paper_position", plan_code=cp.plan_code, bucket=cp_bucket, net_pnl=float(net_pnl_usd))

                if reconciled_any:
                    await self.session.commit()
            except Exception as rec_err:
                logger.warning("portfolio_reconciliation_warning", error=str(rec_err))

        # Fetch all positions for accurate per-bucket breakdown
        stmt_all = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
        ).order_by(desc(PaperPosition.opened_at))
        all_positions = (await self.session.execute(stmt_all)).scalars().all()

        open_positions = [p for p in all_positions if p.status == "OPEN"]
        closed_positions = [p for p in all_positions if p.status in ("CLOSED_TP", "CLOSED_SL", "CLOSED_MANUAL")]

        # Configured capital per bucket
        cap_meme = TradeSettingsService.get_cached_float("CAPITAL_MEMECOIN_USD", 500.0)
        cap_stable = TradeSettingsService.get_cached_float("CAPITAL_STABLECOIN_USD", 6500.0)
        cap_margin = TradeSettingsService.get_cached_float("CAPITAL_MARGIN_USD", 3000.0)
        bucket_caps = {
            "MEMECOIN": cap_meme,
            "STABLECOIN": cap_stable,
            "MARGIN": cap_margin,
        }

        buckets_summary: Dict[str, Dict[str, Any]] = {}
        for b_name, b_cap in bucket_caps.items():
            b_open = [p for p in open_positions if (p.capital_bucket or "STABLECOIN").upper() == b_name]
            b_closed = [p for p in all_positions if p.status in ("CLOSED_TP", "CLOSED_SL", "CLOSED_MANUAL") and (p.capital_bucket or "STABLECOIN").upper() == b_name]

            used_margin = sum(float(p.allocated_margin_usd) for p in b_open)
            unrealized = sum(float(p.unrealized_pnl_usd) for p in b_open)
            realized = sum(float(p.realized_pnl_usd or 0.0) for p in b_closed)
            net_profit = round(realized + unrealized, 4)
            avail_cash = round(max(0.0, b_cap + realized - used_margin), 4)
            curr_equity = round(b_cap + net_profit, 4)
            b_roi = round((net_profit / b_cap * 100.0), 2) if b_cap > 0 else 0.0
            b_wins = sum(1 for p in b_closed if float(p.realized_pnl_usd or 0.0) >= 0.0)
            b_losses = sum(1 for p in b_closed if float(p.realized_pnl_usd or 0.0) < 0.0)
            b_total_closed = b_wins + b_losses
            b_winrate = round((b_wins / b_total_closed * 100.0), 2) if b_total_closed > 0 else 0.0

            buckets_summary[b_name] = {
                "allocated_capital_usd": round(b_cap, 2),
                "used_margin_usd": round(used_margin, 2),
                "available_cash_usd": round(avail_cash, 2),
                "realized_pnl_usd": round(realized, 4),
                "unrealized_pnl_usd": round(unrealized, 4),
                "net_profit_usd": net_profit,
                "current_equity_usd": round(curr_equity, 2),
                "roi_pct": b_roi,
                "open_positions_count": len(b_open),
                "win_trades": b_wins,
                "loss_trades": b_losses,
                "win_rate_pct": b_winrate,
            }

        combined_wins = sum(b["win_trades"] for b in buckets_summary.values())
        combined_losses = sum(b["loss_trades"] for b in buckets_summary.values())
        combined_realized = round(sum(b["realized_pnl_usd"] for b in buckets_summary.values()), 4)
        combined_unrealized = round(sum(b["unrealized_pnl_usd"] for b in buckets_summary.values()), 4)
        combined_net_profit = round(combined_realized + combined_unrealized, 4)
        combined_used_margin = round(sum(float(p.allocated_margin_usd) for p in open_positions), 2)

        total_closed = combined_wins + combined_losses
        winrate = round((combined_wins / total_closed * 100), 2) if total_closed > 0 else 0.0

        # Synchronize portfolio DB record with accurate aggregated PnL and trade counts
        portfolio.realized_pnl_usd = Decimal(str(combined_realized))
        portfolio.unrealized_pnl_usd = Decimal(str(combined_unrealized))
        portfolio.win_trades = combined_wins
        portfolio.loss_trades = combined_losses
        portfolio.total_trades = total_closed + len(open_positions)
        portfolio.total_equity_usd = portfolio.initial_balance_usd + portfolio.realized_pnl_usd + portfolio.unrealized_pnl_usd
        portfolio.cash_balance_usd = max(Decimal("0.0"), portfolio.total_equity_usd - sum((p.allocated_margin_usd for p in open_positions), Decimal("0.0")) - portfolio.unrealized_pnl_usd)
        await self.session.commit()

        init_bal = float(portfolio.initial_balance_usd)
        roi_pct = round(((float(portfolio.total_equity_usd) - init_bal) / init_bal * 100), 2) if init_bal > 0 else 0.0
        combined_net_profit = round(combined_realized + combined_unrealized, 4)
        combined_used_margin = round(sum(float(p.allocated_margin_usd) for p in open_positions), 2)

        # Compute worst-case SL risk (excluding free-rolled positions where SL >= Entry)
        open_sl_risk_usd = 0.0
        free_rolled_count = 0
        for op in open_positions:
            op_entry = float(op.entry_price or 0.0)
            op_sl = float(op.stop_loss_price or 0.0)
            is_free_rolled = (
                op_entry > 0 and op_sl > 0 and (
                    (op.direction == "LONG" and op_sl >= op_entry)
                    or (op.direction == "SHORT" and op_sl <= op_entry)
                )
            )
            if is_free_rolled:
                free_rolled_count += 1
            else:
                op_sl_dist = abs(op_entry - op_sl) / op_entry if (op_entry > 0 and op_sl > 0) else 0.04
                open_sl_risk_usd += float(op.allocated_margin_usd or 0.0) * op_sl_dist

        reserve_pct = TradeSettingsService.get_cached_float("RESERVE_CAPITAL_PCT", 35.0)
        max_sl_risk_pct = TradeSettingsService.get_cached_float("MAX_PORTFOLIO_SL_RISK_PCT", 10.0)
        total_eq_f = float(portfolio.total_equity_usd or 1500.0)
        reserve_usd = round(total_eq_f * (reserve_pct / 100.0), 2)
        open_sl_risk_pct = round((open_sl_risk_usd / total_eq_f) * 100.0, 2) if total_eq_f > 0 else 0.0

        from src.modules.risk.macro_sensor import macro_sensor
        regime_info = await macro_sensor.evaluate_market_regime_limits(self.session)

        return {
            "portfolio_name": portfolio.name,
            "initial_balance_usd": init_bal,
            "cash_balance_usd": float(portfolio.cash_balance_usd),
            "total_equity_usd": float(portfolio.total_equity_usd),
            "unrealized_pnl_usd": combined_unrealized,
            "realized_pnl_usd": combined_realized,
            "net_profit_usd": combined_net_profit,
            "roi_pct": roi_pct,
            "peak_equity_usd": float(portfolio.peak_equity_usd),
            "max_drawdown_pct": float(portfolio.max_drawdown_pct),
            "total_trades": portfolio.total_trades,
            "win_trades": portfolio.win_trades,
            "loss_trades": portfolio.loss_trades,
            "win_rate_pct": winrate,
            "open_positions_count": len(open_positions),
            "buckets": buckets_summary,
            "risk_budget": {
                "reserve_capital_pct": reserve_pct,
                "reserve_capital_usd": reserve_usd,
                "open_sl_risk_usd": round(open_sl_risk_usd, 2),
                "open_sl_risk_pct": open_sl_risk_pct,
                "max_portfolio_sl_risk_pct": max_sl_risk_pct,
                "free_rolled_positions_count": free_rolled_count,
                "market_regime": regime_info["regime"],
                "regime_reason": regime_info["reason"],
                "max_open_positions": regime_info["max_open_positions"],
                "max_extra_elite_slots": regime_info["max_extra_elite_slots"],
                "daily_llm_regime": regime_info["daily_llm_regime"],
                "daily_bucket_weights": regime_info["daily_bucket_weights"],
            },
            "combined": {
                "total_capital_usd": round(sum(bucket_caps.values()), 2),
                "used_margin_usd": combined_used_margin,
                "realized_pnl_usd": round(combined_realized, 4),
                "unrealized_pnl_usd": round(combined_unrealized, 4),
                "net_profit_usd": combined_net_profit,
                "total_equity_usd": float(portfolio.total_equity_usd),
                "roi_pct": roi_pct,
                "win_trades": portfolio.win_trades,
                "loss_trades": portfolio.loss_trades,
                "win_rate_pct": winrate,
            },
            "open_positions": [
                {
                    "id": p.id,
                    "plan_id": p.plan_id,
                    "symbol": p.symbol,
                    "direction": p.direction,
                    "capital_bucket": p.capital_bucket or "STABLECOIN",
                    "quantity": float(p.quantity),
                    "entry_price": float(p.entry_price),
                    "current_price": float(p.current_price),
                    "allocated_margin_usd": float(p.allocated_margin_usd),
                    "unrealized_pnl_usd": float(p.unrealized_pnl_usd),
                    "unrealized_pnl_pct": float(p.unrealized_pnl_pct),
                    "fees_paid_usd": float(p.fees_paid_usd),
                    "status": p.status,
                    "opened_at": p.opened_at.isoformat() if p.opened_at else None,
                }
                for p in open_positions
            ],
            "recent_closed_positions": [
                {
                    "id": p.id,
                    "symbol": p.symbol,
                    "direction": p.direction,
                    "capital_bucket": p.capital_bucket or "STABLECOIN",
                    "entry_price": float(p.entry_price),
                    "current_price": float(p.current_price),
                    "allocated_margin_usd": float(p.allocated_margin_usd),
                    "realized_pnl_usd": float(p.realized_pnl_usd or 0.0),
                    "status": p.status,
                    "fees_paid_usd": float(p.fees_paid_usd),
                    "closed_at": p.closed_at.isoformat() if p.closed_at else None,
                }
                for p in closed_positions
            ],
        }

    async def reset_portfolio(self, initial_balance: float = 10000.0) -> Portfolio:
        """Reset virtual portfolio back to clean $10,000 USD balance."""
        portfolio = await self.get_or_create_portfolio()
        portfolio.initial_balance_usd = Decimal(str(initial_balance))
        portfolio.cash_balance_usd = Decimal(str(initial_balance))
        portfolio.realized_pnl_usd = Decimal("0.0000")
        portfolio.unrealized_pnl_usd = Decimal("0.0000")
        portfolio.total_equity_usd = Decimal(str(initial_balance))
        portfolio.peak_equity_usd = Decimal(str(initial_balance))
        portfolio.max_drawdown_pct = Decimal("0.0000")
        portfolio.win_trades = 0
        portfolio.loss_trades = 0
        portfolio.total_trades = 0

        # Preserve all historical positions (never delete trading history); mark OPEN ones as CLOSED_RESET
        from sqlalchemy import update
        await self.session.execute(
            update(PaperPosition)
            .where(
                PaperPosition.portfolio_id == portfolio.id,
                PaperPosition.status == "OPEN",
            )
            .values(
                status="CLOSED_RESET",
                closed_at=datetime.now(timezone.utc),
            )
        )

        await self.session.commit()
        await self.session.refresh(portfolio)
        logger.info("paper_portfolio_reset_success", initial_balance=initial_balance)
        return portfolio
