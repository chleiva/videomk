# R539: QA failure of 4 Dec 2026, a 5-minute cartoon stopped in the Plan step

Video `dece3c6c-bf0b-56c0-b86c-702a2d34a973` (QA, owner's account, iPhone TestFlight 66), created 2026-12-04 17:06:37 UTC:
"Entrepreneurs explain their formula on how they made the first million...", 5 minutes, 16:9, look cartoon (new backgrounds), Spanish narration.
The card said "This video stopped part of the way, probably for a temporary reason. Continue it and it picks up where it stopped. You were not charged.
You weren't charged." with a "Continue from where it stopped" button.

## Root cause

The v3 planner's length check could not name a single beat to fix in a section of a staged video that came back far too short, so no repair round ran
and the video failed at once.

* A 5-minute video is written in sections. Section 1 (`s1.sec1`, 1.7 minutes) needs about 210 words; the writer was given 185 and wrote 93 (9 beats).
* `stages.length_problems` names short beats only through `plan.length_problem`, which returns nothing under a 250-word target (it is the v2 rule for
  a whole script of "a minute and a half or less"). The section was under half its length (hard), yet the problem list held only the "total" problem
  with no beat number.
* With no beat named, the two repair rounds had nothing to ask, the degrade ladder's "one more repair round" had nothing to ask either
  (`beats=[]`), and the ladder's next rung is fail. R255 had fixed the same hole for a script far OVER its length (`proportional_cuts`); the under
  side was never covered.
* Nothing to do with the new backgrounds or the cartoon cast: any staged (written in sections) video whose section comes back under half its
  length failed the same way.

Evidence (read-only):

* Video row: `status FAILED`, `failure_code V3Failure`, `failed_state Plan`, `plan_failed_stage s1.sec1`, `plan_failed_code script_failed_length`,
  `refunded true` (22 credits quoted and refunded), `cost_usd 0.1789` (research 0.082, script 0.093).
* `/aws/lambda/v2_plan`, 17:08:05 UTC:
  `V3_LENGTH_BUDGET stage=s1.sec1 target=210 given=185 wrote=93 ratio=0.44 over=0 final=93 rounds=0`,
  `V3_LADDER stage=s1.sec1 element=script rung=extra_repair words=93 target=210 beats=[]`, `V3_LADDER ... rung=fail`,
  `PLANNER_V3_FAILED V3Failure: s1.sec1: the script has 93 words for about 210 asked after the extra repair round`.
* Checkpoint `generation/v2/<id>/v3_checkpoint.json`: research and the outline (`s1o`) are saved; the section answer is not.

## Fix

* `engine/v3/stages.py`: `proportional_lengthens`, the counterpart of `proportional_cuts`. When the narration is far under its length (under
  `SHORT_HARD` of the target) and no beat was named, every narrated beat except the protected opening and closing lines is asked to grow to its
  share (its words times target/have, never over `MAX_BEAT_WORDS`). The repair rounds and the ladder's extra round now have something to ask. If the
  writer still ignores them, the video fails and is refunded as before. These named beats carry `share: True`: they are the request of a round, not
  faults of their beats, so they never count among the beats still failing (`HARD_SHARE`); the total length problem and the script ladder (10 % rule)
  decide the stage, as before (found by `test_degrade_ladder_r470`).
* The duplicated sentence: the server's `user_message` ended with "You were not charged." and every app (iOS `chargedLine`, Android
  `Recovery.kt`, web `videos.ts`) adds its own "You weren't charged." from the `charged` field on the same card. `common/failure_kinds.message` takes
  `say_charge`; `recovery.card_fields` (list and single-video answers, which always carry `charged`) passes `False`. Other uses of the message keep
  the sentence.

Tests: `backend/tests/test_qa_failure_r539_short_section.py` (offline, recorded answers, USD 0). On the old code 5 of its 8 tests fail (no beat
named, no repair call, the ladder's extra round never asked, the card says "not charged" twice).

Evidence labels (`--by r539-recovery-agent`, recorded on top of main after the fix commit c3b33442): `r539-short-section-and-related`,
calm pins `r539-calm-pin-*` (each in its own process), `r539-cartoon`, `r539-presenter`, `r539-backdrop_r485`, `r539-pictures_r521_r533`.
Known and not from this change: `test_cartoon_layout_v2::test_the_v1_chunk_hash_is_the_one_from_before_this_work` fails the same on origin/main
without this change (a render chunk hash this work does not touch). `test_cartoon_hero_stage::test_drawing_is_deterministic_and_does_not_depend_on_what_was_drawn_before`
failed once in the `r539-cartoon` run but passes alone and with its neighbours, with and without this change (order-dependent drawing state, not
the planner or the card text touched here).

## The failed video

* "Continue from where it stopped" re-runs the Plan step from the checkpoint (research and outline reused). On the code deployed at the time of the
  failure it can fail again the same way if the writer again answers far too short; after this fix is deployed to QA a short section gets its repair
  rounds, so resuming should succeed. Resume it only after the deploy.
* Cost of resuming on QA: nothing for the customer (a resume is free, the failed attempt was refunded). Our cost is the rest of the plan, the voice
  and the render of a 5-minute video: about USD 0.7 to 1.2 (a comparable 5-minute QA video of 29 Nov cost USD 0.63 models + 0.27 render).
* Spend of this investigation: USD 0 (no live calls; small read-only reads of the row, the plan logs and the checkpoint).
