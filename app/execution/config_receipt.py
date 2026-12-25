"""Config load receipts. A receipt proves a load, not a later live order."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

RECEIPT_DIR_ENV = "SIGNAL_NEXUS_CONFIG_RECEIPT_DIR"
_SEEN_RECEIPTS: set[str] = set()
_SEEN_EVENTS: set[str] = set()
_CURRENT_RECEIPTS: dict[tuple[str, str], dict] = {}


class ReceiptRejection(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def canonical_bytes(payload) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


def sha256_hex(payload) -> str:
    if isinstance(payload, bytes):
        return hashlib.sha256(payload).hexdigest()
    return hashlib.sha256(canonical_bytes(payload)).hexdigest()


def config_hash_for_path(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def config_version_id(config_hash: str) -> str:
    return "cfg-" + config_hash[:16]


def receipt_dir() -> Path | None:
    raw = os.environ.get(RECEIPT_DIR_ENV, "").strip()
    if not raw:
        return None
    return Path(raw)


def source_commit(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    env = os.environ.get("SIGNAL_NEXUS_SOURCE_COMMIT", "").strip()
    return env or "unknown"


def _definition_fields(strategy_id: str, strategy, versions: dict[str, str]) -> dict:
    from app.execution.definition_version import resolve_live_definition

    resolved = resolve_live_definition(strategy_id)
    explicit = versions.get(strategy_id) or getattr(strategy, "strategy_version", None)
    definition_resolution = resolved["definition_resolution"]
    if resolved["strategy_definition_version"] != "unknown":
        definition_version = resolved["strategy_definition_version"]
        definition_hash = resolved["definition_hash"]
        definition_source = resolved["definition_source"]
        definition_source_kind = resolved["definition_source_kind"]
    elif explicit not in (None, "", "unknown"):
        definition_version = str(explicit)
        definition_hash = "unknown"
        definition_source = "explicit"
        definition_source_kind = "explicit"
        definition_resolution = "explicit"
    else:
        definition_version = "unknown"
        definition_hash = "unknown"
        definition_source = "unknown"
        definition_source_kind = "unknown"
    if definition_version in {strategy_id, "cfg"} or str(definition_version).startswith("cfg-"):
        definition_version = "unknown"
        definition_hash = "unknown"
        definition_source = "unknown"
        definition_source_kind = "unknown"
        definition_resolution = "definition_version_rejected"
    return {
        "strategy_definition_version": definition_version,
        "strategy_version": definition_version,
        "definition_hash": definition_hash,
        "definition_source": definition_source,
        "definition_source_kind": definition_source_kind,
        "definition_resolution": definition_resolution,
    }


def build_receipts(
    *,
    strategies: dict,
    config_path: Path,
    loaded_at: str | None = None,
    source: str | None = None,
    strategy_versions: dict[str, str] | None = None,
) -> list[dict]:
    digest = config_hash_for_path(config_path)
    version = config_version_id(digest)
    stamp = loaded_at or datetime.now(timezone.utc).isoformat()
    commit = source_commit(source)
    versions = strategy_versions or {}
    rows = []
    for strategy_id, strategy in strategies.items():
        deployments = getattr(strategy, "deployments", ()) or ()
        if not deployments:
            deployments = (strategy,)
        definition = _definition_fields(strategy_id, strategy, versions)
        for deployment in deployments:
            payload = {
                "receipt_id": str(uuid4()),
                "config_version_id": version,
                "config_hash": digest,
                "loaded_at": stamp,
                "strategy_id": strategy_id,
                "strategy_version": definition["strategy_version"],
                "strategy_definition_version": definition["strategy_definition_version"],
                "definition_hash": definition["definition_hash"],
                "definition_source": definition["definition_source"],
                "definition_source_kind": definition["definition_source_kind"],
                "definition_resolution": definition["definition_resolution"],
                "venue": getattr(deployment, "venue", getattr(strategy, "venue", "unknown")),
                "direction": getattr(strategy, "side", "unknown") or "unknown",
                "effective_size": str(getattr(deployment, "size_quote", getattr(strategy, "size_quote", "unknown"))),
                "source_commit": commit,
            }
            payload["effective_snapshot"] = {
                "strategy_id": strategy_id,
                "venue": payload["venue"],
                "direction": payload["direction"],
                "effective_size": payload["effective_size"],
                "config_version_id": version,
                "strategy_definition_version": payload["strategy_definition_version"],
            }
            payload["evidence_hash"] = sha256_hex({key: payload[key] for key in payload if key != "evidence_hash"})
            rows.append(payload)
    return rows


def verify_receipt(receipt: dict) -> dict:
    required = (
        "receipt_id",
        "config_version_id",
        "config_hash",
        "loaded_at",
        "strategy_id",
        "strategy_version",
        "venue",
        "direction",
        "effective_size",
        "source_commit",
        "evidence_hash",
    )
    missing = [key for key in required if not receipt.get(key)]
    if missing:
        raise ReceiptRejection("receipt_incomplete")
    expected = sha256_hex({key: receipt[key] for key in receipt if key != "evidence_hash"})
    if receipt["evidence_hash"] != expected:
        raise ReceiptRejection("receipt_tampered")
    if receipt["config_version_id"] != config_version_id(receipt["config_hash"]):
        raise ReceiptRejection("version_hash_mismatch")
    definition_version = receipt.get("strategy_definition_version") or receipt.get("strategy_version") or "unknown"
    if receipt.get("strategy_definition_version") not in (None, "") and receipt.get("strategy_version") not in (None, ""):
        if receipt["strategy_definition_version"] != receipt["strategy_version"]:
            raise ReceiptRejection("definition_alias_mismatch")
    if definition_version != "unknown" and not str(definition_version).startswith("def-"):
        if definition_version == receipt.get("strategy_id") or definition_version == receipt.get("config_version_id"):
            raise ReceiptRejection("definition_version_not_from_source")
    if definition_version != "unknown" and receipt.get("definition_hash") not in (None, "", "unknown"):
        from app.execution.definition_version import definition_version_id

        if definition_version_id(receipt["definition_hash"]) != definition_version:
            raise ReceiptRejection("definition_hash_mismatch")
    return receipt


def remember_receipt(receipt: dict) -> dict:
    verify_receipt(receipt)
    receipt_id = receipt["receipt_id"]
    if receipt_id in _SEEN_RECEIPTS:
        raise ReceiptRejection("receipt_replay")
    directory = receipt_dir()
    if directory is not None:
        directory.mkdir(parents=True, exist_ok=True)
        seen_path = directory / "seen_receipts.json"
        seen = set()
        if seen_path.is_file():
            seen = set(json.loads(seen_path.read_text(encoding="utf-8")))
        if receipt_id in seen:
            raise ReceiptRejection("receipt_replay")
        seen.add(receipt_id)
        seen_path.write_text(json.dumps(sorted(seen)), encoding="utf-8")
        path = directory / f"{receipt_id}.json"
        path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _SEEN_RECEIPTS.add(receipt_id)
    _CURRENT_RECEIPTS[(receipt["strategy_id"], receipt["venue"])] = dict(receipt)
    return receipt


def current_loaded_receipt(strategy_id: str | None, venue: str | None = None) -> dict | None:
    if not strategy_id:
        return None
    if venue and venue != "unknown":
        found = _CURRENT_RECEIPTS.get((strategy_id, venue))
        return dict(found) if found else None
    matches = [row for (sid, _venue), row in _CURRENT_RECEIPTS.items() if sid == strategy_id]
    if not matches:
        return None
    versions = {
        (row.get("config_version_id"), row.get("strategy_definition_version") or row.get("strategy_version"))
        for row in matches
    }
    if len(versions) != 1:
        return None
    return dict(matches[0])


def record_config_load(
    *,
    strategies: dict,
    config_path: Path,
    source: str | None = None,
    strategy_versions: dict[str, str] | None = None,
) -> list[dict]:
    rows = build_receipts(
        strategies=strategies,
        config_path=config_path,
        source=source,
        strategy_versions=strategy_versions,
    )
    stored = []
    for row in rows:
        stored.append(remember_receipt(row))
    return stored


def maybe_record_load(strategies: dict, config_path: Path) -> list[dict]:
    if receipt_dir() is None:
        return []
    return record_config_load(strategies=strategies, config_path=config_path)


def bind_order(*, receipt: dict, order: dict) -> dict:
    verify_receipt(receipt)
    order_id = order.get("client_order_id") or order.get("order_correlation_id")
    if not order_id:
        raise ReceiptRejection("missing_correlation_id")
    bound = dict(order)
    bound["strategy_id"] = receipt["strategy_id"]
    bound["strategy_version"] = receipt.get("strategy_definition_version") or receipt.get("strategy_version") or "unknown"
    bound["strategy_definition_version"] = bound["strategy_version"]
    bound["config_version_id"] = receipt["config_version_id"]
    bound["venue"] = receipt["venue"]
    bound["direction"] = receipt["direction"]
    bound["effective_size"] = receipt["effective_size"]
    bound["order_correlation_id"] = order_id
    bound["receipt_id"] = receipt["receipt_id"]
    bound["receipt_evidence_hash"] = receipt["evidence_hash"]
    bound["bound_at"] = datetime.now(timezone.utc).isoformat()
    return bound


def bind_fill(*, receipt: dict, order: dict, fill: dict) -> dict:
    bound_order = bind_order(receipt=receipt, order=order)
    fill_id = fill.get("trade_id") or fill.get("fill_correlation_id")
    fill_order_id = fill.get("client_order_id") or fill.get("order_correlation_id")
    if not fill_id or not fill_order_id:
        raise ReceiptRejection("missing_correlation_id")
    if fill_order_id != bound_order["order_correlation_id"]:
        raise ReceiptRejection("order_fill_mismatch")
    bound = dict(fill)
    bound["strategy_id"] = receipt["strategy_id"]
    bound["strategy_version"] = receipt.get("strategy_definition_version") or receipt.get("strategy_version") or "unknown"
    bound["strategy_definition_version"] = bound["strategy_version"]
    bound["config_version_id"] = receipt["config_version_id"]
    bound["venue"] = receipt["venue"]
    bound["direction"] = receipt["direction"]
    bound["effective_size"] = receipt["effective_size"]
    bound["fill_correlation_id"] = fill_id
    bound["order_correlation_id"] = fill_order_id
    bound["receipt_id"] = receipt["receipt_id"]
    bound["receipt_evidence_hash"] = receipt["evidence_hash"]
    bound["bound_at"] = datetime.now(timezone.utc).isoformat()
    bound["live_fill"] = False
    return bound


def remember_event(kind: str, event_id: str) -> None:
    key = f"{kind}:{event_id}"
    if key in _SEEN_EVENTS:
        raise ReceiptRejection("duplicate_event")
    _SEEN_EVENTS.add(key)


def analytics_compatible_read_model(*, receipt: dict, order: dict, fill: dict, correlated: dict) -> dict:
    return {
        "strategy_id": receipt["strategy_id"],
        "strategy_version": receipt.get("strategy_definition_version") or receipt.get("strategy_version") or "unknown",
        "strategy_definition_version": receipt.get("strategy_definition_version") or receipt.get("strategy_version") or "unknown",
        "venue": receipt["venue"],
        "direction": receipt["direction"],
        "config_version_id": receipt["config_version_id"],
        "receipt_id": receipt["receipt_id"],
        "client_order_id": correlated["order_correlation_id"],
        "trade_id": correlated["fill_correlation_id"],
        "effective_size": receipt["effective_size"],
        "timestamp": fill.get("bound_at") or order.get("bound_at") or receipt.get("loaded_at") or "unknown",
        "correlation_id": correlated["fill_correlation_id"],
        "order_correlation_id": correlated["order_correlation_id"],
        "fill_correlation_id": correlated["fill_correlation_id"],
        "evidence_hash": receipt["evidence_hash"],
        "event_class": order.get("event_class") or fill.get("event_class") or "unknown",
        "live_fill": False,
        "load_receipt_is_not_live_order_proof": True,
        "past_fills_bound_to_current_config": False,
        "analytics_compatible": True,
    }


def correlate_order_fill(
    *,
    receipt: dict | None,
    order: dict | None,
    fill: dict | None,
) -> dict:
    if receipt is None:
        raise ReceiptRejection("missing_receipt")
    verify_receipt(receipt)
    if not order:
        raise ReceiptRejection("missing_order")
    if not fill:
        raise ReceiptRejection("missing_fill")
    order_id = order.get("client_order_id") or order.get("order_correlation_id")
    fill_order_id = fill.get("client_order_id") or fill.get("order_correlation_id")
    fill_id = fill.get("trade_id") or fill.get("fill_correlation_id")
    if not order_id or not fill_order_id or not fill_id:
        raise ReceiptRejection("missing_correlation_id")
    if order_id != fill_order_id:
        raise ReceiptRejection("order_fill_mismatch")
    order_version = order.get("config_version_id")
    fill_version = fill.get("config_version_id")
    if not order_version or not fill_version:
        raise ReceiptRejection("missing_config_version")
    if order_version != receipt["config_version_id"] or fill_version != receipt["config_version_id"]:
        raise ReceiptRejection("wrong_version")
    receipt_strategy_version = receipt.get("strategy_definition_version") or receipt.get("strategy_version") or "unknown"
    order_strategy_version = order.get("strategy_definition_version") or order.get("strategy_version") or "unknown"
    fill_strategy_version = fill.get("strategy_definition_version") or fill.get("strategy_version") or "unknown"
    if order_strategy_version != receipt_strategy_version or fill_strategy_version != receipt_strategy_version:
        raise ReceiptRejection("wrong_strategy_version")
    if order.get("strategy_id") not in (None, receipt["strategy_id"]) and order.get("strategy_id") != receipt["strategy_id"]:
        raise ReceiptRejection("strategy_mismatch")
    remember_event("order", str(order_id))
    remember_event("fill", str(fill_id))
    return {
        "verified": True,
        "receipt_id": receipt["receipt_id"],
        "config_version_id": receipt["config_version_id"],
        "strategy_version": receipt.get("strategy_definition_version") or receipt.get("strategy_version") or "unknown",
        "strategy_definition_version": receipt.get("strategy_definition_version") or receipt.get("strategy_version") or "unknown",
        "order_correlation_id": order_id,
        "fill_correlation_id": fill_id,
        "strategy_id": receipt["strategy_id"],
        "venue": receipt["venue"],
        "direction": receipt["direction"],
        "effective_size": receipt["effective_size"],
        "evidence_hash": receipt["evidence_hash"],
        "load_receipt_is_not_live_order_proof": True,
        "live_fill_attribution_verified": False,
    }


def reset_receipt_memory() -> None:
    _SEEN_RECEIPTS.clear()
    _SEEN_EVENTS.clear()
    _CURRENT_RECEIPTS.clear()
