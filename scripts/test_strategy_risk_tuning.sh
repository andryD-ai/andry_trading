#!/usr/bin/env bash
# ==============================================================================
# Test Script: Strategy, R:R & Risk Protection Tuning Verification
# ==============================================================================
set -euo pipefail

PYTHON_BIN="/Users/alex/Documents/trading_warning/.venv/bin/python3"

echo "=== [1/3] Verifying Updated trade_settings in DB ==="
$PYTHON_BIN -c "
import asyncio, logging
from sqlalchemy import text
from src.database.session import AsyncSessionLocal
from src.modules.settings.service import TradeSettingsService

logging.getLogger('sqlalchemy.engine').setLevel(logging.WARNING)

expected = {
    'CAPITAL_MEMECOIN_USD': '200.00',
    'MEME_PORTFOLIO_TOTAL_CAP': '200.00',
    'MEME_HARD_STOP_LOSS_PCT': '12.00',
    'MEME_CAPITAL_RECOVERY_PROFIT_PCT': '35.00',
    'MEME_MAX_ORDER_TICKET_USD': '20.00',
    'MEME_MAX_SLIPPAGE_PCT': '2.50',
    'ADVISORY_MIN_RR_RATIO': '1.80',
    'MAX_OPEN_POSITIONS_NORMAL': '6',
    'MAX_SAME_DIRECTION_RATIO': '0.60',
}

async def main():
    async with AsyncSessionLocal() as s:
        await TradeSettingsService.load_cache(s)
        res = await s.execute(text('SELECT key, value FROM trade_settings WHERE key = ANY(:keys)'), {'keys': list(expected.keys())})
        got = dict(res.fetchall())
        for k, v in expected.items():
            assert got.get(k) == v, f'{k}: expected {v}, got {got.get(k)}'
        print('✅ All tuned trade_settings verified in DB & cache')

asyncio.run(main())
"

echo "=== [2/3] Verifying Actual R:R & Tighter SL in ScenarioSynthesizer ==="
$PYTHON_BIN -c "
import asyncio
from src.database.session import AsyncSessionLocal
from src.modules.settings.service import TradeSettingsService
from src.modules.ai.scenario_synthesizer import ScenarioSynthesizer

async def load_cache():
    async with AsyncSessionLocal() as s:
        await TradeSettingsService.load_cache(s)

asyncio.run(load_cache())
synth = ScenarioSynthesizer()

# 1. Mainstream LONG
p_long = synth.generate_investment_plan(
    symbol='BTC/USDT',
    asset_class='MAINSTREAM_ALTCOIN',
    current_price=60000.0,
    quant_features={'atr_14': 1000.0, 'market_regime': 'BULLISH_TRENDING', 'rsi_14': 55.0},
)
mid_long = (p_long.entry_low + p_long.entry_high) / 2.0
rr_long = (p_long.take_profit_1 - mid_long) / (mid_long - p_long.stop_loss)
assert p_long.direction == 'BULLISH'
assert 1.95 <= rr_long <= 2.05 and abs(p_long.risk_reward_ratio - round(rr_long, 2)) < 0.05, f'Unexpected LONG R:R: {rr_long} vs {p_long.risk_reward_ratio}'
print(f'✅ MAINSTREAM LONG R:R={p_long.risk_reward_ratio} (entry_mid={mid_long}, sl={p_long.stop_loss}, tp1={p_long.take_profit_1})')

# 2. Mainstream SHORT
p_short = synth.generate_investment_plan(
    symbol='ETH/USDT',
    asset_class='MAINSTREAM_ALTCOIN',
    current_price=2000.0,
    quant_features={'atr_14': 40.0, 'market_regime': 'BEARISH_TRENDING', 'rsi_14': 38.0},
)
mid_short = (p_short.entry_low + p_short.entry_high) / 2.0
rr_short = (mid_short - p_short.take_profit_1) / (p_short.stop_loss - mid_short)
assert p_short.direction == 'BEARISH'
assert 1.95 <= rr_short <= 2.05 and abs(p_short.risk_reward_ratio - round(rr_short, 2)) < 0.05, f'Unexpected SHORT R:R: {rr_short} vs {p_short.risk_reward_ratio}'
print(f'✅ MAINSTREAM SHORT R:R={p_short.risk_reward_ratio} (entry_mid={mid_short}, sl={p_short.stop_loss}, tp1={p_short.take_profit_1})')

# 3. MEME_COIN tighter SL (12% from entry_mid) & earlier TP1 (35%)
p_meme = synth.generate_investment_plan(
    symbol='\$TESTMEME',
    asset_class='MEME_COIN',
    current_price=1.0,
)
mid_meme = (p_meme.entry_low + p_meme.entry_high) / 2.0
sl_pct_from_entry = (mid_meme - p_meme.stop_loss) / mid_meme * 100.0
tp1_pct_from_entry = (p_meme.take_profit_1 - mid_meme) / mid_meme * 100.0
assert 11.5 <= sl_pct_from_entry <= 12.5, f'Expected ~12% SL from entry, got {sl_pct_from_entry:.2f}%'
assert 34.5 <= tp1_pct_from_entry <= 35.5, f'Expected ~35% TP1 from entry, got {tp1_pct_from_entry:.2f}%'
assert p_meme.risk_reward_ratio >= 2.8, f'Expected Meme R:R >= 2.8, got {p_meme.risk_reward_ratio}'
print(f'✅ MEME_COIN SL={sl_pct_from_entry:.2f}%, TP1={tp1_pct_from_entry:.2f}%, R:R={p_meme.risk_reward_ratio}')
"

echo "=== [3/3] Verifying Clean Reset State of Portfolio & Plans ==="
$PYTHON_BIN -c "
import asyncio, logging
from sqlalchemy import text
from src.database.session import AsyncSessionLocal
logging.getLogger('sqlalchemy.engine').setLevel(logging.WARNING)
async def main():
    async with AsyncSessionLocal() as s:
        p = (await s.execute(text(\"SELECT initial_balance_usd, cash_balance_usd, realized_pnl_usd FROM portfolios WHERE name='DEFAULT_PAPER'\"))).fetchone()
        assert p and float(p.cash_balance_usd) == float(p.initial_balance_usd) == 1500.0 and float(p.realized_pnl_usd) == 0.0, f'Unexpected portfolio state: {p}'
        for tbl in ['tracked_trading_plans', 'paper_positions', 'paper_orders', 'daily_trade_reports']:
            cnt = (await s.execute(text(f'SELECT COUNT(*) FROM {tbl}'))).scalar()
            assert cnt == 0, f'Expected 0 rows in {tbl}, got {cnt}'
        print('✅ Portfolio reset to \$1,500.00 & 0 old plans/positions/orders/reports')
asyncio.run(main())
"

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Strategy & Risk Tuning + Clean Reset!"
echo "=========================================================="
