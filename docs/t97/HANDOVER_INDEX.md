# T97 Handover Index

Date: 2026-12-25  
Snapshot: `2026-12-25T15:42:07Z`  
Package: `docs/t97/`  
Status: versioned continuity artifact. Canonical public docs are unchanged.

This package lets a new Cursor chat resume Signal Nexus development without the previous conversation.

## Read order

1. [HANDOVER_INDEX.md](HANDOVER_INDEX.md) — this file
2. [CURRENT_STATE.md](CURRENT_STATE.md) — latest re-fetched identities, counts, and safety
3. [PROJECT_HANDOVER.md](PROJECT_HANDOVER.md) — goal, architecture, repositories, history, evidence
4. [DECISION_LOG.md](DECISION_LOG.md) — Owner decisions and approval boundary
5. [OPEN_BACKLOG.md](OPEN_BACKLOG.md) — P0/P1 with evidence and Owner action
6. [NEXT_CURSOR_PROMPT.md](NEXT_CURSOR_PROMPT.md) — paste into the new chat

## Artifact preservation

T96 backtest and comparison artifacts are copied under [artifacts/](artifacts/). They are evidence, not a new engine.

| File | Role |
| --- | --- |
| [artifacts/t96-stored-window-fee-only.json](artifacts/t96-stored-window-fee-only.json) | Stored-window BT re-run |
| [artifacts/t96-latest-window-fee-only.json](artifacts/t96-latest-window-fee-only.json) | Latest-window BT re-run |
| [artifacts/t96-live-overlap-window-fee-only.json](artifacts/t96-live-overlap-window-fee-only.json) | Live-overlap BT re-run |
| [artifacts/t96-comparison.json](artifacts/t96-comparison.json) | T96 Portal comparison reconstruction |
| [artifacts/t97-comparison.json](artifacts/t97-comparison.json) | T97 reconstruction on 4617 fills |

Do not overwrite these files. A later BT run is a new versioned artifact.

## Status words

Use these words separately:

- Observed
- Reported
- Verified
- Unknown
- Implemented
- Tested
- Main Integrated
- Production Deployed
- Runtime Enabled
- Live Observed
- Evidence Verified

A later word is not implied by an earlier word.

## Resume rule

Start from [NEXT_CURSOR_PROMPT.md](NEXT_CURSOR_PROMPT.md). Re-fetch repository and runtime state before acting. If a live value differs from this package, the live value wins and the difference is recorded.
