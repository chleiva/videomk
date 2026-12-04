# R490 verification: one Silk Road video, to see whether the picture and label fixes (R464, R487) hold on another subject

Date 4 Dec 2026. Tracker row R490.
QA stage only (account 552357225438, eu-west-1). One video, approved by the owner on 4 Dec 2026 (expected about USD 0.17, cap USD 0.30). No retry, no second video, no A/B, prod not touched.
Verdict: FAIL, mixed. The label rule holds on a second subject (no strap names anything its picture's record does not say) and a spare picture was shown live for the first time. But the spare that opens the video is the Colosseum of Rome under "6400 km" of "desert and mountain", the Colosseum is then seen again in the gallery, the gallery shows two of the four empires the voice names, and the sea map draws its route across the land of Indochina and stops short of the Red Sea its caption promises.

## What QA was running
Stack `videomk-qa`, not deployed for this run: last update 2026-12-04 01:07:22 UTC, the R489 deploy of main at `7ddeda78` (contains R487). No cdk or deploy process was running (`pgrep -fl 'cdk|deploy_'` empty).
The code packages of the live `v2_beat` and `v2_timeline` functions (LastModified 01:07:30 UTC) were downloaded and the whole `backend/lambdas` tree of `7ddeda78` (458 Python files and the rest) compared with each: identical, no file differs.
Main is five commits ahead of QA (R476, R477 voice and music pickers: `plan_handler.py`, `sound_choice.py` and others; no picture, label, map or timeline code). They are not on QA and were not tested.
Knobs (`plans_admin.py config show --stage qa`): `sourcing_v2_on`, `media_invariant_on`, `text_backdrops_on`, `flow_v2_on`, `text_contrast_on`, `maps_v2_on`, `visual_style_on`, `scene_i18n_on`, `sketchboard_layout_v3_on` all True.
Same test account and request as R438 and R489 (`target_minutes` 1.0, 16:9, 1080p, language en, `visual_style` auto, price quote token; no script, no uploads). The prompt, word for word as in R438:
"The Silk Road: how silk, spices and ideas travelled from Xi'an to Venice. Follow the main route city by city, say which empires it crossed, and explain why the sea routes eventually replaced it."

| | R490 (this run) | R438 Silk Road | R430 baseline (the owner's "very poor and boring" video) |
|---|---|---|---|
| Video id | `5b8125c7-ce88-595a-aeed-0f65d5d3ba77` | `6e427e16-cd59-5a24-8121-e0b02d7100ed` | n/a |
| Spend (cost_usd + c_render + c_stt + c_vidup) | USD 0.1551 (0.113735 + 0.041394 + 0 + 0) | USD 0.1426 | n/a |
| Wall time | 371 s | 393 s | n/a |
| Planner | `planner: v3`, every stage once, no fallback | v3 | n/a |
| Scenes / length | 9 / 61 s (63.4 s file with the end card) | 9 / 61 s | 6 beats / 63 s |
| Scenes with a picture | 6 of 9: 4 single images (one is a spare), 1 gallery of two, 1 stock clip | 5 of 9 (4 photos, 1 clip) | 1 picture, blurred under four scenes |
| Sharp picture seconds | 39.8 s of 61 s | 32.5 s | n/a |
| Different files shown sharp | 7 (6 photos, 1 clip), each once | 5, each once | 1 |
| First picture | 0.0 s (the spare) | 7.4 s | n/a |
| Longest stretch without a picture | 6.4 s of text (`media_pacing: {longest_s: 6.4, at: ec38fcbe, over: false, repaired: [0bc9f187], before_s: 7.9}`); the longest scene that is not a photograph is the route map, 8.2 s | 7.4 s of text; the map 8.2 s | n/a |
| Picture beats planned / found / lost | 5 / 5 / 0, but the gallery lost 2 of its 4 pictures | 6 / 5 / 1 | n/a |
| Spares stored / shown | 1 in the plan (2 spare files downloaded) / 1 | n/a | n/a |
| Maps | 2, both drawn; 4 and 3 stops | 2, complete (6 and 4 places) | 2 planned, both failed |
| Flows, timelines | 0, 0 | 0, 0 | 1 flow of pills, 1 broken timeline |
| Text-only scenes | 1 (the closing line) | 1, plus a counter | n/a |

R438 numbers for sharp seconds, first picture and longest stretch were worked out here from the saved R438 timeline; its document does not state them.

Review folder (not published): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/review_silkroad_r490/media/` (`review_540p.mp4` 4.3 MB, `contact_a.jpg`, `contact_b.jpg`, three worst stills, two good ones).
Raw run folder: `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/qa_r490_video/` (plan, timeline, candidate pools, stored pictures with the spares, 40 stills, the original file).

## The plan this time
1 number "6400 km" (planned as a number scene; shown over a spare picture), 2 Xi'an city walls, 3 route map Xi'an to Constantinople, 4 gallery of the empires (four pictures asked for), 5 clip of a camel caravan, 6 Venice, 7 dhow, 8 sea route map, 9 closing line "Silk began a link that never broke." (text over a blurred picture).
Against R438: no title-over-a-photo fallback for the empires (a gallery instead), no "Han Great Wall" strap on a Ming wall, Venice is a scene of its own and not a stop on the map.

## Scorecard
| Line | Result | What the video and the trace show |
|---|---|---|
| One sharp use per file | PASS by the letter, FAIL to the eye | Seven files, each sharp once. But two of them are the Colosseum: the spare that opens the video (0 to 7.9 s, Commons "Colosseum of Rome, Italy") and the gallery's own first picture (22.8 to 24.4 s, Commons "Rom (IT), Kolosseum -- 2024 -- 0610"). Different photographs, the same building twice in a film about the Silk Road. The scan signature does not match two photographs of one monument, and is not meant to |
| Labels name only what the record says | PASS | Four straps. "City walls, Xi'an" + "Illustrative image" over a file whose record says "City wall of Xi'an" (the planner wrote "City walls, Xi'an, China"; "China" is not in the record and was dropped). "Illustrative image" alone on the spare and on the dhow (the planner's "Trading dhow, Indian Ocean" was dropped: the record says "A traditional wooden boat sails on the blue ocean"). "camels walking across sand dunes" on the clip, a plain description in small letters (the record's tags say desert, sand, dunes, caravan, camels). No strap on Venice or on the gallery. No wrong name anywhere |
| Wrong region or era | FAIL | The opening: the voice says "Over 6,400 kilometres of desert and mountain, all for a cloth: silk" over the Colosseum at dusk. Marked "Illustrative image" in small letters, so not a false label, but the first eight seconds of a Silk Road video are Rome. The Xi'an walls are the Ming walls under "In 114 BCE"; marked "Illustrative image", acceptable. The reviewer refused every Great Wall picture for "Great Wall of China Han" (13 offered, all the later wall): the wrong-era strap of R438 (D7) is gone, at the cost of the picture |
| Spare stored | PASS | Gallery beat: `spare: {calls 2, n 1}`, `att.spare 2`. One spare in the plan with a record of its own; a second spare file (a Hagia Sophia picture) was downloaded and not kept (one per gallery, as built) |
| Spare shown, pacing repair | PASS as built (first time live), poor result | `media_pacing.repaired: [0bc9f187]`, `before_s 7.9`: the number scene became an image scene with `spare_of: fd25f2b0`. First picture at 0.0 s instead of 7.9 s. The only spare in the video was a picture of Rome; nothing asks whether a spare fits the words it is shown under |
| A number over a spare sits low and readable | PASS, with a flaw | "6400 km", `word_at: low`: its baseline sits at about 62 % of the height, over the arcades; there is no face in the picture. White with a shadow, readable in every still. A dark soft patch behind the "km" is visible against the sky (`worst1`); it fades in and out |
| First picture by about 4 s | PASS | 0.0 s |
| No stretch over 8 s | PASS | 6.4 s (the closing line); the route map is 8.2 s of map |
| Gallery of different pictures | FAIL | Four asked for (Han, Parthian, Roman, Byzantine), two shown: the Colosseum for 1.6 s, Hagia Sophia for 5.1 s. The voice names four empires. `review: rejected_all` for two shots: the Great Wall (era, see above) and "Nisa Parthian ruins Turkmenistan", where the Commons search returned four census maps of Turkmenistan and one photograph of ivory rhytons. No label on either picture, so the viewer is not told which empire is which. The spare was a second Colosseum, so it could not fill a place either |
| A lost picture is a clean text scene | NOT EXERCISED | No whole beat lost its picture. The two lost gallery shots vanish silently |
| Maps | First PASS, second FAIL | Route map (14.6 to 22.8 s): Xi'an, Samarkand, Baghdad, Constantinople, in the right order and places, labels large and readable, title "The Silk Road". It ends at Constantinople; Venice follows as a photograph two scenes later (R438 drew six stops to Venice, with Dunhuang). Sea map (48.0 to 54.6 s): Guangzhou, Strait of Malacca, Colombo. The planner's fourth stop "Red Sea" is not in the timeline, yet the caption still says "Sea route from China to the Red Sea". The route is two straight lines, and the first crosses Vietnam, Cambodia and the Malay peninsula: a sea route drawn over land (`worst2`). R438's sea map used curved arcs |
| Map stops in step with the voice | FAIL (new) | `sync: {items 10, anchored 6, early 6, late 0, mean_abs_delta 1.207, ok false}`. Every anchored stop on both maps appears before it is named: Xi'an 0.65 s, Samarkand 1.28 s, Baghdad 1.64 s, Constantinople 2.07 s, Malacca 0.84 s, Colombo 0.76 s early. Cues are 1.0, 1.9, 2.8, 3.7 s: the fixed pace of `sync.lead_in`, which takes over when the first stop is named after 1.0 s. R438 and R489 both had `ok true`, 0 early |
| Flow diagrams | NOT EXERCISED | None planned |
| Backdrops | PASS | One: the closing line over the blurred Venice picture, which is sharp three scenes earlier, not next to it. Not one picture under several scenes (the R430 fault) |
| Text over picture contrast | PASS | Chapter plates, straps, the number and the closing line are readable in every still |
| Caption chips | PASS | Dark chip, white text, the spoken word in blue; never over a label or a map stop. Two lines at most |
| Credit lines | PASS | "Photo: Wilfredo Rodríguez (CC0)", "Photo: xiquinhosilva (CC BY 2.0)", "Photo: Anil Öztas (CC BY 4.0)", "Photo: Lewis J Goetz / Unsplash", "Video: Irfan_the_unstopable / Pixabay", "Photo: Vyacheslav Argenberg (BY 4.0)", "Photo: Omar / Unsplash". Short, readable in the 1280-pixel stills. No raw HTML in the ledger (R438 D11) |
| Notices | PASS | "Illustrative image" on the spare, the Xi'an walls and the dhow; none on Venice (an exact pick), the gallery or the clip |
| Years | NOT EXERCISED | No year guard fired; the only dates are spoken ("114 BCE", "mid-15th century") |
| Strips and blur | PASS | No strip. Smallest stored picture 1920 x 1209; nothing soft |
| Density | PASS, better than R438 | 6 of 9 scenes, 39.8 s sharp, first picture 0.0 s (R438: 5 of 9, 32.5 s, 7.4 s). F9's 2 in 3 is met by count. One of the six is the Rome spare |

Other trace fields: `media_contract: {checked 5, violations 0}`; `searches 46`; `review: {picked 1, picked_second 2, rejected_all 1}`; `own_first: {calls 1, n 4}`; `maps_v2: {maps_added 0, considered 1, skipped: first_beat, spacing, last_beat}`. Narration 43.1 s of the 61 s (107 words), as in R438 (47.5 s) and R489 (44.2 s).

## What every scene looks like (all 40 stills looked at)
| Scene | Time | On screen | Remarks |
|---|---|---|---|
| 1 | 0 to 7.9 s | The Colosseum at dusk, "6400 km" large and low, small strap "Illustrative image" | Wrong place for the words. The number is readable |
| 2 | 7.9 to 14.6 s | Gate towers on the Xi'an city wall, chapter plate "A cloth that crossed a continent", strap "City walls, Xi'an" + "Illustrative image" | Right city, later wall; honest |
| 3 | 14.6 to 22.8 s | Map "The Silk Road", four stops joined from east to west, caption "Main Silk Road route, Asia to Europe" | Correct and readable. Bare map for the first second; stops come before their words |
| 4 | 22.8 to 29.5 s | The Colosseum by night (1.6 s), then Hagia Sophia (5.1 s); chapter plate "Empires on the road" | Two of four; the Colosseum again; no labels |
| 5 | 29.5 to 35.9 s | Aerial clip of a long camel train on dunes, strap "camels walking across sand dunes" | Fits. The camels are small in the frame; a car is visible far off |
| 6 | 35.9 to 41.4 s | Santa Maria della Salute across the water, a gondolier in front | Fits "At the end stood Venice". No label. A grey, flat picture |
| 7 | 41.4 to 48.0 s | A wooden sailing boat on a blue sea, chapter plate "Why the sea won", strap "Illustrative image" | Fits, honest |
| 8 | 48.0 to 54.6 s | Map "The Maritime Silk Road", three stops, caption "Sea route from China to the Red Sea" | Line over land; ends at Colombo |
| 9 | 54.6 to 61.0 s | "Silk began a link that never broke." over a blurred picture | Readable |
| End card | 61.0 to 63.4 s | "Made with VideoMK", videomk.com | Fine |

No text on a face. No bare card. Watermark on every frame.

## Do the fixes hold on a second subject?
* Labels from the record (R487): yes. Three planner alts were cut or dropped to what the records say; nothing false is on screen. The price is visible too: the strap on the best-matched pictures is only "Illustrative image".
* No file twice (R487): yes for files. The rule does not see two photographs of one monument, and the spare rule produced exactly that.
* Spares beside a gallery (R487) and the pacing repair with a spare (R464 D5): fired live for the first time, with a number over the spare in the low band. The mechanism works; the choice was bad, because the only test of a spare is that it is genuine or marked, not that it suits the words of the scene it lands on.
* Era rule of the reviewer (R430): held (no Ming wall named Han), and left the gallery short.
* Against the R430 baseline: no single photo under four scenes, no pills, no broken timeline, both maps drawn. Still far better than that video.
* Against R438: more pictures and an opening picture; a worse sea map (straight over land, caption and route disagree), map stops out of step, a worse opening picture (R438 opened on a number over a blurred caravan clip, which suited the words).

## Defects seen in this video (not fixed here)
1. The opening spare is Rome's Colosseum under words about desert and mountain. Likely cause: the pacing repair takes the best spare by `qa_defects_r487.spare_rank` (genuine first, then words shared with the beat, then nearest); it only orders spares, so with one spare in the plan it takes that one, even with no shared word. There is no floor ("shares no word with the scene: leave the number scene as it was").
2. The same monument twice. Likely cause: the gallery's spare came from the same search group as the gallery's own picture ("Roman Colosseum": five Commons files of the Colosseum); a spare should come from a different question than a picture already on screen, or be refused when its record names the same entity (`entity: Colosseum` on both).
3. Gallery of four shows two, with no labels, while the voice names four. Likely causes: the planner asked for "Great Wall of China Han", which no stock source can meet; the Commons search for Nisa matched the country (census maps) and not the site. When a gallery loses half its shots the narration is not touched and nothing on screen says which empire is shown.
4. Sea map: the stop "Red Sea" is dropped between plan and timeline (the saved beat keeps three resolved stops; no note in the trace says why) while the caption keeps "to the Red Sea"; and a "route" map joins sea stops with straight lines over land. The curved "arcs" mode of R438 did not have this.
5. Map stops appear up to 2.1 s before they are named (`sync.ok false`). Cause seen in the code: `engine/sync.py` `lead_in` replaces the word anchors with a fixed pace as soon as the first stop is named later than 1.0 s ("Caravans left Xi'an" puts it at 1.65 s). Its own report then counts them as early.
6. The clip strap is the search description in small letters ("camels walking across sand dunes"); it tells the viewer what they already see. Known from R438.
7. A dark patch behind the number is visible against a bright sky.

## Still unproven live
* A lost picture as a clean text scene; the last net against a repeat after a repair.
* The person rule (a person asked for by office and name); the year and mission guards on this subject.
* A spare chosen among several (ranking); only one existed.
* Flow diagrams, timelines, map insets: none in this plan.
* The strip and size gate and the scan comparison: nothing triggered them.
* Sound: not listened to, in this run or in any of the earlier ones. The file has an audio track of 63.4 s; music, voice quality, loudness and the pronunciation hint for "Zhang Qian" are unjudged.
* One video is one plan. A second Silk Road plan could differ on every line above.

No second video was made.
