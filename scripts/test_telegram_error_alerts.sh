#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Telegram System & API Error Notifications (Rate-Limited)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

echo "======================================================================"
echo "🚨 TELEGRAM API / SYSTEM ERROR ALERT TEST SUITE"
echo "======================================================================"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio
from unittest.mock import AsyncMock, patch
from src.modules.telegram.service import TelegramBotService

async def main():
    svc = TelegramBotService()
    sent_msgs = []

    async def fake_broadcast(text, **kwargs):
        sent_msgs.append(text)
        return True

    with patch.object(svc, "broadcast_alert", side_effect=fake_broadcast):
        # 1. Sends HTML-escaped error alert
        ok1 = await svc.notify_system_error("BYBIT_ORDER_REJECTED", "retCode=10001 <bad & input>", symbol="BTC/USDT", cooldown_seconds=300)
        assert ok1 is True and len(sent_msgs) == 1
        assert "BYBIT_ORDER_REJECTED" in sent_msgs[0]
        assert "BTC/USDT" in sent_msgs[0]
        assert "&lt;bad &amp; input&gt;" in sent_msgs[0]
        print("✅ [1] notify_system_error formats & HTML-escapes error alert")

        # 2. Rate-limited within cooldown for same source:symbol
        ok2 = await svc.notify_system_error("BYBIT_ORDER_REJECTED", "repeat error", symbol="BTC/USDT", cooldown_seconds=300)
        assert ok2 is False and len(sent_msgs) == 1
        print("✅ [2] Cooldown suppresses duplicate alert for same source:symbol")

        # 3. Different symbol or source still alerts
        ok3 = await svc.notify_system_error("BYBIT_ORDER_REJECTED", "eth error", symbol="ETH/USDT", cooldown_seconds=300)
        ok4 = await svc.notify_system_error("GEMINI_LLM_API", "429 quota", symbol="BTC/USDT", cooldown_seconds=300)
        assert ok3 is True and ok4 is True and len(sent_msgs) == 3
        print("✅ [3] Different symbol/source bypasses cooldown independently")

    # 4. Never raises even if broadcast_alert throws
    with patch.object(svc, "broadcast_alert", new=AsyncMock(side_effect=RuntimeError("network down"))):
        ok5 = await svc.notify_system_error("MARKET_API_CONGESTION", "timeout", cooldown_seconds=0)
        assert ok5 is False
    print("✅ [4] notify_system_error never raises when Telegram itself fails")

asyncio.run(main())
print("🎉 ALL TELEGRAM ERROR ALERT TESTS PASSED!")
EOF
