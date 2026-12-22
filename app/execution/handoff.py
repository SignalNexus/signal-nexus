import logging
import os
import re
from decimal import Decimal

import httpx

from app.execution.live import LiveResult

logger = logging.getLogger(__name__)
_URL = re.compile(r"https?://\S+")


class RemoteError(RuntimeError):
    pass


def send(method: str, path: str, body: dict | None, *, timeout: float, label: str) -> dict:
    base = os.environ.get("ANALYTICS_API_URL", "").strip().rstrip("/")
    secret = os.environ.get("ANALYTICS_API_SECRET", "")
    if not base or not secret:
        raise RemoteError(f"{label} executor is not configured")
    try:
        response = httpx.request(
            method,
            f"{base}{path}",
            json=body,
            headers={"Authorization": f"Bearer {secret}"},
            timeout=timeout,
        )
    except httpx.HTTPError as exc:
        detail = _transport_detail(exc)
        logger.warning("%s executor was not reached: %s", label, detail)
        raise RemoteError(f"{label} executor was not reached: {detail}") from exc
    if response.status_code != 200:
        reason = ""
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if isinstance(payload, dict):
            reason = str(payload.get("detail") or payload.get("error") or "")
        if response.status_code == 403 and reason == "profit lock":
            return {"status": "not_sent", "sent": False, "reason": "profit lock"}
        from app.execution.entry_admission import WP9B_ENTRY_REASONS

        if response.status_code == 403 and reason in WP9B_ENTRY_REASONS:
            return {"status": "not_sent", "sent": False, "reason": reason}
        if response.status_code == 404 and reason == "strategy is unavailable":
            return {"status": "not_sent", "sent": False, "reason": "strategy is unavailable"}
        raise RemoteError(f"{label} executor was not accepted {response.status_code} {reason}".rstrip())
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        raise RemoteError(f"{label} executor was not accepted")
    return payload


def _transport_detail(exc: BaseException) -> str:
    text = " ".join(str(exc).split())
    secret = os.environ.get("ANALYTICS_API_SECRET", "")
    if secret:
        text = text.replace(secret, "")
    text = " ".join(_URL.sub("", text).split())
    lowered = text.lower()
    if not text or "secret" in lowered or "apikey" in lowered or "api_key" in lowered:
        return type(exc).__name__
    return f"{type(exc).__name__}: {text}"[:160]


def live_result(payload: dict, *, with_quote: bool) -> LiveResult:
    if payload.get("deferred"):
        return LiveResult("accepted", True, follow_up=lambda: None)
    average = None
    resend_skipped = False
    if with_quote:
        raw = payload.get("average")
        average = None if raw is None else float(raw)
        resend_skipped = bool(payload.get("resend_skipped"))
    raw_realized = payload.get("realized")
    realized = None
    if raw_realized not in (None, ""):
        realized = Decimal(str(raw_realized))
    status = str(payload.get("status") or "order_failed")
    reason = str(payload.get("reason") or "")
    if status == "order_failed":
        from app.execution.contract import order_failure_reason, venue_reject_parts

        code, message = venue_reject_parts(payload)
        reason = order_failure_reason(reason or code, message)
    return LiveResult(
        status,
        bool(payload.get("sent")),
        reason,
        resend_skipped=resend_skipped,
        average=average,
        realized=realized,
    )
