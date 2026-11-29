"""Persistent protective lock state (Kill Switch, Circuit Breaker, Macro Storm Lockout).

Locks live in memory on singleton objects for fast checks, but are mirrored into the
`trade_settings` table (key RISK_LOCK_STATE) so a process restart or redeploy never
silently un-freezes trading.
"""
import json
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger

logger = get_logger("risk_state")

STATE_KEY = "RISK_LOCK_STATE"

# Kill switch lock stays active until an operator explicitly resets it (no auto-expiry).
kill_switch_state: Dict[str, Any] = {"active": False, "reason": None, "activated_at": None}
# Symbols paused by live reconciliation (exchange vs ledger mismatch) until an operator resets locks
paused_symbols: Dict[str, str] = {}


def symbol_paused(symbol: str) -> bool:
    return symbol.upper() in paused_symbols


def pause_symbol(symbol: str, reason: str) -> None:
    paused_symbols[symbol.upper()] = reason[:200]


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def _parse(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(val)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def is_kill_switch_active() -> bool:
    return bool(kill_switch_state.get("active"))


def snapshot() -> Dict[str, Any]:
    """Serialize current in-memory lock state."""
    from src.modules.risk.circuit_breaker import circuit_breaker
    from src.modules.risk.macro_sensor import macro_sensor

    return {
        "kill_switch": {
            "active": bool(kill_switch_state.get("active")),
            "reason": (kill_switch_state.get("reason") or "")[:160] or None,
            "activated_at": kill_switch_state.get("activated_at"),
        },
        "circuit_breaker": {
            "manual": bool(circuit_breaker._is_manually_tripped),
            "tripped_at": _iso(circuit_breaker._tripped_at),
            "tripped_until": _iso(circuit_breaker._tripped_until),
            "reason": (circuit_breaker._trip_reason or "")[:160] or None,
            "baseline_after": _iso(circuit_breaker._baseline_after),
        },
        "storm": {
            "lockout_until": _iso(macro_sensor._storm_lockout_until),
            "reason": (macro_sensor._last_trip_reason or "")[:160] or None,
        },
        "paused_symbols": {k: v[:80] for k, v in paused_symbols.items()},
    }


def apply_snapshot(data: Dict[str, Any]) -> None:
    """Load a serialized lock state into the in-memory singletons."""
    from src.modules.risk.circuit_breaker import circuit_breaker
    from src.modules.risk.macro_sensor import macro_sensor

    ks = data.get("kill_switch") or {}
    kill_switch_state["active"] = bool(ks.get("active"))
    kill_switch_state["reason"] = ks.get("reason")
    kill_switch_state["activated_at"] = ks.get("activated_at")

    cb = data.get("circuit_breaker") or {}
    circuit_breaker._is_manually_tripped = bool(cb.get("manual"))
    circuit_breaker._tripped_at = _parse(cb.get("tripped_at"))
    circuit_breaker._tripped_until = _parse(cb.get("tripped_until"))
    circuit_breaker._trip_reason = cb.get("reason")
    circuit_breaker._baseline_after = _parse(cb.get("baseline_after"))

    paused_symbols.clear()
    paused_symbols.update({str(k).upper(): str(v) for k, v in (data.get("paused_symbols") or {}).items()})

    st = data.get("storm") or {}
    macro_sensor._storm_lockout_until = _parse(st.get("lockout_until"))
    macro_sensor._last_trip_reason = st.get("reason")


async def _with_session(session: Optional[AsyncSession], fn):
    if session is not None:
        return await fn(session)
    from src.database.session import AsyncSessionLocal

    async with AsyncSessionLocal() as own:
        return await fn(own)


async def persist_risk_state(session: Optional[AsyncSession] = None) -> None:
    """Write the current lock state to the database (best effort, never raises)."""
    from src.modules.settings.service import TradeSettingsService

    payload = json.dumps(snapshot(), ensure_ascii=False)

    async def _write(s: AsyncSession):
        await TradeSettingsService.set_setting(
            s,
            key=STATE_KEY,
            value=payload,
            data_type="str",
            category="state",
            description="Persisted protective lock state (internal)",
            auto_dump_runtime=False,
        )

    try:
        await _with_session(session, _write)
    except Exception as exc:
        logger.error("risk_state_persist_failed", error=str(exc)[:300])
        if session is not None:
            # Never leave the caller's session (e.g. the kill switch) in a failed transaction
            try:
                await session.rollback()
            except Exception:
                pass


async def restore_risk_state(session: Optional[AsyncSession] = None) -> Dict[str, Any]:
    """Load lock state from the database into memory. Returns the restored snapshot."""
    from src.modules.settings.service import TradeSettingsService

    async def _read(s: AsyncSession):
        return await TradeSettingsService.get_setting(s, STATE_KEY)

    try:
        raw = await _with_session(session, _read)
    except Exception as exc:
        logger.error("risk_state_restore_failed", error=str(exc))
        return {}
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        logger.warning("risk_state_corrupt_ignored")
        return {}
    apply_snapshot(data)
    logger.info(
        "risk_state_restored",
        kill_switch=kill_switch_state["active"],
        storm_until=(data.get("storm") or {}).get("lockout_until"),
        cb_until=(data.get("circuit_breaker") or {}).get("tripped_until"),
    )
    return data


async def activate_kill_switch_lock(reason: str, session: Optional[AsyncSession] = None) -> None:
    kill_switch_state["active"] = True
    kill_switch_state["reason"] = reason
    kill_switch_state["activated_at"] = datetime.now(timezone.utc).isoformat()
    await persist_risk_state(session)


async def clear_locks(
    session: Optional[AsyncSession] = None,
    targets: Iterable[str] = ("CB", "MACRO", "KILL"),
) -> None:
    """Operator reset of protective locks, persisted immediately."""
    from src.modules.risk.circuit_breaker import circuit_breaker
    from src.modules.risk.macro_sensor import macro_sensor

    targets = {t.upper() for t in targets}
    if "CB" in targets:
        circuit_breaker.reset()
    if "MACRO" in targets:
        macro_sensor.reset_sensor()
    if "KILL" in targets:
        paused_symbols.clear()
        kill_switch_state["active"] = False
        kill_switch_state["reason"] = None
        kill_switch_state["activated_at"] = None
    await persist_risk_state(session)
    logger.info("risk_locks_cleared", targets=sorted(targets))
