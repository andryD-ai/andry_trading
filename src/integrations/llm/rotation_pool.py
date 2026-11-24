"""API Key Rotation Pool with automatic failover."""
import time
from typing import List, Dict, Optional
from src.core.exceptions import KeyRotationExhaustedException
from src.core.logging import get_logger

logger = get_logger("key_rotation_pool")

class KeyState:
    def __init__(self, key: str):
        self.key = key
        self.is_healthy = True
        self.last_failure_time: float = 0.0
        self.failure_count: int = 0

class KeyRotationPool:
    """Manages round-robin rotation and cooldown for a list of API keys."""

    def __init__(self, keys: List[str], cooldown_seconds: float = 60.0):
        self._keys = [KeyState(k.strip()) for k in keys if k.strip()]
        self._current_index = 0
        self.cooldown_seconds = cooldown_seconds

    def add_keys(self, new_keys: List[str]) -> None:
        """Add new keys dynamically to the pool."""
        existing = {k.key for k in self._keys}
        for k in new_keys:
            clean = k.strip()
            if clean and clean not in existing:
                self._keys.append(KeyState(clean))

    def get_active_key(self) -> str:
        """Fetch the next healthy API key via round-robin."""
        if not self._keys:
            raise KeyRotationExhaustedException("No API keys configured in pool")

        now = time.time()
        # Refresh cooldown status
        for k in self._keys:
            if not k.is_healthy and (now - k.last_failure_time) > self.cooldown_seconds:
                k.is_healthy = True
                k.failure_count = 0
                logger.info("llm_key_restored_from_cooldown", key_masked=self._mask(k.key))

        total = len(self._keys)
        for _ in range(total):
            candidate = self._keys[self._current_index]
            self._current_index = (self._current_index + 1) % total
            if candidate.is_healthy:
                return candidate.key

        raise KeyRotationExhaustedException()

    def report_failure(self, failed_key: str, error_detail: str = "RateLimit/Error") -> Optional[str]:
        """Mark key as unhealthy and immediately return next available key."""
        now = time.time()
        for k in self._keys:
            if k.key == failed_key:
                k.is_healthy = False
                k.last_failure_time = now
                k.failure_count += 1
                logger.warning(
                    "llm_key_marked_unhealthy",
                    key_masked=self._mask(failed_key),
                    error=error_detail,
                    cooldown_s=self.cooldown_seconds
                )
                break
        try:
            return self.get_active_key()
        except KeyRotationExhaustedException:
            return None

    def stats(self) -> Dict[str, int]:
        """Return total and healthy keys counts."""
        total = len(self._keys)
        healthy = sum(1 for k in self._keys if k.is_healthy)
        return {"total_keys": total, "healthy_keys": healthy}

    @staticmethod
    def _mask(key: str) -> str:
        if len(key) <= 8:
            return "***"
        return f"{key[:4]}...{key[-4:]}"
