#!/usr/bin/env bash
# =================================================================
# Test Suite: Bearish Downward Take Profit & No Forced Long Trend
# Ensures:
# 1. When market is BEARISH, analysis forecasts DOWN with downward TP (TP < Entry)
# 2. Stop loss is placed above resistance (SL > Entry)
# 3. Strictly prevents forcing long/buy orders into downtrend (advises Stand Aside/Cash)
# 4. Telegram alert & keyboard reflect downward TP & defensive actions
# =================================================================
set -eo pipefail

echo "================================================================="
echo "  TEST SUITE: BEARISH DOWNWARD TP & NO FORCED LONG IN DOWNTREND"
echo "================================================================="

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

export PYTHONPATH="$ROOT_DIR"
PYTHON_BIN="$ROOT_DIR/.venv/bin/python"

if [ ! -f "$PYTHON_BIN" ]; then
    PYTHON_BIN="python3"
fi

$PYTHON_BIN -c "
import asyncio
import sys
from decimal import Decimal
from src.modules.ai.scenario_synthesizer import ScenarioSynthesizer
from src.modules.advisory.service import AdvisoryService
from src.integrations.telegram.formatter import TelegramFormatter

print('--- [1/4] Testing ScenarioSynthesizer Heuristic for BEARISH Regime ---')
synth = ScenarioSynthesizer()
bear_features = {
    'current_price': 60000.0,
    'atr_14': 1200.0,
    'rsi_14': 32.0,  # Bearish RSI
    'market_regime': 'TRENDING_BEARISH',
    'volume_spike_ratio': 1.4,
}
res = synth._fallback_heuristic('BTC/USDT', bear_features)

assert res.primary_direction == 'BEARISH', f'Expected BEARISH but got {res.primary_direction}'
curr_p = res.current_price
d = res.bearish

# Downward Take Profit verification: TP1 and TP2 must be below current price
assert d.target_tp1 is not None, 'Bearish target_tp1 must be set'
assert d.target_tp1 < curr_p, f'Bearish TP1 ({d.target_tp1}) must be below current price ({curr_p})'
assert d.target_tp2 < d.target_tp1, f'Bearish TP2 ({d.target_tp2}) must be below TP1 ({d.target_tp1})'
assert d.mandatory_stop_loss > curr_p, f'Bearish SL ({d.mandatory_stop_loss}) must be above current price ({curr_p})'

# Verification that advice does NOT force buying in downtrend
unpos_adv = res.advice.unpositioned_trader
assert ('KHÔNG ÉP VÀO LỆNH MUA' in unpos_adv or 'ĐỨNG NGOÀI' in unpos_adv), f'Advice must advise not forcing buy in downtrend, got: {unpos_adv}'
print('✅ [1/4] ScenarioSynthesizer downward TP & anti-forced-long: PASS')

print('--- [2/4] Testing AdvisoryService format_telegram_alert for BEARISH ---')
tg_alert = AdvisoryService.format_telegram_alert(res, {'trigger_signal_type': 'EMA_BREAKDOWN'})
assert 'DỰ BÁO XU HƯỚNG: ĐI XUỐNG' in tg_alert, 'Telegram alert must explicitly state trend is DOWN'
assert 'Mục tiêu chốt lời xuống (TP1)' in tg_alert, 'Must state chốt lời xuống for TP1'
assert 'KHÔNG ÉP VÀO LỆNH MUA' in tg_alert, 'Must include warning not to force buy into downtrend'
assert '[ 🛡️ ĐỨNG NGOÀI (BẢO TOÀN VỐN) ]' in tg_alert, 'Must include Stand-Aside button'
print('✅ [2/4] AdvisoryService format_telegram_alert: PASS')

print('--- [3/4] Testing TelegramFormatter dual-scenario alert & keyboard ---')
mock_analysis = {
    'primary_direction': 'BEARISH',
    'current_price': 60000.0,
    'quant_features': {'market_regime': 'TRENDING_BEARISH', 'rsi_14': 32.0, 'volume_spike_ratio': 1.4},
    'bullish_opportunity': res.bullish.model_dump(),
    'downside_risks': res.bearish.model_dump(),
    'actionable_advice': res.advice.model_dump(),
}
formatted_msg = TelegramFormatter.format_dual_scenario_alert('BTC/USDT', 60000.0, '1h', mock_analysis, advisory_id=999)
assert 'DỰ BÁO XU HƯỚNG: ĐI XUỐNG' in formatted_msg, 'Formatted alert must indicate downward trend'
assert 'Mục tiêu chốt lời xuống (TP1)' in formatted_msg, 'Formatted alert must show downward TP1'
assert 'KHÔNG ÉP VÀO LỆNH MUA' in formatted_msg, 'Must include risk rule not to force buy'

kb = TelegramFormatter.create_advisory_keyboard('BTC/USDT', 999, direction='BEARISH')
buttons_text = [btn['text'] for row in kb['inline_keyboard'] for btn in row]
assert any('ĐỨNG NGOÀI' in b for b in buttons_text), f'Keyboard must contain ĐỨNG NGOÀI button: {buttons_text}'
assert any('DUYỆT LỆNH SHORT' in b for b in buttons_text), f'Keyboard must contain SHORT button: {buttons_text}'
assert not any('DUYỆT VÀO LỆNH MUA' in b for b in buttons_text), f'Keyboard must not force buy in downtrend: {buttons_text}'
print('✅ [3/4] TelegramFormatter alert & keyboard: PASS')

print('--- [4/4] Testing InvestmentPlanResult Synthesis for BEARISH Coin ---')
plan = synth.generate_investment_plan(
    symbol='BTC/USDT',
    asset_class='MAINSTREAM_ALTCOIN',
    current_price=60000.0,
    quant_features=bear_features,
)
assert plan.direction == 'BEARISH', f'Expected BEARISH direction but got {plan.direction}'
assert plan.action == 'SELL', f'Expected SELL action but got {plan.action}'
assert plan.take_profit_1 < plan.current_price, f'TP1 ({plan.take_profit_1}) must be below current price ({plan.current_price})'
assert plan.take_profit_2 < plan.take_profit_1, f'TP2 ({plan.take_profit_2}) must be below TP1 ({plan.take_profit_1})'
assert plan.stop_loss > plan.current_price, f'Stop loss ({plan.stop_loss}) must be above current price ({plan.current_price})'
assert 'Short' in plan.execution_strategy or 'SWING_SHORT' in plan.execution_strategy, f'Strategy must be short: {plan.execution_strategy}'
print('✅ [4/4] InvestmentPlanResult synthesis for BEARISH: PASS')

print('All verification steps succeeded!')
"

echo "================================================================="
echo "  ALL 4 BEARISH DOWNWARD TP & NO FORCED LONG TESTS PASSED 100%!"
echo "================================================================="
