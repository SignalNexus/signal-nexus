-- Run outside a transaction. CREATE INDEX CONCURRENTLY cannot run inside one.

CREATE INDEX CONCURRENTLY IF NOT EXISTS rp_signal_receipts_strategy_received_idx
    ON rp_signal_receipts (strategy_id, received_at);

CREATE INDEX CONCURRENTLY IF NOT EXISTS rp_signal_receipts_signal_key_idx
    ON rp_signal_receipts (signal_key);

CREATE INDEX CONCURRENTLY IF NOT EXISTS rp_signal_receipts_client_order_id_idx
    ON rp_signal_receipts (client_order_id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS rp_signal_receipts_received_at_idx
    ON rp_signal_receipts (received_at);

CREATE INDEX CONCURRENTLY IF NOT EXISTS rp_signal_events_receipt_idx
    ON rp_signal_events (receipt_id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS rp_signal_events_venue_stage_recorded_idx
    ON rp_signal_events (venue, stage, recorded_at);

CREATE INDEX CONCURRENTLY IF NOT EXISTS rp_protective_events_venue_strategy_recorded_idx
    ON rp_protective_events (venue, strategy_id, recorded_at);

CREATE INDEX CONCURRENTLY IF NOT EXISTS rp_protective_events_arm_idx
    ON rp_protective_events (arm_id);

CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS rp_protective_events_armed_arm_uidx
    ON rp_protective_events (arm_id) WHERE event_type = 'armed';

CREATE INDEX CONCURRENTLY IF NOT EXISTS rp_protective_events_exit_client_order_idx
    ON rp_protective_events (exit_client_order_id);
