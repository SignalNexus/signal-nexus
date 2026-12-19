"""Durable webhook claim records. This is delivery idempotency, not a position book."""

from __future__ import annotations

import json
import os
from pathlib import Path
from threading import Lock

_lock = Lock()


def path() -> Path | None:
    raw = os.environ.get("WEBHOOK_CLAIM_PATH", "").strip()
    return Path(raw) if raw else None


def load() -> dict:
    target = path()
    if target is None or not target.is_file():
        return {}
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def save(rows: dict) -> None:
    target = path()
    if target is None:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, sort_keys=True), encoding="utf-8")
    tmp.replace(target)


def remember(client_order_id: str, row: dict) -> None:
    if path() is None:
        return
    with _lock:
        rows = load()
        rows[client_order_id] = row
        save(rows)


def forget(client_order_id: str) -> None:
    if path() is None:
        return
    with _lock:
        rows = load()
        rows.pop(client_order_id, None)
        save(rows)


def clear() -> None:
    target = path()
    if target is None:
        return
    with _lock:
        if target.is_file():
            target.unlink()


def lookup(client_order_id: str) -> dict | None:
    row = load().get(client_order_id)
    return row if isinstance(row, dict) else None
