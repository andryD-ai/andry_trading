"""Admin-only API Router for managing real exchange connections (STABLE_MARGIN & MEME accounts)."""
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.models import ExchangeAccount, User
from src.database.session import get_db
from src.modules.auth.dependencies import require_admin
from src.modules.exchange_accounts.connector import test_exchange_connection
from src.modules.exchange_accounts.crypto import decrypt_secret, encrypt_secret, mask_api_key

router = APIRouter(prefix="/api/v1/admin/exchange-accounts", tags=["Admin Exchange Accounts"])


class UpsertExchangeAccountRequest(BaseModel):
    account_group: str = Field(..., description="STABLE_MARGIN or MEME")
    exchange_name: str = Field(..., description="BINANCE | BYBIT | OKX | GATE")
    label: str = Field("Primary Account", max_length=128)
    api_key: str = Field(..., min_length=6)
    api_secret: str = Field(..., min_length=6)
    passphrase: Optional[str] = Field(None)
    is_testnet: bool = Field(True)


def _serialize_account(acc: ExchangeAccount) -> Dict[str, Any]:
    try:
        plain_key = decrypt_secret(acc.api_key_encrypted)
    except Exception:
        plain_key = ""
    caps = {}
    if acc.capabilities_json:
        try:
            caps = json.loads(acc.capabilities_json)
        except Exception:
            caps = {}
    bal = {}
    if acc.last_balance_json:
        try:
            bal = json.loads(acc.last_balance_json)
        except Exception:
            bal = {}
    return {
        "id": acc.id,
        "account_group": acc.account_group,
        "exchange_name": acc.exchange_name,
        "label": acc.label,
        "api_key_masked": mask_api_key(plain_key),
        "is_testnet": acc.is_testnet,
        "is_live_execution_enabled": acc.is_live_execution_enabled,
        "last_connection_status": acc.last_connection_status,
        "last_error": acc.last_error,
        "last_tested_at": acc.last_tested_at.isoformat() if acc.last_tested_at else None,
        "capabilities": caps,
        "balance_snapshot": bal,
    }


@router.get("")
async def list_exchange_accounts(
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
) -> Dict[str, Any]:
    """List configured real exchange accounts (STABLE_MARGIN and MEME). Admin only."""
    rows = (await db.execute(select(ExchangeAccount).order_by(ExchangeAccount.id))).scalars().all()
    accounts = [_serialize_account(r) for r in rows]
    return {"accounts": accounts, "admin": admin.username}


@router.post("")
async def upsert_exchange_account(
    payload: UpsertExchangeAccountRequest,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
) -> Dict[str, Any]:
    """Create or update an encrypted exchange account for STABLE_MARGIN or MEME. Admin only."""
    grp = payload.account_group.strip().upper()
    if grp not in ("STABLE_MARGIN", "MEME"):
        raise HTTPException(status_code=400, detail="account_group phải là STABLE_MARGIN hoặc MEME")
    ex = payload.exchange_name.strip().upper()
    if ex not in ("BINANCE", "BYBIT", "OKX", "GATE"):
        raise HTTPException(status_code=400, detail="Sàn hỗ trợ: BINANCE, BYBIT, OKX, GATE")

    existing = (
        await db.execute(select(ExchangeAccount).where(ExchangeAccount.account_group == grp))
    ).scalars().first()

    enc_key = encrypt_secret(payload.api_key.strip())
    enc_secret = encrypt_secret(payload.api_secret.strip())
    enc_pass = encrypt_secret(payload.passphrase.strip()) if payload.passphrase else None

    if existing:
        existing.exchange_name = ex
        existing.label = payload.label.strip() or existing.label
        existing.api_key_encrypted = enc_key
        existing.api_secret_encrypted = enc_secret
        existing.passphrase_encrypted = enc_pass
        existing.is_testnet = payload.is_testnet
        existing.last_connection_status = "UNVERIFIED"
        existing.last_error = None
        acc = existing
    else:
        acc = ExchangeAccount(
            account_group=grp,
            exchange_name=ex,
            label=payload.label.strip() or ("Margin & Spot Stablecoin" if grp == "STABLE_MARGIN" else "Memecoin"),
            api_key_encrypted=enc_key,
            api_secret_encrypted=enc_secret,
            passphrase_encrypted=enc_pass,
            is_testnet=payload.is_testnet,
            is_live_execution_enabled=False,
            last_connection_status="UNVERIFIED",
        )
        db.add(acc)

    await db.commit()
    await db.refresh(acc)
    return {
        "status": "success",
        "message": f"Đã lưu và mã hóa thông tin kết nối {ex} cho tài khoản {grp}!",
        "account": _serialize_account(acc),
    }


@router.post("/{account_id}/test")
async def test_exchange_account_endpoint(
    account_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
) -> Dict[str, Any]:
    """Test live API connectivity, fetch balances, and check order/SL-TP/withdraw permissions. Admin only."""
    acc = (await db.execute(select(ExchangeAccount).where(ExchangeAccount.id == account_id))).scalars().first()
    if not acc:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản sàn")

    api_key = decrypt_secret(acc.api_key_encrypted)
    api_secret = decrypt_secret(acc.api_secret_encrypted)
    passphrase = decrypt_secret(acc.passphrase_encrypted) if acc.passphrase_encrypted else None

    result = await test_exchange_connection(
        exchange_name=acc.exchange_name,
        api_key=api_key,
        api_secret=api_secret,
        passphrase=passphrase,
        is_testnet=acc.is_testnet,
    )

    acc.last_tested_at = datetime.now(timezone.utc)
    acc.capabilities_json = json.dumps(result.get("capabilities", {}))
    if result.get("connected"):
        acc.last_connection_status = "CONNECTED"
        acc.last_error = None
        acc.last_balance_json = json.dumps({
            "total_equity_usd": result.get("total_equity_usd", 0.0),
            "balances": result.get("balances", []),
        })
    else:
        acc.last_connection_status = "ERROR"
        acc.last_error = result.get("error")

    await db.commit()
    await db.refresh(acc)
    return {
        "status": "success" if result.get("connected") else "error",
        "test_result": result,
        "account": _serialize_account(acc),
    }


@router.post("/{account_id}/toggle-live")
async def toggle_live_execution(
    account_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
) -> Dict[str, Any]:
    """Toggle live order execution on/off (Read-Only vs Live Trading). Admin only."""
    acc = (await db.execute(select(ExchangeAccount).where(ExchangeAccount.id == account_id))).scalars().first()
    if not acc:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản sàn")

    acc.is_live_execution_enabled = not acc.is_live_execution_enabled
    await db.commit()
    await db.refresh(acc)
    return {
        "status": "success",
        "is_live_execution_enabled": acc.is_live_execution_enabled,
        "account": _serialize_account(acc),
    }


@router.delete("/{account_id}")
async def delete_exchange_account(
    account_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
) -> Dict[str, Any]:
    """Remove an exchange account connection and its encrypted credentials. Admin only."""
    acc = (await db.execute(select(ExchangeAccount).where(ExchangeAccount.id == account_id))).scalars().first()
    if not acc:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản sàn")
    await db.delete(acc)
    await db.commit()
    return {"status": "success", "message": "Đã gỡ kết nối và xoá API Key khỏi hệ thống."}
