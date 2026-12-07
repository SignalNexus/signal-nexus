# Screen Specification

For documentation structure and responsibilities, see [../DOCUMENTATION_STRUCTURE.md](../DOCUMENTATION_STRUCTURE.md).

This document is the canonical screen specification. The Japanese edition is [SCREEN_SPECIFICATION_JA.md](SCREEN_SPECIFICATION_JA.md).

The portal reads the operation. No screen places an order. This document does not publish figures, and it does not describe how a signal is found.

Login is the gate in front of the portal. It is not a fifth primary view. With no matching password, the four views are not shown.

## Overview

Signal Nexus provides four primary views.

- Dashboard
- Trading
- Analytics
- Operations

Performance is not a fifth view. It is the Dashboard reading of the run. Strategy Balance and Backtest Comparison are not further primary views. They are switches inside Analytics.

## Navigation

Each screen below says where it sends you. The map of those links, and the tree of views, is [SCREEN_RELATIONSHIP_DIAGRAM.md](SCREEN_RELATIONSHIP_DIAGRAM.md). The four primary views stay available from every screen. A switch inside Trading, Analytics, or Operations stays inside that view.

## Pinned headers and pages

While a page scrolls, the block named here stays at the top.

- Dashboard. The Total band of Today.
- Positions. Total. The Trading switch scrolls away.
- Trades. For the venue that is open: its summary, volume, the fold button, the pager, and the table header.
- PnL・Vol. Period, unit, and venue. On a wide screen the strategy filter and the ROI basis stay as well.
- Strategies, Backtest Comparison, and Audit Log. The switch, the summary, and the table header.
- Schedule. The switch only.

Trades shows 20 rows per venue on a page. The Audit Log shows 100. The pager is server-side; the HTML holds the current page. The pager sits above and below the list and is hidden when the list fits on one page. A summary counts every row, not only the rows on the page. Strategies, Strategy Balance, and Backtest Comparison are not paged.

## Dashboard

Purpose. See the run as it stands now, and whether alerts are arriving.

What the user can learn. Where today's result sits against the month, how much open-position risk is on, whether the service is receiving alerts, and which strategies have already closed at least one trade.

Key components.

- Today
- Risk Summary
- Operations
- System Health
- PnL
- Strategy Summary

Displayed information.

Some value labels are currently displayed in Japanese. The information described in this document corresponds to those labels.

- Today. Result for the month so far, month volume, month target, progress against that target, amount still required, and the month-end projection. The month target is the sum of Strategy Balance estimated monthly PnL. When that sum is absent, the screen uses `month_target.yml`. When both are absent, the target, the progress, and the remaining amount are blank. A fold shows one card for each venue id with `enabled: true` in `venues.yml`. MEXC Spot and MEXC Futures share one card. A disabled id is omitted.
- Risk Summary. Long and short open-position counts, and the unrealized result. A fold shows the same split by venue. Spot positions count as long.
- Operations. Name, due date, and state for tasks that are upcoming or overdue.
- System Health. Mode (`dry_run` or `live`), whether new orders are allowed, whether the aggregate is available, whether ingest is current, and the time of the latest alert.
- PnL. Realized result for the day, the week, the month, and the year. A fold shows the same periods by venue. View PnL・Vol sits below the block.
- Strategy Summary. For each strategy with at least one close: name, venue, realized result, volume, profit factor, count, and win rate.

This document does not publish those figures. An empty aggregate leaves Today, Risk Summary, PnL, and Strategy Summary off the page. System Health and Operations remain.

Navigation. Risk Summary opens Trading at Positions. Operations opens the Schedule. Strategy Summary opens Analytics at Strategies. View PnL・Vol under PnL opens Analytics at PnL・Vol.

## Trading

Purpose. Read the account at the venues you connected.

What the user can learn. What is open, what has filled, which orders are still resting, and what balances are available.

Key components.

- Positions
- Trades
- Open Orders
- Balances

The switch starts on Positions.

Displayed information.

- Positions. Long and short open-position counts, and the unrealized result. Spot positions count as long. Each venue card shows the same split. Each row is one strategy and symbol: unrealized result, hold time, remaining quantity, venue, open time, and last price. Rows with no price sit at the end.
- Trades. Fills already booked: time, strategy, venue, symbol, side, quote received, quote spent, and quantity. The summary counts today's fills and unclassified rows.
- Open Orders. Orders still open when the screen was opened: remaining quantity, age, strategy, symbol, side, price, order type, and original quantity. The screen says the list is not stored. Spot counts buys and sells. Futures counts shorts and covers. Arcus and Lighter count longs and shorts. The grid lists only venue ids with `enabled: true`.
- Balances. For each currency: total, available, and amount locked in orders. The summary reads the USDT total, what is available, what is in orders, and how many coins are listed. Arcus and Lighter show equity, available balance, margin, and the open-position count. Lighter's amounts use its quote.

A venue the screen cannot read shows that the read failed. The screen does not invent a zero.

Navigation. The four switches stay inside Trading. Dashboard, Analytics, and Operations remain in the outer navigation.

## Analytics

Purpose. Read the realized result and volume over time, read the run by strategy, estimate the live book's monthly volume and drawdown from the stored backtest, and set the live run next to figures you stored.

What the user can learn. How the result and volume move by hour, day, and month, which strategies have activity, how much monthly volume and drawdown the enabled book is estimated to carry, and how the live run sits beside the stored reference. The screen does not judge the strategy.

Key components.

- PnL・Vol
- Strategies
- Strategy Balance
- Backtest Comparison

The switch starts on PnL・Vol. A strategy with no closed trades is omitted from Strategies.

Displayed information.

- PnL・Vol. The header shows the Signal Nexus mark beside SIGNAL NEXUS, QUANT ENGINE, and "Automated Strategy P&L & Volume Analytics".
  - Period. Daily is the last 24 hours by hour. Weekly is the last 7 days by day. Both are rolling windows, not the UTC day and ISO week of Dashboard PnL. Monthly, the default, is one month by day. Annually is one year by month. Monthly and Annually move to the previous or next period and pick a year and month. A later period cannot be opened.
  - Unit. $ (USD) or % (ROI).
  - Filters. All Venues, each venue id with `enabled: true`, and a disabled venue that already has a fill. A disabled venue with no fill is omitted. Each venue is marked CEX or DEX. A strategy filter remains.
  - Summary. Net P&L, Total Volume, Win Rate, Profit Factor, and Max Drawdown.
  - Chart. P&L bars and volume, with either a cumulative P&L line or a volume axis. Hovering a bar shows that period's values.
  - Below the chart. Monthly shows a calendar, and a day opens its closed trades. Annually shows one card per month, and a month opens Monthly. Daily and Weekly list closed trades, newest first, up to 100.
  - Days are cut in UTC, the same as Dashboard PnL.
  - ROI. Each fill's realized result is divided by the sum of the `venue_capital` ranges in `roi_basis.yml` that cover that fill's UTC date. Volume stays in USD. Without the file, the screen says the ROI basis is not set. A date no range covers leaves that period's ROI blank.
- Strategies. Summary of how many strategies are active, how many are profitable, total realized result, and average profit factor. Each row: realized result, volume, profit factor, profit rate, win rate, count, strategy name, and venue.
- Strategy Balance. Estimated monthly volume, PnL, and drawdown for each enabled deployment, from `strategy_results.yml` and the live order size in `strategies.yml`. It does not read fills.
  - Book. Estimated monthly volume, long and short volume and their net, estimated monthly PnL, estimated monthly ROI, and estimated max drawdown.
  - Drawdown. Protected cap is the default. It is the smaller of the backtest max drawdown scaled to the live order size, and a short losing streak limited by the protective-exit loss percent. Raw backtest shows only the scaled backtest drawdown. The book and each venue add those deployment figures. The sum is not the path of the account.
  - A row with `dd_basis: profit_width` is shown and is left out of the book and venue totals.
  - Venues. Long and short volume, the split, net volume, capital, monthly PnL, monthly ROI, and drawdown. A venue filters the deployments below it.
  - Monthly ROI divides that venue's estimated monthly PnL by the `capital_usd` whose range covers today in UTC. A venue with no covering range shows no ROI.
  - Deployments. Strategy, venue, side, order size, leverage, one-trade loss cap, monthly volume, monthly PnL, drawdown, volume per drawdown, PnL per drawdown, PnL per $10,000 of volume, drawdown per $100,000 of volume, and an efficiency rank. The default sort is volume. The other sorts are PnL, drawdown, and efficiency. Side and name filter the rows.
  - A deployment is listed only when it and its venue are `enabled: true`.
- Backtest Comparison. Count of compared strategies, live average profit factor, stored average profit factor, and the strategy with the largest gap. Each row places the live run beside the stored reference for profit rate, profit factor, win rate, and count, plus the stored period.

This document does not include those figures. The stored reference is data you kept. It is not a result published here.

Navigation. Dashboard's Strategy Summary opens this view at Strategies. View PnL・Vol under Dashboard's PnL opens it at PnL・Vol. Trading and Operations remain in the outer navigation.

## Operations

Purpose. See the work that is due, and the trail of what happened to each alert.

What the user can learn. Which tasks are coming up or late, and whether an alert was received, rejected, skipped, filled, failed, or dropped as a duplicate.

Key components.

- Schedule
- Audit Log

The switch starts on Schedule.

Displayed information.

- Schedule. Count of tasks, how many are upcoming, how many are overdue, and the next due date. Each row: task name, start date, due date, state, and days remaining. States are upcoming, overdue, active, and pending.
- Audit Log. Count of events, count of successes, count of failures, and the time of the latest failure. Each row: event type, reason, time, strategy, symbol, and the text of the notice. The labels on this screen are received, rejected, skipped, success, failed, and dropped. A planned order is not one of those labels. A protective exit has no received row. Latest Alert does not change. The reason shows `protective_exit stop=<stop_price> mark=<trigger_price>` or `protective_exit take_profit=<take_profit_price> mark=<trigger_price>`. The copy column keeps the existing Sent, Not configured, and 429 paused results.

The Audit Log is the time-ordered trail. Analytics summarizes the run. It does not replace this list.

Navigation. Dashboard's Operations block opens Schedule. Trading and Analytics remain in the outer navigation.
