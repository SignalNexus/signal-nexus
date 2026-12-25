"""Build and verify a versioned Core artifact. Does not deploy or open SSH."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tarfile
from datetime import datetime, timezone
from pathlib import Path

from deploy.instance_config import INSTANCE_CONFIG_NAMES

EXCLUDE_NAMES = {
    ".git",
    ".venv",
    ".env",
    "__pycache__",
    ".pytest_cache",
}
EXCLUDE_CONFIG = set(INSTANCE_CONFIG_NAMES)
IDENTITY_NAME = "DEPLOY_IDENTITY.json"


def _skip(path: Path, root: Path) -> bool:
    relative = path.relative_to(root)
    if any(part in EXCLUDE_NAMES for part in relative.parts):
        return True
    if relative.parts[:1] == ("config",) and path.name in EXCLUDE_CONFIG:
        return True
    if relative.parts[:2] == ("research", "data"):
        return True
    return False


def iter_files(root: Path) -> list[Path]:
    files = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if _skip(path, root):
            continue
        files.append(path)
    return files


def tree_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for path in iter_files(root):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(relative)
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def build_artifact(root: Path, dest: Path, commit: str) -> dict:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(dest, "w:gz") as archive:
        for path in iter_files(root):
            archive.add(path, arcname=path.relative_to(root).as_posix())
    identity = {
        "commit": commit,
        "artifact_path": dest.name,
        "artifact_sha256": file_sha256(dest),
        "tree_sha256": tree_sha256(root),
        "built_at": datetime.now(timezone.utc).isoformat(),
        "source": "github",
        "deployed": False,
    }
    identity_path = dest.with_suffix(dest.suffix + ".identity.json")
    identity_path.write_text(json.dumps(identity, indent=2) + "\n", encoding="utf-8")
    return identity


def verify_artifact(artifact: Path, expected_sha256: str) -> None:
    actual = file_sha256(artifact)
    if actual != expected_sha256:
        raise SystemExit(f"artifact hash mismatch {actual} != {expected_sha256}")


def write_identity(root: Path, identity: dict) -> Path:
    path = root / IDENTITY_NAME
    path.write_text(json.dumps(identity, indent=2) + "\n", encoding="utf-8")
    return path


def read_identity(root: Path) -> dict | None:
    path = root / IDENTITY_NAME
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("build", "verify", "tree-hash"))
    parser.add_argument("--root", default=".")
    parser.add_argument("--dest", default="")
    parser.add_argument("--commit", default=os.environ.get("GITHUB_SHA", "local"))
    parser.add_argument("--sha256", default="")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    if args.command == "tree-hash":
        print(tree_sha256(root))
        return
    if args.command == "build":
        dest = Path(args.dest or f"signal-nexus-core-{args.commit[:12]}.tar.gz")
        identity = build_artifact(root, dest, args.commit)
        print(json.dumps(identity, indent=2))
        return
    if not args.dest or not args.sha256:
        raise SystemExit("verify requires --dest and --sha256")
    verify_artifact(Path(args.dest), args.sha256)
    print("artifact hash verified")


if __name__ == "__main__":
    main()
