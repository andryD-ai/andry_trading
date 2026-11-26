"""Service for managing trade and risk parameters stored dynamically in the Database."""
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.logging import get_logger
from src.database.models import TradeSetting

logger = get_logger("trade_settings")

# Canonical default trade parameters as specified by user & system specs
DEFAULT_TRADE_SETTINGS: List[Dict[str, Any]] = [
    # Global Pre-Trade Risk Defaults
    {
        "key": "MAX_DAILY_LOSS_PCT",
        "value": "3.00",
        "data_type": "float",
        "category": "risk",
        "description": "Maximum allowed portfolio loss per rolling 24 hours (%)",
    },
    {
        "key": "MAX_DRAWDOWN_PCT",
        "value": "7.00",
        "data_type": "float",
        "category": "risk",
        "description": "Maximum cumulative drawdown threshold before hard stop (%)",
    },
    {
        "key": "MAX_WEIGHT_PER_ASSET_PCT",
        "value": "15.00",
        "data_type": "float",
        "category": "risk",
        "description": "Maximum position sizing weight allocated to any single asset (%)",
    },
    {
        "key": "MAX_ALLOWED_SPREAD_PCT",
        "value": "0.15",
        "data_type": "float",
        "category": "risk",
        "description": "Maximum bid-ask spread permitted before order rejection (%)",
    },
    {
        "key": "MANDATORY_STOP_LOSS",
        "value": "true",
        "data_type": "bool",
        "category": "risk",
        "description": "Enforce mandatory stop-loss on all trade entries",
    },
    {
        "key": "CIRCUIT_BREAKER_MAX_CONSECUTIVE_SL",
        "value": "3",
        "data_type": "int",
        "category": "risk",
        "description": "Maximum consecutive stoploss hits before activating defensive pause",
    },
    {
        "key": "CIRCUIT_BREAKER_MAX_DAILY_SL_COUNT",
        "value": "5",
        "data_type": "int",
        "category": "risk",
        "description": "Maximum total stoploss hits in rolling 24 hours before pausing new trades",
    },
    {
        "key": "CIRCUIT_BREAKER_MIN_WINRATE_PCT",
        "value": "30.00",
        "data_type": "float",
        "category": "risk",
        "description": "Minimum winrate threshold across recent 10 trades before throttling (%)",
    },
    {
        "key": "CIRCUIT_BREAKER_COOLDOWN_HOURS",
        "value": "4.00",
        "data_type": "float",
        "category": "risk",
        "description": "Duration to freeze new trade entries when circuit breaker is tripped (hours)",
    },

    # Meme Coin Fund Defaults (Isolated)
    {
        "key": "MEME_PORTFOLIO_TOTAL_CAP",
        "value": "500.00",
        "data_type": "float",
        "category": "meme",
        "description": "Isolated balance ceiling for high-risk meme tokens (USD)",
    },
    {
        "key": "MEME_MAX_ORDER_TICKET_USD",
        "value": "30.00",
        "data_type": "float",
        "category": "meme",
        "description": "Hard dollar cap per individual meme coin entry order",
    },
    {
        "key": "MEME_CAPITAL_RECOVERY_PROFIT_PCT",
        "value": "80.00",
        "data_type": "float",
        "category": "meme",
        "description": "Profit threshold to trigger initial capital withdrawal (%)",
    },
    {
        "key": "MEME_HARD_STOP_LOSS_PCT",
        "value": "25.00",
        "data_type": "float",
        "category": "meme",
        "description": "Maximum loss percentage before liquidation on meme coins (%)",
    },
    {
        "key": "MEME_TRAILING_STOP_MOONBAG_PCT",
        "value": "20.00",
        "data_type": "float",
        "category": "meme",
        "description": "Trailing stop percentage applied to remaining moonbag tokens (%)",
    },
    {
        "key": "MEME_MAX_SLIPPAGE_PCT",
        "value": "5.00",
        "data_type": "float",
        "category": "meme",
        "description": "Maximum slippage tolerance for DEX/on-chain meme swaps (%)",
    },

    # Execution & Exchange Defaults
    {
        "key": "BINANCE_USE_TESTNET",
        "value": "true",
        "data_type": "bool",
        "category": "execution",
        "description": "Target Binance Testnet instead of mainnet live orderbook",
    },
    {
        "key": "DEFAULT_EXECUTION_MODE",
        "value": "DRY_RUN",
        "data_type": "str",
        "category": "execution",
        "description": "Execution safety mode: DRY_RUN, CANARY, or FULL_LIVE",
    },
    {
        "key": "TRADING_CAPITAL_USD",
        "value": "10000.00",
        "data_type": "float",
        "category": "execution",
        "description": "Total configured investment capital (USD = Memecoin + Stablecoin + Margin)",
    },
    {
        "key": "CAPITAL_MEMECOIN_USD",
        "value": "500.00",
        "data_type": "float",
        "category": "execution",
        "description": "Dedicated capital for Memecoin bucket (USD)",
    },
    {
        "key": "CAPITAL_STABLECOIN_USD",
        "value": "6500.00",
        "data_type": "float",
        "category": "execution",
        "description": "Dedicated capital for Spot Stablecoin (Mainstream/Large Caps) bucket (USD)",
    },
    {
        "key": "CAPITAL_MARGIN_USD",
        "value": "3000.00",
        "data_type": "float",
        "category": "execution",
        "description": "Dedicated capital for Margin x1 bucket (USD)",
    },
    {
        "key": "CAPITAL_STRATEGY",
        "value": "BALANCED",
        "data_type": "str",
        "category": "execution",
        "description": "Capital allocation strategy: CONSERVATIVE, BALANCED, AGGRESSIVE, or CUSTOM",
    },
    {
        "key": "TRADING_MODE",
        "value": "HYBRID_BOTH",
        "data_type": "str",
        "category": "execution",
        "description": "Trading mode: SPOT_STABLECOIN, MARGIN_1X, or HYBRID_BOTH",
    },
    {
        "key": "ALLOW_SHORT",
        "value": "true",
        "data_type": "bool",
        "category": "execution",
        "description": "Allow Short positions (requires MARGIN_1X or HYBRID_BOTH)",
    },
    {
        "key": "LLM_DAILY_ALLOCATION_ENABLED",
        "value": "true",
        "data_type": "bool",
        "category": "execution",
        "description": "Allow LLM to dynamically adjust daily bucket weights (Bullish/Bearish/Altcoin)",
    },
    {
        "key": "DAILY_LLM_MARKET_REGIME",
        "value": "BALANCED",
        "data_type": "str",
        "category": "execution",
        "description": "Daily market regime selected by LLM (BULLISH, BEARISH, ALTCOIN_SEASON, VOLATILE, BALANCED)",
    },

    # Capital-Agnostic Risk Budget & Adaptive Position Limits
    {
        "key": "RESERVE_CAPITAL_PCT",
        "value": "35.00",
        "data_type": "float",
        "category": "risk",
        "description": "Untouchable cash reserve percentage (recommended 25-50%) never deployed into trades",
    },
    {
        "key": "MAX_PORTFOLIO_SL_RISK_PCT",
        "value": "10.00",
        "data_type": "float",
        "category": "risk",
        "description": "Max worst-case portfolio loss (%) if all unhedged open positions hit Stop Loss simultaneously",
    },
    {
        "key": "MAX_SINGLE_TRADE_SL_RISK_PCT",
        "value": "1.50",
        "data_type": "float",
        "category": "risk",
        "description": "Max worst-case Stop Loss risk per single trade (% of total capital)",
    },
    {
        "key": "BASE_ORDER_SIZE_PCT_OF_INVESTABLE",
        "value": "10.00",
        "data_type": "float",
        "category": "risk",
        "description": "Equal-weight order size as % of investable bucket capital (conservatively scaled for large accounts)",
    },
    {
        "key": "MAX_OPEN_POSITIONS_NORMAL",
        "value": "10",
        "data_type": "int",
        "category": "risk",
        "description": "Max concurrent open positions in normal market conditions",
    },
    {
        "key": "MAX_OPEN_EXTRA_ELITE",
        "value": "2",
        "data_type": "int",
        "category": "risk",
        "description": "Extra slots unlocked for elite setups beating active average (normal market only)",
    },
    {
        "key": "MAX_OPEN_POSITIONS_NEWS_DAY",
        "value": "4",
        "data_type": "int",
        "category": "risk",
        "description": "Strict max concurrent open positions on high-impact news days or high volatility",
    },
    {
        "key": "MAX_SAME_DIRECTION_RATIO",
        "value": "0.70",
        "data_type": "float",
        "category": "risk",
        "description": "Max ratio of open positions allowed in the same direction (anti-correlation cap)",
    },
    {
        "key": "ELITE_OVERRIDE_MIN_SCORE",
        "value": "78.00",
        "data_type": "float",
        "category": "risk",
        "description": "Minimum setup safety score (0-100) to unlock elite extra slots",
    },
    {
        "key": "ELITE_OVERRIDE_SCORE_DELTA",
        "value": "12.00",
        "data_type": "float",
        "category": "risk",
        "description": "Minimum score advantage over active positions average to unlock elite extra slots",
    },
    {
        "key": "HIGH_VOLATILITY_1H_PCT",
        "value": "1.80",
        "data_type": "float",
        "category": "risk",
        "description": "BTC 1h volatility threshold (%) to trigger defensive slot tightening",
    },
    {
        "key": "NEWS_DAY_MIN_SAFETY_SCORE",
        "value": "72.00",
        "data_type": "float",
        "category": "risk",
        "description": "Minimum safety score required to enter new trades on news days or high volatility",
    },
    {
        "key": "CONSECUTIVE_LOSS_THROTTLE_COUNT",
        "value": "2",
        "data_type": "int",
        "category": "risk",
        "description": "Consecutive SL hits before halving new order size (50%) until next win",
    },

    # Advisory & Signal Trigger Defaults
    {
        "key": "ADVISORY_MIN_RR_RATIO",
        "value": "1.50",
        "data_type": "float",
        "category": "advisory",
        "description": "Minimum Reward-to-Risk ratio required to recommend a bullish setup",
    },
    {
        "key": "ADVISORY_ATR_MULTIPLIER",
        "value": "2.00",
        "data_type": "float",
        "category": "advisory",
        "description": "ATR multiplier used for baseline volatility stop-loss calculation",
    },
    {
        "key": "ADVISORY_RSI_OVERSOLD",
        "value": "30.00",
        "data_type": "float",
        "category": "advisory",
        "description": "RSI threshold below which market is considered oversold",
    },
    {
        "key": "ADVISORY_RSI_OVERBOUGHT",
        "value": "70.00",
        "data_type": "float",
        "category": "advisory",
        "description": "RSI threshold above which market is considered overbought",
    },
    {
        "key": "ADVISORY_VOLUME_SPIKE_THRESHOLD",
        "value": "1.80",
        "data_type": "float",
        "category": "advisory",
        "description": "Volume ratio over 20-period moving average to trigger volume spike alert",
    },
]


class TradeSettingService:
    """Manages reading, caching, updating, and exporting DB-backed trade parameters."""

    RUNTIME_ENV_PATH = Path("env/.env.trade.setting")
    EXAMPLE_ENV_PATH = Path("env/.env.trade.setting.example")

    # In-memory Hot-Reload Cache
    _cache: Dict[str, Any] = {}
    _cache_metadata: Dict[str, Dict[str, Any]] = {}
    _is_cache_loaded: bool = False

    @classmethod
    def cast_value(cls, val_str: str, data_type: str) -> Any:
        """Parse raw string value into python typed object."""
        dt = data_type.lower()
        if dt in ("float", "decimal"):
            return float(val_str)
        if dt == "int":
            return int(val_str)
        if dt in ("bool", "boolean"):
            return val_str.lower() in ("true", "1", "yes", "on")
        return str(val_str)

    @classmethod
    def infer_data_type(cls, val_str: str) -> str:
        """Infer type string from literal."""
        val = val_str.strip().lower()
        if val in ("true", "false"):
            return "bool"
        try:
            int(val_str)
            return "int"
        except ValueError:
            pass
        try:
            float(val_str)
            return "float"
        except ValueError:
            pass
        return "str"

    @classmethod
    async def load_cache(cls, session: AsyncSession) -> Dict[str, Any]:
        """Preload all settings from DB into in-memory hot-reload cache."""
        stmt = select(TradeSetting)
        result = await session.execute(stmt)
        rows = result.scalars().all()

        existing_keys = {r.key for r in rows}
        default_keys = {item["key"] for item in DEFAULT_TRADE_SETTINGS}
        if not rows or not default_keys.issubset(existing_keys):
            await cls.seed_default_settings(session, auto_dump_runtime=False, force_reload=False)
            stmt = select(TradeSetting)
            result = await session.execute(stmt)
            rows = result.scalars().all()

        cls._cache.clear()
        cls._cache_metadata.clear()
        for r in rows:
            typed_val = cls.cast_value(r.value, r.data_type)
            cls._cache[r.key] = typed_val
            cls._cache_metadata[r.key] = {
                "key": r.key,
                "value": r.value,
                "typed_value": typed_val,
                "data_type": r.data_type,
                "category": r.category,
                "description": r.description or "",
            }

        cls._is_cache_loaded = True
        logger.info("trade_settings_hot_cache_loaded", count=len(cls._cache))
        return cls._cache

    @classmethod
    def get_cached(cls, key: str, default: Any = None) -> Any:
        """Fetch parameter value with zero-latency O(1) from in-memory cache."""
        return cls._cache.get(key, default)

    @classmethod
    def get_cached_float(cls, key: str, default: float = 0.0) -> float:
        """Type-safe float retrieval from in-memory hot-cache."""
        val = cls._cache.get(key)
        if val is None:
            return default
        try:
            return float(val)
        except (ValueError, TypeError):
            return default

    @classmethod
    def get_cached_bool(cls, key: str, default: bool = False) -> bool:
        """Type-safe boolean retrieval from in-memory hot-cache."""
        val = cls._cache.get(key)
        if val is None:
            return default
        if isinstance(val, bool):
            return val
        return str(val).lower() in ("true", "1", "yes", "on")

    @classmethod
    def get_cached_str(cls, key: str, default: str = "") -> str:
        """Type-safe string retrieval from in-memory hot-cache."""
        val = cls._cache.get(key)
        if val is None:
            return default
        return str(val)

    @classmethod
    def get_cached_int(cls, key: str, default: int = 0) -> int:
        """Type-safe integer retrieval from in-memory hot-cache."""
        val = cls._cache.get(key)
        if val is None:
            return default
        try:
            return int(val)
        except (ValueError, TypeError):
            return default

    @classmethod
    def load_settings_from_example_file(cls, example_path: Optional[Path] = None) -> List[Dict[str, Any]]:
        """Parse .env.trade.setting.example into structured setting definitions."""
        target = example_path or cls.EXAMPLE_ENV_PATH
        canonical_map = {item["key"]: item for item in DEFAULT_TRADE_SETTINGS}
        if not target.exists():
            return DEFAULT_TRADE_SETTINGS

        items: List[Dict[str, Any]] = []
        current_category = "general"
        current_description: Optional[str] = None

        for line in target.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue

            # Header / category detection
            if line.startswith("#"):
                comment = line.lstrip("#").strip()
                if "risk defaults" in comment.lower() or "pre-trade risk" in comment.lower():
                    current_category = "risk"
                elif "meme coin" in comment.lower() or "meme fund" in comment.lower():
                    current_category = "meme"
                elif "execution" in comment.lower() or "exchange" in comment.lower():
                    current_category = "execution"
                elif "advisory" in comment.lower() or "signal trigger" in comment.lower():
                    current_category = "advisory"
                elif not comment.startswith("="):
                    current_description = comment
                continue

            if "=" in line:
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip()
                
                # Deterministic category assignment
                cat = current_category
                if k in canonical_map:
                    cat = canonical_map[k]["category"]
                elif k.startswith("MEME_"):
                    cat = "meme"
                elif k.startswith("ADVISORY_"):
                    cat = "advisory"
                elif k.startswith("BINANCE_") or "EXECUTION" in k:
                    cat = "execution"
                elif k.startswith("MAX_") or "STOP_LOSS" in k:
                    cat = "risk"

                desc = current_description or (canonical_map.get(k, {}).get("description"))

                items.append({
                    "key": k,
                    "value": v,
                    "data_type": cls.infer_data_type(v),
                    "category": cat,
                    "description": desc,
                })
                current_description = None

        return items or DEFAULT_TRADE_SETTINGS

    @classmethod
    async def seed_default_settings(
        cls,
        session: AsyncSession,
        example_path: Optional[Path] = None,
        auto_dump_runtime: bool = True,
        force_reload: bool = False,
    ) -> int:
        """
        Seed trade settings on first run when DB has no data.
        If force_reload=True, resets all existing parameters to blueprint defaults.
        Reads from .env.trade.setting.example and seeds into database.
        Optionally dumps out to runtime env/.env.trade.setting.
        """
        stmt = select(TradeSetting)
        result = await session.execute(stmt)
        existing = {row.key: row for row in result.scalars().all()}

        seed_source = cls.load_settings_from_example_file(example_path)

        inserted_or_updated = 0
        for item in seed_source:
            k = item["key"]
            if k in existing:
                if force_reload:
                    row = existing[k]
                    row.value = item["value"]
                    row.data_type = item["data_type"]
                    row.category = item["category"]
                    row.description = item.get("description")
                    inserted_or_updated += 1
            else:
                new_setting = TradeSetting(
                    key=k,
                    value=item["value"],
                    data_type=item["data_type"],
                    category=item["category"],
                    description=item.get("description"),
                )
                session.add(new_setting)
                inserted_or_updated += 1

        if inserted_or_updated > 0:
            await session.commit()
            logger.info("seeded_trade_settings_from_example", count=inserted_or_updated, forced=force_reload)
            if auto_dump_runtime:
                await cls.dump_to_env_file(session, cls.RUNTIME_ENV_PATH)

        # Always reload in-memory cache
        await cls.load_cache(session)
        return inserted_or_updated

    @classmethod
    async def get_all_settings(cls, session: AsyncSession) -> Dict[str, Any]:
        """Fetch all trade settings directly from DB. If empty, seeds from example file first."""
        stmt = select(TradeSetting)
        result = await session.execute(stmt)
        rows = result.scalars().all()

        if not rows:
            # First cold start: Table is empty, seed from example file and create runtime env
            await cls.seed_default_settings(session)
            stmt = select(TradeSetting)
            result = await session.execute(stmt)
            rows = result.scalars().all()

        settings_dict: Dict[str, Any] = {}
        for r in rows:
            settings_dict[r.key] = cls.cast_value(r.value, r.data_type)
        return settings_dict

    @classmethod
    async def get_setting(cls, session: AsyncSession, key: str, default: Any = None) -> Any:
        """Retrieve a single typed setting directly from the database."""
        stmt = select(TradeSetting).where(TradeSetting.key == key)
        result = await session.execute(stmt)
        row = result.scalar_one_or_none()
        if row is None:
            # Check if seeding needed
            stmt_count = select(TradeSetting).limit(1)
            any_row = (await session.execute(stmt_count)).scalar_one_or_none()
            if any_row is None:
                await cls.seed_default_settings(session)
                row = (await session.execute(stmt)).scalar_one_or_none()

        if row is None:
            return default
        return cls.cast_value(row.value, row.data_type)

    @classmethod
    async def set_setting(
        cls,
        session: AsyncSession,
        key: str,
        value: Any,
        data_type: Optional[str] = None,
        category: Optional[str] = None,
        description: Optional[str] = None,
        auto_dump_runtime: bool = True,
    ) -> TradeSetting:
        """
        Insert or update a trade setting in DB, and automatically sync
        the change to the runtime ./env/.env.trade.setting file.
        """
        stmt = select(TradeSetting).where(TradeSetting.key == key)
        result = await session.execute(stmt)
        row = result.scalar_one_or_none()

        val_str = str(value)
        if isinstance(value, bool):
            val_str = "true" if value else "false"

        if row:
            row.value = val_str
            if description:
                row.description = description
            if category:
                row.category = category
            if data_type:
                row.data_type = data_type
        else:
            dt = data_type or ("bool" if isinstance(value, bool) else "float" if isinstance(value, float) else "str")
            cat = category or "general"
            row = TradeSetting(
                key=key,
                value=val_str,
                data_type=dt,
                category=cat,
                description=description,
            )
            session.add(row)

        await session.commit()
        await session.refresh(row)
        
        # Hot-Reload: immediately update in-memory cache
        typed_val = cls.cast_value(val_str, row.data_type)
        cls._cache[key] = typed_val
        cls._cache_metadata[key] = {
            "key": key,
            "value": val_str,
            "typed_value": typed_val,
            "data_type": row.data_type,
            "category": row.category,
            "description": row.description or "",
        }
        logger.info("trade_setting_updated_and_hot_reloaded", key=key, value=val_str, typed=typed_val)

        if auto_dump_runtime:
            await cls.dump_to_env_file(session, cls.RUNTIME_ENV_PATH)

        return row

    @classmethod
    async def get_structured_settings(cls, session: AsyncSession) -> Dict[str, List[Dict[str, Any]]]:
        """Fetch all trade settings grouped by category with complete schema metadata."""
        if not cls._is_cache_loaded or not cls._cache:
            await cls.load_cache(session)

        categories: Dict[str, List[Dict[str, Any]]] = {
            "risk": [],
            "meme": [],
            "execution": [],
            "advisory": [],
            "general": [],
        }
        for k in sorted(cls._cache_metadata.keys()):
            item = cls._cache_metadata[k]
            cat = (item.get("category") or "general").lower()
            categories.setdefault(cat, []).append(item)

        return categories

    get_all_as_dict = get_all_settings
    seed_from_example_if_empty = seed_default_settings

    @classmethod
    async def dump_to_env_file(cls, session: AsyncSession, target_path: str | Path) -> Path:
        """
        Dump all current trade parameters from DB into a formatted .env file.
        Organizes parameters by category with helpful comments.
        """
        stmt = select(TradeSetting).order_by(TradeSetting.category, TradeSetting.key)
        result = await session.execute(stmt)
        rows = result.scalars().all()

        if not rows:
            await cls.seed_default_settings(session)
            stmt = select(TradeSetting).order_by(TradeSetting.category, TradeSetting.key)
            result = await session.execute(stmt)
            rows = result.scalars().all()

        target = Path(target_path)
        target.parent.mkdir(parents=True, exist_ok=True)

        # Categorize
        categorized: Dict[str, List[TradeSetting]] = {}
        for r in rows:
            cat = r.category.lower()
            categorized.setdefault(cat, []).append(r)

        category_titles = {
            "risk": "Global Pre-Trade Risk Defaults",
            "meme": "Meme Coin Fund Defaults (Isolated)",
            "execution": "Exchange & Trade Execution Defaults",
            "advisory": "Advisory & Signal Trigger Defaults",
            "general": "General System & Trade Settings",
        }

        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        lines = [
            "# ==============================================================================",
            "# Trade & Risk Parameter Configuration (Dumped from Database)",
            f"# Last Synced / Dumped: {now_utc}",
            "# Edit directly in DB or reload via TradeSettingService.load_from_env_file()",
            "# ==============================================================================",
            "",
        ]

        ordered_categories = ["risk", "meme", "execution", "advisory"]
        for cat in list(categorized.keys()):
            if cat not in ordered_categories:
                ordered_categories.append(cat)

        for cat in ordered_categories:
            items = categorized.get(cat, [])
            if not items:
                continue

            title = category_titles.get(cat, f"{cat.capitalize()} Settings")
            lines.append(f"# {title}")
            for item in sorted(items, key=lambda x: x.key):
                if item.description:
                    lines.append(f"# {item.description}")
                lines.append(f"{item.key}={item.value}")
            lines.append("")

        content = "\n".join(lines).strip() + "\n"
        target.write_text(content, encoding="utf-8")
        logger.info("trade_settings_dumped", file_path=str(target), parameters_count=len(rows))
        return target

TradeSettingsService = TradeSettingService
