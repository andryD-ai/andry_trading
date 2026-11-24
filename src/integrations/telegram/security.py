"""Security utilities and whitelist filters for Telegram Bot interface."""
from typing import Optional
from src.core.config import settings
from src.core.logging import get_logger

logger = get_logger("telegram_security")

class TelegramSecurity:
    """Validates incoming Telegram requests against admin whitelist and tokens."""

    @classmethod
    def is_authorized(cls, chat_id: int | str) -> bool:
        """
        Check if the incoming chat ID belongs to the configured Administrator.
        If TELEGRAM_ADMIN_CHAT_ID is not yet configured, allow and alert for bootstrap.
        """
        configured_admin = settings.telegram_admin_chat_id
        if configured_admin is None:
            # Bootstrap mode: Admin chat ID has not been set yet
            logger.info("telegram_bootstrap_access", incoming_chat_id=chat_id)
            return True

        is_valid = int(chat_id) == int(configured_admin)
        if not is_valid:
            logger.warning(
                "telegram_unauthorized_access_attempt",
                incoming_chat_id=chat_id,
                expected_admin=configured_admin,
            )
        return is_valid

    @classmethod
    def verify_kill_switch_token(cls, token: str) -> bool:
        """
        Verify the secret token required to execute the emergency kill-switch.
        """
        expected = settings.telegram_kill_switch_secret
        if not expected or not token:
            return False
        # Constant-time comparison to prevent timing attacks
        import secrets
        return secrets.compare_digest(token.strip(), expected.strip())
