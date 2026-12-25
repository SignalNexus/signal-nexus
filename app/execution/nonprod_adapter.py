"""Non-production execution adapter. Simulated fills are not live fills."""

from __future__ import annotations

from app.core.config import execution_mode
from app.execution.config_receipt import (
    ReceiptRejection,
    analytics_compatible_read_model,
    bind_fill,
    bind_order,
    correlate_order_fill,
)


def refuse_live_execution() -> None:
    if execution_mode() == "live":
        raise ReceiptRejection("live_execution_forbidden")


def planned_order_from_signal(*, receipt: dict, signal: dict) -> dict:
    refuse_live_execution()
    client_order_id = signal.get("client_order_id")
    if not client_order_id:
        raise ReceiptRejection("missing_correlation_id")
    if signal.get("strategy_id") not in (None, receipt["strategy_id"]):
        raise ReceiptRejection("strategy_mismatch")
    order = {
        "client_order_id": client_order_id,
        "strategy_id": receipt["strategy_id"],
        "venue": receipt["venue"],
        "direction": receipt["direction"],
        "effective_size": receipt["effective_size"],
        "action": signal.get("action"),
        "signal_id": signal.get("signal_id") or client_order_id,
        "event_class": "synthetic_simulated",
        "execution_mode": "dry_run",
        "exchange_order_sent": False,
    }
    return bind_order(receipt=receipt, order=order)


def simulate_fill(*, receipt: dict, order: dict, trade_id: str) -> dict:
    refuse_live_execution()
    fill = {
        "trade_id": trade_id,
        "client_order_id": order["client_order_id"],
        "event_class": "synthetic_simulated",
        "live_fill": False,
    }
    return bind_fill(receipt=receipt, order=order, fill=fill)


def complete_nonprod_chain(*, receipt: dict, signal: dict, trade_id: str) -> dict:
    order = planned_order_from_signal(receipt=receipt, signal=signal)
    fill = simulate_fill(receipt=receipt, order=order, trade_id=trade_id)
    correlated = correlate_order_fill(receipt=receipt, order=order, fill=fill)
    model = analytics_compatible_read_model(receipt=receipt, order=order, fill=fill, correlated=correlated)
    model["signal_id"] = order["signal_id"]
    model["execution_mode"] = "dry_run"
    model["exchange_order_sent"] = False
    model["strategy_version"] = receipt.get("strategy_definition_version") or receipt.get("strategy_version") or "unknown"
    model["strategy_definition_version"] = model["strategy_version"]
    model["config_version_id"] = receipt["config_version_id"]
    return {
        "order": order,
        "fill": fill,
        "correlated": correlated,
        "analytics": model,
        "live_fill": False,
        "live_observed": False,
        "live_fill_attribution_verified": False,
        "past_fills_bound_to_current_config": False,
    }
