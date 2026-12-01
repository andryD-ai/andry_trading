#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: WAITING_ENTRY Counts as Committed Slot & Direction Cap
# Purpose: Verifies that WAITING_ENTRY plans are counted identically to OPEN
#          positions for MAX_OPEN_POSITIONS and MAX_SAME_DIRECTION_POSITIONS.
# Usage:   ./scripts/test_waiting_counts_as_committed.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio
import logging
logging.disable(logging.WARNING)

from risk_test_harness import sandbox_session, make_portfolio, make_plan, add_position
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.settings.service import TradeSettingsService


async def main():
    orig_cache = dict(TradeSettingsService._cache)
    try:
        async with sandbox_session() as s:
            TradeSettingsService._cache.update({
                "CAPITAL_MARGIN_USD": 200.0,
                "CAPITAL_STABLECOIN_USD": 0.0,
                "CAPITAL_MEMECOIN_USD": 0.0,
                "TRADING_CAPITAL_USD": 200.0,
                "RESERVE_CAPITAL_PCT": 25.0,
                "RISK_PER_TRADE_PCT_NORMAL": 1.5,
                "MARGIN_LEVERAGE": 10,
                "MAX_OPEN_POSITIONS_NORMAL": 3,
                "MAX_SAME_DIRECTION_POSITIONS": 2,
                "MAX_PENDING_PLANS": 8,
                "TRADING_MODE": "MARGIN_1X",
                "ALLOW_SHORT": True,
                "ACCURACY_FILTER_BUCKETS": "MARGIN",
            })
            port = await make_portfolio(s, 200.0)
            svc = PlanTrackingService(session=s, portfolio_name=port.name)

            # 1. One OPEN BULLISH position + one WAITING_ENTRY BULLISH plan = 2 same-direction
            p_open = await make_plan(
                s, symbol="BNB/USDT", direction="BULLISH", execution_strategy="SWING_TRADE",
                status="ACTIVE", initial_price=500.0, entry_low=498.0, entry_high=502.0,
                stop_loss=490.0, take_profit_1=520.0,
            )
            await add_position(s, port, symbol="BNB/USDT", direction="LONG", margin=10.0,
                               entry=500.0, stop=490.0, bucket="MARGIN", plan_id=p_open.id)

            await make_plan(
                s, symbol="ETH/USDT", direction="BULLISH", execution_strategy="SWING_TRADE",
                status="WAITING_ENTRY", initial_price=2000.0, entry_low=1990.0, entry_high=2010.0,
                stop_loss=1960.0, take_profit_1=2080.0,
            )

            # 2. A 3rd BULLISH plan with equal/lower score must be REJECTED (dir_full: 1 OPEN + 1 WAITING == 2)
            ok_same_dir, _ = await svc.evaluate_capital_and_replace_if_needed(
                symbol="SOL/USDT", asset_class="MAINSTREAM_ALTCOIN",
                execution_strategy="SWING_TRADE", direction="BULLISH",
                allocation_pct=15.0,
                initial_price=100.0, entry_low=99.5, entry_high=100.5,
                stop_loss=98.0, risk_reward_ratio=2.0,
            )
            assert not ok_same_dir, "Should block 3rd same-direction BULLISH when 1 OPEN + 1 WAITING == 2"

            # 3. An opposite-direction BEARISH plan is ALLOWED (total 1+1+1 = 3 <= max_open=3)
            ok_opp_dir, _ = await svc.evaluate_capital_and_replace_if_needed(
                symbol="ARB/USDT", asset_class="MAINSTREAM_ALTCOIN",
                execution_strategy="SWING_SHORT", direction="BEARISH",
                allocation_pct=15.0,
                initial_price=1.0, entry_low=0.995, entry_high=1.005,
                stop_loss=1.02, risk_reward_ratio=2.0,
            )
            assert ok_opp_dir, "Should allow opposite-direction BEARISH into remaining 3rd global slot"

            # Add the 3rd plan so global slots = 3 (1 OPEN + 2 WAITING)
            await make_plan(
                s, symbol="ARB/USDT", direction="BEARISH", execution_strategy="SWING_SHORT",
                status="WAITING_ENTRY", initial_price=1.0, entry_low=0.995, entry_high=1.005,
                stop_loss=1.02, take_profit_1=0.96,
            )

            # 4. A 4th plan (even BEARISH) must be REJECTED when 1 OPEN + 2 WAITING == 3 max_open
            ok_4th, _ = await svc.evaluate_capital_and_replace_if_needed(
                symbol="TON/USDT", asset_class="MAINSTREAM_ALTCOIN",
                execution_strategy="SWING_SHORT", direction="BEARISH",
                allocation_pct=15.0,
                initial_price=2.0, entry_low=1.99, entry_high=2.01,
                stop_loss=2.04, risk_reward_ratio=2.0,
            )
            assert not ok_4th, "Should block 4th plan when 1 OPEN + 2 WAITING == 3 max_open_positions"

            print("ALL WAITING-COUNTS-AS-COMMITTED TESTS PASSED!")
    finally:
        TradeSettingsService._cache.clear()
        TradeSettingsService._cache.update(orig_cache)


asyncio.run(main())
EOF
