# Credits ledger, price list v3 and the usage API (R262, 30 Nov 2026)

**Status: BUILT, NOT DEPLOYED, DARK** (branch `credits-ledger`, from `52ba6ac0`). Backend only, deterministic, no model call, no AWS write, no migration run, no data changed on any stage, spend USD 0.00. With the shipped defaults (`pricing_model` v1, `credit_scale` 1, `ledger_on` false, `usage_api_on` false) nothing a released app sees changes by one credit or one field it reads (new fields are additive).

**Owner (30 Nov 2026):** "we need to have a proper formula, so users know exactly how we calculate... super transparent... If the user wants to know why 6 credits, we need to tell them exactly the calculations" and "we need to provide the user with proper usage reports. Think of what Cursor or Claude or OpenAI are doing." Design this builds: `docs/CREDIT_CALCULATOR_DESIGN_2026-11-30.md` (R258, price list, slice B1) and `docs/USAGE_AND_CREDITS_SCREEN_DESIGN_2026-11-30.md` (R261, ledger, slices U1 and U2, summary U3). Not in this slice: the 10 second window, staged cancel, edit pricing, export, alerts (section 8 says where they plug in).

## 1. What was built

| # | Item | Where | Proof (`backend/tests/`) |
|---|---|---|---|
| 1 | Price list v3: minutes 4+ have their own rate (knobs `credits_per_output_minute_long`, `credits_4k_per_minute_long`, 0 = the first rate, so defaults change nothing); `price()` returns `lines`, `rounding`, `total`, `rates_version`; `quote_max_credits` 600 -> 800 | `lambdas/common/pricing.py`, `plans.py` | `test_price_lines_r262.py` (15) |
| 2 | Public price list payload `pricing.price_list()`: rates, free allowances, minimums, 8 worked examples, labels in en and es, from the same function; served in `GET /capabilities` as `pricing.list` (`active` false until model v2) | `pricing.py`, `capabilities_api.py` | same |
| 3 | Quote returns `credits_lines`, `credits_rounding`, `rates_version` (additive; `credits_parts` and `breakdown` stay) | `quote_api.py` | same |
| 4 | Golden vectors: 28 cases at scale 10, scale 1 and v1, for the server and the three clients | `tests/fixtures/price_vectors.json`, generator `backend/scripts/gen_price_vectors.py` | same |
| 5 | The ledger: one immutable row per credit movement in the SAME transaction as the wallet change (charge, return, grant, expiry, unlimited), pointers, day counters, 25 months TTL | `lambdas/common/ledger.py`, wired in `wallet.py`, `free_grants.py`, `lv_credits.py`, `sf_launcher.py`, `video_retry.py`, `plan_gate.py` | `test_ledger_r262.py` (19), `test_ledger_flow_r262.py` (7) |
| 6 | Read API: `GET /users/{id}/usage/activity`, `.../usage/receipt/{id}`, `.../usage/summary` (owner only, signed cursor) | `lambdas/usage_api.py`, served by the wallet function | `test_usage_api_r262.py` (14) |
| 7 | Wallet response gains `next_expiry` ("what ends next") | `wallet.py` | `test_usage_api_r262.py` |
| 8 | API Gateway: `usage` + `{proxy+}` (2 resources), GET + OPTIONS, wallet function reads videos by id only | `backend_stack.py` | `test_usage_cdk_r262.py` (3), `test_plans_cdk.py` (guard raised 485 -> 490) |
| 9 | Backfill script, dry run by default, NOT run | `backend/scripts/ledger_backfill.py` | `test_ledger_backfill_r262.py` (3) |
| 10 | Failure handlers (`mark_failed`, `mark_rejected`, cancel, delete) close the charge row; `capabilities.usage` | `wallet.refund_video(reason=)` | `test_ledger_flow_r262.py` |

## 2. The price list (the formula in ten lines)

```
minutes  = clamp(ceil(asked minutes), 1, 12)
video    = min(minutes, 3) x rate1 + max(0, minutes - 3) x rate2        1080p: 10 and 12     4K: 60 and 60 (flat since 30 Nov 2026; was 30 and 50)   (x10 credits)
sources  = sum over attached videos longer than 20 s of max(3, ceil(seconds / 60) x 1)   (at most 240 minutes each)
items    = ceil(max(0, photos + ALL attached videos - 20) / 7)
credits  = max(1, ceil((video + sources + items) x credit_scale / 10))       rounded up ONCE, never per line
```

Knobs (`scripts/plans_admin.py config set`, live in 60 s): `credits_per_output_minute` (10), **`credits_per_output_minute_long`** (0 = same as the first rate; launch value 12), `credits_4k_multiplier` (**6** since 30 Nov 2026, owner: 4K is 60 a minute, FLAT; was 3), **`credits_4k_per_minute_long`** (0 = the 4K rate of minutes 1 to 3 = the same 60; absolute when set, not times the multiplier), `source_minute_credits`, `source_min_credits`, `source_free_seconds`, `source_max_minutes`, `attachments_free`, `attachments_per_credit`, `quote_max_credits` (800, then 1000 on 30 Nov: a 12 min 4K video is 720). With the two new knobs at 0 and `credits_4k_multiplier` 3 the function returns R248's numbers to the credit (the 4K default is 6 since 30 Nov, so the shipped default differs from R248 for 4K only) (test: 300 random requests against a copy of R248's arithmetic).

**Lines** (what the "Why N credits?" sheet and the receipt show; every number comes from the server, the apps only choose words):

```
{ key: "video"|"video_long"|"video_4k"|"video_4k_long"|"sources"|"items", label_key: "credits.line.<key>",
  quantity, unit: "minute"|"attachment", per: 1|7, rate, credits, detail? }      rate = credits per `per` units, in LIVE ledger credits
credits_lines: [lines...]   credits_rounding: <the one rounding, credits>   credits (total) = sum(lines.credits) + rounding
```
`detail`: video lines `{from_minute, to_minute}`; sources `{videos, minimum_each, minimum_applied, free_seconds}`; items `{attachments, free}`. Under the dark model v1 there is one line (`video` or `video_4k`) and rounding 0. English and Spanish words: `common/pricing_labels.py` (also inside `pricing.list.labels`, with the return reasons).

**Public price list** (`capabilities.pricing.list`, no account data, the same function that charges, so the sheet, the website calculator and the server cannot disagree): `{version, active, credit_scale, rates_version, unit, rates {video{first,long,first_minutes,long_from_minute}, video_4k{...}, sources{per_minute, minimum_each, free_seconds, max_minutes}, items{free, credits, per}}, rules {rounding:"up_once", minimum_credits, max_minutes, max_credits, committed, line_order}, free [...], examples [{id, minutes, four_k, photos, source_seconds, credits, lines, rounding, total}] (ex1 to ex8), labels {en, es}}`. **`active` is false until `pricing_model` is v2: an app must not show the list then** (it would describe a price that is not charged). It is inside the authenticated `/capabilities` because that is the one existing route; the payload has nothing personal, so a public static `pricing.json` or the website can serve the same dict (`pricing.price_list()`; the generator script shows how) without a new route: left for the web slice (W1).

**Golden vectors** `backend/tests/fixtures/price_vectors.json`: `cases[]` each `{id, input {minutes, four_k, photos, source_seconds}, scale10 {credits, rounding, lines}, scale1 {...}, v1 {scale10, scale1}}`; ex1 to ex10 are R258's worked cases (70, 342, 21, 39, 174, 10, 174, 183, 720, 138 at scale 10: pinned by hand in the test; **30 Nov 2026 the 4K cases changed with the flat 60: ex1 40 -> 70, ex2 232 -> 342, ex9 540 -> 720**), e01 to e18 the edges (one second over a minute, the tier boundary, 20 and 21 attachments, 27 and 28, a source of exactly 20 s, 20.5 s, the 240 minute cap). Client tests assert their own arithmetic (or their rendering of `lines`) against it; `python backend/scripts/gen_price_vectors.py --write` regenerates it and the server test fails if the file and the function disagree.

## 3. The ledger: data model

All in the existing wallet table (HASH `user_id`, RANGE `sk`, TTL `ttl`), in the person's own partition: no table, no index, no function; deleting the account deletes the partition (`common/deletion.step_wallet` covers `L#`, `LI#`, `D#`: tested).

| Item | Key | Purpose |
|---|---|---|
| Movement row | `L#<epoch_ms, 13 digits>#<movement id>` | Newest first = ONE Query, `ScanIndexForward=False`. Paging by the sort key. |
| Pointer | `LI#<movement id>` `{row, at}` | Lookup by id and by video (`c-<video id>`), and the ONCE-ONLY guard: a conditional put in the same transaction. |
| Day counters | `D#<local day>#s<scale>` | `ADD` in the same transaction: `used, returned, would, granted, expired, videos, minutes, edits, u_<cat>, r_<cat>, w_<cat>` (categories `video, sources, items, edit, summary`). A month = at most 31 reads. |

**Movement ids** (deterministic where a retry must not double-write): charge `c-<video>` (first attempt), `c-<video>-r<n>` (the n-th "Try again"), `c-lv-<job>-<video>` (long-video summary), `c-e-<video>-<n>` (the n-th paid edit: next slice); return `r-<charge id>` (or `-<suffix>` for a second return of the same charge); grant `g-<bucket sk>` or `g-ref-<store ref>`; expiry `x-<bucket sk>`.

**Row fields** (flat; `lines`, `bal_kinds`, `buckets` are JSON strings): `mid, type (charge|return|grant|expire), subject (video|edit|summary|welcome|daily|weekly|plan|purchase|admin|<bucket kind>), at, at_ms, day, credits (signed, in `scale`), scale, bal (total after), bal_kinds {kind: remaining after}, buckets [{kind, n}] (what it drew from or went into), video_id, job_id, crid (client_request_id), model, rates_version, res, minutes, attachments, lines, rounding, quoted (the price before any cap), committed (what was taken), status (making|done|stopped|returned|not_charged), returned, returned_at, reason, rets [{mid, at, credits, reason}], would_cost, ref (a return's charge), attached, backfilled, ttl`. A return is its OWN immutable row (`type: return`, `attached: true`) and also updates a small rollup on its charge row (`returned`, `rets`, `status`) in the same transaction, so Activity shows ONE row per video with what came back on it. **Committed vs charged vs returned**: `committed` (stored), `returned` (rollup), `charged = committed - returned` (derived). Reason codes: `failed` (our side), `refused` (safety), `not_started`, `start_failed`, `cancelled` (the person), `window_cancel`, `lower_use`, `part_dropped`, `make_good`.

**Transactions** (every one is a single `TransactWriteItems`; the wallet's own conditional updates are unchanged):

| Movement | Items |
|---|---|
| Charge | bucket updates (`remaining >= n AND expires_at > now`) + `Put` row + `Put` pointer (`attribute_not_exists`) + day `ADD` |
| Return | per bucket: `Update +n` (alive) or `Put` 24 h make-good bucket (ended) + return row + pointer (once only) + `Update` charge rollup + day `ADD` |
| Grant (welcome, daily, weekly, plan, purchase, admin) | the grant's existing items (META guard, bucket put or `ADD`, `REF#`/`PLAN#` marker) + row + pointer + day `ADD` |
| Expiry | `Update` bucket `exp_logged` (conditional on `remaining = n`) + row dated at the end moment + pointer + day `ADD` |
| Unlimited / test account | nothing is taken: row `credits 0, committed N, would_cost N, status not_charged` + pointer + `would`/`w_<cat>` counters. Production ignores the unlimited flag. |

**Idempotency**: the pointer. A replay of the same video is charged exactly as before (the launcher refunds a replay already) and writes no second row; a second refund of the same `Takes` credits nothing (the pointer of the return exists: `0` is returned). Concurrent charges are unchanged (conditional bucket updates, the 5 retry loop); tested with 4 threads.

**The ledger never blocks money.** If the ledger part of a transaction is what fails (a validation error, a cancellation reason on the ledger items, or three cancellations in a row) the charge or the refund is done WITHOUT its row and `LEDGER_TX_FAILED` is logged (test). Recommended: a log metric filter and alarm on that string (not built).

**Dark**: `enabled()` is the env `LEDGER_ON` (1/0) else the plans knob `ledger_on`. Off, `wallet.charge/refund` are what they were. A RETURN is ledgered whenever its charge was (a pointer read), because the failure handlers (`mark_failed`, `mark_rejected`, the execution guard) cannot read the knobs; a charge from before the ledger is returned as always. Cost while dark: one extra `GetItem` on the wallet table per `refund_video`.

**Balance after**: per kind and total, computed from the buckets read in the same attempt (a snapshot: concurrent movements can make it off by what interleaved; the wallet itself stays exact). Expiry rows carry no balance (not knowable later).

**Scale**: every row and counter carries `scale`; counters are keyed `#s<scale>`; nothing is ever rewritten. The API multiplies by `live scale / row scale` on read (exact when the scale grows; rounded to the nearest credit if it ever shrinks) and returns `stored_scale`. A return that straddles the flip is written in the scale of the BUCKETS that got the credits (read from them, not from the knob, because failure handlers cannot read it) and rolled up into the charge row in the charge row's own scale (tested).

**Retention**: `ttl = written + ledger_retention_months` (25, a knob) on rows, pointers and counters; the table's existing TTL removes them. **Privacy**: DECISION: **the title is NOT copied into the ledger; it is joined at read time** from the person's own video row (one `BatchGetItem` of at most 100 ids, owner re-checked). Why: a rename shows, a deleted video shows `title: null, video_deleted: true` ("Deleted video") and the person's own words disappear with the video; the ledger then holds no free text at all (a test asserts the row has no prompt or title and only known fields). Cost: a receipt of a deleted video has no name; the number and lines survive. The prompt is read only to build the preview of an untitled video (`recovery.title_or_preview`) and never returned. Cost, margin and every `c_*` field are never read. Logs never contain a title or an id of a path.

**Expiry rows** are written lazily (nothing enumerates users): on every ledgered charge and on the first Activity page and every Summary read, once per bucket, for kinds `signup, weekly, plan, refund, paid` (not the legacy nightly `daily`). A bucket lives 7 days after it ends (its TTL), so an account that neither charges nor opens Usage for a week loses that row (the credits were gone anyway).

## 4. The read API (Android, iOS, web)

`GET /users/{user_id}/usage/{activity | receipt/{id} | summary}`. Cognito; the path user must equal the token (403 otherwise); every read is in the caller's own partition, so another person's id or cursor can only answer 404 / 400. `Cache-Control: no-store`. **Dark**: 404 `{code: "usage_unavailable"}` until the knob `usage_api_on` is true; `capabilities.usage` is that boolean (an app shows Usage only when true). Credits are in the CURRENT scale. A non-GET answers 501 (export is not built). Errors: 400 `bad_cursor | bad_kind | bad_limit | bad_period | bad_granularity`, 404 `not_found`.

```
GET usage/activity?limit=25(max 50)&cursor=&kind=all|videos|edits|summaries|returned|added|ended      (X-Timezone not needed)
 200 { items:[{id, at (ISO UTC), day (local), type: charge|grant|expire|return, subject, category, status, credits (signed), returned, net (= credits + returned),
               video_id, title (null when none or deleted), video_deleted, sub:{minutes, attachments, res}, would_cost?, reason?, scale, stored_scale}],
       next_cursor | null, credit_scale, kind, since (first page only: ISO of the oldest row, or null: "itemised receipts start on ...") }
   status chip codes: making | done | stopped | returned | not_charged | edit | added | ended   (text + icon in the app, never colour alone)
   "done" is read from the video row (COMPLETE); a return is never a line of its own: it is on its charge's row (`returned`, `reason`)
GET usage/receipt/{movement id or video id}      (a video id answers its latest attempt)
 200 { id, number ("R-XXXXXXXX", for support), type, subject, at, status, title, video_id, credit_scale, stored_scale, model, rates_version, credits (signed), committed, returned, charged,
       paid_from:[{kind, credits}], lines:[...] | null, rounding, total, returns:[{id, at, credits, reason}], reason, would_cost, balance_after, minutes, attachments, resolution,
       links:{video:{id, exists, status}|null, price_list:true, support:true}, itemised:false when there are no stored lines (backfilled rows, retries) }
GET usage/summary?period=YYYY-MM | YYYY-MM-DD..YYYY-MM-DD (max 400 days; default this month in X-Timezone)&granularity=day|week (default day up to 14 days, else week)
 200 { period:{from,to,label,days}, credit_scale, used (net = charged - returned), charged, returned, videos, minutes, edits, granted, expired,
       by_category:[{key: video|sources|items|edit|summary, credits}] (net, adds up to `used`), granularity, series:[{start,end,used,returned,videos,open}] (`open`: includes today, "so far"),
       unlimited, left (null when unlimited), next_expiry:{at,credits,kind}|null, limits:[] (not built), would_cost?, would_cost_by_category? (unlimited/test accounts) }
GET wallet (exists): + next_expiry {at (ISO), credits, kind} | null   (the soonest ending group of live buckets; bought credits never end), buckets [{kind, remaining, expires_at}] as before
```
**Credits screen** reads: `wallet.balance`, `unlimited` (show the word, never 999), `buckets`, `next_expiry` ("Next to end: 20 welcome credits, on Dec 24"), `plan`, `can_upgrade`, `capabilities.usage`, `capabilities.pricing.list` (`active`). **Activity** reads `usage/activity`; **receipt** `usage/receipt/{id}`; **Summary** `usage/summary`; **price sheet ("How credits are priced")** `capabilities.pricing.list`; **"Why N credits?"** the quote's `credits_lines` before Create, the receipt's `lines` after. Videos counted in Summary are videos charged and not fully returned (a video in progress counts; R261 said "finished": `record_done` is a later refinement, nothing here needs the engine's IAM).

## 5. Resources and the CDK guard

New in `backend_stack.py`: `usage` (resource), `{proxy+}` (resource), `GET` (Cognito, the existing wallet function), `OPTIONS` (CORS preflight), one Lambda permission for the wallet function on this API = **5 CloudFormation resources** (a plain QA synth 429 -> 434; the deployment hash resource is replaced, not added). One IAM statement on the wallet role (`BatchGetItem`, `GetItem` on the videos table; no Query, no Scan, no write). `tests/test_plans_cdk.py::test_plans_stay_frugal_with_cloudformation_resources` counts the stack with every optional flag (`deckToVideo, imageCatalog, socialGoogle, socialApple, intakeEnabled, deviceProof`): **485 -> 490**; the cap in that test is raised from 485 to 490 with the reason in its comment. **10 resources are left under 500 in that configuration** (the lead's "474" is the deployed QA, not the full-flag count). If more room is needed: one resource `usage` with `?view=` (4 resources) or the R261 `wallet?view=` design (0 resources) at the price of different paths.

**Export** (`POST .../usage/export`): NOT built. It needs an S3 `PutObject` + presign on the wallet role, an `exports/` lifecycle rule on the assets bucket (the bucket is imported by name, so a rule cannot be added from this stack) and one more method on the proxy (+2 resources). Design for the next slice: synchronous up to 12 months or 20,000 rows (one Query of `L#` plus the title join only when asked), the fixed CSV columns of R261 section 5.4, signed URL 15 minutes, object removed after a day by a rule created in the assets stack; titles off by default.

## 6. Backfill (not run)

`backend/scripts/ledger_backfill.py` reads only the cost fields of the videos table (never prompt, title or media) and writes one charge row per video (plus a return row for refunded ones) with `backfilled: true`, no lines, no balance. Dry run is the default; `--apply` (prod asks to type `prod`); idempotent by the pointer, so it can run before or after the live ledger starts, and a second run changes nothing; rows older than 25 months are skipped; an account with an empty `charge` and credits above 0 gets `charged 0, would_cost N`. Grants and expiries before the ledger are not rebuilt (their buckets were removed by TTL). Dry-run it first: `AWS_PROFILE=qa python backend/scripts/ledger_backfill.py`.

## 7. Dark, and how the lead flips it (order with the x10 migration)

1. **Deploy** the main stack (everything dark). Check: `GET capabilities` has `usage: false`, `pricing.list.active: false`, `quote` unchanged; `GET wallet` has `next_expiry`.
2. **QA: `plans_admin.py config set ledger_on true`** (live in 60 s). Rows are written at `credit_scale` 1. Dry-run, then apply the backfill (`ledger_backfill.py`).
3. **QA: `usage_api_on true`** when a client that reads it is installed (or to test with curl). Read back Activity and a receipt.
4. **The x10 flip** (R248 section 5) needs NO ledger change: `credits_scale_migration.py` ignores `L#`, `LI#`, `D#` (its prefixes are `B#` and the info rows), rows keep `scale: 1`, counters keep `#s1`, and the API multiplies by 10 on read. So **turn the ledger on BEFORE the flip** (history made at scale 1 stays readable and is never rewritten), and a video that is being made across the flip is returned correctly (tested). `pricing_model` v2 and the tier knobs (`credits_per_output_minute_long 12`, `credits_4k_per_minute_long 50`) are separate knobs, flipped after the quote-reading clients ship (R248 order); the price list becomes `active` with v2.
5. Prod the same way, one knob at a time. Rollback of any step: set the knob back (`ledger_on false` stops new rows; rows already written stay until their TTL and are harmless).

## 8. Hooks for the next slice (grace window, staged cancel, edit pricing): where they call the ledger

| Next slice | Call | Result in the ledger |
|---|---|---|
| Window cancel (10 s, nothing started) | `wallet.refund_video(item, reason="window_cancel")` | full return, charge row `status stopped`, one return row; Activity shows "Cancelled before starting" (net 0) |
| Staged cancel (pay for work started) | `wallet.refund_video(item, keep=<credits due>, reason="cancelled")` (once per attempt, as the cancel route already does) | `returned = charged - keep`, `status stopped`, `reason cancelled`; `kept` stays in the answer. `keep` rounding is the caller's (`ceil` of the due sum) |
| A dropped long video (R258 `returned_parts`) and any further partial return | `wallet.refund(user, [{"sk","n"}], ret=ledger.Return("part_dropped", charge_id="c-<video>", suffix="p1"))` | its own once-only return row `r-c-<video>-p1`, rollup `+n`, status unchanged (a running video stays open). **Careful**: `refund_video` returns the FULL original breakdown once; after partial returns the cancel must pass the remaining breakdown (compute it from `rets` or the `charge` JSON) or use `refund` with the right suffix |
| Edit charge | `wallet.charge(user, n, movement=ledger.Movement("edit", video_id=vid, edit=<n>, lines=<edit lines>, quoted=n, minutes=m, scale=plans.credit_scale()))` | row `c-e-<video>-<n>`, subject `edit`, category `edit`, `edits` counter; an edit refund is `wallet.refund(user, takes, ret=ledger.Return(reason, charge_id=takes.mid))` |
| Committed price at accept (R258 section 2) | already: the Create charge row stores `quoted` (the price shown) and `committed` (what was taken) and the lines of the SAME `price_of` | receipt "Price when you tapped Create" |
| Stage stamps | nothing: the stage log lives on the video row (R258 B3); the ledger only receives the resulting `keep` | |
| `price_changed` etc. | untouched | |

What the next slice needs from this one (all there): `ledger.Movement` (with `edit=`, `attempt=`), `ledger.Return(reason, charge_id=, suffix=)`, `wallet.refund_video(item, keep=, reason=)`, `wallet.refund(..., ret=)`, the reason codes `window_cancel | cancelled | part_dropped | lower_use | make_good`, `quote_api.ledger_movement(...)` (Create builds it from the same price result as the charge), `ledger.find_charge(user, charge_id)` for reading `rets`, and `pricing.price(...)["lines"]` for edit or stage lines. The grace/hold state, the stage log and `cancel_preview` are NOT here.

## 9. Tests, what to deploy, risks

**Tests** (all moto or pure, no model, no AWS): new `test_price_lines_r262.py` 15, `test_ledger_r262.py` 19, `test_ledger_flow_r262.py` 7, `test_usage_api_r262.py` 15, `test_ledger_backfill_r262.py` 3, `test_usage_cdk_r262.py` 3 (real main-stack synth) = **62 new**. Touched tests: `test_i18n.py` (the capabilities key list gains `usage`), `test_quote_api.py` (capabilities `pricing` now carries `list`), `test_plans_cdk.py` (guard 490). Regression files run one at a time and green: wallet 20, lv_credits 10, pricing_model 6, quote_api 22, credits_scale_migration 12, video_cancel_delete 23, video_retry 24, free_grants 55, weekly_allowance 17, account_deletion 47, hardening 31, create_replay 4, first_video 119, video_recovery 53, admin_console 42, four_k 37, many_photos 19, ops_switches 21, i18n 76, plans_cdk + quote_cdk 20, plans 36 of 38 (the two failures are the base's). **Three tests fail on the base `52ba6ac0` itself and are not touched** (`test_plans.py::test_photos_per_video_follow_the_plan`, `::test_an_unlimited_account_is_held_only_by_the_technical_maximum`, `test_pricing_r248.py::test_capacity_says_what_fits...`): they pass on `ee71a487` (R256 follow-up), which changed `common/pricing.py` `capacity()` and its test.

**Deploy**: the main backend stack (wallet, launcher, capabilities, failure handlers, execution guard, plan functions and the new route) from this branch, after merging with the current tip (`ee71a487` or later touched `pricing.py` `capacity()` and `test_pricing_r248.py`: expect a textual merge in those two files only). The long-video stack bundles `common/lv_credits.py`: redeploy it with the same code if it packages `lambdas/common`. Nothing else: no migration, no knob, no new table.

**Risks**: (1) base is older than the tip, see above. (2) 10 resources left in the full-flag configuration. (3) The `Takes` object remembers the movement only in memory: across the JSON round trip (the video row) the return finds the charge by its pointer (a read) and by `item.retries`, so the attempt number of the row must keep meaning "charge attempt" (it does today: `retries` vs `resumes`). (4) `videos` in Summary counts videos charged and not fully returned. (5) Counters can drift from rows if code writes one without the other; both are written only in the same transaction by `common/ledger.py`; the nightly comparison of R261 is not built. (6) The day counter uses the local day of the request's `X-Timezone` (as the daily credit does): hopping time zones moves a charge between days, cosmetic. (7) Expiry rows are lazy (section 3). (8) A real DynamoDB transaction cannot touch an item twice: every transaction here touches distinct keys (the backfill merges its day counters for that reason; the moto test caught it). (9) Reserved words: all new expression attribute names are aliased. (10) The ledger fallback on a cancelled transaction retries up to 3 times before dropping the row (a contention storm could lose rows; logged). (11) Unverified without a deploy: real DynamoDB behaviour of the `CancellationReasons` path and IAM of the new statement; the moto tests exercise both.
