"""Shared execution decisions. Adapters translate venue payloads. They do not invent fills."""

from decimal import Decimal

ORDER_STATUS_UNKNOWN = "order status unknown"
ORDER_STATUS_UNAVAILABLE = "order status unavailable"
_FAILURE_PHRASES = (
    ORDER_STATUS_UNAVAILABLE,
    ORDER_STATUS_UNKNOWN,
    "filled base missing",
)
_CODE_KEYS = ("code", "errorCode", "errorType")
_MESSAGE_KEYS = ("rejectReason", "error", "message", "msg", "detail", "errorMessage")


def order_failure_reason(reason: str, detail: str = "") -> str:
    """One failure reason for every venue.

    A numeric venue code keeps the response text beside it. A known status
    phrase stays first so a later retry still recognizes it. The phrase is
    followed by whatever else the venue returned.
    """
    reason = " ".join(str(reason or "").split())
    detail = " ".join(str(detail or "").split())
    if _sensitive(reason) or _sensitive(detail):
        return "order failed"
    if detail and detail in reason:
        detail = ""
    if reason and detail and reason in detail and not reason.isdigit():
        reason, detail = detail, ""
    combined = " ".join(part for part in (reason, detail) if part)
    lowered = combined.lower()
    for phrase in _FAILURE_PHRASES:
        if phrase in lowered:
            extra = _without(combined, phrase)
            text = phrase if not extra else f"{phrase} {extra}"
            return text[:300]
    if reason.isdigit() and detail and detail != reason:
        if reason in detail:
            return detail[:300]
        return f"{reason} {detail}"[:300]
    if reason:
        return reason[:300]
    return detail[:300]


def venue_reject_parts(payload) -> tuple[str, str]:
    """Pull a venue code and its message out of a reject payload."""
    if not isinstance(payload, dict):
        if payload in (None, ""):
            return "", ""
        return "", " ".join(str(payload).split())[:300]
    code = ""
    for key in _CODE_KEYS:
        value = payload.get(key)
        if value not in (None, ""):
            code = " ".join(str(value).split())
            break
    messages: list[str] = []
    for key in _MESSAGE_KEYS:
        value = payload.get(key)
        if not isinstance(value, str):
            continue
        text = " ".join(value.split())
        if text and text != code and text not in messages:
            messages.append(text)
    return code, " ".join(messages)[:300]


def _sensitive(text: str) -> bool:
    lowered = text.lower()
    return "secret" in lowered or "apikey" in lowered or "api_key" in lowered


def _without(text: str, phrase: str) -> str:
    kept: list[str] = []
    source = text
    lowered_phrase = phrase.lower()
    while True:
        lowered = source.lower()
        at = lowered.find(lowered_phrase)
        if at < 0:
            kept.append(source)
            break
        kept.append(source[:at])
        source = source[at + len(phrase) :]
    return " ".join("".join(kept).split())


def sole_open_lot(strategy_id: str, peers: list[str], lots: dict[str, Decimal]) -> bool:
    """True when this strategy is the only positive lot among peers on one market."""
    open_ids = [peer for peer in peers if lots.get(peer, Decimal("0")) > 0]
    return open_ids == [strategy_id]
