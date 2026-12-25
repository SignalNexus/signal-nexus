"""Strategy Definition Version identity. Configuration Version is a separate contract."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

UNKNOWN = "unknown"
DEFINITION_ROOT_ENV = "SIGNAL_NEXUS_DEFINITION_ROOT"
LIVE_SOURCE_KIND = "pine_signal_source"
BT_SOURCE_KIND = "python_bt_engine"


def canonical_source_bytes(raw: bytes) -> bytes:
    text = raw.decode("utf-8")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.endswith("\n"):
        text += "\n"
    return text.encode("utf-8")


def definition_hash_for_bytes(raw: bytes) -> str:
    return hashlib.sha256(canonical_source_bytes(raw)).hexdigest()


def definition_hash_for_path(path: Path) -> str:
    return definition_hash_for_bytes(path.read_bytes())


def definition_version_id(definition_hash: str) -> str:
    if not definition_hash or definition_hash == UNKNOWN:
        return UNKNOWN
    return "def-" + definition_hash[:16]


def definition_root() -> Path | None:
    raw = os.environ.get(DEFINITION_ROOT_ENV, "").strip()
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_dir() else None


def _unique_matches(root: Path, name: str) -> list[Path]:
    return sorted(path for path in root.rglob(name) if path.is_file())


def resolve_live_definition(strategy_id: str, *, root: Path | None = None) -> dict:
    """Live trading logic is the unique Pine signal source. Strategy ID is not a version."""
    unknown = {
        "strategy_id": strategy_id,
        "strategy_definition_version": UNKNOWN,
        "strategy_version": UNKNOWN,
        "definition_hash": UNKNOWN,
        "definition_source": UNKNOWN,
        "definition_source_kind": UNKNOWN,
        "definition_resolution": "definition_root_unset" if (root or definition_root()) is None else "definition_source_missing",
    }
    base = root if root is not None else definition_root()
    if base is None:
        return unknown
    matches = _unique_matches(base, f"{strategy_id}.pine")
    if len(matches) > 1:
        unknown["definition_resolution"] = "definition_source_ambiguous"
        return unknown
    if len(matches) == 0:
        python_matches = [path for path in base.glob(f"{strategy_id}.py") if path.is_file()]
        if python_matches:
            unknown["definition_resolution"] = "live_pine_missing_python_bt_engine_is_not_live_definition"
        return unknown
    source = matches[0]
    digest = definition_hash_for_path(source)
    version = definition_version_id(digest)
    return {
        "strategy_id": strategy_id,
        "strategy_definition_version": version,
        "strategy_version": version,
        "definition_hash": digest,
        "definition_source": str(source.relative_to(base)).replace("\\", "/"),
        "definition_source_kind": LIVE_SOURCE_KIND,
        "definition_resolution": "unique_pine_source",
    }


def resolve_bt_definition(strategy_id: str, *, engine_path: Path | None = None) -> dict:
    """Future BT definition is the engine file that ran. Current source is not a historical backfill."""
    unknown = {
        "strategy_id": strategy_id,
        "strategy_definition_version": UNKNOWN,
        "strategy_version": UNKNOWN,
        "definition_hash": UNKNOWN,
        "definition_source": UNKNOWN,
        "definition_source_kind": UNKNOWN,
        "definition_resolution": "bt_engine_source_missing",
        "historical_versions_backfilled": False,
    }
    if engine_path is None or not engine_path.is_file():
        return unknown
    digest = definition_hash_for_path(engine_path)
    version = definition_version_id(digest)
    return {
        "strategy_id": strategy_id,
        "strategy_definition_version": version,
        "strategy_version": version,
        "definition_hash": digest,
        "definition_source": engine_path.name,
        "definition_source_kind": BT_SOURCE_KIND,
        "definition_resolution": "bt_engine_file",
        "historical_versions_backfilled": False,
    }


def resolve_strategy_versions(strategy_ids: list[str], *, root: Path | None = None) -> dict[str, str]:
    return {
        strategy_id: resolve_live_definition(strategy_id, root=root)["strategy_definition_version"]
        for strategy_id in strategy_ids
    }
