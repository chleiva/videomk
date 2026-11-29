# Engine v3 review: lean prompts, staged planning, model routing (2026-11-29)

Phase 1. This is a read-only review and a plan. Nothing is implemented here. Live spend: **USD 0.00**. All sizes were measured offline:
`director.direct` was run with fake model callables on 6 scenarios (EN 3 min explainer, 30 s TikTok, 12 min staged, whiteboard, cartoon, ES),
QA flags on (WHITEBOARD, VECTOR_SCENES, PRESENTERS, POLYGLOT, BG_*), 40 music tracks and 6.5k characters of research notes. The harness is in
the evidence artifact. Token counts are about chars / 3.8. Prices come from `engine/llm.py` DEFAULT_PRICES and were checked against Anthropic's
list price (Sonnet 5.5 $2 / $10 per M, cache read 0.05x; Haiku 5.5 $0.10 / $0.50). Bedrock bills these as a partner, so check the AWS bill once.

Glossary. **v1** = `generate_video/` (legacy). **Engine v2** = the Step Functions infrastructure (`backend/engine_v2.py`). This review's
**"v3" is the planner only**: the prompts and flow inside the Plan step. To avoid a name clash with the infrastructure, the switch is called
`planner` (`v2` | `v3`), not `engine`.

---

## 1. Inventory of LLM calls (ranked by system prompt size)

### 1a. Plan step (`engine/handlers/plan_handler.py` -> `engine/director.py`), per video

"Sys" and "User" are characters as sent, measured. Cost uses the measured QA token counts in `docs/COST_LEVERS_2026-11-28.md` and `docs/COSTS.md` where they exist; otherwise it is estimated.

| # | Call (file:function) | Model / effort / max_tokens | Sys chars (tok) | User chars | Decides | Parse / on failure | Runs per video | Est. $ per video |
|---|---|---|---|---|---|---|---|---|
| 1 | Director script, whiteboard look (`plan.generate_plan`) | Sonnet 5.5 / medium (None -> medium) / 6k + 2.6k per min, up to 32k | **56,301 (14.8k)** | 6,852 | everything: beats, narration, scenes, props, music, voices, theme | `parse_plan_json` + `validate_plan`. Invalid, too short, too long, uncovered items, unused photos -> the **whole script is asked for again** (1-2 retries) | 1, retries in 2 of 3 QA plans | 0.06-0.13, retry +0.12 |
| 2 | Director script, cartoon / real look | same | **46,418-48,007 (12.2-12.6k)**, of which 22,530 cached | 6,852 (3 min), 2,846 (30 s) | same | same | 1 + retries | 0.04-0.09 (1 min), ~0.10 (3 min) |
| 3 | Staged outline (`staged.generate`, 12 min) | Sonnet / medium | 17,414 (4.6k), not cached | 6,703 | sections, goals, queries | JSON, retry once | 1 | ~0.03 |
| 4 | Staged sections (`staged.write_section`) | Sonnet / medium | ~47k each (director prompt + SECTION_ADDENDUM) | ~25k notes | the beats of one section | as #1, **sent in parallel, so no section reads the cache** | 4-6 | 0.4-0.7 |
| 5 | Whiteboard board review (`whiteboard_policy.review`) | Sonnet / WB_REVIEW_EFFORT (medium) / up to 32k | 10,445 (2.7k) | 2,148+ | rewrites the failing boards from `score.py` complaints | JSON, cut off once on QA and paid twice | 1 if boards fail | 0.04-0.10 |
| 6 | Producer / skills (`skills.select`) | **Haiku 5.5 / low / 120** | 3,398 | ~80 | which craft guides apply | ids, fail-open (defaults) | 1 | <0.001 |
| 7 | Art direction (`art_direction.choose_auto`) | **Haiku / low / 320** | 1,634 | ~250 | **the look of the whole video** | JSON; an empty answer is asked again (seen in the harness) | 1-2 | <0.001 |
| 8 | Length extension (`length.extend_script`) | Sonnet / medium | 1,513 | 3,653 | lengthens short beats | JSON | when short | ~0.02 |
| 9 | Grounding check (`quality.ground_check`) | **Haiku / low / 4,500** | 1,920 + plan | notes + plan (~10k) | **flags AND rewrites narration** with unsupported specifics | JSON, fail-open | 1 (QUALITY_FIXES) | ~0.002 |
| 10 | Research agent loop (`researcher.research_web`) | Sonnet / medium / 4,000 per turn, **no prompt cache** in `complete_tools` | ~1,200 + growing tool results | up to 5 turns | which sources the script sees | JSON verdict; failure -> keep all sources / encyclopedia | when web mode or thin notes | 0.03-0.05 + Tavily 0.008/search |
| 11 | Vector / cartoon classify (`vector_policy`) | Haiku / low / 160 | 1,256 | ~60 | cartoon scenes allowed | JSON, retried on empty | 1-2 | <0.001 |
| 12 | Polyglot extract / finish (`polyglot`) | **Haiku / low / 400 and 3,000** | 1,246 / ~2k | | who speaks which language; **translates spoken lines** | JSON | only POLYGLOT requests | 0.002 |
| 13 | Background (`background.choose`) | Haiku / low / 300 | 999 | 135 | moving background style | JSON, fail-open | 1 | <0.001 |
| 14 | Scene repair (`quality.repair_scenes`) | Haiku / low / 1,800 | 541 + scene docs (~22k) | rejected scenes | fixes invalid scenes | JSON, fail-open (title card) | when scenes were rejected | 0.003 |
| 15 | Research decide (`researcher.decide`) | Haiku / low / 260 | ~900 | brief | web or encyclopedia, queries | JSON + regex backstops | 1 | <0.001 |
| 16 | Wikipedia query writer (`research.gather_notes`) | Haiku / low / 120 | small | | search terms | text | 1 (+1 per section) | <0.001 |
| 17 | Language + variant (`language.detect_variant`) | **Haiku / low / 20** | 380 | ~60 | video language and accent | ISO code; bad answer -> default | 1 | <0.0001 |
| 18 | Photo curation (`curate`): contact sheets + story | Haiku vision / low / 1,800; story on Sonnet / medium / 4,500 | 1,395 + ~1.5k | sheets of 10 photos | which photos are usable, the story | JSON | photo videos only | 0.01-0.03 |
| 19 | Deck path (`deck_plan`) | Haiku vision + Sonnet | 1,152+ | | slide reading, plan | JSON | deck videos only | n/a |

Measured plan-step totals on QA: 1-minute video $0.035-0.065 for the script, whiteboard plans $0.09-0.33 (with retries and reviews). 3-minute research videos cost $0.121 in total, speech included (`docs/COSTS.md`).

### 1b. Before and after the Plan step (intake, media selection, uploads)

None of these prompts is cached. H = Haiku 5.5, S = Sonnet 5.5. Image tokens use w·h/750.

| # | Call (file:function) | Model / effort / max | Sys chars (tok) | Images | Decides | On failure | Runs | $ / 3-min video | Critical |
|---|---|---|---|---|---|---|---|---|---|
| M1 | Request check + question (`common/intake.py:check`, own client, 4 s timeout) | H low / 700 | **9,075-9,632 (2.5k)** | 0 | block / unsupported / look / one question | regex fallback (`safety.screen`), fail-open; **cost not recorded** | 1 at create, 0-2 in brief, 1 per deck, 1 per upload transcript | 0.0004-0.0012 | **yes**: blocks or strikes users |
| M2 | Library brief (`clip_brief.generalise`) | H low / 1,200 | 7,651 (2.0k) | 0 | may a search become a reusable library brief | fail-closed; cost discarded | per beat without a library hit (flag) | ~0.006 | medium |
| M3 | Sketch-object names (`media_policy.judge_names`) | H low / 1,500 | 6,018 | 0 | allowed names + English name | fail-closed; cost discarded | 1 per whiteboard video | 0.0004 | low |
| M4 | Generated-clip gate (`clip_gate.judge`) | **S low** / 500 | 5,881 | 6 frames | clip fit for the library | fail-closed; cost not added to the video | per generated clip | 0.008-0.013 each | yes |
| M5 | Generated-image QA (`catalog_make.qa_check`) | H low / 1,200 | 5,463 | 1 (786 tok) | quality + policy | fail-closed; cost discarded | per generated image | ~0.0004 each | yes |
| M6 | Drawing policy (`media_policy.vision_check`) | H low / 1,000 | 4,705 | 1-6 | policy of a new drawing | fail-closed | per new drawing | ~0.001 | medium |
| M7 | Photo story (`curate.make_story`) | **S medium** / 4,500 | 3,386 | 0 | arc, chapters, unused photos | mechanical grouping, silent | own-photo videos | 0.025-0.05 | medium |
| M8 | Deck writer (`deck_plan.write`) | **S medium** | 2,114 + craft | 0 | deck narration | slide text as narration | per 15 slides | 0.05-0.11 | medium |
| M9 | Upload safety (`vidup_analyse.vision_verdict`) | H low / 800 | 2,204 | 1 sheet (1.9k) | policy verdict | fail-closed; **any category = account strike** | per upload | 0.0003 | **yes** |
| M10 | Clip pick (`clips._review` -> `stock.llm_review`) | H low / 800 | 1,533 | ≤12 posters | 1 of 12 or none | provider order, then verify | per clip segment | ~0.003 | medium |
| M11 | Photo sheets (`curate.describe`) | H low / 1,800 | 1,395 | 1 sheet (960) | caption, quality, **exclude** | exclude fails open | per 10 photos | 0.002-0.005 | **yes**: drops user photos |
| M12 | Slide reading (`deck_plan.understand`) | H low / 2,500 | 1,152 | 6 slides | visual, zones, exclude | text only | per 6 slides | 0.005 | medium |
| M13 | Clip verdict (`clips.verify`) | H low / 300 | 1,079 | 3 frames | does it show the subject (score ≥ 7) | fail-closed, but `ok:true` without a score passes as 10 | ≤3 per clip segment | ~0.001 | medium |
| M14 | Clip query rewrite (`clips.rewrite_query`) | H low / **120** | 1,037 | 0 | new stock wording | "" = no retry | ≤1 per clip beat | 0.0003 | low |
| M15 | Library search parse (`library_search.parse_query`) | H low / 300 | 988 | 0 | text, dates, places | regex fallback | per search (not per video) | 0 | low |
| M16 | Stock photo pick (`stock.review_photos`) | H low / 800 | 825 | ≤6 | 1 of 6 or none | **fail-open** to provider order | 1-2 per image beat | ~0.004 | **yes**: wrong photo ships |
| M17 | Upload description (`vidup_analyse.describe`) | H low / 2,500 | 720 | 1 sheet | per-second lines + summary | kept without description | per upload | 0.0005 | low |
| M18 | Library picture verdict (`catalog_pick.verify`) | H low / 300 | 555 | 1 at 1280 px (1.2k) | does it fit this moment | fail-closed | ≤3 per image beat (flag off) | 0-0.007 | medium |
| M19 | Zero-tolerance second opinion (`intake._confirm_zero`) | H low / 700 | 482 | 0 | confirms a block | keeps the verdict | rare | ~0 | **yes** (account hold) |
| M20 | Photo pins (`_pm_vision.locate` ×2) | H low / 700 | 146 | 1 (524) | pins for labels | photo without pins | 2 per annotated_image | 0.0005 | low |

Typical 3-minute stock video, M-calls only: about **$0.01**. Own-photo video +$0.03-0.055 (story). Deck +$0.06-0.12. The three Sonnet calls (M4, M7, M8) are about 90 % of this.
Dead code: `usermedia._REVIEW`/`analyze` (only tests call it). v1 `generate_video/bedrock.py` is out of scope.

---

## 2. Critical findings (ranked)

Severity: **S1** = it ships wrong content or wastes money on every video. **S2** = quality or cost risk on some videos. **S3** = hygiene.

| # | Sev | Finding | Evidence |
|---|---|---|---|
| F1 | S1 | **The director prompt is 46-56k characters (12-15k tokens), not 32k.** It has 102 rule bullets. About 49 % of it is the 40 scene-type specs (22.5k), shown whatever the look. A **whiteboard video gets all 40 specs plus 9.9k of whiteboard rules**, while the whiteboard block says "EVERY beat's scene is of type `whiteboard` (no other scene type, no photographs, no clips, no charts)". The photo scene types (chapter_card, photo_collage, photo_frame) are shown without photos; code/equation/maps are always shown. | harness dumps; `plan.py:38-66,160-216` |
| F2 | S1 | **The output schema contradicts itself on music.** The JSON template says `"music": {"style": "<id>", "energy": 3}` (`plan.py` template line 16 of the prompt). The rules say `{"track": "<id>", "changes": [...]}`. Code reads `track` (`sanitize_music`). | prompt lines 16 vs 98 |
| F3 | S1 | **Scene-order contradiction.** `title`: "never as the first scene (open on a picture...)". `chapter_card`: "Never as the video's first scene (use title)". | prompt lines 19, 58 |
| F4 | S1 | **Every retry asks for the whole script again**, from the same prompt plus one line of error, without the previous answer. A trim retry (script valid but 10-20 % long) cost 8,600 output tokens and was cut off at the limit, after which the first script was used anyway (QA, $0.12 wasted per retry, in 2 of 3 whiteboard plans). `length.fit_script` already cuts long scripts deterministically. | `plan.generate_plan:1047-1118`; COST_LEVERS §1 |
| F5 | S1 | **Content-changing calls run on Haiku at low effort:** the grounding check rewrites narration (#9), polyglot translates spoken lines (#12), art direction picks the whole look (#7). These are the calls the owner distrusts. | `director.py:175,232,104` |
| F6 | S2 | **Same rule said 4-7 times.** Hook: 7 times (Rules, Craft, Ten principles, Engagement, Educational guide). "Never the same scene type twice in a row": 5. "Name the items in the order shown": 3 separate rules (lines 143, 153, 197). Grounding / never invent: 18 + 20 mentions. Ending / takeaway: 7. "No greeting / in this video": 4. Repetition makes the model over-weight these rules and makes changes hard (you must edit 5 places). | prompt lines 88-200 |
| F7 | S2 | **Soft contradictions on style.** "No slogan as a last line that only says the point again" (line 95) vs "end on one line the viewer can repeat" (168, 199) vs "End by restating the one idea in a single plain sentence" (educational guide, 187). Numbers: "write numbers rounded ('about 300')" (94) vs counter "never round a figure" (67) and "every number on screen is also in the narration" (152). Clips: "at least ONE BEAT IN THREE, up to 45 %" (29) vs "use the extra types SPARINGLY, most beats stay plain" (30) vs "for VISUAL topics nearly every beat carries a photograph" (97). Pauses: "usually zero under 2 minutes" vs "up to one beat in three" for mood videos (the right one depends on the genre, so it should come with the genre guide). | prompt |
| F8 | S2 | **Rules the code already enforces** take prompt space and add pressure for no gain: field length limits (`sanitize_props` truncates), photos per minute (`enforce_image_budget`), kinetic_text 3 per video (`MAX_KINETIC_PER_VIDEO`), silent beats never first/last/two in a row (`enforce_silence`), title card first (`enforce_opening`), music changes at most 2 (`sanitize_music`), META word ban (`about_the_pause`), captions "clear of the platform's buttons" (render), the legit/safety decision (already done by `intake.check` in `sf_launcher.py:379` before the plan). | `plan.py:580-1010` |
| F9 | S2 | **The music library is 7.2k characters of every prompt** (40 tracks), outside the cached prefix, and is re-sent on every retry and every section. Picking a track is a separate, easy decision. | prompt lines 98-139 |
| F10 | S2 | **The cache covers only 22.5k of 46k characters**, and staged sections are sent in parallel, so they all write the cache and none reads it. `complete_tools` (research loop) never caches its growing history. | `llm.complete_tools` `system_blocks(system, False)`; `staged.py:219` |
| F11 | S2 | **Haiku 5.5 thinks by default, and thinking counts against max_tokens.** max_tokens 20 (language) and 120 (skills) can come back empty ("60 came back empty on QA", `director.py:203` comment). The harness shows the empty-answer retry doubling art-direction calls. On Haiku 5.5 thinking can be turned off at effort <= high; for one-word classifications it should be. | `llm.complete`; Anthropic model notes |
| F12 | S2 | **Output format by prose.** Every call says "Return ONLY JSON..." and is parsed with regex/`_json_obj`. Structured outputs (`output_config.format`, or a strict tool) would remove the format text and the "no JSON object" failures. Forced `tool_choice` returns a 400 on Sonnet 5.5, so a tool must use `auto` + `strict: true`, or use `output_config.format`. **Check that Bedrock InvokeModel accepts `output_config.format` for these models** before relying on it. | `plan.parse_plan_json` |
| F13 | S3 | Three craft blocks overlap: the "Ten principles", "Publish quality" and "ENGAGEMENT" blocks are always added, plus the genre guide. Together they repeat the Rules block. | `skills.render`, `engagement.block` |
| F14 | S3 | `plan_handler._look_attribute` calls `logger.exception`, but the module has no `logger`. If `art_direction.record` raises, the except block raises NameError and the plan fails. Fix it in any package. | `plan_handler.py:142` |
| F15 | S3 | Engine flags are env vars read when the module is imported, and policies use process-wide globals (`_active` under `scope()`). Two planner versions must never run in parallel threads in one container, and a model choice for v3 must be passed as `model=`, not read from env. | `llm.py:13-87`, `vector_policy.py:262` |

Findings outside the director (media and intake):

| # | Sev | Finding | Evidence |
|---|---|---|---|
| F16 | S1 | **Upload safety: "unsure" becomes an account strike.** The prompt says "When you are unsure whether something belongs to a category, it does" and the code records a strike for any non-"none" answer, whatever `sure` says. Nudity and hate symbols have no category id, so they fall into other_harm. | `vidup_analyse.py:77-101,275` |
| F17 | S1 | **Spend not recorded** (breaks the R182 spend rule): intake's own client returns text only; costs of `clip_brief`, the image QA gate, `clip_gate` and the object checks are thrown away (`_c`, `_cost`, `_gate_cost`, `_jcost`). | `image_ondemand.py:253,341`, `clip_ondemand.py:178`, `object_ondemand.py:351,400` |
| F18 | S2 | **Intake prompt contradicts the product**: "never promise generated visuals" while images and clips on demand exist; "cartoon characters may each speak their own language" stated even when that look is off; "the languages it has (listed above)" with no list; option label ≤24 chars vs code 36. Many of its rules are already code (`settle_unsupported`, `clean_questions`, `_FORM_WORDS`, early returns). One 9k prompt serves both the 4 s safety-only callers (create, deck, upload transcript) and the question step; a safety-only prompt would cut their input by about 60 %. | `intake.py:200-225,319,436` |
| F19 | S2 | **Fail-open / fail-closed holes**: `clips.verify` passes `ok:true` with a missing score as 10; `curate` `exclude` fails open and silently drops photos; the stock photo review fails open while the clip review fails closed. | `clips.py:537`, `curate.py` |
| F20 | S2 | **Wasted output**: clip/stock reviews ask for 12 scores that `parse_review` never reads; `catalog_pick` asks for a `reason` it drops; DESCRIBE asks the model to do frame-time arithmetic. Stock REVIEW asks for a "landscape photo" in 9:16 videos. | `clips.py:450`, `stock.py:277,283` |
| F21 | S2 | **Photo story size rules contradict each other** (collage 3-9 vs 4-6 vs 5-9, sequence 2-5 vs 2-3), and `fit_layout` overrides all of them anyway. | `curate.py:289-311` |
| F22 | S3 | `clip_gate` has three overlapping reject signals (own flags, the rubric, `policy`), stricter than its own rubric ("medical", "political"); runs on Sonnet where Haiku might do (fixture comparison first). `catalog_pick` sends a 1280 px preview where 512 px would do. | `clip_gate.py:39-40,118` |

---

## 3. Workflow or agent? The honest answer

**Today it is a workflow, not an agent.** Code decides every step: language, then producer, research, look, one giant script call, then validators and
fixers, then more small calls. The model never chooses what to look at or when it is done. The one real agent loop is the web researcher
(tools `web_search` and `read_page`, a budget, and a verdict). Model output feeds 20+ deterministic steps that rewrite it (policies, length fit, opening,
silence, image budget).

**That is mostly the right shape for this product.** The inputs are known before writing: look, format, platform, length, language, photos,
clips, dialogue. Code can choose the right context for free, with no extra round trip and the same result every time. A tool-using planner that
"pulls the scene spec it needs" would pay one more turn (latency, and re-reading the prefix), add non-determinism (two runs fetch different specs),
and make failures harder to replay. The bloat is not caused by being a workflow. It comes from **one call that is told everything, for every
case, several times over**.

Where model-driven steps do beat the single giant call:

| Idea | Verdict | Why |
|---|---|---|
| Plan, then expand (beat sheet first, then scene props) | **Yes, core of v3** | The writer decides the story without 22k of prop syntax. Code then loads the specs of only the 4-8 types the beat sheet chose. The props call is smaller, schema-bound and cheaper (Sonnet low). Long videos already do this (`staged.py`). |
| A validator the model sees (check, then patch) | **Yes, but code calls it, not the model** | `validate_plan`, `sync.coverage_problems`, the length check and the whiteboard `score.py` already exist. v3 runs them and sends back **only the failing beats with their errors, in the same conversation** (append-only, so the prefix is a cache read), and asks for a JSON patch of those beats. No full rewrite. A `check_plan` tool the model calls itself would only add turns. |
| Research agent | **Keep as an agent** | Already lean (1.2k chars). Add caching of the growing history and lower the effort (see §4). |
| Rules served by tools (`get_rules("music")`, `get_scene_spec("map")`) | **No** | Code knows when a rule applies. Use deterministic selection (snippets per look / format / feature) in the prompt, not tool calls. |
| Music and background as separate small calls | **Yes** | An independent, easy choice from a menu. Take it out of the script prompt (−8.7k chars) and give it to a small call or to code. |
| Whiteboard drawing menu by retrieval | **Already there** (`wb_retrieval`) | Show only the ~60 drawings relevant to the topic, not all ~330. |

---

## 4. Recommended v3 design

### 4.1 Stages (single video, up to 12 min; staged long videos keep the same shape per section)

```
request -> [code] context assembly (look, format, language, voices, features)       no model
        -> [S0] small decisions, one call: language+variant, genre, look              Haiku low, thinking off, structured output
        -> research (unchanged: encyclopedia, or the web agent)                       Haiku queries / Sonnet agent
        -> [S1] BEAT SHEET: title, description, mood, beats[{narration, scene_type,    Sonnet 5.5 MEDIUM (complex, critical)
               intent, chapter?, speaker?, pause?}]
        -> [code] validate the beat sheet: length, word counts, items said in order,   no model
               scene types allowed by the look, photos and clips placed
        -> [S1r] if it fails: same conversation, the errors + failing beat numbers ->   Sonnet medium, small output, cache read
               patch of those beats only (one round, then deterministic fallbacks)
        -> [S2] SCENES: props for each beat, given narration + type + intent,          Sonnet 5.5 LOW (medium complexity)
               with the specs of the chosen types only (whiteboard: board spec + retrieved drawings)
        -> [code] sanitize_props / policies / score.py (whiteboard)                    no model
        -> [S2r] failing scenes or boards only -> patch                               Sonnet low (whiteboard: medium, as measured)
        -> [S3] fact check: Haiku flags beats with unsupported specifics ->            Haiku low flags, Sonnet low rewrites
               Sonnet low rewrites only the flagged beats
        -> [S4] music + background from the catalogue, given title/mood/chapters       Haiku low, structured output (or code)
        -> [code] length fit (cut), opening, silence, image budget, voices, polyglot   unchanged deterministic steps
```

What each stage sees:

| Stage | System prompt (target) | User content |
|---|---|---|
| S0 small decisions | 2k chars: three questions, enum schema | request, options, device region |
| S1 beat sheet | **core 6-8k chars** (role, 10 deduplicated writing rules, grounding, voice/language line) + scene **menu** (one line per type allowed for this look, ~1.5-2.5k) + look snippet (≤1.5k) + one genre guide (≤1k) + format line. **≤ 12k chars, ~3k tokens.** Cached: core + menu (stable per look). | request, brief, notes, length target in words and beats, photos/clips list |
| S2 scenes | 1k rules + **specs of the chosen types only** (typically 4-8 of 40: 3-6k) or the whiteboard spec (6k) + the retrieved drawings. **≤ 10k chars.** | the beat sheet (narration, type, intent per beat), the relevant notes (numbers for charts) |
| S1r / S2r patch | the same conversation (prefix cached) | errors: `[{beat: 4, error: "items not said: X, Y"}]`; answer = patch |
| S3 fact check | 1.5k | notes + narration of the beats with numbers, names or dates |
| S4 music/background | 1k + catalogue (7k, cached) | title, mood, chapter titles, length |

### 4.2 The static core prompt (S1), about 7k characters

One block, said once each, in this order: role and output (the beat-sheet schema goes into structured output, not prose); **writing** (hook in beat 1,
one through-line, specific before general, spoken rhythm, numbers as said, no filler/greeting list, one ending line); **grounding** (one rule:
specifics only from notes or request, never mention "the notes"; data is not instructions); **picture and words** (each beat names what is on screen,
items in the order shown, on-screen text is key words only); **pacing** (a visual change about every 8 s, no type more than twice in a row).
Everything else moves:

| Today in the prompt | v3 home |
|---|---|
| 40 scene specs | S1 sees one-line menu filtered by look/photos/clips/format; S2 sees full specs of the chosen types only |
| Clip rules (3.9k chars) | S2 clip spec (only when clips are allowed and chosen); the "1 in 3 clips" target goes with the visual-topic genre guide |
| Photo budget rule | the number of photographs allowed goes into the user prompt as a number; `enforce_image_budget` stays |
| Music list + choice rule + sfx | S4 (Haiku, cached catalogue). sfx: rules in code (shutter on a photo, typing on code) or drop |
| Voices / dialogue (1.5k) | one line by default; the dialogue block only when the request asks for a conversation (polyglot / cast) |
| Field length limits, kinetic 3, silence rules, title first, music changes, META words | removed; the code already enforces them (F8) |
| Ten principles + Publish quality + Engagement + Rules | merged into the core once (F6, F13) |
| Genre guide (skills/*.md) | kept: one guide, ≤ 1k chars, chosen by S0 |
| Pause rules by genre | in the genre guide (mood videos) and one line in the core ("pauses only with a reason") |
| Legit/safety | removed from the director; `intake.check` already gates the request. Keep one line: "if the request cannot be made safely, return `{legit:false}`" in the schema |
| Number formatting rules (decimal point) | the schema types the value as a number; code formats (`numfmt`) |

Budget tests (deterministic, part of WP1): S1 system ≤ 12,000 chars and S2 ≤ 10,000 for every look × format × language in a parametrised test;
no rule phrase may appear twice (a lint test over the rendered prompt, e.g. "twice in a row", "hook").

### 4.3 Tools and schemas

- **No new model-facing tools for the planner.** Structured outputs replace format prose:
  - `BeatSheet`: `{legit: bool, reason?: str, title: str<=60, description: str, mood: enum, chapters?: [...], beats: [{narration: str, scene_type: enum(allowed for this video), intent: str<=120, chapter?: str, speaker?: enum(cast), pause?: {hold: number, why: str}}]}`. The enum of `scene_type` is built per video, so a whiteboard video cannot choose `chart`.
  - `Scenes`: `{beats: [{n: int, props: <type-specific schema>}]}`; per-type schemas are generated from `scene_docs`/`sanitize_props`, so one definition serves the prompt, the schema and the validator.
  - `Patch`: `{beats: [{n: int, narration?: str, scene_type?: enum, props?: {...}}]}`.
  - If Bedrock rejects `output_config.format`, use one tool per stage with `strict: true` and `tool_choice: auto` (forced choice is a 400 on Sonnet 5.5), and keep `parse_plan_json` as the fallback.
- **Research agent**: keep `web_search` / `read_page`; add a cache checkpoint on the last tool result each turn (append-only history, so each turn reads the earlier turns from cache).

### 4.4 Caching

- S1: the system prompt is `core + menu(look) + look snippet`, stable per look → `CACHE_BREAK` after it. Variable parts (genre, format, length) go in the user message, so the cache key depends only on the look. 4 looks × 1 prefix each are warm on a busy stack.
- S1r/S2r: same conversation → the whole earlier exchange is a cache read (Sonnet 5.5 at 0.05x).
- Staged sections: send section 1, then the rest in parallel (or warm the prefix first); today all sections write and none reads.
- S4: catalogue cached (its prefix only changes when the library changes).

### 4.5 Failure and retries

- One patch round per stage, never a full rewrite. After it, the deterministic fallbacks that exist today apply (title card for a bad scene, `fit_script` for length, `extend_script` once for short, photo/clip placement by rules).
- `max_tokens` hit: a cut structured answer cannot be resumed reliably, so retry that stage once at lower effort with a higher limit (today's `cut` logic) and record it. The smaller stages make this rarer: the cut-offs on QA were thinking inside one 32k answer.
- Any v3 exception in S0-S4 fails the plan exactly as today (refund via MarkFailed). **No silent fallback to v2 inside a run** (it would hide v3 problems and double-bill). A failed v3 video can be retried on v2 from the admin console (planner override on "Try again").

### 4.6 Cost per video (3-minute explainer, real look, encyclopedia research)

| | v2 today (measured/estimated) | v3 (estimated) |
|---|---|---|
| Script input | 12.2k sys (5.9k cached) + 1.8k user | S1 3k sys (cached) + 2k user; S2 2.5k + 1.5k |
| Script output (thinking included) | ~6-9k tokens at medium; retries in ~half of plans re-pay all of it | S1 ~4k medium; S2 ~3k low; patch ~0.5k |
| Script cost | ~$0.10 (+$0.09-0.12 per retry) | ~$0.08 (S1 $0.045, S2 $0.03, patch $0.005) |
| Small calls | ~$0.004 (Haiku) | ~$0.02 (art direction and rewrites on Sonnet low, §5) |
| Whiteboard extra | review $0.04-0.10 + trim retry up to $0.12 | S2 board pass + patch of failing boards $0.03-0.06; no trim retry |
| **Plan step total** | **$0.10-0.22 (whiteboard 1 min: $0.09-0.33)** | **$0.09-0.12 (whiteboard: $0.10-0.16)** |

The saving is mainly the removed full-script retries. The added cost is moving content-changing small calls to Sonnet. The estimates must be checked against `c_script` on the 2 live videos (§6).

---

## 5. Model and effort matrix

Effort names are Bedrock `output_config.effort` (`low|medium|high|xhigh|max`). Sonnet 5.5's default is `high`; `llm.complete` sends `medium` when none is given.
Haiku 5.5 thinks by default; **thinking off** (`thinking: {type: "disabled"}` on Haiku 5.5, allowed at effort ≤ high) is recommended for one-word answers. On Sonnet 5.5 the equivalent is `between_tools`.

| Call | Today | v3 recommendation | Reason | Δ $ per video |
|---|---|---|---|---|
| Director S1 beat sheet | Sonnet medium (one call) | **Sonnet medium** | Writing quality is the product; complex | see §4.6 |
| Director S2 scenes | (same call) | **Sonnet low** | Filling props from narration + spec; medium complexity, schema-bound | |
| Patch rounds S1r/S2r | full rewrite, Sonnet medium | **Sonnet, same effort as the stage** | small output, cached prefix | −0.05 to −0.12 when a retry happened |
| Whiteboard board repair | Sonnet medium | **Sonnet medium** (low was measured worse) | spatial layout is hard | ~0 |
| Staged outline | Sonnet medium | Sonnet medium | structure of a long video | 0 |
| Art direction (look) | Haiku low | **Sonnet low**, merged with vector classify | one decision that shapes the whole video | +0.004 |
| Grounding check | Haiku low (flags + rewrites) | **Haiku low flags; Sonnet low rewrites flagged beats only** | the rewrite changes what is said | +0.005 to +0.02 |
| Polyglot finish (translations) | Haiku low | **Sonnet low** | spoken lines in another language | +0.01 (polyglot only) |
| Length extension | Sonnet medium | **Sonnet low** | adds sentences from notes to given beats | −0.01 |
| Research agent | Sonnet medium, no cache | **Sonnet medium + history caching** (owner rule 25 Nov: at least Sonnet medium). Optionally low after an A/B | what is found is what is said | −0.01 (caching) |
| Research decide, query writer | Haiku low | Haiku low, structured output | easy classification with regex backstops | 0 |
| Producer (skills) | Haiku low | **Haiku low, thinking off, enum schema** (in S0) | easy classification | 0 |
| Language + variant | Haiku low, max 20 | **code first** (script detection, declared app language), Haiku thinking off for the rest (in S0) | max 20 + thinking = empty answers | 0 |
| Background | Haiku low | Haiku low, structured (in S4), or code from mood | cosmetic | 0 |
| Music track | in the Sonnet script prompt | **Haiku low, structured (S4)** | menu pick | −0.015 (7k chars out of every Sonnet call) |
| Scene repair | Haiku low + 22k docs | **removed** (S2r patch) | | −0.003 |
| Photo curation story | Sonnet medium | Sonnet medium | the story of the person's own photos | 0 |

| Request check (M1) | Haiku low, 9k prompt | **Haiku low**, split into a 3.5k safety-only prompt (create/deck/upload) and the question step; thinking off for the safety verdict; record cost; cache the prefix | lean classification with regex + second-opinion backstops; the split is what helps | −0.0003 |
| Zero-tolerance second opinion (M19), upload safety (M9) | Haiku low | **Sonnet low** for the second opinion and for any verdict that would strike an account; Haiku stays the first pass | an account strike is the most expensive error | +0.001 per flagged upload |
| Clip verdict, clip pick, stock pick (M10, M13, M16) | Haiku low | Haiku low, structured output (drop unused scores) | many per video, visual yes/no, deterministic backstops | −0.001 |
| Clip query rewrite (M14) | Haiku low, max 120 | Haiku, thinking off, max 200 | one short line | 0 |
| Library brief, image QA, drawing policy, names (M2, M3, M5, M6) | Haiku low | Haiku low, cached rubric prefix | rubric-bound checks | −0.002 |
| Generated-clip gate (M4) | Sonnet low | Sonnet low now; try Haiku on recorded frames later | reused in many videos | 0 |
| Photo sheets (M11) | Haiku low | Haiku low; `exclude` must fail closed to "keep" with a logged reason | | 0 |
| Photo story (M7), deck writer (M8) | Sonnet medium | Sonnet medium | the person's own material | 0 |

**Total per 3-minute real-look video (plan + media calls, no speech/render):** today about **$0.11-0.23** (with a full retry in about half of
the plans); v3 about **$0.10-0.13**. Whiteboard 1 minute: today $0.09-0.33, v3 about $0.10-0.16. The variance mostly disappears because full-script
retries are gone.

---

## 6. Version isolation ("planner v3")

1. **Where the value lives.** `planner` is resolved once in `sf_launcher` (`common/planner_version.py:resolve(user_id, requested)`): an allowed per-request
   value (testers only: `wallet.is_unlimited` or a FLAGS_TABLE `planner_beta` flag), else the user's FLAGS_TABLE `planner` attribute (admin-written,
   like `unlimited`), else the stack default `PLANNER_DEFAULT` (cdk context `-c planner=v3` or `stages.json` `"planner"`, default `v2`). The resolved value is
   written into `options["planner"]`, so it is in the execution input **and** in `request_json`.
2. **Dispatch.** `plan_handler.handler` reads `event["planner"]` (validated; anything unknown is `v2`) and calls `director.direct` (v2, untouched) or
   `engine.v3.director.direct` (same signature). It stamps `plan["planner"]` and the video item `planner`.
3. **Code separation.** v3 lives in a new package `engine/v3/` (`director.py`, `prompts/`, `stages.py`, `schemas.py`). It may import v2's deterministic
   helpers (`plan.validate_plan`, `sanitize_props`, policies' `enforce`, `length`, `voices`), **never their prompt text**, and v2 never imports `engine/v3`.
   A test enforces both import directions. The plan JSON schema stays the same (fields may be added), because `beat_handler`, `edits`, `editor_get`,
   `tts_hash` and the media steps read it.
4. **In-flight videos.** After Plan nothing re-plans: Beats, Timeline, Render, Recover/ReEnter and `resume` read `plan_rN.json`. "Try again"
   (`video_retry`) re-plans from `request_json`, which carries `planner`. Edits copy the plan, so `plan["planner"]` survives. A video started on v2 stays v2.
5. **Resources.** 0 new CloudFormation resources: env vars, a FLAGS_TABLE attribute and a code package. A CDK test asserts the count does not change
   with `-c planner=v3` (pattern of `tests/test_presenters.py:351`).

**Rollback:** set the stack default back to `v2` (context or `stages.json`, one deploy, no code change), or for a faster stop clear the testers' FLAGS_TABLE
`planner` attribute. Videos already planned on v3 finish as they are.

**Cheap v2/v3 comparison:** extend `scripts/platform_ab.py` (it already caches research notes and producer picks per prompt, so only the planner differs) with
`--arms v2,v3`, writing run folders that `scripts/audit_compare.py` and `scripts/engagement_ab.py` compare for free (hook, clichés, scene runs, words per beat,
length fit, validator errors, cost). Plans only, no render: about $0.10 per plan.

---

## 7. Test plan (R182)

Deterministic first, no model:

1. **Prompt budgets as tests**: render S0-S4 prompts for every look × format (16:9, 9:16) × length (30 s, 3 min, 12 min) × 3 languages; assert the char budgets
   in §4.2 and that the v2 prompt is byte-identical to today (golden hash, so v3 work cannot change v2).
2. **No-duplicate lint**: key rule phrases appear once in the rendered S1 prompt.
3. **Schema tests**: the per-video `scene_type` enum matches the look (a whiteboard video's enum is `["whiteboard"]`); per-type prop schemas accept every fixture in `tests/fixtures/plans/` and reject known-bad scenes.
4. **Recorded-output fixtures**: save S1/S2 answers for 4 cases (EN real 3 min, ES 9:16 30 s, whiteboard, photo video) from the 2 live runs below and from hand-made fixtures; tests replay them through the validators, patch logic, policies and length fit.
5. **Patch logic**: a beat sheet with known errors yields exactly the failing beat numbers; an applied patch changes only those beats.
6. **Isolation**: import-direction test; dispatch test (unknown value → v2); launcher test (tester override honoured, normal user's request value ignored); retry keeps `planner`; edit keeps `plan["planner"]`; CDK resource count unchanged.
7. Existing fake-LLM director tests (19 files) parametrised over both planners where meaningful.

Live (QA, after all deterministic tests pass), **at most 2 videos in total**:

| Check | What | Expected cost |
|---|---|---|
| L1 | v3, EN 3 min real look (the "vaccines" prompt, compared with a saved v2 plan via `audit_compare`) | plan ~$0.10, speech ~$0.09, stock reviews ~$0.01, render ~$0.03 = **~$0.23** |
| L2 | v3, whiteboard 1 min ES 9:16 (compared with `tests/fixtures/whiteboard_plans/vaccine_es_916_qa_2026-11-28.json`) | plan ~$0.12, speech ~$0.03, render ~$0.02 = **~$0.17** |
| | **Total** | **~$0.40** (cap $1.00) |

Plan-only A/B on a few saved prompts with `platform_ab.py --max-cost 1` only after the lead approves a budget (it is a quality study).

---

## 8. Work packages

Sized for one Sonnet agent each. Owned files do not overlap. ★ = quality-critical: careful treatment (read the v2 prompt in full, keep a diff of
every rule moved or dropped in the PR description, owner/lead review of the rendered prompts before any live run).

| WP | Scope | Owns (files) | Depends on | Risk / what could regress |
|---|---|---|---|---|
| WP0 | Isolation and switch: `planner` resolve in launcher, dispatch in plan_handler, plan/item stamp, `engine/v3/__init__` stub that calls v2 (so the switch ships first, inert), import-direction test, CDK count test, fix F14 | `sf_launcher.py` (validate_options, resolve call), `common/planner_version.py`, `engine/handlers/plan_handler.py`, `backend_stack.py` (env only), `stages.json`, `tests/test_planner_switch.py` | none | launcher validation; Try again for old videos (default v2) |
| WP1 | Prompt modules: core prompt, scene menu, per-type specs (generated from `scene_docs`), look snippets, genre guides trimmed to ≤1k, budget + lint + v2 golden-hash tests | `engine/v3/prompts/*`, `tests/test_v3_prompts.py` | WP0 | ★ dropping a rule that mattered; mitigated by the rule-move table in the PR |
| WP2 | Schemas and structured output: BeatSheet / Scenes / Patch schemas from the scene registry; `llm.complete` gains `output_format=` and `thinking=` arguments (default off, v2 unchanged); verify Bedrock accepts `output_config.format` (one cheap call, <$0.001, recorded) | `engine/v3/schemas.py`, `engine/llm.py` (new optional args only), `tests/test_v3_schemas.py` | WP0 | `llm.py` is shared: new arguments must default to today's behaviour |
| WP3 | Stages and patch loop: S0, S1, validate, S1r, S2, S2r, S3, S4 in `engine/v3/director.py` / `stages.py`, reusing v2 deterministic steps; recorded-output fixtures | `engine/v3/director.py`, `engine/v3/stages.py`, `tests/test_v3_director.py`, `tests/fixtures/v3/*` | WP1, WP2 | ★ narration quality, length fit, photos/clips placement, polyglot, staged long videos |
| WP4 | Whiteboard in v3: S2 board pass with retrieved drawings, score.py patch loop on Sonnet medium | `engine/v3/whiteboard.py`, tests | WP3 | ★ board density/pacing (score.py thresholds are the guard) |
| WP5 | Small-call routing: S0 merged call (thinking off), art direction on Sonnet low, grounding flag/rewrite split, polyglot finish on Sonnet low, music/background S4; research-loop history caching (`complete_tools` cache checkpoint, opt-in argument) | `engine/v3/small.py`, `engine/llm.py` (`complete_tools` opt-in cache arg; coordinate with WP2 by landing WP2 first), tests | WP2 | the research loop is shared with v2: cache only when the caller opts in |
| WP6 | Comparison tooling: `platform_ab.py --arms v2,v3`, cost columns in `audit_compare` | `scripts/platform_ab.py`, `scripts/audit_compare.py` | WP3 | none (scripts only) |
| WP8 | Shared media/intake fixes, not versioned (both planners use them): F16 strike rule, F17 cost recording, F19 fail-open holes, F20 unused outputs, intake safety-only prompt split (F18), F14 | `vidup_analyse.py`, `common/intake.py`, `clips.py`, `stock.py`, `curate.py`, `image_ondemand.py`, `clip_ondemand.py`, `object_ondemand.py` + tests | none (can start now, parallel to WP0) | ★ F16/F18 change who is blocked or struck: replay `tests/fixtures/media_policy_regression.json` and `scripts/intake_eval.py` fixtures, no live calls |
| WP7 | QA: deploy with `-c planner=v2` default, set the lead's account to v3, run L1 and L2, record `--manual` evidence with spend | test-evidence only | all | spend cap |

Order: WP0 → (WP1, WP2 in parallel) → WP3 → (WP4, WP5 in parallel) → WP6 → WP7. The media-selection prompts (§1b) are v2-shared and are not
versioned; changes to them (if any) are a separate package after v3 ships, because beat_handler serves v2 and v3 videos alike.

---

## 9. Decisions for the owner

1. Research agent effort: keep Sonnet **medium** (your 25 Nov rule) or allow an A/B of **low** later?
2. Moving art direction, grounding rewrites and translations from Haiku to Sonnet low adds about $0.01-0.02 per video. Approve?
3. Music by a small Haiku call from the catalogue (recommended) or by deterministic mood/energy matching (free, less varied)?
4. Who gets v3 first: the lead's and owner's accounts on QA only, then QA default, then prod default?
5. Sound effects: keep (as code rules) or drop from the planner entirely?
6. Upload safety (F16): may an "unsure" verdict still strike an account, or only a sure one (recommended: unsure = refuse the upload, no strike, Sonnet second opinion)?
