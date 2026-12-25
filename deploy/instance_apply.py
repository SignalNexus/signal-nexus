"""Apply one shared artifact to isolated instance trees. Never opens SSH."""

from __future__ import annotations

import argparse
import json
import shutil
import tarfile
from pathlib import Path

from deploy.artifact import IDENTITY_NAME, build_artifact, read_identity, write_identity
from deploy.instance_config import (
    DATA_DIR_NAMES,
    INSTANCE_CONFIG_NAMES,
    SECRET_FILE_NAMES,
    snapshot,
    validate_instance,
    verify_unchanged,
)


def _extract(artifact: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(artifact, "r:gz") as archive:
        archive.extractall(dest, filter="data")


def _copy_preserved(source: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for name in INSTANCE_CONFIG_NAMES:
        path = source / "config" / name
        if path.is_file():
            target = dest / "config" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    env_source = source.parent
    env_dest = dest.parent
    for name in SECRET_FILE_NAMES:
        path = env_source / name
        target = env_dest / name
        if path.is_file() and path.resolve() != target.resolve():
            shutil.copy2(path, target)
    for name in DATA_DIR_NAMES:
        path = source / name
        if path.is_dir():
            target = dest / name
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(path, target)


def apply_artifact(artifact: Path, instance_root: Path, commit: str) -> dict:
    core_directory = instance_root / "core"
    env_directory = instance_root
    before = snapshot(core_directory, env_directory)
    backup = instance_root / "rollback-core"
    if backup.exists():
        shutil.rmtree(backup)
    if core_directory.exists():
        shutil.copytree(core_directory, backup)
    staged = instance_root / "staged"
    if staged.exists():
        shutil.rmtree(staged)
    _extract(artifact, staged)
    preserved = instance_root / "preserved-core"
    if preserved.exists():
        shutil.rmtree(preserved)
    if core_directory.exists():
        shutil.copytree(core_directory, preserved)
    if core_directory.exists():
        shutil.rmtree(core_directory)
    shutil.copytree(staged, core_directory)
    if preserved.exists():
        _copy_preserved(preserved, core_directory)
        shutil.rmtree(preserved)
    write_identity(
        core_directory,
        {
            "commit": commit,
            "source": "github",
            "deployed": True,
            "instance": instance_root.name,
        },
    )
    after = validate_instance(core_directory, env_directory)
    verify_unchanged(before, after)
    identity = read_identity(core_directory)
    return {
        "instance": instance_root.name,
        "commit": commit,
        "config_directory": after["config_directory"],
        "files": after["files"],
        "secrets": after["secrets"],
        "identity": identity,
        "backup": str(backup),
    }


def rollback_instance(instance_root: Path) -> dict:
    core_directory = instance_root / "core"
    backup = instance_root / "rollback-core"
    if not backup.is_dir():
        raise SystemExit(f"rollback artifact missing for {instance_root.name}")
    preserved_config = instance_root / "preserved-config"
    if preserved_config.exists():
        shutil.rmtree(preserved_config)
    shutil.copytree(core_directory / "config", preserved_config)
    if core_directory.exists():
        shutil.rmtree(core_directory)
    shutil.copytree(backup, core_directory)
    shutil.rmtree(core_directory / "config")
    shutil.copytree(preserved_config, core_directory / "config")
    shutil.rmtree(preserved_config)
    return snapshot(core_directory, instance_root)


def seed_instance(instance_root: Path, marker: str, strategies: str, secret: str, data: str) -> None:
    core = instance_root / "core"
    config = core / "config"
    config.mkdir(parents=True, exist_ok=True)
    (core / "app").mkdir(parents=True, exist_ok=True)
    (core / "app" / "marker.py").write_text(f"print({marker!r})\n", encoding="utf-8")
    fixtures = {
        "locale.yml": f"locale: {marker}\n",
        "month_target.yml": f"month_target: {marker}\n",
        "ops_schedule.yml": f"ops_schedule: {marker}\n",
        "protective_exit.yml": "venues: {}\n",
        "strategies.yml": strategies,
        "strategy_results.yml": f"results: {marker}\n",
        "venues.yml": (
            "venues:\n"
            "  - id: sampledesk\n"
            "    asset_class: futures\n"
            "    enabled: true\n"
            "    quote: USDG\n"
        ),
        "roi_basis.yml": f"venue_capital: {{}}\n# {marker}\n",
    }
    for name, text in fixtures.items():
        (config / name).write_text(text, encoding="utf-8")
    (instance_root / "analytics.env").write_text(
        f"SIGNAL_NEXUS_CONFIG_DIR={config}\nINSTANCE_SECRET={secret}\n",
        encoding="utf-8",
    )
    (instance_root / "site.env").write_text(f"SITE={marker}\n", encoding="utf-8")
    data_dir = core / "research" / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "instance.txt").write_text(data + "\n", encoding="utf-8")
    write_identity(
        core,
        {"commit": f"previous-{marker}", "source": "github", "deployed": True, "instance": marker},
    )


def two_instance_dry_run(root: Path, work: Path, commit: str) -> dict:
    artifact = work / f"signal-nexus-core-{commit[:12]}.tar.gz"
    identity = build_artifact(root, artifact, commit)
    sample_strategies = (root / "config" / "strategies.yml").read_text(encoding="utf-8")
    instance_a = work / "instance-a"
    instance_b = work / "instance-b"
    seed_instance(
        instance_a,
        "alpha",
        "sampledesk_long:\n  symbol: BTC/USDG\n  size_quote: 11\n  side: long\n  venue: sampledesk\n  leverage: 2\n",
        "secret-a",
        "data-a",
    )
    seed_instance(
        instance_b,
        "beta",
        "sampledesk_short:\n  symbol: ETH/USDG\n  size_quote: 22\n  side: short\n  venue: sampledesk\n  leverage: 3\n",
        "secret-b",
        "data-b",
    )
    before_a = snapshot(instance_a / "core", instance_a)
    before_b = snapshot(instance_b / "core", instance_b)
    applied_a = apply_artifact(artifact, instance_a, commit)
    applied_b = apply_artifact(artifact, instance_b, commit)
    after_a = snapshot(instance_a / "core", instance_a)
    after_b = snapshot(instance_b / "core", instance_b)
    verify_unchanged(before_a, after_a)
    verify_unchanged(before_b, after_b)
    if after_a["files"] == after_b["files"]:
        raise SystemExit("instance configs mixed")
    if after_a["secrets"] == after_b["secrets"]:
        raise SystemExit("instance secrets mixed")
    data_a = (instance_a / "core" / "research" / "data" / "instance.txt").read_text(encoding="utf-8")
    data_b = (instance_b / "core" / "research" / "data" / "instance.txt").read_text(encoding="utf-8")
    if data_a == data_b:
        raise SystemExit("instance data mixed")
    sample_hash = None
    sample_path = root / "config" / "strategies.yml"
    if sample_path.is_file():
        from deploy.instance_config import file_sha256

        sample_hash = file_sha256(sample_path)
        if after_a["files"]["strategies.yml"] == sample_hash or after_b["files"]["strategies.yml"] == sample_hash:
            raise SystemExit("sample config overwrote an instance")
    if sample_strategies and after_a["files"]["strategies.yml"] == after_b["files"]["strategies.yml"]:
        raise SystemExit("instance strategy files collided")
    identity_a = read_identity(instance_a / "core")
    identity_b = read_identity(instance_b / "core")
    if identity_a is None or identity_b is None:
        raise SystemExit("instance identity missing")
    if identity_a.get("commit") != commit or identity_b.get("commit") != commit:
        raise SystemExit("shared artifact identity mismatch")
    if identity_a.get("instance") == identity_b.get("instance"):
        raise SystemExit("deployment identity is not instance-scoped")
    rollback_instance(instance_a)
    restored_a = snapshot(instance_a / "core", instance_a)
    still_b = snapshot(instance_b / "core", instance_b)
    verify_unchanged(before_a, restored_a)
    verify_unchanged(after_b, still_b)
    restored_identity = read_identity(instance_a / "core")
    if restored_identity is None or restored_identity.get("commit") != "previous-alpha":
        raise SystemExit("instance rollback identity failed")
    report = {
        "commit": commit,
        "artifact_sha256": identity["artifact_sha256"],
        "same_artifact": True,
        "instance_a_config_unchanged": True,
        "instance_b_config_unchanged": True,
        "secrets_isolated": True,
        "runtime_data_isolated": True,
        "rollback_instance_scoped": True,
        "identity_instance_scoped": True,
        "sample_did_not_overwrite": True,
        "ssh_opened": False,
        "production_touched": False,
        "third_party_verified": False,
        "identity_file": IDENTITY_NAME,
        "instance_a": applied_a["files"]["strategies.yml"],
        "instance_b": applied_b["files"]["strategies.yml"],
    }
    (work / "two-instance-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    parser.add_argument("--work", required=True)
    parser.add_argument("--commit", default="t79-two-instance")
    args = parser.parse_args()
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    report = two_instance_dry_run(Path(args.root).resolve(), work, args.commit)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
