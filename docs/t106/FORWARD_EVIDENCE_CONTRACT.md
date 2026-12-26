# Forward Evidence Contract

This is the minimum extension of the existing Analytics ledger. It does not add a second Fill, PnL, Receipt, or Comparison engine.

## Lifecycle

Strategy Definition → Historical Data → BT → Evidence Validation → Live Performance → Comparison → AI Evaluation → Proposal → Human Approval → Controlled Apply → Observation → Feedback

## Data Contract

New Natural Signals keep these fields on the existing receipt, order-link, fill, and comparison rows.

- Strategy identity: strategy id, definition version, config version, symbol, side. Parameter hash stays on the definition artifact.
- Signal: receipt id, producer id/seq, `bar_time_raw`, parsed `bar_time` when the raw value is a timezone-aware timestamp, client order id.
- Execution: venue, exchange order id, exchange client order id, fill id, fill timestamp, quantity, price, fee, fee asset.
- Economics: funding payment, slippage, spread, cost model, capital basis, and PnL unit stay `unknown` until those values are observed.
- Provenance: source, source timestamp, capture timestamp, data version, evidence status.

Unknown stays unknown. A configured `size_quote` is not capital basis. A funding rate is not a funding payment. A raw price difference is not slippage.

## Evidence Gate

A live row is comparable only when the existing Portal Comparison reasons are empty. This contract does not relax that gate.

Required live evidence still includes definition version, config version, period, capital basis, funding, slippage, cost model, and fee asset separation.

## Evaluation Contract

Comparison reads Analytics. It may report fill coverage, client-order coverage, signal-time coverage, signal-price coverage, and observed fill notional. Observed fill notional is not capital basis.

## Proposal, Apply, and Observation

Optimization stays a proposal until a human approves it. Apply is a separate controlled step. Observation uses the same Analytics rows. This ticket does not apply a proposal.

## Forward writes

- A new order link may store `signal_time` parsed from the client order id when that id already contains a bar timestamp.
- `signal_price` stays empty unless a caller supplies an observed price.
- A new receipt may store parsed `bar_time` from `bar_time_raw`.
- A new venue fill or MEXC fill may copy `signal_time` from an attached client order id.
- Existing fills and receipts are not backfilled.

## Known venue limits

- Lighter fill ids keep the strategy code and action mark and replace the unique suffix with zeros. One fill id can match more than one signal, so unique correlation stays unknown.
- Risex fill ids are numeric references. A new fill can attach the receipt client order id only when that reference stored it.
- Popdex fill ids matched the hashed client id after 2026-11-27, and those later hashes were absent from `order_links`.
