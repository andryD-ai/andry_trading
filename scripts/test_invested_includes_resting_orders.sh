#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Invested & Available Cash Include Active, Resting & Waiting
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio, logging
from decimal import Decimal
logging.disable(logging.WARNING)

from risk_test_harness import sandbox_session, make_portfolio, make_plan, add_position
from src.database.models import ExchangeOrder
from src.modules.execution.paper_simulator import PaperTradingSimulator
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.settings.service import TradeSettingsService

async def main():
    async with sandbox_session() as s:
        TradeSettingsService._cache["CAPITAL_MARGIN_USD"] = 200.0
        TradeSettingsService._cache["CAPITAL_STABLECOIN_USD"] = 0.0
        TradeSettingsService._cache["CAPITAL_MEMECOIN_USD"] = 0.0
        TradeSettingsService._cache["TRADING_CAPITAL_USD"] = 200.0
        TradeSettingsService._cache["RESERVE_CAPITAL_PCT"] = 35.0
        TradeSettingsService._cache["ACCURACY_FILTER_BUCKETS"] = "MARGIN"
        port = await make_portfolio(s, 200.0)
        sim = PaperTradingSimulator(s, portfolio_name=port.name)
        svc = PlanTrackingService(session=s, portfolio_name=port.name)

        # 1. Open position ($50) + resting ExchangeOrder ($40) + 1 unplaced WAITING_ENTRY (~$30)
        await add_position(s, port, symbol="OP/USDT", direction="SHORT", margin=50.0, entry=100.0, stop=105.0, bucket="MARGIN")
        p_rest = await make_plan(s, symbol="APT/USDT", direction="BEARISH", execution_strategy="SWING_SHORT",
                                 initial_price=100.0, entry_low=101.0, entry_high=103.0, stop_loss=105.0, take_profit_1=90.0)
        s.add(ExchangeOrder(
            execution_mode="PAPER", account_group="STABLE_MARGIN", exchange="BYBIT",
            portfolio_name=port.name, plan_id=p_rest.id, capital_bucket="MARGIN", purpose="ENTRY",
            tranche=1, symbol="APT/USDT", side="SELL", order_type="LIMIT_MAKER",
            price=Decimal("100.0"), quantity=Decimal("0.4"), notional_usd=Decimal("40.0"),
            status="NEW", client_order_id="REST1",
        ))
        await make_plan(s, symbol="SUI/USDT", direction="BEARISH", execution_strategy="SWING_SHORT",
                        initial_price=100.0, entry_low=101.0, entry_high=103.0, stop_loss=105.0, take_profit_1=90.0)
        await s.commit()

        summary = await sim.get_portfolio_summary()
        m = summary["buckets"]["MARGIN"]
        assert m["active_margin_usd"] == 50.0, f"Expected active=50.0, got {m}"
        assert m["resting_margin_usd"] == 40.0, f"Expected resting=40.0, got {m}"
        assert m["pending_margin_usd"] > 0.0, f"Expected pending > 0, got {m}"
        expected_used = round(50.0 + 40.0 + m["pending_margin_usd"], 2)
        assert m["used_margin_usd"] == expected_used, f"Expected used={expected_used}, got {m}"
        assert m["available_cash_usd"] == round(200.0 - expected_used, 2), f"Expected avail={200.0 - expected_used}, got {m}"
        assert m["used_margin_usd"] <= m["allocated_capital_usd"]
        print(f"✅ Summary counts active + resting + waiting: used={m['used_margin_usd']} <= cap=200.0, avail={m['available_cash_usd']}")

        # 2. Admission rejects extra WAITING_ENTRY plans once active + waiting hits deployable cap ($130)
        # Add another WAITING_ENTRY to push pending+active past $130
        for sym in ("AVAX/USDT", "FET/USDT", "AAVE/USDT"):
            await make_plan(s, symbol=sym, direction="BEARISH", execution_strategy="SWING_SHORT",
                            initial_price=100.0, entry_low=101.0, entry_high=103.0, stop_loss=105.0, take_profit_1=90.0)
        await s.commit()
        allowed, _ = await svc.evaluate_capital_and_replace_if_needed(
            symbol="SOL/USDT", direction="BEARISH", asset_class="MAINSTREAM_ALTCOIN",
            execution_strategy="SWING_SHORT", allocation_pct=15.0,
            initial_price=100.0, entry_low=101.0, entry_high=103.0, stop_loss=115.0,
            risk_reward_ratio=2.85, take_profit_1=65.0,
        )
        assert allowed is False, "Expected new WAITING_ENTRY plan blocked when bucket active+waiting exceeds deployable cap!"
        print("✅ Plan admission blocks extra WAITING_ENTRY plans exceeding bucket deployable cap")

asyncio.run(main())
print("🎉 ALL WAITING + RESTING + ACTIVE CAPITAL CAP TESTS PASSED!")
EOF
