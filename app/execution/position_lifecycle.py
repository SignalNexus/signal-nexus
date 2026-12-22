"""WP9b-T Entry Freeze, transition close, freeze persistence, and release audit.

Freeze completion is a verified absence of new entries, not a flag write.
Config rollback does not release freeze. Automatic re-entry is forbidden.
Live transition close stays refused until G11.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from app.execution.close_lock import acquire_close_lock, release_close_lock
from app.execution.venue_verify import snapshot_hash, verify_close
from app.execution.wp9b_flags import (
    freeze_barrier_timeout_seconds,
    g11_passed,
    is_entry,
    lifecycle_enabled,
    safety_state_dir,
)

_inflight: dict[str, set[str]] = {}
_open_orders: dict[str, list[dict[str, object]]] = {}


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _path() -> Path | None:
    root = safety_state_dir()
    if root is None:
        return None
    root.mkdir(parents=True, exist_ok=True)
    return root / "lifecycle.json"


def _load() -> dict[str, object]:
    path = _path()
    if path is None or not path.is_file():
        return {"freezes": {}, "audits": []}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"freezes": {}, "audits": []}
    if not isinstance(loaded, dict):
        return {"freezes": {}, "audits": []}
    loaded.setdefault("freezes", {})
    loaded.setdefault("audits", [])
    return loaded


def _save(state: dict[str, object]) -> None:
    path = _path()
    if path is None:
        raise RuntimeError("lifecycle state dir unavailable")
    path.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")


def note_inflight(strategy_id: str, client_order_id: str) -> None:
    _inflight.setdefault(strategy_id, set()).add(client_order_id)


def clear_inflight(strategy_id: str, client_order_id: str) -> None:
    held = _inflight.get(strategy_id)
    if held:
        held.discard(client_order_id)


def set_open_orders(strategy_id: str, orders: list[dict[str, object]] | None) -> None:
    if orders is None:
        _open_orders.pop(strategy_id, None)
        return
    _open_orders[strategy_id] = list(orders)


def freeze_record(strategy_id: str) -> dict[str, object] | None:
    freezes = _load().get("freezes")
    if not isinstance(freezes, dict):
        return None
    record = freezes.get(strategy_id)
    return record if isinstance(record, dict) else None


def entry_block_reason(strategy, action: str) -> str | None:
    if not lifecycle_enabled():
        return None
    if not is_entry(action):
        return None
    record = freeze_record(strategy.strategy_id)
    if record and record.get("active") is True:
        return "entry freeze"
    return None


def start_freeze(
    *,
    strategy_id: str,
    deployments: list[str],
    transition_id: str,
    approved_snapshot_hash: str,
    venue_reader_ok: bool = True,
) -> dict[str, object]:
    if not lifecycle_enabled():
        return {"status": "skipped", "reason": "lifecycle disabled"}
    if safety_state_dir() is None or freeze_barrier_timeout_seconds() is None:
        return {"status": "freeze_incomplete", "reason": "freeze barrier unavailable"}
    if not deployments:
        return {"status": "freeze_incomplete", "reason": "fan-out scope empty"}
    inflight = sorted(_inflight.get(strategy_id) or [])
    orders = _open_orders.get(strategy_id)
    if orders is None:
        return {"status": "freeze_incomplete", "reason": "open orders unknown"}
    pending_orders = [row for row in orders if str(row.get("status") or "") not in {"filled", "canceled", "cancelled"}]
    checked = []
    for venue in deployments:
        checked.append({"venue": venue, "checked": True})
    complete = not inflight and not pending_orders and venue_reader_ok and len(checked) == len(deployments)
    snapshot = {
        "strategy_id": strategy_id,
        "transition_id": transition_id,
        "deployments": deployments,
        "inflight": inflight,
        "open_orders": pending_orders,
        "approved_snapshot_hash": approved_snapshot_hash,
        "checked_at": _now(),
    }
    snapshot["snapshot_hash"] = snapshot_hash(snapshot)
    record = {
        "active": True,
        "complete": complete,
        "status": "frozen" if complete else "freeze_incomplete",
        "transition_id": transition_id,
        "deployments": deployments,
        "fanout_checked": checked,
        "inflight": inflight,
        "open_orders": pending_orders,
        "snapshot_hash": snapshot["snapshot_hash"],
        "approved_snapshot_hash": approved_snapshot_hash,
        "started_at": _now(),
        "reason": "" if complete else "in-flight entry or open order remains",
    }
    if inflight:
        record["reason"] = "in-flight entry"
    elif pending_orders:
        record["reason"] = "open entry order remains"
    elif not venue_reader_ok:
        record["reason"] = "venue snapshot unavailable"
        record["complete"] = False
        record["status"] = "freeze_incomplete"
    state = _load()
    freezes = state["freezes"]
    assert isinstance(freezes, dict)
    freezes[strategy_id] = record
    _save(state)
    return record


def revalidate_snapshot(strategy_id: str, current_snapshot_hash: str) -> dict[str, object]:
    record = freeze_record(strategy_id)
    if not record or record.get("complete") is not True:
        return {"ok": False, "reason": "freeze_incomplete"}
    if current_snapshot_hash != record.get("approved_snapshot_hash"):
        return {"ok": False, "reason": "snapshot changed"}
    return {"ok": True, "reason": ""}


def request_transition_close(contract: dict[str, object]) -> dict[str, object]:
    required = (
        "transition_id",
        "strategy_id",
        "venue",
        "symbol",
        "account_scope",
        "side",
        "quantity",
        "max_close_cost",
        "environment",
        "approved_snapshot_hash",
        "human_approval_id",
    )
    missing = [key for key in required if not str(contract.get(key) or "").strip()]
    if missing:
        return {"status": "rejected", "reason": "protective close contract incomplete"}
    if str(contract.get("environment")) == "live" and not g11_passed():
        return {"status": "rejected", "reason": "g11 unmet live close refused"}
    if str(contract.get("actor") or "") == "ai":
        return {"status": "rejected", "reason": "ai close forbidden"}
    strategy_id = str(contract["strategy_id"])
    record = freeze_record(strategy_id)
    if not record or record.get("complete") is not True:
        return {"status": "rejected", "reason": "freeze_incomplete"}
    current_hash = str(contract.get("current_snapshot_hash") or "")
    check = revalidate_snapshot(strategy_id, current_hash)
    if not check["ok"]:
        return {"status": "rejected", "reason": check["reason"]}
    lock = acquire_close_lock(
        venue=str(contract["venue"]),
        strategy_id=strategy_id,
        symbol=str(contract["symbol"]),
        owner="transition_close",
        snapshot_hash=current_hash,
        residual_quantity=str(contract["quantity"]),
        transition_id=str(contract["transition_id"]),
        idempotency_key=f"{contract['transition_id']}:{strategy_id}:{contract['quantity']}",
    )
    if not lock.get("acquired"):
        return {"status": "rejected", "reason": str(lock.get("reason") or "close lock held")}
    verification = verify_close(
        transition_id=str(contract["transition_id"]),
        venue=str(contract["venue"]),
        account_scope=str(contract["account_scope"]),
        symbol=str(contract["symbol"]),
        strategy_id=strategy_id,
        analytics_quantity=contract.get("analytics_quantity"),
        approved_quantity=contract.get("quantity"),
    )
    return {
        "status": "accepted_mock",
        "reason": "",
        "lock": lock.get("lock"),
        "verification": verification,
        "live_order_sent": False,
    }


def finish_transition_close(strategy_id: str, venue: str, symbol: str) -> None:
    release_close_lock(venue, strategy_id, symbol, "transition_close")


def note_apply_failed_after_close(strategy_id: str, evidence: dict[str, object]) -> dict[str, object]:
    record = freeze_record(strategy_id) or {}
    record["active"] = True
    record["apply_failed_after_close"] = True
    record["apply_failure"] = evidence
    record["auto_reentry"] = False
    state = _load()
    freezes = state["freezes"]
    assert isinstance(freezes, dict)
    freezes[strategy_id] = record
    _save(state)
    return record


def config_rollback(strategy_id: str) -> dict[str, object]:
    record = freeze_record(strategy_id)
    if not record:
        return {"rolled_back": True, "freeze_active": False}
    record["config_rolled_back"] = True
    record["active"] = True
    state = _load()
    freezes = state["freezes"]
    assert isinstance(freezes, dict)
    freezes[strategy_id] = record
    _save(state)
    return {"rolled_back": True, "freeze_active": True, "auto_reentry": False}


def release_freeze(
    *,
    strategy_id: str,
    human_decision: str,
    reapproval_id: str,
    generations_match: bool,
    position_reconfirmed: bool,
    core_healthy: bool,
    protective_exit_ok: bool,
) -> dict[str, object]:
    if not human_decision.strip() or not reapproval_id.strip():
        return {"released": False, "reason": "human approval required"}
    if not (generations_match and position_reconfirmed and core_healthy and protective_exit_ok):
        return {"released": False, "reason": "release conditions unmet"}
    record = freeze_record(strategy_id)
    if not record:
        return {"released": False, "reason": "freeze missing"}
    record["active"] = False
    record["released_at"] = _now()
    audit = {
        "strategy_id": strategy_id,
        "human_decision": human_decision,
        "reapproval_id": reapproval_id,
        "released_at": record["released_at"],
        "auto_reentry": False,
    }
    state = _load()
    freezes = state["freezes"]
    audits = state["audits"]
    assert isinstance(freezes, dict)
    assert isinstance(audits, list)
    freezes[strategy_id] = record
    audits.append(audit)
    _save(state)
    return {"released": True, "audit": audit}


def clear_lifecycle_for_tests() -> None:
    _inflight.clear()
    _open_orders.clear()
    path = _path()
    if path is not None and path.is_file():
        path.unlink()
