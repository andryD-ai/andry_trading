#!/usr/bin/env bash
# ==============================================================================
# Test Suite: Capital Configuration, Trading Modes (Spot/Margin/Both),
#             Short Toggle & AI Agent Strategy Recommender
# Location: scripts/test_capital_strategy_and_agent_recommend.sh
# Invocation: bash scripts/test_capital_strategy_and_agent_recommend.sh
# ==============================================================================
set -eo pipefail

echo "================================================================="
echo "  TEST SUITE: CAPITAL, TRADING MODE (SPOT/MARGIN/BOTH) & AGENT"
echo "================================================================="

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

export PYTHONPATH="$ROOT_DIR"
PYTHON_BIN="$ROOT_DIR/.venv/bin/python"
if [ ! -f "$PYTHON_BIN" ]; then
    PYTHON_BIN="python3"
fi

"$PYTHON_BIN" - << 'EOF'
import asyncio
import httpx
from src.main import app
from src.modules.ai.scenario_synthesizer import ScenarioSynthesizer


async def run_tests():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        print("--- [1/5] Testing SPOT_STABLECOIN forces allow_short=False & syncs capital ---")
        resp = await client.post(
            "/api/v1/paper-trading/strategy-config",
            json={
                "trading_capital_usd": 5000.0,
                "capital_strategy": "CONSERVATIVE",
                "trading_mode": "SPOT_STABLECOIN",
                "allow_short": True,  # Should be forced False in SPOT_STABLECOIN
                "execution_mode": "DRY_RUN",
                "sync_paper_balance": True,
            },
        )
        assert resp.status_code == 200, f"Unexpected status: {resp.status_code} {resp.text}"
        data = resp.json()
        assert data["config"]["trading_mode"] == "SPOT_STABLECOIN"
        assert data["config"]["allow_short"] is False, "SPOT_STABLECOIN must lock allow_short=False"
        assert data["config"]["trading_capital_usd"] == 5000.0
        assert data["portfolio"]["total_equity_usd"] == 5000.0
        print("✅ [1/5] SPOT_STABLECOIN mode & capital sync: PASS")

        print("--- [2/5] Testing Bearish plan respects allow_short=False (STAND_ASIDE) ---")
        synth = ScenarioSynthesizer()
        bear_features = {
            "current_price": 60000.0,
            "atr_14": 1200.0,
            "rsi_14": 33.0,
            "market_regime": "TRENDING_BEARISH",
            "volume_spike_ratio": 1.3,
        }
        plan_spot = synth.generate_investment_plan(
            symbol="BTC/USDT",
            asset_class="MAINSTREAM_ALTCOIN",
            current_price=60000.0,
            quant_features=bear_features,
        )
        assert plan_spot.action == "STAND_ASIDE", f"Expected STAND_ASIDE when Short disabled, got {plan_spot.action}"
        assert plan_spot.execution_strategy == "CASH_PRESERVATION"
        print("✅ [2/5] Bearish STAND_ASIDE when Short disabled: PASS")

        print("--- [3/5] Testing HYBRID_BOTH (Both Spot & Margin x1) with allow_short=True ---")
        resp_hybrid = await client.post(
            "/api/v1/paper-trading/strategy-config",
            json={
                "trading_capital_usd": 25000.0,
                "capital_strategy": "BALANCED",
                "trading_mode": "HYBRID_BOTH",
                "allow_short": True,
                "execution_mode": "DRY_RUN",
                "sync_paper_balance": True,
            },
        )
        assert resp_hybrid.status_code == 200
        d_hybrid = resp_hybrid.json()
        assert d_hybrid["config"]["trading_mode"] == "HYBRID_BOTH"
        assert d_hybrid["config"]["allow_short"] is True
        assert d_hybrid["portfolio"]["total_equity_usd"] == 25000.0

        plan_short = synth.generate_investment_plan(
            symbol="BTC/USDT",
            asset_class="MAINSTREAM_ALTCOIN",
            current_price=60000.0,
            quant_features=bear_features,
        )
        assert plan_short.action == "SELL", f"Expected SELL (Short) when HYBRID_BOTH + allow_short=True, got {plan_short.action}"
        assert plan_short.execution_strategy == "SWING_SHORT"
        print("✅ [3/5] HYBRID_BOTH mode & Short x1 activation: PASS")

        print("--- [4/5] Testing AI Agent Strategy Recommender endpoint ---")
        resp_rec = await client.post(
            "/api/v1/advisory/recommend-strategy",
            json={"capital_usd": 15000.0, "preferred_mode": "AUTO"},
        )
        assert resp_rec.status_code == 200, f"Recommend failed: {resp_rec.status_code} {resp_rec.text}"
        rec = resp_rec.json()
        assert "market_snapshot" in rec
        assert rec["recommended_config"]["trading_capital_usd"] == 15000.0
        assert rec["recommended_config"]["trading_mode"] in {"SPOT_STABLECOIN", "MARGIN_1X", "HYBRID_BOTH"}
        assert len(rec["reasoning"]) >= 2
        print("✅ [4/5] AI Agent Strategy Recommender: PASS")

        print("--- [5/5] Testing Dashboard UI contains Capital, Mode (Spot/Margin/Both) & Agent UI ---")
        resp_dash = await client.get("/dashboard")
        assert resp_dash.status_code == 200
        html = resp_dash.text
        for marker in [
            "capitalStrategySection",
            "cfgTradingCapital",
            "SPOT_STABLECOIN",
            "MARGIN_1X",
            "HYBRID_BOTH",
            "cfgAllowShort",
            "runAgentStrategyRecommend",
        ]:
            assert marker in html, f"Dashboard HTML missing marker: {marker}"

        # Restore default $10,000 HYBRID_BOTH state
        await client.post(
            "/api/v1/paper-trading/strategy-config",
            json={
                "trading_capital_usd": 10000.0,
                "capital_strategy": "BALANCED",
                "trading_mode": "HYBRID_BOTH",
                "allow_short": True,
                "execution_mode": "DRY_RUN",
                "sync_paper_balance": True,
            },
        )
        print("✅ [5/5] Dashboard UI controls & cleanup: PASS")


asyncio.run(run_tests())
EOF

echo "================================================================="
echo "  ALL 5 CAPITAL, TRADING MODE & AGENT RECOMMEND TESTS PASSED!"
echo "================================================================="
