"""Core system exceptions for trading-warning."""

class TradingWarningException(Exception):
    """Base exception for all domain errors."""
    def __init__(self, message: str, code: str = "SYSTEM_ERROR"):
        self.message = message
        self.code = code
        super().__init__(self.message)

class RiskLimitException(TradingWarningException):
    """Raised when an order violates risk limits."""
    def __init__(self, reason: str):
        super().__init__(f"Order rejected by Risk Engine: {reason}", code="RISK_LIMIT_VIOLATION")

class AuthenticationException(TradingWarningException):
    """Raised on authentication or credential validation failure."""
    def __init__(self, detail: str = "Authentication failed"):
        super().__init__(detail, code="AUTHENTICATION_FAILED")

class PermissionDeniedException(TradingWarningException):
    """Raised when user role has insufficient privileges."""
    def __init__(self, detail: str = "Permission denied: admin privileges required"):
        super().__init__(detail, code="PERMISSION_DENIED")

class KeyRotationExhaustedException(TradingWarningException):
    """Raised when all LLM API keys in the pool are rate-limited or dead."""
    def __init__(self, provider: str = "Gemini"):
        super().__init__(f"All API keys in {provider} rotation pool are exhausted or in cooldown", code="LLM_POOL_EXHAUSTED")
