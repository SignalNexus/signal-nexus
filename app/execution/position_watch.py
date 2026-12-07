"""Hourly check of open futures positions.

A position is waiting for a TradingView close only when the latest non-protective
alert is an entry. A protective stop is effective only while it is armed with a
stop or take-profit price. Anything else is reported. Discord is posted only
when at least one position needs attention, and only to DISCORD_POSITION_WATCH_URL.
The audit webhook is never used.
"""

import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Tokyo")
WINDOW = timedelta(minutes=20)
ENTRIES = frozenset({"long", "short", "buy"})
CLOSES = frozenset({"cover", "flat", "sell"})
_SUFFIXES = ("cover", "flat", "short", "long", "sell", "buy")
_STAMP_FORMATS = ("%Y-%m-%dT%H:%M:%SZ", "%Y%m%d%H%M%S")


@dataclass(frozen=True)
class Attention:
    venue: str
    strategy_id: str
    symbol: str
    side: str
    quantity: Decimal
    kind: str
    detail: str


def infer_fill_action(fill_side: str, position_side: str, venue: str) -> str | None:
    side = fill_side.lower()
    if venue == "mexc_spot":
        if side == "buy":
            return "buy"
        if side == "sell":
            return "sell"
        return None
    if position_side == "short":
        if side == "sell":
            return "short"
        if side == "buy":
            return "cover"
        return None
    if position_side == "long":
        if side == "buy":
            return "long"
        if side == "sell":
            return "flat"
    return None


def action_from_client_id(client_id: str) -> str | None:
    if not client_id or client_id.startswith("protective-exit-"):
        return None
    for name in _SUFFIXES:
        if client_id.endswith("_" + name):
            return name
    return None


def link_stamp(strategy_id: str, client_id: str) -> datetime | None:
    action = action_from_client_id(client_id)
    prefix = strategy_id + "_"
    if action is None or not client_id.startswith(prefix):
        return None
    stamp = client_id[len(prefix) : -(len(action) + 1)]
    for fmt in _STAMP_FORMATS:
        try:
            return datetime.strptime(stamp, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment


def alert_action(
    strategy_id: str,
    position_side: str,
    signal_at: datetime | None,
    fills: list[tuple[datetime, str, str]],
    links: list[str],
    dust_times: list[datetime],
) -> str | None:
    """Action of the latest alert. Protective exits are not alerts."""
    signal_at = _aware(signal_at)
    if signal_at is None:
        return None
    end = signal_at + WINDOW
    ordered = sorted(fills, key=lambda item: _aware(item[0]) or signal_at)
    for filled_at, fill_venue, fill_side in ordered:
        filled_at = _aware(filled_at)
        if filled_at is None or filled_at < signal_at or filled_at > end:
            continue
        action = infer_fill_action(fill_side, position_side, fill_venue)
        if action:
            return action
    stamped = []
    for client_id in links:
        stamp = link_stamp(strategy_id, client_id)
        if stamp is not None and signal_at <= stamp <= end:
            stamped.append((stamp, client_id))
    for _stamp, client_id in sorted(stamped):
        action = action_from_client_id(client_id)
        if action:
            return action
    for moment in sorted(_aware(item) or signal_at for item in dust_times):
        if moment >= signal_at:
            if position_side == "short":
                return "cover"
            if position_side == "long":
                return "flat"
            return "sell"
    return None


def protective_issue(deployed: bool, policy_enabled: bool, status: str | None, has_level: bool) -> str | None:
    if not deployed:
        return "配備がない"
    if not policy_enabled:
        return "方針が無効"
    if status == "triggering":
        return "ストップが triggering のまま"
    if status != "armed":
        if not status:
            return "ストップがない"
        return f"ストップが {status}"
    if not has_level:
        return "損切りと利確の価格がない"
    return None


def attentions_for(
    *,
    venue: str,
    strategy_id: str,
    symbol: str,
    side: str,
    quantity: Decimal,
    signal_at: datetime | None,
    fills: list[tuple[datetime, str, str]],
    links: list[str],
    dust_times: list[datetime],
    deployed: bool,
    policy_enabled: bool,
    stop_status: str | None,
    has_level: bool,
) -> list[Attention]:
    found = []
    action = alert_action(strategy_id, side, signal_at, fills, links, dust_times)
    if action in CLOSES:
        found.append(
            Attention(venue, strategy_id, symbol, side, quantity, "not_waiting", f"直近は {action.upper()}")
        )
    elif action not in ENTRIES:
        found.append(
            Attention(venue, strategy_id, symbol, side, quantity, "unknown_alert", "直近アラートの方向が判断できない")
        )
    issue = protective_issue(deployed, policy_enabled, stop_status, has_level)
    if issue:
        found.append(Attention(venue, strategy_id, symbol, side, quantity, "protective", issue))
    return found


def render(found: list[Attention], now: datetime) -> str:
    moment = now.astimezone(TZ).strftime("%Y-%m-%d %H:%M JST")
    lines = [f"先物ポジションの確認 {moment}"]
    groups = (
        ("not_waiting", "TradingView のクローズ待ちではない"),
        ("unknown_alert", "直近アラートの方向が判断できない"),
        ("protective", "保護決済が有効ではない"),
    )
    for kind, title in groups:
        rows = [item for item in found if item.kind == kind]
        if not rows:
            continue
        lines.append(title)
        for item in rows:
            lines.append(
                f"- {item.venue} {item.strategy_id} {item.side} {item.symbol} {_qty(item.quantity)} {item.detail}"
            )
    text = "\n".join(lines)
    if len(text) <= 1900:
        return text
    return text[:1890] + "\n…"


def _qty(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def notice_url() -> str | None:
    watch = os.environ.get("DISCORD_POSITION_WATCH_URL", "").strip()
    audit = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not watch or (audit and watch == audit):
        return None
    return watch


def post_notice(text: str) -> tuple[str, str]:
    url = notice_url()
    if url is None:
        return "not_configured", ""
    import httpx

    try:
        response = httpx.post(url, json={"content": text}, timeout=5.0)
    except Exception as exc:
        return "failed", type(exc).__name__
    if response.status_code in (200, 204):
        return "sent", ""
    return "failed", str(response.status_code)


def _copy_process_env() -> None:
    needed = ("ANALYTICS_DATABASE_URL", "DISCORD_WEBHOOK_URL")
    if os.environ.get("ANALYTICS_DATABASE_URL", "").strip() and os.environ.get("DISCORD_WEBHOOK_URL", "").strip():
        return
    try:
        pid = subprocess.check_output(
            ["systemctl", "show", "-p", "MainPID", "--value", "signal-nexus-analytics-api.service"],
            text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return
    if not pid or pid == "0" or not pid.isdigit():
        return
    try:
        raw = open(f"/proc/{pid}/environ", "rb").read().split(b"\0")
    except OSError:
        return
    for item in raw:
        if b"=" not in item:
            continue
        key, val = item.split(b"=", 1)
        name = key.decode()
        if name in needed and not os.environ.get(name, "").strip():
            os.environ[name] = val.decode()


def collect() -> list[Attention]:
    from app.analytics.report import _reconstruct, fill_view_from_row
    from app.analytics.schema import load_fills
    from app.execution.protective_stop import resolve_policy
    from app.execution.router import load_strategies
    from app.execution.strategy_lots import connect
    from app.venues import is_futures

    book = load_strategies()
    with connect() as connection:
        views = [fill_view_from_row(row) for row in load_fills(connection)]
        _closed, opens, _books = _reconstruct(views, None, books=None)
        positions = [
            item
            for item in opens
            if item.quantity > Decimal("1e-12") and item.strategy_name != "未分類" and is_futures(item.venue)
        ]
        if not positions:
            return []
        ids = sorted({item.strategy_name for item in positions})
        signals = dict(
            connection.execute(
                """
                SELECT strategy, MAX(recorded_at)
                FROM audits
                WHERE kind = 'signal_received' AND strategy = ANY(%(ids)s)
                GROUP BY strategy
                """,
                {"ids": ids},
            ).fetchall()
        )
        fills: dict[str, list[tuple[datetime, str, str]]] = {}
        for strategy_name, venue, side, filled_at in connection.execute(
            """
            SELECT strategy_name, venue, side, filled_at
            FROM fills
            WHERE strategy_name = ANY(%(ids)s)
            ORDER BY filled_at, trade_id
            """,
            {"ids": ids},
        ).fetchall():
            fills.setdefault(strategy_name, []).append((filled_at, venue, side))
        links: dict[str, list[str]] = {strategy_id: [] for strategy_id in ids}
        prefixes = [strategy_id + "\\_%" for strategy_id in ids]
        for (client_id,) in connection.execute(
            """
            SELECT client_order_id
            FROM order_links
            WHERE client_order_id LIKE ANY(%(prefixes)s)
            """,
            {"prefixes": prefixes},
        ).fetchall():
            for strategy_id in ids:
                if client_id.startswith(strategy_id + "_"):
                    links[strategy_id].append(client_id)
                    break
        dust: dict[str, list[datetime]] = {}
        for strategy_name, recorded_at in connection.execute(
            """
            SELECT strategy, recorded_at
            FROM audits
            WHERE kind = 'order_not_sent'
              AND strategy = ANY(%(ids)s)
              AND position('remainder below order step' in reason) > 0
              AND position('protective_exit' in reason) = 0
            """,
            {"ids": ids},
        ).fetchall():
            dust.setdefault(strategy_name, []).append(recorded_at)
        stops = {
            (row[0], row[1]): row
            for row in connection.execute(
                """
                SELECT venue, strategy_id, status, stop_price, take_profit_price
                FROM strategy_stops
                WHERE strategy_id = ANY(%(ids)s)
                """,
                {"ids": ids},
            ).fetchall()
        }
    found = []
    for item in sorted(positions, key=lambda row: (row.venue, row.strategy_name)):
        strategy = book.get(item.strategy_name)
        deployment = None
        if strategy is not None:
            deployment = next((one for one in strategy.deployments if one.venue == item.venue), None)
        policy = None if strategy is None or deployment is None else resolve_policy(strategy, deployment)
        stop = stops.get((item.venue, item.strategy_name))
        found.extend(
            attentions_for(
                venue=item.venue,
                strategy_id=item.strategy_name,
                symbol=item.symbol,
                side=item.side or "long",
                quantity=item.quantity,
                signal_at=signals.get(item.strategy_name),
                fills=fills.get(item.strategy_name, []),
                links=links.get(item.strategy_name, []),
                dust_times=dust.get(item.strategy_name, []),
                deployed=deployment is not None and deployment.enabled,
                policy_enabled=policy is not None and policy.enabled,
                stop_status=None if stop is None else stop[2],
                has_level=stop is not None and (stop[3] is not None or stop[4] is not None),
            )
        )
    return found


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    dry_run = "--dry-run" in args
    _copy_process_env()
    found = collect()
    if not found:
        print("ok")
        return 0
    text = render(found, datetime.now(timezone.utc))
    print(text)
    if dry_run:
        return 0
    status, _detail = post_notice(text)
    if status != "sent":
        print(f"discord {status}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
