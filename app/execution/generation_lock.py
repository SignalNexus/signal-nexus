"""WP9b-G generation lock. Mismatch or missing generation rejects new entries.

Close, protective exit, and close retry stay available. KILL_SWITCH is not
used as a substitute. Optimizer presence is not required.
OD-GENERATION-LOCK-DEFAULT remains unset; the compatibility default is the
feature flag off.
"""

from __future__ import annotations

import os
from collections.abc import Callable

from app.execution.wp9b_flags import generation_lock_enabled, is_entry

_peer_reader: Callable[[], tuple[str | None, str | None]] | None = None


def set_peer_reader(reader: Callable[[], tuple[str | None, str | None]] | None) -> None:
    global _peer_reader
    _peer_reader = reader


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text or None


def local_generations() -> tuple[str | None, str | None]:
    render = _clean(os.environ.get("WP9B_RENDER_GENERATION"))
    vm = _clean(os.environ.get("WP9B_VM_GENERATION"))
    return render, vm


def read_generations() -> tuple[str | None, str | None, str | None]:
    """Return render, vm, and a failure reason. Communication failure is named."""
    render, vm = local_generations()
    peer_required = os.environ.get("WP9B_GENERATION_PEER_REQUIRED", "false").strip().lower() == "true"
    if not peer_required:
        return render, vm, None
    if _peer_reader is None:
        return render, vm, "generation communication failure"
    try:
        peer_render, peer_vm = _peer_reader()
    except Exception:
        return render, vm, "generation communication failure"
    peer_render = _clean(peer_render)
    peer_vm = _clean(peer_vm)
    if peer_render is None or peer_vm is None:
        return peer_render, peer_vm, None
    if render and peer_render and render != peer_render:
        return render, peer_vm, "generation mismatch"
    if vm and peer_vm and vm != peer_vm:
        return peer_render, vm, "generation mismatch"
    return peer_render or render, peer_vm or vm, None


def generations_match(render: str | None = None, vm: str | None = None) -> bool:
    if render is None or vm is None:
        current_render, current_vm, failure = read_generations()
        if failure:
            return False
        render, vm = current_render, current_vm
    return bool(render) and bool(vm) and render == vm


def rollback_generations_match(render: str | None, vm: str | None) -> bool:
    return generations_match(render, vm)


def entry_block_reason(strategy, action: str) -> str | None:
    del strategy
    if not generation_lock_enabled():
        return None
    if not is_entry(action):
        return None
    render, vm, failure = read_generations()
    if failure:
        return failure
    if render is None or vm is None:
        return "generation unknown"
    if render != vm:
        return "generation mismatch"
    return None
