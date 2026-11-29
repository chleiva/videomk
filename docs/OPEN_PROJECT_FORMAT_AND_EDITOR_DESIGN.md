# Open project format and agent-callable editor: analysis and design (R195, 29 Nov 2026)

**Status: ANALYSIS AND DESIGN ONLY (branch `project-format-analysis`, base 0cb156b).** No product code, no deploy, **no paid or live model, speech or render call (USD 0.00 spent)**.
Read-only on QA (DynamoDB projection scan, S3 list, GET of plan and timeline JSON; no user ids, prompts or emails are written here). Prod never touched.
Labels: **M** measured on QA today, **S** read in our code or docs, **W** read on the web (links in section 11), **L** list price (AWS Price List API), **E** my estimate, **U** unverified (could not confirm).
Spend rules (AGENTS.md, R182) apply to every later work package: deterministic checks first, recorded fixtures (saved plans), no live call without a stated cost.

## 1. Summary and decisions

**Owner ask.** Every video, existing and future, stored in an open format that a video editor can open for a small manual change, plus an editor whose operations an AI agent can call as easily as a person.

**Finding 1: there is no standard that can hold our videos.** The nearest standard, OpenTimelineIO (OTIO, Apache-2.0, ASWF), describes *cuts, tracks, trims, transitions, markers and metadata that point at media files*; it is explicitly "not a container format for media" (W). Our scenes (whiteboard strokes, diagrams, counters, word-synced reveals, karaoke captions) are **code-drawn frames**, not media, so no NLE format can represent them as editable objects. What an NLE can open is our scenes as **pre-rendered clips**.
**Finding 2: the data to do this already exists.** All 309 completed QA videos have a plan, a timeline with word timings, every referenced asset and the final MP4 still in S3 (**M**). What is missing is a version stamp, a manifest (hashes and licences in one place), a documented schema and an exporter.
**Finding 3: storing everything forever is cheap.** About **USD 0.15 to 0.31 per 1,000 videos per month** (mean 36 MB kept per video, **M**; S3 Intelligent-Tiering after 90 days, **L**), 1.5 % a year of what making the videos cost (**E** from M).

**Recommendation: HYBRID.** (1) Our own **`project.json`** (the existing plan promoted to a versioned, documented, JSON-Schema-validated, open spec) is the canonical, editable truth. (2) **OTIO export** generated from it, with each procedural scene as a pre-rendered clip, so Resolve, Kdenlive and (beta) Premiere can open a video for a tiny manual edit; FCP7 XML, EDL and FCPXML come from OTIO adapters. (3) A **single operation layer** (typed commands on `project.json`) that the web editor, an AI agent, the customer API and an MCP server all call. Nothing replaces what works today: `project.json` is first *written beside* `plan_rN.json` (zero regression risk), and only later becomes the source of truth.

| # | Decision for the owner | Recommendation |
|---|---|---|
| D1 | Approach: own schema + OTIO export (hybrid), not "OTIO only" and not "own format only" | **Hybrid**, as above |
| D2 | Open-source the *spec and schema* (not engine, prompts or catalogs)? | **Yes, after the first slice is stable**: schema and reference validator Apache-2.0, prose spec CC BY 4.0; engine, prompts, music, drawing and scene catalogs stay private |
| D3 | Retention: keep every project package forever? | **Yes**, tier to Intelligent-Tiering, delete only on user or account deletion (cost above); no 6-12-month expiry for free accounts |
| D4 | Backfill: run on the 309 QA videos now, prod only after QA proves it | **Yes**, with the stated fidelity limits (section 5.3) |
| D5 | Editor and agent scope: web first on the shared operation layer; the AI agent **proposes, a person approves** by default; auto-apply only for API keys with a budget; external re-import limited to trim, delete and reorder | **Yes** |

**Minimal first slice (three M work packages, about 10 to 15 agent-days **E**):** persist the missing stamps and manifest for every new video on QA, write `project.json` + `manifest.json` + OTIO (master video with scene ranges, narration and music tracks, chapter markers) + SRT/VTT, and a backfill script for the 309 existing videos. No editor UI.

## 2. Standards survey

Honesty column: how mature is it **for our use** (a generated, procedural video), not in general.

| Format | What it is, status (W) | Can represent | Cannot | Licence | Who opens it | For us |
|---|---|---|---|---|---|---|
| **OpenTimelineIO** | ASWF project; 0.18.1 released 2025-11-09 (**M**, PyPI); releases about yearly (0.16 Apr 2024, 0.17 Jun 2024, 0.18 Nov 2025). Nov 2025 review lists "major schema enhancements" as a 2026 goal; I could not confirm a graduation stage (**U**). Core in C++, Python binding. Only `.otio/.otioz/.otiod` are in-tree; every other adapter is a community plugin "maintained at varying levels" | tracks, stacks, clips with source ranges, gaps, dissolve transitions, markers, named effects (time warp, freeze frame), image-sequence and generator references, nested stacks, any metadata JSON | media itself, portable effect parameters, text/captions, audio gain curves, our procedural scenes | Apache-2.0 | DaVinci Resolve 18.5+ native import/export; Kdenlive 25.04+ native (known bugs: track order flipped into Resolve, metadata and effects dropped); Premiere Pro **beta** since Oct 2024 (names, in/out, tracks, linear speed, markers; Adobe said in Feb 2025 "not there yet" for release); Remotion Studio exports it; Blender via add-on (**U**, page blocked); Final Cut: no native `.otio` found (**U**), via FCPXML | **Export target** (best open interchange) |
| **FCPXML** | Apple's XML for Final Cut Pro; DTD page documents 1.10; exports of 1.11-1.13 are rejected by older FCP ("DTD version is not recognized", anecdotal) | events, projects, clips, titles, transitions, markers, roles, FCP-specific effects | effects portable to other apps; newer versions open in older FCP | Apple docs copyrighted, no reuse grant found; format is documented but vendor-controlled | Final Cut Pro (File > Import XML); Resolve (partial, version-sensitive) | Output adapter only (OTIO `fcpx_xml` is a separate contrib plugin, last known to write 1.8; test before promising) |
| **FCP7 XML (xmeml)** | Legacy but the *de facto* NLE exchange; OTIO `fcp_xml` adapter ships in the plugin bundle | multi-track, clips, transitions, markers, basic levels | modern effects | vendor spec, community adapters Apache-2.0 | Premiere Pro (import), Resolve, FCP7 | **Output adapter**; **M**: our 3-clip sample wrote and read back, clip names and markers survived, custom metadata did not |
| **CMX 3600 EDL** | SMPTE 258M; 999-event limit; Premiere's EDL export: 1 video + 4 audio tracks | cuts, dissolves, wipes, one video track, clip names as comments | multiple video tracks, nesting, effects, titles | standard (paid spec), adapter Apache-2.0 | everything | Fallback only. **M**: the OTIO writer failed on a dissolve without handle media and **mutated the input timeline** (export a clone) |
| **AAF** | SMPTE ST 377-1 structured file; audio-post and Avid oriented; OTIO AAF adapter is community-maintained | multi-track video+audio, effects (vendor specific), metadata | simple to write by hand | SMPTE standard; libs vary (**U**) | Avid, Resolve, Pro Tools | Not needed |
| **MLT XML** (Shotcut `.mlt`, Kdenlive `.kdenlive`) | MLT XML: producers, playlists, tractors, filters, transitions by `mlt_service` name; non-validating, thin docs; Kdenlive adds `kdenlive:` properties and its own dev doc; Shotcut warns that hand-editing may corrupt a file | tracks, trims, filters, text (pango/qtext), speed | procedural scenes; the format is "whatever the installed MLT build supports" | MLT LGPL-2.1 (framework), GPL-2 (melt); Shotcut and Kdenlive GPL-3 | Shotcut, Kdenlive, Flowblade, `melt` CLI | Secondary export later (Kdenlive already reads OTIO) |
| **Blender VSE** | `.blend` binary, Python API | strips, effects, speed | not an interchange format | GPL | Blender | No |
| **OpenShot `.osp`, Pitivi XGES** | `.osp` is JSON (libopenshot LGPL-3.0, dual-licensed); XGES is XML (GES, LGPL-2.1+) | tracks, clips, effects of that app | anything outside that app | LGPL | OpenShot, Pitivi | XGES is an OTIO adapter (**M**: wrote and read back); not a target |
| **Remotion** | React compositions rendered to video; source-available: free for individuals and teams of up to 3, company licence $25 per seat per month, $0.01 per render for automation (min $100/month) | anything programmable | it is code, not a data format; not OSI open source | Remotion licence (not OSI) | Remotion Studio | Not a format. **Precedent**: its **OTIO export prerenders text, animations and effects** and reports which elements stay editable: the same pattern as ours |
| **MoviePy / Editly / ffmpeg filtergraph** | MoviePy (MIT) is a Python script; Editly is a declarative JSON5 spec over ffmpeg (licence not confirmed here, **U**); a filtergraph is a render recipe | simple sequences | no NLE opens them; no editable timeline | MIT / **U** / LGPL-GPL | developers | No |
| **JSON render APIs: Shotstack Edit, Creatomate RenderScript** | Shotstack: timeline > tracks > clips, **published JSON Schema** (agents are told to validate locally before calling); Creatomate: flat `elements` list, templates plus "modifications" | titles, clips, text, overlays of *their* renderer | tied to their renderer, proprietary services | proprietary | their editors/APIs | **Model for the shape** of `project.json` (declarative, schema-validated, agent-friendly) |
| **Descript, CapCut, Canva** | Descript project is proprietary but exports timelines to Premiere XML, FCPXML, EDL, AAF; CapCut `draft_content.json` is undocumented and often encrypted (community reports); Canva exports PDF/PNG/MP4/PPTX, no design JSON found | n/a | n/a | proprietary | own apps | Confirms: even the big editors interchange through XML/EDL/OTIO-style exports, not their native project |
| **MCP video servers (Kinocut / mcp-video, free-video-edit-mcp)** | ffmpeg wrappers exposing trim, merge, overlay, scene detect, JSON timeline as MCP tools | file-level operations | no project model, no scenes | MIT (second one) | agents | Confirms the agent pattern (typed tools); we offer ops on a *project*, not on files |

**Conclusion.** Standard-only fails because no standard holds procedural scenes or word-synced reveals. Own-schema-only fails the "open it in a video editor" requirement. **Hybrid wins**: own schema for what only we can edit, OTIO for what an editor can open, flat files (MP4, narration, music, SRT/VTT) for everything else. OTIO is mature enough as an *export* (Resolve and Kdenlive import it natively), not mature enough to be our *storage*: yearly releases, adapters at varying quality, Premiere still beta.

## 3. What exists today, and the gap

### 3.1 The plan JSON (S, and **M** on 309 plans)
`generation/v2/<video>/plan_rN.json`: `beats[]` each `{id (8 hex), narration, scene {type, props}, chapter?, silent/hold?, media {tts_hash, audio_key, duration, voice, register, words_key, asset|gallery[]|clip_asset, credit, ledger, element}}`; plus `title, description, language, theme, mood, voices, music {track, changes[]}, background {style, palette, seed, loop}, look, vector/whiteboard/presenter decisions, frame {aspect, width, height, platform}, captions, watermark, tts {provider, engine, region}, sources[], skills[], planner ("v3" in 6 plans), video_assets[], photo_story`. `timeline_rN.json` (`version: 2`) adds per-scene `start, duration, words [[word, t0, t1]], narration_offset, cues, transition, audio_key`, `chapters`, `ledger` (stock credits), `music.segments`. Scene types seen in QA: 37 (image 372, whiteboard 344, gallery 308, bullets 244, clip 212, diagram 200, presenter 184 ...).

### 3.2 Per-video artifacts in S3 (**M**, 12,789 objects listed)
| Key pattern | Content | Lifecycle today | Kept forever? |
|---|---|---|---|
| `generation/v2/<v>/plan_rN.json`, `timeline_rN.json` | plan, timeline (4 MB for all 638 files) | none | yes |
| `.../audio/<hash>.wav`, `.words.json`, `.f0.json` | Polly narration per beat (16-bit wav, 1.3 GB total), word timings | none | yes |
| `.../assets/img_*.jpg`, `clip_*.mp4`, `cands_*.json` | stock photos and clips **copied into our bucket**, candidate lists | none | yes |
| `.../assets/user_P*.jpg`, `uclip_V*.mp4`, `deck/` | the person's own media (clean copies, downscaled; originals deleted after 2 days) | none | yes (private) |
| `.../segments/*.ts`, `audio/mix_rN_*.m4a` | render segments (7.9 GB) and mixes | tag `retention=working`, **expire after 7 days** | no |
| `videos/<u>/<v>/rN.mp4`, `rN.gif`, `rN_cover.jpg`, `_og.jpg` | final video (8.4 GB for 311 files), preview, covers | Intelligent-Tiering from day 0 | yes |
| `.../thumbs/*.jpg`, `cover_*.jpg` | scene thumbnails, designed cover | none | yes |

### 3.3 Can the pipeline reproduce a video from plan + assets?
| Component | Deterministic? | Versioned / stamped? | Risk |
|---|---|---|---|
| Timeline from plan + audio durations | yes (pure functions) | `timeline.version = 2` only | low |
| Frame drawing | yes: frames are a pure function of time (S, pixel-equality test); Pillow + numpy | **No build stamp anywhere (M: 0 of 309).** `RENDER_VERSION = "3"` was bumped twice (22 and 27 Nov) while **65 commits** touched scene/renderer code since 22 Nov (S) | a re-render today will **not** equal an older video; the stored final MP4 is the only ground truth |
| Narration | **no**: Polly generative voices are not reproducible; regenerating costs money and changes the voice take | content-addressed by `hash(text, voice, style, provider)` | the stored WAV must be kept (it is) |
| Stock photos and clips | fetched once at beat time, then **copied** into the video's prefix with a ledger row (provider, id, creator, licence, URL) | yes | none today: nothing is fetched at render time |
| Music | library tracks `music/<id>.mp3` in the assets bucket (made once with Lyria), catalog mutable | id only, **no content hash** | track replaced or removed later: old plans break; 68 older videos had synthesised music (removed 24 Nov) and are only in the final mix |
| Backgrounds, whiteboard drawings (`w/<id>.json`), vector scenes (`v/<id>`), characters, fonts, icons, geo data | mostly code or shared buckets | **no hashes** | a shared-library edit silently changes old renders; 267 of 309 videos depend on at least one shared library (**M**) |
| Watermark / logo | per user | plan stores settings only | low |

### 3.4 The edit workflow today (S: `engine/edits.py`, `editor_apply.py`, `docs/ENGINE.md` "Editor")
`POST /users/{u}/videos/{v}/edits {base_rev, ops[], mode: preview|final}` validates **13 ops** (`set_narration, set_hold, set_scene, pick_image, insert, delete, move, set_chapter, set_meta, set_music, set_sfx, set_speaker, set_voice`), all-or-nothing, through the same sanitisers as LLM output (ids strict 8-hex, no file paths). **"Edits copy the plan":** a new `plan_r(N+1).json` is written, `rev` bumps with a conditional write (stale tab gets 409, one render at a time, 45-minute stale lock), then the `edit_video_workflow_v2` state machine runs `EditPrep` (which beats need audio or photo) > Beats > Timeline > Chunks+Audio > Finalize. Only what changed is re-made: narration by `tts_hash`, photos by query, render chunks by content hash that **excludes absolute time** (editing scene 1 keeps chunks 2 and 3). Preview renders half-size drafts; Publish makes `rN.mp4` and keeps older versions. 60 edits a day per user, per-revision budget USD 1.50. **"Try again"** (`video_retry`) is different: for a FAILED or CANCELLED video it clears `generation/v2/<v>/` and re-plans from the stored request; the new **resume** path (`recover_handler`, VIDEO_RECOVERY doc) re-enters the tail with the stored plan and costs only what is missing.
Gaps for an agent-grade editor: no dry-run or diff, no undo (revisions exist but ops are not stored), no actor identity (human or agent), no trim/loop/speed/reverse/freeze (clips are pre-trimmed at ingest; footage plays once), no scene-type-aware typed catalogue for tools, and the UI works on the plan, not on a documented project.

## 4. QA measurements (read-only, 29 Nov 2026)

| Question | Answer (**M**) |
|---|---|
| Rows in the Videos table / COMPLETE | 323 / **309** (5 FAILED, 2 REJECTED, 6 without status, 1 making); 15 distinct users; created 22-29 Nov |
| COMPLETE with plan JSON / timeline / final MP4 | **309 / 309 / 309** |
| COMPLETE whose every referenced `generation/` key (audio, words, stock, own media, clips) exists | **309 of 309**; 0 videos with a missing asset |
| Videos with more than one plan revision (edited) | 7 (the ops are not stored, only the plan copies) |
| Word timings | in the plan's media block for all beats: 248; for some beats: 11; none: 50 (older); **in `timeline_rN.json` for all spoken scenes: 309** |
| Stock content | 120 videos use stock: 504 photos + 119 clips, **100 % have a ledger row** (provider, id, creator, licence, URL) |
| The person's own media | 48 videos (595 photo scene items, 38 own-clip beats); all present |
| Shared-library dependency | 267 videos (music 241, background loop 72, drawings or characters 59, geo 14, vector 5); 42 depend on code only; engine build stamp: **0** |
| Bucket lifecycle (QA) | multipart abort 2 d; `retention=working` expire 7 d; `uploads/` expire 2 d; `videos/` to Intelligent-Tiering day 0; **no rule expires plans, audio or assets**; versioning off |
| Kept size per video (all but segments, mixes, previews) | mean **36.4 MB**, median **19.0**, p90 **86.1**, p99 253; per video minute median 16.9, p90 39.1; the final MP4 and covers are 76 % of it |
| Working files (expire in 7 days) | mean 28.4 MB per video (7.9 GB of segments now) |
| Video length | median 62 s, mean 103 s, p90 183 s; 26 videos at 30 s or less, 191 up to 90 s, 39 up to 180 s, 53 longer |
| Cost to make | median USD 0.118, mean 0.164 (script 0.095, speech 0.024; render median 0.031 over the 43 videos that recorded it) |

### 4.1 Storage cost of keeping everything forever (**L** prices, S3 eu-west-1, per GB-month: Standard 0.023, Intelligent-Tiering frequent 0.023 / infrequent 0.0125 / archive-instant 0.004)
| Per 1,000 videos at mean 36.4 GB (p90 size: 86 GB) | Per month | Per year |
|---|---|---|
| All Standard (no tiering) | USD 0.84 (p90 videos: 1.98) | 10.0 |
| **Today's policy** (`videos/` tiered, `generation/` Standard), after 90 days | 0.31 | 3.7 |
| **Proposed** (everything tiered, narration as FLAC, package files about 1 MB), after 90 days | **0.15** (p90: 0.34) | **1.8** |
| Tiering monitoring fee (about 33 objects per video, most under 128 KB are exempt, **E**) | about 0.04 | 0.5 |
| Reference: making 1,000 videos (median cost) | USD 118 once | |

At 100,000 videos (3.6 TB): about USD 15 a month tiered, USD 84 Standard. A 4K video (about 70 MB per minute, FOUR_K doc) costs several times the mean to keep; still cents a year. **Keeping everything forever is not a cost problem; the legal duty to delete on request is the real constraint (section 6.6).**

## 5. What must be persisted, and the backfill

### 5.1 Every new video must persist (all additive; nothing in the render path changes)
| # | Item | Why | Where |
|---|---|---|---|
| 1 | **Engine stamp**: git sha of the deployed commit, layer hash, `RENDER_VERSION`, fonts and icon versions, planner version, model ids (names, never prompts), build time | a project says which engine drew it; a later re-render can be compared | `plan.provenance.engine`, copied into `project.json` |
| 2 | **Library snapshots**: sha256 of each music track used, background loop, whiteboard drawing package, vector scene, character version; copy of each used file into an immutable content-addressed prefix (`lib/sha256/<h>`, written once, shared, never deleted) | shared libraries can change; 267 of 309 videos depend on them | manifest entries with `origin.kind: library` |
| 3 | **Manifest** (`manifest.json`): every file with sha256, bytes, mime, role, origin, **licence**, redistributable flag, privacy class | one place to audit, package, delete | section 6.3 |
| 4 | Per-beat narration with the voice settings, `tts_hash`, word timings; **lossless but smaller (FLAC)** instead of WAV | Polly is not reproducible, so this is the master | `media/narration/` |
| 5 | Stock licence normalisation: ledger already exists for 100 %; add `license.id`, `redistributable`, `attribution_required`; **also** record candidates' provider ids so a swap in the editor can reuse them | credits and swaps | manifest |
| 6 | Random seeds (background seed exists; check every scene prop that uses randomness, S: needs a code read in WP1) | reproducibility | `provenance.seeds` |
| 7 | Operation history per revision (`ops_rN.json`: actor, ops, time) instead of only a plan copy | undo, audit, agent review | `history.jsonl` |
| 8 | Lifecycle: tier `generation/v2/**` kept objects to Intelligent-Tiering; keep `working` tag only on segments and mixes (a test already enforces it) | cost | CDK |
| 9 | Caption files (SRT, VTT) from the timeline words | flat export, accessibility | `captions/` |

### 5.2 What a package is allowed to contain (must be decided with the legal read, section 6.5)
Our own library and generated assets go in whole; **stock originals stay in the private canonical package only**, a user-downloadable export carries the rendered scenes plus `CREDITS.txt`.

### 5.3 Backfill of the 309 existing QA videos (counts **M**)
| Piece | Recoverable | Not recoverable or reduced |
|---|---|---|
| `project.json` from plan + timeline + ledger | **309 / 309** | prompt and prompt-derived fields are deliberately excluded |
| Word timings | **309 / 309** (from `timeline_rN.json`; the 61 plans without `words_key` are covered) | none |
| Narration audio | **309 / 309** (every referenced WAV exists) | none |
| Stock photos and clips + licence | **120 videos, 504 photos + 119 clips, all with ledger** | none |
| Own media | **48 videos**, all present | only the engine's downscaled clean copy exists, never the original |
| Final MP4, cover, GIF | **309 / 309** | edited videos keep older revisions only as MP4s |
| Scene clips for the OTIO | slice the **final MP4** by scene time: **309 / 309** (cheap, no render) | captions, watermark and crossfades are burned in; a caption-free master would need a re-render with today's engine, not identical for older videos |
| Music and background stems | library files for **241 + 72** videos can be snapshotted **now** (if the track still exists at today's hash) | **68** older videos (and the **78** made before the music library of 24 Nov) have no track id: sound is only in the final mix |
| Engine stamp | **0 / 309**: set `engine: "unknown"`; approximate sha from `created_at` against the deployed branch (**U**) | a bit-exact re-render of any old video is not promised |
| Shared-library drift check | hash today's files and flag changed ones | **267** videos cannot prove the library was the same at render time |
| Edit history | the 7 edited videos: diff between plan revisions | the original ops are lost |
| FAILED, REJECTED, no-status rows (14) | skipped, no final video | |

Backfill is a script: read-only first (counts per category), then idempotent writes under the video's prefix, never touching `plan_rN.json`. Run on QA, review the counts, then prod behind the owner's go.

## 6. The VideoMK Project package

### 6.1 Layers
| Layer | File | Role | Open? |
|---|---|---|---|
| (a) Project | `project.json` | declarative content and settings; the editable truth; versioned `schema_version` (semver), JSON Schema published, **migrations** are pure functions `1.x -> 1.y`; scene `props` are typed per scene type from the same registry the engine already uses (`SCENE_TYPES`, `sanitize_props`) | open spec |
| (b) Manifest | `manifest.json` | assets: path, sha256, bytes, role, origin, licence, credit, privacy; library snapshots; fonts and icon licences; no secrets, no user ids, no prompts | open spec |
| (c) Derived | `timeline.json`, `history.jsonl` | scene times, word timings, op history; recomputable from (a)+(b)+audio | open spec |
| (d) Interchange | `edit/timeline.otio` (+ `.otioz`), optional `.fcpxml`, FCP7 XML, EDL | for NLEs; generated, never edited by us | OTIO Apache-2.0 |
| (e) Renders | `renders/final.mp4`, optional per-scene clips, cover, GIF | what the viewer saw | |
| (f) Flat export | `narration.wav` (or per beat), `music.m4a`, `mix.m4a`, `captions/<lang>.srt/.vtt`, `CREDITS.txt`, `README.txt` (how to open) | for any tool | |

**Staging (no regression):** `project.json` is *generated* from `plan_rN` + `timeline_rN` + ledger by a pure exporter at Finalize (and by the backfill). The engine keeps reading `plan_rN.json`. Only when the editor works on `project.json` (WP5) does the direction flip: the project is canonical and `plan_rN.json` becomes a derived view.

### 6.2 Where it lives
Canonical, no duplication: `videos/<user>/<video>/project/r<N>/` holds the small files (project, manifest, timeline, history, OTIO, captions, credits, under 1 MB); the big files stay where they are (`generation/v2/<video>/...`, `videos/.../rN.mp4`) and are referenced by key and hash. A zip or `.otioz` is **assembled on demand** into `exports/<user>/<id>.zip` (1-day lifecycle, signed URL). Storing the zip would double bytes for no gain. Because the prefix sits under `videos/<user>/`, **account deletion step 4 and "delete video" already remove it** (to be proven by a test, section 6.6).

### 6.3 Example `project.json` (real structure, 3 beats of a real QA plan, ids kept, text shortened)
```json
{
  "$schema": "https://videomk.app/schemas/project/1.0.0.json",
  "schema": "videomk.project", "schema_version": "1.0.0",
  "project_id": "5c822f9b-153d-52ff-b55d-7cef1733f070", "rev": 1, "parent_rev": null,
  "language": "en", "title": "One pound at Winter Wonderland",
  "format": { "aspect": "9:16", "width": 1080, "height": 1920, "fps": 30, "platform": "shorts" },
  "look": { "applied": "real", "recipe": "footage" }, "theme": "midnight",
  "captions": { "enabled": true, "style": "karaoke" },
  "voices": { "narrator": { "provider": "polly", "voice": "Amy", "engine": "generative", "region": "us-east-1" } },
  "music": { "segments": [ { "from_beat": 1, "track": "indie-pop-sunshine" }, { "from_beat": 3, "track": "funk-groove" } ], "gain_db": -14, "duck_under_speech": true },
  "chapters": [ { "beat": "6e7ada22", "title": "What one pound gets you" } ],
  "beats": [
    { "id": "6e7ada22", "narration": "You can get into Winter Wonderland in London for just one pound, if you book an off-peak slot.",
      "scene": { "type": "stat", "props": { "value": "£1", "label": "Off-peak entry to Winter Wonderland, Hyde Park" } },
      "audio": { "asset": "narr-d46b", "duration_s": 5.034, "words": "words-d46b" }, "transition": "fade" },
    { "id": "fd9e20fc", "narration": "", "hold_s": 2.5,
      "scene": { "type": "clip", "props": { "source": { "asset": "uclip-V3", "in_s": 0.0 }, "fit": "fill", "alt": "A child rides a green kiddie car" } } },
    { "id": "a23e842c", "narration": "Gold poles, spinning lights, and one very serious grip.",
      "scene": { "type": "image", "props": { "source": { "asset": "img-05ed" }, "image_query": "child riding fairground carousel", "ken_burns": "in" } },
      "audio": { "asset": "narr-08c1", "duration_s": 4.121, "words": "words-08c1" } }
  ],
  "provenance": { "planner": "v3", "engine": { "render_version": "3", "build": "git:0cb156b", "layer": "sha256:..." }, "created_by": { "kind": "pipeline" }, "history": "history.jsonl" }
}
```
Differences from today's plan, all small: `schema`, `schema_version`, `rev/parent_rev`; `media` is split into `audio` (generated, by asset id) and `scene.props.source` (an asset id, never an S3 key); assets move to the manifest; `provenance` replaces scattered fields; internal-only fields (`skills`, `look.why`, `vector.reason`, `tts.style`, rejected-scene lists) are **left out by a whitelist exporter** (never a blacklist).
Manifest excerpt (one entry each):
```json
{ "id": "img-05ed", "role": "photo", "path": "media/stock/img_05edb4a8_efad5abc.jpg", "sha256": "...", "mime": "image/jpeg",
  "origin": { "kind": "stock", "provider": "unsplash", "provider_id": "mPJTzAtjLZo", "creator": "Jahanzeb Ahsan" },
  "license": { "id": "unsplash", "attribution": "Photo by Jahanzeb Ahsan on Unsplash", "redistributable": false }, "privacy": "public-source" }
{ "id": "uclip-V3", "role": "video", "origin": { "kind": "user", "library_id": "<opaque>" }, "license": { "id": "user-owned" }, "privacy": "private-user" }
```
The example validates against a JSON Schema excerpt (Draft 2020-12, ids `^[0-9a-f]{8}$`, 1-90 beats, narration or hold) and a bad id is rejected (**M**, check log, section 10).

### 6.4 OTIO export (scenes as pre-rendered clips)
Two variants, same file layout:
* **E1 (first slice, no render, no cost):** one video track whose clips reference `renders/final.mp4` with a `source_range` per scene, so a person can trim, split, reorder and delete scenes in any NLE. Fades are baked in (hard cuts between clips). A silent copy of the master avoids doubling the narration. Audio tracks: **narration** per beat (FLAC, positioned at `start + narration_offset`), **music** segments, chapter **markers**, one marker per scene with the first words of the narration. Captions travel as SRT/VTT because OTIO has no caption track.
* **E2 (later, on demand, about one render cost, **E** USD 0.03-0.05):** a **caption-free, watermark-free per-scene render with 0.2 s handles**, so dissolves become real OTIO transitions and a changed narration does not leave stale burned-in captions. **M**: an EDL/XGES export of a dissolve needs handle media, and a marker outside the clip's source range breaks the XGES writer.

Real excerpt of the per-scene variant (E2: clips with 0.2 s handles; generated from the example above with `opentimelineio` 0.18.1 + plugins, **M**; trimmed). E1 differs only in `target_url` (`renders/final.mp4`) and the `start_time`, and has no transition:
```json
{ "OTIO_SCHEMA": "Timeline.1", "name": "One pound at Winter Wonderland",
  "metadata": { "videomk": { "schema": "videomk.otio-profile/1", "project_id": "5c822f9b-...", "rev": 1, "project": "project.json" } },
  "tracks": { "children": [ { "name": "Scenes", "kind": "Video", "children": [
    { "OTIO_SCHEMA": "Clip.2", "name": "6e7ada22|stat",
      "metadata": { "videomk": { "beat_id": "6e7ada22", "scene_type": "stat", "pointer": "/beats/0" } },
      "source_range": { "start_time": { "value": 6.0, "rate": 30.0 }, "duration": { "value": 183.0, "rate": 30.0 } },
      "markers": [ { "OTIO_SCHEMA": "Marker.2", "name": "You can get into Winter Wonderland in Lo" } ],
      "media_references": { "DEFAULT_MEDIA": { "OTIO_SCHEMA": "ExternalReference.1", "target_url": "renders/scenes/6e7ada22.mp4" } } },
    { "OTIO_SCHEMA": "Transition.1", "name": "fade", "transition_type": "SMPTE_Dissolve", "in_offset": { "value": 6.0 }, "out_offset": { "value": 6.0 } } ] } ] } }
```
The beat id is **also in the clip name** (`6e7ada22|stat`): **M**, through the FCP7 XML and XGES adapters the clip names, markers and transitions survived a write/read cycle, but our custom metadata did not (Kdenlive bug reports say the same, and a user reported Premiere reverting names after a round trip, **W**). An importer must therefore match by name id first, marker second, position last.
Not tested: opening the files in Resolve, Premiere, Kdenlive or Shotcut (no editors here). **Acceptance of WP3 is a manual open-and-trim test in Resolve (free) and Kdenlive.**

### 6.5 Licences and what we may publish
| Item | Licence / rule | Publish? |
|---|---|---|
| Spec text | CC BY 4.0 | yes (after the first slice) |
| JSON Schema, reference validator, OTIO exporter (small repo) | **Apache-2.0** (patent grant; same as OTIO) | yes |
| OpenTimelineIO + `OpenTimelineIO-Plugins` | Apache-2.0 (**M**, PyPI metadata); the `fcpx_xml` contrib adapter's licence not checked (**U**) | bundle only after a licence check |
| Engine code, scene renderers, prompts (`ENGINE_V3_PROMPTS`), art-direction rules, look recipes | private | **no** (prompts and rules stay out of every package) |
| Music library (Lyria), drawing, character and scene catalogs, backgrounds | our assets, `license.id: videomk-library`; Lyria output terms to be read (**U**) | not as open data; a track is inside a user export only as the mixed stem |
| Stock photos and clips (Unsplash, Pexels, Pixabay, Openverse, Wikimedia) | use in a video is allowed; redistributing the raw file as a standalone download is the risk (Unsplash terms for baked-in use were already an open question in ENGINE.md) | private canonical package only; user export gets renders + credits; **legal read before any raw-stock export** |
| Fonts (Inter, Playfair Display, STIX: OFL; DejaVu: Bitstream Vera licence), Lucide (ISC) | licence texts listed in the manifest | frames only; fonts are not shipped to users |
| Polly narration | AWS terms (**U**: confirm there is no redistribution limit) | in the export |

### 6.6 Privacy and deletion
| Topic | Rule |
|---|---|
| Classification | a project is **personal data**: it holds narration text (names of children and places appear in `photo_story` captions), the person's own photos and clips, voice audio. Private by default, never in share previews |
| Excluded | prompt, user id, email, device ids, system prompts, internal rules; the S3 path with the user id is never put in a package |
| User media | referenced by opaque library id, stored only in the private canonical package; **never** in a public or shared export; the export of a video with own media is for the owner only |
| Deletion | the package lives under `videos/<user>/<video>/project/`, so `common/deletion` step 4 and the delete-video route remove it; **add**: the on-demand `exports/<user>/` prefix, a test that deletes an account with a project and lists the bucket afterwards, takedown (`common/takedown.py`) deleting project and exports, share-link revoke unchanged |
| Portability | the package is the GDPR portable form of a person's video: add "Download project" to the data export |
| Signed URLs | 24 h, owner only; the zip is deleted after one day |

### 6.7 Round trip: what an external edit can bring back
| External change | Re-import to `project.json` (via OTIO diff by beat id, **M**: the prototype turned a trim and a delete into `set_hold` and `delete_beat`) |
|---|---|
| Delete, reorder, duplicate a scene clip | **yes** (`delete_beat`, `move_beat`, `duplicate_beat`) |
| Trim a silent scene or a clip | **yes** (`set_hold`; `set_media_trim` once the engine has it). The validator still applies: the prototype's 1.5 s trim is below the 2.5 s minimum hold and would be refused with a message |
| Trim a narrated scene | **no**: its length is the narration; re-import proposes `set_narration` instead |
| Change audio level, add a new music file | partial: music gain only; new audio is imported as an `external_audio` track |
| Effects, colour, titles, new media added in the NLE | **no**: the re-import creates an **external clip** (a flattened video) with a warning; text and animation cannot become scene objects |
| Turn a baked scene back into whiteboard strokes or a diagram | **never** (that is a limit of every NLE format) |
| Final render from the NLE | a new flat video, stored as `derived.external_master`, detached from the project |
So the honest promise: **a person can make a tiny edit in any editor and we can keep the structure when the edit is a cut; anything pixel-level becomes a flat clip.** The richer editing path is our own editor.

## 7. The editor and the agent-callable operations

### 7.1 Architecture
```
 web editor UI ─┐                                   ┌─ validate (validate_plan, v3 deterministic checks, scene sanitisers)
 mobile (view)  ├─ JSON-RPC 2.0 over HTTPS ─► OPERATION LAYER ─┼─ dry-run: new project + diff + cost + stills + warnings
 AI agent       ┤   (also exposed as MCP tools)  (one registry  ├─ apply: rev N+1, history.jsonl, optimistic lock
 customer API   ┤                                of typed ops)   └─ render planner: affected beats/chunks only (content hashes)
 NLE re-import ─┘
```
* **One registry of operations**, each defined once as a JSON Schema (`name`, `args`, `validate`, `cost_class`, `inverse`). The registry generates the UI forms' validation, the REST/JSON-RPC schema, the MCP tool list and the agent's tool documentation, so the four surfaces cannot drift (the same idea as `common/capabilities.py`).
* **Commands, not state patches.** A request is `{base_rev, ops[], mode}`; all-or-nothing (today's `edits.apply_ops` semantics, extended). Every applied batch is appended to `history.jsonl` with actor `{kind: human|agent|api|import, id}`. **Undo/redo** = apply the stored inverse batch, or `restore_rev N`; cheap because chunks and audio are content-addressed.
* **Dry-run first.** `project.dry_run(ops)` returns the validated result without writing: the beat-level **diff**, the new duration, the **render plan** (which TTS beats, which chunks, preview or final) with an estimated cost, warnings (for example `sync.coverage_problems`, length, hold limits), and **stills** of changed scenes rendered locally by the existing Pillow renderer (about 41 ms a frame, **S**; no model, no Lambda render).
* **Preview = incremental.** Reuse today's content-hash chunk cache and half-size draft previews; publish re-uses every untouched full-quality chunk.
* **Permissions and credits.** Scopes `project:read`, `project:propose`, `project:apply`, `project:export`; a per-session spend cap and the existing per-revision budget (USD 1.50) and 60 edits a day; edits cost no credits today and stay free for the customer (we pay the cost; shown in the dry-run). Free accounts keep the watermark: `set_watermark` is not an agent op.

### 7.2 Operation catalogue
Cost classes: **K0** metadata only (no render). **K1** re-render the affected chunks only (no network, **E** USD 0.003-0.02, since a whole video's render median is 0.031). **K2** K1 + Polly for the changed beats (**E** about USD 0.002 per beat; whole-video speech median 0.024). **K3** K1 + stock search + vision review (**E** USD 0.002-0.005 per beat, not measured). **K4** audio-only remix and finalize (**E** about USD 0.005; finalize scales with length, see VIDEO_RECOVERY). **K5** re-render every chunk (look, format, captions style; **E** up to a full render). "Today" = already one of the 13 ops in `edits.py`.
| Op | Args | Effect | Validation | Cost | Today |
|---|---|---|---|---|---|
| `get_project` / `get_beat` / `get_timeline` | `view: outline\|full`, `id` | read-only; outline = id, type, words, seconds, media kinds (compact for an agent) | ownership | none | read route exists |
| `search_media` | `query`, `kind: photo\|clip`, `source` | candidates with credit; no download into the project | provider quotas | K3 (search only) | `pick_image` candidates |
| `insert_beat` | `after`, `narration`, `scene` | new beat | `_narration` 6-70 words, scene sanitiser, max 90 | K2 | `insert` |
| `delete_beat` | `id` | removes beat and orphaned assets | not the last beat | K1 | `delete` |
| `move_beat` | `id`, `after` | reorder | none | K1 (chunks keep hashes) | `move` |
| `duplicate_beat`, `split_beat`, `merge_beats` | `id`, `at_word` / `ids` | structural | word limits both sides | K2 | new |
| `set_narration` | `id`, `text` | new text; **Polly re-synthesis for that beat only** | 6-70 words; list coverage check | K2 | yes |
| `set_voice` / `set_speaker` | `id\|all`, `voice` | change voice for a beat or the video | voice whitelist per language | K2 | yes |
| `set_scene` | `id`, `type`, `props` | change scene type or props | per-type sanitiser (`sanitize_props`) | K1 | yes |
| `set_text` | `id`, `path`, `value` | edit one text prop (title, bullet, label) by JSON pointer | length limits per prop | K1 | via `set_scene` |
| `replace_media` | `id`, `query` or `asset` | new stock pick or an own item from My media | provider licence filter; own media owned by the caller | K3 | `pick_image` |
| `set_media_trim` | `id`, `in_s`, `out_s` | clip in/out | within source duration | K1 | **engine gap** |
| `set_media_mode` | `id`, `loop\|freeze\|reverse\|speed` | clip behaviour | only for clip scenes | K1 | **engine gap (footage plays once today)** |
| `set_hold` | `id`, `seconds` | length of a silent beat | 2.5-8 s | K1 | yes |
| `set_transition` | `id`, `cut\|fade` | transition into the beat | enum | K1 | new |
| `set_chapter` / `add_marker` | `id`, `title` | chapter (also in the YouTube description), editor marker | title length | K0 | yes / new |
| `set_meta` | `title`, `description`, `mood`, `theme` | metadata | lengths | K0 (theme: K5) | yes |
| `set_music` / `set_music_gain` / `set_sfx` | `track`, `changes[]`, `gain_db`, `beat`, `sfx` | audio bed | track id in catalog, at most 3 segments | K4 | yes (gain new) |
| `set_captions` | `enabled`, `style` | burned-in captions | enum | K5 | new |
| `set_format` | `aspect`, `resolution` | reflow; 4K costs credits | capabilities list | K5, may charge | new |
| `set_look` | `look`, `cast` | re-style; may re-plan scenes | look rules (look_choice) | K5 + re-plan; **not an agent default** | new, heavy |
| `undo` / `redo` / `restore_rev` | `n` | history | rev exists | as the inverse | new |
| `dry_run` / `validate` / `diff` | `ops[]` | no write; diff, cost, stills | all above | none | new |
| `preview` / `publish` | `mode` | start the render workflow | one render at a time | per render | yes |
| `export` | `kind: project\|otio\|mp4\|srt\|vtt\|stems` | build the package files | ownership; raw stock excluded | K0 (E1) / K1 (E2) | new |

### 7.3 How an agent edits: "make the intro shorter and remove the second stock photo"
1. `get_project {view: "outline"}` returns about 40 tokens per beat (id, type, words, seconds, media kind). The agent finds the intro (the beats up to the first chapter, 24 s) and the second `image` beat whose manifest origin is `stock`.
2. It proposes **one batch** and asks for a dry run:
```json
{"jsonrpc":"2.0","id":7,"method":"project.dry_run","params":{"project":"5c82...","base_rev":3,"ops":[
 {"op":"set_narration","id":"6e7ada22","text":"One pound gets you into Winter Wonderland, if you book off-peak."},
 {"op":"delete_beat","id":"a23e842c"} ]}}
```
3. The result is the **change set** the person reviews:
```json
{"ok":true,"duration_s":{"before":61.0,"after":53.4},"diff":[
  {"beat":"6e7ada22","changed":["narration"],"words":[18,12]},
  {"beat":"a23e842c","removed":true,"asset_freed":"img-05ed"}],
 "render_plan":{"tts_beats":1,"chunks":2,"mode":"preview"},"cost_usd_est":0.01,"warnings":[],
 "stills":[{"beat":"6e7ada22","url":"<signed 15 min>"}]}
```
4. If a hard check fails (hold under 2.5 s, list coverage), the agent gets the **failing items only** and makes **one** repair round, the same discipline as v3's S1r/S2r patch rounds. Then `project.apply {base_rev, ops, approve: <token>}`: the person tapped Approve in the editor, which shows before/after text, the removed photo with its credit, the duration delta and the stills; "Undo" is one tap (`restore_rev`).
5. **Customer API**: the same call with an API key, `approve: "auto"` allowed only with a budget cap in the key; every result carries `actor.kind` and cost in the history.

### 7.4 Ties to the rest of the system
* **Engine v3:** the planner writes the project (today the plan); its "patch only what fails" rounds are the model for the agent's one repair round; the agent edit tool reuses `validate_plan` and the v3 deterministic checks, so no new prompt rules are added to any existing prompt. The agent's only prompt is generated from the op registry (names, args, one-line effects): **simple, no rule list**.
* **Standalone API product (CREATE_API):** `POST /v1/projects/{id}/rpc` is the same JSON-RPC; creation returns a project id; webhooks on render done. Private beta with admin-issued keys, as the long-video design D4 proposes.
* **Long-video summarization (R189):** its **cut list is just a project**: each selected segment becomes a `source_cut` beat `{asset: <the uploaded original, by library id>, in_s, out_s}` with no narration (needs the hold limit lifted for source cuts); OTIO is its natural output (a `Clip.source_range` on the original, no render). "Make a video from this" produces a normal project from the same ops. The person's 2-hour original is referenced, never copied into packages.
* **Mobile:** read, review the agent's change set, approve and undo first; typed forms for text, hold and photo swap later; no timeline UI on the phone.

### 7.5 Honesty: workflow or agent loop?
| Piece | What it really is |
|---|---|
| Today's editor | a **workflow**: a person edits forms, the UI sends deterministic ops, no model |
| "Edit with AI", first version | a **workflow with one LLM step**: outline in, op batch out, deterministic validation, at most one repair round. Recommended first, cost **E** about USD 0.02-0.03 per request (Sonnet-class, about 6k tokens in, 1.5k out at `DEFAULT_PRICES` 2/10 per million; not measured) |
| A real agent loop | only when the request needs exploration (find the beat about X, compare two takes, shorten until the length target): a bounded loop of at most 6-8 read/dry-run calls with a token and USD cap. Add it when the single-shot version measurably fails |
| MCP server | a thin wrapper over the same registry; useful for third-party agents, no extra logic |

## 8. Phased work packages (sizes: S under 2 days, M 3-6, L 7-15 agent-days, **E**)
| WP | What | Size | Needs |
|---|---|---|---|
| 0 | Owner decisions D1-D5; legal read (stock raw redistribution, Lyria, Polly terms); reserve the spec name and domain path | S | owner |
| 1 | **Persist**: engine stamp, library snapshots by hash, manifest writer, narration FLAC, seeds audit, lifecycle tiering, `history` for edits (new videos on QA) | M | none |
| 2 | **`project.json` exporter + JSON Schema 1.0 + migrations scaffold + golden fixtures from saved QA plans** (no model calls), CI validation | M | WP1 |
| 3 | **OTIO export E1** + SRT/VTT + stems + `.otioz`, README; manual open-and-trim in Resolve and Kdenlive | M | WP2 |
| 4 | **Backfill script** (read-only counts first, then idempotent writes), QA run, report | M | WP2 |
| 5 | **Operation layer v2**: registry, dry-run and diff, history, undo, stills preview, JSON-RPC route; `edits.py` becomes the first registry | M-L | WP2 |
| 6 | Web editor: timeline view, undo/redo, diff review UI | L | WP5 |
| 7 | AI edit (single shot, one repair), permissions and caps, MCP wrapper, customer API route | M | WP5 |
| 8 | Engine props: clip trim, loop, freeze, reverse, speed; caption-free per-scene render (E2); OTIO re-import (diff to ops) | L | WP3, WP5 |
| 9 | Privacy: deletion and takedown tests, exports prefix, DSAR download | S-M | WP2 |
| 10 | Mobile review/approve; open-source release of spec and schema | M | WP6, D2 |

**First slice = WP1 + WP2 + WP3 (E1) + WP4 dry run**, QA only. Acceptance: for every new QA video a valid `project.json` and `manifest.json`; the 309 backfill counts match section 5.3; the OTIO opens in Resolve and Kdenlive and a scene can be trimmed; deletion test passes.

## 9. Risks
| Risk | Mitigation |
|---|---|
| A package that promises more than it holds (procedural scenes are pixels outside our editor) | say it in the UI and README; E2 and our editor are the richer path; the round-trip table is public |
| OTIO interop varies by app and version (track order flip, metadata dropped, Premiere beta) | beat id in clip name and marker; manual test matrix per NLE per release; keep EDL and FCP7 XML as fallbacks |
| Old videos cannot be re-rendered identically (no stamp, 65 scene/renderer commits since 22 Nov) | the final MP4 is the truth; E1 cuts it; new videos stamped from WP1 |
| Shared libraries drift (music, drawings, backgrounds) | content-addressed snapshots, immutable `lib/sha256/` |
| Stock licence: raw redistribution, Unsplash terms for baked-in use still open | private canonical package only; legal read in WP0 |
| Privacy: names of children in captions, own media | private by default, deletion tests, owner-only signed URLs, no sharing of packages |
| Agent mistakes or runaway cost | propose-then-approve, dry-run diff with stills, spend and op caps, one repair round, undo |
| Scope: two schemas (plan and project) in parallel | project is *generated* first; flip only when the editor needs it; one registry of ops |
| Schema churn after publishing | semver, migrations as pure functions, publish only after WP2 is stable |
| Cost of E2 renders at scale | on demand only, 7-day TTL, caps per account |

## 10. Checks run for this document (all local or read-only, no paid call)
| Check | Result |
|---|---|
| QA inventory: Videos table projection scan, S3 list of `generation/v2/`, `generation/assets/`, `videos/`, `cliplib/`, `uploads/`, GET of 638 plan and timeline JSON, `get-bucket-lifecycle-configuration`, Price List API (read-only) | counts in sections 4 and 5; summary (no ids) attached to the evidence record |
| `project.json` example validated with `jsonschema` (Draft 2020-12) against the excerpt schema; a bad beat id is rejected | pass |
| OTIO 0.18.1 + Plugins: example timeline written, read back through `otio_json`, `fcp_xml`, `xges` (clip names and markers kept, custom metadata lost in the two XML formats); `cmx_3600` wrote dissolves with handles, failed without; the EDL writer mutates its input; XGES refuses a marker outside the source range | recorded as findings |
| Round-trip prototype: edited OTIO (one trim, one delete) diffed by beat id into `set_hold` and `delete_beat` | pass |

## 11. Sources
OpenTimelineIO: [GitHub](https://github.com/AcademySoftwareFoundation/OpenTimelineIO), [adapters](https://opentimelineio.readthedocs.io/en/latest/tutorials/adapters.html), [ASWF review Nov 2025](https://tac.aswf.io/meetings/2025-11-12/OpenTimelineIO_ASWF_Project_Review_Nov_2025.pdf), [PyPI](https://pypi.org/project/opentimelineio/). Resolve OTIO: [Resolve 18.6 manual](https://www.steakunderwater.com/VFXPedia/__man/Resolve18-6/DaVinciResolve18_Manual_files/part1411.htm), [Remotion guide](https://www.remotion.dev/docs/opentimeline/export). Kdenlive OTIO: [25.04 release](https://kdenlive.org/news/releases/25.04.0/), [bug 503692](https://bugs.kde.org/show_bug.cgi?id=503692). Premiere OTIO beta: [Adobe community](https://community.adobe.com/t5/premiere-pro-beta-discussions/now-in-beta-otio-import-and-export/m-p/14985932). FCPXML: [Apple DTD](https://developer.apple.com/library/archive/documentation/AppleApplications/Reference/FinalCutPro_XML/DTD/DTD.html), [FCPXML reference](https://developer.apple.com/documentation/professional-video-applications/fcpxml-reference), [otio-fcpx-xml-adapter](https://pypi.org/project/otio-fcpx-xml-adapter). EDL: [otio-cmx3600-adapter](https://github.com/OpenTimelineIO/otio-cmx3600-adapter). MLT and Kdenlive file format: [MLT XML](https://www.mltframework.org/docs/mltxml/), [Kdenlive file format](https://sources.debian.org/src/kdenlive/25.12.0-1/dev-docs/fileformat.md), [Shotcut MLT annotations](https://shotcut.org/notes/mltxml-annotations/), [MLT copyright policy](https://mltframework.org/docs/copyrightpolicy/). OpenShot: [libopenshot](https://www.openshot.org/libopenshot/); Pitivi/GES: [GES docs](https://gstreamer.freedesktop.org/documentation/gst-editing-services/). Remotion: [licence FAQ](https://www.remotion.dev/docs/license/faq). Shotstack: [core concepts](https://shotstack.io/docs/guide/getting-started/core-concepts), [agent conventions](https://shotstack.io/docs/guide/agents/conventions/), [edit schema](https://shotstack.io/docs/api/api.edit.json). Creatomate: [RenderScript](https://creatomate.com/docs/json/introduction). Descript: [timeline exports](https://help.descript.com/hc/en-us/articles/10255813481613-Timeline-exports). MCP video servers: [mcp-video / Kinocut](https://pypi.org/project/mcp-video/). Our docs: ENGINE.md, STORAGE.md, ENGINE_V3_REVIEW_2026-11-29.md, VIDEO_RECOVERY_2026-11-29.md, LONG_VIDEO_SUMMARIZATION_DESIGN.md, ACCOUNT_DELETION.md, CREATE_API.md.
