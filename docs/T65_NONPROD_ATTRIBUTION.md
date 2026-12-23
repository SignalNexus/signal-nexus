# T65 Non-production Attribution

Date: 2026-12-23

T64 Config Load Receipt, config hash, config version ID, Order correlation, and Fill correlation are reused. No second receipt engine was added.

T65 adds:

- duplicate Order / Fill event rejection
- Analytics-compatible read model with `live_fill=false`
- real runtime config load test when `ops/runtime/strategies.yml` is present

Receipt remains default-off unless `SIGNAL_NEXUS_CONFIG_RECEIPT_DIR` is set.

Simulated events are not live fills. Production runtime is unchanged.
