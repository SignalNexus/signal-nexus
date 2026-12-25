# GitHub-based Analytics Deploy

English is canonical.

Production Deployment uses GitHub as the source of truth:

GitHub commit
→ CI / release-gate
→ versioned artifact with commit and sha256
→ Production VM
→ health check
→ evidence observation
→ rollback from the previous artifact identity

A VM overlay is break-glass only. Record the reason, diff, operator, and recovery, then return the change to GitHub.

## Identity

Each artifact records:

- Git commit
- artifact sha256
- tree sha256
- `DEPLOY_IDENTITY.json` on the unpacked tree

The running host is identified by that file, not by assuming the tree matches `main`.

## Dry-run

`python3 -m deploy.github_dry_run` builds the artifact, verifies the hash, unpacks it, writes identity, then restores the previous identity. It does not open SSH.

The `artifact-dry-run` workflow runs the same path on pull requests.

## Production

`analytics-vm.yml` still deploys only when `DEPLOY_ANALYTICS` is `true`. The first Production deploy of a new GitHub artifact needs Owner approval. This document does not enable that flag.

Runtime YAML stays excluded from the artifact rsync, matching `analytics-deploy.yml`.

## Shared artifact and instance configuration

The shared artifact contains application code, schema, and the deployment contract. It does not contain instance trading YAML, secrets, or runtime data.

Effective instance configuration follows `app.config_dir`:

1. `SIGNAL_NEXUS_CONFIG_DIR` when set
2. `../ops/runtime` when that directory contains `venues.yml`
3. the core tree `config/` directory

`analytics-deploy.yml` accepts `operation_type`:

- `application_upgrade` is the default. It updates application code, schema, validation, and deployment identity. It preserves user trading YAML, secrets, environment, and runtime data. It does not apply configuration.
- `configuration_apply` is a separate operation. It requires explicit approval, target instance identity, and config source identity. It validates the source files, records the diff, and applies only when those checks pass.

Application upgrade does not require `RENDER_DEPLOY_HOOK` or `RENDER_API_KEY`. Those secrets remain required for `configuration_apply`, which still updates the caller Render service.

`analytics-vm.yml` uses `application_upgrade`. This Core repository is the shared application, not the Production instance configuration store. A Community caller repository remains the instance source of truth for that customer, and YAML changes use `configuration_apply`.

The same artifact can be applied to more than one instance. Each instance keeps its own configuration, secrets, data, rollback tree, and `DEPLOY_IDENTITY.json`.

## Rollback

Keep the previous artifact and `DEPLOY_IDENTITY.json`. Restore that tree, restart only with approval, then verify health, writer, collector, and trading YAML hashes.
