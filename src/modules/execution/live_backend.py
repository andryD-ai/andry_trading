"""Live execution backend (phase B): Bybit spot / OKX spot, long-only.

Same interface as PaperExecutionBackend, so plan tracking, the risk gate and sizing are shared:
- sizing / risk checks run through PaperTradingSimulator.size_new_entry on a dedicated ledger portfolio
  "LIVE_<ACCOUNT_GROUP>" (positions mirrored from real fills, so slots / loss limits / drawdown apply identically);
- each entry tranche = one post-only limit BUY with take-profit + stop attached on the exchange;
- CANARY mode caps every order at LIVE_CANARY_MAX_ORDER_USD and LIVE_CANARY_MAX_ORDERS_PER_DAY;
- if a stop cannot be (re)placed the position is flattened at market immediately.
"""
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import ExchangeAccount, ExchangeOrder, PaperPosition, TrackedTradingPlan
from src.integrations.exchanges.base import ExchangeError, LiveSpotClient, ProtectiveOrders
from src.modules.execution.accounts import account_group_for_bucket
from src.modules.execution.backend import entry_tranche_prices
from src.modules.execution.paper_simulator import PaperTradingSimulator, resolve_capital_bucket
from src.modules.settings.service import TradeSettingsService

logger = get_logger("live_execution_backend")

SUPPORTED_LIVE_EXCHANGES = {"BYBIT", "OKX"}
STOP_LIMIT_BUFFER = Decimal("0.015")  # stop limit price 1.5% beyond the trigger so it still fills on a gap


def live_portfolio_name(account_group: str) -> str:
    return f"LIVE_{account_group}"


def build_client(account: ExchangeAccount) -> LiveSpotClient:
    """Instantiate the venue client from an encrypted exchange_accounts row."""
    from src.modules.exchange_accounts.crypto import decrypt_secret

    key = decrypt_secret(account.api_key_encrypted)
    secret = decrypt_secret(account.api_secret_encrypted)
    name = (account.exchange_name or "").upper()
    if name == "BYBIT":
        from src.integrations.exchanges.bybit import BybitSpotClient
        return BybitSpotClient(key, secret, environment="testnet" if account.is_testnet else "mainnet")
    if name == "OKX":
        from src.integrations.exchanges.okx import OKXSpotClient
        passphrase = decrypt_secret(account.passphrase_encrypted) if account.passphrase_encrypted else ""
        return OKXSpotClient(key, secret, passphrase, demo=bool(account.is_testnet))
    raise ValueError(f"Live execution not supported for {name}")


STABLE_ASSETS = {"USDT", "USDC", "FDUSD", "DAI", "TUSD", "USDE"}


async def liquidate_live_account(client: LiveSpotClient, protected_assets) -> Dict[str, list]:
    """Kill switch on a live account:
    1. Close all isolated linear short positions FIRST (even for protected assets, since shorts carry active liability).
    2. Cancel every open spot order (incl. TP/SL), then market-sell all free spot balances
       except stablecoins and operator-protected long-term holdings.
    """
    protected = {a.upper() for a in protected_assets}
    sold, skipped, failed = [], [], []
    if getattr(client, "supports_isolated_linear_shorts", False):
        try:
            await client.cancel_all_linear_orders()
        except Exception as exc:
            logger.error("kill_switch_cancel_all_linear_failed", exchange=client.exchange, error=str(exc))
        try:
            for lp in await client.list_linear_positions():
                if lp.side == "Sell" and lp.size > 0:
                    try:
                        await client.close_linear_short_market(
                            lp.symbol, lp.size, f"KILLSH{lp.symbol[:8]}{uuid.uuid4().hex[:6]}"
                        )
                        sold.append({"asset": f"{lp.symbol}:SHORT", "quantity": str(lp.size)})
                    except Exception as exc:
                        failed.append({"asset": f"{lp.symbol}:SHORT", "error": str(exc)[:200]})
        except Exception as exc:
            failed.append({"asset": "LINEAR_POSITIONS", "error": str(exc)[:200]})
    try:
        await client.cancel_all_open_orders()
    except Exception as exc:
        logger.error("kill_switch_cancel_all_failed", exchange=client.exchange, error=str(exc))
    try:
        balances = await client.list_balances()
    except Exception as exc:
        return {"sold": sold, "skipped": skipped, "failed": [{"error": str(exc)}]}
    for asset, free in balances.items():
        if asset in STABLE_ASSETS:
            continue
        if asset in protected:
            skipped.append({"asset": asset, "free": str(free), "reason": "PROTECTED"})
            continue
        symbol = f"{asset}/USDT"
        try:
            rules = await client.get_symbol_rules(symbol)
            qty = rules.round_qty(float(free))
            if qty <= 0 or qty < rules.min_qty:
                skipped.append({"asset": asset, "free": str(free), "reason": "BELOW_MIN_ORDER_SIZE"})
                continue
            await client.market_sell(symbol, qty, f"KILL{asset}{uuid.uuid4().hex[:8]}")
            sold.append({"asset": asset, "quantity": str(qty)})
        except Exception as exc:
            failed.append({"asset": asset, "error": str(exc)[:200]})
    logger.critical("kill_switch_live_liquidation", exchange=client.exchange, sold=len(sold), failed=len(failed))
    return {"sold": sold, "skipped": skipped, "failed": failed}


def _notify_live_error_bg(source: str, error: str, symbol: Optional[str] = None) -> None:
    """Schedule a rate-limited Telegram error alert without blocking or failing live execution."""
    import asyncio
    try:
        from src.modules.telegram.router import telegram_service
        loop = asyncio.get_running_loop()
        loop.create_task(telegram_service.notify_system_error(source, error, symbol=symbol, cooldown_seconds=300))
    except Exception:
        pass


class LiveExecutionBackend:
    mode = "LIVE"

    def __init__(self, session: AsyncSession, account: ExchangeAccount, client: Optional[LiveSpotClient] = None,
                 canary: bool = True):
        self.session = session
        self.account = account
        self.account_group = account.account_group
        self.exchange = (account.exchange_name or "").upper()
        self.client = client or build_client(account)
        self.canary = canary
        self.portfolio_name = live_portfolio_name(self.account_group)
        self.sim = PaperTradingSimulator(session, portfolio_name=self.portfolio_name)

    # ------------------------------------------------------------------ helpers

    async def _ensure_portfolio(self):
        portfolio = await self.sim.get_or_create_portfolio()
        cap = Decimal(str(TradeSettingsService.get_cached_float("TRADING_CAPITAL_USD", 1500.0)))
        if portfolio.total_trades == 0 and portfolio.initial_balance_usd != cap:
            portfolio.initial_balance_usd = portfolio.cash_balance_usd = portfolio.total_equity_usd = portfolio.peak_equity_usd = cap
            await self.session.commit()
        return portfolio

    async def open_entry_orders(self, plan_id: int) -> List[ExchangeOrder]:
        return list((await self.session.execute(
            select(ExchangeOrder).where(
                ExchangeOrder.portfolio_name == self.portfolio_name, ExchangeOrder.plan_id == plan_id,
                ExchangeOrder.purpose == "ENTRY", ExchangeOrder.status.in_(["NEW", "PARTIALLY_FILLED"]),
            ).order_by(ExchangeOrder.tranche)
        )).scalars().all())

    async def _orders_today(self) -> int:
        start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        return int((await self.session.execute(
            select(func.count(ExchangeOrder.id)).where(
                ExchangeOrder.execution_mode == "LIVE", ExchangeOrder.purpose == "ENTRY", ExchangeOrder.created_at >= start)
        )).scalar() or 0)

    async def entries_allowed(self, plan: TrackedTradingPlan) -> Tuple[bool, Optional[str]]:
        from src.modules.risk.entry_gate import evaluate_entry_gate
        from src.modules.risk.risk_state import symbol_paused

        if plan.direction.upper() != "BULLISH":
            if not TradeSettingsService.get_cached_bool("LIVE_SHORTS_ENABLED", False):
                return False, "LIVE_SHORTS_DISABLED"
            if not getattr(self.client, "supports_isolated_linear_shorts", False):
                return False, "LIVE_SHORT_REQUIRES_BYBIT_LINEAR"
        if symbol_paused(plan.symbol):
            return False, "RECONCILIATION_PAUSE"
        portfolio = await self._ensure_portfolio()
        t_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
        bucket = resolve_capital_bucket(plan.symbol, plan.asset_class, plan.execution_strategy, plan.direction, t_mode)
        gate = await evaluate_entry_gate(self.session, portfolio, is_meme=bucket == "MEMECOIN", symbol=plan.symbol,
                                         strategy=plan.execution_strategy)
        return gate.allowed, gate.reason

    # ------------------------------------------------------------------ entries

    async def place_entry_orders(self, plan: TrackedTradingPlan, market_price: float,
                                 risk_pct_cap: Optional[float] = None, notional_cap: Optional[float] = None) -> List[ExchangeOrder]:
        existing = await self.open_entry_orders(plan.id)
        if existing:
            return existing
        portfolio = await self._ensure_portfolio()
        if await self.sim.get_open_position_for_plan(plan.id, portfolio):
            return []
        is_short = plan.direction.upper() == "BEARISH"
        if is_short:
            if not TradeSettingsService.get_cached_bool("LIVE_SHORTS_ENABLED", False):
                return []
            if not getattr(self.client, "supports_isolated_linear_shorts", False):
                return []
        if self.canary:
            max_orders = int(TradeSettingsService.get_cached_float("LIVE_CANARY_MAX_ORDERS_PER_DAY", 5))
            if await self._orders_today() >= max_orders:
                logger.warning("live_canary_daily_order_cap_reached", plan_code=plan.plan_code, cap=max_orders)
                return []
            canary_cap = TradeSettingsService.get_cached_float("LIVE_CANARY_MAX_ORDER_USD", 15.0)
            notional_cap = min(notional_cap, canary_cap) if notional_cap is not None else canary_cap

        prices = entry_tranche_prices(plan, float(market_price))
        blended = sum(prices) / len(prices)
        sizing, reason = await self.sim.size_new_entry(plan, blended, portfolio=portfolio,
                                                       risk_pct_cap=risk_pct_cap, notional_cap=notional_cap)
        if sizing is None:
            logger.info("live_entry_not_placed", plan_code=plan.plan_code, reason=reason)
            return []
        # Never exceed what is really free on the exchange account
        from src.modules.execution.paper_simulator import margin_leverage_for_bucket
        lev = margin_leverage_for_bucket(sizing.bucket)
        try:
            if is_short:
                await self.client.ensure_isolated_1x_short(plan.symbol, leverage=lev)
                rules = await self.client.get_linear_symbol_rules(plan.symbol)
            else:
                rules = await self.client.get_symbol_rules(plan.symbol)
            free_usdt = await self.client.get_free_balance("USDT")
        except ExchangeError as exc:
            logger.warning("live_entry_precheck_failed", plan_code=plan.plan_code, error=str(exc))
            _notify_live_error_bg(f"{self.exchange}_PRECHECK", str(exc), symbol=plan.symbol)
            return []
        total = min(sizing.allocated_usd, free_usdt)
        effective_lev = Decimal(str(lev)) if is_short else Decimal("1")
        if len(prices) == 2 and (total / 2) * effective_lev < rules.min_notional * Decimal("1.05"):
            prices = [prices[0]]
        parts = [total] if len(prices) == 1 else [(total / 2).quantize(Decimal("0.01")), total - (total / 2).quantize(Decimal("0.01"))]

        orders: List[ExchangeOrder] = []
        for idx, (px_f, margin_part) in enumerate(zip(prices, parts), start=1):
            price = rules.round_price(px_f, "SELL" if is_short else "BUY")
            order_notional = margin_part * effective_lev
            qty = rules.round_qty(float(order_notional / price))
            if not rules.valid(qty, price):
                logger.info("live_tranche_below_exchange_minimum", plan_code=plan.plan_code, qty=str(qty), price=str(price))
                continue
            tp = rules.round_price(float(plan.take_profit_1), "BUY" if is_short else "SELL")
            stop_trigger = rules.round_price(float(plan.stop_loss), "BUY" if is_short else "SELL")
            stop_limit = rules.round_price(float(Decimal(str(plan.stop_loss)) * (Decimal("1") - STOP_LIMIT_BUFFER)), "BUY")
            cid = f"P{plan.id}T{idx}{uuid.uuid4().hex[:10]}"
            row = ExchangeOrder(
                execution_mode="LIVE", account_group=self.account_group, exchange=self.exchange,
                portfolio_name=self.portfolio_name, plan_id=plan.id, capital_bucket=sizing.bucket, purpose="ENTRY",
                tranche=idx, symbol=plan.symbol, side="SELL" if is_short else "BUY",
                order_type=f"LIMIT_MAKER_LINEAR_{lev}X_ISO" if is_short else "LIMIT_MAKER",
                price=price, quantity=qty,
                notional_usd=margin_part.quantize(Decimal("0.0001")), status="NEW", client_order_id=cid,
            )
            try:
                if is_short:
                    state = await self.client.place_linear_short_with_protection(
                        plan.symbol, price, qty, tp, stop_trigger, cid
                    )
                else:
                    state = await self.client.place_entry_with_protection(
                        plan.symbol, price, qty, tp, stop_trigger, stop_limit, cid
                    )
            except ExchangeError as exc:
                row.status, row.cancel_reason = "REJECTED", str(exc)[:128]
                self.session.add(row)
                logger.warning("live_entry_rejected", plan_code=plan.plan_code, error=str(exc), code=exc.code)
                _notify_live_error_bg(f"{self.exchange}_ORDER_REJECTED", str(exc), symbol=plan.symbol)
                continue
            row.exchange_order_id = state.order_id
            self.session.add(row)
            orders.append(row)
        await self.session.commit()
        if orders:
            logger.info("live_entry_orders_placed", plan_code=plan.plan_code, exchange=self.exchange,
                        tranches=[(str(o.price), str(o.quantity)) for o in orders], canary=self.canary)
        return orders

    async def sync_entry_orders(self, plan: TrackedTradingPlan, market_price: float,
                                low: Optional[float] = None, high: Optional[float] = None) -> Optional[PaperPosition]:
        """Poll the exchange for each resting entry; mirror new fills into the LIVE ledger position."""
        portfolio = await self._ensure_portfolio()
        for order in await self.open_entry_orders(plan.id):
            is_short = order.side == "SELL"
            try:
                if is_short:
                    state = await self.client.get_linear_order(
                        order.symbol, order_id=order.exchange_order_id, client_order_id=order.client_order_id
                    )
                else:
                    state = await self.client.get_order(
                        order.symbol, order_id=order.exchange_order_id, client_order_id=order.client_order_id
                    )
            except ExchangeError as exc:
                logger.warning("live_order_status_failed", client_order_id=order.client_order_id, error=str(exc))
                continue
            new_fill = state.filled_qty - (order.filled_qty or Decimal("0"))
            if new_fill > 0 and state.avg_price:
                notional = (new_fill * state.avg_price).quantize(Decimal("0.0001"))
                pos = await self.sim.fill_entry(plan, float(state.avg_price), notional, "MAKER", order.capital_bucket, portfolio)
                order.filled_qty = state.filled_qty
                order.avg_fill_price = state.avg_price
                order.fee_usd = state.fee_quote
                order.position_id = pos.id
                order.filled_at = datetime.now(timezone.utc)
            if state.status == "FILLED":
                order.status = "FILLED"
            elif state.status == "PARTIALLY_FILLED":
                order.status = "PARTIALLY_FILLED"
                await self._protect_partial_fill(order)
            elif state.status in ("CANCELED", "REJECTED"):
                order.status = "CANCELED" if state.status == "CANCELED" else "REJECTED"
                order.cancel_reason = (state.reject_reason or state.status)[:128]
                if (order.filled_qty or 0) > 0:
                    await self._protect_partial_fill(order)
        await self.session.commit()
        return await self.sim.get_open_position_for_plan(plan.id, portfolio)

    async def _protect_partial_fill(self, order: ExchangeOrder) -> None:
        """
        Venues activate the attached stop only after a FULL fill. If an entry is partially filled for longer than
        LIVE_PARTIAL_FILL_MAX_SECONDS, cancel the remainder so the attached protection covers exactly the filled part;
        if it is still not protected, flatten.
        """
        first_fill = order.filled_at or datetime.now(timezone.utc)
        max_wait = TradeSettingsService.get_cached_float("LIVE_PARTIAL_FILL_MAX_SECONDS", 60.0)
        if order.status == "PARTIALLY_FILLED" and (datetime.now(timezone.utc) - first_fill).total_seconds() < max_wait:
            return
        is_short = order.side == "SELL"
        try:
            if order.status == "PARTIALLY_FILLED":
                if is_short:
                    await self.client.cancel_linear_order(order.symbol, order_id=order.exchange_order_id)
                else:
                    await self.client.cancel_order(order.symbol, order_id=order.exchange_order_id)
                order.status = "CANCELED"
                order.cancel_reason = "PARTIAL_FILL_TIMEOUT"
            plan = await self.session.get(TrackedTradingPlan, order.plan_id)
            if is_short:
                rules = await self.client.get_linear_symbol_rules(order.symbol)
                await self.client.amend_linear_tpsl(
                    order.symbol,
                    take_profit=rules.round_price(float(plan.take_profit_1), "BUY"),
                    stop_loss=rules.round_price(float(plan.stop_loss), "BUY"),
                )
                return
            prot = await self.client.find_protective_orders(order.symbol, order.client_order_id)
            if prot.stop_order_id:
                return
            rules = await self.client.get_symbol_rules(order.symbol)
            stop_trigger = rules.round_price(float(plan.stop_loss), "SELL")
            stop_limit = rules.round_price(float(Decimal(str(plan.stop_loss)) * (Decimal("1") - STOP_LIMIT_BUFFER)), "BUY")
            await self.client.move_stop(order.symbol, ProtectiveOrders(), rules.round_qty(float(order.filled_qty)), stop_trigger, stop_limit)
        except ExchangeError as exc:
            logger.error("live_partial_fill_unprotected_flattening", client_order_id=order.client_order_id, error=str(exc))
            await self._flatten(order.symbol, Decimal(str(order.filled_qty or 0)), f"FLAT{order.id}", is_short=is_short)

    async def _flatten(self, symbol: str, qty: Decimal, client_id: str, is_short: bool = False) -> None:
        try:
            rules = await (self.client.get_linear_symbol_rules(symbol) if is_short else self.client.get_symbol_rules(symbol))
            q = rules.round_qty(float(qty))
            if q > 0:
                cid = f"{client_id}{uuid.uuid4().hex[:6]}"
                if is_short:
                    await self.client.close_linear_short_market(symbol, q, cid)
                else:
                    await self.client.market_sell(symbol, q, cid)
        except ExchangeError as exc:
            logger.critical("live_flatten_failed", symbol=symbol, is_short=is_short, error=str(exc))

    async def cancel_entry_orders(self, plan: TrackedTradingPlan, reason: str) -> int:
        n = 0
        for o in await self.open_entry_orders(plan.id):
            try:
                if o.side == "SELL":
                    await self.client.cancel_linear_order(o.symbol, order_id=o.exchange_order_id, client_order_id=o.client_order_id)
                else:
                    await self.client.cancel_order(o.symbol, order_id=o.exchange_order_id, client_order_id=o.client_order_id)
            except ExchangeError as exc:
                logger.warning("live_cancel_failed", client_order_id=o.client_order_id, error=str(exc))
                continue
            o.status, o.cancel_reason = "CANCELED", (reason or "")[:128]
            n += 1
        if n:
            await self.session.commit()
        return n

    async def cancel_all_entry_orders(self, reason: str) -> int:
        rows = (await self.session.execute(
            select(ExchangeOrder).where(ExchangeOrder.portfolio_name == self.portfolio_name, ExchangeOrder.purpose == "ENTRY",
                                        ExchangeOrder.status.in_(["NEW", "PARTIALLY_FILLED"]))
        )).scalars().all()
        n = 0
        for o in rows:
            try:
                if o.side == "SELL":
                    await self.client.cancel_linear_order(o.symbol, order_id=o.exchange_order_id, client_order_id=o.client_order_id)
                else:
                    await self.client.cancel_order(o.symbol, order_id=o.exchange_order_id, client_order_id=o.client_order_id)
                o.status, o.cancel_reason = "CANCELED", (reason or "")[:128]
                n += 1
            except ExchangeError as exc:
                logger.warning("live_cancel_failed", client_order_id=o.client_order_id, error=str(exc))
        await self.session.commit()
        return n

    # ------------------------------------------------------------------ positions

    async def _position_qty(self, plan: TrackedTradingPlan) -> Tuple[Optional[PaperPosition], Decimal]:
        pos = await self.sim.get_open_position_for_plan(plan.id)
        return pos, Decimal(str(pos.quantity)) if pos else Decimal("0")

    async def _protective_for(self, plan: TrackedTradingPlan) -> ProtectiveOrders:
        filled = (await self.session.execute(
            select(ExchangeOrder).where(ExchangeOrder.portfolio_name == self.portfolio_name, ExchangeOrder.plan_id == plan.id,
                                        ExchangeOrder.purpose == "ENTRY", ExchangeOrder.filled_qty > 0)
        )).scalars().first()
        if not filled:
            return ProtectiveOrders()
        return await self.client.find_protective_orders(plan.symbol, filled.client_order_id)

    async def update_stop(self, plan: TrackedTradingPlan, new_stop: Decimal) -> bool:
        pos, qty = await self._position_qty(plan)
        if not pos or qty <= 0:
            return False
        is_short = (pos.direction or "").upper() == "SHORT"
        try:
            if is_short:
                rules = await self.client.get_linear_symbol_rules(plan.symbol)
                await self.client.amend_linear_tpsl(plan.symbol, stop_loss=rules.round_price(float(new_stop), "BUY"))
            else:
                rules = await self.client.get_symbol_rules(plan.symbol)
                prot = await self._protective_for(plan)
                await self.client.move_stop(plan.symbol, prot, rules.round_qty(float(qty)),
                                            rules.round_price(float(new_stop), "SELL"),
                                            rules.round_price(float(Decimal(str(new_stop)) * (Decimal("1") - STOP_LIMIT_BUFFER)), "BUY"))
        except ExchangeError as exc:
            logger.error("live_stop_move_failed_flattening", plan_code=plan.plan_code, error=str(exc))
            _notify_live_error_bg(f"{self.exchange}_STOP_AMEND_FAILED", str(exc), symbol=plan.symbol)
            await self._flatten(plan.symbol, qty, f"FLAT{plan.id}", is_short=is_short)
            await self.sim.close_position_by_plan(plan.id, float(new_stop), reason="LIVE_STOP_REPLACE_FAILED")
            return False
        pos.stop_loss_price = new_stop
        await self.session.commit()
        return True

    async def close_position(self, plan: TrackedTradingPlan, exit_price: float, reason: str) -> Optional[PaperPosition]:
        """
        Exchange-side TP / SL may already have executed (then the coins are gone); otherwise cancel protection and
        close at market. The ledger position is closed at the requested price; reconciliation corrects any drift.
        """
        await self.cancel_entry_orders(plan, f"POSITION_CLOSED:{reason}")
        pos, qty = await self._position_qty(plan)
        is_short = bool(pos and (pos.direction or "").upper() == "SHORT")
        if pos and qty > 0 and not reason.upper().startswith(("HIT_TP", "HIT_STOP", "HIT_TP1_TRAILING", "HIT_BREAKEVEN")):
            if not is_short:
                try:
                    prot = await self._protective_for(plan)
                    await self.client.cancel_protective_orders(plan.symbol, prot)
                except ExchangeError as exc:
                    logger.warning("live_cancel_protection_failed", plan_code=plan.plan_code, error=str(exc))
            await self._flatten(plan.symbol, qty, f"CLS{plan.id}", is_short=is_short)
        return await self.sim.close_position_by_plan(plan.id, exit_price, reason=reason)

    async def partial_close(self, plan: TrackedTradingPlan, exit_price: float, ratio: float,
                            new_stop: Optional[float], reason: str) -> Optional[PaperPosition]:
        """Close part at market, then re-size/amend the stop for the remainder."""
        await self.cancel_entry_orders(plan, f"PARTIAL_EXIT:{reason}")
        pos, qty = await self._position_qty(plan)
        is_short = bool(pos and (pos.direction or "").upper() == "SHORT")
        if pos and qty > 0 and is_short:
            try:
                lp = await self.client.get_linear_position(plan.symbol)
            except ExchangeError:
                lp = None
            if lp is not None and lp.size < qty * Decimal("0.5"):
                logger.info("live_linear_tp_already_executed", plan_code=plan.plan_code, size=str(lp.size))
                return await self.sim.close_position_by_plan(plan.id, exit_price, reason="HIT_TP1")
            sell_qty = qty * Decimal(str(ratio))
            try:
                await self._flatten(plan.symbol, sell_qty, f"PTL{plan.id}", is_short=True)
                rules = await self.client.get_linear_symbol_rules(plan.symbol)
                stop = Decimal(str(new_stop if new_stop is not None else plan.stop_loss))
                await self.client.amend_linear_tpsl(plan.symbol, stop_loss=rules.round_price(float(stop), "BUY"))
            except ExchangeError as exc:
                logger.error("live_linear_partial_close_unprotected", plan_code=plan.plan_code, error=str(exc))
                await self._flatten(plan.symbol, qty - sell_qty, f"FLAT{plan.id}", is_short=True)
                return await self.sim.close_position_by_plan(plan.id, exit_price, reason="LIVE_PARTIAL_UNPROTECTED")
            return await self.sim.partial_close_position_by_plan(plan.id, exit_price, close_ratio=ratio,
                                                                 new_stop_loss=new_stop, reason=reason)
        if pos and qty > 0:
            # The exchange-side take-profit sells 100% at TP1: if the coins are already gone, book a full close
            base_asset = plan.symbol.replace("$", "").split("/")[0].upper()
            try:
                free_base = await self.client.get_free_balance(base_asset)
            except ExchangeError:
                free_base = qty
            if free_base < qty * Decimal("0.5"):
                logger.info("live_tp_already_executed_on_exchange", plan_code=plan.plan_code, free_base=str(free_base))
                return await self.sim.close_position_by_plan(plan.id, exit_price, reason="HIT_TP1")
            sell_qty = qty * Decimal(str(ratio))
            try:
                prot = await self._protective_for(plan)
                try:
                    await self.client.cancel_protective_orders(plan.symbol, prot)
                except ExchangeError as exc:
                    # Already triggered / gone: the coin check above decides; never sell the whole position here
                    logger.warning("live_cancel_protection_failed_partial", plan_code=plan.plan_code, error=str(exc))
                await self._flatten(plan.symbol, sell_qty, f"PTL{plan.id}")
                rules = await self.client.get_symbol_rules(plan.symbol)
                stop = Decimal(str(new_stop if new_stop is not None else plan.stop_loss))
                await self.client.move_stop(plan.symbol, ProtectiveOrders(), rules.round_qty(float(qty - sell_qty)),
                                            rules.round_price(float(stop), "SELL"),
                                            rules.round_price(float(stop * (Decimal("1") - STOP_LIMIT_BUFFER)), "BUY"))
            except ExchangeError as exc:
                logger.error("live_partial_close_unprotected_flattening", plan_code=plan.plan_code, error=str(exc))
                await self._flatten(plan.symbol, qty - sell_qty, f"FLAT{plan.id}")
                return await self.sim.close_position_by_plan(plan.id, exit_price, reason="LIVE_PARTIAL_UNPROTECTED")
        return await self.sim.partial_close_position_by_plan(plan.id, exit_price, close_ratio=ratio,
                                                             new_stop_loss=new_stop, reason=reason)
