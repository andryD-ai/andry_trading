#!/usr/bin/env bash
# ==============================================================================
# Test Script: Telegram Interactive Bot Module & Command Menu Verification
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
if [ ! -f "$PYTHON_BIN" ]; then
    PYTHON_BIN="python3"
fi

echo "=========================================================="
echo " Running Telegram Interactive Bot Test Suite"
echo "=========================================================="

# 1. Syntax check
echo "[1/6] Checking syntax across Telegram modules..."
"$PYTHON_BIN" -m py_compile \
    src/integrations/telegram/__init__.py \
    src/integrations/telegram/client.py \
    src/integrations/telegram/formatter.py \
    src/integrations/telegram/security.py \
    src/integrations/telegram/handlers.py \
    src/modules/telegram/__init__.py \
    src/modules/telegram/service.py \
    src/modules/telegram/router.py
echo "Python syntax: 100% OK."

# 2. Verify Command Menu Definitions
echo "[2/6] Verifying Telegram Interactive Command Menu..."
"$PYTHON_BIN" -c "
from src.integrations.telegram.client import BOT_COMMANDS_MENU

assert len(BOT_COMMANDS_MENU) >= 8, f'Expected at least 8 commands, got {len(BOT_COMMANDS_MENU)}'
cmds = {c['command']: c['description'] for c in BOT_COMMANDS_MENU}

required_cmds = ['start', 'menu', 'help', 'watch', 'analyze', 'status', 'settings', 'set', 'kill_switch']
for r in required_cmds:
    assert r in cmds, f'Command /{r} missing from menu'
    assert len(cmds[r]) > 5, f'Description for /{r} too short: {cmds[r]}'

print(f'Bot Command Menu: OK ({len(BOT_COMMANDS_MENU)} commands defined)')
"

# 3. Test Formatter & Inline Keyboards
echo "[3/6] Testing Telegram HTML Formatter & Keyboards..."
"$PYTHON_BIN" -c "
from src.integrations.telegram.formatter import TelegramFormatter

# Test HTML escape
assert TelegramFormatter.escape('<script>alert(1)</script>') == '&lt;script&gt;alert(1)&lt;/script&gt;'

# Test welcome menu
menu_html = TelegramFormatter.format_welcome_menu(chat_id=123456, is_admin=True)
assert 'TRADING-WARNING' in menu_html
assert '123456' in menu_html
assert '/watch' in menu_html
assert '/analyze' in menu_html

# Test Dual Scenario Alert
mock_analysis = {
    'current_price': 60000.0,
    'bullish_scenario': {
        'probability': 0.65,
        'entry_zone_low': 59500.0,
        'entry_zone_high': 60200.0,
        'tp1': 62500.0,
        'tp2': 65000.0,
        'risk_reward_ratio': 2.5,
        'thesis': 'Breakout trend continuation'
    },
    'bearish_scenario': {
        'invalidation_level': 58500.0,
        'recommended_stop_loss': 58000.0,
        'worst_case_drawdown_pct': 4.2,
        'risk_factors_summary': 'Macro volatility risk'
    },
    'quant_features': {
        'regime': 'TRENDING_BULLISH',
        'rsi_14': 58.4,
        'volume_spike_ratio': 2.1
    },
    'actionable_advice': 'Xem xét mở vị thế với tỷ trọng an toàn.'
}

alert_html = TelegramFormatter.format_dual_scenario_alert('BTC/USDT', 60000.0, '1h', mock_analysis, advisory_id=101)
assert 'PHƯƠNG ÁN 1: CƠ HỘI TĂNG GIÁ' in alert_html
assert 'PHƯƠNG ÁN 2: KỊCH BẢN RỦI RO' in alert_html
assert '58,000.00' in alert_html
assert 'BTC/USDT' in alert_html

# Test keyboard
kb = TelegramFormatter.create_advisory_keyboard('BTC/USDT', 101)
assert 'inline_keyboard' in kb
buttons = [b['text'] for row in kb['inline_keyboard'] for b in row]
assert '🟢 DUYỆT VÀO LỆNH' in buttons
assert '🔴 TỪ CHỐI' in buttons

print('Telegram Formatter & Keyboards: OK')
"

# 4. Test Security Whitelist and Kill Switch verification
echo "[4/6] Testing Security Whitelist & Kill-Switch Token..."
"$PYTHON_BIN" -c "
from src.core.config import settings
from src.integrations.telegram.security import TelegramSecurity

# Test kill switch
secret = settings.telegram_kill_switch_secret
assert TelegramSecurity.verify_kill_switch_token(secret) is True
assert TelegramSecurity.verify_kill_switch_token('wrong_token') is False
assert TelegramSecurity.verify_kill_switch_token('') is False

# Test admin whitelist
if settings.telegram_admin_chat_id is not None:
    assert TelegramSecurity.is_authorized(settings.telegram_admin_chat_id) is True
    assert TelegramSecurity.is_authorized(999999999) is False
else:
    # Bootstrap mode allows discovery
    assert TelegramSecurity.is_authorized(12345) is True

print('Security Whitelist & Kill Switch: OK')
"

# 5. Test Command Handlers execution
echo "[5/6] Testing Telegram Command Handlers..."
"$PYTHON_BIN" -c "
import asyncio
from src.integrations.telegram.client import TelegramBotClient
from src.integrations.telegram.handlers import TelegramCommandHandler

class MockClient(TelegramBotClient):
    async def send_message(self, *args, **kwargs):
        return {'ok': True, 'result': {'message_id': 123}}
    async def answer_callback_query(self, *args, **kwargs):
        return {'ok': True}
    async def edit_message_text(self, *args, **kwargs):
        return {'ok': True}

async def test_commands():
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
    from src.database.base import Base
    
    engine = create_async_engine('sqlite+aiosqlite:///:memory:', echo=False)
    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        
    mock_cli = MockClient()
    handler = TelegramCommandHandler(client=mock_cli, session_maker=session_maker)
    from src.core.config import settings
    chat_id = settings.telegram_admin_chat_id or 123456789
    
    # Test /start
    res_start = await handler.handle_message({'chat': {'id': chat_id}, 'text': '/start'})
    assert res_start.get('status') == 'ok', f'Failed /start: {res_start}'
    
    # Test /status
    res_status = await handler.handle_message({'chat': {'id': chat_id}, 'text': '/status'})
    assert res_status.get('status') == 'ok', f'Failed /status: {res_status}'
    
    # Test /watch list
    res_watch = await handler.handle_message({'chat': {'id': chat_id}, 'text': '/watch'})
    assert res_watch.get('status') == 'ok', f'Failed /watch: {res_watch}'
    
    # Test /settings
    res_set = await handler.handle_message({'chat': {'id': chat_id}, 'text': '/settings'})
    assert res_set.get('status') == 'ok', f'Failed /settings: {res_set}'
    
    # Test /set command
    res_change = await handler.handle_message({'chat': {'id': chat_id}, 'text': '/set MAX_DAILY_LOSS_PCT 3.5'})
    assert res_change.get('status') == 'ok', f'Failed /set: {res_change}'
    
    # Test callback query approve
    res_cb = await handler.handle_callback_query({
        'id': 'query_1',
        'data': 'adv_app_999',
        'message': {'chat': {'id': chat_id}, 'message_id': 456}
    })
    assert res_cb.get('status') == 'ok'
    assert res_cb.get('action') == 'approved'
    
    # Test callback query reject
    res_cb_rej = await handler.handle_callback_query({
        'id': 'query_2',
        'data': 'adv_rej_999',
        'message': {'chat': {'id': chat_id}, 'message_id': 456}
    })
    assert res_cb_rej.get('status') == 'ok'
    assert res_cb_rej.get('action') == 'rejected'

asyncio.run(test_commands())
print('Telegram Command Handlers: OK')
"

# 6. Test FastAPI Webhook Router Endpoints E2E
echo "[6/6] Testing FastAPI Telegram Router E2E..."
"$PYTHON_BIN" -c "
from fastapi.testclient import TestClient
from src.main import app

from src.core.config import settings
client = TestClient(app)

# Status endpoint
resp_status = client.get('/api/v1/telegram/status')
assert resp_status.status_code == 200, f'Status endpoint failed: {resp_status.text}'
status_data = resp_status.json()
assert 'is_configured' in status_data
assert 'environment' in status_data

# Setup commands endpoint
resp_cmd = client.post('/api/v1/telegram/setup-commands')
assert resp_cmd.status_code == 200, f'Setup commands failed: {resp_cmd.text}'

admin_id = settings.telegram_admin_chat_id or 123456789
# Webhook message endpoint
mock_update = {
    'update_id': 10001,
    'message': {
        'message_id': 1,
        'chat': {'id': admin_id, 'type': 'private'},
        'text': '/status'
    }
}
resp_webhook = client.post('/api/v1/telegram/webhook', json=mock_update)
assert resp_webhook.status_code == 200, f'Webhook message failed: {resp_webhook.text}'
assert resp_webhook.json().get('ok') is True

print('FastAPI Telegram Webhook Router E2E: OK')
"

echo "=========================================================="
echo " ALL TELEGRAM BOT & COMMAND MENU TESTS PASSED (100%)"
echo "=========================================================="
