#!/usr/bin/env bash
# ==============================================================================
# Live exchange smoke test on TESTNET / DEMO accounts only (Bybit testnet, OKX demo trading).
# Verifies the behaviours the official docs leave open, using the keys saved in the dashboard
# (exchange_accounts table, encrypted):
#   1. symbol rules, fee rates, balances can be read
#   2. a post-only BUY far below market with attached TP / SL is accepted and rests (status NEW)
#   3. the same order can be queried and cancelled
#   4. a post-only BUY ABOVE market is cancelled by the venue (reported as REJECTED / POST_ONLY_WOULD_TAKE)
# It never touches a mainnet account (is_testnet must be true) and only sends orders with --run.
#
# Usage: bash scripts/test_live_exchange_smoke.sh            # dry check: lists accounts, sends nothing
#        bash scripts/test_live_exchange_smoke.sh --run      # sends and cancels tiny test orders
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PYTHONPATH:-}"
export SMOKE_RUN="${1:-}"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio, logging, os, uuid
from decimal import Decimal

logging.disable(logging.WARNING)

from sqlalchemy import select
from src.database.session import AsyncSessionLocal
from src.database.models import ExchangeAccount
from src.modules.execution.live_backend import SUPPORTED_LIVE_EXCHANGES, build_client

SYMBOL = {"BYBIT": "BTC/USDT", "OKX": "BTC/USDT"}


async def main():
    run = os.environ.get("SMOKE_RUN") == "--run"
    async with AsyncSessionLocal() as s:
        accounts = (await s.execute(select(ExchangeAccount))).scalars().all()
    targets = [a for a in accounts if (a.exchange_name or "").upper() in SUPPORTED_LIVE_EXCHANGES]
    if not targets:
        print("⚠️  No Bybit / OKX account saved in the dashboard (Admin -> Exchange accounts). Nothing to test.")
        return
    for acct in targets:
        name = f"{acct.exchange_name} / {acct.account_group}"
        if not acct.is_testnet:
            print(f"⛔ {name}: mainnet account - smoke test refuses to send orders. Use a testnet / demo key.")
            continue
        client = build_client(acct)
        sym = SYMBOL[(acct.exchange_name or "").upper()]
        rules = await client.get_symbol_rules(sym)
        fees = await client.get_fee_rates(sym)
        usdt = await client.get_free_balance("USDT")
        print(f"✅ [{name}] rules tick={rules.tick_size} step={rules.qty_step} min=${rules.min_notional}; "
              f"fees maker={fees['maker']} taker={fees['taker']}; free USDT={usdt}")
        if not run:
            print(f"ℹ️  [{name}] dry check only. Re-run with --run to place and cancel test orders.")
            continue
        from src.integrations.market.binance import BinanceSpotMarketAdapter
        ref = Decimal(str(await BinanceSpotMarketAdapter().fetch_ticker_price(sym)))
        price = rules.round_price(float(ref * Decimal("0.80")), "BUY")             # far below market: rests
        qty = rules.round_qty(float(max(rules.min_notional * Decimal("1.2"), Decimal("6")) / price))
        cid = f"SMK{uuid.uuid4().hex[:12]}"
        st = await client.place_entry_with_protection(sym, price, qty, rules.round_price(float(price * Decimal("1.1")), "SELL"),
                                                      rules.round_price(float(price * Decimal("0.95")), "SELL"),
                                                      rules.round_price(float(price * Decimal("0.94")), "BUY"), cid)
        q = await client.get_order(sym, order_id=st.order_id, client_order_id=cid)
        print(f"✅ [{name}] resting post-only BUY with TP/SL accepted: status={q.status}")
        cancelled = await client.cancel_order(sym, order_id=st.order_id, client_order_id=cid)
        print(f"✅ [{name}] test order cancelled: {cancelled}")
        cid2 = f"SMK{uuid.uuid4().hex[:12]}"
        above = rules.round_price(float(ref * Decimal("1.05")), "BUY")
        st2 = await client.place_entry_with_protection(sym, above, qty, rules.round_price(float(above * Decimal("1.1")), "SELL"),
                                                       rules.round_price(float(above * Decimal("0.95")), "SELL"),
                                                       rules.round_price(float(above * Decimal("0.94")), "BUY"), cid2)
        await asyncio.sleep(1.5)
        q2 = await client.get_order(sym, order_id=st2.order_id, client_order_id=cid2)
        print(f"{'✅' if q2.status == 'REJECTED' else '⚠️ '} [{name}] post-only above market -> status={q2.status} reason={q2.reject_reason}")
        if q2.status in ("NEW", "PARTIALLY_FILLED"):
            await client.cancel_order(sym, order_id=st2.order_id, client_order_id=cid2)
    print("🏁 Smoke test finished")

asyncio.run(main())
EOF
