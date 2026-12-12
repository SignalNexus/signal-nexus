-- Phase 1 v2 research tables. Do not call this from create_schema().
-- Does not alter strategy_stops. Owner is the migration role.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'signalnexus') THEN
    CREATE ROLE signalnexus LOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rp_research_reader') THEN
    CREATE ROLE rp_research_reader LOGIN;
  END IF;
END $$;

GRANT USAGE ON SCHEMA public TO signalnexus, rp_research_reader;

CREATE OR REPLACE FUNCTION rp_reject_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  RAISE EXCEPTION 'research journal is append only';
END;
$$;

CREATE TABLE IF NOT EXISTS rp_signal_receipts (
    receipt_id uuid PRIMARY KEY,
    producer_id text NOT NULL,
    producer_seq bigint NOT NULL,
    received_at timestamptz NOT NULL,
    body_redacted jsonb NOT NULL,
    body_truncated boolean NOT NULL,
    body_sha256 text NOT NULL,
    strategy_id text,
    symbol text,
    action text,
    bar_time_raw text,
    bar_time timestamptz,
    exit_bar_close_raw text,
    exit_bar_close timestamptz,
    client_order_id text,
    signal_key text,
    outcome text NOT NULL CHECK (outcome IN ('accepted', 'rejected', 'duplicate')),
    reject_stage text,
    reject_reason text,
    config_version_id text,
    execution_mode text NOT NULL CHECK (execution_mode IN ('live', 'dry_run')),
    kill_switch boolean NOT NULL,
    app_version text NOT NULL,
    max_bar_age_seconds integer NOT NULL,
    UNIQUE (producer_id, producer_seq),
    CHECK (NOT (body_redacted ? 'secret'))
);

CREATE TABLE IF NOT EXISTS rp_signal_events (
    event_id uuid PRIMARY KEY,
    receipt_id uuid NOT NULL,
    producer_id text NOT NULL,
    producer_seq bigint NOT NULL,
    recorded_at timestamptz NOT NULL,
    venue text NOT NULL,
    stage text NOT NULL CHECK (stage IN (
        'targeted', 'killed', 'dry_run', 'admission_blocked', 'not_sent',
        'resend_skipped', 'accepted', 'filled', 'order_failed',
        'result_unknown', 'follow_up_failed'
    )),
    size_quote numeric,
    leverage numeric,
    reason_code text,
    reason_text text,
    gate_id text,
    order_status text,
    average_price numeric,
    realized numeric,
    UNIQUE (producer_id, producer_seq)
);

CREATE TABLE IF NOT EXISTS rp_protective_events (
    event_id uuid PRIMARY KEY,
    arm_id uuid NOT NULL,
    event_type text NOT NULL CHECK (event_type IN (
        'armed', 'rearmed', 'triggered', 'exit_accepted', 'exit_filled',
        'exit_failed', 'skipped', 'closed', 'cancelled'
    )),
    cause text,
    recorded_at timestamptz NOT NULL,
    venue text NOT NULL,
    strategy_id text NOT NULL,
    symbol text NOT NULL,
    side text NOT NULL CHECK (side IN ('long', 'short')),
    config_version_id text,
    policy_source text,
    entry_price numeric,
    entry_order_key text,
    lot_quantity numeric,
    loss_pct numeric,
    profit_pct numeric,
    stop_price numeric,
    take_profit_price numeric,
    trigger text,
    trigger_level numeric,
    mark_price numeric,
    mark_source text,
    mark_fetched_at timestamptz,
    exit_client_order_id text,
    exit_action text,
    attempt_count integer,
    average_price numeric,
    realized numeric,
    lot_before numeric,
    lot_after numeric,
    kill_switch boolean,
    CHECK (
        (event_type = 'armed'
            AND entry_price IS NOT NULL
            AND entry_order_key IS NOT NULL
            AND policy_source IS NOT NULL
            AND (stop_price IS NOT NULL OR take_profit_price IS NOT NULL))
        OR (event_type = 'rearmed' AND cause IS NOT NULL)
        OR (event_type = 'triggered'
            AND trigger IS NOT NULL
            AND trigger_level IS NOT NULL
            AND mark_price IS NOT NULL
            AND mark_source IS NOT NULL
            AND mark_fetched_at IS NOT NULL
            AND exit_client_order_id IS NOT NULL
            AND attempt_count IS NOT NULL)
        OR (event_type = 'exit_filled'
            AND average_price IS NOT NULL
            AND lot_before IS NOT NULL
            AND lot_after IS NOT NULL
            AND exit_client_order_id IS NOT NULL)
        OR (event_type IN ('exit_failed', 'skipped', 'cancelled') AND cause IS NOT NULL)
        OR (event_type IN ('exit_accepted', 'closed'))
    )
);

CREATE TABLE IF NOT EXISTS rp_control (
    id boolean PRIMARY KEY DEFAULT TRUE CHECK (id),
    enabled boolean NOT NULL DEFAULT FALSE
);

INSERT INTO rp_control (id, enabled) VALUES (TRUE, FALSE)
ON CONFLICT (id) DO NOTHING;

DO $$
DECLARE
    name text;
BEGIN
    FOREACH name IN ARRAY ARRAY[
        'rp_signal_receipts',
        'rp_signal_events',
        'rp_protective_events'
    ]
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS %I_reject_update ON %I', name, name);
        EXECUTE format('DROP TRIGGER IF EXISTS %I_reject_delete ON %I', name, name);
        EXECUTE format('DROP TRIGGER IF EXISTS %I_reject_truncate ON %I', name, name);
        EXECUTE format(
            'CREATE TRIGGER %I_reject_update BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION rp_reject_mutation()',
            name, name
        );
        EXECUTE format(
            'CREATE TRIGGER %I_reject_delete BEFORE DELETE ON %I FOR EACH ROW EXECUTE FUNCTION rp_reject_mutation()',
            name, name
        );
        EXECUTE format(
            'CREATE TRIGGER %I_reject_truncate BEFORE TRUNCATE ON %I FOR EACH STATEMENT EXECUTE FUNCTION rp_reject_mutation()',
            name, name
        );
        EXECUTE format('REVOKE ALL ON TABLE %I FROM PUBLIC', name);
        EXECUTE format('REVOKE ALL ON TABLE %I FROM signalnexus', name);
        EXECUTE format('GRANT SELECT, INSERT ON TABLE %I TO signalnexus', name);
        EXECUTE format('REVOKE ALL ON TABLE %I FROM rp_research_reader', name);
        EXECUTE format('GRANT SELECT ON TABLE %I TO rp_research_reader', name);
    END LOOP;
END $$;

REVOKE ALL ON TABLE rp_control FROM PUBLIC;
REVOKE ALL ON TABLE rp_control FROM signalnexus;
GRANT SELECT ON TABLE rp_control TO signalnexus;
GRANT UPDATE (enabled) ON TABLE rp_control TO signalnexus;
REVOKE ALL ON TABLE rp_control FROM rp_research_reader;
GRANT SELECT ON TABLE rp_control TO rp_research_reader;
