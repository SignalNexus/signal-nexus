# T97 Decision Log

This log records Owner decisions needed to resume work. It does not invent approvals.

Dates are UTC unless noted. Where a T-number is the only surviving date marker, the T-number is the date key.

## Active decisions

### D1. Original optimization goal remains in force

- Date: T61 onward, reaffirmed through T97
- Decision: Evaluate and optimize existing strategies. Do not replace the goal with new strategy development.
- Why: The platform exists to compare live performance with updated backtests and to propose controlled operational changes.
- Scope: Enable / Disable, Position Sizing, Venue Allocation, Long / Short Allocation
- Status: Approved as project goal
- Superseded: No

### D2. Research Production equals Trading Production

- Date: standing Owner rule
- Decision: The research production host is the trading production host.
- Why: Live evidence and trading safety share one runtime.
- Scope: `analytics-vm`, Production DB, Trading YAML
- Status: Approved
- Superseded: No

### D3. Analytics is Fill / Position / PnL Source of Truth

- Date: standing design, recorded in Control `docs/ANALYTICS_REUSE.md`
- Decision: Reuse Analytics reconstruction and Portal Comparison. Do not build a second ledger, PnL engine, receipt engine, or comparison engine.
- Why: A second engine would split evidence.
- Scope: comparison, optimization, handover
- Status: Approved design
- Superseded: No

### D4. Owner approval boundary

- Date: standing Owner rule
- Decision: Cursor may inspect read-only. Owner approval is required for merge, Production deploy, config apply, trading-state mutation, manual order / close, stop re-arm / cancel, automatic recovery, historical backfill, secret modification, and optimization apply.
- Why: Production is live trading.
- Scope: all repositories and Production
- Status: Approved
- Superseded: No

### D5. Hourly watch recovery path

- Date: T79 onward
- Decision: Keep Hourly Cursor Actions → Discord → Owner Judgment → Recovery.
- Why: Automatic repair can change trading state.
- Scope: Production monitoring
- Status: Approved
- Superseded: No

### D6. Governed GitHub deploy path

- Date: T78 design, later Owner-approved deploys through T95-R2
- Decision: Production identity comes from GitHub artifact / caller pin. VM overlay is break-glass only.
- Why: T77 Production was an overlay and could not be named as one commit.
- Scope: Core VM and Render Sender
- Status: Approved. Current Core VM identity `b18c338`
- Superseded: T77 overlay identity is superseded as the Production identity method

### D7. Core upgrade does not apply trading config

- Date: T80 / T81
- Decision: Application upgrade and configuration apply stay separate. Trading YAML is not changed by a Core deploy.
- Why: A code deploy must not silently change live strategy settings.
- Scope: caller deploy, Render upgrade
- Status: Approved. T97 observed Trading YAML hash unchanged
- Superseded: No

### D8. Historical backfill guard

- Date: T95
- Decision: Do not rewrite historical fill correlation keys. Do not invent joins for blank `client_order_id` rows.
- Why: Historical evidence must stay as observed.
- Scope: Analytics ingest / importer
- Status: Approved and Production Deployed with Core #35 / VM `b18c338`
- Superseded: No

### D9. T95-R2 governed deploy accepted

- Date: T95-R2
- Decision: Owner accepted T95-R2. Core #34 and #35 were Production Deployed. Historical Backfill Guard was Production-verified. Receipt → Fill correlation was Runtime Enabled.
- Why: Evidence correlation had to reach Production before comparable evaluation.
- Scope: Core VM `b18c338`
- Status: Approved and executed
- Superseded: No

### D10. T96 comparable evaluation without loosening gates

- Date: T96
- Decision: Re-run BT, compare, and keep Verified conditions unchanged. BT profit is not Verified Profitability.
- Why: Definition, cost, capital, and period gates were still closed.
- Scope: `eth_short_bear_rectangle` and Portal comparison
- Status: Executed. Verified Comparable remained 0
- Superseded: T96 counts are superseded by the T97 snapshot where they differ. T96 BT artifacts remain evidence

### D11. PR #36 stays OPEN until Owner merge

- Date: T96 / T97
- Decision: Receipt-before-event fix may be prepared as a PR. Cursor must not merge it. Sender and Analytics ingest must deploy together.
- Why: One-sided deploy can lose events.
- Scope: Core PR #36, Render Sender, Core VM Analytics
- Status: Not Approved for merge or deploy
- Superseded: No

### D12. T97 handover only

- Date: 2026-12-25
- Decision: Create an executable handover package. No new feature development. No Production deploy. No Trading Configuration change.
- Why: Owner will switch development environments for about 10 days.
- Scope: documentation, read-only inspection, feature-branch PR
- Status: Approved for this task. PR merge of the handover itself is Not Approved in this task
- Superseded: No

## Not approved

- Optimization Apply
- Production proposal apply
- Trading YAML change
- Production DB mutation
- Historical receipt backfill
- Deletion of orphan events 11-12
- PR #36 merge
- PR #36 Production deploy
- Control pin update
- Render upgrade in T97
- Treating `eth_short_bear_rectangle` BT PF 1.3291 as Verified Profitability
- Setting Definition Comparable True from hash comparison alone

## Superseded decisions and reports

| Earlier item | Superseded by | Note |
| --- | --- | --- |
| T77 Production overlay as runtime identity | GitHub `DEPLOY_IDENTITY.json` | Current VM commit `b18c338` |
| T79 Production undeployed / no identity file | Later governed deploys | T79 docs remain historical |
| T96 Receipt → Fill Not Live Observed | T97 receipt 156 unique `client_order_id` join | One fill Live Observed. Historical blanks remain Unknown |
| T96 Receipts 154 / Events 18 / Fills 4616 / Lots 9 | T97 snapshot 157 / 30 / 4617 / 8 | Live COVER after T96 |
| T76 handover package as current bootstrap | T97 `docs/t97/` | T76 handover is not on Control Main |
| Control pins as current mains | Current GitHub mains | Pins were not updated in T97 |

## Unknown approvals

- Human Review of PR #36: Unknown. GitHub review list is empty.
- Owner decision on Control Main CI repair: Unknown.
- Owner decision on Control pin update: Unknown.
- TradingView execution of live Pine: Unknown. Not observed in T96 / T97.
