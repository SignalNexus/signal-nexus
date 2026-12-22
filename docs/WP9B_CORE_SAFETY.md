# WP9b Core Safety Extensions

English is the working text for this Author Pipeline change. This document records non-production implementation. It is not a Release Gate, not a public tag, and not a customer deploy.

## Scope

| Extension | Gate | What it does |
| --- | --- | --- |
| WP9b-R | G9b-R | Portfolio hard caps on new entries |
| WP9b-G | G9b-G | Render/VM generation mismatch rejects new entries |
| WP9b-T | G9b-T | Entry Freeze, shared Close Lock, venue verification, freeze persistence |

Each gate is independent. Success of one gate is not success of another. Local mock tests are not production safety Verified. Enabled requires a separate Release Gate.

## Compatibility contract

Feature flags default to off:

- `WP9B_RISK_LIMITS_ENABLED`
- `WP9B_GENERATION_LOCK_ENABLED`
- `WP9B_POSITION_LIFECYCLE_ENABLED`

When a flag is off, the current Core webhook, order API, close, protective exit, and close retry paths stay unchanged. Missing `risk_limits.yml` is allowed in that compatibility mode. A disabled flag is not G11.

When a flag is on:

- WP9b-R: missing limits, unknown capital, or unknown risk state reject new entries. Close actions are not evaluated.
- WP9b-G: missing generation, mismatch, or communication failure reject new entries. Close and protective exit stay available. `KILL_SWITCH` is not a substitute.
- WP9b-T: freeze, lock, and verification run only with a state directory and the related timeout/freshness values. Unset values fail closed for transition operations.

`risk_limits.yml` is optional and is not added to the seven runtime files. Production YAML is not changed by this branch.

Unset Control ODs are not filled with invented numbers. Fixture values in tests are not production OD decisions.

## Close preservation

Risk limits, generation lock, and entry freeze apply to new entries only. Ordinary close, protective exit, and close retry remain available. `KILL_SWITCH` is unchanged and still stops protective exit; it is not used as Freeze or Generation Lock.

## Venue verification

The first source is the venue position. Analytics quantity 0 is not `verified_flat`. API failure and unknown account scope are `unknown`. This branch does not call a production venue API. Tests inject a mock reader.

## Freeze persistence

Config rollback does not release Entry Freeze. Freeze release requires a human decision and reapproval. Automatic re-entry is forbidden. Live transition close is refused while `WP9B_G11_PASSED` is unset.

## Rollback

1. Leave the feature flags off, or set them back to `false`.
2. Do not change `KILL_SWITCH` as part of this rollback.
3. Persisted freeze records stay until a human release. Turning a flag off is not Freeze Release.
4. Revert the feature branch commit through the ordinary Author Pipeline review path. Do not push `main` directly.

## Out of scope

Production deploy, production enablement, live orders, live closes, G11, WP10–WP12, public tags, and `release-gate` publication are out of scope.
