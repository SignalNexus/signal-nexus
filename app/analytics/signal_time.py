"""Observed signal timestamps already present on a signal id.

Unknown stays unknown. This does not infer a price, a funding payment,
or a capital basis. A caller may remember a close that the signal itself
already carried.
"""

from datetime import datetime
from decimal import Decimal, InvalidOperation
import re

_CLIENT_STAMP = re.compile(
    r"(?P<stamp>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)_(?:short|cover|long|flat)$"
)
_OBSERVED_CLOSE: dict[str, str] = {}


def observed_signal_time(client_order_id: str | None) -> datetime | None:
    match = _CLIENT_STAMP.search(str(client_order_id or ""))
    if match is None:
        return None
    return _zulu(match.group("stamp"))


def observed_bar_time(value: str | None) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    return _zulu(text)


def observed_close_price(value: object) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        price = Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    if price <= 0:
        return None
    return format(price, "f")


def remember_signal_close(client_order_id: str | None, close: object) -> str | None:
    price = observed_close_price(close)
    key = str(client_order_id or "").strip()
    if not key or price is None:
        return None
    _OBSERVED_CLOSE[key] = price
    return price


def observed_signal_price(client_order_id: str | None) -> str | None:
    return _OBSERVED_CLOSE.get(str(client_order_id or "").strip())


def clear_observed_closes() -> None:
    _OBSERVED_CLOSE.clear()


def _zulu(text: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed
