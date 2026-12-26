"""Signal journal outside the webhook request path.

The request may only call offer(), which is put_nowait. Spool files, fsync,
and the analytics HTTP call run on this module's background threads.
"""

import hashlib
import json
import logging
import os
import queue
import threading
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

logger = logging.getLogger(__name__)

_enabled = False
_state_lock = threading.Lock()
_queue: queue.Queue = queue.Queue(maxsize=256)
_seq = 0
_seq_lock = threading.Lock()
_started = False
_flag_client = None
_flag_client_lock = threading.Lock()
_post_client_holder = None
_post_client_lock = threading.Lock()
_APP_VERSION = "signal-nexus"
_receipt_id: ContextVar[str] = ContextVar("rp_receipt_id", default="")
_buffer_events: ContextVar[bool] = ContextVar("rp_buffer_events", default=False)
_EVENT_BUFFERS: dict[str, list[dict]] = {}
_EVENT_BUFFER_LOCK = threading.Lock()


class ReceiptMissing(RuntimeError):
    """Raised when an event is stored without its receipt row."""


EVENT_STAGES = {
    "targeted",
    "killed",
    "dry_run",
    "admission_blocked",
    "not_sent",
    "resend_skipped",
    "accepted",
    "filled",
    "order_failed",
    "result_unknown",
    "follow_up_failed",
}
REJECT_STAGES = {
    "strategy_validation",
    "venue_validation",
    "risk_gate",
    "order_preparation",
    "exchange_rejection",
    "unknown",
}
_EVENT_SEQ = 0
_EVENT_SEQ_LOCK = threading.Lock()
_SEEN_EVENTS: set[tuple[str, str, str]] = set()
_SEEN_LOCK = threading.Lock()
_FAILED_RECEIPTS: set[str] = set()
_FAILED_RECEIPT_LOCK = threading.Lock()


def reset_receipt_post_state() -> None:
    with _FAILED_RECEIPT_LOCK:
        _FAILED_RECEIPTS.clear()


def mark_receipt_post_failed(receipt_id: str) -> None:
    if receipt_id:
        with _FAILED_RECEIPT_LOCK:
            _FAILED_RECEIPTS.add(receipt_id)


def receipt_post_failed(receipt_id: str) -> bool:
    if not receipt_id:
        return False
    with _FAILED_RECEIPT_LOCK:
        return receipt_id in _FAILED_RECEIPTS


def enabled() -> bool:
    with _state_lock:
        return _enabled


def set_enabled(value: bool) -> None:
    global _enabled
    with _state_lock:
        _enabled = value is True


def use_queue(replacement: queue.Queue) -> None:
    global _queue
    _queue = replacement


def bind_receipt_id(value: str):
    return _receipt_id.set(value or "")


def reset_receipt_id(token) -> None:
    _receipt_id.reset(token)


def current_receipt_id() -> str:
    return _receipt_id.get() or ""


def begin_event_buffer() -> None:
    receipt_id = current_receipt_id()
    if not receipt_id:
        return
    with _EVENT_BUFFER_LOCK:
        _EVENT_BUFFERS[receipt_id] = []
    _buffer_events.set(True)


def flush_event_buffer() -> None:
    receipt_id = current_receipt_id()
    with _EVENT_BUFFER_LOCK:
        rows = _EVENT_BUFFERS.pop(receipt_id, [])
    _buffer_events.set(False)
    for row in rows:
        offer(row)


def discard_event_buffer(reason: str = "receipt_absent") -> None:
    receipt_id = current_receipt_id()
    with _EVENT_BUFFER_LOCK:
        rows = _EVENT_BUFFERS.pop(receipt_id, [])
    _buffer_events.set(False)
    if not enabled():
        if rows:
            logger.warning("signal event was not offered")
        return
    for row in rows:
        dropped = dict(row)
        dropped["journal_kind"] = "signal_event_drop"
        dropped["drop_reason"] = reason
        dropped.setdefault("receipt_id", receipt_id)
        if not offer(dropped):
            logger.warning("signal event drop was not offered")


def offer(event: dict) -> bool:
    try:
        _queue.put_nowait(event)
        return True
    except queue.Full:
        logger.warning("signal journal queue was full")
        return False
    except Exception:
        logger.warning("signal journal was not offered")
        return False


def offer_event(event: dict) -> None:
    stored = dict(event)
    stored["journal_kind"] = "signal_event"
    stored.setdefault("receipt_id", current_receipt_id())
    receipt_id = str(stored.get("receipt_id") or "")
    # 受信中の receipt に紐づく段階は、flag の一時失敗でも捨てない。
    if _buffer_events.get() and receipt_id:
        with _EVENT_BUFFER_LOCK:
            held = _EVENT_BUFFERS.get(receipt_id)
            if held is not None:
                held.append(stored)
                return
    if not enabled():
        logger.warning("signal event was not offered")
        return
    offer(stored)


def poll_once(fetch) -> None:
    try:
        status, body = fetch()
    except Exception:
        set_enabled(False)
        return
    if status != 200 or not isinstance(body, dict) or set(body) != {"enabled"}:
        set_enabled(False)
        return
    set_enabled(body.get("enabled") is True)


def watch_flag(sleeper, fetch) -> None:
    while True:
        poll_once(fetch)
        sleeper(5)


def contains_secret(value) -> bool:
    if isinstance(value, dict):
        if "secret" in value:
            return True
        return any(contains_secret(item) for item in value.values())
    if isinstance(value, list):
        return any(contains_secret(item) for item in value)
    return False


def redact(value):
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items() if key != "secret"}
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def prepare(event: dict) -> dict:
    body = event.get("body")
    if not isinstance(body, dict):
        body = {}
    redacted = redact(body)
    canonical = json.dumps(redacted, sort_keys=True, separators=(",", ":"), default=str).encode()
    truncated = len(canonical) > 8192
    stored = redact({"raw": canonical[:8192].decode(errors="replace")}) if truncated else redacted
    action = str(event.get("action") or redacted.get("action") or "")
    strategy_id = event.get("strategy_id") or redacted.get("strategy_id")
    bar_time = event.get("bar_time") or redacted.get("bar_time")
    exit_bar = event.get("exit_bar_close") or redacted.get("exit_bar_close")
    if action in {"SELL", "STOP", "EXIT"} and exit_bar:
        signal_key = f"{strategy_id}|EXIT|{exit_bar}"
    elif strategy_id and bar_time:
        signal_key = f"{strategy_id}|ENTRY|{bar_time}"
    else:
        signal_key = None
    mode = event.get("execution_mode")
    if mode not in {"live", "dry_run"}:
        mode = "live" if os.environ.get("EXECUTION_MODE") == "live" else "dry_run"
    outcome = event.get("outcome")
    if outcome not in {"accepted", "rejected", "duplicate"}:
        outcome = "rejected"
    return {
        "receipt_id": str(event.get("receipt_id") or uuid4()),
        "producer_id": os.environ.get("RESEARCH_PRODUCER_ID", "render"),
        "producer_seq": _next_seq(),
        "received_at": datetime.now(timezone.utc).isoformat(),
        "body_redacted": stored,
        "body_truncated": truncated,
        "body_sha256": hashlib.sha256(canonical).hexdigest(),
        "strategy_id": strategy_id,
        "symbol": event.get("symbol") or redacted.get("symbol"),
        "action": action or None,
        "bar_time_raw": None if bar_time is None else str(bar_time),
        "exit_bar_close_raw": None if exit_bar is None else str(exit_bar),
        "client_order_id": event.get("client_order_id") or redacted.get("client_order_id"),
        "signal_key": signal_key,
        "outcome": outcome,
        "reject_stage": _receipt_reject_stage(event, outcome),
        "reject_reason": event.get("reject_reason"),
        "correlation_id": str(event.get("receipt_id") or event.get("correlation_id") or ""),
        "config_version_id": event.get("config_version_id") or "unknown",
        "strategy_version": event.get("strategy_definition_version") or event.get("strategy_version") or "unknown",
        "strategy_definition_version": event.get("strategy_definition_version") or event.get("strategy_version") or "unknown",
        "definition_resolution": event.get("definition_resolution") or "unknown",
        "venue": event.get("venue") or "unknown",
        "execution_mode": mode,
        "kill_switch": bool(event.get("kill_switch")),
        "app_version": _APP_VERSION,
        "max_bar_age_seconds": int(event.get("max_bar_age_seconds") or _max_bar_age()),
    }


def _receipt_reject_stage(event: dict, outcome: str) -> str | None:
    if outcome != "rejected":
        return event.get("reject_stage")
    stage = event.get("reject_stage")
    if stage in REJECT_STAGES:
        return str(stage)
    return "unknown"


def prepare_event(event: dict) -> dict:
    stage = str(event.get("stage") or "")
    if stage not in EVENT_STAGES:
        raise ValueError("invalid event stage")
    receipt_id = str(event.get("receipt_id") or "")
    venue = str(event.get("venue") or "")
    if not receipt_id or not venue:
        raise ValueError("event correlation is incomplete")
    recorded_at = event.get("recorded_at") or datetime.now(timezone.utc).isoformat()
    payload = {
        "event_id": str(event.get("event_id") or uuid4()),
        "receipt_id": receipt_id,
        "correlation_id": receipt_id,
        "producer_id": os.environ.get("RESEARCH_PRODUCER_ID", "render"),
        "producer_seq": _next_event_seq(),
        "recorded_at": recorded_at,
        "venue": venue,
        "stage": stage,
        "outcome": str(event.get("outcome") or stage),
        "source": str(event.get("source") or "webhook_execution"),
        "strategy_id": event.get("strategy_id"),
        "reason_code": event.get("reason_code"),
        "reason_text": event.get("reason_text"),
        "size_quote": event.get("size_quote"),
        "leverage": event.get("leverage"),
        "gate_id": event.get("gate_id"),
        "order_status": event.get("order_status"),
        "average_price": event.get("average_price"),
        "realized": event.get("realized"),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()
    payload["evidence_hash"] = hashlib.sha256(canonical).hexdigest()
    return payload


def validate_event_transition(previous_stages: list[str], stage: str) -> str | None:
    if stage not in EVENT_STAGES:
        return "invalid_stage"
    if not previous_stages and stage != "targeted":
        return "missing_stage"
    if previous_stages and previous_stages[-1] == "filled" and stage != "filled":
        return "invalid_transition"
    if stage == "filled" and "accepted" not in previous_stages and "targeted" not in previous_stages:
        return "invalid_transition"
    return None


def store_event(connection, row: dict) -> None:
    if contains_secret(row):
        raise ValueError("secret is not stored")
    payload = dict(row)
    existing = _fetchone(
        connection,
        "SELECT event_id FROM rp_signal_events WHERE event_id = %(event_id)s",
        payload,
    )
    if existing is not None:
        return
    receipt = _fetchone(
        connection,
        "SELECT receipt_id FROM rp_signal_receipts WHERE receipt_id = %(receipt_id)s",
        payload,
    )
    if receipt is None:
        raise ReceiptMissing("signal receipt is missing")
    taken = _fetchone(
        connection,
        """
        SELECT event_id FROM rp_signal_events
        WHERE producer_id = %(producer_id)s AND producer_seq = %(producer_seq)s
        """,
        payload,
    )
    if taken is not None:
        nxt = _fetchone(
            connection,
            "SELECT COALESCE(MAX(producer_seq), 0) + 1 FROM rp_signal_events WHERE producer_id = %(producer_id)s",
            payload,
        )
        if nxt is not None:
            payload["producer_seq"] = int(nxt[0])
    connection.execute(
        """
        INSERT INTO rp_signal_events (
            event_id, receipt_id, producer_id, producer_seq, recorded_at, venue, stage,
            size_quote, leverage, reason_code, reason_text, gate_id, order_status,
            average_price, realized
        )
        VALUES (
            %(event_id)s, %(receipt_id)s, %(producer_id)s, %(producer_seq)s, %(recorded_at)s,
            %(venue)s, %(stage)s, %(size_quote)s, %(leverage)s, %(reason_code)s, %(reason_text)s,
            %(gate_id)s, %(order_status)s, %(average_price)s, %(realized)s
        )
        ON CONFLICT DO NOTHING
        """,
        payload,
    )
    stored = connection.execute(
        "SELECT event_id FROM rp_signal_events WHERE event_id = %(event_id)s",
        payload,
    )
    fetchone = getattr(stored, "fetchone", None)
    if fetchone is not None and fetchone() is None:
        raise RuntimeError("signal event was not stored")


def _next_event_seq() -> int:
    global _EVENT_SEQ
    with _EVENT_SEQ_LOCK:
        _EVENT_SEQ += 1
        return _EVENT_SEQ


def version_evidence_writer_enabled() -> bool:
    return os.environ.get("SIGNAL_NEXUS_VERSION_EVIDENCE_WRITER", "").strip() == "1"


def _fetchone(connection, sql: str, params: dict):
    result = connection.execute(sql, params)
    fetchone = getattr(result, "fetchone", None)
    if fetchone is None:
        return None
    return fetchone()


def store_receipt(connection, row: dict) -> None:
    if contains_secret(row):
        raise ValueError("secret is not stored")
    from app.execution.evidence_writer import receipt_versions, writer_enabled

    payload = {
        **row,
        "body_redacted": json.dumps(row["body_redacted"], default=str),
        "config_version_id": row.get("config_version_id") or "unknown",
        "strategy_version": row.get("strategy_definition_version") or row.get("strategy_version") or "unknown",
        "strategy_definition_version": row.get("strategy_definition_version") or row.get("strategy_version") or "unknown",
    }
    if writer_enabled() or version_evidence_writer_enabled():
        payload = receipt_versions(payload)
        payload["body_redacted"] = json.dumps(row["body_redacted"], default=str)
    from app.analytics.signal_time import observed_bar_time

    payload["bar_time"] = observed_bar_time(payload.get("bar_time_raw"))
    existing = _fetchone(
        connection,
        "SELECT receipt_id FROM rp_signal_receipts WHERE receipt_id = %(receipt_id)s",
        payload,
    )
    if existing is not None:
        return
    taken = _fetchone(
        connection,
        """
        SELECT receipt_id FROM rp_signal_receipts
        WHERE producer_id = %(producer_id)s AND producer_seq = %(producer_seq)s
        """,
        payload,
    )
    if taken is not None:
        nxt = _fetchone(
            connection,
            "SELECT COALESCE(MAX(producer_seq), 0) + 1 FROM rp_signal_receipts WHERE producer_id = %(producer_id)s",
            payload,
        )
        if nxt is not None:
            payload["producer_seq"] = int(nxt[0])
    connection.execute(
        """
        INSERT INTO rp_signal_receipts (
            receipt_id, producer_id, producer_seq, received_at, body_redacted,
            body_truncated, body_sha256, strategy_id, symbol, action, bar_time_raw,
            bar_time, exit_bar_close_raw, client_order_id, signal_key, outcome, reject_stage,
            reject_reason, execution_mode, kill_switch, app_version, max_bar_age_seconds,
            config_version_id, strategy_version, strategy_definition_version
        )
        VALUES (
            %(receipt_id)s, %(producer_id)s, %(producer_seq)s, %(received_at)s,
            %(body_redacted)s::jsonb, %(body_truncated)s, %(body_sha256)s, %(strategy_id)s,
            %(symbol)s, %(action)s, %(bar_time_raw)s, %(bar_time)s, %(exit_bar_close_raw)s,
            %(client_order_id)s, %(signal_key)s, %(outcome)s, %(reject_stage)s,
            %(reject_reason)s, %(execution_mode)s, %(kill_switch)s, %(app_version)s,
            %(max_bar_age_seconds)s, %(config_version_id)s, %(strategy_version)s,
            %(strategy_definition_version)s
        )
        ON CONFLICT DO NOTHING
        """,
        payload,
    )
    stored = connection.execute(
        "SELECT receipt_id FROM rp_signal_receipts WHERE receipt_id = %(receipt_id)s",
        payload,
    )
    fetchone = getattr(stored, "fetchone", None)
    if fetchone is not None and fetchone() is None:
        raise RuntimeError("signal receipt was not stored")


def handle_one(event: dict, post, spool_dir: Path | None = None) -> None:
    if event.get("journal_kind") == "signal_event":
        handle_event(event, post, spool_dir)
        return
    if event.get("journal_kind") == "signal_event_drop":
        handle_event_drop(event, spool_dir)
        return
    receipt_id = str(event.get("receipt_id") or "")
    posted = False
    try:
        prepared = prepare(event)
    except Exception:
        logger.warning("signal journal was not stored")
        mark_receipt_post_failed(receipt_id)
        return
    receipt_id = str(prepared.get("receipt_id") or receipt_id)
    if contains_secret(prepared):
        logger.warning("signal journal was not stored")
        mark_receipt_post_failed(receipt_id)
        return
    try:
        _write_spool(prepared, spool_dir)
    except Exception:
        logger.warning("signal journal was not stored")
        mark_receipt_post_failed(receipt_id)
        return
    try:
        _delete_old_spool(spool_dir)
    except Exception:
        logger.warning("signal journal was not stored")
    try:
        post(prepared)
        posted = True
    except Exception:
        logger.warning("signal journal was not stored")
    if not posted:
        mark_receipt_post_failed(receipt_id)


def handle_event(event: dict, post, spool_dir: Path | None = None) -> None:
    try:
        prepared = prepare_event(event)
    except Exception:
        logger.warning("signal event was not stored")
        return
    key = (prepared["receipt_id"], prepared["venue"], prepared["stage"])
    with _SEEN_LOCK:
        if key in _SEEN_EVENTS:
            return
        _SEEN_EVENTS.add(key)
    if contains_secret(prepared):
        logger.warning("signal event was not stored")
        return
    if receipt_post_failed(str(prepared.get("receipt_id") or "")):
        handle_event_drop(
            {
                **prepared,
                "journal_kind": "signal_event_drop",
                "drop_reason": "receipt_post_failed",
            },
            spool_dir,
        )
        return
    try:
        _write_spool(prepared, spool_dir)
    except Exception:
        logger.warning("signal event was not stored")
        return
    try:
        post(prepared)
    except Exception:
        logger.warning("signal event was not stored")


def handle_event_drop(event: dict, spool_dir: Path | None = None) -> None:
    reason = str(event.get("drop_reason") or "unknown")
    receipt_id = str(event.get("receipt_id") or "")
    venue = str(event.get("venue") or "")
    strategy_id = str(event.get("strategy_id") or "")
    stage = str(event.get("stage") or "")
    logger.warning("signal event was dropped")
    recorded = {
        "journal_kind": "signal_event_drop",
        "drop_reason": reason,
        "receipt_id": receipt_id,
        "venue": venue,
        "strategy_id": strategy_id,
        "stage": stage,
        "outcome": str(event.get("outcome") or ""),
    }
    try:
        _write_spool(recorded, spool_dir)
    except Exception:
        logger.warning("signal event drop was not stored")
    try:
        from app.notifications.analytics import enqueue_audit

        enqueue_audit(
            "signal_event_dropped",
            strategy_id,
            "",
            f"{reason} receipt_id={receipt_id} stage={stage}",
            venue=venue,
        )
    except Exception:
        logger.warning("signal event drop was not audited")


def start_background() -> None:
    global _started
    with _state_lock:
        if _started:
            return
        _started = True
    threading.Thread(target=_worker_loop, args=(_queue,), name="signal-journal", daemon=True).start()
    threading.Thread(target=_poll_loop, name="signal-journal-flag", daemon=True).start()


def _worker_loop(held: queue.Queue) -> None:
    while True:
        try:
            event = held.get()
        except Exception:
            continue
        try:
            handle_one(event, _post_receipt)
        except Exception:
            logger.warning("signal journal worker failed")


def _poll_loop() -> None:
    while True:
        try:
            poll_once(_fetch_flag)
        except Exception:
            set_enabled(False)
            logger.warning("signal journal flag poll failed")
        try:
            import time

            time.sleep(5)
        except Exception:
            logger.warning("signal journal flag poll sleep failed")


def _research_client():
    # 5秒ごとのフラグ取得でクライアントを作り直すと、常駐メモリが戻りません。
    global _flag_client
    with _flag_client_lock:
        if _flag_client is None:
            import httpx

            _flag_client = httpx.Client(timeout=2.0)
        return _flag_client


def _fetch_flag():
    base = os.environ.get("ANALYTICS_API_URL", "").strip().rstrip("/")
    secret = os.environ.get("ANALYTICS_API_SECRET", "")
    if not base or not secret:
        return 0, None
    response = _research_client().get(
        f"{base}/api/research-flag",
        headers={"Authorization": f"Bearer {secret}"},
    )
    try:
        try:
            body = response.json()
        except Exception:
            return response.status_code, None
        return response.status_code, body
    finally:
        response.close()


def _post_http():
    # Receipt and event POST must reuse one client. A new client per signal
    # can exhaust the Render process and stop later journal delivery.
    global _post_client_holder
    with _post_client_lock:
        if _post_client_holder is None:
            import httpx

            _post_client_holder = httpx.Client(timeout=2.0)
        return _post_client_holder


def _post_receipt(prepared: dict) -> None:
    base = os.environ.get("ANALYTICS_API_URL", "").strip().rstrip("/")
    secret = os.environ.get("ANALYTICS_API_SECRET", "")
    if not base or not secret:
        logger.warning("signal journal post was skipped")
        return
    path = "/api/research-signal-events" if prepared.get("stage") else "/api/research-signals"
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            response = _post_http().post(
                f"{base}{path}",
                json=prepared,
                headers={"Authorization": f"Bearer {secret}"},
            )
            try:
                response.raise_for_status()
            finally:
                response.close()
            return
        except Exception as exc:
            last_error = exc
            logger.warning("signal journal post failed")
            if attempt == 2:
                break
            import time

            time.sleep(0.05 * (attempt + 1))
    if last_error is not None:
        raise last_error


def _next_seq() -> int:
    global _seq
    with _seq_lock:
        _seq += 1
        return _seq


def _max_bar_age() -> int:
    raw = os.environ.get("MAX_BAR_AGE_SECONDS", "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    return 24 * 60 * 60


def _spool_root(spool_dir: Path | None) -> Path:
    if spool_dir is not None:
        return spool_dir
    configured = os.environ.get("RESEARCH_SPOOL_DIR", "").strip()
    if configured:
        return Path(configured)
    return Path("/tmp/signal-nexus-research-spool")


def _write_spool(prepared: dict, spool_dir: Path | None) -> None:
    root = _spool_root(spool_dir)
    root.mkdir(parents=True, exist_ok=True)
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    line = json.dumps(prepared, default=str, separators=(",", ":"))
    if contains_secret(json.loads(line)):
        raise RuntimeError("secret is not stored")
    path = root / f"{day}.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _delete_old_spool(spool_dir: Path | None) -> None:
    root = _spool_root(spool_dir)
    if not root.exists():
        return
    now = datetime.now(timezone.utc)
    for path in root.glob("*.jsonl"):
        try:
            written = datetime.strptime(path.stem, "%Y%m%d").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if now >= written + timedelta(days=7):
            path.unlink()
