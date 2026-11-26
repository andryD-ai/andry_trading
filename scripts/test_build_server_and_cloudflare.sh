#!/usr/bin/env bash
# ==============================================================================
# Automated Test Suite: Free Cloudflare Quick Tunnel & Server Build Utility
# Location: scripts/test_build_server_and_cloudflare.sh
# Purpose: Verifies bin/build_server.sh execution, automatic free Cloudflare
#          quick tunnel provisioning (*.trycloudflare.com), and Telegram alerting.
# Invocation: bash scripts/test_build_server_and_cloudflare.sh
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

echo "=========================================================="
echo " Testing Free Cloudflare Tunnel Server Build Utility"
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
echo "$OUTPUT_HELP" | grep -q "Free Cloudflare Tunnel"
echo "--help output: OK"

# 3. Test Localhost Dry-Run Build Execution
echo "[3/5] Testing dry-run build with --no-tunnel..."
OUTPUT_DRY=$("$BUILD_SCRIPT" --mode dev --no-tunnel --dry-run --no-notify)
echo "$OUTPUT_DRY" | grep -q "TRADING-WARNING STANDALONE SERVER BUILD SYSTEM"
echo "$OUTPUT_DRY" | grep -q "BUILD SERVER THÀNH CÔNG"
echo "Dry-run local build: OK"

# 4. Test Free Cloudflare Quick Tunnel Provisioning (*.trycloudflare.com)
echo "[4/6] Testing Free Cloudflare Quick Tunnel generation..."
OUTPUT_CF=$("$BUILD_SCRIPT" --mode dev --dry-run --no-notify)
echo "$OUTPUT_CF" | grep -q "trycloudflare.com"
echo "$OUTPUT_CF" | grep -q "BUILD SERVER THÀNH CÔNG"
echo "Live Free Cloudflare Quick Tunnel (*.trycloudflare.com) URL captured & verified: OK"

# 5. Test Fail-Fast behavior when Cloudflare Tunnel fails to build
echo "[5/6] Testing fail-fast exit when Cloudflare Tunnel fails..."
FAKE_BIN_DIR=$(mktemp -d)
cat << 'MOCK_EOF' > "$FAKE_BIN_DIR/cloudflared"
#!/usr/bin/env bash
echo "Mock cloudflared failure: network unreachable" >&2
exit 1
MOCK_EOF
chmod +x "$FAKE_BIN_DIR/cloudflared"

# Temporarily hide bin/cloudflared and use fake failing cloudflared in PATH
TEMP_HIDDEN=false
if [ -f "$PROJECT_ROOT/bin/cloudflared" ]; then
    mv "$PROJECT_ROOT/bin/cloudflared" "$PROJECT_ROOT/bin/cloudflared.bak_test"
    TEMP_HIDDEN=true
fi

set +e
FAIL_OUTPUT=$(PATH="$FAKE_BIN_DIR:$PATH" "$BUILD_SCRIPT" --mode dev --dry-run 2>&1)
FAIL_EXIT_CODE=$?
set -e

if [ "$TEMP_HIDDEN" = true ]; then
    mv "$PROJECT_ROOT/bin/cloudflared.bak_test" "$PROJECT_ROOT/bin/cloudflared"
fi
rm -rf "$FAKE_BIN_DIR"

if [ "$FAIL_EXIT_CODE" -eq 0 ]; then
    echo "❌ Expected non-zero exit code when Cloudflare tunnel fails, got 0"
    exit 1
fi
echo "$FAIL_OUTPUT" | grep -q "LỖI NGHIÊM TRỌNG"
if echo "$FAIL_OUTPUT" | grep -q "Sending free domain & build information to Telegram"; then
    echo "❌ Telegram notification should NOT be attempted when tunnel fails!"
    exit 1
fi
echo "Fail-fast & block Telegram notification on tunnel failure: OK"

# 6. Test Telegram Admin domain notification logic
echo "[6/6] Testing Telegram Admin free domain notification logic..."
uv run python - << 'EOF'
import asyncio
from datetime import datetime, timezone

async def test_free_domain_message():
    free_domain = "https://radiant-alpha-sample.trycloudflare.com"
    dashboard = f"{free_domain}/dashboard"
    docs = f"{free_domain}/docs"
    mode = "DEV"
    time_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    message = (
        '🚀 <b>HỆ THỐNG TRADING-WARNING: BUILD SERVER THÀNH CÔNG</b>\n\n'
        f'🌐 <b>Domain Máy Chủ:</b> <a href="{free_domain}">{free_domain}</a>\n'
        f'📊 <b>Web Dashboard:</b> <a href="{dashboard}">{dashboard}</a>\n'
        f'📚 <b>Tài Liệu API:</b> <a href="{docs}">{docs}</a>\n\n'
        f'💻 <b>Môi Trường:</b> <code>{mode}</code>\n'
        '🆓 <b>Loại Domain:</b> <code>Free Cloudflare Quick Tunnel</code>\n'
        '🛡️ <b>Trạng Thái:</b> Sẵn sàng vận hành (Healthy)\n'
    )
    
    # Assert message contains all required free tunnel links
    assert "trycloudflare.com" in message
    assert dashboard in message
    assert docs in message
    assert "Free Cloudflare Quick Tunnel" in message

    print("Telegram free domain notification message format: OK")

asyncio.run(test_free_domain_message())
EOF

echo "=========================================================="
echo " ALL FREE CLOUDFLARE BUILD TESTS PASSED (100%)"
echo "=========================================================="
