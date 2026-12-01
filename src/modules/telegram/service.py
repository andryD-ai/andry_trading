"""Telegram Bot background service for Webhook and Polling orchestration."""
import asyncio
from typing import Any, Dict, Optional
from src.core.config import settings
from src.core.logging import get_logger
from src.integrations.telegram.client import TelegramBotClient, BOT_COMMANDS_MENU
from src.integrations.telegram.handlers import TelegramCommandHandler

logger = get_logger("telegram_service")


class TelegramBotService:
    """Manages Telegram Bot lifecycle, webhook updates, and polling runner."""

    def __init__(self, client: Optional[TelegramBotClient] = None):
        self.client = client or TelegramBotClient()
        self.handler = TelegramCommandHandler(client=self.client)
        self._polling_task: Optional[asyncio.Task] = None
        self._is_running = False
        self._recent_broadcast_hashes: Dict[str, float] = {}
        self._error_alert_last_sent: Dict[str, float] = {}

    async def initialize_commands_menu(self) -> bool:
        """Register the official bot commands menu with Telegram UI."""
        if not self.client.is_configured:
            logger.info("telegram_bot_unconfigured_skipping_command_menu")
            return False

        try:
            success = await self.client.set_my_commands(BOT_COMMANDS_MENU)
            if success:
                logger.info("telegram_interactive_menu_initialized_successfully", commands=len(BOT_COMMANDS_MENU))
            return success
        except Exception as exc:
            logger.warning("telegram_menu_init_failed", error=str(exc))
            return False

    async def process_update(self, update: Dict[str, Any]) -> Dict[str, Any]:
        """Entry point for incoming Telegram updates (Webhook or Polling)."""
        # 1. Check for normal message
        if "message" in update:
            return await self.handler.handle_message(update["message"])

        # 2. Check for inline keyboard callback query
        elif "callback_query" in update:
            return await self.handler.handle_callback_query(update["callback_query"])

        # 3. Edited message fallback
        elif "edited_message" in update:
            return await self.handler.handle_message(update["edited_message"])

        return {"status": "unhandled_update_type"}

    async def start_polling(self, poll_interval: float = 1.0) -> None:
        """Run async long polling loop in background for local development."""
        if not self.client.is_configured:
            logger.info("telegram_polling_skipped_unconfigured")
            return

        self._is_running = True
        logger.info("telegram_polling_worker_started", interval=poll_interval)
        last_offset = None

        while self._is_running:
            try:
                updates = await self.client.get_updates(offset=last_offset, limit=50, timeout=3)
                for up in updates:
                    up_id = up.get("update_id")
                    if up_id is not None:
                        last_offset = up_id + 1
                    await self.process_update(up)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("telegram_polling_error", error=str(exc))
                await asyncio.sleep(2.0)
                continue

            await asyncio.sleep(poll_interval)

        logger.info("telegram_polling_worker_stopped")

    def stop_polling(self) -> None:
        """Signal the polling worker loop to stop."""
        self._is_running = False
        if self._polling_task and not self._polling_task.done():
            self._polling_task.cancel()

    async def broadcast_alert(
        self,
        text: str,
        reply_markup: Optional[Dict[str, Any]] = None,
        parse_mode: str = "HTML",
    ) -> bool:
        """Send an urgent investment warning or plan alert to the configured Telegram admin."""
        if not self.client.is_configured:
            logger.info("telegram_broadcast_skipped_bot_unconfigured")
            return False

        admin_chat_id = settings.telegram_admin_chat_id
        if not admin_chat_id:
            logger.info("telegram_broadcast_skipped_no_admin_chat_id")
            return False

        try:
            import hashlib
            import time
            msg_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
            now_ts = time.time()
            # Prevent duplicate identical broadcasts within a 5-minute window
            last_sent = self._recent_broadcast_hashes.get(msg_hash)
            if last_sent is not None and (now_ts - last_sent) < 300.0:
                logger.info("telegram_broadcast_dedup_skipped", msg_hash=msg_hash[:12])
                return False
            self._recent_broadcast_hashes[msg_hash] = now_ts
            # Prune old hashes
            if len(self._recent_broadcast_hashes) > 100:
                self._recent_broadcast_hashes = {
                    k: v for k, v in self._recent_broadcast_hashes.items() if (now_ts - v) < 600.0
                }

            res = await self.client.send_message(
                chat_id=admin_chat_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode=parse_mode,
            )
            logger.info("telegram_broadcast_sent_successfully", chat_id=admin_chat_id)
            return bool(res)
        except Exception as exc:
            logger.warning("telegram_broadcast_failed", error=str(exc))
            return False

    async def notify_system_error(
        self,
        source: str,
        error: str,
        symbol: Optional[str] = None,
        cooldown_seconds: int = 300,
    ) -> bool:
        """Send rate-limited system / API error alerts to Telegram Admin (never raises)."""
        import html
        import time

        key = f"{source}:{symbol or ''}"
        now_ts = time.time()
        last = self._error_alert_last_sent.get(key)
        if last is not None and (now_ts - last) < cooldown_seconds:
            return False
        self._error_alert_last_sent[key] = now_ts

        safe_src = html.escape(str(source or "SYSTEM"))
        safe_err = html.escape(str(error or "Unknown error")[:400])
        sym_line = f"\n• Coin: <b>{html.escape(symbol)}</b>" if symbol else ""
        msg = (
            f"🚨 <b>[CẢNH BÁO LỖI HỆ THỐNG / API]</b>\n"
            f"• Nguồn: <code>{safe_src}</code>"
            f"{sym_line}\n"
            f"• Chi tiết: <code>{safe_err}</code>"
        )
        try:
            return await self.broadcast_alert(msg)
        except Exception:
            return False
