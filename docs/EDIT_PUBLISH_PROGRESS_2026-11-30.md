# Edit publish: why it took 7 min 54 s, and progress while it runs (R276, 30 Nov 2026)

Branch `edit-publish-progress` (from `ccr-3c41ecff-680028`). NOT deployed. Spend: USD 0.00 (code reading, unit and moto tests, read-only Step Functions history of QA).

Owner, after editing a video on Android: "Publishing your video / Only the scenes you changed are re-made, so this is usually quick" and no way out. The way out was fixed on Android by the lead (`c25f801c`). This
document answers why the promise was false for that publish, what the publish cost, and what was built so every client shows honest progress.

## Part A. Findings

Source: the latest SUCCEEDED run of `edit_video_workflow_v2` on QA (state names, counts and timings only), the 16 runs before it for the same numbers, and the code.

### A1. When does an edit re-render only what changed, and when everything?

Render chunks are content-addressed (`engine/timeline.chunk_plan`, `engine/handlers/render_chunk_handler.py`). A chunk is looked up by `segments/<f|d>_<hash>.ts`; if the file is there the chunk function returns after one
`HEAD` (median 0.2 s) and renders nothing. The hash covers: renderer version, fps, size, theme, captions, language, draft flag, the fingerprint of each scene of the chunk (id, type, duration, props, word timings,
transition, `bg_t0`, translation), the scene BEFORE the chunk (the crossfade), whether it ends the video, the animated background, the cover (first chunk). It deliberately excludes the position in the video.

So:

| Edit | Chunks made again |
|---|---|
| words, picture, hold, pick of a scene | the chunk(s) of that scene and the next chunk (its crossfade lead) |
| reorder, delete, insert | the seams only (chunks around the moved scene) |
| title, description, chapters, music, sound effects, speaker names | none |
| theme, captions (subtitles) | every chunk (they are in every hash) |
| a scene changes length | later chunks keep their hash, EXCEPT when the plan has an animated background: `bg_t0 = start mod loop` moves for every later scene, so everything after the edit is made again |
| preview after final, final after previews | preview chunks are `d_` files and finals `f_` files: separate caches. A final finds the chunks of the earlier final (or of an earlier publish) |
| video older than 7 days | segments are "working" files: the bucket deletes them after 7 days. An old video renders every chunk again |

**The owner's publish** (4K, 307 s, 68 chunks, 8 scenes changed): `EditRenderChunk` ran 68 times because the Map goes over all chunks, but **43 returned from the cache (median 0.2 s, no render) and 25 really
rendered** (chunk numbers 2-5, 10-11, 14-15, 17-18, 30-39, 47-49, 56-57: eight scenes, each with its pieces and the lead piece of the next). That is correct by design, not a cache miss. "Rendered all 68
chunks" in the earlier summary counted state entries, not work. The 25 took 317 s because the slowest 4K piece took 314 s (median 72 s); the step is as slow as its slowest chunk.

**What was NOT by design:** the watermark ("Mark") pass redrew all 68 segments (A3).

Timeline of the run (474 s): prep 2.6, scene voices and pictures 4.7 (8 scenes), timeline 3.9, chunks 317.6, mark probe 9.5, mark plan 0.4, mark 67.8, finalize 68.1.

### A2. What it cost us, and what the customer is charged (R264)

From the `gbs` (GB-seconds) the steps report, at USD 0.0000166667 per GB-s:

| Step | GB-s | USD |
|---|---|---|
| 25 rendered chunks (4K, 10 GB) | 26,493 | 0.442 |
| mark probe, 68 segments | 711 | 0.012 |
| mark, 68 segments re-encoded | 6,702 | 0.112 |
| finalize (68 s, 10 GB) | 681 | 0.011 |
| audio mix (31 s, 10 GB) | 308 | 0.005 |
| 8 scene functions + timeline | 140 | 0.002 |
| speech and stock (about 0.002 a scene, `cost_r2` on QA rows) | | 0.016 |
| **Total** | | **about 0.60** |

If every chunk had been rendered: 68 x 1,060 GB-s = USD 1.20 for the chunks plus the same 0.15 for the rest, about **1.35**. Changed-only saved about 55 percent here.

Charge under R264 (`edit_pricing_on` is OFF today, so the customer pays **0** and we pay 0.60 per edit like this one). With the knob on: 8 changed scenes x 12 (2 x the 4K multiplier 6) = 96 reference units
(x10 ledger), cap 180 (60 percent of a new 5 minute 4K video) not reached, minimum 10: **96 units, 10 of today's credits**. The doc's own revenue scale (about USD 0.043 a unit) makes that about USD 4.1 of
revenue against USD 0.60 of cost.

Mismatches to flag:

1. **The price is per changed scene, the cost is per chunk made.** The R264 doc assumed a 4K scene is one 30 s chunk at USD 0.16 to 0.24. 4K chunks are 6 s pieces (`CHUNK_SECONDS_4K`) and a typical 9 s scene is 2 pieces
   plus 2 lead pieces: measured USD 0.055 a changed scene, not 0.19. The price is conservative (about 7x the cost here); the risk runs the other way for one long 4K scene (30 s = about 10 pieces, USD 0.18).
2. **`c_render` misses the watermark pass of an edit.** `finalize_handler` adds the probe, plan and mark GB-s only for `rev == 1`. For this edit USD 0.123 (21 percent) is not on the row. Not changed here (the R199
   cost cap reads `c_render`; a decision for the lead: add it for `rev > 1` finals, with the same once-per-result token).
3. The doc's "QA does not record the render cost of an edit separately": still true; `c_render` is one number for all revisions.

### A3. What is "Mark", and must it run again for unchanged chunks?

It is the watermark and the closing card, drawn per cached segment in parallel for long or 4K videos (`engine/segment_mark.py`, `handlers/mark_ops.py`): probe (decode each segment, measure the brightness under the mark,
9.5 s here) -> plan (one step: ink schedule, which segments show the mark) -> mark (re-encode each segment that shows it, cached by name) -> finalize concatenates by stream copy.

A segment's marked pixels are a pure function of its own picture, the mark, the ink colour at its time, and the fade envelope (fade-in at the start, outro fade at the end, or the moment windows). The cache name,
however, carried the **whole plan** (video duration, every ink flip, every segment's position): any change of the video's length, or one flip anywhere, renamed every marked segment. **Result: 68 of 68 re-encoded**
(`copied` 0, `cached` 0) although 43 had unchanged pictures. By design the mark must run again only for a segment whose picture changed, or whose envelope or ink changed.

**Fixed and tested** (`engine/segment_mark.segment_signature`): the name now carries what the ffmpeg expressions of THIS segment are built from. Where the envelope and the ink are constant over the segment, the name has
the constants only (not the segment's position, not the video's length). Where they are not (fade-in, outro, a moment window, a flip inside the segment) it carries the segment's start and exactly the numbers in play.
The position `k` is no longer in the file name. Expected for the owner's edit: the 25 segments with new pictures re-encode, the other 43 keep their file: saves about 43/68 of USD 0.112 = **USD 0.07 and about 40 s** (3 waves of 32 become 1) per edit like this. The probe (USD 0.012, 9.5 s) still runs on every segment: the ink schedule needs all samples; caching it by segment name is a possible next step.

Test (`tests/test_mark_segment_cache_r276.py`, 16 cases, no ffmpeg): for plans before and after an edit (changed lengths, moved flips, a new flip, `always` and `moments` marks, 6 seeds), **whenever two segments get
the same name, the envelope and the ink computed by the real expression functions are equal on every frame**; segments that really change get another name; removing the outro check makes 7 of the cases fail.
The existing end-to-end test that compares the per-segment mark with the single pass still passes.

## Part B. What was built

### Server (`backend/`, no new resource)

`GET /users/{user}/videos/{video}/plan` (the editor answer) carries `progress` while `edit_state` is `RENDERING`, else `null`:

```
"progress": {"phase": "preparing"|"narration"|"rendering"|"finishing",
             "scope": "changed_only"|"whole_video"|null, "changed_only": true|false|null,
             "scenes": 8|null,        scenes whose words or picture are being made
             "done": 10|null, "total": 25|null,    picture parts that REALLY have to be made (stored ones are not counted)
             "eta_s": 535|null,       seconds left, rounded to 5; null when unknown or late
             "late": false}           the run is past its own estimate: show "taking longer than usual", no number
```

* `changed_only` is the server's word and the only basis for the sentence "only the parts you changed are re-made": true when at most half of the render chunks had to be made again (`edit_progress.WHOLE_VIDEO_ABOVE`),
  false when more than half did (look change, many scenes, expired segments), null in the first seconds, before the timeline exists. The owner's publish would say `changed_only: true` with 25 of 68.
* Written by steps that already run, to two attributes of the existing video row (`edit_prog` map, `edit_rd` set of chunk numbers), each one conditional `UpdateItem` on `edit_state = RENDERING`, swallowed on failure
  (`engine/edit_progress.py`): apply (preparing) -> prep (narration, scene count) -> timeline (rendering: counts HEAD of every chunk's segment, 16 in parallel, expected 1 to 2 s for 68 (not measured on AWS); stores total, to-render count, scope,
  estimate) -> each rendered chunk (one write, a set that only grows; about 25 per edit, none for stored chunks) -> the mark plan step, or finalize when there is no mark pass (finishing) -> cleared when the edit
  ends, ready or failed. No per-segment writes in the mark pass.
* The estimate (`common/eta.edit_estimate`, reusing the R259 mark fit) is NOT the Create model: that one underestimated the owner's publish by 2x (it knows only 1080p-like chunk times). It is built from the 17 edit
  runs of QA: step time = the slowest chunk (draft 45 s, 1080p final 130 s, 4K final 315 s, times waves of 32), finalize (draft 13, 1080p 25, 4K 68), the Create fit for the mark pass, all widened by 25 percent. On the
  owner's publish it says 563 s left when the timeline appeared; 463 s were left. On the 12-chunk 1080p final: 220 s against 190 s. Only one 4K sample and two 1080p finals exist: **an estimate (E), not a fit**.
* IAM, two statements on existing roles: `s3:ListBucket` on `generation/v2/*` for the timeline function (HeadObject answers 403 instead of 404 without it), `dynamodb:UpdateItem` on the Videos table for the edit prep
  function. No resource, route or function added (`test_grace_cdk_r264`'s count of 494 in its full-flag configuration is the same before and after; that test already fails on the base branch: 494 > 490).

### Clients (strings EN and ES, plain words, no dashes, no questions, no dialogs)

Each client: title (Publishing your video / Making your preview), a bar (determinate with counts, indeterminate before), the phase ("Getting ready", "Making the new voice and pictures", "Making the video",
"Putting it all together"), "10 of 25 parts" while the pictures render, the time left ("About 9 min left." / "Less than a minute left." / "Taking longer than usual"), and a body that says the screen can be closed:

| State | Body (EN) |
|---|---|
| server says `changed_only` | Only the parts you changed are re-made. You can close this screen: your video keeps going and will be in Videos when it is ready. |
| server says whole video | Most of the video is re-made at full quality, so this takes a few minutes. You can close this screen: ... |
| unknown or older server | Your video is being made. You can close this screen: it keeps going and will be in Videos when it is ready. |
| preview | Your preview is a quick, lower-quality draft. You can close this screen: it keeps going. |

* **Android**: `core/Editor.kt` (`EditProgress`, `EditorSnapshot.progress`), `core/EditProgressText.kt` (all words, pure), `ui/EditorViewModel.kt` (progress kept from every poll, a poll without it keeps the last), `ui/EditorScreen.kt`
  (`RenderingView`: bar, phase/count/left in a polite live region). Close and back already worked (`c25f801c`). `editor_rendering_body` removed.
* **iPhone**: `VideoMKCore/Editor.swift` (`EditProgress`, `EditProgressText`, `EditorSnapshot.progress`), `EditorModel.swift`, `EditorView.swift` (`RenderingView`, keeps its Close button). The key
  `editor.only_the_scenes_you_changed` (the false sentence) is deleted.
* **Web**: `lib/editor.ts` (`EditProgress`, `progressView`), `components/Editor.tsx` (`RenderingOverlay`), `styles/app.css`, `i18n/app-player.*.json`. The tooltip of Preview said "Only scenes you changed are re-made" about the
  full-quality publish: removed in both languages. The web editor never blocked leaving the page; the text now says it can be left.

### Tests and results

| Suite | Result |
|---|---|
| `tests/test_mark_segment_cache_r276.py` | 16 passed |
| `tests/test_edit_progress_r276.py` (view, scope, late, estimate against the measured runs, moto writes, failed edit) | 22 passed |
| `tests/test_engine_e2e.py -k "tells_the_editor or failed_edit or editing_one_narration"` (real handlers, moto, ffmpeg: phases, counts, cleanup) | 3 passed |
| 14 related files (long render finalize, four k, scene posters, eta, grace, edit pricing, cdk, ...) | 353 passed, 1 failed: `test_watermark_decoupled::..._no_longer_hear_about_the_end_card`, which also fails on the base branch |
| Android `:app:compileDebugKotlin` + `EditProgressTest` (6), Editor tests (20), `LocalizationTest` (11) | passed |
| iOS `swift test` Editor, Localization, `EditProgressTests` (23) and `xcodebuild build` of the app (simulator, no signing) | passed |
| Web `vitest` editor, i18n, catalog (49) and `tsc --noEmit` | passed |

## What is NOT verified

* Nothing was deployed. The progress writes, the HEAD counting and the two IAM statements ran only against moto and `cdk synth`; the real `edit_video_workflow_v2` was not run (spend 0). First thing to look at after a deploy:
  one edit on QA, poll the editor answer every 4 s, and check `done` moves, `eta_s` is not null while rendering, and `late` stays false on a normal run.
* The time estimate is hand-fitted on 17 QA runs (one 4K). It will be wrong for videos with many cartoon or whiteboard chunks, or with more than 32 chunks (waves are modelled, not measured for edits).
* The mark-key change was proven by the property test and the single-pass equivalence test, not by watching a real edited 4K video. Cache hits are expected on the next edit of an old video only after the first one
  writes the new names (the first edit after deploy re-encodes everything once).
* No screenshots of the new screens (no UI test was run on Android or iPhone; web has no browser test). The text is covered by unit tests in English and Spanish.
* `progress` is shown by the editor screen. The lead's `watchEdit` (Android list refresh after the screen is closed) does not show it; neither do the Videos cards.

## Recommendation on the "all chunks" question

1. **Keep content-addressed, changed-only rendering.** It is correct and 55 percent cheaper than whole-video here (USD 0.60 against about 1.35 for the 5 minute 4K video). The false part was the promise and the
   missing progress, now fixed. The text promises "only the parts you changed" only when the server measured it.
2. **Deploy the mark-key fix** (about USD 0.07 and 40 s per edit of a 4K watermarked video; 1080p proportionally less). It is the only place unchanged work was redone.
3. Decide on `c_render` for edits: add the probe, plan and mark GB-s for `rev > 1` finals (USD 0.12 per edit like this one is invisible today).
4. Before switching `edit_pricing_on`: price by chunks that will be rendered (the quote can ask the same HEAD count the timeline step now does) or accept per-scene pricing as conservative. Today a changed scene
   costs us USD 0.055 (4K); the rate is about 7x that.
5. Animated backgrounds: a change of length re-renders everything after it. If that turns out common, store `bg_t0` per scene in the plan instead of deriving it from the start time (a change to the cache key; not done).
6. Fit `EDIT_KNOBS` in `common/eta.py` with `scripts/eta_calibration.py` once there are 30+ edit runs; the progress answer already says `late` instead of showing a stale number.
7. The 4K critical path is the slowest piece (314 s against a 72 s median). Splitting very long 4K scenes finer, or retrying a piece that runs past about 2x the median in parallel, would cut the step to about 150 s;
   not built (cost and risk to the proven render path).
