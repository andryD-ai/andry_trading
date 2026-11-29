#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "=== Test: Meme Radar Submits TrackedTradingPlan Like Watchlist ==="

# Runs inside a rolled-back DB transaction; the worker's own AsyncSessionLocal() sessions are routed
# to the sandbox session by isolate_writes (scripts/risk_test_harness.py). No real data is modified.
"$PYTHON_BIN" - <<'PY'
import asyncio, logging
logging.disable(logging.WARNING)
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, patch
from sqlalchemy import select, delete

from risk_test_harness import sandbox_session, isolate_writes
from src.database.models import MemeSocialSignal, TrackedTradingPlan
from src.modules.worker.autonomous_worker import AutonomousTradingWorker
from src.modules.settings.service import TradeSettingsService
from src.modules.risk.macro_sensor import macro_sensor

async def main():
    async with sandbox_session() as session, isolate_writes(session):

        sig = MemeSocialSignal(
            token_symbol="$TESTMEME",
            token_name="Test Meme Coin",
            network="solana",
            contract_address="So11111111111111111111111111111111111111112",
            source_platform="Twitter/DexScreener",
            hype_score=92,
            velocity_pct=240.0,
            is_high_value=True,
            detected_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        )
        session.add(sig)
        await session.commit()
        await session.refresh(sig)

        worker = AutonomousTradingWorker()
        fake_plan = {
            "symbol": "$TESTMEME",
            "token_name": "Test Meme Coin",
            "action": "BUY",
            "direction": "BULLISH",
            "current_price": 0.012,
            "entry_low": 0.0119,
            "entry_high": 0.0121,
            "take_profit_1": 0.014,
            "take_profit_2": 0.016,
            "take_profit_3": 0.020,
            "stop_loss": 0.0115,
            "invalidation_condition": "Breaks below 0.0115",
            "risk_reward_ratio": 3.5,
            "suggested_allocation_pct": 5.0,
            "bullish_thesis": "High hype breakout",
        }

        with patch("src.modules.worker.autonomous_worker.AntiRugSecurityService.audit_token", new=AsyncMock(return_value={"is_safe": True, "safety_score": 90})), \
             patch.object(worker.advisory_service, "generate_investment_plan", new=AsyncMock(return_value=fake_plan)), \
             patch("src.modules.worker.autonomous_worker.telegram_service.broadcast_alert", new=AsyncMock(return_value=True)), \
             patch.object(worker, "_fetch_live_price", new=AsyncMock(return_value=68000.0)):
            await worker._scan_and_alert_market_opportunities()

        stmt = select(TrackedTradingPlan).where(TrackedTradingPlan.symbol == "$TESTMEME")
        created = (await session.execute(stmt)).scalars().first()
        assert created is not None, "Expected Meme Radar to submit TrackedTradingPlan!"
        assert created.asset_class == "MEME_COIN"
        assert created.execution_strategy == "FAST_SNIPING"
        assert float(created.entry_low) == 0.0119
        print(f"Created TrackedTradingPlan from Meme Radar: {created.plan_code} ({created.symbol}, {created.execution_strategy})")

        # No cleanup needed: the sandbox transaction is rolled back.

asyncio.run(main())
PY

echo "=== MEME RADAR PLAN SUBMISSION TEST PASSED ==="
