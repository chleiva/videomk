# Dynamic motion style: what is built (R341 / R330, slices D0 to D2) and the contract

Owner go-ahead 3 Dec 2026 ("trust your judgment, go ahead"). Design: `docs/DYNAMIC_MODE_TRENDS_R341.md` (ranked list, mode design section 6, slices section 8), `docs/MOTION_DEPTH_RESEARCH_R330.md`, `docs/MUSIC_DYNAMIC_R342.md`.
Spend: USD 0 (no model, speech or render-service call, no video made on QA or prod; local rendering of invented pictures only). No new AWS resource.

## 1. The request field (all slices)

| Field | Values | Meaning |
|---|---|---|
| `motion_style` | `calm` (default, may be omitted) \| `dynamic` | Typed top-level field, validated in `sf_launcher.validate_options` (so Create and the quote agree). `calm` stores nothing: the video, its chunk hashes and its price token are exactly today's. |
| `reduced_motion` | `true` \| `false` | The app's accessibility setting. `true` forces calm: a `dynamic` sent with it is ignored (nothing stored). The web sheet sends it when the device says `prefers-reduced-motion: reduce`. |

* Knob `motion_dynamic_enabled` (runtime, `plans_admin.py config set motion_dynamic_enabled true`), default **false** (production); switched on for QA. While it is off a request for `dynamic` is a 400 `cap.motion.unavailable`.
* `capabilities.motion_style` = `{param, available, default: "calm", options: [{id, label, note}], reduced_motion_param}`. Clients hide the row when `available` is false.
* The choice is bound into the price token (`motion=dynamic` joins the fields key of the quote and of Create); no credit change (no paid call).
* The plan stores `motion_style: "dynamic"`; `build_timeline` writes `motion_style` and `dyn` (the beat grid) ONLY for a dynamic plan, so every calm timeline and chunk hash is byte-identical. A dynamic chunk hash also carries the grid, the dynamic render version and the chunk's start `t0`.

## 2. Slice D0 (merged): beat grid, punch-in, flash, grain, pop captions, camera moves

Files: `engine/dynamic_kit.py` (pure: curves, `BeatGrid`, shots, camera, flash, finish), `engine/dynamic_render.py` (drawing; a `Renderer` builds it only for a dynamic timeline), `common/motion_style.py` (field, knob, capabilities, price key), hooks in `renderer.py`, `timeline.py`, `plan_handler.py` (stores the plan field; picks a fast track with a beat grid by `music_pick.apply_to_plan` when the catalogue has one), `sf_launcher.py`, `quote_api.py`, `capabilities_api.py`, web `SettingsSheet.tsx` (row `Motion: Calm / Dynamic`).

* **Beat grid.** The music's beat list (R342 `plan.music.grid`) is fitted to an arithmetic grid (exact period, first beat, bar phase; least squares, so analysis jitter never moves a cut); an unsteady list (RMS above 45 ms) or no music gives the fixed 120 BPM grid (visual rhythm only). No change to the music code was needed: the R342 catalogue entries already carry `beats` and `downbeats`; only 22 new tracks have them and they are not published yet (owner publishes), so today a QA dynamic video uses the 120 BPM visual grid unless a published track has a grid.
* **Cuts on beats.** Cuts between two SILENT scenes (a montage with no narration) are snapped onto the nearest beat (at most half a beat, video length unchanged); a cut next to narration is never moved. Inside a scene, one picture is re-framed on downbeats (shots of at least 1.6 s, a new camera move each time); a gallery cuts on the beat nearest to equal shares (shots of at least 0.5 s).
* **Camera.** Four moves (push, pull, drift left, drift right, 1 to 1.1 degree roll), eased; a punch-in lands on every cut (8 percent too close, ease out expo, 0.35 s) and a 2.5 percent pulse on every downbeat; scale multiplier clamped to 1.0 to 1.35.
* **Whole pictures.** A photo (`photo_frame`, `image`, `gallery`, `photo_collage`) is shown WHOLE at its own aspect (rounded white outline, soft shadow) over a blurred dark copy of itself that moves the other way at half amplitude. `place()` shrinks the scale just enough that the whole rotated picture stays inside the frame: never cropped, no face detection (owner rule). Stock footage (`clip`) covers the frame as in calm, with the camera. The person's OWN clips are drawn exactly as calm (never warped, graded or flashed).
* **Flash.** White overlay on a cut into a dynamic scene: alpha 0.45, hard cap 0.6, decays in 0.14 s; none on the first scene, none for a scene shorter than 0.34 s; cuts are at least 0.34 s apart, so never more than 3 in any second (WCAG 2.3.1; test counts onsets in a timeline of 0.2 to 2.8 s scenes). Never under reduced motion.
* **Finish layer** (dynamic scenes only): vignette, +8 percent contrast, film grain (3 cycled tiles, sigma 4, indexed by the GLOBAL frame number so chunks match). About 6 ms at 1080x1920 (PIL C loops).
* **Pop captions** (dynamic scenes with Latin text): one to three words, upper case, heavy outline, spring pop (z 0.45), one accent colour (yellow, 12 percent larger) on the key word chosen by plain rules (digit, capitalised, longest). Drawn inside the calm caption box (same width and bottom, so the watermark logic that avoids the calm box avoids this one too, and clear of the right-hand platform strip); the layout shrinks to a floor and then cuts a single over-long word with an ellipsis, and the pop overshoot is held inside the box: text can never leave it (test with 4 aspects x long words x 7 times). Another script (CJK, Arabic, Hebrew) or a translation row keeps the calm caption style, drawn over the caption band only. NOTE: the shared text-fit module another agent is writing (`text_fit.py`) is not on main yet; pop captions use their own bounded `fit_size` (one function, `dynamic_render.fit_size`) and should switch to the shared module when it lands. `captions.py`, `headline_motion.py`, `_cards_v2.py`, `card_style.py` were NOT edited.
* **Sticker label.** A photo's title is drawn as a white sticker label (hard shadow, spring, tilt) inside the content box.
* **Calm is untouched.** `Renderer._compose` returns at its first line for a dynamic timeline only; `tests/test_calm_golden_r341.py` pins 37 frames (photo styles, image, gallery, clip, board, captions, crossfade and outro, 4 aspects) recorded BEFORE any change and re-verified after it (identical hashes).
* **Cost** (this Mac, noisy, 30 frames from 0.5 s, same timeline): 9:16 1080p calm 57 ms/frame (peak RSS 583 MB) against dynamic 70 ms (260 MB); 16:9 720p calm 72 ms (525 MB) against dynamic 43 ms (203 MB). Memory is lower in dynamic (it works at output size, no 2x supersampled canvas). `RENDER_VERSION` for calm is not bumped; dynamic has its own `dynamic_kit.VERSION` in its chunk hash.

## 2b. Slice D1 (merged): transitions and speed ramps

* **Transitions** into a dynamic scene (`dynamic_kit.transition_for`, a pure function of the scene id and place): `cut` 40 percent (hard cut and flash), `whip` 25 (0.22 s horizontal slide, 12 averaged sub-samples of motion blur, no flash), `zoom` 25 (zoom-through: the outgoing scene zooms to 2.1x, the incoming settles from 1.9x, a flash of 0.35 peaking in the middle), `glitch` 10 (three frames of red/blue channel split and jumping scanlines). A scene or a predecessor shorter than 1 s only cuts; a glitch is allowed only for the first cut of each ten-second bucket and after a scene of at least 2.8 s. A cut into a calm scene or the person's own clip keeps today's crossfade or hard cut.
* **No chunk edge ever splits a transition.** A transition runs in the first 0.22 s AFTER the cut, in the incoming scene's chunk, from the outgoing scene held at its last state, which is exactly the chunk's lead scene. Test: every frame of each kind equals the whole-video frame when rendered as chunk 2.
* **Speed ramps** (`dynamic_kit.ramp`): a time remap u(p) with a slow crawl (0.25x for the first 55 percent) and a fast eased push, u(0)=0 and u(1)=1 so the shot keeps its planned duration. Photos: every third shot of at least 1.2 s becomes a ramped push (scale up to 1.16, still whole). Stock clips: every second scene plays its footage through the ramp so that it arrives at the clip's last frame exactly when the footage would have ended at 1x (never backwards, never past the end; tested). The person's own clips are never ramped.
* **Cost** (1080x1920, other agents running): transition frames whip 64 ms, zoom 78 ms (max 111), glitch 74 ms, against 41 to 78 ms for a plain dynamic frame, for about 7 frames per cut; peak RSS of the whole test process 476 MB (calm single scene 583 MB).
* **Not done**: transition whoosh sounds (R341 decision 4, the owner's sound-effect rules, still open); camera shake and glitch beyond the three frames.
* **Photosensitivity**: flashes are unchanged (cut and glitch the normal decay, zoom one mid peak, whip none; alpha at most 0.6; cuts at least 0.34 s apart means at most 3 a second); the glitch is not a luminance flash and fires at most once per ten seconds.

## 3. Open points and decisions taken

* Dynamic is opt-in only (the picker); no default by content and no prompt words yet (R341 section 9, decision 2 recommended opt-in first). Templates may set `motion_style` softly later (add it to `templates.ACTIVE`).
* Sound effects on transitions (R341 decision 4) are not part of D0.
* The text-fit hand-off above.

## 4. Mobile spec (Android and iOS; not built in this task)

* Read `capabilities.motion_style`; show the row `Motion: Calm | Dynamic` (labels and notes from the capabilities answer; default Calm) only when `available` is true. Place it with the Sound/Music rows of the settings sheet. Mark it Experimental like the other new looks.
* Send `motion_style: "dynamic"` only when Dynamic is chosen; send nothing for Calm. If the OS reduced-motion setting is on (Android `Settings.Global.ANIMATOR_DURATION_SCALE == 0` or the accessibility "remove animations"; iOS `UIAccessibility.isReduceMotionEnabled`), send `reduced_motion: true` with it (the server then makes a calm video) and show the row as Calm with a one-line note.
* Include the field in the quote request so the price token binds it (the price does not change). A 400 `cap.motion.unavailable` means the knob went off: hide the row and retry without it.

## 5. D3 recommendation (cut-outs and depth): NOT built

Use the on-CPU matting model that already exists in the repo (`engine/matting.py`, the MediaPipe selfie segmenter run through LiteRT, which R374 made run on the Lambda for the person cut-out) FIRST: free, no paid API, no credit change, the photo stays in our account. Plan-time step per photo (mask cached next to it), then `cutout_blit` in the dynamic renderer: white outline, shadow, subject and background moving at different speeds; fall back to the whole-photo sticker (D0) when the mask score is low. Measure it on invented fixtures with known masks (IoU, halo test) before any real photos; depth parallax (Depth Anything small ONNX) only after a CPU benchmark. Leave both for later, after D0 to D2 are seen on real media.
