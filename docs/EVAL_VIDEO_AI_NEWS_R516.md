# R516: the "AI this week" evaluation video: why a news / ideas topic comes out as bare cards, the root cause, and the fix

Date 4 Dec 2026. Tracker row R516. Phase 1: read-only analysis, **USD 0** (no model, speech, image or render call; read-only
DynamoDB, S3 and CloudWatch on QA; no deploy, no knob touched, no engine code changed).

Owner, 4 Dec 2026 (phone screenshot of the finished video): use this video as an EVALUATION video; test budget USD 2.00 in
total for it; "the visuals are not really nice. It is just very dumb, no images, not much action"; critically analyse it and
find the improvements to the underground infrastructure. He then added: he wants the RIGHT solution at the ROOT CAUSE, not a
list of patches or more guard rules. He is happy with the Silk Road and Apollo 11 videos.

The six-card overflow of scene 1 is R514 (fixed offline) and is not repeated here.

## 1. The video and the evaluation fixture

| | |
|---|---|
| Video | QA stage, `292666c3-af3f-5c8b-83fc-0aedec922466`, created 2026-12-04 10:02:15 UTC, COMPLETE, rev 1 (no other video with this title on QA or prod) |
| Made from | Android 0.1.0, the owner's account (Max), prompt dictated (`dictation_ids` set) |
| Format | 4:5, 1080x1350, 1080p, platform LinkedIn, English, region GB, captions on, music auto, length 1 minute asked, 67.6 s file (65.2 s timeline + 2.4 s end card) |
| Planner | v3, every stage once, no fallback; look `auto` -> `footage` ("Real pictures tell this topic best."); visual style `editorial`; theme `paper`; background loop `gas-brand-light` |
| Research | mode `web` (research_decide: topic news, time range month), 3 searches, **0 pages read** ("time budget used" after 60.1 s): the script was written from search snippets |
| Knobs on the request | every quality knob on (`sourcing_v2_on`, `media_invariant_on`, `text_backdrops_on`, `flow_v2_on`, `maps_v2_on`, `visual_style_on`, `text_contrast_on`, `creative_brief_on`, `degrade_ladder_on`, `pace_on`, `grounding_all_beats_on`, ...). **No knob is off: this is what the current design produces at its best settings.** |
| Credits | 2 charged (quoted 2) |
| Wall time | 491 s (plan 181 s, render 242 s, finish 61 s) |

### Spend of this video (from the row)
| cost_usd (LLM + speech + STT) | of which script stages | research | speech | c_render | c_stt | c_vidup | Total |
|---|---|---|---|---|---|---|---|
| 0.265953 | 0.209951 | 0.029525 | 0.0246 | 0.04681 | 0.001425 (in cost_usd) | 0 | **USD 0.3128** |

The first beat-sheet call (s1, Sonnet) wrote 8,600 output tokens and was cut off at `max_tokens` (`V3_CUT_OFF stage=s1`):
USD 0.1033 thrown away, then a retry (0.0297) and two length rounds (0.0456; the writer wrote 234 words for a target of 123,
ratio 1.90). **One third of the whole cost of this video bought nothing.** At R358's USD 0.15 of real cost per credit, two
credits cover about USD 0.30: this video is already at the margin line before any picture is added.

### The evaluation fixture (reuse it exactly)
Prompt, word for word (dictated):

> Explain everything that is happening to AI, you know, check where is the direction for the next upcoming weeks and months. What is new, how AI is shaping the work of people, how AI is shaping the jobs, everything.

Options: `aspect 4:5`, `platform linkedin`, `target_minutes 1.0`, `language en`, `locale en`, `region GB`, `visual_style auto`
(look auto), resolution 1080p, captions on, music auto, watermark `videomk` lockup small auto (end card on), no library media,
no documents, no web address, no script, `premium_looks true`, `auto_hold [cartoon, whiteboard]`.
Brief reading: skills `news-explainer`, `explainer-education`; `visual: false`; `whiteboard_fit: false`; cartoon fit false.

Saved with this doc (no account data): `docs/eval_video_ai_news_r516/plan_r1_292666c3.json` (the plan),
`timeline_r1_292666c3.json` (the as-built timeline with the word timings), `v3_checkpoint_292666c3.json` (every planner
stage's raw answer). With these the beat sheet, the props and the timeline can be replayed offline at USD 0.

Fairness note: the prompt asks for "this week". A re-run a day later finds other news. To compare visual changes fairly, use
the **narration of this video as a fixed script** (`fixed_beats`, docs/SCRIPT_MODE.md): same words, only the visuals change
(section 6).

## 2. What is on screen, scene by scene

Stills: `docs/eval_video_ai_news_r516/four_scenes_6_25_38_62s.jpg`, `contact_sheet_1fps.jpg`. Review media (540p copy, stills):
`/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/review_eval_ai_news/media/`.

| # | Time | Kind | Narration (final) | Screen | Concrete things named that could be a picture |
|---|---|---|---|---|---|
| 1 | 0.0-11.8 | diagram (6 cards -> hub) | "This week, Amazon, Apple, Google, Microsoft, OpenAI and Anthropic issued a rare joint warning: AI is a threat to the encryption protecting our data." | Six tiny numbered cards in the top third, hub card appears at 9.5 s; the lower 55 % of the frame is empty for 9.5 s; light paper background | 6 organisations, encryption (padlock, data centre) |
| 2 | 11.8-17.8 | definition | "On Monday, Anthropic said its model found a theoretical way to attack advanced encryption." | "Encryption: Mathematical problems used to lock data so that only the right key can read it." + an example line; dark gradient; chapter plate | encryption, a lab, code |
| 3 | 17.8-20.6 | bullets with icons (2.8 s) | "The NSA says many firms are behind." | "What to do now: No panic / Migrate to stronger cryptography / NSA: many firms are behind"; icons shield, **log-in, rss** | NSA, firms (offices, servers) |
| 4 | 20.6-28.3 | versus | "Meanwhile, models keep moving: Anthropic delayed its next one six weeks, Google's Neon catches up." | 8 text cells: Move / Delay / Race rows; "Risks falling behind" vs "Catching up to Opus 5.5" | two companies, a calendar (six weeks) |
| 5 | 28.3-34.9 | stat (ring counter) | "The IMF estimates about 70% of UK workers do jobs AI could perform or enhance." | "70%" in a ring + label | UK workers (people at work), the UK |
| 6 | 34.9-42.3 | bar chart | "The OECD estimates AI could add 0.4 to 1.2 points of yearly productivity growth." | Two bars "Low estimate 0.4" / "High estimate 1.2" (a range drawn as two quantities) | OECD, productivity (factory, office) |
| 7 | 42.3-48.4 | icons (3) | "The pressure lands first on beginners: summarising, reconciling figures and first drafts." | Document, calculator, pencil icons with labels; light paper background | beginners at work (a junior at a desk) |
| 8 | 48.4-55.7 | bar chart | "In London, 46% of workers are in at-risk roles, against 38% across the UK." | Two bars London 46 / UK 38 | London (skyline, map), the UK (map) |
| 9 | 55.7-65.2 | bullets, spotlight (9.6 s, 2 items) | "So watch two things in the coming months: how fast organisations harden their security, and whether entry-level hiring holds up." | "Two things to watch: 01 ... 02 ..." | offices, a job interview, security |

### The numbers (same measures as R489 / R510; timeline + frame differences, no model)
| Measure | This video | Silk Road R510 (B) | Apollo 11 R489 |
|---|---|---|---|
| Scenes | 9 (9 kinds: diagram, definition, bullets x2, versus, stat, chart x2, icons) | 9 | 9 |
| Scenes with a picture, clip or map | **0 of 9** | 7 of 9 (3 images, gallery, clip, 2 maps) | 6 of 9 |
| Seconds with a picture / clip / map on screen | **0 s of 65.2 (0 %)** | 49.3 s of 61 (81 %) | 41.0 s of 61 (67 %) |
| Longest stretch without a picture | **65.2 s (the whole video)**; `media_pacing {longest_s 65.2, over true}` recorded, not repaired | 8.1 s | 7.7 s |
| First picture | never | 0.0 s | 0.0 s |
| Picture searches made | **0** (`media_stats.searches 0, planned 0, found 0`) | 7 pools | 7 pools |
| Text scenes over a backdrop | 7, all `gradient` (no picture of the video exists to blur) | 1 photo backdrop, 1 gradient | blurred own pictures |
| Mean / longest scene | 7.2 s / 11.8 s | 6.8 s / 9.7 s | 6.8 s |
| New element events (scene starts + reveal cues) | 37, one every 1.8 s on average; 5 gaps over 4 s (26.4 s in all); longest 6.1 s | 29; longest 9.7 s (a held photograph with a slow camera move) | n/a |
| Frame-difference events (an element appears, crop without captions, > 5 grey levels) | 15; longest gap 9.4 s (scene 1), 7.8 s (versus), 7.4 s (OECD chart) | n/a | n/a |
| Camera move on a picture (Ken Burns), footage motion | **none**; the only constant motion is the slow background loop / aurora gradient | every picture scene | every picture scene |
| Words per second | 2.07 | 1.80 | about 1.8 |
| Light / dark flips | 3 (paper diagram -> dark gradient at 11.8 s, dark -> paper icons at 42.3 s, back at 48.4 s) | 0 | 0 |
| On-screen text the voice does not say | definition sentence (17 words), 2 of 3 bullets of scene 3, 5 of 8 versus cells (including an editorial claim "Risks falling behind" in no source sentence) | captions of pictures only | straps only |
| Beats that name a concrete, picturable thing | **9 of 9** (6 organisations, London, the UK, office workers, encryption, the NSA, IMF, OECD) | | |
| Caption chip | dark chip, 2 lines, key-word highlight (same as other videos: fine) | | |
| Sync check | `ok false` (4 early reveals, mean 0.62 s) | `ok true` (0.15 s) | |

**Reading of the numbers.** The graphics are not idle: something new appears every 1.8 s on average, and the bars and the
ring counter animate. What the owner calls "no images, not much action" is precise: **not one picture in 65 s**, no camera
move anywhere, every scene is type on a flat or gradient ground, and the eye has nothing to rest on but words (the voice
says 135 words while the screen shows about 120 others). The Silk Road and Apollo videos have fewer reveal events but a
real picture with a slow camera move on 67-81 % of their seconds; that is the "action" the eye reads.

### Compared with a professional news explainer (craft conventions; general knowledge, not measured here)
1. **A picture under (almost) every line.** News explainers (BBC, Axios, Vox, Bloomberg Quicktake) put a photograph, a
   b-roll clip or an illustration behind most lines; text is laid OVER pictures (lower thirds, kinetic type), rarely on an
   empty ground. Abstract subjects get *people-type* b-roll (an office worker, a data centre, a padlock on code) or an
   editorial illustration, clearly generic.
2. **Organisations shown as marks.** A row of company marks or typeset names over a picture, not a node diagram.
3. **The source on screen.** A headline card or a quoted line with the outlet's name and date ("BBC, 3 Dec").
4. **Numbers as one big figure on a picture or a simple chart that encodes the claim** (a range as a range bar, a share as
   7-in-10 people icons); one number per screen.
5. **A visual change every 2-4 s, motion on every scene** (camera move, push-in, kinetic type), scenes 3-6 s, one
   consistent palette.

This video meets 4 partly (charts and a counter) and 5 partly (reveals), and misses 1, 2 and 3 completely.

## 3. Root causes (proved from our code and this run's records)

### ROOT CAUSE 1: pictures are decided per TOPIC, not per BEAT, and an "ideas / news" topic is told not to use them

The planner never asked for a single picture. The chain:

1. **S0 decides one boolean for the whole video** (`engine/v3/small.py` `S0_SYSTEM`, `visual`): true "when the video is
   mostly about things people SEE ... (places, nature, animals, travel, food ...)"; **false for "ideas, numbers, processes,
   money, software, the invisible and arguments"**. This request: `visual: false` (`brief_reading.planner.visual`).
   `small.visual_topic` adds True only for the three genre files that say `visual: true` (history-story, travel-places,
   science-wonder). `news-explainer` is not one. -> Silk Road and Apollo (history) get the picture rules; a news / jobs /
   policy video does not.
2. **The picture-density rule exists only for visual topics** (`engine/v3/prompts/genres.py` `_visual_note`, R430: "at least
   two beats in three carry a real picture ... never more than two beats in a row without a real picture"). With
   `visual false` the beat-sheet prompt contains **no density rule at all**.
3. **The menu then steers ideas and numbers to text** (`engine/v3/prompts/menu.py` `MENU_INTRO`: "Photographs are for named
   people, places and things, clips for motion and atmosphere, **charts, diagrams and text for numbers and ideas**";
   `PLAIN["image"]`: "a named place, object or person-type"). The news guide's own visuals line
   (`v3/prompts/genres/news-explainer.md`) lists only "a headline card, a map, a timeline, a chart". A news beat is a claim
   about an organisation or a number, so by our own instructions it is never a picture.
4. **The clip ladder is closed for every web-researched video**: `engine/v3/director.py` passes `allow_clips=info["mode"] != "web"`
   (`Case.clips False`, `menu._lines` drops `clip`; `engine/plan.py` line 728 "current events: generic footage would
   mislead"). That rule is right for the EVENT (no stock riot passed off as today's riot) but it also removes generic
   people-type footage for the non-event beats (a junior at a desk, a data centre).
5. **There is no asset class for an abstract or organisational beat.** Sourcing knows two kinds of evidence: stock or
   Commons photographs of visible things, and stock clips. Stock photos are rejected when they show "logos, brand names"
   (`engine/stock.py` review prompt, deliberate); Commons logos are refused (`engine/wiki_media.py` line 122, deliberate,
   licence/trademark); generated pictures (`engine/image_ondemand.py`, catalog, knob `image_enabled` true on QA) are only
   reached as the miss path of an `image` beat's stock search. A beat that is an idea ("AI threatens encryption", "pressure
   on beginners") or an organisation has **no reachable picture path**: the only thing the system can draw for it is a
   text graphic.

Evidence: the plan has 0 `image`/`gallery`/`clip`/`map` beats; `media_stats {searches 0, planned 0, found 0, beats 9}`;
`look.families {graphics: 1.0}`. Across the 35 real-look v3 videos on QA that carry media stats, this is **the only one with
zero pictures**, and the only news / web-research one: the failure is specific to the topic class, not random.

The rule that removed the most news-like card is part of the same design: the beat sheet first had `headline` for beat 1,
`checklist` for 3 and `pictogram` for 6 (s1 retry answer in the checkpoint). The specialised-type cap
(`engine/v3/stages.py` `SPECIAL_MAX_SHARE = 0.3`, `sheet_problems`) counted 6 specialised beats of 10, allowed 3, and
flagged exactly beats 1, 3 and 6 (recomputed from the saved answer with the code's own spreading formula). The repair turned
them into `diagram`, `bullets` and `stat`. The cap exists to push the writer back to the "plain ten" (which include
photographs), but for an ideas topic the writer's plain choice is again text, so the cap only removed the headline card.

### ROOT CAUSE 2: the visual contract is measured after the fact and can only be repaired with pictures that were already found

* The cadence is checked at TIMELINE time (`engine/qa_defects_r440.pacing`, `PACE_MAX_S = 10`): it recorded `longest_s 65.2,
  over true` and shipped the video. The repair (`engine/qa_defects_r449.repair_pacing` -> `qa_defects_r464.repair_pacing`)
  can only use **spare pictures found by sourcing** (R487: never a picture twice; R492: spares must share meaning). With 0
  searches there are 0 spares, so the repair has nothing to work with: correct by design, useless for this video.
* The media invariant (R424, `engine/media_contract.py`) guards a different promise: a scene that NEEDS a picture never ships
  as a bare card. A plan that never asks for a picture passes it trivially (`media_contract.checked 0`).
* The look's own measurement counts text graphics as "real": `engine/art_direction.measure` line 713, `share = media +
  graphics (+ boards)`. So `recipe footage`, "Real pictures tell this topic best", `share 1.0, min_share 1.0, ok true`, with
  0 % pictures. The record the app shows the owner states the opposite of what was made.
* There is no plan-time check of picture cadence for a non-visual topic: `sheet_problems` checks the photo budget (a ceiling),
  clip share (a ceiling) and specialised share (a ceiling), never a floor.

In plain words: **the system has ceilings on pictures and guards against wrong pictures, but no floor and no plan for which
picture each beat gets.** For visual topics the prompt's density note happens to provide the floor, and those videos look
good. Everything else falls to text.

### Contributing causes (real, but not the root)
| # | What | Where | Kind | Evidence |
|---|---|---|---|---|
| C1 | The length cut runs AFTER the props are written and ignores them: "So: no panic, but migrate." was cut, the bullets still show "No panic / Migrate"; "But exposure is not redundancy." (the key nuance) and "Now to work." cut; the 56.4 % beat dropped | `engine/length.fit_script`, called in `engine/v3/director.py` line ~451 after the props stages | wrong order | checkpoint s1r vs plan narration; `PLAN_NOTE_CODES ['length_check_long','length_cut']`, "cut 3 sentences and 1 beats (28 words)" |
| C2 | The writer overshoots 1.9x and hits `max_tokens` (8,600 tokens), USD 0.10 lost | v3 s1 stage | prompt/limit problem | `V3_CUT_OFF stage=s1 tokens_out=8600`, `V3_LENGTH_BUDGET ratio=1.90` |
| C3 | Light paper scenes (diagram, icons) between dark gradient text scenes: 3 flips | `engine/backdrop_plan.TEXT_TYPES` excludes `diagram` and `icons` | wrong default | timeline backdrops: None, gradient x5, None, gradient x2 |
| C4 | Icons resolved to meaningless glyphs: the props model gave `arrow`, `alert`; the plan has `log-in`, `rss` (an RSS feed icon for "NSA") | icon name resolution by Lucide tags (`scenes/elements/_pm_icons.find_icon` path) | bug | s2.g1 answer vs plan props |
| C5 | Research read 0 pages (time budget used): no article text, so no quotable headline and nothing for a source card | `engine/research*`, 60 s budget | budget | `research: reads 0, error 'time budget used'` |
| C6 | A range drawn as two bars ("Low estimate / High estimate"); a 2.8 s scene with a heading and 3 bullets; small type in the 4:5 versus | props stage / chart element | element choice | stills |
| C7 | Six-cards-in-a-row overflow | R514 (fixed offline, not deployed) | bug | |

Not a cause: knobs (all on), the render, the captions, the voice, the music.

## 4. The architectural fix (removes root causes 1 and 2 for every video of this kind)

**A visual-evidence plan per beat, with a floor and a ladder that never ends in an empty card, checked at plan time.**

### 4.1 The contract
Every beat of a real-look video carries, in the beat sheet (same s1 call, no new call):

```
"visual": {"evidence": "photo | clip | illustration | map | chart | marks | source | type",
           "subject": "<concrete noun phrase: 'a junior analyst at a laptop', 'London skyline', 'padlock over code'>"}
```

* `photo` / `clip`: a real thing or a people-type (as today, sourced from stock / Commons / our catalog).
* `illustration`: an idea with no photograph (encryption, risk, productivity): our image catalog first (free reuse), else
  ONE generated picture (`image_ondemand`, house style, no text, no logos, no real people), labelled "Illustration".
* `map`: a named place (London vs UK: a UK map with London lit).
* `chart`: a number, drawn OVER a picture or illustration of its subject (the number is the foreground, the subject the
  ground), never on an empty gradient.
* `marks`: named organisations as a row of **typeset wordmarks** (their names in our type, neutral colours: no trademark
  logo files) over a picture of the beat's subject.
* `source`: a headline / source card made from the research record (outlet name + date + the headline text we read), our
  own design, never a fake screenshot of their site.
* `type`: kinetic text only, allowed for at most one beat in four and never two in a row.

### 4.2 The floor (one rule for all real-look videos, two tiers instead of a yes/no)
* Visual topics (today's S0 `visual true`): as now (2 beats in 3 with a photo/clip; the R430 note), so Silk Road and Apollo
  are unchanged.
* Every other real-look topic (news, ideas, money, work): at least **one beat in two** with `photo | clip | illustration |
  map`, the first beat among them, and **never more than 8 s (about two beats) without one**.
* S0's `visual` stays, but only chooses the tier; it no longer switches pictures off.
  Where: `engine/v3/prompts/genres.py` `_visual_note` (two tiers), `engine/v3/prompts/menu.py` `MENU_INTRO` (numbers and
  ideas get a picture ground; "charts, diagrams and text for numbers and ideas" goes), `engine/v3/schemas.py` (the `visual`
  field), `v3/prompts/genres/news-explainer.md` visuals line.

### 4.3 Checked at plan time, in the existing repair rounds
`engine/v3/stages.py` `sheet_problems`: a floor check next to the existing ceilings (picture-class beats per tier, longest
run of beats without one, the first beat). It produces ordinary problems, repaired in the s1r rounds that already exist (no
extra call when the first answer passes; at worst one more round, about USD 0.02-0.03). The specialised-type cap counts
`headline`, `pictogram`, `counter` and `kinetic_text` as plain for the news tier (they are the news vocabulary).

### 4.4 A sourcing ladder that ends in a picture, not in a card
`engine/v3/stages.py` beat stage / `engine/media_plan.py`: for each beat, try in order: stock or Commons photo of the
`subject` -> our catalog (free) -> a generic clip of the subject (allowed again in web mode for NON-event subjects, with the
"Illustrative footage" label; never for the event itself) -> one generated illustration (cap 3-4 per video, cached in the
catalog for reuse) -> only then the existing text fallback over the video's own blurred picture. Each rung keeps the current
guards (R487 no repeat, R492 meaning, labels from the record, no faces cropped, no logos).

### 4.5 The record tells the truth
`engine/art_direction.measure`: the real look's `share` counts media only (graphics reported separately); `ok` false when
the floor is missed; the timeline's `media_pacing` uses the same definition, so the QA scorecard and the app say the same
thing.

### Effort, cost, risk
| Part | Effort | Cost per video | Risk to the videos the owner likes |
|---|---|---|---|
| 4.1-4.3 contract + floor + plan-time check | 2-3 days with tests (fixture replays below) | USD 0 to 0.03 (one more repair round at worst) | Low: visual topics keep their tier and already exceed the floor (Silk Road 7/9, 81 %; Apollo 6/9, 67 %); a replay of `tests/fixtures/qa_r510`, `qa_r490`, `qa_r464` through the new check must give 0 new problems |
| 4.4 ladder incl. illustrations and non-event clips | 2-3 days | +USD 0.01-0.03 picture review; + up to USD 0.18 when 4 illustrations are generated (0.044 each, catalog reuse makes later videos free) | Low-medium: new rungs act only where today the beat would be text; guards unchanged; recording / cut-out / own-media paths untouched |
| 4.5 honest record | 0.5 day | 0 | none (telemetry) |
| C1 length fit before the props (or a cut that keeps every sentence that names something on screen) | 0.5-1 day | saves money (no props for dropped beats) | low: the calm pins render fixed timelines |

Credits (R358): today's video costs USD 0.31 for 2 credits (about USD 0.30 of cost room). Fixing C2 (the s1 cut-off) saves
about USD 0.10 and pays for the pictures. Generated illustrations must carry their own credit line (proposal: +1 credit when
two or more were generated for the video, a line in `margin_report.py`, a price test) unless the catalog served them.

## 5. Ranked plan (impact x effort x risk)

| Rank | Change | Type | Visible effect on THIS video | Cost / video | Deterministic test | Live check |
|---|---|---|---|---|---|---|
| 1 | Visual-evidence contract + two-tier floor + plan-time check (4.1-4.3) | ROOT | 4-6 of 9 beats get a picture-class visual (London, office workers, encryption, data centre) | 0-0.03 | replay the saved s1 answer of `292666c3` through `sheet_problems`: must flag the 65 s stretch; Silk Road / Apollo fixtures: 0 new problems | part of the experiment (6) |
| 2 | Sourcing ladder with illustration and non-event clip rungs (4.4) | ROOT | the abstract beats (encryption, pressure on beginners) get a picture instead of a card | +0.01 to 0.18 | saved pools + stand-in reviewer (the R512 replay harness): every beat ends on a picture or a labelled fallback | experiment |
| 3 | Honest look record (4.5) | ROOT (telemetry) | the app no longer says "real pictures" over 0 pictures | 0 | unit test on this plan: `ok false` | none |
| 4 | Length fit before props (C1) | quick, structural | no unspoken bullets; the "exposure is not redundancy" nuance kept | saves | replay the plan: every on-screen item is spoken | none |
| 5 | s1 overshoot / `max_tokens` (C2) | quick win | none visible; -USD 0.10 | saves 0.10 | recorded answer sizes | none |
| 6 | News vocabulary: `headline` / `source` card from the research record, `marks` wordmark row, range bar, pictogram allowed past the cap | quick win | scene 1 becomes "BBC, 3 Dec: Tech companies issue urgent call ..." with six wordmarks over a data-centre picture | 0 | local stills (`local_render.py`) | experiment |
| 7 | Backdrop coherence (diagram, icons get the same backdrop as text scenes) (C3) | quick win | no light/dark flips | 0 | calm-pin style still compare | none |
| 8 | Icon resolution: refuse tag-only matches such as `rss` for "alert" (C4) | quick win | sensible icons | 0 | unit test on the 3 names | none |
| 9 | Research reads at least 2 pages for news (C5) | quick win | a real headline to quote | +0.005 | recorded fetch | experiment |

What NOT to build:
* No real company logos (Commons logos, Brandfetch, Clearbit or scraped): trademark and licence risk at scale; our own
  `wiki_media` refuses them on purpose. Typeset wordmarks are always safe.
* No fake screenshots of news sites (impersonation); a source card in our own design only.
* No generated pictures of real people, real companies' products or the actual event presented as real.
* No generic stock footage presented as the news event itself.
* No more after-the-fact guard rules or repair passes on top of the timeline: the fix belongs in the plan.
* No AI video generation for b-roll (cost far above the credit price), no A/B batches of many plans.

## 6. Experiment design for the USD 2.00 (phase 2; nothing run in phase 1)

Build first, offline, USD 0: ranks 1, 3, 4, 5 (and 6-8 if cheap) on a branch, with
(a) the replay of this video's saved beat sheet through the new check (must fail the floor today, the stand-in repaired
sheet must pass), (b) the Silk Road R510 / R490 and Apollo R464 fixture replays (0 new problems, calm pins unchanged),
(c) local still renders of the new scene treatments (`local_render.py`), (d) the scorecard below as a script, run on the
baseline timeline (it must reproduce this doc's numbers). Then rank 2 (the ladder) with the R512-style replay harness.

Live, on QA, one video at a time, stop at the cap, same test account (Max, unlimited test account), recorded with
`--manual`:

| Run | What | Same as | Expected cost (from this video's fields) |
|---|---|---|---|
| 0 | Baseline | `292666c3` itself (already made, free). Optional re-run of the baseline in script mode only if the lead wants a same-day baseline | 0 (or about USD 0.15-0.20 in script mode: no research, a short s1) |
| A | ROOT FIX, script mode: the 9 narration lines of `292666c3` as `fixed_beats`, same options | the words are identical: only the visual planning differs | about USD 0.20-0.40 (script stages about 0.08-0.12, speech 0.025, render 0.05, picture review 0.02-0.05, up to 4 illustrations 0.18) |
| B | ROOT FIX, the original prompt word for word (end to end, fresh news) | the owner's real flow | about USD 0.30-0.50 (research 0.03, script 0.11-0.21 after C2, render 0.05, pictures as A) |
| Reserve | one repeat of B only if A and B disagree, or a 9:16 check | | up to USD 0.50 |
| Total | | | **about USD 0.55-0.90, worst case with the reserve about 1.40; hard stop at 2.00** |

Scorecard (all from the timeline and the file, no model; the measures of section 2: timeline scene kinds and reveal cues,
ffmpeg frame differences on the frame without the caption band at 10 fps; turning them into a small committed script is part
of the offline work):
1. picture-class seconds share (baseline 0 %; aim at least 50 %), 2. longest stretch without picture-class evidence
(65.2 s; aim at most 8 s), 3. first picture (never; aim at most 4 s), 4. longest gap without a new element (6.1 s; aim at
most 4 s), 5. distinct scene kinds and no kind more than twice in a row, 6. on-screen words not spoken (definition, 2
bullets, 5 cells; aim: every listed item spoken), 7. named things shown (0 of 9 beats; aim at least 5), 8. light/dark flips
(3; aim 0), 9. wrong pictures (aim 0: every picture's record supports its label, R487/R492 rules), 10. cost and credits
(USD 0.31 / 2 credits; aim at most USD 0.30 per 2 credits or a priced extra credit), 11. the owner's side-by-side rating,
baseline vs A vs B, watched blind on his phone (the decisive line).

Fair judging: A against the baseline is the clean test (same words); B shows that the whole flow works on a new day. Do not
retry a run that looks bad: a bad run is a result.

## 7. Questions for the owner (with the recommendation)

1. **Generated illustrations for abstract ideas** (encryption, risk, productivity), labelled "Illustration", at most 3-4 per
   video, about USD 0.044 each, reused from our catalog when one fits? Recommendation: yes, Max and test accounts first;
   priced by R358 (an extra credit only when generation ran).
2. **Companies and organisations as typeset name marks (our font), never their real logos?** Recommendation: yes; real logos
   only if one day a licensed logo source is bought.
3. **Generic stock footage in news videos for the non-event beats** (an office, a data centre, people at work), labelled
   "Illustrative footage", never for the event itself? Recommendation: yes.

## 8. Phase 1 spend
USD 0. Reads only: DynamoDB `get-item`/`scan` (projection) of the QA and prod video tables, S3 `ls`/`cp` of this video's
generation folder and MP4, CloudWatch log filter on `v2_plan`, one SSM `get-parameter` (clips config, read). Local ffmpeg for
stills, the 540p copy and the frame differences.
