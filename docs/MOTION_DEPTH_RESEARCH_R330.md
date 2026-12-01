# Living objects, motion and depth: research (R330, 1 Dec 2026)

Owner asked: can our photos and objects feel like the YouTube "2026 Recap" story (objects that tilt and breathe in place, bubbles that pop, bold stickers, grain, movement every beat)?
Research only. Nothing in the product was changed. Spend: USD 0 (no AWS call, no paid model call, web search only).
Prototype: `backend/scripts/r330_motion_proto.py` (invented orb, Pillow + numpy + ffmpeg). Media (not in git, on the lead's scratchpad): `.../scratchpad/r330/media/` (`r330_slice0.mp4`, `r330_kenburns.mp4`, `r330_contact_sheet.jpg`).

## 1. Short answer

* The look is mostly NOT 3D. It is a small set of motion rules applied to every object: spring pop-in with overshoot, a slow tilt and breath that never stops, a moving highlight, a soft shadow, grain and sparkle on a busy background, and a new object every beat.
* We can get about 60 to 70 % of the feel for photos and cards with **no new model**, in our own Python renderer, for a few US cents per video. This is Slice 0.
* The real "object that exists in 3D" part needs either a cut-out (Slice 1, small on-CPU model, still cheap) or pre-made 3D art (Slice 2, an art and library job, not a render-engine job). Generative video/3D is not worth it now.
* Recommendation: build Slice 0 first, on the photo scenes of a story and the title/cover card, behind one setting `motion_style` (`calm` today, `lively` new).

## 2. What the engine does today (read from the code)

| Area | What it does now | Where |
|---|---|---|
| Frame pipeline | Every frame is drawn from scratch by Pillow (a `Canvas` with 2x supersampling), pure function of scene time `lt`, piped to ffmpeg; chunks render in parallel on Lambda (arm64) | `engine/canvas.py`, `renderer.py`, `timeline.py` |
| Photos | `photo_frame`: polaroid, matte, tilted-with-tape, film, pinned-on-cork over a blurred dark copy of the same photo. Motion: a **5 % zoom over the whole scene** (ease-in-out) and a 0.7 s fade-in with a 36 px rise (ease-out-cubic). Resting tilt is a fixed angle (-3.6 to +1.8 degrees), no perspective, no breathing | `scenes/elements/_photo_frame.py` (`ZOOM = 0.05`) |
| Collages | Filmstrips and strips drift +-26 to 70 px linearly with the scene; frames "light up" | `_photo_collage.py` |
| Text | Headlines: one 0.5 s smoothstep fade with a small rise (25 % of font size, max 36 px), fixed curve, never waits for the voice. Lists, cards and keywords use ease-out-cubic (0.4 to 0.6 s) and ease-in-out; counters count up 1.5 s | `headline_motion.py`, `scenes/list_scenes.py`, `easing.py` |
| Easing library | `ease_out_cubic`, `ease_in_out_cubic`, `ease_out_back` (exists, overshoot 1.4), `ease_out_expo`, `smoothstep`. `ease_out_back` is barely used | `easing.py` |
| Transitions | 0.4 s crossfade between scenes (or none); 0.7 s outro fade | `renderer.py` |
| Backgrounds | Procedural animated backgrounds (gas, smoke, lava, aurora, mesh, bokeh), seamless loops, computed on a 360 px grid and enlarged. Prototype status, not used by any scene yet | `bg_animated.py`, `docs/BACKGROUNDS_ANIMATED.md` |
| Vector scenes | Layers with `rotate`, `wiggle`, `bob`, `drift`, `flicker`, `twinkle`, `rise` tags, affine parallax push per layer. This is the closest thing to "alive objects" and it works on drawn art, not photos | `vector_motion.py`, `vector_scene.py` |
| Cartoon | Rigged characters, gesture phases, breath, blinks | `character_gestures.py`, `docs/CARTOON_LAYOUT_AND_MOTION_2026-12-01.md` |
| Recording-led edit | Cutaways and titles use `ease_out_cubic` appear (0.18 s); fill vs fit, no extra motion | `recording_render.py` |
| Cover | Static composed image (art + title + ribbon) | `cover.py` |
| Not present | No cut-out or depth model anywhere in the repo (searched: rembg, onnx, matting, depth); no perspective warp; no sheen, grain, sparkle, drop shadow that moves; no spring curve | |

Layer facts (`backend/layers/engine_deps/requirements.txt`): numpy 1.26.4, Pillow 10.4.0, ffmpeg 7.0.2 via imageio-ffmpeg. No onnxruntime, no OpenCV. Chunk functions: HD 4,096 MB, 4K 10,240 MB, arm64 (`docs/RENDER_RIGHTSIZE_2026-11-30.md`; measured max 2.7 GB HD, 4.9 GB 4K).

So today's feel: calm, correct, a little static. One slow zoom per photo, one fade-in per object, nothing stays alive after it lands. That is exactly the gap to the reference.

## 3. How this style is made professionally

Sources: S = read in full or fetched; (snip) = search snippet only, not verified in the page.

* The "3D" objects are rendered in Cinema 4D or Blender (soft, glossy, inflated shapes, soft area lights, depth of field), then animated with **small loops**: a turntable micro-rotation of a few degrees back and forth, a slow bob, and often a looping highlight. They are then composed in After Effects with the 2D layer (stickers, type, bubbles, grain). The objects stay in place; life comes from tiny continuous motion plus one strong entrance. (General practice; I found no single authoritative source for the exact YouTube pipeline, so treat the pipeline as inference from the visible result.)
* Disney's 12 principles adapted to UI (IBM Design Language classic principles, ixdf, Toptal; all search snippets (snip), the IBM page itself did not load): squash and stretch must keep volume (stretch = thinner), secondary action supports the main one, **overshoot and settle is what a spring gives that a plain easing curve does not** ([userinterface.wiki 12 principles](https://mintlify.com/raphaelsalaja/userinterface-wiki/animation/12-principles-of-animation) (snip)). IBM warns to stay restrained for UI; a story recap is entertainment, so it can go further.
* Stagger: supporting elements 40 to 80 ms apart; 200 ms or more makes a list slow (snip, Morningstar/UI guides in the same search).
* Springs: Apple documents damping ratio 1 = no oscillation, lower = more ([UIKit docs](https://developer.apple.com/documentation/uikit/uispringtimingparameters.md) (snip)). From the standard second-order step response, overshoot = exp(-z*pi / sqrt(1 - z^2)): **z 0.6 gives about 9.5 %, z 0.5 about 16 %, z 0.45 about 20 %, z 0.8 about 1.5 %** (my calculation, checked by the prototype curve). Pop-ins in this style sit around z 0.4 to 0.55 (10 to 20 % overshoot); a settle of 0.5 to 0.7 s.
* Remotion, Lottie, Rive: Remotion renders React in headless Chromium and has Lambda rendering, listed "from USD 0.01 per minute" on a 2 GB arm64 warm function, compute only ([Remotion Lambda cost example](https://www.remotion.dev/docs/lambda/cost-example) (snip), [compare-ssr](https://www.remotion.dev/docs/compare-ssr) read in full: it needs Chromium, ships limited codecs on Lambda). Lottie is a playback format, not a video renderer (snip). I found no source for Rive server-side video.
* Stories pacing: I could not find an authoritative page (search returned only code libraries). What I can say from the segmented-bar pattern itself: one bar segment is one content unit, so one beat per segment and a new object every beat is the format. Our own value: a beat of 2.5 to 4 s.

Parameters I propose (starting values, tuned by eye in the prototype, not measured from the reference):

| Move | Duration | Curve | Amount |
|---|---|---|---|
| Object pop-in | 0.5 to 0.7 s settle | spring z 0.45 to 0.55 | 10 to 20 % overshoot, starts at 0, small roll -5 degrees to 0 |
| Bubble pop | 0.35 to 0.5 s | spring z 0.4 | 20 % overshoot, then drift 90 to 150 px up over 2.5 s with a 8 px sine bob |
| Sticker caption | 0.4 s | spring z 0.5 | rotate -3 degrees, settle wobble +-0.6 degrees |
| Micro-rotation (turntable feel) | continuous, 2.2 to 3 s period | sine | yaw +-6 to 8 degrees, pitch +-3 degrees, roll +-2 degrees |
| Breathing | 2.4 s period | sine | scale +-2.2 %, vertical +-6 px, shadow follows |
| Sheen sweep | 0.7 s, once per beat, delayed 0.5 s after landing | smoothstep | diagonal soft band, 55 % white, clipped to the object |
| Stagger between objects | 80 to 250 ms | | one hero first, then helpers |
| Grain | every frame | | sigma 4 to 6 of 255, 3 cycled tiles |

## 4. How to get the same feel with our constraints

Quality = closeness to the reference feel. Cost = render and build. Risk = what could go wrong.

| Option | What it is | Quality | Cost | Risk | Fits our path? |
|---|---|---|---|---|---|
| **A0. Motion only** (Slice 0): spring pop, micro-rotation by perspective warp, breath, shadow, sheen, grain, sparkles, bubbles, rays, checker | Pure Python, on photos as they are (a card, a framed photo, a plaque) | Good for flat cards and plaques (60 to 70 %); a sphere or irregular shape reads less (see section 6) | Per second of video about 1.2 to 1.5 s CPU for the whole busy scene in the prototype (section 6); a few US cents per minute | Very low. Deterministic, pure function of `lt` | Yes, same Canvas path |
| A1. Cut-out of the subject (rembg-style on-CPU ONNX) | Mask the main subject, give it a white sticker outline, shadow, depth blur of the original background; layered motion (subject vs background move differently) | Large jump for people and objects photos (the "sticker/cut-out" look) | Model once per photo at plan time, not per frame: about 1 to 3 s CPU per photo (estimate; the only number I found is 2.5 s for u2net in a browser, not Lambda (snip)); well under USD 0.001 per photo | Medium. Quality on messy family photos (hair, groups); needs onnxruntime layer, model in S3 or the layer; privacy better than any API because it stays in our account | New step before render; mask cached next to the photo |
| A1b. Cut-out via Bedrock | Stability "Remove Background" about USD 0.07 per image (marketplace listing snippet, unverified; model card has no price). Nova Canvas background removal exists, but one aggregator says the model retired 2026-09-30 (unverified) | Same or better edges | 20 photos = USD 1.40 per video: too much without a credits change | Photos go to a provider (consent list), approval needed, availability unverified | Easy, but the cost rule makes it a no for default |
| A2. Depth-estimated parallax (2.5D) | Depth Anything V2 Small, 24.8 M parameters (read the official repo list; ONNX exports exist; license for Small is Apache-2.0 per the Hugging Face pages (snip)). Displace layers by depth for parallax and depth blur | Strong "photo comes alive" feel; artefacts at edges when the camera move is large | Needs a depth map per photo: I found no published CPU latency for ONNX (only phone NPUs). Estimate 1 to 5 s per photo on a Lambda CPU (unmeasured). Per-frame warp then 50 to 150 ms at 720x1280 | Medium to high: stretched edges, inpainting of the gaps, one more model layer (about 100 MB), needs a measured benchmark before any commitment | New plan-time step, depth map cached; per-frame cost like Slice 0 plus a displacement pass |
| B. Procedural object cards: sticker outline, gloss, orbiting sparkles, blob bubbles | The pure-Python half of the reference (bubbles, calendar tabs, sticker pills) | High for the 2D elements of the reference; these are the majority of the screen | Same as A0 | Low | Yes |
| C1. Pre-rendered turntable sprites / short loops of a library of 3D objects (Blender made on our side once) | Render a few dozen objects once (Cycles CPU with denoise or Eevee; times vary 18 s to minutes per frame (snip, forum and vendor numbers)); ship as image sequences or alpha webm | Highest fidelity for "objects" (stars, trophies, calendars, hearts, arrows) | Zero at render time beyond blitting a sprite per frame (cheap, like a photo); build is a one-off art job | Content and license, no per-user content (a library object cannot be the user's photo); storage 20 to 60 MB per object at HD | Fits: a sprite blitter, like `_photo_kit.blit` |
| C2. Blender or three.js at render time | Headless Blender in a container Lambda, or WebGL in headless Chromium | High, can use the user's photo as a texture on a 3D card | Heavy: container image 1 GB+, no GPU, Chromium on Lambda is the Remotion route (compare-ssr), software GL is slow, memory unproven | High, and a second render engine to maintain | Poor fit: do not do now |
| C3. Lottie, Rive, After Effects | Designer-made vector animation | Excellent for bubbles, tabs, stickers | Lottie has no server video renderer in our stack (snip); needs a renderer (e.g. rlottie or Chromium) | Another dependency and an asset pipeline; designer time | Possible later for the sticker pack, not for photos |
| D. Generative image-to-video or image-to-3D | Bedrock video models | Unpredictable on faces and families; inconsistent per photo; the owner wants OUR photos | Nova Reel about USD 0.08 per second (third-party summary) and one source says it retired 2026-09-30; Luma Ray2 on Bedrock about USD 1.50 per second (same summary, unverified); `docs/CLIPS.md` earlier found Nova Reel not listed for our QA account | Cost per video of several dollars, identity drift, consent, spend rules in AGENTS.md. **Not called, not recommended.** | No |
| E. Typography and stickers | Kinetic type, pill and oval labels with outlines, heavy sans, offset hard shadow | High and cheap; this is the most recognisable part of the reference | Same as A0; fonts: Inter Bold is already in the repo | Low; needs a non-Latin check (Arabic, CJK fonts) since the pill is drawn around measured text | Yes: lower thirds, date chips and captions already use `Canvas.text` |

## 5. Which scenes get the upgrade first

Ordered by visible gain per effort for the owner's example (a vertical story):

| # | Scene | Gain | Effort | Why |
|---|---|---|---|---|
| 1 | Photos in a story (`photo_frame`, collage) | Highest | S to M | Today one 5 % zoom. Add spring entrance with micro-rotation, breath, soft moving shadow, sheen once per beat, sticker label, grain. The frame sprite already exists, so the change is in the draw function and `blit` (add warp). |
| 2 | Title / cover card | High | S | Text enters, then everything stays still. A hero element plus bubbles/sparkles and a spring title gives the "opener". The cover image (`cover.py`) stays static (it is a poster); the animated title card follows. |
| 3 | Lists, charts, timelines | High (owner said plain) | M | They already stagger with ease-out-cubic. Change the curve to a spring with small overshoot, add a stagger of 80 to 120 ms, number chips as stickers, bars that overshoot 5 to 8 %. No new asset. |
| 4 | End card | Medium | S | Same kit as the title card. |
| 5 | Sketchboard cover | Medium | S | Pop-in and a sticker label on the cover; the hand-drawn look must keep its own style, so only the entrance and label. |
| 6 | Recording-led cutaway inserts and titles | Low to medium | S | The person's own recording must stay whole and calm (R314). Only the titles and inserts get the spring and sticker pill; never move or warp the recording itself. |

## 6. Prototype (Slice 0 recipe on one invented object)

Script `backend/scripts/r330_motion_proto.py`. Content: an orb with a star drawn in code, bubbles, a pill saying "Your best year". 3 s, 720x1280, 30 fps, 90 frames, Mac laptop (Apple Silicon, other agents running, so times vary by about +-20 %).

Measured on this Mac (two runs):

| | Per frame | Per second of video | Notes |
|---|---|---|---|
| Slice 0 scene | 41 to 50 ms mean (p95 54 to 82 ms) | 1.2 to 1.5 s CPU | whole busy scene: gradient, checker, rays, bokeh, shadow, warped object, sheen, 4 bubbles, 5 sparkles, pill, bars, grain |
| Plain Ken Burns of the same image | 5.6 to 7 ms | 0.17 to 0.21 s | one resize and crop |
| Asset build, once | 0.3 s | | |
| Peak memory | 770 MB for the script (it keeps the 90 raw frames in memory to encode them; streaming is about 210 MB working set) | | |

Reading it: about 7x a Ken Burns, but still under real time on one core (the largest cost is full-frame float32 math for rays, vignette and grain on 720x1280; moving those to precomputed uint8 layers or a half-size grid, as `bg_animated.py` already does, should halve it, an estimate not yet tried). Cost estimate: a 60 s video at 30 fps is 60 to 90 s of single-core CPU, split over chunk Lambdas. On arm64 at 4 GB, 90 s x 4 GB = 360 GB-s, about USD 0.005 at the public arm64 price of about USD 0.0000133 per GB-s (my basis; the real figure includes the existing scene cost too). So Slice 0 adds cents, not dollars, per video. Note the engine draws at 2x supersampling, which would roughly double or triple the numbers for a 1080p vertical video; measure again inside the real renderer before promising.

Honest look at the stills (contact sheet and `r330_still_048.jpg`):

* What works: the spring pop-in with overshoot reads right; the orb breathes and the shadow follows; the sheen sweep passes across the object once and gives a glossy "product" moment; the sticker pill (outline, hard offset shadow, tilt) looks like the reference's captions; the gradient, checker, rays, bokeh and grain give the right mood; staggered bubbles and sparkles give "movement everywhere".
* What is far from the reference: (1) a perspective warp of a **sphere** barely reads as rotation, because a ball looks the same from every side; the warp helps flat cards, plaques, calendars and photos, not round objects. The reference's 3D objects have real modelled geometry, lighting that changes as they turn, and soft depth of field. (2) My shading is one painted gradient; no soft area lighting, subsurface or fabric detail (fur, quilting, lego). (3) Bubbles are flat pink with no glossy refraction; the reference avatar bubbles hold a picture. (4) Depth blur is only a few static bokeh dots, there is no blur of a background layer behind the subject.
* My score: about 50 to 60 % of the energy and rhythm, about 25 % of the object richness. Good enough to prove that the motion layer is cheap and that photos on cards could feel lively; not a replacement for real 3D art.
* Caveat: the object is a drawn illustration, not a photo. On a real photo in a polaroid or a plaque the warp, sheen and shadow carry over; without a cut-out, a photo's rectangular edge will show, which is why Slice 1 matters for people and objects.

Deterministic tests we can write (all model-free): spring curve (overshoot within 12 to 20 %, settles within 0.7 s, equals 1.0 exactly after); warp quad corners are inside the frame and the area changes by less than 8 % over a period; sheen never changes pixels where alpha is 0; frames are identical when called twice for the same `lt` and across chunk boundaries (the engine rule); no frame changes more than a set share of pixels between two frames except at a pop; text stays inside the safe area; legibility contrast of the pill text over the busy background (the engine already has `contrast_report`).

## 7. Staged plan

| Slice | What to build | Effort | Render cost per minute of video | Tests | Risks |
|---|---|---|---|---|---|
| **0. No new model** | `engine/motion_kit.py`: spring, `tilt_blit` (perspective warp for sprites), breath, moving soft shadow, sheen band, sticker pill, bubble, sparkle, grain tile; apply to `photo_frame` and the title card; swap list/chart/timeline entrance curves to spring with a stagger; a `motion_style` setting `calm`/`lively`; bump `RENDER_VERSION` | M (about 3 to 5 days: kit S, photo and title wiring M, tuning of every scene S each) | Estimate +50 to 90 s CPU per minute (about USD 0.005 to 0.01) and +200 to 300 MB over today's chunk peak; measure inside the real renderer first | The tests in section 6; `calm` output byte-identical to today (golden frames); a frame-time budget test per scene (`lively` at most 3x `calm`) | Over-motion tires people and hurts accessibility: `lively` must respect reduced motion (offer `calm`), never flash, keep text still once read; text and faces must stay legible; non-Latin text in pills |
| **1. Cut-outs with a small model** | Plan-time step: on-CPU ONNX matting (u2netp 4.7 MB or silueta 42 MB; onnxruntime layer) once per photo, mask cached next to it; `cutout_blit`: white outline, shadow, subject and background move at different speeds, background blurred a little; fall back to Slice 0 card when the mask score is low | M to L (2 to 3 weeks with quality tuning) | Plan-time about 1 to 3 s CPU per photo (estimate) and well under USD 0.001; per frame +10 to 30 ms | Mask on invented fixtures with known masks (IoU threshold), halo test (no background fringe), fallback test, cache hit test; no live model | Hair and groups; family photos and consent (stays in our account, no API); layer size (onnxruntime plus a model must fit the 250 MB limit, or load from S3); needs the owner's quality eyes on real photos |
| **2. 3D objects** | A small library (30 to 60 objects: stars, hearts, play-like blocks, calendars, thumbs, trophies, numbers) made once in Blender (or bought, license permitting), stored as turntable loops (sprite sheets of 24 to 48 frames, alpha WebP/PNG, 8 to 20 MB each); `object_sprite` blitter picks the angle from the micro-rotation phase; the director may name an object from a closed list | L (art and licensing: 3 to 6 weeks, plus a catalogue, as `clip_library` does) | Near zero beyond Slice 0 (one sprite per frame); storage a few hundred MB in S3, cached | Catalogue integrity, sprite alpha edge tests, loop closes (first equals last frame within tolerance) | Content cost and style consistency; user-visible "stock 3D" can feel generic; do not use YouTube's own artwork or characters |
| Not now | Depth parallax (A2), Blender or WebGL at render time (C2), generative video (D) | | | | A2 needs a CPU benchmark first (one local run of the Small ONNX, USD 0). D costs several USD per video |

## 8. How the director picks it (no new planner prompt rules)

* New option `motion_style` with values `calm` (today's look, byte-identical) and `lively` (the new one), stored next to `look`, `theme`, and the sketchboard `studio`/`night` choice (`engine/art_direction.py`). It travels in `options` and each scene reads it from the scene context, exactly like the theme.
* Deterministic default by code, not by the model: `lively` for vertical 9:16 story videos made from photos, `calm` for recording-led edits, educational long videos, the whiteboard look and the cartoon look (they have their own motion).
* Overrides without a prompt rule: the form picker (a person's choice always wins, like `look`), and plain words in the prompt through the existing wish parser (the same way `background_wish.py` and the `real`/`whiteboard` wishes work): words such as "energetic", "punchy", "dynamic" turn `lively` on; "calm", "slow", "serious" turn it off. The planner is not asked to emit it and gets no new instruction.
* Reduced motion: the app's accessibility setting, if present, forces `calm`.

## 9. Open owner decisions

1. Slice 0 first, on photos and the title card only, `lively` default for vertical stories? (Recommended: yes.)
2. Is a Slice 1 cut-out acceptable on-CPU in our account (privacy-safe, cheap, imperfect on hair and groups), or must the model be a paid API (about USD 0.07 per photo, a credits change)? (Recommended: on-CPU first.)
3. Slice 2: spend on a 3D object library (art and license cost, weeks), or defer until Slices 0 and 1 are seen on real videos?
4. Are credits to rise for `lively`? (Estimate: render cost rises cents per minute, so no change is needed; confirm after the in-renderer measurement.)
5. May a research agent run one local, USD 0 benchmark of the depth model and the small matting model on this Mac before Slice 1 starts? (No cost; needs about 200 MB of downloads.)
6. Live model tests: none proposed now. If wanted later: one Bedrock Stability remove-background call on one invented image, estimated USD 0.07, to check edge quality and availability.

## 10. Sources

Read in full: [AWS Stability AI Image Services (Bedrock docs)](https://docs.aws.amazon.com/bedrock/latest/userguide/stable-image-services.html) (confirms background removal is among 13 tools; no price on the page), [Remotion compare-ssr](https://www.remotion.dev/docs/compare-ssr). Snippets only: [Remotion cost example](https://www.remotion.dev/docs/lambda/cost-example), [Apple UISpringTimingParameters](https://developer.apple.com/documentation/uikit/uispringtimingparameters.md), [userinterface.wiki principles](https://mintlify.com/raphaelsalaja/userinterface-wiki/animation/12-principles-of-animation), [IBM classic principles](https://www.ibm.com/design/language/animation/classic-principles) (page did not load), [rembg](https://github.com/danielgatis/rembg) and model-size listings, [Depth Anything V2](https://github.com/DepthAnything/Depth-Anything-V2), [Nova Reel model card](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-reel.html), [Nova Canvas](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-canvas.html), [Stability image services launch](https://aws.amazon.com/about-aws/whats-new/2025/09/stability-ai-image-services-generally-available-amazon-bedrock), Blender Cycles/Eevee forum and vendor posts. Prices from third-party summaries are marked unverified; check the Bedrock pricing page before any decision. In-repo: `docs/RENDER_RIGHTSIZE_2026-11-30.md`, `docs/CLIPS.md`, `docs/HEADLINE_MOTION.md`, `docs/BACKGROUNDS_ANIMATED.md`.
