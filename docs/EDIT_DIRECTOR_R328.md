# Edit director for recording-led videos (R328, 1 Dec 2026)

**Status (1 Dec 2026, R333): the core is built and WIRED into the live recording path behind the plans knob `edit_director` (default on, see section 11). Original R328 text follows; where it says "not wired" or "not called", section 11 supersedes it.** Branch `r328-edit-director` (from `origin/main` `67934453`). Nothing is wired into the live path, nothing deployed, no video generated. Code: `backend/lambdas/engine/edit_director/` (skills in `skills/*.json`). Tests: `backend/tests/test_edit_director_r328.py` (43, no model, no AWS). Live spend: **USD 0.0074** (one Bedrock call; a first attempt on the wrong account was refused by access control and cost nothing).

Labels: **R** read in code, **T** proved by a test here, **L** measured in the one live call, **E** estimate, **web-full** page fetched and read, **web-snippet** search result summary only.

## 1. The problem and the root cause

The owner attached his own 87 s Spanish talking-head recording and asked for it to be made "world class, ready to publish in YouTube, with anything that enhances the quality and experience of the viewers", keeping the footage and audio, no text-to-speech. He got his video back with only the watermark, was charged 2 credits and was told "kept whole with your own voice; trimming, music and pictures over it are not available yet". The row held `{spine: recording, voice: own, captions: null, dub: null, illustrate: true, trim: null, music: null}` and the note `whole_only`.

Root cause, in plain words, three links:

1. **The request check understood.** It typed the wish as `illustrate: true` with `voice: own`. That is a correct reading of "make it better, add anything that helps".
2. **Slice 1 had no builder for it.** `edit_intent.resolve` (R: `common/edit_intent.py:153-154`) puts `illustrate`, `music`, `trim` and `voice: narrator` into one note, `whole_only`, and builds only whole-kept recording plus subtitles. The wish was acknowledged and then not made.
3. **An open-ended wish had no default.** Subtitles in slice 1 are on only because the form switch is on; if the request names "subtitles: null" nothing in the plan is visible. `recording_plan.build` returns a plan whose only visible layer is the caption cue list (R: `engine/recording_plan.py:490-547`), and nothing counts what is visible. So the price (one credit per started minute, R: `quote_api.price_of`) was charged for a pass-through. There was no rule that a charged video must differ from its input.

The fix is therefore three pieces, all delivered here as design plus tested code: a **default for open wishes** (the polish bundle), a **director** that turns the words and the wish into typed operations, and a **charge rule** tied to what is actually visible.

## 2. Research: what professional editors do

Method: standard web search first, then full fetches of the pages that carry numbers. Search results are mostly vendor blogs; where sources disagree the disagreement is stated and the code takes the conservative end. Skill files carry source ids; `skills/_sources.json` holds the table.

| Id | Source | Read |
|---|---|---|
| S1 | [vidIQ, YouTube hooks and intros](https://vidiq.com/blog/post/youtube-intros/) | web-snippet |
| S2 | [1of10, hook viewers in the first 30 seconds](https://1of10.com/blog/how-to-hook-viewers-in-the-first-30-seconds-of-a-youtube-video) | web-snippet |
| S3 | [CapCut, B-roll pacing in educational videos](https://www.capcut.com/create/b-roll-pacing-educational-videos) | **web-full** |
| S4 | [OpusClip, does B-roll increase watch time](https://www.opus.pro/blog/does-b-roll-increase-watch-time) | **web-full** (one channel, vendor, staggered publishing; weak) |
| S5 | [Netflix Timed Text Style Guide, general](https://partnerhelp.netflixstudios.com/hc/en-us/articles/215758617) | **web-full** for min 5/6 s, max 7 s, 2 lines; 42 characters and 17 cps from language guides, web-snippet |
| S6 | [YouTube Help, end screens](https://support.google.com/youtube/answer/6388789) | **web-full** |
| S7 | [Descript, perfect audio levels](https://www.descript.com/blog/article/how-to-set-the-perfect-audio-levels-for-video) | **web-full** |
| S8 | [Descript, Underlord primer](https://www.descript.com/blog/article/underlord-ai-video-editor-primer) | **web-full** |
| S9 | [TechSmith, lower thirds](https://www.techsmith.com/blog/edit-videos-lower-thirds/) | **web-full** |
| S10 | [Epidemic Sound, lower thirds](https://epidemicsound.com/blog/lower-thirds) (timing, EBU R95 safe area) | web-snippet |
| S11 | Music under dialogue: [Adobe auto-ducking](https://helpx.adobe.com/ro/premiere-pro/how-to/automatic-audio-ducking.html), Storyblocks, CapCut, Mubert | web-snippet |
| S12 | Silence and filler removal: [Opus](https://www.opus.pro/blog/best-ai-silence-removers), Mubert, Descript, Vizard, Clipchamp | web-snippet |
| S13 | [Submagic vs Opus Clip](https://www.submagic.co/alternatives/opus-clip), CapCut pages | web-snippet (vendor claims) |
| S14 | [Riverside](https://riverside.com/blog/best-ai-video-editor) and VEED feature pages | web-snippet (vendor claims) |
| S15 | Shorts safe zones: Kapwing, Reap, [Google universal safe zones](https://services.google.com/fh/files/misc/universalsafezones-youtube.pdf) | web-snippet (bottom margin 300 to 672 px, sources disagree) |
| S16 | Colour correction order: [PremiumBeat](https://www.premiumbeat.com/blog/color-correcting-skin-tones-techniques/), Adobe, Tuts+ | web-snippet |
| S17 | Jump cuts and punch-ins: [Vimeo](https://vimeo.com/blog/post/understanding-jump-cuts), Adobe, PremiumBeat | web-snippet |

What the sources agree on, by topic (full detail and the reason sit in each skill file):

* **Hook and cold open (S1, S2).** The promise should land in the first 8 to 15 s (one source says 30 s is "2016 math"; the code uses the short end). Open on the topic or the most curious line, not on a greeting, logo or theme music. The opening must match the title. A cold open (show the best moment, then rewind) is common but repeats footage, so it is never done unless asked.
* **Pacing, silence, filler (S12, S17, S8).** Tools default to cutting pauses over 0.5 s (fast 0.3 s, natural 0.8 s) and leave a 200 to 400 ms buffer; a dramatic pause is content; discourse markers ("so", "like") are not removed by default; a jump cut is a style choice, not an error. Descript's Underlord works on the transcript: remove retakes and fillers, "skip cuts that would make speech sound unnatural".
* **Captions (S5, S13).** Two lines, 42 characters a line, about 17 characters a second, at least 5/6 s and at most 7 s a cue (Netflix, the strictest public spec). Short-form tools add word-by-word highlight.
* **Lower thirds and titles (S9, S10).** 3 to 6 s (4 to 5 s the first time, 2 to 3 s on return), fade or slide in 0.3 to 0.5 s and out slightly faster, inside the outer 10 % (EBU graphics safe area 5 %). One graphic at a time (S3: do not change captions, overlays and B-roll at once).
* **Cutaways and B-roll (S3 full, S4 full).** A cutaway does one of five jobs: clarify a concept, show an example or proof, hide a jump cut, reset attention after a dense section, reinforce the takeaway. 2 to 6 s (3 to 8 s performed best in one weak test); trigger on a change of idea, not on a timer ("every 10 to 20 s" is a loose heuristic; short-form 2 to 5 s). Do not cut during precision moments; avoid generic or decorative stock (S4 saw no benefit from generic B-roll, 3 to 7 % retention gain at matching moments from strategic B-roll). Density in edited long videos 35 to 50 %; this director stays under 30 % because the speaker is the product.
* **Explainer graphics (S3).** Diagrams, graphs and annotated comparisons for abstract ideas, timelines for sequences; verify with sound off (the structure should survive) and with sound on (the visuals help the narration).
* **Music and loudness (S7 full, S11).** Music about 18 to 25 dB under speech, ducked further when someone speaks, tune by ear; dialogue peaks about -6 dB, average near -16 LUFS in Descript's advice, -14 LUFS integrated as the YouTube reference (a reference, since YouTube normalises playback). Denoise lightly (S8: Studio Sound about 55 %).
* **Colour, framing (S16, S17, S15).** Correct before you grade: exposure and white balance, then skin tone on the vectorscope line, saturation last. A punch-in tightens on a key line or hides a cut; use sparingly. Vertical 9:16: keep text out of the bottom 300 to 670 px and the right 150 to 190 px (sources disagree; Google's own overlay PNG is the reference).
* **End card (S6).** End screens cover the last 5 to 20 s of a video of at least 25 s, up to four elements on 16:9; keep a clear area and one call to action.
* **How the tools structure "make it professional" (S8 full; S13, S14 snippets).** Descript: describe the goal, Underlord picks and orders operations (cut retakes and fillers, Studio Sound, eye contact, B-roll "scenes that would benefit", layout, captions, title cards, chapters, clips); order matters; add platform and audience for better results. The page does not say how a bare "make this professional" is handled. Opus Clip: clip selection, virality score, animated captions, reframe, generated B-roll, emojis. Submagic: word-by-word captions, B-roll, zooms. Riverside: filler and silence removal ("Find Fluff"), eye contact, Magic Clips of 30 to 90 s. VEED: clean audio, filler and silence removal ("Magic Cut"), subtitles in 125 languages. The shared pattern is the one built here: a fixed menu of operations, each with a renderer, chosen from the transcript. Quality bar for viewers: legible captions, no dead air, clean audio, graphics that explain rather than decorate. Eye contact correction is disputed in an independent test (one source), so it is not in the pack.

**Not verified:** the numbers of S1, S2, S10 to S17 come from search summaries, not the pages. YouTube's chapter rules (first at 0:00, at least three, each at least 10 s) are from general knowledge, flagged in `skills/chapters.json`; check before shipping. No claim here is measured on our own viewers.

## 3. The skill pack

One JSON file per skill in `backend/lambdas/engine/edit_director/skills/`, loaded and validated by `skills.py` (a test checks every file). Fields: `applies_when`, `preconditions`, `params` (typical), `hard_limits` (what code enforces), `rule_of_thumb` (`rule` and `why`), `renderer` (`status`: `built`, `in_branch`, `planned`; `where`), `failure_checklist`, `director_ops`, `sources`.

| Skill | Renderer today | Key limits (code) |
|---|---|---|
| `hook` | planned (title overlay, r326-finish) | text is the person's own sentence; no greeting overlay; no cold open unless asked |
| `pacing` | in branch r326-cut | pause 0.6 s or more shortened to 0.4 s, never inside a word, keep the beat after a question or exclamation, at most 15 % removed, safe fillers only |
| `captions` | **built** (recording_plan + recording_render) | 2 lines, cue 0.8 to 6 s, 7 words on 9:16 |
| `titles_lower_thirds` | in branch r326-finish | title 3.5 s; a lower third only with a given name; never invented |
| `chapters` | planned | 40 s or more, 3 or more chapters, each 10 s or more, first at 0:00 |
| `cutaway_picture` | planned (overlay layer, slice 3) | 2 to 6 s |
| `cutaway_sketchboard` | planned (board exists, overlay does not) | 4 to 8 s |
| `callout_chart_timeline` | planned | 3 to 7 s, values only from the speech |
| `music_bed` | planned (slice 2) | -22 dB under the voice, duck 8 dB keyed on the recording, no swell |
| `sound_cleanup` | loudness **built**; denoise planned | -14 LUFS, true peak -1.5 dB |
| `colour` | in branch r326-finish | conservative correction, no creative grade |
| `reframe` | in branch r326-cut (centre crop); punch-in not built | never crop a face; the director does not emit punch-ins by default |
| `end_card` | **built** (closing card; CTA text planned) | 5 s appended after the last word, 10 s video minimum |

All three cutaway skills share: never before 5 s, none in the last 6 s, start-to-start at least 20 s, at most 2 a minute and 12 a video (R317's board limits), at most 30 % of the video, never over a protected moment, the original voice always plays.

## 4. The EDL

`direct(words, wish, source_info, available_renderers, *, ask=None, screen=None) -> EDL`, schema `vmk.edl.v1`:

```
{ schema, wish: {class: open|specific|as_is, why, typed},
  source: {duration, language, w, h},
  spine: [{src_start, src_end, out_start, out_end}],      # the cuts; every other time is OUTPUT time
  duration_out, duration_total,                            # total includes the appended end card
  ops: [{id, op, skill, renderer, status: ready|planned, t0, t1, visible, audible, reason, params, usd_p90}],
  skipped: [{skill, why}],  pass_through, pass_through_reason,
  counts: {ops, visible, visible_ready, visible_planned, audible, cutaways},
  cutaways: {source: model|deterministic|fallback|none, why, dropped, model: {calls, est_usd}},
  guard_added: [...], usd_p90 }
```

Operations: `pause_tighten`, `filler_cut`, `captions`, `title_overlay`, `lower_third`, `chapter_markers`, `chapter_title`, `cutaway` (`kind` picture, board, chart, timeline; always `keep_original_audio` and `return_to_speaker`), `colour_correct`, `loudness_normalize`, `denoise`, `music_bed`, `end_card`, and the asked-for `dub` and `highlights` (planned). Every op has a `reason`. An op is `ready` only if its renderer name is in `available_renderers`; otherwise it stays in the list as `planned`, so the plan says what the video will become and the quote says what it is today. `hook.to_layers` maps ready ops to the layer shape of `docs/RECORDING_LED_EDIT_ANALYSIS_2026-12-01.md` 4b.

Worked example on the invented bread clip (64 s, the owner's wish typed as above), with every renderer offered (T): 13 operations, 9 visible: leading silence and one pause cut (0.86 s and 0.27 s), colour correction, loudness, denoise, music bed, title "Hoy quiero explicar, de forma sencilla, por qué sube la masa del pan", captions, chapter markers (Intro, 10.6 s, 34.2 s, 45.9 s), a hand-drawn board at 10.9 s for "harina, agua, sal y levadura" (5.5 s), a picture at 37.5 s, two chapter titles, an end card. With only today's renderers: captions and end card are ready, six visible operations are planned.

## 5. The director

**Wish classes (`classify`).** `open`: `polish: "open"`, or `illustrate: true` with nothing else asked, or nothing named. `specific`: any explicit ask (captions, dub, trim, music true), or `polish: "only"`. `as_is`: `polish: "as_is"`. A refusal (`music: false`, `captions: false`) is a constraint in every class. `voice: own` is always honoured: the director never narrates or dubs by itself. The request check should add `polish` (and optional `title`, `speaker_name`) to the typed intent; until then "make it professional" arrives as `illustrate: true` alone, which is treated as open.

**The no-op guard.** An open wish gets the baseline bundle: captions in the spoken language, pause tightening, a title in the person's own words (or a lower third when a name is given), chapters when the topic changes allow, colour correction, loudness, light cleanup, a music bed (unless refused), an end card; plus cutaways. If fewer than 3 visible operations remain (2 with no speech and no title), the guard adds colour correction and the end card, which need no speech. Properties proved (T): 200 random clips (truncated, speechless, garbage) and 7 open wishes, with random renderer sets, always give at least 3 visible operations (2 without speech) and never `pass_through`; every cutaway limit holds; no cut lands inside a word.

**Cutaway selection.** Deterministic signals from the words (Spanish and English markers, others give none): concept ("es un", "llamado", "gracias al"), list (3 or more short items), number, process (sequence words), comparison. A list, process or comparison suggests a sketchboard, a single number or a concept a picture, a number with a comparison a chart. Limits are enforced by one function, `cutaways.pick`, that both the deterministic and the model choice go through. Protected (face) moments: a greeting or first line, the last sentence, a question or exclamation plus a breath, any pause of 1 s or more with 0.5 s around it, and `reaction_moments` a later vision step may supply.

**The one model call.** `cutaways.choose`: one call, structured JSON, Sonnet at low effort. The system prompt is 10 lines of fixed text; the cutaway skills go in the user message as data (`skills.for_model`). The model returns per cutaway a sentence number, a kind, a subject, an optional length, and optionally chapter titles. It never sets a time: the start is when the key word is said, the length is clamped to the kind's range, and every limit applies afterwards. Unknown sentence or kind, a repeat, a greeting, a banned zone, a protected moment, a too-close pair: dropped in code (T). Failure, malformed JSON, nothing usable, or an estimated cost over the ceiling (USD 0.05, estimated from the size before the call) gives the deterministic choice (T). When the limits drop some of the model's picks, the next deterministic candidates fill the free slots (found in the live run, see below). Subjects pass an injected word screen (`screen`); a flagged subject is replaced by the spoken sentence. The owner's rule "no new planner or writer prompt rules" is respected: this is a separate director with its own skill files and a typed call; the prompt is a thin wrapper around the skill data.

**Live proof (L, one call).** Invented bread clip, Sonnet 5.5, low effort: 2,692 tokens in, 197 out, **USD 0.007354** (estimate before the call: 0.0176, so the ceiling is conservative). The model chose sentence 3 as a board ("harina, agua, sal, levadura; levadura come azúcares", 5.5 s) and sentence 6 as a picture ("red elástica de gluten atrapando burbujas de gas"), and wrote four good Spanish chapter titles ("Introducción a la masa", "Levadura, gas y gluten", "Reposo y fermentación", "Horno y corteza"). Code dropped the second pick because it started 16 s after the first (limit 20 s): this showed the need for the top-up, now built; the answer is saved as `tests/fixtures/edit_director/model_answer_bread_es.json` and replayed in a test. An earlier attempt on the default AWS profile was refused (`AccessDeniedException`, no cost) and exercised the fallback path: the video would have got the deterministic cutaways.

## 6. Quote and charge rule (proposal; `edit_director/pricing.py`, tested)

1. **Nothing visible delivered, nothing charged.** If the EDL has no visible operation a renderer can make today (`counts.visible_ready == 0`), or the wish was `as_is`, the charge is 0 and the app says one plain line ("Nothing visible could be added to your recording, so you are not charged."; for as_is: "Your recording is already as you asked; nothing was changed."). T: with no renderer offered, the quote is 0 with the planned operations listed.
2. **Base unchanged:** one credit per started minute of the finished video (`quote_api.price_of`). The polish bundle needs no new model or render call beyond the recording render (R: slice 1 cost about USD 0.02 to 0.05 a minute, E), so it stays inside the base.
3. **Supplement for cutaways and the director call**, sized before Create from the length alone so the price shown is the price charged: `ceil(margin 2.0 x (max cutaways for the length x worst P90 cost per cutaway + director call P90) / 0.236)`. With the P90 estimates (picture 0.02, board 0.06, chart 0.03, call 0.03, E, to be replaced by measured values) this gives a supplement of 1 credit for 30 s, 2 for 1 min, 2 for 1 min 27 s, 3 for 2 min, 4 for 3 min, 6 for 5 min, 7 for 8 and 12 min (T, the count of cutaways is capped at 12 a video); the 87 s owner clip is 2 base + 2 supplement = 4 credits. A 1-minute video costs 3 credits (base 1 + 2): the fixed director call weighs most on short videos. It follows R321: at least 2x real cost; the per-kind P90 figures already include one repair round (R317). It applies only when a cutaway renderer is ready. **Refund in full when the finished video holds no cutaway** (none chosen or all failed): `quote(..., delivered_cutaways=0)`.
4. **Plain lines.** When any visible operation is planned, the answer carries `done` and `not_available` lists so the app can say what was and was not done (new i18n keys `edit.added`, `edit.not_available_yet`, `edit.nothing_added_free`, `edit.as_is_free`, en and es).

Where it lives. (a) `quote_api.edit_route` (R: `quote_api.py:194`) already shares one function with Create; it should call `edit_director.pricing.supplement_credits(length, ready_renderers)` and show the supplement as its own line, so the quote and Create agree. (b) `sf_launcher.settle_edit_route` (R: `sf_launcher.py:335`) decides the route at Create; it must stop folding `illustrate`, `music` and `trim` into the `whole_only` note when the renderers exist, and must run `direct` (words are not known at Create, so the Create-time check uses the wish only: an open wish always has the baseline bundle, so the pass-through case cannot occur once any baseline renderer is ready). (c) The plan step, after the words are known: if `counts.visible_ready == 0` (everything failed or refused) the video completes with the note and the existing refund path (`mark_failed_handler`, `video_retry`) returns the credits; if no cutaway was delivered it refunds only the supplement. Credits stay one per started minute; the supplement is the only new credit line.

## 7. What is built and what is only designed

| Piece | State |
|---|---|
| Research, skill pack (13 files), source table | built |
| `speech.py` signals, protected moments, chapter anchors | built, tested (Spanish and English) |
| `director.direct`: classes, polish bundle, pacing cuts and spine mapping, title, chapters, colour, sound, music, end card, guard, validation | built, tested |
| `cutaways.py`: deterministic chooser, the one model call, validation and clamping, fallback, budget, top-up | built, tested; one live call |
| `pricing.py` quote, supplement, refund rule | built as a pure function, tested, **not called** |
| `hook.py` off-by-default hook point (`EDIT_DIRECTOR=1`) | built, tested, **not imported** (a test proves no live file imports the package) |
| Renderers: overlay layer over the recording (pictures, boards, charts, titles), colour, pause cut, music bed duck, denoise, CTA text | **not built here** (see section 8) |
| i18n lines, request-check change (`polish`), app text | designed |

The hook point to switch on after merging: in `engine/handlers/plan_handler._recording_result`, after `rp.build(...)`, call `edit_director.hook.apply(plan, rec["words"], edit, rec["source"], renderers, ask=ask, screen=safety.screen)` and store `plan["edl"]` on the row. It returns the plan unchanged unless `EDIT_DIRECTOR=1`.

## 8. Build order (what each skill needs)

1. **Merge r326-cut and r326-finish.** They bring pause cut and spine (pacing), centre crop (reframe), colour grading, title and lower-third overlays. Then map their renderer names to the director's: `pause_cut`, `colour`, `title_overlay`, `lower_third`, `reframe`. With those, the owner's wish becomes visibly different without any new render work: cuts, colour, title, captions, end card.
2. **Request check and Create.** Add `polish` to the typed edit (`common/edit_intent`, `common/intake`), stop `whole_only` for wishes whose renderers exist, price per section 6. Hide Edit for these videos until the editor learns layers (R: analysis section 4c).
3. **Overlay layer over the recording** (`engine/recording_overlays.py`, slice 3, size L): a transparent strip or scene frame laid on the recording chunk with ffmpeg `overlay` as the caption strip already is; scene types `image`, `whiteboard`, `chart`, `timeline` render as normal chunks. Order: picture cutaway first (cheapest, stock and library exist), then chart and timeline, then board (most costly, existing R317 board step with its fallback to a picture).
4. **Music bed with duck keyed on the recording** (slice 2, size M): `mix_audio` with the music duck driven by the recording track; no swell under speech; track choice per `docs/MUSIC.md`.
5. **Denoise** (ffmpeg `afftdn` or a model; conservative) and **CTA text on the closing card** (size S).
6. Later: face-aware crop and punch-ins (reframe), vision-based `reaction_moments`, chapter markers copied into the description and share text.

## 9. Open owner decisions

1. **Is a music bed part of the baseline?** The owner asked for the original audio to remain; a bed at -22 dB under the voice keeps it, but it is the most subjective item. The code includes it for open wishes unless `music: false`.
2. **Supplement price.** The proposal shows 2 base + 2 supplement credits for the owner's 87 s clip (E, P90 figures are estimates until measured). Alternatives: fold the supplement into the base (revenue per minute drops below the R321 floor when cutaways run), or charge per delivered cutaway (not quotable before Create).
3. **Request check: add `polish`** and teach it "keep it exactly as it is" and "only subtitles". Until then those arrive as `{}` or explicit fields.
4. **Cold open** (replay the best line first) is excluded because it repeats original audio. Allow it when asked?
5. **Chapter markers** appear on screen and in the description only if the description text is written by the app; confirm that the share text may carry timestamps.
6. **Language coverage.** Signals and filler lists exist for Spanish and English only; other languages get the baseline plus the model's choice. Acceptable?
7. **Eye contact correction** is not included (one independent test saw no visible effect, S14); revisit with real footage.

## 10. Evidence, spend, not verified

* Tests: `scripts/record_test_run.py --by r328-director --label r328-edit-director --cwd backend -- pytest tests/test_edit_director_r328.py`; evidence files in `test-evidence/`. A manual record covers the live call.
* **Spend: USD 0.0074** (one call, 2,692 in, 197 out) against the USD 0.30 cap. No deploy, no video, no render.
* Not verified: no renderer ran (the overlays, colour, cut and music do not exist on this branch); the P90 costs per cutaway kind are estimates from R317; the quality of the chosen cutaways was judged on one invented clip, not by a person watching a render; web numbers marked snippet are unchecked; the research is general practice, not our viewers' data.


## 11. R333, what is wired (branch `r333-wire-director`, 1 Dec 2026; owner decisions recorded as R332)

**On or off.** Plans knobs `edit_director` (default **true**, the kill switch: `plans_admin.py config set edit_director false`, no deploy) and `edit_director_cutaways` (default true; false = no picture is made or priced, the rest stays). Off gives exactly the earlier route (the `whole_only` note, no director, no supplement). The launcher and the quote hand the knobs to `edit_intent.resolve` (`options.director`, `director_cutaways`); the route state carries a small cleaned `director` block `{on, cutaways, wish{illustrate,music,cold_open}, supplement?}`.

**Who gets the director.** One recording, no typed cut (`trim` keeps the earlier cut path), no dub, no narrator, and the request asks for pictures over it (`illustrate: true`: the typed form of "make it world class..."), music, or the cold open. A request that only says "keep my recording" is untouched. `settle_edit_route` / `resolve` no longer fold illustrate and music into `whole_only` when the director makes the video; they still do for a narrator and for several recordings.

**Where it runs.** `plan_handler._recording_result`: `_director_decide` runs the director BEFORE the plan is built (it needs only the words and the wish) and its spine (pause and filler cuts, cold open) is handed to `recording_plan.build_many(directed_spine=...)`, so the cues, the audio cut and the video chunks all follow it; `_director_apply` runs AFTER the plan is built and checked and maps the ready operations onto layers. Any exception falls back to the plan without the director.

**Operation to renderer.** `captions` (recording_plan cues); `pause_tighten`, `filler_cut`, `cold_open` (the spine; a cold open repeats one sentence, so `words_in_output(repeats=True)` captions it in both places); `title_overlay`, `lower_third` (r326-finish overlays; the person's own overlays win); `colour_correct` (r326-finish auto grade, which is on for every recording anyway; it is NOT listed as done because on footage that measures well it changes nothing); `loudness_normalize` (built); `chapter_markers` (the plan's `layers.chapters` become the timeline's `chapters`, and `finalize_handler._chapters_text` already writes the YouTube list "0:00 Intro" into the description and share text: needs 40 s or more, 3 or more chapters, each 10 s or more); `music_bed` (new, below); `cutaway` of kind picture (new, below). Planned and never claimed: `denoise`, `end_card` (the only closing card that exists is the watermark card of the free plan), `chapter_title` (on-screen chapter cards), board and chart cutaways.

**Music bed.** One calm track (energy 2 or less, else 3) of the existing music library catalogue (`engine/library.py`, S3 `music/catalog.json`), chosen by the video id; no catalogue means no music is made or claimed. `recording_render.mix_music`: the voice is levelled first as before (-14 LUFS, one constant gain), the bed is levelled to `voice LUFS + level + duck` (-28 LUFS), faded in and out, ducked by a sidechain compressor keyed on the voice (ratio 2, threshold 0.03, 20 ms attack, 450 ms release), added under the voice, peaks limited. Measured on the invented clip (64 s, invented chord as stand-in for a library track): voice alone -13.5 LUFS, with the bed -13.1 LUFS; in the unit proof the bed is 17 to 26 dB under the voice while it speaks and more than 3 dB louder in the pauses. A bed that cannot be loaded or mixed leaves the voice-only audio (never a failed video). Off when the person says no music (`music: false`) and for a video under 8 s.

**Cutaways (pictures).** Subject from the director (one model call, ceiling USD 0.05, deterministic fallback), picture from the story engine's own stock path (`stock.scout_reviewed`: Openverse and Unsplash candidates, vision-reviewed, fails closed), stored under the video's assets as `cutaway_N_<hash>.jpg`, credit line in the description (`tl["ledger"]`), cost on the row (`c_stock`). Rendering: `recording_finish.Finish.cutaways` lays the picture full frame (cover crop) over the chunk with a 0.25 s alpha fade, under the title text and the captions; the person's own sound is a separate track and is not touched. Only pictures: a board or chart cutaway stays planned (no standalone board clip renderer exists). A picture that cannot be found is dropped; the chunk hash includes the picture's key.

**Charging.** Base unchanged (1 credit per started minute). The supplement is `edit_director.pricing.supplement_credits` (30 s = 1, 1 min = 2, 87 s = 2, 2 min = 3, 3 min = 4, 5 min = 6, 8 min or longer = 7), counted only while the knob allows cutaways, shown in the quote as its own line (`credits_lines` key `edit_scenes`, and `edit_extra_scenes {credits, base_credits, refund_if_none}`), part of the fingerprint and of the price token, charged by the same function as Create (`price_of(extra_credits=...)`, `price_for_create`, `ledger_movement`), kept on the row as `edit_supplement`. The quote prices with the worst cost over all cutaway kinds (the owner's table); only pictures are made, so the real cost is lower. After the plan: no picture made = `common/edit_refund.return_supplement` (once, through the partial-return record of `dropped_parts`, so a later failure returns only the rest); nothing visible added (no cuts, no subtitles, no title, no picture, no cold open) = `edit_refund.return_all` (`wallet.refund_video`) and the video still completes with the plain line. Colour and sound do not count as visible.

**The line for the person.** Row: `rec_note: "directed"`, `edit_done`, `edit_missing` (only what the person asked for and did not get), `edit_free`, `edit_scenes_refunded`; `common/edit_note.py` composes "Added: ... Not available yet: ... The extra credits were returned." in en and es (`rec.edit.*` keys), shown through `making.note_view`.

**Cold open.** Typed `edit.cold_open` (true / false / null) in the request check's shape and `edit_intent.clean`; the Create form's switch sends `cold_open: true` (only when on) and `validate_options` and `edit_route` read it as the typed value. Off unless true. The director picks the sentence of 3 to 9 s (not the first, no question) with the most signals, puts it first, then the video from the start; it is made only when the finished video stays inside the started minutes quoted (otherwise a skipped line). Toggle "Start with the best moment" on web, Android and iOS (en, es).

**Tests.** `tests/test_edit_director_wire_r333.py` (knobs, typed field, route, quote line and table, plan builder with cuts and cold open, layers, refunds, share text, music loudness and duck, cutaway render, the Plan step end to end on moto with fakes), `tests/test_edit_refund_r333.py` (moto wallet), the R328 test that nothing imports the director now asserts that only the Plan step does. The request-check prompt-size guard in `test_recording_create_r314.py` was widened (1450 to 1600, 560 to 620, 5900 to 6000) for the one new typed field.

**Only a live check can prove:** the library catalogue exists on the stack and its tracks suit a voice bed; that stock pictures chosen from the spoken subject are good (S4: generic B-roll does not help); the director's one real call; the cost per picture (reviewer) against the P90 in `cutaways.USD_P90`; that the Create form's switch and the quote line show up on devices; that `engine` with `edit_director/skills/*.json` is inside the API Lambdas' package (the quote imports `pricing`); the share text of a real finished video.

**Left (not built):** board and chart cutaways, denoise, on-screen chapter cards, end card text, multi-recording and typed-cut combinations with the director, `Edit` (the editor does not know the new layers; Edit stays as before for these videos: check), Android server-draft restore of the toggle.

## 12. R339, fixes from the first live run (branch `r339-director-fixes`, 1 Dec 2026)

Live video 137b8524 (QA, 59.5 s, 4 credits) found five things; what changed:

1. **Refund.** The `v2_plan` role had no wallet right (AccessDenied on `UpdateItem`). It now has exactly `dynamodb:GetItem, Query, PutItem, UpdateItem` on the wallet table (the same four as the plans API's `rw_wallet`; transaction items need Put and Update; no Delete, no Batch, no other table), and `ssm:GetParameter` on the two stock keys it reads (`unsplash_access_key`, `openverse_api_key`). `common/edit_refund.py` now claims the return on the row, calls the wallet, and writes `parts_returned_*` / `edit_scenes_refunded` only when the wallet gave the credits back; a failed wallet releases the claim (a retry can pay), logs `EDIT_REFUND_FAILED` at ERROR and sets `edit_refund_failed` on the row for the nightly check. A failed whole-charge return takes the `refunded` mark off again. The plan note says "returned" only when it was, and never "not charged" after a failed return.
2. **Cutaways.** The choice (deterministic and model) offers and accepts only kinds whose renderer is ready (today: picture). A board or chart opportunity is made as a picture from the sentence. With no cutaway renderer at all the cutaways stay "planned" and the note says "not available yet". The supplement table of the owner (R332) is unchanged: it is still sized for the worst kind; pictures cost less. Open owner question: size it for pictures only?
3. **Chapter cards** were marked ready but never mapped to a layer. They are now overlay layers (kind title); a card the overlay rules drop is marked planned.
4. **Headline.** Cause: the director writes up to 72 characters, the overlay cap was 60 (ellipsis), and a vertical card holds fewer than 72 in two lines. The title cap is 72, the card never cuts with an ellipsis, and the headline is cut to what the card at this frame shows, at a word end, without a dangling little word (`recording_finish.title_fit`, `wire.title_for`).
5. **Music bed.** Checked: the existing test already proves the bed is 18 to 25 dB under the voice while it speaks and louder in pauses; the 0.4 dB gain over the voice alone is inside its 0.7 dB bound. No change.

Deterministic IAM guard: `tests/test_r339_director_fixes.py` walks the director, wiring and refund code (AST) for AWS calls and checks every needed action is in the synthesized `v2_plan` policy; a new call not in its table fails the test.

## 13. R346, the request check prices in-process: grants, settings, the split layout's charge (branch `r346-brief-grants`)

The brief Lambda (`video_brief`) calls `quote_api.handler` for `credits_for` (R340). Live it lacked: `dynamodb:Query` on the wallet (QUOTE_BALANCE_FAILED), `DELETION_KEY_SECRET` and the read right of that secret (price token null), and the upload/understand names `UNDERSTAND_STEP` / `DIGEST_FUNCTION` (without them `understand_media.enabled` is false and `edit_intent.resolve` answers route story, `cannot_hear`: that, not a misread clip, is why the credits said 1 credit story; the `clips=1 unread=1` log line counts attached videos, it is not a reading). Now: the format settings, the launcher's names, the plans settings and exactly GetItem on entitlements, GetItem and Query on the wallet, GetParameter on the plans parameter and GetSecretValue on the signing key (in the function's default policy: no new resource, the stack is at the limit). The brief asks `quote_api.handler(..., digest_estimate=False)`, so it needs no invoke right on the digest service. `tests/test_r346_brief_grants.py` walks the pricing code for AWS calls and env reads and checks them against the template.

Memo: the brief now overwrites the kept reading of the same words with its own reading (the credits are priced from it); answers that turn a reading with no recording into a recording edit drop its story defaults (trim, music, grade, cold open). A recording-led route returns no `look` and no look note.

Split layout: the boards are extra scenes. `quote_api.add_supplement` adds `split: {supplement}` (87 s: 2 + 2 = 4, 1 min 3, 3 min 7; 0 when the layout cannot be made: no 16:9 on offer, a vertical or square wish, under 6 s), quoted as `edit_extra_scenes`, charged at Create with the row's `edit_supplement`, and returned in full by `plan_handler._split_refund` when the plan holds no board (once, retryable, the note says so only if the wallet paid). A split carries no pictures over the recording (`director_of`: cutaways off), so there is never a second supplement.
