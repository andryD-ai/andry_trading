"""Paper Trading Simulator Engine managing virtual NAV, order fills, fees, slippage, and equity."""
from datetime import datetime, timezone
from decimal import Decimal
import uuid
from typing import Dict, Any, List, Optional
from sqlalchemy import select, update, desc, func
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import Portfolio, PaperPosition, PaperOrder, TrackedTradingPlan

logger = get_logger("paper_simulator")

# Exchange fee & slippage constants
MAKER_FEE_RATE = Decimal("0.0002")  # 0.02%
TAKER_FEE_RATE = Decimal("0.0004")  # 0.04%
DEFAULT_SLIPPAGE_RATE = Decimal("0.0005")  # 0.05%


class PaperTradingSimulator:
    """Virtual exchange execution and NAV portfolio tracking engine."""

    def __init__(self, session: Optional[AsyncSession] = None):
        self._session = session

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("Database session not bound to PaperTradingSimulator")
        return self._session

    async def get_or_create_portfolio(self, name: str = "DEFAULT_PAPER") -> Portfolio:
        """Fetch active portfolio or initialize fresh $10,000 USD virtual fund."""
        stmt = select(Portfolio).where(Portfolio.name == name)
        res = await self.session.execute(stmt)
        portfolio = res.scalars().first()

        if not portfolio:
            portfolio = Portfolio(
                name=name,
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
            logger.info("paper_portfolio_initialized", name=name, initial_balance=10000.0)

        return portfolio

    async def execute_plan_entry(
        self,
        plan: TrackedTradingPlan,
        current_price: float,
    ) -> Optional[PaperPosition]:
        """Simulate market entry fill with fee and slippage when a plan triggers entry."""
        portfolio = await self.get_or_create_portfolio()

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

        # Sizing calculation based on strategy and asset class
        is_meme = "MEME" in (plan.asset_class or "").upper() or "SNIP" in (plan.execution_strategy or "").upper()
        if is_meme:
            # Micro-ticket $30 - $50 for meme
            target_usd = Decimal("50.0000")
        else:
            # 1% to 5% of equity for mainstream swing
            alloc_pct = (plan.allocation_pct or Decimal("5.0")) / Decimal("100.0")
            target_usd = portfolio.total_equity_usd * alloc_pct
            target_usd = min(target_usd, Decimal("500.0000"))

        # Cannot exceed 50% available cash
        max_allowed_cash = portfolio.cash_balance_usd * Decimal("0.5")
        allocated_usd = min(target_usd, max_allowed_cash)
        if allocated_usd < Decimal("10.0000"):
            logger.warning("paper_entry_skipped_insufficient_cash", symbol=plan.symbol, cash=float(portfolio.cash_balance_usd))
            return None

        # Direction and slippage calculation
        is_bullish = plan.direction.upper() == "BULLISH"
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
            status = "CLOSED_SL" if "SL" in reason.upper() else "CLOSED_MANUAL"

        pos.status = status
        pos.closed_at = datetime.now(timezone.utc)
        pos.fees_paid_usd = total_trade_fees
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

    async def get_portfolio_summary(self) -> Dict[str, Any]:
        """Return formatted summary of virtual NAV, win rate, open positions, and ledger."""
        portfolio = await self.get_or_create_portfolio()

        # Fetch open positions
        stmt_open = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.status == "OPEN",
        ).order_by(desc(PaperPosition.opened_at))
        open_positions = (await self.session.execute(stmt_open)).scalars().all()

        # Fetch recent closed positions
        stmt_closed = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.status.in_(["CLOSED_TP", "CLOSED_SL", "CLOSED_MANUAL"]),
        ).order_by(desc(PaperPosition.closed_at)).limit(20)
        closed_positions = (await self.session.execute(stmt_closed)).scalars().all()

        total_closed = portfolio.win_trades + portfolio.loss_trades
        winrate = round((portfolio.win_trades / total_closed * 100), 2) if total_closed > 0 else 0.0
        roi_pct = round(((float(portfolio.total_equity_usd) - float(portfolio.initial_balance_usd)) / float(portfolio.initial_balance_usd) * 100), 2)

        return {
            "portfolio_name": portfolio.name,
            "initial_balance_usd": float(portfolio.initial_balance_usd),
            "cash_balance_usd": float(portfolio.cash_balance_usd),
            "total_equity_usd": float(portfolio.total_equity_usd),
            "unrealized_pnl_usd": float(portfolio.unrealized_pnl_usd),
            "realized_pnl_usd": float(portfolio.realized_pnl_usd),
            "roi_pct": roi_pct,
            "peak_equity_usd": float(portfolio.peak_equity_usd),
            "max_drawdown_pct": float(portfolio.max_drawdown_pct),
            "total_trades": portfolio.total_trades,
            "win_trades": portfolio.win_trades,
            "loss_trades": portfolio.loss_trades,
            "win_rate_pct": winrate,
            "open_positions_count": len(open_positions),
            "open_positions": [
                {
                    "id": p.id,
                    "plan_id": p.plan_id,
                    "symbol": p.symbol,
                    "direction": p.direction,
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
                    "entry_price": float(p.entry_price),
                    "current_price": float(p.current_price),
                    "allocated_margin_usd": float(p.allocated_margin_usd),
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

        # Close all open positions as reset
        stmt_open = select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.id,
            PaperPosition.status == "OPEN",
        )
        open_positions = (await self.session.execute(stmt_open)).scalars().all()
        for p in open_positions:
            p.status = "CLOSED_MANUAL"
            p.closed_at = datetime.now(timezone.utc)

        await self.session.commit()
        await self.session.refresh(portfolio)
        logger.info("paper_portfolio_reset_success", initial_balance=initial_balance)
        return portfolio
