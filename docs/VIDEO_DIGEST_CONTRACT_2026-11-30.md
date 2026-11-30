# The video digest: understanding a source video in a few tokens (R247, contract for the engine, 30 Nov 2026)

**Status: DEPLOYED TO QA (stack `videomk-qa-lvd`) and the live check DONE (30 Nov, section 12: USD 0.186).** The text below was written offline; where the live check measured something, section 12 says so, and two points changed: the speech gate (it said YES to running water; now needs pitched runs, fix in branch `video-digest-live`, NOT yet deployed) and `header.language` (now `""` when nobody speaks, same branch). Labels: **M** measured by an earlier record in `docs/`, **L** list price, **E** my estimate, **F** measured on the golden fixtures (built by the real planner functions with canned descriptions), **R** read in code, not executed.

**Owner requirement (30 Nov 2026, the standard for this document):** "The whole point of the summary of the videos, and having a summary in text format, is for the LLM to understand what the video is about, what each scene of the video is about, and then to pick and choose, cherry-pick what it wants, and then merge it with the other videos, or compose it, or scale it down. That's all the composition the director will do." And: "to understand a video that is 2 hours long in just a few words, a few tokens." Design: `docs/ONE_FLOW_PHOTOS_VIDEOS_DESIGN_2026-11-30.md` sections 2.2, 3.1 (UNDERSTAND), 3.4, 3.5, 3.7, 3.8.

## 0. What it is, in ten lines

* An **internal service**, no HTTP route, no app, no render, no per-job customer price, no credits. One function (`videomk-<stage>-lvd-api`) that the main stack's planner/launcher functions invoke directly (the mirror of how the lv stack invokes the launcher). Python client for the caller: `common/digest_client.py`.
* **Input:** one source video, any length from a second to 4 h, up to 20 GB: a **My media item** (read in place, R237 rules) or an **lv upload** (`orig/<user>/<id>`). **Output:** a compact **text digest** (JSON) stored in S3 under the person's own prefix and returned **by reference** (signed link) or inline cut to the caller's token budget.
* A digest = a **header** (length, sound, seconds of speech, language, a gist of about 80 tokens) + **candidate moments** of 2.5 to 20 s, each with what is **seen** (always, also with no sound), what is **said** (a short snippet), a score, a reason and a poster frame. Oversampled: more moments than a video will use.
* **Deterministic first:** scene cuts, the pause map, the windows, near-duplicates, quality, the pool, the final selection, the token budget are code. Models only describe frames (contact sheets of 10 through the small vision model, about USD 0.00004 a moment), write ONE gist per source, and read the safety sheet.
* **No speech, no Transcribe:** each chunk's audio goes through a cheap deterministic gate (numpy, 0.2 to 0.3 s per 10 minutes; it needs PITCHED RUNS, see section 12 for why); a Transcribe job starts only when there is speech (Transcribe is 72 % of an lv run, **M**).
* **A source of 20 s or less** is a *light* digest: ONE moment (the whole clip), ONE model call, no scene pass.
* **Cached 30 days** per person and exact bytes: a second video from the same source costs **0 for understanding** (a table read and a launcher lookup). Concurrent identical requests join one run; a start is idempotent.
* **Bounded:** 8 digests at once (global), a daily USD ceiling (global and per person) reserved before queueing, a hard cost cap per digest on its job row, one bad file never fails a batch of 500.
* **Safety:** the clip path's own verdict (small model, bigger model confirms) on a sheet of frames BEFORE anything paid; a refused source is reported with its reason and cached as refused; the words said go through the create flow's text check.
* **Privacy:** everything of a digest is under `dg/<user>/<digest>/`: 30-day lifecycle, one prefix for account deletion (wired), no text in the table rows.

## 1. The digest document (`vmk.digest.v1`)

```json
{
 "schema": "vmk.digest.v1", "version": "dg1", "digest_id": "dg829de330107146264c296f0151ae43",
 "source": {"kind": "library|upload", "ref": "<library item id | upload id>"},
 "header": {"duration_s": 960.4, "has_audio": true, "has_speech": true, "speech_s": 9.2, "language": "en",
            "gist": "A day trip along a Mediterranean coast: ... Almost no one speaks.", "kind": "full|light",
            "width": 1920, "height": 1080, "degraded": false, "moments": 12, "moments_stored": 12, "tokens": 378},
 "moments": [{"id": "m1", "start_s": 82.0, "end_s": 91.43, "what_is_seen": "a narrow cobbled street with laundry hanging overhead",
              "what_is_said": "", "has_speech": false, "score": 0.74, "why": "a view worth showing",
              "poster_key": "dg/<user>/<digest>/poster/m1.jpg"}],
 "created_at": "2026-11-30T03:24:26Z", "expires_at": "2026-12-30T03:24:26Z",
 "params": {"light_max_s": 20.0, "moments_cap": 12, "target_moment_s": 10.0},
 "speech": {"chunks": 2, "chunks_without_speech": 1, "gate": [...]},      "cost": {"c_digest_usd": 0.043, "transcribe_usd": 0, ...}
}
```

| Field | Meaning |
|---|---|
| `header.has_speech`, `speech_s` | speech was found; the seconds of it in the whole source (two comments in a trip video say 9, a talk says 6,000: `has_speech` alone cannot tell them apart) |
| `header.language` | the language people speak (`""` when nobody does) |
| `header.gist` | what the source is about, at most 300 characters (about 80 tokens); for a light clip, the model's one-line description |
| `header.kind` | `light` = a source of at most 20 s, ONE moment of any length; `full` = moments of 2.5 to 20 s |
| `header.degraded` | a model call failed (no retry, by the spend rule): some moments fall back to a plain description and the structural score; **never an empty digest** |
| `header.moments_stored`, `moments` | stored vs shown (a `view` cut to a budget says both); `tokens` is the real count of `render_text` of what is shown |
| `moment.start_s, end_s` | seconds in the SOURCE, 2.5 to 20 s, boundaries snapped to pauses and sentence ends where there is speech (R213 pause map, R231 word gaps and sentence ends: `lv.cutlist.snap_boundary`), to scene cuts or even points where there is not |
| `moment.what_is_seen` | at most 12 words from the sampled frames; **required, also with no sound** (a silent trip video must still be understood) |
| `moment.what_is_said`, `has_speech` | at most 14 words of what is said inside the moment (words taken in proportion to the overlap: the transcript keeps no word times); `has_speech` = speech covers at least 20 % of the moment |
| `moment.score` | 0..1: the model's interest (1..5) 70 %, the structural prior (speech, clean start and end, length) 30 % |
| `moment.why` | at most 8 words, from the gist call, for the kept moments |
| `moment.poster_key` | the frame, JPEG 640x360 (360x640 for a portrait source), same bucket; the signed link comes with `get` |

**What the producer reads** is `lv.digest.render_text(digest)`: one header line and one line per moment, e.g. `m3 252-258s speech | seen: ... | said: "..." | why: ...`. Token counts use the repo's 3.5 characters a token. **Budgets:** a moment is about 40 tokens on average (a moment with no speech under 30; at most about 60 by this rule, 12 + 14 + 8 words); a header about 90.

| Source | Moments stored | Tokens **F** | The raw transcript would be |
|---|---|---|---|
| 12 s phone clip, a child at a birthday table (`tests/fixtures/digest/phone_clip_12s.json`) | 1 (light) | 68 | 30 words |
| 16-min trip video, 9 s of speech (`trip_16min_silent.json`) | 12 | 378 | 12 words |
| 2-hour talk, speech all the way (`talk_2h.json`) | 29 | 1,672 (about 1,300 when a third of the moments have no words) | about 40,000 tokens (19,000 words, R211) |

**The stored digest is the full one; the budget is applied at READ time** (`get` with `inline`, `max_moments`, `max_tokens`): the cache never depends on the caller's budget. The view keeps the best-scored moments that fit and returns them in time order; the real count of the shown text is the one that is under the limit. Stored caps: moments by length `clamp(round(2.5 x sqrt(minutes)) + 2, 3, 48)` (1 for a light source; 4 at 1 minute, 8 at 5, 12 at 16, 29 at 2 hours, 41 at 4 hours), and a stored token cap of 3,200 (`DIGEST_STORE_TOKENS_MAX`). **Suggested split of the planner's budget** (design 3.3 and 3.4: at most 20,000 tokens of digests in the story call): weight each source by `sqrt(min(minutes, 60))`, give it `20,000 x w / sum(w)` as `max_tokens`, at least 60 for a light clip.

The golden files are built by `tests/digest_fixture_maker.py` (the real windows, pool, selection, tokens and document, canned descriptions in place of the model) and `tests/test_lv_digest_fixtures_r247.py` fails when the algorithm changes.

## 2. The API (a direct Lambda invoke; `common/digest_client.py` is the Python side)

Event `{"op", "user_id", ...}`, `user_id` = the verified account (the caller's own: the digest function trusts it exactly as the launcher's `lv_*` operations do; an HTTP-shaped event is refused). Answers `{"ok": true, ...}` or `{"ok": false, "code"}`; never an exception for a bad request.

| op | request | answer |
|---|---|---|
| `start` | `sources: [{ref, library_item_id \| upload_id, duration_s?}]`, 1 to **500** | `results[]` (same order) + `summary {sources, new, cached, joined, errors, paused, est_usd}` |
| `status` | `digest_ids: [...]` up to 500 | `results[]`, one per id |
| `get` | `digest_ids`, `inline?` (up to 100), `max_moments?`, `max_tokens?` | `results[]`: with `inline` the digest itself cut to the budget, else `digest_key` + a signed `url` (valid 3,600 s) to the full stored digest |
| `estimate` | `sources: [{ref, duration_s, has_audio?}]`; R254: a source may name `library_item_id` or `upload_id` (resolved like `start`, the caller's own only) | per source `{light, moments_cap, cached, charge_usd, typical_usd, max_usd, ...}` and a total (with `charge_usd`); **no side effect**. R254 `cached: true` = a start would be answered from the cache (a ready digest that has not expired), `charge_usd` 0 then; a source with only `duration_s` is not known to the cache (`cached` false). The quote uses it for the ETA |
| `purge` | `digest_ids \| ref \| all: true` | `{digests, files, skipped_running}`: for "delete this video from My media" (call it with the item id as `ref`) and for support |

**A `start` result** (per source): `{ref, digest_id, status, stage, pct, light, cached, action, est_usd, charge_usd, ...}`. `action` is `started | restarted | joined | cached | refused | failed`. `charge_usd` is what THIS request will cost (the estimate for a new run, **0 for a cache hit or a join**); a `ready` result carries `moments`, `tokens`, `has_speech`, `language`, `duration_s`, `expires_at`, `degraded` and `cost` (**c_digest**: `c_digest_usd`, `transcribe_usd`, `transcribe_seconds`, `bedrock_usd`, `compute_usd`, `model_calls`, `images`, `tokens_in`, `tokens_out`: what the digest really cost when it was made, charged to nobody here: **the caller attributes it to the video row**). No answer carries a bucket, a storage key of a source or a model name.

**Ownership, exactly R237:** a library item is looked up by the main stack's launcher (`lv_library_item`) in the CALLER'S partition; an upload must be `orig/<user>/<id>` of the lv upload bucket (the key is rebuilt from the account, never taken from the request). Another person's source, a missing one, a deleted one and a failed one all answer `not_found` with the same two fields (`ref`, `status`). The key is checked again in EVERY stage (`lv_handlers.src_bucket`), and `status`/`get`/`purge` of another person's digest id is `not_found`. The API function has **no right on the media bucket**.

**Who may call:** the API function's resource policy names only the roles of the main-stack functions in `-c lvdCallers` (function names, default the launcher; resolved to roles at synth). The planner function that will call it must be added there (one redeploy of the lvd stack). The caller sets `DIGEST_FUNCTION=videomk-<stage>-lvd-api` in its environment.

**Per-source and per-call codes**

| `status` / `code` | Meaning | What the caller does |
|---|---|---|
| `queued`, `running`, `ready` | normal; `stage` is `probe, screen, chunks, merge, describe, finish, done` | poll `status` (5 s or more); `ready` then `get` |
| `failed` + `code`, `retryable` | a stage failed (`States.TaskFailed`, `DigestCheckFailed`, a Lambda error): `retryable` true while attempts are left (3 in all, never sooner than 120 s after the last failure) | `start` again later, or plan without it |
| `refused` + `reason` | the safety reading refused the source (`policy:<category>` or `policy:unsure`) or the words were blocked (`DigestBlocked`): terminal, cached as a result | leave the source out, say nothing about "safety" to the person |
| `not_found` | not yours, missing, deleted, failed or rejected in My media | leave it out |
| `not_video` / `not_ready` (+`retry_after_s`) / `unreadable` | a photo / still being added or analysed / no picture or under a second | leave out / retry / leave out |
| `too_long` (+`max_s` 14,400) / `too_big` (20 GB) | over the technical bounds | leave out, or trim before |
| `invalid` | malformed source (both ids, neither, bad id) | a bug of the caller |
| `paused` + `reason` `daily_ceiling_global` \| `daily_ceiling_user`, `retry_after_s` | the day's money ceiling would be passed; nothing was queued; a ready digest is still served | plan without it |
| `expired` | the 30 days passed | `start` again |
| `error` | unexpected, logged | carry on without |
| call level: `bad_request`, `too_many_sources` (max 500), `too_many_inline` (max 100), `stopped` (the ops switch `stop_video_digest`), `error`; `DigestUnavailable` from the client when the function cannot be called or answers off-contract | | **never fail the video for the digest**: the producer plans from what it has |

## 3. How a digest is made (stages, one execution per source)

```
start -> row (idempotent, conditional) -> day's money reserved -> SQS queue -> STARTER (a free global slot? start the execution)
probe (facts, chunk plan, 4 h / 20 GB) -> screen (9 frames on ONE sheet -> the clip path's safety verdict, before anything is paid)
 -> chunks, 4 at a time:  scene pass (not for a light clip)  ||  audio -> speech GATE -> Transcribe only when there is speech
 -> merge (scenes, transcript, pauses) -> describe (windows, pool, frames, sheets, posters) -> finish (gist, text check, the document, the row)
 any failure -> fail: the row says why, the slot and the day's reservation are given back
```

* **Windows (deterministic, `lv.digest.plan_windows`).** Every scene is cut into windows of about 10 s at the best boundary near each even point (a sentence end, else a scene cut, else a pause, else the even point: `lv.entries.split_points`, R231), a piece under 2.5 s joins its neighbour, then every shared boundary that falls inside a spoken word moves to a pause within 6 s (`lv.cutlist.snap_boundary`: R213 pauses, R231 word gaps and sentence ends), and a window that grew over 20 s is cut evenly. A silent single-shot hour is 360 even windows; a talk is cut where sentences end (tested: at most 5 % of boundaries inside speech on data with only segment-end pauses; real word gaps do better, **R**).
* **Pool and final selection.** At most `3 x cap` (150) windows are looked at with a model: the best structural prior of each of that many equal parts of the video (a 2-hour source is seen from start to end). After the description: excluded and near-duplicate moments (dHash within 5 bits, plus the model's own `similar`) go, poor quality goes while at least 3 good remain; then half of the cap is the best moment of each part of the video (coverage) and the rest the best overall, at least 20 s apart, ties broken by distance from what is kept.
* **Frames.** One accurate seek each (ranged reads of the original, nothing downloaded), 4 at a time: the middle for a window of 10 s or less, 30 % and 70 % above 10 s, 15/50/85 % for a light clip. Sheets of 10 cells at 1568 px, cells 16:9 (9:16 for a portrait source), numbered.
* **Model calls (Bedrock, injected and replayable):** the screen (Haiku first, Sonnet confirms a sure unsafe verdict), one **Haiku 5.5** call per sheet of ten cells (`digest_describe`), ONE **Sonnet 5.5 low** call for the gist and the `why` of the kept moments (`digest_gist`), up to two small text-check calls over sampled transcript slices. Roles in `common/model_roles.py` (`DIGEST_DESCRIBE_MODEL_ID`, `DIGEST_GIST_MODEL_ID`). **No retry on a paid call**: a failed sheet or gist leaves a degraded but valid digest.
* **Idempotent stages.** `screen`, `describe` and `finish` skip when their result exists (a redrive pays nothing twice); Transcribe results are cached by chunk key.

## 4. Cache and idempotence

| Rule | Value |
|---|---|
| Key | `digest_id = "dg" + sha256(version, account, kind, ref, ETag, size, length)[:30]`: per person (never shared), per exact bytes (a re-upload to the same key changes the ETag), per pipeline version (a change of algorithm or prompts bumps `VERSION` and reuses nothing) |
| Window | 30 days (`DIGEST_CACHE_DAYS`, `-c lvdCacheDays`): the `dg/` lifecycle rule and the row's `expires_at` (the row's TTL is 32 days) |
| Start | one conditional `put` per digest: the first caller creates, the others **join**; a ready digest is a hit; `refused` is cached; `failed` restarts at most 3 times in all, at least 120 s apart; an expired one is built again |
| Money | the worst case of a NEW run is reserved before it is queued; a hit, a join, a refusal or a refused restart reserves nothing; settled to the real cost when the run ends |
| Concurrency | tested: 16 parallel `start`s of one source make ONE queue message and ONE reservation |

## 5. Costs and timings

Unit prices: Transcribe USD 0.006 per audio minute (**M**, billed per chunk with a 15 s floor); Haiku 5.5 USD 0.10 in / 0.50 out per million tokens, Sonnet 5.5 USD 2 / 10 (**L**, `engine/llm.py`); compute at the 6 GB Lambda list price with the lv calibration (2.25x, **M** R213). `typical` assumes there is speech whenever there is sound (the quote to use); `max` is what the daily ceiling reserves. **Nothing below is measured on a real digest yet (E): the live check replaces it.**

| Case | Moments / pool | Typical | Speech-free typical | Hard cap (row) | Time (E) |
|---|---|---|---|---|---|
| 12 s clip (light) | 1 / 3 frames | USD 0.0050 | 0.0035 | 0.054 | 15 to 25 s (about 60 s when it has speech: the Transcribe job) |
| 45 s video | 4 / 12 | 0.033 | 0.029 | 0.065 | 1 to 1.5 min |
| 10-minute talk | 10 / 30 | 0.094 | - | 0.25 | 2 to 3 min |
| **16-minute trip, little speech** | 12 / 36 | **0.038** (0.134 if the gate wrongly says speech) | 0.038 | 0.37 | 1.5 to 2.5 min |
| 30 minutes | 16 / 48 | 0.226 | 0.046 | 0.65 | 3 to 4 min |
| **2-hour talk** | 29 / 87 | **0.81** (Transcribe 0.72 = 89 %) | 0.09 | 2.45 | 6 to 8 min |
| 4 hours | 41 / 123 | 1.60 | 0.15 | 4.85 | 10 to 14 min |
| 100 clips of 6 to 20 s | 100 x 1 | 0.50 (all with speech) | 0.35 | - | 4 to 6 min without speech, 10 to 14 min with (8 at a time; the Transcribe job of a clip takes about 30 s) |

Cost per part for the 2-hour talk (E): Transcribe 0.722 (M: 7,222 billed seconds in R211), model 0.030 (safety sheet 0.002, 9 sheets 0.004, gist 0.02, text check 0.004), compute 0.062. Against the lv run on the same source (M: 1.004) the digest is 0.81: no timeline windows, no selection, no render. **A silent 2-hour video costs about 0.09**: the gate removes 89 %.

Time model (E, from the R211 stage table, **M**): a chunk (scene pass in parallel with its Transcribe job) takes about 66 to 84 s; 4 chunks per digest at a time make a 2-hour source 3 waves (about 225 s); merge 3 s; describe about 60 to 90 s (87 seeks, 4 at a time, 9 sheets, 4 at a time); finish about 15 to 25 s (the gist call); the safety sheet and the probe about 10 s.

## 6. Limits, concurrency, money (the numbers)

| Resource | Number | Where |
|---|---|---|
| Digests running at once, all accounts | **8** (`DIGEST_MAX_ACTIVE`, `-c lvdMaxActive`) | the starter takes a slot with a conditional write; the rest wait in the queue (the starter waits up to 12 s for a slot before it sends a message back; 60 s visibility; 500 redeliveries, about 8 h, then the dead-letter queue and its alarm) |
| Chunks of one digest at once | 4 | state machine Map |
| Scene-pass Lambda (`...-lvd-scenes`) | reserved **32** = 8 x 4, so a normal load never throttles; a throttled call retries 8 times over about 8 minutes | `lv_digest_stack.py` |
| Transcribe jobs at once | at most 32 (8 x 4), only for chunks with speech; the R211 run had 10 at once without a throttle (**M**) | the gate |
| Bedrock calls at once | at most about 40 (8 digests x 4 sheet workers + the gist calls); throttling is not measured (**risk**) | `digest_passes.describe_pass` |
| API function | 500 sources per call, 8 resolution threads, 120 s timeout: 500 library lookups about 10 to 15 s (E; one launcher call each, a batch operation of the launcher would be faster) | |
| Daily money ceiling, all accounts | USD **5.00** (`DIGEST_GLOBAL_DAILY_USD`, `-c lvdDailyUsd`); the owner can LOWER it at run time with a number `digest_global_daily_usd` in the `ops:switches` item of the flags table (it can only restrict; 0 = none) | `digest_store.reserve_budget` |
| Daily money ceiling per person | USD **3.00** (`DIGEST_USER_DAILY_USD`, `-c lvdUserDailyUsd`) | same |
| Hard cap of one digest | 0.05 + 0.02 per source minute, on the job row: a paid step that would pass it is not started (`CostHardCapExceeded`, terminal) | `lv.jobs.RowLedger` |
| Kill switch | ops item `stop_video_digest` = true: `start` answers `stopped`; status and get keep working | `lv_digest_api` |
| Limits of a source | 4 h, 20 GB, at least 1 s | probe |

## 7. Safety and privacy

* **Screen before spend.** Up to 9 frames spread over the source on one sheet, judged by `common/vision_policy.verdict` (moved unchanged out of `vidup_analyse`, which re-exports it: the clip path and the digest use ONE prompt and ONE rule). A confirmed policy verdict is recorded against the account like a stopped upload; `policy:unsure` refuses without a record; a check that could not run is a temporary failure, not a refusal. The describe pass also drops moments the model flags (nudity, gore, ID documents, hate symbols). **The CUT phase still checks every cut that is shown** (design 3.1): the digest screen reads 9 frames of a 2-hour video, not all of it.
* **Words.** The transcript goes through the create flow's own text check (`common/intake.check`, scope safety; up to two small calls over sampled slices); a block refuses the digest (`DigestBlocked`) and is recorded.
* **Where things live.** `dg/<user>/<digest>/`: `digest.json`, `poster/mN.jpg`, and during the run `c/` (chunk results) and `w/` (scenes, transcript, describe), which `finish` deletes. Transcribe scratch (`lv-scratch/`) 1 day. 30-day lifecycle on `dg/`. The table row has ids, counts and costs, **no text** (not the gist, not the words), TTL 32 days.
* **Account deletion.** `common/deletion.step_vidup` now also removes `dg/<user>/` of the digest bucket when `LVD_BUCKET` is set (idempotent, one person only, rechecked); the main stack names the bucket with `-c videoDigest=1` (names only, 0 new resources, list and delete under `dg/*` only). Tests: `test_lv_digest_deletion_r247.py`. A deleted My media item: call `purge` with its id as `ref` (until then its digest stays readable by its owner for at most 30 days; `start` re-checks ownership every time).
* **Finding (not mine, not fixed): the customer long-video stack's own data is not covered by account deletion** (`orig/`, `work/`, `res/`, `render/` of `videomk-<stage>-lv-<account>`: originals 7 days, results 30). `tests/test_account_deletion_cdk.py::test_the_prefixes_the_code_writes_are_all_covered` fails on the base for exactly those four prefixes (it passes for `dg/`).

## 8. What to deploy

1. **The lvd stack (new, QA first):** `backend/layers/build_layer.sh lv_deps` (the layer the lv stack uses), then `cdk deploy videomk-qa-lvd -c stage=qa -c lvDigest=1 [-c lvdCallers='["VideoGenerationSFLauncher", "<planner function>"]'] [-c lvdDailyUsd=5] [-c lvdMaxActive=8]` (about 71 resources: bucket, table, 3 queues, 10 functions, the state machine, 2 rules, 6 alarms, a dashboard). It reads the launcher's settings from the deployed account (flags table, safety table, media bucket, the callers' roles), like the lv stack. **Nothing in the lv stack changes** and it does not need a redeploy.
2. **The caller:** add the planner/launcher function name to `lvdCallers`, set `DIGEST_FUNCTION=videomk-qa-lvd-api` in its environment, use `common/digest_client.py`. (The engine agent's change.)
3. **Account deletion wiring (optional now, needed before prod):** the main stack with `-c videoDigest=1` (one environment variable and two IAM statements on the deletion worker). **Also in the main-stack code:** the safety prompt moved to `common/vision_policy.py` (behaviour identical, 182 tests of the clip path pass) and `model_roles` got two roles: both reach the vidup/main functions at their next deploy; neither is needed for the digest to work.
4. The lv stack's functions share `lv_handlers.py` and `lv/cutlist.py` with the digest: both changes are additive (the digest switches in the event, `snap_boundary`) and the 603 passing lv tests include them; they reach the lv stack at its next deploy.
5. Prod: the stack refuses nothing special, but the scene pass reserves 32 and a new account may not have that headroom (QA has 345 unreserved of 400): check before deploying there.

## 9. Risks

| Risk | Detail |
|---|---|
| The speech gate is calibrated on synthetic sound and macOS speech, not on real footage | A wrong NO loses the words of a quiet or distant speaker; a wrong YES costs one Transcribe job. Thresholds are knobs (`DIGEST_SPEECH_MIN_VOICED`, `DIGEST_SPEECH_MIN_CV`) and the numbers are kept in the digest (`speech.gate`). The live check calibrates it on the trip video and the talk. |
| `what_is_said` is proportional, not word-timed | A segment of up to 20 s is cut by the share of its time inside the moment |
| One frame per short moment | A moment of 10 s is judged by its middle frame (two for 10 to 20 s); fast action may be described by a nonrepresentative frame. Contact-sheet quality is not measured on real footage. |
| Throttling of Bedrock (Haiku) at 8 digests x 4 sheet workers | not measured; a failed sheet degrades the digest, never retries |
| Library lookups are one launcher call each | 500 sources about 10 to 15 s (E) inside the 120 s timeout; a batch operation would be faster |
| A source deleted from My media | its digest lives at most 30 days and is readable only by its owner; `purge` exists, nobody calls it yet |
| The queue wait | with all 8 slots busy a source waits for the next free one (about 12 s of polling, then 60 s per redelivery): an extra 0 to 60 s per wave |
| Prod headroom (reserved concurrency) | see 8.5 |

## 10. Verification (offline, USD 0)

Tests, all green (counts in the hand-back): `test_lv_digest_core_r247.py` (identity, budgets, windows and snapping, pool, final selection, tokens, view, schema, cost, the speech gate on synthetic sound), `test_lv_digest_stages_r247.py` (the stages in order on moto + real ffmpeg: a talk, no speech, no audio track, the light clip, a portrait clip, a library source read in place, ownership in every stage, the safety reading, cost accounting, the hard cap, idempotent stages, the merge across chunks, the failure record), `test_lv_digest_api_r247.py` (start for many sources, ownership, join and cache, 16 parallel starts, restarts, ceilings, status/get/inline/purge, the starter's slot cap, the sweeper), `test_lv_digest_client_r247.py`, `test_lv_digest_stack_cdk.py` (least privilege, the resource policy, the state machine, the bundle, `app.py`), `test_lv_digest_deletion_r247.py`, `test_lv_digest_fixtures_r247.py` (the golden files). Existing: all `test_lv_*.py` pass except the two known failures of the base; `test_video_upload.py`, `test_media_videos_raw.py`, the deletion suites pass (except the base's lv-prefix failure above).

## 11. The ONE live check proposed (cap USD 1.00, to run after the lead's deploy)

`backend/scripts/digest_live_check.py` (dry run by default: prints the plan and the estimates, spends nothing; `--run` does it). Sources (all CC0 or public domain, the lead confirms the files; keep downloads outside the repo and delete them after): **(a)** a 16-minute travel or nature film with little speech; **(b)** the first 10 minutes of a CC0 talk (the NASA Crew-2 coverage of R211 has speech all the way); **(c)** three 10-second clips (one with speech, one silent, one portrait). Put each in the lv upload bucket under a QA test account, call `start` for all five in one call, poll to the end, print per digest: status, moments, tokens, `cost`, seconds; the digests themselves; then `start` again and show `cached` and `charge_usd` 0.

| Item | Estimate | Worst case |
|---|---|---|
| (a) 16 min trip | 0.04 | 0.13 (the gate says speech) |
| (b) 10-minute talk | 0.09 | 0.09 |
| (c) 3 clips | 0.015 | 0.02 (all three Transcribed) |
| Second pass (cache) | about 0 (five table reads; an upload given without a `duration_s` is probed again, a few seconds of the API function) | 0 |
| **Total** | **about 0.15** | **about 0.25**, far under the cap of 1.00; the script stops at USD 0.60 actual (the digests' own `c_digest`) |

What it proves: the gate on real footage (Transcribe seconds billed for (a)), the digest of a silent video, measured cost and seconds per case (replacing the E column above), the token counts, the cache, the safety screen and the starter on the real stack. What it cannot prove: Bedrock throttling at scale (a second run of 100 clips would cost about 0.35 to 0.5 and needs the lead's written cap).

## 12. The live check on QA (30 Nov 2026, `videomk-qa-lvd`, spend USD 0.1858 of the cap 1.00)

Sources (public domain / CC0, Internet Archive; downloads kept outside the repo and deleted): **trip** = a 15:47 film assembled from CC0 "1960s" home movies (silent, 8 mm) and CC0 phone footage of a waterfall, running water and ferns (with their real ambient sound and a looping stock melody); **talk** = the first 10 minutes of NASA TV's Crew-2 launch coverage (the file of R211); **clips**: 10 s of that coverage (speech), 10 s of a 1960s film (silent), 10 s of portrait phone footage of a waterfall (sound, no speech). Real digests: `docs/fixtures/digest_live/{trip,talk,c_speech,c_silent,c_portrait}.json` (the status block has the measured cost).

| Source | Result | Tokens | Moments | Cost (USD) | Seconds | Transcribe billed |
|---|---|---|---|---|---|---|
| trip, 947 s | ready, "sound, no speech" | 543 | 12 | **0.1079** (estimate 0.123 max, 0.038 typical with a right gate) | 144 | **949 s = 0.0949 wasted** (gate said YES to water) |
| talk, 600 s | ready, speech 534 s | 773 | 10 | 0.0742 (estimate 0.083) | 164 | 600 s = 0.0600 (right) |
| clip with speech | ready, 9.7 s of speech | 104 | 1 | 0.0022 | 43 | 15 s (right) |
| silent clip | ready | 76 | 1 | 0.0006 | 23 | 0 |
| portrait clip, water sound | ready, "sound, no speech" | 72 | 1 | 0.0008 | 23 | 0 (gate NO: by luck of length, see below) |
| **all five** | one call, 5 executions in parallel | | | **0.1858** (estimate 0.221) | 164 wall | |

The second `start` of the same five sources answered `cached` for all five with `charge_usd` 0 (no execution, no reservation). No Lambda error, throttle, timeout or permission error on any of the 10 functions, the queue, the state machine or the launcher lookup (CloudWatch checked for the whole window). Longest runs: scenes 20 s, describe 12 s, screen 5 s, probe 2.4 s; peak memory seen 540 MB (scenes, of 6144) and 296 MB (describe, of 3008): both functions are over-sized (memory is CPU for ffmpeg, so left as is). The safety screen passed all five (no refusal on this material).

**The speech gate was WRONG on the trip film (a wrong YES).** The first gate counted any voiced frame; running water, a waterfall and wind in ferns pass that (10 to 34 % of their frames are "voiced"), so both chunks of the trip film went to Transcribe (949 s billed, no words came back: the header correctly says no speech). The 10-second water clip was a NO only because 1.0 s of voiced frames is under the 1.5 s a 10-second clip needs. **What a wrong NO would have lost** is not measured live (the gate said YES to every real speech source); offline, the new gate says YES to all 8 twenty-second windows of the talk that were tried (the weakest has 1.28 s of runs against the 1.0 s needed), so a wrong NO would need an even sparser stretch of speech than that. **Fix (branch `video-digest-live`, offline, not deployed):** speech holds a pitch, noise does not. A "run" is 12 consecutive 16 ms frames (about a quarter of a second) with a strong pitch (autocorrelation peak 0.6) whose pitch moves less than 10 % per frame; speech needs at least 1.0 s of runs inside its best 20 s (1.5 s for audio longer than 2 minutes); frames of true digital silence do not set the noise floor. Measured on the real excerpts (best 20 s window, seconds of runs): spoken clip 3.2, broadcast 3.4 to 8.1 (a talk window 1.3 at worst), running water 0.0 to 0.6, waterfall 0.0 to 0.8, the trip film's chunks 0.6 and 1.3 (both NO now). **Music still passes** (a looping melody has long pitched runs: 3.5 s): by design, a wrong YES on music costs one Transcribe job, a wrong NO would lose a song's lyrics. Excerpts and tests: `tests/fixtures/digest/gate/`, `test_lv_digest_core_r247.py`. The margin between noise and quiet speech is thin (0.8 against 1.1 s); a real voice-activity model would be the next step if wrong YES/NO costs matter. The numbers behind every decision (a YES too) are now kept in the digest (`speech.gate`).

**Findings.** (1) `header.language` was `en` for a source with no speech (the gist call guessed it): now `""`, per this contract. (2) The 16-minute trip (all silent segments carry an AAC track of digital silence) is an artificial mix; a real phone trip video has a noise floor, not digital zero. (3) Time: a 10-minute talk takes 164 s, a 16-minute film 144 s, a light clip 23 s (43 s with Transcribe): inside the estimates; the polling resolution of the check is 10 s. (4) Real descriptions are good and short (see the fixtures); a 4.5 s moment appears where a scene is short, as designed; the old film's grain is mentioned in the gist ("faded like old film"), which is useful to the producer.
