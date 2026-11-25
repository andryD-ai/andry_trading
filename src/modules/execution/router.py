"""REST API endpoints for Paper Trading Virtual NAV Portfolio and Execution."""
from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.session import get_db
from src.modules.execution.paper_simulator import PaperTradingSimulator

router = APIRouter(prefix="/api/v1/paper-trading", tags=["Paper Trading"])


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
