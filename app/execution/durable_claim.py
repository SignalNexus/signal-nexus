"""PostgreSQL claim for one client_order_id. This is not a position ledger."""

from __future__ import annotations

import hashlib
import logging
import os
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)


class SettleError(RuntimeError):
    """Claim settlement did not reach the durable store."""


STATUSES = (
    "CLAIMED",
    "FORWARDED",
    "ACCEPTED",
    "EXECUTION_PENDING",
    "EXECUTION_FAILED",
    "EXECUTION_CONFIRMED",
    "UNKNOWN",
)
OPEN_STATUSES = ("CLAIMED", "FORWARDED", "ACCEPTED", "EXECUTION_PENDING", "UNKNOWN")
EXIT_ACTIONS = ("FLAT", "COVER", "SELL", "STOP")


def payload_hash(strategy_id: str, symbol: str, action: str, client_order_id: str) -> str:
    material = "\n".join((strategy_id, symbol, action, client_order_id))
    return hashlib.sha256(material.encode()).hexdigest()


def durable_configured() -> bool:
    from app.execution.strategy_lots import configured

    return configured() or bool(os.environ.get("ANALYTICS_API_URL", "").strip())


def stale_after() -> timedelta:
    raw = os.environ.get("WEBHOOK_CLAIM_STALE_SECONDS", "60").strip()
    seconds = int(raw) if raw.isdigit() else 60
    return timedelta(seconds=seconds)


def claim(
    *,
    client_order_id: str,
    strategy_id: str,
    execution_id: str,
    action: str,
    payload_hash: str,
    now: datetime | None = None,
) -> dict:
    from app.execution.strategy_lots import configured

    if configured():
        return _claim_db(
            client_order_id=client_order_id,
            strategy_id=strategy_id,
            execution_id=execution_id,
            action=action,
            payload_hash=payload_hash,
            now=now,
        )
    if os.environ.get("ANALYTICS_API_URL", "").strip():
        return _claim_remote(
            {
                "client_order_id": client_order_id,
                "strategy_id": strategy_id,
                "execution_id": execution_id,
                "action": action,
                "payload_hash": payload_hash,
            }
        )
    return {"decision": "legacy", "claim_status": None, "durable": False}


def settle(client_order_id: str, status: str, *, error_reason: str = "", execution_reference: str = "") -> None:
    if status not in STATUSES:
        raise ValueError("claim status is invalid")
    from app.execution.strategy_lots import configured

    if configured():
        try:
            _settle_db(client_order_id, status, error_reason, execution_reference)
        except SettleError:
            raise
        except Exception as exc:
            logger.warning("persistent store failure during settle client_order_id=%s status=%s", client_order_id, status)
            raise SettleError("claim settlement failed") from exc
        return
    if os.environ.get("ANALYTICS_API_URL", "").strip():
        _settle_remote(client_order_id, status, error_reason, execution_reference)


def lookup(strategy_id: str = "", client_order_id: str = "") -> dict:
    from app.execution.strategy_lots import configured

    if configured():
        return _lookup_db(strategy_id, client_order_id)
    if os.environ.get("ANALYTICS_API_URL", "").strip():
        return _lookup_remote(strategy_id, client_order_id)
    return {
        "ok": False,
        "state": "LOOKUP_UNAVAILABLE",
        "entry_allowed": False,
        "durable": False,
        "reason": "durable_store_unconfigured",
    }


def _claim_db(**fields) -> dict:
    from app.analytics.schema import create_schema
    from app.execution.strategy_lots import connect

    now = fields["now"] or datetime.now(timezone.utc)
    try:
        with connect() as connection:
            create_schema(connection)
            connection.commit()
            with connection.transaction():
                inserted = connection.execute(
                    """
                    INSERT INTO webhook_claims (
                        client_order_id, strategy_id, execution_id, action, payload_hash,
                        claim_status, claimed_at, last_updated_at
                    ) VALUES (%s, %s, %s, %s, %s, 'CLAIMED', %s, %s)
                    ON CONFLICT (client_order_id) DO NOTHING
                    RETURNING client_order_id
                    """,
                    (
                        fields["client_order_id"],
                        fields["strategy_id"],
                        fields["execution_id"],
                        fields["action"],
                        fields["payload_hash"],
                        now,
                        now,
                    ),
                ).fetchone()
                if inserted:
                    return {"decision": "acquired", "claim_status": "CLAIMED", "durable": True}
                current = connection.execute(
                    """
                    SELECT payload_hash, claim_status, last_updated_at
                    FROM webhook_claims
                    WHERE client_order_id = %s
                    FOR UPDATE
                    """,
                    (fields["client_order_id"],),
                ).fetchone()
                if current is None:
                    return {"decision": "unavailable", "claim_status": "UNKNOWN", "durable": True}
                if current[0] != fields["payload_hash"]:
                    logger.warning("duplicate claim rejected payload conflict client_order_id=%s", fields["client_order_id"])
                    return {"decision": "conflict", "claim_status": current[1], "durable": True}
                evidence = _evidence(connection, fields["client_order_id"])
                if evidence == "filled":
                    _mark(connection, fields["client_order_id"], "EXECUTION_CONFIRMED", now, "fill recorded")
                    return {"decision": "duplicate", "claim_status": "EXECUTION_CONFIRMED", "durable": True}
                if evidence == "working":
                    _mark(connection, fields["client_order_id"], "EXECUTION_PENDING", now, "order hold working")
                    return {"decision": "duplicate", "claim_status": "EXECUTION_PENDING", "durable": True}
                status = current[1]
                stale = now - current[2] >= stale_after()
                if status == "CLAIMED" and stale:
                    connection.execute(
                        """
                        UPDATE webhook_claims
                        SET last_updated_at = %s
                        WHERE client_order_id = %s AND claim_status = 'CLAIMED'
                        """,
                        (now, fields["client_order_id"]),
                    )
                    return {"decision": "resume", "claim_status": "CLAIMED", "durable": True}
                if status == "EXECUTION_FAILED":
                    connection.execute(
                        """
                        UPDATE webhook_claims
                        SET claim_status = 'CLAIMED', last_updated_at = %s, error_reason = ''
                        WHERE client_order_id = %s AND claim_status = 'EXECUTION_FAILED'
                        """,
                        (now, fields["client_order_id"]),
                    )
                    return {"decision": "resume", "claim_status": "CLAIMED", "durable": True}
                if status == "FORWARDED" and stale:
                    _mark(connection, fields["client_order_id"], "UNKNOWN", now, "forwarded without a confirmed result")
                    logger.warning("unknown execution client_order_id=%s", fields["client_order_id"])
                    return {"decision": "duplicate", "claim_status": "UNKNOWN", "durable": True}
                logger.info("duplicate claim rejected client_order_id=%s status=%s", fields["client_order_id"], status)
                return {"decision": "duplicate", "claim_status": status, "durable": True}
    except Exception:
        logger.warning("persistent store failure during claim")
        return {"decision": "unavailable", "claim_status": "UNKNOWN", "durable": True}


def _evidence(connection, client_order_id: str) -> str:
    fill = connection.execute(
        "SELECT 1 FROM fills WHERE client_order_id = %s LIMIT 1",
        (client_order_id,),
    ).fetchone()
    if fill:
        return "filled"
    hold = connection.execute(
        "SELECT 1 FROM order_hold WHERE client_order_id = %s AND state = 'working' LIMIT 1",
        (client_order_id,),
    ).fetchone()
    if hold:
        return "working"
    return ""


def _mark(connection, client_order_id: str, status: str, now: datetime, reason: str) -> None:
    connection.execute(
        """
        UPDATE webhook_claims
        SET claim_status = %s, last_updated_at = %s, error_reason = %s
        WHERE client_order_id = %s
        """,
        (status, now, reason, client_order_id),
    )


def _settle_db(client_order_id: str, status: str, error_reason: str, execution_reference: str) -> None:
    from app.execution.strategy_lots import connect

    with connect() as connection:
        updated = connection.execute(
            """
            UPDATE webhook_claims
            SET claim_status = %s,
                last_updated_at = %s,
                error_reason = %s,
                execution_reference = %s
            WHERE client_order_id = %s
            """,
            (status, datetime.now(timezone.utc), error_reason, execution_reference, client_order_id),
        )
        connection.commit()
        if updated.rowcount != 1:
            raise SettleError("claim settlement missed the durable row")
    if status == "UNKNOWN":
        from app.execution.claim_recovery import note_unknown

        row_strategy = ""
        try:
            from app.execution.strategy_lots import connect

            with connect() as connection:
                found = connection.execute(
                    "SELECT strategy_id FROM webhook_claims WHERE client_order_id = %s",
                    (client_order_id,),
                ).fetchone()
                row_strategy = "" if found is None else found[0]
        except Exception:
            row_strategy = ""
        note_unknown(client_order_id, row_strategy, error_reason or "unknown")


def _lookup_db(strategy_id: str, client_order_id: str) -> dict:
    from app.execution.router import load_strategies
    from app.execution.strategy_lots import connect, load_venue

    try:
        with connect() as connection:
            claim_row = None
            if client_order_id:
                claim_row = connection.execute(
                    """
                    SELECT claim_status, strategy_id, action, error_reason
                    FROM webhook_claims WHERE client_order_id = %s
                    """,
                    (client_order_id,),
                ).fetchone()
            pending = []
            if strategy_id:
                pending = connection.execute(
                    """
                    SELECT client_order_id, action, claim_status
                    FROM webhook_claims
                    WHERE strategy_id = %s AND claim_status = ANY(%s)
                    """,
                    (strategy_id, list(OPEN_STATUSES)),
                ).fetchall()
            holds = []
            if strategy_id:
                holds = connection.execute(
                    """
                    SELECT client_order_id, action, state
                    FROM order_hold
                    WHERE strategy_id = %s AND state = 'working'
                    """,
                    (strategy_id,),
                ).fetchall()
    except Exception:
        logger.warning("lookup failure database")
        return _unavailable("database")
    position_known = False
    position_open = None
    if strategy_id:
        try:
            strategy = load_strategies()[strategy_id]
            quantity = load_venue(strategy.venue).get(strategy_id)
            position_known = True
            position_open = bool(quantity and quantity > 0)
        except Exception:
            return _unavailable("position")
    state = "FLAT_CONFIRMED"
    if not strategy_id or not position_known:
        state = "LOOKUP_UNAVAILABLE"
    elif any(row[2] == "UNKNOWN" for row in pending) or (claim_row and claim_row[0] == "UNKNOWN"):
        state = "EXECUTION_UNKNOWN"
    elif any(row[1] in EXIT_ACTIONS for row in pending) or any(row[1] in EXIT_ACTIONS for row in holds):
        state = "EXIT_PENDING"
    elif pending or holds:
        state = "ORDER_PENDING"
    elif position_open:
        state = "POSITION_OPEN"
    elif claim_row and claim_row[0] in OPEN_STATUSES:
        state = "EXECUTION_UNKNOWN"
    entry_allowed = state == "FLAT_CONFIRMED"
    return {
        "ok": state != "LOOKUP_UNAVAILABLE",
        "state": state,
        "entry_allowed": entry_allowed,
        "durable": True,
        "strategy_id": strategy_id or None,
        "client_order_id": client_order_id or None,
        "claim_status": None if claim_row is None else claim_row[0],
        "position_known": position_known,
        "position_open": position_open,
        "pending_orders": len(pending) + len(holds),
        "source": "signal_nexus_core",
    }


def _unavailable(reason: str) -> dict:
    return {
        "ok": False,
        "state": "LOOKUP_UNAVAILABLE",
        "entry_allowed": False,
        "durable": True,
        "reason": reason,
        "position_known": False,
        "position_open": None,
        "source": "signal_nexus_core",
    }


def _claim_remote(fields: dict) -> dict:
    from app.execution.handoff import RemoteError, send

    try:
        payload = send("POST", "/api/execution-claim", fields, timeout=10.0, label="claim")
    except RemoteError:
        logger.warning("persistent store failure during remote claim")
        return {"decision": "unavailable", "claim_status": "UNKNOWN", "durable": True}
    decision = payload.get("decision")
    if decision not in {"acquired", "resume", "duplicate", "conflict", "unavailable"}:
        return {"decision": "unavailable", "claim_status": "UNKNOWN", "durable": True}
    return payload


def _settle_remote(client_order_id: str, status: str, error_reason: str, execution_reference: str) -> None:
    from app.execution.handoff import RemoteError, send

    try:
        payload = send(
            "POST",
            "/api/execution-claim/settle",
            {
                "client_order_id": client_order_id,
                "status": status,
                "error_reason": error_reason,
                "execution_reference": execution_reference,
            },
            timeout=10.0,
            label="claim",
        )
    except RemoteError as exc:
        logger.warning(
            "persistent store failure during remote settle client_order_id=%s status=%s",
            client_order_id,
            status,
        )
        raise SettleError("claim settlement failed") from exc
    if payload.get("status") != "recorded":
        logger.warning(
            "remote settle was not recorded client_order_id=%s status=%s",
            client_order_id,
            status,
        )
        raise SettleError("claim settlement was not recorded")


def _lookup_remote(strategy_id: str, client_order_id: str) -> dict:
    from app.execution.handoff import RemoteError, send
    from urllib.parse import urlencode

    query = urlencode({key: value for key, value in (("strategy_id", strategy_id), ("client_order_id", client_order_id)) if value})
    try:
        return send("GET", "/api/execution-lookup" + (f"?{query}" if query else ""), None, timeout=10.0, label="lookup")
    except RemoteError:
        return _unavailable("analytics")
