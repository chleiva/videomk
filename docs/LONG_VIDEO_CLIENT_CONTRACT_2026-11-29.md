# Long-video summaries: the contract the apps will use (R189, slice 3, 29 Nov 2026)

Status: **built and deployed on QA only** (stack `videomk-qa-lv`); no app uses it yet (clients are out of scope for slice 3). Prod has nothing. Base URL = the `LvApiUrl` output of the stack. Every route needs the customer pool's access token (`Authorization: Bearer <token>`), the same pool as the main API; the person is the token's `sub`, there is NO user id in the path. Send `X-Locale: en|es` (or Accept-Language) and the texts below come back in that language. All times are seconds, all lengths are minutes unless the name says otherwise.

What the apps must remember: **nothing here is charged before Start**, a quote is free, the price is exact (credits), the time is an estimate, a failed video gives its credits back by itself, and a terminal failure is never offered a retry.

## 1. The flow

1. **Slot and upload.** `POST /long-videos/upload-slot` `{size_bytes, content_type}` (`video/mp4|quicktime|x-matroska|webm|x-m4v`) -> 201 `{upload_id, upload: {url, fields}, max_bytes, expires_in: 3600, kept_days: 7}`. POST the file to `upload.url` as `multipart/form-data` with `upload.fields` first and the `file` last (a presigned POST, like video clips). Up to 5 GB per file in this slice (a single POST); the plan limit is 20 GB and larger files need the multipart flow of the next slice. The original is kept 7 days.
2. **Quote** (as often as wanted, free). `POST /long-videos/quote` `{videos: [...], target_seconds?, render?}`; each video is `{upload_id}` (the server reads the real length and size from the uploaded file) or, before any upload, `{minutes, width?, height?, codec?, bit_depth?, has_audio?, size_bytes?}`. At most 4 videos.
3. **Start.** `POST /long-videos` `{videos: [{upload_id}], prompt?, target_seconds?, language?, mixed_languages?, render?, client_request_id}` (or the header `Idempotency-Key`; 8 to 120 characters of `A-Za-z0-9._:-`; **required**). 202 with the job. The same key again returns the first job with `duplicate: true` (HTTP 200) and charges nothing.
4. **Poll.** `GET /long-videos/{id}` every 5 to 15 seconds while `status` is `queued` or `running`; stop at `done`, `degraded`, `failed`.
5. **Result.** On `done` / `degraded` the answer carries `result.videos[]` with signed links valid for `result.expires_in` seconds (3600); ask again for fresh links. Results are kept 30 days, originals 7 days.

## 2. Request fields

| Field | Meaning |
|---|---|
| `prompt` | What the person wants, up to 600 characters ("the key moments", "only the parts about X"). Empty = a summary of the whole video. |
| `target_seconds` | Length of the summary, 1 to 3600. Absent = 10 % of the video, at least 30 s and at most 5 minutes. |
| `language` | The language spoken in the video (`en`, `es`, `es-ES`, ...). Absent = the app language (`X-Locale`). It is used per 10-minute chunk, so a mixed video can be set right: |
| `mixed_languages` | `true` when the video mixes languages (the speech is read in several languages at once; costs nothing extra). |
| `render` | `true` (default) also renders the summary as a video; `false` returns only the timeline and the selection (cut list). |

## 3. The quote answer

```
{ "credits": 4, "videos": [{"minutes": 12.15, "credits": 3, "upload_id": "..."}, {"minutes": 4.9, "credits": 1}],
  "ok": true, "issues": [], "plan": "pro", "max_video_minutes": 30, "balance": 12, "unlimited": false, "enough_credits": true,
  "credit_rule": "1 credit per started 5 minutes of each video",
  "eta_seconds_p50": 374, "eta_seconds_p90": 561, "eta_note": "This takes about 6 to 10 minutes.", "eta_long": true }
```
* **Price rule** (owner, 29 Nov): 1 credit per started 5 minutes of each video, at least 1 per video (4:59 -> 1, 5:00 -> 1, 5:01 -> 2, 12 min -> 3, 2 h -> 24). Exact: the Start charges exactly this. 4K and long videos are **never blocked and have no multiplier**.
* **Limits** by plan, per video: Free 5 / Pro 30 / Max 120 minutes, 20 GB per file. A video over the limit makes `ok` false and `issues` says which; the app offers the plan change. Start refuses it with 403 `plan_limit`.
* `balance` is `null` when it could not be read; `unlimited` accounts are never charged. **No cost, margin or model name is ever returned.**
* The time fields (below) are in the quote too, so the app can say it BEFORE the person starts.

## 4. The job answer (Start, 202, and GET)

```
{ "id": "<job id>", "status": "queued|running|done|degraded|failed|cancelled", "stage": "probe|chunks|merge|timeline|reduce|select|render|result|done|failed",
  "progress": [{"video_id": "v1", "stage": "chunks", "pct": 15, "status": "running|done|degraded|failed", "failure_code"?: "..."}],
  "credits": {"reserved": 3, "refunded": 0, "charged": 3}, "created_at": "...Z", "videos": 1,
  "eta_seconds_p50": 374, "eta_seconds_p90": 561, "eta_seconds": 311, "eta_overrun"?: true, "eta_long"?: true, "eta_note": "...",
  "can_retry"?, "retry_kind"?, "user_message"?, "error_code"?, "degraded"?: true, "result"?: {...}, "duplicate"?: true }
```
`pct` per stage: probe 5, chunks 15, merge 55, timeline 62, reduce 72, select 78, render 88 (93 while joining), result 97, done 100. A stage name is progress, not a promise of time.

### How long it takes (the rule of `common/eta.py`, from `lv/eta.py`)
* `eta_seconds_p50` / `eta_seconds_p90`: the whole run from its start: half of such jobs are ready by the first, nine in ten by the second. `eta_seconds`: what is left at the median (never under 60 s while it runs); **`null` once the job is past its p90, and then `eta_overrun` is true: say "taking longer than usual", never a made-up number.**
* `eta_long: true` when the median is 10 minutes or more: show `eta_note` at creation ("This is a long video: about 11 to 16 minutes. You can leave: we will tell you when it is ready.") and let the person leave. The note is in the app's language (en, es).
* Time is **waves, not length**: the 10-minute chunks of a video are processed side by side (up to 10 at a time), so a 2-hour video takes a few times longer than a 12-minute one, not ten times.
* The constants are estimates; the figures of the first live job are in `LONG_VIDEO_SUMMARIZATION_SLICE3_2026-11-29.md`.

### Results
`result.videos[]`: `{video_id, status, result_url, summary_video_url?}`. `result_url` is a JSON (`vmk.longvideo.result.v1`): `source` facts, `language`, `degraded`, `timeline.entries[]` (`id, start_s, end_s, title, summary, speakers, topics, importance`), `selection.segments[]` (`start_s, end_s, importance, reason`) with `mode`, `target_s`, `total_s`, `cut_list[]` (`src_start, src_end, out_start, out_end, frames, dur`), `transcript` summary and `outputs.summary_video`. The full transcript is not returned in this slice.

## 5. Failure, refunds and what to tell the person (`common/failure_kinds.py` rules)

`status: failed` (all videos failed) or a video with `status: failed` (the others are delivered): the answer carries **`can_retry`, `retry_kind`, `user_message`** in the person's language, and `error_code`. The server settles by the design rules, once per video: a **failed video gets all its credits back**; a **degraded** video (speech could not be read for some part; the summary used the pictures there, `degraded: true`) gets **half back, rounded down**; a done video nothing. `credits.charged` shows what stays charged. "You were not charged." is said only when it is true.

| `error_code` | Kind | `retry_kind` | The app does |
|---|---|---|---|
| `LvPlanLimit` (longer than the plan allows / than was charged) | terminal | `edit` | show `user_message`; offer a shorter video or the plan change |
| `LvUnreadable` (not a video, no picture, unreadable) | terminal | `edit` | show `user_message`; choose another file |
| `LvSourceMissing` (the original is gone, 7 days) | terminal | `edit` | show `user_message`; upload again |
| `CostHardCapExceeded` (the job hit its own cost cap) | terminal | `none` | show `user_message`; no button; the person is not charged |
| transient service errors (`States.TaskFailed`, `ThrottlingException`, `ServiceUnavailable`, `Lambda.*`, ...) | resume_ok in the table; here | `try_again` | "send the same request again": a NEW Start (the failed job was refunded) with a NEW `client_request_id` |
| anything unknown | retryable once | `try_again` | the same |

**A terminal failure is never retryable (`can_retry: false`): the app must not show a retry button.** There is no resume or cancel route in this slice (they come with the next slice); a job can only be started again.
Start refusals (nothing charged, no job): 400 `bad_request` / `unreadable`, 402 `insufficient_credits` / `free_not_available` (`balance`, `needed`), 403 `plan_limit` (`max_video_minutes`), 404 `not_found` (upload), 413 `too_big`, 503 `paused` (the owner's switch `stop_long_video` in the ops-switches item), 503 `not_ready` (the credits service is not available yet). A 500 `start_failed` means the execution could not start and the credits were returned at once.

## 6. Notes for each client
* iOS / Android / web: build the three screens (add videos -> quote and long-video note -> progress with the honest time and the failure text), poll as above, show `eta_note` once at creation and "taking longer than usual" on `eta_overrun`. Keep the `client_request_id` of one tap so a retry of the network call is safe.
* The free-credit spend gate needs the device context the app already sends to the main API (`ctx`); until a client passes it, an account with only free credits gets 402 `free_not_available`.
* The customer (B2B) API of the design is a **skeleton behind `-c lvCustomerApi=1`, off, creating nothing yet** (slice 5): it will reuse this job shape unchanged under `/v1/summaries`.
