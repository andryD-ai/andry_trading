#!/usr/bin/env bash
# ==============================================================================
# Automated Test Suite: Strict USDT Pair Normalization & Live Price Verification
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
echo " Running USDT Pairs & Live Spot Price Verification Suite"
echo "=========================================================="

# Test 1: Python syntax check
echo "[1/4] Checking syntax across market & telegram modules..."
"$PYTHON_BIN" -m py_compile src/integrations/market/binance.py src/integrations/telegram/handlers.py src/modules/market/router.py src/modules/advisory/service.py
echo "Python syntax: 100% OK."

# Test 2: Unit tests for normalize_to_usdt_pair and BinanceAdapter
echo "[2/4] Testing normalize_to_usdt_pair and Binance ticker methods..."
"$PYTHON_BIN" -c "
import asyncio
from src.integrations.market.binance import normalize_to_usdt_pair, BinanceSpotMarketAdapter

# 1. Normalization tests
assert normalize_to_usdt_pair('BTC') == 'BTC/USDT'
assert normalize_to_usdt_pair('btc') == 'BTC/USDT'
assert normalize_to_usdt_pair('BTC/USDT') == 'BTC/USDT'
assert normalize_to_usdt_pair('BTCUSDT') == 'BTC/USDT'
assert normalize_to_usdt_pair('BTC-USDT') == 'BTC/USDT'
assert normalize_to_usdt_pair('ETH/BTC') == 'ETH/USDT'
assert normalize_to_usdt_pair('SOL/EUR') == 'SOL/USDT'
assert normalize_to_usdt_pair('DOGE/FDUSD') == 'DOGE/USDT'
print('Symbol normalization to USDT: 100% OK')

# 2. Live Binance Spot Adapter Ticker Tests
async def test_binance():
    feed = BinanceSpotMarketAdapter()
    assert feed._normalize_symbol('BTC') == 'BTCUSDT'
    assert feed._normalize_symbol('ETH/BTC') == 'ETHUSDT'
    
    # Live single ticker
    btc_price = await feed.fetch_ticker_price('BTC')
    assert btc_price > 1000.0, f'Unexpected BTC price: {btc_price}'
    print(f'Live Binance BTC/USDT price: \${btc_price:,.2f}')

    # Batch tickers
    batch = await feed.fetch_multiple_usdt_prices(['BTC', 'ETH/USDT', 'SOL'])
    assert 'BTC/USDT' in batch and batch['BTC/USDT'] > 0
    assert 'ETH/USDT' in batch and batch['ETH/USDT'] > 0
    assert 'SOL/USDT' in batch and batch['SOL/USDT'] > 0
    print(f'Live Batch USDT tickers: {batch}')

asyncio.run(test_binance())
"

# Test 3: Telegram Watchlist and Analyze Handlers with USDT Enforcement
echo "[3/4] Testing Telegram Handlers for strict USDT pair enforcement..."
"$PYTHON_BIN" -c "
import asyncio
from src.integrations.telegram.handlers import TelegramCommandHandler

class DummyClient:
    def __init__(self):
        self.sent_messages = []
        self.is_configured = False
    async def send_message(self, chat_id, text, **kwargs):
        self.sent_messages.append({'chat_id': chat_id, 'text': text})
        return {'ok': True, 'result': {'message_id': 1}}

async def test_handlers():
    dummy = DummyClient()
    handler = TelegramCommandHandler(client=dummy)
    chat_id = 1012881706

    # 1. Add bare coin -> must become USDT pair
    res1 = await handler._cmd_watchlist(chat_id, ['add', 'SOL'])
    assert res1['status'] == 'ok'
    assert res1['symbol'] == 'SOL/USDT'
    assert any('SOL/USDT' in m['text'] for m in dummy.sent_messages)

    # 2. Add non-USDT quote -> must normalize to USDT pair
    res2 = await handler._cmd_watchlist(chat_id, ['add', 'ETH/BTC'])
    assert res2['status'] == 'ok'
    assert res2['symbol'] == 'ETH/USDT'
    assert any('ETH/USDT' in m['text'] for m in dummy.sent_messages)

    # 3. View watchlist -> must fetch live USDT price
    dummy.sent_messages.clear()
    res3 = await handler._cmd_watchlist(chat_id, [])
    assert res3['status'] == 'ok'
    watch_text = dummy.sent_messages[-1]['text']
    assert 'USDT' in watch_text
    print('Telegram Watchlist & Handlers USDT enforcement: 100% OK')

asyncio.run(test_handlers())
"

# Test 4: FastAPI /api/v1/market/price endpoint
echo "[4/4] Testing FastAPI /api/v1/market/price endpoint..."
"$PYTHON_BIN" -c "
import asyncio
from httpx import AsyncClient, ASGITransport
from src.main import app

async def test_api():
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        # Bare coin
        res = await client.get('/api/v1/market/price?symbol=BTC')
        assert res.status_code == 200, f'Expected 200, got {res.status_code}'
        data = res.json()
        assert data['symbol'] == 'BTC/USDT'
        assert data['quote_currency'] == 'USDT'
        assert data['price'] > 1000.0

        # Non-USDT pair input -> normalized to USDT
        res2 = await client.get('/api/v1/market/price?symbol=SOL/EUR')
        assert res2.status_code == 200
        data2 = res2.json()
        assert data2['symbol'] == 'SOL/USDT'
        assert data2['quote_currency'] == 'USDT'
        assert data2['price'] > 0.0

        print(f'API /market/price returned: {data[\"symbol\"]} = \${data[\"price\"]:,.2f}')

asyncio.run(test_api())
"

echo "=========================================================="
echo " ALL USDT PAIR & SPOT PRICE TESTS PASSED (100%)"
echo "=========================================================="
