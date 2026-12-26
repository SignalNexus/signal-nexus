# T106-R forward evidence

This extends the existing Analytics ledger. It does not add a second Fill, PnL, Receipt, or Comparison engine.

## Observed gap

`eth_short_bear_rectangle` receipts currently carry `action`, `bar_time`, `client_order_id`, `strategy_id`, and `symbol`. They do not carry a bar close. All 4671 fills still have `signal_price` empty. A fill price minus a missing signal price is not slippage.

## Forward write

A new webhook may include `close`, the bar close already known to the Pine alert. Core stores that observed close as `signal_price` on the existing order link. A new fill may copy that price from the link. Existing fills and receipts are not backfilled.

If `close` is absent, `signal_price` stays empty. A raw price difference is still not slippage until a comparable reference exists.

Current Production ignores an unknown `close` field. Deploy Core before changing the live Pine alert. This ticket does not deploy.

## Unchanged unknowns

Funding payment, capital basis, fee-asset conversion, and cost model stay unknown until those values are observed and attributable. An account funding payment is not a strategy funding payment when the venue book is shared.
