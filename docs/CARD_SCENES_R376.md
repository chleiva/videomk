# Card scenes (`icons`), R376: why a radiator got a radiation icon, and the three new looks

Owner feedback, 2 Dec 2026: in a real video the cards scene ("Autumn sounds indoors": kettles, radiators, the house) showed a sparkle for the kettle, a radioactive trefoil for the radiators and a
house. "Too basic for a video", and the icons were wrong, even alarming.

## 1. Cause (found in code, reproduced)

The scene is the `icons` element (`engine/scenes/elements/people_media.py`, `draw_icons`): a glass card per item, an accent disc, a Lucide UI icon inside, the label.
The icon was `_pm_icons.find_icon(item.icon or item.label)`. The docstring of `find_icon` says it "never fails": the order is exact name, curated synonym, tag, name token, `difflib`
fuzzy match on names (cutoff 0.78), fuzzy match on tags, and finally the neutral glyph `sparkles`. The writer is asked for "one plain English word" (`kettle`, `radiator`, `house`).

| word | what `find_icon` returns | why |
|---|---|---|
| `kettle`, `kettles` | `sparkles` (`neutral`) | the set has no kettle; nothing matched; the fallback is a sparkle |
| `radiator` | `radiation` (`fuzzy-name`) | `difflib` ratio 0.82 between "radiator" and "radiation", over the 0.78 cutoff. Pure spelling collision, no meaning |
| `radiators` | `sparkles` | the plural fell to neutral (the fuzzy step ran on the raw word) |
| `house` | `house` (`exact`) | right |

The list scenes (`bullets`, `diagram`) were already fixed for this in R212/R235 (`match_icon` accepts only exact and synonym hits, "a stray glyph is worse than the fallback", else the item's
number). The `icons` element kept the old path. It also has no way to say "no picture": there is always a glyph. The dark-theme and sketch-theme work (R325/R366) had also not reached it
(see 4, the chunk renderer bug).

Pinned by `test_the_old_finder_really_gave_a_radiator_the_trefoil_and_a_kettle_the_sparkle`.

## 2. Three alternatives (rendered through the real renderer, invented content)

Stills: `scratchpad/cards/contact_sheet_*.png` (see the report for paths); reveal videos `scratchpad/cards/out/reveal_*.mp4`. Nine cells each: photo, illustration, type on midnight,
paper, neon and night.

- **A, photo cards.** A real stock photo fills the card (rounded, 6% Ken Burns), a caption plate with the number and the words, staggered reveal. Photos: Unsplash (free quota; 8 searches and
  7 downloads were spent on the stills, cached outside the repo). Good: the most "real video" look. Costs: a network fetch per card at prepare time, a licence and credit line per photo, and the
  photo must be about the card (a cat on a radiator is a *good* "radiators tick" photo only by luck). Photos must be verified: the stock check's own minimum (`ai_knobs.stock_verify_min_score`,
  7). Without a model, the cheap pre-filter is the candidate's own alt text (`verify_score`: 10 = every content word, 8 = the subject, else 0); the strict vision review may only lower the score.
- **B, illustration cards.** The hand-drawn library of the sketchboard (354 drawings) as a duotone drawing (line in the accent, wash of the second accent) on a tinted panel, drawn on left to right
  as the card arrives. Matched by words, no model: the whole label is a drawing's name; a content word is part of a drawing's OWN name (first word first; two words together, "alarm clock");
  the writer's hint word; the first content word as a synonym. A semantic hook (`SemanticSearch`, Cohere Embed v4 via `library.search`) is an interface; tests use a recorded fixture and a hit
  counts only through the library's own rule (`accepts`: score >= 0.55 or a shared keyword). Good: no network, deterministic, on-style with the sketch looks, works in every theme.
  Costs: only things the library has (a kettle and a radiator are not in it: those cards are type-only).
- **C, type-first cards.** Tracked number, a growing accent bar, the words large and left aligned; a photo or drawing only as a soft background when a confident match exists, else a giant
  faint number. Good: never wrong, strong rhythm. Costs: least "pictorial"; text over a busy photo background needs the low alpha it has.

For ALL looks, the CONFIDENCE RULE: below `CONFIDENCE_MIN` (0.6) there is no picture and the card is a clean type card; a UI glyph (radiation, biohazard, warning triangle, sparkle, siren,
skull, bomb ...: `FORBIDDEN_GLYPHS`) is never a stand-in. Such a glyph can appear only when the card's own words name it ("Radiation leaks" may show the trefoil, "Radiators tick" may not).
A drawing that reads as an alarm (`FORBIDDEN_DRAWINGS`: warning, exclamation, explosion, spark, stop sign, virus, bacteria) follows the same rule. Fewer than half of the cards with a picture:
the whole scene is a type scene (never one picture among bare numbers). Photo look: only when EVERY card has its loaded photo, else the scene falls back to the drawings.

## 3. Recommendation and what is implemented

**Recommend B (illustration) as the default**, C as its automatic fallback (it is what the scene becomes when under half the cards have a drawing), A as an opt-in that code selects only for a video
made of real photos (`look.ingredients` has `stock_photos` and no `sketch`) and that is used only when every card has a verified photo. B is the only look that is free, instant, deterministic
and consistent with the neon/night sketch boards; the stock photo path adds a fetch, a licence line and a verification per card.

Implemented (no planner or writer prompt change; no credit change):

- `engine/card_style.py`: `STYLES = photo | illustration | type`, `default_style(plan)` (code policy), `style_of_plan` (typed: `plan.look.card_style`, anything else falls to the default),
  `FORBIDDEN_GLYPHS`, `FORBIDDEN_DRAWINGS`, `confident_glyph`, `match_illustration`, `fixture_semantic`, `verify_score`, `pick_photo`.
- `engine/scenes/elements/_cards_v2.py`: the three looks (all colours from the theme, so neon/night and the light themes apply).
- `people_media.py`: `draw_icons` uses the looks when the video has a `card_style`; otherwise (an old timeline) the legacy disc, now with the confidence rule (the number in the disc when no
  confident icon). `sanitize_icons` keeps an optional `photo` key per item (the key of a loaded photo).
- `timeline.py`: `card_style` is written only for a video that has an `icons` scene; the chunk hash carries it (and `card_style.VERSION`) only for chunks that draw cards, so every other chunk hash
  is byte-identical. `SceneCtx.card_style`, `renderer.py`, `formats.py` (framed fallback) pass it.

Not wired (follow-up): the stock-photo FETCH for card photos (planning a query per card, `stock.gather`, `pick_photo`, storing the image and writing `items[i].photo`). The renderer, policy,
verification and fallback are ready; today a `photo`-style video renders its cards from drawings until that stage exists. The semantic hook (`_cards_v2.SEMANTIC`) is `None` in production
(lexical only) until the owner wants the Bedrock call per card; its answers need `library.search` and the catalog bucket.

## 4. A related bug found and fixed

`timeline.chunk_timeline` did not pass `sketch_style` to the chunk renderer: the R366 neon/night theme for cards, lists and titles only showed when a whole timeline was rendered, not in the
chunked renders of real videos. It now passes `sketch_style` (the chunk hash already carried it). This changes the pixels of non-board scenes in neon/night videos to what R366 intended.

## 5. Deploy

Backend lambdas only (`engine/` code is in the render and plan functions' package): no infrastructure, no new environment variable, no new permission. The illustration look reads drawing packages
from the catalog bucket exactly as the sketchboard does (a package that cannot be read is a type-only card, never an error). Chunks of videos with `icons` scenes re-render once (new hash).
Tests: `backend/tests/test_card_style_r376.py` (no model, no network, USD 0).
