#!/bin/bash
set -e

BASE_URL="http://127.0.0.1:8888"
echo "=================================================================="
echo "TEST: CANDLESTICK CHART REAL-TIME ADJUSTMENT & COMPACT DROPDOWN"
echo "=================================================================="

# 1. Verify /api/v1/market/candles for BTC, ETH, SOL, Meme ($YUMA)
echo "--> [1/4] Testing /api/v1/market/candles returns correct price range per coin..."
for SYM in "BTC/USDT" "ETH/USDT" "SOL/USDT" "%24YUMA/USDT"; do
  RES=$(curl -s "${BASE_URL}/api/v1/market/candles?symbol=${SYM}&timeframe=1h&limit=15")
  COUNT=$(echo "$RES" | python3 -c 'import sys, json; d=json.load(sys.stdin); print(len(d.get("candles", [])))')
  LAST_PRICE=$(echo "$RES" | python3 -c 'import sys, json; d=json.load(sys.stdin); print(d.get("candles", [{}])[-1].get("close", 0))')
  if [ "$COUNT" -ge 10 ] && [ "$LAST_PRICE" != "0" ]; then
    echo "  ✓ Candles for ${SYM}: ${COUNT} candles fetched, latest close = $LAST_PRICE"
  else
    echo "  ❌ Failed fetching candles for ${SYM}: count=$COUNT price=$LAST_PRICE"
    exit 1
  fi
done

# 2. Check /api/v1/market/price multi-exchange fallback
echo "--> [2/4] Testing /api/v1/market/price fallback for non-Binance meme..."
P_RES=$(curl -s "${BASE_URL}/api/v1/market/price?symbol=%24YUMA")
P_VAL=$(echo "$P_RES" | python3 -c 'import sys, json; print(json.load(sys.stdin).get("price", 0))')
if (( $(echo "$P_VAL > 0" | bc -l) )); then
  echo "  ✓ Live price for \$YUMA resolved via fallback: $P_VAL"
else
  echo "  ❌ Fallback price failed for \$YUMA: $P_VAL"
  exit 1
fi

# 3. Check /dashboard HTML for dynamic priceFormat & fitContent
echo "--> [3/4] Verifying chart auto-adjustment & precision logic in /dashboard..."
DASH=$(curl -s "${BASE_URL}/dashboard")
if echo "$DASH" | grep -q "candleSeries.applyOptions"; then
  echo "  ✓ Found dynamic candleSeries priceFormat adjustment"
else
  echo "  ❌ Missing dynamic candleSeries priceFormat adjustment"
  exit 1
fi

if echo "$DASH" | grep -q "chart.timeScale().fitContent()"; then
  echo "  ✓ Found chart.timeScale().fitContent() auto-scaling"
else
  echo "  ❌ Missing chart.timeScale().fitContent()"
  exit 1
fi

if echo "$DASH" | grep -q "formatCryptoPrice(last.close)"; then
  echo "  ✓ Found micro-penny price formatting for livePriceText"
else
  echo "  ❌ Missing formatCryptoPrice for livePriceText"
  exit 1
fi

# 4. Check compact dropdown list
echo "--> [4/4] Verifying compact symbol selector dropdown in /dashboard..."
if echo "$DASH" | grep -q "MAINSTREAM_SYMBOLS = \["; then
  COUNT_MAIN=$(echo "$DASH" | grep -A 10 "const MAINSTREAM_SYMBOLS = \[" | grep "symbol:" | wc -l | tr -d ' ')
  if [ "$COUNT_MAIN" -le 4 ]; then
    echo "  ✓ Mainstream coin list compacted to $COUNT_MAIN items (BTC, ETH, SOL)"
  else
    echo "  ❌ Mainstream list too large: $COUNT_MAIN items"
    exit 1
  fi
fi

echo "=================================================================="
echo "🎉 ALL TESTS PASSED: Chart Coin Switch & Compact Dropdown verified!"
echo "=================================================================="
