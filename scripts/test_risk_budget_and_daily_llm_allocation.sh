#!/usr/bin/env bash
set -euo pipefail

echo "=== Test: Risk Budget, Reserve (25-50%), Risk-Based Sizing, News Tightening, LLM Daily Weights & Settings UI ==="

# 1. JS syntax & UI checks for fixed Settings Modal + Dashboard Risk Budget
python3 - <<'PY'
import re, subprocess, tempfile, os

with open("src/web/router.py", "r", encoding="utf-8") as f:
    html = f.read()

scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.S)
assert len(scripts) >= 2
for idx, s in enumerate(scripts, 1):
    if not s.strip():
        continue
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
        tf.write(s)
        tmp_path = tf.name
    try:
        res = subprocess.run(["node", "--check", tmp_path], capture_output=True, text=True)
        if res.returncode != 0:
            raise AssertionError(f"JS syntax error in Script {idx}:\n{res.stderr}")
        print(f"Script {idx}: OK")
    finally:
        os.unlink(tmp_path)

for marker in [
    "captureCurrentSettingsTabInputs",
    "RESERVE_CAPITAL_PCT",
    "MAX_PORTFOLIO_SL_RISK_PCT",
    "LLM_DAILY_ALLOCATION_ENABLED",
    "Rủi ro SL tổng:",
]:
    assert marker in html, f"Missing UI marker: {marker}"
print("Settings modal & dashboard UI markers: OK")
PY

# 2. Backend integration tests (rolled-back sandbox transaction: real portfolio/plans untouched)
export PYTHONPATH="$(pwd):$(pwd)/scripts:${PYTHONPATH:-}"
.venv/bin/python3 - <<'PY'
import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from risk_test_harness import sandbox_session, make_portfolio
from src.modules.execution.paper_simulator import PaperTradingSimulator
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.settings.service import TradeSettingsService
from src.modules.risk.macro_sensor import macro_sensor
from src.modules.worker.autonomous_worker import AutonomousTradingWorker

async def main():
    async with sandbox_session() as session:
        # Verify settings seeded in cache
        for k in (
            "RESERVE_CAPITAL_PCT",
            "MAX_PORTFOLIO_SL_RISK_PCT",
            "MAX_SINGLE_TRADE_SL_RISK_PCT",
            "RISK_PER_TRADE_PCT_NORMAL",
            "MAX_OPEN_POSITIONS_NORMAL",
            "MAX_OPEN_POSITIONS_NEWS_DAY",
            "LLM_DAILY_ALLOCATION_ENABLED",
        ):
            assert k in TradeSettingsService._cache, f"Missing setting in cache: {k}"
        print("Settings seeding & hot-reload cache: OK")

        # Verify Daily LLM regime weights
        w_bull = AutonomousTradingWorker.resolve_weights_for_regime("BULLISH")
        w_bear = AutonomousTradingWorker.resolve_weights_for_regime("BEARISH")
        w_alt = AutonomousTradingWorker.resolve_weights_for_regime("ALTCOIN_SEASON")
        assert w_bull["STABLECOIN"] > w_bull["MARGIN"]
        assert w_bear["MARGIN"] > w_bear["STABLECOIN"]
        assert w_alt["MEMECOIN"] > w_bull["MEMECOIN"]
        print("Daily LLM regime bucket weights: OK")

        port = await make_portfolio(session, 10000.0)
        sim = PaperTradingSimulator(session, portfolio_name=port.name)
        plan_svc = PlanTrackingService(session, portfolio_name=port.name)

        p1 = await plan_svc.create_plan(
            symbol="T1/USDT", title="Test 1", initial_price=100.0,
            entry_low=99.0, entry_high=101.0, take_profit_1=110.0, stop_loss=96.0,
            invalidation_price=95.0, direction="BULLISH", allocation_pct=10.0,
            asset_class="MAINSTREAM_ALTCOIN", execution_strategy="SWING_TRADE",
        )
        p2 = await plan_svc.create_plan(
            symbol="T2/USDT", title="Test 2", initial_price=200.0,
            entry_low=198.0, entry_high=202.0, take_profit_1=220.0, stop_loss=192.0,
            invalidation_price=190.0, direction="BULLISH", allocation_pct=10.0,
            asset_class="MAINSTREAM_ALTCOIN", execution_strategy="SWING_TRADE",
        )
        pos1 = await sim.execute_plan_entry(plan=p1, current_price=100.0)
        pos2 = await sim.execute_plan_entry(plan=p2, current_price=200.0)
        assert pos1 is not None and pos2 is not None
        # Same stop distance (4%) -> same risk -> same USD margin
        assert abs(float(pos1.allocated_margin_usd) - float(pos2.allocated_margin_usd)) < 0.05, (
            f"Expected equal sizing, got {pos1.allocated_margin_usd} vs {pos2.allocated_margin_usd}"
        )
        # Risk-based sizing: loss at SL (4% + 0.3% costs) = 0.5% of $10,000
        loss_at_sl = float(pos1.allocated_margin_usd) * (0.04 + 0.003)
        assert abs(loss_at_sl - 50.0) < 0.5, f"Expected ~$50 risk per trade, got {loss_at_sl:.2f}"
        print(f"Risk-based equal sizing ($10,000 cap -> ${pos1.allocated_margin_usd}/order, ${loss_at_sl:.2f} at SL): OK")

        # Free-roll exemption: SL above entry is excluded from open SL risk
        pos1.stop_loss_price = Decimal("105.0")
        await session.commit()
        summary = await sim.get_portfolio_summary()
        assert summary["risk_budget"]["free_rolled_positions_count"] == 1
        assert summary["risk_budget"]["reserve_capital_pct"] == 35.0
        print("TP1/Free-roll SL risk exemption: OK")

        # High volatility regime tightening
        macro_sensor.record_btc_price(90000.0, datetime.now(timezone.utc).timestamp() - 600)
        macro_sensor.record_btc_price(92500.0, datetime.now(timezone.utc).timestamp())
        reg = await macro_sensor.evaluate_market_regime_limits(session, btc_current_price=92500.0)
        assert reg["is_restricted"] is True and reg["allow_new_entries"] is False
        assert reg["max_open_positions"] == int(TradeSettingsService.get_cached_float("MAX_OPEN_POSITIONS_NEWS_DAY", 3))
        assert reg["max_extra_elite_slots"] == 0
        print("High volatility / news day strict limit tightening: OK")

asyncio.run(main())
PY

echo "=== ALL RISK BUDGET, RESERVE, EQUAL SIZING & UI TESTS PASSED ==="
