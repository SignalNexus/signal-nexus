"""UNKNOWN claim recovery. Core remains the source of order, fill, and position facts."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

DECISIONS = {
    "not_sent": "EXECUTION_FAILED",
    "still_unknown": "UNKNOWN",
    "failed": "EXECUTION_FAILED",
    "filled_open": "EXECUTION_CONFIRMED",
    "exit_pending": "UNKNOWN",
    "flat": "EXECUTION_CONFIRMED",
    "unreconciled": "UNKNOWN",
}
RESEND = {
    "not_sent": True,
    "still_unknown": False,
    "failed": True,
    "filled_open": False,
    "exit_pending": False,
    "flat": False,
    "unreconciled": False,
}


def list_unknown() -> list[dict]:
    from app.execution.strategy_lots import connect

    with connect() as connection:
        rows = connection.execute(
            """
            SELECT client_order_id, strategy_id, execution_id, action, claim_status,
                   claimed_at, last_updated_at, execution_reference, error_reason
            FROM webhook_claims
            WHERE claim_status = 'UNKNOWN'
            ORDER BY last_updated_at
            """
        ).fetchall()
    return [_claim_view(row) for row in rows]


def inspect(client_order_id: str) -> dict:
    from app.execution.router import load_strategies
    from app.execution.strategy_lots import connect, load_venue

    from app.analytics.schema import create_schema

    with connect() as connection:
        create_schema(connection)
        if not getattr(connection, "autocommit", False):
            connection.commit()
        claim = connection.execute(
            """
            SELECT client_order_id, strategy_id, execution_id, action, claim_status,
                   claimed_at, last_updated_at, execution_reference, error_reason
            FROM webhook_claims
            WHERE client_order_id = %s
            """,
            (client_order_id,),
        ).fetchone()
        if claim is None:
            return {"ok": False, "reason": "claim_missing"}
        fills = connection.execute(
            """
            SELECT trade_id, venue, quantity, filled_at
            FROM fills WHERE client_order_id = %s
            """,
            (client_order_id,),
        ).fetchall()
        holds = connection.execute(
            """
            SELECT venue, action, state, updated_at
            FROM order_hold WHERE client_order_id = %s
            """,
            (client_order_id,),
        ).fetchall()
        audits = connection.execute(
            """
            SELECT recorded_at, kind, reason
            FROM audits WHERE strategy = %s
            ORDER BY id DESC LIMIT 20
            """,
            (claim[1],),
        ).fetchall()
        history = connection.execute(
            """
            SELECT resolved_at, decision, previous_status, new_status, actor, note
            FROM webhook_claim_resolutions
            WHERE client_order_id = %s
            ORDER BY id
            """,
            (client_order_id,),
        ).fetchall()
    position_known = False
    position_open = None
    try:
        strategy = load_strategies()[claim[1]]
        quantity = load_venue(strategy.venue).get(claim[1])
        position_known = True
        position_open = bool(quantity and quantity > 0)
    except Exception:
        position_known = False
        position_open = None
    suggested = _suggest(claim[3], fills, holds, position_known, position_open)
    return {
        "ok": True,
        "claim": _claim_view(claim),
        "fills": [
            {"trade_id": row[0], "venue": row[1], "quantity": str(row[2]), "filled_at": row[3].isoformat()}
            for row in fills
        ],
        "holds": [
            {"venue": row[0], "action": row[1], "state": row[2], "updated_at": row[3].isoformat()}
            for row in holds
        ],
        "audits": [
            {"recorded_at": row[0].isoformat(), "kind": row[1], "reason": row[2]}
            for row in audits
        ],
        "resolutions": [
            {
                "resolved_at": row[0].isoformat(),
                "decision": row[1],
                "previous_status": row[2],
                "new_status": row[3],
                "actor": row[4],
                "note": row[5],
            }
            for row in history
        ],
        "position_known": position_known,
        "position_open": position_open,
        "suggested_decision": suggested,
        "resend_allowed": RESEND[suggested],
        "entry_allowed": False,
    }


def resolve(client_order_id: str, decision: str, *, actor: str, note: str = "") -> dict:
    if decision not in DECISIONS:
        return {"ok": False, "reason": "decision_invalid"}
    if not actor.strip():
        return {"ok": False, "reason": "actor_required"}
    facts = inspect(client_order_id)
    if facts.get("ok") is not True:
        return facts
    claim = facts["claim"]
    if claim["claim_status"] != "UNKNOWN":
        return {"ok": False, "reason": "claim_not_unknown"}
    blocked = _reject_unsafe(decision, facts)
    if blocked:
        return {"ok": False, "reason": blocked, "suggested_decision": facts["suggested_decision"]}
    new_status = DECISIONS[decision]
    now = datetime.now(timezone.utc)
    from app.analytics.schema import create_schema, insert_audit
    from app.execution.strategy_lots import connect

    evidence = (
        f"fills={len(facts['fills'])};holds={len(facts['holds'])};"
        f"position_known={facts['position_known']};position_open={facts['position_open']}"
    )
    with connect() as connection:
        create_schema(connection)
        connection.execute(
            """
            UPDATE webhook_claims
            SET claim_status = %s, last_updated_at = %s, error_reason = %s
            WHERE client_order_id = %s AND claim_status = 'UNKNOWN'
            """,
            (new_status, now, f"resolved:{decision}", client_order_id),
        )
        connection.execute(
            """
            INSERT INTO webhook_claim_resolutions (
                client_order_id, strategy_id, execution_id, previous_status, new_status,
                decision, evidence, actor, note, resolved_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                client_order_id,
                claim["strategy_id"],
                claim["execution_id"],
                "UNKNOWN",
                new_status,
                decision,
                evidence,
                actor.strip(),
                note,
                now,
            ),
        )
        insert_audit(
            connection,
            kind="order_failed" if new_status != "EXECUTION_CONFIRMED" else "order_success",
            strategy=claim["strategy_id"],
            symbol="",
            reason=f"unknown_resolved:{decision}:{client_order_id}",
            recorded_at=now,
        )
        connection.commit()
    _notify(claim, decision, new_status)
    return {
        "ok": True,
        "client_order_id": client_order_id,
        "decision": decision,
        "claim_status": new_status,
        "resend_allowed": RESEND[decision],
        "entry_allowed": False,
    }


def monitor() -> dict:
    from app.execution.strategy_lots import connect

    now = datetime.now(timezone.utc)
    try:
        with connect() as connection:
            unknown = connection.execute(
                """
                SELECT count(*), min(last_updated_at)
                FROM webhook_claims WHERE claim_status = 'UNKNOWN'
                """
            ).fetchone()
            pending_order = connection.execute(
                """
                SELECT count(*) FROM webhook_claims
                WHERE claim_status = ANY(%s) AND action NOT IN ('FLAT', 'COVER', 'SELL', 'STOP')
                """,
                (["CLAIMED", "FORWARDED", "ACCEPTED", "EXECUTION_PENDING"],),
            ).fetchone()
            pending_exit = connection.execute(
                """
                SELECT count(*) FROM webhook_claims
                WHERE claim_status = ANY(%s) AND action IN ('FLAT', 'COVER', 'SELL', 'STOP')
                """,
                (["CLAIMED", "FORWARDED", "ACCEPTED", "EXECUTION_PENDING", "UNKNOWN"],),
            ).fetchone()
    except Exception:
        logger.warning("lookup failure database")
        return {"ok": False, "reason": "database", "entry_allowed": False}
    oldest = unknown[1]
    age = None if oldest is None else int((now - oldest).total_seconds())
    return {
        "ok": True,
        "unknown_count": unknown[0],
        "unknown_age_seconds": age,
        "pending_order_count": pending_order[0],
        "pending_exit_count": pending_exit[0],
        "entry_allowed": unknown[0] == 0 and pending_order[0] == 0 and pending_exit[0] == 0,
        "source": "signal_nexus_core",
    }


def note_unknown(client_order_id: str, strategy_id: str, reason: str) -> None:
    logger.warning("unknown execution client_order_id=%s strategy_id=%s", client_order_id, strategy_id)
    try:
        from app.notifications.discord import AuditMessage, send_audit

        send_audit(
            AuditMessage(
                f"UNKNOWN execution {client_order_id} strategy={strategy_id} reason={reason} action=reconcile",
                kind="order_failed",
                strategy=strategy_id,
                reason=f"unknown_execution:{reason}",
            )
        )
    except Exception:
        logger.warning("unknown execution notice was not sent")


def _claim_view(row) -> dict:
    return {
        "client_order_id": row[0],
        "strategy_id": row[1],
        "execution_id": row[2],
        "action": row[3],
        "claim_status": row[4],
        "claimed_at": row[5].isoformat(),
        "last_updated_at": row[6].isoformat(),
        "execution_reference": row[7],
        "error_reason": row[8],
    }


def _suggest(action: str, fills, holds, position_known: bool, position_open) -> str:
    if any(row[2] == "working" for row in holds):
        return "exit_pending" if action in {"FLAT", "COVER", "SELL", "STOP"} else "still_unknown"
    if fills and position_known and position_open:
        return "filled_open"
    if fills and position_known and position_open is False and action in {"FLAT", "COVER", "SELL", "STOP"}:
        return "flat"
    if not fills and not holds and position_known and position_open is False and action not in {"FLAT", "COVER", "SELL", "STOP"}:
        return "not_sent"
    if not position_known:
        return "unreconciled"
    return "still_unknown"


def _reject_unsafe(decision: str, facts: dict) -> str:
    fills = facts["fills"]
    holds = facts["holds"]
    if decision in {"still_unknown", "unreconciled", "exit_pending"}:
        return ""
    if decision == "not_sent" and (fills or holds or facts["position_open"] is True):
        return "not_sent_evidence_missing"
    if decision == "failed" and fills:
        return "failed_but_fill_exists"
    if decision == "filled_open" and not fills and facts["position_open"] is not True:
        return "fill_evidence_missing"
    action = facts["claim"]["action"]
    if decision == "flat" and (
        facts["position_known"] is not True
        or facts["position_open"] is True
        or holds
        or (action not in {"FLAT", "COVER", "SELL", "STOP"} and not fills)
    ):
        return "flat_not_confirmed"
    return ""


def _notify(claim: dict, decision: str, new_status: str) -> None:
    try:
        from app.notifications.discord import AuditMessage, send_audit

        send_audit(
            AuditMessage(
                (
                    f"UNKNOWN resolved {claim['client_order_id']} strategy={claim['strategy_id']} "
                    f"decision={decision} status={new_status} action=review_entry_lock"
                ),
                kind="order_success" if new_status == "EXECUTION_CONFIRMED" else "order_failed",
                strategy=claim["strategy_id"],
                reason=f"unknown_resolved:{decision}",
            )
        )
    except Exception:
        logger.warning("unknown resolution notice was not sent")
