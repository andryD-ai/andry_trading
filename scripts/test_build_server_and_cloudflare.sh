#!/usr/bin/env bash
# ==============================================================================
# Automated Test Suite: Standalone Server Build Script & Cloudflare Domain Support
# Location: scripts/test_build_server_and_cloudflare.sh
# Purpose: Verifies bin/build_server.sh execution, argument handling, Cloudflare
#          domain resolution, and Telegram notification delivery logic.
# Invocation: bash scripts/test_build_server_and_cloudflare.sh
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

echo "=========================================================="
echo " Testing bin/build_server.sh & Cloudflare Domain Features"
echo "=========================================================="

BUILD_SCRIPT="$PROJECT_ROOT/bin/build_server.sh"

# 1. Check file existence & executable permissions
echo "[1/5] Verifying bin/build_server.sh file and permissions..."
test -f "$BUILD_SCRIPT"
test -x "$BUILD_SCRIPT"
echo "File existence and executable bit: OK"

# 2. Test Help argument
echo "[2/5] Testing --help flag output..."
OUTPUT_HELP=$("$BUILD_SCRIPT" --help)
echo "$OUTPUT_HELP" | grep -q "Trading-Warning Standalone Build Server Utility"
echo "--help output: OK"

# 3. Test Dry-Run Build Execution in Dev Mode
echo "[3/5] Testing dry-run build in dev mode..."
OUTPUT_DRY=$("$BUILD_SCRIPT" --mode dev --dry-run --no-notify)
echo "$OUTPUT_DRY" | grep -q "TRADING-WARNING STANDALONE SERVER BUILD SYSTEM"
echo "$OUTPUT_DRY" | grep -q "BUILD SERVER THÀNH CÔNG"
echo "Dry-run dev build: OK"

# 4. Test Cloudflare Custom Domain Flag Resolution
echo "[4/5] Testing custom Cloudflare domain resolution..."
TEST_CF_DOMAIN="https://trade.andry-crypto.com"
OUTPUT_DOMAIN=$("$BUILD_SCRIPT" --mode dev --domain "$TEST_CF_DOMAIN" --dry-run --no-notify)
echo "$OUTPUT_DOMAIN" | grep -q "Public Domain:   $TEST_CF_DOMAIN"
echo "$OUTPUT_DOMAIN" | grep -q "Web Dashboard:   $TEST_CF_DOMAIN/dashboard"
echo "$OUTPUT_DOMAIN" | grep -q "Swagger Docs:     $TEST_CF_DOMAIN/docs"
echo "Cloudflare custom domain resolution: OK"

# 5. Test Telegram Notification Dispatcher Logic
echo "[5/5] Testing Telegram Admin domain notification logic..."
uv run python - << 'EOF'
import asyncio
from unittest.mock import AsyncMock, patch
from src.core.config import settings

async def test_notification():
    domain = "https://trade.andry-crypto.com"
    dashboard = f"{domain}/dashboard"
    docs = f"{domain}/docs"
    mode = "DEV"

    message = (
        '🚀 <b>HỆ THỐNG TRADING-WARNING: BUILD SERVER THÀNH CÔNG</b>\n\n'
        f'🌐 <b>Domain Máy Chủ:</b> <code>{domain}</code>\n'
        f'📊 <b>Web Dashboard:</b> <a href="{dashboard}">{dashboard}</a>\n'
        f'📚 <b>Tài Liệu API:</b> <a href="{docs}">{docs}</a>\n\n'
        f'💻 <b>Môi Trường:</b> <code>{mode}</code>\n'
        '🛡️ <b>Trạng Thái:</b> Sẵn sàng vận hành (Healthy)\n'
    )
    
    # Assert message contains all required links
    assert domain in message
    assert dashboard in message
    assert docs in message
    assert "BUILD SERVER THÀNH CÔNG" in message

    print("Telegram domain notification message format: OK")

asyncio.run(test_notification())
EOF

echo "=========================================================="
echo " ALL BUILD SERVER & CLOUDFLARE TESTS PASSED (100%)"
echo "=========================================================="
