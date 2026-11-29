#!/usr/bin/env bash
set -e

echo "================================================================="
echo "  TEST SUITE: PAPER TRADING SIMULATOR & NAV PORTFOLIO ENGINE"
echo "================================================================="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_ROOT"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
if [ ! -f "$PYTHON_BIN" ]; then
    PYTHON_BIN="python3"
fi

export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

# Runs inside a rolled-back DB transaction (scripts/risk_test_harness.py): no real data is modified.
$PYTHON_BIN - << 'EOF'
import asyncio, logging
logging.disable(logging.WARNING)
from decimal import Decimal
from risk_test_harness import sandbox_session, make_portfolio, isolate_writes
from src.modules.execution.paper_simulator import PaperTradingSimulator
from src.modules.plan_tracking.service import PlanTrackingService
from src.database.models import Portfolio, PaperPosition, PaperOrder

async def test_paper_engine():
    async with sandbox_session() as session, isolate_writes(session):
        # Unique sandbox portfolio inside the rolled-back transaction
        port = await make_portfolio(session, 10000.0)
        sim = PaperTradingSimulator(session, portfolio_name=port.name)
        
        # 1. Test Portfolio Reset & Init
        portfolio = await sim.reset_portfolio(initial_balance=10000.0)
        assert portfolio.cash_balance_usd == Decimal("10000.0000"), f"Expected 10000, got {portfolio.cash_balance_usd}"
        assert portfolio.total_equity_usd == Decimal("10000.0000")
        print("✅ [1/5] Portfolio initialization to $10,000 USD: PASS")

        # 2. Create sample test plan
        plan_service = PlanTrackingService(session=session, portfolio_name=port.name)
        plan = await plan_service.create_plan(
            symbol="TEST/USDT",
            title="Test Bullish Swing Long",
            initial_price=100.0,
            entry_low=95.0,
            entry_high=105.0,
            take_profit_1=120.0,
            stop_loss=90.0,
            invalidation_price=85.0,
            direction="BULLISH",
            allocation_pct=5.0,
            asset_class="MAINSTREAM_ALTCOIN",
            execution_strategy="SWING_TRADE",
        )
        assert plan.status == "WAITING_ENTRY"
        print("✅ [2/5] Test Plan created: PASS")

        # 3. Trigger Entry fill with fee and slippage
        # Price hits 100.0 inside entry zone
        updated_plans = await plan_service.update_plans_with_market_price("TEST/USDT", 100.0)
        assert len(updated_plans) > 0
        assert updated_plans[0].status == "ACTIVE"
        
        summary = await sim.get_portfolio_summary()
        assert summary["open_positions_count"] == 1
        pos = summary["open_positions"][0]
        assert pos["symbol"] == "TEST/USDT"
        assert pos["direction"] == "LONG"
        # Risk-based sizing: 0.5% of $10k equity / (10% SL distance + 0.3% round-trip cost) ~= $485 notional
        # (allocation_pct no longer drives size; capped by 15% max weight per asset)
        expected_notional = 10000.0 * 0.005 / (0.10 + 0.003)
        assert abs(pos["allocated_margin_usd"] - expected_notional) < 0.02 * expected_notional, f"Unexpected allocation: {pos['allocated_margin_usd']} vs ~{expected_notional:.2f}"
        # Entries are resting post-only orders: filled at the limit (zone edge capped at market = 100),
        # maker fee only, no slippage.
        assert pos["entry_price"] <= 100.0 and pos["entry_price"] >= 95.0, f"Unexpected maker fill price {pos['entry_price']}"
        assert pos["fees_paid_usd"] > 0.0
        print(f"✅ [3/5] Maker entry fill at limit ({pos['entry_price']}) with maker fee, risk-based size ${pos['allocated_margin_usd']:.2f}: PASS")

        # 4. Floating price update
        # Price rises to 110.0 (+10%)
        updated_plans = await plan_service.update_plans_with_market_price("TEST/USDT", 110.0)
        summary = await sim.get_portfolio_summary()
        pos = summary["open_positions"][0]
        assert pos["unrealized_pnl_usd"] > 0.0
        assert summary["total_equity_usd"] > 10000.0
        print("✅ [4/5] Floating mark-to-market and NAV Equity tracking: PASS")

        # 5. Take Profit Exit fill
        # Price hits TP1 (120.0)
        updated_plans = await plan_service.update_plans_with_market_price("TEST/USDT", 121.0)
        assert updated_plans[0].status in ["HIT_TP1", "HIT_TP2"]
        
        summary = await sim.get_portfolio_summary()
        assert summary["open_positions_count"] == 0
        assert summary["win_trades"] == 1
        assert summary["win_rate_pct"] == 100.0
        assert summary["realized_pnl_usd"] > 0.0
        assert summary["total_equity_usd"] > 10000.0
        print(f"✅ [5/5] Take Profit exit fill, fee deduction & Net PnL realized (+${summary['realized_pnl_usd']:.2f}): PASS")

        # No cleanup needed: the sandbox transaction is rolled back.

asyncio.run(test_paper_engine())
EOF

echo "================================================================="
echo "  ALL 5 PAPER TRADING SIMULATOR TESTS PASSED 100%!"
echo "================================================================="
