# Long-video summarization, first slice: what was built and what was measured (R189, 29 Nov 2026)

> **Correction (slice 5a, 29 Nov):** the Transcribe price of 0.024 USD per minute used in this document was an assumption. The AWS Price List says 0.006 per minute (USD 0.0001 per second). Costs below that include Transcribe are at the assumed price; the margin table, job cap and estimates were redone in `docs/LONG_VIDEO_SUMMARIZATION_SLICE5_2026-11-29.md`.

Branch `lv-slice1` (from `origin/ccr-3c41ecff-680028` at 70f46f9). **No stack, no handler, no workflow was touched; nothing was deployed.** Owner GO of 29 Nov: Engine v3 stable, D1 to D5 as recommended in `docs/LONG_VIDEO_SUMMARIZATION_DESIGN.md`, R186 change (all checking and analysis move to after Create) confirmed.
Labels as in the design: **M** measured in this slice, **L** list price, **E** estimate, **CNV** could not verify.

## 1. What was built (isolated library, `backend/lambdas/lv/`, CLI `scripts/lv_summarize.py`)

| Module | What it does |
|---|---|
| `media.py` | ffprobe facts (duration, display size with rotation, fps, VFR flag, audio yes/no); 16 kHz mono FLAC audio extraction; chunk plan (10 min, 2 s overlap) and window plan (30 min, 60 s overlap) |
| `scenes.py` | Deterministic scene cuts, no model: one decode pass per 10-minute chunk at 10 fps, frames reduced to 48x27 RGB (the ffmpeg `fps` filter makes variable frame rate constant), score = max(mean abs difference, 0.6 x luma-histogram distance), adaptive threshold (median + 6 x MAD over 60 s, floor 0.10), local maximum, flash/occlusion rejection (the picture 0.3 s before and 0.3 s after must still differ), dissolve rule (0.8 s cumulative), scenes under 1.5 s merged, fixed 20 s scenes as fallback when a chunk cannot be decoded |
| `frames.py` | Per-scene sampling (n = clamp(ceil(L/5), 3, 8): first and last 0.3 s always, the others stratified-jittered with a seeded hash, scenes over 90 s sampled in 60 s sub-spans), global budget (2 to 8 frames per source minute by cut rate, never fewer than 1 per scene, longest scenes lose frames first), one streamed decode per chunk at 4 fps, drop black / blurred / near-duplicate (dHash <= 5), mosaics 6 x 6 cells on a 1568 px canvas with the cell number burned in; the time of each cell goes as text, never read off the picture |
| `stt.py` | `TranscribeBatch` (Amazon Transcribe batch: S3 in, job with speaker labels or language identification, poll, S3 out, delete job and objects), `FakeStt`, `parse_transcribe` (words -> segments with start, end, speaker `S1..`, text), `estimate_cost` (design list price, 15 s minimum), env `LV_BUCKET`, `LV_PREFIX`, `LV_REGION` |
| `passes.py` | The two model passes through `engine.llm.complete` (Sonnet 5.5, effort low, thinking off, structured output, role `lv_timeline` / `lv_select` in `common/model_roles.py` with `LV_TIMELINE_MODEL_ID` / `LV_TIMELINE_EFFORT` overrides): timeline pass (transcript + scene cuts + mosaics -> entries with start, end, title, summary, speakers, topics, importance), selection pass (wish + timeline -> segments; empty wish = "A summary of the whole video"; `--target 0` = as long as the request needs). One short system prompt each; no retry loop on a paid call |
| `cutlist.py` | Validators (inside the source, 2 s minimum, snap to scene cuts and speech boundaries within 1.5 s, merge overlaps, target +-15 %: a summary is trimmed in every segment and each end moves to the end of a spoken sentence, an extraction drops the least important), cut list with 0.15 s pads, one-pass ffmpeg render from the original (trim/atrim per segment, 0.1 s audio fade at each cut, concat, H.264 CRF 18, constant frame rate, long edge capped at 1920, AAC 192k, silence padding so A/V cannot drift) and an ffprobe check |
| `ledger.py` | Cost ledger per run (transcribe minutes, Bedrock tokens and images, compute seconds priced as the 6 GB Lambda that would run them), JSON file and table, `guard()` before every paid step against `LV_MAX_USD` (default 0.40) |
| `pipeline.py` | The stages in order; every stage writes its result under the run directory and is skipped when it is already there (a re-run never pays twice); model calls are recorded under `llm/` and can be replayed (`--replay`) |

CLI: `lv_summarize.py VIDEO --out DIR [--prompt ...] [--target S] [--estimate | --offline | --replay DIR]`. `scripts/lv_probe_images.py` is the one-off measurement of image tokens and the image limit.

**Tests: 63 new tests, no network, no model** (`backend/tests/test_lv_*.py`): scenes on synthetic ffmpeg videos with known cuts (hard cuts at 6, 11, 18, 22 s found within 0.1 s, chunked = single pass, flash not a cut, dissolve found once, VFR, tiny 1 s and 0.4 s files, audio-only fallback, no cuts in a single scene), frames and mosaics (counts, seeded choice, budget, right scene per frame, pillar-boxed portrait, size and cell layout, all-black video), Transcribe adapter with stub clients (job arguments, polling, failure, cleanup, no bucket), parser on a two-speaker fixture, cost, passes with recorded model outputs, cap, validators, render checked with ffprobe and by comparing frames, whole pipeline with fakes (cap stops before the next paid step, resume pays nothing, replay, no-audio, STT failure degrades), CLI, and the **real model outputs of the live check replayed through the validators**.

## 2. The live check (one 5-minute video, QA, eu-west-1)

Source: four existing QA videos (parrot and turtle, sky, vaccines in Spanish, bathroom) normalised to 1280x720 30 fps and concatenated with ffmpeg: **298.0 s**, narrated, hard concat points at **123.4, 201.8, 265.2 s**. Prompt "a 60 second summary", `--target 60`; then an extraction prompt "every part where Spanish is spoken or taught" (`--target 0`). Artifacts: `test-evidence/artifacts/2026/11/<hash>_lv_*` (record `lv-slice1-live-check-5min-artifacts`).

### 2.1 Measured numbers against the design

| Stage | Design (E) | Measured (M) |
|---|---|---|
| Probe | 5 s | 0.06 s |
| Audio extract (FLAC 16 kHz mono) | 20 to 60 s per 10-min chunk | 0.6 s for 5 min |
| Scene cuts | 30 to 90 s per chunk, 2 passes | **3.5 s for 298 s (85x real time, 720p H.264, one pass, Mac 4+ threads)**. NOT measured: 4K HEVC or a 2 h file (see 3.4) |
| Frames + mosaic | 20 s per chunk | 3.4 s (29 planned, 9 dropped as duplicate/black/blurred, 20 kept, 1 mosaic of 1568 x 594, 76 KB) |
| Speech to text (Transcribe batch) | 1 to 4 min per 30 min (CNV) | **53 s wall for 4.97 min** (job overhead included; scaling with length not known). Cost: see 2.4 |
| Timeline call (1 image, 1 window) | pass 1 0.0035 + visual pass 0.0265 for 5 min | **3,695 in / 887 out tokens, USD 0.0163, 9.3 s** (one call, replaces the design's two) |
| Selection call | about 0.03 per job | **1,213 in / 341 out, USD 0.0058, 4.0 s** (5x cheaper) |
| Cut render | 0.5x real time | 9.3 s for 67 s of output (0.14x), CRF 18, A/V delta 0.006 s |
| Total, 5 min | USD 0.09 (profile B) | **USD 0.054 at the design's Transcribe price, USD 0.143 at USD 0.024 per minute** (2.4); Bedrock 0.0221, compute-equivalent 0.0017 (not billed: local run) |

### 2.2 Bedrock images
* **Accepted per call: 200 (tested 1, 20, 21, 40, 100, 101, 200, none refused)** with `invoke_model` on `global.anthropic.claude-sonnet-5-5`. The design's cap of 8 mosaics per call is a cost and quality choice, not an API limit.
* **Token cost = width x height / 750 exactly**: the 1568 x 594 mosaic (20 cells) cost 1,241 tokens (formula 1,242), USD 0.0025 at Sonnet 5.5 input price, 62 tokens per frame; a full 1568 x 890 mosaic of 36 cells is about 1.86k tokens, 52 per frame (the design's 51 holds). Sixty-four-pixel dummy images cost 18 tokens each.
* Prompt cache not used: the stable prefix is under 1k tokens.

### 2.3 Quality
* **Scene cuts: recall 3 of 3 on the known concat points (123.4, 201.7, 265.2: error <= 0.1 s). 11 cuts in total; the 8 others were checked by eye against before/after frames (`lv_scene_cut_check_before_after.jpg`): end cards, title slides, footage changes, one dissolve to the outro; 10 of 11 are clearly real, one (283.2 s) is a small reframing of the same shot. No false positive inside the cartoon and whiteboard animation.** Precision against the known concat points alone is not a meaningful number here (the sources have their own cuts).
* **Transcribe**: word timestamps good (segments line up with the narration), 537 words, 37 segments. **Diarization found 5 speakers = the true number of voices** (parrot S1, turtle S2, one narrator per other video S3, S4, S5). Limit found: `IdentifyLanguage` picks ONE language for the whole file (en-US), so the Spanish video was transcribed with the English model (readable phonetic Spanish, wrong spelling, right times). A mixed-language upload needs the language chosen per video or per chunk.
* **Timeline** (7 entries, 8 after the finer-granularity wording): each source video found as its own entry with the right title and a correct summary, end cards and transitions flagged importance 1, speakers right. Weak spot: the model ignored "about 30 seconds" and returned entries of 48 to 121 s, so the selection pass worked without sentence boundaries ("no sub-segment timestamps", its own note).
* **Selection, "a 60 second summary"**: first run 66 s from all four videos, 4 segments, reasons sensible but starts at the intro of each video; second run (finer timeline) the model asked for about 114 s against the target 60 and the old validator dropped three segments, leaving only two videos. **Fix in this slice**: a summary is trimmed in every segment and each end moves to the end of a spoken sentence. Replayed on the recorded output (free): 5 segments, 58.5 s, all four videos present, every cut ends on a sentence end.
* **Selection, extraction "every part where Spanish is spoken or taught" (no target)**: exactly the two right parts, 0 to 121 s (parrot and turtle) and 201.7 to 262.9 s (Spanish vaccines), 182.4 s, with the correct reasoning that the silent Spanish end card is not speech. The model's own note: it excluded the English sky video and the bathroom video.
* **Final cut** (`lv_final_cut_ffprobe_check.json`): 59.84 s against 59.80 expected, video 59.833 s, audio 59.840 s (A/V delta 0.007 s), 1280x720 30 fps H.264 + AAC 48 kHz stereo; three frames of the result (`lv_final_cut_3_frames.jpg`: parrot, sky, vaccine) show the right pictures at the right places. The first-run cut (66 s, 4 videos) is not kept.

### 2.4 Spend (record of this agent; cap USD 1.00 total, USD 0.40 per run)
| Item | USD |
|---|---|
| Run 1 (Transcribe 4.97 min, timeline, selection) | Bedrock 0.0221 + Transcribe 0.0298 at the design price (0.1192 at USD 0.024 per minute, the conservative value the ledger used) |
| Image probes (2 runs of `lv_probe_images.py`) | 0.0231 |
| Run 2 (timeline again with the finer wording, selection; transcript reused) | 0.0234 |
| Run 4 (extraction selection on the same timeline) | 0.0053 |
| Replays (runs 3 and 5, free: no AWS call) | 0 |
| **Total** | **0.104 at the design Transcribe price, 0.193 conservative** (Bedrock 0.0739 of it) |

**Transcribe price is not verified.** The design's USD 0.0060 per minute (price list API) could not be re-read here (the Price List API returned no Amazon Transcribe rows for this account). My recollection of the public batch price is USD 0.024 per minute (4x higher). The ledger used 0.024 as the guard and records both. **Action: read Cost Explorer for service "Amazon Transcribe" on 29 Nov (usage 4.97 batch minutes expected; the data was empty when queried, it lags up to a day).** If 0.024 is right, speech to text is 65 to 80 % of the cost of a long video, cost per source minute is about 0.029 instead of 0.011, and D1 (1 credit per started 5 minutes) has a margin of about 1.6x for a 5-minute video on the cheapest credit instead of the design's 2.5x (scaled from the design's margin by the cost ratio 0.09 / 0.143); the other options in design section 11 (a cheaper STT with timestamps, skip STT on silent chunks) then matter.

## 3. What changes in the design

1. **Transcribe price and language** (2.3, 2.4): verify the price; language identification must be per video or per 10-minute chunk (a job per chunk with `LanguageOptions`, or `IdentifyMultipleLanguages`), not per file.
2. **One timeline call per window instead of pass 1 + pass 2**: cheaper (0.0163 against about 0.03) and the boundaries come out of the same call; the reduce step is only for more than one window. The design's separate boundary pass is not needed at 5 minutes; to be re-checked at 30 minutes.
3. **Images per call**: 200 accepted, so a 30-minute window needs 1 call of 7 mosaics (design) and a 2-hour video could be 1 to 2 calls instead of 4, if quality holds (not measured).
4. **Scene cuts decode speed was measured only at 720p** (85x real time). A 4K HEVC phone file decodes much slower (E: 10 to 40x, not measured): the design's coarse keyframe pass (`-skip_frame nokey`) stays necessary for long 4K files; slice 1 uses the simple single pass.
5. **Timeline granularity needs code, not wording**: the model ignored "about 30 seconds". Next: deterministic split of entries longer than 45 s at the biggest pause in speech or the nearest scene cut, and give the selection pass the compact transcript (about 1.5k tokens, about USD 0.003) so it chooses sentence boundaries itself.
6. **Selection overshoots the target** (114 s asked for 60, then 66 s): the validator trims every segment for a summary and drops for an extraction; keep.
7. **Audio at cuts**: 0.1 s fade out/in at each cut (no overlap) instead of the design's 0.25 s crossfade, because an audio crossfade shortens the audio against the video and breaks sync; stream copy is not used (fades and pads put every cut off a keyframe).
8. **Spend of a full 5-minute run is about USD 0.05 to 0.14** (2.1), inside the design's 0.09 to 0.15 once the Transcribe price is known.
9. IAM: the live run used the local deployment identity. The `lv` stack needs `transcribe:StartTranscriptionJob`, `GetTranscriptionJob`, `DeleteTranscriptionJob` and S3 get/put/delete on the `lv-scratch/` prefix of the work bucket (the QA bucket already expires objects after 7 days; the adapter deletes them at once).

## 4. Next work packages (recommended order)
1. **Verify the Transcribe price** in Cost Explorer (free) and decide D2 again if it is 0.024.
2. **Slice 2, offline first (free)**: the owner's real 30-minute phone/meeting video: measure scene-cut decode time on 4K HEVC and the keyframe-first pass, windows and chunk merge on a 30-minute file, transcript-aware selection, deterministic entry splitting, language per chunk; one live run only after that (cap USD 0.75 per the design).
3. WP3 `lv` stack skeleton with Step Functions Map over chunks (the stages are already separate functions with S3-shaped results: `pipeline.run` becomes the state machine), resource count check.
4. WP7 credits wiring (`credits_for_source`, quote, reserve/refund/settle).
5. Create-flow wiring and the R186 migration (remove add-time analysis), clients, then the customer API (private beta).
