# T97 Open Backlog

Re-evaluated against snapshot `2026-12-25T15:42:07Z`.

Priority is judged against the original goal: existing-strategy evaluation and optimization. Execution, protection, and evidence defects stay visible even when they are not themselves an optimization apply.

Already solved items are not reopened:

- Render sender recovery after T82 / T86, except the still-Reported Render SHA
- Historical backfill guard after T95 Production verification
- Core VM identity after governed deploy `b18c338`
- Trading YAML mutation: hash unchanged

## P0

### P0-1. PR #36 Receipt / Event ordering

- Issue: Production can persist events before the matching receipt. Two orphan events remain.
- Evidence: PR #36 OPEN at `5b69aa3`. CI pass. Review empty. Events 19-30 arrived before receipts 156-158 and later joined. Orphan events 11-12 remain. Current runtime is `b18c338`, which does not contain PR #36.
- Blocker: Owner merge. Dual deploy of Render Sender and Core VM Analytics.
- Dependency: Public export, caller pin, governed Core deploy, governed Render upgrade.
- Expected Outcome: Next natural signal stores receipt before events. Analytics rejects events whose receipt is missing. No new orphan. No event loss.
- Owner Action: Review PR #36. Merge only if accepted. Approve both deploys together. Do not approve a one-sided deploy.

### P0-2. Pine / Python trade-level parity

- Issue: Live Pine and Python BT engine for `eth_short_bear_rectangle` are not proven equivalent.
- Evidence: Live `def-76c9980670981d08`. BT `def-127a1a1104beae66`. Definition Comparable False. T96 artifacts preserved.
- Blocker: Parity not Evidence Verified. Hash difference alone is insufficient.
- Dependency: Same OHLCV, parameters, timeframe, entry / exit, signal timing, fill assumptions, cost assumptions.
- Expected Outcome: Parity Evidence Verified, or remaining mismatches listed. Definition Comparable stays False until then.
- Owner Action: None to start read-only / non-production parity work. Any Production change still needs approval.

### P0-3. Receipt → Fill live verification

- Issue: Correlation must be proven on live keys, not timestamps.
- Evidence: T97 observed one unique join: receipt 156 `client_order_id` equals one risex fill, exchange id `21112805`, definition and config present. Receipts 157-158 had no fill because the position was already flat. Blank `client_order_id` fills remain 4338.
- Blocker: One live join is not full live verification. Historical blanks stay Unknown without a unique non-timestamp key.
- Dependency: Backfill guard remains in force. No historical rewrite.
- Expected Outcome: Additional natural fills join by `client_order_id` or another unique exchange key. Historical unknowns stay unknown.
- Owner Action: None for continued read-only observation. Historical backfill requires Owner approval and is not requested.

### P0-4. Production Evidence Integrity

- Issue: Optimization cannot proceed on incomplete or rewritten evidence.
- Evidence: Verified Comparable 0 / 110. Fills with unknown definition 4574. Orphan events 2. T96 / T97 artifacts must stay immutable.
- Blocker: Definition, config, capital, cost, and period gates.
- Dependency: P0-2, cost evidence, no overwrite of artifacts.
- Expected Outcome: Evidence gaps stay explicit. No second ledger. No gate loosening.
- Owner Action: Reject any proposal that treats current BT or live PF as Verified Comparable.

## P1

### P1-1. Funding / Slippage / Cost

- Issue: Live and BT cost models are unknown or incomplete.
- Evidence: Portal reasons include `funding_unknown`, `slippage_unknown`, `live_cost_model_unknown`. T96 BT modeled fee only.
- Blocker: Cost fields are not on the Analytics reconstruction as verified live costs.
- Dependency: Existing Analytics fee fields. Do not invent a new PnL engine.
- Expected Outcome: Cost model Evidence Verified or remaining Unknowns listed.
- Owner Action: None until a concrete evidence plan is proposed.

### P1-2. Capital Basis

- Issue: Live capital basis is unknown. BT uses `order_quote_10`.
- Evidence: Portal `live_capital_basis_unknown`. T96 BT `capital_basis` `order_quote_10`.
- Blocker: Comparable profit rate needs a known live capital basis.
- Dependency: Production config and fill quote evidence.
- Expected Outcome: Live capital basis known, or comparison stays Not Comparable.
- Owner Action: Trading YAML stays unchanged unless Owner later approves a config apply.

### P1-3. Fee Asset Normalization

- Issue: Mixed fee assets cannot be summed.
- Evidence: Bear lighter fees observed in USDG. Portal keeps mixed-asset fee sum null.
- Blocker: No verified conversion to one PnL unit.
- Dependency: Analytics fee_asset evidence.
- Expected Outcome: Fees remain per asset until a verified conversion exists.
- Owner Action: None.

### P1-4. Control Probe Production Status and Control Main CI

- Issue: Control Main CI failed after PR #39. T95 mapping tests import Core `app` and fail with `ModuleNotFoundError`.
- Evidence: Control CI run `51788495681` on `b3282bc`. `core-parity` and `research-engine` succeeded. `contract` failed.
- Blocker: Control Main is not CI-green. Probe Production status after T95 mapping is not re-Verified in T97.
- Dependency: Control must keep the no-Core-import runtime rule, or CI must provide a pinned Core tree without violating that rule.
- Expected Outcome: Control Main CI success, and probe status recorded from a read-only Production check.
- Owner Action: Decide whether Control CI repair is the next Control task. Merge remains Owner-only.

### P1-5. Historical Receipt Gap RCA

- Issue: Historical receipts / fills still have large unknown definition and blank client-order coverage.
- Evidence: Receipts unknown definition 120 / 157. Fills unknown definition 4574 / 4617. Blank client ids 4338.
- Blocker: Backfill is not authorized. Unknown stays Unknown.
- Dependency: P0-3, P0-4.
- Expected Outcome: RCA of remaining historical gaps without rewriting rows.
- Owner Action: Historical backfill remains Not Approved.

### P1-6. Arcus New-order Replay Observation

- Issue: Arcus replay idempotency was fixed in Core #33. New live Arcus orders still need observation.
- Evidence: T97 snapshot has no Arcus lot in the 8 live lots. No new Arcus fill was inspected in T97 beyond current lots / stops.
- Blocker: Live Observed evidence for a new Arcus order after the fix is Unknown in this snapshot.
- Dependency: Next natural Arcus signal.
- Expected Outcome: Replay does not double lots or re-arm a cancelled stop.
- Owner Action: None for read-only observation.

### P1-7. Control pin drift

- Issue: Control pins lag current mains.
- Evidence: Control Core pin `47995c5`. Research pin `7e50c91`. Fundamental pin `acd3161`. Current mains are Core `fa9e273`, Research `1f3a797`, Fundamental `6953a64`.
- Blocker: Pin update is an Owner-approved Control change. T97 did not update pins.
- Dependency: Control CI health.
- Expected Outcome: Pins match Owner-approved mains, or the lag stays explicit.
- Owner Action: Approve any pin update. Do not treat current Control pins as current mains.

## Not in current backlog

- New strategy development
- New comparison engine
- New PnL engine
- Optimization Apply
- Deletion of T96 / T97 artifacts
- Reclassification of Armed stops as Functionally Verified without new evidence

## Suggested order after handover

1. Re-fetch current state.
2. Pine / Python parity for `eth_short_bear_rectangle`.
3. Continue Receipt → Fill observation on later natural fills.
4. Owner decision on PR #36.
5. Control CI / pin drift only after P0 evidence work, unless Control CI blocks a required evaluation.
