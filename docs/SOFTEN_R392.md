# R392: "Soften skin" (Experimental, off by default)

Owner decision (2 Dec 2026): a gentle, natural softening of the skin texture and evening of the skin tone on the person's own recording, only if cheap. Not "look younger". No AI face model, no GPU, no landmarks, no face detection (memory: never crop faces).

## 1. The request field (wired like `voice_polish`)
| Field | Values | Default | Where |
|---|---|---|---|
| `soften` | `off`, `on` | `off` (send nothing) | Create, `videos/quote`, `videos/brief` (in `options` and `credits_for`). Send `on` only when the person chose it. Top-level, never inside `edit`. |

* Validated by `common/edit_fields.py` (launcher, quote, brief share it): any other value is HTTP 400 `'soften' must be one of: off, on`.
* Applies only to a video that KEEPS the person's own recording (recording-led route). Otherwise accepted and ignored (one plain note when no video is attached, like every typed field).
* Stage knob `soften_enabled` (default **true**; Experimental). Off: accepted and ignored, `capabilities.soften.available` false.
* Free: no credit line, no price change. The price token binds to the choice (`edit_fields: "soften=on"` only when the route really softens). Quote answer when requested: `"soften": {"requested": true, "applied": true, "credits": 0, "experimental": true}`.
* Strength is fixed at `natural` (0.5) on the server; the engine also has `soft` 0.35 and a hard cap of 0.6.
* `capabilities.soften`: `{param: "soften", default: "off", title, note, needs_recording: true, free: true, experimental: true, available, options: ["off","on"]}`. EN: "Soften skin" / "Gentle skin smoothing, natural look". ES: "Suavizar piel" / "Suavizado discreto, aspecto natural".
* Where the flag travels: request -> `edit.soften` (route) -> `edit_route.soften` -> plan layer `layers.soften` -> timeline `recording.soften` -> chunk view (and chunk hash, final renders only) -> `engine/soften.prepare` in `recording_render.render_chunk` and `recording_split.render_chunk`.
* Fail-soft: any failure (HDR source, source over 1920 px on the long side, ffmpeg error) renders the plain video, logs `SOFTEN_UNAVAILABLE reason=...`, the chunk result carries `soften: unavailable` + `soften_reason`, and finalize writes `soften` / `soften_reason` on the video row. Previews (draft renders) are never softened.

## 2. The engine (`engine/soften.py`), deterministic numpy + Pillow + ffmpeg, USD 0 of model spend
Per frame at a working size (long side 720, the change is a delta upsampled onto the full-resolution frame, so untouched pixels are bit-identical):
1. skin score: conservative YCbCr box (Cb 90..122, Cr 138..166, soft edges), R > G > B, not dark, not blown out. Lips, teeth, eye whites, pupils, brows, lashes, hair, saturated clothes score about 0.
2. region: the person's matte (cut-out on and no padding crop) times the score; otherwise the score restricted to the largest connected skin blob(s) (labelled every 10 absolute frames on a 1/4 grid).
3. protection: strong luma gradients and a margin around them take the weight to 0; the map is eroded and softly blurred (no hard mask edge).
4. smoothing: self-guided edge-preserving filter (guided filter, r 4), 12 percent of the fine detail put back.
5. even tone: chroma pulled towards its local skin-only mean (clamped to +-7 levels); tiny lift of dark skin tones (up to 8 levels at Y 40, none above Y 130).
6. strength blend (soft 0.35, natural 0.5, cap 0.6); weight map averaged over time where nothing moves (motion adaptive); 8 warm-up frames per chunk so chunks join (max 1 level difference measured).
The softened span is made as an intermediate H.264 (crf 14, BT.709 limited, same size as the source) that replaces the original as the picture source for that chunk; SDR only.

## 3. Cost (estimate)
Measured on an Apple M3 (numpy single thread, ffmpeg pipes): about 85 ms per frame at 720p, 115-130 ms at 1080p (whole pass: decode + soften + encode). Per output minute (1800 frames): about 160 s (720p) to 235 s (1080p) of CPU here. The Lambda figure is an ESTIMATE: Graviton is about 2x slower per thread, so 330-470 s per video minute spread over the 10 s chunks (300 frames, about 1 to 1.5 minutes each, far below the chunk timeout); at 3 GB ARM (USD 0.0000133334 per GB-s) that is about USD 0.013-0.019 per output minute, about USD 0.02 with a margin. No credit change proposed; the owner may want to look at it if the feature leaves Experimental.

## 4. Limits and open decisions
See the R392 report: pores on a clean, compressed source barely change (-5 to -8 percent high-frequency energy), noisy low-light skin changes visibly (-20 percent); stubble is partly smoothed; skin-coloured walls next to the person without a cut-out can be softened if they are part of the largest blob; HDR and sources over 1920 px are skipped.

Android and iOS: send the typed field `soften: "on"` (top-level, in Create, the quote body, the review `options` and `credits_for`) only when chosen; show the switch only when `capabilities.soften.available` and the video includes the person's own recording; label "Soften skin" + Experimental tag + one line under "Your recording".

Tests: `backend/tests/test_soften_r392.py`, web `createV2.test.ts`, `quote.test.ts`, `create.test.ts`, `settingsSheet.test.tsx`.
