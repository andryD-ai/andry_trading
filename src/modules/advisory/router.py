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
