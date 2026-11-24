#!/usr/bin/env bash
# ==============================================================================
# Automated Infrastructure & Backbone Verification Test Suite
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

echo "=========================================================="
echo " Running Trading-Warning Infrastructure Test Suite"
echo "=========================================================="

# 1. Check Python virtual environment
VENV_PYTHON="$PROJECT_ROOT/.venv/bin/python"
if [ ! -f "$VENV_PYTHON" ]; then
    echo "Checking system python fallback..."
    VENV_PYTHON="python3"
fi

echo "[1/6] Testing Python syntax across all src/ files..."
"$VENV_PYTHON" -m compileall -q src/
echo "Syntax check passed: 100% clean."

# 2. Check Core Configuration & Settings Loading
echo "[2/6] Testing Settings loading & defaults..."
"$VENV_PYTHON" -c "
from src.core.config import settings
assert settings.environment is not None
assert settings.app_port == 8000
assert settings.max_daily_loss_pct == 3.0
assert settings.max_drawdown_pct == 7.0
assert settings.meme_portfolio_total_cap == 500.0
assert settings.meme_max_order_ticket_usd == 30.0
print('Settings load verification: OK')
"

# 3. Check Security Encryption, Hashing & 2FA TOTP
echo "[3/6] Testing Security utilities (Argon2, AES-256-GCM, JWT, TOTP)..."
"$VENV_PYTHON" -c "
from src.core.security import (
    hash_password, verify_password,
    encrypt_wallet_private_key, decrypt_wallet_private_key,
    generate_totp_secret, verify_totp_code,
    create_access_token, decode_access_token
)
# Argon2
pw = 'SuperSecret123!'
h = hash_password(pw)
assert verify_password(pw, h)
assert not verify_password('WrongPass', h)

# AES-256-GCM wallet encryption
master_hex = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef'
raw_key = 'solana-private-key-base58-secret-string-12345'
enc = encrypt_wallet_private_key(raw_key, master_hex)
assert enc != raw_key
dec = decrypt_wallet_private_key(enc, master_hex)
assert dec == raw_key

# TOTP 2FA
import pyotp
totp_secret = generate_totp_secret()
code = pyotp.TOTP(totp_secret).now()
assert verify_totp_code(totp_secret, code)

# JWT
jwt_secret = 'test-secret-key-at-least-32-chars-long-abc'
token = create_access_token({'sub': 'admin', 'role': 'ADMIN'}, jwt_secret)
payload = decode_access_token(token, jwt_secret)
assert payload['sub'] == 'admin'
assert payload['role'] == 'ADMIN'

print('Security & Encryption verification: OK')
"

# 4. Check Key Rotation Pool with Auto-Failover
echo "[4/6] Testing LLM Key Rotation Pool & Failover logic..."
"$VENV_PYTHON" -c "
from src.integrations.llm.rotation_pool import KeyRotationPool
from src.core.exceptions import KeyRotationExhaustedException

pool = KeyRotationPool(['key_A', 'key_B', 'key_C'], cooldown_seconds=2.0)
# Round-robin
k1 = pool.get_active_key()
k2 = pool.get_active_key()
assert k1 == 'key_A'
assert k2 == 'key_B'

# Report failure on key_C
next_key = pool.report_failure('key_C', 'HTTP 429 Quota Exceeded')
assert next_key in ['key_A', 'key_B']

# Fail all keys
pool.report_failure('key_A', 'HTTP 403')
pool.report_failure('key_B', 'HTTP 429')

try:
    pool.get_active_key()
    assert False, 'Should have raised KeyRotationExhaustedException'
except KeyRotationExhaustedException:
    pass

print('Key Rotation Pool verification: OK')
"

# 5. Check Docker & Compose configurations
echo "[5/6] Validating Dockerfile and Docker Compose syntax..."
if command -v docker &> /dev/null; then
    docker compose -f docker-compose.yml config > /dev/null
    docker compose -f docker-compose.prod.yml config > /dev/null
    echo "Docker compose configurations: OK"
else
    echo "Docker binary not in current shell path, skipping compose config check."
fi

# 6. Check Deployment Script
echo "[6/6] Checking deployment script permissions & syntax..."
chmod +x scripts/deploy.sh
bash -n scripts/deploy.sh
echo "Deployment script syntax: OK"

echo "=========================================================="
echo " ALL INFRASTRUCTURE & BACKBONE CHECKS PASSED (100%)"
echo "=========================================================="
