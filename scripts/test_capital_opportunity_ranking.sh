#!/usr/bin/env bash
# ==============================================================================
# Test Suite: Capital Opportunity Ranking (Replace Weaker Pending Setup)
#             & Bucket Icons (🐶 [MEME], 💵 [STABLE], ⚡ [MARGIN]) in Telegram
# Location: scripts/test_capital_opportunity_ranking.sh
# Invocation: bash scripts/test_capital_opportunity_ranking.sh
# ==============================================================================
set -eo pipefail

echo "================================================================="
echo "  TEST SUITE: CAPITAL OPPORTUNITY RANKING & BUCKET ICONS"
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
from sqlalchemy import text
from src.database.session import async_session_factory
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.settings.service import TradeSettingsService
from src.integrations.telegram.formatter import TelegramFormatter

async def run_tests():
    async with async_session_factory() as session:
        await TradeSettingsService.load_cache(session)
        # Set tight STABLECOIN bucket ($120, max_weight=50% -> $60/order, so max 2 pending orders)
        await TradeSettingsService.set_setting(session, "CAPITAL_STABLECOIN_USD", "120.00")
        await TradeSettingsService.set_setting(session, "MAX_WEIGHT_PER_ASSET_PCT", "50.00")

        service = PlanTrackingService(session)
        created_ids = []
        try:
            print("--- [1/4] Testing Safety Scoring (BTC high R:R + safe SL > low R:R + tight SL) ---")
            high_safety = service.compute_setup_safety_score(
                symbol="BTC/USDT", entry_low=59500, entry_high=60500,
                stop_loss=57000, initial_price=60000, risk_reward_ratio=3.0, asset_class="MAINSTREAM_ALTCOIN"
            )
            low_safety = service.compute_setup_safety_score(
                symbol="ADA/USDT", entry_low=0.50, entry_high=0.51,
                stop_loss=0.503, initial_price=0.60, risk_reward_ratio=1.2, asset_class="MAINSTREAM_ALTCOIN"
            )
            assert high_safety > low_safety + 15.0, f"Expected high_safety ({high_safety}) >> low_safety ({low_safety})"
            print(f"✅ [1/4] Safety score ranking (BTC={high_safety} vs ADA={low_safety}): PASS")

            print("--- [2/4] Testing Capital-Constrained Replacement (Safer New Setup Replaces Weakest Pending) ---")
            # Fill bucket with 2 weak pending setups ($60 + $60 = $120)
            p_weak1 = await service.create_plan(
                symbol="TESTADA1/USDT", title="Weak Setup 1", initial_price=0.60,
                entry_low=0.50, entry_high=0.51, take_profit_1=0.53, stop_loss=0.503, invalidation_price=0.49,
                direction="BULLISH", risk_reward_ratio=1.2, allocation_pct=50.0,
            )
            p_weak2 = await service.create_plan(
                symbol="TESTXRP2/USDT", title="Weak Setup 2", initial_price=0.60,
                entry_low=0.58, entry_high=0.59, take_profit_1=0.63, stop_loss=0.55, invalidation_price=0.54,
                direction="BULLISH", risk_reward_ratio=2.0, allocation_pct=50.0,
            )
            created_ids.extend([p_weak1.id, p_weak2.id])

            # Now a MUCH safer & better BTC/USDT setup arrives while $120 bucket is full with pending plans
            allowed, replaced = await service.evaluate_capital_and_replace_if_needed(
                symbol="TESTBTC3/USDT", direction="BULLISH", asset_class="MAINSTREAM_ALTCOIN",
                execution_strategy="SWING_TRADE", allocation_pct=50.0,
                initial_price=60000.0, entry_low=59500.0, entry_high=60500.0,
                stop_loss=57000.0, risk_reward_ratio=3.2,
            )
            assert allowed is True, "Safer TESTBTC3/USDT setup should be allowed by replacing weakest pending"
            assert replaced is not None and replaced.status == "REPLACED_BY_BETTER_SETUP", f"Expected weakest pending replaced, got {replaced}"
            print(f"✅ [2/4] Weakest pending ({replaced.symbol}) replaced by safer TESTBTC3/USDT setup: PASS")

            print("--- [3/4] Testing Weaker New Setup Rejected When Pending Is Safer ---")
            # Now try adding a weaker new setup (TESTLINK4/USDT with low R:R and tight SL)
            allowed2, best_ref = await service.evaluate_capital_and_replace_if_needed(
                symbol="TESTLINK4/USDT", direction="BULLISH", asset_class="MAINSTREAM_ALTCOIN",
                execution_strategy="SWING_TRADE", allocation_pct=50.0,
                initial_price=20.0, entry_low=15.0, entry_high=15.1,
                stop_loss=15.02, risk_reward_ratio=1.1,
            )
            assert allowed2 is False, "Weaker new setup should be rejected when existing pending setups are safer"
            print("✅ [3/4] Weaker new setup rejected in favor of safer pending setup: PASS")

            print("--- [4/4] Testing Bucket Badges (🐶 [MEME], 💵 [STABLE], ⚡ [MARGIN]) in Telegram Alerts ---")
            base_analysis = {
                "primary_direction": "BULLISH",
                "quant_features": {"market_regime": "TRENDING_BULLISH", "rsi_14": 58.0, "volume_spike_ratio": 1.3},
                "bullish_opportunity": {"probability": 0.72, "entry_low": 100, "entry_high": 102, "target_tp1": 110, "risk_reward_ratio": 2.5, "thesis": "Test"},
                "downside_risks": {"invalidation_price": 95, "mandatory_stop_loss": 96, "worst_case_drawdown_pct": 4.0, "key_risk_factors": ["Volatility"]},
                "actionable_advice": "Test advice",
            }
            msg_stable = TelegramFormatter.format_dual_scenario_alert("BTC/USDT", 101.0, "1h", base_analysis)
            msg_meme = TelegramFormatter.format_dual_scenario_alert("PEPE/USDT", 0.00001, "1h", base_analysis)
            bear_analysis = dict(base_analysis, primary_direction="BEARISH")
            msg_margin = TelegramFormatter.format_dual_scenario_alert("ETH/USDT", 3000.0, "1h", bear_analysis)

            assert "💵 [STABLE]" in msg_stable, "Stable alert missing 💵 [STABLE] badge"
            assert "🐶 [MEME]" in msg_meme, "Meme alert missing 🐶 [MEME] badge"
            assert "⚡ [MARGIN]" in msg_margin, "Margin Short alert missing ⚡ [MARGIN] badge"
            print("✅ [4/4] Telegram bucket badges (🐶 [MEME], 💵 [STABLE], ⚡ [MARGIN]): PASS")
        finally:
            for pid in created_ids:
                await session.execute(text("DELETE FROM tracked_trading_plans WHERE id = :pid"), {"pid": pid})
            await session.commit()
            # Restore user's configured $1,000 Stablecoin & 10% weight
            await TradeSettingsService.set_setting(session, "CAPITAL_STABLECOIN_USD", "1000.00")
            await TradeSettingsService.set_setting(session, "MAX_WEIGHT_PER_ASSET_PCT", "10.00")

asyncio.run(run_tests())
EOF

echo "================================================================="
echo "  ALL 4 CAPITAL OPPORTUNITY RANKING & BADGE TESTS PASSED 100%!"
echo "================================================================="
