# R430: why the owner's Silk Road video was "very poor and boring", and the fixes

Source: QA video `fc4a120b-370a-551f-b540-be096d45ab21`, "The Silk Road: From Xi'an to Venice", 3 Dec 2026 13:45 UTC, 16:9, 63 s, no uploads, planner v3, knobs `media_invariant_on`,
`text_backdrops_on`, `maps_v2_on`, `visual_style_on`, `sourcing_v2_on` all ON (read from the plan's `ai`). Prompt: "The Silk Road: how silk, spices and ideas travelled from Xi'an to Venice. Follow the main route city by
city, say which empires it crossed, and explain why the sea routes eventually replaced it."
Spend of this investigation: USD 0.00 (reads of the QA row, S3 plan/timeline/checkpoint and the CloudWatch log of the beat step only; two free Openverse GETs to look at what exists for "Saturn V launch").
Fixture: `backend/tests/fixtures/silkroad_r430/silkroad_video.json` (sanitised: no word timings, audio keys, user id). Replay: `backend/scripts/silkroad_replay_r430.py` (offline: real post-passes, real map step with
Wikidata blocked, real timeline builder). Tests: `backend/tests/test_silkroad_r430.py` (40).

## 1. What was on screen, scene by scene (QA data)

| # | Planned (planner v3) | Narration (start) | Picture query / search | Result | Shown as | Backdrop |
|---|---|---|---|---|---|---|
| 1 | `map` route, stops [Xi'an, Venice] | "Silk crossed more than 6,400 kilometres..." | no search | beat step: `element_failed` (Xi'an: not in the offline gazetteer, ambiguous on Wikidata) | `title` "Silk Road, Xi'an to Venice" | the dhow photo, blurred |
| 2 | `image` | "Around 114 BCE, the Han envoy Zhang Qian..." | "Han Great Wall Gansu desert"; 5 attempts: catalog 3 candidates, best 0.313 under the 0.35 floor; Wikipedia: entity "Han Great Wall Gansu" missing; Openverse relaxed: 0 and 0 candidates for the 2 variants; Unsplash: 9 candidates; reviewer (2 calls, 18 candidates) rejected all | lost (`rejected_all`) | R424 repair: `title` "Around 114 BCE" | the dhow photo, blurred |
| 3 | `map` points: Hexi Corridor, Taklamakan Desert, Pamir Mountains, Bactria, Sogdia | "From Chang'an, caravans followed..." | no search | `element_failed` ("Hexi Corridor" ambiguous on Wikidata; the others are landscapes and lands that Natural Earth has no place for) | `title` "Northern Silk Road" | the dhow photo, blurred |
| 4 | `diagram` pills: Han, Kushan, Parthia, Rome's eastern provinces, Venice | "So goods crossed the Han, Kushan and Parthian empires..." | no search | fine | flow of pills (a technical slide) | none |
| 5 | `image` | "But ships could carry more..." | "traditional Arab dhow Arabian Sea"; Wikipedia: entity "Arabian Sea Indian Ocean" missing; Openverse relaxed, 3 variants ("traditional Arab dhow Arabian Sea", "Arab traditional dhow", "Arab dhow"): 3 candidates in all; reviewer (1 call) picked | found: Madinat Jumeirah dhow (a hotel canal in Dubai, CC BY 2.0) | sharp, lower third "Dhow, Arabian Sea, Indian Ocean trade" | none |
| 6 | `timeline`: "Mid-15th c. The sea had won", "Mid-15th c. The land road faded" | "So by the mid-15th century the sea had won..." | no search | fine | two labels with the same date on a plain line | the dhow photo, blurred |

`media_stats` as stored: planned 2, found 1, lost 1, backdropped 1, text_backdrops 3, searches 11, att catalog 4 / openverse 5 / rewrite 2 / unsplash 1 / wiki 3, review picked 1 / rejected_all 1. Note what it did NOT say:
two more scenes had fallen back, and the number "lost 1" hid it.

## 2. Root causes, ranked

1. **Both maps failed, so the video lost the one visual that fits the prompt** (the planner chose them, city by city and the empires). The log of the beat step (`/aws/lambda/v2_beat`, 13:46:55) shows
   `MapUnresolved: "Xi'an" matches several places on Wikidata` and the same for "Hexi Corridor". "Xi'an" was NotFound offline (Natural Earth spells it "Xian"; `fold` keeps the apostrophe as a space, "xi an"), so it went to Wikidata,
   which has several places of that name more than 50 km apart. The five places of beat 3 are lands and landscapes that no populated-place list has. The map step then did what it is built to do: fall back to a title. The fallback
   title was drawn over the video's only picture. `media_stats` counted only picture scenes, so nothing in the telemetry said two maps had gone.
2. **Only 2 of 6 scenes were pictures, and scenes were 10 s long.** `plan.BEAT_S = 10` gives 6 beats a minute; the planner then spent 4 of 6 on map, diagram, timeline and a map. The "VISUAL TOPIC" note said "most beats carry a real picture", but the history
   guide's own line ("a timeline for the sequence, a map for movements") and the prompt's words ("city by city", "which empires") won. One picture every 10 s at best, 1 picture in the whole video at worst.
3. **One picture was every backdrop.** R424 S3 picks the nearest verified picture of the video for every text or fallback scene, with no limit: the dhow photo (the only one) was blurred behind scenes 1, 2, 3 and 6 and shown
   sharp in scene 5. With one picture that is a blur and unblur of the same photo, which is what the owner saw. The picture was a hotel photo in Dubai and was put behind "Around 114 BCE" and "Xi'an to Venice".
4. **The picture search had no ladder for names that are long runs of capitalised words, and no rule about place and period.** "Han Great Wall Gansu" and "Arabian Sea Indian Ocean" are one run each: Wikipedia was asked for the whole run (missing),
   Openverse for two nearly identical variants (0 candidates), so scene 2 reached Unsplash with a query no one knew. The third variant was a duplicate and was dropped (the trace shows only 2 queries). For scene 5 the reviewer was told
   "the subject must match the narration": a dhow matches "dhow". Nothing in its rules said that a hotel's decorative boat in Dubai is not the Indian Ocean trade, or that a replica is not the thing.
5. **A timeline with the same date twice.** The writer's first answer had three dated events (114 BCE, 2nd c. BCE, mid-15th c.). The coverage check ("the narration never says these items") rightly rejected the two dates the narration does not say;
   the repair round then wrote both events in the narration's own words, so both became "Mid-15th c.". Nothing checked the result.
6. **A flow for five empires.** The planner chose a `diagram` (pills) for "Han, Kushan, Parthia, Rome's eastern provinces, Venice". Nothing decides when a sequence of places is a route. (How the diagram looks is another agent's job; only the decision is here.)
7. **Not a cause but a finding (Apollo 11, owner, same day):** a NASA line drawing of a Saturn V ("vehicle configuration") was taken for "a Saturn V launched". The reviewer's rules said "photo" and nothing against drawings, and the Wikipedia lead image is always shown first.

Checked and NOT causes: the catalog (3 candidates for each picture query, all under the 0.35 floor: it did its job), cost caps (`stock_images_per_minute` 14 allows far more than 2), sources erroring (no `err` in any trace), the knobs (all five were on in the plan).
The maps v2 place-noun pass did consider the video (`considered 1, skipped spacing 1, last_beat 1`) and was right to leave it alone: the planner had already made the maps.

## 3. Fixes (each small, deterministic, behind an existing knob; with the knob off the code path is byte for byte what it was)

| # | Fix | Where | Knob | Pinned by |
|---|---|---|---|---|
| F1 | A gazetteer of places of history under the names scripts use (`HISTORIC`: Xi'an, Chang'an, Constantinople, Merv, Palmyra, Ctesiphon, the Hexi Corridor, the Taklamakan, the Pamirs, Bactria, Sogdia, Gandhara, empires pinned on their capitals: Han, Kushan, Parthia, Roman Empire, Rome's eastern provinces, ...). Read by `resolve_marine`, i.e. only by a v2 map; `resolve_offline` is untouched. | `scenes/elements/_resolve.py` | `maps_v2_on` | `test_the_places_of_the_silk_road_resolve_offline...`, `test_a_v1_map_resolves_exactly_what_it_did_before...` |
| F2 | A pin or stop that cannot be placed is left out when at least two places remain (a v2 map of 5 points no longer dies for one unknown name); fewer than two: the map falls back as before. | `scenes/elements/maps.py` `_prepare` | `maps_v2_on` | `test_a_pin_that_cannot_be_placed...` |
| F3 | Backdrop reuse policy: a picture backs at most 2 scenes (1 when the video has 2 pictures, none when it has 1), never two scenes in a row, never a scene next to the scene that shows it sharp, never a picture the reviewer called a diagram, map, drawing or illustration; with no spare picture the shipped loop or the procedural background in the palette of the video's own background (ocean for this video). The picture keeps its slow drift. | `backdrop_plan.assign(spread=...)`, `backdrop.gradient_spec` (palette) | `sourcing_v2_on` (passed by `timeline.py`) | `test_one_picture_is_not_every_backdrop...`, `..._each_backs_at_most_two...`, `..._never_a_backdrop`, `..._palette...` |
| F4 | Reviewer rubric v2: a real photograph or film still of the thing itself, in the right place and period, beats any diagram, map, line drawing or technical drawing (above all for an event: launch, landing, battle, journey); a modern hotel, replica, museum model or modern city standing in for a historic place is not an exact match. The reviewer also answers `fit` (exact or illustrative) and `kind` (photo, diagram, map, drawing). | `stock.REVIEW_SYSTEM_V2`, `review_photos` | `sourcing_v2_on` | `test_the_reviewer_is_asked_with_the_new_rules_only_when_the_knob_is_on` |
| F5 | Second choices: an illustration or a diagram is NOT taken at once. The waterfall goes on (the next source, still inside the cap of 4 reviewer calls per picture); the best second choice is used only when nothing exact exists anywhere, and then it is marked (`pic_kind`), gets an "Illustrative image" second line on its lower third (English) and is never reused as a backdrop. Candidates whose own title says diagram, chart, schematic, drawing, engraving, illustration or map of are shown to the reviewer after the photographs (it sees six at most). | `stock.scout_waterfall` (`judge`, `download`), `stock.photos_first`, `beat_handler.make_photo`, `timeline.py`, `style_plan.py` | `sourcing_v2_on` | `test_an_illustration_is_a_second_choice...`, `..._with_nothing_exact_anywhere...`, `..._a_diagram_loses_to...`, `test_candidates_whose_title_says_diagram...`, `..._lower_third...` |
| F6 | Name ladder: inside a long run of names the sub-names that end in a head noun ("Han Great Wall Gansu" gives "Han Great Wall", "Great Wall"; "Arabian Sea Indian Ocean" gives "Arabian Sea", "Indian Ocean"). The third Openverse variant is the shortest one when the usual third was a duplicate; the Wikipedia route tries up to 2 more phrases when the full names found nothing. | `query_rewrite.broader`, `variants(broaden=)`, `wiki_media.candidates` | `sourcing_v2_on` | `test_a_long_run_of_names...`, `test_the_third_variant...`, `test_the_wikipedia_route_tries_the_sub_names...` |
| F7 | Timeline check: events with the same date are merged; fewer than two left: the scene becomes a title whose second line is the date. | `scene_checks_r430.fix_timelines`, called by `v3/director.py` | `media_invariant_on` | `test_a_timeline_with_one_date_twice...`, `test_a_timeline_keeps_its_distinct_dates...` |
| F8 | Flow decision: a chain diagram of 3 to 8 steps that are all places, lands or empires of the offline gazetteer becomes a route map (not between two maps, not past the map cap of 5 long / 2 short). A chain of ideas stays a diagram; how a diagram looks is untouched. | `scene_checks_r430.flow_to_route` | `media_invariant_on` and `maps_v2_on` (real look, no uploads) | `test_a_chain_of_empires_and_a_port_is_a_route_map...`, `test_a_route_is_not_made_between_two_maps...` |
| F9 | Picture density: with the knob, a video of a minute or more with no uploaded photos plans one beat per 7 s instead of 10 (60 s: 9 beats, 2 min: 17, 3 min: 26), and the "VISUAL TOPIC" note says plainly: at least two beats in three carry a real picture, about one new picture every 7 s, name something concrete in each of those beats, a map only for where things are or a route with the cities in order named in the narration, a diagram never for a list of places or empires, a timeline only for three or more different dates. | `plan.expected_beats`, `v3/prompts/genres._visual_note` | `sourcing_v2_on` | `test_a_visual_video_of_a_minute_has_nine_beats...`, `test_the_visual_topic_note_says...` |
| F10 | Telemetry: `media_stats.elements_failed` and `elements_failed_ids` count scenes of an element (map, chart, ...) that fell back to a title, so "lost 1" can not hide two lost maps again. Present only when something failed. | `media_contract.stats` | always (read only) | the replay |

Apollo 11 (owner, same day): F4 and F5 are the rule asked for. The R427 fixtures hold no Apollo answers (they hold India and WW2); two free Openverse GETs for "Saturn V launch" show photographs exist for it (Apollo 11 launch, countdown, mating, Camera E-8),
so the photograph-first order and the reviewer rule have candidates to work with. The test uses candidate titles of that kind ("vehicle configuration diagram", "line drawing.svg"). The original Apollo plan was not available offline: this part needs a fresh QA video to verify.

Not changed: text contrast over pictures (another agent), how a flow or steps diagram looks (another agent), AWS resources (none), prod (none), the calm pins.

## 4. Before and after (offline replay of the saved plan: `python backend/scripts/silkroad_replay_r430.py`)

| Measure | Before (QA video, reproduced) | After (all knobs on) |
|---|---|---|
| Scenes by type | title, title, title, diagram, image, timeline | map, image-or-title, map, map, image, title |
| Map scenes | 0 (2 planned, both failed) | 3 (2 planned + the empires route) |
| Maps that fail to prepare (QA: Wikidata said ambiguous; replay: Wikidata blocked) | 2 of 2 | 0 of 3 |
| Distinct pictures | 1 | 1 (the search itself needs a fresh video: see section 5) |
| Photo backdrops of that one picture | 4 | 0 (the picture is shown sharp once) |
| Backdrop of the remaining text scenes | the same photo | procedural background in the video's palette (ocean) |
| Text cards (title, timeline, diagram) | 5 | 2 |
| Timeline labels | "Mid-15th c." twice | one title scene: "The sea wins, the land road fades", second line "Mid-15th c." |
| Flow of pills for 5 empires | yes | route map Han, Kushan, Parthia, Rome's eastern provinces, Venice |
| Beats planned for 60 s (knob on) | 6 | 9 |
| Queries for scene 2 | "Han Great Wall Gansu desert", "Han Great Wall Gansu" | the same two, then "Great Wall"; Wikipedia: "Han Great Wall", "Great Wall" after the full name |
| Reviewer on the Dubai dhow | picked (exact, no check of place or era) | asked for place and period: an illustration is a second choice, used only when nothing exact exists, marked and never a backdrop |

Cost of the changes: USD 0 for everything except the reviewer: its calls are bounded as before (at most 4 per picture); the second-choice rule can add 1 to 3 Haiku vision calls (about USD 0.003 each) to a picture whose first
pick was only an illustration, and the 9 beats instead of 6 add 3 more pictures to search and review. Expected per video: about USD 0.02 to 0.04 of reviewer cost, inside the R422 plan's USD 0.05. Search APIs are free.

## 5. What a replay cannot show, and what needs one fresh QA video

The replay has no model and no live search: it proves the decisions (maps resolve, backdrops, validators, ladder phrases, beat count), not the pictures found. To verify on QA: **one** new video with the same prompt, with the code deployed:
expected spend about USD 0.15 (the owner's video cost USD 0.097 in all: script 0.076, speech 0.021, render 0.031, stock 0.0003; plus about 0.03 for 3 more beats and about 0.03 of extra reviewer calls). Look for: 9 beats, 3 or more maps, `media_stats.elements_failed` absent,
the `src.review.out` values (`second_choice`, `picked_second`) in `media["search"]`, at least 4 distinct pictures, and no picture blurred behind a neighbour of its own sharp scene. An Apollo 11 prompt would show the photograph-over-diagram rule
(a second video, about USD 0.15). Not requested here.

## 6. Open points for the lead

* The one-per-7-seconds beat rate changes the length of every no-upload video on QA once deployed (more, shorter scenes; the word budget per beat falls from about 20 to about 14). It rides on `sourcing_v2_on`, so it is ON on QA and OFF on prod until flipped.
* "Illustrative image" is English only (other languages get no second line).
* The route map of the empires pins each empire on its capital (Han: Xi'an, Kushan: Peshawar, Parthia: Ctesiphon, Rome's eastern provinces: Antioch). An editor or a historian may prefer other pins: the table is `HISTORIC` in `_resolve.py`.
