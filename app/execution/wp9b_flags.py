"""WP9b feature flags. Defaults keep the current Core path unchanged.

Enabling a flag is a separate Release Gate. Disabled flags are not G11.
Unset production ODs are not filled here.
"""

from __future__ import annotations

import os
from pathlib import Path

ENTRY_ACTIONS = frozenset({"BUY", "LONG", "SHORT"})
CLOSE_ACTIONS = frozenset({"SELL", "STOP", "COVER", "FLAT"})


def _enabled(name: str) -> bool:
    return os.environ.get(name, "false").strip().lower() == "true"


def risk_limits_enabled() -> bool:
    return _enabled("WP9B_RISK_LIMITS_ENABLED")


def generation_lock_enabled() -> bool:
    return _enabled("WP9B_GENERATION_LOCK_ENABLED")


def lifecycle_enabled() -> bool:
    return _enabled("WP9B_POSITION_LIFECYCLE_ENABLED")


def g11_passed() -> bool:
    """Live Transition Close stays refused until a separate G11 approval."""
    return _enabled("WP9B_G11_PASSED")


def is_entry(action: str) -> bool:
    return action.strip().upper() in ENTRY_ACTIONS


def is_close(action: str) -> bool:
    return action.strip().upper() in CLOSE_ACTIONS


def safety_state_dir() -> Path | None:
    raw = os.environ.get("WP9B_SAFETY_STATE_DIR", "").strip()
    if not raw:
        return None
    return Path(raw)


def close_lock_timeout_seconds() -> int | None:
    """OD-CLOSE-LOCK-TIMEOUT. Unset stays unset."""
    raw = os.environ.get("WP9B_CLOSE_LOCK_TIMEOUT_SECONDS", "").strip()
    if not raw:
        return None
    if not raw.isdigit() or int(raw) <= 0:
        return None
    return int(raw)


def freeze_barrier_timeout_seconds() -> int | None:
    """OD-FREEZE-BARRIER-TIMEOUT. Unset stays unset."""
    raw = os.environ.get("WP9B_FREEZE_BARRIER_TIMEOUT_SECONDS", "").strip()
    if not raw:
        return None
    if not raw.isdigit() or int(raw) <= 0:
        return None
    return int(raw)


def position_freshness_seconds() -> int | None:
    """OD-POSITION-FRESHNESS. Unset stays unset."""
    raw = os.environ.get("WP9B_POSITION_FRESHNESS_SECONDS", "").strip()
    if not raw:
        return None
    if not raw.isdigit() or int(raw) <= 0:
        return None
    return int(raw)
