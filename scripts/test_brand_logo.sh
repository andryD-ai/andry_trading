#!/usr/bin/env bash
# ==============================================================================
# Test Script: Verify Trading-Warning Brand Logo & SVG Favicon
# ==============================================================================
set -euo pipefail

BASE_URL="http://127.0.0.1:8888"
PYTHON_BIN="/Users/alex/Documents/trading_warning/.venv/bin/python3"

echo "=== [1/3] Checking /favicon.svg and /logo.svg ==="
for path in "/favicon.svg" "/logo.svg"; do
  CODE=$(curl -s -o /dev/null -w "%{http_code}" "$BASE_URL$path")
  if [ "$CODE" != "200" ]; then
    echo "❌ Expected HTTP 200 for $path, got $CODE"
    exit 1
  fi
  CTYPE=$(curl -sI "$BASE_URL$path" | grep -i "content-type" || true)
  echo "✅ $path -> HTTP $CODE ($CTYPE)"
done

echo "=== [2/3] Validating SVG Content & Dashboard Header Lockup ==="
$PYTHON_BIN -c "
import urllib.request

svg = urllib.request.urlopen('$BASE_URL/logo.svg').read().decode('utf-8')
assert '<svg' in svg and '</svg>' in svg and 'twBg' in svg, 'Invalid SVG logo content'
print('✅ /logo.svg returns valid SVG markup')

html = urllib.request.urlopen('$BASE_URL/dashboard').read().decode('utf-8')
assert 'rel=\"icon\" type=\"image/svg+xml\" href=\"/favicon.svg\"' in html, 'Missing favicon link in <head>'
assert 'Intelligence Terminal' in html, 'Missing brand subtitle in header'
assert 'id=\"hdrBg\"' in html, 'Missing inline SVG brand mark in header'
print('✅ /dashboard includes favicon link and inline SVG brand lockup')
"

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Brand logo & favicon verified!"
echo "=========================================================="
