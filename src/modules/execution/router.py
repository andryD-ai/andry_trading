"""REST API endpoints for Paper Trading Virtual NAV Portfolio, Capital & Strategy Configuration."""
from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends, Query, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.session import get_db
from src.modules.execution.paper_simulator import PaperTradingSimulator
from src.modules.settings.service import TradeSettingsService

router = APIRouter(prefix="/api/v1/paper-trading", tags=["Paper Trading"])

STRATEGY_PRESETS: Dict[str, Dict[str, float]] = {
    "CONSERVATIVE": {
        "max_weight_per_asset_pct": 10.0,
        "max_daily_loss_pct": 1.5,
        "meme_cap_ratio": 0.03,
        "advisory_atr_multiplier": 2.5,
        "risk_per_trade_pct": 0.35,
    },
    "BALANCED": {
        "max_weight_per_asset_pct": 15.0,
        "max_daily_loss_pct": 2.0,
        "meme_cap_ratio": 0.05,
        "advisory_atr_multiplier": 2.0,
        "risk_per_trade_pct": 0.50,
    },
    "AGGRESSIVE": {
        "max_weight_per_asset_pct": 20.0,
        "max_daily_loss_pct": 3.0,
        "meme_cap_ratio": 0.08,
        "advisory_atr_multiplier": 2.0,
        "risk_per_trade_pct": 0.75,
    },
}

VALID_TRADING_MODES = {"SPOT_STABLECOIN", "MARGIN_1X", "HYBRID_BOTH"}
VALID_EXECUTION_MODES = {"DRY_RUN", "CANARY", "FULL_LIVE"}


class StrategyConfigUpdateRequest(BaseModel):
    trading_capital_usd: Optional[float] = Field(default=None, gt=0, description="Total investment capital in USD")
    capital_memecoin_usd: Optional[float] = Field(default=None, ge=0, description="Dedicated capital for Memecoin bucket (USD)")
    capital_stablecoin_usd: Optional[float] = Field(default=None, ge=0, description="Dedicated capital for Spot Stablecoin (Large Caps) bucket (USD)")
    capital_margin_usd: Optional[float] = Field(default=None, ge=0, description="Dedicated capital for Margin x1 bucket (USD)")
    capital_strategy: str = Field(default="BALANCED", description="CONSERVATIVE | BALANCED | AGGRESSIVE | CUSTOM")
    trading_mode: str = Field(default="HYBRID_BOTH", description="SPOT_STABLECOIN | MARGIN_1X | HYBRID_BOTH")
    allow_short: bool = Field(default=True, description="Allow Short positions (1x Margin)")
    execution_mode: str = Field(default="DRY_RUN", description="DRY_RUN | CANARY | FULL_LIVE")
    max_weight_per_asset_pct: Optional[float] = Field(default=None, ge=1.0, le=50.0)
    max_daily_loss_pct: Optional[float] = Field(default=None, ge=0.5, le=20.0)
    meme_portfolio_total_cap: Optional[float] = Field(default=None, ge=0.0)
    advisory_atr_multiplier: Optional[float] = Field(default=None, ge=1.0, le=5.0)
    sync_paper_balance: bool = Field(default=True, description="Reset & sync Paper Trading portfolio balance to total capital")


@router.get("/strategy-config", response_model=Dict[str, Any])
async def get_strategy_config(
    db: AsyncSession = Depends(get_db),
):
    """Get active capital buckets (Memecoin, Stablecoin, Margin), strategy, trading mode, and Short toggle."""
    if not TradeSettingsService._is_cache_loaded:
        await TradeSettingsService.load_cache(db)

    trading_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
    if trading_mode not in VALID_TRADING_MODES:
        trading_mode = "HYBRID_BOTH"

    allow_short = TradeSettingsService.get_cached_bool("ALLOW_SHORT", True)
    if trading_mode == "SPOT_STABLECOIN":
        allow_short = False

    cap_meme = TradeSettingsService.get_cached_float("CAPITAL_MEMECOIN_USD", 500.0)
    cap_stable = TradeSettingsService.get_cached_float("CAPITAL_STABLECOIN_USD", 6500.0)
    cap_margin = TradeSettingsService.get_cached_float("CAPITAL_MARGIN_USD", 3000.0)
    total_cap = TradeSettingsService.get_cached_float("TRADING_CAPITAL_USD", cap_meme + cap_stable + cap_margin)

    return {
        "trading_capital_usd": total_cap,
        "capital_memecoin_usd": cap_meme,
        "capital_stablecoin_usd": cap_stable,
        "capital_margin_usd": cap_margin,
        "capital_strategy": TradeSettingsService.get_cached_str("CAPITAL_STRATEGY", "BALANCED").upper(),
        "trading_mode": trading_mode,
        "allow_short": allow_short,
        "execution_mode": TradeSettingsService.get_cached_str("DEFAULT_EXECUTION_MODE", "DRY_RUN").upper(),
        "max_weight_per_asset_pct": TradeSettingsService.get_cached_float("MAX_WEIGHT_PER_ASSET_PCT", 15.0),
        "max_daily_loss_pct": TradeSettingsService.get_cached_float("MAX_DAILY_LOSS_PCT", 3.0),
        "meme_portfolio_total_cap": TradeSettingsService.get_cached_float("MEME_PORTFOLIO_TOTAL_CAP", cap_meme),
        "advisory_atr_multiplier": TradeSettingsService.get_cached_float("ADVISORY_ATR_MULTIPLIER", 2.0),
        "presets": STRATEGY_PRESETS,
    }


@router.post("/strategy-config", response_model=Dict[str, Any])
async def update_strategy_config(
    req: StrategyConfigUpdateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Update 3 capital buckets (Memecoin, Stablecoin, Margin), strategy, mode, and Short permission."""
    t_mode = req.trading_mode.strip().upper()
    if t_mode not in VALID_TRADING_MODES:
        raise HTTPException(status_code=400, detail=f"Invalid trading_mode. Must be one of {sorted(VALID_TRADING_MODES)}")

    e_mode = req.execution_mode.strip().upper()
    if e_mode not in VALID_EXECUTION_MODES:
        raise HTTPException(status_code=400, detail=f"Invalid execution_mode. Must be one of {sorted(VALID_EXECUTION_MODES)}")

    strat = req.capital_strategy.strip().upper()
    if strat not in set(STRATEGY_PRESETS.keys()) | {"CUSTOM"}:
        strat = "CUSTOM"

    # Spot Stablecoin mode does not support Shorting
    allow_short = False if t_mode == "SPOT_STABLECOIN" else bool(req.allow_short)
    preset = STRATEGY_PRESETS.get(strat, {})

    # Resolve 3 capital buckets & total
    if req.capital_memecoin_usd is not None or req.capital_stablecoin_usd is not None or req.capital_margin_usd is not None:
        cap_meme = float(req.capital_memecoin_usd or 0.0)
        cap_stable = float(req.capital_stablecoin_usd or 0.0)
        cap_margin = float(req.capital_margin_usd or 0.0)
        total_cap = round(cap_meme + cap_stable + cap_margin, 2)
        if total_cap <= 0:
            raise HTTPException(status_code=400, detail="Tổng vốn 3 quỹ (Memecoin + Stablecoin + Margin) phải lớn hơn 0.")
    elif req.trading_capital_usd is not None:
        total_cap = float(req.trading_capital_usd)
        meme_ratio = preset.get("meme_cap_ratio", 0.05)
        if t_mode == "SPOT_STABLECOIN":
            cap_meme = round(total_cap * meme_ratio, 2)
            cap_margin = 0.0
            cap_stable = round(total_cap - cap_meme, 2)
        elif t_mode == "MARGIN_1X":
            cap_meme = 0.0
            cap_stable = 0.0
            cap_margin = round(total_cap, 2)
        else:
            cap_meme = round(total_cap * meme_ratio, 2)
            cap_margin = round(total_cap * 0.30, 2)
            cap_stable = round(total_cap - cap_meme - cap_margin, 2)
    else:
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp số vốn đầu tư.")

    max_weight = req.max_weight_per_asset_pct if req.max_weight_per_asset_pct is not None else preset.get("max_weight_per_asset_pct", 10.0)
    max_daily_loss = req.max_daily_loss_pct if req.max_daily_loss_pct is not None else preset.get("max_daily_loss_pct", 3.0)
    atr_mult = req.advisory_atr_multiplier if req.advisory_atr_multiplier is not None else preset.get("advisory_atr_multiplier", 2.0)
    meme_cap = req.meme_portfolio_total_cap if req.meme_portfolio_total_cap is not None else cap_meme

    updates = [
        ("TRADING_CAPITAL_USD", f"{total_cap:.2f}"),
        ("CAPITAL_MEMECOIN_USD", f"{cap_meme:.2f}"),
        ("CAPITAL_STABLECOIN_USD", f"{cap_stable:.2f}"),
        ("CAPITAL_MARGIN_USD", f"{cap_margin:.2f}"),
        ("CAPITAL_STRATEGY", strat),
        ("TRADING_MODE", t_mode),
        ("ALLOW_SHORT", "true" if allow_short else "false"),
        ("DEFAULT_EXECUTION_MODE", e_mode),
        ("MAX_WEIGHT_PER_ASSET_PCT", f"{max_weight:.2f}"),
        ("MAX_DAILY_LOSS_PCT", f"{max_daily_loss:.2f}"),
        ("MEME_PORTFOLIO_TOTAL_CAP", f"{meme_cap:.2f}"),
        ("ADVISORY_ATR_MULTIPLIER", f"{atr_mult:.2f}"),
    ]
    if "risk_per_trade_pct" in preset:
        updates.append(("RISK_PER_TRADE_PCT_NORMAL", f"{preset['risk_per_trade_pct']:.2f}"))
        updates.append(("RISK_PER_TRADE_PCT_VOLATILE", f"{preset['risk_per_trade_pct'] / 2.0:.2f}"))

    for key, val in updates:
        await TradeSettingsService.set_setting(db, key=key, value=val)

    portfolio_summary = None
    if req.sync_paper_balance:
        simulator = PaperTradingSimulator(db)
        await simulator.reset_portfolio(initial_balance=total_cap)
        portfolio_summary = await simulator.get_portfolio_summary()

    return {
        "status": "SUCCESS",
        "message": (
            f"Đã lưu tổng vốn ${total_cap:,.2f} (Meme: ${cap_meme:,.2f} | Stablecoin: ${cap_stable:,.2f} | Margin: ${cap_margin:,.2f}), "
            f"chiến lược {strat}, mode {t_mode} (Short: {'BẬT' if allow_short else 'TẮT'})."
        ),
        "config": {
            "trading_capital_usd": total_cap,
            "capital_memecoin_usd": cap_meme,
            "capital_stablecoin_usd": cap_stable,
            "capital_margin_usd": cap_margin,
            "capital_strategy": strat,
            "trading_mode": t_mode,
            "allow_short": allow_short,
            "execution_mode": e_mode,
            "max_weight_per_asset_pct": max_weight,
            "max_daily_loss_pct": max_daily_loss,
            "meme_portfolio_total_cap": meme_cap,
            "advisory_atr_multiplier": atr_mult,
        },
        "portfolio": portfolio_summary,
    }


@router.get("/portfolio", response_model=Dict[str, Any])
async def get_paper_portfolio_summary(
    db: AsyncSession = Depends(get_db),
):
    """
    Get virtual portfolio summary including NAV ($10,000 USD virtual fund),
    cash balance, total equity, win rate, ROI %, and list of active open positions.
    """
    simulator = PaperTradingSimulator(db)
    summary = await simulator.get_portfolio_summary()
    return summary


@router.post("/reset", response_model=Dict[str, Any])
async def reset_paper_portfolio(
    initial_balance: float = Query(10000.0, description="Virtual starting balance in USD."),
    db: AsyncSession = Depends(get_db),
):
    """
    Reset paper trading portfolio balance and close open positions.
    """
    if initial_balance <= 0:
        raise HTTPException(status_code=400, detail="Initial balance must be positive.")
    simulator = PaperTradingSimulator(db)
    portfolio = await simulator.reset_portfolio(initial_balance=initial_balance)
    return {
        "status": "SUCCESS",
        "message": f"Portfolio reset to ${initial_balance:,.2f} USD.",
        "portfolio_name": portfolio.name,
        "cash_balance_usd": float(portfolio.cash_balance_usd),
        "total_equity_usd": float(portfolio.total_equity_usd),
    }
