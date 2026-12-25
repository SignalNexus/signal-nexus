"""Production evidence writer. Default off. Does not change order routing."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

UNKNOWN = "unknown"
WRITER_ENV = "SIGNAL_NEXUS_VERSION_EVIDENCE_WRITER"
CONFIG_PATH_ENV = "SIGNAL_NEXUS_CONFIG_DIR"


def writer_enabled() -> bool:
    return os.environ.get(WRITER_ENV, "").strip() == "1"


def config_version_id() -> str:
    root = os.environ.get(CONFIG_PATH_ENV, "").strip() or "/home/ubuntu/signal-nexus/config"
    path = Path(root) / "strategies.yml"
    if not path.is_file():
        return UNKNOWN
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return "cfg-" + digest[:16]


def fill_versions(strategy_name: str) -> dict:
    if not writer_enabled():
        return {
            "strategy_version": None,
            "config_version_id": None,
            "strategy_definition_version": None,
        }
    from app.execution.definition_version import resolve_live_definition

    resolved = resolve_live_definition(strategy_name)
    version = resolved["strategy_definition_version"]
    return {
        "strategy_version": version,
        "config_version_id": config_version_id(),
        "strategy_definition_version": version,
    }


def attach_fill_versions(row: dict) -> dict:
    attached = dict(row)
    attached.update(fill_versions(str(row.get("strategy_name") or "")))
    return attached


def receipt_versions(row: dict) -> dict:
    if not writer_enabled():
        return row
    from app.execution.definition_version import resolve_live_definition

    strategy_id = str(row.get("strategy_id") or "")
    resolved = resolve_live_definition(strategy_id)
    version = resolved["strategy_definition_version"]
    updated = dict(row)
    updated["strategy_version"] = version
    updated["strategy_definition_version"] = version
    if not updated.get("config_version_id") or updated.get("config_version_id") == UNKNOWN:
        updated["config_version_id"] = config_version_id()
    return updated
