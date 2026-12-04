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

## Open questions for the AI design (answered by slice 9: see "Slice 9 as built" below)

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

---

## Slice 9 as built (4 Dec 2026): every scene, own media, every language, the claims named

AI flow slice 9 (docs/AI_FLOW_REDESIGN.md appendix A13; owner decision 6: "the fact check covers all scenes and lists unchecked claims"). Everything is behind the SAME knob,
`grounding_all_beats_on` (OFF on QA and production; nothing deployed, no knob flipped). With the knob off the check is byte for byte the check of before: 8 recorded scenarios
(three live plans, a 40-beat plan, product claims, script mode and the v2 check) were run on the code BEFORE slice 9 and their every model request and result written to
`tests/fixtures/fact_check_s9/knob_off_golden.json`; `tests/test_fact_check_s9.py` requires the same bytes. Tracker R473 (slice 9) and R461.

### What the knob now does (planner v3, `engine/v3/small.grounding_check_and_rewrite`, `engine/quality.py`, `engine/v3/director.py`)

1. **Every scene.** Every beat with a candidate is checked, 14 per FLAG call in script order, one REWRITE call per batch with a flagged beat. No silent cap: past 10 batches (140 beats;
   the longest video, 12 minutes, has about 72) the specifics of the beats no call saw are listed in `unchecked_claims` and named to the creator.
2. **Own media (question 1).** Videos made with the creator's own photos or clips are no longer skipped. The evidence is the creator's own material: their request, brief, each photo's
   caption and place, each clip's summary and spoken words (what the plan step already read; no new reading, no model; `director.own_material`). It joins the corpus, so a specific it
   gives is not a candidate, and the FLAG call gets it as THE CREATOR'S OWN MATERIAL (3,000 characters, the paragraphs closest to the beats) with one rule: "what it says counts as notes; a
   specific about the creator's own people, places, dates or business that their material does not give is unsupported: the writer added it". Specific numbers and names the material
   gives and the research notes do not are listed as **"from your material"** (information: taken as the creator's own account, not checked against the web). Only numbers and names are
   listed; a general sentence is never listed. Recording-led videos (`kind: recording`) keep their own path: they never reach the director's check.
3. **Assertions (question 2).** A sentence that states a cure, a prevention, a proof, a guarantee or a record ("cures the common cold", "scientifically proven", "the largest dam in the
   world") becomes a candidate of kind `assertion` even with no number or name in it: deterministic cues per language (`quality._ASSERT`, precision first: "what causes rain" and "the
   first step" are not cues). The model judges it like any candidate; when unsupported the sentence is rewritten or dropped by code like a number. Every other beat without a number,
   name, quote or cue is still not shown to the model (except product videos, `review_claims`, as before): reviewing every sentence would double the FLAG input for little gain.
4. **Every narration language (question 3).** The finder (`number_candidates_lang`, `entity_candidates_lang`) adds the units of FR, DE, IT, PT, NL, PL, FI and KO (a small number with a
   local unit, "3 Jahre", is a candidate), their months, days and small words (never names), the ordinal dot of German, Polish and Finnish ("12. Mai" is a date, not a count), German
   capitalised nouns (only a RUN of two or more capitalised words, "Berliner Mauer", or an acronym is a name; a lone "Einstein" is missed: precision first), and Korean (numbers only:
   no capitals, no names). English and Spanish are the old finder exactly. Numbers over 10 were already found in every language.
5. **On screen (question 4).** A specific also shown on screen is now checked (`[number, also on screen]`). It is never cut from the narration alone (narration and screen must agree):
   when unsupported it is kept and listed (`unverified` with `on_screen: true`). Repairing narration and props together is left out: changing a chart's numbers by code would invent data.
6. **Drop, keep, hold or regenerate (question 5): flag in the delivery record.** When a sentence cannot be dropped safely the claim stays and is NAMED to the creator. Holding the video
   (first-video gate) would block a whole video for one unconfirmed number, and regenerating is a paid retry loop (owner rule R182). Nothing safer exists without a lookup (question 7).
7. **The 40 % rule (question 6) stays.** `HARD_SHARE` judges the writer, not the facts; slice 6's best-valid-script rule already removed the length failures it caused. The fact check
   never fails a video.
8. **"Common knowledge" is the model's belief (question 7).** A verdict "common" means the small model is sure, not that anything was looked up. The record says "we could not check",
   never "true". A web or encyclopedia lookup per flagged claim is a paid path of its own and is not built.

### What the creator sees (delivery record, information only)

| Entry | Line (EN / ES) |
|---|---|
| `facts.unverified`, reason `claims_not_checked`, `claims` (up to 3, 60 characters each), `n` | "We could not check 3 facts: "900 million", "Harold Finch", "1931"." / "No pudimos comprobar 3 datos: ..."; one: "1 fact" / "1 dato"; more than 3: "... and 2 more" / "y 2 más" |
| `facts.material`, reason `facts_from_material`, `claims`, `n` | "From your material, not checked against other sources: "Porto", "1958"." / "De tu material, sin comprobar con otras fuentes: ..." |

Both are `not_checked`: the video stays "Made as you asked" when nothing else changed (slice 5's rule). A sentence dropped by code keeps its own entry (`fact_sentence_dropped`, slice 6); a
claim rewritten generally keeps `facts_rewritten`. A video where everything was checked and fine says nothing about facts. The web app's "What we did with your request" already shows
these lines (no app change). Knob off: the entries of before (`claims_unverified`, `fact_check_cap`, `fact_check_own_media`).

### Cost, measured (R358)

`scripts/fact_check_cost_capture.py` (4 real calls, sequential, no retry, USD 0.0138 in total; answers in `tests/fixtures/fact_check_s9/live_calls.json`, replayed strictly):

| Case | Calls | USD |
|---|---|---|
| Vaccines, 3 min, 19 beats, real notes (6,044 characters) | 1 FLAG (1 beat had a candidate) | 0.00028 |
| Vaccines (Spanish), 8 beats; lighthouse, 18 beats | none (no candidate) | 0 |
| Dense mix, 27 beats against the wrong notes | 1 FLAG (3 beats; the one unsupported specific was on screen: kept, no rewrite) | 0.00033 |
| Worst case: 14 beats, each with an invented study (name, year, count) | 1 FLAG + 1 REWRITE of 14 beats (all 14 caught and rewritten) | 0.00066 + 0.01253 |

Per minute (6 beats a minute): real plans USD 0.0001 to 0.0002; worst case (every beat of every batch flagged and rewritten) USD 0.0132 per 14 beats = **USD 0.0057 a minute = 0.038
credit a minute**; a 12-minute video at worst USD 0.068 (0.45 credit). The first batch was already paid with the knob off; the knob adds the rest. **No credit price:** it is base cost
inside `cost_usd` and every class's P90 while the P90 per started minute of the videos that carry it stays at or under **USD 0.0075 a minute** (5 % of a credit). The row carries `c_ground`
(the FLAG and REWRITE calls of the run, `quality.ground_cost`), `scripts/margin_report.py` prints "FACT CHECK ON EVERY SCENE (c_ground ...)" and says OVER: needs a price above the guard;
`tests/test_fact_check_s9.py` pins the measured numbers and the line. This P90 is a bound from the worst case, not a week of QA rows: read the real line after the first QA week.

Switch (no deploy needed after a deploy of main): `plans_admin.py config set grounding_all_beats_on true` on QA first. To verify on QA (one video, about USD 0.15, no parallel videos):
a 3-minute video with three of your own photos whose captions name a person and a place, request "the story of our trip". Expected: `research.grounding.coverage == "all"`, the FLAG
call's request carries THE CREATOR'S OWN MATERIAL, the video's `delivery` has `facts.material` naming the person or place (when the narration says them), the row has `c_ground`.

## R502: the checker's placeholder is never quoted (4 Dec 2026; on main, NOT deployed)

With `grounding_all_beats_on` (slice 9) QA video V1 (deploy log 04c) said: We could not check 3 facts: "Rosa's Bakery", "any product feature, policy, price, guarantee or result stat", "Mill Street".
The middle one is the checker's own candidate for a product beat with no specific to quote (`review_claims`, kind `claim`, now one constant `engine/quality.CLAIM_PLACEHOLDER`, used by
`quality.ground_check` and `v3/small.grounding_check_and_rewrite`). When the checker says that beat's product claims are unsupported, the row is kept in `plan.unverified_claims` (every writer of
that field copies `g["unverified"]`: `v3/director.py`, `deck_plan.py`; `unchecked_claims` and `from_material` never carried it). The stored plan is unchanged (the knob-off golden of the fact
check is byte-identical); what the creator reads is fixed in `common/delivery`: `placeholder()` rows are counted, never named.

| Case | EN | ES |
|---|---|---|
| real claims and a placeholder (V1) | We could not check 3 facts: "Rosa's Bakery", "Mill Street" and 1 more. | No pudimos comprobar 3 datos: "Rosa's Bakery", "Mill Street" y 1 más. |
| only placeholders (video D, 2) | We could not check 2 facts in the narration. | No pudimos comprobar 2 datos de la narración. |
| knob off (unchanged) | Some specific claims could not be confirmed and stay in the narration. | (unchanged) |

Tests: `backend/tests/test_claim_placeholder_r502.py` (V1's saved plan, video D, the recorded `product_claims` scenario with and without `flag_only`). After the deploy, `grounding_all_beats_on` can
be stored in production (the reason it was left off in round 4).

## R506: a placeholder is no fact (4 Dec 2026, after deploy round 5; on main, NOT deployed)

Round 5 (deploy log 04d, D1, the V1 bakery text) said "We could not check 3 facts: "Rosa's Bakery", "Mill Street" and 1 more.": the "1 more" was the checker's placeholder, not a third fact.
Lead decision, the rule now: **placeholder rows are not facts.** With real claims the line counts and names only them (no "and N more" for placeholders; "and N more" only for real claims past
the three quoted). With only placeholders there is no count of facts: the line says a part of the narration could not be checked (the row keeps `scenes`, how many scenes, and no `n`).
Rows stored by R502 read by the same rule (`common/delivery.line`): a row with fewer claims than a row keeps (3) quotes every real claim, so its `n` is the number quoted; a
`claims_not_checked` row without claims was only ever the placeholder.

| Case | EN | ES |
|---|---|---|
| real claims and a placeholder (V1, D1) | We could not check 2 facts: "Rosa's Bakery", "Mill Street". | No pudimos comprobar 2 datos: "Rosa's Bakery", "Mill Street". |
| 4 real claims and a placeholder | We could not check 4 facts: "...", "...", "..." and 1 more. (the 1 more is real) | No pudimos comprobar 4 datos: ... y 1 más. |
| only placeholders (video D) | We could not check part of the narration. | No pudimos comprobar una parte de la narración. |
| knob off (unchanged) | Some specific claims could not be confirmed and stay in the narration. | (unchanged) |

The entry stays information (`not_checked`): the video is still "Made as you asked". Tests: `backend/tests/test_claim_placeholder_r502.py` (V1 / D1 bakery text, video D, the stored R502 rows,
more than three real claims).
