"""Classify Analytics fill rows without rewriting stored history."""

from __future__ import annotations

UNKNOWN = "unknown"
EXCHANGE_TRADING_FILL = "exchange_trading_fill"
MANUAL_ADJUSTMENT = "manual_adjustment"
WITHDRAWAL = "withdrawal"
DEPOSIT = "deposit"
TRANSFER = "transfer"
NON_TRADING = {MANUAL_ADJUSTMENT, WITHDRAWAL, DEPOSIT, TRANSFER}


def classify_record_type(trade_id: str | None, source: str | None = None) -> str:
    token = str(trade_id or "")
    origin = str(source or "")
    if token.startswith("manual:") or origin.startswith("manual:"):
        return MANUAL_ADJUSTMENT
    if token.startswith("withdraw:") or origin.startswith("withdraw:"):
        return WITHDRAWAL
    if token.startswith("deposit:") or origin.startswith("deposit:"):
        return DEPOSIT
    if token.startswith("transfer:") or origin.startswith("transfer:"):
        return TRANSFER
    if token:
        return EXCHANGE_TRADING_FILL
    return UNKNOWN


def is_trading_fill(trade_id: str | None, source: str | None = None) -> bool:
    return classify_record_type(trade_id, source) == EXCHANGE_TRADING_FILL


def fee_aggregation_eligible(trade_id: str | None, fee_asset: str | None, source: str | None = None) -> bool:
    return is_trading_fill(trade_id, source) and bool(fee_asset)


def classify_fill_row(*, trade_id: str | None, venue: str | None, fee_asset: str | None, filled_at=None, source: str | None = None) -> dict:
    record_type = classify_record_type(trade_id, source)
    return {
        "record_type": record_type,
        "source": source or ("manual_or_withdraw_ledger" if record_type in NON_TRADING else "exchange_importer"),
        "venue": venue or UNKNOWN,
        "transaction_id": trade_id or UNKNOWN,
        "timestamp": filled_at,
        "fee_asset": fee_asset or UNKNOWN,
        "evidence_reference": trade_id or UNKNOWN,
        "trading_fill": record_type == EXCHANGE_TRADING_FILL,
        "fee_aggregation_eligible": fee_aggregation_eligible(trade_id, fee_asset, source),
        "historical_row_deleted": False,
        "historical_row_rewritten": False,
    }


def trading_fee_summary(fills) -> dict:
    by_asset: dict[str, dict] = {}
    trading = 0
    non_trading = 0
    unknown = 0
    unknown_fee_asset = 0
    for fill in fills:
        trade_id = getattr(fill, "trade_id", None) if not isinstance(fill, dict) else fill.get("trade_id")
        fee_asset = getattr(fill, "fee_asset", None) if not isinstance(fill, dict) else fill.get("fee_asset")
        fee = getattr(fill, "fee", 0) if not isinstance(fill, dict) else fill.get("fee")
        record_type = classify_record_type(trade_id)
        if record_type == EXCHANGE_TRADING_FILL:
            trading += 1
            if not fee_asset:
                unknown_fee_asset += 1
                continue
            bucket = by_asset.setdefault(str(fee_asset), {"fee_sum": 0, "fill_count": 0})
            bucket["fee_sum"] += fee
            bucket["fill_count"] += 1
        elif record_type in NON_TRADING:
            non_trading += 1
        else:
            unknown += 1
    return {
        "trading_fill_count": trading,
        "non_trading_ledger_count": non_trading,
        "unknown_record_count": unknown,
        "trading_fee_asset_unknown": unknown_fee_asset,
        "fee_by_asset": by_asset,
        "mixed_asset_fee_sum": None,
        "non_trading_excluded_from_trading_fee": True,
        "pnl_engine_reimplemented": False,
    }
