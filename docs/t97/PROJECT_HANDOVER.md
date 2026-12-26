# T97 Project Handover

Date: 2026-12-25  
Snapshot: `2026-12-25T15:42:07Z`  
Purpose: executable continuity package. No new feature work. No Production change.

Canonical design remains:

- Core public docs under `docs/DOCUMENTATION_STRUCTURE.md` and `docs/architecture/ARCHITECTURE.md`
- Control `docs/ARCHITECTURE.md` and `docs/ANALYTICS_REUSE.md`
- Existing Portal Comparison and Analytics reconstruction

This file does not replace those documents.

## 1. Project Goal

AI Strategy Optimization Platform:

Existing Strategies
→ Updated Backtests
→ Live Performance Comparison
→ Evidence-based Optimization
→ Proposal
→ Human Approval
→ Controlled Apply
→ Observation
→ Feedback

Optimization Targets:

- Strategy Enable / Disable
- Position Sizing
- Venue Allocation
- Long / Short Allocation

The project evaluates and optimizes existing strategies. New strategy research is future reuse.

Current optimization state at snapshot:

- Verified Comparable: 0 / 110
- Optimizable Strategy: 0
- Optimization COMPLETE: False
- Proposal apply: not approved, not executed

## 2. Architecture and Source of Truth

### Execution Plane — Signal Nexus Core

Repository: `https://github.com/SoriRodriguez/signal-nexus-dev`

- Webhook ingest
- Execution and venue routing
- Protective exit
- Position / lot ledger used by Core runtime
- Analytics API and Portal

Analytics reconstructs Fill / Position / PnL from Production `fills`. That reconstruction is the Source of Truth. Control consumes Analytics aggregates. Control does not keep a second fill ledger.

### Control Plane — AI Strategy Optimization Control

Repository: `https://github.com/SoriRodriguez/signal-nexus-control`

- Evaluation
- Comparison consumption
- Proposal
- Approval
- Controlled Apply contracts

WP11 live Apply is not Production-enabled. WP12 production observation is not Production-enabled. Control does not import Core at runtime.

### Research

Repository: `https://github.com/SignalNexus-Backup/research`

- Historical data
- Backtests
- PIT evidence
- Definition / config version metadata
- Cost model
- Walk-forward

Fundamental macro inputs: `https://github.com/SoriRodriguez/signal-nexus-fundamental`

### Deployment

```text
Core Main
→ Public Export (`SignalNexus/signal-nexus`)
→ Caller Pin (`SoriRodriguez/signal-nexus-deploy` `core-pin`)
→ Governed GitHub Actions
→ Production Runtime
```

Render Sender is a separate runtime from Core VM. A Core VM deploy does not by itself upgrade Render.

Production identity is `DEPLOY_IDENTITY.json` on the host, not an assumption that the host equals Core Main.

## 3. Repository Inventory

### Signal Nexus Core

| Field | Value |
| --- | --- |
| URL | https://github.com/SoriRodriguez/signal-nexus-dev |
| Purpose | Execution plane, Analytics, Portal, governed deploy workflows |
| Main Branch | `main` |
| Main HEAD | `fa9e273e0c80c72b77db43b6b4adf1f779287dda` |
| Open PR | #36 Receipt / Event ordering |
| Recent Merged PR | #35 fill correlation key preservation; #34 receipt client order id correlation |
| CI Status | Main `release-gate` and `artifact-dry-run` success. `analytics-vm` skipped because deploy flag is off |
| Runtime Dependency | Production Core VM and Render Sender |
| Pin / Version | Public export `b18c338` from this Main |
| Deployment Path | Main → public export → caller pin → caller `deploy` / `render-upgrade` |
| Current Blockers | PR #36 undeployed. Core Main is not the running VM commit |

### Public Core Export

| Field | Value |
| --- | --- |
| URL | https://github.com/SignalNexus/signal-nexus |
| Purpose | Public Core surface exported from private Core |
| Main Branch | `main` |
| Main HEAD | `b18c33807bd6eb7a7343cc840819421d24e64d1c` |
| Open PR | none observed |
| Recent Merged PR | export commit `Export surface A from fa9e273e... (public-20261225005)` |
| CI Status | pages build success on `b18c338` |
| Runtime Dependency | Caller pin and Production VM |
| Pin / Version | this SHA is the current caller pin and Core VM identity |
| Deployment Path | export from Core Main, then caller pin |
| Current Blockers | none for current Production identity. Next export waits for Owner-approved Core Main change |

### Caller Deployment Repository

| Field | Value |
| --- | --- |
| URL | https://github.com/SoriRodriguez/signal-nexus-deploy |
| Purpose | Governed Production deploy and Render upgrade |
| Main Branch | `main` |
| Main HEAD | `6844c4993891d5aebec92a989b890fed5049d084` |
| Open PR | none |
| Recent Merged PR | #4 pin public core `b18c338` |
| CI Status | last `deploy` success `2026-12-25T13:36:43Z` |
| Runtime Dependency | Production VM SSH and Render credentials stored as repository secrets. Secret values are not recorded here |
| Pin / Version | `core-pin` = `b18c33807bd6eb7a7343cc840819421d24e64d1c` |
| Deployment Path | `deploy.yml` for Core VM. `render-upgrade.yml` for Render Sender |
| Current Blockers | Render last upgrade remains the earlier pin `17016693`. Core VM and Render are not on the same SHA |

### AI Strategy Optimization Control

| Field | Value |
| --- | --- |
| URL | https://github.com/SoriRodriguez/signal-nexus-control |
| Purpose | Control plane for evaluation, comparison consumption, proposal, approval, apply contracts |
| Main Branch | `main` |
| Main HEAD | `b3282bc252e9e4f34fab9ea2052133939eb4ce71` |
| Open PR | none |
| Recent Merged PR | #39 reuse Core mapping in the SN safety probe |
| CI Status | Main CI failure. `contract` job: T95 mapping tests cannot import Core `app` |
| Runtime Dependency | Research and Fundamental pins for CI. Production probe is a separate Owner-governed path |
| Pin / Version | Core pin `47995c5e4eb946b4f551eadd67152f06acc25cbd`. Research pin `7e50c91395bc8824f977d25a97d768b1409f93a0`. Fundamental pin `acd316168a0562c1f5cf07bb675007a44c3a77a9` |
| Deployment Path | Control is not the Trading Production runtime |
| Current Blockers | Main CI failure. Pins lag current mains. T76 handover PR #35 merged into `feat/t75-strategy-definition-version`, and `docs/handover/` is absent from Control Main |

### Fundamental Signal Platform

| Field | Value |
| --- | --- |
| URL | https://github.com/SoriRodriguez/signal-nexus-fundamental |
| Purpose | Macro event inputs used by Research / Control |
| Main Branch | `main` |
| Main HEAD | `6953a64c23615c77f73dc7bcb05e9cdb003f345a` |
| Open PR | none |
| Recent Merged PR | #2 T75 macro BT definition version remains unknown |
| CI Status | Main CI success on `6953a64` |
| Runtime Dependency | Control CI checkout via `FUNDAMENTAL_READ_TOKEN`. Token value is not recorded here |
| Pin / Version | Control still pins `acd316168a0562c1f5cf07bb675007a44c3a77a9` |
| Deployment Path | not a Trading Production deploy unit |
| Current Blockers | Control pin lag. Macro BT definition remains unknown unless a later Evidence Verified source exists |

### Research Repository

| Field | Value |
| --- | --- |
| URL | https://github.com/SignalNexus-Backup/research |
| Purpose | Historical data, BT engines, definition metadata |
| Main Branch | `main` |
| Main HEAD | `1f3a7975facf757e80da4b309bfb9f8aed05a84c` |
| Open PR | none |
| Recent Merged PR | #12 T75 future BT definition version metadata |
| CI Status | no GitHub Actions runs listed for Research Main in this inspection |
| Runtime Dependency | Control CI checkout via `RESEARCH_READ_TOKEN`. Token value is not recorded here |
| Pin / Version | Control still pins `7e50c91395bc8824f977d25a97d768b1409f93a0` |
| Deployment Path | Research Production host is Trading Production. Research code deploy is Owner-governed |
| Current Blockers | Control pin lag. Stored YAML BT rows are not automatically the latest engine output |

### Dependency map

```text
Research Main / Fundamental Main
        ↓ pins (currently stale)
Control Main  --reads--> Analytics aggregates, stored BT YAML, Research engine
        ↓ proposal / approval / apply contracts
Owner approval
        ↓
Core Main → Public Export → Caller Pin → Production VM
                                      → Render Sender (separate upgrade)
TradingView → Render / Core webhook → venues
Production fills → Analytics → Portal Comparison
```

## 4. Production Runtime Inventory

See [CURRENT_STATE.md](CURRENT_STATE.md) for the full snapshot.

Summary at `2026-12-25T15:42:07Z`:

- Core VM `b18c338`, health ok
- Render health ok, running commit Reported `17016693`
- Caller pin `b18c338`
- Public export `b18c338`
- Trading YAML hash unchanged
- Receipts 157, Events 30, Fills 4617
- Lots 8, Armed 8, Holds 0
- Protective cycle healthy
- Trading YAML and Production DB unchanged by T97

## 5. Development History T75–T96

History below is the decision trail. It is not a transcript.

### T75 Strategy Definition Version

- Why: Strategy ID is not a version. Live and BT sources must be identified before comparison.
- What Changed: Definition Version and Config Version contracts. Future BT metadata. Unknown stays unknown.
- PR: Research #12 merged. Fundamental #2 merged. Control T75 work later merged through subsequent mains. Core T75 path continued into later evidence PRs.
- Test Evidence: T75 tests recorded in Control T76 notes.
- Production Status: later Runtime Enabled for new receipts. Historical fills remain mostly unknown.
- Remaining Gap: 34 / 69 YAML strategies have no unique Pine file. Most historical fills have unknown definition.

### T76 Logic Equivalence

- Why: comparison needs more than matching names.
- What Changed: local Pine replay versus locked Python engines on aligned bars.
- PR: Control T76 evidence docs. T76 handover PR #35 later merged to a feature base, not present on Control Main.
- Test Evidence: local replay only. TradingView was not executed.
- Production Status: not deployed by T76.
- Remaining Gap: Pine / Python trade-level parity for live `eth_short_bear_rectangle` is still unproven.

### T77 Unified BT and Production Evidence Activation

- Why: Production needed nullable evidence columns and unified BT evidence.
- What Changed: Production schema nullable columns. Unified BT artifacts. Runtime evidence path.
- PR: recorded in Control `docs/T77_UNIFIED_BT_EVIDENCE.md`.
- Test Evidence: local unified BT. Production overlay later recovered in T78.
- Production Status: evidence activation Runtime Enabled at T77. Live Evidence did not increase in that window.
- Remaining Gap: historical rows stay NULL. Overlay identity was later replaced by GitHub deploy.

### T78 GitHub Deploy Standardization

- Why: Production had been a VM overlay, not a single GitHub commit.
- What Changed: overlay returned to Core source. Artifact dry-run. Deploy identity file.
- PR: Core and Control T78 evidence PRs, later followed by governed deploys.
- Test Evidence: local dry-run. Production deploy waited for later Owner approval.
- Production Status: later Production uses GitHub identity. Current VM identity is `b18c338`.
- Remaining Gap: Render identity is still not exposed by `/health`.

### T79 Protective Exit

- Why: protection classification and cycle failures were blocking safe operation.
- What Changed: SN protective watch, cycle commit, later mapping and liveness work.
- PR: Core #22 #23, Control #37 #38.
- Test Evidence: T79 docs. Armed is not Functionally Verified.
- Production Status: later deploys enabled protective cycle evidence. Snapshot cycle is healthy.
- Remaining Gap: Functionally Verified protection is a separate claim from Armed.

### T80–T81 Config / Safety Evidence

- Why: upgrade must not silently apply trading config. Receipts must fail closed.
- What Changed: Core upgrade separated from config apply. Protective liveness. Receipt fail-closed.
- PR: Core #24 #25 #26.
- Test Evidence: T81 tests.
- Production Status: later Main Integrated and deployed through governed path.
- Remaining Gap: none reopened here unless a fresh defect appears.

### T82–T86 Render Sender Recovery and Latency

- Why: receipts and events stalled. Protective cycle was slow. Render upgrade needed a governed path.
- What Changed: sender recovery, timing evidence, Render upgrade separated from config apply, caller Render credentials reused.
- PR: Core #27 #28 #29 #30. Caller #1.
- Test Evidence: sender recovery tests. Later live receipts resumed.
- Production Status: Render last successful upgrade `2026-12-25T11:42:28Z` to Reported `17016693`.
- Remaining Gap: Render SHA not runtime-Verified. PR #36 sender change is not on Render.

### T90–T92 Position Mapping, Arcus Replay, Event Correlation

- Why: lots drifted from venue positions. Arcus replay re-armed cancelled stops. Multi-venue events lost receipt correlation.
- What Changed: lot / venue alignment, hold expiry, Arcus replay idempotency, event correlation to receipts.
- PR: Core #31 #32 #33. Caller #2 #3.
- Test Evidence: T90 / T92 tests.
- Production Status: later deployed. T97 snapshot lots and armed stops match at 8 / 8.
- Remaining Gap: Arcus new-order replay still needs continued live observation. Historical receipt gap RCA remains open.

### T94–T95 Receipt → Fill Correlation, Backfill Guard, Governed Deploy

- Why: fills lost receipt `client_order_id`. Re-ingest could rewrite correlation keys. Historical backfill could invent joins.
- What Changed: keep venue fills correlated to receipt client order id. Keep existing fill keys unchanged on re-ingest. Historical backfill guard. Control probe mapping.
- PR: Core #34 #35. Control #39. Caller #4.
- Test Evidence: T94 / T95 tests. T95-R2 Owner accepted governed deploy.
- Production Status: Core VM Production Deployed at `b18c338`. Backfill guard Production-verified in T95/T96. Blank `client_order_id` remains 4338 because historical rewrite is forbidden.
- Remaining Gap: Receipt → Fill was Not Live Observed at T96 close. T97 later observed one post-deploy join. Broader live verification remains open.

### T96 First BT Re-evaluation and Receipt / Event Ordering

- Why: first comparable attempt after evidence deploy. Orphan events appeared.
- What Changed: BT re-run for `eth_short_bear_rectangle`. Comparison without loosening gates. PR #36 sender buffer plus Analytics 409.
- PR: Core #36 OPEN.
- Test Evidence: T96 tests listed on PR #36. CI pass. Review empty.
- Production Status: PR #36 not merged, not deployed. T96 artifacts preserved in `docs/t97/artifacts/`.
- Remaining Gap: Definition Comparable False. Verified Comparable 0. Orphan events 2 remain. Receipt-before-event race still Live Observed.

## 6. Current Research and Optimization State

- Existing Strategy Count: 69
- Known Definition Count: 35 / 69 unique Pine matches on Production definition root
- BT Data Coverage: stored `strategy_results.yml` has 69 rows. T96 re-ran one strategy. Full updated-BT coverage of all 69 is Unknown in this snapshot
- PIT Integrity: Unknown for the full stored set. T96 artifacts record their own windows
- Live Evidence Coverage: 4617 fills. 43 fills have known definition. 72 fills have known config. Most live comparison rows still have unknown live definition / config
- Verified Comparable: 0 / 110
- Optimizable Strategy: 0
- Optimization COMPLETE: False
- Proposal Status: no approved Production proposal

### `eth_short_bear_rectangle`

Live Definition: `def-76c9980670981d08`  
BT Definition: `def-127a1a1104beae66`  
Definition Comparable: False  
Reason recorded by T96: Pine signal source and Python BT engine are different source kinds. Hash difference alone is not proof of logic mismatch. Parity is still unproven, so Definition Comparable stays False.

T96 latest-window BT:

- 295 trades
- 51 wins
- Net PnL 8.04 USDT
- PF 1.3291
- Funding Unknown
- Slippage Unknown
- Capital Basis `order_quote_10`
- Live Cost Model Unknown

These BT numbers are research outputs. They are not Verified Profitability.

T97 reconstruction on 4617 fills still yields Verified Comparable 0 / 110. Bear live rows remain not comparable. Example latest-artifact risex reasons include `strategy_version_mismatch`, `configuration_version_unknown`, `funding_unknown`, `slippage_unknown`, `period_mismatch`, `live_strategy_version_unknown`, `live_configuration_version_unknown`, `live_capital_basis_unknown`, `live_cost_model_unknown`.

## 7. PR #36 Handover

URL: https://github.com/SoriRodriguez/signal-nexus-dev/pull/36

| Field | Value |
| --- | --- |
| Purpose | Receipt before Event. Orphan Event prevention. Retry / correlation |
| Branch | `feat/t96-receipt-event-order` |
| Commit | `5b69aa36cc113fee54232a1353733d6c4fef38d1` |
| Base | `main` |
| Status | OPEN |
| Mergeable | MERGEABLE |
| Review | empty |
| CI | `artifact-dry-run` pass, `release-gate` pass |
| Main Integrated | No |
| Production Deployed | No |
| Runtime Enabled | No |

Changed files:

- `app/execution/signal_journal.py`
- `app/api/webhook.py`
- `app/analytics/api.py`
- tests and `tools/t70_nonprod_evidence.py`

Behavior on the feature branch:

- Webhook buffers execution events until the receipt is offered
- Receipt is posted before events
- Analytics event ingest returns 409 when the receipt row is missing
- Journal POSTs retry a limited number of times

Production runtime `b18c338` does not contain this change. T97 observed events 19-30 arriving before their receipts, then later joining those receipts. Orphan events 11-12 remain from the earlier race.

### Core / Render dependency

Sender reorder lives on the Render webhook path. Analytics 409 lives on Core VM ingest. Both are required.

- Sender-only deploy: Render waits for receipt, but old Analytics still accepts events without receipts if a race remains.
- Analytics-only deploy: Analytics rejects events whose receipt is missing. If Render still posts events first and does not retry after 409, those events can be lost.

Do not deploy one side alone.

### Deployment contract

1. Owner review and merge of PR #36
2. Public export of the new Core Main
3. Caller pin update
4. Governed Core VM deploy
5. Governed Render sender upgrade
6. Read-only observation of the next natural signal: receipt timestamp, event timestamps, receipt_id join, no new orphan

Owner approval is required for merge and for each Production deploy.

### Rollback

Use the governed previous artifact / pin. Current last known good Production pair at snapshot:

- Core VM / caller pin: `b18c338`
- Render Reported: `17016693`

Rollback itself needs Owner approval. Do not overlay the VM.

### Remaining risks

- One-sided deploy event loss
- Retry exhaustion still leaving a gap
- Existing orphan events 11-12 are historical evidence and must not be deleted to make the journal look clean
- Render SHA still not exposed by health

## 8. Pine / Python Parity Handover

Target: `eth_short_bear_rectangle`

Purpose: prove or disprove trade-level parity between live Pine and the Python BT engine.

Required sameness:

- Same OHLCV
- Same Parameters
- Same Timeframe
- Same Entry / Exit Logic
- Same Signal Timing
- Same Fill Assumptions
- Same Cost Assumptions

Rules:

- A hash difference alone does not prove logic mismatch
- Until parity is Evidence Verified, Definition Comparable stays False
- Keep T96 versioned BT artifacts
- Do not overwrite stored YAML or T96 / T97 artifacts
- Do not loosen Portal comparison gates to manufacture a comparable row

Current evidence:

- Live Pine path on Production definition root: `profit-pack-candidate/mexc-futures/pine/eth_short_bear_rectangle.pine`
- Live definition `def-76c9980670981d08`
- Python engine `screen_btc_short.py` / `simulate_bear_rectangle` definition `def-127a1a1104beae66`
- T96 stored-window re-run 230 / 5.85 / PF 1.3046
- T96 latest-window 295 / 8.04 / PF 1.3291
- T96 live-overlap 62 / 1.65 / PF 1.3187

Parity status: Unknown / not Evidence Verified.

## 9. Evidence Lifecycle Standard

Intended lifecycle:

Strategy Definition
→ Historical Data
→ Backtesting
→ Evidence Validation
→ Live Performance
→ BT / Live Comparison
→ AI Evaluation
→ Optimization Proposal
→ Human Approval
→ Controlled Apply
→ Observation
→ Feedback

Standardize later, by reuse:

- Data Contract
- Evidence Gate
- Evaluation Contract
- Proposal Contract
- Apply Contract

Do not implement a new giant framework in the next session unless Owner asks. Reuse Portal Comparison, Analytics reconstruction, existing receipts / events, and Control proposal / approval contracts.

## 10. Governance and Safety

Owner approval required:

- PR Merge
- Production Deploy
- Production Config Apply
- Trading State Mutation
- Manual Order / Close
- Stop Re-arm / Cancel
- Automatic Recovery
- Historical Backfill
- Secret Modification
- Optimization Apply

Existing recovery path remains:

Hourly Cursor Actions
→ Discord
→ Owner Judgment
→ Recovery

Read-only Production inspection is allowed.

T97 created documentation only. It did not merge, deploy, apply config, or mutate trading state.

## 11. Next Steps

1. New chat re-fetches state using [NEXT_CURSOR_PROMPT.md](NEXT_CURSOR_PROMPT.md).
2. Owner decides PR #36 review / merge. Cursor does not merge it.
3. Next technical task: Pine / Python trade-level parity for `eth_short_bear_rectangle`.
4. Keep Verified Comparable gates closed until evidence actually satisfies them.
5. After Owner-approved PR #36 deploy of both sides, observe the next natural signal for receipt-before-event.

Do not start Optimization Apply. Optimizable Strategy remains 0.
