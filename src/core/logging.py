"""Structured logging configuration with per-module rotating file handlers and active retention."""
import gzip
import logging
from logging.handlers import TimedRotatingFileHandler
import os
from pathlib import Path
import shutil
import sys
from typing import Dict, Optional
import structlog

_MODULE_HANDLERS: Dict[str, TimedRotatingFileHandler] = {}
_LOG_DIR = Path("logs")
_RETENTION_DAYS = 10
_FORMATTER: Optional[structlog.stdlib.ProcessorFormatter] = None
_LOG_LEVEL = logging.INFO


def _gzip_namer(default_name: str) -> str:
    """Append .gz extension to rotated daily log files."""
    return f"{default_name}.gz"


def _gzip_rotator(source: str, dest: str) -> None:
    """Compress rotated log file with gzip at midnight and remove raw rotated file."""
    with open(source, "rb") as f_in, gzip.open(dest, "wb") as f_out:
        shutil.copyfileobj(f_in, f_out)
    os.remove(source)


def resolve_module_group(logger_name: Optional[str]) -> str:
    """Map arbitrary logger name to its canonical module log file group."""
    if not logger_name:
        return "app"
    name = logger_name.lower()
    if any(k in name for k in ("telegram", "bot")):
        return "telegram"
    elif any(k in name for k in ("market", "binance", "kline", "ticker")):
        return "market"
    elif any(k in name for k in ("advisory", "signal")):
        return "advisory"
    elif any(k in name for k in ("quant", "feature", "indicator")):
        return "quant"
    elif any(k in name for k in ("ai", "llm", "gemini", "rotation", "scenario", "synthesizer")):
        return "ai"
    elif any(k in name for k in ("news", "rss", "scraper")):
        return "news"
    elif any(k in name for k in ("risk", "setting", "gatekeeper", "db", "database")):
        return "risk"
    elif any(k in name for k in ("order", "trade", "execution", "portfolio", "wallet")):
        return "order"
    return "app"


def _get_or_create_module_handler(module_group: str) -> TimedRotatingFileHandler:
    """Obtain or instantiate a daily rotating file handler for a module group."""
    if module_group in _MODULE_HANDLERS:
        return _MODULE_HANDLERS[module_group]

    _LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_file = _LOG_DIR / f"{module_group}.log"

    handler = TimedRotatingFileHandler(
        filename=str(log_file),
        when="midnight",
        interval=1,
        backupCount=_RETENTION_DAYS,
        encoding="utf-8",
    )
    handler.namer = _gzip_namer
    handler.rotator = _gzip_rotator
    if _FORMATTER:
        handler.setFormatter(_FORMATTER)

    _MODULE_HANDLERS[module_group] = handler
    return handler


def setup_logging(
    log_level: str = "INFO",
    json_logs: bool = True,
    log_dir: str = "logs",
    retention_days: int = 10,
) -> None:
    """Initialize structured logging pipeline with console and per-module rotating files."""
    global _LOG_DIR, _RETENTION_DAYS, _FORMATTER, _LOG_LEVEL
    _LOG_DIR = Path(log_dir)
    _RETENTION_DAYS = retention_days
    _LOG_LEVEL = getattr(logging, log_level.upper(), logging.INFO)

    _LOG_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Reset root logger and attach stdout console handler
    root_logger = logging.getLogger()
    root_logger.setLevel(_LOG_LEVEL)
    root_logger.handlers.clear()

    # Mute noisy third-party loggers that flood output (SQL queries, raw HTTP handshakes, LiteLLM debug)
    for noisy_logger in ("sqlalchemy.engine", "httpcore", "httpx", "LiteLLM", "asyncio", "urllib3"):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(_LOG_LEVEL)

    # 2. Select formatter processor (JSON for production, colored/console for dev)
    if json_logs:
        formatter_processor = structlog.processors.JSONRenderer()
    else:
        formatter_processor = structlog.dev.ConsoleRenderer(colors=False)

    _FORMATTER = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=[
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
        ],
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            formatter_processor,
        ],
    )
    console_handler.setFormatter(_FORMATTER)
    root_logger.addHandler(console_handler)

    # 3. Configure structlog pipeline
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )

    # 4. Pre-initialize core module handlers and update their formatters
    for group in ("app", "telegram", "market", "advisory", "quant", "ai", "news", "risk", "order"):
        h = _get_or_create_module_handler(group)
        h.setFormatter(_FORMATTER)


def get_logger(name: Optional[str] = None):
    """
    Obtain a structured logger instance routed to both stdout and its module file.
    """
    logger_name = name or "app"
    group = resolve_module_group(logger_name)

    # Attach module rotating file handler to this stdlib logger if not already attached
    stdlib_logger = logging.getLogger(logger_name)
    stdlib_logger.setLevel(_LOG_LEVEL)

    handler = _get_or_create_module_handler(group)
    if handler not in stdlib_logger.handlers:
        stdlib_logger.addHandler(handler)

    return structlog.get_logger(logger_name)
