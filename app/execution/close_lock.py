"""Shared Core close lock for webhook, protective, retry, and transition closes.

Process memory alone is not the lock. The record is persisted. An expired
lock is not a reason to resend the same close. Recovery re-reads venue
residual quantity first.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

from app.execution.wp9b_flags import close_lock_timeout_seconds, lifecycle_enabled, safety_state_dir

OWNERS = ("webhook_close", "protective_exit", "close_retry", "transition_close")
_guard = Lock()


def _path() -> Path | None:
    root = safety_state_dir()
    if root is None:
        return None
    root.mkdir(parents=True, exist_ok=True)
    return root / "close_locks.json"


def lock_key(venue: str, strategy_id: str, symbol: str) -> str:
    return f"{venue}|{strategy_id}|{symbol}"


def _load() -> dict[str, dict[str, object]]:
    path = _path()
    if path is None or not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    locks = loaded.get("locks") if isinstance(loaded, dict) else None
    return locks if isinstance(locks, dict) else {}


def _save(locks: dict[str, dict[str, object]]) -> None:
    path = _path()
    if path is None:
        raise RuntimeError("close lock state dir unavailable")
    path.write_text(json.dumps({"locks": locks}, indent=2, sort_keys=True), encoding="utf-8")


def current_lock(venue: str, strategy_id: str, symbol: str) -> dict[str, object] | None:
    return _load().get(lock_key(venue, strategy_id, symbol))


def acquire_close_lock(
    *,
    venue: str,
    strategy_id: str,
    symbol: str,
    owner: str,
    snapshot_hash: str,
    residual_quantity: str,
    transition_id: str = "",
    idempotency_key: str = "",
    now: datetime | None = None,
) -> dict[str, object]:
    if not lifecycle_enabled():
        return {"acquired": True, "reason": "lifecycle disabled", "compat": True}
    if owner not in OWNERS:
        return {"acquired": False, "reason": "lock owner invalid"}
    timeout = close_lock_timeout_seconds()
    if timeout is None or safety_state_dir() is None:
        return {"acquired": False, "reason": "close lock unavailable"}
    if owner == "transition_close" and not transition_id:
        return {"acquired": False, "reason": "transition id missing"}
    moment = now or datetime.now(timezone.utc)
    key = lock_key(venue, strategy_id, symbol)
    with _guard:
        locks = _load()
        held = locks.get(key)
        if held:
            if idempotency_key and held.get("idempotency_key") == idempotency_key:
                return {"acquired": True, "reason": "idempotent", "lock": held}
            acquired_at = str(held.get("acquired_at") or "")
            expired = False
            try:
                started = datetime.fromisoformat(acquired_at.replace("Z", "+00:00"))
                expired = (moment - started).total_seconds() > timeout
            except ValueError:
                expired = False
            if not expired:
                return {"acquired": False, "reason": "close lock held", "lock": held}
            return {
                "acquired": False,
                "reason": "close lock expired; residual must be re-read",
                "lock": held,
            }
        record = {
            "owner": owner,
            "scope": key,
            "transition_id": transition_id,
            "snapshot_hash": snapshot_hash,
            "residual_quantity": residual_quantity,
            "timeout_seconds": timeout,
            "idempotency_key": idempotency_key,
            "acquired_at": moment.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        }
        locks[key] = record
        _save(locks)
        return {"acquired": True, "reason": "", "lock": record}


def release_close_lock(venue: str, strategy_id: str, symbol: str, owner: str) -> None:
    if not lifecycle_enabled():
        return
    key = lock_key(venue, strategy_id, symbol)
    with _guard:
        locks = _load()
        held = locks.get(key)
        if held and held.get("owner") == owner:
            locks.pop(key, None)
            _save(locks)


def recover_close_lock(
    *,
    venue: str,
    strategy_id: str,
    symbol: str,
    venue_residual: str | None,
) -> dict[str, object]:
    """Clear a crashed owner only after venue residual is known."""
    if venue_residual is None:
        return {"recovered": False, "reason": "venue residual unknown"}
    key = lock_key(venue, strategy_id, symbol)
    with _guard:
        locks = _load()
        held = locks.get(key)
        if not held:
            return {"recovered": True, "reason": "no lock", "residual_quantity": venue_residual}
        locks.pop(key, None)
        _save(locks)
        return {
            "recovered": True,
            "reason": "recovered after venue residual",
            "previous_owner": held.get("owner"),
            "residual_quantity": venue_residual,
        }


def clear_locks_for_tests() -> None:
    path = _path()
    if path is not None and path.is_file():
        path.unlink()
