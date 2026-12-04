# First-video experience (R196, design, 29 Nov 2026)

**Status (29 Nov 2026): WP1 and WP2 BUILT on branch `first-video-backend` (server side only, not deployed, USD 0.00 spent). The rest of this document is the design; the section "Built so far" below says what exists, its flags and what it decided.** Design written on branch `first-video-design`: no paid call; QA was read with a read-only scan of the Videos table and the plans parameter (projection of lengths, costs, times; no ids, prompts or emails kept).
Evidence labels: **M** measured on QA (310 finished videos, 24-29 Nov), **C** read in code or docs (file named), **E** estimate or reasoning, to be checked by the vetting run (WP3).
Owner request (29 Nov): the very first video of a new user must be short, show value fast, be absolutely perfect, be Auto by default (bypassable), never over 1 minute on Free, possibly one sketch and one other type, and be sticky.

## Built so far: WP1 server policy and WP2 quality gate (first slice, server side)

**Switch:** `FIRST_VIDEO_POLICY=1` on every function, from `-c firstVideoPolicy=1|0` or `stages.json` `"firstVideoPolicy"`; the stack default is ON for QA and OFF everywhere else (production unchanged). It needs `videoRecovery` (QA has it): the gate regenerates through the workflow's recovery states, and the stack refuses to synthesize without it. `FIRST_VIDEO_GATE_MODE=observe` (default `enforce`) records every check and never regenerates or refuses: the valve while the thresholds are unvetted. `FIRST_VIDEO_COST_CAP_USD` (default 0.45). Plans knob `first_video_daily_budget` (default 100 credits a day, a separate counter `fvbudget`; the global `free_daily_budget_credits` is untouched). Nothing is turned on in production and the plans flag is not changed.

**WP1, what the server does** (`common/first_video.py`, hooks in `sf_launcher`, `plan_gate`, `video_retry`, `capabilities_api`, `video_brief`):

| Rule | Behaviour |
|---|---|
| First video | the person has no other video that is making or COMPLETE (FAILED, cancelled and rejected do not count; "Try again" keeps the stamp in the stored request). Photos, clips, a deck, an own look choice (`look`, `cast` or `extras` in the request) or a length above 45 s make it a normal video (R214: `first_video.plain_first_request`, one decision at launch, also used by the brief endpoint; later stages read the stamp `first_video` on the options and the row, never decide again: no gate, no web-research suppression, no first-video budget; the gate's limits are those of a 30 s sketch). A lookup that fails answers "not first" |
| Stamp and settings | row `first_video: true` (+ `fv_starter` when the text is a starter); options `first_video`, `no_web_research`, planner forced to v3, treatment never written, length 30 s unless the person chose one, `style: whiteboard` unless the person or the words ask for another look. Clients still send `aspect` (9:16 on phones, 16:9 on the web): the server does not guess it |
| Questions | `POST .../videos/brief` asks none on a first video (the safety check still runs) |
| Free cap | **45 s asked for every Free video where the policy is on** (`plans.rights`, the knob `free_max_seconds` is ignored there; finished is about 3 s + 2.4 s card over, never over a minute). The design text said 45 in one place and 55 in another; the owner's 45 is enforced. 60 s is Pro. Where the policy is off, the knob decides as before |
| Budget | the free credits of a first video come out of `fvbudget`, not the global budget. Spent: 429 `first_video_budget_spent` with a plain sentence (en, es), metric `FirstVideoBudgetRefused`, usage item `fstat` field `fv_budget_refused` (admin console). A start that fails gives the credit back |
| Web | where the policy is on, a verified Google or Apple account on the web may receive the welcome allowance and spend it on a first video only (`free_grants.web_first_ok`, `fv_web`); an email account gets nothing on the web |
| Starters | `common/first_video_starters.json`: rainbow, sky, vaccines, sleep, moon, en + es, all sketch; `GET .../capabilities` carries `first_video: {enabled, eligible, allowed_here, policy, starters[{id,title,prompt,look,tag,second_look,second_tag}], second_video, budget}` |
| Second video | `POST .../videos/generate {"from_video": "<finished video id>"}` (optional `style`): the stored prompt, length, shape and language again in the other look (sketch <-> real), planner v3, no web research, no questions, the normal global free budget (not the first-video one). Idempotent: the id derives from (source, look) unless the client sends `client_request_id`. 404 for another person's video, 409 not finished |
| Anonymous | none: every create route needs the Cognito authorizer and the launcher answers 401 without a subject; only the Apple deletion callback, the store webhooks and the read-only gallery are public (`test_no_api_route_of_the_stack_is_open_except_the_three_known_public_ones`); no identity pool; the web client always sends `Authorization` |

**Follow-ups (29 Nov, after the live vetting):** (1) the one-tap second video made from a FIRST video draws on the first-video budget too (`fv_first_budget` in its stored request, so Try again does the same; a second video made from any later video keeps the global budget; on the web only the first video itself may spend a free credit). (2) The first thing of a video's first board (its title) is drawn at once, at 0.15 s and at the natural pen speed, instead of landing on its word: `first_at` in the first scene's props (`whiteboard_policy.linked_props`), `spec.compile_board(first_at=...)`; every other item keeps its word times to the hundredth, and the title never starts so early that the pen then rests over 2 s before the next thing (`FIRST_REST_S`; the board whose next thing comes late, such as the moon one, starts its title a little later: 0.96 s instead of 1.6 s). Titles of boards are the planner's output (the v3 board stage writes the `title` item; there is no deterministic fallback except a title CARD turned into a board), so a title such as "Practice run" is a prompt matter, not fixed here.

**WP2, the gate** (`engine/first_gate.py`, no model call, the optional still review stays OFF): the Plan step checks the plan before any speech or render money (2 to 5 beats, estimated length 0.85 to 1.15 of the ask (noted outside 0.88 to 1.08), first sentence of beat 1 at most 14 words and not a title card, leaked or unfilled text, whiteboard score zero failed boards, overlaps, off-board, collisions, not-laid-out); a hard failure plans once more in the same step (both attempts' cost is booked), a second failure raises `FirstVideoGateFailed`. The Finalize step checks the finished MP4 on disk before the upload and before COMPLETE (duration at most 60 s and 0.85 to 1.25 of the ask, audio peak below 0 dBFS, no silence of 1.5 s inside the video (R492: quiet the timeline designs is not a dropout, measured from the timeline's own word times: the ending from the last spoken word through the closing card, if the timeline's tail after the last word is at most `tail_max_s` 5.15 s plus its outro; without a music bed also the intro and the pauses between words; a silence over a spoken word always fails; a timeline without word times falls back to the fixed estimate), no black frames, motion in the first 3 s, captions on every spoken scene, no scene turned into a title card; soft: headroom, first word by 1.2 s, v3 fallback to v2). A hard failure returns `gate_retry`: the workflow's new `Gate?` choice goes through the existing ReEnter function (`replan`) back to the Plan step once (R494: like every workflow input since R353, the replan input carries no request text; the Plan step reads `prompt` back from the video's row with `exec_input.hydrate`, so the second plan is made for the same request); a second failure returns `gate_failed` and MarkFailed refunds the credit (failure code `FirstVideoGateFailed`, `get_video` says "We could not make this one good enough. Your free video is back", `gate_failed: true`). A v3 request that fell back to v2 is noted, not refused. Cost: the second attempt happens only while both fit USD 0.45 (c_script + c_speech + c_render). The row keeps `first_video_gate` (about 300 bytes: stage, attempt, action, failed and noted checks, why, cost, the first attempt) and `fv_attempts`. A probe that cannot run never loses the video.
Workflow: states only (one task, one choice, one succeed; the task invokes the existing ReEnter function), no CloudFormation resource: an isolated synth of the engine construct gives 55 resources before and after. The whole stack cannot be synthesized on this Mac (the installed `aws_cdk` lacks `aws_s3vectors`, so the synth tests fail before and after), so the lead's count of 491/500 is unchanged by source analysis, not measured.
Thresholds are unvetted guesses from the design (`first_gate.THRESHOLDS`); the vetting run (WP3) sets them. Known: the whiteboard rule is strict (the design measured 0.5 failing boards a video), so the first regeneration rate may be high until the vetting shows it; use `observe` to measure before enforcing.

## 0. The answer

1. **First video = 30 s, 9:16 on phones (16:9 on web), sketch (whiteboard) look, from 5 pre-vetted starter ideas or a spoken/typed one.** Every Free video capped at 45 s (finished about 49 s; today the cap is 30 s and unenforced in prod).
2. **"Perfect" = narrow the problem, then check it:** vetted starters, v3, no web research, no questions, then an automatic **quality gate** (deterministic, USD 0) before the person sees it; one automatic regeneration; failing twice means refund and a plain message, never a broken first video.
3. **No new allowance type.** The 2 welcome credits already give two videos: #1 the starter, #2 the one-tap "see it as real footage / as a sketch" (the owner's sketch + other type).
4. **Sticky loop:** full-screen reveal with haptic and sound, one-tap vertical share, one suggested second video, push asked once after the first Create, no paywall before delivery.
5. **Blockers today are not creative:** prod has plans off (no length cap), neither app sends the device proof prod requires (a new prod user cannot make a free video), web is gallery-only, a global budget of 15 free credits a day, iOS does not know the Free cap (its default 60 s first video is refused).

## 1. What a brand-new user lives through today

| Step | What happens (iOS / Android / web) | Friction / blocker |
|---|---|---|
| 1 Sign-in (C: `SignInView.swift`, `SignInScreen.kt`) | Muted looping sample, tagline, Apple / Google / email | No value before sign-in. Email = hosted form + emailed code (`AUTH_SOCIAL.md`): minutes, an app switch. Apple/Google: 1 tap + provider sheet, E 20-30 s |
| 2 Home, empty (C: `LibraryView.swift:210`, `LibraryScreen.kt:311`) | "Describe it. We'll make the video." + 3 chips. iOS: Bees, Focus tips, Forests. **Android: lighthouse "1 min", bees "3 min", holiday "Your photos"** | Android advertises a 3-minute video Free cannot make and a photo picker. The prompt row says "30 seconds" but sets 1 min. A chip only prefills |
| 3 Create (C: `CreateDefaults`, `Models.swift:173`) | Defaults **YouTube 16:9, 1080p, 1 min**. Android clamps to the plan (`withinPlan`); web uses the platform's length | **iOS sends 60 s and has no plan parsing** (no `plan_max_seconds`, no `plan_length` handling): on a plans-on stack a Free account's default is refused 403 (cap 30 s). C, not run live. Horizontal default for a phone person |
| 4 Send (C: `sf_launcher`, `video_brief`) | "Checking your request" up to about 4 s, locked; may ask up to 3 questions | Questions break a first video. **Apple path about 5-6 taps, E 45-60 s** |
| 5 Wait (C: `MakingScreen`, `ReadyNotifier.kt`) | Making screen, film strip, "Tell me when it's ready" | **M: 3.5 min median (30 s), 4.6 min (60 s).** No server push: the local notice works only while the OS keeps the app alive; the permission prompt appears only if the person finds the switch |
| 6 Ready | Card on Home; "Your first video." line on iOS only | No full-screen reveal; the person must notice |
| 7 Share (C: `VideoDetailScreen.kt`, `share_page.py`) | Apps: native sheet with the MP4. Web adds "Share link with preview" | Link page with preview exists only on web |

**Free-credit gates a new user meets (C: `PLANS.md` sections 3, 7):** 2 welcome credits (30 days, granted by the first wallet read); no weekly credit in week 0, 4 a week from day 7; cap `free_max_seconds` **30 s**; forced watermark and end card; **global budget 15 free credits a day, all accounts**; `require_device_proof` **true in prod** and neither app calls `device/challenge` (C); `free_web` false (web = gallery, `app_only`); `can_upgrade` false (purchases answer 501), so a paywall can only say "coming soon". QA overrides only `free_web: true` (M, SSM `plans/config`).

## 2. Length: 30 seconds

**Measured on QA, finished videos grouped by length** (M; all-in = `cost_usd` + `c_render`, available only on 44 recent videos; wall = created to last render):

| Length | n (wall) | Wall median / p90 | n (all-in) | All-in cost median / p90 | Notes |
|---|---|---|---|---|---|
| about 15 s | 12 | 124 s / 191 s | 2 | USD 0.08 / 0.08 | too short for a payoff plus the 2.4 s end card (E) |
| **about 30 s** | 30 | **208 s / 271 s** | 14 | **USD 0.13 / 0.16** (max 0.27) | whiteboard 30 s: 0.15 (n=5) |
| about 45 s | 49 | 187 s / 227 s | 1 | 0.15 | script+speech median 0.12 |
| about 60 s | 109 | 233 s / 332 s | 20 | 0.22 / 0.30 | whiteboard 0.25 (n=8) |
| over 75 s (to 3 min) | 33 | 252 s / 350 s | 5 | 0.34 / 0.51 (max 1.11 at 3 min) | |
| planner v3, 63 s | 5 | **312 s** / 340 s | 5 | 0.26 / 0.26 | **no v3 sample at 30 s exists yet** |

Reading: wall time barely moves with length (fixed plan, speech and render overhead: +30 s of video adds about 65 s), cost grows about 70 % from 30 to 60 s, and v3 plans are slower than v2 (plan step 136 s for a 63 s whiteboard, C: `ENGINE_V3_LIVE_QA`). Length is a **quality-risk and cost lever, not a latency lever**: 3 beats at 30 s against 6-8 at 60 s means fewer scenes and, for whiteboard, fewer boards that can fail (M: 0.5 failing boards a video after review, `WHITEBOARD_VACCINE_REGRESSION`).

**Why 30 s** (E; no external statistics quoted, our own D1 data is the number to trust): the product's own platform table already recommends 30 s for TikTok and Reels and 45 s for Shorts (C: `format_options.py:64-66`); one idea, a hook in 2 s and the payoff before attention drops, about 58 words (C: `SHORT_VIDEOS.md`); lowest cost and risk; the same 1 credit as 45 or 60 s.

| Rule | Value |
|---|---|
| First-video target | **30 s** (target 0.5 min); hard max for the first video 45 s |
| Auto (the default control, bypassable) | First video: 30 s. Later: the person's last choice, else the platform's recommendation, always clamped to the plan. An explicit choice always wins |
| Free, all videos | presets 15 / 30 / 45 s; 60 s shown locked "Pro". **Finished length is about +3 s over target (M: targets of 60 gave 61-64 s; end card 2.4 s)**, so a target of 60 would break "never over a minute" |
| Paid | Pro 5 min, Max 12 min, unchanged; they bypass by choosing a length |
| Aspect | 9:16 on phones, 16:9 on web (the vetting run must prove 9:16 whiteboard, the case with the worst measured board failures) |

**Is Free capped at 1 minute today? Partly. Gaps (C):**

| # | Gap | Fix |
|---|---|---|
| G1 | **Prod has plans off** (`WEEKLY_ALLOWANCE` header): no length check, server default 3 min | Plans on in prod before launch (needs G5) |
| G2 | Knob `free_max_seconds` accepts 15-720 (`plans.py:57`); plan ceiling is 60 | Clamp to 55 in `clean_config` |
| G3 | The check reads the requested length, not the finished video (63 s for 60) | Free default 45 s plus a post-render assertion: finished at most 60 s |
| G4 | `enforce=false` and test accounts bypass; edit paths (`editor_apply.py`) not audited for length growth | By design; alarm if `enforce` is false in prod; add to WP1 tests |
| G5 | iOS sends 60 s and cannot read the cap; neither app sends the device proof Free creation needs | iOS parses plan caps; App Attest / Play Integrity (WP4) |

## 3. "Absolutely perfect": the first-video path and its quality gate

**3.1 Narrow the problem (no new LLM prompt rules).** The first video only ever uses the safest part of the engine:

| Setting | First video | Why |
|---|---|---|
| Input | 5 vetted **starters** (server list in capabilities, localized en + es at launch), or typed / spoken (mic exists) | Starters: timeless, encyclopedia-grounded, no names, dates, numbers or news: "How bees make honey", "Three tips to stay focused", "How a forest breathes", "Why the sky is blue", "How a rainbow forms". Two sketch, two real footage, one either. Each shows a small tag: "Sketch" or "Real footage" |
| Own media, staging, decks, long form | not offered on the first run | each adds failure modes (C: R192 section 2) |
| Planner | **v3** (stack default on QA; forced for the first video on the launcher, `planner_version.resolve`) | one run on the same request was 13 % cheaper (C: `ENGINE_V3_LIVE_QA`), a single sample |
| Treatment (S1a) | off | unproven, +10-20 s and USD 0.03-0.04 (C: `ENGINE_V3_TREATMENT`) |
| Research | encyclopedia notes only (free), **web agent off** | the web agent adds 30-45 s and a failure surface; plan cut-off failures were on 2-3 min plans (C: `VIDEO_RECOVERY` cause B) |
| Questions | none: the request check runs for safety only; starters skip it (our own text) | `UX_2026_REDESIGN.md`: "never on the first video" |
| Look and extras | one look chosen by the starter (sketch or real); cartoon and presenters off; music from the catalogue; watermark forced | fewest surprises |

**3.2 The gate: checks in two places.** Everything below is deterministic and costs USD 0 except the optional review.

| When | Check | Exists? |
|---|---|---|
| Right after the Plan (before speech and render spend; failing here costs only the plan, M USD 0.06-0.23) | words within 0.88-1.08 of the 30 s budget; 2-4 beats; **beat 1 at most about 12 words and not a title card** (hook in 3 s) | word/length repair and `enforce_opening` exist (C); the 12-word and not-title-card rule is new, S |
| | No leaked or unfilled text (`{`, `[...]`, "TODO", "undefined", "the notes"); planner v3 with no `v3_fallback_reason`; no scene replaced by a fallback title card; no `photos_skipped` | `quality.LEAK`, plan and item fields exist (C: `plan_handler.py:138`); placeholder regex new, S |
| | Whiteboard score: failed boards 0, overlaps 0, off-board 0, collisions 0, `not_laid_out` 0 | `whiteboard/score.summary` exists (C), gate rule new, S |
| | Text fit: no prop refused by the sanitizer; sync report ok (reveals not early by more than 0.5 s) | `validate_plan`, `sync.report` exist (C) |
| After finalize (before the card turns "ready") | Finished duration at most 60 s and within 0.85-1.25 of target | new: ffprobe, S |
| | Audio: peak at most -1 dBFS, integrated loudness in a window, no silence over 1.5 s inside the video | per-beat level exists (`audio.py:75`); measured check new: ffmpeg `volumedetect`, `silencedetect`, M |
| | Picture: no black frames after 0.3 s; **motion or a new element within the first 3 s** (frame difference); narration starts within 0.8 s | new: ffmpeg `blackdetect` + frame diff + `align.voiced_mask`, M |
| | Captions: caption word count equals narration, all inside the safe area | `align_words` confidence exists (C); check new, S |
| Only if the above pass and the budget allows | **One Haiku 5.5 low review of 3 stills** (1 s, middle, last): "blank, garbled or unrelated?" JSON; veto only, never rewrites | not built; about USD 0.002 (E: about 6k input tokens at USD 0.10 per million); **off until the vetting run shows misses the rules cannot catch** |

**3.3 Failure handling.** Checks are **hard** (duration, blank picture, audio, leaks, failed boards) or **soft** (style). Hard fail: regenerate **once**, automatically, with the same options (a new plan), invisible and free to the person. Two hard failures: **refund the credit** (existing path); the card and push say "We could not make this one good enough. Your free video is back, try another idea", the other starters ready; the failure goes to the admin console (reason, cost) for a human next day. No human in the loop (latency) and no pre-made video passed off as theirs. Soft failures only: ship the better attempt (the `whiteboard/score.better` idea).

**3.4 Cost cap.** **USD 0.45 per first video across both attempts** (3.4x today's 30 s median of 0.13; two p90 attempts are 0.32). Expected cost with a 20 % regen rate (E) is about 0.16, one credit's value (`cost_per_credit_usd` 0.15). The generic per-video cap `MAX_VIDEO_COST_USD` is 1.50 (C: `costs.py`); the launcher sets the lower one.

**3.5 Waiting.** Target **p50 at most 3 min, p90 at most 5 min** at 30 s (E; M: 3.5 min at 30 s, 4.6 min at 60 s, mostly v2; v3 at 30 s unmeasured). Use the existing Making screen and add "About 3 minutes. You can close the app", plus the notification ask with its reason on the first Create only (R192 section 3, where Create closes onto a job card). A failure at the pre-render gate adds 1-2 min (a re-plan), after render 3-4 min, so most checks sit before render. **Phase 2, golden plans (WP8):** starters are fixed text, so a hand-vetted plan per language can be replayed, skipping the Plan step (60-136 s, USD 0.06-0.23); voice, render and watermark stay the person's. Wall time about 90-120 s (E); everyone who taps one starter gets the same script, acceptable for a first video; the typed path stays unique.

## 4. Allowances, watermark, paywall

* **Credits (C: `plans.py` 57-71):** welcome 2 credits, valid 30 days, once per person (email, identity and, once clients attest, device); 1 credit = one started minute, so a 30 s video is 1 credit. Week 0 has no weekly credit; from day 7 `free_weekly_credits` = 4. **Keep these numbers.** Worst-case first week cost per person: 2 x 0.15 + regens, about USD 0.45-0.60 (E).
* **"One sketch, one other type":** do **not** build typed allowances. Video 1 = the starter (sketch by default); video 2 = a chip under the finished video: **"See it as real footage"** (or "as a sketch" if the first was real), same idea text, one tap, uses welcome credit 2 (client sends `style`). No backend change; M: sketch vs real costs differ by only USD 0.01-0.04 at 30 s.
* **Budget:** the global 15 credits a day (about USD 2.25) would turn most launch-day first videos into "done for today". Add a separate counter for first videos (`first_video_daily_budget`, default 100 credits, about USD 15 a day, in the plans config, no deploy); keep 15 for repeat free use.
* **What Free can do:** 15 / 30 / 45 s, 720p or 1080p, 9:16 / 16:9 / 1:1 / 4:5, 10 photos (not offered on the first run), forced watermark and end card. Cannot: 60 s and over, remove watermark, 4K, own logo.
* **Watermark on the first video: keep it forced.** It is the acquisition loop. The watermark is a separate final layer (C: `WATERMARK_DECOUPLED`), so "Remove watermark" for a later Pro buyer re-exports the same master (no re-plan, no re-render of scenes): a clean upgrade moment.
* **Paywall:** never before the first video is delivered, never as an interstitial. Offered only (a) on locked choices after delivery (60 s+, "Remove watermark"), (b) when credits are used up (existing locked Create with the plan names). **Dependency: `can_upgrade` is false until phase 2 purchases exist**; until then those moments say "coming soon" and nothing converts.

## 5. Stickiness loop after delivery

| Moment | Design | Notes |
|---|---|---|
| Reveal | Open full screen, sound on, soft fade, success haptic, "Your first video is ready"; it is saved to the library automatically | `DESIGN_BAR_2026` 3.4 describes it; today the person must tap the card, and only iOS has the first-video line |
| Share | One primary button. Phones: native sheet with the vertical MP4; second option "Link with preview" (page, CDN and share bucket already built, C: `share_stack.py`, web only today; app wiring M) | the end card and mark carry "Made with VideoMK" |
| Second video | One chip row under the player: "See it as real footage / as a sketch", plus "Make it 15 s" or a related starter (derived from the same prompt, **no model call**) | uses welcome credit 2 |
| Push (needs R192 WP4, FCM, owner input) | (1) Ready: immediate. (2) Day 1: only if no second video and a credit is left: "Try your idea as real footage". (3) Day 3: one gallery idea. (4) Day 7: "4 new free videos are ready" (the weekly credits start then, the natural comeback hook). Max 4 pushes in the first 10 days; stop after 2 ignored | Permission asked **once**, on the job card after the first accepted Create, with the reason (R192). Local notifier stays as fallback |
| Do not | A tour or carousel, a sign-up upsell, a rating prompt (already at 11 completed videos, C: `FEEDBACK.md`), stacked modals, "invite friends" before delivery, an email capture | |

**Metrics (no client analytics exists today, C: grep; admin console rollups give funnel and activation from the Videos table, `ADMIN_CONSOLE_DESIGN` rows 65-67):**

| Event (client, counts only, no content) | Gives |
|---|---|
| `fv_signed_in{method}`, `fv_starter_tapped{id}`, `fv_typed_or_spoken`, `fv_create_sent{path}` | start of the funnel, starter vs own idea |
| `fv_ready_seen{secs_since_create, via: push/app/none}` | **time to first video**, push value |
| `fv_play_complete{pct}`, `fv_share_tapped{channel}`, `fv_second_tapped{kind}`, `fv_push_permission{asked,granted}` | completion, share rate, second-video rate |
| Server-side fields on the video: `first_video:true`, `gate:{attempts, failed_checks[], cost_usd, passed}` | gate failure rate and cost, per starter |

Where: one small `POST /users/{u}/events` that logs a CloudWatch metric line (the `videomk/Plans` pattern, C: `free_grants.emit`) and stamps milestones on the account summary; `last_seen_day` written on the launch capabilities call gives D1 / D7 (`ADMIN_CONSOLE_DESIGN` row 67 notes it is missing).

## 6. Work packages (S under 2 days, M 2-5, L over 5), dependencies, first slice

| WP | Work | Backend | Android | iOS | Web | Depends |
|---|---|---|---|---|---|---|
| 1 | First-video policy: `first_video` once-only mark on the wallet META in the charge transaction; forces planner v3, treatment off, no web research, no questions, 30 s default, forced watermark; separate budget knob; clamp Free cap, Free presets 15/30/45; starters list in capabilities (en, es) | M | - | - | - | none |
| 2 | Quality gate: `engine/first_gate.py` (pre-render rules, post-render ffmpeg checks), one regen, cost cap, refund + message, gate record on the item | L | - | - | - | WP1 |
| 3 | Vetting run of 5 starters (9:16 en full render; 16:9 and es plan only): measure v3 at 30 s, set thresholds, save fixtures; deterministic tests | S | - | - | - | WP1; **spend about USD 0.75-1.50, needs lead cap** |
| 4 | First-run client: starter chips with look tag + mic, 30 s / 9:16 defaults, options folded away, remove 3-min and photo chips, Making line, reveal full screen + first-video line, share, second-video chip; **iOS plan awareness (cap, `plan_length`, free/locked states)** and **device proof** | - | M | L | M | WP1 |
| 5 | Push (R192 WP4): FCM token, sender, ready + failure + day-1/3/7 templates, permission moment | L | M | M | S | owner input (Firebase, APNs key) |
| 6 | Metrics: events route, milestones, `last_seen_day`, console rows | S | S | S | S | none |
| 7 | App link share (reuse web `share.ts` flow) | S | M | M | - | none |
| 8 | Golden plans (phase 2): replay vetted plan, skip Plan step | M | - | - | - | WP3 |

**Minimal first slice (what to build first):** WP1 + WP3 + the gate's pre-render rules and four post-render checks with one regen (part of WP2) + WP4 on Android and iOS (iOS parity with plan awareness is mandatory) + web starters + a reveal line. Excluded: push, app link share, golden plans, the optional vision review. It already delivers a short, vetted, gated first video; it still needs G5 (device proof) and plans on in prod to reach real users.

**Risks:** no device proof in either app (prod free creation off); purchases not live (no conversion); v3 untested at 30 s and for 9:16 whiteboard; a failed first attempt lengthens the wait; web abuse without device attestation (verified Google/Apple identity only); starters only in en and es; baseline failure 5 of 324 QA videos (1.5 %), which the gate must beat.

## 7. Decisions needed from the owner (5)

| # | Decision | Recommendation |
|---|---|---|
| D1 | Free length: first video 30 s; Free cap 45 s (15/30/45), 60 s Pro | **Yes.** The finished video runs about 3 s over target, so a 60 s target breaks "never over a minute" |
| D2 | First look and format: sketch, 9:16 on phones; second video = same idea in the other type with welcome credit 2 | **Yes**, no new allowance type |
| D3 | Web first video (today web is gallery-only): allow it for Google/Apple-verified accounts only, inside the first-video budget | **Yes**: the web is where a shared link lands, the acquisition loop |
| D4 | First-video budget separate from the 15 credits a day: 100 credits a day (about USD 15) at launch, reviewed weekly | **Yes** |
| D5 | Approve Firebase push (same ask as R192 D2) and the vetting spend (USD 0.75-1.50 on QA, above the 1.00 agent cap) | **Yes**, one decision for both |

**What we measure after launch:** time to first video (p50/p90), first-video completion and gate failure rate with reasons and cost, share rate per channel, second-video rate by chip type, push permission grant rate, D1 and D7 return, free cost per new user against the 0.45 cap, Free videos over 60 s (must be 0).
