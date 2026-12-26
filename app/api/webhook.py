import contextvars
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from threading import Thread
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.analytics.schema import AUDIT_KINDS
from app.core.config import bar_time_within_window, execution_mode, kill_switch_enabled
from app.core.security import analytics_secret_matches, webhook_secret_matches
from app.execution.dedup import claim, settle
from app.execution.dispatch import execute_order
from app.execution.order_executor import public_order_error
from app.execution.router import (
    Deployment,
    RegistryRejection,
    Strategy,
    load_strategies,
    rejection_reason,
    route,
    targets_for,
)
from app.notifications.discord import (
    AuditMessage,
    duplicate_discarded,
    order_accepted,
    order_failed,
    order_not_sent,
    order_planned,
    order_success,
    sell_resend_skipped,
    send_audit,
    signal_received,
    validation_rejected,
)

router = APIRouter()


class AuditCopyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    strategy: str = ""
    symbol: str = ""
    reason: str = ""
    venue: str = ""
    content: str = Field(min_length=1, max_length=2000)
    deliver_only: bool = False

    @field_validator("kind")
    @classmethod
    def known_kind(cls, value: str) -> str:
        if value not in AUDIT_KINDS:
            raise ValueError("kind is invalid")
        return value


def _presented_secret(authorization: str | None) -> str:
    if not authorization:
        return ""
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return ""
    return token.strip()


@router.get("/api/execution-lookup")
def execution_lookup(
    strategy_id: str = "",
    client_order_id: str = "",
    authorization: str | None = Header(default=None),
) -> dict[str, object]:
    if not webhook_secret_matches(_presented_secret(authorization)):
        raise HTTPException(status_code=401, detail="unauthorized")
    from app.execution.durable_claim import durable_configured, lookup as durable_lookup

    if durable_configured():
        return durable_lookup(strategy_id, client_order_id)
    from app.execution.delivery_store import lookup
    from app.execution.strategy_lots import configured, load_venue
    from app.execution.router import load_strategies

    claimed = lookup(client_order_id) if client_order_id else None
    position_open = None
    position_known = False
    if strategy_id:
        try:
            strategy = load_strategies()[strategy_id]
        except Exception:
            strategy = None
        if strategy is not None and configured():
            try:
                quantity = load_venue(strategy.venue).get(strategy_id)
                position_known = True
                position_open = bool(quantity and quantity > 0)
            except Exception:
                position_known = False
                position_open = None
    return {
        "ok": True,
        "client_order_id": client_order_id or None,
        "claimed": claimed is not None,
        "claim": claimed,
        "strategy_id": strategy_id or None,
        "position_known": position_known,
        "position_open": position_open,
        "durable": False,
        "state": "LOOKUP_UNAVAILABLE",
        "entry_allowed": False,
        "source": "signal_nexus_core",
    }


@router.post("/api/audit-copies")
def accept_audit_copy(
    body: AuditCopyIn,
    authorization: str | None = Header(default=None),
) -> dict[str, str]:
    if not analytics_secret_matches(_presented_secret(authorization)):
        raise HTTPException(status_code=401, detail="unauthorized")
    if body.deliver_only:
        from app.notifications.discord import discord_copy

        status, detail = discord_copy(body.content)
        return {"status": "ok", "discord_status": status, "discord_detail": detail}
    send_audit(
        AuditMessage(
            body.content,
            kind=body.kind,
            strategy=body.strategy,
            symbol=body.symbol,
            reason=body.reason,
            venue=body.venue,
        )
    )
    return {"status": "ok"}


class WebhookPayload(BaseModel):
    secret: str = Field(min_length=1)
    strategy_id: str = Field(min_length=1)
    symbol: str = Field(min_length=1)
    action: Literal["BUY", "SELL", "STOP", "SHORT", "COVER", "LONG", "FLAT"]
    bar_time: str = Field(min_length=1)
    client_order_id: str = Field(min_length=1)
    exit_bar_close: str | None = None
    close: str | None = None

    @field_validator("bar_time")
    @classmethod
    def bar_time_is_iso8601(cls, value: str) -> str:
        _parse_time(value, "bar_time")
        return value

    @field_validator("exit_bar_close")
    @classmethod
    def exit_bar_close_is_iso8601(cls, value: str | None) -> str | None:
        if value is not None:
            _parse_time(value, "exit_bar_close")
        return value

    @field_validator("close")
    @classmethod
    def close_is_positive_price(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        try:
            price = Decimal(text)
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("close must be a positive price") from exc
        if price <= 0:
            raise ValueError("close must be a positive price")
        return format(price, "f")

    @model_validator(mode="after")
    def exit_bar_close_only_on_sell(self) -> "WebhookPayload":
        if self.exit_bar_close is not None and self.action not in ("SELL", "STOP"):
            raise ValueError("exit_bar_close is only accepted with SELL or STOP")
        return self

    def exit_bar_close_ms(self) -> int | None:
        if self.exit_bar_close is None:
            return None
        return int(_parse_time(self.exit_bar_close, "exit_bar_close").timestamp() * 1000)


def _parse_time(value: str, name: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{name} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _public_validation_errors(exc: ValidationError) -> list[dict[str, object]]:
    errors: list[dict[str, object]] = []
    for error in exc.errors():
        item: dict[str, object] = {
            "loc": error["loc"],
            "msg": error["msg"],
            "type": error["type"],
        }
        if "secret" not in error["loc"]:
            item["input"] = error.get("input")
        errors.append(item)
    return errors


def _strategy_label(body: dict[str, object]) -> str:
    strategy_id = body.get("strategy_id")
    if isinstance(strategy_id, str):
        return strategy_id
    return ""


def _settle_claim(tasks, body, payload, durable_settle, status: str, error_reason: str = ""):
    from app.execution.durable_claim import SettleError

    try:
        durable_settle(payload.client_order_id, status, error_reason=error_reason)
        return None
    except SettleError:
        try:
            durable_settle(payload.client_order_id, "UNKNOWN", error_reason="settlement failed")
        except SettleError:
            pass
        _notify(tasks, order_failed(payload.strategy_id, "durable settlement failed"))
        return JSONResponse(status_code=503, content={"detail": "durable settlement failed"})


def _reject(
    tasks: BackgroundTasks,
    body: dict[str, object] | None,
    reason: str,
    detail: object,
) -> JSONResponse:
    strategy = _strategy_label(body) if body is not None else ""
    tasks.add_task(send_audit, validation_rejected(strategy, reason))
    return JSONResponse(status_code=422, content={"detail": detail})


def _validation_reason(exc: ValidationError) -> str:
    parts: list[str] = []
    for error in exc.errors():
        if "secret" in error["loc"]:
            parts.append("secret is invalid")
            continue
        location = ".".join(str(item) for item in error["loc"])
        parts.append(f"{location}: {error['msg']}")
    return "; ".join(parts) or "invalid payload"


def _execute_live(strategy, action, client_order_id, strategies, exit_bar_close_ms):
    return execute_order(strategy, action, client_order_id, exit_bar_close_ms)


def _client_filled(venue: str, client_order_id: str) -> bool:
    from app.execution.strategy_lots import client_order_filled

    return client_order_filled(venue, client_order_id)


def _overall(rows: list[dict[str, str]]) -> str:
    statuses = {row["status"] for row in rows}
    if len(statuses) == 1:
        return rows[0]["status"]
    return "partial"


def _start_follow_up(follow_up) -> None:
    Thread(target=follow_up, daemon=True).start()


def _notify(tasks: BackgroundTasks | None, message) -> None:
    if tasks is None:
        send_audit(message)
        return
    tasks.add_task(send_audit, message)


def _run_deployment(
    tasks: BackgroundTasks | None,
    payload: WebhookPayload,
    strategy: Strategy,
    deployment: Deployment,
) -> dict[str, str]:
    venue = deployment.venue
    size_quote = deployment.size_quote
    bound = strategy.bound(deployment)
    received = signal_received(payload.strategy_id, payload.symbol, payload.action, size_quote, venue=venue)
    _offer_stage(payload, deployment, "targeted", "targeted")
    if kill_switch_enabled():
        settle(payload.client_order_id, deployment.venue, retry=False)
        _notify(tasks, received)
        _notify(
            tasks,
            order_not_sent(
                payload.strategy_id,
                payload.symbol,
                payload.action,
                size_quote,
                "KILL_SWITCH",
                venue=venue,
            ),
        )
        _offer_stage(payload, deployment, "killed", "killed", reason_text="KILL_SWITCH")
        return {"venue": deployment.venue, "status": "killed"}
    if execution_mode() != "live":
        settle(payload.client_order_id, deployment.venue, retry=False)
        _notify(tasks, received)
        _notify(
            tasks,
            order_planned(payload.strategy_id, payload.symbol, payload.action, size_quote, venue=venue),
        )
        _offer_stage(payload, deployment, "dry_run", "dry_run")
        return {"venue": deployment.venue, "status": "dry_run"}
    _notify(tasks, received)
    result = None
    from app.execution.live import closing_order

    for attempt in (1, 2):
        try:
            with closing_order(payload.client_order_id):
                result = _execute_live(
                    bound,
                    payload.action,
                    payload.client_order_id,
                    load_strategies(),
                    payload.exit_bar_close_ms(),
                )
            break
        except Exception as exc:
            text = public_order_error(exc)
            timed_out = "timeout" in text.lower()
            if timed_out and attempt == 1 and _client_filled(venue, payload.client_order_id):
                settle(payload.client_order_id, deployment.venue, retry=False)
                _notify(
                    tasks,
                    order_success(
                        payload.strategy_id,
                        payload.symbol,
                        payload.action,
                        size_quote,
                        "filled",
                        venue=venue,
                    ),
                )
                _offer_stage(payload, deployment, "filled", "filled")
                return {"venue": deployment.venue, "status": "filled"}
            if timed_out and attempt == 1:
                continue
            if timed_out:
                settle(payload.client_order_id, deployment.venue, retry=True)
                from app.execution.close_retry import note_if_unfinished
                from app.execution.live import LiveResult

                note_if_unfinished(
                    bound,
                    payload.action,
                    LiveResult("not_sent", False, "order result unknown"),
                    payload.client_order_id,
                )
                _notify(
                    tasks,
                    order_not_sent(
                        payload.strategy_id,
                        payload.symbol,
                        payload.action,
                        size_quote,
                        "order result unknown",
                        venue=venue,
                    ),
                )
                _offer_stage(payload, deployment, "result_unknown", "result_unknown", reason_text="order result unknown")
                return {"venue": deployment.venue, "status": "not_sent"}
            settle(payload.client_order_id, deployment.venue, retry=False)
            _notify(tasks, order_failed(payload.strategy_id, text, venue=venue))
            _offer_stage(payload, deployment, "order_failed", "order_failed", reason_text=text)
            return {"venue": deployment.venue, "status": "order_failed"}
    if result is None:
        _offer_stage(payload, deployment, "not_sent", "not_sent")
        return {"venue": deployment.venue, "status": "not_sent"}
    if result.follow_up is not None:
        _notify(
            None,
            order_accepted(payload.strategy_id, payload.symbol, payload.action, venue=venue),
        )
        follow_up = result.follow_up
        client_order_id = payload.client_order_id
        strategy_id = payload.strategy_id

        def watched() -> None:
            from app.execution.live import closing_order

            try:
                with closing_order(client_order_id):
                    follow_up()
            except Exception as exc:
                send_audit(order_failed(strategy_id, public_order_error(exc), venue=venue))
                from app.execution.close_retry import note_if_unfinished
                from app.execution.live import LiveResult

                note_if_unfinished(
                    bound,
                    payload.action,
                    LiveResult("order_failed", True, public_order_error(exc)),
                    client_order_id,
                )
            finally:
                settle(client_order_id, venue, retry=False)

        _start_follow_up(watched)
        _offer_stage(payload, deployment, "accepted", "accepted")
        return {"venue": deployment.venue, "status": "accepted"}
    if result.resend_skipped:
        settle(payload.client_order_id, deployment.venue, retry=True)
        _notify(
            tasks,
            sell_resend_skipped(
                payload.strategy_id,
                payload.symbol,
                result.reason,
                payload.exit_bar_close or "",
                venue=venue,
            ),
        )
        _offer_stage(payload, deployment, "resend_skipped", "not_sent", reason_text=result.reason)
        return {"venue": deployment.venue, "status": "not_sent"}
    if not result.sent:
        settle(payload.client_order_id, deployment.venue, retry=True)
        _notify(
            tasks,
            order_not_sent(
                payload.strategy_id,
                payload.symbol,
                payload.action,
                size_quote,
                result.reason,
                venue=venue,
            ),
        )
        _offer_stage(payload, deployment, "not_sent", "not_sent", reason_text=result.reason)
        return {"venue": deployment.venue, "status": "not_sent"}
    if result.status == "order_failed":
        settle(payload.client_order_id, deployment.venue, retry=False)
        _notify(tasks, order_failed(payload.strategy_id, result.reason, venue=venue))
        _offer_stage(payload, deployment, "order_failed", "order_failed", reason_text=result.reason)
        return {"venue": deployment.venue, "status": "order_failed"}
    settle(payload.client_order_id, deployment.venue, retry=False)
    _notify(
        tasks,
        order_success(
            payload.strategy_id,
            payload.symbol,
            payload.action,
            size_quote,
            result.status,
            result.average,
            venue=venue,
            realized=result.realized,
        ),
    )
    stage = "filled" if result.status == "filled" else "accepted"
    _offer_stage(payload, deployment, stage, result.status)
    return {"venue": deployment.venue, "status": result.status}


def _run_chosen(payload: WebhookPayload, strategy: Strategy, chosen: list[Deployment]) -> list[dict[str, str]]:
    if len(chosen) <= 1:
        return [_run_deployment(None, payload, strategy, deployment) for deployment in chosen]
    with ThreadPoolExecutor(max_workers=len(chosen)) as pool:
        running = []
        for deployment in chosen:
            ctx = contextvars.copy_context()
            running.append(pool.submit(ctx.run, _run_deployment, None, payload, strategy, deployment))
        return [item.result() for item in running]


def _accepted(targets: tuple[Deployment, ...], chosen: list[Deployment]) -> dict[str, object]:
    if len(targets) == 1:
        return {"status": "accepted"}
    return {
        "status": "accepted",
        "venues": [{"venue": deployment.venue, "status": "accepted"} for deployment in chosen],
    }


def _offer_receipt(receipt: dict) -> bool:
    from app.execution.signal_journal import enabled, mark_receipt_post_failed, offer

    receipt_id = str(receipt.get("receipt_id") or "")
    if not enabled():
        from app.execution.signal_journal import logger as journal_logger

        journal_logger.warning("signal receipt was not offered")
        mark_receipt_post_failed(receipt_id)
        return False
    try:
        offered = offer(receipt)
    except Exception:
        from app.execution.signal_journal import logger as journal_logger

        journal_logger.warning("signal receipt was not offered")
        mark_receipt_post_failed(receipt_id)
        return False
    if not offered:
        mark_receipt_post_failed(receipt_id)
        return False
    return True


def _offer_stage(payload, deployment, stage: str, outcome: str, reason_text: str | None = None) -> None:
    from app.execution.signal_journal import current_receipt_id, offer_event

    try:
        offer_event(
            {
                "stage": stage,
                "outcome": outcome,
                "venue": deployment.venue,
                "strategy_id": payload.strategy_id,
                "size_quote": deployment.size_quote,
                "reason_text": reason_text,
                "source": "webhook_execution",
                "receipt_id": current_receipt_id(),
            }
        )
    except Exception:
        from app.execution.signal_journal import logger as journal_logger

        journal_logger.warning("signal event was not offered")
        return


def _receipt(body: dict, outcome: str, **extra: object) -> dict:
    from app.execution.signal_journal import current_receipt_id

    stored = {key: value for key, value in body.items() if key != "secret"}
    from app.execution.config_receipt import current_loaded_receipt

    strategy_id = extra.get("strategy_id") or stored.get("strategy_id")
    venue = extra.get("venue") or stored.get("venue")
    loaded = current_loaded_receipt(strategy_id, venue)
    receipt = {
        "outcome": outcome,
        "body": stored,
        "receipt_id": current_receipt_id() or str(uuid4()),
        "correlation_id": current_receipt_id() or None,
        "config_version_id": extra.pop("config_version_id", None) or (loaded or {}).get("config_version_id") or "unknown",
        "strategy_version": extra.pop("strategy_version", None)
        or (loaded or {}).get("strategy_definition_version")
        or (loaded or {}).get("strategy_version")
        or "unknown",
        "strategy_definition_version": extra.pop("strategy_definition_version", None)
        or (loaded or {}).get("strategy_definition_version")
        or (loaded or {}).get("strategy_version")
        or "unknown",
        "definition_resolution": extra.pop("definition_resolution", None)
        or (loaded or {}).get("definition_resolution")
        or "unknown",
        "venue": venue or (loaded or {}).get("venue") or "unknown",
    }
    receipt.update(extra)
    if outcome == "rejected" and not receipt.get("reject_stage"):
        receipt["reject_stage"] = "unknown"
    return receipt


@router.post("/webhook")
async def receive_webhook(request: Request, tasks: BackgroundTasks) -> dict[str, object]:
    try:
        body = await request.json()
    except Exception:
        return _reject(tasks, None, "invalid json", "invalid json")
    if not isinstance(body, dict):
        return _reject(tasks, None, "payload must be an object", "payload must be an object")
    provided_secret = body.get("secret")
    if "secret" in body and (
        not isinstance(provided_secret, str) or not webhook_secret_matches(provided_secret)
    ):
        raise HTTPException(status_code=401, detail="unauthorized")
    receipt: dict = {}
    from app.execution.signal_journal import (
        begin_event_buffer,
        bind_receipt_id,
        discard_event_buffer,
        flush_event_buffer,
        reset_receipt_id,
    )

    receipt_token = bind_receipt_id(str(uuid4()))
    begin_event_buffer()
    try:
        if "size" in body:
            receipt = _receipt(body, "rejected", reject_reason="size is not accepted", reject_stage="strategy_validation")
            return _reject(tasks, body, "size is not accepted", "size is not accepted")
        if "size_quote" in body:
            receipt = _receipt(body, "rejected", reject_reason="size_quote is not accepted", reject_stage="strategy_validation")
            return _reject(tasks, body, "size_quote is not accepted", "size_quote is not accepted")
        try:
            payload = WebhookPayload.model_validate(body)
        except ValidationError as exc:
            receipt = _receipt(body, "rejected", reject_reason=_validation_reason(exc), reject_stage="strategy_validation")
            return _reject(tasks, body, _validation_reason(exc), _public_validation_errors(exc))
        if not bar_time_within_window(_parse_time(payload.bar_time, "bar_time")):
            receipt = _receipt(
                body,
                "rejected",
                reject_reason="bar_time is outside the accepted window",
                reject_stage="strategy_validation",
            )
            return _reject(
                tasks,
                body,
                "bar_time is outside the accepted window",
                "bar_time is outside the accepted window",
            )
        try:
            strategy = route(payload.strategy_id, payload.symbol)
        except RegistryRejection as exc:
            receipt = _receipt(body, "rejected", reject_reason=exc.reason, reject_stage="strategy_validation")
            return _reject(tasks, body, exc.reason, exc.reason)
        blocked = rejection_reason(strategy, payload.action)
        if blocked is not None:
            receipt = _receipt(body, "rejected", reject_reason=blocked, reject_stage="venue_validation")
            return _reject(tasks, body, blocked, blocked)
        if payload.close is not None:
            from app.analytics.signal_time import remember_signal_close

            remember_signal_close(payload.client_order_id, payload.close)
        from app.execution.entry_admission import wp9b_entry_block_reason
        from app.execution.position_lifecycle import clear_inflight, note_inflight
        from app.execution.wp9b_flags import is_entry, lifecycle_enabled

        blocked = wp9b_entry_block_reason(strategy, payload.action)
        if blocked is not None:
            receipt = _receipt(body, "rejected", reject_reason=blocked, reject_stage="risk_gate")
            return _reject(tasks, body, blocked, blocked)
        if lifecycle_enabled() and is_entry(payload.action):
            note_inflight(payload.strategy_id, payload.client_order_id)
        targets = targets_for(strategy, payload.action)
        from app.execution.durable_claim import claim as durable_claim
        from app.execution.durable_claim import durable_configured, payload_hash, settle as durable_settle

        digest = payload_hash(payload.strategy_id, payload.symbol, payload.action, payload.client_order_id)
        durable = durable_configured()
        if durable:
            claimed = durable_claim(
                client_order_id=payload.client_order_id,
                strategy_id=payload.strategy_id,
                execution_id=payload.strategy_id,
                action=payload.action,
                payload_hash=digest,
            )
            if claimed.get("decision") == "unavailable":
                receipt = _receipt(body, "rejected", reject_reason="durable claim unavailable", reject_stage="order_preparation")
                return _reject(tasks, body, "durable claim unavailable", "durable claim unavailable")
            if claimed.get("decision") == "conflict":
                receipt = _receipt(body, "rejected", reject_reason="client_order_id payload conflict", reject_stage="order_preparation")
                return _reject(tasks, body, "client_order_id payload conflict", "client_order_id payload conflict")
            if claimed.get("decision") not in {"acquired", "resume"}:
                receipt = _receipt(body, "duplicate", strategy_id=payload.strategy_id, client_order_id=payload.client_order_id)
                return {"status": "duplicate"}
            chosen = list(targets)
        else:
            chosen = None
        runnable = claim(payload.client_order_id, [deployment.venue for deployment in targets])
        if chosen is None:
            chosen = [deployment for deployment in targets if deployment.venue in runnable]
        fields = {
            "strategy_id": payload.strategy_id,
            "symbol": payload.symbol,
            "action": payload.action,
            "bar_time": payload.bar_time,
            "exit_bar_close": payload.exit_bar_close,
            "client_order_id": payload.client_order_id,
            "execution_mode": execution_mode(),
            "kill_switch": kill_switch_enabled(),
        }
        if durable and chosen:
            failed = _settle_claim(tasks, body, payload, durable_settle, "FORWARDED")
            if failed is not None:
                receipt = _receipt(body, "rejected", reject_reason="durable settlement failed", reject_stage="order_preparation")
                return failed
        if not chosen:
            receipt = _receipt(body, "duplicate", **fields)
            tasks.add_task(
                send_audit,
                duplicate_discarded(
                    payload.strategy_id,
                    payload.symbol,
                    payload.action,
                    targets[0].size_quote,
                    venue=targets[0].venue if len(targets) == 1 else None,
                ),
            )
            return {"status": "duplicate"}
        # 一通の会場は同時に出す。監査が揃うまで受付は返さない。
        rows = _run_chosen(payload, strategy, chosen)
        if durable:
            statuses = {row.get("status") for row in rows}
            if statuses <= {"filled", "dry_run"}:
                settle_status, settle_reason = "EXECUTION_CONFIRMED", ""
            elif "accepted" in statuses:
                settle_status, settle_reason = "ACCEPTED", ""
            elif statuses & {"order_failed", "not_sent", "killed", "rejected"}:
                settle_status, settle_reason = "EXECUTION_FAILED", ",".join(sorted(statuses))
            else:
                settle_status, settle_reason = "UNKNOWN", ",".join(sorted(str(item) for item in statuses))
            failed = _settle_claim(tasks, body, payload, durable_settle, settle_status, settle_reason)
            if failed is not None:
                receipt = _receipt(body, "rejected", reject_reason="durable settlement failed", reject_stage="order_preparation")
                return failed
        from app.execution.delivery_store import remember, lookup

        prior = lookup(payload.client_order_id) or {}
        prior["execution"] = rows
        prior["strategy_id"] = payload.strategy_id
        prior["action"] = payload.action
        remember(payload.client_order_id, prior)
        if lifecycle_enabled() and is_entry(payload.action):
            clear_inflight(payload.strategy_id, payload.client_order_id)
        receipt = _receipt(body, "accepted", **fields)
        if len(targets) == 1:
            if execution_mode() == "live" and not kill_switch_enabled():
                return {"status": "accepted"}
            return {"status": rows[0]["status"]}
        if execution_mode() == "live" and not kill_switch_enabled():
            return _accepted(targets, chosen)
        return {"status": _overall(rows), "venues": rows}
    finally:
        if receipt:
            offered = _offer_receipt(receipt)
            try:
                if offered:
                    flush_event_buffer()
                else:
                    discard_event_buffer("receipt_not_offered")
            except Exception:
                from app.execution.signal_journal import logger as journal_logger

                journal_logger.warning("signal event was not offered")
        else:
            try:
                discard_event_buffer("receipt_absent")
            except Exception:
                pass
        try:
            reset_receipt_id(receipt_token)
        except Exception:
            pass
        try:
            from app.execution.position_lifecycle import clear_inflight
            from app.execution.wp9b_flags import is_entry, lifecycle_enabled

            payload_obj = locals().get("payload")
            if payload_obj is not None and lifecycle_enabled() and is_entry(payload_obj.action):
                clear_inflight(payload_obj.strategy_id, payload_obj.client_order_id)
        except Exception:
            pass
