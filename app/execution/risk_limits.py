"""WP9b-R portfolio hard caps for new entries only.

Missing configuration, unknown capital, and unknown risk state fail closed
when the feature flag is on. Close, protective exit, and close retry are
not evaluated here. Unset limits are not replaced with invented numbers.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml

from app.config_dir import config_file
from app.execution.wp9b_flags import is_entry, risk_limits_enabled

REQUIRED_LIMITS = (
    "gross_exposure_limit",
    "net_exposure_limit",
    "venue_concentration_limit",
    "available_capital_limit",
    "concurrent_position_limit",
)


def risk_limits_path() -> Path:
    override = os.environ.get("WP9B_RISK_LIMITS_PATH", "").strip()
    if override:
        return Path(override)
    return config_file("risk_limits.yml")


def snapshot_path() -> Path | None:
    raw = os.environ.get("WP9B_RISK_SNAPSHOT_PATH", "").strip()
    if not raw:
        return None
    return Path(raw)


def _decimal(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite():
        return None
    return number


def load_risk_limits() -> dict[str, Decimal] | None:
    path = risk_limits_path()
    if not path.is_file():
        return None
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        return None
    limits: dict[str, Decimal] = {}
    for key in REQUIRED_LIMITS:
        number = _decimal(loaded.get(key))
        if number is None or number < 0:
            return None
        limits[key] = number
    return limits


def load_risk_snapshot() -> dict[str, object] | None:
    path = snapshot_path()
    if path is None or not path.is_file():
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(loaded, dict):
        return None
    return loaded


def entry_block_reason(strategy, action: str, snapshot: dict[str, object] | None = None) -> str | None:
    if not risk_limits_enabled():
        return None
    if not is_entry(action):
        return None
    limits = load_risk_limits()
    if limits is None:
        return "risk limits unavailable"
    book = snapshot if snapshot is not None else load_risk_snapshot()
    if book is None:
        return "risk state unknown"
    capital_status = str(book.get("capital_status") or "")
    capital = _decimal(book.get("available_capital"))
    if capital_status != "known" or capital is None:
        return "available capital unknown"
    gross = _decimal(book.get("gross_exposure"))
    net = _decimal(book.get("net_exposure"))
    open_positions = book.get("open_positions")
    proposed = _decimal(book.get("proposed_notional"))
    if proposed is None:
        proposed = _decimal(getattr(strategy, "size_quote", None))
    venue_exposure = book.get("venue_exposure")
    if (
        gross is None
        or net is None
        or proposed is None
        or not isinstance(open_positions, int)
        or not isinstance(venue_exposure, dict)
    ):
        return "risk state unknown"
    venue = str(getattr(strategy, "venue", "") or "")
    venue_now = _decimal(venue_exposure.get(venue))
    if venue_now is None:
        return "risk state unknown"
    side = str(getattr(strategy, "side", "") or "").lower()
    signed = proposed if side != "short" else -proposed
    next_gross = gross + proposed
    next_net = abs(net + signed)
    next_venue = venue_now + proposed
    next_count = open_positions + 1
    capital_after = capital - proposed
    if next_gross > limits["gross_exposure_limit"]:
        return "gross exposure limit"
    if next_net > limits["net_exposure_limit"]:
        return "net exposure limit"
    concentration_base = capital if capital > 0 else None
    if concentration_base is None:
        return "available capital unknown"
    if (next_venue / concentration_base) > limits["venue_concentration_limit"]:
        return "venue concentration limit"
    if proposed > limits["available_capital_limit"] or capital_after < 0:
        return "available capital limit"
    if next_count > int(limits["concurrent_position_limit"]):
        return "concurrent position limit"
    return None
