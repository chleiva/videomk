# Dynamic mode: what is trending in short video, and what we build first (R341, 1 Dec 2026)

Owner ask: our photo and clip collages look "ten years old". Find what is trending on TikTok, Instagram and YouTube, list what is easy, start building, and add it as a **separate DYNAMIC mode** (the current mode stays) with a more dynamic soundtrack (music is the r342-music branch; section 7 only says what the mode needs from it).
Research plus a prototype. Nothing in the product was changed. Spend: USD 0 (web search and page fetches only; no AWS, no paid model).
Prototype: `backend/scripts/r341_dynamic_proto.py` (plus the helper `r341_sheet.py`). Clips and contact sheets are not in git (see section 5).

## 1. Short answer

* **The winning grammar is simple and mostly 2D.** One new thing every beat (a cut, a punch-in, a flash, a word), a camera that is never still, big outlined words that pop one at a time, and a slightly dirty finish (grain, vignette, contrast). Almost all of it is a pure function of time and runs on our CPU renderer with no model.
* **Why ours looks old:** today each photo gets one 5 % zoom over the whole scene, a 0.7 s fade-in and a 0.4 s crossfade to the next (R330 read from `_photo_frame.py` and `renderer.py`). Nothing lands on a beat, nothing overshoots, there is no flash, no grain, no glitch, no speed change, and captions are sentence pages.
* **Recommendation:** build one `motion_style = dynamic` setting (it is the same knob R330 called `lively`; do not make two), in four slices. Slice D0 (beat grid, punch-in, flash, grain/grade, pop captions, new camera moves) is about 1 week and is where most of the visible gain is. D1 adds transitions and speed ramps, D2 adds sticker stacks and layouts, D3 adds cut-outs and depth (needs a small CPU model, later).
* **Cost:** the prototype costs about the same CPU per video second as the current photo scene (1.5 to 2.6 s of one core against 2.0 to 2.1 s; noisy laptop numbers) and under 0.65 GB of memory. No change to credits is needed on this evidence.
* **Honest verdict on the prototype** (section 5): about 60 to 70 % of the feel of a decent CapCut-style photo edit. Cuts, punch-ins, pop captions and the sticker stack read right. It is held back by the content (flat drawn pictures, no people), by a coarse whip blur and by no real sound design.

## 2. Evidence: what I could and could not establish

The public web has **few hard numbers**. Most "2026 trend" pages are tool-vendor blogs (CapCut, Opus, Submagic and similar) that sell the thing they praise. Where a number below has no solid source I mark it **E** (an engineering starting value to tune by eye, not a measurement). I did not scrape any platform and did not look at any platform's videos; this is public articles and help pages only.

| Claim | Number | Source and how read |
|---|---|---|
| Captions are the most-used feature; most are animated | 80.2 % of 13.5 M analysed clips had captions, 78.6 % word-by-word or pop-on, one or two words per beat, platform UI covers about the bottom 15 % | [Opus, editing tips (13.5 M clips)](https://www.opus.pro/blog/video-editing-tips): fetched (summarised by the fetch tool). Vendor data |
| Caption timing and style | 1 to 3 words per frame is the strict "Hormozi" style, 2 to 4 more common; caps, heavy sans, thick dark outline, one accent colour (yellow) on the active or key word; three or more colours reads as noise | [BlitzCut caption trends](https://blitzcutai.com/blog/tiktok-caption-trends-2026) fetched; [search snippets across Kapwing, Flixier, OpenClip, Submagic](https://www.kapwing.com/explore/hormozi-style-captions-template): snippets only. Sources disagree (1-3, 2-4, 4-6 words) |
| Fast cut rate | MrBeast: 38 cuts in the sampled minute (2023), 23 in 2024 = average shot 1.6 s then 2.6 s; he slowed down and views rose (many causes) | [Tubefilter](https://www.tubefilter.com/2024/03/04/mrbeast-editing-style-number-of-cuts-per-video/): fetched, a one-minute sample, small |
| Rate guidance for Shorts | cuts every 2 to 3 s is the most common advice, another says shots of 2 s or less, another says change every 5 to 7 s; zoom 20 % to hide a jump cut | [search snippets](https://www.opus.pro/blog/video-editing-tips) (Opus, FluxNote, SaturaAI): snippets only, they disagree; not measured |
| "Brainrot stack" and other styles | 2 to 3 stacked layers, cuts every 0.6 to 0.8 s, kinetic captions in three colours; Vox style: chart every 8 to 10 s; green-screen explain: context swaps side every 4 to 6 s | [Opus, 11 aesthetics](https://www.opus.pro/blog/editing-aesthetics-dominating-short-form-2026): fetched. Opinion piece, numbers are the author's |
| CapCut's own trend list | velocity edits, beat sync, glitch and flashy transitions, cinematic slow zoom, mini-vlog, template remix, aesthetic filters | [CapCut editing trends](https://www.capcut.com/help/latest-capcut-editing-trends) and [CapCut transitions](https://www.capcut.com/help/capcut-transitions): fetched, no timing numbers on either page |
| 3D zoom / photo parallax | a simulated 2.5D move: layers shifted at different speeds, the subject pushed in while the background pulls away | [CapCut 3D zoom](https://www.capcut.com/resource/capcut-3d-zoom) fetched (no numbers), [parallax templates page](https://www.capcut.com/explore/parallax-photo-effect) snippet |
| Speed ramp | make the key moment slow and the rest fast; ramping changes clip length so beats and captions must be re-aligned; the beat should land on the shot | [CapCut speed ramp guide](https://www.capcut.com/features/how-to-speed-ramp-a-video-capcut-workflow) fetched (no values); [Filmora on CapCut auto-beat](https://filmora.wondershare.com/video-editing-tips/speed-ramp-capcut.html) snippet |
| Freeze frame and outline | freeze about 1 s, white outline (duplicate the cut-out, grow it, fill white), "freeze frame + outline" is CapCut's main workflow | [CapCut freeze frames](https://www.capcut.com/resource/how-to-use-freeze-frames), [sticker-style page](https://www.capcut.com/ideas/ai-image/ai-image-for-sticker-style): snippets only |
| Grain, VHS, Y2K camcorder | grain, dust, scratches, frame jitter, light leaks, film burns; orange date stamp, soft detail, washed colour; use low opacity, keep subtle, add after the edit works, skip big grain on faces | [CapCut film grain](https://www.capcut.com/create/film-grain-overlay-human-digital-videos), [motion trends 2026](https://graphicdesignjunction.com/2026/01/video-and-motion-creative-trends-2026/), [Uppbeat](https://uppbeat.io/blog/deep-dives/millennial-summer-why-2026-is-the-year-creators-stop-chasing-perfection): snippets only |
| Photo dumps | a mixed carousel of 4 or more photos and clips, usually unedited; TikTok Photo Mode up to 35 photos; Instagram Edits now makes carousels (iOS, Oct 2026) | [Adobe photo dump](https://www.adobe.com/express/learn/blog/photo-dump) and [PetaPixel on Edits](https://petapixel.com/2026/10/07/instagram-edits-now-lets-you-make-custom-photo-and-video-carousels/): snippets only (PetaPixel gave HTTP 403 on fetch) |
| Hook and retention | person in the first 3 s: +3.6 % 3-second retention, +10.1 % 10-second (Emplifi); clear text plus physical motion in the first 2 s: up to +50 % 3-second retention (NestScale); 65 % of viewers who pass 3 s watch at least 10 s (Facebook research via Kapwing); captioned videos +12 % watch time | [Kapwing statistics](https://www.kapwing.com/resources/short-form-video-statistics-tiktok-reels-and-shorts-by-the-numbers-in-2026/) fetched; Emplifi and NestScale in a [search result list](https://nestscale.com/blog/increase-tiktok-hook-rate.html): snippets only. Secondary sources, thresholds conflict (35 %, 50 % early drop) |
| Sound effects level | effects 6 to 12 dB under voice (-12 to -6 dB against voice at -6 to -3 dB); whooshes on transitions are the common choice | snippets only (FluxNote and others) |
| Tool menus | Canva: Magic Animate; Descript and invideo: auto beat sync (paid in invideo); Submagic 35+ caption templates and keyword highlight with auto-emoji; Captions app 100+ styles; ZapCap 26+ | [search snippets](https://typito.com/blog/submagic-alternative-submagic-ai-review/) and listicles; nothing from the vendors' own docs. Weak |

What I could **not** find: any measured zoom amount, speed ramp ratio, caption font size or hook-time curve from a neutral source, and nothing on Instagram Edits' effect list (the page returned 403). The parameter values in sections 3 to 6 are therefore starting values (E), chosen from the common advice and tuned in the prototype.

How the tools package this (section 2 of the ask), in one line each: CapCut = templates where the beat grid, speed curve and transitions are pre-wired and the user drops in photos; velocity and beat sync are the most-promoted. Captions/Submagic/Opus = captions are the product (word pop, keyword colour, emoji). Descript = the edit follows the text. Canva/Adobe Express/VEED = animation presets per element plus music templates. So the "effects menu" everywhere is: speed curve, beat sync, glitch/flash/zoom/swipe transitions, caption animation styles, filters (grain, VHS, glow), stickers and cut-out outlines, 3D zoom. That is the list in section 3.

## 3. Trend list (34 techniques)

Popularity: H / M / L is my estimate from the sources in section 2 (how often named across CapCut, Opus and other 2026 pages), not a measurement. Our approach assumes the stack: CPU Lambda arm64, ffmpeg, Pillow, numpy, chunked render with stream-copy stitching, no GPU, no per-video paid model unless said.

| # | Technique | What it is | Pop. (source) | Our implementation |
|---|---|---|---|---|
| 1 | Beat-synced hard cuts | every cut on a beat of the music, shots of 1 to 3 beats | H (CapCut trends) | cut times snapped to the music's beat grid; shot length 2 beats (1.0 s at 120 BPM) for photos, 4 beats for a hero |
| 2 | Punch-in settle | the shot lands 12 to 18 % too close and eases out in about 0.4 s | H (Opus snippets: 20 % zoom hides jump cuts) | scale 1.06 + 0.16 x (1 - ease_out_expo(t / 0.4)); one affine transform per frame |
| 3 | Zoom bounce on the downbeat | quick in-out zoom on every 4th beat | H | same curve, scale pulse of 6 to 8 % on beats 1 of a bar |
| 4 | Speed ramp (velocity edit) | slow, fast, slow inside one shot; the push happens on a beat | H (CapCut, "biggest transition") | photos: remap the camera path time (prototype: 0.25x then 3x then ease out). Real clips: time-remap with ffmpeg `setpts` or decoded-frame index; mute the clip's own audio |
| 5 | Whip pan | fast sideways slide with motion blur between two shots, 0.15 to 0.25 s | H | two camera renders shifted by the eased offset, 8 to 12 sub-samples averaged for blur, only in a 6-frame window |
| 6 | Zoom-through | outgoing shot zooms 2x, flash, incoming settles from 1.9x | H | scale ramps with 5 averaged samples, midpoint flash |
| 7 | Flash cut | a white frame at 35 to 55 % that decays in about 0.15 s on a cut | H | additive white overlay, global per-frame, max 3 flashes a second |
| 8 | Glitch / RGB split | 2 to 4 frames of shifted colour channels, scanline jitter | H (CapCut glitch) | numpy channel roll of 1.5 to 2 % of the width |
| 9 | Camera shake | small random jitter for 0.2 to 0.3 s after a hit | M | affine translate and rotate from a seeded noise function (deterministic in time) |
| 10 | Rotating push / tilt | scale with 2 to 3 degrees of roll during a move | M | rotation inside the same affine call |
| 11 | Photo parallax / 3D zoom | depth-based layer move, subject pushed in, background pulled | H for photos (CapCut template page) | real: depth model (Depth Anything V2 Small ONNX, R330 A2). Cheap fake: subject-less 2-layer (blurred bigger copy behind, sharp copy in front at different scale) |
| 12 | Cut-out sticker with white outline | subject cut from the photo, white border, soft shadow | H (CapCut, Picsart) | needs a mask: on-CPU ONNX matting at plan time (R330 Slice 1). Without a mask: a white-bordered rounded photo (done in the prototype) |
| 13 | Floating polaroid / sticker stack | 3 to 5 white-bordered photos pop onto a blurred background, tilted, bobbing | H (photo dump, scrapbook) | sprites cached once, spring pop (zeta 0.5), bob of 0.8 % of height with a 2.4 s period, soft shadow |
| 14 | Photo-grid pops | 2x2 or 3x3 tiles that pop in one per beat | M | tiles composited with spring scale; geometry from `photo_layouts.py` |
| 15 | Split screen (top/bottom) and 2-3 layer stack | two clips or photos stacked, one moves | M (Opus: brainrot stack, 0.6 to 0.8 s cuts) | two cover-fit views composited; each with its own camera |
| 16 | Picture-in-picture | small second view in a corner or circle | M | masked paste, spring entrance |
| 17 | Kinetic word captions | one or two words at a time, spring pop, 1 to 3 words | H (80 % of clips, Opus) | word times already come from speech alignment; a new caption style `pop` |
| 18 | Emphasis word colour / size | the key word turns yellow and is 10 to 15 % bigger, slight tilt | H | emphasis by code rules (numbers, capitalised words, the planner's keywords if any, longest content word); one accent colour only |
| 19 | Heavy outlined type | all caps, black outline of 10 to 12 % of the font size | H | Pillow `stroke_width`; Inter Bold is in the repo (Latin only; non-Latin keeps the current style) |
| 20 | Caption emoji / auto-emoji | an emoji beside a keyword | M (Submagic) | needs an emoji font and licence check; low priority |
| 21 | Hook in the first 1 to 3 s | big text plus motion in the first second | H (Emplifi, NestScale, Kapwing) | opening beat gets the biggest punch-in, the title word on beat 0, no fade-in from black |
| 22 | Count-up callouts | a number counts up with a pop | M | exists (1.5 s counters); give it a spring and a sticker plate |
| 23 | Sticker pill / label | white pill with outline and hard shadow | M | R330 `motion_kit` (E) |
| 24 | Freeze frame with outline | a clip freezes ~1 s, the subject gets a white outline | M (CapCut workflow) | freeze is easy (hold a frame); the outline needs a mask (as 12) |
| 25 | Film grain | low-opacity noise on every frame | H (CapCut, 2026 nostalgia pieces) | 3 cycled uint8 tiles, sigma 4 to 6, **index by the global frame number** so chunks match |
| 26 | Vignette and light grade | darker corners, contrast +10 % | M | one precomputed layer and one LUT (about 3 ms per frame) |
| 27 | VHS / Y2K camcorder look | washed colour, date stamp, tracking lines | M (trend pieces, snippets) | optional look; date stamp text, scanline offsets; keep off by default |
| 28 | Glow / bloom | blurred bright layer added back | M | half-size blur, add; about 8 ms per frame at 720p |
| 29 | Light leaks / film burn overlays | warm colour wash on a cut | M | procedural gradients, no asset licence issue |
| 30 | Sound-effect hits (whoosh, shutter, impact) | short sounds on transitions | H generally; ours are limited by the owner's rule | only the six non-tonal synth effects, event-driven (on a transition or a photo), never on every beat (MUSIC.md backlog rules) |
| 31 | Slow-motion hold with blur | slow-mo plus blur on a key moment | M (CapCut) | for clips: `setpts` and frame blend; for photos: slow the camera and add blur |
| 32 | Template remix / auto sync | one tap puts media on a beat grid | H (CapCut) | this is the dynamic mode itself: the director lays the media on the grid |
| 33 | Mini-vlog / day-in-my-life captions and lower thirds | text plus voiceover over clips | M | exists in part (lower thirds, recording-led edit); no new work |
| 34 | Colour themes (butter yellow, Y2K chrome, "clean girl") | a trending palette and type | L to M | theme data, not code; later |

## 4. Ranked build list

Effort: S = a day or two, M = about a week, L = several weeks. Gain 1 to 5 = visible difference in a photo/clip montage (my judgement after the prototype). Render cost = extra CPU per video minute on one core, from the prototype's per-frame times (laptop, noisy, estimate only). Risk = what could go wrong. **EASY = S, no model, low risk.**

| Rank | Effect (list #) | Effort | Gain | Extra render cost per video minute | Risk (legibility, memory, stitch) | Model | Easy? |
|---|---|---|---|---|---|---|---|
| 1 | Beat grid + beat-synced cuts (1, 32) | M | 5 | none | stitch: chunk edges must fall on cuts; the beat grid must come from the music | no | no, but the core |
| 2 | Punch-in settle and downbeat pulse (2, 3) | S | 5 | about 1 to 2 s | none; cap scale at 1.35 so photos stay sharp | no | EASY |
| 3 | Pop captions with emphasis (17, 18, 19) | S to M | 5 | about 2 to 4 s | legibility: keep out of the bottom 15 % and the right strip; Latin only for the outline font | no | EASY |
| 4 | Grain, vignette, grade (25, 26) | S | 3 | about 3 to 5 s | grain must use the global frame index; no big grain on faces | no | EASY |
| 5 | Flash on cuts (7) | S | 3 | about 0 | **photosensitivity**: at most 3 flashes a second, alpha at most 0.6, none for reduced motion | no | EASY |
| 6 | New camera moves: alternate push, pull, drift, 2 to 3 degree roll (10) | S | 4 | about 1 s | none | no | EASY |
| 7 | Whip pan and zoom-through (5, 6) | M | 4 | about 2 to 4 s (only a few frames, 5 to 11 renders each) | stitch: both shots needed across a chunk edge, so cut chunks at the shot before the transition | no | medium |
| 8 | Glitch RGB split (8) and shake (9) | S | 2 | about 0 | use rarely, maybe once per 10 s; risky for photosensitive viewers | no | EASY |
| 9 | Speed ramp (4) | M | 4 | photos about 0; clips: re-encode decode cost per clip | audio must be re-timed, captions and cuts re-aligned (CapCut's own warning) | no | medium |
| 10 | Floating sticker / polaroid stack (13, 23) | M | 4 | about 3 to 5 s | covers captions if not placed well; memory low (sprites cached) | no | medium |
| 11 | Split screen, 2-layer stack, PIP (15, 16) | M | 3 | about 2 s | legibility of two moving views; do not use for a person's own recording | no | medium |
| 12 | Photo-grid pops (14) | S to M | 3 | about 2 s | none | no | medium |
| 13 | Count-up callouts with spring (22) | S | 2 | about 0 | none | no | EASY |
| 14 | Sound hits on transitions (30) | S | 3 | none (audio) | the owner's SFX rules: only non-tonal, event-driven, at most a few a minute | no | EASY |
| 15 | Glow, light leaks, VHS date stamp (27, 28, 29) | S to M | 2 | about 4 to 8 s | taste; off by default | no | medium |
| 16 | Cut-out sticker outline, freeze-frame outline (12, 24) | L | 5 | plan-time about 1 to 3 s per photo (R330 estimate) plus blit | quality on hair and groups; fall back to the card | **yes**, small on-CPU ONNX | no |
| 17 | Depth parallax / 3D zoom (11) | L | 5 | plan-time model run per photo, not yet measured | edge artefacts; needs a CPU benchmark first (R330) | **yes** | no |
| 18 | Emoji, trend palettes (20, 34) | S | 1 | none | licence of an emoji font | no | low value |

The six EASY effects (2, 3, 4, 5, 6, plus 13/14) alone are the whole prototype minus the transitions; together with the beat grid they are Slice D0.

## 5. First prototype (local, USD 0, invented content)

What: `backend/scripts/r341_dynamic_proto.py`. Six pictures drawn with Pillow (sun and hills, city blocks, waves and a sail, abstract bubbles; no people, no real places), assembled into an 8 s clip at 120 BPM (beat = 0.5 s, 16 beats), 30 fps, 240 frames, in 9:16 (720x1280) and 16:9 (1280x720), with a plain click track so the sync is audible (not product music). Effects used: beat-synced cuts (shots of 1, 2, 3 and 3 beats), punch-in settle on every cut, a speed ramp on beat 5 to 8, a whip pan at beat 8, a zoom-through at beat 10, a 2-frame RGB-split glitch at beat 3, one-word spring captions with yellow emphasis, flash on cuts, grain, vignette and contrast, and a final floating white-border photo stack (three photos popping on beats 12, 13 and 14). Baseline: the same six images through the **engine's own** `_photo_frame.draw_frame` (polaroid, matte, tilted, pinned styles on the blurred backdrop, 0.4 s crossfades), so the comparison is with the real current look.

Files (scratchpad, 12 MB in total): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r341/` contains `dyn_916.mp4`, `dyn_169.mp4`, `base_916.mp4`, `base_169.mp4`, `sheet_dyn_916.jpg`, `sheet_base_916.jpg`, `sheet_dyn_169.jpg`, `sheet_base_169.jpg`, `whip_916.jpg`.

Measured (this Mac, Apple Silicon, other agents running, so about +-30 % noise; the last full run):

| | Per frame (mean / p95) | CPU s per video second | Peak memory (process) |
|---|---|---|---|
| Dynamic 9:16 | 59 to 86 ms / 104 to 208 ms | 1.7 to 2.6 | 390 to 500 MB |
| Dynamic 16:9 | 49 to 87 ms / 86 to 234 ms | 1.5 to 2.6 | 440 to 620 MB |
| Current style, 9:16 (engine) | 70 ms / 190 ms | 2.1 | about 1.4 GB (the engine's 2x supersampled 1080x1920 canvas; measured in the same process, so it is an upper bound) |
| Current style, 16:9 (engine) | 66 ms / 169 ms | 2.0 | about 1.4 GB |

Reading it: the dynamic frame is not more expensive than today's photo scene, because it works on one frame-sized image per frame with no 2x supersampling (the engine canvas is drawn at 2x and reduced). The heavy frames are the transitions (5 to 11 camera renders averaged) and the first-use caches; they last about 12 frames in 8 s. Scaled to a 60 s video that is about 100 to 160 core-seconds, split across chunk Lambdas. Not measured: ARM Lambda speed, 1080p, the real timeline, real photos (larger decode), real clips.

**Honest verdict.** Looking at the stills and the contact sheets:

* What reads right: hard cuts on the beat with a different framing each time; the punch-in settle (every shot "lands"); the caption pop with the yellow word and heavy outline looks like current short video; the white-border sticker stack with the tilt and shadow looks like a photo-dump scene; grain, vignette and contrast give the shots a slightly filmic finish; the zoom-through and the speed ramp feel like a velocity edit.
* Against the baseline: the baseline is calm and tidy, but one polaroid per scene, faded in and out, is exactly the "ten years ago" feel the owner described. The dynamic clip is clearly closer to current social video.
* What is still weak: (1) my content is flat drawn pictures, so punch-ins show gradients rather than faces and subjects, so I cannot judge face crops; (2) the whip blur is 11 averaged copies and shows banding on the windows of the city picture; it needs more samples or a smoothing pass; (3) the final stack's last caption overlaps a photo (placement rule needed); (4) no real sound design; (5) there is no cut-out, depth or real 3D, which the best edits use for their "wow" frames; (6) a one-colour caption look is safe but not distinctive.
* Score: about 60 to 70 % of a decent CapCut-template photo edit on rhythm and feel, about 30 % of the best creator edits (they have cut-outs, depth and hand-timed sound).

## 6. Mode design

**One setting, `motion_style`: `calm` or `dynamic`.** R330 proposed the same knob with the value `lively`. Recommendation: one knob, the owner's word (`dynamic`), and R330's spring kit (pop-in, grain, sticker pill) is part of Slice D0 and shared. `calm` stays byte-identical to today (the owner likes the current mode).

**How the director chooses it** (all in code, **no new planner or writer prompt rules**):

1. The form's choice always wins (a picker "Style: Calm or Dynamic", stored next to `look`, `theme`).
2. Plain words in the prompt through the existing wish parser (the way `background_wish.py` works): "dynamic, fast, punchy, energetic, hype, TikTok style, reel, trailer" turn it on; "calm, slow, gentle, serious, documentary" turn it off. The planner is never asked for it.
3. Otherwise a deterministic default by content and format: `dynamic` for a collage or montage of the person's own photos and clips (4 or more media items, no long narration blocks) and for short vertical or square formats (9:16, 1:1, 4:5) made mainly of photos and clips; `calm` for everything else (long explainers, research videos, 16:9 over 3 minutes).
4. Reduced motion (the app's accessibility setting, when present) forces `calm`.

**Where it applies:** photo scenes, clip scenes, gallery/collage scenes, titles and captions of those scenes, and the transitions between scenes. Beat grid and music energy come from the music (section 7).

**Interactions:**

| Other mode | Rule |
|---|---|
| Calm | the default today, untouched; dynamic only when chosen or defaulted by the rules above |
| Recording-led edits (R314, R328) | never warp, zoom beyond a fill, speed up or flash a person's own recording; the person's footage stays whole. Dynamic may style only the inserted titles, cutaway cards and captions (pop captions are allowed, the director's own caption rules still hold) |
| Sketchboard | keeps its hand-drawn motion; dynamic may add only the entrance pop and the music energy, no grain, glitch or flash on the board (I could not read `SKETCHBOARD_DESIGN_REVIEW_R324.md`: it is not on main in this checkout; confirm against it) |
| Cartoon (R274, R306) | cartoon cast only when the style is picked or asked in the prompt; cartoon scenes keep their rigged motion and never take whip, glitch or speed ramp; the dynamic cut rhythm and captions may apply around them |
| Educational long video | default `calm`; the person can still pick `dynamic` |

**Hard rules in code (testable without a model):** cuts land on the beat grid within one frame; scale stays between 1.0 and 1.35; flash alpha at most 0.6 and at most 3 flashes in any second (WCAG's general 3-flash threshold, from general knowledge, not fetched); captions stay out of the bottom 15 % and the platform button strip; every frame is a pure function of global time (identical across chunk boundaries, grain by global frame number); no effect starts less than 0.5 s into a person's own recording.

**Stitching:** hard cuts and punch-ins are free. Whip pan and zoom-through need both neighbouring shots, so the chunk planner should place chunk edges at the cut after a transition (or reuse the existing "lead scene" mechanism of the crossfade).

**Credits:** none of Slices D0 to D2 add a paid call; no change to credits is expected. D3 (cut-outs, depth) adds plan-time CPU only if the model runs on our Lambda.

## 7. What the dynamic mode needs from the music (r342-music owns the music)

* **Tempo:** 100 to 135 BPM for photo montages (120 is the sweet spot: a 0.5 s beat gives 1 s photo shots); 128 to 140 for a "hype" feel; stay out of half-time ballads. The tempo must be **exact and reported** (no random +-6 % without telling the renderer, which today's synth does).
* **Beat grid:** the music hands the renderer `{"bpm": n, "first_beat_s": t, "downbeats": [..]}` (or a list of beat times). The director snaps cuts to beats, big moves (zoom-through, flash, sticker stack) to downbeats (every 4th beat), and a "drop" (the biggest move) to the first beat after a build. Cuts must not drift when music is looped or cross-faded.
* **Energy:** 4 to 5 of 5, a kick present from the first beat (no 4 bar ambient intro, because the hook is in the first second), a short build and a drop at 40 to 60 % of the video, and an ending that lands on a bar. Under speech, the existing side-chain ducking applies.
* **Structure:** 8 or 16 bar sections so a video of any length can end on a bar; sections of equal length so the beat grid is a pure function of time.
* **Sound effects:** only the six non-tonal effects, on events (a whip, a zoom-through, a photo landing), as the owner's rules in `docs/MUSIC.md` require; never one per beat.
* **User-supplied or video-clip audio:** out of scope; if wanted later, detect onsets with numpy (no model).

## 8. Slices

| Slice | Content | Effort | Needs | Tests (no model) |
|---|---|---|---|---|
| **D0** (about a week) | `engine/dynamic_kit.py`: beat grid, shot planner (shots of 1 to 4 beats from the number of media items), punch-in settle, downbeat pulse, camera moves (push, pull, drift, roll), flash, grain/vignette/grade as a final layer, pop captions with emphasis, spring curve; the `motion_style` setting, wish parser words, defaults; bump `RENDER_VERSION` | M | a beat grid from the music (can start with a fixed 120 BPM grid) | cut on beat within one frame; scale bounds; flash rate; caption safe zone; frame equality across chunks; calm output byte-identical |
| **D1** (about a week) | whip pan, zoom-through, glitch, shake; speed ramp for photos and real clips; whoosh events | M | the SFX rules; chunk-edge placement | transition frames identical across a chunk edge; the ramp's total duration equals the clip's planned duration |
| **D2** (about a week) | sticker / polaroid stack, photo grid pops, split screen and PIP for clips, count-up plates, sticker pill | M | R330's motion kit if built first | layout stays in the safe box; sprites cached |
| **D3** (several weeks, later) | cut-out stickers with outline, freeze-frame outline, depth parallax | L | small on-CPU ONNX model; a benchmark first | mask score fallback to the card |
| Later | Y2K/VHS looks, light leaks, emoji, trend palettes | S to M | licences | per look |

Order I would take: D0, then look at real videos with the owner, then D1, D2. D3 only after D0 to D2 are seen on real media.

## 9. Open owner decisions

1. **One knob, named `dynamic`** (and R330's `lively` folded into it)? Recommended yes.
2. **Default by code for collages and vertical photo videos, or opt-in only** at first? Recommended: opt-in through the form and prompt words for the first release, default on after a look at real videos.
3. **Flash and glitch** are strong but can bother photosensitive viewers: ship with the 3-per-second cap and off under reduced motion; are you comfortable with that?
4. **Sound effects:** may transition whooshes (non-tonal, event-driven) return in dynamic mode only, within your 25 Nov rules?
5. **Slice D3 (cut-outs and depth):** on-CPU model in our account (private, free, imperfect on hair) or a paid API (about USD 0.07 per image per R330's unverified snippet, which would need a credits change)?
6. **Beat grid contract with the music** (section 7): confirm with the r342-music work before D0 starts.
7. **Live test:** I propose none. If you want one real video through the finished D0, cost about the usual render only (no model), and I would need a saved plan from QA.
8. Sketchboard review doc `SKETCHBOARD_DESIGN_REVIEW_R324.md` was not on main in this checkout; please point me to its branch if its rules differ from the table in section 6.

## 10. Sources

Fetched (read through the fetch tool's summary, not the raw page): [Opus 11 editing aesthetics](https://www.opus.pro/blog/editing-aesthetics-dominating-short-form-2026), [Opus video editing tips (13.5 M clips)](https://www.opus.pro/blog/video-editing-tips), [BlitzCut caption trends](https://blitzcutai.com/blog/tiktok-caption-trends-2026), [CapCut latest editing trends](https://www.capcut.com/help/latest-capcut-editing-trends), [CapCut transitions](https://www.capcut.com/help/capcut-transitions), [CapCut 3D zoom](https://www.capcut.com/resource/capcut-3d-zoom), [CapCut speed ramp workflow](https://www.capcut.com/features/how-to-speed-ramp-a-video-capcut-workflow), [Kapwing short-form statistics 2026](https://www.kapwing.com/resources/short-form-video-statistics-tiktok-reels-and-shorts-by-the-numbers-in-2026/), [Tubefilter on MrBeast cuts](https://www.tubefilter.com/2024/03/04/mrbeast-editing-style-number-of-cuts-per-video/). Failed: [PetaPixel on Instagram Edits carousels](https://petapixel.com/2026/10/07/instagram-edits-now-lets-you-make-custom-photo-and-video-carousels/) (HTTP 403).
Search snippets only (not verified in the pages): [Opus 2026 trends](https://opus.pro/blog/short-form-video-trends-reshaping-creator-marketing-2026), [CapCut parallax templates](https://www.capcut.com/explore/parallax-photo-effect), [CapCut freeze frames](https://www.capcut.com/resource/how-to-use-freeze-frames), [CapCut sticker style](https://www.capcut.com/ideas/ai-image/ai-image-for-sticker-style), [CapCut film grain](https://www.capcut.com/create/film-grain-overlay-human-digital-videos), [Graphic Design Junction motion trends 2026](https://graphicdesignjunction.com/2026/01/video-and-motion-creative-trends-2026/), [Uppbeat](https://uppbeat.io/blog/deep-dives/millennial-summer-why-2026-is-the-year-creators-stop-chasing-perfection), [Adobe photo dump](https://www.adobe.com/express/learn/blog/photo-dump), [Kapwing Hormozi captions](https://www.kapwing.com/explore/hormozi-style-captions-template), [NestScale hook rate](https://nestscale.com/blog/increase-tiktok-hook-rate.html), [Filmora CapCut speed ramp](https://filmora.wondershare.com/video-editing-tips/speed-ramp-capcut.html), [Typito Submagic alternatives](https://typito.com/blog/submagic-alternative-submagic-ai-review/).
Internal: `docs/MOTION_DEPTH_RESEARCH_R330.md` and `backend/scripts/r330_motion_proto.py` (branch r330-motion-research, read with `git show`), `docs/MUSIC.md`, `docs/EDIT_DIRECTOR_R328.md`, `backend/lambdas/engine/` (`scenes/elements/_photo_frame.py`, `easing.py`, `frame.py`, `renderer.py`, `art_direction.py`).
