#!/usr/bin/env bash
set -euo pipefail

echo "=== Test: Portfolio ROI on Total Capital & Currently Invested UI ==="

# 1. JS syntax check on src/web/router.py
python3 - <<'PY'
import re, subprocess, tempfile, os

with open("src/web/router.py", "r", encoding="utf-8") as f:
    html = f.read()

scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.S)
assert len(scripts) >= 2, f"Expected at least 2 script blocks, found {len(scripts)}"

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
    "currentlyInvestedSection",
    "statInvestedCapital",
    "getSelectedPortfolioMetrics",
    "ĐANG ĐẦU TƯ HIỆN TẠI",
    "Trên Tổng Vốn",
]:
    assert marker in html, f"Missing UI marker: {marker}"
print("Dashboard UI markers: OK")
PY

# 2. Backend test: used_margin_usd in combined + clean reset_portfolio
.venv/bin/python3 - <<'PY'
import asyncio
from src.database.session import AsyncSessionLocal
from src.modules.execution.paper_simulator import PaperTradingSimulator
from src.modules.plan_tracking.service import PlanTrackingService

async def main():
    async with AsyncSessionLocal() as session:
        sim = PaperTradingSimulator(session)
        await sim.reset_portfolio(initial_balance=1500.0)

        plan_service = PlanTrackingService(session)
        plan = await plan_service.create_plan(
            symbol="TESTINVEST/USDT",
            title="Test Invested UI",
            initial_price=50000.0,
            entry_low=49500.0,
            entry_high=50500.0,
            take_profit_1=52000.0,
            take_profit_2=54000.0,
            stop_loss=48000.0,
            invalidation_price=47000.0,
            direction="BULLISH",
            allocation_pct=15.0,
            asset_class="MAINSTREAM_ALTCOIN",
            execution_strategy="SWING_TRADE",
        )

        # Open a position in STABLECOIN
        pos = await sim.execute_plan_entry(plan=plan, current_price=50000.0)
        assert pos is not None, "Expected position to open"
        expected_margin = float(pos.allocated_margin_usd)
        assert expected_margin > 0

        summary = await sim.get_portfolio_summary()
        assert summary["combined"]["used_margin_usd"] == round(expected_margin, 2), (
            f"Expected combined.used_margin_usd={round(expected_margin, 2)}, got {summary['combined']['used_margin_usd']}"
        )
        assert summary["buckets"]["STABLECOIN"]["used_margin_usd"] == round(expected_margin, 2)
        assert summary["buckets"]["STABLECOIN"]["open_positions_count"] == 1

        # Clean reset must clear all historical/open positions and zero all buckets
        await sim.reset_portfolio(initial_balance=1500.0)
        # Clean up test plan row
        await session.delete(plan)
        await session.commit()
        summary_after = await sim.get_portfolio_summary()
        assert summary_after["combined"]["used_margin_usd"] == 0.0
        assert summary_after["buckets"]["STABLECOIN"]["realized_pnl_usd"] == 0.0
        assert summary_after["buckets"]["STABLECOIN"]["win_trades"] == 0
        assert len(summary_after["recent_closed_positions"]) == 0
        print("Backend used_margin_usd & clean reset_portfolio: OK")

asyncio.run(main())
PY

echo "=== ALL PORTFOLIO ROI & INVESTED UI TESTS PASSED ==="
