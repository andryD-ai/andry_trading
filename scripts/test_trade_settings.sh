#!/usr/bin/env bash
# ==============================================================================
# Test Script: Dynamic DB-backed Trade Settings & ./env Directory Management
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
echo " Running Trade Settings & ./env Management Test Suite"
echo "=========================================================="

# 1. Verify ./env folder and required files
echo "[1/6] Verifying ./env folder structure..."
if [ ! -d "env" ]; then
    echo "ERROR: ./env directory does not exist!"
    exit 1
fi

REQUIRED_TEMPLATES=("env/.env.example" "env/.env.dev.example" "env/.env.pro.example" "env/.env.trade.setting.example" ".env.example")
for f in "${REQUIRED_TEMPLATES[@]}"; do
    if [ ! -f "$f" ]; then
        echo "ERROR: Required template $f not found!"
        exit 1
    fi
done
echo "./env folder structure: OK"

# 2. Check Python syntax of all new/modified files
echo "[2/6] Checking syntax across settings module..."
"$PYTHON_BIN" -m py_compile src/modules/settings/service.py src/modules/settings/__init__.py scripts/dump_trade_settings.py
echo "Python syntax: 100% OK."

# 3. Test TradeSetting DB model and seeding
echo "[3/6] Testing TradeSetting ORM model & DB seeding..."
"$PYTHON_BIN" -c "
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from src.database.base import Base
from src.database.models import TradeSetting
from src.modules.settings.service import TradeSettingService

async def test_seeding():
    engine = create_async_engine('sqlite+aiosqlite:///:memory:', echo=False)
    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        
    async with session_maker() as session:
        # Seed
        inserted = await TradeSettingService.seed_default_settings(session)
        assert inserted > 0, f'Expected inserted > 0, got {inserted}'
        
        # Second seed should insert 0 (idempotent)
        inserted_again = await TradeSettingService.seed_default_settings(session)
        assert inserted_again == 0, f'Expected 0 on idempotent seed, got {inserted_again}'
        
        # Retrieve all
        all_settings = await TradeSettingService.get_all_settings(session)
        assert 'MAX_DAILY_LOSS_PCT' in all_settings, 'MAX_DAILY_LOSS_PCT missing'
        assert isinstance(all_settings['MAX_DAILY_LOSS_PCT'], float), 'Expected float type'
        assert all_settings['MAX_DAILY_LOSS_PCT'] == 2.00  # risk profile v2
        
        assert 'MANDATORY_STOP_LOSS' in all_settings
        assert all_settings['MANDATORY_STOP_LOSS'] is True
        
        assert 'MEME_PORTFOLIO_TOTAL_CAP' in all_settings
        assert all_settings['MEME_PORTFOLIO_TOTAL_CAP'] == 500.00
        
        assert 'DEFAULT_EXECUTION_MODE' in all_settings
        assert all_settings['DEFAULT_EXECUTION_MODE'] == 'DRY_RUN'
        
    await engine.dispose()
    print('TradeSetting ORM model and seeding: OK')

asyncio.run(test_seeding())
"

# 4. Test dynamic setting update in DB & auto-dump to runtime file
echo "[4/6] Testing dynamic setting updates in DB & auto-dump..."
"$PYTHON_BIN" -c "
import asyncio
from pathlib import Path
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from src.database.base import Base
from src.modules.settings.service import TradeSettingService

async def test_update():
    engine = create_async_engine('sqlite+aiosqlite:///:memory:', echo=False)
    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        
    async with session_maker() as session:
        # Cold start seed from example template
        await TradeSettingService.seed_default_settings(session)
        
        # Update MAX_DAILY_LOSS_PCT to 2.50
        await TradeSettingService.set_setting(session, 'MAX_DAILY_LOSS_PCT', 2.50, auto_dump_runtime=True)
        updated_val = await TradeSettingService.get_setting(session, 'MAX_DAILY_LOSS_PCT')
        assert updated_val == 2.50, f'Expected 2.50 in DB, got {updated_val}'
        
        # Verify runtime file ./env/.env.trade.setting was auto-updated
        runtime_path = Path('env/.env.trade.setting')
        assert runtime_path.exists(), 'Runtime env file should exist'
        runtime_content = runtime_path.read_text()
        assert 'MAX_DAILY_LOSS_PCT=2.5' in runtime_content, 'Runtime file must contain updated value'
        
        # Verify template ./env/.env.trade.setting.example is UNTOUCHED
        example_path = Path('env/.env.trade.setting.example')
        assert 'MAX_DAILY_LOSS_PCT=2.00' in example_path.read_text(), 'Example template must remain clean'
        
        # Restore to default in runtime file
        await TradeSettingService.set_setting(session, 'MAX_DAILY_LOSS_PCT', 3.00, auto_dump_runtime=True)
        
    await engine.dispose()
    print('Dynamic updates in DB and auto-dump to runtime file: OK')

asyncio.run(test_update())
"

# 5. Test dump to trade.setting.env
echo "[5/6] Testing dump to .env file..."
"$PYTHON_BIN" -c "
import asyncio
from pathlib import Path
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from src.database.base import Base
from src.modules.settings.service import TradeSettingService

async def test_dump():
    engine = create_async_engine('sqlite+aiosqlite:///:memory:', echo=False)
    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        
    temp_dump = Path('/tmp/test_trade.setting.env')
    async with session_maker() as session:
        await TradeSettingService.seed_default_settings(session)
        dumped = await TradeSettingService.dump_to_env_file(session, temp_dump)
        assert dumped.exists(), 'Dumped file does not exist'
        
        content = dumped.read_text()
        assert 'MAX_DAILY_LOSS_PCT=2.00' in content
        assert 'MEME_PORTFOLIO_TOTAL_CAP=500.00' in content
        assert 'MANDATORY_STOP_LOSS=true' in content
        assert '# Global Pre-Trade Risk Defaults' in content
        assert '# Meme Coin Fund Defaults (Isolated)' in content
        
    await engine.dispose()
    temp_dump.unlink(missing_ok=True)
    print('Dump to .env format: OK')

asyncio.run(test_dump())
"

# 6. Verify Pydantic configuration loader with ./env & root .env profile switching
echo "[6/6] Verifying Pydantic Settings integration with ./env & profile switching..."
"$PYTHON_BIN" -c "
import os
from pathlib import Path
from src.core.config import Settings, resolve_active_profile

# Default dev profile from root .env
assert resolve_active_profile() == 'dev', f'Expected dev, got {resolve_active_profile()}'
settings = Settings()
assert settings.environment == 'dev'
assert settings.max_daily_loss_pct == 2.0
assert settings.max_drawdown_pct == 10.0
assert settings.meme_portfolio_total_cap == 500.0
assert settings.mandatory_stop_loss is True

# Test switching to pro via ENVIRONMENT env var
os.environ['ENVIRONMENT'] = 'pro'
assert resolve_active_profile() == 'pro'
pro_settings = Settings()
assert pro_settings.environment == 'pro'
assert pro_settings.max_daily_loss_pct == 2.0

print('Pydantic Settings resolution and profile switcher: OK')
"

echo "=========================================================="
echo " ALL TRADE SETTINGS & ./env CHECKS PASSED (100%)"
echo "=========================================================="
