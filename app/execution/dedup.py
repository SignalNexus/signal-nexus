from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Lock

_TTL = timedelta(minutes=10)
# 受信だけが残ったまま処理中が続いたときは、同じアラートを再実行できる。
_STALE_OPEN = timedelta(seconds=60)
_lock = Lock()


@dataclass
class _Signal:
    seen_at: datetime
    venues: dict[str, str]


_seen: dict[str, _Signal] = {}


def claim(client_order_id: str, venues: list[str], *, now: datetime | None = None) -> list[str]:
    current = now or datetime.now(timezone.utc)
    with _lock:
        _drop_expired(current)
        _restore(client_order_id, current)
        state = _seen.get(client_order_id)
        if state is None:
            _seen[client_order_id] = _Signal(current, {venue: "open" for venue in venues})
            _persist(client_order_id)
            return list(venues)
        runnable = []
        for venue in venues:
            status = state.venues.get(venue)
            abandoned = status == "open" and current - state.seen_at >= _STALE_OPEN
            if status in ("retry",) or status is None or abandoned:
                state.venues[venue] = "open"
                state.seen_at = current
                runnable.append(venue)
        _persist(client_order_id)
        return runnable


def settle(client_order_id: str, venue: str, *, retry: bool) -> None:
    with _lock:
        state = _seen.get(client_order_id)
        if state is None:
            return
        state.venues[venue] = "retry" if retry else "done"
        if state.venues and all(status == "retry" for status in state.venues.values()):
            del _seen[client_order_id]
            from app.execution.delivery_store import forget

            forget(client_order_id)
            return
        _persist(client_order_id)


def clear_reservations() -> None:
    with _lock:
        _seen.clear()
    from app.execution.delivery_store import clear

    clear()


def clear_memory_reservations() -> None:
    with _lock:
        _seen.clear()


def _persist(client_order_id: str) -> None:
    from app.execution.delivery_store import remember

    state = _seen.get(client_order_id)
    if state is None:
        return
    from app.execution.delivery_store import lookup

    prior = lookup(client_order_id) or {}
    prior.update({"seen_at": state.seen_at.isoformat(), "venues": dict(state.venues)})
    remember(client_order_id, prior)


def _restore(client_order_id: str, current: datetime) -> None:
    if client_order_id in _seen:
        return
    from app.execution.delivery_store import lookup

    row = lookup(client_order_id)
    if not row:
        return
    venues = row.get("venues")
    if not isinstance(venues, dict):
        return
    stamp = row.get("seen_at")
    try:
        seen_at = datetime.fromisoformat(stamp) if isinstance(stamp, str) else current
    except ValueError:
        seen_at = current
    if seen_at.tzinfo is None:
        seen_at = seen_at.replace(tzinfo=timezone.utc)
    _seen[client_order_id] = _Signal(seen_at, {str(key): str(value) for key, value in venues.items()})


def _drop_expired(current: datetime) -> None:
    expired = [key for key, state in _seen.items() if current - state.seen_at >= _TTL]
    for key in expired:
        del _seen[key]
