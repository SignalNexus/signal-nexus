# Screen Relationship Diagram

For documentation structure and responsibilities, see [../DOCUMENTATION_STRUCTURE.md](../DOCUMENTATION_STRUCTURE.md).

This document is the canonical screen navigation diagram. The Japanese edition is [SCREEN_RELATIONSHIP_DIAGRAM_JA.md](SCREEN_RELATIONSHIP_DIAGRAM_JA.md).

No screen places an order. Performance is the Dashboard reading of the run. It is not a separate destination. Strategy Balance and Backtest Comparison are pages inside Analytics.

Login is the gate in front of Portal. It is not a fifth primary view.

## Tree

```text
Login
  |
  v
Portal
├─ Dashboard
├─ Trading
│   ├─ Positions
│   ├─ Trades
│   ├─ Open Orders
│   └─ Balances
├─ Analytics
│   ├─ PnL・Vol
│   ├─ Strategies
│   ├─ Strategy Balance
│   └─ Backtest Comparison
└─ Operations
    ├─ Schedule
    └─ Audit Log
```

The four names under Portal are always available. The names nested under Trading, Analytics, and Operations are switches inside that view. Opening one does not leave the view.

## Jumps

These are the links a screen draws to another view. The switch inside a view is not listed again.

- Dashboard opens Trading at Positions, from Risk Summary.
- Dashboard opens Analytics at Strategies, from Strategy Summary.
- Dashboard opens Analytics at PnL・Vol, from View PnL・Vol under PnL.
- Dashboard opens Operations at Schedule, from the Operations block.

Trading, Analytics, and Operations do not add a further jump. They return to the four primary views through the outer navigation.

## Diagram

```mermaid
graph TD
  Login --> Portal
  Portal --> Dashboard
  Portal --> Trading
  Portal --> Analytics
  Portal --> Operations
  Trading --> Positions
  Trading --> Trades
  Trading --> OpenOrders
  Trading --> Balances
  Analytics --> PnLVol["PnL・Vol"]
  Analytics --> Strategies
  Analytics --> StrategyBalance["Strategy Balance"]
  Analytics --> BacktestComparison
  Operations --> Schedule
  Operations --> AuditLog
  Dashboard -->|Risk Summary| Positions
  Dashboard -->|Strategy Summary| Strategies
  Dashboard -->|PnL| PnLVol
  Dashboard -->|Operations block| Schedule
```

```text
Login
  |
  v
Portal
  |
  +-- Dashboard ---- Risk Summary ------> Trading / Positions
  |     |       ---- Strategy Summary --> Analytics / Strategies
  |     |       ---- PnL ---------------> Analytics / PnL・Vol
  |     |       ---- Operations block --> Operations / Schedule
  |
  +-- Trading
  |     |-- Positions
  |     |-- Trades
  |     |-- Open Orders
  |     +-- Balances
  |
  +-- Analytics
  |     |-- PnL・Vol
  |     |-- Strategies
  |     |-- Strategy Balance
  |     +-- Backtest Comparison
  |
  +-- Operations
        |-- Schedule
        +-- Audit Log
```
