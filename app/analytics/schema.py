import re
from datetime import datetime
from decimal import Decimal

# 画面の種類は受信、拒否、見送り、成功、失敗、再送の破棄、受け付け。
# 保存する kind は発注側が既に送っている監査名。見送りは 2 種類ある。
# order_planned は発注直前の監査で、画面の定番の種類には出さない。
AUDIT_KIND_LABELS = {
    "signal_received": "受信",
    "validation_rejected": "拒否",
    "order_not_sent": "見送り",
    "sell_resend_skipped": "見送り",
    "order_success": "成功",
    "order_failed": "失敗",
    "duplicate_discarded": "再送の破棄",
    "order_accepted": "受け付け",
    "signal_event_dropped": "イベント破棄",
}
AUDIT_KINDS = (*AUDIT_KIND_LABELS, "order_planned")

_KIND_LIST = ", ".join(f"'{kind}'" for kind in AUDIT_KINDS)

STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS fills (
        trade_id text PRIMARY KEY,
        symbol text NOT NULL,
        side text NOT NULL CHECK (side IN ('buy', 'sell')),
        quantity numeric NOT NULL,
        quote_spent numeric NOT NULL,
        quote_received numeric NOT NULL,
        fee numeric NOT NULL,
        fee_asset text,
        filled_at timestamptz NOT NULL,
        fill_price numeric NOT NULL,
        exchange_order_id text NOT NULL,
        exchange_client_order_id text,
        strategy_name text NOT NULL,
        market text NOT NULL CHECK (market = 'spot'),
        signal_time timestamptz,
        signal_price numeric,
        client_order_id text
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS audits (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        recorded_at timestamptz NOT NULL,
        kind text NOT NULL CHECK (kind IN ({_KIND_LIST})),
        strategy text NOT NULL,
        symbol text NOT NULL,
        reason text NOT NULL
    )
    """,
    """
    ALTER TABLE audits ADD COLUMN IF NOT EXISTS discord_status text NOT NULL DEFAULT ''
    """,
    """
    ALTER TABLE audits ADD COLUMN IF NOT EXISTS discord_detail text NOT NULL DEFAULT ''
    """,
    """
    ALTER TABLE audits ADD COLUMN IF NOT EXISTS venue text NOT NULL DEFAULT ''
    """,
    """
    ALTER TABLE audits DROP CONSTRAINT IF EXISTS audits_kind_check
    """,
    f"""
    ALTER TABLE audits ADD CONSTRAINT audits_kind_check CHECK (kind IN ({_KIND_LIST}))
    """,
    """
    CREATE TABLE IF NOT EXISTS order_links (
        exchange_client_order_id text PRIMARY KEY CHECK (char_length(exchange_client_order_id) = 32),
        client_order_id text NOT NULL CHECK (char_length(client_order_id) > 0),
        signal_time timestamptz,
        signal_price numeric
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ingest_status (
        id boolean PRIMARY KEY DEFAULT TRUE CHECK (id),
        succeeded_at timestamptz NOT NULL
    )
    """,
    """
    ALTER TABLE fills ADD COLUMN IF NOT EXISTS fee_asset text
    """,
    """
    ALTER TABLE fills DROP CONSTRAINT IF EXISTS fills_market_check
    """,
    """
    ALTER TABLE fills ADD CONSTRAINT fills_market_check CHECK (market IN ('spot', 'swap'))
    """,
    """
    ALTER TABLE fills ADD COLUMN IF NOT EXISTS venue text NOT NULL DEFAULT 'mexc_spot'
    """,
    """
    ALTER TABLE fills ADD COLUMN IF NOT EXISTS strategy_version text
    """,
    """
    ALTER TABLE fills ADD COLUMN IF NOT EXISTS config_version_id text
    """,
    """
    ALTER TABLE fills ADD COLUMN IF NOT EXISTS strategy_definition_version text
    """,
    """
    ALTER TABLE fills DROP CONSTRAINT IF EXISTS fills_venue_check
    """,
    """
    CREATE TABLE IF NOT EXISTS arcus_lots (
        strategy_id text PRIMARY KEY CHECK (char_length(strategy_id) > 0),
        quantity numeric NOT NULL CHECK (quantity > 0)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS strategy_lots (
        venue text NOT NULL CHECK (char_length(venue) > 0),
        strategy_id text NOT NULL CHECK (char_length(strategy_id) > 0),
        quantity numeric NOT NULL CHECK (quantity > 0),
        PRIMARY KEY (venue, strategy_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS strategy_spot_meta (
        strategy_id text PRIMARY KEY CHECK (char_length(strategy_id) > 0),
        symbol text NOT NULL CHECK (char_length(symbol) > 0),
        bought_at_ms bigint NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS strategy_sold_exits (
        strategy_id text PRIMARY KEY CHECK (char_length(strategy_id) > 0),
        exit_bar_close_ms bigint NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS strategy_lot_applied (
        venue text NOT NULL CHECK (char_length(venue) > 0),
        order_key text NOT NULL CHECK (char_length(order_key) > 0),
        filled numeric NOT NULL CHECK (filled >= 0),
        PRIMARY KEY (venue, order_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS strategy_lot_sync (
        venue text PRIMARY KEY CHECK (char_length(venue) > 0),
        synced_at timestamptz NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS strategy_stops (
        venue text NOT NULL CHECK (char_length(venue) > 0),
        strategy_id text NOT NULL CHECK (char_length(strategy_id) > 0),
        symbol text NOT NULL CHECK (char_length(symbol) > 0),
        side text NOT NULL CHECK (side IN ('long', 'short')),
        entry_price numeric NOT NULL CHECK (entry_price > 0),
        stop_price numeric CHECK (stop_price IS NULL OR stop_price > 0),
        take_profit_price numeric CHECK (take_profit_price IS NULL OR take_profit_price > 0),
        loss_pct numeric CHECK (loss_pct IS NULL OR (loss_pct > 0 AND loss_pct < 100)),
        profit_pct numeric CHECK (profit_pct IS NULL OR (profit_pct > 0 AND profit_pct < 100)),
        status text NOT NULL CHECK (status IN ('armed', 'triggering', 'closed', 'cancelled')),
        client_order_id text NOT NULL DEFAULT '',
        trigger_price numeric,
        armed_at timestamptz NOT NULL,
        triggered_at timestamptz,
        closed_at timestamptz,
        attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
        unconfirmed boolean NOT NULL DEFAULT FALSE,
        PRIMARY KEY (venue, strategy_id),
        CHECK (stop_price IS NOT NULL OR take_profit_price IS NOT NULL)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS risex_order_references (
        reference_id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
        strategy_id text NOT NULL CHECK (char_length(strategy_id) > 0),
        side text NOT NULL CHECK (side IN ('LONG', 'SHORT', 'FLAT', 'COVER')),
        venue text NOT NULL CHECK (venue = 'risex'),
        symbol text NOT NULL CHECK (char_length(symbol) > 0),
        created_at timestamptz NOT NULL DEFAULT now(),
        client_order_id text,
        CHECK (reference_id >= 1)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS strategy_close_gap (
        venue text NOT NULL CHECK (char_length(venue) > 0),
        strategy_id text NOT NULL CHECK (char_length(strategy_id) > 0),
        applied numeric NOT NULL CHECK (applied >= 0),
        PRIMARY KEY (venue, strategy_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS strategy_open_gap (
        venue text NOT NULL CHECK (char_length(venue) > 0),
        strategy_id text NOT NULL CHECK (char_length(strategy_id) > 0),
        applied numeric NOT NULL CHECK (applied >= 0),
        PRIMARY KEY (venue, strategy_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS order_hold (
        venue text NOT NULL CHECK (char_length(venue) > 0),
        client_order_id text NOT NULL CHECK (char_length(client_order_id) > 0),
        strategy_id text NOT NULL CHECK (char_length(strategy_id) > 0),
        action text NOT NULL CHECK (char_length(action) > 0),
        state text NOT NULL CHECK (state IN ('working', 'retry')),
        updated_at timestamptz NOT NULL,
        PRIMARY KEY (venue, client_order_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS webhook_claims (
        client_order_id text PRIMARY KEY CHECK (char_length(client_order_id) > 0),
        strategy_id text NOT NULL CHECK (char_length(strategy_id) > 0),
        execution_id text NOT NULL CHECK (char_length(execution_id) > 0),
        action text NOT NULL CHECK (char_length(action) > 0),
        payload_hash text NOT NULL CHECK (char_length(payload_hash) > 0),
        claim_status text NOT NULL CHECK (claim_status IN (
            'CLAIMED', 'FORWARDED', 'ACCEPTED', 'EXECUTION_PENDING',
            'EXECUTION_FAILED', 'EXECUTION_CONFIRMED', 'UNKNOWN'
        )),
        claimed_at timestamptz NOT NULL,
        last_updated_at timestamptz NOT NULL,
        execution_reference text NOT NULL DEFAULT '',
        error_reason text NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS webhook_claims_strategy_status_idx
        ON webhook_claims (strategy_id, claim_status)
    """,
    """
    CREATE TABLE IF NOT EXISTS webhook_claim_resolutions (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        client_order_id text NOT NULL CHECK (char_length(client_order_id) > 0),
        strategy_id text NOT NULL CHECK (char_length(strategy_id) > 0),
        execution_id text NOT NULL CHECK (char_length(execution_id) > 0),
        previous_status text NOT NULL CHECK (char_length(previous_status) > 0),
        new_status text NOT NULL CHECK (char_length(new_status) > 0),
        decision text NOT NULL CHECK (char_length(decision) > 0),
        evidence text NOT NULL DEFAULT '',
        actor text NOT NULL CHECK (char_length(actor) > 0),
        note text NOT NULL DEFAULT '',
        resolved_at timestamptz NOT NULL
    )
    """,
)


_RELATION = re.compile(
    r"CREATE (?:UNIQUE )?INDEX IF NOT EXISTS ([A-Za-z_][A-Za-z0-9_]*)"
    r"|CREATE TABLE IF NOT EXISTS ([A-Za-z_][A-Za-z0-9_]*)"
)

IDLE_TRANSACTION_LIMIT = "30s"


def _relation_exists(connection, name: str) -> bool:
    row = connection.execute("SELECT to_regclass(%s)", (f"public.{name}",)).fetchone()
    return row is not None and row[0] is not None


def _column_exists(connection, table: str, column: str) -> bool:
    row = connection.execute(
        """
        SELECT 1
        FROM pg_catalog.pg_attribute AS att
        JOIN pg_catalog.pg_class AS rel ON rel.oid = att.attrelid
        JOIN pg_catalog.pg_namespace AS nsp ON nsp.oid = rel.relnamespace
        WHERE nsp.nspname = 'public'
          AND rel.relname = %s
          AND att.attname = %s
          AND att.attnum > 0
          AND NOT att.attisdropped
        """,
        (table, column),
    ).fetchone()
    return row is not None


def _ensure_statement(connection, statement: str) -> None:
    match = _RELATION.search(statement)
    if match is not None and _relation_exists(connection, match.group(1) or match.group(2)):
        return
    connection.execute(statement)


def _audit_kind_check_current(connection) -> bool:
    row = connection.execute(
        """
        SELECT pg_get_constraintdef(oid)
        FROM pg_constraint
        WHERE conname = 'audits_kind_check'
        """
    ).fetchone()
    return row is not None and "signal_event_dropped" in str(row[0])


def limit_idle_transactions(connection) -> None:
    connection.execute(
        "SELECT set_config('idle_in_transaction_session_timeout', %s, false)",
        (IDLE_TRANSACTION_LIMIT,),
    )
    if not getattr(connection, "autocommit", False):
        connection.commit()


def open_connection(url: str, **kwargs):
    import psycopg

    connection = psycopg.connect(url, **kwargs)
    try:
        limit_idle_transactions(connection)
    except Exception:
        connection.close()
        raise
    return connection


def create_schema(connection) -> None:
    # Repeating CREATE INDEX takes a lock and stalls the positions page. Create a relation only when it is missing.
    if not _relation_exists(connection, "strategy_stops"):
        for statement in STATEMENTS:
            _ensure_statement(connection, statement)
    else:
        for statement in STATEMENTS:
            if "order_hold" in statement or "webhook_claim" in statement:
                _ensure_statement(connection, statement)
        # 既存 DB は CREATE を繰り返さない。古い CHECK のときだけ現行 kind 一覧へ合わせる。
        if _relation_exists(connection, "audits") and not _audit_kind_check_current(connection):
            for statement in STATEMENTS:
                if "audits_kind_check" in statement:
                    connection.execute(statement)
        # 既存の fills には、後から足した列だけを足す。CREATE INDEX は繰り返さない。
        if _relation_exists(connection, "fills"):
            for column in ("strategy_version", "config_version_id", "strategy_definition_version"):
                if not _column_exists(connection, "fills", column):
                    connection.execute(
                        f"ALTER TABLE fills ADD COLUMN IF NOT EXISTS {column} text"
                    )
        if _relation_exists(connection, "risex_order_references") and not _column_exists(
            connection, "risex_order_references", "client_order_id"
        ):
            connection.execute(
                "ALTER TABLE risex_order_references ADD COLUMN IF NOT EXISTS client_order_id text"
            )
    if _relation_exists(connection, "arcus_lots"):
        connection.execute(
            """
            INSERT INTO strategy_lots (venue, strategy_id, quantity)
            SELECT 'arcus', strategy_id, quantity FROM arcus_lots
            ON CONFLICT (venue, strategy_id) DO NOTHING
            """
        )


_READ_INDEXES = (
    (
        "fills_venue_filled_at_idx",
        "CREATE INDEX IF NOT EXISTS fills_venue_filled_at_idx ON fills (venue, filled_at DESC, trade_id DESC)",
    ),
    (
        "fills_venue_strategy_idx",
        "CREATE INDEX IF NOT EXISTS fills_venue_strategy_idx ON fills (venue, strategy_name)",
    ),
    (
        "audits_recorded_at_idx",
        "CREATE INDEX IF NOT EXISTS audits_recorded_at_idx ON audits (recorded_at DESC, id DESC)",
    ),
)


def _read_indexes_ready(connection) -> bool:
    for name, _statement in _READ_INDEXES:
        row = connection.execute("SELECT to_regclass(%s)", (f"public.{name}",)).fetchone()
        if row is None or row[0] is None:
            return False
    return True


def ensure_read_indexes(connection) -> None:
    # リクエスト経路では作らない。起動したプロセスの1回だけ、欠けているときだけ作る。
    if _read_indexes_ready(connection):
        return
    connection.execute("SELECT pg_advisory_lock(%s)", (81422006,))
    try:
        for name, statement in _READ_INDEXES:
            row = connection.execute("SELECT to_regclass(%s)", (f"public.{name}",)).fetchone()
            if row is not None and row[0] is not None:
                continue
            connection.execute(statement)
    finally:
        connection.execute("SELECT pg_advisory_unlock(%s)", (81422006,))


_RISEX_SIDES = frozenset({"LONG", "SHORT", "FLAT", "COVER"})


def insert_risex_reference(
    connection, strategy_id: str, side: str, symbol: str, client_order_id: str | None = None
) -> int:
    if side not in _RISEX_SIDES:
        raise ValueError("side is not LONG, SHORT, FLAT, or COVER")
    if not str(strategy_id).strip() or not str(symbol).strip():
        raise ValueError("strategy_id and symbol are required")
    linked = str(client_order_id or "").strip()
    if not linked:
        from app.execution.live import current_closing_order_id

        linked = current_closing_order_id()
    row = connection.execute(
        """
        INSERT INTO risex_order_references (strategy_id, side, venue, symbol, client_order_id)
        VALUES (%(strategy_id)s, %(side)s, 'risex', %(symbol)s, %(client_order_id)s)
        RETURNING reference_id
        """,
        {
            "strategy_id": strategy_id,
            "side": side,
            "symbol": symbol,
            "client_order_id": linked or None,
        },
    ).fetchone()
    return int(row[0])


def load_risex_reference(connection, reference_id: int) -> tuple[str, str] | None:
    row = connection.execute(
        """
        SELECT strategy_id, side
        FROM risex_order_references
        WHERE reference_id = %(reference_id)s AND venue = 'risex'
        """,
        {"reference_id": reference_id},
    ).fetchone()
    if row is None:
        return None
    return str(row[0]), str(row[1])


def load_risex_references(connection, reference_ids: list[str]) -> dict[str, tuple[str, str]]:
    numbers = []
    for value in reference_ids:
        if str(value).isdecimal():
            numbers.append(int(value))
    if not numbers:
        return {}
    rows = connection.execute(
        """
        SELECT reference_id, strategy_id, side
        FROM risex_order_references
        WHERE venue = 'risex' AND reference_id = ANY(%(ids)s)
        """,
        {"ids": numbers},
    ).fetchall()
    return {str(row[0]): (str(row[1]), str(row[2])) for row in rows}


def load_risex_client_order_ids(connection, reference_ids: list[str]) -> dict[str, str]:
    numbers = []
    for value in reference_ids:
        if str(value).isdecimal():
            numbers.append(int(value))
    if not numbers or not _column_exists(connection, "risex_order_references", "client_order_id"):
        return {}
    rows = connection.execute(
        """
        SELECT reference_id, client_order_id
        FROM risex_order_references
        WHERE venue = 'risex'
          AND reference_id = ANY(%(ids)s)
          AND client_order_id IS NOT NULL
          AND char_length(client_order_id) > 0
        """,
        {"ids": numbers},
    ).fetchall()
    return {str(row[0]): str(row[1]) for row in rows}


def load_risex_reference_sides(connection, reference_ids: list[str]) -> dict[str, str]:
    numbers = []
    for value in reference_ids:
        if str(value).isdecimal():
            numbers.append(int(value))
    if not numbers:
        return {}
    rows = connection.execute(
        """
        SELECT reference_id, side
        FROM risex_order_references
        WHERE venue = 'risex' AND reference_id = ANY(%(ids)s)
        """,
        {"ids": numbers},
    ).fetchall()
    return {str(row[0]): str(row[1]) for row in rows}


def record_ingest_success(connection, succeeded_at: datetime) -> None:
    connection.execute(
        """
        INSERT INTO ingest_status (id, succeeded_at)
        VALUES (TRUE, %(succeeded_at)s)
        ON CONFLICT (id) DO UPDATE SET succeeded_at = EXCLUDED.succeeded_at
        """,
        {"succeeded_at": succeeded_at},
    )


def load_ingest_succeeded_at(connection) -> datetime | None:
    row = connection.execute("SELECT succeeded_at FROM ingest_status").fetchone()
    if row is None:
        return None
    return row[0]


def insert_fill(
    connection,
    *,
    trade_id: str,
    symbol: str,
    side: str,
    quantity: Decimal,
    quote_spent: Decimal,
    quote_received: Decimal,
    fee: Decimal,
    filled_at: datetime,
    fill_price: Decimal,
    exchange_order_id: str,
    strategy_name: str,
    fee_asset: str | None = None,
    market: str = "spot",
    exchange_client_order_id: str | None = None,
    signal_time: datetime | None = None,
    signal_price: Decimal | None = None,
    client_order_id: str | None = None,
    venue: str = "mexc_spot",
    ignore_conflict: bool = False,
    strategy_version: str | None = None,
    config_version_id: str | None = None,
    strategy_definition_version: str | None = None,
) -> bool:
    from app.execution.evidence_writer import attach_fill_versions, writer_enabled

    if writer_enabled() and strategy_definition_version is None and strategy_version is None:
        attached = attach_fill_versions({"strategy_name": strategy_name})
        strategy_version = attached["strategy_version"]
        config_version_id = attached["config_version_id"]
        strategy_definition_version = attached["strategy_definition_version"]
    statement = """
        INSERT INTO fills (
            trade_id,
            symbol,
            side,
            quantity,
            quote_spent,
            quote_received,
            fee,
            fee_asset,
            filled_at,
            fill_price,
            exchange_order_id,
            exchange_client_order_id,
            strategy_name,
            market,
            signal_time,
            signal_price,
            client_order_id,
            venue,
            strategy_version,
            config_version_id,
            strategy_definition_version
        )
        VALUES (
            %(trade_id)s,
            %(symbol)s,
            %(side)s,
            %(quantity)s,
            %(quote_spent)s,
            %(quote_received)s,
            %(fee)s,
            %(fee_asset)s,
            %(filled_at)s,
            %(fill_price)s,
            %(exchange_order_id)s,
            %(exchange_client_order_id)s,
            %(strategy_name)s,
            %(market)s,
            %(signal_time)s,
            %(signal_price)s,
            %(client_order_id)s,
            %(venue)s,
            %(strategy_version)s,
            %(config_version_id)s,
            %(strategy_definition_version)s
        )
        """
    if ignore_conflict:
        statement += " ON CONFLICT (trade_id) DO NOTHING"
    inserted = connection.execute(
        statement,
        {
            "trade_id": trade_id,
            "symbol": symbol,
            "side": side,
            "quantity": quantity,
            "quote_spent": quote_spent,
            "quote_received": quote_received,
            "fee": fee,
            "fee_asset": fee_asset,
            "filled_at": filled_at,
            "fill_price": fill_price,
            "exchange_order_id": exchange_order_id,
            "exchange_client_order_id": exchange_client_order_id,
            "strategy_name": strategy_name,
            "market": market,
            "signal_time": signal_time,
            "signal_price": signal_price,
            "client_order_id": client_order_id,
            "venue": venue,
            "strategy_version": strategy_definition_version or strategy_version,
            "config_version_id": config_version_id,
            "strategy_definition_version": strategy_definition_version or strategy_version,
        },
    )
    if ignore_conflict and fee_asset:
        connection.execute(
            """
            UPDATE fills
            SET fee_asset = %(fee_asset)s
            WHERE trade_id = %(trade_id)s
              AND fee_asset IS NULL
            """,
            {"trade_id": trade_id, "fee_asset": fee_asset},
        )
    # 既存Fillの空 client_order_id は再取り込みで埋めない。新規FillだけがINSERT時に相関キーを持つ。
    # 再取り込みは価格や数量を書き換えない。未分類のまま残った帰属だけを後から埋める。
    if ignore_conflict and strategy_name and strategy_name != "未分類":
        connection.execute(
            """
            UPDATE fills
            SET strategy_name = %(strategy_name)s,
                exchange_client_order_id = COALESCE(
                    exchange_client_order_id, %(exchange_client_order_id)s
                )
            WHERE trade_id = %(trade_id)s
              AND strategy_name = '未分類'
            """,
            {
                "trade_id": trade_id,
                "strategy_name": strategy_name,
                "exchange_client_order_id": exchange_client_order_id,
            },
        )
    return inserted.rowcount == 1


def insert_audit(
    connection,
    *,
    kind: str,
    strategy: str,
    symbol: str,
    reason: str,
    recorded_at: datetime,
    discord_status: str = "",
    discord_detail: str = "",
    venue: str = "",
) -> None:
    connection.execute(
        """
        INSERT INTO audits (
            recorded_at, kind, strategy, symbol, reason, discord_status, discord_detail, venue
        )
        VALUES (
            %(recorded_at)s, %(kind)s, %(strategy)s, %(symbol)s, %(reason)s,
            %(discord_status)s, %(discord_detail)s, %(venue)s
        )
        """,
        {
            "recorded_at": recorded_at,
            "kind": kind,
            "strategy": strategy,
            "symbol": symbol,
            "reason": reason,
            "discord_status": discord_status,
            "discord_detail": discord_detail,
            "venue": venue,
        },
    )


def link_order(
    connection,
    *,
    exchange_client_order_id: str,
    client_order_id: str,
    signal_time: datetime | None = None,
    signal_price: Decimal | None = None,
) -> None:
    connection.execute(
        """
        INSERT INTO order_links (
            exchange_client_order_id,
            client_order_id,
            signal_time,
            signal_price
        )
        VALUES (
            %(exchange_client_order_id)s,
            %(client_order_id)s,
            %(signal_time)s,
            %(signal_price)s
        )
        ON CONFLICT (exchange_client_order_id) DO UPDATE
        SET client_order_id = EXCLUDED.client_order_id,
            signal_time = COALESCE(EXCLUDED.signal_time, order_links.signal_time),
            signal_price = COALESCE(EXCLUDED.signal_price, order_links.signal_price)
        """,
        {
            "exchange_client_order_id": exchange_client_order_id,
            "client_order_id": client_order_id,
            "signal_time": signal_time,
            "signal_price": signal_price,
        },
    )
    connection.execute(
        """
        UPDATE fills
        SET client_order_id = %(client_order_id)s,
            signal_time = COALESCE(%(signal_time)s, signal_time),
            signal_price = COALESCE(%(signal_price)s, signal_price)
        WHERE exchange_client_order_id = %(exchange_client_order_id)s
        """,
        {
            "exchange_client_order_id": exchange_client_order_id,
            "client_order_id": client_order_id,
            "signal_time": signal_time,
            "signal_price": signal_price,
        },
    )


def load_order_links(connection) -> dict[str, tuple[str, datetime | None, Decimal | None]]:
    rows = connection.execute(
        """
        SELECT exchange_client_order_id, client_order_id, signal_time, signal_price
        FROM order_links
        """
    ).fetchall()
    return {row[0]: (row[1], row[2], row[3]) for row in rows}


_FILL_COLUMNS = """
            trade_id,
            symbol,
            side,
            quantity,
            quote_spent,
            quote_received,
            fee,
            filled_at,
            strategy_name,
            client_order_id,
            fill_price,
            fee_asset,
            venue,
            exchange_client_order_id,
            strategy_version,
            config_version_id,
            strategy_definition_version,
            signal_time,
            signal_price
"""


def load_fills(connection) -> list[tuple]:
    return connection.execute(
        f"""
        SELECT {_FILL_COLUMNS}
        FROM fills
        ORDER BY filled_at, trade_id
        """
    ).fetchall()


def load_fills_since(connection, cutoff) -> list[tuple]:
    return connection.execute(
        f"""
        SELECT {_FILL_COLUMNS}
        FROM fills
        WHERE filled_at >= %(cutoff)s
        ORDER BY filled_at, trade_id
        """,
        {"cutoff": cutoff},
    ).fetchall()


def load_fill_prefix_checksum(connection, cutoff) -> tuple[int, Decimal, Decimal]:
    row = connection.execute(
        """
        SELECT COUNT(*)::bigint,
               COALESCE(SUM(quote_spent), 0),
               COALESCE(SUM(quote_received), 0)
        FROM fills
        WHERE filled_at < %(cutoff)s
        """,
        {"cutoff": cutoff},
    ).fetchone()
    return int(row[0]), Decimal(row[1]), Decimal(row[2])


def load_daily_notional(connection) -> list[tuple]:
    return connection.execute(
        """
        SELECT (filled_at AT TIME ZONE 'UTC')::date,
               COALESCE(NULLIF(venue, ''), 'mexc_spot'),
               COALESCE(SUM(quote_spent + quote_received), 0)
        FROM fills
        GROUP BY 1, 2
        """
    ).fetchall()


def load_notional_by(connection, column: str) -> list[tuple]:
    if column not in {"strategy_name", "symbol"}:
        raise ValueError("notional column is not available")
    return connection.execute(
        f"""
        SELECT {column},
               COALESCE(NULLIF(venue, ''), 'mexc_spot'),
               COALESCE(SUM(quote_spent + quote_received), 0)
        FROM fills
        GROUP BY 1, 2
        """
    ).fetchall()


def load_fill_venues(connection) -> list[str]:
    rows = connection.execute(
        """
        SELECT DISTINCT COALESCE(NULLIF(venue, ''), 'mexc_spot')
        FROM fills
        ORDER BY 1
        """
    ).fetchall()
    return [row[0] for row in rows]


def load_fill_page(connection, venue: str, *, limit: int, offset: int) -> list[tuple]:
    return connection.execute(
        f"""
        SELECT {_FILL_COLUMNS}
        FROM fills
        WHERE COALESCE(NULLIF(venue, ''), 'mexc_spot') = %(venue)s
        ORDER BY filled_at DESC, trade_id DESC
        LIMIT %(limit)s OFFSET %(offset)s
        """,
        {"venue": venue, "limit": limit, "offset": offset},
    ).fetchall()


def load_trade_summary(connection, venue: str, today) -> dict:
    row = connection.execute(
        """
        SELECT count(*)::integer,
               count(*) FILTER (WHERE filled_at >= %(today)s)::integer,
               count(*) FILTER (WHERE side = 'buy')::integer,
               count(*) FILTER (WHERE side = 'sell')::integer,
               count(*) FILTER (WHERE strategy_name = '未分類')::integer,
               COALESCE(SUM(quote_spent + quote_received), 0)
        FROM fills
        WHERE COALESCE(NULLIF(venue, ''), 'mexc_spot') = %(venue)s
        """,
        {"venue": venue, "today": today},
    ).fetchone()
    return {
        "count": row[0],
        "today": row[1],
        "buy": row[2],
        "sell": row[3],
        "unclassified": row[4],
        "volume": row[5],
    }


def load_fills_for_names(connection, venue: str, names: list[str]) -> list[tuple]:
    if not names:
        return []
    return connection.execute(
        f"""
        SELECT {_FILL_COLUMNS}
        FROM fills
        WHERE COALESCE(NULLIF(venue, ''), 'mexc_spot') = %(venue)s
          AND strategy_name = ANY(%(names)s)
        ORDER BY filled_at, trade_id
        """,
        {"venue": venue, "names": names},
    ).fetchall()


def load_open_fill_keys(connection) -> list[tuple[str, str]]:
    rows = connection.execute(
        """
        SELECT venue, strategy_name FROM (
            SELECT COALESCE(NULLIF(venue, ''), 'mexc_spot') AS venue,
                   strategy_name,
                   SUM(CASE WHEN side = 'sell' THEN quantity ELSE 0 END) AS sold,
                   SUM(CASE WHEN side = 'buy' THEN quantity ELSE 0 END) AS bought
            FROM fills
            GROUP BY 1, 2
        ) AS totals
        WHERE sold <> bought
        UNION
        SELECT venue, strategy_id
        FROM strategy_lots
        WHERE quantity > 0
        """
    ).fetchall()
    return [(row[0], row[1]) for row in rows]


def load_fills_for_keys(connection, keys: list[tuple[str, str]]) -> list[tuple]:
    if not keys:
        return []
    return connection.execute(
        f"""
        SELECT {_FILL_COLUMNS}
        FROM fills
        WHERE (COALESCE(NULLIF(venue, ''), 'mexc_spot'), strategy_name) IN (
            SELECT * FROM unnest(%(venues)s::text[], %(names)s::text[])
                AS keyed(venue, strategy_name)
        )
        ORDER BY filled_at, trade_id
        """,
        {"venues": [key[0] for key in keys], "names": [key[1] for key in keys]},
    ).fetchall()


def load_audit_page(connection, *, limit: int, offset: int) -> list[tuple]:
    return connection.execute(
        """
        SELECT recorded_at, kind, strategy, symbol, reason, discord_status, discord_detail, venue
        FROM audits
        ORDER BY recorded_at DESC, id DESC
        LIMIT %(limit)s OFFSET %(offset)s
        """,
        {"limit": limit, "offset": offset},
    ).fetchall()


def load_audit_summary(connection) -> dict:
    row = connection.execute(
        """
        SELECT count(*)::integer,
               count(*) FILTER (WHERE kind = 'order_success')::integer,
               count(*) FILTER (WHERE kind = 'order_failed')::integer,
               MAX(recorded_at) FILTER (WHERE kind = 'order_failed')
        FROM audits
        """
    ).fetchone()
    return {
        "count": row[0],
        "success": row[1],
        "failed": row[2],
        "latest_failure": row[3],
    }


def load_strategy_fills(connection, venue: str, strategy_id: str) -> list[tuple]:
    return connection.execute(
        f"""
        SELECT {_FILL_COLUMNS}
        FROM fills
        WHERE venue = %(venue)s AND strategy_name = %(strategy_id)s
        ORDER BY filled_at, trade_id
        """,
        {"venue": venue, "strategy_id": strategy_id},
    ).fetchall()


def load_audits(connection) -> list[tuple]:
    return connection.execute(
        """
        SELECT recorded_at, kind, strategy, symbol, reason, discord_status, discord_detail, venue
        FROM audits
        ORDER BY recorded_at, id
        """
    ).fetchall()


def load_latest_signal(connection) -> tuple | None:
    return connection.execute(
        """
        SELECT recorded_at, kind, strategy, symbol, reason, discord_status, discord_detail, venue
        FROM audits
        WHERE kind = 'signal_received'
        ORDER BY recorded_at DESC, id DESC
        LIMIT 1
        """
    ).fetchone()


def _decimal(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def load_strategy_lots(connection, venue: str) -> dict[str, Decimal]:
    rows = connection.execute(
        "SELECT strategy_id, quantity FROM strategy_lots WHERE venue = %(venue)s",
        {"venue": venue},
    ).fetchall()
    return {row[0]: _decimal(row[1]) for row in rows}


def load_all_strategy_lots(connection) -> dict[tuple[str, str], Decimal]:
    rows = connection.execute("SELECT venue, strategy_id, quantity FROM strategy_lots").fetchall()
    return {(row[0], row[1]): _decimal(row[2]) for row in rows}


def save_strategy_lot(connection, venue: str, strategy_id: str, quantity: Decimal) -> None:
    if quantity <= 0:
        connection.execute(
            "DELETE FROM strategy_lots WHERE venue = %(venue)s AND strategy_id = %(strategy_id)s",
            {"venue": venue, "strategy_id": strategy_id},
        )
        return
    connection.execute(
        """
        INSERT INTO strategy_lots (venue, strategy_id, quantity)
        VALUES (%(venue)s, %(strategy_id)s, %(quantity)s)
        ON CONFLICT (venue, strategy_id) DO UPDATE SET quantity = EXCLUDED.quantity
        """,
        {"venue": venue, "strategy_id": strategy_id, "quantity": quantity},
    )


def load_close_applied(connection, venue: str, strategy_id: str) -> Decimal | None:
    row = connection.execute(
        """
        SELECT applied FROM strategy_close_gap
        WHERE venue = %(venue)s AND strategy_id = %(strategy_id)s
        """,
        {"venue": venue, "strategy_id": strategy_id},
    ).fetchone()
    if row is None:
        return None
    return _decimal(row[0])


def save_close_applied(connection, venue: str, strategy_id: str, applied: Decimal) -> None:
    connection.execute(
        """
        INSERT INTO strategy_close_gap (venue, strategy_id, applied)
        VALUES (%(venue)s, %(strategy_id)s, %(applied)s)
        ON CONFLICT (venue, strategy_id) DO UPDATE SET applied = EXCLUDED.applied
        """,
        {"venue": venue, "strategy_id": strategy_id, "applied": applied},
    )


def load_open_applied(connection, venue: str, strategy_id: str) -> Decimal | None:
    row = connection.execute(
        """
        SELECT applied FROM strategy_open_gap
        WHERE venue = %(venue)s AND strategy_id = %(strategy_id)s
        """,
        {"venue": venue, "strategy_id": strategy_id},
    ).fetchone()
    if row is None:
        return None
    return _decimal(row[0])


def save_open_applied(connection, venue: str, strategy_id: str, applied: Decimal) -> None:
    connection.execute(
        """
        INSERT INTO strategy_open_gap (venue, strategy_id, applied)
        VALUES (%(venue)s, %(strategy_id)s, %(applied)s)
        ON CONFLICT (venue, strategy_id) DO UPDATE SET applied = EXCLUDED.applied
        """,
        {"venue": venue, "strategy_id": strategy_id, "applied": applied},
    )


def remember_open_applied(connection, venue: str, strategy_id: str, applied: Decimal) -> None:
    connection.execute(
        """
        INSERT INTO strategy_open_gap (venue, strategy_id, applied)
        VALUES (%(venue)s, %(strategy_id)s, %(applied)s)
        ON CONFLICT (venue, strategy_id) DO NOTHING
        """,
        {"venue": venue, "strategy_id": strategy_id, "applied": applied},
    )


def load_applied_fill(connection, venue: str, order_key: str) -> Decimal:
    row = connection.execute(
        """
        SELECT filled FROM strategy_lot_applied
        WHERE venue = %(venue)s AND order_key = %(order_key)s
        """,
        {"venue": venue, "order_key": order_key},
    ).fetchone()
    if row is None:
        return Decimal("0")
    return _decimal(row[0])


def save_applied_fill(connection, venue: str, order_key: str, filled: Decimal) -> None:
    connection.execute(
        """
        INSERT INTO strategy_lot_applied (venue, order_key, filled)
        VALUES (%(venue)s, %(order_key)s, %(filled)s)
        ON CONFLICT (venue, order_key) DO UPDATE SET filled = EXCLUDED.filled
        """,
        {"venue": venue, "order_key": order_key, "filled": filled},
    )


def load_spot_meta(connection) -> dict[str, tuple[str, int]]:
    rows = connection.execute("SELECT strategy_id, symbol, bought_at_ms FROM strategy_spot_meta").fetchall()
    return {row[0]: (row[1], int(row[2])) for row in rows}


def save_spot_meta(connection, strategy_id: str, symbol: str, bought_at_ms: int) -> None:
    connection.execute(
        """
        INSERT INTO strategy_spot_meta (strategy_id, symbol, bought_at_ms)
        VALUES (%(strategy_id)s, %(symbol)s, %(bought_at_ms)s)
        ON CONFLICT (strategy_id) DO UPDATE
        SET symbol = EXCLUDED.symbol, bought_at_ms = EXCLUDED.bought_at_ms
        """,
        {"strategy_id": strategy_id, "symbol": symbol, "bought_at_ms": bought_at_ms},
    )


def delete_spot_meta(connection, strategy_id: str) -> None:
    connection.execute(
        "DELETE FROM strategy_spot_meta WHERE strategy_id = %(strategy_id)s",
        {"strategy_id": strategy_id},
    )


def load_sold_exits(connection) -> dict[str, int]:
    rows = connection.execute("SELECT strategy_id, exit_bar_close_ms FROM strategy_sold_exits").fetchall()
    return {row[0]: int(row[1]) for row in rows}


def save_sold_exit(connection, strategy_id: str, exit_bar_close_ms: int) -> None:
    connection.execute(
        """
        INSERT INTO strategy_sold_exits (strategy_id, exit_bar_close_ms)
        VALUES (%(strategy_id)s, %(exit_bar_close_ms)s)
        ON CONFLICT (strategy_id) DO UPDATE SET exit_bar_close_ms = EXCLUDED.exit_bar_close_ms
        """,
        {"strategy_id": strategy_id, "exit_bar_close_ms": exit_bar_close_ms},
    )


def venue_was_synced(connection, venue: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM strategy_lot_sync WHERE venue = %(venue)s",
        {"venue": venue},
    ).fetchone()
    return row is not None


def mark_venue_synced(connection, venue: str, synced_at: datetime) -> None:
    connection.execute(
        """
        INSERT INTO strategy_lot_sync (venue, synced_at)
        VALUES (%(venue)s, %(synced_at)s)
        ON CONFLICT (venue) DO UPDATE SET synced_at = EXCLUDED.synced_at
        """,
        {"venue": venue, "synced_at": synced_at},
    )


def load_arcus_lots(connection) -> dict[str, Decimal]:
    return load_strategy_lots(connection, "arcus")


def save_arcus_lot(connection, strategy_id: str, quantity: Decimal) -> None:
    save_strategy_lot(connection, "arcus", strategy_id, quantity)


def trade_id_constraint_types(connection) -> set[str]:
    rows = connection.execute(
        """
        SELECT c.contype
        FROM pg_catalog.pg_constraint AS c
        JOIN pg_catalog.pg_class AS rel ON rel.oid = c.conrelid
        JOIN pg_catalog.pg_namespace AS nsp ON nsp.oid = rel.relnamespace
        JOIN pg_catalog.pg_attribute AS att
          ON att.attrelid = rel.oid
         AND att.attnum = ANY (c.conkey)
        WHERE nsp.nspname = current_schema()
          AND rel.relname = 'fills'
          AND att.attname = 'trade_id'
          AND c.contype IN ('p', 'u')
        """
    ).fetchall()
    return {row[0] for row in rows}
