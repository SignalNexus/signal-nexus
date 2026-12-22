"""Compose WP9b entry gates. Close actions are never blocked here."""

from __future__ import annotations

from app.execution.generation_lock import entry_block_reason as generation_block
from app.execution.position_lifecycle import entry_block_reason as freeze_block
from app.execution.risk_limits import entry_block_reason as risk_block
from app.execution.wp9b_flags import is_entry


WP9B_ENTRY_REASONS = frozenset(
    {
        "risk limits unavailable",
        "risk state unknown",
        "available capital unknown",
        "gross exposure limit",
        "net exposure limit",
        "venue concentration limit",
        "available capital limit",
        "concurrent position limit",
        "generation mismatch",
        "generation unknown",
        "generation communication failure",
        "entry freeze",
    }
)


def wp9b_entry_block_reason(strategy, action: str) -> str | None:
    if not is_entry(action):
        return None
    for checker in (risk_block, generation_block, freeze_block):
        reason = checker(strategy, action)
        if reason:
            return reason
    return None
