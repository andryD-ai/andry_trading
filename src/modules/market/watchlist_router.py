"""FastAPI Router for Watchlist management and real-time Meme coin pricing (OKX, DexScreener, Binance)."""
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.session import get_db
from src.modules.market.watchlist_service import WatchlistService
from src.modules.market.meme_price_aggregator import MemePriceAggregator

router = APIRouter(prefix="/api/v1/watchlist", tags=["Watchlist & Meme Pricing"])


class WatchlistAddPayload(BaseModel):
    query: str = Field(..., example="WIF", description="Token symbol (WIF, DOGE, PEPE) or Contract Address (Solana Base58 / EVM 0x)")


@router.get("")
async def get_watchlist(
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Retrieve full watchlist with real-time prices aggregated from OKX, DexScreener, and Binance."""
    service = WatchlistService(session=db)
    items = await service.list_watchlist()
    return {"items": items, "total": len(items)}


@router.post("/add")
async def add_to_watchlist(
    payload: WatchlistAddPayload,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Add any meme coin (via Contract Address or symbol) to watchlist with live pricing."""
    if not payload.query or not payload.query.strip():
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp mã token hoặc địa chỉ hợp đồng (CA)")
    service = WatchlistService(session=db)
    result = await service.add_item(payload.query)
    return result


@router.delete("/{symbol_or_ca}")
async def remove_from_watchlist(
    symbol_or_ca: str,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Remove a coin or meme token from watchlist."""
    service = WatchlistService(session=db)
    deleted = await service.remove_item(symbol_or_ca)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy token {symbol_or_ca} trong danh sách theo dõi")
    return {"message": f"Đã xóa thành công {symbol_or_ca} khỏi danh sách theo dõi", "deleted": True}


@router.get("/quote")
async def get_token_quote(
    query: str = Query(..., description="Symbol (e.g. WIF, PEPE, DOGE) or Contract Address"),
) -> Dict[str, Any]:
    """Look up real-time quote across OKX Spot, DexScreener, and Binance before adding."""
    aggregator = MemePriceAggregator()
    quote = await aggregator.fetch_token_quote(query)
    if not quote:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dữ liệu giá cho {query}")
    return {"quote": quote}
