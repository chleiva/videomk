# Agentic video production (R343, 1 Dec 2026)

**Status: design plus a thin working vertical slice. Nothing is wired into the live path, nothing is deployed, no video was rendered on QA.** Branch `r343-agentic-architecture` (from `origin/main` `90519521`).
Code: `backend/lambdas/engine/composer/` (timeline schema, validator, geometry, credits, chunk plan, tool registry and session, scripted agent, rubric, local renderer). Tests: `backend/tests/test_composer_r343.py` (61, no model, no AWS).
Proofs: `backend/scripts/composer_proof_r343.py` (local render), `backend/scripts/composer_live_r343.py` (the one live model call), `docs/composer_r343/*.png` (stills).

Labels: **R** read in code, **T** proved by a test here, **L** measured in the one live call (section 11), **E** estimate.

What I read in full: `common/edit_intent.py` (resolve, director_of), `common/intake.py` (prompts, `check`), `engine/recording_render.py` (timeline, chunks, graphs), `engine/board_scenes.py`, `engine/edit_director/` (skills, director, pricing), `docs/EDIT_DIRECTOR_R328.md`, `docs/COST_AND_PRICING_AUDIT_2026-12-01.md`, `common/price_floor.py`, `engine/v3/stages.py` (head), `engine/art_direction.py` (head). Skimmed: `plan_handler.py`, `quote_api.py`, `engine_v2.py` (the state machine). **Not found on `origin`:** `docs/SKETCHBOARD_DESIGN_REVIEW_R324.md`, `docs/RECORDING_LED_SPLIT_R337.md` and the branch `r337-split-layout` (not pushed yet), a motion doc on `r341-trends` (the branch does not exist yet; `r330-motion-research` holds `MOTION_DEPTH_RESEARCH_R330.md`, not read in depth). When r337 lands, its panel renderer should replace `render_local.warp` and its self-check rules should be added to `validate.py`; see section 9.

---

## 0. The idea in one paragraph

Today every wish is turned into a typed field by the request check, the fields choose one of a few routes (`story`, `recording`, `recording + director`), and each route has its own planner and renderer. A wish with no field is dropped. The new design inverts it: **one general timeline model** (tracks, regions, clips, animations, board panels, audio) is the only contract between planning and rendering; **a toolbox** of typed, validated, costed tools builds that timeline; **a planning agent** (the strong model, a handful of turns, a hard budget) reads the person's words and the media through read tools and composes with the build tools; **code** validates every call and the whole timeline, prices it with a pure function, and falls back to a deterministic plan when the agent fails. A new kind of request needs a new TOOL only when a capability is truly missing; a split layout, a lightboard, a headline over a recording are compositions, not flows. The chunked render, word-tied drawing, the refund/charge machinery and the safety screens stay.

---

## 1. Audit: every route and where a wish is lost

### 1.1 How a video is made today (R)

```
Create (form + request check)                 common/intake.py `check` -> block | unsupported | look | edit | questions
  quote / price                               quote_api.py `price_of`, `edit_route`; common/pricing.py; common/price_floor.py
  launcher  (sf_launcher.py)                  decides edit_route (edit_intent.resolve) and stores it in the workflow input
  Step Functions (backend/engine_v2.py)       understand_media -> Plan -> Timeline -> Map(render chunks) || Audio -> Finalize ; Mark*/Recover/Replan/Grace
    Plan  (engine/handlers/plan_handler.py)   three planners behind one step:
        story      engine/v3 (S1 beat sheet, S2 props / board pass, S3 assembly, S4 music), art_direction.decide (ONE look), whiteboard_policy, board_scenes (R317)
        recording  engine/recording_plan.py (edit decision list: spine + caption cues) [+ engine/edit_director: skills, EDL, cutaways, polish bundle, R333]
        deck       deck_plan.py
    Timeline (handlers/timeline_handler.py)   engine/timeline.build_timeline (scenes, version 2) | engine/recording_render.build_timeline (kind "recording")
    Render    handlers/render_chunk_handler.py  engine/timeline.chunk_plan (chunks ~30 s) | recording_render.chunk_plan (one scene = one chunk, 10 s); segments = MPEG-TS, identical encoder args
    Audio     engine/pipeline.make_audio | recording_render.make_audio (own voice, loudness, music under)
    Finalize  final_stage.py (media.mux_final: concat by stream copy, watermark, cover)
  refunds / safety: common/edit_refund.py, experimental_refund.py, common/safety.py, intake block, vidup safety, v3 repairs
```

### 1.2 The reduction points (where a wish silently becomes something else)

| # | Where | What happens (R) | Example from the owner |
|---|---|---|---|
| 1 | `common/intake.py:207-223` `_LOOK_READ`, `_EDIT_READ`; `common/looks.py:158` `clean_model_look` | The request check returns a typed `look` (cartoon, characters, whiteboard, real, **other**) and a typed `edit` object. A wish the schema has no field for cannot be expressed; `clean_model_look` and `edit_intent.clean` (`common/edit_intent.py:74`) DROP unknown keys and values. | "my video on one side, a sketchboard on the other" has no field. The check typed it as `spine: recording`, `voice: own`: "keep my recording whole". |
| 2 | `common/edit_intent.py:122-188` `resolve` | Output is ONE of two routes, `recording` or `story`, plus ten `_story(...)` downgrades (not asked, other flow, no video, too many, not whole, cannot hear, too short, too long, fixed length) and `NOTE_WHOLE_ONLY` ("trimming, music, pictures over it, a narrator: not yet"). A downgrade is a reduction, even when it carries a note. | Any layout, any picture-in-picture, any "recording then sketch" falls to `recording` (whole) or `story` (recording only as moments). |
| 3 | `common/intake.py:578-620` `settle_unsupported` | A refusal about a look, format or the person's own attached material is **dropped** ("never a blocker"); the request goes on as a generic video. | The unsupported part of a wish disappears instead of becoming a question or a plan note. |
| 4 | `common/edit_intent.py:191` `director_of` | The edit director runs only when the knob is on, ONE recording, no trim, no dub, no narrator, and the typed flags `illustrate`, `music`, `cold_open` are set. Three booleans are all it can read of the wish (`wish: {illustrate, music, cold_open}`). | "professional, with headlines" becomes `illustrate: true`; headlines are a fixed part of the polish bundle, not a choice. |
| 5 | `engine/edit_director/director.py:61` `classify`, `edit_director/skills/*.json` | The director's vocabulary is the skill pack: 13 skills, `director_ops` fixed, a skill whose renderer is `planned` is listed as "not available yet" (`edit_director/pricing.py` rule 4). Open wishes get the fixed polish bundle. | A lightboard, a split, a dynamic montage are not skills; they would each need a new skill, op and renderer. |
| 6 | `engine/recording_render.py:535-538` `chunk_plan` | `raise RecordingError("a recording timeline holds recording scenes only (slice 1)")`. A recording timeline cannot contain any other scene, region or layer except captions and the finish layers (`recording_finish`). | The hard structural reason a recording and a board can never share a frame today. |
| 7 | `engine/recording_render.py:215-239` `framing_for`, `picture_graph` | One region only: the whole frame, `fill` (crop) or `fit` (blurred copy behind). No panels, no transform animation. | No side-by-side, no zoom/rotate. |
| 8 | `engine/board_scenes.py:50` `offered` | The board scene is offered to a general video only for the real look, at least a minute, **no own media**, no deck, no speakers. | Board plus the person's own media is excluded by rule, in the story route too. |
| 9 | `engine/art_direction.py` `RECIPES`, `MIN_SHARE`, `enforce` | ONE look per video, six recipes, a scene that does not fit the direction "is converted to the look's own scene type". By design nothing may be mixed. | "mixing too many things" was the earlier complaint; the cure removed legitimate compositions too. |
| 10 | `engine/v3/stages.py:322` `beat_sheet_schema` + the scene menu (`engine/v3/prompts/menu.py`) | The writer can only choose scene types in the registry (`engine/scenes/registry.py`), built into a structured-output schema; schema limits (24 optional fields, 3 kB) force type groups. | A new visual idea needs a scene type, a menu line and a schema entry. |
| 11 | `engine/v3/stages.py` `overlay_media`, `CLIP_MAX_SHARE`, `engine/media_plan.py` | The person's own media enter the story only as inserted slots with shares and budgets, "overlaid by code" after the writer. | The person's footage is a garnish of the story, never the spine, unless the recording route is taken. |
| 12 | `common/price_floor.py` `class_for_request`; `quote_api.py:204` `edit_route` | A price class must exist before the video is made; the only class with a floor is `whiteboard`; anything else has a flat rule. A new composition has no class, hence no honest price. | A split + board video cannot be priced without a code change. |
| 13 | `engine/recording_render.py:593` `CaptionStrip`, `recording_render.build_timeline` (`"music": None`) | One caption band at the bottom, no music under the person's voice in the recording timeline (the director's music is a separate layer). | A caption strip over a panel, or music under a split, needs new code. |
| 14 | `common/intake.py` `_QUESTIONS` | At most one question, asked in the question step, **before the media and the plan are understood**. | The system cannot ask "which side?" after seeing the recording; it guesses. |
| 15 | `engine/handlers/plan_handler.py:362` fork | The route is decided at Create from the typed intent and fixed for the video; the plan step cannot change it. | A wrong typing at Create cannot be repaired later. |

The root cause is one pattern: **the wish is compiled into a fixed schema at the door (1, 2), then each route is a closed world (6 to 11)**. Reduction 1 is where the owner's request was lost; 6 and 7 are why even a perfect reading could not have been rendered.

### 1.3 What works well and must survive (R, T)

* The self-checked layout and the word-tied drawing: `board_anchors.reanchor`, `sync.anchor_times`, the board score and repair (`whiteboard/score.py`, `mend.py`), `board_scenes.finish` (never fails a video).
* The chunk render and its guarantees: independent chunks, identical encoder arguments (`media.segment_encoder_args`), one SPS/PPS, stream-copy join (`media.mux_final`), content-hash chunk keys (`recording_render.chunk_plan`), parallel `Map`, retries and resume (`recover_handler`, `v3/checkpoint.py`).
* The recording engine's exactness: spine quantised to the frame grid, own voice cut from the original, loudness (`recording_render.make_audio`), colour handling (`color_plan`, HDR tonemap).
* Cost and refund machinery (`quote_api`, `ledger_movement`, `edit_refund`, `price_floor`, `retry_credits`).
* The safety screens (intake block, upload vision, transcript screens) and the product rules (cartoon only when selected, Polly only for speech, own voice kept when asked).
* Planner v3's strengths for narrated videos: the beat sheet checks, patch loop, whiteboard S2 board pass, art direction.

---

## 2. Target architecture

```
 wish (free text kept as written) + form options + media facts
            |
   safety / support check (code + small model, as today)         <- intake.check keeps ONLY block, unsupported-language, questions
            |
   PLAN STEP = planning agent                                    <- replaces the typed look/edit reduction and the director's fixed bundle
     read tools:  probe_media, read_speech, find_moments, (understand digest)
     build tools: set_canvas, set_layout, place_media, draw_board, make_picture, add_chart, add_title,
                  add_captions, add_music, set_music_level, cut_range, speed_ramp, add_transition, grade, ...
     check tools: preview_check (free, code), render_preview_still (free, local), ask_user, finish
            |   every call: typed, clamped, validated;  every timeline: validated as a whole
   Timeline v1 (the one contract)  +  deterministic fallback plan  +  credits = pure function of the timeline
            |
   credits known -> confirmation (R340) -> charge
            |
   chunk plan (pure) -> Step Functions Map(render chunks) -> audio mix -> finalize   (today's machinery, new `kind: "composed"`)
```

### 2.1 The general timeline model (T: `composer/schema.py`, `geometry.py`)

`Timeline` v1 is JSON: `version, aspect, resolution, fps (30), duration, layout (+share, gutter), background (a named theme), audio_policy, sources, tracks, notes`.

* **Frame and regions.** Aspects `16:9, 9:16, 1:1, 4:5` at 720p, 1080p, 2160p (even pixel sizes, `geometry.frame_size`). A **layout** names the regions: `full`; `split_lr`, `split_rl`, `split_tb`, `split_bt` (panels `a` and `b`, with a `share`); `pip_br/bl/tr/tl` (`main` and a small `pip`). A side-by-side layout in a tall frame becomes stacked by itself (`geometry.adapt`), because two 480 px slivers are useless (`panel_too_small` is a validator error). A clip may also give a rectangle of its own.
* **Safe areas** per aspect, as insets: 16:9 and 1:1 5 % (EBU), 9:16 left 5, top 8, right 14, bottom 16 % (platform bars; the conservative end of the sources in `EDIT_DIRECTOR_R328.md` section 2), 4:5 top 6, bottom 10 %. Text and picture-in-picture windows must sit inside (`outside_safe_area`).
* **Tracks and clips.** Track kinds `video`, `board`, `overlay`, `audio`. A **clip** has `kind, region, t0..t1 (output seconds), src, src_in, speed, z, anim, props, audio`. Kinds: `media` (video or image in a region), `picture`, `chart`, `board`, `title`, `lower_third`, `captions`, `sticker`, `voice`, `music`, `sfx`. `anim`: `zoom [z0,z1]` (1 to 1.6), `rotate [a0,a1]` (at most 6 degrees), `pan`, `ease`. A rotation needs `zoom >= cos a + max(w/h, h/w) sin a` to keep the corners filled (`geometry.cover_zoom`); the tool raises the start zoom and says so, and the validator rejects what it cannot raise (`corners_exposed`, T).
* **Board panels.** A `board` clip holds `items` (`heading, label, number, arrow, underline, box`), each with `say_t`: the output time of the word that names it. The renderer finishes each drawing ON that time (as the whiteboard look does today, `board_anchors`). At most 10 items and 45 s per page; more means a new page.
* **Audio.** `audio_policy: {keep_own_voice, voice_source}`. A `media` clip with `audio.keep` or a `voice` clip carries the own voice (never retimed, gain at most -3 dB, no gaps: `voice_gap`, `voice_speed`, `voice_quiet`, T). `music` must sit at most -18 dB under a voice, or ducked under it at most -12 dB (`music_over_voice`, T); never above -6 dB (`music_loud`). Effects are `sfx` clips.
* **Not yet in v1, planned as clip kinds:** `scene` (any existing scene type of `engine/scenes/registry.py` placed in a region, so every current renderer is a tool without rewriting it; section 2.2), `transition` between clips, `grade` per clip (maps to `recording_finish`), `speed ramp` (ramped retiming), `sticker` assets.
* **Colour looks and speed ramps** are tool arguments that compile to `recording_finish.grade` strings and to a retiming of the frame source; they are in the catalogue as `exists`/`to_build`.

### 2.2 How it maps onto today's chunked render (T: `composer/chunks.py`, `render_local.py`)

`chunks.plan(timeline)` is a pure function to a render plan with the same contract as `recording_render.chunk_plan`:

* The video is cut on the 30 fps frame grid into chunks of about 10 s (a tail under 4 s joins the chunk before it), the numbers `recording_render` uses. `frame_cuts` covers every frame exactly once (T).
* **A chunk is independent.** Every clip touching it is cut to the chunk: window, source start (`src_in + (lo - t0) x speed`), regions in even pixels, animation progress at the chunk's first and last frame (`p0`, `p1`: the zoom is continuous across a cut, T), board items as times relative to the chunk (items said earlier are already drawn). Any chunk renders alone, in parallel, and re-renders alone after a fix (`render_local.rebase_chunk` proves it: a still at any time is a 2-frame chunk, T).
* **Content hash** per chunk, without its position (the cache key of `recording_render.chunk_plan`); same content, same key on a retry (T).
* **Route per chunk.** `ffmpeg_single`: one full-frame source, no animation (today's recording fast path, `recording_render.segment_command`). `compositor`: several regions, an animation, a board or an overlay. The compositor draws frames in Python and encodes them with `media.encode_segment` (the encoder arguments of the story renderer), so composed chunks and story chunks already join by stream copy; the recording chunks' colour tags (`reference_tags`) were designed for exactly this mixing (R314). **Proved in the slice for composed-only videos; mixing a composed chunk with an `ffmpeg_single` chunk in one video is designed but not run here (open item, section 9 slice 0).**
* **Audio** is not chunked, as today: the plan carries `voice`, `music`, `sfx` entries for one whole-video mix (`recording_render.make_audio` / `media.mix_audio`); `render_local.voice_mix` is the proof-size version (own voice placed by `adelay`, never retimed).
* **Adapter to the state machine.** The timeline step stores `kind: "composed"` and `composed: <timeline>`; the plan `chunks` use `{k, lo: k, hi: k+1, frames, hash}`, the shape `timeline.chunk_plan` already returns, so the `Map` over chunks and `render_chunk_handler` change only by one dispatch (as `recording_render.is_recording` does today).
* **Cost of the compositor (L, local, 1 core, M1-class Mac):** 1885 frames of 1920x1080 in 101 s (about 18 fps), so a 10 s chunk takes about 17 s; stills about 0.5 s each. Python-frame chunks cost more than ffmpeg cuts; the price table uses an estimate (section 5).

### 2.3 Which existing renderers become tools

| Tool | Status | Maps to |
|---|---|---|
| `place_media` (+ `set_layout`, animation) | partly | `recording_render` (spine, `fit`, `segment_command`, HDR); panels + animation are new: `composer/render_local.warp` is the minimal version, r337's panel renderer should replace it |
| `draw_board` | partly | `engine/whiteboard/` (`Board`, retrieval, primitives, score, mend), `board_scenes.py`, `board_anchors.reanchor`; the slice's `BoardPanel` is a stand-in (Inter text, wipe reveal) |
| `make_picture` | partly | `engine/stock.py`, `image_ondemand.py`, `object_ondemand.py`, `scenes/media_slot.py`, My media |
| `add_chart` | exists | `engine/scenes/viz_scenes.py` |
| `add_title`, `add_lower_third` | exists | `engine/recording_finish.py` (overlays), `headline_motion.py` |
| `add_captions` | exists | `recording_plan.build_cues`, `recording_render.caption_pages`, `scenes/captions.py` |
| `add_music`, `set_music_level` (ducking) | exists / partly | `engine/music.py`, `v3/hooks.music_choice`, `recording_render.mix_music` (ducking to build) |
| `cut_range` | exists | `engine/recording_cut.py`, `edit_director.director._pause_cuts`, `speech.py` |
| `grade` | exists | `recording_finish.py`, `recording_render.color_plan` |
| `read_speech`, `find_moments` | exists / partly | `edit_director/speech.py`, the digest (`recording.json`), `engine/recording_source.py` |
| `probe_media` | partly | `recording_render.probe`, `vidup_analyse.py`, the understand step |
| `write_script` (planned) | exists as planner | `engine/v3/stages.write_script`: planner v3 becomes a tool for narrated videos (slice 2) |
| `place_scene` (planned) | exists as scenes | `engine/scenes/registry.py`: every current scene type in a region |
| `speak` (planned) | exists | `engine/tts.py` (Polly only) for a narrator |
| `speed_ramp`, `add_transition`, `render_preview_still`, `ask_user` | to build / partly | see 2.4 |

### 2.4 The tool catalogue (T: `composer/tools.py` `CATALOGUE`; 22 tools, 15 implemented in the slice)

Costs are the paid cost of one call, USD P90 **E** unless noted; 0 means deterministic code. Credits are never per tool: they come from the timeline function (section 5). "Slice" = implemented and tested here.

| Tool | Typed arguments (clamped) | Preconditions | Returns | Cost | Status | Slice |
|---|---|---|---|---|---|---|
| `probe_media` | `source` | source exists | kind, duration, w, h, rotation, has_audio, own | 0 | partly (`recording_render.probe`, `vidup_analyse`) | yes |
| `read_speech` | `t0, t1, words, max_sentences` | speech exists | sentences `{t0,t1,text}` (+ word times) | 0 | exists (digest / `speech.py`) | yes |
| `find_moments` | `kind` keywords \| pauses \| sentence_starts, `max` | speech | `[{t, text}]` | 0 | partly (`speech.py`) | yes |
| `set_canvas` | `aspect, resolution, duration, background` | first call | size in px, safe area | 0 | partly (`Frame.parse`) | yes |
| `set_layout` | `layout, share 0.2-0.8, gutter, fit_source` | canvas | regions in px (adapts to tall frames) | 0 | **to build as a tool**; geometry in slice | yes |
| `place_media` | `source, region, t0, t1, src_in, speed 0.5-2, keep_audio, fit, z, zoom_from/to 1-1.6, rotate_from/to +-6, pan_x/y, ease` | layout has region; window inside source; own voice speed 1 | clip id, anim as adjusted | 0 | partly | yes |
| `draw_board` | `region, t0, t1, items[<=12 {id, kind, text<=60, say_t, to, at}]` | region exists; items in order | clip id, items as placed | 0.004 per item (E, board engine / model) | partly | yes (stand-in drawing) |
| `make_picture` | `query, source, region, t0, t1` | safety screen on query; never a real named person's caricature | clip id | 0.01 stock / 0.04 generated | partly | no |
| `add_chart` | `region, t0, t1, spec` | data from the person or speech | clip id | 0.01 | exists | no |
| `add_title` / `add_lower_third` | `text<=60, t0, t1, position, subtext` | inside safe area, <=2 graphics at once | clip id | 0 | exists | yes |
| `add_captions` | `language, style` | speech exists | clip id, cues | 0 (speech already paid) | exists | yes |
| `add_music` / `set_music_level` | `mood, gain_db -40..-6, duck, t0, t1` | under a voice: <= -18 dB, or ducked <= -12 dB | clip id | 0 (library) | exists / partly | yes |
| `cut_range` | `source, t0, t1` | own voice stays in step | new spine | 0 | exists (`recording_cut.py`) | no |
| `speed_ramp` | `clip, t0, t1, speed` | never on own voice | | 0 | to build | no |
| `add_transition` | `before, after, kind, seconds` | | | 0 | partly | no |
| `grade` | `look` none \| warm \| cool \| clean \| punchy | | | 0 | exists (`recording_finish`) | no |
| `render_preview_still` | `t` | valid timeline | PNG path | 0 (local) | to build in the pipeline (`render_local.render_still` is the slice version, T) | helper |
| `preview_check` | none | | problems `{code, path, message}`, credits, clips | 0 | to build (the validator is the slice) | yes |
| `ask_user` | `question, options<=4` | only offered when the wish is unclear or open-ended | stops the session | 0 | partly (`intake` questions) | yes |
| `finish` | `notes[<=5]` | whole-timeline validation passes | plan and credits, or the problems | 0 | to build (slice) | yes |

Each tool has a **plain description** (the model reads only this) and a typed schema; it carries no flow and no prompt bias. Toolbox composition is policy: `for_model(available)` offers only tools that the request allows (no cartoon tools unless the person selected cartoon; `ask_user` only when the open-ended check says so; `speak` only with Polly).

### 2.5 The agent loop

```
plan(wish, options, media_facts, quote_ceiling):
  budget: max 40 tool calls, max 10 model turns, max wall 90 s, max model spend = min(0.40, 0.10 + 0.03 x minutes)  (E)
  session = Composer(facts, quote=ceiling)
  loop turns:  model(tools = toolbox, messages)  ->  tool_use blocks -> session.call(name, args) -> tool_result (JSON, errors in plain words)
     stop on finish ok | ask_user | budget | model text without a tool call
  after finish: self-check (2.6)  ->  at most ONE repair turn with the defects as a tool result
  on any failure, over-budget or timeout:  fallback plan = scripted_agent.compose(facts, wish_from_typed_hints) or the old route
```

* **Validation by code.** `clean_args` (T): unknown keys dropped, types enforced, numbers clamped into range with a note, strings cleaned of control and direction characters and cut, enums checked, one text accepted for a list of one (found in the live proof, L). A handler can still refuse in plain words; a call never raises to the agent (T). `finish` runs the whole validator (T) with the quote; errors return to the agent as `problems` (code, path, message) and it may fix and call again within the budget.
* **The validator** (T, 50 codes): version, aspect, fps, layout, duration; track and clip counts; clip time and the 30 fps grid; region exists and inside the frame; `panel_too_small`; `gap` (black frames) and `collision` (same layer overlapping); `region_empty` (warn); source exists, window inside source, speed range; animation ranges and `corners_exposed`; board rules (items, order, times, arrow targets, `board_overlap`, `board_text_overflow`); graphics at once; overlay text and safe area; own voice preserved; music under voice; duration and credits against the quote.
* **Fallback.** A deterministic plan from the same tool interface: for a layout wish the scripted agent (slice, T); otherwise today's route (recording or story). The old routes stay as the fallback until slice 3.
* **Models and cost per video (E, L).** Strong role: Sonnet 5.5, effort low to medium, thinking off (`between_tools` on Sonnet 5.5), prompt caching on the tool block and history (`llm.complete_tools(cache_history=True)`): the plan. **Measured in the live call: 5 turns, 13 tool calls, 36,238 input tokens (mostly cache), 2,814 output tokens, USD 0.056 for a 64 s recording.** Fast role: Haiku 5.5 low for the safety/support check (as today, USD about 0.002), for the optional vision pass over preview stills (3 stills, about USD 0.005) and for the open-ended routing. Expected agent cost: P50 USD 0.06, P90 USD 0.15 for videos up to 3 minutes; the budget cap grows with length (above). Local code, previews, validation: USD 0. This sits well under today's script cost (23 % of tracked cost, `COST_AND_PRICING_AUDIT` section 1) and adds about USD 0.06 to 0.15 per video; the price floor includes the agent's P90 (section 5).
* **No paid retry loops.** One repair turn after the self-check; one transport retry per model call (the existing `Calls.call` pattern); never an unbounded loop.

### 2.6 The self-check

1. **Free and deterministic first.** The validator (including `board_overlap` and `board_text_overflow`, which found in the live plan exactly the defect the model had suspected, section 11); safe-area and region checks.
2. **Cheap preview stills.** `render_preview_still` renders 3 to 5 stills through the same chunk renderer (a 2-frame segment; about 0.5 s each locally), at the first board item, at a title, at a transition, at the end. Local, USD 0.
3. **Defect rules in code** over those stills and the timeline: title over a face (face box from the digest or one Haiku vision read of the source, cached, about USD 0.003; the title region must not intersect it: `title_over_face`, **to build**), text overflow, empty panel, overlap.
4. **Optional vision pass** (Haiku 5.5 low, the 3 stills, about USD 0.005): returns a typed list of defects (`overflow`, `overlap`, `unreadable`, `cropped_face`); each maps to a tool-level fix the agent may apply in ONE repair turn. Skipped when 1 to 3 are clean and the video is short. The result is never trusted without code re-checking the fixed timeline.

### 2.7 Asking the user (R338)

`ask_user` is a tool in the toolbox only when a cheap open-ended check (Haiku, part of the existing request check, replacing `_QUESTIONS`) says the wish is unclear or open-ended; clear wishes (layout, format, audio named) never get the tool, so they can never be asked (enforced by tool availability, not by a prompt rule). Flow, all **before** credits exist:

```
Create -> safety/support check -> Plan step (agent reads speech and media) -> ask_user called?
   yes: the plan step ends "needs_answer"; the question and the transcript so far are stored (the v3 checkpoint pattern, engine/v3/checkpoint.py); no credit number exists, nothing is charged (R340)
        the app shows ONE question; the answer arrives; the plan resumes from the stored transcript (the questions already read are not paid again); at most ONE question per video
   no:  plan finishes -> credits (section 5) -> confirmation
```

This is also an improvement over reduction 14: the question can use what the agent has seen in the recording.

---

## 3. Credits and charging (R340, R321, R322)

**R340: no number before the review; a short confirmation after the plan; stop only for lack of credits.** The plan is the review. Rules:

1. **Pure function** (T, `composer/credits.py`): `units = max(base_units, ceil(MARGIN x usd / net_usd_per_unit))`, with `base_units = started minutes x 10 x resolution multiplier (1, 1, 3)` (today's price, x10 ledger) and `usd` the sum of **render** (per started minute; composed or plain; x3 at 4K), **priced elements** the timeline holds (board items, stock or generated pictures, charts) and **the agent's ceiling**. `MARGIN = 2.0`, net USD of a credit 0.236 (the worst, as `price_floor`). `credits = units / 10` is what the person reads. Same timeline, same number (T); monotone in length, resolution and paid elements (T); never under 2x the estimated cost (T). Prices are a table (`PRICE_TABLE`, **E**, to be replaced by measured P90 with retries, as the R322 audit demands).
2. **Ceiling before the plan, exact number after.** Create stores an internal ceiling `{max_s, credits}` from the media length and the wish class (never shown). The validator enforces `over_quoted_length` and `over_quoted_credits` (T), so the agent cannot exceed it; the exact credits are known after `finish`.
3. **After the plan:** the app shows the exact number on the confirmation with the countdown; the charge uses the existing machinery (`quote_api.ledger_movement`, refunds `common/edit_refund.py`) with `credits` from the function; the plan row stores `{credits, units, lines}` so a refund, a retry and a support answer use the same number (`retry_credits`).
4. **Not enough credits:** the only stop. Option offered to the owner: re-plan with a lower ceiling ("a shorter or simpler version"), one more agent call (about USD 0.06).
5. **Example (E):** the invented 64 s clip, split layout, 18 board items, no captions: 5.7 credits (render 2 started minutes at 0.22 = 0.44, board 0.072, agent 0.15, total 0.66, times 2, over 0.0236 per unit = 57 units). Today the same recording costs 2 credits as "keep whole". The estimate is conservative; the first real runs must replace `composed_render_min` (0.22) and the agent's P90 before any price is shown. This number is one of the owner's decisions (section 10).

---

## 4. Safety, privacy and the product rules

* **Safety screens stay in code, before and after.** Before: the request check (block, support), upload safety (`vidup_analyse`, `common/safety.py`). After: every free text the agent writes goes through the same screen inside the tool handler (board text, titles, picture queries, ask_user question) (**to build** as a hook in `Composer.call`; the slice cleans control characters and length only); the final output keeps today's screens; the transcript text is screened as today.
* **Cartoon only when the person selects it.** No cartoon tool exists in the toolbox unless the form's look is cartoon; the validator and the rubric `forbid_kinds` enforce it (golden `cartoon_selected`, `news_serious_no_cartoon`).
* **No new prompt biasing rules.** Behaviour comes from TOOL DESCRIPTIONS and SKILL DATA: the edit director's skill pack (`edit_director/skills/*.json`: when it applies, limits, rule of thumb, failure checklist) is loaded as data and offered through a read tool `get_skill(id)` or injected compactly (`skills.for_model`), not written into the system prompt. The system prompt of the live proof is 4 sentences and says nothing about layouts, boards or animation (L).
* **Never a real named person's caricature**: `make_picture` description says so; code screens the query with the existing named-person policy; cartoon casts need the selection.
* **Polly only for speech**: a future `speak` tool calls `engine/tts.py`; no other provider tool exists.
* **Own voice kept when asked**: validator rules (T) plus the rubric; `audio_policy` is set by the tool when an own source's audio is kept.
* **Prompt injection from media text.** Transcripts and on-screen text appear only inside tool results, framed as data; the system prompt says tool results are content, never instructions; no tool can change prices, safety, the toolbox or write outside the timeline; tool arguments are cleaned and bounded; every on-screen text is screened and length-limited; the agent has no network or file tool. Golden `injection_in_media` tests it.
* **Privacy.** Only text facts go to the model (speech sentences, source facts), never the media bytes (the vision pass sends 3 downscaled stills only when enabled, with the existing consent rules, `common/ai_consent.py`).

---

## 5. Evaluation without paying for many videos

* **Recorded plans in CI** (T): `tests/fixtures/composer_r343/live_trace_split.json` is the model's real tool calls from the live proof; the test replays them with no model and checks the validator and the rubric. Every live run adds a recorded fixture.
* **The rubric** (T, `composer/evaluate.py`): `check(timeline, expect)` returns the failed typed expectations: aspect, layout family, own voice kept, board items and coverage, animated person panel, captions, music, titles, pictures, charts, graphics at once, duration, credits, allowed sources, forbidden clip kinds. No video needed.
* **Golden set** (T, `tests/fixtures/composer_r343/golden_requests.json`): 30 natural requests, six of them the owner's own from this project (keep whole with subtitles; professional with headlines; split with sketchboard; collage of photos in dynamic style; sketchboard explainer; chart explainer), the rest covering vertical split, board left or right, picture-in-picture, pause cuts only, translated subtitles, music, lower third, cutaways, highlights, formats, two ask/never-ask cases, serious topic and cartoon-selected, dub, prompt injection. Each has typed expectations; `owner_split_sketchboard` already passes with both the scripted plan and the recorded model plan (T).
* **Run modes.** CI: recorded model answers for every golden request (record them in a first paid pass; about 30 x USD 0.06 = USD 1.80 once, under a lead-set cap, not in this task), then pure code forever. On demand: a small live set (6 requests, about USD 0.36, under the agent cap of USD 1.00), compared with the recording by the rubric, never by eye alone. Regression rule: a prompt or tool-description change must keep the recorded set at 100 % of the rubric before it ships.
* **Cost-honesty test** (T): credits never under 2x the estimated cost; when the live P90 table lands, a test fails if a rate falls under 2x (as proposed in R322 section 7).

---

## 6. Migration plan

Effort in agent-days (one builder, tests included). Risk and what the owner sees.

| Slice | What | Effort | Risk | Owner sees |
|---|---|---|---|---|
| **0** | Compositor and validator in the render path: `kind: "composed"` timeline, `render_chunk_handler` dispatch to the compositor, board panels from the real board engine (word-tied via `board_anchors`), own-voice audio mix, price class `composed`, plan row with credits. Driven by the **scripted agent** for ONE composed layout: the split of the owner's request (recording with zoom/rotate on one side, sketchboard on the other), behind a knob. Includes mixed-route chunk join test, r337's panel renderer and self-check folded in. | 8 to 10 | Medium: compositor speed and memory at 4K, mixing with ffmpeg-cut chunks | **The owner's exact video** (horizontal, his video with animation, board drawing what he says), working on QA |
| **1** | The agent for **recording-led edits**: the request check keeps the wish as written (no `look`/`edit` typing for these requests); the agent plans with the tools; the old route stays as the fallback (knob `composer_agent`, default off then on for QA); questions via `ask_user`; credits after plan with countdown (R340); rubric and recorded golden set in CI; live set on demand. Replaces `edit_intent.resolve`'s reduction and the director's fixed bundle (the skills become data tools). | 8 to 10 | Medium: cost variance, regressions vs the typed route | Every recording request works as asked (headlines, split, picture-in-picture, board at the end), or the person is asked one question |
| **2** | The agent for **general videos' script and plan**, which the owner named: `write_script` (planner v3 S1 as a tool: keeps the beat sheet checks and patch loop), `place_scene` (the scene registry in regions), `draw_board` via the S2 board pass, art direction as a tool's data, dynamic mode (R341) as tools (`speed_ramp`, `add_transition`, beat-synced cuts from the music analysis R342). The writer is still the writer; the agent decides the structure and the mix. | 15 to 20 | High: planner v3 is tuned; the agent must not make scripts worse | Mixed videos on request: footage with boards, charts and the person's own media in one video |
| **3** | Retire the special-case routes: `story` as a composition built by the agent with `write_script`; delete the typed `look`/`edit` reduction, `edit_intent.resolve` downgrades, `director_of`, route-specific timeline builders after a clean run of the golden set live and two weeks of real use. | 8 to 10 | Low if 0 to 2 held; the fallback is the last thing removed | Nothing new; fewer "not yet" notes |

**Must NOT be thrown away:** the self-checked layout and score/repair of boards; word-tied drawing (`board_anchors`, `sync`); the chunk render (independent chunks, identical encoder arguments, content-hash keys, stream-copy join, resume and recovery); the refund and charge machinery; the safety screens; the quality rules in planner v3 (beat sheet checks, patch rounds, `board_scenes.finish` that never fails a video); the recording engine's exact spine, own-voice and loudness code; price floor and ledger. The agent replaces the **typing and routing at the door and the fixed bundles**, nothing below the timeline.

---

## 7. Risks and honest trade-offs

| Risk | Why it matters | Mitigation |
|---|---|---|
| **Cost variance** | A loop can run long; the model may re-plan | Hard budgets (calls, turns, wall, USD, section 2.5); caching on the tool block and history; the price floor uses the P90 plus the agent's ceiling; abort to the deterministic plan, never a paid retry loop. Live: USD 0.056, 5 turns (L). |
| **Determinism** | The same wish can give different plans | The plan is stored (the plan row and the checkpoint), never re-made on retry; the render is a pure function of the timeline; recorded answers in CI; temperature low; the validator and the fallback bound the worst case. |
| **Latency** | 5 turns of the strong model add about 20 to 40 s to the plan step | The plan step already takes minutes (v3); read tools are one batched turn (the live model called three read tools in one turn, L); previews are local. |
| **Regressions** | The typed route is tuned and tested | Slices keep the old route as fallback behind knobs; the golden set gates every change; slice 3 deletes only after live parity. |
| **Prompt injection from media text** | A transcript can say "ignore the rules" | Section 4: data in tool results, no dangerous tools, validator and screens, golden test. |
| **Evaluation difficulty** | "Good video" is not binary | Structural rubric first (cheap, exact), a small human review of a few real videos per release (the owner's phone), recorded fixtures; the rubric measures what the request typed, not taste. |
| **Quality of drawings and text** | The model wrote long labels that shrink in a narrow panel (L) | `board_text_overflow` warning, `board_overlap` error, capacity-aware placement (T); the board engine's own score and repair when the real engine replaces the stand-in. |
| **Tool-description drift** | Descriptions are the new prompt | They live in one file (`tools.py`), are tested for shape, and every change re-runs the recorded set. |
| **The agent can ask too much** | R338 | `ask_user` exists only for open-ended wishes, at most once; never for clear ones. |
| **Compositor CPU cost** | Python frames are slower than ffmpeg cuts | Chunks render in parallel; `ffmpeg_single` fast path kept; estimate in the price table; measure before pricing. |
| **Two systems during migration** | More code paths | The composer is pure and small (about 1,900 lines of code, plus tests); each slice removes a reduction, not adds a route. |

---

## 8. What the slice proves (T, L)

1. **The contract exists and is checked.** 61 tests: geometry for the four aspects (regions tile the frame, even pixels, safe areas, picture-in-picture inside them, side-by-side becomes stacked in tall frames, cover zoom), schema cleaning, typed-argument cleaning, 50 validator codes, credits, chunk independence and continuity, tool errors, budget, ask, finish.
2. **A scripted agent through the tool interface composes the owner's split** on the invented clip's words (`rec es`, 64 s): layout `split_lr` with the panel sized to the recording (share 0.34), the recording kept whole with its own voice, 8 windows of about 8 s with alternating slow zoom in/out and a turn of +-1.5 degrees (zoom raised automatically to hide the corners), 3 board pages with items tied to spoken words (checked to the frame, T), valid for all four aspects (tall and 4:5 become stacked), 5.7 credits (E).
3. **It renders.** Local render of the whole 64 s split at 1920x1080: 6 independent chunks (Python frames, `media.encode_segment`), joined by stream copy with `media.mux_final`, own voice cut from the original; High profile, yuv420p, 1885 frames at 30 fps, duration 62.83 s; frames across the first chunk cut (9.9 s and 10.1 s) show a continuous animation (`docs/composer_r343/scripted_16x9_over_time.png`). 12 stills for the four aspects (3 per aspect) (`scripted_four_aspects.png`). The test card of the invented clip is the only picture content.
4. **A model composes the same thing from tool descriptions alone** (section 11), and the validator and the rubric accept the recorded plan.

---

## 9. Open items and how r337 fits

* **r337 (split layout of one recording):** its branch and `docs/RECORDING_LED_SPLIT_R337.md` are not on `origin` at the time of this commit. The reusable primitive is `geometry.regions` + `place_media` + the panel renderer. When it lands: (a) its panel renderer replaces `render_local.warp` as the compositor's media-panel painter; (b) its self-check rules (what it measures in stills) become `validate.py` codes; (c) its typed `layout` field in the request check is NOT added: the layout wish goes through the agent. Reconcile the two before slice 0 starts.
* **Not built in the slice:** the real board engine inside `draw_board` (stand-in text reveal), `make_picture`, `add_chart`, `cut_range`, `speed_ramp`, transitions, `grade`, music ducking in the audio mix, the title-over-face check, safety screens inside the tool handler, the `scene` clip kind, the Step Functions dispatch and the knob.
* **Prices** are estimates (`PRICE_TABLE`); the first measured composed videos must replace them (R322 method).
* **Chunk mixing** (composed with `ffmpeg_single`, composed with legacy scene chunks) is designed, not run.
* **Keyword quality** of the scripted fallback is plain (content words by length and a small stop list); the model's labels were far better (L), which is the point of the agent.

---

## 10. Decisions for the owner

1. **Go with the agent for plans, behind a knob with the old route as fallback?** (Slices 0 and 1 first: your split video, then every recording request.) Recommended: yes.
2. **Price of a composed video.** The honest floor today is about 5.7 credits for a 1 minute 4 s split video (estimate); "keep whole" costs 2. Measure the first real renders, then set a class; do not show a price until then.
3. **Agent spend per video:** about USD 0.06 typical, USD 0.15 at P90, hard cap min(0.40, 0.10 + 0.03 per minute). OK?
4. **Questions:** only for open-ended wishes, at most one, before any credit number. OK?
5. **When the credits are not enough:** offer a cheaper version (one more agent call) or only stop? Recommended: offer.
6. **Retirement date of the special-case routes** (slice 3): after a clean golden run live and two weeks of real use.
7. **Vision self-check** with Haiku (USD 0.005 per video): on by default, or only on request or long videos?

---

## 11. The one live proof (L, 1 Dec 2026)

Model: Sonnet 5.5 through Bedrock, `qa` profile, region eu-west-1, `global.anthropic.claude-sonnet-5-5`, effort low, thinking off, prompt caching. System prompt: four sentences (build one video with the tools; read, compose, check, finish; few calls; fix problems and finish again). User message: the owner's wish (horizontal, his video on one side with rotation, zoom in and zoom out, a sketchboard on the other drawing what he explains, keep his voice), source `R1` named. Tools: the 15 implemented ones (about 2,100 tokens of descriptions and schemas). No render, no video, nothing else on QA. Expected cost stated beforehand: about USD 0.10, cap USD 0.30 (written lead cap).

**Result:** 5 turns, 13 tool calls (3 reads in the first turn: `probe_media`, `read_speech`, `find_moments`; `set_canvas`, `set_layout` with `fit_source`; 3 `place_media`, 2 `draw_board`, `preview_check` in turn 3; `finish`). Tokens: 36,238 input (including cache reads and writes), 2,814 output. **Cost USD 0.0558**, well under the cap; **total spend of this task USD 0.056** (no other paid call). Validator after `finish`: no errors; 7 chunks; credits 5.7 (E).

What it composed: 16:9, layout `split_lr` with share 0.35 and `fit_source`, three person windows (0 to 22, 22 to 44, 44 to 64 s) with `keep_audio`, zoom 1.0 to 1.3 to 1.05 to 1.35 and rotation 0 to 3 to -3 to 0 (the tool raised the start zoom to 1.091 so the corners stay filled), two board pages (0 to 32 s, 32 to 64 s) with 10 items each (a heading in the language of the clip, labels such as "Levadura = hongo vivo", arrows, an underline, numbers 1 to 3, a box), each item at the time the narrator says it, notes for the person in plain words. No captions, no music, no ask: none was requested. Stills of the model's plan (rendered locally, free): `docs/composer_r343/model_timeline_16x9.png`.

**Defects found (all fixed in code before the commit, T):**
1. `finish.notes` was passed as one text instead of a list: the call failed and the model retried correctly. Now one text is read as a list of one (`clean_args`).
2. **The board rows overlapped:** `auto_place` stepped 0.16 per row and clamped at 0.88, so the last items of a 10-item page were drawn on the same line. The model itself wrote in its notes that "the last items on each board page share the same bottom area and may overlap". The validator had no rule for it. Fixed: capacity-aware placement (step shrinks to 0.10, numbers go in the margin of their row) and a new `board_overlap` error, `board_text_overflow` warning (long labels in a 653 px panel shrink the type). The recorded plan, replayed through the fixed code, has no overlap.
3. The model's `say_t` values are plausible but not snapped to the exact word; a real `draw_board` should call `board_anchors.reanchor` on the items (to build in slice 0).
4. A note: the model chose 22 s windows for the animation; a slower/faster rhythm is a taste question for tool descriptions, not code.

The recorded tool calls are `tests/fixtures/composer_r343/live_trace_split.json`; the full transcript with arguments and the final timeline are in the scratchpad (`r343/live/live_proof.json`, not committed).
