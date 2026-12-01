# Recording-led videos, slice 4: cut the person's own recording (R326a, 1 Dec 2026)

**Status: BUILT AND TESTED LOCALLY, NOT DEPLOYED, NOT RUN LIVE.** Branch `r326-cut` from `origin/main` `133f91e4`. No paid call, no deploy, no AWS write. Spend **USD 0.00**.
Design: `docs/RECORDING_LED_EDIT_ANALYSIS_2026-12-01.md` (slice 4), `docs/RECORDING_LED_SLICE1_PLAN.md`, `docs/RECORDING_LED_SLICE1_RENDER.md`.
Code: `engine/recording_cut.py` (new, pure), `engine/recording_plan.py` (`build_many`), `engine/recording_render.py` (`framing_for`, one audio fix), `common/edit_intent.py`, `common/intake.py` (typed shape only), `understand_media.py`, `sf_launcher.py`, `engine/handlers/plan_handler.py`.
Tests: `backend/tests/test_recording_cut_r326.py` (21, pure), `test_recording_cut_render_r326.py` (10, local ffmpeg), the slice 1 suites kept green.

## 0. In ten lines

1. The typed edit object already had `trim`; it now also carries `trim.fillers` and `crop` (`fill` | `fit`). `clean` drops unknown keys and values; nothing of it reaches a planner or writer prompt. The request check's reading text grew by two clauses.
2. **Cut** (`trim.mode: clean`): dead air goes. A silence between two words of 0.9 s or more is cut inside itself and keeps 0.2 s on each side (a 2 s pause becomes 0.4 s); a lead of 0.3 s and a tail of 0.6 s are kept. Fillers (um, uh, eh ...) go only with `fillers: true`, only whole tokens from the word list, only for languages that have a list (en, es). A word is never cut. Cuts are on the 30 fps grid.
3. **Highlights** (`trim.mode: highlights`): sentences are scored by speech density, loudness (when the sound is given), sentence ending and length; chosen greedily to fit the target; played in the order said. No model call, no prompt rule.
4. **Several recordings**: up to five, joined in the order attached; each keeps its own words and its own spine pieces; one subtitle row over the joined video.
5. **Vertical crop**: `crop: fill` is a centred crop of a landscape recording into a 9:16 frame (allowed up to 2.0x enlargement); not asked, the rule of slice 1 stays (whole picture over a blurred, darkened copy).
6. The render needed nothing new for cuts: one spine entry is one render chunk, frame exact, the same encoder arguments, so the stream-copy stitch holds. SPS and PPS are equal in every piece (T).
7. Sound: the cut of the source along the spine with a 20 ms fade in and out of each piece. No click at a seam, in silence or inside a steady tone (T).
8. Captions follow the cuts through the one time map (`to_output` / `retime`): every word is where the word is in the output, within a frame (T). A cue never crosses a cut.
9. Price: Create counts the credits on `length_s` of the route: clean = the recordings' length (an upper bound), highlights = the target, never more than the sources. A cut is never priced above the source (T).
10. One real bug found and fixed on the way (section 6): the second recording of a joined video landed at the start of the sound.

## 1. The typed intent

```
trim:  null | {mode: "clean" | "highlights", target_s?: number, fillers?: true}
crop:  "fill" | "fit"   (key present only when set)
```
`resolve` (the one function the quote and Create share, `quote_api.edit_route`) turns it into the route:

| request | route |
|---|---|
| a recording, `trim` clean or none | recording; `length_s` = the source length |
| `trim` highlights, target from the form (fixed length), else `target_s`, else 40 % (20 to 60 s) | recording; `length_s` = the target, at most the sources |
| a fixed length shorter than the source and no highlights | story video, note "choose Auto" (as before; a clean cut cannot promise a length) |
| 2 to 5 whole recordings | recording; `source_ids` in the order attached |
| more than 5, one cut on the phone (not whole), together over 12 minutes, one under 3 s | story video and one line (the existing notes) |
| music, pictures over it, a narrator | recording kept; `whole_only` note (its text no longer says trimming) |

New note `nothing_cut` (en, es): a cut was asked and there was nothing to cut (no pauses, no words). `one_only` now means "more than five".
The route travels in `edit_route`: `source_id` (the first, as before), `source_ids` (only when several), `trim`, `crop`, `captions`, `note`.

## 2. The cut (`recording_cut.py`)

* **Dead air** (`removals`): between two spoken words with a gap of at least `LONG_GAP_S` 0.9 s: remove `[end of word + 0.2, start of next - 0.2]`. A cut under 0.3 s is not made. A kept piece under 1 s between two cuts is not made (the shorter cut beside it is dropped): fewer, longer render chunks. At most 120 cuts (the longest stay). A result under 3 s leaves the recording whole.
* **The sound** (optional, `energy_db` / `read_energy`): with loudness frames a span is cut only where the sound is quiet (90 % of its frames 22 dB under the loud end), and both ends move to the quietest frame beside them. Sound where the words say silence (laughter, music, a word the transcript missed) is left alone. Without frames the words alone decide.
* **Fillers** (`_filler_cuts`): a filler between two words is cut at its own edges with a 0.04 s guard; the silence around it is shortened as dead air when it is long enough.
* **Highlights** (`highlight_keeps`): sentences end at a mark or a 0.7 s silence; a sentence over 14 s is cut at its longest silence; short sentences join the next to 1.5 s at least. Score = 0.35 density (words per second against the recording's median) + 0.30 energy (0.5 and its weight shared out when there is no sound) + 0.20 length (best 4 to 9 s) + 0.15 sentence ending, minus half the share of fillers. The greedy choice keeps the total, joins included, at or under the target; a unit takes 0.15 s of the silence beside it, never past the middle of it. A recording under 25 s, no words, or a target that is all of it: kept whole (clean only).
* **Joined recordings** (`recording_plan._cut_parts`): the target is shared by length among the recordings that have best parts; one under 25 s is kept whole and its length comes off the target; no speech to score: the video opens with the share asked, because the quote counted on it.
* `spine_of`: pieces on the 30 fps grid, whole frames, never past the file, output times continuous. This is `plan["spine"]`; the plan also carries `cut` {mode, cuts, fillers, removed_s, pieces, source_s, seconds} for the log (`REC_CUT`).

## 3. Why the render needed nothing new

`build_timeline` already cuts the spine into scenes (one per entry, at most 10 s each, never across a cut) and every scene is one ffmpeg command that seeks the original, decodes frame exact and encodes with `media.segment_encoder_args`. A cut is a new scene that starts at another `src_start`; a second file is a scene with another `props.src`. So the stitch, the cover, the watermark and the closing card are untouched. The audio graph already placed several entries (20 ms fades, summed by `amix`, several files summed in `make_audio`).

Cost of many cuts: one chunk per cut and per ten seconds. `MIN_KEEP_S` and `MAX_CUTS` bound it (a 12-minute talk with 120 cuts is about 190 chunks, none of them new work per chunk).

## 4. Crop

`plan["framing"]` is `fill` or `fit` (from `crop`) or absent. `framing_for` decides per source, per frame size: absent = `placement` (slice 1's rule), `fit` = whole over a blurred copy, `fill` = centred crop (`picture_graph` already does scale-to-cover and centre crop) unless the enlargement would pass 2.0x, then `fit`. A 1080p landscape recording in a 1080x1920 frame is 1.78x: cropped. A 720p one is 2.67x: shown whole.
**Not built:** the face- or motion-aware offset. A per-chunk motion centroid is cheap but each chunk renders alone, so the window would jump at every chunk join (10 s); a face detector is a new dependency. Centred crop plus the blurred whole-picture alternative, as the brief allowed.

## 5. Price

The credit is one per started minute of output. At Create the output is not known for `clean` (it depends on the words), so the credits are counted on the sources' length, which a cut can only undercut. For `highlights` the length is the target, so the price is exact for the usual case. Tests: `wallet.credits_for_minutes(length)` for every route is at most the credits of the source minutes (185 s source, 45 s target: 1 credit against 4).
**Not built:** a true-up refund when a clean cut comes out under a started minute (a 3:05 recording cut to 2:50 is still 4 credits). The wallet has partial refunds (`refund_video(keep=)`, used by cancel) but nothing runs after Finalize for a recording-led video; hooking it is a small follow-up and a pricing decision. Say if wanted.

## 6. A bug found (slice 1 code, only reached by joined recordings)

`audio_graph` for a source with ONE piece that starts after 0 s (the second recording) ended `adelay=...,apad=whole_dur=D,atrim=duration=D`. On ffmpeg 7.1.1 the pad after an `adelay` ran on its own clock: the piece sounded at 0 s and the video was 6 s of sound for 9 s of picture. Fixed with `asetpts=N/SR/TB` after the `adelay` (only when the delay is above 0, so slice 1's string is byte for byte what it was). The test that found it plays three seconds of a second file at 3 s and measures. The Lambda layer's ffmpeg is 7.0.2; the same bug is likely there, the fix is neutral on it (needs a live check).

## 7. Wiring (state, steps)

* Create (`sf_launcher.settle_edit_route`): every recording of `source_ids` goes to the understand steps, or none does (the three option lists are put back on a failure).
* Understand (`understand_media`): every id is marked `rec`; each kept as `recording.json`, `recording_2.json` ...; any failure downgrades the whole video to today's story video (one note). The state carries `recording: {key, keys[], words, has_speech}`.
* Plan (`plan_handler._recording_result`): reads all keys and calls `build_many(..., trim=route.trim, framing=route.crop)`.

## 8. What is NOT built, and what only a live check proves

Not built: mistakes and false starts (needs a judgement of meaning; fillers and dead air only); reading the loudness of the sound in the plan step (`read_energy` is built and tested, but the plan Lambda would have to read the original; the plan decides on the words alone until that is switched on); face- or motion-aware crop; the true-up refund; filler lists beyond en and es; a cut for recordings over 12 minutes in total (Transcribe is paid on source minutes, the pricing decision of the analysis is still open).
Only a live check proves: the real transcript's word times at the edge of a pause (Transcribe ends a word where it hears it end; the 0.2 s margin is the guard, a live clip should be listened to once); the Lambda ffmpeg (7.0.2) with the joined-recording audio; the digest service reading two to five recordings in one Create; render fan-out with 100+ chunks; whether the request check reads "cut the dead air", "highlights" and "crop to vertical" into the typed fields (the live eval script `backend/scripts/edit_intent_eval_r314.py` is the tool; it spends model money, not run here).
