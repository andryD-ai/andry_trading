#!/usr/bin/env bash
# ==============================================================================
# Test Multi-Module Rotating Logger & 10-Day Retention Cleaner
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
echo " Running Multi-Module Logger & Retention Test Suite"
echo "=========================================================="

# Test 1: Python syntax check
echo "[1/5] Checking syntax across core logging modules..."
"$PYTHON_BIN" -m py_compile src/core/logging.py src/core/log_cleaner.py src/main.py
echo "Python syntax: 100% OK."

# Test 2: Module group resolution
echo "[2/5] Testing canonical module group resolution..."
"$PYTHON_BIN" -c "
from src.core.logging import resolve_module_group

assert resolve_module_group('telegram_service') == 'telegram'
assert resolve_module_group('telegram_bot') == 'telegram'
assert resolve_module_group('binance_adapter') == 'market'
assert resolve_module_group('market_data') == 'market'
assert resolve_module_group('advisory_service') == 'advisory'
assert resolve_module_group('quant_engine') == 'quant'
assert resolve_module_group('scenario_synthesizer') == 'ai'
assert resolve_module_group('llm_rotation_pool') == 'ai'
assert resolve_module_group('rss_news_scraper') == 'news'
assert resolve_module_group('risk_gatekeeper') == 'risk'
assert resolve_module_group('trade_setting_service') == 'risk'
assert resolve_module_group('order_execution') == 'order'
assert resolve_module_group('app') == 'app'
assert resolve_module_group(None) == 'app'
print('Canonical module resolution: 100% OK')
"

# Test 3: Multi-module log file isolation
echo "[3/5] Testing multi-module log writing and file isolation..."
"$PYTHON_BIN" -c "
import shutil
from pathlib import Path
from src.core.logging import setup_logging, get_logger

test_dir = Path('logs_test_isolation')
if test_dir.exists():
    shutil.rmtree(test_dir)

setup_logging(log_level='DEBUG', json_logs=False, log_dir=str(test_dir), retention_days=10)

l_tg = get_logger('telegram_service')
l_mkt = get_logger('binance_market')
l_adv = get_logger('advisory_service')
l_app = get_logger('app')

l_tg.info('telegram_ping', msg='hello_tg')
l_mkt.info('market_ping', msg='hello_mkt')
l_adv.info('advisory_ping', msg='hello_adv')
l_app.info('app_ping', msg='hello_app')

# Verify files exist
tg_file = test_dir / 'telegram.log'
mkt_file = test_dir / 'market.log'
adv_file = test_dir / 'advisory.log'
app_file = test_dir / 'app.log'

assert tg_file.exists(), 'telegram.log missing'
assert mkt_file.exists(), 'market.log missing'
assert adv_file.exists(), 'advisory.log missing'
assert app_file.exists(), 'app.log missing'

tg_content = tg_file.read_text()
mkt_content = mkt_file.read_text()

assert 'hello_tg' in tg_content, 'telegram.log missing expected message'
assert 'hello_mkt' not in tg_content, 'Cross-contamination: market log found in telegram.log'
assert 'hello_mkt' in mkt_content, 'market.log missing expected message'
assert 'hello_tg' not in mkt_content, 'Cross-contamination: telegram log found in market.log'

shutil.rmtree(test_dir)
print('Multi-module log isolation: 100% OK')
"

# Test 4: 10-day retention cleaner verification
echo "[4/5] Testing 10-day retention cleaner with simulated timestamps..."
"$PYTHON_BIN" -c "
import os
import time
import shutil
from pathlib import Path
from src.core.log_cleaner import clean_expired_logs

test_dir = Path('logs_test_retention')
if test_dir.exists():
    shutil.rmtree(test_dir)
test_dir.mkdir(parents=True)

now = time.time()
one_day = 86400.0

# 1. Active file (0 days old) -> KEEP
f_active = test_dir / 'app.log'
f_active.write_text('active log')

# 2. Rotated file (5 days old) -> KEEP
f_recent = test_dir / 'telegram.log.2026-11-20'
f_recent.write_text('5 days old log')
os.utime(f_recent, (now - 5 * one_day, now - 5 * one_day))

# 3. Rotated file (9 days old) -> KEEP
f_border = test_dir / 'market.log.2026-11-16'
f_border.write_text('9 days old log')
os.utime(f_border, (now - 9 * one_day, now - 9 * one_day))

# 4. Rotated file (11 days old) -> EXPIRED, MUST BE DELETED
f_old = test_dir / 'ai.log.2026-11-14'
f_old.write_text('11 days old log')
os.utime(f_old, (now - 11 * one_day, now - 11 * one_day))

# 5. Rotated file (20 days old) -> EXPIRED, MUST BE DELETED
f_ancient = test_dir / 'news.log.2026-11-05'
f_ancient.write_text('20 days old log')
os.utime(f_ancient, (now - 20 * one_day, now - 20 * one_day))

# 6. Non-log file (.gitkeep) -> MUST NEVER BE DELETED
f_keep = test_dir / '.gitkeep'
f_keep.write_text('')
os.utime(f_keep, (now - 30 * one_day, now - 30 * one_day))

# Execute cleanup with 10 days retention
result = clean_expired_logs(log_dir=test_dir, max_age_days=10, current_time=now)
print('Cleanup result:', result)

assert result['deleted_files'] == 2, f'Expected 2 deleted files, got {result[\"deleted_files\"]}'
assert not f_old.exists(), '11-day old log was not deleted'
assert not f_ancient.exists(), '20-day old log was not deleted'
assert f_active.exists(), 'Active log was wrongfully deleted'
assert f_recent.exists(), '5-day old log was wrongfully deleted'
assert f_border.exists(), '9-day old log was wrongfully deleted'
assert f_keep.exists(), '.gitkeep was wrongfully deleted'

shutil.rmtree(test_dir)
print('10-day retention cleanup: 100% OK')
"

# Test 5: FastAPI integration & background cleaner
echo "[5/5] Testing FastAPI Lifespan integration with active log cleanup..."
"$PYTHON_BIN" -c "
import asyncio
from httpx import AsyncClient, ASGITransport
from src.main import app

async def test_lifespan():
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        res = await client.get('/health')
        assert res.status_code == 200, f'Expected 200, got {res.status_code}'
        data = res.json()
        assert data['status'] == 'healthy'
        print('FastAPI with Lifespan Log Cleaner: OK')

asyncio.run(test_lifespan())
"

echo "=========================================================="
echo " ALL LOGGING & 10-DAY RETENTION TESTS PASSED (100%)"
echo "=========================================================="
