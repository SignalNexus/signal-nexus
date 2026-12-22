# WP9b Core 安全拡張

この文書は Author Pipeline の非本番実装記録です。Release Gate、public tag、customer deploy ではありません。

## 範囲

| 拡張 | Gate | 内容 |
| --- | --- | --- |
| WP9b-R | G9b-R | 新規 Entry に対する Portfolio hard cap |
| WP9b-G | G9b-G | Render/VM 世代不一致時の新規 Entry 拒否 |
| WP9b-T | G9b-T | Entry Freeze、共有 Close Lock、会場 Verification、Freeze 維持 |

各 Gate は独立です。一方の成功は他方の成功を意味しません。Local mock test の成功は本番安全性 Verified ではありません。Enabled には別の Release Gate が必要です。

## 互換 Contract

Feature Flag の既定は off です。

- `WP9B_RISK_LIMITS_ENABLED`
- `WP9B_GENERATION_LOCK_ENABLED`
- `WP9B_POSITION_LIFECYCLE_ENABLED`

Flag が off のとき、現行の webhook、order API、close、protective exit、close retry は変わりません。この互換モードでは `risk_limits.yml` が無くても現行運用を止めません。Flag off は G11 通過ではありません。

Flag が on のとき:

- WP9b-R: 上限未設定、資本不明、Risk 状態不明は新規 Entry を拒否します。Close は評価しません。
- WP9b-G: 世代不明、不一致、通信障害は新規 Entry を拒否します。Close と protective exit は維持します。`KILL_SWITCH` を代替にしません。
- WP9b-T: state directory と timeout / freshness が揃わない Transition 操作は fail-closed です。

`risk_limits.yml` は任意であり、既存の 7 runtime files には加えません。この branch は本番 YAML を変更しません。

未設定の Control OD を数値で埋めません。テストの fixture 値は本番 OD 決定ではありません。

## Close 維持

Risk Limits、Generation Lock、Entry Freeze は新規 Entry だけを対象にします。通常 Close、Protective Exit、Close Retry は維持します。`KILL_SWITCH` は変更せず、protective exit も止めます。Freeze や Generation Lock の代替にはしません。

## 会場 Verification

第一正本は会場側 Position です。Analytics 数量 0 だけでは `verified_flat` にしません。API 失敗と Account Scope 不明は `unknown` です。この branch は本番 Venue API を呼びません。テストは mock reader を注入します。

## Freeze 維持

Config Rollback は Entry Freeze を解除しません。Freeze Release には人間判断と再承認が必要です。自動再 Entry は禁止です。`WP9B_G11_PASSED` が未設定の間、Live Transition Close は拒否します。

## Rollback

1. Feature Flag を off のままにするか、`false` に戻します。
2. この Rollback で `KILL_SWITCH` を変更しません。
3. 永続 Freeze 記録は人間の Release まで残します。Flag を off にすることは Freeze Release ではありません。
4. Feature Branch の取り消しは通常の Author Pipeline review 経路で行います。`main` へ直接 push しません。

## 対象外

本番 Deploy、本番 Enabled、本番注文、本番決済、G11、WP10–WP12、public tag、`release-gate` による公開は対象外です。
