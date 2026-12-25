"""Dry-run a GitHub artifact deploy and rollback. Never opens SSH or touches Production."""

from __future__ import annotations

import argparse
import json
import shutil
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from tempfile import mkdtemp

from deploy.artifact import (
    IDENTITY_NAME,
    build_artifact,
    file_sha256,
    read_identity,
    tree_sha256,
    verify_artifact,
    write_identity,
)


def _extract(artifact: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(artifact, "r:gz") as archive:
        archive.extractall(dest, filter='data')


def dry_run(root: Path, work: Path, commit: str, previous_commit: str) -> dict:
    artifact = work / f"signal-nexus-core-{commit[:12]}.tar.gz"
    identity = build_artifact(root, artifact, commit)
    verify_artifact(artifact, identity["artifact_sha256"])

    live = work / "live"
    previous = work / "previous"
    live.mkdir()
    previous.mkdir()
    (previous / "marker.txt").write_text("previous-runtime\n", encoding="utf-8")
    write_identity(
        previous,
        {
            "commit": previous_commit,
            "artifact_sha256": "previous",
            "tree_sha256": tree_sha256(previous),
            "source": "github",
            "deployed": True,
        },
    )
    shutil.copytree(previous, live, dirs_exist_ok=True)

    staged = work / "staged"
    _extract(artifact, staged)
    staged_hash = tree_sha256(staged)
    if staged_hash != identity["tree_sha256"]:
        raise SystemExit("extracted tree hash mismatch")

    backup = work / "rollback-backup"
    if backup.exists():
        shutil.rmtree(backup)
    shutil.copytree(live, backup)

    for child in live.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    shutil.copytree(staged, live, dirs_exist_ok=True)
    deployed = dict(identity)
    deployed["deployed"] = True
    deployed["dry_run"] = True
    deployed["observed_at"] = datetime.now(timezone.utc).isoformat()
    write_identity(live, deployed)
    running = read_identity(live)
    if running is None or running.get("commit") != commit:
        raise SystemExit("running commit verification failed")
    if tree_sha256(live) == tree_sha256(backup):
        raise SystemExit("dry-run deploy did not change the live tree")

    for child in live.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    shutil.copytree(backup, live, dirs_exist_ok=True)
    restored = read_identity(live)
    if restored is None or restored.get("commit") != previous_commit:
        raise SystemExit("rollback identity verification failed")
    if (live / "marker.txt").read_text(encoding="utf-8") != "previous-runtime\n":
        raise SystemExit("rollback did not restore previous runtime marker")

    report = {
        "commit": commit,
        "previous_commit": previous_commit,
        "artifact_sha256": identity["artifact_sha256"],
        "tree_sha256": identity["tree_sha256"],
        "artifact_hash_verified": True,
        "extracted_tree_hash_verified": True,
        "running_commit_verified": True,
        "rollback_restored_previous": True,
        "ssh_opened": False,
        "production_touched": False,
        "health_check": "simulated",
        "identity_file": IDENTITY_NAME,
        "artifact_bytes": artifact.stat().st_size,
        "artifact_file_sha256": file_sha256(artifact),
    }
    (work / "dry-run-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    parser.add_argument("--work", default="")
    parser.add_argument("--commit", default="t78-dry-run")
    parser.add_argument("--previous-commit", default="previous-runtime")
    args = parser.parse_args()
    work = Path(args.work) if args.work else Path(mkdtemp(prefix="t78-dry-run-"))
    work.mkdir(parents=True, exist_ok=True)
    report = dry_run(Path(args.root).resolve(), work, args.commit, args.previous_commit)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
