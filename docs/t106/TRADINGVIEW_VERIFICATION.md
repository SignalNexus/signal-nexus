# TradingView verification contract

Strategy: `eth_short_bear_rectangle`

Live Pine definition: `def-76c9980670981d08`

Research Python definition: `def-beb01906860dbe95`

This check does not send a Production signal. Leave the webhook secret empty so the script does not call `alert()`. Do not create a TradingView alert. Do not place a Production order.

## Chart

- Symbol: `MEXC:ETHUSDT`
- Timeframe: 5 minutes
- Timezone: UTC
- OHLCV: TradingView MEXC ETHUSDT spot. Research Python uses MEXC ETHUSDT 5m spot.

## Pine source

Use `research` `profit-pack-candidate/mexc-futures/pine/eth_short_bear_rectangle.pine`.

## Parameters

- High and low tolerance: 3.0
- Minimum height: 3.0
- Sell zone below the ceiling: 25
- Target beyond the floor: 100
- Pivot left: 5
- Pivot right: 5
- Minimum box span: 20
- Maximum box span: 120
- Webhook secret: empty

## Strategy tester settings

- Initial capital: 1000
- Order size: 10 USD cash
- Commission: 0.05%
- Pyramiding: 0
- Fill orders: on bar close
- Slippage: 0
- Recalculate after order fill: off
- Recalculate on every tick: off

## Date windows

- Stored window: 2025-10-12 through 2026-10-06
- Latest window: 2025-10-12 through the latest closed 5m bar

## Export

If the plan allows Strategy Tester export, save the trade list CSV with:

- Trade number
- Type
- Signal
- Date/Time
- Price
- Contracts
- Profit
- Cumulative profit
- Commission

Compare those rows with the Python backtest on entry timestamp, exit timestamp, side, entry price, exit price, quantity, fees, trade count, and PnL.

Local Pine/Python replay is not TradingView evidence. Without a TradingView trade list, Definition Comparable stays False.
