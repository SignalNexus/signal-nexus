import logging
from contextvars import ContextVar
from threading import Lock
from uuid import uuid4

logger = logging.getLogger(__name__)

_enabled = False
_state_lock = Lock()
_pending: list[dict] = []
_pending_lock = Lock()
_arms: dict[tuple[str, str], str] = {}


def enabled() -> bool:
    with _state_lock:
        return _enabled


def set_enabled(value: bool) -> None:
    global _enabled
    with _state_lock:
        _enabled = value is True


_entry_order_key: ContextVar[str | None] = ContextVar("rp_entry_order_key", default=None)


def bind_entry_order_key(value: str | None):
    return _entry_order_key.set(value or "")


def reset_entry_order_key(token) -> None:
    _entry_order_key.reset(token)


def entry_order_key() -> str:
    return _entry_order_key.get() or ""


def pending_mark() -> int:
    with _pending_lock:
        return len(_pending)


def drop_pending_since(mark: int) -> None:
    with _pending_lock:
        del _pending[mark:]


def drop_pending() -> None:
    with _pending_lock:
        _pending.clear()


def remember(event: dict) -> None:
    if not enabled():
        return
    stored = dict(event)
    stored.setdefault("event_id", str(uuid4()))
    key = (str(stored.get("venue") or ""), str(stored.get("strategy_id") or ""))
    with _pending_lock:
        if stored.get("event_type") == "armed":
            arm_id = str(uuid4())
            _arms[key] = arm_id
        else:
            arm_id = _arms.get(key) or str(uuid4())
            _arms[key] = arm_id
        stored["arm_id"] = arm_id
        _pending.append(stored)


def flush_after_commit(connect=None) -> None:
    if not enabled():
        drop_pending()
        return
    with _pending_lock:
        batch = list(_pending)
        _pending.clear()
    if not batch:
        return
    try:
        _insert_all(batch, connect)
    except Exception:
        logger.warning("protective history was not stored")


def poll_once(connect) -> None:
    try:
        set_enabled(_read_enabled(connect))
    except Exception:
        set_enabled(False)


def watch_flag(sleeper, connect) -> None:
    while True:
        sleeper(5)
        poll_once(connect)


def _read_enabled(connect) -> bool:
    connection = connect()
    if connection is None:
        return False
    try:
        row = connection.execute("SELECT enabled FROM rp_control").fetchone()
    finally:
        connection.close()
    return row is not None and row[0] is True


def _insert_all(batch: list[dict], connect=None) -> None:
    if connect is None:
        from app.execution.strategy_lots import connect as lots_connect

        connect = lots_connect
    connection = connect()
    if connection is None:
        return
    try:
        for event in batch:
            connection.execute(
                """
                INSERT INTO rp_protective_events (
                    event_id, arm_id, event_type, cause, recorded_at, venue, strategy_id,
                    symbol, side, config_version_id, policy_source, entry_price, entry_order_key,
                    lot_quantity, loss_pct, profit_pct, stop_price, take_profit_price, trigger,
                    trigger_level, mark_price, mark_source, mark_fetched_at, exit_client_order_id,
                    exit_action, attempt_count, average_price, realized, lot_before, lot_after,
                    kill_switch
                )
                VALUES (
                    %(event_id)s, %(arm_id)s, %(event_type)s, %(cause)s, %(recorded_at)s,
                    %(venue)s, %(strategy_id)s, %(symbol)s, %(side)s, %(config_version_id)s,
                    %(policy_source)s, %(entry_price)s, %(entry_order_key)s, %(lot_quantity)s,
                    %(loss_pct)s, %(profit_pct)s, %(stop_price)s, %(take_profit_price)s,
                    %(trigger)s, %(trigger_level)s, %(mark_price)s, %(mark_source)s,
                    %(mark_fetched_at)s, %(exit_client_order_id)s, %(exit_action)s,
                    %(attempt_count)s, %(average_price)s, %(realized)s, %(lot_before)s,
                    %(lot_after)s, %(kill_switch)s
                )
                """,
                {
                    "event_id": event["event_id"],
                    "arm_id": event["arm_id"],
                    "event_type": event["event_type"],
                    "cause": event.get("cause"),
                    "recorded_at": event["recorded_at"],
                    "venue": event["venue"],
                    "strategy_id": event["strategy_id"],
                    "symbol": event.get("symbol") or "",
                    "side": event.get("side") or "long",
                    "config_version_id": event.get("config_version_id"),
                    "policy_source": event.get("policy_source"),
                    "entry_price": event.get("entry_price"),
                    "entry_order_key": event.get("entry_order_key"),
                    "lot_quantity": event.get("lot_quantity"),
                    "loss_pct": event.get("loss_pct"),
                    "profit_pct": event.get("profit_pct"),
                    "stop_price": event.get("stop_price"),
                    "take_profit_price": event.get("take_profit_price"),
                    "trigger": event.get("trigger"),
                    "trigger_level": event.get("trigger_level"),
                    "mark_price": event.get("mark_price"),
                    "mark_source": event.get("mark_source"),
                    "mark_fetched_at": event.get("mark_fetched_at"),
                    "exit_client_order_id": event.get("exit_client_order_id"),
                    "exit_action": event.get("exit_action"),
                    "attempt_count": event.get("attempt_count"),
                    "average_price": event.get("average_price"),
                    "realized": event.get("realized"),
                    "lot_before": event.get("lot_before"),
                    "lot_after": event.get("lot_after"),
                    "kill_switch": event.get("kill_switch"),
                },
            )
        if not getattr(connection, "autocommit", False):
            connection.commit()
    finally:
        connection.close()
