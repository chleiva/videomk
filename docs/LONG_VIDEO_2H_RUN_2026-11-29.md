# Long video, the real 2-hour run on QA (R211, 29 Nov 2026)

One real job, 120.0 minutes, through the real customer path: Cognito login, a real JWT, API Gateway authorizer, the `lv` API, multipart upload, quote, start, poll, result. Nothing was invoked directly. Result: **it worked first time, nothing failed, nothing was throttled.** Real spend **USD 1.004** (cap for this task USD 2.00; job cap USD 3.05 not near).

## 1. Source (legal)

| Item | Value |
|---|---|
| What | NASA TV coverage of the SpaceX Crew-2 launch, "Part 2" (host commentary, interviews, countdown, graphics, live shots) |
| Where | Internet Archive item `Crew-2_NASA_SpaceX_Launch`, file `NASA_SpaceX_Crew2_Launch_Part2_1468337.ia.mp4` |
| URL | https://archive.org/details/Crew-2_NASA_SpaceX_Launch |
| Licence | CC0 1.0 public domain dedication (`licenseurl` of the item; NASA work) |
| File | 120.0 min (7199.98 s), 854x480, H.264, 59.94 fps, AAC stereo, 728,547,863 bytes (695 MB) |
| Why this one | speech all the way through, several speakers (hosts, reporters, astronauts, the acting NASA Administrator), 111 hard scene changes (ffmpeg scene score above 0.4), 275 silences of 1 s or more |
| Handling | downloaded to `/tmp/vmk-r211-src` (outside the repo), deleted afterwards; free disk stayed at 12 GB |

## 2. Numbers: quote vs actual

| Measure | Quote / estimate | Actual |
|---|---|---|
| Credits | 24 (quoted before upload from minutes only, and again from the real upload) | 24 reserved, 24 charged, 0 refunded; one wallet row `LVCHG#...#v1` takes 24 from the plan bucket; balance 60 to 36 |
| Time p50 / p90 | 335 s / 503 s ("about 6 to 9 minutes") | **296 s** in Step Functions (start to Done), **305 s** seen by the client at 15 s polling |
| Cost to us | estimate 1.080 (`pricing.estimate_cost`, 720p class, 5 min render) | **1.004** (0.93 of the estimate) |
| Job cost cap | 3.05 (0.05 + 0.025 x 120) | 1.004 booked, 33 % of the cap, never hit |
| Chunks | 12 (10 min + 2 s overlap) | 12 |
| Summary length | target 300 s (default: 10 %, at most 5 min) | 299.47 s output, 14 segments (selection said 295.2 s), 47.5 MB at CRF 18 |

Cost by part (job row, USD): Transcribe **0.7222** (7,221.98 billed seconds at 0.006 per minute, exactly as estimated), Bedrock **0.2349** (estimate 0.339, so the estimate is 1.44 times high, as designed), compute **0.0470** (estimate 0.0187, so compute is 2.5 times under, see 6.3). Render and join are inside compute.

Upload: 12 parts of 64 MiB, 70 s (about 83 Mbit/s).

## 3. Where the time went (Step Functions history, seconds from start)

| Stage | From | To | Duration |
|---|---|---|---|
| Safety (prompt) + probe | 0 | 6.0 | 6.0 |
| Chunks, first wave (10 chunks at once) | 6.0 | 72.1 | 66 |
| Chunks, second wave (the last 2 chunks) | 73.8 | 157.8 | 84 |
| Merge | 158.2 | 161.0 | 2.8 |
| Timeline (4 windows at once, 4 model calls) | 161.0 | 224.6 | 63.6 |
| Reduce | 224.6 | 225.1 | 0.5 |
| Select (1 model call) | 225.1 | 234.1 | 9.0 |
| Safety (transcript) | 234.1 | 235.2 | 1.1 |
| Render 14 segments (all at once) | 235.2 | 256.6 | 21.4 |
| Join | 256.6 | 293.2 | 36.6 |
| Write result + settle | 293.2 | 295.8 | 2.6 |

## 4. Limits and throttling

| Resource | Result |
|---|---|
| Lambda errors, timeouts, throttles (all 12 lv functions, CloudWatch logs) | none |
| Longest Lambda run | timeline 62 s (limit 900), scenes 29 s, join 35 s, render segment 16 s |
| Peak memory | 320 MB of 6144 / 3008 MB (largest: render join and render segment) |
| Step Functions | 904 history events (limit 25,000); 31 map iterations; the chunk Map ran at its limit of 10, so 2 chunks waited for a free slot |
| Transcribe | 12 jobs, 10 at once, no throttle or failure (none left listed afterwards) |
| Bedrock | 4 timeline calls in parallel + 1 selection call, no throttle |
| DynamoDB item size | job row 1.3 KB; nothing near 400 KB (transcript, timeline and result are S3 objects: 166 KB, 81 KB, 84 KB) |
| S3 multipart | 12 parts, complete accepted the size; no edge case seen |
| Account Lambda concurrency | limit 400 (355 unreserved); a 2-hour job runs at most about 25 at once (10 chunks x 2 functions, plus the 14 render segments later), well inside it |

## 5. The login path, end to end

| Check | Result |
|---|---|
| No `Authorization` header | 401 from API Gateway |
| Garbage bearer token | 401 from API Gateway |
| Real access token (Cognito `ADMIN_USER_PASSWORD_AUTH`, mobile app client, throwaway user) | 200, user id = token `sub` |
| Real ID token | 200 too (the authorizer takes `aud` or `client_id`) |
| Plan and limit from the token's user | `plan: max`, 120 min limit, `max_video_minutes_allowed` 123.6; 123.6 min ok, 123.62 and 125 refused with the tolerance sentence |
| Launcher (main stack) tolerance | deployed: `lv_quote_check` ok at 123.5, refused at 123.7 |
| Credit reservation | one reservation of 24 from the user's plan bucket, keyed by the `sub`; the same `client_request_id` again returned `duplicate: true` with the same job and charged nothing |
| Job isolation | another user id gets 404 on GET and on cancel of this job |
| CORS preflight from `https://app.videomk.com` | 204, origin allowed |

How a script gets a real token: the **mobile** app client has `ALLOW_ADMIN_USER_PASSWORD_AUTH`; the web client has no explicit flows (hosted UI only). I created a throwaway user in `videomk-qa` (`admin-create-user`, `admin-set-user-password`), gave it the Max plan and credits with `backend/scripts/wallet_admin.py plan ... --plan max` and `give`, logged in with `admin-initiate-auth`, and deleted the user, its wallet rows, entitlement, job row and S3 prefixes afterwards. The driver is `scripts/lv_live_http.py` (it never prints or stores a token or password). No code defect in the auth path.

## 6. Quality of the result

Reviewed from the result JSON, the stored transcript, the source audio at every cut, and frames of the summary video (`docs/lv_2h_run_2026-11-29/contact_sheet_cuts.jpg`: first and last frame of each of the 14 segments, with the countdown clock visible).

### 6.1 What is good

* **Whole-video coverage.** The 14 cuts go from 2:33 to 117:14 of the source, in order (countdown clock L-02:45 to L-00:51). 9 of the 12 ten-minute chunks have a cut; chunks 2, 5 and 9 (minutes 10-20, 40-50, 80-90) have none, and their timeline entries are importance 4 at most like the rest, so 300 s out of 7200 s cannot show every chunk.
* **No duplicates.** 14 different reasons, no overlap, none shorter than 10 s; the first and last frames of every segment are real, different shots (no black frames, no glitch at joins; a red title graphic at the start of segment 14 is in the source).
* **Right moments.** The picks are the crew phone call, comm checks, seats, hatch closed, leak check passed, ISS science montage, countdown status, T-1:09 all green, propellant load, and the acting NASA Administrator. A and V lengths of the output match (299.466 s both).
* **Timeline.** 44 model entries, 183 after the 45 s split, all 7200 s covered, no `degraded` chunk, 762 transcript segments, 19,291 words.

### 6.2 What is weaker

| Finding | Detail |
|---|---|
| **9 of 28 cut points are inside speech** (6 starts, 3 ends) | Found by two independent checks that agree: the source audio at the cut does not dip (0 to 4 dB against 3 s around it, the clean cuts dip 8 to 43 dB) and the cut sits more than 0.5 s inside a transcript segment (0.9 to 9.4 s from its edge). The 30-minute run had 2 of 14. The other 19 are in a pause or at a segment edge. Cause: snapping uses Transcribe segment edges only (segments are 5 to 20 s long here), a start moves only if a segment start is within 1.5 s, a trimmed end only if a speech end is within 5 s (`lv/cutlist.py`, `SNAP_S`, `TRIM_SNAP_S`); otherwise the model's time is kept as is. A proper fix needs word-level gaps (the parse keeps text per segment only), which is a design change, not a constant. **Not fixed here.** |
| Speaker labels | 81 labels over 12 chunks (3 to 10 per chunk), `speakers_scope: chunk`, as the contract says. The same voice gets a new label in each chunk, so never show a label as the same person across the video. |
| `transcript.language` is `null` in the result's transcript block | the top-level `language` is `en` and the `languages` list has 12 entries (all en). Cosmetic. |

## 7. Settle and refund path

Job row: `state done`, `settled true`, `credits 24`, `credits_refunded 0`, `cap_usd 3.05`, `committed_micros 1,004,040`. Wallet: exactly one charge row for this job and video. A done video is never refunded; the failure and cancel paths were already proved live in slice 4 (`lv_credits_live.py`) and were not repeated (no spend on a second job).

## 8. Recommendations (nothing needs a deploy for the run to work)

1. **Chunk concurrency 10 to 13** (`lv/eta.py` `CHUNK_CONCURRENCY`, and the Map in `lv_stack.py`). The Max plan allows 123.6 min = 13 chunks. At 10, a 2-hour video runs its last 2 chunks as a second wave and the chunk stage takes 152 s instead of about 75 s: about 75 s (a quarter of the job) saved at no cost. Unverified live (re-running would pass the spend cap); the account limit (400) has room. Needs the ETA test numbers updated.
2. **Word-level pause snapping** for cut points (see 6.2): keep inter-word gaps from Transcribe per segment and snap starts and ends to the nearest gap within about 1.5 s.
3. **Compute estimate** is 2.5 times low (0.019 against 0.047; the 30-minute run was 3 times low). It is 5 % of the job, so the margin is fine, but the constant can follow the measurement. The timeline function holds 6 GB for a call that mostly waits for Bedrock (236 MB used): about a third of the compute spend, so 1 to 2 GB would save about USD 0.02 per 2-hour job.

## 9. Evidence

Ledger label `lv-live-2h-http` (manual record). Files in `docs/lv_2h_run_2026-11-29/`: `contact_sheet_cuts.jpg`, `summary_phone.mp4` (6.8 MB, 640x360, whole 5-minute summary, low bitrate for a phone), `run.json` (timings, answers, no links, no token), `result_v1.json` (the result JSON as the API serves it).
