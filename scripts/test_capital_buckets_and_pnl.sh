#!/usr/bin/env bash
# ==============================================================================
# Test Suite: 3-Bucket Capital Split (Memecoin / Stablecoin / Margin),
#             Separate & Combined Profit Calculation, and AI Agent Split
# Location: scripts/test_capital_buckets_and_pnl.sh
# Invocation: bash scripts/test_capital_buckets_and_pnl.sh
# ==============================================================================
set -eo pipefail

echo "================================================================="
echo "  TEST SUITE: 3-BUCKET CAPITAL SPLIT & SEPARATE + COMBINED PNL"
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
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import httpx
from sqlalchemy import text
from src.main import app
from src.database.session import engine, async_session_factory
from src.database.models import TrackedTradingPlan
from src.modules.execution.paper_simulator import PaperTradingSimulator, resolve_capital_bucket

async def run_tests():
    # Ensure new columns exist in DB
    async with engine.begin() as conn:
        for sql in [
            "ALTER TABLE paper_positions ADD COLUMN IF NOT EXISTS capital_bucket VARCHAR(32) DEFAULT 'STABLECOIN';",
            "ALTER TABLE paper_positions ADD COLUMN IF NOT EXISTS realized_pnl_usd NUMERIC(16, 4) DEFAULT 0.0000;",
        ]:
            await conn.execute(text(sql))

    print("--- [1/4] Testing Bucket Classification Rules (MNT != Meme, PEPE/USDT == Meme) ---")
    assert resolve_capital_bucket("MNT/USDT", "MAINSTREAM_ALTCOIN", "SWING_TRADE", "BULLISH", "HYBRID_BOTH") == "STABLECOIN"
    assert resolve_capital_bucket("BTC/USDT", "MAINSTREAM_ALTCOIN", "SWING_TRADE", "BULLISH", "HYBRID_BOTH") == "STABLECOIN"
    assert resolve_capital_bucket("PEPE/USDT", "MAINSTREAM_ALTCOIN", "SWING_TRADE", "BULLISH", "HYBRID_BOTH") == "MEMECOIN"
    assert resolve_capital_bucket("DOGE/USDT", "MEME_COIN", "FAST_SNIPING", "BULLISH", "SPOT_STABLECOIN") == "MEMECOIN"
    assert resolve_capital_bucket("BTC/USDT", "MAINSTREAM_ALTCOIN", "SWING_SHORT", "BEARISH", "HYBRID_BOTH") == "MARGIN"
    assert resolve_capital_bucket("ETH/USDT", "MAINSTREAM_ALTCOIN", "SWING_TRADE", "BULLISH", "MARGIN_1X") == "MARGIN"
    print("✅ [1/4] Bucket classification rules: PASS")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        print("--- [2/4] Configuring 3 Separate Capital Buckets ($1,000 Meme | $6,000 Stable | $3,000 Margin) ---")
        resp = await client.post(
            "/api/v1/paper-trading/strategy-config",
            json={
                "capital_memecoin_usd": 1000.0,
                "capital_stablecoin_usd": 6000.0,
                "capital_margin_usd": 3000.0,
                "capital_strategy": "BALANCED",
                "trading_mode": "HYBRID_BOTH",
                "allow_short": True,
                "execution_mode": "DRY_RUN",
                "sync_paper_balance": True,
            },
        )
        assert resp.status_code == 200, resp.text
        cfg = resp.json()["config"]
        assert cfg["trading_capital_usd"] == 10000.0
        assert cfg["capital_memecoin_usd"] == 1000.0
        assert cfg["capital_stablecoin_usd"] == 6000.0
        assert cfg["capital_margin_usd"] == 3000.0
        print("✅ [2/4] 3-bucket config API: PASS")

        print("--- [3/4] Executing 1 trade per bucket & verifying Separate + Combined PnL ---")
        created_plan_ids = []
        exp_dt = datetime.now(timezone.utc) + timedelta(hours=24)
        async with async_session_factory() as session:
            sim = PaperTradingSimulator(session)
            p_meme = TrackedTradingPlan(
                plan_code="TEST_MEME_BKT", symbol="PEPE/USDT", title="Meme Test",
                initial_price=Decimal("0.00001"), entry_low=Decimal("0.000009"), entry_high=Decimal("0.000011"),
                take_profit_1=Decimal("0.000015"), stop_loss=Decimal("0.000007"), invalidation_price=Decimal("0.000006"),
                direction="BULLISH", asset_class="MEME_COIN", execution_strategy="FAST_SNIPING", allocation_pct=Decimal("3.0"),
                expires_at=exp_dt,
            )
            p_stable = TrackedTradingPlan(
                plan_code="TEST_STABLE_MNT", symbol="MNT/USDT", title="MNT Stable Test",
                initial_price=Decimal("1.0"), entry_low=Decimal("0.98"), entry_high=Decimal("1.02"),
                take_profit_1=Decimal("1.20"), stop_loss=Decimal("0.90"), invalidation_price=Decimal("0.88"),
                direction="BULLISH", asset_class="MAINSTREAM_ALTCOIN", execution_strategy="SWING_TRADE", allocation_pct=Decimal("10.0"),
                expires_at=exp_dt,
            )
            p_margin = TrackedTradingPlan(
                plan_code="TEST_MARGIN_SHORT", symbol="BTC/USDT", title="BTC Short Test",
                initial_price=Decimal("60000.0"), entry_low=Decimal("59900.0"), entry_high=Decimal("60100.0"),
                take_profit_1=Decimal("54000.0"), stop_loss=Decimal("62000.0"), invalidation_price=Decimal("62500.0"),
                direction="BEARISH", asset_class="MAINSTREAM_ALTCOIN", execution_strategy="SWING_SHORT", allocation_pct=Decimal("10.0"),
                expires_at=exp_dt,
            )
            session.add_all([p_meme, p_stable, p_margin])
            await session.commit()
            for p in (p_meme, p_stable, p_margin):
                await session.refresh(p)
                created_plan_ids.append(p.id)

            pos_m = await sim.execute_plan_entry(p_meme, 0.00001)
            pos_s = await sim.execute_plan_entry(p_stable, 1.0)
            pos_g = await sim.execute_plan_entry(p_margin, 60000.0)
            assert pos_m.capital_bucket == "MEMECOIN"
            assert pos_s.capital_bucket == "STABLECOIN"
            assert pos_g.capital_bucket == "MARGIN"

            await sim.close_position_by_plan(p_meme.id, 0.000015, reason="TAKE_PROFIT")
            await sim.close_position_by_plan(p_stable.id, 1.20, reason="TAKE_PROFIT")
            await sim.close_position_by_plan(p_margin.id, 54000.0, reason="TAKE_PROFIT")

        resp_port = await client.get("/api/v1/paper-trading/portfolio")
        assert resp_port.status_code == 200
        port = resp_port.json()
        b = port["buckets"]
        c = port["combined"]

        assert b["MEMECOIN"]["realized_pnl_usd"] > 0, f"Expected positive Memecoin PnL, got {b['MEMECOIN']}"
        assert b["STABLECOIN"]["realized_pnl_usd"] > 0, f"Expected positive Stablecoin PnL, got {b['STABLECOIN']}"
        assert b["MARGIN"]["realized_pnl_usd"] > 0, f"Expected positive Margin PnL, got {b['MARGIN']}"

        sum_realized = round(
            b["MEMECOIN"]["realized_pnl_usd"] + b["STABLECOIN"]["realized_pnl_usd"] + b["MARGIN"]["realized_pnl_usd"],
            2,
        )
        assert abs(sum_realized - round(c["realized_pnl_usd"], 2)) < 0.05, f"Combined PnL mismatch: {sum_realized} vs {c['realized_pnl_usd']}"
        print(f"✅ [3/4] Separate & Combined PnL verified (Meme: +${b['MEMECOIN']['realized_pnl_usd']:.2f}, Stable: +${b['STABLECOIN']['realized_pnl_usd']:.2f}, Margin: +${b['MARGIN']['realized_pnl_usd']:.2f}, Combined: +${c['realized_pnl_usd']:.2f}): PASS")

        print("--- [4/4] Testing AI Agent 3-bucket recommendation & Dashboard UI ---")
        resp_rec = await client.post("/api/v1/advisory/recommend-strategy", json={"capital_usd": 20000.0, "preferred_mode": "AUTO"})
        assert resp_rec.status_code == 200
        rc = resp_rec.json()["recommended_config"]
        assert abs((rc["capital_memecoin_usd"] + rc["capital_stablecoin_usd"] + rc["capital_margin_usd"]) - 20000.0) < 0.05

        resp_dash = await client.get("/dashboard")
        assert resp_dash.status_code == 200
        for marker in ["cfgCapitalMemecoin", "cfgCapitalStablecoin", "cfgCapitalMargin", "bucketProfitCards"]:
            assert marker in resp_dash.text, f"Missing UI marker: {marker}"

        # Cleanup test plans & restore default $10,000 portfolio
        async with async_session_factory() as session:
            for pid in created_plan_ids:
                await session.execute(text("DELETE FROM paper_orders WHERE position_id IN (SELECT id FROM paper_positions WHERE plan_id = :pid)"), {"pid": pid})
                await session.execute(text("DELETE FROM paper_positions WHERE plan_id = :pid"), {"pid": pid})
                await session.execute(text("DELETE FROM tracked_trading_plans WHERE id = :pid"), {"pid": pid})
            await session.commit()

        await client.post(
            "/api/v1/paper-trading/strategy-config",
            json={
                "capital_memecoin_usd": 500.0,
                "capital_stablecoin_usd": 6500.0,
                "capital_margin_usd": 3000.0,
                "capital_strategy": "BALANCED",
                "trading_mode": "HYBRID_BOTH",
                "allow_short": True,
                "execution_mode": "DRY_RUN",
                "sync_paper_balance": True,
            },
        )
        print("✅ [4/4] AI Agent 3-bucket split, Dashboard UI & cleanup: PASS")

asyncio.run(run_tests())
EOF

echo "================================================================="
echo "  ALL 4 3-BUCKET CAPITAL & PNL TESTS PASSED 100%!"
echo "================================================================="
