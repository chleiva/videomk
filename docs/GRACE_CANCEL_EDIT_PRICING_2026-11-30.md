# Grace window, staged cancel and edit pricing (R264, 30 Nov 2026)

**Status: BUILT, NOT DEPLOYED, DARK** (branch `grace-cancel-edit-pricing`, from `978617cf`). Backend only, deterministic, no model call, no AWS write, no migration run, no data changed on any stage, spend USD 0.00. With the shipped defaults nothing a released app sees changes: a window and the v3 cancel rules exist only for a Create that sends `grace` (no released app does), the cancel policy is `full`, edit pricing and the edit length rule are OFF, `pricing_model` stays v1 and `credit_scale` 1.

Design this builds (owner approved, 30 Nov 2026): `docs/CREDIT_CALCULATOR_DESIGN_2026-11-30.md` sections 3 and 4 (slices B2 and B3 and the B4 `part_dropped` return) plus the edit pricing the owner asked for the same day. Owner, verbatim: "When the customer clicks Start Work... we should show this is going to cost 6 credits. If you don't like the idea, you can cancel it in the next 10 seconds... a delay of those 10 seconds of not starting any major prompt... from that, everything that we have done has a price already, and we should charge it" / "If a person goes to check the details, the breakdown of the calculation, that should pause the video, and there should be a resume button" / "cancel at this point will cost you X credits, and it's only 2 minutes to get it done... I don't want cancellation to be a massive cost" / "we need to charge credits in a fair way to redo some part of the video. Has to be at least a minimum" / "what happens if someone edits the video but adds a lot, 3 times or 4 times or 10 times more than what was there?" And, the same day, on 4K: "we need to charge more for 4K videos... let's adjust that" (section 7).

Built on: `docs/CREDITS_LEDGER_AND_USAGE_API_2026-11-30.md` (R262: the ledger hooks of its section 8), `docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md` (R248), `docs/NO_HARD_STOPS_2026-11-30.md` (R257), `docs/ETA_CALCULATOR_2026-11-30.md` (R259: the phase stamps), `docs/EDIT_SCENE_PREVIEWS_2026-11-30.md` (R260).

## 1. What was built (file:line, all under `backend/`)

| # | Item | Where |
|---|---|---|
| 1 | **The window**: `grace` map on the row (`counting` -> `started` / `held` -> `started` / `expired`), stored once at Create; `view()`/`card_fields()` for the cards; `act()` (hold, start); `check_step()` (the workflow's own step) | `lambdas/common/grace.py` (`initial` :81, `view` :111, `act` :182, `check_step` :199) |
| 2 | Create: `grace` flag (true / false / absent), `pay_rules: "v3"`, `price_parts`, `price_sources`, the window, `grace_s` in the workflow input, `grace` in the 202 and in a replay's answer, the dispatch of `grace_step` and `edit_op` events | `lambdas/sf_launcher.py` (`pay_rules_row` :600, handler dispatch) |
| 3 | **Workflow states** `V2Graced?`, `V2GraceCheck`, `V2GraceWait`, `V2GraceDone?`, `V2GraceEnded` (section 2) | `engine_v2.py` :365 |
| 4 | Hold and Start on the **resume route** (`{"grace": "hold" | "start"}`) | `lambdas/video_retry.py` `grace_action` :411 |
| 5 | **Cancel**: `{"preview": true}`, free cancel in the window/hold (`window_cancel` :681), staged cancel with the token and 409 `cancel_changed`, the shared `_finish_cancel` :652; R248's late-cancel rule retired | `lambdas/video_retry.py` `cancel_handler` :705 |
| 6 | **Stages, shares, due, preview, token, receipt detail** | `lambdas/common/stage_cancel.py` (`DEFAULT_SHARES` :26, `chunk_counts` :99, `due_breakdown` :125, `preview` :180) |
| 7 | Render chunks stamp their start (`making_rs`) before they spend | `lambdas/engine/making_progress.py` `chunk_started` :105, `engine/handlers/render_chunk_handler.py`, `common/making.py` |
| 8 | A long video the engine drops returns its own line (`part_dropped`), once; a later stop returns only the rest | `lambdas/common/dropped_parts.py` :46, `understand_media._note`, `common/wallet.refund_video` |
| 9 | **Edit price** as lines | `lambdas/common/pricing.py` `edit_price` :178 |
| 10 | The rule, the quote, the charge, the refund of an edit (served by the launcher by a direct invoke) | `lambdas/common/edit_pricing.py` (`allowed_seconds` :56, `quote` :81, `charge` :106, `refund` :139) |
| 11 | The editor: facts from the two plans, `quote: true` dry run, `price_token`, charge before anything starts, give-back, counters | `lambdas/engine/edit_gate.py` (`facts` :33), `engine/handlers/editor_apply.py` :88, `editor_get.py` (`_seconds` :73, `words`), `edit_failed_handler.py` |
| 12 | Signed tokens (cancel, edit) | `lambdas/common/signed_token.py` |
| 13 | Card fields in `get_video` and `list_videos`; `eta` counts from the end of the window and says nothing while it lasts | `lambdas/common/grace.py` `card_fields`, `get_video.py`, `list_videos.py`, `common/eta.py` |
| 14 | Receipt: `cancel {kind, kept, returned, of, stage, stages}` | `lambdas/usage_api.py` `_cancel_view` :217 |
| 15 | `capabilities.pricing.grace` (flags, copy en + es) | `lambdas/capabilities_api.py` `grace_info` :49 |
| 16 | Knobs (section 6), i18n keys, price labels, request models, `GRACE_WORKFLOW` / `RENDER_CONCURRENCY` on the launcher, `EDIT_PRICING_FN` + one invoke statement on three editor roles | `common/plans.py`, `common/i18n.py`, `common/pricing_labels.py`, `backend_stack.py`, `engine_v2.py` |

## 2. The state machine diff (no new resource)

```
before:  Start -> V2Resume? -> [resume] V2ResumeStart -> tail          [else] V2NeedsUnderstand? / V2NeedsPrepare? / V2Plan ...
after:   Start -> V2Resume? -> [resume] V2ResumeStart -> tail          [else] V2Graced? -> (no grace_s) -> the same entry as before
                                                                                       -> (grace_s > 0) V2GraceCheck -> V2GraceDone? -> grace_cancelled -> V2GraceEnded (Succeed)
                                                                                                                                      -> grace_done      -> the same entry as before
                                                                                                                                      -> otherwise       -> V2GraceWait (grace_wait_s) -> V2GraceCheck
```
* `V2GraceCheck` is the launcher function with `{"grace_step": true, "state": $}` (imported by name like the prepare steps), retried on transient errors, a failure goes to MarkFailed (whole charge back: nothing had started). `V2GraceWait` waits `$.grace_wait_s` (2 s while counting, 5 s while held). About 10 transitions per window (USD 0.0003) and USD 0.006 for a full 10 minute hold.
* A start without `grace_s` (every released app, a resume, a retry, the plan-retry loop) takes the `otherwise` branch: no extra state, no delay. The plan-retry loop (`V2PlanRePrep`) goes to the inner entry, so it never meets the window again.
* The check reads the row. `counting` past `until` -> writes `started` and goes on. `held` past `hold_until` -> the same code as the cancel route (`window_cancel`), ledger reason `window_cancel`, the workflow ends. A row that is CANCELLED / FAILED / gone ends the workflow.
* The states exist only where the stack has the launcher steps (`-c videoUpload=1`, the same condition as `prepare_media_fn_name`); the launcher opens a window only when its env `GRACE_WORKFLOW` is set (the stack sets it together with those states), so a stack without them can never open a window it could not close.
* **Resources**: plain QA synth 434 (R262: 434), full-flag + device proof 490 (R262: 490, the guard in `tests/test_plans_cdk.py` stays 490): **+0**, 10 left under 500. New IAM statements go into existing role policies (`lambda:InvokeFunction` on the launcher for `v2_editor_apply`, `v2_editor_get`, `v2_edit_failed`); two new request-model properties; no function, role, table, route or alarm.

## 3. The window, in one table

| Item | Rule (as built) |
|---|---|
| Who gets it | a Create with `grace: true`, while `grace_seconds` > 0 (default 10) and the workflow has the states. `grace: false` ("Don't wait next time") and `grace_seconds` 0 get the v3 rules and no window. Unlimited, staff and test accounts and a first free video get the SAME flow with a zero charge (`grace.credits` is 0 when nothing was taken). Old apps send no `grace`: nothing new. |
| Starts | when the row has just been charged (`until = now + grace_seconds`, written WITH the row, once). Everything free runs before that (safety check, plan gate, credit reservation, S3 checks, photo copies); the uploads wait on the phone as today, because Create is sent when they are done. |
| Replay | same `client_request_id` -> the existing row: the 202 carries the window with the seconds LEFT (`server_now` lets every device draw the same ring); never a restart, never a second charge or execution (tested). |
| Hold | `POST .../resume {"grace": "hold"}`: `counting` -> `held`, `hold_until = now + grace_hold_max_s` (600). Idempotent; a second hold does not extend. After the window the video starts whatever was tapped (hold = start). |
| Start | `{"grace": "start"}`: `counting` or `held` -> `started` at once (the workflow notices within 2 s). Never charges. |
| Nobody answers a hold | 10 minutes, then a FREE cancel (cancel_reason `hold_expired`, ledger reason `window_cancel`), never a start. |
| Cancel in the window or a hold | free, no token, whole charge back, ledger `window_cancel`, charge row `stopped`; receipt `cancel.kind = "window"` ("Cancelled before starting. Nothing was charged."). |
| Leaving the app | nothing: the window ends and it starts. |
| Time left | `eta` is absent while the window lasts and counts from `grace.started_at` after it. |

## 4. Staged cancel: pay for the work started

Applies ONLY to rows with `pay_rules: "v3"` (a Create that sent `grace`), and only while the knob `cancel_policy` is `staged` (default `full`). Everything else (released apps, v1 rows made before) still gets the whole charge back. R248's `late_cancel_*` knobs are retired: still in the config and parsed, no code reads them.

**Stages and when each is due** (from the row's stamps, `common/stage_cancel.py`):

| Stage (what the person reads) | Credits | Due when | Stamp |
|---|---|---|---|
| Watching your videos and photos | the exact `long_sources` + `attachments` parts of the price (`price_parts`) | the window is over | `grace.state` not waiting |
| Writing your story | share of the video part | the plan step begins | `making_p0` (or status `PLOT_CREATION`) |
| Voices and pictures | share of the video part | the plan is stored | `making_p1` |
| Putting it together | share of the video part split over `making_rn` chunks | each chunk when its function STARTS; everything when finishing starts | `making_rs` (new), `making_f0` |

`due = ceil(sum of the started parts)`, at most the credits still paid; `keep = due`, `returns = paid - due`. Failures on our side are never charged (`mark_failed`, the guard: full refund as ever, tested at the render stage). A retry is a new attempt (new charge, `retries` changes, the window and stage stamps are cleared); a token of an earlier attempt is refused.

**Shares of the video part (percent), measured (R258 section 4.1; knob `cancel_stage_shares` per class, no deploy):**

| Class | Video | Writing | Voices and pictures | Putting it together | Measured (script+research / speech+stock / render) |
|---|---|---|---|---|---|
| `hd_1` | 1080p up to 1 min | 60 | 15 | 25 | 63 / 12 / 23 (n 41) |
| `hd_3` | 1080p 2 to 3 min | 50 | 15 | 35 | 48 / 17 / 32 (n 8) |
| `hd_4` | 1080p 4 min and up | 35 | 15 | 50 | 37 / 16 / 46 (n 5) |
| `4k_3` | 4K up to 3 min | 35 | 5 | 60 | 29-38 / 7 / 52-64 (n 6) |
| `4k_4` | 4K 4 min and up | 10 | 5 | 85 | 12 / 5 / 83 (n 3) |

**What a stop returns, per 100 credits of the video part (watching adds its exact credits to what is kept):**

| Class | Writing starts | Voices start | Render 25 % of chunks started | 50 % | 75 % | all started |
|---|---|---|---|---|---|---|
| `hd_1` | 40 | 25 | 19 | 12 | 6 | 0 |
| `hd_3` | 50 | 35 | 26 | 18 | 9 | 0 |
| `hd_4` | 65 | 50 | 38 | 25 | 12 | 0 |
| `4k_3` | 65 | 60 | 45 | 30 | 15 | 0 |
| `4k_4` | 90 | 85 | 64 | 42 | 21 | 0 |

**The design's example (3 min 1080p + 60 photos = 36 credits: watching 6, then 30 split 15 / 4.5 / 10.5 over 6 chunks), tested:** window 36 back; photos being read 30; writing 15; voices 10; chunk 1 started 8; chunk 5 of 6 started **1**; chunk 6 0. Copy (served by the server, `line`): "About 2 min from done. Stopping now returns 1 of 36 credits." / "Stopping now returns 12 of 36 credits." / ES "Faltan unos 2 min. Detenerlo ahora devuelve 1 de 36 créditos."

**Per chunk, honestly**: a chunk is due when its function starts, and the render runs up to `renderConcurrency` (32) chunks at once. A video of up to 32 chunks (about 8 minutes of 1080p, 2.5 minutes of 4K at the measured chunks per minute) therefore has ALL its chunks in flight at once: its preview falls from "voices" straight to 0 when the render begins. The per-chunk steps are visible only for longer videos. That is the real cost behaviour (the calls are spent when they start); no knob changes it except `renderConcurrency`.

**A dropped long video** (the understand step drops a source: refused, gone, unreadable): its own line of the price (`price_sources`, written at Create for v3 rows) comes back ONCE, rounded down, ledger reason `part_dropped`, the charge row stays open; the row records `parts_returned_n` / `parts_returned_takes`, `wallet.refund_video` returns only the rest later, and the cancel preview computes on what is still paid (tested: 6 of 36 back, then a stop returns 30, total 36).

## 5. Edit pricing and limits

**Free vs charged** (a Publish; the preview is always free). Free, because nothing is made again: title, description, chapter names, **reorder** (only the seams re-render: under 5 % of the video's cost), **delete**, sound effects, music. Charged, because the pictures or the speech are made again: new words, picture, look or hold of a scene; a voice change; new scenes (by their length); theme, mood and **subtitles** (they are drawn into every picture: `engine/timeline.chunk_plan` hashes theme and captions, so a toggle re-renders every chunk).

**The rule (`common/pricing.edit_price`, knobs, reference credits = x10 ledger; the live price is rounded UP once to the live ledger):**

```
scenes  = changed scenes x edit_scene_credits (2)            at 4K x credits_4k_multiplier (6) = 12;  a look change counts every scene;
          never above edit_cap_share (0.6) x the price of a NEW video of the same length (minutes x the video minute rate)
voices  = scenes whose voice only changed x edit_voice_credits (0.5)
length  = the seconds this edit ADDS beyond the video as last published, at the normal per-minute rate of the price list by the second
          (first rate while the original is under 3 minutes, the long rate after)
total   = max(scenes + voices + length, edit_min_credits (10 = 1 of today's credits))
```
**Baseline** = the plan last published AND paid for (the later of `final_rev` and `edit_paid_rev`), compared scene by scene (words, picture, hold, pick; voice by `tts_hash`; theme, mood, captions), so a change is never paid twice and a preview-then-publish pays exactly once. Lengths are the engine's speech estimate (`engine/length.estimate_total`, within about 5 percent), the same estimator on every side.

**Measured cost behind the rates (QA, read-only, numbers only):** speech + stock of an edit (`cost_r2` on the 6 QA rows that have one): USD 0.0016, 0.0020, 0.0039, 0.0041, 0.0072, 0.0085 per edit of 1 to 4 scenes (about 0.002 a scene). Render per 30 second chunk (a changed scene re-renders at most its chunk): 1080p about 0.02 (0.04 a minute), 4K about 0.16 real-look to 0.24 cartoon (0.32 and 0.48 a minute, R258 section 1.1 and the 4K cases of 30 Nov). **QA does not record the render cost of an edit separately** (`c_render` accumulates original and edits), so these chunk costs come from the video measurements, not from edit rows: record `c_render` per revision in the next slice. Rate for 60 percent at the Pro price (0.0425 a x10 credit): 1080p scene (0.022 USD) 1.3 -> **2**; 4K scene (0.19) 11 -> **12** (= 2 x the 4K multiplier 6).

**Worked examples (tested, x10 ledger; at today's scale 1 the same price rounded up once):**

| Case | Lines | Credits (x10) | Today's credits | Cost to us | Margin Pro / Max monthly |
|---|---|---|---|---|---|
| 2 scenes re-made in a 1 min 1080p video | scenes 2 x 2 = 4, minimum top-up 6 | **10** | **1** | about 0.055 | 87 / 80 % |
| 5 scenes + 40 s added in a 5 min 4K video | scenes 5 x 12 = 60, length 40 s x 60 a minute = 40 | **100** | **10** | about 1.2 (5 chunks 0.95 + 40 s 0.21 + speech and finish 0.05) | 72 / 58 % |
| 30 scenes' voice only (5 min) | voices 30 x 0.5 = 15 | 15 | 2 | speech only, under 0.1 | very high |
| theme change on a 5 min 4K video (60 scenes) | scenes 60 x 12 = 720 capped at 60 % of a new video (300 x 0.6 = 180) | 180 | 18 | the whole render about 1.6 (real-look) to 2.4 (cartoon) | Max monthly 53 to 69 %, Pro 69 to 79 % |

**The total-length rule (the owner's worry), knob `edit_length_rule_on`:** an edit that makes the video LONGER is refused (400 `edit_too_long`, nothing written, en + es sentence) when its estimated length would pass `allowed`: `min(plan maximum, growth)` where growth is, while edits are free, the original + `edit_free_growth_pct` (25 %); while edits are paid, the larger of `edit_max_multiple` (2.0) x the original and the original + `edit_growth_floor_s` (60 s). The plan maximum is the plan's `max_seconds` (Free the knob, Pro 300, Max 720; staff = Max; plans off = the technical 720). An edit that does not make the video longer is never refused (a video above its limit after a downgrade stays editable). The editor's plan answer carries the live numbers: `limits.seconds {now, allowed, plan_max, original, published, rule_on, pricing_on, by: "plan"|"growth"}` and `beats[].words` (the "n of 70" counter), so the app draws its counters without computing.

**Charge flow** (`engine/handlers/editor_apply.py`): validate -> facts -> ask the launcher (`edit_op quote`) -> rule (400) -> `quote: true` returns `edit_quote` and stops -> write the plan -> daily limit (still an abuse guard) -> for a chargeable Publish: `edit_op charge` with the token (ledger `c-e-<video>-<n>`, n = `edit_seq`) -> the optimistic lock writes `edit_paid_rev`, `edit_charge`, `edit_seq` with the new revision -> start. A lock conflict or a start failure returns the credits at once; a failed render (`edit_failed_handler`, only for the PAID revision) or a render that never reported back (the editor's 45 minute stale rule) returns them once (ledger reason `failed`). If the pricing function cannot be reached the edit goes on exactly as before: free, no rule, logged (fail open).

## 6. Knobs (`plans_admin.py config set`, live in 60 s)

| Knob | Default | Meaning |
|---|---|---|
| `grace_seconds` | 10 | the window; 0 = none (v3 rules still apply to a request with `grace`) |
| `grace_hold_max_s` | 600 | a held start nobody answers becomes a free cancel after this |
| `cancel_policy` | `full` | `staged` = pay for work started (v3 rows only) |
| `cancel_stage_shares` | `{}` | `{class: [writing, voices, making]}` percents, classes `hd_1 hd_3 hd_4 4k_3 4k_4` (JSON text accepted, scaled to 100) |
| `edit_pricing_on` | false | a Publish costs credits |
| `edit_length_rule_on` | false | the total-length rule |
| `edit_scene_credits` / `edit_voice_credits` / `edit_min_credits` / `edit_cap_share` | 2 / 0.5 / 10 / 0.6 | the rates above (reference credits) |
| `edit_free_growth_pct` / `edit_max_multiple` / `edit_growth_floor_s` | 25 / 2.0 / 60 | the growth the rule allows |
| `edit_words_per_s` | 0 | reserved: 0 = the engine's own estimator |

Env on the launcher set by the stack: `GRACE_WORKFLOW` (with `-c videoUpload=1`), `RENDER_CONCURRENCY` (the stack's `renderConcurrency`, default 32).

## 7. 4K price (owner, 30 Nov 2026) and what changed with it

4K is **60 credits per started minute (x10 units; 6.0 of today's credits), FLAT for every minute**, replacing R258's 30 / 50. 1080p is unchanged (10 for minutes 1 to 3, 12 from minute 4). Code defaults: `credits_4k_multiplier` **6.0** (6 x `credits_per_output_minute` 10 = 60); `credits_4k_per_minute_long` stays 0 = "the same rate as minutes 1 to 3", so the 4K long rate is equal by construction and follows the multiplier (the QA knob set to 60 does the same); `quote_max_credits` 800 -> 1000 (a 12 minute 4K video is 720 before extras). The dark model v1 keeps x3 (`engine.format_options.MULTIPLIER_4K`) until the flip, so a plain 4K video is 2 x its v1 number under v2. `price_vectors.json` regenerated; the hand-pinned tests updated; both docs got a dated note.

| Case (x10 ledger) | Old (30 / 50) | New (60 flat) | Today's credits (old -> new) |
|---|---|---|---|
| R258 case 1: 84 photos, 1 min, 4K (ex1) | 40 | **70** | 4 -> 7 |
| R258 case 2: 84 photos + 13 clips + 3 long videos, 5 min 4K (ex2) | 232 | **342** | 24 -> 35 |
| R258 case 9: 12 min 4K, 20 photos (ex9) | 540 | **720** | 54 -> 72 |
| edge e06: 3 min 4K | 90 | **180** | 9 -> 18 |
| edge e07: 4 min 4K | 140 | **240** | 14 -> 24 |
| every other case (1080p, ex3 to ex8, ex10, e01 to e05, e08 to e18) | unchanged | unchanged | |

Margin at USD 0.0283 a new credit (Max monthly), from the lead's evidence: 5 min real-look 4K (cost 2.21) about 74 %, 5 min cartoon (3.47) 59 %, 12 min (8.33) 51 %, 1 min cartoon (1.03) about 39 % (thin: the base rate is the lever).

## 8. Receipt fields (R262 usage API)

`GET usage/receipt/{id}`: unchanged fields plus `cancel` on a stopped video: `{kind: "window"|"staged"|"full", kept, returned, of, stage: "window"|"watching"|"writing"|"voices"|"making"|"finishing", stages: [{key, credits, due}]}` in the live scale (numbers and codes only, no free text). A window cancel: charge row `status stopped`, `reason window_cancel`, one return row; a staged stop: `status stopped`, `reason cancelled`, `returned = charged - kept`, row `kept_credits`; a dropped long video: its own return row `part_dropped` and the charge row `returned` rollup (status unchanged while the video is made); an edit: charge row `c-e-<video>-<n>`, subject `edit`, category `edit`, the `edit_*` lines, and on a failed render a return row `failed`. Labels (en + es) for the edit lines, units and stages are in `common/pricing_labels.py`; reasons already there. Nothing else was missing, so the usage API gained no route.

## 9. CLIENT CONTRACT (Android, iOS, web)

All new fields are additive. **Old builds see nothing new**: no `grace` in the request means no window, no `pay_rules`, no card field, the cancel route with no body returns the whole charge, the edit route without `quote`/`price_token` is free while the knobs are off.

### 9.1 Create

```
POST /users/{id}/videos/generate   { ..., "grace": true, "price_token": "...", "client_request_id": "..." }
  grace: true   -> the window (10 s) and the v3 rules        grace: false -> the v3 rules, no window ("Don't wait next time")      absent -> exactly as today
202 { "message": "workflow started", "video_id": "...", "startDate": "...",
      "pay_rules": "v3", "phase": "grace",
      "grace": { "state": "counting", "ends_at": "2026-11-30T12:00:10Z", "seconds_left": 10, "credits": 36, "server_now": "2026-11-30T12:00:00Z", "window_s": 10, "max_hold_s": 600 } }
```
A replay with the same `client_request_id` answers 202 with the same video and the window as it is NOW (`seconds_left` smaller, `state` possibly `started`); a duplicate of the same request within two minutes WITHOUT a request id answers the first video's id only (read `grace` from the video, below). Draw the ring from `ends_at` and `server_now` (the offset between them is the same for every device); never from the phone's clock.

### 9.2 The card states (get_video while not ready, and every list item)

```
GET /users/{id}/videos/{vid}  -> 409 (not ready) body, and each item of GET /users/{id}/videos:
  "pay_rules": "v3",  "grace": { state, ends_at, seconds_left, credits, server_now, window_s, max_hold_s, hold_ends_at?, hold_left_s? },  "phase": "grace"   (only while counting or held)
```
| `grace.state` | `phase` | Card |
|---|---|---|
| `counting` | `grace` | "{credits} credits · starts in {n} s", **Cancel** (free), **Why {credits} credits?**, quiet **Start now**, checkbox **Don't wait next time** |
| `held` | `grace` | "Paused · {credits} credits", **Start**, **Cancel**; `hold_ends_at` is when a free cancel will happen by itself |
| `started` | the usual (`eta`, `making`) | the normal making card; one polite announcement "Started. About {n} min." |
| `expired` / the row is CANCELLED | | the card ends: "Not started. Nothing was charged." with Try again |
No `grace` on the row (old row, `grace: false`, knob 0): never draw a window. `eta` is absent while `phase` is `grace` and counts from the start after it. With TalkBack/VoiceOver on, call hold right after Create (the card is born paused, R258 3.4).

### 9.3 Hold, Start (the resume route, a body discriminator)

```
POST /users/{id}/videos/{vid}/resume   {"grace": "hold"}    200 { "message": "grace held", "video_id", "status", "retries", "grace": {...held...}, "phase": "grace" }
                                       {"grace": "start"}   200 { "message": "grace started", ..., "grace": {"state": "started", ...} }
  idempotent; a hold after the window ended answers state `started` ("Already started"); 400 bad_grace_action; 409 no_window (a video made without one); 409 not_making (cancelled, failed, finished); 404 another person's video
```
Opening **Why N credits?** calls hold; closing it shows the held card (Start / Cancel). The sheet's lines come from the quote's `credits_lines` (R262), no new call.

### 9.4 The cancel sheet

```
1  POST /users/{id}/videos/{vid}/cancel   {"preview": true}      -> 200 (nothing changes)
   { "video_id", "returns_credits": 15, "keeps_credits": 21, "of_credits": 36, "stage": "writing", "window": false, "staged": true,
     "about_left_s": 240, "minutes": 4, "almost": false,
     "line": "About 4 min from done. Stopping now returns 15 of 36 credits.",
     "token": "t1....", "stages": [ {"key":"watching","credits":6,"due":6,"started":true}, {"key":"writing","credits":15,"due":15,"started":true}, {"key":"voices","credits":4.5,"due":0,"started":false}, {"key":"making","credits":10.5,"due":0,"started":false} ] }
2  POST .../cancel   {"token": "<the token>"}                    -> 200 { "message": "cancelled", "video_id", "status": "CANCELLED", "retries", "refunded": 15, "kept": 21 }
   inside the window or a hold: no token, 200 { ..., "refunded": 36, "window": true }
3  409 { "code": "cancel_changed", "message": "...", "video_id", "status", "retries", "preview": { ...the new preview, with a new token... } }
   -> update the sheet to `preview.line` / `returns_credits` and let the person decide again; send the new token if they still stop.
```
Rules: ask for the preview every time the sheet opens (the number only falls; a token is for the number it was made with). `staged` false (a `full` policy or an old row): `returns_credits` equals `of_credits` and no token is required; send none. A cancel without a token on a staged row answers 409 `cancel_changed` with the preview (never a surprise charge). Buttons: **Keep making** (primary), **Stop and get {returns} back** / **Stop anyway** when it returns nothing / **Cancel, nothing charged** in the window (`cancel.sheet.*` keys). `kept` is in the answer only when above 0. A video failing on our side is refunded in full whatever the sheet said.

### 9.5 The editor: counters, quote, Publish

```
GET  .../videos/{vid}/plan    adds  beats[].words  (the counter "n of limits.max_words")
                              and   limits.seconds { now, allowed, plan_max, original, published, rule_on, pricing_on, by: "plan"|"growth" }   (absent when the stack cannot answer: draw nothing)
POST .../videos/{vid}/edits   { "base_rev": 2, "ops": [...], "mode": "final", "quote": true }        dry run: nothing written, nothing started, no daily-limit use
  200 { "rev": 2, "mode": "final", "edit_quote": { "credits": 10, "lines": [ {key:"edit_scenes", quantity:2, unit:"scene", per:1, rate:2.0, credits:4.0}, {key:"edit_minimum", ...credits:6.0} ],
        "rounding": 0, "total": 10, "token": "t1....", "chargeable": true, "limits": {...}, "credit_scale": 10, "pricing_on": true } }
        chargeable false / credits 0 / token null: nothing is made again (title, chapters, reorder, delete, sounds, music) or edit pricing is off: Publish shows no price
POST .../edits   { "base_rev": 2, "ops": [...], "mode": "final", "price_token": "<token>" }           Publish
  202 { "rev": 3, "mode": "final", "message": "render started", "charged": 10 }
  400 { "code": "edit_too_long", "message": "...", "limits": {...}, "rev": 2 }       the rule: say the message (en/es from X-Locale), show limits.allowed_s
  402 { "code": "insufficient_credits", "balance", "needed", "message", "rev" }
  409 { "code": "edit_quote_required" | "price_changed", "message", "credits", "edit_quote": {...new quote with a new token...}, "rev", "quoted"? }    show the new number; the person confirms again
  mode "preview" is ALWAYS free and takes no token. A failed Publish returns its credits by itself (the receipt shows the return).
```
Call the dry run on every change the person pauses on, and always before Publish (it is read-only). Line labels: `credits.line.edit_scenes | edit_voices | edit_length | edit_minimum`, units `credits.unit.scene | second`, from `capabilities.pricing.list.labels` (en, es).

### 9.6 Copy served by the server

`capabilities.pricing.grace` = `{enabled, seconds, hold_max_s, request_field: "grace", actions: {route, hold, start}, staged_cancel, cancel_preview: {route, body}, edit: {pricing_on, length_rule_on, quote_field, token_field}, copy: {en: {...}, es: {...}}}`. `copy` holds the keys of R258 section 5.1 with their `{placeholders}` (`{credits}`, `{seconds}`, `{returns}`, `{n}`): `grace.title/sub/cancel/now/why/pref`, `grace.hold.title/sub/start/cancel/expired/retry`, `grace.started`, `grace.already`, `cancel.sheet.title/keep/stop/stop_none/stop_free`, `receipt.window`, `receipt.stopped`, `settings.grace.row/sub`. The cancel `line` and the edit `message`s come filled from the server in the person's language. "Don't wait next time" stays on the device (R258 3.5): the app sends `grace: false`.

## 10. Tests (all moto or pure, no model, no AWS)

New: `test_grace_r264.py` 23 (window timing and replay, knob 0, old apps untouched, hold/start/expiry, free cancel with ledger rows, unlimited accounts, cards, eta, capabilities, workflow states), `test_stage_cancel_r264.py` 29 (shares and classes, every stage and chunk of the design example, token and 409, wrong/other tokens, v3 vs not, failures unchanged, dropped long video, receipt and ledger), `test_chunk_stamp_r264.py` 2, `test_edit_pricing_r264.py` 35 (worked examples, facts, free edits, look change and cap, length rule in two languages, quote, token, charge, 402, give-back on start failure, busy, failed render, stale render, baseline never paid twice, counters, fail-open, launcher ops), `test_grace_cdk_r264.py` 5 (real synth: states, env, IAM, +0 resources, models). Touched: `test_price_lines_r262.py` and `test_pricing_r248.py` (the 4K numbers), `test_quote_api.py` (late-cancel tests replaced by "retired knobs still parse", pricing block gains `grace`), `test_i18n.py` (new key prefixes). Evidence: `test-evidence/` (labels `r264-*`).

## 11. What to deploy, how to flip, risks

**Deploy**: the main backend stack from this branch (launcher, the editor functions, `get_video`, `list_videos`, wallet and capabilities functions, the engine layer, the workflow definition). Nothing else: no migration, no knob, no table. The lv, vidup and media stacks bundle `common` and pick the code up at their next deploy (nothing in them needs it). **After the deploy** (still dark): `GET capabilities` has `pricing.grace`; a Create without `grace` is byte-for-byte as before; the workflow has the extra states but nothing enters them.

**Flip order** (QA first, prod after; every step is a knob, rollback = set it back; each live in 60 s), together with the other R248 / R262 flips:
1. `ledger_on true` (R262 step 2; history made at scale 1 stays readable), then `usage_api_on true` when a client reads it.
2. The x10 migration and `pricing_model v2` with the tier knobs (`credits_per_output_minute_long 12`; the 4K default of 60 flat needs nothing) per R248 section 5, after the quote-reading apps ship. The 4K lines of the price list (`capabilities.pricing.list.rates.video_4k`) then say 60; **app texts must never state a 4K multiple** ("4K = 3x" in the stores, terms, wallet, Create notes and `capabilities.resolutions[].note` are stale the moment v2 is on: read `rates` from the price list or the quote's `lines`).
3. Ship the apps that send `grace` and draw the card, the Why sheet, the cancel sheet and the editor quote (A1/A2). They work against this server today with the knobs off: the window works with the defaults (a request with `grace: true` gets 10 s as soon as the stack is deployed), the cancel sheet shows "returns all" until step 4.
4. `cancel_policy staged` (only after step 2, so the credits are the priced ones, and only with the apps that handle 409 `cancel_changed`). Rows made before stay full-refund.
5. `edit_length_rule_on true` and `edit_pricing_on true` only after the editors that send `quote` / `price_token` ship (web editor, Android, iOS): **while pricing is on, an old editor cannot Publish a chargeable edit** (it gets 409 `edit_quote_required`; free edits still work). Turn the length rule on first (it needs no client change: a refusal is a 400 with a message).
6. A note for Terms (not legal advice, the R204 review is pending): the 10 second window and the stop rule must be in the Terms text before any paying customer.
QA verification (at most 2 real videos, under USD 0.50, per R258): one plain 1 minute video cancelled inside the window (cost about 0), one cancelled during the voices stage (about 0.10); everything else is covered by the unit tests. Nothing was run live here.

**Risks**: (1) Not verified without a deploy: the real Step Functions Choice/Wait with `seconds_path` and the launcher's invoke from the workflow (same pattern as the prepare steps), the editor's cross-function invoke and IAM, real DynamoDB behaviour of the nested `grace.state` conditional updates (moto covers them). (2) The render stamp `making_rs` is written by every non-draft chunk (one small conditional write each, 3 to 40 a video); if a chunk's write fails the count falls back to finished + concurrency (documented, tested). (3) With up to 32 chunks all chunks start at once, so the per-chunk steps of the cancel sheet only show on long videos (section 4). (4) QA has no separate render cost for edits: the 4K scene rate (12) is thin at Max monthly for a 4K cartoon scene (about 40 % worst case, one scene per chunk) and good at Pro (63 %): the first rates review should calibrate it (`edit_scene_credits`). (5) An unreachable pricing function means a free edit (fail open, logged `EDIT_OP_CALL_FAILED`): add a metric filter if it matters. (6) A `counting` row on a stack whose workflow lacks the states is prevented by `GRACE_WORKFLOW`; a row that is `counting` past its end reads as `started` everywhere and the first cancel, hold or poll of the workflow writes it. (7) A window opened with `grace` is stamped even for rows the person then edits in Create and sends again: that is a new Create with its own flag. (8) "Try again" clears the window and the stage stamps but keeps `pay_rules` and `price_parts` of the row: a retry of a v3 row stays under the v3 rules with the original split (the retry charges what the row paid under v2). (9) A hold polls every 5 s for at most 10 minutes: USD 0.006. (10) Refund of a paid edit after the 45 minute stale rule happens when the editor is next opened (or on the failure event), not by a timer.
