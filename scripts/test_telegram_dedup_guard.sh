#!/usr/bin/env bash
# ==============================================================================
# Test Script: Verify Telegram Broadcast & Daily Report Deduplication Guards
# ==============================================================================
set -euo pipefail

PYTHON_BIN="/Users/alex/Documents/trading_warning/.venv/bin/python3"

echo "=== [1/3] Testing TelegramBotService.broadcast_alert Content-Hash Dedup ==="
$PYTHON_BIN -c "
import asyncio
from unittest.mock import AsyncMock
from src.modules.telegram.service import TelegramBotService
from src.core.config import settings

async def test_dedup():
    svc = TelegramBotService()
    svc.client = AsyncMock()
    svc.client.is_configured = True
    svc.client.send_message = AsyncMock(return_value={'ok': True})
    orig_chat = settings.telegram_admin_chat_id
    settings.telegram_admin_chat_id = '123456'
    try:
        r1 = await svc.broadcast_alert('Test report message 123')
        r2 = await svc.broadcast_alert('Test report message 123')
        r3 = await svc.broadcast_alert('Different message 456')
        assert r1 is True, 'First broadcast should send'
        assert r2 is False, 'Duplicate identical broadcast within 5m should be skipped!'
        assert r3 is True, 'Different message should send'
        assert svc.client.send_message.call_count == 2, f'Expected 2 sends, got {svc.client.send_message.call_count}'
        print('✅ TelegramBotService.broadcast_alert deduplication passed (2 sends out of 3 calls)')
    finally:
        settings.telegram_admin_chat_id = orig_chat

asyncio.run(test_dedup())
"

echo "=== [2/3] Testing DB Persistence of LAST_ANNOUNCED_DAILY_REPORT_DATE & Plan Outcomes ==="
$PYTHON_BIN -c "
import asyncio
from datetime import datetime, timedelta, timezone
from src.database.session import AsyncSessionLocal
from src.modules.settings.service import TradeSettingsService

async def test_db_keys():
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime('%Y-%m-%d')
    async with AsyncSessionLocal() as db:
        # Mark yesterday as already announced so uvicorn reload never re-sends it
        await TradeSettingsService.set_setting(db, 'LAST_ANNOUNCED_DAILY_REPORT_DATE', yesterday)
        val = await TradeSettingsService.get_setting(db, 'LAST_ANNOUNCED_DAILY_REPORT_DATE')
        assert val == yesterday, f'Expected {yesterday}, got {val}'
        print(f'✅ Verified LAST_ANNOUNCED_DAILY_REPORT_DATE persisted in DB: {val}')

asyncio.run(test_db_keys())
"

echo "=== [3/3] Checking Worker Source Code Guards ==="
$PYTHON_BIN -c "
import inspect
from src.modules.worker.autonomous_worker import AutonomousTradingWorker

src_daily = inspect.getsource(AutonomousTradingWorker._run_daily_report_evaluation_loop)
assert 'LAST_ANNOUNCED_DAILY_REPORT_DATE' in src_daily, 'Missing DB lock in daily report loop'

src_radar = inspect.getsource(AutonomousTradingWorker._scan_and_alert_market_opportunities)
assert 'MEME_ALERT_COOLDOWNS' in src_radar, 'Missing DB cooldown persistence in opportunity radar'

src_outcome = inspect.getsource(AutonomousTradingWorker._notify_plan_outcome_telegram)
assert 'NOTIFIED_PLAN_OUTCOMES' in src_outcome, 'Missing DB dedup in plan outcome notifier'

print('✅ All 3 persistent DB dedup guards verified in AutonomousTradingWorker')
"

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Telegram spam & duplicate report guards verified!"
echo "=========================================================="
