# Dynamic motion check (R526, 4 Dec 2026): what it is, did the owner's videos get it, why it looked the same

Owner, 4 Dec 2026: "What is the dynamic motion mode? I tried a couple of times to toggle it on and I haven't seen any difference. Is it actually working?"
Spend: **USD 0** (read-only AWS reads on QA: one Videos-table scan per stage, the three plans/timelines and two finished videos and four stock assets from S3; local rendering with the repo
code; no model, speech or render-service call, no new video, no deploy, no knob change). Built on `docs/DYNAMIC_MOTION_BUILD_R341.md` (the contract) and `docs/DYNAMIC_MODE_TRENDS_R341.md`.

## 1. Short answer

**It works, but only on photo and stock-footage scenes, so most of a typical video looks exactly as in Calm.** The toggle reached the server in all three of the owner's tries and every
one rendered with the dynamic engine. What could change depended on the scene types:

| Video (QA) | Client, look, shape | Scenes the dynamic style can touch | What visibly changed |
|---|---|---|---|
| `cbe89f89` 4 Dec 10:00 "Tre idee filosofiche..." | Android, **Cartoon**, 16:9, captions on | **0 of 27** (all 27 are `presenter` scenes) | **Nothing in the picture.** Only the music: a faster track with a beat grid (`afro-latin-pop`) at the dynamic music level (0.5 instead of 0.2) |
| `eaa239b2` 3 Dec 09:04 "India: 55,000 Years..." | Android, Real (auto), 9:16, **captions off** | 5 of 19 (2 stock clips, 3 photos) = 47 s of 181 s (**26 %**) | Whip and zoom transitions into the 5 scenes, camera moves and speed ramp on the clips, photos as white-outlined stickers over a blurred copy, the photo word as a sticker label; louder music. No pop captions (captions were off). Stat, title, map, timeline, definition, bullets, versus, kinetic text: pixel-identical to Calm |
| `5551f67d` 4 Dec 11:17 "India Trip Planner..." | iPhone, Real, 4:5, captions on | 14 of 27 (11 photos, 3 galleries) = 90.5 s of 181 s (**50 %**) | Sticker photos, sticker stacks, pop captions (upper case, yellow key word), transitions and flashes on the photo scenes; the 13 stat/map/icons/chart/versus/title/checklist/bullets scenes as Calm |

Production: 0 videos with `motion_style` (prod Videos table, 3 items scanned); the knob is off there, so the row is hidden.
No request on QA ever carried `reduced_motion` (0 of 480), so the phones' "reduce motion" setting did not turn his tries calm.

## 2. What Dynamic is (exact, from the code)

Request field `motion_style: "dynamic"` (calm sends nothing). Server: `common/motion_style.py` (knob `motion_dynamic_enabled`, QA on, prod off; dynamic while off = 400
`cap.motion.unavailable`; `reduced_motion: true` forces calm; bound into the price token, no credit change). The plan stores `motion_style` (`plan_handler.py` ~l.924, also picks a fast
track with a beat grid when the planner's track is slow); the timeline writes `motion_style` + `dyn` (beat grid) only for a dynamic plan (`timeline.py` ~l.390/436); the renderer builds
`DynRender` only for it and never for `kind: recording` (`renderer.py` l.152); music is mixed at 0.5 instead of 0.2 (`music_pick.MUSIC_VOLUME`, `pipeline.py` l.136).

`DynRender.items()` (`engine/dynamic_render.py` l.344) decides which scenes are dynamic. **Only these:**

* `photo_frame` and `image` with a picture: the whole picture (never cropped) as a white-outlined rounded sticker over a blurred dark copy, camera move (push, pull, drift, 1 degree roll),
  punch-in on each cut, pulse on downbeats, re-framing on downbeats, every third shot a speed-ramped push, the title as a sticker label, subtitle label, calendar card for `date_label`.
* `gallery` and `photo_collage`: 2 to 4 pictures as a sticker stack or 2x2 pop grid landing on the beat; 1 or 5+ pictures cut on the beat.
* `clip` of stock footage (never the person's own clip, `user_clip`): the same camera, every second clip speed-ramped.
* On those scenes only: white flash on the cut (capped), transitions `cut` / `whip` / `zoom` / `glitch` (D1), vignette + contrast + film grain (finish layer), pop captions.

**Everything else is drawn by the Calm engine unchanged, with Calm captions and the Calm crossfade:** text scenes (title, stat, bullets, checklist, definition, kinetic text, quote ...),
charts, diagrams/flows, timeline, versus, icons, maps, sketchboard and whiteboard boards, cartoon `presenter` scenes, split/cut-out and the whole recording-led path (`kind: recording`).
Title-like scenes with a picture used as a darkened backdrop (R424 `props.backdrop`) are also Calm. Cuts are snapped to beats only between two silent scenes (no narration), so in a
narrated video almost no cut moves.

**The beat grid is usually not the music's.** The music catalogue has beat lists only for the 22 R342 tracks that are not published yet. `apply_to_plan` keeps the planner's track when it is
fast enough (energy >= 4, BPM >= 100): `travel-folk` (112 BPM, no beat list) stayed in both India videos, so their grid is the fixed 120 BPM (`dyn.src: "fixed"`), a tempo that drifts
against the 112 BPM music. Only the cartoon video got a real grid (`afro-latin-pop`, `src: "music"`), and it has no dynamic scene to use it.

## 3. Where the toggle is

| Client | Where | Shipped builds |
|---|---|---|
| Web | Video settings sheet (Create v2), Sound section, row "Motion: Calm / Dynamic" (`SettingsSheet.tsx` l.296) | Production web runs the OLD composer (no `PUBLIC_CREATE_V2`), so no row; the v2 sheet appears in `astro dev`, a `PUBLIC_CREATE_V2=1` build, or with `?createV2=1` (remembered per browser). On prod the server answers `available: false`, so the row stays hidden even then |
| Android | Video settings sheet, after Music, Mood/Track and Upload quality (`VideoSettingsSheet.kt` l.612), chips Calm / Dynamic (Experimental) | Release builds have the sheet only with `-PvmkCreateV2=true` or the hidden 7-tap switch. **484785** (QA backend) is built with `-PvmkCreateV2=true` from `08b05329`, which contains the row (`9e10dfc4`, 3 Dec) |
| iOS | Video settings sheet, Sound section after Music and Mood (`VideoSettingsSheet.swift` l.557) | TestFlight (Beta config) has the sheet on (`VMK_CREATE_V2_DEFAULT` YES); **build 66** (`657aa659`) contains the row (`95964041`, 3 Dec). Plain Release: off unless the 7-tap switch |

All three send `motion_style: "dynamic"` only when Dynamic is chosen, put it in the quote too (price token), send `reduced_motion: true` instead when the device asks for reduced motion
(web `prefers-reduced-motion`, Android animator scale 0, iOS Reduce Motion), and on a 400 `cap.motion.unavailable` hide the row and resend as Calm. With the knob off (prod)
`capabilities.motion_style.available` is false and no client draws the row.

## 4. Request path checked for his three videos

Client sent `motion_style: dynamic` (in `request_json.options` of all three) -> launcher accepted it (no reduced motion, knob on QA) -> plan `motion_style: "dynamic"` -> timeline
`motion_style: "dynamic"` + `dyn` -> rendered by `DynRender` (seen in the delivered files: whip at 15 s and stickers at 46 s and 140 s of `eaa239b2`, stickers, stacks and pop captions
in `5551f67d`). Nothing dropped it: not the brief/resolver, not the look (cartoon keeps the field, it just has no photo scene), not a price mismatch. The delivery record ("what we
did") has **no motion entry** in any of the three (fields: look, language, voice, length, platform, aspect), so the app never told him what Dynamic did or that it did not apply.

## 5. Local reproduction (repo code, no cloud)

Script in the session scratchpad (`render_cmp.py`): the SAME saved timeline rendered twice, once as stored and once with `motion_style`/`dyn` removed, frames compared pixel by pixel.

* His 9:16 India video `eaa239b2` (faceless frames only; the parade photo was never loaded): mean absolute difference **0.0** on the stat (5 s), map (36 s) and timeline (66 s) frames;
  25 to 87 on the clip and photo frames. ![owner timeline](media/r526/owner_timeline_calm_vs_dynamic.jpg)
* Invented pictures (calm-golden fixtures) with captions on, to show what his 9:16 video could not (pop captions, sticker labels): photo, gallery and clip differ (27 to 66), the title card
  is identical (0.0). ![invented](media/r526/invented_calm_vs_dynamic.jpg)
* Side-by-side strips (calm left, dynamic right) and full-size frames: in the scratchpad `review_dynamic/media/` folder for the review page.

Seen in the pictures: in a 9:16 frame a landscape photo is a smaller sticker in Dynamic (whole picture) where Calm fills the frame, so the "dynamic" version can read as less
striking, not more. The caption style also jumps between pop captions (photo scenes) and Calm chips (all other scenes) inside one video.
Tests run (recorded): `test_dynamic_motion_r341.py`, `_d1_`, `_d2_`, `test_calm_golden_r341.py`: 77 passed.

## 6. Verdict

**Partly working.** Not a client bug and not a server bug: the field travels end to end and the renderer applies it. The owner saw no difference because:

1. **Scope**: the style only touches photo, gallery and stock-clip scenes. His cartoon video had none (0 %), the two Real videos 26 % and 50 % of the running time; text, charts, maps,
   timelines, boards, cartoon and recording-led videos are byte-for-byte Calm.
2. **No beat**: the grid is a fixed 120 BPM in his Real videos (the music has no beat list, 112 BPM), and narrated cuts are never moved, so "cuts on the beat" does not happen.
3. **Captions off** in the 9:16 video removed the most visible part (pop captions).
4. **Nothing says it**: no line in the delivery record, and the option note promises "cuts on the beat, punchy zooms and bold captions" for every video.
5. Side observation, NOT dynamic: in `5551f67d` at about 10 s the documentary chapter header ("CHAPTER 1 / Why India is worth the trip") is drawn over the "2027" stat (a Calm overlay
   scene; for the visual-style owner).

## 7. Proposed fixes (not built; all USD 0 per video, no paid call, dynamic path only)

Calm pins: every change below runs only inside `DynRender` (or behind `motion_style == "dynamic"`); the five calm golden suites (`test_calm_golden_r341`, `_flow_r431`, `_sketchboard_r434`,
`_text_over_picture_r432`, `_text_scenes_r424`, `test_maps_calm_golden_r425`) must stay byte-identical.

| # | Change | Effort | Risk to Calm |
|---|---|---|---|
| A | **Dynamic on every scene type**: wrap the Calm-drawn image of text/chart/map/timeline/board/presenter scenes with the punch-in on the cut, a slow push and downbeat pulse (scale <= 1.04, never cropping text: shrink-to-fit first), the finish layer (vignette, grain, grade) and the D1 transitions instead of the crossfade | 1 to 2 days + stills review | None (dyn path only); needs a text-safe-zone test like the sticker one |
| B | **Pop captions everywhere** in Dynamic (a `captions=False` flag for `_draw_spec` used only by the dyn path, then `DynRender.captions`), so captions do not switch style mid-video | 0.5 day | None |
| C | **Use the catalogue BPM** when a track has no beat list (travel-folk 112, not 120); publish the 22 R342 beat-grid tracks (owner) so real cuts land on real beats | 2 hours (+ owner publish) | None |
| D | **Delivery record line**: "Motion: Dynamic, applied to 14 of 27 scenes (photos and footage); charts, maps and text kept steady", or "not applied: this cartoon video has no photo scenes" | 0.5 day | None (entry only for dynamic) |
| E | **Honest picker**: the option note says it works on photos and footage; with Cartoon or Sketch chosen, grey Dynamic or show "has little effect with this look" | 0.5 day on 3 clients | None |
| F | **Portrait photos**: in 9:16/4:5, let a landscape photo rest larger (blurred fill is already there) or stack two shots, so Dynamic is not smaller than Calm | 0.5 day + stills | None |
| G | Transition whoosh (sfx_library already has a SPARSE policy) | small code, needs the owner's sound-effect rule (`docs/MUSIC.md`) | None |
| H | Planner hint: in Dynamic prefer more photo/clip scenes for a Real look | touches the planner (other agents' area) | None for Calm; prompt change, no extra call |

Recommended first: B + C + D (one to two days, makes it visible and honest), then A as a slice with stills for the owner.
