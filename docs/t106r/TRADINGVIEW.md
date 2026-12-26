# TradingView verification

Strategy: `eth_short_bear_rectangle`

Live Pine: `def-76c9980670981d08`

Research Python: `def-beb01906860dbe95`

Chart: `MEXC:ETHUSDT`, 5 minutes, UTC.

This check does not send a Production signal. Leave the webhook secret empty. Do not create a TradingView alert.

TradingView Strategy Tester export needs an Owner plan that allows the trade-list CSV. The current guest session shows Upgrade and cannot export that CSV. Without that CSV, Definition Comparable stays False.

Owner steps:

1. Sign in to a TradingView plan that can export Strategy Tester trades.
2. Open `MEXC:ETHUSDT` on 5 minutes, timezone UTC.
3. Add `eth_short_bear_rectangle` with the parameters in `docs/t106/TRADINGVIEW_VERIFICATION.md`.
4. Keep webhook secret empty.
5. Export the trade list CSV for 2025-10-12 through the latest closed 5m bar.
6. Return that CSV. Do not send a Production signal.
