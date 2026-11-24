"""Active log retention cleaner for purging rotated log files older than N days."""
import asyncio
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
import structlog

logger = structlog.get_logger("log_cleaner")


def clean_expired_logs(
    log_dir: str | Path = "logs",
    max_age_days: int = 10,
    current_time: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Scan the specified log directory and delete any log file older than max_age_days.

    Parameters:
        log_dir: Directory containing module log files.
        max_age_days: Maximum retention period in days (default: 10).
        current_time: Reference unix timestamp (defaults to time.time()).

    Returns:
        Summary dict containing scan statistics and list of deleted files.
    """
    directory = Path(log_dir)
    if not directory.exists() or not directory.is_dir():
        return {"scanned_files": 0, "deleted_files": 0, "deleted_paths": []}

    now = current_time if current_time is not None else time.time()
    cutoff_seconds = max_age_days * 86400.0

    scanned_count = 0
    deleted_paths: List[str] = []

    for entry in directory.iterdir():
        if entry.is_file() and entry.name != ".gitkeep":
            # Match active or rotated log files (e.g., app.log, app.log.2026-11-10)
            if ".log" in entry.name:
                scanned_count += 1
                try:
                    mtime = entry.stat().st_mtime
                    age_seconds = now - mtime

                    # If file has not been modified for more than cutoff days, delete it
                    if age_seconds > cutoff_seconds:
                        entry.unlink()
                        deleted_paths.append(str(entry))
                        logger.info(
                            "expired_log_file_deleted",
                            file=entry.name,
                            age_days=round(age_seconds / 86400.0, 1),
                            max_retention_days=max_age_days,
                        )
                except OSError as exc:
                    logger.warning("failed_to_delete_log_file", file=entry.name, error=str(exc))

    return {
        "scanned_files": scanned_count,
        "deleted_files": len(deleted_paths),
        "deleted_paths": deleted_paths,
        "max_age_days": max_age_days,
    }


async def run_periodic_log_cleanup(
    log_dir: str | Path = "logs",
    max_age_days: int = 10,
    interval_hours: float = 24.0,
) -> None:
    """Background async task running log cleanup periodically (default every 24h)."""
    sleep_seconds = interval_hours * 3600.0
    logger.info("periodic_log_cleanup_worker_started", interval_hours=interval_hours, retention_days=max_age_days)

    while True:
        try:
            # Perform cleanup
            res = clean_expired_logs(log_dir=log_dir, max_age_days=max_age_days)
            if res["deleted_files"] > 0:
                logger.info("log_retention_cleanup_completed", purged=res["deleted_files"])
        except asyncio.CancelledError:
            logger.info("periodic_log_cleanup_worker_stopped")
            break
        except Exception as exc:
            logger.error("periodic_log_cleanup_error", error=str(exc))

        try:
            await asyncio.sleep(sleep_seconds)
        except asyncio.CancelledError:
            logger.info("periodic_log_cleanup_worker_stopped")
            break
