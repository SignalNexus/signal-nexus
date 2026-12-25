-- T75 production evidence readiness. Do not apply without Owner approval.
-- Nullable columns only. Past rows stay NULL/unknown. No backfill. No DROP.

ALTER TABLE fills ADD COLUMN IF NOT EXISTS strategy_version text;
ALTER TABLE fills ADD COLUMN IF NOT EXISTS config_version_id text;
ALTER TABLE fills ADD COLUMN IF NOT EXISTS strategy_definition_version text;

ALTER TABLE rp_signal_receipts ADD COLUMN IF NOT EXISTS strategy_version text;
ALTER TABLE rp_signal_receipts ADD COLUMN IF NOT EXISTS strategy_definition_version text;
-- rp_signal_receipts.config_version_id already exists.

-- Rollback:
-- 1. Unset SIGNAL_NEXUS_VERSION_EVIDENCE_WRITER
-- 2. Unset SIGNAL_NEXUS_DEFINITION_ROOT
-- 3. Unset SIGNAL_NEXUS_CONFIG_RECEIPT_DIR
-- 4. Leave nullable columns in place; do not DELETE fills or receipts
-- 5. Readers fall back to unknown when columns are unused
