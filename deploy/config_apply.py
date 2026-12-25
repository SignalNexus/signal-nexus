"""Explicit instance configuration apply. Never runs as an upgrade side effect."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from deploy.confirm_strategies import confirm
from deploy.instance_config import (
    INSTANCE_CONFIG_NAMES,
    REQUIRED_CONFIG_NAMES,
    file_sha256,
    snapshot,
)

OPERATION_UPGRADE = "application_upgrade"
OPERATION_APPLY = "configuration_apply"
OPERATIONS = (OPERATION_UPGRADE, OPERATION_APPLY)
TRADING_NAMES = (
    "strategies.yml",
    "venues.yml",
    "protective_exit.yml",
    "strategy_results.yml",
)


class ConfigApplyError(SystemExit):
    """Fail closed when configuration apply is implicit or unapproved."""


def resolve_operation(operation_type: str, instance_config_mode: str) -> str:
    operation = (operation_type or OPERATION_UPGRADE).strip() or OPERATION_UPGRADE
    mode = (instance_config_mode or "").strip()
    if operation not in OPERATIONS:
        raise ConfigApplyError("operation_type must be application_upgrade or configuration_apply")
    if operation == OPERATION_UPGRADE:
        return OPERATION_UPGRADE
    if mode and mode not in {"caller", "preserve"}:
        raise ConfigApplyError("instance_config_mode must be caller or preserve")
    return OPERATION_APPLY


def require_explicit_apply(operation_type: str, approved: str, target_instance: str, config_source: str) -> None:
    if operation_type != OPERATION_APPLY:
        raise ConfigApplyError("configuration apply is not part of application upgrade")
    if approved.strip().lower() != "true":
        raise ConfigApplyError("configuration apply requires explicit approval")
    if not target_instance.strip():
        raise ConfigApplyError("configuration apply requires target instance identity")
    if not config_source.strip():
        raise ConfigApplyError("configuration apply requires config source identity")


def file_map(directory: Path) -> dict[str, str]:
    files = {}
    for name in INSTANCE_CONFIG_NAMES:
        path = directory / name
        if path.is_file():
            files[name] = file_sha256(path)
    return files


def diff_maps(before: dict[str, str], after: dict[str, str]) -> dict:
    changed = []
    added = []
    removed = []
    for name in INSTANCE_CONFIG_NAMES:
        left = before.get(name)
        right = after.get(name)
        if left == right:
            continue
        if left is None:
            added.append(name)
        elif right is None:
            removed.append(name)
        else:
            changed.append(name)
    trading = [name for name in changed + added + removed if name in TRADING_NAMES]
    return {
        "changed": changed,
        "added": added,
        "removed": removed,
        "trading_impact": bool(trading),
        "trading_files": trading,
    }


def validate_source(config_directory: Path) -> dict[str, str]:
    missing = [name for name in REQUIRED_CONFIG_NAMES if not (config_directory / name).is_file() or (config_directory / name).stat().st_size == 0]
    if missing:
        raise ConfigApplyError("config source missing: " + ", ".join(missing))
    confirm(config_directory / "strategies.yml")
    return file_map(config_directory)


def plan_apply(
    *,
    operation_type: str,
    approved: str,
    target_instance: str,
    config_source: str,
    core_directory: Path,
    env_directory: Path,
    source_directory: Path,
) -> dict:
    operation = resolve_operation(operation_type, "")
    if operation != OPERATION_APPLY:
        raise ConfigApplyError("application upgrade cannot apply configuration")
    require_explicit_apply(operation, approved, target_instance, config_source)
    current = snapshot(core_directory, env_directory)
    source_files = validate_source(source_directory)
    planned = diff_maps(current["files"], source_files)
    return {
        "operation_type": OPERATION_APPLY,
        "target_instance": target_instance,
        "config_source": config_source,
        "config_directory": current["config_directory"],
        "before": current["files"],
        "after": source_files,
        "diff": planned,
        "approved": True,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("resolve", "plan"))
    parser.add_argument("--operation-type", default=OPERATION_UPGRADE)
    parser.add_argument("--instance-config-mode", default="")
    parser.add_argument("--approved", default="false")
    parser.add_argument("--target-instance", default="")
    parser.add_argument("--config-source", default="")
    parser.add_argument("--core-dir", default="")
    parser.add_argument("--env-dir", default="")
    parser.add_argument("--source-dir", default="")
    args = parser.parse_args(argv)
    if args.command == "resolve":
        print(resolve_operation(args.operation_type, args.instance_config_mode))
        return
    plan = plan_apply(
        operation_type=args.operation_type,
        approved=args.approved,
        target_instance=args.target_instance,
        config_source=args.config_source,
        core_directory=Path(args.core_dir),
        env_directory=Path(args.env_dir),
        source_directory=Path(args.source_dir),
    )
    print(json.dumps(plan, indent=2, sort_keys=True))


if __name__ == "__main__":
    main(sys.argv[1:])
