# T97 Current State

Snapshot timestamp: `2026-12-25T15:42:07Z`  
Inspection mode: read-only  
Production mutation: none

If a later re-fetch disagrees with this file, the later re-fetch wins.

## Identity

| Item | Value | Label |
| --- | --- | --- |
| Core Main | `fa9e273e0c80c72b77db43b6b4adf1f779287dda` | Observed, GitHub `SoriRodriguez/signal-nexus-dev` |
| Public Core Export / Core VM | `b18c33807bd6eb7a7343cc840819421d24e64d1c` | Observed. `DEPLOY_IDENTITY.json` source `github`, written `2026-12-25T13:39:47.904326+00:00` |
| Caller Main | `6844c4993891d5aebec92a989b890fed5049d084` | Observed |
| Caller Pin | `b18c33807bd6eb7a7343cc840819421d24e64d1c` | Observed |
| Control Main | `b3282bc252e9e4f34fab9ea2052133939eb4ce71` | Observed |
| Research Main | `1f3a7975facf757e80da4b309bfb9f8aed05a84c` | Observed, GitHub |
| Fundamental Main | `6953a64c23615c77f73dc7bcb05e9cdb003f345a` | Observed, GitHub |
| Render Sender running commit | `17016693d98748a10be78c0ef8ce791493ecc693` | Reported from last successful `render-upgrade` at `2026-12-25T11:42:28Z`. Render `/health` returns only `{"status":"ok"}` and does not expose commit. Runtime SHA on Render is therefore not independently Verified. |
| Trading YAML SHA256 | `2a0cd7af3dcac0c2838f24be602169fbd4518f9d7dd3f5c98ac78e6b255031fe` | Observed |
| `strategy_results.yml` SHA256 | `28aa999f553309ff2a4e5d3fea02b855764a559f3b901fb70291adaac2bd12d1` | Observed |

Core Main `fa9e273` and Public / Core VM `b18c338` are different SHAs because public export creates a new commit. Public export `b18c338` is the export of Core Main `fa9e273`.

## T96 baseline versus T97 snapshot

T96 reported values are historical. T97 re-fetched them.

| Item | T96 reported | T97 observed | Diff |
| --- | --- | --- | --- |
| Core Main | `fa9e273e0c80c72b77db43b6b4adf1f779287dda` | same | none |
| Public / Core VM | `b18c33807bd6eb7a7343cc840819421d24e64d1c` | same | none |
| Caller Main | `6844c4993891d5aebec92a989b890fed5049d084` | same | none |
| Render Sender | `17016693d98748a10be78c0ef8ce791493ecc693` | same Reported value | none observed |
| Trading YAML | `2a0cd7af3dcac0c2838f24be602169fbd4518f9d7dd3f5c98ac78e6b255031fe` | same | none |
| Receipts | 154 | 157 | +3 |
| Events | 18 | 30 | +12 |
| Fills | 4616 | 4617 | +1 |
| SN lots | 9 at T96 close | 8 | -1 after live COVER |
| Armed stops | 9 at T96 close | 8 | -1 |
| FLAT / order holds | 0 | 0 | none |
| Verified Comparable | 0 / 110 | 0 / 110 | none |
| Optimizable Strategy | 0 | 0 | none |
| Optimization COMPLETE | False | False | none |

## Pull requests and CI

| Item | Status | Label |
| --- | --- | --- |
| Core PR #36 | OPEN, MERGEABLE, review empty, CI `artifact-dry-run` pass, `release-gate` pass | Observed |
| Core PR #36 head | `feat/t96-receipt-event-order` @ `5b69aa36cc113fee54232a1353733d6c4fef38d1` | Observed |
| Core Main CI | `release-gate` success, `artifact-dry-run` success, `analytics-vm` skipped | Observed |
| Caller Main CI | last `deploy` success at `2026-12-25T13:36:43Z` | Observed |
| Control Main CI | failure on `b3282bc`. Jobs `core-parity` and `research-engine` succeeded. Job `contract` failed: `tests/test_t95_safety_mapping.py` `ModuleNotFoundError: No module named 'app'` | Observed |
| Control open PRs | none | Observed |
| Caller open PRs | none | Observed |
| Research open PRs | none | Observed |
| Fundamental open PRs | none | Observed |
| Public open PRs | none observed | Observed |

PR #36 is not Main Integrated, not Production Deployed, and not Runtime Enabled.

## Production runtime

| Item | Value | Label |
| --- | --- | --- |
| Host | `analytics-vm` | Observed |
| Core health | `{"status":"ok"}` | Observed |
| Render health | `{"status":"ok"}` | Observed |
| Analytics API | `active` | Observed |
| Importer | `active` | Observed |
| Database | `signalnexus` reachable | Observed |
| Protective cycle | last success `2026-12-25T15:42:04.492559+00:00`, `failure_count` 0, `stop_count` 8, `mark_ok_count` 8, `mark_fail_count` 0 | Observed |
| Receipts | 157 | Observed |
| Events | 30 | Observed |
| Events with receipt | 28 | Observed |
| Orphan events | 2 (`producer_seq` 11 and 12, receipt `9b8e07e4-adbb-48b4-bec7-434abee01c8a`) | Observed |
| Audits | 16334 | Observed |
| Fills | 4617 | Observed |
| Blank `client_order_id` fills | 4338 | Observed |
| Order links | 257 | Observed |
| SN lots | 8 | Observed |
| Armed stops | 8 | Observed |
| Order holds | 0 | Observed |
| Receipts with known definition | 37 | Observed |
| Receipts with unknown definition | 120 | Observed |
| Fills with known definition | 43 | Observed |
| Fills with unknown or null definition | 4574 | Observed |
| Fills with known config version | 72 | Observed |

## Live lots and armed stops

| Venue | Strategy | Quantity | Stop |
| --- | --- | --- | --- |
| lighter | `eth_short_bear_rectangle` | 1.1362 | armed short ETH/USDT |
| ondo | `xag_short_triple_top_1h` | 41.14 | armed short XAG/USD |
| ondo | `xau_short_descending_triangle_1h` | 0.469 | armed short XAU/USD |
| popdex | `eth_short_bear_rectangle` | 0.310 | armed short ETH/USDT |
| qfex | `xau_short_descending_triangle_1h` | 0.4698 | armed short XAU/USD |
| risex | `bnb_short_triple_top_5m` | 3.207 | armed short BNB/USDT |
| risex | `eth_short_bear_rectangle` | 0.930 | armed short ETH/USDT |
| risex | `hype_perp_long_bull_rectangle_30m` | 22.78 | armed long HYPE/USDT |

T96 still had risex `bnb_short_descending_triangle_5m` 3.194. That lot is absent at this snapshot. Live COVER receipt 156 produced one risex fill of 3.194.

## Post-deploy natural signals

Core VM deploy identity time: `2026-12-25T13:39:47Z`.

| Seq | Time | Strategy | Action | Receipt | Definition | Config |
| --- | --- | --- | --- | --- | --- | --- |
| 156 | 15:10:17Z | `bnb_short_descending_triangle_5m` | COVER | `0079b3e9-c549-49d0-809a-c09c9d42e530` | `def-4d631e2490c74830` | `cfg-2a0cd7af3dcac0c2` |
| 157 | 15:15:07Z | `bnb_short_descending_triangle_5m` | COVER | `92b3468d-4bd6-4ec6-aa34-b320edc5a097` | `def-4d631e2490c74830` | `cfg-2a0cd7af3dcac0c2` |
| 158 | 15:20:14Z | `bnb_short_descending_triangle_5m` | COVER | `2aa3036a-ceba-456b-9b73-f0a70787cb82` | `def-4d631e2490c74830` | `cfg-2a0cd7af3dcac0c2` |

Events 19-30 join those three receipts. They are Live Observed. Receipt timestamps are later than the first events of each signal. Example: events 19-20 at 15:10:13Z, receipt 156 at 15:10:17Z. The receipt-before-event race remains Live Observed on current runtime.

Receipt 156 `client_order_id` `bnb_short_descending_triangle_5m_2026-12-25T15:05:00Z_cover` joins exactly one fill. The fill has the same `client_order_id`, risex exchange id `21112805`, definition `def-4d631e2490c74830`, and config `cfg-2a0cd7af3dcac0c2`. That join is Live Observed. It is not a timestamp-only join.

Receipts 157 and 158 were accepted. Later venue audits recorded `position already flat`. No additional fill was expected.

## Research and optimization

| Item | Value | Label |
| --- | --- | --- |
| Existing strategies in Production YAML | 69 | Observed |
| Known unique Pine definitions under `/home/ubuntu/signal-nexus-definitions` | 35 / 69 | Observed |
| Unique Pine files on that root | 36 | Observed. Extra file `eth_short_saucer_top_5m.pine` is not a YAML strategy id |
| Stored BT rows | 69 | Observed from Production `strategy_results.yml` hash above |
| `eth_short_bear_rectangle` live Pine | `def-76c9980670981d08` | Observed T96, source `mexc-futures/pine/eth_short_bear_rectangle.pine` |
| `eth_short_bear_rectangle` Python BT engine | `def-127a1a1104beae66` | Observed T96 |
| Definition Comparable | False | Observed |
| Latest-window BT | 295 trades, 51 wins, net 8.04 USDT, PF 1.3291 | Observed T96 artifact. Funding unknown. Slippage unknown. Capital basis `order_quote_10`. Not Verified Profitability |
| Stored-window BT re-run | 230 trades, net 5.85, PF 1.3046 | Observed T96. Matches s2_funding reference, not stored YAML 228 / 3.91 |
| Live-overlap BT | 62 trades, 11 wins, net 1.65, PF 1.3187 | Observed T96 |
| Portal comparison rows | 110 | Observed T97 reconstruction on 4617 fills |
| Verified Comparable | 0 / 110 | Observed T97 reconstruction |
| Optimizable Strategy | 0 | Observed |
| Optimization COMPLETE | False | Observed |
| Proposal Status | none approved, none applied | Observed from current gates. Production proposal apply was not executed |

PIT integrity of the full historical dataset: Unknown in this snapshot. T96 artifacts record the windows they used. They do not prove every stored YAML row.

## Safety state

- Trading YAML unchanged
- Production DB not mutated by T97
- No Production Deploy in T97
- No Optimization Apply
- Protective cycle healthy at snapshot
- Armed stop count equals live lot count
- Holds 0
- Hourly watch / Discord / Owner judgment remains the recovery path
- Automatic recovery is not authorized

## Current blockers

1. Core PR #36 is OPEN and undeployed. Receipt-before-event is not Runtime Enabled.
2. Two orphan events remain. Do not backfill or delete them without Owner approval.
3. Pine / Python trade-level parity for `eth_short_bear_rectangle` is unproven. Definition Comparable stays False.
4. Verified Comparable remains 0 / 110. Cost, capital, definition, and period gates stay closed.
5. Render running commit is Reported, not runtime-Verified.
6. Control Main CI is failing on T95 mapping tests that import Core `app`.
7. Control pins remain Research `7e50c91395bc8824f977d25a97d768b1409f93a0`, Fundamental `acd316168a0562c1f5cf07bb675007a44c3a77a9`, Core `47995c5e4eb946b4f551eadd67152f06acc25cbd`. Those pins lag current mains.

## Workspace notes for the next chat

- Isolated Core worktree used for T96/T97: `/home/dev/projects/signal-nexus-workspace/signal-nexus-core-t81`
- At T97 start that worktree was on `feat/t96-receipt-event-order`. Do not commit handover files onto PR #36.
- Do not modify dirty `/platform`, dirty `/research`, author `ops/runtime`, dirty Core T78, or dirty Control T75.
- Control helpers historically lived in `signal-nexus-control-t79-snprotect/tools/`. That tree is dirty. Do not commit it.
- Clean Control snapshot used for inventory: `signal-nexus-control-t95` at Control Main `b3282bc`.
