INSERT INTO rp_signal_receipts (
  receipt_id, producer_id, producer_seq, received_at, body_redacted, body_truncated,
  body_sha256, outcome, execution_mode, kill_switch, app_version, max_bar_age_seconds
) VALUES (
  '33333333-3333-3333-3333-333333333333', 'p', 3, now(), '{"secret":"x"}'::jsonb,
  false, 'abc', 'accepted', 'dry_run', false, 'test', 60
);
