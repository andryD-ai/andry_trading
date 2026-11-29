#!/usr/bin/env bash
# ==============================================================================
# Test Script: Macro/ETF & Community Hot Ranking, Date Filter, Upcoming Macro & Forecast
# ==============================================================================
set -euo pipefail

BASE_URL="http://127.0.0.1:8000"
PYTHON_BIN="/Users/alex/Documents/trading_warning/.venv/bin/python3"

echo "=== [1/4] Testing Macro & ETF Hot Ranking + Published Date ==="
$PYTHON_BIN -c "
import urllib.request, json

resp = urllib.request.urlopen('$BASE_URL/api/v1/scraper/macro_and_etf?limit=20&sort=HOT')
data = json.loads(resp.read().decode('utf-8'))
articles = data.get('articles', [])
assert len(articles) > 0, 'Expected macro/ETF articles'
scores = [a['hot_score'] for a in articles]
assert scores == sorted(scores, reverse=True), f'Articles not sorted by hot_score desc: {scores}'
assert all('published_at' in a and 'hot_score' in a for a in articles), 'Missing published_at or hot_score'
print(f'✅ Verified {len(articles)} Macro/ETF articles sorted hottest -> least hot (top={scores[0]}, min={scores[-1]})')

# Empty future date filter
resp_empty = urllib.request.urlopen('$BASE_URL/api/v1/scraper/macro_and_etf?date=2099-01-01')
assert json.loads(resp_empty.read().decode('utf-8'))['total'] == 0, 'Expected 0 for 2099-01-01'
print('✅ Verified Macro/ETF date filter works accurately')
"

echo "=== [2/4] Testing Upcoming Macro Events & Market Forecast ==="
$PYTHON_BIN -c "
import urllib.request, json

data = json.loads(urllib.request.urlopen('$BASE_URL/api/v1/scraper/upcoming_macro').read().decode('utf-8'))
events = data.get('upcoming_events', [])
fc = data.get('forecast', {})
assert len(events) >= 4, f'Expected >= 4 upcoming macro events, got {len(events)}'
assert fc.get('bias') in ('BULLISH', 'BEARISH', 'VOLATILE'), f'Invalid forecast bias: {fc}'
assert fc.get('actionable_plan_hint'), 'Missing actionable_plan_hint'
print(f'✅ Verified {len(events)} upcoming macro events & forecast bias={fc[\"bias\"]} ({fc[\"confidence_pct\"]}%)')
"

echo "=== [3/4] Testing Community Hot Ranking, Hot Posts & Scraped Date ==="
$PYTHON_BIN -c "
import urllib.request, json

data = json.loads(urllib.request.urlopen('$BASE_URL/api/v1/scraper/community_directory').read().decode('utf-8'))
comms = data.get('communities', [])
posts = data.get('hot_posts', [])
assert len(comms) > 0, 'Expected community channels'
c_scores = [c['hot_score'] for c in comms]
assert c_scores == sorted(c_scores, reverse=True), 'Communities not sorted by hot_score desc'
assert all('scraped_at' in c for c in comms), 'Missing scraped_at on community channel'
if posts:
    p_scores = [p['hot_score'] for p in posts]
    assert p_scores == sorted(p_scores, reverse=True), 'Hot posts not sorted by hot_score desc'
    assert all('scraped_at' in p for p in posts), 'Missing scraped_at on hot post'
print(f'✅ Verified {len(comms)} channels & {len(posts)} hot forum posts sorted hottest -> least hot with scraped_at')
"

echo "=== [4/4] Verifying Frontend Elements & JS Syntax ==="
$PYTHON_BIN -c "
import urllib.request, re, subprocess, tempfile

html = urllib.request.urlopen('$BASE_URL/dashboard/macro').read().decode('utf-8')
for token in ['upcomingMacroForecastBox', 'macroDateFilter', 'communityDateFilter', 'communityHotPostsContainer', 'loadUpcomingMacroForecast', 'Ngày ra tin', 'Ngày lấy tin']:
    assert token in html, f'Missing {token} in HTML'
scripts = re.findall(r'<script>(.*?)</script>', html, re.S)
with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False) as f:
    f.write('\n'.join(scripts))
    fname = f.name
res = subprocess.run(['node', '--check', fname], capture_output=True, text=True)
assert res.returncode == 0, f'JS syntax error: {res.stderr}'
print('✅ Frontend Macro/Community UI & JS syntax check passed')
"

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Macro/Community hot ranking & forecast verified!"
echo "=========================================================="
