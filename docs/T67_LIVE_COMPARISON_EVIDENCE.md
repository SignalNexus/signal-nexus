# T67 Live Comparison Evidence

Date: 2026-12-23

`/api/strategies` and `/api/board` now expose observed live fill period, per-asset fees, and explicit Unknown version/cost fields. Past fills are not bound to the current config. Funding, slippage, spread, and close cost stay Unknown. Mixed fee assets are not summed.

Portal comparison keeps Not Comparable when live period exists but Strategy, Config, Capital, or Cost do not match. Production Analytics is undeployed.
