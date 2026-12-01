"""Live reconciliation (every 30s while a live mode is active): the exchange is the source of truth.

Checks per live-enabled account:
1. Resting ledger entry orders that the exchange no longer knows (status UNKNOWN) -> marked, symbol paused.
2. Ledger position quantity vs the exchange total balance of the base asset:
   - exchange holds clearly LESS  -> coins left outside the bot's control (TP / SL executed or manual sale)
   - exchange holds clearly MORE  -> an unexpected fill / unprotected coins
   Either way the symbol is paused (no new entries) and an alert is sent; an operator resets with /cb reset.
Holdings in KILL_SWITCH_PROTECTED_ASSETS are ignored (long-term coins the bot never trades).
"""
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import ExchangeAccount, ExchangeOrder, PaperPosition, Portfolio
from src.integrations.exchanges.base import ExchangeError, LiveSpotClient
from src.modules.settings.service import TradeSettingsService

logger = get_logger("live_reconciliation")

QTY_TOLERANCE = Decimal("0.02")  # 2% (fees in base asset, rounding)


async def reconcile_account(session: AsyncSession, account: ExchangeAccount,
                            client: Optional[LiveSpotClient] = None) -> Dict[str, Any]:
    from src.modules.execution.live_backend import build_client, live_portfolio_name
    from src.modules.risk.kill_switch import protected_assets_from_settings
    from src.modules.risk.risk_state import pause_symbol, persist_risk_state, symbol_paused

    client = client or build_client(account)
    portfolio_name = live_portfolio_name(account.account_group)
    issues: List[str] = []

    # 1. Resting entries unknown to the exchange
    resting = (await session.execute(
        select(ExchangeOrder).where(ExchangeOrder.portfolio_name == portfolio_name, ExchangeOrder.execution_mode == "LIVE",
                                    ExchangeOrder.purpose == "ENTRY", ExchangeOrder.status.in_(["NEW", "PARTIALLY_FILLED"]))
    )).scalars().all()
    for o in resting:
        try:
            if o.side == "SELL":
                st = await client.get_linear_order(o.symbol, order_id=o.exchange_order_id, client_order_id=o.client_order_id)
            else:
                st = await client.get_order(o.symbol, order_id=o.exchange_order_id, client_order_id=o.client_order_id)
        except ExchangeError as exc:
            logger.warning("reconcile_order_query_failed", client_order_id=o.client_order_id, error=str(exc))
            try:
                from src.modules.telegram.router import telegram_service
                await telegram_service.notify_system_error("RECONCILE_ORDER_API", str(exc), symbol=o.symbol)
            except Exception:
                pass
            continue
        if st.status == "UNKNOWN":
            o.status, o.cancel_reason = "CANCELED", "RECONCILE_NOT_ON_EXCHANGE"
            issues.append(f"{o.symbol}: lệnh {o.client_order_id} không còn trên sàn")
            pause_symbol(o.symbol, "entry order missing on exchange")

    # 2. Position quantity vs exchange balance
    port = (await session.execute(select(Portfolio).where(Portfolio.name == portfolio_name))).scalars().first()
    protected = set(protected_assets_from_settings())
    if port is not None:
        positions = (await session.execute(
            select(PaperPosition).where(PaperPosition.portfolio_id == port.id, PaperPosition.status == "OPEN")
        )).scalars().all()
        by_asset: Dict[str, Decimal] = {}
        symbols: Dict[str, str] = {}
        short_positions: List[PaperPosition] = []
        for p in positions:
            if (p.direction or "").upper() == "SHORT":
                short_positions.append(p)
                continue
            asset = p.symbol.replace("$", "").split("/")[0].upper()
            by_asset[asset] = by_asset.get(asset, Decimal("0")) + Decimal(str(p.quantity))
            symbols[asset] = p.symbol
        for p in short_positions:
            if not getattr(client, "supports_isolated_linear_shorts", False):
                continue
            try:
                lp = await client.get_linear_position(p.symbol)
            except ExchangeError as exc:
                logger.warning("reconcile_linear_position_failed", symbol=p.symbol, error=str(exc))
                try:
                    from src.modules.telegram.router import telegram_service
                    await telegram_service.notify_system_error("RECONCILE_LINEAR_API", str(exc), symbol=p.symbol)
                except Exception:
                    pass
                continue
            ledger_qty = Decimal(str(p.quantity))
            if ledger_qty <= 0:
                continue
            if lp is None or lp.side != "Sell":
                if not symbol_paused(p.symbol):
                    issues.append(f"{p.symbol}: vị thế short trên sàn không khớp (thiếu vị thế Sell)")
                    pause_symbol(p.symbol, "linear short missing on exchange")
                continue
            if not lp.is_isolated or lp.leverage != Decimal("1"):
                if not symbol_paused(p.symbol):
                    issues.append(f"{p.symbol}: short không ở chế độ ISOLATED 1x (iso={lp.is_isolated}, lev={lp.leverage})")
                    pause_symbol(p.symbol, "linear short not ISOLATED 1x")
                continue
            diff = (lp.size - ledger_qty) / ledger_qty
            if abs(diff) > QTY_TOLERANCE and not symbol_paused(p.symbol):
                kind = "ít hơn" if diff < 0 else "nhiều hơn"
                issues.append(f"{p.symbol}: short sàn giữ {lp.size} {kind} sổ lệnh {ledger_qty}")
                pause_symbol(p.symbol, f"linear short size {lp.size} vs ledger {ledger_qty}")
        for asset, ledger_qty in by_asset.items():
            if asset in protected:
                continue
            try:
                held = await client.get_total_balance(asset)
            except ExchangeError as exc:
                logger.warning("reconcile_balance_query_failed", asset=asset, error=str(exc))
                continue
            if ledger_qty <= 0:
                continue
            diff = (held - ledger_qty) / ledger_qty
            if abs(diff) > QTY_TOLERANCE and not symbol_paused(symbols[asset]):
                kind = "ít hơn" if diff < 0 else "nhiều hơn"
                issues.append(f"{asset}: sàn giữ {held} {kind} sổ lệnh {ledger_qty}")
                pause_symbol(symbols[asset], f"exchange balance {held} vs ledger {ledger_qty}")

    if issues:
        await persist_risk_state(session)
        await session.commit()
        msg = ("⚠️ <b>ĐỐI SOÁT LIVE PHÁT HIỆN LỆCH</b> (" + account.exchange_name + " / " + account.account_group + ")\n"
               + "\n".join(f"• {i}" for i in issues)
               + "\nCặp liên quan đã TẠM DỪNG mở lệnh mới. Kiểm tra trên sàn rồi gõ <code>/cb reset</code> để gỡ.")
        try:
            import asyncio
            from src.modules.telegram.router import telegram_service
            asyncio.create_task(telegram_service.broadcast_alert(msg))
        except Exception as exc:
            logger.warning("reconcile_alert_failed", error=str(exc))
        logger.error("live_reconciliation_mismatch", account=account.account_group, issues=issues)
    else:
        await session.commit()
    return {"account_group": account.account_group, "issues": issues}


async def reconcile_all(session: AsyncSession) -> List[Dict[str, Any]]:
    from src.modules.execution.backend import LIVE_MODES
    from src.modules.execution.live_backend import SUPPORTED_LIVE_EXCHANGES

    mode = TradeSettingsService.get_cached_str("DEFAULT_EXECUTION_MODE", "DRY_RUN").upper()
    if mode not in LIVE_MODES:
        return []
    accounts = (await session.execute(select(ExchangeAccount).where(ExchangeAccount.is_live_execution_enabled.is_(True)))).scalars().all()
    out = []
    for acct in accounts:
        if (acct.exchange_name or "").upper() not in SUPPORTED_LIVE_EXCHANGES:
            continue
        try:
            out.append(await reconcile_account(session, acct))
        except Exception as exc:
            logger.error("reconcile_account_failed", account=acct.account_group, error=str(exc))
    return out
