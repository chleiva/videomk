# Credit calculator, committed price, grace window and staged cancel (R258, design only, 30 Nov 2026)

**Status: DESIGN DONE, NOT BUILT.** Document and mockups only: no app code, no backend code, no deploy, no paid call (USD 0.00). QA read-only: one scan of the videos table (numeric cost fields, aggregates printed, nothing personal). Built on R248 (`common/pricing.py`, `/videos/quote`, price token, v1/v2, `credit_scale`), R244 (`docs/CREDITS_VS_COST_AUDIT_2026-11-30.md`), R242/R249/R253 (Create, quote and progress in the clients). Labels: **M** measured (QA rows, today's runs), **E** estimate, **R** read in code.

**Owner (30 Nov 2026, verbatim):** "we are allowing cancelling videos in progress, and that's fine, but we need to keep tracking of the cost. If the user decides to cancel the video the very last second or the very last minute, we should tell them, hey, cancel at this point will cost you X credits, and it's only 2 minutes to get it done... I don't want cancellation to be a massive cost." / "we should always have a precise way to calculate the number of credits that a piece of work is going to take... when the customer clicks Start Work... this is going to cost, I don't know, 6 credits. If you don't like the idea, you can cancel it in the next 10 seconds... a delay of those 10 seconds of not starting any major prompt... Make a flexible calculator that we might need to change, but super transparent with the user. If the user wants to know why 6 credits, we need to tell them exactly the calculations... Simple, minimum. I don't want to break the code." / On the window: "if a person goes to check the details, the breakdown of the calculation, that should pause the video, and there should be a RESUME button. The resume button should trigger again 10 seconds to cancel, or you will be charged... Maybe there is a toggle: just go for it next time."

## 0. Recommendation for the owner (one paragraph)

Keep your idea, with two simplifications. After Create the card says "36 credits · starts in 10 s" with **Cancel** (free) and **Why 36 credits?**, plus a quiet **Start now**. Opening "Why" **pauses** the start on our server (not just on the phone); closing it shows the card **Paused** with **Start** and **Cancel**. I recommend an explicit **Start** instead of a second 10-second countdown: it has no accidental charges, no time pressure (WCAG 2.2.1), one tap more only for people who already stopped to read, and it still gives the same "you can cancel before you pay" guarantee. A pause that nobody answers for 10 minutes ends as a **free cancel** ("Not started. Nothing was charged."), because silence during a pause is never a yes. A small checkbox "Don't wait next time" (and a Settings row) turns the 10 seconds off; the price stays on Create and on the card either way. Leaving the app in the 10 seconds means it starts (the card says so). The price is ONE public formula of four lines (video minutes with a 4K rate, minutes of long videos we watch, attachments beyond 20), every rate a live knob, the same function behind the quote, the "Why" sheet, the receipt and the website calculator. After the window, a cancel returns the credits of **work not yet started** ("About 2 min from done. Stopping now returns 1 of 36 credits."); our failures are never charged.

## 1. THE PRICE LIST (the public formula)

> **UPDATE 30 Nov 2026 (owner, after seeing that rendering is 72 % of a 4K video's cost: "we need to charge more for 4K videos... let's adjust that"; R264).** The 4K rate is now **60 credits per started minute (x10 units; 6.0 of today's credits), FLAT for every minute**, replacing 30 / 50 everywhere below (rates table, section 1.1, worked cases 1, 2 and 9). 1080p is unchanged (10 for minutes 1 to 3, 12 from minute 4). Knobs: `credits_4k_multiplier` default **6** (x `credits_per_output_minute` 10 = 60), `credits_4k_per_minute_long` stays 0 = the same rate (set it only to make minutes 4 and up differ). The dark model v1 keeps x3 (`engine.format_options.MULTIPLIER_4K`) until the flip. Margin evidence (lead): 5-min real-look 4K cost USD 2.21, 5-min cartoon 3.47, 1-min cartoon 1.03, 12-min 8.33; at 60 a minute and USD 0.0283 per new credit (Max monthly) about 74 %, 59 %, 39 %, 51 %. `quote_max_credits` 800 -> 1000 (a 12-min 4K video is 720 before extras). Changed worked cases (x10): case 1 40 -> **70**, case 2 232 -> **342**, case 9 540 -> **720**; the rest are unchanged. App texts must never state a 4K multiple: they read the price list. The margin columns of cases 1, 2 and 9 and of table 1.1 (rows 2a, 2b) still show the pre-change margins at the old rates; the new margins are the ones above.


Unit = **credit of the x10 ledger** (R248 `credit_scale` 10). "Today's units" = the same number in today's credits (divide by 10). A person can compute it offline from this table.

| # | Line item | What is counted | Rate (x10 credits) | Today's units | Knobs (live, `plans_admin.py config set`) |
|---|---|---|---|---|---|
| 1 | **Video, 1080p** | each started minute of the finished video: minutes 1 to 3 / minutes 4 to 12 | **10 / 12** | 1.0 / 1.2 | `credits_per_output_minute` (exists), `credits_per_output_minute_long` (new) |
| 2 | **Video, 4K** | same, instead of line 1 | ~~30 / 50~~ **60 / 60 (flat, 30 Nov)** | ~~3.0 / 5.0~~ **6.0** | `credits_4k_multiplier` (6 since 30 Nov), `credits_4k_per_minute_long` (0 = same) |
| 3 | **Long videos we watch** | each started minute of every attached video longer than 20 s; at least 3 per video; at most 240 min per video | **1** per minute | 0.1 | `source_minute_credits`, `source_min_credits`, `source_max_minutes` (exist) |
| 4 | **Photos and short videos** | photos and videos together (every attached item counts, long videos too); the first 20 are free; then 1 credit per started block of 7 | **1 per 7** | 0.1 per 7 | `attachments_free`, `attachments_per_credit` (exist) |

Rules: all lines are added, then **rounded up once** to a whole credit (never per line). Minimum: 1 started minute (10). Maximum video 12 minutes (`quote_max_credits` rises from 600 to 800 so a 12 min 4K video can be quoted: 720 after 30 Nov (was 540) + extras; now 1000). **Free:** the first 20 attachments, browsing and searching My media, editing a finished video (60 a day), sharing, the price check, Try again after our failure, any part of a plan not started when you cancel. **Not a line item:** web research (about 0.17 USD in roughly 1 video of 5, M) and looks: averaged inside lines 1 and 2; they are not a choice the person makes. If research ever becomes an Option, it becomes a fifth line.

What changes against R248 as built: lines 3 and 4 are exactly R248; line 1 and 2 gain a second rate for minutes 4 and up. With the two new knobs set equal to the first rates (10 and 30) the function returns R248's numbers to the credit, so it ships dark.

### 1.1 Where the rates come from (measured cost, target margin)

Cost per unit, M unless marked: 1080p minute **0.17** USD (minutes 1 to 3; 41 videos up to 1 min 0.159, 8 videos 1 to 3 min 0.157 per min) and **0.22** (minutes 4 to 12; 5 videos over 3 min 0.195 per min mean, a 12 min video 0.234); 4K minute **0.35** (1 to 3 min; 0.333 and 0.363 per min) and **0.85** E (minutes 4 to 12: fitted to the 5 min 4K cartoon of today, 0.53 + render 2.38 = 2.91 before finalize, to the 7.4 min mean of 3 4K videos at 5.10, and to a 12 min 4K video at 8.33); long-video minute 0.0085 plus 0.03 per video; attachment 0.00114 (R248 constants). Revenue per credit N = **0.0425** Pro, **0.0283** Max monthly (planning reference), **0.0236** Max yearly (x10 credit, after the 15 % store fee). Rate for target margin m = cost / ((1 - m) x N).

| Line | Cost unit USD | Rate for 60 / 70 / 80 % at Max monthly | Same at Pro | **Launch rate** | Margin at launch rate: Pro / Max monthly / Max yearly |
|---|---|---|---|---|---|
| 1a Video 1080p min 1-3 | 0.17 | 15.0 / 20.0 / 30.0 | 10.0 / 13.3 / 20.0 | **10** | 60 / 40 / 28 % |
| 1b Video 1080p min 4-12 | 0.22 | 19.4 / 25.9 / 38.9 | 12.9 / 17.3 / 25.9 | **12** | 57 / 35 / 22 % |
| 2a 4K min 1-3 | 0.35 | 30.9 / 41.2 / 61.8 | 20.6 / 27.5 / 41.2 | ~~30~~ **60** (30 Nov) | 73 / 59 / 51 % |
| 2b 4K min 4-12 | 0.85 | 75 / 100 / 150 | 50 / 67 / 100 | ~~50~~ **60** (30 Nov) | 60 / 40 / 28 % |
| 3 Long video minute | 0.0085 | 0.75 / 1.0 / 1.5 | 0.5 / 0.67 / 1.0 | **1.0** | 80 / 70 / 64 % |
| 4 Attachment (block of 7 = 1 credit) | 0.00114 | 1 per 10 / 7 / 5 | 1 per 14 / 10 / 7 | **1 per 7** | 81 / 72 / 66 % |

Reading: the launch rates are set so the **target 60 % holds at the Pro price** (the plan most people buy). The cheaper-credit plans (Max) earn 35 to 40 % on the same video; the plan economics assume about 60 % of credits are used (R244 section 1.3). To hold 60 % at Max monthly everywhere, rates 1a/1b/2b rise by half (the first column): that is **question 3**, not decided here. Today's flat 4K x3 (R248) is 14 % at Max monthly on a 12 min video: the tiers fix exactly that and nothing else.

### 1.2 Worked examples (cost model: the table above; margin at Pro / Max monthly)

| # | Case | Line 1 or 2 | Line 3 | Line 4 | **Credits (x10)** | Today's units | R248 as built | Our cost USD | Margin Pro / Max m. | Max yearly |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | **84 photos, 1 min, 4K** | ~~30~~ 60 | 0 | 64 over 20 = 10 | ~~40~~ **70** | 7.0 | 40 | 0.45 | 74 / 61 % | 53 % |
| 2 | **84 photos + 13 clips (15 s) + 3 long videos (10 min each, assumed), 5 min 4K cartoon** | ~~3x30 + 2x50 = 190~~ 5x60 = 300 | 3 x 10 = 30 | 100 items, 80 over = 12 | ~~232~~ **342** | 34.2 | 192 | 3.46 (M 2.91 so far + sources + analysis) | 65 / 47 % | 37 % |
| 3 | 22 short videos + 75 photos, 30 s | 10 | 0 | 97, 77 over = 11 | **21** | 2.1 | 21 | 0.28 | 69 / 53 % | 43 % |
| 4 | One 16 min video + 40 photos, 2 min | 20 | 16 | 41, 21 over = 3 | **39** | 3.9 | 39 | 0.55 | 67 / 50 % | 40 % |
| 5 | Three 40 min videos, 5 min | 30 + 24 = 54 | 120 | 3 (free) | **174** | 17.4 | 170 | 2.06 | 72 / 58 % | 50 % |
| 6 | Plain 1 min, text only | 10 | 0 | 0 | **10** | 1.0 | 10 | 0.16 (M) | 62 / 43 % | 32 % |
| 7 | 2 hour talk, 5 min summary | 54 | 120 | 1 (free) | **174** | 17.4 | 170 | 2.00 | 73 / 59 % | 51 % |
| 8 | 500 attachments (400 photos + 100 clips of 15 s), 10 min | 30 + 7x12 = 114 | 0 | 480 over = 69 | **183** | 18.3 | 169 | 2.62 | 66 / 49 % | 39 % |
| 9 | 12 min 4K, 20 photos (flag) | ~~90 + 9x50 = 540~~ 12x60 = 720 | 0 | 0 | ~~540~~ **720** | 72.0 | **360** | 8.72 | 62 / 43 % | 32 % |
| 10 | 12 min 1080p, 20 photos (flag) | 30 + 9x12 = 138 | 0 | 0 | **138** | 13.8 | 120 | 2.51 | 57 / 36 % | 23 % |

**Where the formula still loses or is thin, and the knob:** (a) R248 as built prices case 9 at 360 credits for a 8.72 USD cost: **14 % at Max monthly, a loss at Max yearly and at p90**; the 50 for minutes 4+ of 4K fixes it (knob `credits_4k_per_minute_long`). (b) Case 10 and every video over 3 minutes: 26 % in R248, 36 % with the 12 tier (knob `credits_per_output_minute_long`). (c) The plain 1 minute video is 43 % at Max monthly and 14 % at p90 cost (0.243): the base rate is **question 3**; nothing else in the formula is thin. (d) Cases 2 and 5 are whole plan months (23 and 17 Pro-credits of 30): the price is honest, the Create sheet says it before the person starts. (e) Case 2's cost of the three long videos and of the cut moments is E: `c_digest`, `c_cut`, `c_lv` are not on the row yet (section 6) so the first live runs calibrate lines 3 and 4. (f) Free plan and first video: pure cost by design (R244 gap 6), outside the formula.

## 2. THE COMMITTED PRICE

| Step | What happens |
|---|---|
| Quote | `POST /videos/quote` (R248, free): `credits`, `lines` (new, section 5), `price_token` (signed, 10 min). The number is on Create and on the card. |
| Change before Start | A photo added, another length: the app re-quotes; Create with an old token that would cost more answers 409 `price_changed` and shows the new number (R248, built). Nothing is charged until accept. |
| Accept (the Create tap reaches the server) | The credits are **set aside** (`wallet.charge`, exact buckets stored in the row, once: R257 `client_request_id` replay returns the same row and the same window, never a second charge). From here the price is **fixed**: nothing can raise it. |
| Start | After the 10 s window (section 3). Knobs changed meanwhile do not touch the row (it stores `quote.lines` and the rates it used). |
| Less used than quoted | **Simplest honest option, recommended:** the charge is the quote; the only adjustment is **a part we could not deliver is returned**: when a long video is dropped (unreadable, refused, digest failed) the credits of **that video's line 3** come back, once, as `returned_parts`. Items under line 4 are never itemised (a block of 7 is below one credit each). Never a refund for "the video turned out shorter": the length the person chose is the length they get. |
| Worth the complexity? | Yes, for line 3 only: the Create copy already promises "credits for it returned" (CREATE_EXPERIENCE 3.15), a source is worth 3 to 120 credits, and the code is a refund by part on a flag the row already has (`refund_video` generalised to `refund_part`). The alternative (no partial refunds) is simpler but makes that sentence false. |
| Fails on our side | Full refund, as today (`refund_video`, once, `refunded` flag). Never charged. |
| Try again / Continue | Try again after a failure: a new attempt, a new quote and charge (the failed one was refunded, so never twice). Continue (`/resume` of a failed video): same row, **no new charge** (R-resume today). After a cancel with credits kept, Try again is a new video at a new quote; digests already made are cached and quote near 0 on line 3 (R251: "a cached digest costs about 0"), so the person does not pay twice for watching the same video. |

## 3. THE GRACE WINDOW

### 3.1 Rules

| Item | Rule |
|---|---|
| Length | `grace_s`, default **10**, knob; 0 = off. |
| Starts | when the row **could start**: at accept, i.e. after the uploads (today the app sends Create when its uploads are ready; with the deferred flow of R192 WP4, when `files_complete` arrives). Stored once as `grace.until` (epoch) by a conditional write, so a replay with the same `client_request_id` (R257) or a second phone sees the **remaining** seconds, never a restart. |
| Free steps (may run in the window) | auth, plan gate, credit check and reservation, the request safety check (one cheap model call, below 0.001 USD, kept before the charge so a refused prompt never charges), S3 existence checks and the per-video photo copies (R255), reading library records, **uploads still running on the phone**, digest cache lookups. |
| Paid steps (nothing starts before the window ends) | everything that calls a paid model or service or bills compute: long-video understanding (Transcribe, Bedrock: `understand_*`), clip analysis (`prepare_media`), the plan (script, research, intake), speech, stock and image generation, the cut, the render and finalize. The machine's first paid state sits behind the window. |
| Account kinds | window skipped when **nothing is reserved** (unlimited and staff accounts; credits 0), for the **first free video** (nothing to decide: the card shows "Your first video is on us"), and when the request says `grace: false`. |
| Leaving the app | The window runs on the server: leave and it **starts** (the card says "If you leave the app, it starts"). |
| Old builds, web | Only requests with `grace: true` get a window; released apps never send it, so for them nothing changes (no hidden 10 s delay, no card they could not show). The rule that applies is the one the person was shown: the row is stamped `pay_rules: "v3"` only when `grace` was sent, and staged cancel (section 4) applies to those rows only. |

### 3.2 State machine (no new AWS resource)

Server states on the row, `grace.state`: `counting` -> `started` | `held` -> (`started` | `cancelled` | `expired`).

```
accept ──> counting (until = now+10)
              │  Why? (hold)            │ Start now / window ends / person leaves     │ Cancel
              v                         v                                              v
            held (max_hold_until=now+10 min) ───Start──> started ──> [paid steps]   cancelled (full refund, nothing started)
              │  Cancel ──> cancelled                    │ Cancel after Start: section 4
              │  no answer for 10 min ──> expired (= cancelled, free, "Not started. Nothing was charged.", Try again)
```

Workflow: states are added to the **existing** generate machine (`engine_v2.py`), the same Wait/Check pattern as `V2PrepareWait`, which adds states, not CloudFormation resources (the main stack is at 472 of 500): `V2Graced?` (Choice: `$.grace_s` present and above 0, else straight to today's entry, so a released app's run has no extra state and no delay) -> `V2GraceCheck` (the launcher function with a `grace_step` discriminator, like `understand_step`) -> `V2GraceWait` (`seconds_path $.grace.wait_s`, 2 s while counting, 5 s while held) -> `V2GraceCheck` ... -> entry. The check reads the row: `started` -> done; `counting` past `until` -> writes `started` and is done; `held` -> waits; `expired` is written by the check at `max_hold_until` and calls the same cancel code as the cancel route (full refund). **Cost:** about 10 transitions per 10 s window and 2 per 5 s of hold, below USD 0.0003 per video, USD 0.006 for a full 10 minute hold (SFN standard, 0.025 per 1000). Resume of a failed video skips the window (it already ran once).

### 3.3 API (no new route: the `resume` route gets a discriminator, the R186 precedent)

| Call | Body | Answer | Notes |
|---|---|---|---|
| Create (`/videos/generate`) | `grace: true | false` (new apps), `price_token` | 202 with `grace {state, until, server_now, max_hold_s}` | `server_now` lets every device draw the same countdown. |
| Hold | `POST .../videos/{id}/resume` `{"grace": "hold"}` | 200 `grace {state: "held", max_hold_until}` | idempotent; already `started`: 200 with state `started` (the sheet then reads "Already started"). |
| Start | same route `{"grace": "start"}` | 200 `grace {state: "started"}` | used by **Start now** and by **Start** after a hold. Starts at the next check, at most 2 s. Never charges: the credits were set aside at accept. |
| Cancel | existing `POST .../cancel` | 200 `refunded: N` | in `counting` or `held` nothing has started, so the refund is the whole charge. |
| Preference | the request field `grace: false` | | stored on the device (section 3.5). |

**Hold maximum: 10 minutes (knob `grace_hold_max_s` 600), then a free cancel, not a start.** A held video keeps credits set aside and files waiting; auto-start would charge a person who only opened the details and walked away; auto-cancel costs nothing, the pending card says what happened, and Try again re-quotes. The 10 seconds themselves are different: the person tapped Create, saw the price on the button and on the card, and is told that leaving starts it; that is the consent the owner described.

### 3.4 After the details: explicit Start or a second 10 seconds? (compared, recommendation: explicit **Start**)

| | Second 10 s countdown (the owner's wording) | **Explicit Start button** (recommended) |
|---|---|---|
| Taps for "I read it, go" | 0, but must wait 10 s | **1**, immediate |
| Taps for "I changed my mind" | 1 (Cancel) inside 10 s | 1 (Cancel), no deadline |
| Accidental charge | yes: close the sheet, put the phone down, it starts | **none** while paused; only an explicit tap starts it |
| Anxiety, slow readers | a clock runs again right after reading | none (a pause has no time pressure) |
| Screen reader / switch access | a timed action that can be missed; WCAG 2.2.1 Timing Adjustable needs a way to turn off, adjust or extend | no timing at all after the pause |
| States and strings | counting twice (loop) | the same two states, one more string ("Start") |
| Same protection as the owner asked | yes | yes, and stronger: nothing is charged by the clock after a pause |

The first 10 s window stays a clock (it is the "just go for it" path). The assistive rule: with **TalkBack or VoiceOver on, the card is born paused**, which is the 2.2.1 "extend" in its simplest form (no timer, Start and Cancel read out); no second code path on the server, the app just calls Hold at once.

### 3.5 Preference ("just go for it")

One checkbox on the counting card, **Don't wait next time**, and one row in Settings, **Start my videos right away** (a switch, off by default). Stored on the device (like the app's other conveniences) and sent as `grace: false` with Create; the price still shows on Create and on the card (as a brief "36 credits · starting" line that does not wait). Not stored on the account in v1 (no new server field, no migration); a later slice can sync it (question 5). Web: the same switch in its settings, in the browser's storage.

### 3.6 Screen reader and countdown

The card is one container with the label "36 credits. Starts in 10 seconds. Cancel is free." announced **once** when it appears; the countdown text is **not** a live region (no per-second announcements); the ring is decorative (`aria-hidden`). Focus lands on the card's first action (Cancel). When it starts, one polite announcement ("Started. About 4 minutes."). The Why sheet is a normal modal sheet, closes with back/escape, returns focus to Why. Reduce motion: the ring becomes a static bar and the number still changes.

## 4. CANCEL AFTER THE WINDOW

### 4.1 The rule: pay for work started (recommended)

Credits are committed at accept. Each part of them belongs to a **stage**; a stage is due when it **starts** (paid calls fire at the start of a stage and run to the end even after a cancel: an in-flight model call or render chunk cannot be called back), and the render is cut into its **chunks**, each due when it starts. A cancel returns the credits of everything not started, rounded so the person never loses a fraction (`due = ceil(sum)`).

| Stage (what the person reads) | Machine step | Credits | Due when |
|---|---|---|---|
| Watching your videos and photos | understand, prepare_media | lines 3 and 4 (exact parts of the quote) | the stage starts |
| Writing your story | plan (script, research, intake) | share of line 1/2 | it starts |
| Voices and pictures | beats map | share of line 1/2 | it starts |
| Putting it together | render chunks, finalize | share of line 1/2 | **each chunk, when it starts** |

Shares of the video part (lines 1 and 2), from measured cost (M; script includes research and intake; voices include stock; knob `cancel_stage_shares`):

| Video | Writing | Voices and pictures | Putting it together | Measured (script+research / speech+stock / render) |
|---|---|---|---|---|
| 1080p, up to 1 min | 60 | 15 | 25 | 63 / 12 / 23 (n 41) |
| 1080p, 2 to 3 min | 50 | 15 | 35 | 48 / 17 / 32 (n 8) |
| 1080p, 4 min and up | 35 | 15 | 50 | 37 / 16 / 46 (n 5) |
| 4K, up to 3 min | 35 | 5 | 60 | 29 to 38 / 7 / 52 to 64 (n 6) |
| 4K, 4 min and up | 10 | 5 | 85 | 12 / 5 / 83 (n 3) |

Example (the mock video: 3 min 1080p + 60 photos = 36 credits: Watching 6, then 30 split 15 / 4.5 / 10.5 over 6 render chunks): cancel while writing returns **15 of 36**; while voices are made 10; with render chunk 1 started 8; with chunk 5 of 6 started **1 of 36**; at chunk 6 0. Each stage is cheap to describe and the number only ever falls.

| Rule compared | Tracks cost | One sentence for a person | Gameable / surprising | Build | Verdict |
|---|---|---|---|---|---|
| **Work started** (stages, render by chunk) | yes: paid calls fire at stage start | "You pay for work we've started." | no: cannot cancel for a refund after spending | M: stage start stamps + chunk counters | **recommended** |
| Proportional to progress | no: progress is an estimate; the plan is 60 % of a short video's cost but 10 s of its time | "You pay for how far it got" | the bar says 60 %, the return says 10 %; or the reverse | M plus an honest progress model | no |
| R248 `late_cancel_*` (3 free late cancels a day, then keep 50 %) | no: a counter, not a cost | a rule about days | first three late cancels of a 4K video cost us up to 8 USD each, then half is arbitrary | built, OFF | retire (leave off, delete later) |
| Full refund (today) | no | "Your credits come back" | cancel at the last second: we keep 0 of 8.72 USD | built | the failure to fix |

**Not charged, never:** a failure on our side (full refund as today, once); a cancel inside the grace window; a stage that did not start; a dropped long video's line 3; a retry or continue does not charge again (section 2).

### 4.2 The cancel sheet (the owner's "cancel now costs X, only 2 minutes")

The server returns `cancel_preview {returns, of, eta_s}` on `GET /videos/{id}` (computed from the same stage log, so apps never compute). The sheet says exactly what stopping returns and how close it is; the primary button is **Keep making**. After Start nothing more is ever charged to finish, so "1 credit more" does not exist; the honest comparison is "stop and get 1 back" against "finish for 0 more". The cancel request sends `returns_shown`; if a stage started meanwhile the server answers 409 `cancel_changed {returns}` and the sheet updates (the same pattern as `price_changed`).

| When | Copy EN | Copy ES |
|---|---|---|
| Early | **Stop this video?** About 4 min from done. Stopping now returns 15 of 36 credits. [Keep making] [Stop and get 15 back] | **¿Detener este video?** Faltan unos 4 min. Detenerlo ahora devuelve 15 de 36 créditos. [Seguir] [Detener y recuperar 15] |
| Late | **Stop this video?** About 2 min from done. Stopping now returns 1 of 36 credits. [Keep making] [Stop and get 1 back] | **¿Detener este video?** Faltan unos 2 min. Detenerlo ahora devuelve 1 de 36 créditos. [Seguir] [Detener y recuperar 1] |
| Nothing left | About 1 min from done. Stopping now returns nothing. [Keep making] [Stop anyway] | Falta cerca de 1 min. Detenerlo ahora no devuelve nada. [Seguir] [Detener igual] |

Wallet and receipt then say "Stopped · 15 returned, 21 used". **Recommendation: ONE rule, work started; retire R248's late-cancel knobs** (question 1).

## 5. TRANSPARENCY

| Piece | What it is |
|---|---|
| **Why 36 credits?** | A sheet from the card (it also pauses the start) and from the Create button's detail: lines x rates, the rounding, the total, a link "How credits are priced" to the public price list. Mockup 03. |
| Receipt | On the finished video (overflow: "Receipt") and as the wallet history line: lines, what was charged, what came back and why. Mockup 07. |
| Wallet history | One line per video: "Video · 36" with the breakdown on tap; "Stopped · 21 used, 15 returned"; "Not started · 0"; a window cancel collapses the charge and refund into one "Cancelled before starting". |
| Public price list and calculator | One page on the website (also opened in the app): the 4-line table, the rules, a calculator with the same inputs. Mockup 08. |
| One source of truth | `pricing.price()` returns `lines`; `pricing.price_list()` returns the rates. Both are served by: the quote (`lines`), `capabilities.pricing.rates` (apps), and a **published `pricing.json`** that `plans_admin.py config set` rewrites when a pricing knob changes (the website calculator reads it; no new route, no new resource). A **golden vectors file** (`price_vectors.json`, 40 cases generated from the Python function) is checked by the Python, TypeScript, Kotlin and Swift tests so no client can disagree with the server. |

`lines` shape (server): `[{key: "video"|"video_4k"|"sources"|"items", units, unit, rate, credits}]`, `rounding`, `total`, `rates_version`. Apps map keys to words (no server prose to translate).

### 5.1 Copy (English / Spanish, the minimum set)

| Key | EN | ES |
|---|---|---|
| grace.title | 36 credits · starts in 10 s | 36 créditos · empieza en 10 s |
| grace.sub | Cancel is free until then. If you leave the app, it starts. | Cancelar es gratis hasta entonces. Si sales de la app, empieza. |
| grace.cancel / grace.now | Cancel / Start now | Cancelar / Empezar ya |
| grace.why | Why 36 credits? | ¿Por qué 36 créditos? |
| grace.pref | Don't wait next time | No esperar la próxima vez |
| hold.title | Paused · 36 credits | En pausa · 36 créditos |
| hold.sub | Nothing starts until you say so. Your credits are already set aside; starting doesn't charge again. | No empieza hasta que lo digas. Tus créditos ya están reservados; empezar no cobra otra vez. |
| hold.start / hold.cancel | Start / Cancel | Empezar / Cancelar |
| hold.expired | Not started. Nothing was charged. [Try again] | No empezó. No se cobró nada. [Reintentar] |
| why.title | Why 36 credits? | ¿Por qué 36 créditos? |
| why.video | Video, 3 min · 10 a minute · 30 | Video, 3 min · 10 por minuto · 30 |
| why.items | Photos, 60 (first 20 free) · 1 per 7 · 6 | Fotos, 60 (las 20 primeras gratis) · 1 por cada 7 · 6 |
| why.round | Rounded up once | Redondeado una sola vez |
| why.link | How credits are priced | Cómo se calculan los créditos |
| settings.row / settings.sub | Start my videos right away / Skip the 10 seconds to cancel. The price still shows. | Empezar mis videos de inmediato / Sin los 10 segundos para cancelar. El precio se sigue mostrando. |
| receipt.returned | 16 returned: we couldn't use your 16 min video. | 16 devueltos: no pudimos usar tu video de 16 min. |

## 6. INTERNAL ACCOUNTING

Per video (row fields): **exists** (R) `credits_charged`, `charge` (buckets), `refunded`, `kept_credits`, `cancelled_at`, `cancel_reason`, `cost_usd` with `c_script`, `c_speech`, `c_research`, `c_photos`, `c_stock`, `c_stt`, `c_vidup`, `c_intake`, `c_deck`, `c_render` (not inside `cost_usd`), `render_gbs`, `n_attach`, `est_extra_usd`, `net_credit_usd`, `credit_scale`, `cost_alert`, `cost_hard_stop`, `unprofitable`. **Add** (S): `quote {lines, rates_version, expected_cost_usd {video, sources, items}}` (the calculator's own cost estimate, same cost table as 1.1), `committed_credits`, `charged_credits` (committed minus returned minus kept), `returned_credits`, `returned_parts`, `stage_log {watching, writing, voices, render_chunks_started, render_chunks_total}`, `grace {state, until}`, `pay_rules`, and the missing cost parts `c_digest`, `c_cut`, `c_lv` (inside `cost_usd`, R244 item 2). Derived at the end (finish, fail or cancel): `revenue_usd = charged x net_credit_usd / scale`, `cost_total_usd = cost_usd + c_render`, `margin_usd`, `cost_vs_expected = cost_total / expected` (the calculator's accuracy).

| Daily roll-up (extends the hourly `admin_rollup`) | Alarm (reuses R199 and the existing SNS path) |
|---|---|
| videos, credits committed / charged / returned, revenue, cost, margin %, cost by stage | per video: `unprofitable` (exists); **new** `cost_vs_expected` above 1.5 (the model is wrong for this kind of video) |
| cancels: count, credits kept, **cost of the cancelled work** (cost incurred minus nothing), average return | per day: margin below the knob `margin_alarm_pct` (default 25), cancel cost above `cancel_cost_alarm_usd` (default 5) |
| failures: count, **cost of failed work** (refunded in full), by failure kind | per day: failure cost above `failure_cost_alarm_usd` (default 5) |
| window cancels and holds (counts only, cost about 0): tells whether the 10 s is used | none |

**Admin console** (separate stack): one **Money** page: today's roll-up row, a table of the day's videos (committed, charged, returned, cost by stage, expected, margin) with the worst 10 first, and a **Rates review** card. **Monthly rates review** (done by the lead from this table, then `plans_admin.py config set`, live in 60 s, no deploy):

| Line | Units sold | Credits earned | Real cost USD | Margin % at the real net credit value | Target | Rate now | Rate for target = cost per unit / ((1 - m) N) | Change? |
|---|---|---|---|---|---|---|---|---|
| 1a video min 1-3 (1080p) | | | c_script + c_speech + c_research + c_stock + c_render share | | 60 | 10 | | |
| 1b, 2a, 2b ... one row per rate | | | | | | | | |
| 3 long-video minutes | | | c_digest + c_lv + c_cut | | | 1.0 | | |
| 4 attachments | | | c_photos + c_vidup | | | 1 per 7 | | |

## 7. MIGRATION AND BUILD PLAN (minimal, nothing breaks)

**Exists (R248, dark):** quote route and token, `pricing.price` v1/v2, knobs, `credit_scale` and the x10 migration script (not run), R199 net-value alarm, `late_cancel_*` (OFF), `refund_video`, cancel and resume routes, the machine's Wait/Check pattern, `capabilities.pricing`, the clients' price on Create, pending card and Cancel with one confirmation (R249, R252, R253).

| Slice | Size | What | Ships dark how |
|---|---|---|---|
| B1 | S | `pricing.py`: two tier knobs, `lines`, `price_list()`, `capabilities.pricing.rates`, `pricing.json` publisher, golden vectors, `quote_max_credits` 800 | tier knobs default to the R248 values: same numbers to the credit |
| B2 | M | Grace: `grace`/`pay_rules` on the row, `V2Graced?` + check/wait states, `resume` discriminator (hold, start), expiry, window cancel | `grace_s` 0 and the request flag `grace` are both needed |
| B3 | M | Staged cancel: stage stamps (first step of each stage, conditional write), render chunk counters, `cancel_preview`, `returns_shown` and 409 `cancel_changed`, `kept` from the shares | `cancel_policy` `full` (default) or `staged`; only rows with `pay_rules` v3 |
| B4 | S | `returned_parts` for a dropped long video, receipt fields on `get_video`, margin fields, `c_digest`/`c_cut`/`c_lv` | additive fields |
| B5 | S | roll-up, alarms, admin Money page | additive |
| A1 | M x3 | Grace card (counting, paused), Why sheet, preference, Settings row; TalkBack/VoiceOver | server returns no `grace` for old rows: card never shows |
| A2 | S x3 | Cancel sheet from `cancel_preview`; receipt; wallet lines | |
| W1 | S | Public price list page + calculator, legal text | page can ship any time |
| F | S | The x10 flip and the stale texts of R248 section 8 ("1 credit per minute" in terms, marketing, wallet, apps, store listing); in the same release as A1 | per R248 section 5 |

**Order:** (1) deploy B1 (nothing visible). (2) Build and release the clients with the quote and A1/A2 (they already read the quote; old builds keep working because they never send `grace`). (3) Deploy B2, B3, B4 with the knobs off; on **QA** set `grace_s` 10 and `cancel_policy` staged for the test account only. (4) Verify with **at most 2 real videos, under USD 0.50**: one plain 1 minute (0.16) cancelled in the window (cost about 0), one 1 minute cancelled during the voices stage (about 0.10); everything else by unit tests and the golden vectors. (5) The scale flip and `pricing_model` v2 (R248 section 5 steps 2 to 5), then `grace_s` 10 for everyone on QA, then prod. Rollback of any step: set the knob back.

**Old builds:** they send no `grace`, get no window, no staged cancel (their rows are not v3), and their "Your credits come back" stays true. They must not meet the x10 or v2 server (R248 section 5 step 1 stands).

**Risks:** (1) the stage stamps must be written before the paid call, or a cancel could return credits for work started: write-then-call, conditional, tested with moto. (2) Cancel racing a stage start: handled by `returns_shown` + 409. (3) Hold polling cost bounded by the 10 minute maximum. (4) The 4K minute-4+ cost 0.85 is fitted from 3 data points: the first rates review corrects it. (5) The preference lives on the device: a reinstall brings the 10 s back (harmless). (6) Showing "set aside" on the wallet before Start needs the wallet screens to read `grace.state`; until then the balance simply drops at accept and returns on cancel (honest, slightly noisy). (7) Terms: the staged cancel and the 10 s window must be in the Terms text before any paying customer (not legal advice; the R204 review is pending).

## 8. QUESTIONS FOR THE OWNER (5), with my recommendation

| # | Question | Recommendation |
|---|---|---|
| 1 | After the window, is the charge for a cancel "stages started" or "proportional to progress"? | **Stages started**, with the render counted by chunk: "You pay for work we've started." |
| 2 | Window length, and may the person skip it? Pause and resume? | **10 s; Start now yes; checkbox plus Settings switch yes; Why pauses on the server, Start (explicit) after it, free cancel after 10 minutes of silence; screen reader users get the card already paused.** |
| 3 | Launch rates: keep 10 per minute (60 % at Pro, 40 % at Max monthly) or lift to 15 (60 % everywhere)? And accept 12 / 30 / 50 for the long and 4K minutes? | **Keep 10; yes to 12 / 30 / 50.** Re-price the base after two weeks of real data (rates review). |
| 4 | Return a dropped long video's credits? | **Yes**, line 3 only. |
| 5 | Is "Start my videos right away" stored on the device (v1) or on the account? | **Device now**; sync to the account in a later slice. |

Mockups (`docs/media/r258/`, dark, 412 x 915 at 2x, source in `docs/media/r258/src/`): `r258_01_grace_card_counting_dark`, `r258_02_card_paused_dark`, `r258_03_why_sheet_dark`, `r258_04_settings_row_dark`, `r258_05_cancel_early_dark`, `r258_06_cancel_late_dark`, `r258_07_receipt_dark`, `r258_08_web_calculator_dark`.
