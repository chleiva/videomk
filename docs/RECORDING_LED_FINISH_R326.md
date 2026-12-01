# Recording-led videos, finish: colour (R326 b) and overlay text (R326 c), 1 Dec 2026

**Status: BUILT AND TESTED LOCALLY, NOT DEPLOYED, NOT RUN LIVE.** Branch `r326-finish` from `origin/main` `133f91e4`. No paid call, no AWS write, no deploy. Spend **USD 0.00**.
Code: `backend/lambdas/engine/recording_finish.py` (grade, overlays, ffmpeg pieces), `backend/lambdas/common/edit_finish.py` (typed cleaner). Tests: `backend/tests/test_recording_finish_r326.py` (49).
Proof: `backend/scripts/finish_proof_r326.py` (stats, stills, SPS/PPS, stitch, loudness, timing), recorded as a manual evidence entry.

## 1. What the request can say (typed, nothing else)

The request check's `edit` object gets two optional fields; `edit_intent.clean` keeps them through `edit_finish.clean_into`. A key is absent when nothing was said, so an intent without them is unchanged.

| Field | Values | Rules |
|---|---|---|
| `edit.grade` | `auto` (default), `none`, `warm`, `cool`, `punchy`, `faded` | `auto` and anything unknown are dropped (= auto). `none` switches measuring and every nudge off. |
| `edit.overlays` | up to 6 of `{kind: lower_third\|title\|callout, text, start_s, end_s}` | text: NFC, control, zero-width, bidi-override and private-use characters out (the Persian half space stays), one line, at most 60 / 60 / 40 characters, cut at a word with an ellipsis. Time: start needed; end missing or before the start gives 4 s; a span is cut to 1..12 s. Two of the same kind never overlap (the later one starts when the earlier ends, or is dropped). Sorted by time. |

The schema text in `common/intake.py` grew by 440 characters (`_EDIT_SHAPE`, `_EDIT_READ`): structure only, no rule. Two length guards of the R314 tests were raised to fit it (`test_recording_create_r314`: 320 to 480 and 1,000 to 1,300 characters, prompt 5,200 to 5,600; `test_wp8_media_intake`: 10,700 to 11,100).
The wish travels as the R314 route does: `resolve` puts it in `layers`, `state_of` / `route_of` carry it in `edit_route` (cleaned again on the way out), `plan_handler` copies it to `plan["layers"]` after the plan's own validation (`recording_plan.validate` allows only `captions` in `layers`; it is not touched), the timeline step reads it.
Nothing of it reaches a prompt or an ffmpeg expression: overlay text is only ever drawn to an image.

## 2. Colour (b)

**Where.** One filter chain on the picture after it is fitted to the frame (and after HDR tone-mapping, range and matrix conversion), before the colour tags are set and before captions: plain `lutyuv`, no colour conversion, so the SPS and the stitch are untouched and black and white points are kept by clipping to 16..235 / 16..240.

**Measure.** The timeline step asks ffmpeg for 6 frames of each source, spread over the parts the spine plays (`-ss` seeks, scaled to 320 px through the same range/matrix handling as the render, `signalstats`), and takes the median of each statistic. HDR sources are not measured (PQ/HLG code values mean nothing here). The result is stored in `tl["finish"]["grade"]` (params per source, stats for the log). Same samples give the same numbers, so chunk hashes are stable across re-renders.

**Decide** (`decide`, all in limited-range codes, constants at the top of the module):

| | Rule |
|---|---|
| Exposure | Left alone while mean luma is 84..150. Outside: a mid-tone curve exponent that moves the mean 55 % of the way to 112, clamped to 0.80..1.30. |
| Tint | Left alone while mean U and V are within 3.5 of 128, and when more than 18 away (that is a blue slide or a field, not a cast). Between: half the offset, at most 6 codes per plane. |
| Footage that measures well | Nothing is added: no `finish` in the timeline, chunk hash and segment bytes identical to before (tested). |
| Several clips of one video | `decide_group`: each is pulled 60 % of the way to the group's median exposure and tint, only when 8 codes (luma) or 2.5 (chroma) away, with narrower clamps (0.90..1.15, 5 codes). One source is decided alone. |
| `none` | no measuring, no filter. |
| Named looks | Fixed chains, applied after the correction: warm (U -4, V +5), cool (U +5, V -4), punchy (contrast 1.10, saturation 1.15), faded (black lift 0.07, white 0.88, saturation 0.80). |

**Photos and stills.** `grade_images(images, grade)` does the same measure, match and correction on Pillow images (same maths in full-range YCbCr). **Not wired**: the story-video route does not carry `edit.grade` (the route state exists only for the recording route) and no photo loader calls it yet. See section 6.

## 3. Overlays (c)

**Drawing.** `OverlayArt` draws each overlay once to a transparent RGBA image at the output size (Pillow, 2x supersampled), the same idea as the caption strip. A neutral dark panel (16,18,24 at 80 %), near-white text (contrast 12:1), and ONE accent colour from the video's theme (`get_theme(theme).accent`): the lower third's accent bar (lifted if under 3:1 on the panel), the title's rule, the callout's fill (text colour chosen by contrast, 4.5:1 minimum, tested on four accents).

| Kind | Look | Place (design units, short side 1080) |
|---|---|---|
| lower_third | panel with a 9 px accent bar, up to 2 lines | left margin (right margin for right-to-left text, bar on the right); bottom edge 28 above the caption box; clear of the platform button column |
| title | centred panel, up to 2 lines, short accent rule | centred, about 36 % of the height, between the top margin and the lower third's zone |
| callout | accent pill, one line, at most half the width | top right, under the shape's top margin, away from the corner mark on the left |

The caption box top is `caption.bottom - (2 lines * size * 1.32 + 2 * pad)`, the same formula the caption strip uses, so a lower third never moves when subtitles appear or go. Tests assert for the four shapes (16:9, 9:16, 1:1, 4:5), with worst-case 60-character text: inside the side margins and the top margin, above the caption box, title above lower third above callout, no pair overlaps, even sizes and positions.

**Animation.** Each image is an ffmpeg input (`-loop 1`) after the caption strip's input. `fade=alpha=1` in and out over 0.35 s and a slide of 22 design px (cubic ease) through the `overlay` y expression, gated by `enable='between(t,..)'`. A chunk window that cuts an overlay gets no fade or slide at the cut: an overlay spanning two chunks is full strength on both sides of the join (tested: same difference level at frames 299 and 0, no second animation). Overlays sit under the captions and under the closing fade.

**Scripts.** `font_for(text)` picks the first bold font that has a glyph for every character: Inter (Latin, Cyrillic, Greek), **Noto Sans Arabic Bold and Noto Sans Hebrew Bold (new, SIL OFL, in `engine/assets/fonts`, +275 KB)**, then host fonts (system folders, `VMK_OVERLAY_FONT_DIRS`). Direction by the first strong character (UAX 9); drawing through libraqm for shaping and bidi (Pillow's wheels ship it; checked 0.11.0, Pillow 13.0.0). Arabic is shaped (tested: joined forms narrower than isolated letters). Text no font can draw (CJK, Thai, Indic on a host without those fonts) is dropped at the timeline step with a log record (`finish.dropped`), never drawn as empty boxes. Right-to-left text without libraqm has no font and is dropped the same way.

## 4. Where it hooks in (small, marked `R326 hook`)

| File | Change |
|---|---|
| `common/edit_intent.py` | `clean` calls `edit_finish.clean_into`; `resolve`, `state_of`, `route_of` carry `grade` / `overlays` (3 places, 2 lines each) |
| `common/intake.py` | the two schema strings |
| `engine/handlers/plan_handler.py` | 2 lines: layers from the route, after `rp.validate` |
| `engine/handlers/timeline_handler.py` | one `try` block: `rf.attach(tl, plan, measure)`; any failure is logged and the video is made without (`RECORDING_GRADE=0` turns measuring off) |
| `engine/recording_render.py` | `video_graph(..., finish=)` (grade chain, overlay graph), `segment_command(..., finish=)` (extra inputs), `render_chunk` (`with chunk_finish(...)`), `chunk_plan` (a `finish` key in the hash only when there is one), `chunk_timeline` (a `finish` view only when there is one) + a 4-line helper |

All other logic is in the new modules. The 22 saved plans' golden hashes, the encoder-argument and mix-command byte tests and all 85 tests of the R314 render suite pass unchanged. The cutting agent's branch (`r326-cut`) edits `recording_plan.py` and `build_timeline`/`chunk_*` too: expect small textual conflicts in `chunk_plan` and `chunk_timeline` (the `fin_view` lines). If its spine has several entries of one source, the grade stays one constant per source (no flicker at a cut).

## 5. Evidence (all local, invented neutral content)

Measured with ffmpeg `signalstats` on the rendered segments (`finish_proof_r326.py`, 720x1280 chunks, 3 s):

| clip | before (Y mean, U, V) | after | decision |
|---|---|---|---|
| good | 115.5, 128.0, 127.0 | identical, byte for byte | none |
| dark | 50.7, 128.0, 127.0 | 67.1, 128.0, 127.0 | gamma 1.30 (clamp) |
| bright | 169.7, 128.0, 127.0 | 157.6, 128.0, 127.0 | gamma 0.80 (clamp) |
| cast | 116.5, 140.0, 118.0 | 116.5, 134.0, 123.0 | U -6, V +5 (clamp) |
| strong blue | 116.7, 162.2, 105.4 | identical | none (content, not cast) |
| dark + good in one video | gap 64.8 | gap 48.7 | gamma 1.15 and 0.90 |
| warm / cool | U 128, V 127 | U 124, V 132 / U 133, V 123 | |
| punchy / faded | spread 105, black 63 | spread 116 / black 72, spread 93 | |

Overlays and join, on the invented recording `rec_es_test.mp4` (1080x1920 into 720p 9:16, captions on, 6 s chunk): SPS equal and PPS equal to a Python-drawn segment; joined with it by the real join code: 240 of 240 frames, decodes clean; the audio file is **PCM-identical** with and without overlays (the audio step does not read them) at -13.61 LUFS both; the segment with overlays has the same encoder arguments (the R314 byte tests still pass). Stills (Latin, Spanish, Arabic, Hebrew; lower third, title, callout; start, mid and out animation) are in the evidence artifacts: `overlay_sheet.png`, `grade_sheet.png`.

**Cost and time.** Price: unchanged (part of the edit). Render: +0.5 s per 10 s chunk at 1080p locally (median 2.4 s to 2.9 s with grade, three overlays and captions; image decode and two `lutyuv` passes), no extra Lambda memory (the images are small PNGs, written to the function's /tmp and removed with the chunk). Timeline step: +about 1 s per source locally (6 short ffmpeg runs); over the signed link expect a few seconds (E). No model call, no AWS call.

## 6. Not built, and what only a live check can prove

Not built:
* **Story-video photos and clips.** `grade_images` and the matching maths exist and are tested, but nothing calls them: the story route carries no `edit.grade`, and its clips are decoded in the Python frame renderer. Wiring needs one hook where own photos are loaded and the route state for the story route. Not done to avoid touching the story pipeline.
* Overlays on a story video; per-overlay accent colour (the theme's accent is used); overlay animation styles beyond fade and slide.
* CJK, Thai and Indic overlay fonts are not bundled (CJK alone would add several MB). They work on a host that has the fonts (local runs, `VMK_OVERLAY_FONT_DIRS`); on Lambda they are dropped and logged.
* A note to the person when an overlay is dropped (the log and `tl["finish"]["dropped"]` only).
* Grade of HDR sources (looks only; `auto` skips them).

Only a live check can prove:
1. The Lambda's ffmpeg (johnvansickle 7.0.2, both architectures) runs `signalstats`, `metadata=file=-`, `lutyuv` with `pow/clip`, `fade=alpha`, `overlay` with `t` expressions and PNG inputs: I ran them on Homebrew ffmpeg 7.1.1. All are old core filters, so the risk is low, but untested there. `recording_selftest` (the render function's self check) does not cover them yet.
2. libraqm on the Lambda's Pillow (arm64/x86 wheel): shaping and right-to-left only work there if the wheel ships it. `has_raqm()` is false then and right-to-left overlays are dropped, not broken.
3. Measuring over the signed link / ranged S3 reads (6 seeks) for a long 4K HEVC source: time and timeout (25 s each, errors are swallowed and the video is made without correction).
4. How a real phone recording looks after `auto` (the thresholds are chosen conservatively from invented content; real footage may sit outside the dead zones more or less often than the tests suggest). Suggest one live look at 2 to 3 saved real recordings, deterministic render only (USD 0) once deployed.
5. That the request check's model reads "make it warmer", "add my name at 5 s" into these fields (the schema is added; the model reading is not exercised; no model call was made).

## 7. Open risks

* Grey-world on content: a scene with a real dominant colour that is under 18 codes off neutral (a wooden room) gets up to 3 codes of correction. Small by design; `grade: none` is the way out.
* The correction is one constant per source from 6 frames: a recording that changes light a lot (indoors to outdoors) is corrected for the median only.
* Chunk cache: changing `edit.grade` or an overlay re-renders only the chunks it touches (hash); the first render after deploy of a recording that measures out of range is a new hash anyway (a new look), by design.
* Merge: see section 4 (conflicts expected only in `chunk_plan`/`chunk_timeline` and `plan_handler`).
