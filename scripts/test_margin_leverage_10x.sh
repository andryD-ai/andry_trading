#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Isolated Margin 10x Leverage, SL Clamping & Liquidation
# Purpose: Verifies 10x margin vs notional accounting, SL/TP clamping, isolated
#          liquidation containment, and Bybit dynamic isolated leverage.
# Usage:   ./scripts/test_margin_leverage_10x.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
export PYTHONPATH="${PROJECT_ROOT}:${PROJECT_ROOT}/scripts:${PYTHONPATH:-}"

"$PYTHON_BIN" - <<'EOF' 2>&1 | grep -v "sqlalchemy.engine"
import asyncio
import logging
from decimal import Decimal
logging.disable(logging.WARNING)

from risk_test_harness import sandbox_session, make_portfolio, make_plan
from src.integrations.exchanges.bybit import BybitSpotClient
from src.modules.ai.scenario_synthesizer import ScenarioSynthesizer
from src.modules.execution.paper_simulator import PaperTradingSimulator
from src.modules.settings.service import TradeSettingsService


async def main():
    # Save & configure cached settings for sandboxed test
    orig_cache = dict(TradeSettingsService._cache)
    try:
        async with sandbox_session() as s:
            TradeSettingsService._cache.update({
                "CAPITAL_MARGIN_USD": 200.0,
                "CAPITAL_STABLECOIN_USD": 0.0,
                "CAPITAL_MEMECOIN_USD": 0.0,
                "TRADING_CAPITAL_USD": 200.0,
                "RESERVE_CAPITAL_PCT": 25.0,
                "RISK_PER_TRADE_PCT_NORMAL": 1.5,
                "MAX_SINGLE_TRADE_SL_RISK_PCT": 2.0,
                "MAX_PORTFOLIO_SL_RISK_PCT": 5.0,
                "MAX_DAILY_LOSS_PCT": 5.0,
                "MAX_OPEN_POSITIONS_NORMAL": 3,
                "MAX_WEIGHT_PER_ASSET_PCT": 15.0,
                "MARGIN_LEVERAGE": 10,
                "MARGIN_SL_MIN_PCT": 1.5,
                "MARGIN_SL_MAX_PCT": 4.5,
                "TRADING_MODE": "HYBRID_BOTH",
                "ALLOW_SHORT": True,
                "ACCURACY_FILTER_BUCKETS": "MARGIN",
            })
            port = await make_portfolio(s, 200.0)
            sim = PaperTradingSimulator(s, portfolio_name=port.name)

            # 1. Sizing & 10x Fill: entry=100, SL=103 (3% SL -> notional ~$94, margin ~$9.4)
            plan = await make_plan(
                s, symbol="SOL/USDT", direction="BEARISH", execution_strategy="SWING_SHORT",
                initial_price=100.0, entry_low=99.5, entry_high=100.5,
                stop_loss=103.0, take_profit_1=94.0,
            )
            sizing, reason = await sim.size_new_entry(plan, 100.0, portfolio=port)
            assert reason == "OK" and sizing is not None, f"Expected OK sizing, got {reason}"
            assert Decimal("5.0") <= sizing.allocated_usd <= Decimal("15.0"), f"Unexpected 10x margin: {sizing.allocated_usd}"

            pos = await sim.fill_entry(plan, 100.0, sizing.allocated_usd, "MAKER", "MARGIN", portfolio=port)
            pos_notional = pos.entry_price * pos.quantity
            assert abs(float(pos_notional) - float(pos.allocated_margin_usd) * 10.0) < 0.05, (
                f"Expected 10x notional ({float(pos.allocated_margin_usd)*10}), got {float(pos_notional)}"
            )
            cash_after_entry = float(port.cash_balance_usd)
            assert cash_after_entry > 180.0, f"Only margin+fee should be deducted, cash={cash_after_entry}"

            # 2. 10x PnL check: price drops 3% (to 97.0) -> ~+30% on margin
            await sim.update_positions_market_price("SOL/USDT", 97.0)
            await s.refresh(pos)
            expected_gross = float(pos_notional) * 0.03
            assert abs(float(pos.unrealized_pnl_usd) - expected_gross) < 0.15, (
                f"Expected ~{expected_gross:.2f} unrealized PnL, got {float(pos.unrealized_pnl_usd):.2f}"
            )

            # 3. Isolated liquidation containment: price spikes +11% to 111.0 (beyond 10x liquidation)
            await sim.update_positions_market_price("SOL/USDT", 111.0)
            await s.refresh(pos)
            await s.refresh(port)
            assert pos.status == "CLOSED_SL", f"Expected CLOSED_SL on liquidation, got {pos.status}"
            # Portfolio cash must not go below cash_after_entry (isolated margin loses at most allocated_margin_usd)
            assert float(port.cash_balance_usd) >= cash_after_entry - 0.01, (
                f"Isolated liquidation leaked into remaining cash! before={cash_after_entry}, after={float(port.cash_balance_usd)}"
            )

        # 4. SL/TP clamping check in ScenarioSynthesizer (min 1.5%, max 4.5%)
        synth = ScenarioSynthesizer()
        # High volatility ATR=5.0 on price=100 -> raw 2 ATR = 10%, must clamp <= 4.5%
        res_hi = synth.generate_investment_plan(
            symbol="SOL/USDT",
            asset_class="MAINSTREAM_ALTCOIN",
            current_price=100.0,
            quant_features={"atr_14": 5.0, "market_regime": "BEARISH_TRENDING", "rsi_14": 38.0},
            timeframe="1h",
        )
        sl_pct_hi = abs(res_hi.stop_loss - ((res_hi.entry_low + res_hi.entry_high) / 2)) / ((res_hi.entry_low + res_hi.entry_high) / 2) * 100
        assert 4.4 <= sl_pct_hi <= 4.6, f"Expected SL clamped to 4.5%, got {sl_pct_hi:.2f}%"

        # Low volatility ATR=0.3 on price=100 -> raw 2 ATR = 0.6%, must clamp >= 1.5%
        res_lo = synth.generate_investment_plan(
            symbol="BTC/USDT",
            asset_class="MAINSTREAM_ALTCOIN",
            current_price=100.0,
            quant_features={"atr_14": 0.3, "market_regime": "BEARISH_TRENDING", "rsi_14": 38.0},
            timeframe="1h",
        )
        sl_pct_lo = abs(res_lo.stop_loss - ((res_lo.entry_low + res_lo.entry_high) / 2)) / ((res_lo.entry_low + res_lo.entry_high) / 2) * 100
        assert 1.4 <= sl_pct_lo <= 1.6, f"Expected SL clamped to 1.5%, got {sl_pct_lo:.2f}%"

        # 4b. Dynamic per-coin TP: trending breakout gets wider RR (~2.4) than ranging/choppy (~1.8)
        res_trend = synth.generate_investment_plan(
            symbol="SOL/USDT",
            asset_class="MAINSTREAM_ALTCOIN",
            current_price=100.0,
            quant_features={
                "atr_14": 1.5, "market_regime": "TRENDING_BULLISH", "rsi_14": 58.0,
                "volume_spike_ratio": 1.8, "is_breakout_bullish": True,
            },
            timeframe="1h",
        )
        res_range = synth.generate_investment_plan(
            symbol="ARB/USDT",
            asset_class="MAINSTREAM_ALTCOIN",
            current_price=100.0,
            quant_features={
                "atr_14": 1.5, "market_regime": "RANGING_CHOPPY", "rsi_14": 50.0,
                "volume_spike_ratio": 0.9, "rolling_high_20": 104.8,
            },
            timeframe="1h",
        )
        assert res_trend.risk_reward_ratio >= 2.3, f"Expected wider RR >= 2.3 on trending breakout, got {res_trend.risk_reward_ratio}"
        assert 1.75 <= res_range.risk_reward_ratio <= 1.85, f"Expected tighter RR ~1.8 on ranging choppy, got {res_range.risk_reward_ratio}"

        # 5. Bybit dynamic isolated leverage mock check
        calls = []
        client = BybitSpotClient(api_key="k", api_secret="s")
        async def fake_req(method, path, params=None, body=None, signed=True):
            calls.append((method, path, body))
            return {}
        client._request = fake_req
        await client.ensure_isolated_1x_short("SOL/USDT", leverage=10)
        assert calls[0][2] == {"setMarginMode": "ISOLATED_MARGIN"}
        assert calls[1][2]["buyLeverage"] == "10" and calls[1][2]["sellLeverage"] == "10"

        print("ALL 10X MARGIN LEVERAGE TESTS PASSED!")
    finally:
        TradeSettingsService._cache.clear()
        TradeSettingsService._cache.update(orig_cache)


asyncio.run(main())
EOF
