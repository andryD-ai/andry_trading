#!/usr/bin/env bash
# ==============================================================================
# Test Script: 3x Price Retry, No Synthetic Fallback, & News API Congestion Guard
# ==============================================================================
set -euo pipefail

PYTHON_BIN="/Users/alex/Documents/trading_warning/.venv/bin/python3"

echo "=== [1/3] Testing MemePriceAggregator allow_fallback=False ==="
$PYTHON_BIN -c "
import asyncio
from unittest.mock import AsyncMock, patch
from src.modules.market.meme_price_aggregator import MemePriceAggregator

async def main():
    agg = MemePriceAggregator()
    with patch.object(agg, '_fetch_okx_ticker', new=AsyncMock(return_value=None)), \
         patch.object(agg, '_fetch_dexscreener_search', new=AsyncMock(return_value=None)):
        q_no_fb = await agg.fetch_token_quote('NONEXISTENT_MEME_XYZ_999', allow_fallback=False)
        assert q_no_fb is None, f'Expected None when allow_fallback=False, got {q_no_fb}'

        q_fb = await agg.fetch_token_quote('NONEXISTENT_MEME_XYZ_999', allow_fallback=True)
        assert q_fb is not None and q_fb.get('is_fallback') is True and q_fb.get('price_usd') == 0.085
    print('✅ MemePriceAggregator: allow_fallback=False returns None (no fake 0.085)')

asyncio.run(main())
"

echo "=== [2/3] Testing _fetch_live_price_with_retry (3 attempts + recovery) ==="
$PYTHON_BIN -c "
import asyncio
from unittest.mock import AsyncMock, patch
from src.modules.worker.autonomous_worker import AutonomousTradingWorker

async def main():
    w = AutonomousTradingWorker()
    calls = {'n': 0}

    async def flaky_fetch(sym, contract_address=None):
        calls['n'] += 1
        return 1.23 if calls['n'] == 3 else None

    with patch.object(w, '_fetch_live_price', side_effect=flaky_fetch), \
         patch('asyncio.sleep', new=AsyncMock()):
        px = await w._fetch_live_price_with_retry('SOL/USDT', max_retries=3)
        assert px == 1.23 and calls['n'] == 3, f'Expected 1.23 on 3rd attempt, got px={px}, calls={calls[\"n\"]}'

    calls['n'] = 0
    async def dead_fetch(sym, contract_address=None):
        calls['n'] += 1
        return None

    with patch.object(w, '_fetch_live_price', side_effect=dead_fetch), \
         patch('asyncio.sleep', new=AsyncMock()):
        px_none = await w._fetch_live_price_with_retry('DEADCOIN', max_retries=3)
        assert px_none is None and calls['n'] == 3, f'Expected None after 3 retries, got {px_none} ({calls[\"n\"]} calls)'

    print('✅ _fetch_live_price_with_retry verified (3 retries + recovery + None on total failure)')

asyncio.run(main())
"

echo "=== [3/3] Testing Broad API Congestion Guard vs Isolated 3x Failure Auto-Exit ==="
$PYTHON_BIN -c "
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from src.modules.worker.autonomous_worker import AutonomousTradingWorker

async def main():
    w = AutonomousTradingWorker()

    mock_service = MagicMock()
    mock_service.get_all_plans = AsyncMock(side_effect=[
        [{'id': 1, 'plan_code': 'P-BTC', 'symbol': 'BTC/USDT', 'initial_price': 60000.0},
         {'id': 2, 'plan_code': 'P-MEME', 'symbol': '\$BADMEME', 'initial_price': 0.5}],
        [],
    ])
    mock_service.manual_close_plan = AsyncMock(return_value={'success': True})

    # Case A: Broad congestion (both BTC/USDT and \$BADMEME fail 3 times) -> MUST NOT close!
    with patch('src.modules.worker.autonomous_worker.async_session_factory') as mock_sf, \
         patch('src.modules.worker.autonomous_worker.PlanTrackingService', return_value=mock_service), \
         patch.object(w.advisory_service.market, 'fetch_historical_candles', new=AsyncMock(return_value=[])), \
         patch.object(w, '_fetch_live_price_with_retry', new=AsyncMock(return_value=None)):
        mock_sf.return_value.__aenter__ = AsyncMock(return_value=MagicMock())
        mock_sf.return_value.__aexit__ = AsyncMock(return_value=False)
        for _ in range(3):
            mock_service.get_all_plans = AsyncMock(side_effect=[
                [{'id': 1, 'plan_code': 'P-BTC', 'symbol': 'BTC/USDT', 'initial_price': 60000.0},
                 {'id': 2, 'plan_code': 'P-MEME', 'symbol': '\$BADMEME', 'initial_price': 0.5}],
                [],
            ])
            await w._evaluate_open_plans()
        assert mock_service.manual_close_plan.call_count == 0, 'Must NOT auto-close during broad API congestion!'
    print('✅ Broad API congestion guard preserved active positions')

    # Case B: Isolated failure (BTC/USDT succeeds, \$BADMEME fails 3 consecutive cycles) -> auto-exit \$BADMEME only
    w._price_fail_streaks.clear()
    mock_service.manual_close_plan.reset_mock()
    mock_service.update_plans_with_market_price = AsyncMock(return_value=[])

    async def selective_price(sym, **kwargs):
        return 60000.0 if 'BTC' in sym else None

    with patch('src.modules.worker.autonomous_worker.async_session_factory') as mock_sf, \
         patch('src.modules.worker.autonomous_worker.PlanTrackingService', return_value=mock_service), \
         patch.object(w.advisory_service.market, 'fetch_historical_candles', new=AsyncMock(return_value=[])), \
         patch.object(w, '_fetch_live_price_with_retry', side_effect=selective_price), \
         patch('src.modules.worker.autonomous_worker.telegram_service.broadcast_alert', new=AsyncMock()):
        mock_sf.return_value.__aenter__ = AsyncMock(return_value=MagicMock())
        mock_sf.return_value.__aexit__ = AsyncMock(return_value=False)
        for _ in range(3):
            mock_service.get_all_plans = AsyncMock(side_effect=[
                [{'id': 1, 'plan_code': 'P-BTC', 'symbol': 'BTC/USDT', 'initial_price': 60000.0},
                 {'id': 2, 'plan_code': 'P-MEME', 'symbol': '\$BADMEME', 'initial_price': 0.5}],
                [],
            ])
            await w._evaluate_open_plans()
        assert mock_service.manual_close_plan.call_count == 1, f'Expected 1 isolated auto-close, got {mock_service.manual_close_plan.call_count}'
        assert mock_service.manual_close_plan.call_args.kwargs['plan_id'] == 2
        assert mock_service.manual_close_plan.call_args.kwargs['reason'] == 'DATA_FEED_UNAVAILABLE_3X'
    print('✅ Isolated 3x failure auto-exited \$BADMEME safely without touching BTC/USDT')

asyncio.run(main())
"

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: 3x Retry & News API Congestion Guard!"
echo "=========================================================="
