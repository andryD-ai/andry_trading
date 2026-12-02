#!/usr/bin/env bash
# ==============================================================================
# Restore Database Trade Data + Settings from Compressed Snapshot (.sql.gz)
#
# Usage:
#   ./bin/db_restore.sh [--dry-run] [snapshot_path]
# Default snapshot: backups/trading_warning_snapshot.sql.gz
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

DRY_RUN=false
SNAPSHOT_FILE="backups/trading_warning_snapshot.sql.gz"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=true
      shift
      ;;
    --help|-h)
      echo "Usage: ./bin/db_restore.sh [--dry-run] [snapshot_path]"
      exit 0
      ;;
    *)
      SNAPSHOT_FILE="$1"
      shift
      ;;
  esac
done

if [ ! -f "$SNAPSHOT_FILE" ]; then
  echo "❌ Snapshot file not found: $SNAPSHOT_FILE"
  exit 1
fi

DB_NAME="${POSTGRES_DB:-trading_warning}"
DB_USER="${POSTGRES_USER:-postgres}"
DB_CONTAINER="${POSTGRES_CONTAINER:-tw_timescaledb_dev}"
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"

echo "=========================================================="
echo "♻️  RESTORING TRADING-WARNING DB FROM SNAPSHOT"
echo "   • Source: $SNAPSHOT_FILE"
echo "=========================================================="

if [ "$DRY_RUN" = true ]; then
  if [[ "$SNAPSHOT_FILE" == *.gz ]]; then
    gzip -t "$SNAPSHOT_FILE"
    LINES=$(gzip -dc "$SNAPSHOT_FILE" | wc -l | tr -d ' ')
  else
    LINES=$(wc -l < "$SNAPSHOT_FILE" | tr -d ' ')
  fi
  echo "✅ [DRY-RUN] Snapshot integrity OK ($LINES SQL lines). Skipping DB mutation."
  exit 0
fi

# 0. Bootstrap Python .venv if missing on a fresh machine
if [ ! -f "$PYTHON_BIN" ]; then
  echo "📦 Virtualenv not found at .venv — initializing environment..."
  if command -v uv >/dev/null 2>&1; then
    uv sync
  elif command -v python3 >/dev/null 2>&1; then
    python3 -m venv "$PROJECT_ROOT/.venv"
    "$PROJECT_ROOT/.venv/bin/pip" install -e .
  else
    echo "❌ Error: Neither 'uv' nor 'python3' found to create .venv."
    exit 1
  fi
fi

# 0b. Read DB connection details from settings.database_url (respects env/.env.dev or .env.pro)
eval "$("$PYTHON_BIN" -c "
from urllib.parse import urlparse
from src.core.config import settings
u = urlparse(settings.database_url.replace('+asyncpg', ''))
print(f'DB_HOST=\"\${{POSTGRES_HOST:-{u.hostname or \"localhost\"}}}\"')
print(f'DB_PORT=\"\${{POSTGRES_PORT:-{u.port or 5433}}}\"')
print(f'DB_USER=\"\${{POSTGRES_USER:-{u.username or \"postgres\"}}}\"')
print(f'DB_PASSWORD=\"\${{POSTGRES_PASSWORD:-{u.password or \"postgres\"}}}\"')
print(f'DB_NAME=\"\${{POSTGRES_DB:-{(u.path or \"/trading_warning\").lstrip(\"/\")}}}\"')
")"

# 0c. Prefer Docker container if running or if local psql cannot authenticate
USE_DOCKER_DB=false
if command -v docker >/dev/null 2>&1 && docker ps --format '{{.Names}}' | grep -qx "$DB_CONTAINER"; then
  USE_DOCKER_DB=true
elif command -v psql >/dev/null 2>&1 && PGPASSWORD="$DB_PASSWORD" psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" -c '\q' >/dev/null 2>&1; then
  USE_DOCKER_DB=false
elif command -v docker >/dev/null 2>&1; then
  echo "🐘 Starting Docker TimescaleDB container ($DB_CONTAINER)..."
  docker compose up -d timescaledb
  for _ in $(seq 1 15); do
    if docker exec "$DB_CONTAINER" pg_isready -U "$DB_USER" -d "$DB_NAME" >/dev/null 2>&1; then
      break
    fi
    sleep 1
  done
  USE_DOCKER_DB=true
fi

# 1. Ensure schema & default users exist before restoring data
"$PYTHON_BIN" -c "
import asyncio
from src.database.base import Base
from src.database.session import engine, AsyncSessionLocal
from src.database import models
from src.modules.auth.service import AuthService

async def prep():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSessionLocal() as s:
        await AuthService.seed_default_users(s)

asyncio.run(prep())
" >/dev/null

# 2. Ensure wide TEXT columns (for legacy DBs) & truncate target snapshot tables cleanly before restoring
TRUNCATE_SQL='
ALTER TABLE IF EXISTS "trade_settings" ALTER COLUMN "value" TYPE TEXT;
ALTER TABLE IF EXISTS "daily_trade_reports" ALTER COLUMN "trade_details" TYPE TEXT;
ALTER TABLE IF EXISTS "daily_trade_reports" ALTER COLUMN "ai_summary_critique" TYPE TEXT;
TRUNCATE TABLE "daily_trade_reports", "exchange_orders", "paper_orders", "paper_positions", "portfolios", "tracked_trading_plans", "token_security_audits", "user_coin_advisories", "market_intelligence_articles", "meme_social_signals", "trade_settings", "watchlist_items", "watchlists" RESTART IDENTITY CASCADE;'

run_psql() {
  if [ "$USE_DOCKER_DB" = true ]; then
    docker exec -i "$DB_CONTAINER" psql \
      -v ON_ERROR_STOP=1 \
      -U "$DB_USER" -d "$DB_NAME"
  elif command -v psql >/dev/null 2>&1; then
    PGPASSWORD="$DB_PASSWORD" psql \
      -v ON_ERROR_STOP=1 \
      -h "$DB_HOST" -p "$DB_PORT" \
      -U "$DB_USER" -d "$DB_NAME"
  else
    echo "❌ Error: Neither running Docker container '$DB_CONTAINER' nor local psql was found."
    exit 1
  fi
}

echo "$TRUNCATE_SQL" | run_psql >/dev/null
if [[ "$SNAPSHOT_FILE" == *.gz ]]; then
  gzip -dc "$SNAPSHOT_FILE" | run_psql >/dev/null
else
  cat "$SNAPSHOT_FILE" | run_psql >/dev/null
fi

# 3. Sync restored trade_settings into runtime env/.env.trade.setting
"$PYTHON_BIN" -c "
import asyncio
from src.database.session import AsyncSessionLocal
from src.modules.settings.service import TradeSettingsService

async def sync_env():
    async with AsyncSessionLocal() as s:
        await TradeSettingsService.load_cache(s)
        await TradeSettingsService.dump_to_env_file(s, 'env/.env.trade.setting')

asyncio.run(sync_env())
" >/dev/null

echo "✅ Database & env/.env.trade.setting restored successfully from $SNAPSHOT_FILE"
