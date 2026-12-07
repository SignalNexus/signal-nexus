import json
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml

from app.config_dir import config_file
from app.execution.protective_stop import StopPolicy
from app.execution.router import Strategy, load_strategies
from app.portal_data import read_month_target, venue_capital_on
from app.portal_text import english
from app.venues import enabled_venues

_DAYS_PER_MONTH = Decimal("30.4375")
_STREAK_FLOOR = Decimal("1.5")
_STREAK_CAP = Decimal("4")
_STREAK_RATE = Decimal("0.12")
_DEFAULT_LOSS_PCT = Decimal("5")
_LABELS = {
    "mexc_spot": "MEXC Spot",
    "mexc_futures": "MEXC Futures",
    "lighter": "Lighter",
    "arcus": "Arcus",
    "qfex": "QFEX",
    "ondo": "Ondo",
    "risex": "RISEx",
    "popdex": "PopDEX",
}
_SCRIPT = Path(__file__).with_name("portal_balance.js").read_text(encoding="utf-8")
_STYLE = """
.sb { display: grid; gap: 16px; margin-top: 16px; color: #e2e8f0; }
.sb button, .sb select, .sb input { background: transparent; color: inherit; border: 0; padding: 0; font-size: 13px; }
.sb button { cursor: pointer; }
.sb-card { background: #121822; border: 1px solid rgba(148,163,184,.22); border-radius: 16px; padding: 16px; }
.sb-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.sb-kpi header { display: flex; justify-content: space-between; gap: 8px; color: #94a3b8; font-size: 11px; letter-spacing: .04em; text-transform: uppercase; }
.sb-kpi > strong { display: block; margin: 10px 0 8px; font-size: 26px; font-variant-numeric: tabular-nums; }
.sb-kpi p { display: flex; flex-wrap: wrap; align-items: baseline; column-gap: 8px; row-gap: 2px; }
.sb-roi { font-size: 16px; font-weight: 700; font-variant-numeric: tabular-nums; letter-spacing: -.01em; }
.sb-ratio { font-size: 13px; font-weight: 700; font-variant-numeric: tabular-nums; }
.sb-dot { color: #64748b; }
.sb-venues td.roi { font-weight: 700; }
.sb-ico { display: grid; place-items: center; width: 28px; height: 28px; border-radius: 8px; font-size: 13px; }
.sb-ico.vol { color: #80ecff; background: rgba(128,236,255,.12); }
.sb-ico.mix { color: #c49bff; background: rgba(153,69,255,.16); }
.sb-ico.up { color: #14f195; background: rgba(20,241,149,.12); }
.sb-ico.dd { color: #ff4d6d; background: rgba(255,77,109,.12); }
.sb p, .sb-note { margin: 0; color: #94a3b8; font-size: 12px; }
.sb .up { color: #14f195; }
.sb .down { color: #ff4d6d; }
.sb .vol { color: #80ecff; }
.sb .short { color: #c49bff; }
.sb-balance { display: flex; justify-content: space-between; gap: 8px; color: #94a3b8; font-size: 12px; }
.sb-track { display: flex; height: 10px; margin: 10px 0; overflow: hidden; border-radius: 999px; background: #192130; }
.sb-track i { display: block; height: 100%; }
.sb-track i.long { background: #14f195; }
.sb-track i.short { background: #9945ff; }
.sb-split { display: flex; justify-content: space-between; gap: 8px; font-size: 12px; font-variant-numeric: tabular-nums; }
.sb-head, .sb-tools { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 12px; align-items: flex-start; }
.sb h3 { margin: 0; font-size: 16px; }
.sb-seg { display: inline-flex; align-items: center; gap: 4px; padding: 4px; border: 1px solid rgba(148,163,184,.25); border-radius: 12px; background: #0b0f14; }
.sb-seg button, .sb-search { border-radius: 8px; padding: 7px 12px; color: #94a3b8; }
.sb-seg button.is-on { color: #fff; background: linear-gradient(90deg, #9945ff, #7b2cbf); box-shadow: 0 0 16px rgba(153,69,255,.35); }
.sb-seg button.is-raw { color: #ff4d6d; background: rgba(255,77,109,.16); box-shadow: inset 0 0 0 1px rgba(255,77,109,.45); }
.sb-search { border: 1px solid rgba(148,163,184,.25); background: #0b0f14; color: #fff; min-width: 180px; }
.sb-table { overflow: auto; }
.sb table { width: 100%; border-collapse: collapse; font-size: 13px; }
.sb th, .sb td { padding: 10px 8px; border-bottom: 1px solid rgba(148,163,184,.16); text-align: left; white-space: nowrap; }
.sb th { color: #94a3b8; font-size: 11px; font-weight: 600; text-transform: uppercase; }
.sb td.num, .sb th.num { text-align: right; font-variant-numeric: tabular-nums; }
.sb tr.is-on { background: rgba(128,236,255,.08); }
.sb-venues tbody tr { cursor: pointer; }
.sb-venues tbody tr:hover { background: rgba(148,163,184,.06); }
.sb-bars { display: grid; grid-template-columns: 1fr 1fr; align-items: center; gap: 4px; min-width: 220px; }
.sb-bars span { display: flex; align-items: center; gap: 6px; }
.sb-bars span.long { justify-content: flex-end; }
.sb-bars b { display: block; height: 12px; border-radius: 4px; }
.sb-bars b.long { background: rgba(20,241,149,.85); }
.sb-bars b.short { background: rgba(153,69,255,.85); }
.sb-bars span.short { border-left: 1px solid #2b374b; padding-left: 4px; }
.sb-side { border-radius: 4px; padding: 2px 6px; font-size: 11px; font-weight: 700; }
.sb-side.long { color: #14f195; background: rgba(20,241,149,.12); }
.sb-side.short { color: #c49bff; background: rgba(153,69,255,.16); }
.sb-tag { margin-left: 6px; border-radius: 4px; padding: 1px 5px; font-size: 10px; font-weight: 700; }
.sb-tag.miss { color: #fbbf24; background: rgba(251,191,36,.15); }
.sb-tag.pw { color: #c49bff; background: rgba(153,69,255,.2); }
.sb-chip { border-radius: 8px; padding: 6px 10px; color: #80ecff; background: rgba(128,236,255,.14); border: 1px solid rgba(128,236,255,.45); }
.sb-deploy { max-height: 420px; }
.sb-deploy thead th { position: sticky; top: 0; background: #121822; }
@media (max-width: 1100px) {
  .sb-kpis { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 720px) {
  .sb-kpis { grid-template-columns: 1fr; }
}
"""


def render_strategy_balance() -> str:
    payload = balance_payload()
    blob = json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
    return (
        f'<section class="sb"><style>{_STYLE}</style><div id="sb-mount"></div>'
        f'<script type="application/json" id="sb-data">{blob}</script><script>{_SCRIPT}</script></section>'
    )


def balance_payload(day: date | None = None) -> dict:
    rows = balance_rows()
    today = day or datetime.now(timezone.utc).date()
    capital = {}
    for venue in {row["venue"] for row in rows}:
        amount = venue_capital_on(venue, today)
        if amount is not None:
            capital[venue] = float(amount)
    return {"rows": [_public_row(row) for row in rows], "capital": capital, "copy": _copy()}


def estimated_monthly_pnl(rows: list[dict] | None = None) -> Decimal | None:
    book = balance_rows() if rows is None else rows
    values = [row["pnl"] for row in book if row["pnl"] is not None]
    if not values:
        return None
    return sum(values, Decimal("0"))


def resolve_month_target(rows: list[dict] | None = None, configured: Decimal | None = None) -> Decimal | None:
    estimated = estimated_monthly_pnl(rows)
    if estimated is not None:
        return estimated
    if rows is not None:
        return configured
    return read_month_target()


def balance_rows(
    strategies: dict[str, Strategy] | None = None,
    results: dict[str, dict] | None = None,
    venues: set[str] | None = None,
) -> list[dict]:
    book = load_strategies() if strategies is None else strategies
    found = read_balance_results() if results is None else results
    allowed = set(enabled_venues()) if venues is None else venues
    rows = []
    for strategy in book.values():
        result = found.get(strategy.strategy_id)
        for deployment in strategy.deployments:
            if not deployment.enabled or deployment.venue not in allowed:
                continue
            rows.append(_deployment_row(strategy, deployment, result))
    rows.sort(key=lambda row: (-(row["vol"] or Decimal("0")), row["strategy_id"], row["venue"]))
    return rows


def read_balance_results(path: Path | None = None) -> dict[str, dict]:
    source = path or config_file("strategy_results.yml")
    if not source.is_file():
        return {}
    loaded = yaml.safe_load(source.read_text(encoding="utf-8"))
    strategies = loaded.get("strategies") if isinstance(loaded, dict) else None
    if not isinstance(strategies, dict):
        return {}
    found = {}
    for name, raw in strategies.items():
        if not isinstance(name, str):
            continue
        row = _balance_result(raw)
        if row is not None:
            found[name] = row
    return found


def _balance_result(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    trades = raw.get("trades")
    pnl = raw.get("pnl_usdt")
    start = _as_date(raw.get("start_date"))
    end = _as_date(raw.get("end_date"))
    if isinstance(trades, bool) or not isinstance(trades, int) or trades < 1:
        return None
    if isinstance(pnl, bool) or not isinstance(pnl, (int, str, Decimal)):
        return None
    if start is None or end is None:
        return None
    try:
        net = Decimal(str(pnl))
    except InvalidOperation:
        return None
    basis = raw.get("dd_basis")
    if basis not in (None, "month", "profit_width"):
        basis = None
    return {
        "trades": trades,
        "pnl": net,
        "start": start,
        "end": end,
        "order_quote": _positive(raw.get("order_quote")),
        "max_dd": _decimal(raw.get("max_dd_usdt")),
        "dd_basis": basis,
    }


def _deployment_row(strategy: Strategy, deployment, result: dict | None) -> dict:
    size = Decimal(str(deployment.size_quote))
    loss_pct = _loss_pct(strategy, deployment)
    months = trades_per_month = vol = pnl = raw = protected = None
    basis = None
    if result is not None:
        months = _months(result["start"], result["end"])
        trades_per_month = Decimal(result["trades"]) / months
        vol = trades_per_month * size
        quote = result["order_quote"]
        if quote is not None and quote > 0:
            pnl = result["pnl"] * (size / quote) / months
            if result["max_dd"] is not None:
                raw = result["max_dd"] * (size / quote)
                basis = result["dd_basis"] or "month"
                protected = min(raw, size * (loss_pct / Decimal("100")) * _streak(trades_per_month))
    return {
        "strategy_id": strategy.strategy_id,
        "symbol": strategy.symbol,
        "venue": deployment.venue,
        "label": _LABELS.get(deployment.venue, deployment.venue),
        "side": strategy.side,
        "size": size,
        "leverage": deployment.leverage or 1,
        "loss_pct": loss_pct,
        "cap": size * (loss_pct / Decimal("100")),
        "has_bt": result is not None,
        "dd_basis": basis,
        "trades_per_month": trades_per_month,
        "vol": vol,
        "pnl": pnl,
        "raw_dd": raw,
        "protected_dd": protected,
        "sums_dd": basis == "month",
    }


def _loss_pct(strategy: Strategy, deployment) -> Decimal:
    policy = deployment.protective_exit or strategy.protective_exit
    if isinstance(policy, StopPolicy) and policy.loss_pct is not None:
        return policy.loss_pct
    return _DEFAULT_LOSS_PCT


def _months(start: date, end: date) -> Decimal:
    days = (end - start).days
    if days < 1:
        days = 1
    return Decimal(days) / _DAYS_PER_MONTH


def _streak(trades_per_month: Decimal) -> Decimal:
    estimate = trades_per_month * _STREAK_RATE
    if estimate < _STREAK_FLOOR:
        return _STREAK_FLOOR
    if estimate > _STREAK_CAP:
        return _STREAK_CAP
    return estimate


def _public_row(row: dict) -> dict:
    return {
        "id": row["strategy_id"],
        "symbol": row["symbol"],
        "venue": row["venue"],
        "label": row["label"],
        "side": row["side"],
        "size": _float(row["size"]),
        "leverage": row["leverage"],
        "lossPct": _float(row["loss_pct"]),
        "cap": _float(row["cap"]),
        "hasBt": row["has_bt"],
        "ddBasis": row["dd_basis"],
        "vol": _float(row["vol"]),
        "pnl": _float(row["pnl"]),
        "rawDd": _float(row["raw_dd"]),
        "protectedDd": _float(row["protected_dd"]),
        "sumsDd": row["sums_dd"],
    }


def _copy() -> dict:
    if english():
        return {
            "volume": "Est. monthly volume",
            "balance": "Long / short volume",
            "pnl": "Est. monthly PnL",
            "roi": "Est. monthly ROI",
            "capital": "Capital",
            "dd": "Est. max drawdown",
            "trades": "trades / mo",
            "books": "deployments",
            "noBt": "No backtest",
            "ret": "PnL / DD",
            "protected": "Protected cap",
            "raw": "Raw backtest",
            "protectedHint": "Each loss is capped, then a short losing streak is applied.",
            "rawHint": "Backtest drawdown scaled by order size.",
            "venues": "Venue balance",
            "venueHint": "Click a venue to filter the deployments below.",
            "sort": "Sort",
            "vol": "Volume",
            "eff": "Efficiency",
            "deployments": "Deployments",
            "all": "All",
            "long": "Long",
            "short": "Short",
            "search": "Strategy or symbol",
            "clear": "Clear",
            "strategy": "Strategy",
            "venue": "Venue",
            "side": "Side",
            "size": "Size",
            "lev": "Lev",
            "cap": "Loss cap",
            "empty": "No deployments for this filter.",
            "note": "Monthly volume, PnL, and drawdown are estimated from the backtest and the live order size. Drawdown is the sum of each strategy, not a portfolio drawdown.",
        }
    return {
        "volume": "想定月間出来高",
        "balance": "Long / Short 出来高",
        "pnl": "想定月間損益",
        "roi": "想定月間ROI",
        "capital": "初期資金",
        "dd": "想定最大DD",
        "trades": "回 / 月",
        "books": "配置",
        "noBt": "バックテストなし",
        "ret": "損益 / DD",
        "protected": "保護上限",
        "raw": "バックテストDD",
        "protectedHint": "1回の損失を上限で抑え、短い連敗を見込んでいます。",
        "rawHint": "バックテストDDを発注額で拡大しています。",
        "venues": "会場バランス",
        "venueHint": "会場をクリックすると下の配置を絞ります。",
        "sort": "並び",
        "vol": "出来高",
        "eff": "効率",
        "deployments": "配置",
        "all": "すべて",
        "long": "Long",
        "short": "Short",
        "search": "戦略名・シンボル",
        "clear": "解除",
        "strategy": "戦略",
        "venue": "会場",
        "side": "サイド",
        "size": "発注額",
        "lev": "レバ",
        "cap": "損切り上限",
        "empty": "この条件の配置はありません。",
        "note": "月間出来高・損益・DDは、バックテストと実発注額からの想定です。DDは各戦略の合計であり、ポートフォリオDDではありません。",
    }


def _as_date(value) -> date | None:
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


def _positive(value) -> Decimal | None:
    number = _decimal(value)
    if number is None or number <= 0:
        return None
    return number


def _decimal(value) -> Decimal | None:
    if value is None or isinstance(value, bool) or not isinstance(value, (int, str, float, Decimal)):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _float(value: Decimal | None) -> float | None:
    if value is None:
        return None
    return float(value)
