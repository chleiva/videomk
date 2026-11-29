# Engine v3: first live end-to-end checks on QA (WP7, 2026-11-29)

Two real videos on QA (stack `videomk-qa`, tip f5a3477 deployed 09:46 UTC, planner default v2), made as the QA test user with `"planner": "v3"` in the request body. That account has `unlimited = true` in the flags table, which on QA makes it a tester, so no flags row was touched.
Measured from the video item (`c_*`), the stored plan (`plan_r1.json`), the Lambda logs and the output MP4s. Spend: **USD 0.583** (cap 1.00): video 1 USD 0.323, video 2 USD 0.260.

Scope note: the coordinator cut the run to "video 1 only" while video 2 was already past its plan step (plan and speech paid). It was left to finish (marginal cost: the render, USD 0.03) rather than waste the plan spend. Sample size is one video per case: nothing here is a statistic.

## 1. Result in one table

| | Video 1 | Video 2 |
|---|---|---|
| Request | "How a lighthouse works: the lamp, the Fresnel lens, the rotating beam and how keepers kept it running", English, look real, 16:9, 3 min | "Cómo funcionan las vacunas", es, look whiteboard, 9:16, 1 min (same request as the v2 reference `2b3a3ff2`) |
| Video id | `f71dfb94-8d08-44bb-996f-04555d12d284` | `39fa8cbc-ce06-47b8-9f28-8fe516b2d4f6` |
| `planner` on the video item and in `plan_r1.json` | **v3** (not `v2-fallback`) | **v3** |
| Final status | COMPLETE, 183 s long (180 asked) | COMPLETE, 63 s long (60 asked) |
| Wall time, start to COMPLETE | 568 s | 325 s |
| Plan step (Lambda `v2_plan`, billed duration) | 59.7 s | 135.8 s |
| Beats / narration words | 18 / 388 | 8 / 161 |

No fallback, no schema refusal, no crash, no retry in either run.

## 2. Cost (QA, from the video item)

`cost_usd` is intake + script + speech + stock and does not include `c_render`; total = `cost_usd` + `c_render`.

| Field | V1 v3 | V1 v2 ref `6f5ad6f4` (3 min, 16:9, 27 Nov) | V1 v2 ref `ca3a4549` (3 min, 16:9, 28 Nov) | V2 v3 | V2 v2 ref `2b3a3ff2` (28 Nov) |
|---|---|---|---|---|---|
| `c_script` (planner, all model calls of the Plan step) | 0.1147 | 0.1262 | 0.1850 | 0.2019 | 0.2331 |
| `c_speech` | 0.0696 | n/a in this list | n/a | 0.0278 | 0.0364 |
| `c_stock` | 0.0093 | | | 0 | 0 |
| `c_intake` | 0.0001 | | | 0.0001 | 0 |
| `cost_usd` | 0.1937 | 0.2427 | 0.2701 | 0.2298 | 0.2695 |
| `c_render` | 0.1293 | not recorded then | not recorded then | 0.0305 | 0.0290 |
| **Total** | **0.3230** | n/a | n/a | **0.2603** | **0.2985** |
| `c_stt`, `c_vidup` | none | | | none | none |

* **Video 2 (like for like, same request, look, shape, language): v3 is 13 % cheaper in total (0.260 against 0.299) and 13 % cheaper in the planner (0.202 against 0.233).** One run each; the v2 plan-only study (`WHITEBOARD_VACCINE_REGRESSION_2026-11-28.md`) shows script cost varying 0.05 to 0.17 with the cache state, so this is inside the noise.
* **Video 1: planner 0.115, `cost_usd` 0.194 against 0.243 and 0.270 for the two QA 3-minute v2 videos on 16:9 (different topics: "astonishing facts", "history of Europe"; no v2 render cost was recorded before 28 Nov).** There is no v2 video of the same topic, so cost is a rough comparison only. The render, USD 0.129 for 3 minutes with clips and stock, is the largest single line and is the same for both planners.
* The planner cost matches the WP3 live plan-only run of 'How vaccines work' (3 min, `backend/tests/fixtures/v3/live_en_3min_report.json`): 0.117.

### Cost per stage (v3)

**Not observable on QA.** `plan.research.v3.stages` (`Ledger.summary()`) is built in `engine/v3/director.py` and returned in `result["research"]`, but `plan_handler` stores neither `research` nor `spend` detail: `plan_r1.json` has no `research` key, the video item holds only the sum under `c_script`, and nothing logs the per-stage table. So the live videos give one number per planner (`c_script`). The only per-stage figures are those of the WP3 plan-only run (same engine, different topic, 3 min EN):

| Stage | USD |
|---|---|
| S0 small calls (queries, language, producer, visual) | 0.0002 |
| S1 beat sheet | 0.0325 |
| S2 scene props, 4 groups | 0.0589 |
| S2r patch of failing scenes, 2 groups | 0.0247 |
| S4 music | 0.0005 |
| **Total** | **0.1168** (this run's whole planner: 0.1147) |

For video 2 the Lambda log lines `WHITEBOARD_SCORE` (one per pass) give the score path but not costs.

## 3. Deterministic quality review

### Video 1, English 3 min real

| Check | v3 (this run) | v2 refs (`6f5ad6f4`, `ca3a4549`) |
|---|---|---|
| Duration against asked | 183 s for 180 | 182, 181 |
| Words / beats / words per beat | 388 / 18 / 15 to 27 (mean 21.6) | 450 / 15 / 25 to 35; 400 / 17 / 20 to 30 |
| Distinct scene types | 11 (clip 3, diagram 4, image 3, definition, kinetic_text, gallery, sequence, bullets, steps, map, flowchart) | 10; 12 |
| Specialised (non clip/image/gallery/title) share of beats | 11 of 18 = 61 % | 9 of 15 = 60 %; 11 of 17 = 65 % |
| Own photos / clips | none supplied; the 3 clips, 3 images and the gallery are stock, each with its credit line on screen | similar |
| Hook | question: "A lighthouse lamp is no brighter than a big oil lamp. So how does its glow reach a ship miles out in the dark?" | |
| Ending | one-sentence summary over a calm clip; no sign-off, no "thanks for watching" | |
| Sources | 5 | |
| Facts spot-checked | Fresnel born 1788 (correct), Flannan Isles keepers vanished in 1900 (correct), keepers nicknamed "wickies" (plausible, in notes) | |
| Whiteboard | not applicable (decision `no`, direction:footage) | |

### Video 2, Spanish 9:16 whiteboard 1 min

| Check | v3 (this run) | v2 reference `2b3a3ff2` (saved fixture `vaccine_es_916_qa_2026-11-28.json`) |
|---|---|---|
| Duration, words, beats | 63 s for 60, 161 words, 8 beats (14 to 23 words) | 60 s, 145 words, 7 beats (14 to 24) |
| Scene types | 8 of 8 whiteboard | 7 of 7 whiteboard |
| Boards | 5 (one beat given a board of its own for lack of room) | 4 |
| **Boards failing the score as first written** | **4 of 5** (before any repair) | 3 of 4 |
| Failing after v2's model-free repairs (fill, mend) | 1 of 5 | 3 of 4 (`failed_before_director` 3) |
| **Patch rounds (v3 loop) / director calls** | **1 round, board 2 (beats 3 and 4), kept `new`** | 1 director call, kept `new`, did not fix |
| **Failing boards at the end** | **0 of 5** | **3 of 4** (the "bad draw" of 28 Nov; the study's mean after the review is 0.5 a video) |
| Items per board, solid drawings per board | 10.4, 8.2 | 10.2, 6.2 |
| Coverage, pen busy, longest idle | 0.50, 0.61, 1.8 s | 0.40, 0.55, 5.7 s |
| Crossed arrows, overlaps, collisions | 0, 0, 0 | 0 (the crossing complaint was added later) |
| Ending | "En resumen: una vacuna es un ensayo sin riesgo que deja a tu cuerpo preparado para la enfermedad de verdad." | "Una vacuna no te infecta: te entrena..." |
| Warning on length | first draft 165 words for a 130-word target, trimmed by v2's length fit to 62 s estimated | |

Score path from the log: pass 1 failed 4, fill 4, mend 1, **fix1 (the v3 patch round) 0**. The v3 whiteboard loop worked as designed: v2's model-free repairs ran first, one model round on the one failing board, accepted by `score.better`.
The first draft overran the length (165 words against about 130): the v3 beat sheet for a whiteboard 1-minute video writes long and the length fit cuts it, as v2 does.

## 4. What I saw in the stills (8 per video, JPEG, in the evidence artifacts)

**Video 1 (1920x1080, stills 960 wide).** Graphics sit on a dark teal abstract background; every title, label and the subtitle bar was legible at 960 px; nothing overlaps; the watermark corner is clear of content. Reveal is progressive (the diagram of beat 2 shows one node and three ghost slots while the narration says "the answer starts with a problem", all four appear later). The Fresnel definition card, the sailor/lighthouse/chart sequence, the Flannan Isles map and the closing clip are good; the night clip with a credit line is dark but readable. Issues:
1. **Bullets with `style: keywords` on sentence items** (beat 13): the renderer takes the first words as the big keyword, so the screen shows "A badly" / "Smoke" in large type followed by the rest. The planner chose that style for full sentences. A readable alternative would have been the plain style.
2. **Diagrams that restate the sentence** (beats 4 and 16: "Lens for a lighthouse -> Ordinary solid glass -> Enormously thick -> And heavy"): the nodes are the narration cut in pieces, no structure is shown. 2 of the 4 diagrams are like this; beats 2 and 7 (flame to sky/sea/ship) do show a relation.
3. Visual rhythm is strong on graphics (11 of 18 beats) and the look was "real": the footage share (clip 3, image 3, gallery 1) is 7 of 18 beats. For a topic whose subject is something you can film (a lighthouse), that is on the low side; v2 refs were comparable (6 of 15, 6 of 17).

**Video 2 (1080x1920, stills 540 wide).** Paper background, hand-lettered text, coloured library drawings, pen moving as it draws. Legible at 540 px, no overlaps, arrows clear of drawings, drawings sized l, key words tied to the words said, the closing board ends on a clear "Vacunación / eficaz / mundo / viruela" picture, end card "Hecho con VideoMK" at the end. Issues:
1. **Sparse lower half of the 9:16 frame**: all five boards fill the top 55 to 60 % and leave the area under the subtitle bar empty (coverage 0.50 is the score's own measure; it passes). Boards 3 and 5 hold only 4 to 5 drawings and written words for about 15 s ("Memoria inmunitaria": book, "memoria", virus, "inmunidad adquirida"). v2's 9:16 boards had the same property (coverage 0.40).
2. Stills taken at the start of a board show a blank board and a resting pen (about 1 to 2 s while the board is cleared and the first item is tied to the 4th to 6th word); that is by design, not a rest of the pen.
3. One word of weak content: "muerto" under the person in board 2 ("version muerta"), and "mundo" under a globe; labels are present but add little.
4. Content accuracy is fine (dead or weakened microbe or one protein, antibodies and T lymphocytes, immune memory, smallpox eradicated).

## 5. How a fallback to v2 is recorded (answer to the coordinator)

When v3 raises, `engine/v3/director.direct` runs the v2 director and stamps the plan `"planner": "v2-fallback"`. What is stored:

| Where | What |
|---|---|
| Video item (`VideosTable`) | attribute `planner = "v2-fallback"` (written by `plan_handler` with the ASSETS_CREATION status update) |
| `plan_r1.json` | `plan["planner"] = "v2-fallback"` (edits copy it) |
| Cost | the failed v3 calls are added to the same `c_script` (`e.v3_spend` / `result["spend"]`), no separate field |
| **The reason** | **not stored.** It lives in `result["research"]["v3_fallback"]` (in memory; `research` is not persisted) and as one CloudWatch WARNING line in `/aws/lambda/v2_plan`: `PLANNER_V3_FALLBACK <ExceptionType: first 300 chars> (spent $x on n call(s))` |
| `GET /users/{id}/videos/{id}` | `planner` is shown **only when it is `v3`** (`get_video.py`); a fallback video shows no `planner` key, exactly like a v2 video |

So a tester cannot see from the API that a v3 request fell back; only the Videos item or the log shows it. See "Issues" 1.

## 6. Issues found (ranked)

1. **Fallbacks are invisible to testers and the reason is not persisted.** A v3 request that silently fell back to v2 looks like a v2 video through the API. Fix first (cheap): store `planner_fallback_reason` (and `v3_cost` / `research.v3` summary) on the video item or in the plan, and return `"planner": "v2-fallback"` from `get_video` for testers.
2. **No per-stage cost on E2E videos** (section 2). Persist `research.v3` (`stages`, `events`, `v3_stages`) into the plan or a sidecar file so the next studies can read costs per stage from QA instead of re-running plan-only.
3. Bullets `keywords` style applied to sentence items; diagram nodes that cut the narration into pieces (section 4). Quality, small; a v3 prop prompt or sanitizer rule (keywords style only for items of at most 3 words; a diagram needs at least one edge that says something the narration does not say).
4. Whiteboard 1-minute first draft overruns by about 27 % (165 words for 130); the length fit repairs it, but each repair is a cut that the beat-sheet prompt could avoid. 63 s for 60 asked, within tolerance.
5. 9:16 whiteboard boards leave the lower 40 % of the frame empty (also v2; not a v3 regression). The score does not measure the empty bottom band.
6. Not checkable from QA: how many S2 groups and patch rounds video 1 used (it depends on the per-stage ledger of issue 2).

## 7. Recommendation

**Ready for broader QA with testers: yes.** Both paths ran end to end with no fallback, no crash, a clean planner stamp, on time (183 s and 63 s), cheaper than or equal to v2 on the one comparable case (-13 %), quality in the same band as v2 on the deterministic checks and in the stills, and the whiteboard score loop reached 0 failing boards where the v2 reference ended on 3 of 4 (one sample each; v2's own mean is 0.5 a video, so this is not proof of a gain). The Spanish v3 path is proven once (language, voice Sergio, narration, whiteboard drawings by Spanish names).
Not yet established: stability over more than one video per case, other languages, 12-minute staged videos, photos and own clips, the cartoon look, and how often v3 falls back in practice. Hence testers should be told to look at `planner` on the item, which leads to the first fix.

Fix first, in order: (1) record the fallback reason and expose `v2-fallback` to testers, (2) persist the per-stage ledger, (3) the keywords-bullets and restating-diagram rules.

## 8. Reproduce and evidence

* Runner (scratchpad, not committed): POST `/users/{sub}/videos/generate` with `{"prompt", "target_minutes", "look", "aspect", "language", "planner": "v3"}` as the QA test user (token from the owner's local `mint-tokens.sh`, never printed), poll GET until COMPLETE.
* Plans: `backend/tests/fixtures/v3/live_wp7_en_lighthouse_3min.plan.json`, `live_wp7_es_vacunas_916_whiteboard.plan.json` (real v3 outputs, usable as recorded fixtures for the validators).
* Stills (JPEG, 8 per video): `test-evidence/artifacts/2026/11/` via two manual records `wp7-v3-live` (labels `v3-live-qa-en-lighthouse`, `v3-live-qa-es-vacunas-wb`).
* Spend: 0.3230 + 0.2603 = USD 0.583 (`cost_usd` + `c_render`; no `c_stt`, no `c_vidup`; no direct Polly or Bedrock calls from this session).

## Addendum (R198): the first live cartoon + staged video fell back to v2

QA video of 29 November, a 12-minute Spanish cartoon (cast fox, priya, bear; board extras; 4K; 85 beats; staged): v3 failed in section 1 (`[s2r.sec1.board] ... 8 of 8 scenes have no usable props after 2 round(s)`), v2 planned it again, and the video then hit the flat $1.50 cap at its Beats step. Findings, numbers and fixes: `docs/COST_CAP_AND_FALLBACK_2026-11-29.md`. In short: the cartoon look with boards and staged long videos had never run live (WP7 covered EN 3-min real and ES 1-min whiteboard only); the board answer of the props call was read in one envelope only (fixed in code, no prompt change; a prompt option is listed there).
