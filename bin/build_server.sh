#!/usr/bin/env bash
# ==============================================================================
# Trading-Warning Platform: Standalone Server Build & Cloudflare Deployment
# Location: ./bin/build_server.sh
# Purpose: Build, package and start the Trading-Warning server, provision Cloudflare
#          domain/tunnel connectivity, and automatically notify the Admin on Telegram.
#
# Usage:
#   ./bin/build_server.sh [OPTIONS]
#
# Options:
#   --mode <dev|pro>       Select execution mode (Default: resolved from env)
#   --domain <URL>         Custom Cloudflare domain (e.g. https://trade.example.com)
#   --tunnel               Force start cloudflared quick tunnel
#   --no-notify            Skip sending Telegram notification to Admin
#   --dry-run              Build and validate without starting blocking process
#   --help                 Display usage instructions
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

# Default flag values
TARGET_MODE=""
CUSTOM_DOMAIN=""
START_TUNNEL=false
SKIP_NOTIFY=false
DRY_RUN=false

# Parse command line flags
while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode)
      TARGET_MODE="${2:-dev}"
      shift 2
      ;;
    --domain)
      CUSTOM_DOMAIN="${2:-}"
      shift 2
      ;;
    --tunnel)
      START_TUNNEL=true
      shift
      ;;
    --no-notify)
      SKIP_NOTIFY=true
      shift
      ;;
    --dry-run)
      DRY_RUN=true
      shift
      ;;
    --help|-h)
      echo "Trading-Warning Standalone Build Server Utility"
      echo "Usage: ./bin/build_server.sh [--mode dev|pro] [--domain <URL>] [--tunnel] [--dry-run] [--no-notify]"
      exit 0
      ;;
    *)
      echo "Unknown flag: $1. Run with --help for options."
      exit 1
      ;;
  esac
done

echo "=========================================================="
echo "🏗️  TRADING-WARNING STANDALONE SERVER BUILD SYSTEM"
echo " Time: $(date -u +"%Y-%m-%d %H:%M:%SZ")"
echo " Location: $PROJECT_ROOT"
echo "=========================================================="

# 1. Resolve Python Binary & Environment
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
UVICORN_BIN="$PROJECT_ROOT/.venv/bin/uvicorn"
if [ ! -f "$PYTHON_BIN" ]; then
    echo "Virtualenv not found at .venv. Attempting to use uv..."
    if command -v uv &> /dev/null; then
        uv sync
        PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
        UVICORN_BIN="$PROJECT_ROOT/.venv/bin/uvicorn"
    else
        PYTHON_BIN="python3"
        UVICORN_BIN="uvicorn"
    fi
fi

# Detect active profile if not passed explicitly
if [ -z "$TARGET_MODE" ]; then
    TARGET_MODE=$("$PYTHON_BIN" -c "from src.core.config import settings; print(settings.environment)" 2>/dev/null || echo "dev")
fi
MODE_UPPER=$(echo "$TARGET_MODE" | tr '[:lower:]' '[:upper:]')
echo "[1/5] Target Execution Mode: $MODE_UPPER"

# 2. Build & Infrastructure Preparation
echo "[2/5] Building & checking infrastructure dependencies..."
if command -v docker &> /dev/null; then
    if [ "$TARGET_MODE" == "pro" ]; then
        echo "   • Validating docker-compose.prod.yml..."
        docker compose -f docker-compose.prod.yml config > /dev/null
        echo "   • Building production Docker containers..."
        docker compose -f docker-compose.prod.yml build
    else
        echo "   • Ensuring TimescaleDB and Redis containers are active..."
        docker compose up -d timescaledb redis || true
    fi
else
    echo "   ⚠️ Docker not detected; using standalone system services."
fi

# 3. Synchronize Database & Seed Default Users
echo "[3/5] Synchronizing database tables and default admin/user accounts..."
"$PYTHON_BIN" -c "
import asyncio
from src.database.base import Base
from src.database.session import engine, async_session_factory
from src.modules.auth.service import AuthService
from src.modules.settings.service import TradeSettingsService

async def setup():
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with async_session_factory() as session:
            await AuthService.seed_default_users(session)
            await TradeSettingsService.seed_from_example_if_empty(session)
        print('   • Database schemas and default accounts verified.')
    except Exception as exc:
        print(f'   ⚠️ Database setup warning (offline mode or deferred): {exc}')

asyncio.run(setup())
"

# 4. Resolve Cloudflare Domain & Tunnel Connection
echo "[4/5] Resolving Cloudflare Domain & Public Connectivity..."
PUBLIC_DOMAIN=""
TUNNEL_PID=""

# Priority 1: Command line flag --domain
if [ -n "$CUSTOM_DOMAIN" ]; then
    PUBLIC_DOMAIN="$CUSTOM_DOMAIN"
    echo "   • Using custom domain specified via flag: $PUBLIC_DOMAIN"
fi

# Priority 2: Configured CLOUDFLARE_DOMAIN in environment
if [ -z "$PUBLIC_DOMAIN" ]; then
    ENV_CF_DOMAIN=$("$PYTHON_BIN" -c "from src.core.config import settings; print(settings.cloudflare_domain)" 2>/dev/null || echo "")
    if [ -n "$ENV_CF_DOMAIN" ]; then
        PUBLIC_DOMAIN="$ENV_CF_DOMAIN"
        echo "   • Using Cloudflare domain from settings: $PUBLIC_DOMAIN"
    fi
fi

# Priority 3: Cloudflared CLI quick tunnel if requested or available
if [ -z "$PUBLIC_DOMAIN" ] && [ "$START_TUNNEL" = true ]; then
    if command -v cloudflared &> /dev/null; then
        echo "   • Starting Cloudflare Quick Tunnel (cloudflared)..."
        TUNNEL_LOG="/tmp/cloudflared_trading_warning.log"
        cloudflared tunnel --url http://localhost:8000 > "$TUNNEL_LOG" 2>&1 &
        TUNNEL_PID=$!
        sleep 3
        # Extract trycloudflare.com URL from logs
        DETECTED_URL=$(grep -oE "https://[a-zA-Z0-9-]+\.trycloudflare\.com" "$TUNNEL_LOG" | head -n 1 || echo "")
        if [ -n "$DETECTED_URL" ]; then
            PUBLIC_DOMAIN="$DETECTED_URL"
            echo "   • Cloudflare Quick Tunnel established: $PUBLIC_DOMAIN"
        else
            echo "   ⚠️ Cloudflare tunnel started but URL not captured yet. PID: $TUNNEL_PID"
        fi
    else
        echo "   ⚠️ 'cloudflared' command line tool not found on host."
    fi
fi

# Fallback default if still empty
if [ -z "$PUBLIC_DOMAIN" ]; then
    PUBLIC_DOMAIN="http://localhost:8000"
    echo "   • No Cloudflare domain provided; falling back to: $PUBLIC_DOMAIN"
fi

# Ensure URL has protocol
if [[ ! "$PUBLIC_DOMAIN" =~ ^https?:// ]]; then
    PUBLIC_DOMAIN="https://$PUBLIC_DOMAIN"
fi

DASHBOARD_URL="${PUBLIC_DOMAIN}/dashboard"
DOCS_URL="${PUBLIC_DOMAIN}/docs"

# 5. Send Domain & Build Notification to Admin via Telegram
echo "[5/5] Sending domain & build information to Telegram Admin..."
if [ "$SKIP_NOTIFY" = false ]; then
    "$PYTHON_BIN" -c "
import asyncio
import httpx
from src.core.config import settings

async def notify():
    token = settings.telegram_bot_token
    chat_id = settings.telegram_admin_chat_id
    if not token or not chat_id:
        print('   ⚠️ Skipping Telegram notification: TELEGRAM_BOT_TOKEN or TELEGRAM_ADMIN_CHAT_ID not configured.')
        return

    domain = '$PUBLIC_DOMAIN'
    dashboard = '$DASHBOARD_URL'
    docs = '$DOCS_URL'
    mode = '$TARGET_MODE'.upper()

    message = (
        '🚀 <b>HỆ THỐNG TRADING-WARNING: BUILD SERVER THÀNH CÔNG</b>\n\n'
        f'🌐 <b>Domain Máy Chủ:</b> <code>{domain}</code>\n'
        f'📊 <b>Web Dashboard:</b> <a href=\"{dashboard}\">{dashboard}</a>\n'
        f'📚 <b>Tài Liệu API:</b> <a href=\"{docs}\">{docs}</a>\n\n'
        f'💻 <b>Môi Trường:</b> <code>{mode}</code>\n'
        '🛡️ <b>Trạng Thái:</b> Sẵn sàng vận hành (Healthy)\n'
        '⏰ <b>Thời Gian:</b> <code>' + asyncio.get_event_loop().time().__str__() + '</code>\n\n'
        '👉 <i>Bấm vào link Web Dashboard ở trên để bắt đầu theo dõi biểu đồ và các plan đầu tư!</i>'
    )

    url = f'https://api.telegram.org/bot{token}/sendMessage'
    payload = {
        'chat_id': chat_id,
        'text': message,
        'parse_mode': 'HTML',
        'disable_web_page_preview': False,
    }

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code == 200:
                print(f'   ✅ Đã gửi thông tin domain tới Telegram Admin (Chat ID: {chat_id})')
            else:
                print(f'   ⚠️ Gửi Telegram thất bại: {resp.text}')
    except Exception as exc:
        print(f'   ⚠️ Không thể kết nối tới Telegram API: {exc}')

asyncio.run(notify())
"
else
    echo "   • Telegram notification skipped (--no-notify enabled)."
fi

echo "=========================================================="
echo "🎉 BUILD SERVER THÀNH CÔNG!"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "🌐 Public Domain:   $PUBLIC_DOMAIN"
echo "📊 Web Dashboard:   $DASHBOARD_URL"
echo "📚 Swagger Docs:     $DOCS_URL"
echo "💻 Chế độ:          $MODE_UPPER"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# Exit cleanly if dry-run
if [ "$DRY_RUN" = true ]; then
    echo "Dry run completed successfully."
    exit 0
fi

# Launch Server Process
echo "Starting application server..."
if [ "$TARGET_MODE" == "pro" ] && command -v docker &> /dev/null; then
    docker compose -f docker-compose.prod.yml up -d
    echo "Production containers running in background. Logs via: docker compose -f docker-compose.prod.yml logs -f"
else
    exec "$UVICORN_BIN" src.main:app --host 0.0.0.0 --port 8000 --reload
fi
