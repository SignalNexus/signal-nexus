# Next Cursor Prompt

Paste everything below this line into the new Cursor chat.

---

# AI Strategy Optimization Platform / Signal Nexus
# Resume after T97 Handover

Read `docs/t97/HANDOVER_INDEX.md` first, then `docs/t97/CURRENT_STATE.md`, `docs/t97/PROJECT_HANDOVER.md`, `docs/t97/DECISION_LOG.md`, and `docs/t97/OPEN_BACKLOG.md`.

Do not trust this prompt or the T97 snapshot without a fresh read-only re-fetch.

## Original Goal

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

The main purpose is continuous evaluation and operational optimization of existing strategies. New strategy development is future reuse, not the current goal. Do not shrink or replace this goal.

Research Production = Trading Production.

Analytics is the Source of Truth for Fill / Position / PnL.

Do not create a second Execution Ledger, PnL Engine, Receipt Engine, or Comparison Engine.

Reuse existing Portal Comparison and Analytics.

## Current State at T97 snapshot 2026-12-25T15:42:07Z

Re-fetch before using these values.

- Core Main: `fa9e273e0c80c72b77db43b6b4adf1f779287dda`
- Public / Core VM: `b18c33807bd6eb7a7343cc840819421d24e64d1c`
- Caller Main: `6844c4993891d5aebec92a989b890fed5049d084`
- Caller Pin: `b18c33807bd6eb7a7343cc840819421d24e64d1c`
- Render Sender: Reported `17016693d98748a10be78c0ef8ce791493ecc693`. Render `/health` does not expose commit.
- Control Main: `b3282bc252e9e4f34fab9ea2052133939eb4ce71`. Main CI failing.
- Research Main: `1f3a7975facf757e80da4b309bfb9f8aed05a84c`
- Fundamental Main: `6953a64c23615c77f73dc7bcb05e9cdb003f345a`
- Trading YAML: `2a0cd7af3dcac0c2838f24be602169fbd4518f9d7dd3f5c98ac78e6b255031fe`
- Receipts 157, Events 30, Fills 4617, Lots 8, Armed 8, Holds 0
- Orphan events: 2
- Verified Comparable: 0 / 110
- Optimizable Strategy: 0
- Optimization COMPLETE: False
- Core PR #36 OPEN: `feat/t96-receipt-event-order` @ `5b69aa36cc113fee54232a1353733d6c4fef38d1`

`eth_short_bear_rectangle`:

- Live Definition `def-76c9980670981d08`
- BT Definition `def-127a1a1104beae66`
- Definition Comparable False
- Latest BT 295 trades, net 8.04 USDT, PF 1.3291 is not Verified Profitability
- Funding Unknown, Slippage Unknown, Capital Basis mismatch, Live Cost Model Unknown, Definition mismatch

T97 observed one post-deploy Receipt → Fill join for receipt 156 / risex COVER. That is Live Observed for that fill. It does not make historical fills Verified.

## Safety Rules

Owner approval is required for:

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

Allowed without extra approval: read-only repository, GitHub, and Production inspection.

Forbidden unless Owner explicitly asks:

- Trading YAML change
- Production DB change
- Secret or token printing
- Overwrite or delete of existing evidence
- Merge of PR #36
- Deploy of only the Sender fix or only the Analytics ingest fix
- Loosening Verified Comparable gates
- Treating BT PF / PnL as Verified Profitability
- New giant framework

Keep Hourly Cursor Actions → Discord → Owner Judgment → Recovery.

Distinguish Implemented / Tested / Main Integrated / Production Deployed / Runtime Enabled / Live Observed / Evidence Verified.

Unknown stays Unknown. Do not reopen already solved issues as new work.

Do not modify dirty `/platform`, dirty `/research`, author `ops/runtime`, dirty Core T78, or dirty Control T75.

Work in an isolated worktree. Production SSH: `analytics-vm`. Do not fetch or display secrets.

## P0

1. Core PR #36 Receipt / Event ordering. Owner merge only. Sender reorder and Analytics 409 ingest must deploy together. One-sided deploy can lose events.
2. Pine / Python trade-level parity for `eth_short_bear_rectangle`.
3. Receipt → Fill live verification beyond the single T97 observed join. Historical blank `client_order_id` fills stay Unknown unless a unique non-timestamp key exists.
4. Production Evidence Integrity: orphan events, unknown historical versions, no overwrite of T96/T97 artifacts.

## P1

- Funding / Slippage / Cost
- Capital Basis
- Fee Asset Normalization
- Control Probe Production Status and Control Main CI failure
- Historical Receipt Gap RCA
- Arcus New-order Replay Observation
- Control pin drift versus current Research / Fundamental / Core mains

Do not start a new ledger, a new comparison engine, or unrelated platform work.

## First Task

1. Re-fetch Core / Public / Caller / Control / Research / Fundamental HEADs, PR #36, CI, Core VM identity, Render health, Trading YAML hash, receipts, events, fills, lots, stops, holds, and comparison gates.
2. Record diffs against `docs/t97/CURRENT_STATE.md`.
3. Then execute Pine / Python trade-level parity for `eth_short_bear_rectangle`:
   - Same OHLCV
   - Same Parameters
   - Same Timeframe
   - Same Entry / Exit Logic
   - Same Signal Timing
   - Same Fill Assumptions
   - Same Cost Assumptions
4. Keep Definition Comparable False until parity is proven.
5. Do not overwrite T96 or T97 BT artifacts. Write a new versioned artifact if a new run is required.
6. Do not merge PR #36. Do not deploy. Do not change Trading YAML.

If live evidence shows a new Execution, Protection, or Evidence defect, stop and report it before continuing parity work.

## Acceptance Criteria

- Fresh identities and counts recorded
- Diffs versus T97 snapshot recorded
- Parity checked on the listed sameness conditions, or remaining gaps listed as Unknown
- Definition Comparable remains False unless parity is Evidence Verified
- Verified Comparable gates not loosened
- T96 / T97 artifacts preserved
- No Production mutation
- No PR merge
- Report uses Observed / Reported / Verified / Unknown / Main Integrated / Production Deployed / Runtime Enabled / Evidence Verified

## Reporting Format

Start with an Executive Brief:

1. Re-fetched Core / Control / Research HEAD
2. Production Runtime SHA
3. Trading YAML Hash
4. Receipt / Event / Fill counts
5. Verified Comparable
6. Optimizable Strategy
7. PR #36 Status
8. Parity result for `eth_short_bear_rectangle`
9. Current P0 / P1
10. Owner Action Required
11. Next recommended task

Then give evidence, remaining gaps, and explicit Unknowns.
