#!/usr/bin/env bash
# ==============================================================================
# Run Full Trading-Warning Development Services
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

echo "=========================================================="
echo "🚀 STARTING TRADING-WARNING FULL PLATFORM SERVICES"
echo "=========================================================="

# 1. Start TimescaleDB and Redis containers if Docker is available
if command -v docker &> /dev/null; then
    echo "[1/3] Ensuring PostgreSQL (TimescaleDB) and Redis containers are up..."
    docker compose up -d timescaledb redis || echo "Docker containers already running or standalone mode."
else
    echo "⚠️ Docker not detected, using locally installed PostgreSQL and Redis."
fi

# 2. Select Python virtual environment
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
UVICORN_BIN="$PROJECT_ROOT/.venv/bin/uvicorn"
if [ ! -f "$UVICORN_BIN" ]; then
    UVICORN_BIN="uvicorn"
fi

echo "[2/3] Verifying environment & Telegram bot readiness..."
"$PYTHON_BIN" -c "
from src.core.config import settings
print(f'   • Active Profile: {settings.environment.upper()}')
print(f'   • Telegram Bot Token: {\"Configured\" if settings.telegram_bot_token else \"Missing\"}')
print(f'   • LLM Key Pool: {len(settings.parsed_gemini_keys)} keys')
print(f'   • Database Target: {settings.database_url.split(\"@\")[-1]}')
"

echo "[3/3] Launching FastAPI Backend with Live Telegram Polling..."
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "🌐 API Server:       http://localhost:8000"
echo "📚 Swagger Docs:     http://localhost:8000/docs"
echo "🤖 Telegram Bot:     https://t.me/andrytradingbot"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "👉 Bây giờ bạn có thể chat trực tiếp với bot trên Telegram!"
echo "Nhấn Ctrl+C để dừng hệ thống."
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

exec "$UVICORN_BIN" src.main:app --host 0.0.0.0 --port 8000 --reload
