# R461: the fact check on every scene, and a script that degrades instead of failing (3 Dec 2026)

Deterministic part only. The AI side of the check (what is asked, of which model, with which evidence) is being designed elsewhere (docs/AI_FLOW_REDESIGN.md); nothing in the prompts,
the models or the verdict rules changed here. No model call was made for this work.

## What was true before (verified in the code)

| Claim from the review | True? | Where |
|---|---|---|
| The check covers at most 14 scenes | yes | `engine/quality.py` `MAX_BEATS_CHECKED = 14`: the 14 beats with the most candidates; the others were not looked at and nothing said so |
| Videos with the creator's own media are skipped | yes | `engine/v3/director.py`: `if quality_fixes() and not own` (own = photos or clips attached) |
| A script that cannot be repaired fails the whole video | partly | the fact check itself never failed a video (an unusable rewrite silently kept the claim). What failed the video was `engine/v3/stages.py` `write_beat_sheet`: a hard problem left after 2 repair rounds raised `V3Failure`; the plan step retried once, then the video failed |

## What changed

1. **Every beat can be checked, in batches.** New setting `grounding_all_beats_on` (common/plans.py, rides with the `ai_*` knobs; **OFF** on QA and in production). On: every beat that has a
   candidate is checked, 14 per FLAG call in script order, one REWRITE call per batch that has a flagged beat, at most 10 batches (140 beats; a 12-minute video has about 72). Off: exactly the
   check of before. Either way the record now has `unchecked`: the beats with candidates that no call saw.
2. **An unusable rewrite degrades by code** (always on, no cost): the sentence that carries the unverified number, name, quote or reference to "our notes" is dropped when that is safe (at least
   60 % of the beat's words and a beat's minimum stay; never the opening sentence of the video; nothing is reworded). When it is not safe the sentence stays. Either way every unverified specific
   is recorded: `research.grounding.unverified` and `plan.unverified_claims` = `[{beat, kind, text, action: "sentence_dropped" | "kept"}]`, with the counts `softened` and `kept_unverified`.
3. **A beat left without narration no longer fails the video** (`stages.settle_unrepaired`): it is dropped (its chapter title moves to the next beat); a beat that names the creator's own picture
   becomes a silent hold of it. Recorded as the event `s1_beat_degraded` and the log line `V3_DEGRADED`. Still a failure, as before: more than 40 % of the beats like that, fewer than two beats
   left, a total length under half or over twice what was asked, a structure the code cannot read.

## Cost of the setting (estimate, not measured; R358 needs the measured P90 before it is switched on)

Prices used: Haiku 5.5 USD 0.10 / 0.50 and Sonnet 5.5 USD 2 / 10 per million tokens in / out (`engine/llm.py` `DEFAULT_PRICES`).

* One extra FLAG call (Haiku): about 3,500 tokens in (request, up to 6,000 characters of notes, 14 beats with their candidates), at most 1,200 out: **up to USD 0.001**.
* One extra REWRITE call (Sonnet), only when the batch has a flagged beat: about 450 tokens in and 600 + 220 per flagged beat out. Typical (3 flagged beats): **USD 0.014**. Worst case (all 14 flagged): USD 0.041.

| Video | Beats | Extra batches | Extra cost, nothing flagged | Typical (a rewrite in each batch) | Worst case |
|---|---|---|---|---|---|
| up to 2 min | up to 12 | 0 | USD 0 | USD 0 | USD 0 |
| 3 min | 18 | 1 | 0.001 | 0.015 | 0.04 |
| 5 min | 30 | 2 | 0.002 | 0.03 | 0.08 |
| 8 min | 48 | 3 | 0.003 | 0.045 | 0.13 |
| 12 min | 72 | 5 | 0.005 | 0.075 | 0.21 |

One credit covers about USD 0.15 of real cost (R358). The typical extra is under a twentieth of a credit per minute; the worst case of a 12-minute video is about 1.4 credits on a 12-credit
video. The calls are booked on the existing stages (`grounding_flag`, `grounding_rewrite`), so the cost lands in `c_script` / `cost_usd` and the margin report
(`backend/scripts/margin_report.py`) already counts it per class: no new line is needed while the setting is off. **Before switching it on:** run it on QA for a week, read the P90 of
`c_script` for videos of 3 minutes and more in the margin report, and decide whether the per-minute price absorbs it (expected) or long videos need one more credit.

Switch (no deploy): `plans_admin.py config set grounding_all_beats_on true`.

## Open questions for the AI design

1. **Own-media videos are still not checked** (`not own`). They have no research notes, so with today's prompt every specific about the person's own trip or business would be "unsupported".
   What is the evidence for such a video: the captions and summaries of their media, the brief, their own words? Until that is designed the skip stays.
2. **Beats without a "candidate" are never seen by the model** unless the video is a product video (`review_claims`). Causal and comparative claims with no number or name ("vaccines cause...",
   "the safest...") pass unchecked in every other kind of video. Should every beat be reviewed, and with what budget?
3. **The candidate finder is English and Spanish** (stop words, month and day names, units, the "our notes" leak pattern). In the seven other narration languages capitalised nouns (German) and
   local units make it noisy or blind.
4. **A specific that is also on screen is skipped** (cutting it from the narration alone would break the sync), so a wrong number shown in a stat scene is never checked. The check needs to
   repair narration and props together.
5. **Drop or keep?** When a sentence cannot be dropped safely the unverified claim stays in the video (recorded). Should such a video be held for the first-video gate, shown a notice, or
   regenerated once? Today: recorded only.
6. **The 40 % rule** (`HARD_SHARE`): more than 40 % of the beats still failing soft checks after two rounds fails the stage even though the deterministic steps could carry on. Left as it is: the
   judgement "the writer is not following the task" belongs to the redesign.
7. **Verdicts are not evidence.** "common" (well-known fact) is the model's own belief; nothing is looked up. A web or encyclopedia lookup per flagged claim is a paid path and needs a price.
