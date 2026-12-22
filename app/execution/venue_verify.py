"""WP9b-T venue position verification. Venue quantity is the first source.

Analytics zero is not verified_flat. API failure and unknown account scope
are unknown. This module does not call a production venue API. Tests inject
a mock reader.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from app.execution.wp9b_flags import position_freshness_seconds

STATUSES = ("verified_flat", "partial", "unknown", "failed")

_reader: Callable[..., dict[str, object] | None] | None = None


def set_reader(reader: Callable[..., dict[str, object] | None] | None) -> None:
    global _reader
    _reader = reader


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


def snapshot_hash(payload: dict[str, object]) -> str:
    material = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def read_venue_position(
    *,
    venue: str,
    account_scope: str,
    symbol: str,
    strategy_id: str,
) -> dict[str, object]:
    if not venue or not account_scope or not symbol:
        return _unknown(venue, account_scope, symbol, strategy_id, "account scope unknown")
    if _reader is None:
        return _unknown(venue, account_scope, symbol, strategy_id, "venue reader unavailable")
    try:
        raw = _reader(venue=venue, account_scope=account_scope, symbol=symbol, strategy_id=strategy_id)
    except Exception:
        return _unknown(venue, account_scope, symbol, strategy_id, "venue position api failed")
    if not isinstance(raw, dict):
        return _unknown(venue, account_scope, symbol, strategy_id, "venue position api failed")
    if raw.get("api_failed") is True:
        return _unknown(venue, account_scope, symbol, strategy_id, "venue position api failed")
    quantity = _decimal(raw.get("quantity"))
    if quantity is None:
        return _unknown(venue, account_scope, symbol, strategy_id, "venue quantity unknown")
    side = str(raw.get("side") or "")
    as_of = str(raw.get("as_of") or "")
    observed_scope = str(raw.get("account_scope") or "")
    if observed_scope != account_scope:
        return _unknown(venue, account_scope, symbol, strategy_id, "account scope mismatch")
    freshness = position_freshness_seconds()
    if freshness is None or not as_of:
        return _unknown(venue, account_scope, symbol, strategy_id, "position freshness unset")
    try:
        observed = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
    except ValueError:
        return _unknown(venue, account_scope, symbol, strategy_id, "venue snapshot stale")
    age = abs((datetime.now(timezone.utc) - observed).total_seconds())
    if age > freshness:
        return _unknown(venue, account_scope, symbol, strategy_id, "venue snapshot stale")
    payload = {
        "venue_id": venue,
        "strategy_id": strategy_id,
        "symbol": symbol,
        "account_scope": account_scope,
        "observed_position_quantity": format(quantity, "f"),
        "observed_position_side": side,
        "venue_snapshot_as_of": as_of,
    }
    payload["venue_snapshot_hash"] = snapshot_hash(payload)
    return payload


def verify_close(
    *,
    transition_id: str,
    venue: str,
    account_scope: str,
    symbol: str,
    strategy_id: str,
    analytics_quantity: object = None,
    approved_quantity: object = None,
) -> dict[str, object]:
    observed = read_venue_position(
        venue=venue,
        account_scope=account_scope,
        symbol=symbol,
        strategy_id=strategy_id,
    )
    analytics = _decimal(analytics_quantity)
    recon = "unavailable"
    quantity = _decimal(observed.get("observed_position_quantity"))
    if observed.get("verification_status") == "unknown" or quantity is None:
        status = "unknown"
        reason = str(observed.get("failure_reason") or "venue position unknown")
    else:
        if analytics is None:
            recon = "unavailable"
        elif analytics == quantity:
            recon = "matched"
        elif analytics == 0 and quantity != 0:
            recon = "lagging"
        else:
            recon = "mismatch" if analytics != quantity else "matched"
            if analytics == 0 and quantity == 0:
                recon = "lagging" if analytics_quantity is not None else recon
        approved = _decimal(approved_quantity)
        if quantity == 0:
            status = "verified_flat"
            reason = ""
        elif approved is not None and quantity > approved:
            status = "failed"
            reason = "residual exceeds approved quantity"
        else:
            status = "partial"
            reason = "residual quantity remains"
    if analytics == 0 and status != "verified_flat" and quantity != 0:
        recon = "lagging"
    if analytics == 0 and quantity is None:
        status = "unknown"
        reason = "analytics zero is not venue flat"
        recon = "lagging"
    result = {
        "verification_id": snapshot_hash({"transition_id": transition_id, "venue": venue, "symbol": symbol})[:16],
        "transition_id": transition_id,
        "venue_id": venue,
        "strategy_id": strategy_id,
        "symbol": symbol,
        "account_scope": account_scope,
        "observed_position_quantity": None if quantity is None else format(quantity, "f"),
        "observed_position_side": observed.get("observed_position_side") or "",
        "venue_snapshot_as_of": observed.get("venue_snapshot_as_of") or "",
        "venue_snapshot_hash": observed.get("venue_snapshot_hash") or "",
        "analytics_reconciliation_status": recon,
        "verification_status": status,
        "failure_reason": reason,
    }
    return result


def _unknown(venue: str, account_scope: str, symbol: str, strategy_id: str, reason: str) -> dict[str, object]:
    return {
        "venue_id": venue,
        "strategy_id": strategy_id,
        "symbol": symbol,
        "account_scope": account_scope,
        "observed_position_quantity": None,
        "observed_position_side": "",
        "venue_snapshot_as_of": "",
        "venue_snapshot_hash": "",
        "verification_status": "unknown",
        "failure_reason": reason,
    }
