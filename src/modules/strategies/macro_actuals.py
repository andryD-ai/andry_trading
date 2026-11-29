"""Polls the official publishers for the actual value of USD high-impact releases around release time.

Window: T-5min .. T+10min, at most one request per event every POLL_SECONDS. The value is stored on the
calendar row (forex_actual) with its source, so the MACRO_NEWS strategy and the dashboard can use it.
"""
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.integrations.macro.official_sources import OfficialMacroFetcher, match_indicator

logger = get_logger("macro_actuals")

POLL_SECONDS = 10.0
PRE_RELEASE_MINUTES = 5
POST_RELEASE_MINUTES = 10
REVISION_ACCEPT_AFTER = timedelta(minutes=3)  # quarterly revisions: accept an unchanged value after this

# In-process state (survives across worker iterations, not restarts - acceptable for a 15-minute window)
_last_poll: Dict[int, float] = {}
_pre_release_value: Dict[int, float] = {}
_last_status: Dict[str, object] = {}


def last_status() -> Dict[str, object]:
    return dict(_last_status)


def reset_state() -> None:
    _last_poll.clear()
    _pre_release_value.clear()
    _last_status.clear()


def in_release_window(now: datetime, release: datetime) -> bool:
    return release - timedelta(minutes=PRE_RELEASE_MINUTES) <= now <= release + timedelta(minutes=POST_RELEASE_MINUTES)


async def poll_actual_values(session: AsyncSession, now: Optional[datetime] = None,
                             fetcher: Optional[OfficialMacroFetcher] = None) -> int:
    """Fetch missing actual values for releases in the window. Returns how many were stored."""
    from src.modules.risk.macro_sensor import MacroVolatilitySensor

    now = now or datetime.now(timezone.utc)
    events = await MacroVolatilitySensor.usd_high_impact_events(
        session, now - timedelta(minutes=POST_RELEASE_MINUTES), now + timedelta(minutes=PRE_RELEASE_MINUTES)
    )
    if not events:
        return 0
    fetcher = fetcher or OfficialMacroFetcher()
    _last_status.update(fetcher.key_status())
    stored = 0
    for ev in events:
        if ev.forex_actual:
            continue
        spec = match_indicator(ev.title)
        if spec is None:
            continue
        if not fetcher.can_fetch(spec):
            _last_status["missing_key_for"] = spec.source
            continue
        mono = time.monotonic()
        if mono - _last_poll.get(ev.id, 0.0) < POLL_SECONDS:
            continue
        _last_poll[ev.id] = mono
        release = ev.published_at.astimezone(timezone.utc)

        if now < release:
            # Quarterly revisions re-publish an existing period: remember the pre-release value
            if spec.frequency == "Q" and ev.id not in _pre_release_value:
                pre = await fetcher.fetch(spec, release, now)
                if pre is not None:
                    _pre_release_value[ev.id] = pre.value
            continue

        actual = await fetcher.fetch(spec, release, now)
        if actual is None:
            continue
        if spec.frequency == "Q":
            before = _pre_release_value.get(ev.id)
            unchanged = before is not None and abs(before - actual.value) < 1e-9
            if (unchanged or before is None) and now - release < REVISION_ACCEPT_AFTER:
                continue  # may still be the previous estimate; wait for a changed value or the grace period
        ev.forex_actual = actual.display
        ev.full_content = ((ev.full_content or "") + f"\n[ACTUAL] {actual.display} | nguồn {actual.source} {actual.series} | kỳ {actual.period}").strip()
        stored += 1
        _last_status.update({
            "last_actual_title": ev.title,
            "last_actual_value": actual.display,
            "last_actual_source": f"{actual.source} {actual.series}",
            "last_actual_at": now.isoformat(),
        })
        logger.info("macro_actual_value_stored", event_title=ev.title, actual=actual.display, forecast=ev.forex_forecast,
                    source=actual.source, period=actual.period)
    if stored:
        await session.commit()
    return stored
