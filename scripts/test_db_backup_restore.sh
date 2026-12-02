#!/usr/bin/env bash
# ==============================================================================
# Automated Test: Compressed DB Backup/Restore & $200 Margin Default Config
# Usage: ./scripts/test_db_backup_restore.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

TMP_SNAP="/tmp/test_tw_snapshot_$$.sql.gz"
trap 'rm -f "$TMP_SNAP"' EXIT

echo "=========================================================="
echo "🧪 Testing DB Backup, Restore & \$200 Margin Defaults"
echo "=========================================================="

echo "[1/5] Checking default \$200 Margin config in .env.trade.setting.example & service.py..."
grep -q '^TRADING_CAPITAL_USD=200.00$' env/.env.trade.setting.example
grep -q '^CAPITAL_MARGIN_USD=200.00$' env/.env.trade.setting.example
grep -q '^TRADING_MODE=MARGIN_1X$' env/.env.trade.setting.example
.venv/bin/python -c "
from src.modules.settings.service import DEFAULT_TRADE_SETTINGS
m = {d['key']: d['value'] for d in DEFAULT_TRADE_SETTINGS}
assert m['TRADING_CAPITAL_USD'] == '200.00', m['TRADING_CAPITAL_USD']
assert m['CAPITAL_MARGIN_USD'] == '200.00', m['CAPITAL_MARGIN_USD']
assert m['CAPITAL_MEMECOIN_USD'] == '0.00', m['CAPITAL_MEMECOIN_USD']
assert m['CAPITAL_STABLECOIN_USD'] == '0.00', m['CAPITAL_STABLECOIN_USD']
assert m['TRADING_MODE'] == 'MARGIN_1X', m['TRADING_MODE']
print('  ✓ Default \$200 Margin settings verified')
"

echo "[2/5] Testing bin/db_backup.sh compressed export..."
./bin/db_backup.sh "$TMP_SNAP"
test -s "$TMP_SNAP"
gzip -t "$TMP_SNAP"
echo "  ✓ Compressed snapshot created and gzip integrity OK"

echo "[3/5] Verifying snapshot contains trade/settings tables and excludes secrets..."
TMP_SQL="/tmp/test_tw_snapshot_$$.sql"
gzip -dc "$TMP_SNAP" > "$TMP_SQL"
grep -q "INSERT INTO public.portfolios" "$TMP_SQL"
grep -q "INSERT INTO public.trade_settings" "$TMP_SQL"
if grep -qE "INSERT INTO public\.(users|exchange_accounts)" "$TMP_SQL"; then
  rm -f "$TMP_SQL"
  echo "❌ Snapshot must NOT contain users or exchange_accounts!"
  exit 1
fi
rm -f "$TMP_SQL"
echo "  ✓ Snapshot includes portfolios & trade_settings, excludes users & exchange_accounts"

echo "[4/5] Testing bin/db_restore.sh --dry-run..."
./bin/db_restore.sh --dry-run "$TMP_SNAP"

echo "[5/5] Testing --restore-db flag in bin/build_server.sh & scripts/run_dev.sh..."
./bin/build_server.sh --help | grep -q -- "--restore-db"
./scripts/run_dev.sh --help | grep -q -- "--restore-db"
bash -n bin/db_backup.sh bin/db_restore.sh bin/build_server.sh scripts/run_dev.sh
echo "  ✓ CLI flags and bash syntax verified"

echo "=========================================================="
echo "🎉 ALL DB BACKUP/RESTORE & DEFAULT CONFIG TESTS PASSED!"
echo "=========================================================="
