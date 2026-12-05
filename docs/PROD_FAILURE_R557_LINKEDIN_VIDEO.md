# R557: production failure of 5 Dec 2026, a LinkedIn explainer stopped in the Plan step

Video `4968eb52-2e4e-56a7-9b91-57529eaad329` (PROD, owner account, created 10:53:57 UTC, failed 10:54:28 UTC, 4:5, Max plan, Auto length).
`status FAILED`, `failure_code V3Failure`, `failed_state Plan`, `plan_failed_stage s1r`, `plan_failed_code script_failed_length`, `refunded true` (40 credits), `cost_usd 0.051`.
The card was the generic "stopped part of the way ... Continue it".

## Root cause (proven from the row, the checkpoint and the v2_plan log)

* The request says "Aim for 40-45 seconds across four beats" and writes the narration out (about 80 words). The row has `auto_length true`, `auto_reason no_media`, `target_minutes 3.0`:
  Auto length (`common/auto_length.asked_seconds`) did not recognise the ask (a RANGE with an en dash, and the cue "Aim for"), so the length fell to the 3-minute default.
* The planner asked the writer for 372 words (`V3_LENGTH_BUDGET stage=s1 target=372 given=372 wrote=81 ratio=0.22 ... final=185 rounds=2`). The writer did what the request describes (81 words);
  two repair rounds stretched it to 185, still half of the target.
* The length ladder (owner decision of 3 Dec: beyond 10 % after the extra round the video fails and is refunded) ended: `V3_LADDER rung=fail` then `PLANNER_V3_FAILED`.
* Not a prod-only gap: the same request fails on QA. Bedrock, secrets, buckets, quotas and the newly switched-on knobs were not involved (research and writer calls answered normally in prod, 5 calls, USD 0.049).
  (The row time is 10:53, a little earlier than the 11:05 of the screenshot; it is the only failed video of the account that morning.)
* Why the card hides it: `V3Failure` is a data/plan class code, the card is the generic one by design; the reason is on the row (`plan_failed_code`, `plan_failed_stage`) and in the log only.

## Fix (root: the length the system believed was not the one the request asked)

* `common/auto_length.asked_seconds`: reads a range ("40-45 seconds", "40 to 45 seconds", "1-2 minutes": the upper end) and the cues "aim for", "target", "roughly". Sources and years are still not asks.
  The quote and Create share this function, so the quote now shows 45 s for such a request.
* `video_retry.reconcile_auto_length`: a Continue (and the automatic plan retry) of a video whose length was Auto and fell to the default (`auto_reason no_media`) re-reads the length the request asks
  for today. A length the person fixed, or taken from media, a deck or the words, is never touched. This is what lets the stored failed video finish.
* Calm: requests with no range or aim cue read exactly as before (tests of auto length, quote, retry unchanged).

Tests: `backend/tests/test_prod_failure_r557_linkedin_video.py` (offline, recorded request, USD 0). Evidence label `r557-linkedin-auto-length`.

## Not changed, for the lead

* The ladder still fails any script far from its asked length by design (owner decision of 3 Dec); a different mismatch of the same kind (a length the request states in words the reader does not know) would fail the same way.
  A future rung could deliver the shorter script and price it by its real length.
* The generic card does not name the step; `plan_failed_code` could feed a specific card text.

## Deploys and result (5 Dec 2026)

* QA: the Lambda code of commit 23d731bd was already live (a `cdk diff` of QA from that commit showed only the account deleter, which my script lacks the cancel-on-delete flags for: not deployed from here).
* PROD: `deploy_prod.sh main2` from 23d731bd with SMOKE_AUTH=1 and the two cancel-on-delete flags (edit reverted after). Diff first: 40 Lambda functions, code only. Deployed 147 s. `config show --stage prod` identical before and after (no knob touched);
  the deleter still has PAY_TABLE and STRIPE_SECRET_NAME.
* Continue (launcher resume route, owner's user id): the Plan step re-ran with 45 s, 4 beats, planner v3; COMPLETE, 45 s, 1080p 4:5, `r1.mp4`. Frames reviewed (title, text lines, diagram, takeaway, captions). Cost USD 0.157 (script 0.138, speech 0.017, render 0.016). Credits stay refunded.
