-- Nullable receipt version columns. Do not apply from this task.
-- Production already received these columns during T77.
ALTER TABLE rp_signal_receipts ADD COLUMN IF NOT EXISTS strategy_version text;
ALTER TABLE rp_signal_receipts ADD COLUMN IF NOT EXISTS strategy_definition_version text;
ALTER TABLE fills ADD COLUMN IF NOT EXISTS strategy_definition_version text;
