#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Dual-Engine Investment Planner (Meme vs Mainstream)
# Tests:
# 1. Meme Coin Investment Plan Generation (Moonshot sniping, Free-roll TP1, Moonbag TP3, LP Invalidation)
# 2. Mainstream Coin Investment Plan Generation (Swing/DCA, Whale CEX Flows & Spot ETF Context)
# 3. Save to Active Tracking Database (TrackedTradingPlan with new schema fields)
# 4. Curated Market Opportunities Scanner (Active opportunities endpoint)
# 5. Dashboard HTML & JS delivery (Planner section, inputs, action buttons, renderer)
# ==============================================================================

set -eo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

echo "=========================================================="
echo "🧪 Running Automated Tests: Dual-Engine Investment Planner"
echo "=========================================================="

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

# The API is exercised in-process (httpx ASGITransport, no app lifespan -> no worker start / seeding)
# with get_db bound to a rolled-back sandbox transaction (scripts/risk_test_harness.py): the saved
# test plan never reaches the real DB.
"$PYTHON_BIN" - << 'EOF'
import sys, asyncio, logging
logging.disable(logging.WARNING)
import httpx
from risk_test_harness import sandbox_session, isolate_writes
from src.main import app


async def main():
    async with sandbox_session() as session, isolate_writes(session, app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=180.0) as client:
            # 1. Test Meme Coin Investment Plan Generation
            print("\n[1/5] Testing Meme Coin Plan Generation (POST /api/v1/advisory/generate_plan) ...")
            resp_meme = await client.post("/api/v1/advisory/generate_plan", json={
                "symbol": "PEPE",
                "asset_class": "MEME_COIN",
                "timeframe": "15m",
                "auto_track": False
            })
            assert resp_meme.status_code == 200, f"Meme plan generation failed: {resp_meme.text}"
            m_data = resp_meme.json().get("plan", {})
            assert m_data.get("asset_class") == "MEME_COIN"
            assert m_data.get("execution_strategy") == "FAST_SNIPING"
            assert m_data.get("suggested_allocation_pct") == 2.0
            assert m_data.get("take_profit_1") > m_data.get("current_price")
            assert m_data.get("take_profit_3") > m_data.get("take_profit_1")
            assert m_data.get("stop_loss") < m_data.get("current_price")
            assert "thanh khoản" in m_data.get("invalidation_condition", "").lower() or "pool" in m_data.get("invalidation_condition", "").lower()
            assert m_data.get("meme_hype_context") is not None
            print(f"  ✓ Meme Plan OK: Strategy={m_data['execution_strategy']}, Price=${m_data['current_price']}, TP1=${m_data['take_profit_1']} (Thu vốn gốc), TP3=${m_data['take_profit_3']} (Moonbag), SL=${m_data['stop_loss']}")

            # 2. Test Mainstream Coin Investment Plan Generation (BTC/USDT)
            print("\n[2/5] Testing Mainstream Swing Plan Generation (POST /api/v1/advisory/generate_plan) ...")
            resp_top = await client.post("/api/v1/advisory/generate_plan", json={
                "symbol": "BTC/USDT",
                "asset_class": "MAINSTREAM_ALTCOIN",
                "timeframe": "1h",
                "auto_track": False
            })
            assert resp_top.status_code == 200, f"Mainstream plan generation failed: {resp_top.text}"
            t_data = resp_top.json().get("plan", {})
            assert t_data.get("asset_class") == "MAINSTREAM_ALTCOIN"
            assert t_data.get("execution_strategy") in ["SWING_TRADE", "SWING_SHORT", "CASH_PRESERVATION"], f"Unexpected strategy: {t_data.get('execution_strategy')}"
            assert t_data.get("suggested_allocation_pct") > 0
            if t_data.get("execution_strategy") != "CASH_PRESERVATION":
                if t_data.get("direction") == "BULLISH":
                    assert t_data.get("take_profit_1") > t_data.get("current_price")
                else:
                    assert t_data.get("take_profit_1") < t_data.get("current_price")
                assert t_data.get("risk_reward_ratio") >= 2.0
            assert t_data.get("onchain_flow_context") is not None
            print(f"  ✓ Mainstream Plan OK: Strategy={t_data['execution_strategy']}, Allocation={t_data['suggested_allocation_pct']}%, Entry=[${t_data['entry_low']}-${t_data['entry_high']}], R:R=1:{t_data['risk_reward_ratio']}")

            # 3. Test Save to Active Tracking Database
            print("\n[3/5] Testing Save to Tracked Trading Plans (POST /api/v1/advisory/save_to_tracked_plans) ...")
            resp_save = await client.post("/api/v1/advisory/save_to_tracked_plans", json={
                "symbol": "SOL/USDT",
                "title": "Plan SWING_TRADE SOL/USDT Test",
                "initial_price": 180.50,
                "entry_low": 175.00,
                "entry_high": 182.00,
                "take_profit_1": 195.00,
                "take_profit_2": 210.00,
                "take_profit_3": 230.00,
                "stop_loss": 168.00,
                "invalidation_price": 165.00,
                "risk_reward_ratio": 2.5,
                "asset_class": "MAINSTREAM_ALTCOIN",
                "execution_strategy": "SWING_TRADE",
                "allocation_pct": 12.0,
                "thesis": "Test thesis for swing trade with CEX Outflow backing",
                "technical_reason": "EMA20 support test",
                "sentiment_reason": "ETF buy pressure",
                "news_catalyst_reason": "Stablecoin mint",
                "onchain_flow_context": "Jump trading restructure",
                "etf_macro_context": "Spot ETF positive",
                "timeframe": "1h",
                "expires_in_hours": 48.0
            })
            assert resp_save.status_code == 200, f"Save plan failed: {resp_save.text}"
            save_json = resp_save.json()
            assert save_json.get("status") == "success"
            assert "PLAN-" in save_json.get("plan_code", "")
            print(f"  ✓ Save to Tracking OK: Activated plan_code={save_json['plan_code']}, id={save_json['id']}")

            # 4. Test Curated Market Opportunities Scanner
            print("\n[4/5] Testing Curated Opportunities (GET /api/v1/advisory/active_opportunities) ...")
            resp_opps = await client.get("/api/v1/advisory/active_opportunities")
            assert resp_opps.status_code == 200, f"Opportunities failed: {resp_opps.text}"
            opps = resp_opps.json().get("opportunities", [])
            assert isinstance(opps, list), f"Expected list of opportunities, got {type(opps)}"
            for opp in opps:
                assert "symbol" in opp
                if not opp.get("data_unavailable"):
                    assert "asset_class" in opp and "take_profit_1" in opp
            print(f"  ✓ Curated Opportunities OK: Retrieved {len(opps)} investment opportunities across Meme & Mainstream")

            # 5. Test Dashboard HTML & JS delivery
            print("\n[5/5] Testing Dashboard HTML & JS delivery ...")
            resp_dash = await client.get("/dashboard")
            assert resp_dash.status_code == 200
            html = resp_dash.text
            assert 'id="mainTabPlanner"' in html, "Missing mainTabPlanner in Dashboard HTML"
            assert 'id="investmentPlannerSection"' in html, "Missing investmentPlannerSection in Dashboard HTML"
            assert 'id="plannerQueryInput"' in html, "Missing plannerQueryInput in Dashboard HTML"
            assert 'id="plannerResultCard"' in html, "Missing plannerResultCard in Dashboard HTML"
            assert 'id="curatedOpportunitiesList"' in html, "Missing curatedOpportunitiesList in Dashboard HTML"
            assert 'executePlanGeneration(' in html, "Missing executePlanGeneration in Dashboard JS"
            assert 'saveGeneratedPlanToTracking(' in html, "Missing saveGeneratedPlanToTracking in Dashboard JS"
            assert 'loadCuratedOpportunities(' in html, "Missing loadCuratedOpportunities in Dashboard JS"
            print("  ✓ Dashboard UI OK: Investment Planner Tab, Controls, Result Renderer & Curated Cards fully integrated")


asyncio.run(main())

print("\n==========================================================")
print("✅ ALL TESTS PASSED: Dual-Engine Investment Planner successfully verified!")
print("==========================================================")
EOF
