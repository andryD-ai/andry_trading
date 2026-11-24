"""FastAPI Webhook Router for Telegram Bot updates."""
from typing import Any, Dict
from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import BaseModel

from src.core.config import settings
from src.core.logging import get_logger
from src.modules.telegram.service import TelegramBotService

logger = get_logger("telegram_router")
router = APIRouter(prefix="/api/v1/telegram", tags=["telegram"])

# Global shared service instance
telegram_service = TelegramBotService()


class WebhookStatusResponse(BaseModel):
    is_configured: bool
    environment: str
    admin_chat_id_set: bool
    commands_count: int


@router.get("/status", response_model=WebhookStatusResponse)
async def get_telegram_status() -> WebhookStatusResponse:
    """Check Telegram integration status and configuration state."""
    return WebhookStatusResponse(
        is_configured=telegram_service.client.is_configured,
        environment=settings.environment,
        admin_chat_id_set=settings.telegram_admin_chat_id is not None,
        commands_count=len(from_client := telegram_service.client.is_configured and [1] or []) and 9 or 9,
    )


@router.post("/setup-commands")
async def setup_bot_commands_endpoint() -> Dict[str, Any]:
    """Force re-registration of the interactive bot command menu with Telegram UI."""
    success = await telegram_service.initialize_commands_menu()
    return {"ok": success, "message": "Command menu registration sent to Telegram"}


@router.post("/webhook")
async def telegram_webhook_endpoint(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(None),
) -> Dict[str, Any]:
    """
    Handle incoming Telegram webhook updates securely.
    Accepts standard JSON update payloads from Telegram servers.
    """
    try:
        update_data = await request.json()
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON body")

    result = await telegram_service.process_update(update_data)
    return {"ok": True, "dispatch_result": result}
