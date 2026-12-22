# Signal Nexus Architecture

For documentation structure and responsibilities, see [../DOCUMENTATION_STRUCTURE.md](../DOCUMENTATION_STRUCTURE.md).

This document is the canonical reference for system architecture. The Japanese edition is [ARCHITECTURE_JA.md](ARCHITECTURE_JA.md).

## Overview

Signal Nexus is a self-hosted platform, a multi-venue trading operations platform, and a research-to-execution path.

You operate more than one venue through one workflow. You can bring your own research, or use a research package. Your funds stay at the venue. Your keys stay on infrastructure you run.

The figures below are that story, in order. They are not an install procedure.

### 0. Signal Nexus in 30 seconds

```mermaid
graph LR
  TV[TradingView]
  SN[Signal Nexus]
  CEX[CEXs]
  DEX[DEXs]
  UI[Dashboard Trading Analytics Operations]
  TV --> SN
  SN --> CEX
  SN --> DEX
  SN --> UI
```

Create signals in TradingView. Signal Nexus runs them across more than one venue. You watch that activity from one operational view.

MEXC Spot and MEXC Futures are the CEX paths now. Arcus is the DEX path now.

### 1. Signal Nexus at a glance

```mermaid
graph TB
  TradingView --> SignalNexus
  SignalNexus --> MEXC
  SignalNexus --> Arcus
  SignalNexus --> Views
  subgraph Views["What you look at"]
    Portal
    Dashboard
    Trading
    Analytics
    Operations
  end
```

MEXC Spot, MEXC Futures, and Arcus are the current order paths. A venue outside that public release is not an order path in this layout. Portal, Dashboard, Trading, Analytics, and Operations, which holds the Audit Log, are views of your own operation. They do not place an order.

### 2. System components

```mermaid
graph TD
  TradingView -->|Alert flow| Webhook
  Webhook -->|Alert flow| API["Signal Nexus API"]
  API -->|Execution flow| Engine["Execution"]
  Engine -->|Execution flow| Adapter["Venue adapter"]
  Adapter -->|Execution flow| Venue["MEXC or Arcus"]
  Engine -->|Storage flow| Database["PostgreSQL"]
  Database -->|Storage flow| Portal
  GitHub -->|Deploy| VM["Linux host"]
  Render["Render"] --- Webhook
  VM --- Engine
  VM --- Database
```

Alert flow is TradingView to the webhook on Render. Execution flow, when `EXECUTION_MODE` is `live`, continues on the Linux host to the venue. In `dry_run` the order stops before the venue. Storage flow keeps the result in PostgreSQL on that host. The portal reads it.

### 3. Public and private boundary

```mermaid
graph LR
  subgraph Public["Outside your host"]
    TradingView
    MEXC
    Arcus
  end
  subgraph Private["Your infrastructure"]
    OracleVM["Linux host"]
    Secrets
    Engine["Execution"]
    Database["PostgreSQL"]
  end
  TradingView -->|alert| OracleVM
  OracleVM -->|order| MEXC
  OracleVM -->|order| Arcus
```

Your funds stay at the venue. Your keys stay in Secrets on infrastructure you run. Signal Nexus does not hold either. That is: your funds, your keys, your infrastructure.

### 4. How the same workflow extends

```mermaid
graph TD
  Core["Public platform"]
  Core --- Starter["Starter: Buildbook"]
  Core --- Volume["Volume Pack"]
  Core --- Profit["Profit Pack"]
  Core --- VenueAdd["VenueAdd: one venue"]
```

These attach to the same workflow. They are not a ladder.

The [Community Deployment Guide](../COMMUNITY_DEPLOYMENT_GUIDE.md) is the public path through health validation. Starter is Buildbook access. The Buildbook is the detailed edition of that guide. It does not add a required fact.

Volume Pack and Profit Pack are separate research packages. Research stays private. Complete is the bundle of Starter and both packages of the same date. It is not a higher edition of either package, and it does not include VenueAdd.

VenueAdd connects one venue that is not in the public release, after that venue is enabled and documented. Maintenance of that venue stays in the same extension. It is not a dated research package, and it is not a right to every later venue.

One strategy can name more than one venue. One alert goes to each enabled deployment that accepts the action. That is one strategy to many venues, and an added venue uses the same path.

The webhook does not know a venue's implementation. It handles only the `venue_id`. Venue-specific differences, the SDK, the API client, the signing method, secrets, and the venue package belong only to the virtual machine. Adding a VenueAdd does not add venue-specific code to the webhook.

When `ANALYTICS_API_URL` is set, `execute_order` forwards before it imports a venue package. The built-in set is the existing `RESERVED_VENUE_IDS`: `arcus`, `mexc_spot`, and `mexc_futures`. A second constant is not added. `arcus` is posted to `/api/arcus/order`. `mexc_spot` and `mexc_futures` are posted to `/api/mexc/order`. Every `venue_id` outside that set uses the same forwarding rule and is posted to `/api/venue/order`. The webhook does not distinguish those ids. A new VenueAdd does not change the rule and does not require a webhook change. Lighter and QFEX are examples, not exceptions. Every VenueAdd uses that same path. The webhook does not gain a branch per venue. When `ANALYTICS_API_URL` is unset, an unloaded venue still stops with `venue has no order adapter`.

The virtual machine is the process that imports `SIGNAL_NEXUS_VENUEADD` and calls `execute`, `mark`, `sync_lots`, `open_orders`, `balance`, and `apply_leverage`. An empty setting leaves MEXC Spot, MEXC Futures, and Arcus as they are. A package that returns a reserved id, a repeated id, or a port version other than 1 stops that process during startup. The connector for a paid venue stays outside this tree.

The Analytics VM workflow reads `venueadd/venues.yaml` when that file is present. It checks out only those commits, solves one lock for the Core requirements and those venue requirements, and places each tree under `/opt/signal-nexus/venueadd/<import_name>/`. The virtual environment is then made to match that lock. A lock that does not solve does not change `SIGNAL_NEXUS_VENUEADD` and does not restart the Analytics API. The reviewed exception for `lighter-sdk` 1.1.8 is owned by the Core, not by the manifest. The deployment steps are in [AddVenue deployment](ADDVENUE_DEPLOY.md).

The handoff is complete when the webhook has forwarded the order and the Analytics API has stored the received audit. A fill at the exchange is not the exit for this handoff. Before that check, the `strategies.yml` commit on the webhook service, on the caller repository, and on the Analytics VM must be the same commit. A mismatched generation is not a valid check.

What each product includes is defined in [Product Specification](../product/PRODUCT_SPECIFICATION.md). This section does not set a price.

## How the parts separate

Signal Nexus separates research, execution, operations, and infrastructure.

You can bring your own research, or use a research package. One workflow reaches more than one venue. You host the execution and the records.

## Components

### TradingView

TradingView sends an HTTP POST to the Render webhook URL. The body is JSON. The secret travels in that body. TradingView does not set an authentication header.

### Render

Render runs the webhook process (`app.main`). It accepts `POST /webhook` and answers `GET /health`. With `EXECUTION_MODE` unset, the webhook keeps the record path and does not send an order. That mode is `dry_run`. `live` sends orders. Render does not open Postgres.

### Analytics API

The Analytics API runs on the virtual machine and listens for the operation record and, when orders are sent, the order handoff. Its own `GET /health` only shows that the process answered.

### Postgres

Postgres runs on the same virtual machine as the Analytics API. It listens on that machine, not on the public internet. The audit record is stored there. A Discord delivery does not replace that row.

### Linux host

The Linux host is the machine for the Analytics API, Postgres, and the order path to MEXC and Arcus. `VM.Standard.E2.1.Micro` in Oracle `ap-tokyo-1` is an example shape. Render is a separate host.

### GitHub Actions

The caller repository starts the workflow named `deploy` with `workflow_dispatch`. That workflow calls the reusable `analytics-deploy` workflow on the public core at the pin. Before it logs in, it checks Render health and the SSH host key fingerprint. It checks out the pinned public core, copies the caller's seven runtime files, copies `roi_basis.yml` when that optional file is present, and writes secret files on the host.

The pin job stops when `core-pin`, `uses`, and `core_sha` are not the same public SHA.

### Discord

Discord receives an audit notification when `DISCORD_WEBHOOK_URL` is set on Render. Discord is a delivery destination. The system of record is Postgres.

The virtual machine also runs an hourly futures position watch at minute 19. When `DISCORD_POSITION_WATCH_URL` is set and differs from `DISCORD_WEBHOOK_URL`, Discord receives a notice only for a position that needs attention. That notice stays outside the audit trail. Each deploy writes a set URL into the host environment and reinstalls the timer. The Product Specification defines which positions are reported.

### MEXC

MEXC Spot and MEXC Futures are current order paths. Read keys and order keys are different, and spot keys are different from futures keys. The order keys are on the virtual machine.

### Arcus

Arcus is a current order path. Fills are read with `ANALYTICS_ARCUS_ADDRESS` and are not signed. Orders use `ARCUS_ADDRESS` and `ARCUS_SIGNING_KEY`. Those are two settings. They are not required to be two different addresses. One wallet can be stored in both names. The signing key is required only for orders.

## Execution contract

Strategy quantity is `strategy_lots`, written by `note_fill`. A venue adapter translates the exchange response. It does not decide that a missing order was filled, and it does not assign one market net to every strategy on that market.

An order is unknown when the submit call might have reached the venue and the fill was not observed. Unknown does not change the lot. A flat venue clears a strategy lot only when that strategy is the only positive lot on the market. That rule lives in `app.execution.contract`.

Arcus finishes the touch order and any remainder before `execute_arcus` returns. The result is accepted, rejected, or `order_failed`. It does not hand the caller a follow-up. MEXC Futures reloads `strategy_lots` at the start of each live order when the analytics database is configured. The in-memory copy is a cache of that read.

## Data flow

1. TradingView posts the alert to Render.
2. Render checks `WEBHOOK_SECRET`, then `strategy_id`, `symbol`, and `action` against the caller's live `config/strategies.yml`.
3. The order amount is `size_quote` on that row. The alert body does not carry `size` or `size_quote`.
4. In `dry_run`, Render does not send the order.
5. In `live`, the webhook forwards the venue name to the Analytics API. Built-in venues use their existing order endpoints. Every other venue name uses `POST /api/venue/order`. The virtual machine executes the order.
6. The audit row is stored in Postgres. Render can deliver a copy to Discord.

A protective exit is an added function that covers sharp price changes between bars, because a TradingView alert is evaluated only when a bar closes. Signal Nexus keeps one stop price and one take-profit price for each strategy. Those prices are set by applying `loss_pct` and `profit_pct` to that strategy's latest entry fill. Every five seconds, the virtual machine reads a fresh public price and closes that strategy's entire remaining quantity with a market order at the first level the price crosses. It does not replace the alert. It limits an unexpected loss, or secures a profit, until the next bar's alert arrives. The prices are not stored per fill, and they are not taken from average cost. It is not a stop or take-profit order at MEXC or Arcus. The exit writes one of the existing audit events and forwards that copy to Render, which delivers Discord. The Dashboard latest-alert time reads `SIGNAL RECEIVED` only, so this exit does not move it. A failed forward leaves the audit row in Postgres.

`GET /health` on Render and `GET /health` on the Analytics API each prove only that the process answered.

## Public vs private boundary

Platform is public. The public repository contains the webhook, execution, analytics, portal, and the reusable workflows `analytics-deploy` and `venueadd-install`. The caller repository, generated from `SignalNexus/signal-nexus-deploy`, holds `deploy.yml`, the pin, and the seven runtime files. Optional `roi_basis.yml` may sit beside those seven.

Research is private. How a strategy was found, ranked, or left unpublished is not part of this layout and is not in the public repository.
