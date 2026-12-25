"""Shared artifact versus instance runtime configuration.

The existing product boundary is one caller environment per instance.
Core sample YAML is not an instance source of truth. Effective config
follows app.config_dir: SIGNAL_NEXUS_CONFIG_DIR, then ../ops/runtime,
then the core tree config directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from app.config_dir import RUNTIME_NAMES

OPTIONAL_CONFIG_NAMES = ("roi_basis.yml",)
INSTANCE_CONFIG_NAMES = RUNTIME_NAMES + OPTIONAL_CONFIG_NAMES
REQUIRED_CONFIG_NAMES = RUNTIME_NAMES
SECRET_FILE_NAMES = ("analytics.env", "arcus.env", "mexc.env", "site.env")
DATA_DIR_NAMES = ("research/data",)
MODE_CALLER = "caller"
MODE_PRESERVE = "preserve"
MODES = (MODE_CALLER, MODE_PRESERVE)


class InstanceConfigError(SystemExit):
    """Fail closed when instance configuration cannot be preserved."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def read_env_value(path: Path, key: str) -> str | None:
    if not path.is_file():
        return None
    prefix = key + "="
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or not line.startswith(prefix):
            continue
        return line[len(prefix) :].strip().strip("'").strip('"')
    return None


def resolve_effective_config_dir(core_directory: Path, env_directory: Path | None = None) -> Path:
    override = os.environ.get("SIGNAL_NEXUS_CONFIG_DIR", "").strip()
    if not override and env_directory is not None:
        override = read_env_value(env_directory / "analytics.env", "SIGNAL_NEXUS_CONFIG_DIR") or ""
    if override:
        return Path(override)
    runtime = core_directory.parent / "ops" / "runtime"
    if (runtime / "venues.yml").is_file():
        return runtime
    return core_directory / "config"


def rsync_excludes() -> list[str]:
    return [f"config/{name}" for name in INSTANCE_CONFIG_NAMES]


def _hash_if_present(path: Path) -> str | None:
    if not path.is_file():
        return None
    return file_sha256(path)


def snapshot(core_directory: Path, env_directory: Path) -> dict:
    config_directory = resolve_effective_config_dir(core_directory, env_directory)
    files = {}
    missing = []
    for name in REQUIRED_CONFIG_NAMES:
        digest = _hash_if_present(config_directory / name)
        if digest is None:
            missing.append(name)
        else:
            files[name] = digest
    for name in OPTIONAL_CONFIG_NAMES:
        digest = _hash_if_present(config_directory / name)
        if digest is not None:
            files[name] = digest
    secrets = {}
    for name in SECRET_FILE_NAMES:
        digest = _hash_if_present(env_directory / name)
        if digest is not None:
            secrets[name] = digest
    data = {}
    for name in DATA_DIR_NAMES:
        path = core_directory / name
        data[name] = path.is_dir()
    return {
        "core_directory": str(core_directory),
        "env_directory": str(env_directory),
        "config_directory": str(config_directory),
        "files": files,
        "missing_required": missing,
        "secrets": secrets,
        "data_dirs": data,
    }


def require_complete(state: dict) -> None:
    missing = list(state.get("missing_required") or [])
    if missing:
        raise InstanceConfigError("instance config missing: " + ", ".join(missing))
    if "analytics.env" not in (state.get("secrets") or {}):
        raise InstanceConfigError("analytics.env is missing")
    if "site.env" not in (state.get("secrets") or {}):
        raise InstanceConfigError("site.env is missing")


def validate_instance(core_directory: Path, env_directory: Path) -> dict:
    state = snapshot(core_directory, env_directory)
    require_complete(state)
    config_directory = Path(state["config_directory"])
    strategies = config_directory / "strategies.yml"
    previous = os.environ.get("SIGNAL_NEXUS_CONFIG_DIR")
    os.environ["SIGNAL_NEXUS_CONFIG_DIR"] = str(config_directory)
    try:
        from deploy.confirm_strategies import confirm

        confirm(strategies, expected_blob=None)
    finally:
        if previous is None:
            os.environ.pop("SIGNAL_NEXUS_CONFIG_DIR", None)
        else:
            os.environ["SIGNAL_NEXUS_CONFIG_DIR"] = previous
    return state


def verify_unchanged(before: dict, after: dict) -> None:
    if before.get("config_directory") != after.get("config_directory"):
        raise InstanceConfigError(
            "effective config directory changed: "
            f"{before.get('config_directory')} != {after.get('config_directory')}"
        )
    if before.get("files") != after.get("files"):
        raise InstanceConfigError("instance config hash changed")
    if before.get("secrets") != after.get("secrets"):
        raise InstanceConfigError("instance secret hash changed")
    if before.get("data_dirs") != after.get("data_dirs"):
        raise InstanceConfigError("instance data directory presence changed")


def write_snapshot(path: Path, state: dict) -> None:
    path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_snapshot(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("resolve", "snapshot", "validate", "verify", "excludes"))
    parser.add_argument("--core-dir", default="")
    parser.add_argument("--env-dir", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--before", default="")
    args = parser.parse_args(argv)
    if args.command == "excludes":
        print("\n".join(rsync_excludes()))
        return
    if not args.core_dir or not args.env_dir:
        raise SystemExit("--core-dir and --env-dir are required")
    core_directory = Path(args.core_dir)
    env_directory = Path(args.env_dir)
    if args.command == "resolve":
        print(resolve_effective_config_dir(core_directory, env_directory))
        return
    if args.command == "snapshot":
        state = snapshot(core_directory, env_directory)
        if args.out:
            write_snapshot(Path(args.out), state)
        print(json.dumps(state, indent=2, sort_keys=True))
        return
    if args.command == "validate":
        state = validate_instance(core_directory, env_directory)
        print(json.dumps({"config_directory": state["config_directory"], "files": state["files"]}, indent=2, sort_keys=True))
        return
    if not args.before:
        raise SystemExit("verify requires --before")
    before = read_snapshot(Path(args.before))
    after = snapshot(core_directory, env_directory)
    verify_unchanged(before, after)
    print("instance config unchanged")


if __name__ == "__main__":
    main(sys.argv[1:])
