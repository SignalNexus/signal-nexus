"""Retry a cover that failed while the fill ledger still shows a position."""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Lock

logger = logging.getLogger(__name__)

RETRY_SECONDS = 60
RETRY_FOR = timedelta(minutes=5)
_CLOSING = {"COVER", "FLAT"}
_RETRYABLE = (
    "timeout",
    "collision",
    "filled base missing",
    "filled quantity missing",
    "status unknown",
    "status unavailable",
    "position history unavailable",
    "slippage",
    "order result unknown",
    "idle-in-transaction",
)
_lock = Lock()


@dataclass
class PendingClose:
    venue: str
    strategy_id: str
    action: str
    client_order_id: str
    started_at: datetime
    next_at: datetime
    attempts: int = 0
    reason: str = ""
    symbol: str = ""


_pending: dict[tuple[str, str], PendingClose] = {}


def unfinished_close(action: str, status: str, sent: bool, reason: str, quantity: Decimal) -> bool:
    # SHORT entries stay unfinished=False. InvalidOrder is not retried here.
    if action not in _CLOSING or quantity <= 0:
        return False
    text = (reason or "").lower()
    unknown = "order result unknown" in text or "status unknown" in text
    if status == "order_not_sent" or (status == "not_sent" and not sent):
        return unknown or "timeout" in text or "idle-in-transaction" in text
    if status != "order_failed" or not sent:
        return False
    return any(part in text for part in _RETRYABLE)


def note_if_unfinished(strategy, action: str, result, client_order_id: str) -> None:
    if not client_order_id:
        return
    from app.execution.strategy_lots import close_quantity

    quantity = close_quantity(strategy.venue, strategy.strategy_id)
    settle_unknown_close(strategy, action, getattr(result, "reason", "") or "")
    quantity = close_quantity(strategy.venue, strategy.strategy_id)
    if not unfinished_close(action, result.status, result.sent, result.reason, quantity):
        return
    now = datetime.now(timezone.utc)
    row = PendingClose(
        strategy.venue,
        strategy.strategy_id,
        action,
        client_order_id,
        now,
        now + timedelta(seconds=RETRY_SECONDS),
        reason=result.reason or "",
        symbol=str(getattr(strategy, "symbol", "") or ""),
    )
    with _lock:
        _pending[(row.venue, row.strategy_id)] = row


def settle_unknown_close(strategy, action: str, reason: str) -> bool:
    # After timeout or an unknown result, match lots and stops to the account.
    if action not in _CLOSING:
        return False
    text = (reason or "").lower()
    if not any(part in text for part in ("timeout", "unknown", "idle-in-transaction", "unavailable")):
        return False
    return settle_against_account(
        strategy.venue,
        strategy.strategy_id,
        str(getattr(strategy, "symbol", "") or ""),
    )


def settle_against_account(venue: str, strategy_id: str, symbol: str) -> bool:
    from app.execution.position_watch import _lookup_size, read_exchange_sizes
    from app.execution.strategy_lots import close_quantity, set_quantity, sized_close

    sizes = read_exchange_sizes(venue)
    if sizes is None:
        return False
    account = _lookup_size(sizes, symbol) if symbol else None
    if account is None and symbol:
        account = sizes.get(symbol)
    if account is None:
        return False
    own = close_quantity(venue, strategy_id)
    room = sized_close(venue, strategy_id, own, account)
    if room > 0:
        return False
    try:
        set_quantity(venue, strategy_id, Decimal("0"))
    except Exception:
        logger.warning("flat account lot was not stored")
        return False
    left = close_quantity(venue, strategy_id)
    if left > 0:
        return False
    try:
        from app.execution.protective_stop import cancel_armed
        from app.execution.strategy_lots import connect

        connection = connect()
        if connection is not None:
            try:
                cancel_armed(connection, venue, strategy_id)
                connection.commit()
            finally:
                connection.close()
    except Exception:
        logger.warning("flat account stop was not closed")
    return True


def retry_due(now: datetime, execute) -> list[str]:
    from app.core.config import kill_switch_enabled
    from app.execution.order_hold import drop_stale_holds
    from app.execution.strategy_lots import close_quantity

    drop_stale_holds()
    if kill_switch_enabled():
        return []
    with _lock:
        due = [row for row in _pending.values() if row.next_at <= now]
    done = []
    for row in due:
        if now - row.started_at > RETRY_FOR:
            _drop(row)
            continue
        settle_against_account(row.venue, row.strategy_id, row.symbol)
        quantity = close_quantity(row.venue, row.strategy_id)
        if quantity <= 0:
            _drop(row)
            done.append(row.strategy_id)
            continue
        try:
            from app.execution.close_lock import acquire_close_lock, release_close_lock
            from app.execution.wp9b_flags import lifecycle_enabled

            if lifecycle_enabled():
                held = acquire_close_lock(
                    venue=row.venue,
                    strategy_id=row.strategy_id,
                    symbol=row.strategy_id,
                    owner="close_retry",
                    snapshot_hash="",
                    residual_quantity=format(quantity, "f"),
                    idempotency_key=row.client_order_id,
                )
                if not held.get("acquired"):
                    _schedule(row, now)
                    continue
            result = execute(row)
        except Exception:
            logger.warning("unfinished close was not retried")
            settle_against_account(row.venue, row.strategy_id, row.symbol)
            _schedule(row, now)
            continue
        finally:
            from app.execution.close_lock import release_close_lock
            from app.execution.wp9b_flags import lifecycle_enabled

            if lifecycle_enabled():
                release_close_lock(row.venue, row.strategy_id, row.strategy_id, "close_retry")
        row.attempts += 1
        row.reason = result.reason or row.reason
        settle_against_account(row.venue, row.strategy_id, row.symbol)
        if row.attempts >= 5 and "slippage" in row.reason.lower():
            _drop(row)
            done.append(row.strategy_id)
            continue
        from app.execution.strategy_lots import BOOK_DIFFERS

        if result.reason in (BOOK_DIFFERS, "order already working"):
            _schedule(row, now)
            continue
        quantity = close_quantity(row.venue, row.strategy_id)
        if quantity <= 0:
            _drop(row)
            done.append(row.strategy_id)
            continue
        if not unfinished_close(row.action, result.status, result.sent, result.reason, quantity):
            _drop(row)
            done.append(row.strategy_id)
            continue
        _schedule(row, now)
    return done


def watch_forever(sleeper) -> None:
    while True:
        sleeper(RETRY_SECONDS)
        try:
            from app.execution.order_hold import drop_stale_holds

            drop_stale_holds()
            from app.execution.dispatch import execute_order
            from app.execution.router import load_strategies

            def execute(row: PendingClose):
                from app.execution.live import LiveResult, closing_order
                from app.execution.order_hold import claim, finish

                strategies = load_strategies()
                strategy = strategies[row.strategy_id]
                deployment = next(item for item in strategy.deployments if item.venue == row.venue and item.enabled)
                bound = strategy.bound(deployment)
                if claim(bound.venue, bound.strategy_id, row.action, row.client_order_id) == "held":
                    return LiveResult("not_sent", False, "order already working")
                try:
                    with closing_order(row.client_order_id):
                        result = execute_order(bound, row.action, row.client_order_id, None)
                except Exception:
                    finish(bound.venue, row.client_order_id, LiveResult("order_failed", True, "order result unknown"))
                    raise
                finish(bound.venue, row.client_order_id, result)
                return result

            retry_due(datetime.now(timezone.utc), execute)
        except Exception:
            logger.warning("unfinished closes were not retried")


def clear_pending_closes() -> None:
    with _lock:
        _pending.clear()


def _schedule(row: PendingClose, now: datetime) -> None:
    row.next_at = now + timedelta(seconds=RETRY_SECONDS)
    with _lock:
        _pending[(row.venue, row.strategy_id)] = row


def _drop(row: PendingClose) -> None:
    with _lock:
        _pending.pop((row.venue, row.strategy_id), None)
