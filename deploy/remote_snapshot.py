"""Stdlib snapshot of instance config. Safe to run before the new tree is copied."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REQUIRED = (
    "locale.yml",
    "month_target.yml",
    "ops_schedule.yml",
    "strategies.yml",
    "strategy_results.yml",
    "venues.yml",
    "protective_exit.yml",
)
OPTIONAL = ("roi_basis.yml",)
SECRETS = ("analytics.env", "arcus.env", "mexc.env", "site.env")


def digest(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resolve(core: Path, env_directory: Path) -> Path:
    override = ""
    env_file = env_directory / "analytics.env"
    if env_file.is_file():
        for raw in env_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line.startswith("SIGNAL_NEXUS_CONFIG_DIR="):
                override = line.split("=", 1)[1].strip().strip("'").strip('"')
    if override:
        return Path(override)
    runtime = core.parent / "ops" / "runtime"
    if (runtime / "venues.yml").is_file():
        return runtime
    return core / "config"


def main() -> None:
    if len(sys.argv) != 4:
        raise SystemExit("usage: remote_snapshot.py CORE_DIR ENV_DIR OUT")
    core = Path(sys.argv[1])
    env_directory = Path(sys.argv[2])
    out = Path(sys.argv[3])
    config_directory = resolve(core, env_directory)
    files = {}
    missing = []
    for name in REQUIRED:
        value = digest(config_directory / name)
        if value is None:
            missing.append(name)
        else:
            files[name] = value
    for name in OPTIONAL:
        value = digest(config_directory / name)
        if value is not None:
            files[name] = value
    secrets = {name: digest(env_directory / name) for name in SECRETS if digest(env_directory / name)}
    if missing:
        raise SystemExit("instance config missing: " + ", ".join(missing))
    if "analytics.env" not in secrets or "site.env" not in secrets:
        raise SystemExit("instance env is missing")
    state = {
        "config_directory": str(config_directory),
        "files": files,
        "missing_required": missing,
        "secrets": secrets,
        "data_dirs": {"research/data": (core / "research" / "data").is_dir()},
    }
    out.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(config_directory)


if __name__ == "__main__":
    main()
