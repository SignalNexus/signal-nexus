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
_APP_VERSION = "signal-nexus"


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


def offer(event: dict) -> None:
    try:
        _queue.put_nowait(event)
    except queue.Full:
        return
    except Exception:
        return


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
        "reject_stage": event.get("reject_stage"),
        "reject_reason": event.get("reject_reason"),
        "execution_mode": mode,
        "kill_switch": bool(event.get("kill_switch")),
        "app_version": _APP_VERSION,
        "max_bar_age_seconds": int(event.get("max_bar_age_seconds") or _max_bar_age()),
    }


def store_receipt(connection, row: dict) -> None:
    if contains_secret(row):
        raise ValueError("secret is not stored")
    connection.execute(
        """
        INSERT INTO rp_signal_receipts (
            receipt_id, producer_id, producer_seq, received_at, body_redacted,
            body_truncated, body_sha256, strategy_id, symbol, action, bar_time_raw,
            exit_bar_close_raw, client_order_id, signal_key, outcome, reject_stage,
            reject_reason, execution_mode, kill_switch, app_version, max_bar_age_seconds
        )
        VALUES (
            %(receipt_id)s, %(producer_id)s, %(producer_seq)s, %(received_at)s,
            %(body_redacted)s::jsonb, %(body_truncated)s, %(body_sha256)s, %(strategy_id)s,
            %(symbol)s, %(action)s, %(bar_time_raw)s, %(exit_bar_close_raw)s,
            %(client_order_id)s, %(signal_key)s, %(outcome)s, %(reject_stage)s,
            %(reject_reason)s, %(execution_mode)s, %(kill_switch)s, %(app_version)s,
            %(max_bar_age_seconds)s
        )
        ON CONFLICT DO NOTHING
        """,
        {
            **row,
            "body_redacted": json.dumps(row["body_redacted"], default=str),
        },
    )


def handle_one(event: dict, post, spool_dir: Path | None = None) -> None:
    try:
        prepared = prepare(event)
    except Exception:
        logger.warning("signal journal was not stored")
        return
    if contains_secret(prepared):
        logger.warning("signal journal was not stored")
        return
    try:
        _write_spool(prepared, spool_dir)
    except Exception:
        logger.warning("signal journal was not stored")
        return
    try:
        _delete_old_spool(spool_dir)
    except Exception:
        logger.warning("signal journal was not stored")
    try:
        post(prepared)
    except Exception:
        logger.warning("signal journal was not stored")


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
        handle_one(event, _post_receipt)


def _poll_loop() -> None:
    while True:
        poll_once(_fetch_flag)
        try:
            import time

            time.sleep(5)
        except Exception:
            return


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


def _post_receipt(prepared: dict) -> None:
    base = os.environ.get("ANALYTICS_API_URL", "").strip().rstrip("/")
    secret = os.environ.get("ANALYTICS_API_SECRET", "")
    if not base or not secret:
        return
    import httpx

    response = httpx.post(
        f"{base}/api/research-signals",
        json=prepared,
        headers={"Authorization": f"Bearer {secret}"},
        timeout=2.0,
    )
    response.raise_for_status()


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
