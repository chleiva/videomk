# Create quote, credits model v2 and the x10 ledger (R248, 30 Nov 2026)

**Status: BUILT, NOT DEPLOYED** (branch `create-quote`, from `dfc559b5`). Backend only, deterministic, no model call, no AWS write, no migration run, spend USD 0.00. Everything is **dark**: with the shipped defaults (`pricing_model` v1, `credit_scale` 1) nothing a released app does changes by one credit.

Decision behind it (owner, 30 Nov 2026): "Pricing needs to be aligned with the cost. If the cost is bigger because we are attaching more videos, we need to charge more. Maybe we have to 10x all the credits and make sure every 10 attachments we do this, etc." Model: `docs/CREDITS_VS_COST_AUDIT_2026-11-30.md` section 4 (ledger x10; 10 credits per started output minute, x3 for 4K; + 1 credit per started source minute with a minimum of 3 per source over 20 s; + 1 credit per 7 attachments above the first 20), every number a runtime knob. Labels: **T** proved by a test here, **R** read in code, **E** estimate, **M** measured elsewhere (cited), **U** not verified without a deploy.

## 1. What was built

| # | Item | Where | Proof |
|---|---|---|---|
| 1 | `POST /users/{user_id}/videos/quote`: ONE price and its context, a signed price token | `lambdas/quote_api.py` (served by the launcher), `common/pricing.py` (pure core) | T `test_quote_api.py` (22), `test_pricing_r248.py` (23) |
| 2 | Create charges through the same function; with the token the charge is never above the quote | `sf_launcher.py` (facts, `price_for_create`, 409 `price_changed`), `video_retry.py` (retry) | T |
| 3 | `pricing_model` v1 (default, exactly today's charges) / v2; `credit_scale` (ledger unit); all other numbers as knobs | `common/plans.py` KNOBS, `wallet.credits_for_minutes` now calls `pricing.price(model="v1")` | T v1 parity over a matrix (lengths x resolutions x scales) |
| 4 | `capabilities.quote: true` and `capabilities.pricing {model, credit_scale, quote_required, quote_path, token_ttl_s, show}` | `capabilities_api.py` | T |
| 5 | The ledger migration script (dry run by default, idempotent marker, reverse) | `backend/scripts/credits_scale_migration.py` | T `test_credits_scale_migration.py` (12), on moto fixtures. **Not run against any account** |
| 6 | R199 alarm: net value of a credit as a knob, room for attachments and source minutes | `engine/costs.py`, `common/pricing.extras_cost_estimate_usd`, row fields written by the launcher | T |
| 7 | Late cancel rule, knobs, default OFF | `video_retry.late_cancel_keep`, `wallet.refund_video(keep=)` | T |
| 8 | API Gateway route + validator + model field + launcher may read the signing key | `backend_stack.py` | T `test_quote_cdk.py` (6, real synth of the main stack) |

Plan table and plan grants follow `credit_scale` at read time (`plans.scaled`, `plans.rights`): Pro 30 -> 300, Max 120 -> 1200, cap 240 -> 2400, weekly tranches 75 x 4. Store product grants come from that table, so they follow too (the product listing TEXT in the stores does not: section 6).

## 2. The API

```
POST /users/{user_id}/videos/quote      Cognito, same body model and validator as /videos/generate (all fields optional)
 body:  target_minutes, resolution, style (the look, for the time only), media, library_media, video_assets, declared {photos: n, videos: [seconds]}
 200:   credits            the ONE number the app shows
        credits_parts      [{kind: video|long_sources|attachments, credits}]   details sheet only
        breakdown          server/admin detail (units, billed attachments, rounding); an app never shows it
        minutes, resolution, model ("v1"|"v2"), credit_scale
        balance, enough, unlimited                      read only: a quote grants nothing
        eta_seconds {low, high}, eta_model              seconds AFTER the upload (upload excluded); constants labelled M measured / E estimate
        capacity {fits_all, photos_fit, clips_fit, would_leave_out, suggested_minutes, plan_cap, limited_by}   (R254, additive: `plan_cap` = limits.max_total, photos and videos never go above it; `limited_by` "plan" | "length" | null)
        limits {max_total, plan, max_seconds, max_minutes, photos_per_video, resolutions}
        attachments {photos, videos, sources, not_ready?}
        allowed, issues[]  the plan's limits (plan_length, plan_resolution, plan_video_upload, plan_photos...) as the same bodies Create would 403; R254: ALL of them, in the plan gate's order (length, resolution, video upload, items in total), a released app reads the first; the price is still shown
        price_token, price_token_expires_at
 401 / 403 (path user must be the caller) / 400 (the validation of Create; too_many_attachments; quote_too_big)
 404 attachment_not_found {ids}   another person's id looks exactly like a missing one
```

**Create with `price_token`** (body field, optional, 600 characters at most):

| Situation | What Create does |
|---|---|
| no token (released apps, v1 callers) | charges the price now (v1: today's number) |
| valid token, same facts (model, scale, started minutes, multiplier, attachment count, source minutes) | charges at most the quoted credits: a knob raised after the quote cannot raise it, a price that fell is charged lower (`price_rule` quoted) |
| valid token, the request changed (a photo added, another length) | charges the price now when it is not above the quote (`changed_lower`); above it: **409 `price_changed`** `{credits, quoted, reason}`, nothing charged, nothing started: the app shows the new number |
| expired token (signature valid) | cannot pin the price; only caps it: charged when not above the quote, else 409 reason `expired` |
| malformed, tampered, another account's token | 409 `price_changed` reason `token_invalid` (the number the person saw cannot be trusted) |
| no signing key readable (`-c plans=0` stacks, or a secrets outage) | the quote answers with `price_token: null`; Create charges the price now |

The token is `q1.<payload>.<signature>`: account, credits, model, scale, a fingerprint of the facts, expiry (knob `quote_token_ttl_s`, 600 s); signature = domain-separated HMAC (`common/deletion.mac("price_token", ...)`) with the deletion key, so no new secret exists. **Drift** (read in code, tested): the fingerprint binds what the price depends on, not the knobs; the "never more than quoted" rule is the whole drift policy.

**Facts at Create.** v1 reads nothing extra (a released app's Create is byte-for-byte the old path except the optional row fields below). v2 reads the person's library items and clip records (16 at a time) BEFORE they become clip ids, to learn each video's source duration; that is about 3 s more at 500 clips (**E**, same read as `bring_video_clips`; the launcher has 10 s): optimise before v2 is flipped if a 500-clip Create must be fast (reuse the records `bring_video_clips` reads).

## 3. Pricing: knobs (all in the plans config, no deploy: `scripts/plans_admin.py config set <knob> <value>`)

The v2 numbers are written in **reference units** (the x10 ledger) so that after the migration they are literally what is charged; `credit_scale` converts: `credits = ceil(units x credit_scale / 10)`, rounded up **once**. With `credit_scale` 1 a plain video costs v2 = v1 (10 units = 1 credit a minute) and only the extras round up to whole credits.

| Knob | Default | Meaning |
|---|---|---|
| `pricing_model` | **v1** | v1 = today's rule x credit_scale; v2 = + sources + attachments |
| `credit_scale` | **1** | ledger unit (1 today, 10 after the migration) |
| `credits_per_output_minute` | 10 | per started minute (at least 1, at most 12) at 1080p |
| `credits_4k_multiplier` | 3 | multiplies the OUTPUT part only (v1 keeps `engine.format_options.MULTIPLIER_4K`, also 3) |
| `source_free_seconds` | 20 | a video at most this long is an attachment only |
| `source_minute_credits` | 1.0 | per started source minute (0.75 / 1.0 / 1.5 = 60 / 70 / 80 % margin) |
| `source_min_credits` | 3 | the least a source over 20 s pays |
| `source_max_minutes` | 240 | minutes of one source that are priced |
| `attachments_free` | 20 | photos and videos together, free |
| `attachments_per_credit` | 7 | above the free ones: one unit per started block |
| `quote_max_credits` | 600 | v2 ceiling (reference units); above it 400 `quote_too_big` |
| `quote_token_ttl_s` | 600 | token life |
| `quote_analysis_concurrency` | 5 | the ETA model's analysis workers (QA 20, prod 5: keep equal to `vidupConcurrency`) |
| `net_credit_value_usd` | **0.236** | USD a PAID credit of scale 1 nets after the store fee (alarm); per credit of the row's scale = this / scale |
| `cost_alarm_counts_extras` | true | thresholds also see attachments and source minutes |
| `late_cancel_policy` | **false** | see 6 |
| `late_cancel_free_per_day` | 3 | |
| `late_cancel_keep_share` | 0.5 | |

Bounds widened for the x10 ledger: `welcome_credits` 0..500, `free_weekly_credits` 0..500, `free_daily_credits` 0..100.

### Worked examples (test `test_the_audits_worked_cases_at_scale_10_and_scale_1`)

| Case | Scale 10 | Scale 1 |
|---|---|---|
| plain, 1 minute text | 10 | 1 |
| A: 22 videos of 15 s + 75 photos, 30 s | 10 + ceil(77 / 7) = **21** | 2.1 -> 3 |
| B: one 16 min source + 40 photos, 2 min | 20 + 16 + ceil(21 / 7) = **39** | 3.9 -> 4 |
| C: three 40 min sources, 5 min | 50 + 120 = **170** | 17 |
| D: 100 videos of 15 s + 400 photos, 3 min | 30 + ceil(480 / 7) = **99** | 9.9 -> 10 |
| 4K, 2 min, 40 photos, one 60 min source | 60 + 60 + 3 = 123 | 13 |

## 4. The R199 cost alarm (item 4)

What changes, exactly:

1. **The constant** `CREDIT_VALUE_USD` (env of the engine functions, `backend_stack.py` context `creditValueUsd`) goes from the gross **0.278** to the net **0.236**, so `unprofitable` and `revenue_usd` are 15 % lower. This is the one behaviour change that applies with v1: a few more videos get flagged `unprofitable` (a flag and a metric, it never stops a video).
2. **The value is a runtime knob**: the launcher stamps `net_credit_usd` (knob `net_credit_value_usd`) and `credit_scale` on the video row at Create (only when v2, a token or a scaled ledger is in play; a plain v1 row is unchanged); the engine reads them from the row (`costs._basis`) and values one credit as net / scale. Rows without them use the corrected constant.
3. **Attachments and sources**: the launcher stores `est_extra_usd` (and `n_attach`) when above 0: `common/pricing.extras_cost_estimate_usd` = 0.00114 per attachment (**E**) + 0.0085 per source minute (**M**) + 0.03 per source (**M**). `costs.soft_for/hard_for` add 2 x and 3 x that to the soft alert and the hard stop (never past the 10.00 ceiling). A plain video has none: its thresholds are exactly what they were. Case C (estimate 1.11) has a hard cap of 6.33 instead of 3.00 (its cost is 2.1 to 2.5). In **v1**, a video with attachments (photos, clips) therefore also gains room (a loosening: fewer false stops); `cost_alarm_counts_extras` false (or env `COST_ALARM_COUNTS_EXTRAS=0` on the engine) restores the length-only thresholds.

## 5. THE FLIP: exactly what the lead must do, in order

Nothing below is done by this branch. Stages: QA first, prod after.

0. **Deploy the main backend stack** (section 7). Everything stays v1 / scale 1: released apps unchanged. Verify: `GET capabilities` has `quote: true` and `pricing.model: "v1"`; `POST .../videos/quote` returns 200 with `credits` equal to Create's charge.
1. **Ship app builds that call the quote** (read `capabilities.pricing.quote_required`; show `credits` of the quote on **Create**; send `price_token`; handle 409 `price_changed` by showing the new number; stop computing the price on the phone when `quote_required`). Released builds (Android 479405, iOS TestFlight 52, web) keep computing 1 credit per started minute: **they must not meet a v2 or x10 server**: the number they show is wrong and a person's Create would be charged more than shown. Decide the cut: keep v1 and scale 1 until the old builds are gone or forced to update (I found no minimum-app-version gate in the launcher: add one there if the old builds must be refused, owner decision 1).
2. **Before the migration**: set the knobs `lv_enabled_free`, `lv_enabled_pro`, `lv_enabled_max` to false (long-video credits are NOT scaled: 1 per 5 minutes in today's unit; the one-flow Create replaces that path); pause new videos (admin console switch "stop all new videos"); run just after 00:00 UTC (the free-budget counters of the current day stay in the old unit); clips on demand off (it is off by default).
3. `AWS_PROFILE=qa python backend/scripts/credits_scale_migration.py` (dry run, read the counts) then `--apply` (prod asks you to type `prod`). It multiplies every wallet bucket, the `REF#`/`PLAN#`/`LVCHG#`/`LVREF#` counts, the videos being made, the ledger knobs (welcome 2 -> 20, weekly 4 -> 40, free budget 15 -> 150, first-video budget 100 -> 1000, `cost_per_credit_usd` 0.15 -> 0.015) and sets `credit_scale` 10 LAST. Add `--clips-param /videomk/<stage>/clips/config` only if clips on demand is on. `--check` afterwards must say `consistent: true`. Reverse: `--apply --reverse` (rounds up for the person).
4. Un-pause. Check one account: balance x10, a plain 1-minute video costs 10.
5. Knobs: `scripts/plans_admin.py config set pricing_model v2` (when the apps that read the quote are the only ones left and S2 below is in), then tune `source_minute_credits`, `attachments_per_credit` from the measured costs (S4 live runs). Rollback of any step: set the knob back (live in 60 s); for the ledger `--reverse`.
6. Texts and the stores (section 6) in the same release as step 1.

**Prerequisite for v2 to charge for something real**: sources over 20 s are priced by the quote and by Create today, but **until the one-flow slice S2 (digests / long-source understanding in Create) exists, a long library video in Create is still cut to `video_clip_seconds`** (`docs/ONE_FLOW_S0_2026-11-30.md`). Do not turn v2 on for customers before S2 ships; with v1 attachments are free as always.

## 6. Late cancel (item 5), default OFF

Rule (knobs `late_cancel_policy` false, `late_cancel_free_per_day` 3, `late_cancel_keep_share` 0.5): a cancel **before the render started** always refunds in full. A cancel **after** it (the row has `c_render` or `render_gbs` above 0) refunds in full for the first N such cancels of the account per UTC day (counter in the usage table, key `latecancel:<user>`); each further one keeps back `late_cancel_keep_share` of the credits charged, from the soonest-expiring buckets first, recorded as `kept_credits` on the row and `kept` in the answer. A counter failure refunds in full. With the policy off: `refund_video(item)` exactly as before. Not changed: failures (always refunded in full), rejected videos, delete. The audit's `egress_gb_per_day` is not in this slice.

## 7. What to deploy

* **Main backend stack** (`backend_stack.py`): the launcher function (quote route, Create price, retry, cancel), the capabilities function, the wallet/wallet API functions and every function that bundles `common` (plans, pricing, wallet), the engine functions (`engine/costs.py`, env `CREDIT_VALUE_USD` 0.236); **API Gateway**: new resource `/users/{user_id}/videos/quote` (POST + OPTIONS), `price_token` in the Create request model; **IAM**: the launcher role may read the deletion key secret (`secretsmanager:GetSecretValue`): already true where plans are on (`plans_feature.py` `read_key`); with `-c plans=0` the launcher cannot read it and the quote answers `price_token: null` (no statement was added to the launcher role: one more overflows its policy into a new resource, which `test_video_upload_cdk.py` forbids). CloudFormation resources: +4 (the API resource, POST, OPTIONS, one Lambda permission): the count the guard in `tests/test_plans_cdk.py` measures (every flag and device proof on) goes 479 -> 483 of the 500 limit (the guard is raised from 480 to 483): 17 left.
* Other stacks that bundle `common` (vidup, lv, media, admin console) pick up the same code on their next deploy; nothing in them needs it before the flip, and the lv stack is not scaled (blocker in step 2).
* **Admin console** (separate stack, not changed here): its raw readers must multiply by `credit_scale` after the migration: `admin_console/lambdas/admin_common.py` (`BUDGET_DEFAULTS`, `free_daily_budget_credits`, `cost_per_credit_usd`) and `admin_rollup.py` line 449 read the raw SSM knobs; revenue reports that read `credits_charged` of finished rows must divide by the row's `credit_scale` (absent = 1).
* Decks (`-c deckToVideo=1`): `decks_api` has no `PLANS_CONFIG_PARAM`, so its `suggested_credits` stays in today's unit after the flip. New apps should price a deck through the quote (send `target_minutes` = the deck's `suggested_minutes`; the quote does not read the deck's own status), or give that function the plans config environment and `ssm:GetParameter`.
* No new table, no new secret, no SSM parameter (the knobs live in the existing plans config).

## 8. Stale user-visible texts (NOT edited here)

Say "1 credit per minute" or fix a number that will be wrong once the ledger is x10 or v2 is on (change in the same release as the apps that read the quote):

| Where | Key / file | Text |
|---|---|---|
| Web legal | `frontend/src/data/legal/terms.ts` lines 10 and 26; `terms.es.ts` lines 9 and 25 | "1 credit per started minute...", "1 credit covers one started minute (61 s is 2 credits)" |
| Web marketing | `frontend/src/i18n/marketing.en.json` / `.es.json` `pricing.body` (line 70), `faq.a_cost` (line 82) | "1 credit makes up to a minute of video. New accounts get 5 credits, plus 1 free every day." (also already differs from the live Free knobs: welcome 2, weekly 4) |
| Web app | `frontend/src/i18n/app-player.en.json` / `.es.json` `credits.row_minute` (line 159), used by `WalletPage.tsx` line 65 | "1 min = 1 credit" |
| Web price code | `frontend/src/lib/create.ts` line 152 (`credits` computed on the page), `deck.ts` | the local price rule |
| iOS | `Localizable.xcstrings` "1 minute costs 1 credit." / "1 minuto cuesta 1 crédito." (lines 11931, 11937), `WalletView.swift` line 37, `Models.swift` line 223 (`credits(forMinutes:)`), `VideoMKDynamicTypeUITests.swift` line 73 | text and local rule |
| Android | `strings_create.xml` (en and es) `options_cost_note`, `options_cost_note_balance` ("Each started minute costs 1 credit."), `core/Lengths.kt` line 29 (`Lengths.credits`), `core/Models.kt` line 175 | text and local rule |
| App stores (not in the repo) | product listing text: "30 credits a month", "120 credits a month" | must match the number in the app after the flip: 300 / 1200 |
| Server text that carries credit numbers | `i18n` `create.credits_needed`, `plan.*`: numbers come from the server and follow the scale; the sentence "4K costs 3 times the credits" stays true | no change |
| lv | `common/lv_plan.py` `credits_per_5min: 1`, `lv/pricing.py` (1 per started 5 minutes) | not scaled (step 2 of the flip) |

## 9. Tests (recorded in `test-evidence/`)

New: `test_pricing_r248.py` 23, `test_quote_api.py` 22, `test_credits_scale_migration.py` 12, `test_quote_cdk.py` 6 (4 of them a real synthesis of the main stack: the s3vectors module IS installed on this Mac). Changed to the corrected constant: `test_r199_cost_alarm.py` (0.278 -> 0.236 in 4 asserts), `test_create_options.py` and `test_i18n.py` (the new capability keys), `test_plans_cdk.py` (resource guard 480 -> 483). Recorded runs: `r248-new-suites-final` 63 passed; `r248-neighbours` 929 passed (3 deselected); `r248-more-neighbours` 264 passed; `r248-all-cdk-tests-known-base-failure-deselected` 142 passed (the first all-CDK run, `r248-all-cdk-tests`, shows the one base failure `test_account_deletion_cdk::test_the_prefixes_the_code_writes_are_all_covered`, which fails identically on the base commit); known failures on base, deselected, not caused here: `test_deck::test_the_plan_handler_deck_path...`, `test_account_deletion_cdk::test_the_prefixes_the_code_writes_are_all_covered`, `test_lv_retire_r227::test_on_the_released_strings_and_codes_are_kept`, `test_media_videos::test_the_same_clip_named_twice...`.

## 10. Unverified without a deploy (**U**)

* The quote and Create against the real API Gateway (the validator, the Cognito authorizer, the CORS preflight) and the launcher's real time budget with v2 at 500 clips (**E** 3 s extra).
* The signing key read by the launcher in a real account (the IAM grant is synthesized and asserted, not exercised).
* ETA constants: the analysis and long-source numbers are measured elsewhere (cited at the constants in `common/pricing.py`); photo analysis time is an estimate; the first live runs (S4) should record the real numbers.
* The extras' prices are the audit's estimates (**E**): `source_minute_credits` and `attachments_per_credit` are to be calibrated.
* The apps' behaviour with `quote: true` (no app reads it yet).
* The quote is Cognito-authorised but not metered per account: one call reads at most 500 clip records and 5 library batches. If it is abused, add a daily counter (`usage.consume`) in `quote_api.handler`.
