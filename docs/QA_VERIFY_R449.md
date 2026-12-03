# R449 verification: one Apollo 11 video after the second-round fixes

Date 3 Dec 2026. QA stage only (account 552357225438, eu-west-1). One video, as approved (cap USD 0.30). No application code changed, no deploy, no retry.
QA was deployed from `7bf8c81c` (stack `videomk-qa` UPDATE_COMPLETE 21:07 UTC; the QA deploy worktree is at that commit). Knobs (`plans_admin.py config show --stage qa`): `sourcing_v2_on`,
`media_invariant_on`, `text_backdrops_on`, `flow_v2_on`, `text_contrast_on`, `maps_v2_on`, `visual_style_on`, `sketchboard_layout_v3_on` all True (the plan's `ai` block confirms it, with `scene_i18n_on` True).
Same test account and request as R448 and R438 (prompt verbatim, `target_minutes` 1.0, 16:9, 1080p, language en, `visual_style` auto, price quote token; no script).

| | R449 (this run) | R448 |
|---|---|---|
| Video id | `173d98c2-880c-57e8-b117-f58518e20dc7` | `a6ed796b-1b10-561d-88cf-9882aea72aee` |
| Spend (cost_usd + c_render + c_stt + c_vidup) | USD 0.1688 (0.138192 + 0.030572 + 0 + 0) | USD 0.1751 |
| Wall time | 290 s | 312 s |
| Planner / fallback | `planner: v3`, no `v3_fallback` field, every v3 stage ran once | v3 |
| Scenes / length | 9 / 61 s (63.4 s file with the end card) | 9 / 61 s |
| Picture scenes | 6 of 9 (67 percent): 5 single images, 1 gallery | 3 of 9 (33 percent) |
| Sharp picture seconds | 39.9 s of 61 s | 20.8 s of 61 s |
| Distinct pictures | 5 (the crew portrait is used 4 times, see N1) | 4 |
| Longest stretch without a picture | 8.4 s (`media_pacing: {longest_s: 8.4, at: 0be1e53f, over: false}`), first picture at 0 s | 14.7 s, first at 13.9 s |
| Beats found / planned / lost | 6 / 6 / 0 | 3 / 5 / 2 |

Review folder (video, stills, contact sheets, saved plan, timeline, candidate pools; not published):
`/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/qa_r449_video/` (`v2/original.mp4`, `contact_sheet.jpg`, `stills/`, `v2/s3/`, `cands/`).

## Against the goals
| Goal | Result | What the video and the trace show |
|---|---|---|
| Landing beat shows an Apollo 11 Lunar Module photo | PASS | Scene 4 (20.3 s): Commons "Final checkout of Apollo 11 Lunar Module (48275159806)", the real LM-5 in the assembly building (not on the Moon), lower third "Lunar module Eagle" + "Illustrative image". Trace: `mission: hit, q "Apollo 11 Eagle lunar module"`, `review: picked_second via wiki, 7 calls, 36 cands` |
| Launch shows Apollo 11, never Skylab | PASS, with a wording flaw | Scene 2 (7.4 s): Commons "Saturn V 9", NASA, "The Apollo 11 Saturn V moves ... down the crawlerway toward pad 39-A", 20 May 1969. It is the rollout, and the lower third says "Saturn V liftoff" (N5). No Skylab frame anywhere. Trace: `guard: {calls 2, refused 1, why "year:1105 vs 1969"}` |
| Splashdown never Apollo XIII | PASS | Scene 8 (45.9 s): NASA `6900604`, date_created 1969-07-24, the Apollo 11 recovery. Trace: `guard: {calls 1, refused 6, why "mission:apollo 15 vs 11"}`, `review: picked_second via wiki` |
| Kennedy speech photo present | NOT MET (not exercised) | This plan has no Kennedy picture beat. Kennedy is only named in the closing kinetic text ("That kept Kennedy's 1961 promise"), drawn over a blurred copy of the Aldrin photo. No Kennedy photo in the video |
| Density and gap better than R448 | PASS | 6 of 9 picture scenes, 39.9 s sharp, longest stretch without a picture 8.4 s; `media_stats`: `found 6, lost 0, planned 6`, no `max_gap_s` field |
| `media_pacing.repaired` | Not needed | No `repaired` list: nothing was over 10 s, and this plan has no title scene to repair. The repair is still unproven live |
| Lower thirds are whole phrases | PASS | "Saturn V liftoff", "Lunar module Eagle", "Buzz Aldrin, Tranquility Base, 1969", "Apollo 11 splashdown" |
| Chapter plate at the chapter's first scene | PASS | Chapter 3 "The way home" appears at 40.5 s on the flow scene, top right, clear of the flow title; chapters 1 and 2 at 7.4 s and 20.3 s |
| Notice on galleries with doubtful photos | NOT EXERCISED; one notice missing elsewhere | The gallery was a first choice (`review: picked`). Three single images carry "Illustrative image". Scene 1 has `pic_kind: illustrative` and shows NO notice (N2) |
| No blank or bare cards, text contrast | PASS, one flaw | No bare card; quote and closing text sit on blurred photo backdrops and read well; captions and credit chips readable. The opening number is drawn over a face (N3) |

Other trace fields: `media_stats.review: {picked 2, picked_second 4}`, `searches 66`, `att.guard 6`, `att.mission 8`; `media_contract: {checked 6, violations 0}`; `media_backdrops: {assigned 2, tiers {photo 2}}`;
`sync: {items 7, anchored 6, late 1, mean_abs_delta 0.222, ok false}`; `loc: blocked` and `smithsonian: no_key` on every beat (as before).

## New defects seen in this video (not fixed here)
1. N1, scene 3 (13.2 s) and the whole video: the gallery shows the SAME photo three times. The three queries ("Neil Armstrong / Buzz Aldrin / Michael Collins astronaut portrait") each chose Commons `Apollo 11 Crew.jpg`
   (assets `img_f94fe563g0/g1/g2_1515a9a5.jpg`, one hash; ledger entities "Apollo 11 Neil Armstrong crew", "... Buzz Aldrin crew", "... Michael Collins crew"). Scene 1 uses the same file and scene 5's backdrop is its blurred copy.
   The crew portrait is on screen sharp for 14.5 s of the first 20.3 s. Likely cause: the mission group puts the mission's crew picture first for every shot, and neither `make_gallery` nor the video-wide pick removes a file already chosen (no de-duplication across the shots of a gallery or across beats).
2. N2, scene 1 (0 s): the beat asked for "astronaut on lunar surface 1969" and got the crew studio portrait (`review: picked_second via related, kind illustrative`, `pic_kind: illustrative`), and no "Illustrative image" line is drawn: the scene has no overlay at all
   (an image scene with a `word` stat gets no lower third). The pool held "Apollo 11 lunar surface panoramic views (S69-44465)"; the reviewer did not take it.
3. N3, scene 1: the stat "650 million" is drawn across Michael Collins's face for about 6 s. The stat word has no face or subject avoidance on a picture.
4. N4: three real Apollo 11 photographs (the rollout, the LM checkout, the recovery) are marked "Illustrative image". The reviewer returns them as a second choice (kind illustrative) because they are not the exact moment asked for (liftoff flames, Eagle above the Moon, parachutes). Honest, but it reads as doubt about genuine pictures.
5. N5, scene 2: the lower third says "Saturn V liftoff" (from the alt) over a rollout photograph.
6. N6, trace only: `guard.why "year:1105 vs 1969"` (launch beat) reads a number that is not a year as a year; `"year:2000 vs 1969"` on the crew gallery is probably a GPN-2000 id. One candidate refused in each case, no visible effect here, but real pictures with such ids may be refused.
7. N7: the flow "Returning to Columbia" draws four rising blocks (Ascent stage, Lifted off, Rejoined Collins, Columbia); rising steps say growth, the content is a sequence. Cosmetic.
8. N8: `sync.ok false` (1 late of 7). Not audible in the stills; not checked by ear.

## Verdict
The R448 failures this plan exercised are fixed live: no Skylab, no Apollo XIII, an Apollo 11 lunar module for the landing, density doubled, no gap over 10 s, whole lower thirds, chapter plate on time.
Not proven: the Kennedy photo (no such beat), the gallery notice, the pacing repair. Recorded as FAIL because the Kennedy goal is not met and because of N1 to N3, which any viewer sees in the first 20 seconds.
