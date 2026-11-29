#!/usr/bin/env bash
set -e

# ==============================================================================
# Test Suite: Dynamic Trade Settings with In-Memory Hot-Reload & RBAC
# ==============================================================================

echo "======================================================================"
echo "🧪 Running Automated Tests: Dynamic Hot-Reload Trade Settings"
echo "======================================================================"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

# Runs inside a rolled-back DB transaction (scripts/risk_test_harness.py): the settings PUT / reset
# never reach the real trade_settings table, and the runtime env export is written to a temp file
# instead of env/.env.trade.setting.
"$PYTHON_BIN" - << 'EOF'
import asyncio, logging, tempfile
logging.disable(logging.WARNING)
import os
import sys
from pathlib import Path
import httpx

from src.main import app
from risk_test_harness import sandbox_session, isolate_writes
from src.modules.settings.service import TradeSettingsService
from src.modules.ai.scenario_synthesizer import ScenarioSynthesizer

async def run_tests():
  real_dump = TradeSettingsService.dump_to_env_file  # captured before isolate_writes disables it
  async with sandbox_session() as session, isolate_writes(session, app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Preload cache and sync categories (sandbox transaction only)
        if True:
            await TradeSettingsService.seed_default_settings(session, force_reload=True)
            await TradeSettingsService.load_cache(session)

        # -------------------------------------------------------------
        # [1/6] Test Authentication (Admin & User Tokens)
        # -------------------------------------------------------------
        print("\n[1/6] Testing Authentication (Admin & User Tokens) ...")
        resp_admin = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "Admin@123456"})
        assert resp_admin.status_code == 200, f"Admin login failed: {resp_admin.text}"
        admin_token = resp_admin.json()["access_token"]

        resp_user = await client.post("/api/v1/auth/login", json={"username": "user", "password": "User@123456"})
        assert resp_user.status_code == 200, f"User login failed: {resp_user.text}"
        user_token = resp_user.json()["access_token"]
        print("  ✓ Login OK: Acquired Admin & User JWT Bearer tokens.")

        # -------------------------------------------------------------
        # [2/6] Test GET /api/v1/settings with Schema & Category Metadata
        # -------------------------------------------------------------
        print("\n[2/6] Testing GET /api/v1/settings (Categories & Schema Metadata) ...")
        resp_get = await client.get("/api/v1/settings", headers={"Authorization": f"Bearer {admin_token}"})
        assert resp_get.status_code == 200, f"GET settings failed: {resp_get.text}"
        data_get = resp_get.json()

        assert data_get["user_role"] == "ADMIN", f"Expected ADMIN, got {data_get['user_role']}"
        assert data_get["is_editable"] is True, "Expected is_editable=True for admin"
        assert "categories" in data_get, "Expected 'categories' key in response"
        
        categories = data_get["categories"]
        for cat in ["risk", "meme", "execution", "advisory"]:
            assert cat in categories, f"Missing category: {cat}"
            assert len(categories[cat]) > 0, f"Empty category: {cat}"

        print(f"  ✓ Schema OK: Found 4 categories with {len(data_get['settings'])} parameters.")

        # -------------------------------------------------------------
        # [3/6] Test PUT /api/v1/settings (Hot-Reload Live Update)
        # -------------------------------------------------------------
        print("\n[3/6] Testing PUT /api/v1/settings (Hot-Reload Live Parameter Update) ...")
        update_payload = {
            "settings": [
                {"key": "MEME_HARD_STOP_LOSS_PCT", "value": "35.00"},
                {"key": "MEME_CAPITAL_RECOVERY_PROFIT_PCT", "value": "60.00"},
                {"key": "ADVISORY_ATR_MULTIPLIER", "value": "3.50"},
                {"key": "DEFAULT_EXECUTION_MODE", "value": "CANARY"}
            ]
        }
        resp_put = await client.put(
            "/api/v1/settings",
            headers={"Authorization": f"Bearer {admin_token}"},
            json=update_payload
        )
        assert resp_put.status_code == 200, f"PUT settings failed: {resp_put.text}"
        print(f"  ✓ API Update OK: {resp_put.json()['message']}")

        # Verify In-Memory Cache Hot-Reload (Immediate without DB query)
        cached_sl = TradeSettingsService.get_cached_float("MEME_HARD_STOP_LOSS_PCT")
        cached_tp = TradeSettingsService.get_cached_float("MEME_CAPITAL_RECOVERY_PROFIT_PCT")
        cached_atr = TradeSettingsService.get_cached_float("ADVISORY_ATR_MULTIPLIER")
        cached_mode = TradeSettingsService.get_cached_str("DEFAULT_EXECUTION_MODE")

        assert cached_sl == 35.0, f"Hot-reload failed for MEME_HARD_STOP_LOSS_PCT: {cached_sl}"
        assert cached_tp == 60.0, f"Hot-reload failed for MEME_CAPITAL_RECOVERY_PROFIT_PCT: {cached_tp}"
        assert cached_atr == 3.5, f"Hot-reload failed for ADVISORY_ATR_MULTIPLIER: {cached_atr}"
        assert cached_mode == "CANARY", f"Hot-reload failed for DEFAULT_EXECUTION_MODE: {cached_mode}"
        print("  ✓ Zero-Restart Hot-Reload OK: In-memory cache updated instantaneously.")

        # -------------------------------------------------------------
        # [4/6] Verify AI Planner Applies Dynamic Settings
        # -------------------------------------------------------------
        print("\n[4/6] Verifying AI Scenario Synthesizer Uses Updated Settings ...")
        synthesizer = ScenarioSynthesizer()
        meme_plan = synthesizer.generate_investment_plan(
            symbol="PEPE",
            asset_class="MEME_COIN",
            current_price=0.00001000,
            quant_features={},
            meme_signal={"hype_score": 90, "velocity_pct": 200, "network": "SOLANA", "contract_address": "SoL11111111111111111111111111111111111111112"},
            quote_info={"exchange": "Raydium", "liquidity_usd": 150000.0}
        )
        # Current design: meme SL/TP are anchored to the dip-entry midpoint (zone 90%-98% of price),
        # not to the current price. Entry mid = 0.0000094.
        entry_mid = (round(0.00001000 * 0.90, 8) + round(0.00001000 * 0.98, 8)) / 2.0
        # With 35% SL: SL = entry_mid * 0.65
        expected_sl = round(entry_mid * 0.65, 8)
        assert meme_plan.stop_loss == expected_sl, f"Expected SL {expected_sl}, got {meme_plan.stop_loss}"

        # With 60% recovery: TP1 = entry_mid * 1.60
        expected_tp1 = round(entry_mid * 1.60, 8)
        assert meme_plan.take_profit_1 == expected_tp1, f"Expected TP1 {expected_tp1}, got {meme_plan.take_profit_1}"
        print(f"  ✓ AI Integration OK: Meme Plan SL adjusted to -35% (${meme_plan.stop_loss}), TP1 to +60% (${meme_plan.take_profit_1}).")

        # -------------------------------------------------------------
        # [5/6] Test RBAC Protection (Regular User Must Be Rejected)
        # -------------------------------------------------------------
        print("\n[5/6] Testing RBAC Protection (User Attempting Update) ...")
        resp_user_put = await client.put(
            "/api/v1/settings",
            headers={"Authorization": f"Bearer {user_token}"},
            json=update_payload
        )
        assert resp_user_put.status_code == 403, f"Expected 403 Forbidden for User, got {resp_user_put.status_code}"
        print("  ✓ RBAC OK: Regular user denied permission (403 Forbidden).")

        # -------------------------------------------------------------
        # [6/6] Test Reset to Blueprint Defaults & File Sync
        # -------------------------------------------------------------
        print("\n[6/6] Testing Reset Defaults & Runtime Env File Export ...")
        resp_reset = await client.post(
            "/api/v1/settings/reset_defaults",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        assert resp_reset.status_code == 200, f"Reset defaults failed: {resp_reset.text}"
        
        # Verify in-memory cache restored
        restored_sl = TradeSettingsService.get_cached_float("MEME_HARD_STOP_LOSS_PCT")
        assert restored_sl == 25.0, f"Expected reset to 25.0, got {restored_sl}"
        
        # Verify the runtime .env export (written to a temp file so env/.env.trade.setting is untouched)
        runtime_file = Path(tempfile.mkdtemp()) / ".env.trade.setting"
        await real_dump(session, runtime_file)
        assert runtime_file.exists(), "Runtime env file does not exist"
        file_content = runtime_file.read_text(encoding="utf-8")
        assert "MEME_HARD_STOP_LOSS_PCT=25.00" in file_content or "MEME_HARD_STOP_LOSS_PCT=25" in file_content, "Runtime file missing reset setting"
        print(f"  ✓ Reset & File Sync OK: Default values restored ({restored_sl}%) and exported to a temp env file.")
        import shutil
        shutil.rmtree(runtime_file.parent, ignore_errors=True)

if __name__ == "__main__":
    asyncio.run(run_tests())
EOF

echo ""
echo "======================================================================"
echo "🎉 ALL 6 DYNAMIC HOT-RELOAD TRADE SETTINGS TESTS PASSED 100%!"
echo "======================================================================"
