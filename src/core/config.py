"""System settings managed via Pydantic Settings."""
import os
from pathlib import Path
from typing import List
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

def resolve_active_profile() -> str:
    """Detect whether active profile is 'dev' or 'pro' via OS env or root .env."""
    # 1. OS environment check
    env_os = os.getenv("ENVIRONMENT") or os.getenv("PROFILE") or os.getenv("MODE")
    if env_os:
        val = env_os.lower().strip()
        return "pro" if val in ("pro", "prod", "production", "product") else "dev"

    # 2. Root .env switcher check (falls back to .env.example)
    for p in (Path(".env"), Path(".env.example")):
        if p.exists():
            try:
                for line in p.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if "=" in line:
                        k, v = line.split("=", 1)
                        if k.strip().upper() in ("ENVIRONMENT", "PROFILE", "MODE"):
                            val = v.strip().strip("'\"").lower()
                            return "pro" if val in ("pro", "prod", "production", "product") else "dev"
            except Exception:
                pass
    return "dev"

_ACTIVE_PROFILE = resolve_active_profile()

class Settings(BaseSettings):
    """Central configuration schema for trading-warning platform."""
    model_config = SettingsConfigDict(
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def __init__(self, *args, **kwargs):
        if "_env_file" not in kwargs:
            active_prof = resolve_active_profile()
            kwargs["_env_file"] = (
                "env/.env.example",
                "env/.env.trade.setting.example",
                "env/.env.trade.setting",
                f"env/.env.{active_prof}.example",
                f"env/.env.{active_prof}",
                ".env.example",
                ".env",
            )
        super().__init__(*args, **kwargs)

    # Application Mode Profile: 'dev' or 'pro'
    environment: str = Field(default="dev")
    log_level: str = Field(default="INFO")
    log_dir: str = Field(default="logs")
    log_retention_days: int = Field(default=10)
    app_host: str = Field(default="0.0.0.0")
    app_port: int = Field(default=8888)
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
    database_url: str = Field(default="postgresql+asyncpg://postgres:postgres@localhost:5433/trading_warning")
    db_pool_size: int = Field(default=20)
    db_max_overflow: int = Field(default=10)
    redis_url: str = Field(default="redis://localhost:6381/0")

    # LLM & Key Rotation Pool
    gemini_api_keys: str = Field(default="")
    gemini_default_model: str = Field(default="gemini-3.8-flash")
    deepseek_api_key: str = Field(default="")
    vast_vllm_endpoint: str = Field(default="")

    # Telegram Bot
    telegram_bot_token: str = Field(default="")
    telegram_admin_chat_id: int | None = Field(default=None)
    telegram_kill_switch_secret: str = Field(default="ChangeThisSecretKillSwitch")

    # Official macro data sources (actual values of US releases). Keys live only in env files, never in the DB.
    bls_api_key: str = Field(default="")
    bea_api_key: str = Field(default="")
    # Market data feeds: SoSoValue (US spot ETF flows) and Etherscan V2 (exchange wallet flows)
    sosovalue_api_key: str = Field(default="")
    etherscan_api_key: str = Field(default="")

    # Cloudflare Domain & Tunnel
    cloudflare_domain: str = Field(default="")
    cloudflare_tunnel_token: str = Field(default="")

    @field_validator("telegram_admin_chat_id", mode="before")
    @classmethod
    def parse_chat_id(cls, v):
        if v is None or v == "":
            return None
        return int(v)

    # Risk Defaults
    max_daily_loss_pct: float = Field(default=2.0)
    max_drawdown_pct: float = Field(default=10.0)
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
