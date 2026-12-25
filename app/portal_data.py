from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml

from app.config_dir import config_file
from app.portal_text import remaining_label

ORDER_QUOTE = Decimal("10")


def read_venue_capital(path: Path | None = None) -> dict[str, list[dict[str, date | Decimal]]]:
    """Inclusive capital ranges for each venue. Later overlapping rows are ignored."""
    source = path or config_file("roi_basis.yml")
    if not source.is_file():
        return {}
    loaded = yaml.safe_load(source.read_text(encoding="utf-8"))
    venues = loaded.get("venue_capital") if isinstance(loaded, dict) else None
    if not isinstance(venues, dict):
        return {}
    found: dict[str, list[dict[str, date | Decimal]]] = {}
    for name, raw_rows in venues.items():
        if not isinstance(name, str) or not isinstance(raw_rows, list):
            continue
        kept = _capital_ranges(raw_rows)
        if kept:
            found[name] = kept
    return found


def venue_capital_on(venue: str, day: date, path: Path | None = None) -> Decimal | None:
    for row in read_venue_capital(path).get(venue, []):
        if row["start"] <= day <= row["end"]:
            capital = row["capital"]
            return capital if isinstance(capital, Decimal) else None
    return None


def read_roi_bases(path: Path | None = None) -> list[dict[str, date | Decimal]]:
    """Book capital for each UTC day, summed from the venue ranges that cover it."""
    return _summed_bases(read_venue_capital(path))


def _capital_ranges(raw_rows: list) -> list[dict[str, date | Decimal]]:
    parsed: list[dict[str, date | Decimal]] = []
    for raw in raw_rows:
        if not isinstance(raw, dict):
            continue
        start = _iso_date(raw.get("start"))
        end = _iso_date(raw.get("end"))
        capital = _positive_decimal(raw.get("capital_usd"))
        if start is None or end is None or capital is None or end < start:
            continue
        parsed.append({"start": start, "end": end, "capital": capital})
    parsed.sort(key=lambda row: (row["start"], row["end"]))
    kept: list[dict[str, date | Decimal]] = []
    last_end: date | None = None
    for row in parsed:
        if last_end is not None and row["start"] <= last_end:
            continue
        kept.append(row)
        last_end = row["end"]
    return kept


def _summed_bases(book: dict[str, list[dict[str, date | Decimal]]]) -> list[dict[str, date | Decimal]]:
    points: set[date] = set()
    for rows in book.values():
        for row in rows:
            start = row["start"]
            end = row["end"]
            if isinstance(start, date) and isinstance(end, date):
                points.add(start)
                points.add(date.max if end >= date.max else end + timedelta(days=1))
    ordered = sorted(points)
    segments: list[dict[str, date | Decimal]] = []
    for index in range(len(ordered) - 1):
        start = ordered[index]
        next_point = ordered[index + 1]
        end = date.max if next_point >= date.max else next_point - timedelta(days=1)
        if end < start:
            continue
        total = Decimal("0")
        for rows in book.values():
            for row in rows:
                row_start = row["start"]
                row_end = row["end"]
                capital = row["capital"]
                if (
                    isinstance(row_start, date)
                    and isinstance(row_end, date)
                    and isinstance(capital, Decimal)
                    and row_start <= start <= row_end
                ):
                    total += capital
                    break
        if total <= 0:
            continue
        if segments and segments[-1]["end"] == start - timedelta(days=1) and segments[-1]["capital"] == total:
            segments[-1]["end"] = end
        else:
            segments.append({"start": start, "end": end, "capital": total})
    return segments


def _iso_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def _positive_decimal(value) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (int, str, float, Decimal)):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    if amount <= 0:
        return None
    return amount


def read_month_target(path: Path | None = None) -> Decimal | None:
    source = path or config_file("month_target.yml")
    if not source.is_file():
        return None
    loaded = yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        return None
    value = loaded.get("month_target_usdt")
    if isinstance(value, bool) or not isinstance(value, (int, str, Decimal)):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def read_backtests(path: Path | None = None) -> dict[str, dict[str, Decimal | int | str | None]]:
    source = path or config_file("strategy_results.yml")
    if not source.is_file():
        return {}
    loaded = yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        return {}
    strategies = loaded.get("strategies")
    if not isinstance(strategies, dict):
        return {}
    found: dict[str, dict[str, Decimal | int | str | None]] = {}
    for name, raw in strategies.items():
        if not isinstance(name, str):
            continue
        row = _strategy_result(raw)
        if row is not None:
            found[name] = row
    return found


def _strategy_result(raw) -> dict[str, Decimal | int | str | None] | None:
    if not isinstance(raw, dict):
        return None
    trades = raw.get("trades")
    wins = raw.get("wins")
    pnl = raw.get("pnl_usdt")
    start = _as_date(raw.get("start_date"))
    end = _as_date(raw.get("end_date"))
    if isinstance(trades, bool) or not isinstance(trades, int) or trades < 0:
        return None
    wins_missing = wins in (None, "")
    if not wins_missing and (isinstance(wins, bool) or not isinstance(wins, int) or wins < 0):
        return None
    if isinstance(pnl, bool) or not isinstance(pnl, (int, str, Decimal)):
        return None
    if start is None or end is None:
        return None
    try:
        net = Decimal(str(pnl))
    except InvalidOperation:
        return None
    closes = trades
    quote = _positive_decimal(raw.get("order_quote"))
    capital = quote if quote is not None else ORDER_QUOTE
    unit = raw.get("pnl_unit")
    if unit not in ("usdt", "percent"):
        unit = "unknown"
    profit_factor = raw.get("profit_factor")
    if profit_factor in (None, ""):
        pf = None
        pf_status = "missing"
    else:
        try:
            pf = Decimal(str(profit_factor))
            pf_status = "stored"
        except InvalidOperation:
            pf = None
            pf_status = "missing"
    reasons = []
    if wins_missing:
        reasons.append("missing_wins")
    if quote is None:
        reasons.append("order_quote_missing")
    if pf is None:
        reasons.append("missing_profit_factor")
    if unit != "usdt":
        reasons.append("pnl_unit_not_usdt")
    definition_version = raw.get("strategy_definition_version") or raw.get("strategy_version")
    if definition_version in (None, ""):
        reasons.append("strategy_version_unknown")
    if raw.get("config_version_id") in (None, ""):
        reasons.append("configuration_version_unknown")
    return {
        "closes": closes,
        "wins": None if wins_missing else wins,
        "net": net,
        "win_rate": None if wins_missing or not closes else (Decimal(wins) / Decimal(closes)),
        "profit_rate": (net / (Decimal(closes) * capital)) if closes else None,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "days": (end - start).days,
        "order_quote": None if quote is None else str(quote),
        "capital_basis": "order_quote" if quote is not None else "assumed_order_quote_10",
        "profit_factor": pf,
        "profit_factor_status": pf_status,
        "pnl_unit": unit,
        "strategy_version": raw.get("strategy_definition_version") or raw.get("strategy_version") or "unknown",
        "strategy_definition_version": raw.get("strategy_definition_version") or raw.get("strategy_version") or "unknown",
        "config_version_id": raw.get("config_version_id") or "unknown",
        "cost_model": raw.get("cost_model") or "unknown",
        "funding": "unknown",
        "slippage": "unknown",
        "comparable": not reasons,
        "not_comparable_reasons": reasons,
    }


def ops_items(document: dict, today: date) -> list[dict]:
    raw_items = document.get("items") if isinstance(document, dict) else None
    if not isinstance(raw_items, list):
        return []
    visible = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        name = raw.get("name")
        list_from = _as_date(raw.get("list_from"))
        due = _as_date(raw.get("due"))
        if not isinstance(name, str) or list_from is None or due is None:
            continue
        if today < list_from:
            continue
        near_from = due - timedelta(days=3)
        if today > due:
            state = "overdue"
        elif today >= near_from:
            state = "near"
        else:
            state = "listed"
        visible.append(
            {
                "name": name,
                "list_from": list_from.isoformat(),
                "due": due.isoformat(),
                "state": state,
            }
        )
    return visible


_SCHEDULE_RANK = {"Overdue": 0, "Upcoming": 1, "Active": 2, "Pending": 3}


def schedule_items(document: dict, today: date) -> list[dict]:
    raw_items = document.get("items") if isinstance(document, dict) else None
    if not isinstance(raw_items, list):
        return []
    rows = []
    for index, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            continue
        name = raw.get("name")
        list_from = _as_date(raw.get("list_from"))
        due = _as_date(raw.get("due"))
        if not isinstance(name, str) or list_from is None or due is None:
            continue
        if today > due:
            state = "Overdue"
        elif today >= due - timedelta(days=3):
            state = "Upcoming"
        elif today >= list_from:
            state = "Active"
        else:
            state = "Pending"
        delta = (due - today).days
        rows.append(
            {
                "name": name,
                "list_from": list_from.isoformat(),
                "due": due.isoformat(),
                "state": state,
                "delta": delta,
                "remaining": remaining_label(delta),
                "index": index,
            }
        )
    rows.sort(key=lambda row: (_SCHEDULE_RANK[row["state"]], row["due"], row["index"]))
    return rows


def next_due(rows: list[dict]) -> str | None:
    if not rows:
        return None
    chosen = min(
        rows,
        key=lambda row: (abs(row["delta"]), _SCHEDULE_RANK[row["state"]], row["due"], row["index"]),
    )
    return chosen["name"]


def read_schedule(today: date, path: Path | None = None) -> list[dict] | None:
    source = path or config_file("ops_schedule.yml")
    try:
        loaded = yaml.safe_load(source.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    if not isinstance(loaded, dict):
        return None
    return schedule_items(loaded, today)


def read_ops_items(today: date, path: Path | None = None) -> list[dict]:
    source = path or config_file("ops_schedule.yml")
    if not source.is_file():
        return []
    loaded = yaml.safe_load(source.read_text(encoding="utf-8"))
    return ops_items(loaded if isinstance(loaded, dict) else {}, today)


def _as_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None
