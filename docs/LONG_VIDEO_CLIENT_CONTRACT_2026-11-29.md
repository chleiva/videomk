# Long-video summaries: the contract the apps will use (R189, slices 3 and 4, R222, 29 Nov 2026)

Status: **built and deployed on QA only** (stack `videomk-qa-lv`, credits live since slice 4); no app uses it yet (clients are out of scope). Slice 4 added: cancel, resume, the multipart upload for files over 5 GB, the daily limit per person and the safety stage (marked *slice 4* below). **R227 added (branch `lv-trim-decouple`, deploy pending): the optional TRIM of a video (`videos[i].trim`, section 9), `bad_trim`, `capabilities.long_video.trim / min_trim_seconds / min_source_seconds`, `eta_minutes`, short sources, and the retirement switch of the 5-second clip path (section 10). R222 added (code on branch `lv-list-knobs`, deploy pending): the list route `GET /long-videos` (section 6), the per-plan switch `plan_no_long_video` and the per-plan daily limit (section 5 and `docs/LONG_VIDEO_PLAN_LIMITS_2026-11-29.md`), and the `long_video` block of the capabilities answer (section 7).** Prod has nothing. Base URL = the `LvApiUrl` output of the stack. Every route needs the customer pool's access token (`Authorization: Bearer <token>`), the same pool as the main API; the person is the token's `sub`, there is NO user id in the path. Send `X-Locale: en|es` (or Accept-Language) and the texts below come back in that language. All times are seconds, all lengths are minutes unless the name says otherwise.

What the apps must remember: **nothing here is charged before Start**, a quote is free, the price is exact (credits), the time is an estimate, a failed video gives its credits back by itself, a terminal failure is never offered a retry, and *(slice 4)* a cancelled job gives back the credits of everything that did not finish.

## 1. The flow

1. **Slot and upload.** `POST /long-videos/upload-slot` `{size_bytes, content_type, multipart?}` (`video/mp4|quicktime|x-matroska|webm|x-m4v`) -> 201 `{upload_id, upload: {url, fields}, max_bytes, expires_in: 3600, kept_days: 7}`. POST the file to `upload.url` as `multipart/form-data` with `upload.fields` first and the `file` last (a presigned POST, like video clips). Up to 5 GB per file this way (a single POST). **Files over 5 GB (up to the plan limit of 20 GB), or any file when the app asks for it with `multipart: true` (a flaky link), use the multipart flow (slice 4):** the slot answers 201 `{upload_id, multipart: {part_size_bytes: 67108864, parts, max_urls_per_call: 50, url_expires_in: 3600}, max_bytes, expires_in: 86400, kept_days: 7}` with no `upload` object. Then `POST /long-videos/upload-slot/parts` `{upload_id, part_numbers: [1..n]}` (at most 50 per call) -> 200 `{urls: [{part_number, url}], expires_in: 3600}`; `PUT` each part's bytes to its `url` (no extra headers; every part except the last is exactly `part_size_bytes`), keep the `ETag` response header of each; ask for the next batch of URLs when a link is slow (a URL lives one hour; the whole upload may take up to 24 hours); then `POST /long-videos/upload-slot/complete` `{upload_id, parts: [{part_number, etag}]}` (all parts) -> 200 `{upload_id, size_bytes, kept_days}`. From then on the file is an ordinary `upload_id` for quote and start. A wrong or missing part answers 400 `bad_request` with a plain message: start the upload again. The original is kept 7 days.
2. **Quote** (as often as wanted, free). `POST /long-videos/quote` `{videos: [...], target_seconds?, render?}`; each video is `{upload_id}` (the server reads the real length and size from the uploaded file) or, before any upload, `{minutes, width?, height?, codec?, bit_depth?, has_audio?, size_bytes?}`. At most 4 videos. *(R222)* A plan without long videos gets 403 `plan_no_long_video` here (no price, section 5).
3. **Start.** `POST /long-videos` `{videos: [{upload_id, name?}], prompt?, target_seconds?, language?, mixed_languages?, render?, client_request_id, ctx?}` (or the header `Idempotency-Key`; 8 to 120 characters of `A-Za-z0-9._:-`; **required**). 202 with the job. The same key again returns the first job with `duplicate: true` (HTTP 200) and charges nothing. `ctx` is the device context the app already sends to the main API (free credits need it). **Slice 4: a daily limit per person (UTC day; a duplicate or a refused start does not count); R222: it depends on the plan, Free 2, Pro 10, Max 30 (runtime knobs): the next start is 429 `daily_limit` with `limit`, `plan`, `resets_at` (next 00:00 UTC, ISO), `resets_in_seconds` (also the `Retry-After` header) and a friendly sentence.** `name` (optional, text, shown in the list; the app sends the file name; cleaned to one line of at most 120 characters, ignored when it is not text).
4. **Poll.** `GET /long-videos/{id}` every 5 to 15 seconds while `status` is `queued` or `running`; stop at `done`, `degraded`, `failed`, `cancelled`.
5. **Cancel** *(slice 4)*. `POST /long-videos/{id}/cancel` `{delete_originals?: true}` while `can_cancel` is true (queued or running): stops the job, gives back the credits of every video that did not finish (once, in full; a video that already finished stays charged, a degraded one gets half back), `status: cancelled`, `user_message` says so. `delete_originals: true` also deletes the uploaded originals (it works on a finished job too: then nothing else changes). Cancelling a finished job answers 409 `not_running`.
6. **Resume** *(slice 4)*. `POST /long-videos/{id}/resume` when a failed job says `retry_kind: continue` (a temporary failure, "Continue"): only the failed videos run again and only what did not finish is processed again (stored work is reused), but **their credits were returned when the job failed, so the same credits are charged again**: show the price (the video's credits) before the tap. 202 with the job (`resumed: true`, `status: queued`); poll as usual. Refusals: 402 `insufficient_credits` / `free_not_available`, 409 `not_retryable` (terminal, or the same error again, or the 2 resumes used: the answer carries `user_message`, `retry_kind`), 409 `source_missing` (the original is gone: upload again), 409 `still_settling` (a moment: try again), 409 `not_resumable` (the job is running or finished fine). A second tap at the same moment gets 409 `still_settling`.
7. **Result.** On `done` / `degraded` the answer carries `result.videos[]` with signed links valid for `result.expires_in` seconds (3600); ask again for fresh links. Results are kept 30 days, originals 7 days.
8. **List** *(R222)*. `GET /long-videos?limit=&cursor=`: the person's jobs, newest first (section 6).

## 2. Request fields

| Field | Meaning |
|---|---|
| `prompt` | What the person wants, up to 600 characters ("the key moments", "only the parts about X"). Empty = a summary of the whole video. |
| `target_seconds` | Length of the summary, 1 to 3600. Absent = 10 % of the video, at least 30 s and at most 5 minutes. |
| `language` | The language spoken in the video (`en`, `es`, `es-ES`, ...). Absent = the app language (`X-Locale`). It is used per 10-minute chunk, so a mixed video can be set right: |
| `mixed_languages` | `true` when the video mixes languages (the speech is read in several languages at once; costs nothing extra). |
| `render` | `true` (default) also renders the summary as a video; `false` returns only the timeline and the selection (cut list). |
| `videos[i].trim` | *(R227)* optional `{start_s, end_s}`, seconds of the SOURCE file, any length (section 9). Absent = the whole video. |

## 3. The quote answer

```
{ "credits": 4, "videos": [{"minutes": 12.15, "credits": 3, "upload_id": "..."}, {"minutes": 4.9, "credits": 1}],
  "ok": true, "issues": [], "plan": "pro", "max_video_minutes": 30, "max_video_minutes_allowed": 31.5, "balance": 12, "unlimited": false, "enough_credits": true,
  "credit_rule": "1 credit per started 5 minutes of each video",
  "eta_seconds_p50": 374, "eta_seconds_p90": 561, "eta_minutes": {"p50": 6.2, "p90": 9.4}, "eta_note": "This takes about 6 to 10 minutes.", "eta_long": true }
```
* **Price rule** (owner, 29 Nov): 1 credit per started 5 minutes of each video, at least 1 per video (4:59 -> 1, 5:00 -> 1, 5:01 -> 2, 12 min -> 3, 2 h -> 24). Exact: the Start charges exactly this. 4K and long videos are **never blocked and have no multiplier**.
* **Limits** by plan, per video: Free 5 / Pro 30 / Max 120 minutes, 20 GB per file, **with a tolerance** *(slice 5a)*: a video is within the limit up to the limit + max(90 seconds, 3 %), i.e. Free 6:30, Pro 31:30, Max 123:36 (a "30-minute" phone video is often 30:16; features are priced, not blocked). The quote returns `max_video_minutes` (the plan's 30) and `max_video_minutes_allowed` (31.5, with the tolerance); show the second as the limit. **Credits still follow the real length** in started 5-minute blocks (30:16 = 7 credits, exactly what the quote says). A video over the limit with the tolerance makes `ok` false and `issues` says which; the app offers the plan change. Start refuses it with 403 `plan_limit` (carries both numbers).
* `balance` is `null` when it could not be read; `unlimited` accounts are never charged. **No cost, margin or model name is ever returned.**
* The time fields (below) are in the quote too, so the app can say it BEFORE the person starts.

## 4. The job answer (Start, 202, and GET)

```
{ "id": "<job id>", "status": "queued|running|done|degraded|failed|cancelled", "stage": "probe|chunks|merge|timeline|reduce|select|render|result|done|failed",
  "progress": [{"video_id": "v1", "stage": "chunks", "pct": 15, "status": "running|done|degraded|failed", "failure_code"?: "..."}],
  "credits": {"reserved": 3, "refunded": 0, "charged": 3}, "created_at": "...Z", "videos": 1,
  "eta_seconds_p50": 374, "eta_seconds_p90": 561, "eta_minutes": {"p50": 6.2, "p90": 9.4}, "eta_seconds": 311, "eta_overrun"?: true, "eta_long"?: true, "eta_note": "...",
  "can_retry"?, "retry_kind"?, "user_message"?, "error_code"?, "degraded"?: true, "can_cancel"?: true, "result"?: {...}, "duplicate"?: true, "resumed"?: true }
```
A video's `status` can also be `cancelled`. `pct` per stage: probe 5, chunks 15, merge 55, timeline 62, reduce 72, select 78, render 88 (93 while joining), result 97, done 100. A stage name is progress, not a promise of time.

### How long it takes (the rule of `common/eta.py`, from `lv/eta.py`)
* *(R227, G7)* `eta_minutes: {p50, p90}`: the same two numbers in minutes with one decimal (quote, start answer, job views while running), for a client that draws its own bar or sentence; `eta_note` stays the ready-made sentence.
* `eta_seconds_p50` / `eta_seconds_p90`: the whole run from its start: half of such jobs are ready by the first, nine in ten by the second. `eta_seconds`: what is left at the median (never under 60 s while it runs); **`null` once the job is past its p90, and then `eta_overrun` is true: say "taking longer than usual", never a made-up number.**
* `eta_long: true` when the median is 10 minutes or more: show `eta_note` at creation ("This is a long video: about 11 to 16 minutes. You can leave: we will tell you when it is ready.") and let the person leave. The note is in the app's language (en, es).
* Time is **waves, not length**: the 10-minute chunks of a video are processed side by side (up to 10 at a time), so a 2-hour video takes a few times longer than a 12-minute one, not ten times.
* The constants are estimates; the figures of the first live job are in `LONG_VIDEO_SUMMARIZATION_SLICE3_2026-11-29.md`.

### Results
`result.videos[]`: `{video_id, status, result_url, summary_video_url?}`. `result_url` is a JSON (`vmk.longvideo.result.v1`): `source` facts, `language`, `degraded`, `timeline.entries[]` (`id, start_s, end_s, title, summary, speakers, topics, importance`), `selection.segments[]` (`start_s, end_s, importance, reason`) with `mode`, `target_s`, `total_s`, `cut_list[]` (`src_start, src_end, out_start, out_end, frames, dur`), `transcript` summary and `outputs.summary_video`. The full transcript is not returned in this slice. *(Slice 4)* No selected segment is shorter than 2.5 seconds, and `transcript.speakers_scope` is `chunk`: speaker labels restart every 10 minutes, so never present a label as the same person across the video.

## 5. Failure, refunds and what to tell the person (`common/failure_kinds.py` rules)

`status: failed` (all videos failed) or a video with `status: failed` (the others are delivered): the answer carries **`can_retry`, `retry_kind`, `user_message`** in the person's language, and `error_code`. The server settles by the design rules, once per video: a **failed video gets all its credits back**; a **degraded** video (speech could not be read for some part; the summary used the pictures there, `degraded: true`) gets **half back, rounded down**; a done video nothing. `credits.charged` shows what stays charged. "You were not charged." is said only when it is true.

| `error_code` | Kind | `retry_kind` | The app does |
|---|---|---|---|
| `LvPlanLimit` (longer than the plan allows / than was charged) | terminal | `edit` | show `user_message`; offer a shorter video or the plan change |
| `LvUnreadable` (not a video, no picture, unreadable) | terminal | `edit` | show `user_message`; choose another file |
| `LvBlocked` *(slice 4)* (the safety check stopped the request text or the words of the chosen parts) | terminal | `edit` | show `user_message` ("We can't make a summary of this video. If you had something else in mind, try a different request or video."; the rule is never named); no retry button; all credits back |
| `LvSourceMissing` (the original is gone, 7 days) | terminal | `edit` | show `user_message`; upload again |
| `CostHardCapExceeded` (the job hit its own cost cap) | terminal | `none` | show `user_message`; no button; the person is not charged |
| transient service errors (`States.TaskFailed`, `States.Timeout`, `ThrottlingException`, `ServiceUnavailable`, `START_FAILED`, `Lambda.*`, ...) | resume_ok | `continue` *(slice 4; was `try_again` in slice 3)* | offer "Continue": the resume route above (charges the credits again, reuses the stored work). After 2 resumes, or the same error again, it becomes terminal (`retry_kind: none`, "You do not need to do anything") |
| anything unknown | retryable once | `try_again` | "send the same request again": a NEW Start (the failed job was refunded) with a NEW `client_request_id` |

**A terminal failure is never retryable (`can_retry: false`): the app must not show a retry button.** `retry_kind: continue` -> the resume route; `try_again` -> a new Start.

**Jobs nobody finishes** *(slice 4)*: if the service itself dies between taking the credits and starting the work, an hourly sweeper settles a job still queued or running 4 hours after its start with no running work: it ends `failed` (resumable code) with all credits back. The app only sees a `failed` job with `retry_kind: continue`.
Start refusals (nothing charged, no job): **400 `bad_trim` *(R227, section 9)***, **403 `plan_no_long_video` *(R222: the person's plan has long videos switched off; the same 403 comes from quote and resume, so a person without the feature never sees a price; body below)***, 400 `bad_request` / `unreadable`, 402 `insufficient_credits` (`balance`, `needed`, message "This needs 3 credits and you have 1.") / `free_not_available` *(the account has free credits it may not spend here: a plain sentence about free credits and plans, never arithmetic; `balance`, `needed`)*, 403 `plan_limit` (`max_video_minutes`), 404 `not_found` (upload), 413 `too_big` (over 20 GB), 429 `daily_limit` *(slice 4: `limit`, `resets_at`; R222: also `plan`, `resets_in_seconds`)*, 503 `paused` (the owner's switch `stop_long_video` in the ops-switches item), 403 `account_paused` *(slice 4b: the person's account is paused after 3 safety stops in 24 hours, the same rule as creating a normal video; terminal: `can_retry: false`, `retry_kind: none`, no retry button and no wait-and-poll; show `message` as is ("Video creation is paused on your account for now. Please try again later."); nothing was charged; the SAME refusal comes from resume; quote, status and cancel still work)*, 503 `not_ready` (the credits service is not available yet). A 500 `start_failed` means the execution could not start and the credits were returned at once.

### The plan switch, `403 plan_no_long_video` *(R222)*
Quote, start and resume answer this when the plan's knob `lv_enabled_<plan>` is false (the owner switches it off per plan without a deploy). Same shape as every plan refusal; nothing is charged, no job is created:
```
HTTP 403
{ "code": "plan_no_long_video", "message": "Long-video summaries are not part of your plan. Pro includes them.", "feature": "long_video", "plan": "free", "requires_plan": "pro", "limit": {}, "can_upgrade": false }
```
`requires_plan` is the cheapest plan that has it; when no plan has it (`requires_plan: null`) the message is "Long-video summaries are not available right now." (es: "Los resúmenes de video largo no forman parte de tu plan. {Plan} los incluye." / "...no están disponibles ahora."). `can_upgrade` follows the rest of the plans system (false until store purchases exist). Status, list, cancel and the result of a job that already exists keep working. Clients should read `capabilities.long_video` first (section 7) and not show the entry point when it is not `available`; this 403 is the safety net.

### The daily limit by plan, `429 daily_limit`
```
HTTP 429  Retry-After: 41230
{ "code": "daily_limit", "message": "You have started 2 long summaries today, which is the daily limit. Please try again tomorrow.", "limit": 2, "plan": "free", "resets_at": "2026-11-30T00:00:00Z", "resets_in_seconds": 41230 }
```
Free 2, Pro 10, Max 30 started jobs per UTC day (`docs/LONG_VIDEO_PLAN_LIMITS_2026-11-29.md`). `capabilities.long_video.daily_jobs` carries the number so the app can say it before the tap; the count already used today is not exposed.

## 6. The list: `GET /long-videos?limit=&cursor=` *(R222)*

The caller's own jobs, newest first, for a "My long videos" screen. Same auth as every route; the person is the token's `sub` (a `user_id` in the query or a header is never read). `limit` 1 to 50, default 20 (a bigger number is 50; 0, negative or not a number is 400 `bad_request`). `cursor`: the `next_cursor` of the previous page, opaque, tied to the person (another person's or an edited cursor is 400 `bad_cursor`: load the list again from the top). `next_cursor` is `null` on the last page (there is never an empty last page). The list shows the last 90 days of jobs; a job started a moment ago can take about a second to appear (eventually consistent index), and a job started after page 1 was read never shifts the next pages.

```
GET /long-videos?limit=2
200
{ "limit": 2,
  "next_cursor": "eyJjIjoiMjAyNi0xMS0yOVQxMDoxMjowMFoiLCJqIjoiOGY0Yy4uLiJ9.q3J7mZk0Yx8Zs1A5oUu2Bg",
  "items": [
    { "id": "5c1d0f3e-0b52-5e0a-8f21-3d2a9c7e4b10", "status": "running", "stage": "chunks",
      "progress": [{"video_id": "v1", "stage": "chunks", "pct": 15, "status": "running"}],
      "credits": {"reserved": 24, "refunded": 0, "charged": 24}, "created_at": "2026-11-29T14:05:31Z", "videos": 1,
      "eta_seconds_p50": 420, "eta_seconds_p90": 640, "eta_seconds": 380, "eta_long": true, "eta_note": "This is a long video: about 7 to 11 minutes. You can leave: we will tell you when it is ready.",
      "can_cancel": true,
      "source": {"videos": 1, "minutes": 118.4, "name": "Team offsite.mp4"}, "prompt": "the key decisions" },
    { "id": "0a7e2b94-6c3f-5d18-9b40-7e1f5a2c8d63", "status": "done", "stage": "done",
      "progress": [{"video_id": "v1", "stage": "done", "pct": 100, "status": "done"}],
      "credits": {"reserved": 3, "refunded": 0, "charged": 3}, "created_at": "2026-11-28T09:12:00Z", "videos": 1,
      "source": {"videos": 1, "minutes": 12.15, "name": "Holiday.mov"},
      "result": {"videos": [{"video_id": "v1", "status": "done", "result_url": "https://...signed...", "summary_video_url": "https://...signed..."}], "kept_days": 30, "expires_in": 3600} } ] }
```
Each item is exactly the answer of `GET /long-videos/{id}` (section 4: `status`, `stage`, `progress`, `credits`, `created_at`, `eta_*` and `can_cancel` while running, `error_code`, `can_retry`, `retry_kind`, `user_message` when failed, `degraded`) plus:
* `source`: `{videos, minutes, name?}`; `minutes` is the total length of the job's videos, `name` the first video's name when the app sent one at start (older jobs and apps that send none have no `name`: show the date and `source.minutes`).
* `prompt`: the first 140 characters of the request text, when there was one.
* `result` for `done` / `degraded`: signed links valid `expires_in` seconds (ask again for fresh ones; the list is cheap to call), or `{"expired": true, "kept_days": 30}` once the results are gone (30 days after the start): show "no longer available", not a dead link. There is no poster image yet: `summary_video_url` is the video itself (a client can show its first frame).
* Nothing large and nothing internal: no timeline, cut list or transcript (`result.videos[].result_url` is the JSON, fetched on demand), no bucket keys, costs or user id. A failed job shows its `user_message` and what was refunded in `credits`.
`GET /long-videos/{id}` stays the way to poll one job (every 5 to 15 s); the list is for the screen and for finding jobs after a restart (a job whose start answer was lost shows up here), not for polling.

## 7. Capabilities: `long_video` *(R222)*

`GET /users/{user_id}/capabilities` (the endpoint the apps already call) gains a new optional top-level field. Existing fields are unchanged; clients that do not know it ignore it. It is present where plans are switched on (every deployed stage), and absent where they are not: absent means "show it as before".
```
"long_video": { "enabled": true, "available": true, "paused": false, "requires_plan": null,
                "max_minutes": 30.0, "max_minutes_allowed": 31.5, "daily_jobs": 10,
                "credits_per_5min": 1, "credit_minutes": 5.0, "max_videos": 4, "max_file_gb": 20,
                "trim": true, "min_trim_seconds": 5.0, "min_source_seconds": 1.0,
                "plans": {"free": {"enabled": true, "max_minutes": 5.0, "daily_jobs": 2},
                          "pro":  {"enabled": true, "max_minutes": 30.0, "daily_jobs": 10},
                          "max":  {"enabled": true, "max_minutes": 120.0, "daily_jobs": 30}} }
```
* `enabled`: this account's plan has long videos (knob `lv_enabled_<plan>`; staff/test accounts are always enabled). `available`: enabled and not paused; **show the entry point when `available` is true.** `paused`: the owner's `stop_long_video` switch (the start then answers 503 `paused`); the entry point may stay visible with a "briefly paused" note. `enabled: false` with `requires_plan` set (`"pro"`): show a locked entry that opens the paywall naming that plan; with `requires_plan: null` hide it.
* `max_minutes` / `max_minutes_allowed`: the plan's longest video and the limit with the tolerance (section 3); `credits_per_5min` / `credit_minutes`: the price rule (1 credit per started 5 minutes of each video, no multiplier for 4K or length, so there are no resolution multipliers to show); `max_videos`, `max_file_gb`: per job and per file. `daily_jobs`: started jobs per day for this plan (section 5). `plans`: the table of all three, for a comparison screen.
* *(R227)* `trim: true`: this server accepts `videos[i].trim` (section 9): draw the Trim control only when it is true (an older server has no such field: absent = no trim). `min_trim_seconds`: the shortest trimmed range (5). `min_source_seconds`: the shortest source accepted (1 second; a file under that is `unreadable`); sources under 30 s work like any other (1 credit, the summary is at most the video itself). `max_videos` (4) is per job; there is one summary per video.
* Not here: the base URL of the `lv` API (it is the `LvApiUrl` output of the stack, configured per stage in each app, as today), and how many jobs were started today.
* No cost, margin or model name is ever returned.

## 8. Notes for each client
* *(R222, owner feedback 29 Nov)* The entry point is Create: an attached video is the whole footage of a summary, there is no 5-second limit; the Create text is `prompt` (the brief that guides the director); a Trim control needs a backend change that does not exist yet. See `docs/LONG_VIDEO_CREATE_FLOW_BACKEND_2026-11-29.md` (gaps, how video and photos combine, removal of the old clip path).
* iOS / Android / web: build the three screens (add videos -> quote and long-video note -> progress with the honest time and the failure text), poll as above, show `eta_note` once at creation and "taking longer than usual" on `eta_overrun`. Keep the `client_request_id` of one tap so a retry of the network call is safe.
* The free-credit spend gate needs the device context the app already sends to the main API (`ctx`, in the start body); until a client passes it, an account with only free credits gets 402 `free_not_available` (a plain sentence: show it as is).
* *(Slice 4)* Show a Cancel button while `can_cancel` is true and a Continue button on `retry_kind: continue` (with the price); never a retry button on a terminal failure; for a file over 5 GB use the multipart flow and keep going part by part (a failed part is retried alone).
* *(R222)* Read `capabilities.long_video` once per session and show the entry point only when `available`; "My long videos" is `GET /long-videos` (section 6); show `resets_at` on a `daily_limit`, and the plan name from `requires_plan` on a `plan_no_long_video`.
* The customer (B2B) API of the design is a **skeleton behind `-c lvCustomerApi=1`, off, creating nothing yet** (slice 5): it will reuse this job shape unchanged under `/v1/summaries`.

## 9. The optional trim *(R227, owner requirement R226, G1)*

Any length, replacing the old 5-second picker. Where a Trim control is drawn: only when `capabilities.long_video.trim` is true. Quote and start take it per video, next to `upload_id` (or `minutes`, before the upload):

```
POST /long-videos/quote   {"videos": [{"upload_id": "...mp4", "trim": {"start_s": 3600, "end_s": 5100}}]}
POST /long-videos         {"videos": [{"upload_id": "...mp4", "name": "offsite.mp4", "trim": {"start_s": 3600.0, "end_s": 5100.0}}], "prompt": "the decisions", "client_request_id": "..."}
```
Quote answer (2-hour file, trimmed to 25 minutes, Pro plan, which is 30 minutes per video):
```
{ "credits": 5, "videos": [{"minutes": 25.0, "credits": 5, "upload_id": "...mp4", "trim": {"start_s": 3600.0, "end_s": 5100.0, "duration_s": 1500.0}, "source_minutes": 120.0}],
  "ok": true, "issues": [], "plan": "pro", "max_video_minutes": 30, "max_video_minutes_allowed": 31.5, ...,
  "eta_seconds_p50": 210, "eta_seconds_p90": 315, "eta_minutes": {"p50": 3.5, "p90": 5.2}, "eta_note": "This takes about 4 to 6 minutes." }
```
`videos[].minutes` of the quote is the TRIMMED length (what is priced and limited); `source_minutes` the whole file; `trim` is shown only when the video is trimmed. Without a trim nothing changes.

**Rules (one function, `lambdas/lv/trim.py`).** Times are seconds of the source file, numbers (not strings).
* `0 <= start_s < end_s <= duration`. An `end_s` past the real duration by at most 2 seconds is clamped to it (the app's idea of the length differs a little from the server's); more than that is refused. A range that covers the whole file (start within 0.05 s of 0 and end within 0.05 s of the duration) is the same as no trim and is not stored.
* The trimmed length is at least 5 seconds (a source shorter than 5 s may be taken whole, never part of it).
* **Price and plan limit follow the trimmed length**: 1 credit per started 5 minutes of the TRIMMED part, the plan limit (with the usual tolerance, section 3) is checked on it, so a 2-hour file is usable on Pro when trimmed to 30 minutes (31:30 with the tolerance) and on Max up to 123:36; the quote's `ok` / `issues`, the start's 403 `plan_limit`, the job cap and the time estimate all use the trimmed minutes.
* **Only the chosen range is processed.** The 10-minute chunks and 30-minute windows start at `start_s` and end at `end_s`; speech is transcribed and scenes and keyframes are read only inside it; the director is told which part to use. **Every time stays in SOURCE seconds**: `result.timeline.entries`, `selection.segments` and `cut_list[].src_start/src_end` are source times and never lie outside `[start_s, end_s]`; the render reads the source at those times. The result's `source` gains `trim: {start_s, end_s, duration_s}` (`source.duration_s` stays the whole file); `timeline.range` repeats the range.
* The job row stores the trim (list items show `source.trimmed: true`, and `source.minutes` is the trimmed length); a repeated start with the same `client_request_id` returns the first job whatever range the second request says (unchanged idempotency); **resume uses the stored trim** and charges the trimmed credits again.

**Refusal: 400 `bad_trim`** (quote and start; nothing is charged, no job). Empty, inverted or negative range, a start at or after the end of the video, an end more than 2 s past it, a range under 5 s, a non-number, a trim that is not an object with `start_s` and `end_s`:
```
HTTP 400  { "code": "bad_trim", "message": "The part of the video you chose is not valid. Choose a start and an end inside the video, at least 5 seconds apart." }
```
i18n key `lv.err.bad_trim` (en, es: "La parte del video que elegiste no es válida. Elige un inicio y un final dentro del video, con al menos 5 segundos entre los dos.").

**Short sources.** The shortest source is 1 second (`min_source_seconds`); under it the upload is `unreadable` (400). From 1 second up any source works: 1 credit, the default summary length is `min(source, max(30 s, 10 %))` (a 15-second video yields at most itself), an explicit `target_seconds` longer than the video is the video's length, and a short video (30 s or less) for which nothing usable is chosen is summarised as itself instead of failing.

**Several videos and photos (G2, confirmed, no change needed).** Up to 4 videos per job, one summary each (`result.videos[]`), priced per video (trim per video as well); a fifth is 400 `bad_request`. Photos are not accepted here: an image `upload_id` or content type is 400 and a request without a video is 400; the client shows one line in Create ("Photos are not used when you summarise a video") and sends only the videos.

## 10. Retiring the 5-second clip path: the switch *(R227)*

Plans knob **`vidup_retired`** (plans config, runtime, no deploy; `PLANS_ENABLED` stages), **OFF by default**: today nothing changes. The lead flips it when the new Create flow ships. When true:
* `capabilities.video_upload`: same keys, `enabled: false`, `available: false`, `paused: false`, `requires_plan: null` (released apps hide "Add a video" by `available`).
* The clip API (`POST /users/{id}/video-uploads`, `.../from-library`, `.../{clip}/analyse`) and a Create request that carries `video_assets` or a library video answer **503 `video_upload_paused`** with the sentence released apps show: "Adding video clips is paused for a while. Photos still work." Nothing is counted or charged; photos, My media (R216 raw videos), reading/listing/deleting existing clips and every string released apps match (`vidup.paused`, `vidup.too_many_clips`, the `'video_assets' must be a list of at most N ...` text) are untouched.
Full list of steps and what each changes: `docs/LONG_VIDEO_CREATE_FLOW_BACKEND_2026-11-29.md` section 4.

## 11. A video that is already in My media, short videos, Trim from 15 s *(R237, owner 30 Nov 2026; BUILT, NOT DEPLOYED)*

Owner: "I have that very long video already stored in my media ... I cannot select it", "It's not letting me even to choose such short videos", "videos under 5 seconds don't need to be summarized ... keep it 5 seconds", and nobody is told the product is "summarizing". So: every video in My media can be chosen, short or long, with NO upload from the phone; a short video is never refused or warned about; Trim is offered only for videos of 15 s or more; no user-visible text says summary / summarize.

**Request.** One source per video: `upload_id` (a file uploaded to this API) OR `library_item_id` (the id of one of the person's own My media videos, 16 hex characters). Quote and start take the same:
```
POST /long-videos/quote  {"videos": [{"library_item_id": "a1a1a1a1a1a1a1a1", "trim": {"start_s": 60, "end_s": 420}}, {"upload_id": "...mp4"}]}
POST /long-videos        {"videos": [{"library_item_id": "a1a1a1a1a1a1a1a1", "name": "Beach 4K.mov", "trim": {...}}, {"upload_id": "...mp4", "name": "Clip.mp4"}], "prompt": "...", "client_request_id": "..."}
```
Both ids in one video, or a malformed id: 400 `bad_request`. Fixtures: `start_library_mixed.json`, `quote_library.json`, `caps_pro_library.json`.

**What the server does (design choice: read in place, no copy).** The `lv` functions read the library original where it lies (a signed link made with their own role, ranged reads, exactly like an uploaded original): no copy of a 7 to 11 GB file, no second storage, no upload from the phone. The quote and the start price the REAL duration of the library item (trimmed length when trimmed), with the same plan limits, the same 20 GB check, the same per-job minutes and daily limit; ETA and credits are exactly as for an uploaded video. The `POST /long-videos` body, the job answers, the result document, the signed result links and the result moments are unchanged (results live in the lv bucket, 30 days). **A library item outlives the job: nothing the job does (cancel, "delete the originals", the 7-day lifecycle) ever deletes it**; `delete_originals` only deletes the job's own uploaded originals (`orig/<user>/...`), checked by the shape of the key. A job row marks such a video `source: "library"`; list items show `source.library: true`. The answers never carry a key, a bucket or the item id of a job.

**Refusals** (nothing charged, no job). The person is the token's `sub`; another person's id is NOT distinguishable from a deleted one.
| code | HTTP | when | what the app does |
|---|---|---|---|
| `library_item_not_found` | 404 | no such item for this person: another person's id, deleted, failed or rejected while being added | one honest line + "Choose another video" |
| `library_item_not_video` | 400 | the id is a photo | "Choose a video" |
| `library_item_not_ready` | 409 + `Retry-After: 30`, body `retry_after_s` | still being added or analysed (no duration yet) | try again in a moment (transient) |
| `unreadable` | 400 | the item is under 1 second | the generic "couldn't read" chip |
An older main stack (it does not know the operation yet) answers 503 `not_ready`. A job whose library video is deleted WHILE it runs fails with `error_code: "LvLibrarySourceMissing"` (terminal, `retry_kind: "edit"`, all credits back, `user_message` = "This video is no longer in My media, so it could not be used. Choose another video and send it again. You were not charged."; fixture `job_failed_library_gone.json`); a resume looks the item up again first (409 `source_missing` when it is gone, nothing charged).

**Capabilities** (`long_video`, all new, optional, older apps ignore them; absent = false / 15):
* `library_source: true`: this server accepts `videos[i].library_item_id`. An app lets the person choose My media videos as footage only when it is true (iOS and web: build the same, no upload step for such a video; send `library_item_id`, show the library poster and the duration the library already holds).
* `short_source_whole: true`: a short video is never refused or warned about; any source from `min_source_seconds` (1 s) up is used as it is (the result is at most the video itself, 1 credit minimum like every video). Show NO sentence about a short video; under 1 second the app may say only "couldn't read this video".
* `trim_min_source_seconds: 15`: draw the Trim control only for videos at least this long (and only when `trim` is true).
Photos: `POST /long-videos` still takes videos only; the app keeps attached photos on the screen and says in one quiet line that they are not included yet (the one-flow redesign is R240's).

**Wording (owner).** Nobody is told we "summarize": the app, the notifications and the server sentences (`user_message`, `message`) now say "video" / "your video" / "long video". The code, the API names (`/long-videos`, `summary_video_url`, `vmk.longvideo.result.v1`) and the `mode` words are unchanged. Changed server sentences (en, es): `lv.err.*`, `lv.cancelled*`, `lv.degraded`, `fail.lv_blocked`, `fail.lv_library_gone` (new).

**Deploy order (the capabilities flag lives in the main stack, the reading lives in the lv stack): 1. `videomk-<stage>-lv` (IAM read on the media bucket's video originals, `LV_LIBRARY_BUCKET`, the code), 2. the main stack (the launcher operation `lv_library_item`, the capabilities flag).** Main first would show the flag before the lv API knows the field. IAM: the six functions that read the source (probe, scenes, stt_start, timeline, render_segment, render_join) get `s3:GetObject` on `<media bucket>/v/*/original.*` and `<media bucket>/v/*.mp4` and NOTHING else there (no list, put, delete); the API function gets no media right at all. IAM cannot name one person's prefix: every stage checks that the key is `v/<the job's user>/...` (`lv/library_source.key_ok`) before it reads. Only a deploy can prove the live S3 read of the media bucket with the role (a deleted object answers 403 for these roles, handled as "gone").
