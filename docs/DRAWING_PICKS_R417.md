# R417: a wrong drawing is worse than none (bread for 'Tostar semillas')

Owner QA 3 Dec 2026: a neon sketchboard of a Spanish cooking recording drew a loaf of bread beside the label 'Tostar semillas' (toast seeds). USD 0 live spend: no model, embedding, speech,
image or render call; the evidence is the saved plan (read-only from QA, JSON only, not committed) and the library's stored vectors.

## 1. Root cause (evidence)

Saved plan `generation/v2/95b266a2-.../plan_r1.json` (QA, owner's account, 3 Dec, recording with split sketchboards, `layers.split.boards[2]`, title 'Cocinar y preparar'):

```
k1  draw "pot"    + k1t write "Cocinar la pasta"     (say "cocinar")     -> fine
k2  write "Preparar la salsa" boxed                                       -> text (no drawing)
k3  draw "bread"  + k3t write "Tostar semillas"      (say "tostar")      -> WRONG
```

* The typed board call (`split_boards.BOARD_SYSTEM`) asks for a plain English `draw` name beside a `write` in the spoken language. The model named the object from the VERB: 'tostar' became 'bread'
  (toast). The label and the object name are decoupled: nothing says the drawing must depict the noun of the label. Same plan, board 4: `draw "tooth"` beside 'Diente de ajo' (garlic clove; 'diente' is
  also the tooth), `draw "bucket"` for 'agua', `draw "sea_waves"` for 'seas'.
* `bread` is a library id, so `_sanitize` took it by `library.has(name)`: **no search, no similarity score, no threshold** was involved (effective score 1.0). The R215 rule (`library.accepts`:
  score >= 0.55 or a shared keyword) and the R384 alarm-glyph rule only guard drawings found by MEANING or the forbidden alarm drawings. Hypotheses checked: not a Spanish query that was not
  translated (the name was already English), not a low-similarity nearest neighbour (no search ran), not a Haiku vision verdict (that gate belongs to the stock-photo catalog `catalog_pick.py`, not to board
  drawings). The failing link is the missing check between label and drawing.
* The library does have `seed` ('Sprouting Seed', 'Semilla germinando'), but the model did not name it and a sprouting seed is not a toasted seed either: dry seeds are a library gap.

## 2. Fixes (all offline, deterministic, behind knobs)

| Fix | Where | Knob |
|---|---|---|
| Label guard: a drawing must belong to its own label (`near` write item). Verbs are not objects ('Tostar semillas' is about seeds; a verb may only match through the drawing's own words or an idea line: 'cocinar' fits the pot). The drawing must be known by a label word in es/en/de/fr/pt/it (own words + ALIASES table). 'X de Y': only X matching and Y another known thing = wrong ('Diente de ajo' is not a tooth). A label with no concrete known word (abstract, number) leaves a symbolic drawing alone. | `engine/whiteboard/coherence.py`, `scenes/elements/whiteboard.py` `_sanitize` | `WB_LABEL_GUARD` (default on; `0` = old behaviour byte for byte) |
| Safety fallback: a rejected drawing becomes the label in a box (the existing R215 written item; arrows keep both ends; the label is not written twice). | `_sanitize` | same |
| Search floor: a drawing found by meaning that is not 'sure' (< 0.55) needs score >= `DRAWING_MIN_SCORE` AND a shared keyword AND to pass the label rule. | `library.accepts` | `DRAWING_MIN_SCORE` (default 0.40; `0` = old rule) |
| Miss log (R385): source `pick`, term `"<label> ~ <object>"` (both parts through the privacy filter); the plan's `layers.split.boards` are now read too. The report accepts `--source pick`. | `common/drawing_misses.py`, `scripts/drawing_misses_report.py` | none |
| Multilingual alias table (about 90 lines, es/en/de/fr/pt/it: cooking, food, finance, health, travel) used only to MATCH a drawing to a label and to know which words are concrete things. | `coherence.ALIASES` | none |

Idea lines (SOFT: savings, interest, tax, water, time, home, travel words) can make a drawing match but never make it wrong: a piggy bank for 'Zinsen' or a clock for 'time' stays.

### Threshold calibration (stored vectors only)

Saved plans carry no query scores (only drawings asked on demand carry `match`, and the fixtures hold none). So the floor is calibrated on the 354 stored library vectors: cosine between UNRELATED drawings
(a stand-in for a wrong pick; the real query vectors are short phrases, so this is a proxy, stated as such): median 0.327, 90th percentile 0.406, 99th 0.515, 99.9th 0.688 (nearest other drawing: median 0.62,
because related pairs such as truck / delivery_truck score 0.98). `SURE_SCORE` 0.55 sits above the 99th percentile; the new floor 0.40 is the 90th percentile of unrelated pairs. It is conservative on purpose
(it only removes shared-keyword picks that score like noise). To tighten: set `DRAWING_MIN_SCORE=0.48` after the miss log shows real scores (R417 logs the object, not the score, to stay counts-only).

### Regression audit on every saved board in `tests/fixtures` plus the owner's plan (594 drawn items)

Guard on versus off: **5 drawings change (0.8 %)**: river beside 'sels minéraux', beaker beside 'eau + sel', mountain beside 'sel en tas' (all `fr_sea_salt` / cost-review fixtures), bread beside 'Tostar semillas', tooth
beside 'Diente de ajo' (owner). Symbolic boards (calendar for 'ogni mese', bee for 'long tongue', piggy bank for 'Zinsen', brain for 'rápido', coin stack for '1000 €') are untouched. The one golden hash that moved
(`fr_sea_salt` in `test_board_scenes_any_video_r317.py`) was updated on purpose.

## 3. Tests

`backend/tests/test_drawing_picks_r414.py` (44 cases, invented fixtures): the owner's three labels, a 40-row label/drawing table in six languages, verb handling, idempotent re-sanitize, knob off, no label means no check,
the score floor with synthetic score tables, the calibration on the stored vectors, the miss-log rows (boards and split boards), and the audit bound (< 2 % of saved drawings).

## 4. Library gaps: 20 common cooking/food labels (offline, stored names only)

"By name" = `library.by_name`; "lexical" = drawings sharing at least half the label's words (what `accepts` would let through after a meaning hit). No embedding was computed.

| # | Label es / en | What the library gives today | Verdict |
|---|---|---|---|
| 1 | Tostar semillas / Toast the seeds | planner: bread (blocked now); lexical: `seed` (a SPROUTING seed) | gap: dry seeds, sesame |
| 2 | Cocinar la pasta / Cook the pasta | `pot`, `chef` | OK (pot); gap: pasta |
| 3 | Preparar la salsa / Make the sauce | nothing | text only (right); gap: sauce, bowl and whisk |
| 4 | Diente de ajo / Garlic clove | `tooth`, `toothbrush` (blocked now) | gap: garlic |
| 5 | Aceite de oliva / Olive oil | `peace_dove` (olive branch) | WRONG risk; gap: oil bottle |
| 6 | Piñones tostados / Toasted pine nuts | nothing | gap: nuts |
| 7 | Albahaca fresca / Fresh basil | nothing | gap: basil, herbs |
| 8 | Machacar en mortero / Crush in a mortar | nothing | gap: mortar and pestle |
| 9 | Cebolla picada / Chopped onion | nothing | gap: onion |
| 10 | Harina y huevos / Flour and eggs | es `egg`; en: `chicken` | en WRONG risk; gap: flour sack |
| 11 | Mantequilla / Butter | nothing | gap: butter |
| 12 | Sal y pimienta / Salt and pepper | nothing | gap: salt shaker |
| 13 | Hornear el pan / Bake the bread | `bread` | OK; gap: oven |
| 14 | Freír en sartén / Fry in a pan | es nothing; en: `bread` ('pan' is bread in Spanish) | en WRONG risk; gap: frying pan |
| 15 | Tomate maduro / Ripe tomato | nothing | gap: tomato |
| 16 | Arroz con pollo / Rice with chicken | live `chicken` (the animal) | doubtful; gap: rice bowl, roast chicken |
| 17 | Azúcar / Sugar | nothing | gap: sugar bowl |
| 18 | Cuchara de madera / Wooden spoon | `chair`, `table`, `forest` (by 'wood') | WRONG risk: NOT blocked (verified: 'madera'/'wood'/'wooden' matches the drawings' own words, so chair, table and forest still pass); gap: spoon |
| 19 | Pelar patatas / Peel potatoes | `banana` (by 'peel') | es 'Pelar patatas' -> banana is blocked (the verb 'pelar' does not match and the potato alias marks another known thing); en 'Peel potatoes' -> banana is NOT blocked (the verb 'peel' is a word of the banana drawing itself; verified); gap: potato |
| 20 | Hervir agua / Boil water | `pot`, `bucket`, `glass_water` | OK (pot); gap: kettle |

Gaps by kind: 14 labels have no drawing for their noun at all (pasta, sauce, garlic, oil, nuts, basil, mortar, onion, butter, salt, pan, tomato, sugar, spoon, potato, seeds); 7 would have drawn something wrong
before R417 (rows 1, 4, 5, 10 en, 14 en, 18, 19); the guard removes rows 1, 4 and 19 es, and rows 5, 10 en, 14 en, 18 and 19 en can still pass. Rows 5, 10 en and 14 en are the ones this change does not fully remove (a shared homonym word: 'olive', 'chicken', 'pan'); the floor and the label
rule reduce them, the real fix is the drawing.

### Proposed SVG trial list (docs/SVG_TRIAL_R386.md: geometric, rigid objects only; the trial found these classes library grade)

frying pan (side view, round + handle), salt shaker, oil bottle, wooden spoon (oval + stem), mortar and pestle (bowl + stick), toaster (rounded box with two slots), oven (box, door, dial), sugar bowl with a cube,
butter block (box with a cut), mixing bowl with whisk handle, cutting board, jar with lid, colander (bowl with holes), kettle (the trial already has one), rolling pin, dry seeds (3 to 5 ovals on a tray: simple enough to try).
NOT for SVG (organic; 3 of 3 failed in the trial): pasta, garlic, onion, tomato, potato, basil, pine nuts, rice. Those go through the sheet-of-six image build (USD 0.0063 per object) or stay text.

## Paid re-review risk (checked)

A guard swap (picture + label -> one boxed label, `pick_miss` on the item) lowers a board's solid count by one. `score.score_plan` now counts such an item as the two things it replaced, so the guard alone never
raises a 'count' complaint (a director kind) and never triggers the paid director re-review (`whiteboard_policy.review`, `needs_director`). Test: `test_guard_swap_never_fails_a_board_for_count_so_no_paid_review`.
The other complaint kinds do not depend on the swap beyond layout, which the model-free `_repair`/mend passes handle as for any board.

## Not done / for the lead

* The model prompt (`split_boards.BOARD_SYSTEM`) still lets the planner name an object from a verb. A one-line rule ('draw depicts the NOUN of write; if write starts with a verb, draw its object or omit draw') would cut
  the cause, but that file belongs to the recording split work in flight; the guard catches the symptom without it.
* The guard needs a label beside the drawing (`near`). A drawing alone is the planner's choice.
