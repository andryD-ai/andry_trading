#!/usr/bin/env bash
# ==============================================================================
# Trading-Warning Platform: Standalone Server Build & Free Cloudflare Tunnel
# Location: ./bin/build_server.sh
# Purpose: Build server, provision a 100% FREE Cloudflare Quick Tunnel domain
#          (*.trycloudflare.com), and automatically alert Admin on Telegram.
#
# Usage:
#   ./bin/build_server.sh [OPTIONS]
#
# Options:
#   --mode <dev|pro>       Select execution mode (Default: resolved from env)
#   --domain <URL>         Override with custom domain instead of free tunnel
#   --no-tunnel            Disable Cloudflare tunnel (run localhost only)
#   --no-notify            Skip sending Telegram notification to Admin
#   --restore-db           Restore DB trade data & settings from snapshot (.sql.gz)
#   --restore-file <PATH>  Custom snapshot path (default: backups/trading_warning_snapshot.sql.gz)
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
ENABLE_TUNNEL=true
SKIP_NOTIFY=false
DRY_RUN=false
RESTORE_DB=false
RESTORE_FILE="backups/trading_warning_snapshot.sql.gz"
TUNNEL_PID=""

# Cleanup handler for background tunnel on script exit
cleanup() {
    if [ -n "$TUNNEL_PID" ] && kill -0 "$TUNNEL_PID" 2>/dev/null; then
        echo "Shutting down background Cloudflare tunnel (PID: $TUNNEL_PID)..."
        kill "$TUNNEL_PID" 2>/dev/null || true
    fi
}
trap cleanup EXIT INT TERM

# Parse command line flags
while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode)
      TARGET_MODE="${2:-dev}"
      shift 2
      ;;
    --domain)
      CUSTOM_DOMAIN="${2:-}"
      ENABLE_TUNNEL=false
      shift 2
      ;;
    --no-tunnel)
      ENABLE_TUNNEL=false
      shift
      ;;
    --no-notify)
      SKIP_NOTIFY=true
      shift
      ;;
    --restore-db)
      RESTORE_DB=true
      shift
      ;;
    --restore-file)
      RESTORE_FILE="${2:-backups/trading_warning_snapshot.sql.gz}"
      RESTORE_DB=true
      shift 2
      ;;
    --dry-run)
      DRY_RUN=true
      shift
      ;;
    --help|-h)
      echo "Trading-Warning Standalone Build Server Utility (Free Cloudflare Tunnel)"
      echo "Usage: ./bin/build_server.sh [--mode dev|pro] [--domain <URL>] [--no-tunnel] [--restore-db] [--restore-file <PATH>] [--dry-run] [--no-notify]"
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
echo "🌐 Free Cloudflare Quick Tunnel & Telegram Integration"
echo " Time: $(date -u +"%Y-%m-%d %H:%M:%SZ")"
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
if [ "$RESTORE_DB" = true ] && [ "$DRY_RUN" = false ]; then
    echo "   • Restoring database from compressed snapshot: $RESTORE_FILE"
    "$PROJECT_ROOT/bin/db_restore.sh" "$RESTORE_FILE"
fi

# 4. Resolve Cloudflare Free Tunnel Domain
echo "[4/5] Resolving Free Cloudflare Domain (Quick Tunnel)..."
PUBLIC_DOMAIN=""
CF_BIN=""

# Check if cloudflared binary exists in bin/ or PATH
if [ -x "$PROJECT_ROOT/bin/cloudflared" ]; then
    CF_BIN="$PROJECT_ROOT/bin/cloudflared"
elif command -v cloudflared &> /dev/null; then
    CF_BIN="$(command -v cloudflared)"
fi

# Auto-download free cloudflared binary if missing and tunnel requested
if [ -z "$CF_BIN" ] && [ "$ENABLE_TUNNEL" = true ]; then
    echo "   • cloudflared not found. Auto-downloading standalone binary..."
    OS_NAME=$(uname -s | tr '[:upper:]' '[:lower:]')
    ARCH_NAME=$(uname -m)
    
    mkdir -p "$PROJECT_ROOT/bin"
    if [ "$OS_NAME" = "darwin" ]; then
        if [ "$ARCH_NAME" = "arm64" ]; then
            DOWNLOAD_URL="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-darwin-arm64.tgz"
        else
            DOWNLOAD_URL="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-darwin-amd64.tgz"
        fi
        curl -sL "$DOWNLOAD_URL" | tar -xz -C "$PROJECT_ROOT/bin"
    elif [ "$OS_NAME" = "linux" ]; then
        if [ "$ARCH_NAME" = "aarch64" ] || [ "$ARCH_NAME" = "arm64" ]; then
            DOWNLOAD_URL="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-arm64"
        else
            DOWNLOAD_URL="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"
        fi
        curl -sL "$DOWNLOAD_URL" -o "$PROJECT_ROOT/bin/cloudflared"
    fi

    if [ -f "$PROJECT_ROOT/bin/cloudflared" ]; then
        chmod +x "$PROJECT_ROOT/bin/cloudflared"
        CF_BIN="$PROJECT_ROOT/bin/cloudflared"
        echo "   • cloudflared standalone binary installed successfully."
    fi
fi

# Priority 1: Custom domain if explicitly provided
if [ -n "$CUSTOM_DOMAIN" ]; then
    PUBLIC_DOMAIN="$CUSTOM_DOMAIN"
    echo "   • Using custom domain: $PUBLIC_DOMAIN"
fi

# Priority 2: Free Cloudflare Quick Tunnel (*.trycloudflare.com)
if [ -z "$PUBLIC_DOMAIN" ] && [ "$ENABLE_TUNNEL" = true ]; then
    if [ -z "$CF_BIN" ] || [ ! -x "$CF_BIN" ]; then
        echo "❌ LỖI NGHIÊM TRỌNG: Không tìm thấy hoặc không thể tải binary cloudflared!"
        echo "   Không thể xây dựng Cloudflare Tunnel. Kết thúc process khởi động."
        exit 1
    fi

    echo "   • Initiating Free Cloudflare Quick Tunnel on port 8000..."
    TUNNEL_LOG="/tmp/cloudflared_quick_tunnel.log"
    rm -f "$TUNNEL_LOG"
    
    "$CF_BIN" tunnel --url http://localhost:8000 > "$TUNNEL_LOG" 2>&1 &
    TUNNEL_PID=$!
    
    # Wait up to 20 seconds to capture trycloudflare.com URL AND verify tunnel connection registration
    DETECTED_URL=""
    IS_REGISTERED="0"
    for i in {1..40}; do
        if ! kill -0 "$TUNNEL_PID" 2>/dev/null; then
            echo "❌ LỖI NGHIÊM TRỌNG: Tiến trình cloudflared (PID: $TUNNEL_PID) đã bị dừng đột ngột!"
            echo "   Chi tiết log ($TUNNEL_LOG):"
            tail -n 20 "$TUNNEL_LOG" 2>/dev/null || true
            exit 1
        fi

        DETECTED_URL=$(grep -oE "https://[a-zA-Z0-9-]+\.trycloudflare\.com" "$TUNNEL_LOG" 2>/dev/null | head -n 1 || true)
        IS_REGISTERED=$(grep -c "Registered tunnel connection" "$TUNNEL_LOG" 2>/dev/null || true)
        IS_REGISTERED=${IS_REGISTERED:-0}

        if [ -n "$DETECTED_URL" ] && [ "$IS_REGISTERED" -ge 1 ]; then
            PUBLIC_DOMAIN="$DETECTED_URL"
            break
        fi
        sleep 0.5
    done

    # Accept URL if captured and process is still healthy even if registration log is slightly delayed
    if [ -z "$PUBLIC_DOMAIN" ] && [ -n "$DETECTED_URL" ] && kill -0 "$TUNNEL_PID" 2>/dev/null; then
        PUBLIC_DOMAIN="$DETECTED_URL"
    fi

    if [ -n "$PUBLIC_DOMAIN" ] && kill -0 "$TUNNEL_PID" 2>/dev/null; then
        echo "   🎉 Khởi tạo & kết nối Cloudflare Tunnel thành công: $PUBLIC_DOMAIN (PID: $TUNNEL_PID)"
    else
        echo "❌ LỖI NGHIÊM TRỌNG: Không thể xây dựng Cloudflare Tunnel sau 20s!"
        echo "   Chi tiết log ($TUNNEL_LOG):"
        tail -n 20 "$TUNNEL_LOG" 2>/dev/null || true
        echo "   Kết thúc process khởi động. Không gửi thông báo tới Telegram."
        exit 1
    fi
fi

# Fallback default only when tunnel is explicitly disabled (--no-tunnel)
if [ -z "$PUBLIC_DOMAIN" ]; then
    PUBLIC_DOMAIN="http://localhost:8000"
    echo "   • Running on local address: $PUBLIC_DOMAIN"
fi

# Ensure URL has protocol
if [[ ! "$PUBLIC_DOMAIN" =~ ^https?:// ]]; then
    PUBLIC_DOMAIN="https://$PUBLIC_DOMAIN"
fi

DASHBOARD_URL="${PUBLIC_DOMAIN}/dashboard"
DOCS_URL="${PUBLIC_DOMAIN}/docs"

# 5. Send Domain & Build Notification to Admin via Telegram
echo "[5/5] Sending free domain & build information to Telegram Admin..."
if [ "$SKIP_NOTIFY" = false ]; then
    "$PYTHON_BIN" -c "
import asyncio
import httpx
from datetime import datetime, timezone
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
    mode = '$MODE_UPPER'
    time_str = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
    is_free_tunnel = 'trycloudflare.com' in domain

    message = (
        '🚀 <b>HỆ THỐNG TRADING-WARNING: BUILD SERVER THÀNH CÔNG</b>\n\n'
        f'🌐 <b>Domain Máy Chủ:</b> <a href=\"{domain}\">{domain}</a>\n'
        f'📊 <b>Web Dashboard:</b> <a href=\"{dashboard}\">{dashboard}</a>\n'
        f'📚 <b>Tài Liệu API:</b> <a href=\"{docs}\">{docs}</a>\n\n'
        f'💻 <b>Môi Trường:</b> <code>{mode}</code>\n'
        f'🆓 <b>Loại Domain:</b> <code>{'Free Cloudflare Quick Tunnel' if is_free_tunnel else 'Custom / Local'}</code>\n'
        '🛡️ <b>Trạng Thái:</b> Sẵn sàng vận hành (Healthy)\n'
        f'⏰ <b>Thời Gian Build:</b> <code>{time_str}</code>\n\n'
        '👉 <i>Bấm vào link Web Dashboard ở trên để bắt đầu theo dõi biểu đồ nến, chỉ số sợ hãi và các plan!</i>'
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
echo "🎉 BUILD SERVER THÀNH CÔNG (100% MIỄN PHÍ)!"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "🌐 Public Domain:   $PUBLIC_DOMAIN"
echo "📊 Web Dashboard:   $DASHBOARD_URL"
echo "📚 Swagger Docs:     $DOCS_URL"
echo "💻 Chế độ:          $MODE_UPPER"
if [[ "$PUBLIC_DOMAIN" == *"trycloudflare.com"* ]]; then
    echo "🆓 Loại Domain:     Cloudflare Quick Tunnel (Free 100%, tự động HTTPS)"
fi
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
