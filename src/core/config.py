"""System settings managed via Pydantic Settings."""
from typing import List
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    """Central configuration schema for trading-warning platform."""
    model_config = SettingsConfigDict(
        env_file=(
            "env/.env.pro",
            "env/.env",
            ".env",
            "env/.env.dev",
            "env/trade.setting.env",
            "trade.setting.env",
            "env/.env.development",
            "env/.env.example",
            ".env.example",
        ),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application Mode Profile: 'dev' or 'pro'
    environment: str = Field(default="dev")
    log_level: str = Field(default="INFO")
    app_host: str = Field(default="0.0.0.0")
    app_port: int = Field(default=8000)
    debug: bool = Field(default=False)

    @field_validator("environment", mode="before")
    @classmethod
    def normalize_environment(cls, v):
        if not v:
            return "dev"
        val = str(v).lower().strip()
        if val in ("dev", "development", "local"):
            return "dev"
        if val in ("pro", "prod", "production", "product"):
            return "pro"
        return val

    @field_validator("debug", mode="before")
    @classmethod
    def parse_debug(cls, v):
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            return v.lower() in ("true", "1", "yes", "debug", "on")
        return bool(v)

    # Security
    secret_key: str = Field(default="change-this-to-a-very-secure-random-secret-key-32-bytes-min")
    algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=1440)
    wallet_encryption_key: str = Field(default="0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef")

    # Database & Redis
    database_url: str = Field(default="postgresql+asyncpg://postgres:postgres@localhost:5432/trading_warning")
    db_pool_size: int = Field(default=20)
    db_max_overflow: int = Field(default=10)
    redis_url: str = Field(default="redis://localhost:6379/0")

    # LLM & Key Rotation Pool
    gemini_api_keys: str = Field(default="")
    gemini_default_model: str = Field(default="gemini-1.5-flash")
    deepseek_api_key: str = Field(default="")
    vast_vllm_endpoint: str = Field(default="")

    # Telegram Bot
    telegram_bot_token: str = Field(default="")
    telegram_admin_chat_id: int | None = Field(default=None)
    telegram_kill_switch_secret: str = Field(default="ChangeThisSecretKillSwitch")

    # Risk Defaults
    max_daily_loss_pct: float = Field(default=3.0)
    max_drawdown_pct: float = Field(default=7.0)
    max_weight_per_asset_pct: float = Field(default=15.0)
    max_allowed_spread_pct: float = Field(default=0.15)
    mandatory_stop_loss: bool = Field(default=True)

    # Meme Defaults
    meme_portfolio_total_cap: float = Field(default=500.0)
    meme_max_order_ticket_usd: float = Field(default=30.0)
    meme_capital_recovery_profit_pct: float = Field(default=80.0)
    meme_hard_stop_loss_pct: float = Field(default=25.0)
    meme_trailing_stop_moonbag_pct: float = Field(default=20.0)
    meme_max_slippage_pct: float = Field(default=5.0)

    # Exchange & Execution
    binance_use_testnet: bool = Field(default=True)

    @property
    def parsed_gemini_keys(self) -> List[str]:
        """Parse comma-separated keys into clean list."""
        if not self.gemini_api_keys:
            return []
        return [k.strip() for k in self.gemini_api_keys.split(",") if k.strip()]

settings = Settings()
