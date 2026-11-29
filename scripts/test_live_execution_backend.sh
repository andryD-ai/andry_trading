#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Live Execution Backend, Routing, Reconciliation, Live Kill Switch
# Uses a fake exchange client (no network) and the $1,500 configuration.
# Exercises:
#   1. Routing: DRY_RUN -> paper; CANARY + live-enabled Bybit account -> live; disabled account -> paper;
#      a plan with existing paper orders stays paper after switching to CANARY
#   2. CANARY caps: <= $15 per entry, max orders per day; spot long-only (shorts refused live)
#   3. Venue rounding + attached TP / stop prices sent to the exchange
#   4. Fill sync mirrors the real fill (avg price, qty) into the LIVE ledger position
#   5. Partial fill timeout: remainder cancelled, filled part protected; unprotectable -> flattened
#   6. Stop move failure -> position flattened and ledger closed
#   7. Partial take-profit when the exchange TP already sold everything -> ledger closed in full, no extra sell
#   8. Reconciliation mismatch pauses the symbol (entries blocked) until locks are reset
#   9. Kill switch in CANARY: cancels all exchange orders, sells balances except stablecoins / protected assets
#
# Runs inside a rolled-back DB transaction (no real data is modified).
# Usage: bash scripts/test_live_execution_backend.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "======================================================================"
echo "🔌 LIVE EXECUTION BACKEND TEST SUITE (fake exchange)"
echo "======================================================================"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio, logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal

logging.disable(logging.WARNING)

from sqlalchemy import select
from risk_test_harness import sandbox_session, make_portfolio, make_plan
from src.database.models import ExchangeAccount, ExchangeOrder, PaperPosition, Portfolio
from src.integrations.exchanges.base import ExchangeError, LiveSpotClient, OrderState, ProtectiveOrders, SymbolRules
from src.modules.exchange_accounts.crypto import encrypt_secret
from src.modules.execution import live_backend as LB
from src.modules.execution.backend import get_execution_backend, PaperExecutionBackend
from src.modules.execution.reconciliation import reconcile_account
from src.modules.risk import risk_state
from src.modules.risk.kill_switch import trigger_emergency_kill_switch
from src.modules.settings.service import TradeSettingsService

SMALL = {"CAPITAL_MEMECOIN_USD": 200.0, "CAPITAL_STABLECOIN_USD": 1000.0, "CAPITAL_MARGIN_USD": 300.0, "TRADING_CAPITAL_USD": 1500.0,
         "LIVE_CANARY_MAX_ORDER_USD": 15.0, "LIVE_CANARY_MAX_ORDERS_PER_DAY": 5, "LIVE_PARTIAL_FILL_MAX_SECONDS": 60.0}


class FakeClient(LiveSpotClient):
    exchange = "BYBIT"

    def __init__(self):
        self.calls, self.orders, self.balances = [], {}, {"USDT": Decimal("1000")}
        self.total = {}
        self.fail_move_stop = False
        self.protective = ProtectiveOrders()

    def venue_symbol(self, s): return s.replace("/", "")
    async def get_symbol_rules(self, s): return SymbolRules(self.venue_symbol(s), Decimal("0.01"), Decimal("0.001"), Decimal("0.001"), Decimal("5"))
    async def get_fee_rates(self, s): return {"maker": Decimal("0.001"), "taker": Decimal("0.001")}
    async def get_free_balance(self, a): return self.balances.get(a, Decimal("0"))
    async def get_total_balance(self, a): return self.total.get(a, self.balances.get(a, Decimal("0")))
    async def place_entry_with_protection(self, symbol, price, qty, tp, stop_trigger, stop_limit, cid):
        oid = f"X{len(self.orders) + 1}"
        self.calls.append(("place", symbol, price, qty, tp, stop_trigger, stop_limit))
        self.orders[oid] = OrderState(oid, cid, "NEW")
        return self.orders[oid]
    async def get_order(self, symbol, order_id=None, client_order_id=None):
        return self.orders.get(order_id) or OrderState(order_id or "", client_order_id or "", "UNKNOWN")
    async def cancel_order(self, symbol, order_id=None, client_order_id=None):
        self.calls.append(("cancel", order_id)); return True
    async def find_protective_orders(self, symbol, cid): return self.protective
    async def move_stop(self, symbol, prot, qty, trig, lim):
        self.calls.append(("move_stop", qty, trig))
        if self.fail_move_stop:
            raise ExchangeError("UNPROTECTED: test", code="UNPROTECTED")
        return ProtectiveOrders(stop_order_id="S1")
    async def cancel_protective_orders(self, symbol, prot): self.calls.append(("cancel_prot",))
    async def market_sell(self, symbol, qty, cid):
        self.calls.append(("market_sell", symbol, qty)); return OrderState("M", cid, "FILLED", qty)
    async def list_open_orders(self, symbol=None): return []
    async def list_balances(self): return {"USDT": Decimal("500"), "SOL": Decimal("1.5"), "BTC": Decimal("0.01"), "DOGE": Decimal("0.0001")}
    async def cancel_all_open_orders(self): self.calls.append(("cancel_all",)); return 3


def kinds(fake): return [c[0] for c in fake.calls]


async def setup(s, enabled=True, mode="CANARY"):
    TradeSettingsService._cache.update(SMALL)
    TradeSettingsService._cache["DEFAULT_EXECUTION_MODE"] = mode
    port = await make_portfolio(s, 1500.0)
    acct = ExchangeAccount(account_group="STABLE_MARGIN", exchange_name="BYBIT", label="test",
                           api_key_encrypted=encrypt_secret("k"), api_secret_encrypted=encrypt_secret("s"),
                           is_testnet=True, is_live_execution_enabled=enabled)
    s.add(acct); await s.commit()
    fake = FakeClient()
    LB.build_client = lambda account: fake
    return port, fake, get_execution_backend(s, port.name)


async def test_routing_and_caps():
    async with sandbox_session() as s:
        port, fake, be = await setup(s, mode="DRY_RUN")
        p = await make_plan(s, symbol="SOL/USDT", entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=110.0)
        orders = await be.place_entry_orders(p, 105.0)
        assert orders and all(o.execution_mode == "PAPER" for o in orders) and not fake.calls
        TradeSettingsService._cache["DEFAULT_EXECUTION_MODE"] = "CANARY"
        be2 = get_execution_backend(s, port.name)
        assert isinstance(await be2._for_plan(p), PaperExecutionBackend), "plan with paper orders must stay paper"
        q = await make_plan(s, symbol="AVAX/USDT", entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=110.0)
        live_orders = await be2.place_entry_orders(q, 105.0)
        assert live_orders and all(o.execution_mode == "LIVE" and o.portfolio_name == "LIVE_STABLE_MARGIN" for o in live_orders)
        total = sum(float(o.notional_usd) for o in live_orders)
        assert total <= 15.0 + 1e-6, total
        place = [c for c in fake.calls if c[0] == "place"][0]
        assert place[2] == Decimal("101.00") and place[4] == Decimal("110.00") and place[5] == Decimal("95.00") and place[6] == Decimal("93.57")
        print(f"✅ [1] Routing: DRY_RUN -> paper; CANARY + enabled Bybit -> live; paper plan stays paper")
        print(f"✅ [2a] CANARY cap: live entry total ${total:.2f} <= $15")
        print("✅ [3] Rounded prices sent: entry 101.00, TP 110.00, stop trigger 95.00 / limit 93.57")
        short = await make_plan(s, symbol="OP/USDT", direction="BEARISH", entry_low=99.0, entry_high=101.0, stop_loss=105.0, take_profit_1=90.0)
        allowed, reason = await be2.entries_allowed(short)
        assert not allowed and reason in ("LIVE_SHORTS_DISABLED", "LIVE_SPOT_LONG_ONLY"), (allowed, reason)
        n_before = len([c for c in fake.calls if c[0] == "place"])
        for i in range(6):
            pl = await make_plan(s, symbol=f"T{i}X/USDT", entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=110.0)
            await be2.place_entry_orders(pl, 105.0)
        placed_rows = (await s.execute(select(ExchangeOrder).where(ExchangeOrder.execution_mode == "LIVE"))).scalars().all()
        assert len({o.plan_id for o in placed_rows}) <= 5, "daily live order cap"
        print("✅ [2b] Spot shorts refused live; CANARY daily order cap enforced")
    async with sandbox_session() as s:
        port, fake, be = await setup(s, enabled=False)
        p = await make_plan(s, symbol="SOL/USDT")
        orders = await be.place_entry_orders(p, 105.0)
        assert orders and orders[0].execution_mode == "PAPER" and not fake.calls
    print("✅ [1b] Account without live execution enabled -> paper")


async def test_fills_and_protection():
    async with sandbox_session() as s:
        port, fake, be = await setup(s)
        p = await make_plan(s, symbol="SOL/USDT", entry_low=100.0, entry_high=100.0, stop_loss=95.0, take_profit_1=110.0)
        orders = await be.place_entry_orders(p, 105.0)
        oid = orders[0].exchange_order_id
        fake.orders[oid] = OrderState(oid, orders[0].client_order_id, "FILLED", Decimal("0.149"), Decimal("100.00"), Decimal("0.0149"))
        pos = await be.sync_entry_orders(p, 99.0)
        assert pos is not None and float(pos.quantity) > 0 and abs(float(pos.entry_price) - 100.0) < 1e-9
        port_live = (await s.execute(select(Portfolio).where(Portfolio.name == "LIVE_STABLE_MARGIN"))).scalars().first()
        assert pos.portfolio_id == port_live.id
        print("✅ [4] Real fill mirrored into the LIVE ledger position (avg 100.00)")

        fake.fail_move_stop = True
        ok = await be.update_stop(p, Decimal("100.30"))
        await s.refresh(pos)
        assert not ok and "market_sell" in kinds(fake) and pos.status != "OPEN"
        print("✅ [6] Stop could not be replaced -> flattened at market and ledger closed")

    async with sandbox_session() as s:
        port, fake, be = await setup(s)
        p = await make_plan(s, symbol="SOL/USDT", entry_low=100.0, entry_high=100.0, stop_loss=95.0, take_profit_1=110.0)
        orders = await be.place_entry_orders(p, 105.0)
        row = orders[0]
        fake.orders[row.exchange_order_id] = OrderState(row.exchange_order_id, row.client_order_id, "PARTIALLY_FILLED",
                                                        Decimal("0.05"), Decimal("100.00"))
        await be.sync_entry_orders(p, 99.5)
        assert "cancel" not in kinds(fake), "partial fill younger than the timeout keeps resting"
        row.filled_at = datetime.now(timezone.utc) - timedelta(seconds=120)
        await s.commit()
        await be.sync_entry_orders(p, 99.5)
        assert "cancel" in kinds(fake) and "move_stop" in kinds(fake), kinds(fake)
        print("✅ [5a] Partial fill past timeout: remainder cancelled, stop placed for the filled part")
    async with sandbox_session() as s:
        port, fake, be = await setup(s)
        fake.fail_move_stop = True
        p = await make_plan(s, symbol="SOL/USDT", entry_low=100.0, entry_high=100.0, stop_loss=95.0, take_profit_1=110.0)
        row = (await be.place_entry_orders(p, 105.0))[0]
        fake.orders[row.exchange_order_id] = OrderState(row.exchange_order_id, row.client_order_id, "CANCELED", Decimal("0.05"), Decimal("100.00"))
        await be.sync_entry_orders(p, 99.5)
        assert "market_sell" in kinds(fake), "unprotectable partial fill must be flattened"
        print("✅ [5b] Partially filled then cancelled with no stop possible -> flattened")


async def test_partial_tp_already_executed():
    async with sandbox_session() as s:
        port, fake, be = await setup(s)
        p = await make_plan(s, symbol="SOL/USDT", entry_low=100.0, entry_high=100.0, stop_loss=95.0, take_profit_1=110.0, take_profit_2=120.0)
        row = (await be.place_entry_orders(p, 105.0))[0]
        fake.orders[row.exchange_order_id] = OrderState(row.exchange_order_id, row.client_order_id, "FILLED", Decimal("0.149"), Decimal("100"))
        pos = await be.sync_entry_orders(p, 99.0)
        fake.balances["SOL"] = Decimal("0")   # the exchange TP already sold 100% at TP1
        fake.calls.clear()
        await be.partial_close(p, 110.0, 0.7, 102.0, "PARTIAL_TP1")
        await s.refresh(pos)
        assert pos.status != "OPEN" and "market_sell" not in kinds(fake), (pos.status, kinds(fake))
    print("✅ [7] Exchange TP already sold everything -> ledger closed in full, no extra sell")


async def test_reconciliation_pause():
    async with sandbox_session() as s:
        port, fake, be = await setup(s)
        p = await make_plan(s, symbol="SOL/USDT", entry_low=100.0, entry_high=100.0, stop_loss=95.0, take_profit_1=110.0)
        row = (await be.place_entry_orders(p, 105.0))[0]
        fake.orders[row.exchange_order_id] = OrderState(row.exchange_order_id, row.client_order_id, "FILLED", Decimal("0.149"), Decimal("100"))
        await be.sync_entry_orders(p, 99.0)
        fake.total["SOL"] = Decimal("0")       # coins vanished outside the bot
        acct = (await s.execute(select(ExchangeAccount).where(ExchangeAccount.account_group == "STABLE_MARGIN"))).scalars().first()
        rep = await reconcile_account(s, acct, client=fake)
        assert rep["issues"] and risk_state.symbol_paused("SOL/USDT")
        again = await make_plan(s, symbol="SOL/USDT", entry_low=99.0, entry_high=101.0, stop_loss=95.0, take_profit_1=110.0)
        allowed, reason = await be.entries_allowed(again)
        assert not allowed and reason == "RECONCILIATION_PAUSE"
        await risk_state.clear_locks(s)
        assert not risk_state.symbol_paused("SOL/USDT")
    print("✅ [8] Reconciliation mismatch pauses the symbol; /cb reset clears it")


async def test_kill_switch_live():
    async with sandbox_session() as s:
        port, fake, be = await setup(s)
        TradeSettingsService._cache["KILL_SWITCH_PROTECTED_ASSETS"] = "BTC"
        res = await trigger_emergency_kill_switch(s, reason="TEST", requester="CI", portfolio_name=port.name)
        sold = {x["asset"] for x in res["live_liquidation"]["sold"]}
        skipped = {x["asset"]: x["reason"] for x in res["live_liquidation"]["skipped"]}
        assert "cancel_all" in kinds(fake) and sold == {"SOL"}, (kinds(fake), sold)
        assert skipped.get("BTC") == "PROTECTED" and skipped.get("DOGE") == "BELOW_MIN_ORDER_SIZE"
    print("✅ [9] Live kill switch: all exchange orders cancelled, SOL sold; BTC protected, USDT kept, dust skipped")


async def main():
    orig = LB.build_client
    try:
        await test_routing_and_caps()
        await test_fills_and_protection()
        await test_partial_tp_already_executed()
        await test_reconciliation_pause()
        await test_kill_switch_live()
    finally:
        LB.build_client = orig
        risk_state.paused_symbols.clear()
    print("🎉 ALL LIVE EXECUTION BACKEND TESTS PASSED")

asyncio.run(main())
EOF
