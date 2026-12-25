"""Hourly check of open futures positions.

A position is waiting for a TradingView close only when the latest non-protective
alert is an entry. Signal Nexus protective exit is software monitoring: exchange
position, SN lot, protective configuration, mark price, trigger evaluation, and
close routing. Armed state alone is not functional verification. Exchange stop
orders are not collected and are not used for protection classification.
Unread marks, lot mismatches, orphan stops, cycle failures, and unread exchange
positions are reported. Discord is posted only when at least one position needs
attention, and only to DISCORD_POSITION_WATCH_URL. The audit webhook is never used.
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
_QTY_EPS = Decimal("1e-12")
_RISEX_UNIT = Decimal("1000000000000000000")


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


def lot_issue(lot: Decimal | None, quantity: Decimal) -> str | None:
    if lot is None:
        return "SNロットがない"
    delta = lot - quantity
    if abs(delta) > _QTY_EPS:
        return f"SNロットと約定再構成が不一致 差 {_qty(delta)}"
    return None


def exchange_lot_issue(exchange: Decimal | None, lots: Decimal, *, readable: bool) -> str | None:
    if not readable or exchange is None:
        return "取引所建玉が未確認"
    delta = lots - exchange
    if abs(delta) > _QTY_EPS:
        return f"取引所建玉とSNロットが不一致 差 {_qty(delta)}"
    return None


def mark_issue(mark: Decimal | None) -> str | None:
    if mark is None or mark <= 0:
        return "価格が取得できない"
    return None


def orphan_stop_issue(has_position: bool, lot: Decimal | None) -> str | None:
    if has_position:
        return None
    if lot is None or lot <= _QTY_EPS:
        return "建玉がないのにストップが armed"
    return None


def cycle_issue(log_text: str | None) -> str | None:
    if log_text is None:
        return "保護監視の稼働が未確認"
    if "protective stop cycle failed" in log_text:
        return "保護監視サイクルが失敗している"
    return None


def last_successful_cycle(log_text: str | None) -> str | None:
    if not log_text:
        return None
    found = None
    for line in log_text.splitlines():
        if "protective stop cycle ok" in line:
            found = line.strip()
    return found


def close_routing_issue(reason: str | None) -> str | None:
    if not reason:
        return None
    if "protective_exit" in reason:
        return "保護決済のクローズ送信が失敗している"
    return None


def functional_protection(
    *,
    armed: bool,
    lot_matches: bool | None,
    mark_readable: bool | None,
    cycle_ok: bool | None,
    exchange_matches: bool | None,
    close_ok: bool | None,
) -> str:
    """Armed alone is never Functionally Verified. Exchange stops are unused."""
    checks = (lot_matches, mark_readable, cycle_ok, close_ok)
    if not armed or any(item is False for item in checks):
        return "Protection Degraded"
    if any(item is None for item in checks) or exchange_matches is None:
        return "Unknown"
    if exchange_matches is False:
        return "Protection Degraded"
    return "Functionally Verified"


def recent_cycle_log() -> str | None:
    try:
        return subprocess.check_output(
            [
                "journalctl",
                "-u",
                "signal-nexus-analytics-api.service",
                "--since",
                "10 min ago",
                "--no-pager",
            ],
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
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
    lot: Decimal | None = None,
    mark: Decimal | None = None,
    check_lot: bool = False,
    check_mark: bool = False,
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
    if check_lot:
        lot_problem = lot_issue(lot, quantity)
        if lot_problem:
            found.append(Attention(venue, strategy_id, symbol, side, quantity, "protective", lot_problem))
    if check_mark:
        mark_problem = mark_issue(mark)
        if mark_problem:
            found.append(Attention(venue, strategy_id, symbol, side, quantity, "protective", mark_problem))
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
        if name and not os.environ.get(name, "").strip():
            os.environ[name] = val.decode()


def _as_decimal(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        size = value if isinstance(value, Decimal) else Decimal(str(value))
    except Exception:
        return None
    if size.copy_abs() >= _RISEX_UNIT / Decimal("1000000"):
        size = size / _RISEX_UNIT
    return abs(size)


def _symbol_keys(symbol: str) -> tuple[str, ...]:
    keys = [symbol]
    if "/" not in symbol:
        return tuple(keys)
    base, quote = symbol.split("/", 1)
    from app.venues import STABLE_QUOTES

    if quote.upper() not in STABLE_QUOTES:
        return tuple(keys)
    for alt in ("USD", "USDT", "USDC", "USDG"):
        candidate = f"{base}/{alt}"
        if candidate not in keys:
            keys.append(candidate)
    return tuple(keys)


def read_exchange_sizes(venue: str) -> dict[str, Decimal] | None:
    """Read live exchange positions. Stop orders are not requested."""
    try:
        if venue == "arcus":
            return _arcus_sizes()
        if venue == "risex":
            return _risex_sizes()
        if venue == "qfex":
            return _qfex_sizes()
        if venue == "ondo":
            return _ondo_sizes()
        if venue == "popdex":
            return _popdex_sizes()
        from app.execution.venue_port import port_for

        port = port_for(venue)
        if port is None:
            return None
        reader = getattr(port, "position_sizes", None)
        if callable(reader):
            sizes = reader()
            if not isinstance(sizes, dict):
                return None
            found = {}
            for symbol, size in sizes.items():
                parsed = _as_decimal(size)
                if parsed is None:
                    continue
                found[str(symbol)] = parsed
            return found
        reader = getattr(port, "positions", None)
        if not callable(reader):
            return None
        rows = reader()
        if not isinstance(rows, list):
            return None
        found = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            symbol = row.get("symbol") or row.get("market") or row.get("marketDisplayName")
            parsed = None
            for key in ("size", "quantity", "position", "netSize"):
                parsed = _as_decimal(row.get(key))
                if parsed is not None:
                    break
            if not symbol or parsed is None:
                continue
            found[str(symbol)] = found.get(str(symbol), Decimal("0")) + parsed
        return found
    except Exception:
        return None


def _arcus_sizes() -> dict[str, Decimal] | None:
    if not (os.environ.get("ARCUS_ADDRESS", "").strip() and os.environ.get("ARCUS_SIGNING_KEY", "").strip()):
        return None
    from app.execution.arcus import MARKETS, arcus_client

    client = arcus_client()
    found = {}
    for symbol in MARKETS:
        size = client.position_size(symbol)
        if size is None:
            return None
        found[symbol] = abs(size)
        found[MARKETS[symbol][1].replace("-", "/")] = abs(size)
    return found


def _store_size(found: dict[str, Decimal], symbol: str, size: Decimal) -> None:
    found[symbol] = found.get(symbol, Decimal("0")) + abs(size)
    for key in _symbol_keys(symbol):
        found[key] = found[symbol]


def _risex_sizes() -> dict[str, Decimal] | None:
    from venueadd_risex.env import api_url
    from venueadd_risex.http import Session
    from venueadd_risex.reads import account_or_none

    account = account_or_none()
    base = api_url()
    if not account or not base:
        return None
    session = Session(base_url=base)
    markets = session.get("/v1/markets")
    names = {
        str(row.get("market_id")): str(row.get("display_name") or "")
        for row in markets.get("data", {}).get("markets", [])
        if isinstance(row, dict) and row.get("display_name")
    }
    payload = session.get(f"/v1/positions?account={account}")
    rows = payload.get("data", payload) if isinstance(payload, dict) else payload
    if isinstance(rows, dict):
        rows = rows.get("positions") or rows.get("data") or []
    if not isinstance(rows, list):
        return None
    found: dict[str, Decimal] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = names.get(str(row.get("market_id") or "")) or row.get("symbol") or row.get("display_name")
        parsed = _as_decimal(row.get("size"))
        if not symbol or parsed is None:
            continue
        _store_size(found, str(symbol), parsed)
    return found


def _qfex_sizes() -> dict[str, Decimal] | None:
    from venueadd_qfex.markets import ledger_symbol
    from venueadd_qfex.session import open_session

    session = open_session()
    if session is None:
        return None
    rows = session.get_private("/user/positions", {}).get("positions")
    if not isinstance(rows, list):
        return None
    found: dict[str, Decimal] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw = str(row.get("symbol") or "")
        parsed = _as_decimal(row.get("position"))
        if not raw or parsed is None:
            continue
        symbol = ledger_symbol(raw) or raw
        _store_size(found, symbol, parsed)
        _store_size(found, raw, parsed)
    return found


def _ondo_sizes() -> dict[str, Decimal] | None:
    from venueadd_ondo.markets import OPEN_MARKETS
    from venueadd_ondo.session import open_session

    session = open_session()
    if session is None:
        return None
    status, payload = session.request("GET", "/v1/perps/positions", None)
    if status != 200 or not isinstance(payload, dict) or payload.get("success") is False:
        return None
    rows = payload.get("result")
    if not isinstance(rows, list):
        return None
    names = {code: f"{code.split('-', 1)[0]}/USD" for code in OPEN_MARKETS}
    found: dict[str, Decimal] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        market = str(row.get("market") or "")
        parsed = _as_decimal(row.get("netQuantity"))
        if not market or parsed is None:
            continue
        symbol = names.get(market) or market
        _store_size(found, symbol, parsed)
        _store_size(found, market, parsed)
    return found


def _popdex_sizes() -> dict[str, Decimal] | None:
    from venueadd_popdex.session import get_json, httpx_transport

    account = os.environ.get("POPDEX_ACCOUNT", "").strip()
    if not account:
        return None
    payload = get_json(httpx_transport, f"/api/v1/account/{account}/positions")
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return None
    found: dict[str, Decimal] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw = str(row.get("symbol") or "")
        parsed = _as_decimal(row.get("holdQty"))
        if not raw or parsed is None:
            continue
        symbol = raw
        if raw.endswith("USDT") and "/" not in raw:
            symbol = f"{raw[:-4]}/USDT"
        _store_size(found, symbol, parsed)
        _store_size(found, raw, parsed)
    return found


def _lookup_size(sizes: dict[str, Decimal] | None, symbol: str) -> Decimal | None:
    if sizes is None:
        return None
    for key in _symbol_keys(symbol):
        if key in sizes:
            return sizes[key]
    return None


def collect() -> list[Attention]:
    try:
        return _collect()
    except Exception:
        return [
            Attention(
                "signal-nexus",
                "protective_exit",
                "n/a",
                "n/a",
                Decimal("0"),
                "protective",
                "保護監視のDBまたはAPIが失敗",
            )
        ]


def _collect() -> list[Attention]:
    from app.analytics.report import _reconstruct, fill_view_from_row
    from app.analytics.schema import load_fills
    from app.execution.protective_stop import _read_mark, resolve_policy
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
            if item.quantity > _QTY_EPS and item.strategy_name != "未分類" and is_futures(item.venue)
        ]
        lots = {
            (row[0], row[1]): Decimal(str(row[2]))
            for row in connection.execute(
                "SELECT venue, strategy_id, quantity FROM strategy_lots"
            ).fetchall()
        }
        armed_stops = connection.execute(
            """
            SELECT venue, strategy_id, symbol, side, status, stop_price, take_profit_price
            FROM strategy_stops
            WHERE status IN ('armed', 'triggering')
            """
        ).fetchall()
        ids = sorted({item.strategy_name for item in positions} | {row[1] for row in armed_stops})
        close_failures = []
        if ids:
            close_failures = connection.execute(
                """
                SELECT venue, strategy, symbol, reason
                FROM audits
                WHERE kind = 'order_failed'
                  AND recorded_at >= NOW() - INTERVAL '70 minutes'
                  AND position('protective_exit' in reason) > 0
                """
            ).fetchall()
        if not ids and not close_failures:
            cycle_problem = cycle_issue(recent_cycle_log())
            if cycle_problem:
                return [
                    Attention(
                        "signal-nexus",
                        "protective_exit",
                        "n/a",
                        "n/a",
                        Decimal("0"),
                        "protective",
                        cycle_problem,
                    )
                ]
            return []
        signals = dict(
            connection.execute(
                """
                SELECT strategy, MAX(recorded_at)
                FROM audits
                WHERE kind = 'signal_received' AND strategy = ANY(%(ids)s)
                GROUP BY strategy
                """,
                {"ids": ids or [""]},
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
            {"ids": ids or [""]},
        ).fetchall():
            fills.setdefault(strategy_name, []).append((filled_at, venue, side))
        links: dict[str, list[str]] = {strategy_id: [] for strategy_id in ids}
        prefixes = [strategy_id + "\\_%" for strategy_id in ids]
        if prefixes:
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
            {"ids": ids or [""]},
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
                {"ids": ids or [""]},
            ).fetchall()
        }
    found = []
    open_keys = {(item.venue, item.strategy_name) for item in positions}
    marks: dict[tuple[str, str], Decimal | None] = {}
    venue_sizes: dict[str, dict[str, Decimal] | None] = {}
    symbol_lots: dict[tuple[str, str], Decimal] = {}
    for item in positions:
        lot = lots.get((item.venue, item.strategy_name), Decimal("0"))
        symbol_lots[(item.venue, item.symbol)] = symbol_lots.get((item.venue, item.symbol), Decimal("0")) + lot
    for item in sorted(positions, key=lambda row: (row.venue, row.strategy_name)):
        strategy = book.get(item.strategy_name)
        deployment = None
        if strategy is not None:
            deployment = next((one for one in strategy.deployments if one.venue == item.venue), None)
        policy = None if strategy is None or deployment is None else resolve_policy(strategy, deployment)
        stop = stops.get((item.venue, item.strategy_name))
        armed = next((row for row in armed_stops if row[0] == item.venue and row[1] == item.strategy_name), None)
        mark_symbol = item.symbol if armed is None else armed[2]
        mark_key = (mark_symbol, item.venue)
        if mark_key not in marks:
            try:
                marks[mark_key] = _read_mark(mark_symbol, item.venue)
            except Exception:
                marks[mark_key] = None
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
                lot=lots.get((item.venue, item.strategy_name)),
                mark=marks[mark_key],
                check_lot=True,
                check_mark=True,
            )
        )
    seen_symbols = set()
    for item in sorted(positions, key=lambda row: (row.venue, row.symbol)):
        key = (item.venue, item.symbol)
        if key in seen_symbols:
            continue
        seen_symbols.add(key)
        if item.venue not in venue_sizes:
            venue_sizes[item.venue] = read_exchange_sizes(item.venue)
        sizes = venue_sizes[item.venue]
        exchange = _lookup_size(sizes, item.symbol)
        problem = exchange_lot_issue(
            exchange,
            symbol_lots.get(key, Decimal("0")),
            readable=sizes is not None and exchange is not None,
        )
        if problem:
            found.append(
                Attention(
                    item.venue,
                    item.strategy_name,
                    item.symbol,
                    item.side or "long",
                    item.quantity,
                    "protective",
                    problem,
                )
            )
    for venue, strategy_id, symbol, side, status, stop_price, take_profit in armed_stops:
        if (venue, strategy_id) in open_keys:
            continue
        detail = orphan_stop_issue(False, lots.get((venue, strategy_id)))
        if detail:
            found.append(
                Attention(
                    venue,
                    strategy_id,
                    symbol,
                    side or "long",
                    Decimal("0"),
                    "protective",
                    detail,
                )
            )
    for venue, strategy_id, symbol, reason in close_failures:
        detail = close_routing_issue(reason)
        if detail:
            found.append(
                Attention(
                    venue or "signal-nexus",
                    strategy_id,
                    symbol or "n/a",
                    "n/a",
                    Decimal("0"),
                    "protective",
                    detail,
                )
            )
    cycle_problem = cycle_issue(recent_cycle_log())
    if cycle_problem:
        found.append(
            Attention("signal-nexus", "protective_exit", "n/a", "n/a", Decimal("0"), "protective", cycle_problem)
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
