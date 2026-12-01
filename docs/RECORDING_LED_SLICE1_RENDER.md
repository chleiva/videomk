# Recording-led videos, slice 1: the render half (R314, 1 Dec 2026)

**Status: BUILT AND TESTED LOCALLY, NOT DEPLOYED, NOT RUN LIVE.** Branch `rec-slice1-render` from `origin/main` `50472bbd`. No paid call, no deploy, no AWS write. Spend **USD 0.00**.
Design: `docs/RECORDING_LED_EDIT_ANALYSIS_2026-12-01.md` (4b, 4c). Code: `backend/lambdas/engine/recording_render.py`. Tests: `backend/tests/test_recording_render_r314.py` (75) and `test_recording_render_cdk_r314.py` (6).
Labels: **T** proved by a test here, **M** measured here on a laptop, **R** read in code or in a binary, **E** estimate.

## 0. In ten lines

1. A plan with `kind == "recording"` now goes through Timeline, Render chunks, Audio and Finalize. A plan without `kind` takes exactly the old path: 22 saved fixture plans give the same timelines and chunks, hash for hash (T).
2. One render chunk is **one ffmpeg command** that reads the original: a copy in `/tmp` when it is small, else ranged S3 reads handed to ffmpeg on 127.0.0.1 (section 9.1; the first design, a signed link, failed on the arm64 functions). The picture never enters Python.
3. A recording segment carries the **same SPS and PPS** as a segment of the Python frame renderer, at 720p, 1080p draft and 4K (T). The real join code stitches them: 660 of 660 frames, length within one frame, no decode error (T).
4. Same encoder arguments are not enough for that. ffmpeg also writes the source's colour tags and pixel shape into the SPS. The chunk sets them to what the Python path gives, read from the running ffmpeg (section 5.4).
5. Subtitles are drawn by `draw_captions` itself, on a band of the frame, twice (on black and on white); alpha comes from the difference. Exact to 3 levels of 255 (T).
6. Sound: one cut of the source along the spine, 44.1 kHz stereo AAC 192 kbit/s, levelled to -14 LUFS with one constant gain. No fade or dip where chunks meet (T).
7. A 10 s chunk from a 4K HEVC 61 Mbit/s source took 10.7 s here at 1080p (M). On the 4,096 MB arm64 function I expect 30 to 40 s (E): 15 times inside the 600 s limit.
8. The layer's ffmpeg (7.0.2, both architectures) has the HEVC decoder, `zscale` and `tonemap` (R). HDR is tone-mapped to SDR. I could not **run** that binary here (section 9).
9. IAM: one `s3:GetObject` statement on four existing roles. Resources in the stack: 439 before, 439 after (M, bare synth).
10. Three things the lead should know first are in section 1.

## 1. Contract: what I built to, and what I had to add

The contract as given works. These points are additions or traps.

| # | Point | Why it matters |
|---|---|---|
| 1 | **`plan["sources"]` already means something else.** In a beat plan it is the web sources of the description's credits. `finalize` passes `tl["sources"]` to `assets.credits_block`, which reads `s["title"]`. | A recording plan's sources there would crash Finalize after the whole render. The recording timeline step writes `tl["sources"] = []` and keeps the recordings in `tl["recording"]["sources"]` (T). Any other reader of `plan["sources"]` must check `kind` first. |
| 2 | **Where a source may lie.** `sources[].s3` must be a library original in `MEDIA_BUCKET` (`v/<user>/<16 hex>/original.mp4|mov|webm` or `v/<user>/<16 hex>.mp4`) of the **same user** as the workflow's `user_id`, or a file under `generation/v2/<video_id>/` in the assets bucket. | Anything else raises `RecordingError` in the timeline step, before a chunk is spent (T). A short phone clip in the vidup bucket is **not** readable: the plan half must copy it under the video's prefix, or ask me for one more grant. |
| 3 | **`plan["frame"]` is required in practice.** `format_options.frame_of(plan)`; absent means 16:9 1080p. | A portrait recording with no frame becomes a small picture over a blurred copy in a landscape video. |
| 4 | `sources[].w`, `h` = size **as shown** (after rotation), as the library stores it. | Only used to choose fill or fit, and only when the probe fails (point 5). |
| 5 | New optional field `sources[].color = {pix_fmt, range, matrix, primaries, transfer}` (ffmpeg's names). | When absent, the timeline step asks ffmpeg (`recording_render.probe`: one `ffmpeg -i` on the signed link) and also corrects `w`, `h`, `rotation`, `has_audio`. A failed probe keeps the plan's facts and treats the source as SDR BT.709. `RECORDING_PROBE=0` turns it off. |
| 6 | The Plan step must answer `beat_ids: []`. | The Beats map then runs zero items and the state machine needs no change. `event["beats"]` is `[]` at the timeline step (T). |
| 7 | Spine entries are rounded **down** to whole frames at 30 fps; output times are recomputed. 85.06 s gives 2,551 frames = 85.033 s. | `tl["duration"]` is the truth for credits display and audio. Layer times written against the plan's own `out_start` values are moved to the quantized clock (`retime`), so trims stay in step. |
| 8 | Cues: `text` is required. `words` are used only when `from != "translation"`. Overlapping cues are clipped (the later one wins). A cue of only spaces is dropped. | |
| 9 | Other plan fields read: `title`, `theme` (caption colours; default `midnight`), `language` (closing card), `description`, `watermark`, `note` (copied to `tl["note"]`; nothing shows it yet). `layers.music` is ignored: `tl["music"]` is `None`. | |
| 10 | First-video rule: a finished first video is never over 60 s (`first_gate.THRESHOLDS`). The post-render gate now checks a recording only for length against its own timeline and for clipping (T). The **plan-time** gate (`pre_checks`: 2 to 5 beats) is in the plan step and is not mine. | An 85 s recording as a person's first video needs a decision. |

## 2. What each step expects (for the integrator)

| Step | Event fields read | Answer |
|---|---|---|
| Timeline `timeline_handler.handler` | `video_id`, `user_id` (ownership of the source), `plan_key`, `rev`, `mode`, `usage_day`. Branch: `plan["kind"] == "recording"`. | Same shape as today: `timeline_key`, `duration`, `chunks[] = {k, lo, hi, frames, hash, draft, video_id, timeline_key, big}`, `mark_fanout`. |
| Render chunk `render_chunk_handler.handler` | One chunk item as above. Branch: `timeline["kind"]`. | `{k, key, cached, frames, caption_states, gbs, cover?}`. The first chunk makes the cover from a frame of the recording. |
| Render chunk, self check | `{"op": "recording_selftest"}` | Facts of the function's own ffmpeg (section 9). Needs no source and no row. |
| Audio `audio_handler.handler` | `video_id`, `timeline_key`, `rev`, `mode` (unchanged payload). | `{key}` = `generation/v2/<video>/audio/mix_r<rev>_<mode>.m4a`. |
| Finalize | unchanged | unchanged; scene posters are skipped for a recording timeline. |

Environment: `MEDIA_BUCKET` on the two render functions, audio and timeline (set by the CDK change, section 8).

## 3. The recording timeline

Top-level keys are those of a beat timeline (`fps`, `width`, `height`, `theme`, `duration`, `scenes`, `title`, `language`, `captions`, `watermark`, `chapters: []`, `music: None`), plus `kind: "recording"` and:

```
tl["recording"] = {
  "sources":  {"R1": {id, s3, duration, w, h, rotation, has_audio, color?, probed?}},
  "spine":    [{src, src_start, src_end, f0, frames, out_start, out_end}],          # on the frame grid
  "captions": {language, from, pages: [{t0, t1, words: [[text, start, end], ...]}]}  # output seconds
}
tl["scenes"][i] = {id: "rec0001", type: "recording", start, duration, silent: true, words: [], transition: "none",
                   props: {src, src_start, frames, fit: "fill" | "fit", hdr?: "pq" | "hlg", matrix?: "bt601" | "bt2020", full?: true}}
```

* One scene is one render chunk. 10 s each (`RECORDING_CHUNK_SECONDS`), 6 s for a 4K video; a tail under 4 s joins the chunk before it; a chunk never crosses a cut of the spine (T).
* The owner's file: 8 chunks of 300 frames and one of 151 (T).
* The chunk hash covers the source key, the start, the fit, the caption pages over the chunk, the look and whether it ends the video. Changing one cue re-renders one chunk (T).
* `timeline.chunk_plan` and `timeline.chunk_timeline` hand a recording timeline to this module, so `segment_mark.spans` (the per-segment watermark pass) finds the same chunks (T).
* HD chunks run on the 4,096 MB function; only a 4K final is marked `big`.

## 4. Subtitles

| Rule | How | Proof |
|---|---|---|
| Same look as today's captions | `scenes/captions.draw_captions` draws on a canvas that is only the caption band (`Frame.caption_bottom` moved, nothing else). Same font, box, radius, colours, word highlight, 9:16 safe zone. | strip over grey == direct drawing on grey, max error 3 of 255, three themes (T) |
| Transparent frames | Drawn on black and on white: `alpha = 1 - (white - black)`, `colour = black / alpha`. No change to the caption code. | same test |
| Cheap | A state is (page, how far it has appeared, state of each word, how far it has left). Frames with the same state share one drawing. Ten seconds of dense word-by-word captions: 71 drawings for 300 frames, 1.6 s of Python (M). | T |
| Two lines at most, every shape | Pages come from the engine's own `paginate`. A page that would need a third line, type under 80 % of normal, or a line wider than the box is filled again word by word, so it is split **in time**. Today's own floor is 34 px; nothing goes under 80 % (46 px on 9:16). | T, four shapes |
| Never outside the safe area | A single word wider than the box (a link) is cut into pieces that fit, after a hyphen when it has one. | T |
| Spoken language | Each word lights up while it is spoken (`words`). | T: highlight colour present only while a word is spoken |
| Translation | The cue's text in pages that share the cue's time by length, at least 0.7 s each when the cue allows. No word highlight. | T |
| Leaving | A page stays 0.35 s after its last word, then fades over 0.12 s. A page followed by another hands over without a fade. | T |

Side finding, not fixed: `captions._pages_cache` is keyed by `id(words)`. In a warm function the id of a freed list can be reused by another scene's words, and the drawer would then show the old pages. I clear the cache at the start of every recording strip. The normal renderer does not.

## 5. The picture

### 5.1 The command

```
ffmpeg -ss <src_start> -i <local file | http://127.0.0.1:<port>/<token> (http only, 30 s timeout)>
       [-f rawvideo -pix_fmt rgba -s <band> -r 30 -i pipe:0]            # the caption strip, only when the chunk shows one
       -filter_complex <graph> -map [v] -an -frames:v <n>
       <media.segment_encoder_args(...)> out.ts
```

`media.segment_encoder_args` is new: the list from `-c:v` to `-f mpegts`, used by `encode_segment` (Python frames) and by this command. The lists are equal for HD, 4K and draft, and `encode_segment`'s command is byte for byte what it was (T).

The graph: `fps=30:start_time=0` (a 60 fps source is halved before any scaling), fit, tone map if HDR, hold the last frame if the source ends early, set the tags (5.4), overlay the strip, closing fade (last chunk only: the last 0.7 s, as every video; the watermark's envelope and the closing card count on it).

### 5.2 Fit: the rule of own clips

`recording_render.placement` is `common/vidup.placement_rule` lifted (that module imports the account layer). Equal on a grid of 11 sizes and 5 frames (T).

| Case | What is done |
|---|---|
| Covering the frame needs at most 1.5x enlargement and crops at most 35 % | **fill**: scale to cover, centre crop. A portrait recording in a 9:16 frame is this. |
| Anything else | **fit**: the whole picture, at most 90 % x 94 % of the frame and never enlarged past 1.5x, over a blurred copy of itself darkened to 45 % (the numbers of `viz_scenes._contained_image`). |

Own clips have a third case, `card` (a small clip at its own size on the scene's background). A recording has no scene behind it, so that case is shown as **fit**.

Rotation: ffmpeg applies the display matrix itself. A file stored 1280x720 with a 90 degree rotation comes out portrait (T).

### 5.3 Colour

Every other segment is 8-bit, limited range, untagged, and players read it as BT.709. The chunk brings any source to that.

| Source | What is done | Proof |
|---|---|---|
| SDR BT.709 limited (iPhone SDR, most files) | nothing but the resize; luma differs from the source by 0.3 of 255 on average | T |
| Full range and/or BT.601 (`yuvj420p`, `bt470bg`: many Android phones) | range and matrix converted in the resize | T: a colour is right within 6 of 255; without the conversion it is off by more than 10 |
| HDR10 / HDR10+ (`smpte2084`), HLG and iPhone Dolby Vision 8.4 (`arib-std-b67`) | after the resize: `zscale` to linear light, BT.709 primaries, `tonemap=hable`, back to 8-bit | T: renders, joins. The **look** of the tone curve on real HDR footage is not judged: my source was a test pattern. |
| HDR that the probe cannot see (tags missing in the file) | treated as SDR BT.2020: the picture looks flat and grey | not fixable without the tags |

### 5.4 Why the stitch holds

x264 writes into the SPS the frame size, rate, pixel shape (SAR) and the colour description of its input. A plain ffmpeg segment from a tagged source had another SPS than a Python segment (M, first experiment). Joined by stream copy, the MP4 keeps the first SPS and later segments are decoded against the wrong one on strict players.

So the chunk ends with `setsar=0,setparams=range=..:color_primaries=..:color_trc=..:colorspace=..` using `reference_tags()`: two 64x64 frames go through `media.encode_segment` once per container and the stream line is read. On ffmpeg 7.1.1 all four are `unknown`. If the layer's 7.0.2 gives something else, the chunk follows it.

The tags are set **before** the overlay. With a tagged strip, ffmpeg 7 converted the picture on the way (contrast up by 23 %, M). A test now checks that nothing outside the caption band differs between a chunk with captions and one without (T).

## 6. Sound

1. One ffmpeg pass over the source (signed link, video skipped): each spine entry of that source is trimmed and placed at its output time. One entry is one piece: no fade, no join.
2. The cut is measured with the final mix's own filter (`loudnorm`, I = `TARGET_LUFS` = -14, TP -1.5, LRA 11).
3. Second pass with the measured numbers and `linear=true`: **one constant gain**, then the mix's limiter (`alimiter=limit=0.95`), AAC 192 kbit/s, 44.1 kHz stereo.

This is the lead's "same way as the final mix" with one difference I chose: the mix uses the one-pass form, which rides the gain up in pauses. For a person's own voice that pumps the room noise. Same target, same peak, same filter; `media.loudness_filter(lufs)` without numbers is still the old string (T). If the measurement fails, the one-pass form is used. A cut quieter than -50 LUFS is not levelled.

Edges of the whole video only: 30 ms in, 250 ms out. A source without sound, or a plan that wrongly says it has sound, gives silence of the right length (T). Several entries (later slices): 20 ms fades at each cut (T).

Measured on a 20 s test: 330 Hz before the 10.0 s chunk join and 880 Hz after, as in the source; level at the join within 10 % of the median; -14 LUFS within 1.5 (T).

## 7. Every place that assumed `plan["beats"]`

| Place | Was | Now |
|---|---|---|
| `handlers/timeline_handler.handler` | `plan["beats"]` at once | `kind == "recording"` goes to `recording_timeline` first |
| `timeline_handler.credits_ledger`, `fit_speech`, `beat_info_from_plan`, `build_timeline`, `shortest` | beats | never called for a recording plan |
| `handlers/recover_handler.prep` (resume) | `plan["beats"]` | `plan.get("beats") or []`: a resumed run has `beat_ids: []` |
| `handlers/edit_prep_handler` | `plan["beats"]` | same; a re-render has nothing to voice (T) |
| `handlers/editor_get` | `plan["beats"]` | 409 `{"code": "not_editable"}` with a new message `edit.recording` (en, es) |
| `edits.apply_ops` (editor apply) | `new["beats"]` | `EditError` (400) for a recording plan (T) |
| `first_gate.post_checks` | pauses, black frames, motion, 60 s limit | for a recording timeline: file length against the timeline, sound present, no clipping (T) |
| `handlers/finalize_handler` | scene posters for every scene | skipped: the scenes of a recording timeline are render chunks |
| `handlers/audio_handler` | one audio key per spoken scene | recording branch before that check |
| `cover.build` (via `ensure_cover`) | draws the first scene | a frame of the recording 1.5 s in, same title design (T) |
| `common/making.manifest`, `first_gate` plan checks, `background.py`, `quality.py` | `plan.get("beats") or []` | already safe; the manifest of a recording plan has no scenes (T) |
| `watermark_spec.moments`, `final_stage`, `segment_mark` | read `tl["scenes"]` only | work as they are (T: mark and closing card on a recording master by the unchanged `final_stage.export`) |

Not touched, belongs to the plan half: everything before the timeline step (`plan_handler`, `first_gate.pre_checks`, `beat_handler`, which is never called with zero beat ids).

## 8. IAM

Nothing granted the engine functions the media bucket. Added `EngineV2.allow_recording_sources(media_bucket)`, called from `backend_stack.py`:

* `s3:GetObject` on `arn:aws:s3:::<media bucket>/v/*/original.*` and `/v/*.mp4`, on the existing roles of `v2_render_chunk`, `v2_render_chunk_hd`, `v2_audio`, `v2_timeline`. Read only, no listing, no poster.
* `MEDIA_BUCKET` on the same four.
* Bare synth: **439 resources before, 439 after**; 43 policies before and after (M). Memory and time limits unchanged: 10,240 MB / 600 s, 4,096 / 600, 10,240 / 300 (T).
* The render functions read the original with their own role (`HeadObject`, `GetObject`, both `s3:GetObject`); the audio and timeline steps make a signed link with theirs and ffmpeg reads by ranged requests. Presigning needs no extra right (the bucket is in the stack's region).

## 9. The layer's ffmpeg

Read from the binaries in `backend/layers/engine_deps*/python/imageio_ffmpeg/binaries` (R): johnvansickle static build **7.0.2** for x86_64 and aarch64, `--enable-libx264 --enable-libx265 --enable-libzimg --enable-gnutls --enable-libdav1d`. The strings of `zscale`, `tonemap`, `overlay`, `gblur`, `tpad`, `loudnorm`, `colorspace` and the HEVC decoder are in both. The native HEVC decoder reads 10-bit.

**Not done: running it.** Docker did not answer on this Mac, so every render here used Homebrew ffmpeg **7.1.1**. Same major version, same filters, but not the same binary. That is what `{"op": "recording_selftest"}` is for: invoke `v2_render_chunk_hd` with it after the deploy. It makes its own test source in `/tmp`, renders a recording chunk and a Python chunk, and answers `sps_equal`, `pps_equal`, the joined length, the filters and decoders present, the tags it found, ms per frame, and the same for a 10-bit HDR10 source. It costs a few seconds of one function. Passes here (T).

### 9.1 The static ffmpeg cannot look a host name up on arm64 (found live, 1 Dec 2026)

The first live render on QA failed: all 7 chunks on `v2_render_chunk_hd` (arm64) died in about 0.2 s with `[tcp] Failed to resolve hostname <bucket>.s3.eu-west-1.amazonaws.com: System error`. The build is linked statically against glibc, and a static glibc has no resolver of its own (it loads the system's at run time; on the arm64 runtime that fails). The x86 functions resolve the same name (the audio step read the same link in the same run). The self check did not see it because it only read a local file.

**Fix (`engine/recording_source.py`): in the render functions ffmpeg never opens a host name.** Python reads the bytes with boto3, as for every other object:

| Original | How | Why |
|---|---|---|
| up to 600 MB, and 300 MB stay free beside it | copied to `/tmp/recsrc` (one original at a time, named by a hash; found again by the cover and by a second try) | a local file is the input every test and the self check prove; the render functions have 1024 MB in `/tmp` |
| larger (an original may be 20 GB) | `RangeServer`: an HTTP server on 127.0.0.1 inside the function; ffmpeg's ranged requests become ranged S3 reads (1 MB first, doubling to 16 MB, three tries each, `IfMatch` on the version) | ffmpeg reads only the index and the seconds of the chunk, exactly as it would from S3; a numeric address needs no lookup; nothing is written to disk |

Rejected: copying every original whole (a 12 minute 4K recording is several GB, per chunk); cutting a byte range out of the container in Python (the index of a phone's file lies at its end; a wrong range decodes to garbage silently); an x86 render function (none exists with arm64 on; a new function is a new resource).

The audio and timeline steps run on x86 and still read the signed link (proved live). `{"op": "recording_selftest"}` now also cuts its chunk through the window (it must give the very same segment; `ok` is false otherwise) and says `ffmpeg_dns` (information). **Invoke it on `v2_render_chunk_hd` after a deploy: it is the only proof that the arm64 ffmpeg reaches 127.0.0.1, and it costs nothing.**

No error text and no log line of the recording path carries a signed link, a piece of one, or the person's id in a media path (`recording_source.redact`, applied before a text is shortened; a timeout is reported without its command).

## 10. Speed

Laptop: Apple M-series, 8 cores, ffmpeg 7.1.1, every stage held to 2 threads. Source: synthetic 2160x3840 HEVC 8-bit, 30 fps, **61 Mbit/s** (the owner's file is 652 MB / 85 s = 61 Mbit/s), with noise so the decoder and encoder work hard. One 10 s chunk (300 frames) with word-by-word captions.

| Source | Output | Wall | ffmpeg CPU | Python CPU | ffmpeg peak memory |
|---|---|---|---|---|---|
| 4K HEVC 8-bit | 1080x1920 | 10.7 s | 34.9 s | 1.6 s | 424 MB (997 MB with all 8 threads) |
| 4K HEVC 8-bit | 720x1280 | 10.0 s | 25.0 s | 1.7 s | 424 MB |
| 4K HEVC 10-bit, tone-mapped | 1080x1920 | 23.8 s | 70.3 s | 1.8 s | 566 MB |
| 4K HEVC 10-bit, tone-mapped | 720x1280 | 24.6 s | 54.4 s | 1.8 s | 566 MB |

Where the CPU goes at 1080p (2 threads, M): decode 13.8 s, Lanczos resize 3.6 s, x264 `veryfast` 13.4 s, the rest 4 s.

**On Lambda (E).** `v2_render_chunk_hd`: 4,096 MB, arm64 on QA and prod (`renderArch`), 600 s. That is about 2.3 vCPU. Taking a Graviton2 core at 2.0 to 2.5 times slower than this laptop's: **30 to 40 s** per 10 s chunk at 1080p, 22 to 28 s at 720p, 60 to 80 s for HDR. Margin to the time limit: 15x, 7x for HDR. Memory: under 1.2 GB with Python, against 2,740 MB already seen on that function.
Cost (E): about 150 GB-seconds a chunk = USD 0.002; the owner's 85 s video about USD 0.02, twelve minutes about USD 0.15. The design guessed 0.01 to 0.02 a minute.
Not timed: a 60 fps source (decode doubles: add about a third), a 4K output, reading over the network instead of a local file, the audio pass over a multi-GB file (the long-video cut does the same thing in production).

## 11. Not done, not verified

* Nothing ran on AWS. The layer's ffmpeg was read, not run (section 9).
* **With a watermark the picture is encoded twice**: once in the chunk, once by the final stage's overlay pass (CRF 20 both), as for every video today. "Encoded once" is true only without a mark. Drawing the mark inside the recording chunk would fix it and is a change to the decoupled watermark design.
* The closing fade (0.7 s to black) is on the last 0.7 s of the recording itself. A person who speaks to the last frame is faded while speaking.
* HDR tone curve on real phone footage; Dolby Vision profile 5 (no SDR-compatible layer; rare from phones) is not handled.
* Preview mode and edits of a recording plan: the code paths exist (`draft`, `rev > 1`) and the draft join is tested; no edit can reach them while the editor refuses these videos.
* The transient source is deleted 7 days after last use, cached segments after 7 days too: a resume or re-export after that fails at the chunks.
* `common/i18n.py` got one key (`edit.recording`); the plan half and the gate agent also edit that file.
* Caption fonts: Inter only. A language it has no glyphs for draws boxes; the plan half's check.
