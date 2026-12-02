#!/usr/bin/env bash
# ==============================================================================
# Export & Compress Database Trade Data + Settings Snapshot (.sql.gz)
# Excludes sensitive auth/credential tables (users, exchange_accounts) so the
# compressed snapshot can safely travel with the repository.
#
# Usage:
#   ./bin/db_backup.sh [output_path]
# Default output: backups/trading_warning_snapshot.sql.gz
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

OUT_FILE="${1:-backups/trading_warning_snapshot.sql.gz}"
mkdir -p "$(dirname "$OUT_FILE")"

DB_NAME="${POSTGRES_DB:-trading_warning}"
DB_USER="${POSTGRES_USER:-postgres}"
DB_CONTAINER="${POSTGRES_CONTAINER:-tw_timescaledb_dev}"

TABLES=(
  "portfolios"
  "tracked_trading_plans"
  "paper_positions"
  "paper_orders"
  "exchange_orders"
  "daily_trade_reports"
  "trade_settings"
  "watchlists"
  "watchlist_items"
  "token_security_audits"
  "user_coin_advisories"
  "market_intelligence_articles"
  "meme_social_signals"
)

TABLE_ARGS=()
for t in "${TABLES[@]}"; do
  TABLE_ARGS+=("--table=$t")
done

echo "=========================================================="
echo "📦 BACKING UP TRADING-WARNING DB SNAPSHOT"
echo "   • Target: $OUT_FILE"
echo "   • Excluded (secrets): users, exchange_accounts"
echo "=========================================================="

TMP_SQL="${OUT_FILE%.gz}.tmp"
trap 'rm -f "$TMP_SQL"' EXIT

if command -v docker >/dev/null 2>&1 && docker ps --format '{{.Names}}' | grep -qx "$DB_CONTAINER"; then
  docker exec -i "$DB_CONTAINER" pg_dump \
    -U "$DB_USER" -d "$DB_NAME" \
    --data-only --column-inserts --no-owner --no-privileges \
    "${TABLE_ARGS[@]}" > "$TMP_SQL"
elif command -v pg_dump >/dev/null 2>&1; then
  PGPASSWORD="${POSTGRES_PASSWORD:-postgres}" pg_dump \
    -h "${POSTGRES_HOST:-localhost}" -p "${POSTGRES_PORT:-5433}" \
    -U "$DB_USER" -d "$DB_NAME" \
    --data-only --column-inserts --no-owner --no-privileges \
    "${TABLE_ARGS[@]}" > "$TMP_SQL"
else
  echo "❌ Error: Neither running Docker container '$DB_CONTAINER' nor local pg_dump was found."
  exit 1
fi

if [[ "$OUT_FILE" == *.gz ]]; then
  gzip -9 -c "$TMP_SQL" > "$OUT_FILE"
else
  cp "$TMP_SQL" "$OUT_FILE"
fi

SIZE_HR=$(ls -lh "$OUT_FILE" | awk '{print $5}')
echo "✅ Backup complete: $OUT_FILE ($SIZE_HR)"
echo "👉 You can now commit & push '$OUT_FILE' with the project."
