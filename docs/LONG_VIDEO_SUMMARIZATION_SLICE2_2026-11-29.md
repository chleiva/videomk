# Long-video summarization, second slice: what was built and what was measured (R189, 29 Nov 2026)

> **Correction (slice 5a, 29 Nov):** the Transcribe price of 0.024 USD per minute used in this document was an assumption. The AWS Price List says 0.006 per minute (USD 0.0001 per second). Costs below that include Transcribe are at the assumed price; the margin table, job cap and estimates were redone in `docs/LONG_VIDEO_SUMMARIZATION_SLICE5_2026-11-29.md`.

Branch `lv-slice2` (from `origin/ccr-3c41ecff-680028` at f08c425). **No stack, no handler, no workflow was touched; nothing was deployed; nothing was wired into the app or the main stack.** Owner decisions applied: D1 to D5 as recommended (1 credit per started 5 minutes per video, Transcribe batch with diarization, limits Free 5 / Pro 30 / Max 120 minutes per video and 20 GB per file, private-beta customer API), every check after Create and credit reservation.
Labels as before: **M** measured, **L** list price or documented limit, **E** estimate, **CNV** could not verify. The stack plan is its own document: `docs/LONG_VIDEO_STACK_PLAN.md`.

## 1. What was built (all in `backend/lambdas/lv/`, tests in `backend/tests/test_lv_*.py`)

| Module | New in slice 2 |
|---|---|
| `scenes.py` | **Keyframe-first scene pass** (`detect_chunk_fast`, `decode_keyframes`, `coarse_windows`, `choose_method`): decode only keyframes (`-skip_frame nokey`) at 48x27, score consecutive keyframes, and run the slice-1 detector at 10 fps only on stretches that look like a change, on every stretch without keyframes longer than 6 s, and on the head and tail of each chunk. Every cut is still confirmed by the slice-1 detector, so precision is unchanged. Falls back to the plain pass when no keyframe can be read or when more than 60 % of the chunk would be examined. `detect(..., method="auto")` uses it for a long edge above 1920 px or a file longer than 30 minutes. `threads` parameter. |
| `chunks.py` (new) | **Chunk plan with ownership** (`plan_chunks`: span, own stretch whose borders are the middle of each 2 s overlap), `chunk_key` (hash of file fingerprint, stage, pipeline version, parameters, window; the parameters can differ per chunk), `fingerprint_file` (size + four 1 MB blocks), `LocalStore` / `MemoryStore` (atomic writes; S3 gets the same `get/put/has`), `run_chunks` (a retry skips finished chunks; a failure keeps the chunks done so far). |
| `scenes.merge_chunk_cuts` | **Deterministic merge across joins**: a cut counts only from the chunk that owns its time, then cuts closer than 0.5 s are one, then scenes under 1.5 s merge; independent of the order the chunks finished in. |
| `entries.py` (new) | `split_long_entries` (default 45 s, env `LV_MAX_ENTRY_S`): ceil(L/45) near-equal parts, none longer than the limit, each border at a sentence end, else a scene cut, else a pause, else the ideal point; `transcript_by_scene` (one compact line per scene, `12-19 S1 [12.4-15.0]: text`, under a character budget, long text keeps beginning and end). |
| `passes.py` | `selection_pass(..., segments, scenes)`: the prompt now carries the transcript per scene after the timeline; system prompt gets two short additions (the transcript, "let the segments together add up to the target length"); no special-case rules, no name lists. |
| `cutlist.py` | Trim rule improved (`_trim_all`: 60 shares tried, the one whose sentence-snapped total is closest to the target wins, so snapping can no longer push the total over the band and cause a whole segment to be dropped). **`render_segmented`** (one ffmpeg run per segment with an input seek, audio in one pass, stream-copy join; every segment a whole number of frames so picture and sound cannot drift). |
| `stt.py` | **Language plans** (`language_plan`, `language_args`, `normalize_language`), multi-language output parsing (`language_codes`, language per word, a language change starts a new segment), `plan=` on the adapter, **`LV_TRANSCRIBE_USD_PER_MIN` = 0.024** as the one price constant. |
| `stt_chunks.py` (new) | One Transcribe job per chunk, each with its own language plan, cached by chunk key, global times, overlap de-duplicated, cost guard before every job; `probe_language` (a short identification job). |
| `frames.py` | **Seek-based grabbing** (`grab_seek`) for files above 1080p. |
| `media.py` | `probe` reports `pix_fmt`, `bit_depth`, `rotation`; **works without ffprobe** (`probe_text`, from `ffmpeg -i`: the Lambda layer has no ffprobe). |
| `pricing.py` (new) | `credits_for`, `credits_for_seconds`, `estimate_cost`, `quote`, `job_cap_usd`, `video_class`. |
| `pipeline.py` | Uses all of the above: scenes by method with a chunk store, split entries, transcript in the selection prompt, language plan (`language`, `app_language`, `mixed_languages`), chunked speech to text for videos over 30 minutes (`stt_chunked`, `chunk_languages`). |
| scripts | `lv_scene_bench.py` (synthetic sources with known cuts, benchmark), `lv_replay_compare.py` (free before/after on the recorded outputs). |

**Tests: 91 new tests (154 in the `lv` suite, 0 failures), no network, no model**: keyframe pass on H.264, HEVC, 10-bit H.264 and HEVC, VFR, 90- and 180-degree display matrices, long GOP (cuts not on a keyframe), one keyframe only, tiny files; probe without ffprobe equals probe with it; chunk plan for 2 h (12 chunks, partition, borders), keys, fingerprint, resume after a crash (memory and disk store, other parameter or file recomputes), merge (cut on the join seen by both chunks once, non-owner copy dropped, order independence, global times), real video with the joins on the cuts at 11 s and 22 s (once each, chunked = single pass); splitting (never longer than the limit for 8 lengths x 4 transcripts, sentence end beats cut beats pause), transcript budget, prompt, the real slice-1 timeline split; language plans and arguments, multi-language parsing, per-chunk jobs with cache and cost guard; credits and quote; segmented render against the single-graph render; the real model replies of the slice-2 live check replayed through the validators.

## 2. Scene pass speed (item 1)

**Method.** Synthetic 180 s sources with 12 segments of 15 s and 11 known cuts (testsrc, smptebars, testsrc2, rgbtestsrc, mandelbrot, plus hue-rotated and mirrored repeats), light temporal grain, 30 fps, keyframe every 30 frames (what phones write). 4K files made with the hardware encoders of the Mac (`h264_videotoolbox` 30 Mbit/s, `hevc_videotoolbox` 20 Mbit/s, 10-bit = Main10), 1080p 10 Mbit/s, 720p libx264 CRF 24; 450 to 670 MB for the 4K files (all deleted at the end). `lv_scene_bench.py run`, 3 threads, one process at a time, **load average 4 to 8 from other agents** (so the figures are conservative; a first run under heavier load gave 4K HEVC at 5.6x instead of 10.9x).

| Source (180 s) | Keyframe-first: wall, x real time | Plain pass (slice 1): wall, x real time | Recall of the 11 cuts | Peak RSS ffmpeg / python |
|---|---|---|---|---|
| 720p H.264 | 1.23 s, **146x** | 1.6 s, 112x | 11/11, 0 extra | 48 / 66 MB |
| 1080p H.264 | 4.65 s, **38.7x** | 9.45 s, 19.1x | 11/11, 0 extra | 60 / 67 MB |
| 4K H.264 | 13.7 s, **13.1x** | 32.6 s, 5.5x | 11/11, 0 extra | 153 / 63 MB |
| 4K HEVC 8-bit | 16.6 s, **10.9x** | 40.4 s, 4.5x | 11/11, 0 extra | 232 / 61 MB |
| 4K HEVC 10-bit | 24.2 s, **7.4x** | 68.0 s, 2.6x | 11/11, 0 extra | 328 / 67 MB |

Disk: no temporary file (frames travel through pipes), only the source itself. The keyframe pass alone runs at 40x (4K H.264) and 19x to 29x (4K HEVC); the rest of the time is the full-rate decode of the examined stretches (22 % of the video on these files: the cuts, plus the continuously changing fractal scenes). Model: `time = T_keyframes + r x T_plain`, r = share examined (4K HEVC 10-bit: 9.3 s + r x 68 s; worst case r = 0.6, 3.6x; above 0.6 the chunk uses the plain pass, 2.6x).
**Extrapolation (one worker, 3 threads, 6 GB Lambda is about the same):**
| Source | 30 min | 2 h | per 10-minute chunk |
|---|---|---|---|
| 720p H.264 | 12 s | 49 s | 4 s |
| 1080p H.264 | 47 s | 3.1 min | 16 s |
| 4K H.264 | 2.3 min | 9.2 min | 46 s |
| 4K HEVC 8-bit | 2.8 min | 11 min | 55 s |
| 4K HEVC 10-bit | 4.1 min | 16 min | 81 s (worst case 231 s) |
All of them are chunk-parallel in the Step Functions Map (12 chunks for 2 h, concurrency 10), so wall time for 2 h 4K HEVC 10-bit is about 3 minutes.
**Not measured:** real footage (the owner's 30-minute phone video was not available; the fractal and test-pattern content is easier to encode than a camera and has a regular cut rhythm), files over 5 minutes (extrapolated), Lambda itself (Mac threads stand in for 3.4 vCPU).

**Findings beyond the scene pass.**
1. **Frame grabbing decoded the whole chunk** (`frames.grab`, streamed at 4 fps): as costly as the plain pass, so the keyframe pass alone would not have fixed 4K. Seek-based grabbing (24 frames per 3 minutes, the densest budget): 4K H.264 16.5 s -> 3.5 s, 4K HEVC 23.5 s -> 4.3 s, 1080p 5.6 s -> 1.2 s (**4.6x to 5.5x**; the same frames within one video frame: mean absolute difference 2 of 255 on moving content). Used above 1080p.
2. **The cut render decodes the source up to the last segment** (single trim/atrim graph): 84 s for a 30 s cut at 168 s of the 4K HEVC 10-bit file, 917 MB RSS; per-segment seeks 23 s (3.6x, and the gap grows with the position of the last segment: a 2 h source would be about an hour in one graph). `render_segmented` is the answer (tested; same picture at the same place, length within 0.06 s, A/V delta under 0.06 s, 24 non-frame-multiple segments without drift).
3. **No ffprobe in the Lambda layer** (`imageio-ffmpeg` carries only ffmpeg 7.0.2, 76 MB): fixed with `probe_text`.

## 3. Chunking and merge (item 2)

2 h = 12 chunks of 10 minutes (the last absorbs a tail under 2 minutes), each with a 2 s overlap and an owned stretch. Real video (28 s, 3 chunks, joins exactly on the cuts at 11 s and 22 s, both methods): **4 cuts found, each exactly once, chunked result equals the single pass**. Synthetic merge cases: a cut on the join seen by both chunks one frame apart gives one cut; a non-owner copy is dropped even when its score is higher; shuffled chunk order gives the same list. Resume: a worker killed in chunk 2 leaves chunks 0 and 1 in the store, the retry computes only chunk 2, a third run computes nothing, another parameter (method, language plan) or another file computes everything again; with per-chunk parameters (the language of one chunk) only that chunk recomputes. Keys are 40 hex characters of `sha256(fingerprint, stage, version, params, window)`.

## 4. Selection fixes (item 3) with the free replay and ONE paid check

| | Slice 1 | Slice 2 |
|---|---|---|
| Timeline entries (slice-1 recorded timeline, 298 s) | 8, median 48 s, longest 76 s, 4 over 45 s | 12, median 32.6 s, longest 39.3 s, 0 over 45 s; inner borders: 4 of 4 on a speech end or a scene cut |
| Selection prompt | 1,213 tokens in (484 estimated for the recorded one) | about 2,760 in (transcript per scene added, 7 lines): USD 0.0105 per call instead of 0.0058 |
| Recorded slice-1 reply through the validators (free) | 113.7 s asked, 58.45 s kept, 5 segments, 4 videos | **identical** (58.45 s, 5 segments, all ends on a sentence end): the new trim does not change what was good |
| LIVE "a 60 second summary" (one paid call each, QA) | model asked for 113.7 s (first run 66 s); 0 of 5 segment ends on a sentence end | **model asked for 81.4 s (+36 % instead of +90 %); 8 of 8 segment ends on a spoken sentence end; after the trim 60.13 s, 8 segments, all 4 videos present, nothing dropped** |
| LIVE "a summary of about 90 seconds made of parts of about 30 seconds each" | not possible: the entries were 48 to 121 s | **3 parts of exactly 30.0 s, 88.55 s after snapping, each inside one source video, USD 0.0085** |

What the free replay can and cannot show: a recorded reply cannot react to a new prompt, so the replay shows the deterministic parts (entry sizes and borders, prompt size, validators unchanged); the live calls show the prompt. **A first live call with the transcript written as `[start]` only** gave 120.7 s asked and no ends on a sentence end (USD 0.0106); putting both start and end in brackets and one added sentence in the system prompt fixed that (second call). This was a deliberate change of the prompt, not a retry of the same call; the first reply was not kept as a fixture. The total-duration rule stays deterministic: with the old trim, the new 8-segment reply lost its first segment (the parrot video) because snapping upward pushed the total above the band; the new trim keeps all eight (fixture tests `test_lv_selection_slice2.py`). `scripts/lv_replay_compare.py --out FILE` regenerates the whole table.
**Not changed on purpose:** the timeline prompt still asks for entries "rarely longer than about 30 seconds" (the splitting makes it unnecessary, but removing a sentence from a prompt I cannot re-run for free is a quality risk; to be tried with the next live timeline run).

## 5. Language per chunk and per video (item 4)

**What Transcribe offers (AWS docs read 29 Nov 2026; batch):** `LanguageCode` (one language, set by us); `IdentifyLanguage` (one dominant language for the whole file, `LanguageOptions` optional: at least two codes if given; best with 30 s of speech; anything not in the dominant language is transcribed wrongly, which is what slice 1 saw); `IdentifyMultipleLanguages` (several languages in one file, a transcript with each language's own model, `results.language_codes` with seconds per language, supported for 36 languages incl. en-US, es-US/es-ES, fr, de, it, pt, nl, ko; **not** pl-PL or fi-FI; no redaction, no custom language models); the two identification modes exclude each other and exclude `LanguageCode`. Language identification can be combined with the other features (speaker labels included). The public pricing page text says standard pricing "includes ... speaker diarization, and language identification" (no extra charge) and that batch is billed per second with no minimum; the same page showed USD 0.006 per minute for its batch example, the tier table did not load: **price still to be confirmed in Cost Explorer**.

**Implemented (`stt.language_plan`, a pure rule, no model):**
| Case | Mode | Job arguments | Extra cost |
|---|---|---|---|
| The person gave the language of the video (request/API) | `fixed` | `LanguageCode` | none (best accuracy) |
| A language was detected beforehand (short probe, earlier chunk) and none was given | `fixed` | `LanguageCode` | the probe (about 45 s of audio = USD 0.018 at 0.024/min per chunk probed) |
| Only the app/UI language is known | `fixed` | `LanguageCode` | none |
| The person says the video mixes languages, or detection found two | `multi` | `IdentifyMultipleLanguages` + options (the known language + extras, at least two, only supported ones, padded with en-US) | none |
| Nothing known | `identify` | `IdentifyLanguage` (options only when two or more are given) | none (slice 1 behaviour) |
Precedence: request > detected > app language. `pipeline.run(..., language=, app_language=, mixed_languages=)`.
**Per-chunk language is feasible and built** (`stt_chunks.transcribe_chunks`, used automatically above 30 minutes or with `stt_chunked=True`): one job per 10-minute chunk, each with its own plan, so a video that is English for 40 minutes then Spanish is transcribed with the right model in each stretch. Costs and limits: the same price per audio minute, plus the 2 s overlap of each chunk (0.3 %) and a 15 s floor per job in our estimate; probes cost their seconds; **speaker labels are per job** (S1 in chunk 0 is not S1 in chunk 1: segments carry `chunk` and the result says `speakers_scope: "chunk"`; a cross-chunk speaker match would need voice embeddings, not built); a language change inside a chunk is not followed (use `multi` for such a chunk).
**The simplest robust choice (recommendation):** use the language of the request, else the app language (`fixed`: free and the most accurate); offer a "mixed languages" switch that selects `multi` for the whole file (also free); use per-chunk probes only for 30-minute-plus files with no stated language (cost 0.018 per chunk, 7 % of the transcription of that chunk at 0.024).
**ONE live check (QA, USD 0.027):** 68.3 s of audio built from two Polly voices (Spanish Lucia 37.6 s, English Joanna 29.7 s, 1 s of silence between), `IdentifyMultipleLanguages` with options es-US and en-US, speaker labels on. Result: `language_codes` en-US 29.77 s and es-US 37.71 s (true 29.7 and 37.6), **both halves transcribed in the right language with proper spelling ("cómo funcionan las vacunas", "inmunidad de grupo")**, 8 segments each tagged with its language, 2 speakers = the 2 voices, one small error ("Más tarde, sí. Nos encontramos" for "si nos encontramos"), 203 words. Wall time **153 s for 68 s of audio** (single-language identification took 53 s for 4.97 minutes in slice 1: multi-language or a slow queue, not separated). Billed 68.27 s = USD 0.0273 at 0.024 per minute (the price assumed, not confirmed). Artifact: `lv2_live_multilanguage_transcribe.json`.

## 6. Credits and cost model (item 5; `pricing.py`, tests `test_lv_pricing.py`)

`credits_for(minutes)` = max(1, ceil(minutes / 5)) per video (4.99 -> 1, 5 -> 1, 5.01 -> 2, 12 -> 3, 30 -> 6, 120 -> 24; five 40-second videos = 5 credits). `estimate_cost` parts: Transcribe (the single constant `LV_TRANSCRIBE_USD_PER_MIN`, 0.024 pending confirmation; per chunk job above 30 minutes), timeline (700 + 600 tokens per source minute in, 177 per minute out per 30-minute window, Sonnet 5.5 USD 2 / 10 per MTok: **M** 0.0163 for 5 minutes), selection (400 + 200 per minute in plus transcript up to 2,300 tokens, 300 + 5 per minute out), compute (seconds of a 6 GB Lambda per source minute by class, from section 2: 720p 1.2 s, 1080p 2.1 s, 4K H.264 5.9 s, 4K HEVC 7.1 s, 4K HEVC 10-bit 9.8 s), render per output minute (8.4 s, **M** at 720p only). Profile factor A 0.8 / B 1.0 / C 1.5 on tokens.
**Quote for one video of each length (profile B, 1080p H.264, Transcribe 0.024; net credit USD 0.283 = cheapest credit after a 15 % store fee):**
| Length | Credits | Est. cost | Transcribe part | Net revenue | Margin (revenue / cost) | Job cap (0.05 + 0.04 per min) |
|---|---|---|---|---|---|---|
| 5 min | 1 | USD 0.144 | 0.120 | 0.283 | **1.96x** (49 % gross) | 0.25 |
| 30 min | 6 | USD 0.839 | 0.720 | 1.698 | **2.02x** (51 %) | 1.25 |
| 2 h | 24 | USD 3.347 | 2.889 | 6.792 | **2.03x** (51 %) | 4.85 |
| The same jobs at the design's 0.006 per minute | 1 / 6 / 24 | USD 0.054 / 0.299 / 1.18 | 0.030 / 0.18 / 0.72 | 0.283 / 1.698 / 6.792 | 5.2x / 5.7x / 5.8x | |
`quote([5, 30, 120], plan="max")`: 31 credits, USD 4.33, net revenue 8.77, margin 2.03x. Worst profile (C, 4K HEVC 10-bit, with a render of 10 % of the length) stays under the job cap at every length (tested). 4K HEVC 10-bit costs 2.7 to 2.8 % more than 1080p (compute is 3.4 % of the total against 0.7 %): **no 4K multiplier is needed**. At 0.024 per minute, speech to text is 83 to 86 % of the cost of a long video: the levers of design section 11 (skip chunks without speech, a cheaper provider) are now the ones that matter, not frames or compute. Decision for the lead after Cost Explorer: if 0.024 holds, D1 keeps a 2x margin on the cheapest credit (design had 3.1x to 4.6x at 0.006); if 0.006 holds, about 5.5x.

## 7. Stack plan (item 6)

`docs/LONG_VIDEO_STACK_PLAN.md`: separate stack `videomk-<stage>-lv`, **about 92 resources for the consumer path, about 118 with the customer API (target 125)**, main stack 0; **recommendation: Lambda + static-ffmpeg layer for analysis and render** (layer 76 MB ffmpeg, about 160 MB with libraries under the 250 MB limit; measured 10-minute chunk 81 s at worst realistic 4K HEVC 10-bit, 231 s worst case, limit 900 s; render as a Map of per-segment runs), container image only if a measured gap appears, Fargate not needed; credits through ONE internal invoke of the launcher (0 new main-stack resources); S3 prefixes with 7-day originals and work, 30-day results; DynamoDB job table; DLQ and six alarms; work packages S3-1 to S3-6.

## 8. Deltas against the design and slice 1
1. **Transcribe price default is now 0.024** (was 0.0060) in the single constant `LV_TRANSCRIBE_USD_PER_MIN`; the ledger guard and the quote follow it. Margin on the cheapest credit is about 2x at every length, not 3x to 4.6x.
2. **The keyframe-first pass alone was not enough**: frame grabbing and the cut render also scaled with decode cost, now fixed (seek grabbing, segmented render). The design's "compute under 10 % of the total" holds at 4K too (3.4 % for 4K HEVC 10-bit).
3. **Selection**: transcript per scene added (about USD 0.0047 more per call); the model now ends on sentence ends and overshoots less, the trim still has to do the last step.
4. **Per-chunk speech to text is built but has one cost**: speaker ids are chunk-scoped.
5. `probe` no longer needs ffprobe.

## 9. Open issues
1. **Transcribe price** (lead): Cost Explorer for 29 Nov: slice 1 used 4.97 batch minutes, this slice 1.14 minutes (and the Polly test text, 1,158 characters, standard voices).
2. **Real footage**: the owner's 30-minute phone video was not available; speeds and the examined share are from synthetic files; recall on real footage with continuous motion and fades is unmeasured.
3. **Transcribe latency** per 10-minute chunk unmeasured (153 s for 68 s of audio with multi-language identification).
4. **Timeline max tokens** 6000 against about 5.3k expected for a 30-minute window: use 20-minute windows or 8000 (S3-1).
5. **Cross-chunk speaker identity** not solved (chunk-scoped labels).
6. The render speed (single-graph 0.14x at 720p) was measured at 4K only for the cut-position effect; the encode speed of 1080p CRF 18 medium at 3 threads is about 1.3x real time per segment (23 s CPU for 30 s output at 4K HEVC 10-bit input).
7. The new trim is deterministic but its choice of share is a 60-step search: fine for the 40 segments per output minute the validator already caps.

## 10. Live spend of this slice (cap USD 0.60 given by the lead; none above)
| Item | USD |
|---|---|
| Polly standard, 1,158 characters (test audio) | 0.0046 |
| Transcribe batch, 68.27 s multi-language (at 0.024 per minute, assumed) | 0.0273 |
| Bedrock selection, first prompt version (`[start]` only) | 0.0106 |
| Bedrock selection, final prompt, "60 second summary" | 0.0105 |
| Bedrock selection, final prompt, "parts of about 30 seconds" | 0.0085 |
| **Total** | **0.0615** (Bedrock 0.0296, Transcribe 0.0273 at the assumed price, Polly 0.0046) |
Everything else (benchmarks, tests, the replay) is local and free. Local resources: peak 1.9 GB of disk for the five synthetic videos (deleted at the end), free disk never below 14 GB; one heavy process at a time; ffmpeg with 3 threads.
