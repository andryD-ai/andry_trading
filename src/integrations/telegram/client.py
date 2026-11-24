"""Async Telegram Bot API Client using HTTPX."""
from typing import Any, Dict, List, Optional
import httpx
from src.core.config import settings
from src.core.logging import get_logger

logger = get_logger("telegram_client")

# Interactive Bot Command Menu definitions for Telegram UI
BOT_COMMANDS_MENU: List[Dict[str, str]] = [
    {"command": "start", "description": "Khởi động bot & mở bảng điều khiển"},
    {"command": "menu", "description": "Hiển thị menu các lệnh hệ thống"},
    {"command": "help", "description": "Xem hướng dẫn sử dụng chi tiết"},
    {"command": "watch", "description": "Xem hoặc quản lý danh sách coin theo dõi (/watch add BTC/USDT)"},
    {"command": "analyze", "description": "Phân tích dự báo kịch bản kép tức thời (/analyze SOL/USDT)"},
    {"command": "status", "description": "Kiểm tra sức khoẻ hệ thống (DB, Redis, LLM, Uptime)"},
    {"command": "settings", "description": "Xem bảng tham số rủi ro & trade trong DB"},
    {"command": "set", "description": "Cập nhật nhanh tham số DB (/set MAX_DAILY_LOSS_PCT 2.5)"},
    {"command": "kill_switch", "description": "DỪNG KHẨN CẤP: Đóng băng toàn bộ lệnh (/kill_switch <TOKEN>)"},
]


class TelegramBotClient:
    """Lightweight asynchronous client for Telegram Bot API."""

    BASE_URL = "https://api.telegram.org/bot"

    def __init__(self, bot_token: Optional[str] = None, timeout_seconds: float = 12.0):
        self.bot_token = bot_token or settings.telegram_bot_token
        self.timeout = timeout_seconds
        self.api_url = f"{self.BASE_URL}{self.bot_token}" if self.bot_token else ""

    @property
    def is_configured(self) -> bool:
        """Check if bot token is non-empty and non-dummy."""
        if not self.bot_token:
            return False
        return not self.bot_token.startswith("123456789:") and "Replace" not in self.bot_token

    async def _post(self, endpoint: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Make an async POST request to Telegram API."""
        if not self.is_configured:
            logger.debug("telegram_api_call_mocked_unconfigured", endpoint=endpoint)
            return {"ok": True, "result": {"message_id": 999999, "mock": True}}

        url = f"{self.api_url}/{endpoint}"
        payload_timeout = float(payload.get("timeout", 0))
        # Ensure HTTP client read timeout is strictly longer than Telegram server long-polling hold
        http_timeout = httpx.Timeout(
            connect=10.0,
            read=max(self.timeout, payload_timeout + 15.0),
            write=10.0,
            pool=10.0,
        )
        async with httpx.AsyncClient(timeout=http_timeout) as client:
            try:
                response = await client.post(url, json=payload)
                data = response.json()
                if not data.get("ok"):
                    error_desc = data.get("description", "")
                    if endpoint == "getUpdates" and "Conflict" in error_desc:
                        logger.debug("telegram_get_updates_conflict_backing_off", error=error_desc)
                    else:
                        logger.warning("telegram_api_error", endpoint=endpoint, error=error_desc)
                return data
            except (httpx.ReadTimeout, httpx.TimeoutException):
                if endpoint == "getUpdates":
                    # Normal long polling timeout without new messages
                    return {"ok": True, "result": []}
                logger.warning("telegram_timeout", endpoint=endpoint)
                return {"ok": False, "description": "Request timed out"}
            except Exception as exc:
                logger.error("telegram_network_error", endpoint=endpoint, error=f"{type(exc).__name__}: {str(exc)}")
                return {"ok": False, "description": str(exc)}

    async def get_me(self) -> Dict[str, Any]:
        """Fetch bot identity and verify token."""
        if not self.is_configured:
            return {"ok": True, "result": {"id": 0, "is_bot": True, "username": "MockDevBot"}}
        url = f"{self.api_url}/getMe"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.get(url)
                return response.json()
            except Exception as exc:
                return {"ok": False, "description": str(exc)}

    async def set_my_commands(self, commands: Optional[List[Dict[str, str]]] = None) -> bool:
        """Register the interactive command menu with Telegram UI."""
        cmds = commands or BOT_COMMANDS_MENU
        res = await self._post("setMyCommands", {"commands": cmds})
        success = bool(res.get("ok"))
        if success:
            logger.info("telegram_commands_menu_registered", count=len(cmds))
        return success

    async def send_message(
        self,
        chat_id: int | str,
        text: str,
        parse_mode: str = "HTML",
        reply_markup: Optional[Dict[str, Any]] = None,
        disable_web_page_preview: bool = True,
    ) -> Dict[str, Any]:
        """Send formatted message with optional inline keyboard buttons."""
        payload: Dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": disable_web_page_preview,
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        return await self._post("sendMessage", payload)

    async def edit_message_text(
        self,
        chat_id: int | str,
        message_id: int,
        text: str,
        parse_mode: str = "HTML",
        reply_markup: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Edit existing message, useful when user taps Approve or Reject."""
        payload: Dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "parse_mode": parse_mode,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return await self._post("editMessageText", payload)

    async def answer_callback_query(
        self,
        callback_query_id: str,
        text: Optional[str] = None,
        show_alert: bool = False,
    ) -> Dict[str, Any]:
        """Acknowledge inline button press, showing optional popup notification."""
        payload: Dict[str, Any] = {"callback_query_id": callback_query_id, "show_alert": show_alert}
        if text:
            payload["text"] = text
        return await self._post("answerCallbackQuery", payload)

    async def get_updates(self, offset: Optional[int] = None, limit: int = 100, timeout: int = 5) -> List[Dict[str, Any]]:
        """Fetch pending updates via long polling."""
        if not self.is_configured:
            return []
        payload: Dict[str, Any] = {"limit": limit, "timeout": timeout}
        if offset is not None:
            payload["offset"] = offset
        res = await self._post("getUpdates", payload)
        return res.get("result", [])
