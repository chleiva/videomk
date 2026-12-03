# Sketchboard layout v3 (R434, 3 Dec 2026): one stable stage, a bigger board, front-facing shoes

Owner feedback on a QA sketchboard video with the cast (fox and owl, 9:16, rainbow meadow, a small board "What if?" with a clock): (1) "it's strange, this change of the size"; (2) the shoes: "each of them
faces the other side instead of the front", probably all animated characters; (3) MOST IMPORTANT: use the whiteboard space better: characters as low as possible along the bottom, the board BIGGER (more at the top,
right under the logo zone, and much more across), for ALL sketchboard videos, every shape, with and without a cast.

Spend: USD 0.00 (no model, speech, image or render-service call; local renders and layout functions only). Review pictures: `scratchpad/sketchboard_r434/index.html` (path at the end).
Knob: `sketchboard_layout_v3_on` (QA on, production off, a stored value wins; the R424 to R427 stage-default pattern). Off: every frame is byte for byte what it was (calm pin, below).

## 1. Findings (measured from the code that draws the frames)

### 1.1 The change of size: proven cause

The owner's still is exactly layout v2 `depth` on his catalog backdrop (`tall_rainbow_vertical`, platform `other`, two characters, a board): `cartoon_layout._candidate`, arrangement `depth`. The speaker is drawn
at 100 % of the table's height and every listener at 75 % (`LISTEN_K`), a little higher and partly behind. At every change of speaker the two swap, eased over 0.38 s (`MOVE_S`):

| 9:16, other, owner backdrop | fox figure (share of height) | owl figure |
|---|---|---|
| the fox speaks | 33.7 % | 25.2 % |
| the owl speaks | 25.3 % | 33.6 % |

(`scripts/sketchboard_measure_r434.py`; the sizes in his still are 0.32 and 0.24.) On top of that the board is not the same from scene to scene: the rectangle is chosen per KIND of content (a board, a
list card, a title) and cut down to the shape that kind reads best in (`RATIO`: a board is never narrower than 0.75), so it also changes between a board scene and a card scene. The strip
`strip_scene_change_9x16_owner.png` (fox speaks over a board, the owl over a list card, the fox over a board) shows both: the pair swaps sizes and the board shrinks to a card and back. Cause: PROVEN
(numbers above; the strip is the real renderer). Not a bug of the eased move; it is the design of `depth` (R306 section 11).

### 1.2 The shoes: proven it is the artwork, with a deliberate mirror in the rig

* Every `lower_leg.svg` of the ten presenter characters (bear, cat, david, fox, ines, mateo, owl, parrot, priya, turtle) is drawn in SIDE view, toe to the right: the shoe sticks out to the right of the leg and
  nothing sticks out to the left (asserted for all ten in `test_every_shoe_of_the_kit_is_drawn_in_side_view_toe_to_the_right`; picture `feet_sheet_raw_lower_leg.png`). The sheets the kit was cut from drew the legs in profile.
* `vector_presenter.Presenter` uses that drawing for the right leg and `leg.flipped()` for the left one: both toes point OUTWARD ("toes turned out", written in the rig's docstring). So each shoe faces a side, away
  from the other: this is what the owner sees. It is not a pose-selection issue (a character has ONE standing pose; the legs only shift a little and the hips sway) and not a flipX applied to the sprite by the layout
  or the scene (nothing in `presenter.py` mirrors a figure). The same holds for every character, so his guess is right: all ten.
* The rig is also used by every cartoon video (not only sketchboards); the old look is kept when the knob is off.

### 1.3 Space today (design units: the short side of a frame is 1080; v1 = stage plan, v2 = layout table, what QA draws)

| Shape | Content box (no cast) today | Watermark rectangle (pinned, never moved) | Caption band (one line / two) | Other fixed zones |
|---|---|---|---|---|
| 16:9 | x 140 to 1780, y 70 to 800 (57.7 % of the frame) | bottom right x 1618 to 1898, y 993 to 1058 | ends at 1010 (46 px, 2 lines: from 858) | none |
| 9:16 | x 72 to 1008, y 310 to 1385 (48.5 %) | top left x 38 to 319, y 200 to 266 | ends at 1600 (tiktok, reels, shorts) or 1840 (other), 58 px | 130 right column and 320 bottom on tiktok, reels, shorts |
| 1:1 | x 80 to 1000, y 150 to 840 (54.4 %) | top left y 38 to 104 | ends at 1020, 2 lines from 858 | none |
| 4:5 | x 80 to 1000, y 150 to 1080 (58.7 %) | top left y 38 to 104 | ends at 1290, 2 lines from 1122 | none |

Wasted space today, a cast and a board (`sketchboard_measure_r434.py`, table in section 4): the board is 18 to 24 % of a 9:16 frame in v1 and v2 (v1: a flat card across the top, 89 % wide and 21 to 24 % high;
v2 owner case: a 0.75-ratio card, 53 % wide and 40 % high). The v2 region beside the pair is 28.2 % of the frame but the board is cut to 21.1 %: **7.2 % of the frame is thrown away by the shape cap** (4:5 with
two characters: 7.1 %). The feet stand at 71 % of the height over the owner's backdrop (the ground line the catalog backdrop's mask allows for the OLD feet row), 29 % of the height empty under them; the platform
`other` has its captions ending at 1840. With a cast, the margins of the v1 board are 5.5 % of the width but its height is 21 %. No cast: 40 to 50 % of the frame is margin around the content box.

## 2. The rules of v3 (`engine/sketchboard_layout.py`, pure functions, no model)

A video is a sketchboard video when at least half of its scenes are boards (whiteboard scenes, or presenter scenes with a board): a board or two inside a video of real pictures (R317) keeps today's layout.
The timeline then carries `sketchboard_layout: "v3"` (written only with the knob on); the chunk hash carries `sb: 1` only then.

**One stage per video, per (shape, cast size):** the same for every speaker and every kind of content (board, list card, title, chart, picture, a talking scene).
* Characters: ONE figure height each (table below), all the same ppu; no `depth` (no 100 % / 75 %), no move between scenes (the stage does not change, so nothing moves). Always the same side (stack: centred row;
  beside: left). A speaker is shown by its gestures, its mouth and the others looking at it, not by its size. Reactions stay inside each character's own box (the existing hand rooms; `presenter.rooms`).
* Feet on ONE baseline: `cartoon_layout.feet_line` = 8 units above the caption band (so the characters stand as low as the captions allow, never behind them). Over a catalog backdrop the baseline goes UP only as far as
  the backdrop's ground needs for every foot (1 % rows, `stand_zone.feet_on_ground`), never above the stage plan's own line; if no row works the candidate is refused and today's layout is used.
* Board top: the lowest corner of the pinned lockup rectangle plus a clear gap: 9:16 y 284 (266 + 18), 1:1 and 4:5 y 118 (104 + 14); 16:9 y 44 (no mark at the top). The watermark is untouched and never read here.
* `stack` (9:16, 4:5, 1:1 with three): the board takes the full width with 4.5 % margins from the top bound to the heads (1 % of the height of clear space above the highest head plus the breathing room), the
  characters in a row under it. The board's PAPER runs 12 % of a figure's height further down, behind the heads (the characters stand partly in front of its lower edge, as the owner asked); nothing is drawn or
  written on that strip (`content` is the paper without it).
* `beside` (16:9, 1:1 with one or two): the characters low at the left, the board from the top bound to 1.2 % above the baseline and from just right of their silhouettes to 3 % from the right edge.
* Figure height by shape and cast size (share of the frame height, head to feet): 16:9 `beside` 0.62 / 0.48 / 0.42; 9:16 `stack` 0.28 / 0.24 / 0.21; 4:5 `stack` 0.32 / 0.27 / 0.24; 1:1 `beside` 0.56 / 0.44 / 0.38 or
  `stack` 0.32 / 0.28 / 0.25 (the better score wins: board area, flat boards penalised, plus a little for taller characters). A ladder (1.0 to 0.80) shrinks the characters before a check fails.
* Checks (`problems`), run on every candidate: figures inside the edges (9:16: the button column free), heads under the top bound, no figure over another, the board inside the band, never over a face or a body,
  at least `MIN_SHARE` of the frame (0.42, 0.26, 0.30, 0.28), never a figure under `MIN_FIG`.
* The board's drawing area is the board: the existing whiteboard compile (R417 library drawings are vector strokes rasterised at the output size, so a bigger board never blurs them: 4K draws them at twice the
  pixels, not enlarged) uses the larger rectangle; its zones, drawing sizes and `text_fit` follow it. Cards (points, title, chart, picture) of a cast scene use the same rectangle.
* No cast: the whiteboard element's content box becomes `board_box`: x margins 3.5 % (16:9) / 4 %, top as above, bottom 12 units above the caption band (9:16 gets the platform's own caption zone and one-line
  captions, as cartoon layout v2 does: `cartoon_layout.stage_frame`, applied by the renderer to a v3 timeline only).
* Shoes: `vector_presenter.Presenter(feet="front")` in a v3 sketchboard (section 3).

## 3. Shoes: the cheap deterministic fix

`vector_presenter.front_shoe`: everything left of the leg's outer edge (leg, heel, back of the shoe) is kept as drawn, the toe that sticks out to the right is squeezed to 35 % of its length (`FRONT_TOE`), same
outline and colours, foreshortened. The leg piece's pivot, sole point and height are unchanged, so the rig, every pose and every gesture are those of today. No new art, no model. Looked at on all ten characters
(`feet_side_vs_front.png`; trials at 55 %, 35 %, 15 % in `feet_compare_try1.png`: 35 % reads as a short, blunt, three-quarter-front boot; 15 % turns boots into blocks; 55 % still splays). Honest limit: it is a
foreshortened side view, not a true front drawing: soles stay flat, laces and straps are squeezed. A real front-view shoe per character (10 images) would be new art: NOT requested, NOT generated. If the owner
wants it: 10 drawings (one per character, front view of one shoe, same style and scale as `lower_leg.svg`) on the existing image-model path at the per-image cost in docs/COST_LEVERS_2026-11-28.md; the lead asks the owner.
Not used: hiding the feet behind the board or foreground foliage (the board never reaches the baseline in `stack`, and the catalog backdrops' foregrounds are not on this machine to judge).

## 4. Measured, today against v3 (board = the board's rectangle, share of the frame; `scripts/sketchboard_measure_r434.py`)

Fox speaks; v1 = stage plan; v2 = layout table (QA today). "owner" = his catalog backdrop's stage plan and ground mask. v3 does not change with the speaker.

| Shape | Platform | Cast | v1 | v2 | v3 | v3 / v2 |
|---|---|---|---|---|---|---|
| 9:16 | other | 1, owner backdrop | 18.4 % | 23.9 % | 41.1 % | 1.72 |
| 9:16 | other | 2, owner backdrop (his still) | 21.0 % | 21.1 % (depth) | 42.1 % | 2.00 |
| 9:16 | other | 2, drawn ground | 21.0 % | 28.7 % | 44.8 % | 1.56 |
| 9:16 | tiktok | 1 | 18.4 % | 20.7 % | 29.7 % | 1.43 |
| 9:16 | tiktok | 2 | 21.0 % | 23.6 % | 33.5 % | 1.42 |
| 16:9 | any | 1 | 33.7 % | 51.1 % | 55.6 % (76 % wide) | 1.09 |
| 16:9 | any | 2 | 33.7 % | 44.6 % | 49.8 % (68 % wide) | 1.12 |
| 1:1 | any | 1 | 19.9 % | 39.3 % | 42.7 % | 1.09 |
| 1:1 | any | 2 | 22.9 % | 30.3 % | 34.3 % | 1.13 |
| 4:5 | any | 1 | 22.7 % | 33.2 % | 36.2 % | 1.09 |
| 4:5 | any | 2 | 26.0 % | 29.5 % (depth) | 40.9 % | 1.39 |

No cast (content box, share of the frame, today to v3): 16:9 57.7 to 69.1 %; 9:16 48.5 to 57.4 % (tiktok) or 68.9 % (other); 1:1 54.4 to 62.0 %; 4:5 58.7 to 67.7 %.
Figures (v2 depends on the speaker; v3 one size): 9:16 other 2 chars: v2 fox 33.7 or 25.3 %, owl 25.2 or 33.6 %; v3 25.3 / 25.2 %. 4:5: v2 48 or 36 % against v3 28 %. 16:9 and 1:1: v2 51 to 67 %, v3 46 to 65 %.
Feet: v2 on his backdrop 70 to 71 % of the height (other) against v3 87 to 90 % (as low as the ground holds the feet, one row at a time); drawn ground and the other shapes: the baseline of v2 and v3 is the same line (the caption band).
Honest reading: the big gains are in the tall shapes (9:16 and 4:5 with two characters: 1.4 to 2.0 times), where today's layout threw the most away. 16:9, 1:1 and 4:5 with ONE character were already close
to the limit with v2 (+9 to 12 %); the owner's 70 to 75 % of the width in 16:9 is met (76 % and 68 %). The characters give up some height for it (9:16: 0.25 against 0.34 with two; 16:9: 0.50 against 0.55).
The tiktok figure is below 40 % in 9:16 because the caption band and the button zone take the lower 23 % of the frame, and the characters stand above them.

## 5. Build

* `engine/sketchboard_layout.py`: knob and flag names, `wanted`, `board_box`, `stage` (+ `problems`).
* `common/plans.py` KNOBS + `clean_config` (own statement), `common/ai_knobs.py` (BOOL, own statement and doc paragraph), `plans_feature.py` (`PLANS_SKETCHBOARD_V3_DEFAULT` 0 prod / 1 QA), `scripts/plans_admin.py`
  (config and report), `plans_admin.py config set sketchboard_layout_v3_on true|false` switches it without a deploy.
* `engine/timeline.py` writes the flag and the chunk-hash entry, `chunk_timeline` copies it; `engine/renderer.py` applies `stage_frame` and puts the flag on `SceneCtx.sketchboard_layout`.
* `scenes/elements/presenter.py`: `_layout_v3` (first in `layout`, skipped for the person's own media scenes, which keep the hero stage; a candidate that fails its checks falls back to today's layout), `_draw_board` with
  the paper strip, `feet="front"`. `scenes/elements/whiteboard.py`: `_box(ctx)` (geometry and the final wall). `engine/vector_presenter.py`: `feet`, `front_shoe`.
* Existing videos, their edits and their cached segments: untouched (the flag lives in the timeline; a plan without the knob in its `ai` knobs never gets it).

## 6. Tests and pins

* Calm pin, recorded BEFORE any layout code changed: `tests/test_calm_golden_sketchboard_r434.py` + `tests/fixtures/calm_golden_sketchboard_r434.json` (28 frames: cast of two and of one in the four shapes (layout v2 and v1),
  a list card, a title, a picture, a no-backdrop frame, the no-cast whiteboard in the four shapes with R417 library drawings, one frame of each at 4K; exact SHA-256 and a tolerant perceptual hash). With the flag absent: identical.
* `tests/test_sketchboard_layout_r434.py` (82 tests): knob and stage default; which videos; the flag, the chunk hash and `chunk_timeline`; the renderer's zones; the stage for 4 shapes x 3 cast sizes (x 2 platforms in 9:16):
  checks pass, one baseline at the caption band, same stage for every speaker and every content kind, the proven `depth` swap, board >= v1 and v2, the owner's numbers, clear of the pinned watermark, over a catalog backdrop
  feet on the ground and as low as it allows; the no-cast box; vector drawings at 4K; all ten shoes are side-view artwork; `front_shoe` keeps the rig; real frames in four shapes, cards, charts, pictures, 4K.
* The existing pins stay green, each in its own process: `test_calm_golden_r341`, `test_calm_golden_text_scenes_r424`, `test_maps_calm_golden_r425`, `test_cartoon_layout_v2` (169), `test_watermark_r408`, `test_el_whiteboard`,
  `test_stage_plan`, `test_cartoon_hero_stage`, `test_visual_style_r426`. Three failures exist on main without this work (`test_plans` photo limits x2, `test_board_scenes_any_video_r317` one saved plan): not touched.

## 7. Cost of a frame (local, Apple silicon, one process, 1080p, `sketchboard_stills_r434.py`)

Cast scenes (drawn ground, 32 frames per mode): warm frame 0.109 s today to 0.116 s v3 (+6 %); tiktok 0.118 to 0.128 s (+8 %); cold first frame 0.40 s both. No cast: 0.085 to 0.094 s (other), 0.106 to 0.104 s (tiktok).
4K: 0.57 to 0.81 s (9:16 cast, a bigger board), 0.77 to 0.78 s (16:9 cast), 0.36 to 0.33 s (no cast). Memory: peak 0.9 GB of the process at 1080p and 1.5 to 1.7 GB at 4K, the same before and after (one process measured
many frames, so the difference is below what this method can see). The Lambda arm64 factor of R306 (6 to 8 times this machine) applies: about +0.04 s a frame there on a cast board, below USD 0.001 for a 30 s video. Not measured on Lambda.

## 8. Not verified, limits, decisions for the lead

* No real video, no deploy of this knob state by this job's pictures: every picture is the real renderer on invented content. The catalog backdrops (rainbow meadow and others) are NOT on this machine: the
  layout over them was proven with their stage plan and ground mask, not by looking at the picture behind.
* A card (points, title) in the one rectangle is large with a short list: the text keeps its own cap (60 units), so a three-point card is sparse (visible in the strip). Boards fill better. A talking-only
  scene shows the characters at the same low place with the upper part of the frame empty (backdrop only). Decision if the owner dislikes it: let list cards hug their text and sit at the top of the rectangle.
* A premium custom logo larger than the lockup (frame.py's note: up to 9:16 y 308, square y 146) can touch the board's top corner; the mark is a final layer and adapts to what is under it. The forced lockup (every
  free and test account, R408) never touches it (asserted).
* 9:16 with a v3 sketchboard has one-line captions of at most 4 words in the whole video (cartoon layout v2 does the same today), and the platform's own zone decides the baseline (`other` is the default platform).
* Split boards of a recording (R418) keep their own layout: not changed. The flow-diagram renderer, backdrop reuse and sourcing, the text-over-picture contrast treatment and the editor web code were not touched.
* Paid art: none requested (see section 3).

## 9. Where the evidence is

Scratchpad `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/sketchboard_r434/`: `index.html` (review page), `other/` and `tiktok/` (stills before and after, 4 shapes x 11 scenes, sheets,
`measure_*.json`), `4k/`, `try2/strip_scene_change_*` (scene change frames), `feet_*.png`, `measure_table.md`, `measure_layouts.json`. Scripts: `backend/scripts/sketchboard_stills_r434.py`, `sketchboard_measure_r434.py`.
