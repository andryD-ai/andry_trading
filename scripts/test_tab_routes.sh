#!/usr/bin/env bash
# ==============================================================================
# Test Script: Verify Dedicated Router URLs for All Dashboard Tabs
# ==============================================================================
set -euo pipefail

BASE_URL="http://127.0.0.1:8888"
PYTHON_BIN="/Users/alex/Documents/trading_warning/.venv/bin/python3"

echo "=== [1/2] Testing HTTP 200 on All Dashboard Tab Routes ==="
for slug in "" "terminal" "watchlist" "planner" "accuracy" "daily-report" "macro" "meme" "community" "retention" "capital-strategy"; do
  path="/dashboard"
  if [ -n "$slug" ]; then
    path="/dashboard/$slug"
  fi
  code=$(curl -s -o /dev/null -w "%{http_code}" "$BASE_URL$path")
  if [ "$code" != "200" ]; then
    echo "❌ Expected HTTP 200 for $path, got $code"
    exit 1
  fi
  echo "✅ GET $path -> HTTP $code"
done

echo "=== [2/2] Checking Client-Side Router & JS Syntax ==="
$PYTHON_BIN -c "
import urllib.request, re, subprocess, tempfile
html = urllib.request.urlopen('$BASE_URL/dashboard/accuracy').read().decode('utf-8')
for token in ['TAB_TO_SLUG', 'SLUG_TO_TAB', 'resolveInitialTabFromUrl', 'window.history.pushState', 'popstate']:
    assert token in html, f'Missing {token} in HTML'
scripts = re.findall(r'<script>(.*?)</script>', html, re.S)
with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False) as f:
    f.write('\n'.join(scripts))
    fname = f.name
res = subprocess.run(['node', '--check', fname], capture_output=True, text=True)
assert res.returncode == 0, f'JS syntax error: {res.stderr}'
print('✅ Client-side URL tab router & JS syntax check passed')
"

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Tab URL routing verified!"
echo "=========================================================="
