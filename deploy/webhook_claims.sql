-- Durable webhook claim and UNKNOWN recovery history.
-- Apply on the Analytics PostgreSQL database. Do not run against production from this workspace.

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
);

CREATE INDEX IF NOT EXISTS webhook_claims_strategy_status_idx
    ON webhook_claims (strategy_id, claim_status);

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
);
