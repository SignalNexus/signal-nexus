INSERT INTO rp_signal_receipts (
  receipt_id, producer_id, producer_seq, received_at, body_redacted, body_truncated,
  body_sha256, outcome, execution_mode, kill_switch, app_version, max_bar_age_seconds
) VALUES (
  '11111111-1111-1111-1111-111111111111', 'p', 1, now(), '{"action":"BUY"}'::jsonb,
  false, 'abc', 'accepted', 'dry_run', false, 'test', 60
);
SET ROLE signalnexus;
INSERT INTO rp_signal_receipts (
  receipt_id, producer_id, producer_seq, received_at, body_redacted, body_truncated,
  body_sha256, outcome, execution_mode, kill_switch, app_version, max_bar_age_seconds
) VALUES (
  '22222222-2222-2222-2222-222222222222', 'p', 2, now(), '{"action":"BUY"}'::jsonb,
  false, 'abc', 'accepted', 'dry_run', false, 'test', 60
);
RESET ROLE;
