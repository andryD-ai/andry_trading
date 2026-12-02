#!/usr/bin/env bash
# ==============================================================================
# Test Script: Auth Guard (USER or ADMIN) for Plan Tracking & Performance
# ==============================================================================
set -euo pipefail

PYTHON_BIN="/Users/alex/Documents/trading_warning/.venv/bin/python3"

echo "=== [1/3] Testing Backend RBAC on /api/v1/plan_tracking/* (Anonymous=401, USER=200, ADMIN=200) ==="
$PYTHON_BIN -c "
from fastapi.testclient import TestClient
from src.main import app

with TestClient(app) as client:
    # 1. Anonymous must be rejected (401)
    for method, path, body in [
        ('GET', '/api/v1/plan_tracking/accuracy_report', None),
        ('GET', '/api/v1/plan_tracking/plans?status=ALL&limit=10', None),
        ('POST', '/api/v1/plan_tracking/close_plan', {'plan_id': 999999, 'reason': 'TEST'}),
    ]:
        if method == 'GET':
            r = client.get(path)
        else:
            r = client.post(path, json=body)
        assert r.status_code == 401, f'Expected 401 for anonymous {method} {path}, got {r.status_code}: {r.text}'
    print('✅ Anonymous requests rejected with 401 on /api/v1/plan_tracking/*')

    # 2. Normal USER login succeeds and can access plan_tracking
    u_login = client.post('/api/v1/auth/login', json={'username': 'user', 'password': 'User@123456'})
    assert u_login.status_code == 200, f'User login failed: {u_login.status_code} {u_login.text}'
    u_token = u_login.json()['access_token']
    u_headers = {'Authorization': f'Bearer {u_token}'}

    r_u_rep = client.get('/api/v1/plan_tracking/accuracy_report', headers=u_headers)
    assert r_u_rep.status_code == 200, f'Expected 200 for USER accuracy_report, got {r_u_rep.status_code}'
    r_u_plans = client.get('/api/v1/plan_tracking/plans?status=ALL&limit=5', headers=u_headers)
    assert r_u_plans.status_code == 200, f'Expected 200 for USER plans, got {r_u_plans.status_code}'
    print('✅ Normal USER access verified (200 OK)')

    # 3. ADMIN login succeeds and can access plan_tracking
    a_login = client.post('/api/v1/auth/login', json={'username': 'admin', 'password': 'Admin@123456'})
    assert a_login.status_code == 200, f'Admin login failed: {a_login.status_code} {a_login.text}'
    a_token = a_login.json()['access_token']
    a_headers = {'Authorization': f'Bearer {a_token}'}

    r_a_rep = client.get('/api/v1/plan_tracking/accuracy_report', headers=a_headers)
    assert r_a_rep.status_code == 200, f'Expected 200 for ADMIN accuracy_report, got {r_a_rep.status_code}'
    r_a_plans = client.get('/api/v1/plan_tracking/plans?status=ALL&limit=5', headers=a_headers)
    assert r_a_plans.status_code == 200, f'Expected 200 for ADMIN plans, got {r_a_plans.status_code}'
    print('✅ ADMIN access verified (200 OK)')
"

echo "=== [2/3] Verifying /dashboard/accuracy HTML Auth Gate & JS Syntax ==="
$PYTHON_BIN -c "
import re, subprocess, tempfile
from fastapi.testclient import TestClient
from src.main import app

with TestClient(app) as client:
    r = client.get('/dashboard/accuracy')
    assert r.status_code == 200
    html = r.text
    for token in [
        'id=\"mainTabAccuracy\"',
        'style=\"display: none;\"',
        'id=\"accuracyLockedBanner\"',
        'id=\"accuracyContent\"',
        'TRANG THEO DÕI LỆNH &amp; HIỆU SUẤT YÊU CẦU ĐĂNG NHẬP',
    ]:
        assert token in html, f'Missing {token} in /dashboard/accuracy HTML'

    scripts = re.findall(r'<script>(.*?)</script>', html, re.S)
    with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False) as f:
        f.write('\n'.join(scripts))
        fname = f.name
    res = subprocess.run(['node', '--check', fname], capture_output=True, text=True)
    assert res.returncode == 0, f'JS syntax error: {res.stderr}'
    print('✅ /dashboard/accuracy HTML auth gate & JS syntax check passed')
"

echo "=== [3/3] Checking Live Server (if running on :8888) ==="
$PYTHON_BIN -c "
import urllib.request, urllib.error
try:
    urllib.request.urlopen('http://127.0.0.1:8888/api/v1/plan_tracking/accuracy_report', timeout=2)
    print('⚠️ Live server on :8888 returned 200 without auth (needs restart if not auto-reloaded)')
except urllib.error.HTTPError as e:
    assert e.code == 401, f'Unexpected status on :8888: {e.code}'
    print('✅ Live server on :8888 also enforces 401 on /api/v1/plan_tracking/accuracy_report')
except Exception as e:
    print(f'ℹ️ Live server on :8888 not reachable ({e}), skipped live check')
"

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Accuracy & Plan Tracking Auth Guard!"
echo "=========================================================="
