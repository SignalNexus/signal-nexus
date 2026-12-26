# Evidence lifecycle

Strategy Definition → Historical Data → BT → Evidence Validation → Live Performance → Comparison → AI Evaluation → Proposal → Human Approval → Controlled Apply → Observation → Feedback

## Data contract

Analytics remains the Fill, Position, and PnL source of truth. A comparable live row needs definition version, config version, period, capital basis, PnL unit, fee asset, funding payment, slippage reference, and cost model.

## Evidence gate

Portal Comparison stays binary. Unknown stays unknown. Configured `size_quote` is not capital. A funding rate is not a funding payment. An account payment is not a strategy payment on a shared book. Local Pine/Python replay is not TradingView evidence.

## Evaluation, proposal, apply

Optimization stays a proposal until a human approves it. Apply is a separate controlled step. This ticket does not apply a proposal.
