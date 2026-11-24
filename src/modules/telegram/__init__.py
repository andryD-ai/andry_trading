"""Telegram service and router package."""
from src.modules.telegram.service import TelegramBotService
from src.modules.telegram.router import router as telegram_router

__all__ = ["TelegramBotService", "telegram_router"]
