#!/usr/bin/env bash
# ==============================================================================
# Test Script: Admin-Only Real Exchange Accounts & Asset Management Page
# ==============================================================================
set -euo pipefail

BASE_URL="http://127.0.0.1:8888"
PYTHON_BIN="/Users/alex/Documents/trading_warning/.venv/bin/python3"

echo "=== [1/4] Ensuring exchange_accounts Table Exists ==="
$PYTHON_BIN -c "
import asyncio
from src.database.session import engine
from src.database.models import ExchangeAccount

async def ensure_table():
    async with engine.begin() as conn:
        await conn.run_sync(lambda sync_conn: ExchangeAccount.__table__.create(sync_conn, checkfirst=True))
    print('✅ exchange_accounts table ready')

asyncio.run(ensure_table())
"

echo "=== [2/4] Testing Fernet Encryption & Masking ==="
$PYTHON_BIN -c "
from src.modules.exchange_accounts.crypto import encrypt_secret, decrypt_secret, mask_api_key
plain = 'my_super_secret_binance_key_123456'
enc = encrypt_secret(plain)
assert enc != plain and decrypt_secret(enc) == plain
assert mask_api_key('abcd12345678wxyz') == 'abcd****wxyz'
print('✅ Fernet encrypt/decrypt & key masking passed')
"

echo "=== [3/4] Testing RBAC (Admin Only) & STABLE_MARGIN / MEME Account CRUD ==="
$PYTHON_BIN -c "
import urllib.request, urllib.error, json

def req(path, method='GET', data=None, token=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    r = urllib.request.Request(
        f'$BASE_URL{path}',
        data=json.dumps(data).encode('utf-8') if data is not None else None,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(r) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode('utf-8'))

# 1. Anonymous must be rejected (401)
code_anon, _ = req('/api/v1/admin/exchange-accounts')
assert code_anon in (401, 403), f'Expected 401/403 for anon, got {code_anon}'

# 2. Normal user must be rejected (403)
_, u_login = req('/api/v1/auth/login', method='POST', data={'username': 'user', 'password': 'User@123456'})
u_token = u_login.get('access_token')
code_user, _ = req('/api/v1/admin/exchange-accounts', token=u_token)
assert code_user == 403, f'Expected 403 for normal user, got {code_user}'
print('✅ RBAC verified: anonymous & normal user blocked from /api/v1/admin/exchange-accounts')

# 3. Admin login succeeds
_, a_login = req('/api/v1/auth/login', method='POST', data={'username': 'admin', 'password': 'Admin@123456'})
a_token = a_login.get('access_token')
assert a_token, 'Admin login failed'

# 4. Create STABLE_MARGIN and MEME accounts
c1, res1 = req('/api/v1/admin/exchange-accounts', method='POST', token=a_token, data={
    'account_group': 'STABLE_MARGIN',
    'exchange_name': 'BINANCE',
    'label': 'Test Margin+Stable',
    'api_key': 'testkey_margin_1234',
    'api_secret': 'testsecret_margin_5678',
    'is_testnet': True,
})
assert c1 == 200 and res1['account']['api_key_masked'] == 'test****1234', f'Unexpected create STABLE_MARGIN: {c1} {res1}'

c2, res2 = req('/api/v1/admin/exchange-accounts', method='POST', token=a_token, data={
    'account_group': 'MEME',
    'exchange_name': 'BYBIT',
    'label': 'Test Meme',
    'api_key': 'testkey_meme_9999',
    'api_secret': 'testsecret_meme_8888',
    'is_testnet': True,
})
assert c2 == 200 and res2['account']['api_key_masked'] == 'test****9999', f'Unexpected create MEME: {c2} {res2}'

# 5. Toggle live execution & cleanup test accounts
id1, id2 = res1['account']['id'], res2['account']['id']
ct, rest = req(f'/api/v1/admin/exchange-accounts/{id1}/toggle-live', method='POST', token=a_token)
assert ct == 200 and rest['is_live_execution_enabled'] is True
req(f'/api/v1/admin/exchange-accounts/{id1}', method='DELETE', token=a_token)
req(f'/api/v1/admin/exchange-accounts/{id2}', method='DELETE', token=a_token)
print('✅ Admin CRUD, secret masking, toggle-live & cleanup passed for STABLE_MARGIN and MEME')
"

echo "=== [4/4] Verifying Dedicated /dashboard/assets Page & JS Syntax ==="
$PYTHON_BIN -c "
import urllib.request, re, subprocess, tempfile
html = urllib.request.urlopen('$BASE_URL/dashboard/assets').read().decode('utf-8')
for token in ['assetsAdminSection', 'assetsAdminLockedBanner', 'mainTabAssets', 'STABLE_MARGIN', 'MEME', 'loadAdminExchangeAccounts']:
    assert token in html, f'Missing {token} in /dashboard/assets'
scripts = re.findall(r'<script>(.*?)</script>', html, re.S)
with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False) as f:
    f.write('\n'.join(scripts))
    fname = f.name
res = subprocess.run(['node', '--check', fname], capture_output=True, text=True)
assert res.returncode == 0, f'JS syntax error: {res.stderr}'
print('✅ /dashboard/assets route & JS syntax check passed')
"

echo "=========================================================="
echo "🎉 ALL TESTS PASSED: Admin Asset & Exchange Management verified!"
echo "=========================================================="
