# One Create flow for photos and videos (R240, design, 30 Nov 2026)

**Status: DESIGN ONLY (branch `one-flow-photos-videos-design`, from `de870cd`).** No app code, no CDK, no deploy, no paid call, no AWS write. Labels: **M** measured by an earlier record in `docs/`, **L** list price, **E** my estimate, **R** read in code, not executed. UX/UI and mock screens belong to R242 (`docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md`); section 1 is the behavioural contract it needs.

**Owner requirement (30 Nov, verbatim, the standard for this document):** "The whole point of summarizing the videos was for the producer to understand a video that is 2 hours long in just a few words, a few tokens. The producer in the end needs to produce a final video with all those videos, combining different scenes. It needs to decide what to combine, what not. ... The user is not asking for the summary; he is just asking 'explain about my trip'. I don't want restrictions on uploading videos and photos. The maximum should be 500 ... The work internally is to make sense of all of them to produce ONE single high-quality video as you were doing before." And: the normal length choices stay (no forced "Auto - 30 s" in video mode).

## 0. Verdict and table

**The lead's direction is confirmed, and the owner's words make it stricter.** Understanding a video is an internal digest the producer reads next to the photo catalogue. It is never a mode, a per-video output, a per-video price or a screen.

| Question | Answer |
|---|---|
| Where did the restriction come from? | Two things, both mine to name. (1) The long-video service (R189) was designed as a separate product (API customers, one summary per video). (2) `docs/LONG_VIDEO_CREATE_FLOW_BACKEND_2026-11-29.md` G2 rule 3 ("video(s) and photos together: the video wins, photos set aside ... Photos inside a summary would need renderer support: a later feature") was written as a "recommended simple rule (the app decides)". Android slices A/B (R228) built it (`LvComposerRules.photosSent(videos) == 0`, `LvPhotosAside`), and `ComposerViewModel.lvOn = caps.longVideo?.available == true && lvApi != null` routes every picked video to that mode and away from the normal clip path. The owner never asked for either. |
| What is the target? | The NORMAL Create (it made one video from photos + short clips before lv mode) with its limits lifted: any video length, up to 500 attachments in total, phone or My media, several segments of one source, original sound handled. |
| How? | Three internal phases: **UNDERSTAND** (a cheap digest of every attachment: photo catalogue as today; per video: a few-token digest with timestamped candidate moments, built by the existing lv machinery) -> **PLAN** (the producer reads catalogue + digests, chooses what to combine and what to leave out) -> **CUT** (only the segments it chose are cut from the originals, checked, and rendered). |
| lv endpoints and pipeline | Keep the machinery as the internal "understand a long video" service called by the normal generate path (new internal `digest` mode, no render, no job price). Retire the per-video job, price and result UI in the apps. The customer `/long-videos` API stays as is, hidden from the apps. |
| Interim (hours, on top of the old path) | Section 4.2: the lead already switches lv mode off in the next build (`LV_API_BASE` blank -> `lvApi == null` -> `lvOn` false: R). On top: id regex fix (`V10`+), a server knob that lengthens the phone cut beyond 5 s (the app reads it from capabilities: R), a clip capacity guard, quota. |
| Effort | S0 S, S1 M, S2 L, S3 (apps) M each, S4 S. Section 4.1. |
| Owner questions | 5, section 5: sound; price of understanding long sources and many attachments; source length limits; retention; what "no restrictions" means for plan totals. |

## 1. Behavioural contract for the designer (what the server can tell the app)

Everything below is a proposal for the server (S2/S3); fields are additive, names are stable. The server never uses the word "summary" and never returns per-video prices. Texts marked **server text** are composed by the server in the person's language (en, es) so released apps can show them.

| Moment | What the server tells the app | Notes |
|---|---|---|
| While choosing (the quote, free, before Create) | `credits` (ONE integer), `credits_parts` (optional list, for a details sheet only), `eta: {min_s, max_s}` for the work after the upload, `upload: {bytes, files}` (the app turns it into time from its own measured speed, R216 rule), `limit: {max_items: 500 or the plan's, picked}`, `lengths` (the normal length presets, never replaced by Auto), `auto_minutes` (what the normal Auto rule gives, shown on the normal chip), `capacity: {fits_all: bool, usable_estimate: n}` | A quote needs only facts the phone reads (duration, size, has sound), not the file. One number: photos-only keeps today's number; long sources and very many attachments are folded in (section 3.6). `fits_all` lets the designer decide whether to say anything before Create; the recommendation is nothing. |
| Per attachment (the strip) | `status`: `ok`, `checking`, `unusable` (+ `reason` short code), `over_plan_length` (+ `max_s`, `can_trim`) | `over_plan_length` is the only per-video restriction that can remain (section 5, Q3); trim is optional. No "short video" or "no sound" statuses exist. |
| After Create (progress) | `phase`: `uploading`, `understanding`, `planning`, `cutting`, `making`, `finishing`; `phase_done` / `phase_total` for `understanding` ("12 of 40") and `uploading`; `eta` refreshed at every phase; `can_cancel` | The server sends phase names, not copy; the designer words them. Phases map to existing `stage` values plus two new ones. A person can leave the app at any phase (as today). |
| Done | the normal video record, plus `used: {photos, moments, sources}` and `left_out: {count}` and a **server text** `left_out_line` (only when `count > 0`) | en: "Your video uses {n} of your {total} photos and videos, the ones that fit its length best." es: "Tu video usa {n} de tus {total} fotos y videos, los que mejor encajan con su duración." Optional detail list (`used_items`: id, kind, source index, `start_s`, `end_s`, thumbnail link) for a collapsed "what we used" row. |
| Partial | `skipped_media: [{id, reason}]` (exists), plus **server text** `partial_line` | en: "We couldn't use {n} of your videos. The rest are in your video." |
| Failure | `failed` with the existing refund fields; nothing usable -> refunded in full | Reuses `failure_kinds`. |
| Always | `credits` charged = the quoted number; refunds exactly as `MarkFailed` today; no per-source charge lines | The details sheet (if the designer wants one) reads `credits_parts`, e.g. `[{kind: "video", credits: 3}, {kind: "reading_long_sources", credits: 4}]`. |

What the contract deliberately omits: any per-video price, any summary length, any "photos are set aside" state, any forced length.

## 2. What exists today (read from the code)

### 2.1 The normal Create path with own videos ("clips")

| Piece | What it does | Limit that matters | Where |
|---|---|---|---|
| Attach | Phone video: the app **cuts the first N s on the phone** with `N = capabilities.video_upload.used_seconds` (default 5; the cut is `media.trim(raw, cut, c.usedSeconds)`, `core/VideoClip.kt` 576, 597), uploads the cut (<= 150 MB), the server analyses it (moderation, one vision verdict on a contact sheet, a description, a transcript only if the sound was chosen). Library video (My media, R186/R216): `prepare` cuts `USED_SECONDS` from a `start` by **ranged reads of the S3 original, nothing downloaded**, cached by `hash + start + sound`. | **5 s per video**, one segment per source: `common/vidup.USED_SECONDS`, `vidup_media` (`-t USED_SECONDS`), `engine/own_media.MAX_FX_SECONDS`. The apps' "first 5 s" notice and the library start picker use the constant 5 (`VideoRules.USED_SECONDS`, `LibraryClips.kt` 38, 44). | `common/vidup.py`, `vidup_prepare.py`, `vidup_media.py`, `library_video_raw.py` |
| Request | `media` (photos), `library_media` (photos or videos `{id, start, sound}`), `video_assets` (ready clip ids). One total: photos + clips <= plan number (30 / 200 / 300, R230; another agent is raising the technical max to 500). After Create, the workflow prepares library videos in its first steps (`prepare_after_create`: `V2PrepareStart`, `V2Wait`, `V2PrepareCheck`); an unusable clip is left out and noted in `skipped_media`. | **Daily clip analysis quota counts every clip**: Free 3, Pro 10, Max 25, unlimited 500. | `sf_launcher.py`, `prepare_media.py`, `common/vidup.py` |
| Ids | Own clips are `V1..Vn`; the planner accepts them only if they match **`^V[1-9]$`** (`engine/plan.py` 418). `V10`+ falls into the stock-footage branch of `sanitize_props`. No test uses more than 9 clips (`grep V10 backend/tests` is empty). I read this; I could not execute it (numpy missing here). | At most 9 own clips work as designed. | `engine/plan.py`, `common/vidup.py` 438 |
| "Every clip is used" | `ensure_video_clips` gives any left-out clip a silent beat; `plan.clips_missing` fails the video before the render if a clip is not shown ("clip-not-used" fix, 29 Nov). | **No capacity rule for clips** (R230 section 6): 22 clips of 15 s in a 30 s video run minutes over the paid length. The invariant fits "everything fits" and contradicts "the producer decides what to leave out". | `engine/plan.py`, `docs/MANY_PHOTOS_2026-11-29.md` |
| Photos | Contact sheets of 10 (Haiku, 0.00006 per photo), ONE story call (Sonnet) groups and orders, drops surplus (`curate.max_used`: about 51 per minute); 0.0005 to 0.0008 per photo **M**. **The story call does not see clips.** Output room `story_max_tokens(n) = min(24,000, 4,500 + 60 x (n - 60))`: **cut off above about 385 photos** (R230 logs `PHOTO_STORY_CUT` and falls back to a mechanical grouping). | 500 attachments need a different shape (section 3.5). | `engine/curate.py`, `handlers/plan_handler.py` |
| Own clip sound | The clip's audio (when chosen, speech passed `intake.check`) is cut to its scene, faded 30 ms and **ducked under the narration like music** (`pipeline.make_audio` -> `build_clip_audio_track` -> `media.mix_audio(clip_wav=...)`). | Narration can overlap a person speaking in the clip. | `engine/pipeline.py`, `engine/audio.py` |
| Clip scene | Plays the clip, holds the last frame, never loops; frames decoded per 30 s chunk; stock clips capped at 20 s (`engine/clips.MAX_CLIP_SECONDS`); about 3.3 MB per second at 720p footage **M**, 57 ms per frame **M**. | A 10 to 20 s own segment is feasible; longer must be split. | `engine/scenes/viz_scenes.py`, `docs/CLIPS.md` |
| Analysis worker | `vidup_analyse`, 6 GB, **reserved concurrency 5**, 11 to 14 s per clip **M** (R184), cost 0.0012 to 0.0014 compute + verdict 0.0003 to 0.0007 + description about 0.0006. | 100 short clips = 20 waves, about 4.5 min at 5. | `backend/vidup_stack.py` |

### 2.2 The long-video ("lv") service

| Piece | What it does | Where |
|---|---|---|
| Stack | `videomk-<stage>-lv`: Step Functions + 11 Lambdas, deployed to QA. Originals are read **where they lie** by ranged reads (signed https, protocol whitelist; nothing downloaded). Originals kept 7 days, work 7, results 30. | `backend/lv_stack.py`, `lambdas/lv/*` |
| Stages | probe -> 10-min chunks (scene cuts + Amazon Transcribe in parallel; word-level pauses) -> merge -> 30-min windows (ONE Sonnet 5.5 low call each: timeline entries with title, summary, speakers, topics, importance) -> reduce (global summary) -> **select** (ONE call; wish + `target_seconds`; `mode` in `summary / parts / extract / highlights`; validators snap cuts to pauses, min 2.5 s) -> cut list -> optional render (`render_segment` x N + `render_join`). The director reads 100 % of the speech (R231). | `lv/pipeline.py`, `passes.py`, `cutlist.py`, `entries.py` |
| Cost **M** | 33 s 0.0297; 30 min 0.245; **2 h 1.004** (Transcribe 0.722 = 72 %, Bedrock 0.235, compute 0.047, 480p). 4K60 HEVC 16 min is not measured. Cap `0.05 + 0.025` per source minute. | `docs/LONG_VIDEO_2H_RUN`, `..._SLICE5` |
| Time **M** | 2 h: 296 s p50; videos run in waves of 4 (`VIDEO_CONCURRENCY`) - why the old screen said "13 to 19 min" for 22 videos. | `lv/eta.py` |
| Failure | Per-video catch, conditional refund, degraded = half, cancel, resume, sweeper. | `lv/settle.py` |
| Price today | 1 credit per started 5 min **per video**, min 1 (22 videos = 22 credits); per-video length by plan Free 5 / Pro 30 / Max 120 min; job 600 min; daily jobs 2 / 10 / 30. | `common/lv_plan.py` |
| What it cannot do | Photos, narration, looks, formats, watermark: it only cuts the source. | - |

### 2.3 The Android lv-mode Create (build 479403, the screenshot)
Photos "set aside" and unsent, format/look pills hidden, text field turned into a 600-character brief, per-video price and per-video lines, button leads to `POST /long-videos` through `LongVideoQueue`. iOS and web have **no lv UI** (searched `mobile/ios`, `frontend/src`): they still use the 5-second clip path.

## 3. Target architecture

### 3.1 The three phases

```
Create (any apps):  text (optional) + length (normal chips) + attachments[]  (photos, videos of ANY length; phone or My media; <= 500 total)
  |  POST generate (as today + footage[] entries {source, trim?}); one total check; credits reserved once
  v
UNDERSTAND  (internal, parallel, bounded)
   photos      : contact sheets + captions (exists)
   video <= 20 s : light digest (3 to 5 frames by ranged read, one caption line, speech yes/no; transcript only if sound is kept)
   video  > 20 s : lv "digest" mode: probe, scenes, Transcribe, timeline windows, reduce, select(highlights, oversampled)
                   -> per source: header (length, language, one-line gist) + K candidate moments {id V#, source, start_s, end_s, why, 12-word snippet, speech}
PLAN        the producer (story call + director v3) reads the catalogue and the digests as numbered entries, exactly like photos;
            it decides chapters, which items to use, in what order; a source may supply several moments; unused items are fine
CUT         only the used moments: cut from the ORIGINAL by ranged read (<= 20 s each), mezzanine with sound, vision verdict on the cut,
            description for the beat, optional STT of the kept sound; then Beats / Render / Finalize as today
Result: ONE video + used/left-out record
```

* **Digest = few tokens.** A source header about 80 tokens (length, language, gist from lv `reduce`, speakers) plus about 40 tokens per candidate moment. The producer never sees a timeline or a transcript; it sees the digest. A 2-hour video: header + 30 candidates = about 1,300 tokens (**E**) against about 40,000 for its raw transcript (19,000 words, R211).
* **Candidates, not selections.** lv `select` runs with `mode=highlights`, `wish` = the person's text (data, as today), `target_s` = 2.5 x the source's share of the clip budget (3.4), then segments are split at pauses to <= 15 s and numbered. Oversampling gives the producer room to choose and combine; nothing is rendered for candidates.
* **No new prompt rules.** Candidates and short videos are structured entries in the same shape as photo captions (`V12: <summary>, <snippet>`), with the story call's schema accepting `V` ids in a moment (data, not a rule). The existing `vidup.planner_block` and `scrub_narration` apply to the clips actually used (director sees only used items, as it sees only used photos today).
* **Why CUT is last.** Cutting, verifying and describing a clip costs about 0.003 (**M**). Doing it only for the 30 to 60 moments a video can use, not for the 500 attachments, is what keeps the cost bounded. The check on what is SHOWN stays (AGENTS and R186 rule: the add-time sample is about hosting, the prepare-time check about what is shown).
* **Several segments of one source:** each moment is its own clip record (`V#`) with `source`, `start_s`, `end_s`; the cache key is `source hash + start + end + sound`.
* **Cut from huge sources.** Proven for My media originals (R186) and lv (`render_segment` reads the ORIGINAL where it lies). A 10 s cut from a 10 GB file reads a few MB (seek to the previous keyframe, decode). Not measured on 4K60 HEVC at 16 min; the lv analysis function allows 240 s, each ffmpeg call 60 to 90 s (R216).
* **Sources.** My media (R237): read in place, never copied, never deleted. Phone file: uploaded whole through the lv upload slot (multipart, resumable, Wi-Fi guard, size/time sheet: Android slice C `LongVideoUpload`, R216 rules), kept 7 days, removed earlier when the video is deleted. The "Which 5 seconds?" picker goes away: no cut on the phone, no first-N limit.

### 3.2 Sound (default proposed, owner decides, Q1)
Per used moment, in code: `audio_state == speech` -> silent beat (no narration over it), the clip's own sound at normal level, music ducked; no speech -> narration plays, ambient sound low and ducked (today's behaviour). One switch "keep the sound of my videos" (default on) turns all original sound off. Transcribed only when kept and checked by `intake.check` as today. The digest itself uses the transcript (lv) for long sources regardless, because understanding needs it; the privacy page line "uploaded video audio goes to the transcription processor" (R189 D2) is still open and now applies to every long source.

### 3.3 Capacity at 500 attachments: what is used, what is left out
* **Target length decides capacity** (the normal chips stay): `photos` as today (`curate.max_used`, about 51 per minute); `moments`: `clip_budget_s = target_s x f`, f = 0.5 when photos and videos are mixed, 0.85 videos only (the same 0.85 as `curate.SHARE_FOR_PHOTOS`); knobs, tuned on QA (**E**). A 3 minute video holds about 153 photos or about 30 moments of 6 s, or a mix.
* **Source shares** for candidate generation: `alloc_i = clip_budget_s x w_i / sum(w)`, `w_i = sqrt(min(duration_i, 3600))`, so one 2-hour video cannot starve forty short ones. Candidates per source `K_i = clamp(round(2.5 x alloc_i / 6 s), 2, 40)`; total digest tokens capped (`DIGEST_TOKENS_MAX`, 20,000: about 400 candidates plus headers); above the cap `K` shrinks proportionally.
* **Short videos beyond capacity** are not all digested at full depth: up to 40 get the light digest at full rate; above that, near-duplicates removed first (the poster embedding of My media, or caption overlap), then evenly spread in capture time. No model call decides this.
* **Guarantee that stays**: when everything fits (`fits_all`), every item is used, as today (the "clip-not-used" fix). When it does not fit, the producer chooses and unused items are allowed. `plan.clips_missing` and `ensure_video_clips` apply to the set that fits, not to the attachments.
* **The person is told once, calmly,** after the video: `left_out_line` (section 1). Nothing before Create unless the designer decides otherwise.

### 3.4 Planner context budget at 500
| Part | Input tokens | Note |
|---|---|---|
| Photo captions, 400 | about 18,400 (46 each, R230) | |
| Video digests, 100 sources (short: 1 line; long: header + candidates), capped | up to 20,000 | `DIGEST_TOKENS_MAX` |
| Request, skill, schema | about 3,000 | |
| **Story input** | **about 40,000** | fits Sonnet's window; about USD 0.08 input |
| Story **output** | about 60 tokens per listed item: 24,000 for 400 photos, 30,900 at 500 | **above the current 24,000 cap, and a single call that long is slow and fragile** |
| Director input afterwards | only the used items (about 40 tokens each, <= 150) | as today |

Consequence: above about 150 items the story is **chunked**: deterministic chaptering by capture time (existing `SESSION_GAP_H` sessions, `DATED_SHARE`; else by caption groups) into <= 8 chapters of <= ~80 items; ONE small outline call over chapter headers decides each chapter's share of the length (or drops a chapter); per-chapter story calls in parallel (<= 5 at a time, about 7,000 output tokens each). A failed chapter falls back to the mechanical grouping for that chapter only. Not verified at scale: R230 was verified offline and live only at small counts. Cost and time of this shape: section 3.5.

### 3.5 Cost and time (labels per row)
Unit costs: light digest of a short video about 0.003 (frames + caption + optional transcript) **E** (full analysis 0.0015 to 0.003 **M**); photos 0.0005 to 0.0008 **M**; lv 0.0095 per source minute at 5 min, 0.0082 at 30 min **M**; CUT about 0.003 per used moment **M**; render about 0.09 per minute at 1080p, 0.54 at 4K **M** (R201); script + speech about 0.09 (30 s), 0.2 (2 min), 0.4 (5 min) **E**. A credit costs us about 0.15; the cheapest credit nets 0.283.

| Case | Understand | Plan + chapters | Cut (used only) | Render + speech | **Total (E)** | Time (E, after upload) | Credits today's rule |
|---|---|---|---|---|---|---|---|
| A. 22 x 15 s + 75 photos, 30 s | 22 x 0.003 = 0.07; photos 0.04 | 0.08 | 6 x 0.003 | 0.04 | **0.24** | 4 to 7 min | 1 |
| B. 1 x 16 min + 40 photos, 2 min | lv 0.14 to 0.20; photos 0.02 | 0.13 | 12 x 0.003 | 0.2 | **0.55 to 0.65** | 8 to 13 min | 2 |
| C. 3 x 40 min, 5 min | lv 1.0 to 1.4 | 0.2 | 30 x 0.003 | 0.4 + 0.45 | **2.1 to 2.5** | 15 to 22 min | 5 |
| D. 100 x 15 s + 400 photos, 3 min | 100 x 0.003 = 0.30 (0.1 with the contact-sheet digest); photos 0.02 + chapters 0.25 | 0.1 | 30 x 0.003 | 0.36 | **1.1 to 1.4** | 10 to 16 min (analysis worker concurrency 5 -> 20 needed: 100 / 5 x 13 s = 4.5 min otherwise) | 3 |

* **Cases A and D are under water at today's credits** (A about 1.1x of net revenue, D about 0.7x: 3 credits net 0.85 against 1.1 to 1.4). Cause: understanding cost scales with the number of attachments, the price with the length. See Q2.
* **Deterministic first** (no model): capacity, source shares, splitting at pauses, chaptering by time, near-duplicate removal, the sound rule, the id fix, price and ETA arithmetic, the fallback below. Models are used only for captions, lv timeline/select and the story/director that already exist.
* **Spend to verify (S4):** one real video for A and one for B at most, under the USD 1.00 per-agent cap in `AGENTS.md`; C and D only with the lead's written cap (about USD 2.5 and 1.4).

### 3.6 Price shape (one number, Q2)
Output credits as today (1 per started minute, x multiplier for 4K) **+ understanding**: 1 credit per started 5 minutes of each source longer than 20 s (the lv rule, margins 2.6x to 11x **M**), **+ 1 credit per started 100 attachments above the first 25** (brings A to about 2.4x and D to about 1.6x to 2x of cost). All folded into `credits`; breakdown only in `credits_parts`. Both are knobs. Examples: A = 1 + 1 = 2; B = 2 + 4 = 6; C = 5 + 24 = 29; D = 3 + 5 = 8.

### 3.7 Failure, partial results, idempotency, privacy
* **Fallback, never a hole.** A source whose digest fails or times out gets **deterministic candidates** (evenly spaced windows snapped to scene cuts, <= 15 s, no Transcribe, no model); half of that source's understanding credits are refunded (lv `degraded` rule). A source that cannot be read is left out and listed (`skipped_media`, reasons `unusable`, `gone`, `slow`), its understanding credits refunded in full; the video is made from the rest. Nothing usable at all: the workflow fails and `MarkFailed` refunds everything. Copy never says "safety".
* **Idempotency.** `client_request_id` already makes the video id; the digest job id is `uuid5(video_id, source_id)`; lv work results are keyed by (file fingerprint, pipeline version, parameters), so a retry, resume or "make it again with another text" never pays Transcribe or scenes twice. One credit reservation at Create; the lv-side `lv_reserve` is **not** called in digest mode.
* **Privacy.** My media is never deleted by this flow. Phone originals: 7 days (lv rule) or earlier on delete/cancel. Cut clips are working assets (7 days, the editor re-renders from them). Digests/transcripts 30 days, keyed by fingerprint. The text is safety-checked once; each used cut goes through the vision verdict; kept speech through `intake.check`.

### 3.8 The lv endpoints, pipeline and Android slices: reuse or retire
| Piece | Decision |
|---|---|
| lv stages, state machine, ledger, cost cap, settle, ETA | **Reuse** as the internal "understand a long video" service; add internal start mode `digest` (stops after select; no render; `credits: 0, parent: <video id>`). |
| `/long-videos` customer endpoints | **Keep**, hidden from the apps (API product, and the "summarize" prompt as a possible later feature). Not flipped off; apps stop calling them. |
| `capabilities.long_video`, per-video quote/price, `result.videos[]` UI, notifications for summaries | **Retire from the apps.** `vidup_retired` stays **off**: this design keeps the clip pipeline as the CUT phase; steps 1 to 5 of the retirement plan in `LONG_VIDEO_CREATE_FLOW_BACKEND_2026-11-29.md` are superseded. |
| Android `LongVideoUpload`, `LongVideoPoller`/`Runner` | **Reuse** for the whole-file upload and for polling the ONE video. |
| Android `LongVideoTrimUi`, trim rules | **Reuse** as the optional per-video trim (only >= 15 s). |
| Android `LvComposerRules`, `LongVideoDraft` in Create, `LvPhotosAside`, `LvFootageCards`, `LvLiveBlock`, `LvOptionsSheet`, `lvMode` branches of `CreateScreen`, the separate create queue, `lvBtn` | **Retire from Create.** |
| Old clip UI (`VideoClip.kt` picker and per-clip sound question) | **Retire after S3**, not before. |

**Strings and behaviours to remove from the lv-mode Create** (the designer owns replacements): `lv_photos_aside`, `lv_photos_remove`, `lv_short_video`, `lv_live_main` / `lv_live_sub` / `lv_live_multi_main` ("each summary") / `lv_live_multi_sub`, `lv_hint_*` ("We will summarize it"), `lv_library_hint`, `lv_brief_placeholder` ("What should we look for?") and its chips `lv_brief_ex1..3`, the 600-character counter and "first 300" chrome (keep a silent server clamp), `lv_max_videos`, `lv_no_sound`, `lv_err_too_short`, `lv_err_too_big` ("summarize"), `lv_length_a11y`, `lv_over_*`, the forced "Auto - 30 s" video-mode chip, `lv_opt_lang*` / `lv_opt_mixed*`; behaviours: `photosSent`/`photosAside`, `hidePills`, per-video `chipNotes`, sum-of-videos `total`, `take` (max videos per job), the empty-text special case, routing to `addLongVideos` (`AddPhotosSheet.kt` 109, 122, 159), `lvOn` gating. Photos are never dimmed or excluded because of a video.

## 4. Slices, order, dependencies, interim

### 4.1 Slices
| # | Slice | Effort | Depends on | QA first? |
|---|---|---|---|---|
| S0 | Safety fixes: id regex to `V\d{1,3}` (+ tests with 12 and 40 clips, mocked planner); capacity guard and "everything fits -> all used, else chosen" in `ensure_video_clips` / `clips_missing`; clip quota counts sources (or money), not clips | **S** (1 to 2 d) | the 300 -> 500 change (another agent) | Yes, first |
| S1 | Variable cut length (a knob first, then `start_s`/`end_s` per clip through prepare, mezzanine, analyse, `own_media`, <= 20 s); prepare accepts a whole phone upload and a library id with trim; cache key with `end`; analysis concurrency 5 -> 20 (cost-neutral); sound rule | **M** (3 to 4 d) | R237 (library source, short whole) | Yes |
| S2 | Understand: light digest for short videos; lv `digest` mode (internal), candidates, source shares, splitting, fallback; hook in `V2PrepareStart/Wait/Check`; story accepts `V` entries; CUT step after plan; chunked story above ~150 items (`story_max_tokens`, chapters); unified quote with `credits`, `credits_parts`, `eta`, `capacity`; `left_out_line` | **L** (6 to 9 d, in two parts: S2a digest + cut, S2b chunked story) | S1; lv stack deploy | Yes |
| S3 | Apps: Create unification per R242's design, remove lv mode (3.8), whole-file upload, trim, progress phases, left-out line. Android **M-L**, iOS **M**, web **M** | 3 to 6 d each | S2 contract, **R238** (attach menu UI), R242 | after S2 |
| S4 | Verification: deterministic suites, A and B live (cap), evidence `--manual` | **S** | S2, S3 | QA |

Order: S0 -> S1 (with R237) -> S2a -> S2b || S3 -> S4. R237/R238 do not block S0.

### 4.2 Interim, hours, on top of the old path
The lead switches the lv-mode Create off in the next build (`LV_API_BASE` blank; `lvApi == null` makes `lvOn` false: R), so photos and videos attach together through the old clip path again. Already-installed 479403 builds keep lv mode until updated; the ops switch `stop_long_video` (admin console, about 60 s) turns `capabilities.long_video.available` false for them (R: `lv_plan.capabilities`). I changed nothing. On top of the old path, in this order:
1. **S0 id regex + capacity guard + clip quota** (hours): without it, more than 9 clips are not recognised as the person's own clips (R), and 22 clips are all forced into a 30 s video with no limit.
2. **Longer cut, server-only** (about a day): make `USED_SECONDS` a knob (say 15 to 20), report it as `capabilities.video_upload.used_seconds` and raise `max_bytes`; the Android phone cut already reads `c.usedSeconds` (`VideoClip.kt` 576, 597), and the library `prepare` and the engine follow the record's duration (`MAX_FX_SECONDS`, `vidup_media`, `vidup_analyse`). Result with no app build: each phone video contributes its first 15 to 20 s (one segment), not 5 s. Not done by that: the "first 5 s" notice and the library start picker still show 5 (client constants), long-video understanding, several segments per source.
3. The total cap 500 (other agent) and the clip quota knobs (`video_clips_per_day`) for the owner's account (unlimited accounts: 500 a day already).
What the interim does **not** do: no understanding of long videos (a 16 min video gives its first 15 to 20 s), no digest, no choice of segments by the producer, per-clip sound question stays, a video with many attachments is not capacity-managed beyond the guard, no left-out line.

## 5. Risks and questions for the owner (5)

| # | Question | Recommendation |
|---|---|---|
| Q1 **Sound** | Keep a video's own sound, only the voice-over, or both? | **Both, decided per moment by a rule, plus one switch.** Where people speak: their sound, no narration over it. Elsewhere: narration over low ambient sound. Switch "keep the sound of my videos", default on. Family footage loses its point without the voices; narration over a speaking person is the worse failure. |
| Q2 **Credits** | How are long sources and many attachments priced inside one video? | **One number.** Output credits as today, **+ 1 credit per started 5 minutes of each source longer than 20 s** (lv rule, measured margins 2.6x to 11x), **+ 1 credit per started 100 attachments above the first 25** (cases A and D are otherwise below cost: section 3.5). Both are knobs; shown only inside the one total. Alternative: charge nothing extra on QA and decide with real numbers (no customers yet). |
| Q3 **Source length limits** | You said no restrictions. The lv per-video limits (Free 5 / Pro 30 / Max 120 min) would become the only video-length restriction. Keep, lift, or replace by credits? | **Replace by credits plus a technical bound** (4 h, 20 GB, as My media): the price already pays for the work; Free keeps a small limit because free credits cannot pay for it. The optional trim stays for people who want less. |
| Q4 **Left out, silently** | With 500 attachments in a 30 s or 3 min video most are left out. OK to say it once, after the video ("Your video uses 38 of your 500 photos and videos ..."), and nothing before Create? | **Yes.** The length stays what the person chose (normal chips); a suggestion of a longer length is optional UI text from `auto_minutes` and `capacity`, never forced. |
| Q5 **Retention** | Phone originals stay 7 days in our storage (lv rule), My media until deleted. OK? | **Yes**, with "keep in My media" as a later action on a tile. |

Risks (not questions): understanding cost scales with attachments, not length (Q2); the chunked story is new and unverified at 400 to 500 items (a failed chapter falls back to mechanical grouping, never a failed video); 4K60 HEVC 16 min is not measured end to end (cut, lv, upload time); Transcribe is 72 % of lv cost, so a "no speech needed" visual-only digest is the first cost lever; a silent 8 s beat in a 30 s video may feel slow (check on QA); analysis worker concurrency must rise before 100-video requests; iOS and web have the 5 s limit today and need S3 too.

## 6. Verification record
Design only. Read: AGENTS.md, `docs/LONG_VIDEO_*`, `CLIPS.md`, `CLIP_LED_PLANNING`, `MANY_PHOTOS`, `MEDIA_VIDEOS_RAW`, `MEDIA_LARGE_VIDEO_UPLOAD`; code in `common/vidup*.py`, `common/lv_plan.py`, `lambdas/lv/*`, `engine/plan.py`, `engine/curate.py`, `engine/own_media.py`, `engine/v3/stages.py`, `engine/pipeline.py`, `engine/audio.py`, `sf_launcher.py`, `prepare_media.py`, `vidup_stack.py`, Android `VideoClip.kt`, `LongVideoComposer.kt`, `CreateScreen.kt`, `ComposerViewModel.kt`, `AddPhotosSheet.kt`, `strings_longvideo.xml`; the owner's screenshot (build 479403). Spend: USD 0.00. No AWS call, no switch changed.

## 7. Addendum: the person's media is an asset for ANY scene (30 Nov 2026, branch `one-flow-addendum`)

**Owner (30 Nov, verbatim):** "The whole point about uploading videos and photos is that the producer can produce ANY video. Maybe a video with the animated cartoons, and it's projecting that other video inside another square. The whole point is full freedom, full imagination. In the end the prompt of the user is what directs what to do with the videos or the images. Or if I want to mix my videos with other media videos. Anything should be possible."

Design only, USD 0, no code. Same labels (**M**, **E**, **R** = read in code, not executed). Sections 1 to 6 stand; this section widens section 3: a moment or a photo is not "a clip scene between photo scenes", it is an asset the producer may place in a **media slot** of any scene type and look.

### 7.0 Three findings that decide the work

| # | Finding (R) | Where | Consequence |
|---|---|---|---|
| F1 | **Attaching any photo or video forces the look to `real`.** `if look != "real" and (media_count > 0 or deck): applied, reason = "real", "own_photos"`; the words-based resolver also drops whiteboard and cartoon when `photos`. | `common/look_choice.py` 174, `common/looks.py` 188 to 200 | "Cartoon friends watch my videos" is impossible today whatever the engine can draw. The gate is the first thing to change. |
| F2 | **A beat may already carry the person's ids on ANY scene type** (`beat["media"]` is in the beat-sheet schema whenever media is attached), **but only six types honour them**: `image`, `gallery`, `clip`, `photo_frame`, `chapter_card`, `photo_collage` (`overlay_media`). On any other type the ids are ignored without a word. | `engine/v3/stages.py` 263, 832 to 852 | The director's side of a media slot exists. What is missing is code that places the id in each element, not a prompt rule. |
| F3 | **Every scene can already read clip frames**: `SceneCtx.resolve_clip(key)` is given to every `draw`; a windowed clip drawing exists (`_draw_clip_framed`, the 4K "card"); the mixer takes `props.clip_audio` from any timeline scene, whatever its type. The cartoon stage already has a **board rectangle** per backdrop, shape and cast (never behind a character, above the caption band), and the presenter already draws a picture into it (`_draw_picture`). | `scenes/base.py` 25, `scenes/viz_scenes.py` 715, `pipeline.py` 100, `stage_plan.py`, `scenes/elements/presenter.py` 600 | A video inset on the cartoon board is a small change: frames instead of one image in a rectangle that is already safe. |

### 7.1 What the engine can do today with own photos and own clips

| Look / scene type | Own photo | Own video | How today, or why not (R) |
|---|---|---|---|
| Real: `image` | yes | no | full frame; shown whole over a blurred copy when a crop would lose too much (`contain`), crop centre from `focus_point` (a contrast heuristic, not a face detector) |
| Real: `gallery` | yes, 2 to 6 | no | photo ids only (`props.photos`) |
| Real: `photo_frame`, `photo_collage` (3 to 9), `chapter_card` | yes | no | `_photo_kit`: ids must be photo ids (`K.photo_id`, `K.id_list`), assets come from `ctx.media_items` and `resolve_image`; a cell is filled only when its shape is close, else the photo is shown whole ("no face is ever cut off") |
| Real: `clip` | no | **yes**, full frame | `fit` = fill / fit (whole, over a blur) / card (own size, never enlarged) from `vidup.placement_rule` (fill only when enlargement <= 1.5x and crop loss <= 35 %); effects start / freeze / reverse / loop; own sound ducked under the narration; first 5 s only; ids `V1` to `V9` only (section 2.1) |
| Real: `annotated_image` | no | no | stock only (`image_query`; its `prepare` calls `make_photo` without the person's items) |
| Real: `title`, `bullets`, `stat`, `quote`, `chart`, `diagram`, `timeline`, `kinetic_text`, `checklist`, `steps`, `map`, `table`, `dialogue`, `headline`, `icons` and the other data types | no | no | no picture input at all: they draw on the theme background |
| Cartoon: `presenter` (the only narrated type on the cartoon menu) | no | no | has a picture slot on the board (`image_query` -> stock photo, `_prepare` passes `media_items: []`), plus card points, a chart or a hand-drawn board. No own-photo prop, no clip path. And F1 keeps the look from being cartoon at all once media is attached |
| Cartoon: `vector_scene` | no | no | catalog art only (`catalog_id`) |
| Whiteboard: `whiteboard` (the only type on its menu) | no | no | items are `draw`, `write`, `chart`, `mark`, `connect` on a cell grid; no picture item; F1 as well |
| Decks: `slide` | n/a | n/a | the deck's own pages |

Also true today: stock and own footage **can** share one real-look video (`clip` beat with an id = own, without = stock; `own_media_only` turns stock off). But any own media sets `own = photos or video_assets` in `director.direct`, which switches off web escalation, the grounding check and script extension and adds the `photo-memories` skill (R184, done to stop research taking over a personal video). So "explain volcanoes with my field clips plus research" is weakened today.
**Where a video inset is impossible today and why:** everywhere except the full-frame `clip` scene, because no other element reads a clip key, `beat_handler` prepares the person's clip only inside `make_clip` (scene type `clip`), `timeline` sets `clip_audio` only for that type, and `overlay_media` drops the id. None of these is a renderer limit (F3).

### 7.2 Target: one media slot model

**Rule: any scene element that can show an image can show a person's photo or a moment of a person's video.** One helper (`scenes/media_slot.py`, new) draws a slot; elements declare slots; the placement of ids stays in code.

| Part | Design |
|---|---|
| Slot | `{rect (from the element's own layout), source: P# | V# | stock query, fit, frame, sound}`. An element declares `media = {"slots": n, "kinds": ("photo", "video")}` on its `Element` record; `overlay_media` becomes generic: it fills the declared slots from the beat's `media` ids in order (photo ids to photo-capable slots, video ids to video-capable ones) and leaves the rest of the props to the model as today. |
| How the director is told | No new prompt rules. (1) The catalogue entries it already reads (`P#` caption, `V#` digest with length and speech). (2) The scene menu lines are generated from the registry, so a type with a slot says so in its own line (data from `Element.media`, not a written rule). (3) The existing `media` field of a beat carries the ids. The person's prompt decides the look and the use; nothing forces "photo story" except the absence of any wish. |
| Look gate (F1) | A look the person chose or asked for in words is kept with media attached; `own_photos` stops being a reason to change it. With no wish, media still gives the real look (today's behaviour, the photo story). |
| Fit | The existing rule, applied to the slot's rectangle instead of the frame: `fill` only when enlargement <= 1.5x and crop loss <= 35 %, else `fit` (whole, over a blur or the slot's own mat), else `card` at native size. **Insets default to `fit`: nothing is cropped, so no face is cut.** |
| Frame style | From the look, not the model: cartoon board = a screen or board with a border in the backdrop's palette; whiteboard = a taped photo; real look = the existing polaroid / matte / rounded styles. |
| Sound | Section 3.2 rule per slot. At most ONE slot with sound per scene. A moment with speech: nobody narrates or talks over it (cartoon characters react before or after, in their own beats). |
| Duration | A video slot plays its moment once (2.5 to 20 s), holds the last frame, never loops (existing rules). The scene lasts at least the moment when the moment has speech; otherwise the narration decides and the moment is trimmed from its end. |
| Stock and own together | A slot's source is an id or a stock query, so own and stock footage mix inside one video and inside one split scene. `own_media_only` still forces own. The research and grounding machinery follows the REQUEST (a topic to explain keeps it; a personal story does not), not the mere presence of media: this needs care, R184 fixed a real failure in the other direction (risk R-a). |

**Deterministic guards (pure functions, tested without a model):**

| Guard | Rule |
|---|---|
| Aspect and crop | `placement_rule` on the slot rectangle (numbers above). Never upscale beyond 1.5x. |
| Faces | There is no face detector in the engine today (only a top-leaning crop, `_photo_kit.cover(focus=0.38)`, and `focus_point`). Until one exists, any slot smaller than the frame uses `fit`; a full-frame crop keeps today's rules. Optional later: a subject box per photo from the catalogue answer (data, one field). |
| Text and faces | No text is ever drawn inside a slot's rectangle; captions keep their band; a title over full-frame media sits on the existing bottom scrim. Slots never enter the caption band (the cartoon board rectangle already guarantees it). |
| Size | A video slot is at least 30 % of the frame's width; below that the slot shows a still frame of the moment. |
| How many | At most 2 moving slots in one scene, at most 1 with sound, at most 4 photos + 1 video in a collage (**E**, set by the benchmark in M4). |
| Ids | Only this video's own assets (the existing prefix check on `clip_asset` / `audio_key`); the vision verdict on every cut that is shown (section 3.1). |

**Render cost and time of insets (E unless marked):** a full-frame clip scene costs 57 ms per frame on a laptop and about 190 ms on Lambda **M** (`docs/CLIPS.md`). An inset adds one JPEG decode and one resize per frame per slot on top of the host scene: about 10 to 25 ms on Lambda, so roughly +5 to 15 % on the chunks that have an inset; memory +3.3 MB per second of 720p footage **M** per slot (a 20 s moment: about 65 MB; less if frames are stored at slot size). Render money about +USD 0.005 to 0.015 per minute of video with insets, on about 0.09 per minute at 1080p. The host cost of a presenter scene per frame is not in any record I found: M4 measures it. No change to chunking, the 10-minute chunk limit, or finalize.

### 7.3 Slices added to the plan

| # | Capability | Effort | Lands with | Notes |
|---|---|---|---|---|
| M0 | `media_slot` helper; **cartoon board shows the person's photo or video** (presenter `photo` / `user_clip` on the board rectangle, sound through `clip_audio`); look gate keeps a chosen cartoon look with media; generic `overlay_media` for declared slots | **S** (2 to 3 d) | S1 (works with today's 5 s clips, better with S1's 20 s) | **Cheapest visible win.** Uses the stage plan's board rectangle as is. |
| M1 | Video in the photo types: `photo_frame`, `gallery`, `photo_collage` (one moving tile), `chapter_card` and `title` over the person's video with the scrim | **S-M** (2 to 4 d) | S1 | real look; no layout change, the tile is a slot |
| M2 | **Explainer inset and split screen**: `bullets`, `stat`, `quote`, `checklist`, `steps`, `kinetic_text` with a side slot; a two-slot split (own + own, or own + stock); menu lines generated from the registry; research follows the request, not the media | **M** (4 to 6 d) | S2 | each element needs a second layout (text beside a slot) in 4 aspects |
| M3 | **Whiteboard pinned media**: a new solid item kind (`pin`) in the board layout (boxes, collisions and marks already handle `chart` solids); look gate for whiteboard | **M** (3 to 5 d) | after M2 | arrows and marks can point at the pinned photo |
| M4 | Guards and numbers: slot placement tests (pure), render benchmark of insets on one chunk, ONE real QA video (cartoon + two own clips, cap USD 1.00) | **S** | with M0, repeated after M2 | evidence by `record_test_run.py --manual` |
| M5 | Later, not planned now: a screen prop inside catalog `vector_scene` art, picture-in-picture over stock footage, per-slot effects (zoom to a face, freeze and annotate), generated scenes around the person's media | **L** | after S4 | needs art work per backdrop or a subject detector |

Order with the earlier plan: S0 -> S1 + **M0** + **M1** -> S2 + **M2** -> **M3** -> S3/S4 with **M4**. R242 should know from M0 on that the look picker stays enabled when media is attached.

### 7.4 Acceptance examples

| Prompt | What the producer should be able to do | Possible after |
|---|---|---|
| "Cartoon friends watch my trip videos on a big screen and comment" | cartoon look kept; 2 or 3 characters on a backdrop; the board rectangle plays moments of the videos; characters talk between moments, never over a moment with speech; photos on the same screen | **M0** with short clips (first 5 to 20 s); moments from long videos after S2 |
| "Explain about my trip" (photos and clips of any length) | real look; chapters from the catalogue and digests; clips with their sound, photo collages, titles; several moments from one long video; left-out line | today for up to 9 clips of 5 s; S0 for many; S1 for 20 s; **S2 for any length** |
| "Summarize this 2-hour talk" | a particular case of the same flow: the digest gives candidates, the producer keeps the moments that carry the talk in the speaker's own sound, with a title, bridges of narration and a closing card | **S2** |
| "Mix my surf clips with stock ocean footage and a title" | own and stock `clip` beats in one video, a title card; later a title over the clip and a split screen | today in part (9 clips, 5 s, title card); S1 for longer clips; title over video **M1**; split screen **M2** |
| "A whiteboard lesson about volcanoes using my field photos" | whiteboard look kept; photos pinned on the board, arrows and labels pointing at them; research kept | **M3** (and the research switch from M2) |
| "My photos as a collage while the fox tells the story" | cartoon look; the board shows one photo per beat (M0) or a collage inside the board (M2) | **M0**, richer after **M2** |
| "Three tips for surfing, each with one of my clips beside it" | explainer look: `bullets` / `steps` with a side slot playing the clip, sound low under the narration | **M2** |

### 7.5 Risks added
* **R-a (quality):** turning research and grounding back on when own media is attached can bring back the R184 failure (research took over a personal video). It must follow the request's kind, tested on the saved Mattia plan fixture before any live call.
* **R-b (look gate):** released apps disable or reinterpret the look picker when media is attached; the server change is safe (it only stops overriding), the apps need R242's design.
* **R-c (legibility):** an inset under 30 % of the frame is hard to read on a phone; the size guard and the 9:16 layouts ("board above the heads" in tall frames) decide whether cartoon + video works in vertical videos. Check stills first (free), then one video.
* **R-d (render):** the inset cost is an estimate until M4; two moving slots in 4K is the case to measure before allowing it.
* **R-e (expectation):** "anything should be possible" is met by slots in every look, not by free composition (M5). Say so to the owner with the acceptance table.

Read for this addendum: `engine/scenes/__init__.py`, `registry.py`, `viz_scenes.py`, `elements/presenter.py`, `photo_layouts.py`, `_photo_kit.py`, `people_media.py`, `vector_scene.py`, `whiteboard.py`, `engine/stage_plan.py`, `stand_zone.py`, `whiteboard/spec.py`, `v3/stages.py`, `v3/schemas.py`, `v3/prompts/menu.py`, `v3/director.py`, `common/look_choice.py`, `common/looks.py`, `common/own_media_only.py`, `common/vidup.py`, `engine/timeline.py`, `engine/pipeline.py`. Nothing was executed; spend USD 0.00.
