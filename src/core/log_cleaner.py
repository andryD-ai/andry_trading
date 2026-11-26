"""Active log retention cleaner for compressing rotated logs and purging files older than N days."""
import asyncio
import gzip
import os
import shutil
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
    Scan the specified log directory:
    1. Delete any rotated/compressed log file older than max_age_days (default: 10).
    2. Compress any uncompressed rotated log files (*.log.YYYY-MM-DD) into .gz archives.
    """
    directory = Path(log_dir)
    if not directory.exists() or not directory.is_dir():
        return {"scanned_files": 0, "compressed_files": 0, "deleted_files": 0, "deleted_paths": []}

    now = current_time if current_time is not None else time.time()
    cutoff_seconds = max_age_days * 86400.0

    scanned_count = 0
    compressed_paths: List[str] = []
    deleted_paths: List[str] = []

    for entry in list(directory.iterdir()):
        if entry.is_file() and entry.name != ".gitkeep":
            # Match active or rotated/compressed log files (e.g., app.log, app.log.2026-11-10, app.log.2026-11-10.gz)
            if ".log" in entry.name:
                scanned_count += 1
                try:
                    stat = entry.stat()
                    mtime = stat.st_mtime
                    age_seconds = now - mtime

                    # 1. Delete if older than max_age_days (10 days)
                    if age_seconds > cutoff_seconds:
                        entry.unlink()
                        deleted_paths.append(str(entry))
                        logger.info(
                            "expired_log_file_deleted",
                            file=entry.name,
                            age_days=round(age_seconds / 86400.0, 1),
                            max_retention_days=max_age_days,
                        )
                        continue

                    # 2. Compress uncompressed rotated daily log files (e.g. app.log.2026-11-25 -> app.log.2026-11-25.gz)
                    if ".log." in entry.name and not entry.name.endswith(".gz"):
                        gz_path = Path(f"{entry}.gz")
                        with open(entry, "rb") as f_in, gzip.open(gz_path, "wb") as f_out:
                            shutil.copyfileobj(f_in, f_out)
                        os.utime(gz_path, (stat.st_atime, mtime))
                        entry.unlink()
                        compressed_paths.append(str(gz_path))
                        logger.info("rotated_log_file_compressed", file=gz_path.name)
                except OSError as exc:
                    logger.warning("failed_to_process_log_file", file=entry.name, error=str(exc))

    return {
        "scanned_files": scanned_count,
        "compressed_files": len(compressed_paths),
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
