# Human presenters (R436, 3 Dec 2026): five invented adults, one modular flat-vector rig, hidden until the owner approves

Status: **Live in production on 3 Dec 2026, commit `8dc0cc53`** (R484, docs/PRESENTERS_LIVE_R484.md). The owner approved all five with the default coral lip for Amara; the knob `presenter_humans_on` is stored as true in production and capabilities lists the five in the cast picker while it is on (R484). They are still never cast by topic, by `auto` or by words: `ORDER`, `OPTIONS` and `look_choice.CAST_IDS` do not have them. What follows is the build record; where it says "hidden" or "not listed", read: while the knob is off.

Owner request: about five more cast characters for serious presentations, human, casual and formal, men and women, "like real presenters, well-looking animated people". The cartoon cast today is ten animal and
fantasy-leaning characters (a fox and an owl in his video). Rule that stays: the cartoon cast is used ONLY when the person picks the style or asks in the prompt (R319).

Spend: USD 0.00. No model, image, speech or render-service call; no download. (The lead allowed up to USD 1.50 of image generation mid-task if it helped; the vector drawings reached an acceptable
level by themselves, so nothing was generated.) Review pictures: `scratchpad/presenters_r436/index.html` (path at the end).

## 1. What was built

* **A modular generator** `backend/scripts/presenter_humans_r436.py`: components that swap, a recipe per character, one shared body. Heads (4 face shapes, ears, nose, brows, age lines), hair (5 styles: curls, bob with a
  side parting, neat short cut with a parting and grey temples, swept casual cut, very short), facial hair (a short beard with a moustache), glasses (rectangular frames), outfits (blazer over a plain top, suit with
  shirt and tie, V-neck sweater over a collar, crew sweater, open-collar shirt with rolled sleeves; trousers; oxfords, loafers, sneakers) and palettes (skin with its own shade, blush and lip colour; hair, eyes,
  clothes). `pieces(cid)` is pure: the same recipe gives the same bytes. Everything is drawn as SVG paths (no raster inside), so it is sharp at any size (4K draws the vector at twice the pixels, not the 1080p picture
  enlarged: a test measures edge energy against a stretched copy).
* **The catalog** `backend/lambdas/common/presenter_humans.py`: the five entries (name, role en and es, gender, age group, style, voices, topics, size, silhouette, personality) and the recipes the generator draws. It is
  the single source: the generator, the engine tables and the tests all read it.

| id | Name | Role | Age | Look |
|---|---|---|---|---|
| `amara` | Amara | Executive host (formal) | adult | deep brown skin, short natural curls, camel blazer over an ivory top, grey trousers, brown oxfords |
| `elena` | Elena | Senior analyst (business casual) | senior | fair skin, silver-grey bob with a side part, blue eyes, ochre V-neck sweater over a pale collar, slate trousers |
| `daniel` | Daniel | Keynote speaker (formal) | adult | light skin, short brown hair with grey temples, navy suit, pale blue shirt, burgundy tie, black oxfords |
| `kenji` | Kenji | Product lead (business casual) | young adult | light warm skin, black swept hair, sky-blue open-collar shirt with rolled sleeves, stone trousers, white sneakers |
| `samuel` | Samuel | Mentor (business casual, glasses) | senior | medium-dark brown skin, short white-grey hair and beard, rectangular glasses, burgundy sweater, charcoal trousers, brown shoes |

Two women, three men; two formal, three business-casual; four skin tones, three age bands, five hairstyles, one with glasses. Invented faces only; names are common given names, no likeness of a real person.

* **One body rig, the existing contract.** The assets are written in the folder layout of the ten old characters (`manifest.json`: head, torso, upper and lower arm, upper and lower leg, two eye sets, three mouths;
  `presenter.json`: the five gesture hands, thumb side, joint offsets; `meta.json`), so `vector_presenter.Presenter`, the gesture planner (`character_gestures`), the performance (`scenes/elements/presenter.py`) and
  the layouts (v1, v2, the R434 v3 sketchboard stage) work unchanged. The five share every piece size and every joint offset (a test asserts it). A folder is 60 to 80 KB (the old ones: 700 KB).
* **Two additions to the rig, both opt-in per character** (`vector_presenter.py`): `head_u` in `presenter.json` (the head's height in units; default 100; the humans use 84, so a figure is 3.2 heads tall instead of
  2.8, less childish; their size factor is 1.07 so they are drawn as tall as the others) and `shoe_front` (the lower-leg drawing is already a front shoe: the R434 `feet="front"` squeeze is skipped). Every other
  character is byte for byte what it was.
* **Faces:** blink (open and closed eye sprites), three mouths (closed warm smile, half open with a teeth line, wide open with teeth and tongue), a lashes option, age lines. The rig has three mouth shapes and no
  eyebrow motion; that is the contract, not extended here.
* **Shoes:** a front shoe turned a little outward (toe to the right on the right leg, the left leg is its mirror), in every layout, not only in a v3 sketchboard.
* **Gestures, speaking, listening:** nothing new to write: the planner picks them from the words. Checked on the real planner: wave, counting (one, two, three), thumb up, open palms, "present", beats, nods;
  speaking: hands and mouth follow the words, blinks; listening: eyes toward the speaker, mouth closed, hands held together in front (`FOLDERS`).

## 2. Registration, and the hiding

| Where | What |
|---|---|
| `common/presenter_humans.py` | `HIDDEN = True`, `HUMANS`, `MEASURED` (silhouette), `visible_ids(cfg)`, knob name `presenter_humans_on` |
| `engine/presenter_policy.py` | `CAST` has them (voices, role: so `voice_for`, `prompt_block`, `art_direction` work) but `ORDER` and `OPTIONS` do not: nothing casts them by topic, by `auto` or by words; `clean_option` takes one only while the knob is on (`ai_knobs.on`) |
| `engine/scenes/elements/presenter.py`, `engine/cartoon_hero.py`, `engine/character_gestures.py` | `CAST`, `SIZE`/`SIL`/`ABOVE`, `PERSONALITY`/`FOLDERS` get the five entries (new keys only) so a saved plan, the tests and the review sheets can always draw them |
| `sf_launcher.py`, `common/look_choice.py` | the create option `presenter` and a `cast` entry accept an id only while the knob is on; off, they are refused as unknown values (the message lists the ordinary options) |
| `common/looks.py` | a chosen human id counts as a selection (the form, never the words); no word names them (`PRESENTER_WORDS` unchanged) |
| `common/plans.py`, `common/ai_knobs.py`, `plans_feature.py`, `scripts/plans_admin.py` | knob `presenter_humans_on`, stage default `PLANS_PRESENTER_HUMANS_DEFAULT` "1" QA / "0" production, a stored value wins, `plans_admin.py config set presenter_humans_on true|false`, no deploy |
| capabilities / picker | not listed (the picker and `capabilities.presenter` read `ORDER`) |

To publish them after approval: flip the knob on production, add the ids to `ORDER`/`OPTIONS`/`look_choice.PEOPLE` and the picker thumbnails and topics (a deliberate change with the owner's say), and decide the
questions in section 6. No prod exposure now: with the knob off a request that names one is refused and nothing renders them.

## 3. Tests (`backend/tests/test_presenter_humans_r436.py`, 75 tests, plus changes to six existing tests)

Registry contract (every table, voices for en and es), hidden (not listed, not cast by topic or words, knob off refuses in the launcher path and `look_choice`, on accepts), knob stage default and wiring, assets
complete and byte-identical to the generator, one shared body and swappable components (a hair swap changes only `head.svg`; an outfit colour only the body pieces; a shoe swap only `lower_leg.svg`), rig geometry in
range, limbs attached in pixels in extreme poses, thumb sides, front shoes in both modes, three distinct mouths and a blink, the neck check in every pose, gestures and listening on the real planner, the v3 stage in
four shapes and cast sizes 1 to 3 (figures, caption band, text zones, the pinned watermark rectangle), watermark pixels independent of the cast, honest silhouette tables, deterministic real frames in four shapes,
contrast of skin, hair, clothes and trousers against the drawn ground in three themes (CIELAB distance of at least 6; the weakest of the old cast is 2), sharpness at 4K and a real 4K frame in both orientations.

Existing tests changed because they enumerate every folder or every cast entry (all about the new characters existing, none about behaviour): `test_sketchboard_layout_r434` (the side-view shoe tests are for the ten original
characters), `test_stage_plan` (height bound of the human figures: 263 to 267 at size 1, 280 or more as drawn), `test_presenters` (the capabilities list is still the ten; the render and policy tables hold the ten plus the
five), `test_neck_check` (19 characters, all pass). The four calm pins (`test_calm_golden_sketchboard_r434`, `test_calm_golden_r341`, `test_calm_golden_text_scenes_r424`, `test_maps_calm_golden_r425`) pass, each in its own
process: every existing frame is byte for byte what it was. `test_cartoon_layout_v2` (174), `test_cartoon_hero_stage`, `test_vector_presenter`, `test_vector_character_cast`, `test_character_gestures`,
`test_look_choice` pass. Failures that exist on main without this work, not touched: `test_presenters::test_memory_is_bounded_and_the_cache_is_used`, `test_plans` (photo limits, two tests),
`test_plans_cdk::test_plans_stay_frugal_with_cloudformation_resources`, `test_looks` (three tests about the stack's variables). All were run on main (/tmp/vmk-fix) and fail the same there.

## 4. Contrast, measured (CIELAB distance of a drawn colour from the backdrop behind it; 9:16 v3 stage on the drawn ground)

| theme | amara (hair / skin / top / legs) | elena | daniel | kenji | samuel |
|---|---|---|---|---|---|
| paper (light) | 69 / 40 / 34 / 40 | 20 / 27 / 43 / 44 | 58 / 28 / 69 / 67 | 73 / 25 / 45 / 21 | 12 / 32 / 62 / 42 |
| midnight (dark) | 56 / 33 / 51 / 23 | 7 / 50 / 69 / 16 | 46 / 49 / 33 / 33 | 59 / 51 / 46 / 43 | 15 / 34 / 46 / 17 |
| sunrise | 57 / 22 / 42 / 17 | 7 / 42 / 61 / 9 | 46 / 40 / 31 / 27 | 61 / 44 / 44 / 39 | 13 / 23 / 33 / 11 |

Weakest: Elena's silver hair against the pale hills behind it, Samuel's trousers at dusk. Outline-free figures have no dark edge to rescue a low contrast, which the old cast had: the palettes were chosen mid-tone
(Elena's sweater was sage and vanished on the green ground: changed to ochre; Amara's trousers were charcoal and vanished at dusk: lightened). The catalog backdrops are not on this machine; these numbers are on the
drawn ground only.

## 5. Honest quality assessment

Earlier work (docs/DRAWING_PICKS_R417.md, the SVG trial) found drawn SVG failed on organic and articulated subjects. What differed here: a rigid, flat, geometric style with no outlines (a joint of one flat colour
hides its seam), a shared body, and iterating on contact sheets at the real on-video size rather than judging a large drawing. Result:

* **Works:** the five read as adults at 9:16 and 16:9 size, are clearly different people (age, skin, hair, clothes, one with glasses, one bearded), look friendly and serious rather than childish, hold up on light
  and dark backdrops, speak and listen with the existing planner, and are cheap (about 70 KB each, sharp at 4K).
* **Weak (said plainly):** the faces are simple (small eyes, short nose line, flat shading; stock-avatar rather than illustrator quality); hair is the weakest drawing (Amara's curls read as a cap, Elena's bob is
  bulky at the jaw, Samuel's beard is heavy with the glasses); the body is a stiff paper doll (front view only, no 3/4 head, a boxy torso, legs long for the torso because the rig fixes the lengths); the neck is a
  wide block (31 to 32 units: narrower fails the neck check on a leaning head); hands are mittens with finger lines (30 px in 9:16); no eyebrow motion; the style is flat and outline-free beside the ten outlined
  characters, so a mixed cast looks mixed.
* All five are shipped (not three): none is unusable, and the weak parts are the same drawings (hair, face) for all, so dropping two would not remove them.

## 6. Decisions for the owner

1. Approve the five or a subset (then the lead flips `presenter_humans_on` on production and adds them to the picker).
2. May a human and an animal share one video (style break), and should the humans join automatic casting by topic (today: only when the person names one, the R319 rule).
3. Better faces and hair: an illustrator, or an image-model pass (not spent: needs the lead and the owner; the component structure makes a drop-in new hairstyle or face cheap).
4. A seated or 3/4 pose, brow motion and more mouth shapes are rig limits shared with the old cast, not part of this work.

## 7. Where things are

Scratchpad `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/presenters_r436/`: `index.html` (review page), `stills/` (scene, listening-duo and pose sheets for every
character in 9:16 and 16:9 on the drawn ground in the light and dark themes), `family.png`, `mouths.png`, `hands.png`, `img/`. Scripts: `backend/scripts/presenter_humans_r436.py build [--only id] [--out DIR]`,
`backend/scripts/presenter_humans_stills_r436.py OUTDIR [--only id]`.

## 8. R436b (tracker R443): the face-contrast fix (3 Dec 2026)

Owner screenshots: on Amara's deep brown skin the mouth line and nose were barely visible large and gone small; on the others the nose was hard to see. Cause: the mouth and nose were hairline strokes (0.55 to 1.2 units, under
1 px at a head of 60 px) in colours mixed from the skin itself (a 22 to 50 % mix towards a shade), so the distance from the skin was a delta E of 2 to 8 on the nose and 8 to 13 on Amara's and Samuel's mouth.

* **The rule** (`presenter_humans_r436.py`, `feature_colors`, `brow_color`): lips, the gap between the lips, nose shadow, nose wings, nostrils, tip highlight and brows are DERIVED from the skin colour: the first colour on
  a straight mix from the skin towards a target tone that meets a minimum CIELAB delta E (CIE76) and, for the lips, a WCAG luminance ratio. Lips: delta E 32 and 3.1:1 (tests assert 30 and 3.0 on rendered pixels). Light
  skin gets a deep warm red; a darker lip can never reach 3:1 on deep skin (the relative luminance of Amara's skin is 0.09), so deep skin gets a lighter rose lip (`LIP_LIGHT`), which is the rule's own answer, not a
  per-character choice. Nose shadow 21 (asserted 18), wings 28 (24), nostrils up to 48 (28; Amara's darkest possible is 34), highlight 16 (14), brows 30 (25). Any future skin tone, very light to very deep, meets the
  floors (a test sweeps 183 tones; very deep skin falls back to lighter nose tones and brows).
* **Shapes that survive a small head:** `MIN_STROKE_U = 2.8` units (2 px at a head of 60 px). The mouth is now filled: an upper lip with a cupid's bow, a fuller lower lip with a highlight, and between them a
  tapered gap of at least 2.8 units (a crease colour 25 delta E from the lip, deliberately not black: a black gap this thick reads as an open mouth); the half and wide mouths have the same lips round the dark inside.
  The nose is a filled shadow down the right of the bridge, a soft wing on each side of the tip, two nostrils and a small tip highlight; it ends at y 63 above the moustache. Brows are at least 2.8 units thick.
  No stroke is left in the mouth sprites. The mouth sprite is 24 x 18 units (was 14 high, the open mouth needed the room), the mouth sits at y 69 (was 68), Samuel's skin patch under the moustache is larger.
* **Unchanged:** body, hair, outfits, eyes, the rig, the three mouth names and the blink. The ten animals are byte for byte what they were (the four calm pins).
* **Measured on rendered pixels (resvg, skin colour as reference; `scripts/presenter_face_contrast_r436b.py`)**, closed smile, lips = the outer ring of the mouth, nose = the strongest darker feature:

| character | mouth dE before, head 60 | after | mouth luminance ratio before | after | nose dE before | after |
|---|---|---|---|---|---|---|
| amara | 8.1 | 33.1 | 1.25 | 3.13 | 2.2 | 21.1 |
| elena | 28.3 | 50.3 | 2.33 | 5.09 | 7.3 | 29.2 |
| daniel | 26.5 | 49.7 | 2.25 | 5.09 | 7.1 | 29.0 |
| kenji | 29.8 | 51.6 | 2.37 | 5.10 | 7.6 | 28.9 |
| samuel | 12.8 | 35.5 | 1.42 | 3.12 | 2.7 | 25.7 |

  At head 120 and 400 px every figure is higher (Amara's lips 36 and 44, her nose 34; the full table with the three mouth shapes is in `measure_before.json` / `measure_after.json` next to the review page).
* **Tests** (`backend/tests/test_presenter_faces_r436b.py`, 265): the rule on 183 skin tones and the five; for every character, mouth shape and head size 60, 120 and 400 px the lips, nose and brows against the skin on
  rendered pixels; lip thickness at 60 px; no stroke under the minimum; the three mouths share a canvas, are centred, clear of the nostrils and the chin, and are three pictures; the blink; the engine draws four
  different poses at the three sizes. The 75 contract tests and the four calm pins pass unchanged.
* **Say plainly:** the deep-skin rule gives Amara and Samuel a light rose lip (a lipstick look on Samuel), because that is the only way to meet 3:1; if the owner prefers a natural darker lip on deep skin, lower the
  luminance floor (`LIP_RATIO`) for it and accept a lower number. The faces are still simple flat vector faces.
* **Where:** scratchpad `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/presenters_r436b/index.html` (before and after: heads at 60, 120, 400 px, three mouths, light and
  dark backdrop; v3 scenes in 9:16 and 16:9, light and dark, one presenter each and two trios), built by `backend/scripts/presenter_faces_sheets_r436b.py`.


## 9. R436c (tracker R443c): classic faces for four, the contrast face for Amara, a warmer lip (3 Dec 2026)

The owner looked at the R436b before and after faces and prefers the ORIGINAL faces for every character except one: "the young black man", the character whose mouth and nose were invisible. That is **Amara** (deep brown
skin, short dark curls; the registry calls her a woman, the owner reads her as a young man; the id is `amara`). For her he prefers the new face (visible lips and nose) but "the lips look a bit too white".

* **`face_style` is a per-character setting** (`common/presenter_humans.py`, in each recipe; `PH.face_style(cid)`, `PH.FACE_STYLES`): `classic` | `contrast`. Defaults: `classic` for Elena, Daniel, Kenji and Samuel,
  `contrast` for Amara. The generator draws from it (`palette` -> `P["face_style"]`; `mouth_svg` picks `mouth_svg_classic` or `mouth_svg_contrast`; the nose, the brows, the beard patch, the mouth height and the mouth
  centre follow it; `face_geometry(style)`). Classic = the exact pre-R436b drawing and colours: thin warm lips, a soft nose line, brows as the recipe has them, the mouth at y 68 in a 24 x 14 sprite. Contrast = the R436b
  drawing (filled lips with a cupid's bow, nose shadow, wings, nostrils, tip highlight; mouth at y 69 in a 24 x 18 sprite). Adding a face style later is a new value of one key.
* **The four classic characters are byte for byte what they were before R436b** (commit 3b4eecff): all 19 files of each (SVG pieces, manifest, presenter, meta; `meta.json` only gets a `face_style` key for contrast
  faces). Pinned by sha256 in `backend/tests/fixtures/presenter_classic_faces_r436c_sha256.json` and tested against both the committed assets and a fresh run of the generator.
* **The chroma lip** (`lip_colors`, `chroma_lip`, `lch_hex` in the generator): the R436b lip on Amara was the lightest tone that reached 3:1, L\* 69 and C\* 25, a pale grey-pink that reads as white. A lip is a coloured
  feature, so it is now a warm hue at a real chroma (C\* 44 to 50; floor 30 asserted), and only its lightness moves, as little as needed from the skin's own: the first lightness (lighter than the skin for skin under L\* 55,
  darker above) that stands delta E 26 and a 2.2:1 WCAG ratio off the skin (R436b: 32 and 3.1). The legibility given up is paid back by: a darker lip line between the lips (delta E 34 from the lips, was 25), a darker rim
  above the upper and under the lower lip (13 L\* darker, same hue), the cupid's bow and a same-hue highlight instead of a white one. The rule holds on the 183-tone sweep (very light to very deep skin).
* **Four candidates** on Amara's skin (#7a4a35, L\* 36.5, C\* 27.7), the picture is the review page (below):

| candidate | lip | L\* | C\* | hue | dE vs skin | ratio |
|---|---|---|---|---|---|---|
| 0 R436b (too white) | #d49c8d | 69 | 25 | 40 | 33.1 | 3.13 |
| A rose | #d86c71 | 58.5 | 46.0 | 22 | 33.3 | 2.21 |
| **B coral (default)** | **#d96e5c** | 58.7 | 49.9 | 36 | 32.5 | 2.22 |
| C terracotta | #cf775a | 59.2 | 44.1 | 44 | 28.1 | 2.25 |
| D raspberry | #d56c84 | 58.5 | 44.1 | 8 | 36.9 | 2.21 |

  **Chosen: B coral** (`LIP_DEFAULT`; `lip_kind` in a recipe picks another). It is the most saturated, reads as a natural lip at 60, 120 and 400 px on light and dark backdrops, in 9:16 and 16:9 scenes; rose and
  raspberry read as lipstick, terracotta has the least separation from the skin (dE 28). Measured on rendered pixels (resvg) for coral at a head of 60 / 120 / 400 px: the closed mouth reaches delta E 32.5 and 2.22:1
  (60 px), 34.9 and 2.70:1 (120 px), 35.3 and 2.78:1 (400 px); half and wide mouths are above 53 and 4.9:1 (teeth); the lip fill itself is 19 / 96 / 1146 pixels (closed).
* **Tests:** `test_presenter_faces_r436b.py` (211) now applies to contrast faces only: the sweep, the chroma floor (C\* >= 30, delta E 26, ratio 2.2, lip line 34, rim 8), "not white" (the old lip pale and grey, every
  candidate darker and C\* >= 40, the default coral hue 30 to 42), rendered pixels at 60, 120, 400 (mouth floors lowered from 30 and 3.0 to 24 and 2.1 for anti-aliasing slack; lip pixels counted instead of the outer
  ring, which is now the rim), thickness, no stroke; the three-mouth and manifest tests cover all five by style. New `test_presenter_classic_faces_r436c.py` (12): the classic set, the byte pins, the generator
  reproducing them, the classic mouth is the original drawing, Amara's files are the contrast face, and the documented lower contrast of the classic faces (Samuel's classic mouth is delta E 19 at 120 px, under the
  contrast floor of 24: **intentional, by the owner's taste**; the others are 42 to 47). `test_presenter_humans_r436.py`: the "one rig" test allows one mouth canvas per face style. The four calm pins pass, each in its
  own process.
* **Say plainly:** the classic faces keep their weak nose and lips (Samuel's lips are close to his skin, the nose is a hairline), that is the owner's choice; if Samuel's face is ever reported as hard to read, flip his
  `face_style` to `contrast` and regenerate (one key). Spend: USD 0.
* **Where:** scratchpad `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/presenters_r436c/index.html` (the five as they ship; the four candidates and the R436b lip at
  60, 120, 400 px on light and dark; scenes in 9:16 and 16:9), built by `backend/scripts/presenter_faces_sheets_r436c.py`.
