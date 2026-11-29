"""Execution backend layer.

Decision logic (risk gate, sizing, slots, queue, when to move stops or take profit) lives in plan tracking
and the simulator's size_new_entry(); this layer only *executes*. Paper and live backends expose the same
interface, so switching DEFAULT_EXECUTION_MODE never changes trading logic.

Entry model (mirrors the exchange):
- Entries are resting post-only limit orders (LIMIT_MAKER / OKX post_only) placed when a plan is admitted.
- Split 50/50: tranche 1 at the near edge of the entry zone, tranche 2 at the zone middle. A tranche below the
  exchange minimum order size is merged into a single order at the near edge.
- A buy limit is never placed above the market (that would be a taker order): price = min(limit, market).
- Resting orders lock capital; they fill when price trades through the limit, exactly at the limit price.
- Each filled tranche is protected by the plan stop loss immediately (live: attached TP/SL / OTOCO).
"""
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import ExchangeOrder, PaperPosition, TrackedTradingPlan
from src.modules.execution.accounts import (
    account_group_for_bucket,
    exchange_for_account,
    min_notional_usd,
)
from src.modules.execution.paper_simulator import PaperTradingSimulator, resolve_capital_bucket
from src.modules.settings.service import TradeSettingsService

logger = get_logger("execution_backend")

LIVE_MODES = {"CANARY", "FULL_LIVE"}


def entry_tranche_prices(plan: TrackedTradingPlan, market_price: float) -> List[float]:
    """Post-only limit prices for the entry tranches (near edge first). Never crosses the market."""
    low = float(plan.entry_low)
    high = float(plan.entry_high)
    mid = (low + high) / 2.0
    is_bullish = plan.direction.upper() == "BULLISH"
    if is_bullish:
        prices = [min(high, market_price), min(mid, market_price)]
    else:
        prices = [max(low, market_price), max(mid, market_price)]
    single = (plan.execution_strategy or "").upper() == "MACRO_NEWS" or not TradeSettingsService.get_cached_bool("ENTRY_SPLIT_ENABLED", True)
    if single or abs(prices[0] - prices[1]) <= 1e-12:
        return [prices[0]]
    return prices


class PaperExecutionBackend:
    """Paper execution with exchange-faithful resting maker orders and capital locking."""

    mode = "PAPER"

    def __init__(self, session: AsyncSession, portfolio_name: str = "DEFAULT_PAPER"):
        self.session = session
        self.portfolio_name = portfolio_name
        self.sim = PaperTradingSimulator(session, portfolio_name=portfolio_name)

    # ------------------------------------------------------------------ queries

    async def open_entry_orders(self, plan_id: int) -> List[ExchangeOrder]:
        return list((await self.session.execute(
            select(ExchangeOrder).where(
                ExchangeOrder.portfolio_name == self.portfolio_name,
                ExchangeOrder.plan_id == plan_id,
                ExchangeOrder.purpose == "ENTRY",
                ExchangeOrder.status == "NEW",
            ).order_by(ExchangeOrder.tranche)
        )).scalars().all())

    async def entries_allowed(self, plan: TrackedTradingPlan) -> Tuple[bool, Optional[str]]:
        """Risk gate only (no sizing): may this plan keep / place resting entry orders right now?"""
        from src.modules.risk.entry_gate import evaluate_entry_gate

        t_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
        bucket = resolve_capital_bucket(plan.symbol, plan.asset_class, plan.execution_strategy, plan.direction, t_mode)
        portfolio = await self.sim.get_or_create_portfolio()
        gate = await evaluate_entry_gate(self.session, portfolio, is_meme=bucket == "MEMECOIN", symbol=plan.symbol,
                                         strategy=plan.execution_strategy)
        return gate.allowed, gate.reason

    # ------------------------------------------------------------------ entries

    async def place_entry_orders(
        self,
        plan: TrackedTradingPlan,
        market_price: float,
        risk_pct_cap: Optional[float] = None,
        notional_cap: Optional[float] = None,
    ) -> List[ExchangeOrder]:
        """Place resting maker entry orders for a plan (no-op if already on book or a position exists)."""
        existing = await self.open_entry_orders(plan.id)
        if existing:
            return existing
        portfolio = await self.sim.get_or_create_portfolio()
        if await self.sim.get_open_position_for_plan(plan.id, portfolio):
            return []

        prices = entry_tranche_prices(plan, float(market_price))
        blended = sum(prices) / len(prices)
        sizing, reason = await self.sim.size_new_entry(plan, blended, portfolio=portfolio,
                                                       risk_pct_cap=risk_pct_cap, notional_cap=notional_cap)
        if sizing is None and reason == "INSUFFICIENT_CAPITAL":
            if await self._bump_weaker_resting_plan(plan):
                sizing, reason = await self.sim.size_new_entry(plan, blended, portfolio=portfolio,
                                                               risk_pct_cap=risk_pct_cap, notional_cap=notional_cap)
        if sizing is None:
            logger.info("entry_orders_not_placed", plan_code=plan.plan_code, reason=reason)
            return []

        account = account_group_for_bucket(sizing.bucket)
        exchange = exchange_for_account(account)
        total = sizing.allocated_usd
        if len(prices) == 2 and float(total) / 2.0 < min_notional_usd(exchange):
            prices = [prices[0]]  # tranche too small for the exchange minimum: one order at the near edge
        parts = [total] if len(prices) == 1 else [(total / 2).quantize(Decimal("0.01")), total - (total / 2).quantize(Decimal("0.01"))]

        side = "BUY" if sizing.is_bullish else "SELL"
        orders: List[ExchangeOrder] = []
        for idx, (px, notional) in enumerate(zip(prices, parts), start=1):
            price_dec = Decimal(str(round(px, 8)))
            order = ExchangeOrder(
                execution_mode=self.mode,
                account_group=account,
                exchange=exchange,
                portfolio_name=self.portfolio_name,
                plan_id=plan.id,
                capital_bucket=sizing.bucket,
                purpose="ENTRY",
                tranche=idx,
                symbol=plan.symbol,
                side=side,
                order_type="LIMIT_MAKER",
                price=price_dec,
                quantity=(notional / price_dec) if price_dec > 0 else Decimal("0"),
                notional_usd=notional,
                status="NEW",
                client_order_id=f"P{plan.id}-T{idx}-{uuid.uuid4().hex[:10]}",
            )
            self.session.add(order)
            orders.append(order)
        await self.session.commit()
        logger.info("entry_orders_placed", plan_code=plan.plan_code, exchange=exchange, account=account,
                    tranches=[(float(o.price), float(o.notional_usd)) for o in orders])
        return orders

    async def sync_entry_orders(self, plan: TrackedTradingPlan, market_price: float,
                                low: Optional[float] = None, high: Optional[float] = None) -> Optional[PaperPosition]:
        """
        Fill resting entry orders the market traded through. low / high = traded range since the last check
        (a resting order fills on a touch even if price bounced back before this check). Returns the open position.
        """
        portfolio = await self.sim.get_or_create_portfolio()
        is_bullish = plan.direction.upper() == "BULLISH"
        lo = min(market_price, low) if low else market_price
        hi = max(market_price, high) if high else market_price
        filled_any = False
        for order in await self.open_entry_orders(plan.id):
            px = float(order.price)
            crossed = lo <= px if is_bullish else hi >= px
            if not crossed:
                continue
            pos = await self.sim.fill_entry(plan, px, order.notional_usd, "MAKER", order.capital_bucket, portfolio)
            from src.modules.execution.accounts import fee_rate

            order.status = "FILLED"
            order.filled_qty = order.quantity
            order.avg_fill_price = order.price
            order.fee_usd = order.notional_usd * fee_rate(order.exchange, "MAKER")
            order.position_id = pos.id
            order.filled_at = datetime.now(timezone.utc)
            filled_any = True
        if filled_any:
            await self.session.commit()
        return await self.sim.get_open_position_for_plan(plan.id, portfolio)

    async def cancel_entry_orders(self, plan: TrackedTradingPlan, reason: str) -> int:
        orders = await self.open_entry_orders(plan.id)
        for o in orders:
            o.status = "CANCELED"
            o.cancel_reason = (reason or "")[:128]
        if orders:
            await self.session.commit()
            logger.info("entry_orders_canceled", plan_code=plan.plan_code, count=len(orders), reason=reason)
        return len(orders)

    async def cancel_all_entry_orders(self, reason: str) -> int:
        orders = (await self.session.execute(
            select(ExchangeOrder).where(
                ExchangeOrder.portfolio_name == self.portfolio_name,
                ExchangeOrder.purpose == "ENTRY",
                ExchangeOrder.status == "NEW",
            )
        )).scalars().all()
        for o in orders:
            o.status = "CANCELED"
            o.cancel_reason = (reason or "")[:128]
        if orders:
            await self.session.commit()
        logger.warning("all_entry_orders_canceled", count=len(orders), reason=reason)
        return len(orders)

    async def _bump_weaker_resting_plan(self, plan: TrackedTradingPlan) -> bool:
        """Free capital for a clearly better setup by pulling the weakest resting (unfilled) plan back to the queue."""
        from src.modules.plan_tracking.service import PlanTrackingService

        def score(p: TrackedTradingPlan) -> float:
            return PlanTrackingService.compute_setup_safety_score(
                symbol=p.symbol, entry_low=float(p.entry_low), entry_high=float(p.entry_high),
                stop_loss=float(p.stop_loss), initial_price=float(p.initial_price),
                risk_reward_ratio=float(p.risk_reward_ratio or 2.0), asset_class=p.asset_class or "MAINSTREAM_ALTCOIN",
            )

        t_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
        bucket = resolve_capital_bucket(plan.symbol, plan.asset_class, plan.execution_strategy, plan.direction, t_mode)
        resting = (await self.session.execute(
            select(ExchangeOrder).where(
                ExchangeOrder.portfolio_name == self.portfolio_name,
                ExchangeOrder.purpose == "ENTRY",
                ExchangeOrder.status == "NEW",
                ExchangeOrder.capital_bucket == bucket,
                ExchangeOrder.plan_id != plan.id,
            )
        )).scalars().all()
        plan_ids = {o.plan_id for o in resting}
        if not plan_ids:
            return False
        portfolio = await self.sim.get_or_create_portfolio()
        candidates = []
        for rp in (await self.session.execute(select(TrackedTradingPlan).where(TrackedTradingPlan.id.in_(list(plan_ids))))).scalars().all():
            if rp.status != "WAITING_ENTRY":
                continue  # partially filled plans keep their remaining tranche
            if await self.sim.get_open_position_for_plan(rp.id, portfolio):
                continue
            candidates.append(rp)
        if not candidates:
            return False
        weakest = min(candidates, key=score)
        if score(plan) < score(weakest) + 5.0:
            return False
        await self.cancel_entry_orders(weakest, f"BUMPED_BY_BETTER_SETUP:{plan.plan_code}")
        logger.info("resting_plan_bumped", bumped=weakest.plan_code, by=plan.plan_code)
        return True

    # ------------------------------------------------------------------ positions

    async def update_stop(self, plan: TrackedTradingPlan, new_stop: Decimal) -> bool:
        """Move the protective stop (live: cancel + replace the OCO / attached SL; flatten if replacing fails)."""
        pos = await self.sim.get_open_position_for_plan(plan.id)
        if not pos:
            return False
        pos.stop_loss_price = new_stop
        await self.session.commit()
        return True

    async def close_position(self, plan: TrackedTradingPlan, exit_price: float, reason: str) -> Optional[PaperPosition]:
        await self.cancel_entry_orders(plan, f"POSITION_CLOSED:{reason}")
        return await self.sim.close_position_by_plan(plan.id, exit_price, reason=reason)

    async def partial_close(self, plan: TrackedTradingPlan, exit_price: float, ratio: float,
                            new_stop: Optional[float], reason: str) -> Optional[PaperPosition]:
        # Taking profit on part of the position ends the scale-in: an unfilled tranche is no longer wanted
        await self.cancel_entry_orders(plan, f"PARTIAL_EXIT:{reason}")
        return await self.sim.partial_close_position_by_plan(plan.id, exit_price, close_ratio=ratio,
                                                             new_stop_loss=new_stop, reason=reason)


class RoutingExecutionBackend:
    """
    Per-plan dispatch: a plan goes to the live backend of its account (Bybit / OKX) only when
    DEFAULT_EXECUTION_MODE is CANARY / FULL_LIVE and that exchange_accounts row has live execution enabled.
    A plan whose orders were already placed in one mode always stays in that mode (a paper position is
    never sold on the exchange, a live position is never forgotten when the mode is switched back).
    """

    mode = "ROUTED"

    def __init__(self, session: AsyncSession, portfolio_name: str = "DEFAULT_PAPER"):
        self.session = session
        self.portfolio_name = portfolio_name
        self.paper = PaperExecutionBackend(session, portfolio_name)
        self._live: dict = {}

    async def _live_backend(self, account_group: str, require_live_mode: bool = True):
        mode = TradeSettingsService.get_cached_str("DEFAULT_EXECUTION_MODE", "DRY_RUN").upper()
        if require_live_mode and mode not in LIVE_MODES:
            return None
        if account_group not in self._live:
            from src.database.models import ExchangeAccount
            from src.modules.execution.live_backend import SUPPORTED_LIVE_EXCHANGES, LiveExecutionBackend

            acct = (await self.session.execute(
                select(ExchangeAccount).where(ExchangeAccount.account_group == account_group)
            )).scalars().first()
            backend = None
            if acct and acct.is_live_execution_enabled and (acct.exchange_name or "").upper() in SUPPORTED_LIVE_EXCHANGES:
                try:
                    backend = LiveExecutionBackend(self.session, acct, canary=(mode != "FULL_LIVE"))
                except Exception as exc:
                    logger.error("live_backend_init_failed", account_group=account_group, error=str(exc))
            self._live[account_group] = backend
        return self._live[account_group]

    async def _for_plan(self, plan: TrackedTradingPlan):
        last = (await self.session.execute(
            select(ExchangeOrder).where(ExchangeOrder.plan_id == plan.id).order_by(ExchangeOrder.id.desc()).limit(1)
        )).scalars().first()
        t_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
        group = account_group_for_bucket(resolve_capital_bucket(plan.symbol, plan.asset_class, plan.execution_strategy,
                                                                plan.direction, t_mode))
        if last is not None:
            if last.execution_mode == "LIVE":
                return await self._live_backend(last.account_group, require_live_mode=False) or self.paper
            return self.paper
        if await self.paper.sim.get_open_position_for_plan(plan.id):
            return self.paper
        return await self._live_backend(group) or self.paper

    async def _plan(self, plan_id: int) -> Optional[TrackedTradingPlan]:
        return await self.session.get(TrackedTradingPlan, plan_id)

    async def open_entry_orders(self, plan_id: int):
        plan = await self._plan(plan_id)
        return await (await self._for_plan(plan)).open_entry_orders(plan_id) if plan else []

    async def entries_allowed(self, plan):
        return await (await self._for_plan(plan)).entries_allowed(plan)

    async def place_entry_orders(self, plan, market_price, **caps):
        return await (await self._for_plan(plan)).place_entry_orders(plan, market_price, **caps)

    async def sync_entry_orders(self, plan, market_price, low=None, high=None):
        return await (await self._for_plan(plan)).sync_entry_orders(plan, market_price, low, high)

    async def cancel_entry_orders(self, plan, reason):
        return await (await self._for_plan(plan)).cancel_entry_orders(plan, reason)

    async def update_stop(self, plan, new_stop):
        return await (await self._for_plan(plan)).update_stop(plan, new_stop)

    async def close_position(self, plan, exit_price, reason):
        return await (await self._for_plan(plan)).close_position(plan, exit_price, reason)

    async def partial_close(self, plan, exit_price, ratio, new_stop, reason):
        return await (await self._for_plan(plan)).partial_close(plan, exit_price, ratio, new_stop, reason)

    async def cancel_all_entry_orders(self, reason: str) -> int:
        total = await self.paper.cancel_all_entry_orders(reason)
        from src.modules.execution.accounts import ACCOUNT_MEME, ACCOUNT_STABLE_MARGIN
        for group in (ACCOUNT_STABLE_MARGIN, ACCOUNT_MEME):
            live = await self._live_backend(group, require_live_mode=False)
            if live is not None:
                total += await live.cancel_all_entry_orders(reason)
        return total


def get_execution_backend(session: AsyncSession, portfolio_name: str = "DEFAULT_PAPER") -> RoutingExecutionBackend:
    """Execution backend for plan tracking / worker / kill switch (routes each plan to paper or live)."""
    return RoutingExecutionBackend(session, portfolio_name=portfolio_name)
