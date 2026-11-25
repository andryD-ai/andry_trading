"""REST API endpoints for Anti-Rug & Honeypot On-Chain Security Audits."""
from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.session import get_db
from src.modules.security.anti_rug import AntiRugSecurityService

router = APIRouter(prefix="/api/v1/security", tags=["Security & Anti-Rug"])


@router.get("/audit", response_model=Dict[str, Any])
async def audit_token_contract(
    symbol: str = Query(..., description="Token ticker symbol, e.g. BONK, PEPE, WIF"),
    contract: str = Query(..., description="Token mint contract address"),
    network: str = Query("solana", description="Blockchain network (solana, ethereum, bsc, base)"),
    force_refresh: bool = Query(False, description="Bypass 1-hour cache and query fresh on-chain data"),
    db: AsyncSession = Depends(get_db),
):
    """
    Run 5-lock Anti-Rug & Honeypot security audit:
    1. Mint Authority Revoked
    2. Freeze Authority Disabled (Anti-Honeypot)
    3. LP Burned / Locked % (>=80%)
    4. Buy/Sell Tax <= 1%
    5. Top 10 Holders Concentration <= 25%
    Returns Safety Score (0 - 100) and Safe/Dangerous status.
    """
    if not contract or len(contract.strip()) < 8:
        raise HTTPException(status_code=400, detail="Invalid contract address.")

    service = AntiRugSecurityService(db)
    result = await service.audit_token(
        symbol=symbol.strip().upper(),
        contract_address=contract.strip(),
        network=network.strip().lower(),
        force_refresh=force_refresh,
    )
    return result
