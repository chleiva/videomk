# The person's media in the cartoon look: how it should be staged (R274, 30 Nov 2026)

Branch `cartoon-media-staging`. Part A (the flag bug) is **built, not deployed**. Part B (this recommendation) is **design only**: nothing here changes a layout; the owner chooses first. Spend: USD 0.00 (local rendering; the catalog packages were read from the QA bucket, no model, speech, image or render service).

Owner, 30 Nov: "the video embedded looks too small... show it a bit larger, or it can take maybe half of the stage, the narrator talking in the other half, and maybe we don't even need this cartoon-style background." And: "the flag looks broken... it's the pole of the flag moving."

Mock stills: `/tmp/vmk-r274-stills/` (20 files, neutral drawn kitchen, clearly synthetic; made by `backend/scripts/cartoon_media_stills.py`, real stage, real narrator, real screen code). A contact sheet of all of them is recorded as evidence (`r274_staging_contact_sheet.jpg`, see `test-evidence/`).

## 1. What is wrong with the frame today (9:16, a vertical clip)

| Point | What the frame does | What a professional frame does |
|---|---|---|
| **Where the eye lands** | On the red flag and the castle door: the biggest, most saturated, highest-contrast shapes. The clip (the story) comes third. | The hero (the person's clip) is the biggest and brightest thing; everything else is quieter than it. |
| **Scale of the hero** | The screen is 0.30 of the width by 0.30 of the height: **9 % of the frame**. On a phone held at arm's length a kitchen video at 3 cm wide cannot be read. | A vertical clip in a vertical video is 55 to 100 % of the frame height. Nobody makes a TikTok where the clip is a postage stamp. |
| **Competing detail** | Castle stones, ivy, three flags, mountains, a path, bushes, all at full saturation. The clip sits on top of a busier picture than itself. | The place is a calm backdrop: lower saturation, softer focus, lower contrast than the hero. |
| **The dead lower 40 %** | Below the narrator's feet: lawn, bushes, then the caption pill. About a third of the frame carries nothing. The bottom 17 % (below the captions) is the platform's own button zone, so it is unusable by design. | Use the middle 55 % for the story; leave only the platform zone empty. |
| **Safe areas (9:16)** | Top 310 px of 1920 (16 %): TikTok / Reels / Shorts header, search and the corner mark. Bottom 320 px (17 %): caption, username, buttons. Right 130 px: the like / share column. The engine already knows these numbers (`engine/frame.py`: `margin_top` 310, caption bottom 1600, right reserve 130). | Hero inside x 72 to 950, y 330 to 1400. |
| **Captions** | Pill at y 1417 to 1600, correct, above the platform zone. Good. The pill sits on the lawn: fine. | Keep. Never over the picture. |
| **The narrator's role** | A guide, not the hero: fine. But at 0.21 of the height, standing at the castle door far from the screen, it looks like a bystander. The eye-line (its open hand points at the door, not at the clip) is lost. | The guide stands next to the hero, bottom-aligned with it, hand and face toward it. |
| **Watermark** | Top-left, y 200 to 308: clear of the clip (the clip starts at y 320). Good. Keep it where it is. | Same. |

Why the screen is small, in the code (so nobody thinks it is a bug): `presenter._media_layout` lets the screen reach down only to the narrator's head (`head(kmin) - gap`). The castle's ground line is at 0.71 of the height, the figure is 0.30 tall and may shrink only to K_MIN 0.72 of that, so the head sits at 0.47 and the screen gets y 320 to 898, 578 px, and a 9:16 clip hugs that at 325 px wide. The 0.52 cap (`REGION_FRAC`) is not even reached. Nothing is broken; the rule gives the pixels to the narrator first. In 16:9 the current screen for a horizontal clip is 0.52 x 0.52 of the frame (27 %: decent, A makes it 40 %), and a wide clip in 9:16 is already 0.88 W wide (24 % of the frame: a wide picture in a tall frame is small by its own shape, no layout fixes that except full-bleed). The real problem is a VERTICAL clip in 9:16 (9 %), which is exactly the owner's frame.

## 2. Four options (and the one that is today)

Shapes are fractions of the frame (W x H). "Screen" = the person's clip or photo shown whole, in the existing rounded screen (`media_slot.draw_screen`). All four keep every rule of R246: whole picture never cropped (a different shape sits over a soft blurred copy of itself), nothing drawn over the picture, narrator feet above the caption band, captions in their band.

| | Option | Media box (9:16, vertical clip) | Media (9:16, wide clip / photo) | Narrator | Background | Best for |
|---|---|---|---|---|---|---|
| now | Current | x 0.35-0.65, y 0.17-0.47: **0.30 x 0.30 = 9 %** | x 0.06-0.94 wide, 0.28 high (24 %) | 0.21 H at the castle door | full castle, full colour | scenes with no media |
| **A** | **Hero stage** | x 0.08-0.64, y 0.17-0.73: **0.56 x 0.56 = 31 %** (3.4 x the area) | x 0.04-0.96, y 0.18-0.48 (0.92 W), narrator below it | 0.31 H on the right, feet y 0.72, bottom-aligned with the screen, hand toward it; wide clip: 0.235 H under the screen | the cartoon world RECEDES: colour x 0.45, soft focus, 22 % haze of the sky tint | the default for any media scene |
| B | Split stage (the owner's idea) | x 0.04-0.52, y 0.21-0.69: 0.48 x 0.48 = 23 % (left half) | top half: 0.92 W x 0.29 H | 0.36 H in the right half, bigger than anywhere else; soft floor shadow | **no cartoon scene**: a colour field from the stage palette (sky above, a calm ground band) | a story that is mostly the person talking about the clip; also the calmest |
| C | Full-bleed + guide | the whole frame (1.0 x 1.0), a 9:16 clip fits exactly | the picture whole, centred, over a blurred copy of itself that fills the frame | a round window (0.25 W) lower left at y 0.59-0.73 with the head and shoulders, white ring | the media is the background | when the clip is the whole point and the person's footage is good; riskiest for faces |
| D | Screen in the world, large | x 0.24-0.76, y 0.17-0.69: 0.52 x 0.52 = 27 % on the castle tower | same as A | small, 0.215 H, at the foot of the tower on the left | the castle keeps its colour (x 0.75, 8 % haze) | keeps the most charm; smallest gain in clarity |

16:9 (stills `*_16x9.jpg`, `*_16x9_portraitclip.jpg`):

| | Horizontal clip | Vertical clip |
|---|---|---|
| now | x 0.37-0.89, y 0.16-0.68 (0.52 x 0.52 = 27 %), narrator left | x 0.53-0.73 (0.21 W x 0.65 H), narrator left |
| A | x 0.04-0.68, y 0.09-0.72 (0.64 x 0.63 = 40 %), narrator 0.50 H right, feet y 0.76 | x 0.20-0.40, y 0.08-0.74, narrator right |
| B | left half x 0.03-0.50, narrator 0.62 H in the right half, colour field | left half, narrator right |
| C | full-bleed exact fit, round guide lower left | the clip centred whole over its own blurred copy, wide |
| D | x 0.22-0.82, narrator 0.40 H left, world in colour | x 0.35-0.55 |

1:1 (1080 x 1080; margin top 150, captions from y 858): the same recipes at 0.64 H for a vertical clip (x 0.08-0.44, y 0.14-0.78), narrator right at 0.30 H; a wide clip full width (0.85 W x 0.48 H) with the narrator under it. 4:5 sits between 9:16 and 1:1; use the 9:16 numbers with the frame's own margins.

How a vertical clip, a wide clip and a photo sit in A: a vertical clip is the hero at left, the narrator beside it at right; a wide clip or a landscape photo takes the full width at the top, the narrator stands under it (smaller, so the picture stays above it); a portrait photo behaves like the vertical clip; a square photo behaves like a vertical clip at 0.46 W. A mixed set of photos keeps one stable screen (the existing "middle shape" rule), so the narrator never jumps.

How the scene enters and leaves (A, and the same idea for B and D):
1. From a "narrator scene" to a "media scene" (0.45 s, using the renderer's own scene cross-fade of 0.4 s, no new engine): the world washes out (colour x 1.0 to x 0.45, blur 0 to 5 px, haze 0 to 22 %); the narrator glides from the centre to its place beside the screen; the screen grows from 92 % of its size and fades in (the existing 0.05 to 0.4 s fade of the screen).
2. From a media scene back to a narrator scene: the reverse, so the colour comes back as the narrator walks to the centre. A moment that plays once from its first frame holds its last frame until the cut.
3. Two media scenes in a row (within 1.5 s of each other): the world stays receded, only the screen content changes (photo cross-fade as today, FADE_S 0.35 s). No flicker.
4. First scene, last scene (the outro) and any narrator-only scene: the full world, always.

## 3. Recommendation

**Option A, "Hero stage".** The person's clip is the hero because the owner's family videos are the reason the video exists; at 56 % of the height it can be read on a phone, and it is 3.4 times the area of today's. The cartoon world is kept (the owner said he likes these videos) but it recedes behind the clip into a calm, soft, lower-colour place, so the narrator and the charm are still there without competing; B (no background) stays available as a calmer variant if the owner prefers it, and costs almost nothing more (the colour field is already drawn). The narrator stays a guide: smaller than the clip, bottom-aligned with it, pointing at it.

**The rule for the world:** the cartoon world is fully visible in every scene WITHOUT the person's media (greetings, explanations, reactions, the first and the last scene); it recedes (colour x 0.45, soft focus, 22 % haze) in every scene WITH it, and stays receded across consecutive media scenes. One sentence for the planner is not needed: the scene's own data (it carries a photo or a clip) decides.

Not rendered, an owner choice: to reach 65 to 70 % of the height in 9:16 the captions would have to sit over the lower part of the clip (a pill with a dark backing, as TikTok creators do). That breaks the R246 rule "nothing is drawn over the picture", so it is not proposed.

## 4. How it maps onto the code (no planner prompt rule)

* **Data, not prompt.** One small table in `engine/scenes/elements/presenter.py` next to `REGION_FRAC` and `K_MIN` (or `media_slot.py`), per aspect: media region (x0, x1, top, bottom as fractions), narrator column (x, height share, feet), `beside` for a vertical or square picture and `below` for a wide one, and the world treatment (`sat 0.45, blur 5, haze 0.22`). `_media_layout` reads it instead of "the screen reaches down to the narrator's head". The three numbers that today cap the screen (`REGION_FRAC` 0.52, `K_MIN` 0.72, `head(kmin) - gap`) are replaced by the table for media scenes only; scenes without media are untouched.
* **The treatment.** One deterministic filter in `presenter._draw` after `vector_scene._draw` when `_media_on_board(props)`: colour, one Gaussian blur on the half-size frame, a haze blend (the `treat_calm` of `scripts/cartoon_media_stills.py`), eased in over 0.45 s by `smoothstep(progress(lt, 0, 0.45))`. About 5 ms per frame at the half-size raster; the animated parallax keeps running under it.
* **Narrator places.** `_char_lay` of the script shows the shape: x, height, feet, side. The stage plan's figure stays the source for scenes without media; the new table gives the media variant. The existing step-in (`enter`) and the scene cross-fade carry the move.
* **Effort.** About 1.5 days for 9:16 and 1:1/4:5 (table, filter, geometry tests like the 291 of `test_media_any_look_m0.py` re-pointed at the new rectangles), 0.5 day for 16:9 (barely changes), 0.5 day for one QA video review. B and D are the same table with other numbers.
* **Risks.** (1) Faces: the screen shows the whole picture, never a crop, so no face is cut; option C (full-bleed) is the only one that can crop (a non-9:16 clip is shown whole over a blur, so it does not crop either, but a vertical clip with a face near the edge sits under the corner window). (2) A vertical clip in 16:9 stays a narrow strip in every option except C: it is the shape's own limit; C's blurred sides are the pro answer. (3) Captions: the media bottom is held above the caption band (0.738 H); tested by the existing geometry tests. (4) The character floors: A needs a narrator at 0.31 H beside the screen (more than K_MIN 0.72 allows at the castle: 0.22 H), so A does not use K_MIN; the new table has its own floor, MIN_FIG 0.18. (5) Text fitting: untouched (no text goes in the slot; headings stay in props). (6) The moving-clip guard: a video slot under 30 % of the width is a still frame; today it is measured on the region, not on the hugged screen, so a narrow 9:20 clip still plays; keep it that way. (7) Stage plans: 61 scenes have plans; the 4 cast sizes need the narrator column for 2 and 3 characters (stack the guides at the right, 0.22 H each): not drawn here.

## 5. Part A: the flags (built)

**Diagnosis (checked on the real packages, `tall_castle_tower` and 7 other scenes with flags).** The catalog builder cut each flag out as a SPRITE: the cloth, the finial AND a copy of the upper pole, then tagged it `wiggle` +-7 degrees about the top of the sprite, every 1.7 s. Three faults:
1. the sway turned the whole sprite (finial and the pole copy as one stick) over the pole that stays in the scene: two poles, one swinging, the cloth rigid on it: "the pole is moving";
2. the sprite's pole copy sits 3 to 4 px beside the scene's own pole even at rest (a second, offset outline);
3. the sprite was drawn at the depth of the SKY (z 0.0) while its pole belongs to the tower (z 0.2): under the slow push-in and pan the two drift apart by up to 10 px.
(Also: pale fringe pixels and a light-blue drip under the big flag, the colour of the sky, were part of the sprite and swung with it.)

**Fix** (`engine/vector_flag.py`, hooked in `engine/vector_scene.py`, no change to any package, no change to the planner): the sprite is split at the hoist; finial, hoist edge and pole stay as the same pixels in every frame; the sprite's pole copy is dropped when the scene has its own pole; the cloth waves as a travelling vertical shear that is exactly 0 at the hoist and grows to 4.5 % of the cloth length at the fly end, period about 2.8 s (whole cycles over the scene, so the last frame meets the first), no rotation, no tearing; the flag takes the depth of the layer that holds its pole; sky-coloured fringe is removed. A flag that cannot be split with confidence is frozen (still, never broken). Result on the 16 flags of the 8 scenes that have them: 10 wave (3 of `tall_castle_tower`, 3 of `medieval_castle_hill`, the school, 2 museum, stock exchange flags), 6 are frozen at their pole's depth (pirate cove: a black flag whose cloth is the outline colour and one empty sprite; underwater castle: 3 gold poles the stroke detector cannot see; the viking pennant sprite is empty).

**Audit of every other animated background element** (all 27 scenes with `wiggle` tags, the sway layers, drift, sprites; stills at 4 times):
* turbine rotors rotate about their hubs (hub inside the sprite, within 0.11 of its size of the centroid), z equal to the tower: **correct**;
* birds wiggle +-4 degrees about their centre, 0.4 to 9 px at 640 wide: **correct**;
* boats: +-1.4 degrees about the keel, bob 0.5 % of the height, 1.5 to 6 px at 640 wide: **correct**; one faint ghost of a sail's outline remains in the sky layer of `tropical_beach` (art, not motion; not touched);
* fish: +-5 degrees about the body centre with a drift: **acceptable**;
* ships, trains, cars, planes (drift), smoke (rise), flames, lit windows and stars (opacity), clouds (drift): no pivot, **no fault**;
* sway on the two nearest layers of 26 outdoor scenes: at most 0.34 % of the width (3.7 px at 1080), a mesh shear that moves tops more than roots: **imperceptible, left**;
* the rainbow and the castle stages have no other animation than clouds and parallax; no butterfly moves.
Tests: `backend/tests/test_vector_flag.py` (10 tests): the pole pixels are identical in every frame (also through the whole scene under parallax set to zero), the cloth does move, displacement is 0 at the hoist and closes over the cycle, the flag takes its pole's depth, the whole-sprite wiggle is gone, a flag that cannot be split is frozen, other sprites keep their tags, the flag that flies left works the same, and a real-package test that runs when `VECTOR_CATALOG_DIR` points at the catalog (skipped otherwise).

**To deploy:** the engine code only (the layer or Lambda that holds `backend/lambdas/engine`: the render chunk path, `vector_scene`). No catalog bucket change (the packages are unchanged), no CDK change, no prod data migration.

## 6. Built: Option A, the hero stage (owner chose A on 30 Nov; branch `cartoon-hero-stage`, not deployed)

**What is built.** `engine/cartoon_hero.py` holds the layout TABLE (`LAYOUT`: per frame shape 9:16, 16:9, 1:1, 4:5 and per picture shape tall / square / wide: media region, narrator x, narrator height, feet; `beside` for tall and square pictures, `below` for a wide one, always `beside` in 16:9) and the one calm-world filter (`calm`, `WORLD`: colour x 0.45, Gaussian blur 5 design px, 22 % haze of the world's own sky tint). `presenter._media_layout` reads the table (`_hero_layout`) instead of REGION_FRAC / K_MIN / "down to the head"; `presenter._draw` applies the filter to the drawn world (through a `treat` hook of `vector_scene._draw`, so the filter comes after the flag rig and every animation: flags still wave from their fixed pole and recede with the world) and eases it in over 0.45 s (`CH.ease`). `presenter_policy.link` writes `calm_hold` on a media scene whose previous scene is a media scene (and on a media scene that opens the video): the world is receded from its first frame, no flicker. Media to narrator: the next scene is in full colour and the renderer's own 0.4 s cross-fade does the recovery. Scenes without media never reach this code (same pixels, tested for the four shapes).

**Measured screen area, real engine (share of the frame; stage-plan backdrop / no backdrop).** 9:16: vertical clip 29.4 / 30.8 % (doc 31 %), square 21.2, photo 4:3 27.6 / 29.7, wide 16:9 clip 26.8 (doc 27 to 28). 16:9: vertical 13.3 (doc 13.7), square 23.6, 4:3 31.5, wide 40.3 (doc 40). 1:1: vertical 22.6 / 23.0 (doc 23), square 27.0, 4:3 24.7 / 25.5, wide 32.9 / 34.0 (doc 41). 4:5: vertical 33.6 / 34.1, square 31.8, 4:3 40.0 / 40.8, wide 38.1. Classic for the 9:16 vertical clip was about 9 %.

**Differences from the spec, and why.**
* The feet follow the backdrop's stage-plan ground line within 4 % of the height upwards and 0.8 % downwards (`FEET_UP`, `FEET_DOWN`), and the bottom of a `beside` screen moves with them: the narrator still stands on the ground of the receded world where that costs little (9:16 castle: feet y 1365 instead of 1390, screen 29.4 instead of 30.8 %). Without a backdrop the table's row is used as drawn in the mock.
* The narrator stands inside the platform's right column limit (right edge at most W minus 130 in 9:16); the mock's narrator ended 25 px beyond it, so the narrator moved about 25 px left and the screen's region shrank by the same.
* A square picture is not "0.46 W": it takes the same region as a vertical clip (0.61 W x 0.35 H in 9:16, 21 %): bigger and still beside the narrator.
* A wide picture under which the narrator stands: the picture first takes the full width of its region, the narrator gets the height that is left, between 0.18 H (the floor, `MIN_FIG`) and the row's 0.235 H. A 4:3 photo in 9:16 therefore has a 0.18 H narrator (the doc only fixed 0.235 H for a 16:9 clip). 1:1 wide: the narrator is 0.18 H (the room under a 0.85 W screen is under 0.18 H), so the screen is 0.78 W x 0.44 H, not 0.85 W x 0.48 H.
* 2 or 3 guides (a conversation) with media: all beside (or in a row below) the screen at 0.71 of the single height (0.22 H in 9:16), from the real silhouettes (`SIL`), the screen shrinks to make room (9:16 vertical clip with three guides: 0.40 W, 16 % of the frame). Built and geometry-tested, not yet looked at on a real video.
* Not built: the narrator does not glide from the centre to its place (it keeps the existing step-in plus the cross-fade). Built: the screen grows from 92 % as it fades in.
* The haze colour is the median of the world's own top 5 % rows (the sky), not a per-stage palette entry (the mock used palette[4], an orange for the meadow).
* No change to any planner prompt or rule. The planner emits nothing that makes A impossible; a scene whose picture shape is not known yet (before the beat stage) uses the natural row of the frame.

**The knob `cartoon_media_layout`** (`hero` | `classic`, default `hero`): the plan's field `cartoon_media_layout` first, else the environment variable `CARTOON_MEDIA_LAYOUT`, else `hero`. `timeline.build_timeline` resolves it ONCE and writes it into the timeline (and `chunk_timeline` carries it), so a render is a pure function of its timeline; it is part of the chunk hash and `RENDER_VERSION` is 5. `classic` reproduces the previous geometry exactly (tested against a golden of 96 layouts taken from the code before the change). Restoring the old layout without a code deploy: set `CARTOON_MEDIA_LAYOUT=classic` on the timeline Lambda (the one that runs `build_timeline`); the beat stage's 30 % guard (`board_rect`) reads only the environment / default.

**To deploy:** the engine code (layer or Lambda that holds `backend/lambdas/engine`): `cartoon_hero.py`, `scenes/elements/presenter.py`, `scenes/elements/vector_scene.py`, `scenes/base.py`, `presenter_policy.py`, `timeline.py`, `renderer.py`. No CDK change, no catalog change, no planner change.

**Verified:** `backend/tests/test_cartoon_hero_stage.py` (73 tests), the existing suites of vector motion, flags, stage plan, stand zone, neck, presenters, M0 media and the cartoon screen tests (the classic geometry test now pins `CARTOON_MEDIA_LAYOUT=classic`). Real-engine stills (`scripts/cartoon_hero_stills.py`, synthetic kitchen picture, no one's media): `/tmp/vmk-r274b-stills/`. **Not verified:** motion on a real video (the 0.45 s recede, the step-in, the cross-fades), the conversation layout by eye, a real clip in a real render, any live QA video (pending the lead's deploy; spend USD 0.00).
