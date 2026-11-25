"""FastAPI API endpoints for advisory and coin analysis."""
from typing import Dict, Any, List
from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException
from src.modules.advisory.service import AdvisoryService

router = APIRouter(prefix="/api/v1/advisory", tags=["Advisory & Predictions"])
advisory_service = AdvisoryService()

# In-memory watchlist store for demo/initial phase
_in_memory_watchlist: List[str] = ["BTC/USDT", "ETH/USDT", "SOL/USDT"]

class AnalyzeCoinRequest(BaseModel):
    symbol: str = Field(default="BTC/USDT", example="BTC/USDT")
    timeframe: str = Field(default="1h", example="1h")

class WatchlistAddRequest(BaseModel):
    symbol: str = Field(example="SOL/USDT")

@router.post("/analyze")
async def analyze_coin_endpoint(payload: AnalyzeCoinRequest) -> Dict[str, Any]:
    """Analyze a specific coin on-demand and produce a Dual-Scenario advisory."""
    try:
        return await advisory_service.analyze_coin(
            symbol=payload.symbol,
            timeframe=payload.timeframe
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

@router.get("/watchlist")
async def get_watchlist() -> Dict[str, Any]:
    """Get the list of currently tracked coins."""
    return {"watchlist": _in_memory_watchlist, "total": len(_in_memory_watchlist)}

@router.post("/watchlist")
async def add_to_watchlist(payload: WatchlistAddRequest) -> Dict[str, Any]:
    """Add a coin to the custom tracked watchlist."""
    sym = payload.symbol.upper()
    if sym not in _in_memory_watchlist:
        _in_memory_watchlist.append(sym)
    return {"message": f"Added {sym} to watchlist", "watchlist": _in_memory_watchlist}

@router.get("/plans")
async def get_advisory_plans(symbol: str = "BTC/USDT") -> Dict[str, Any]:
    """Get active trading plan scenarios for a symbol to overlay on charts."""
    # Analyze or generate on demand for the symbol
    advisory = await advisory_service.analyze_coin(symbol=symbol, timeframe="1h")
    bull = advisory.get("bullish_opportunity", {})
    bear = advisory.get("downside_risks", {})
    reasoning = advisory.get("reasoning", {}) or {}
    curr = advisory.get("current_price", 0.0)

    plans = [
        {
            "id": f"plan_bull_{symbol.replace('/', '_')}",
            "symbol": symbol,
            "title": f"Kế Hoạch Mua Lướt Sóng {symbol}",
            "direction": "BULLISH",
            "timeframe": "1h",
            "current_price": curr,
            "win_probability": bull.get("probability", 0.65),
            "entry_low": bull.get("entry_low", round(curr * 0.99, 2)),
            "entry_high": bull.get("entry_high", round(curr * 1.002, 2)),
            "take_profit_1": bull.get("target_tp1", round(curr * 1.03, 2)),
            "take_profit_2": bull.get("target_tp2", round(curr * 1.06, 2)),
            "stop_loss": bear.get("mandatory_stop_loss", round(curr * 0.97, 2)),
            "invalidation_price": bear.get("invalidation_price", round(curr * 0.985, 2)),
            "risk_reward_ratio": bull.get("risk_reward_ratio", 2.2),
            "thesis": bull.get("thesis", "Tín hiệu phá vỡ xu hướng kết hợp chỉ báo biến động tích cực"),
            "technical_reason": reasoning.get("technical_reason", "Cấu trúc EMA phân kỳ dương kết hợp RSI ổn định"),
            "sentiment_reason": reasoning.get("sentiment_reason", "Tâm lý thị trường hấp thụ tốt áp lực bán"),
            "news_catalyst_reason": reasoning.get("news_catalyst_reason", "Dòng tin tức thị trường tích cực"),
            "sources_cited": reasoning.get("sources_cited", ["CoinDesk", "CoinTelegraph"]),
            "risks_summary": ", ".join(bear.get("key_risk_factors", ["Thị trường sụt giảm bất ngờ"])),
            "worst_case_drawdown_pct": bear.get("worst_case_drawdown_pct", 3.0),
            "actionable_advice": advisory.get("actionable_advice", {}).get("unpositioned_trader", "Theo dõi khớp tại vùng Entry Zone"),
            "created_at": advisory.get("created_at"),
        }
    ]
    return {"symbol": symbol, "plans": plans}

