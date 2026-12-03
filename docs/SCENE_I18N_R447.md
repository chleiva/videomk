# Scene words in the video's language, and an honest definition footer (R447)

Owner screenshot (3 Dec 2026): a Spanish QA video, `definition` scene. Kicker "DEFINICIÓN" (localised since R426), term "Galopín", the meaning, then a footer row with the label **EXAMPLE** (English, in a Spanish video) and the text "En realidad es el Caballero de Honor". The owner: the English label makes no sense in a Spanish video, and even in English that text is not an example.

Status: built and tested on main behind the knob `scene_i18n_on` (QA default on, production default off; same stage-default pattern as R424 to R445). USD 0 spent: no model, no render service, no network.

## 1. Two faults, two fixes

1. **Hard-coded English drawn by the scenes.** `engine/scenes/elements/text_lists.py` drew the definition footer labels `ORIGIN` / `EXAMPLE` as literals. An audit of the scenes found a few more (section 3).
2. **The planner's optional `origin` / `example` are filled loosely** (a plot fact in the `example` slot). The label said "EXAMPLE" whatever the text was.

## 2. What the knob does

All of it is in `engine/scene_i18n.py` (pure functions, no model, no clock). With the knob off nothing in the module runs and every frame, timeline, chunk hash and planner prompt is what it was.

* **Words by language.** `scene_i18n.text(key, lang)`: EN, ES, FR, DE, PT, IT, plus NL, PL, FI (the languages `voices.enabled()` can switch on); English for any other language. `lang_code()` takes "es", "es-MX", "Spanish", "español". The renderer's `numfmt.norm_lang` only knows the number style (en / es), so a French video is "es" there: the real code travels separately as `timeline["scene_i18n"]` and `SceneCtx.scene_lang`.
* **Misuse guard** (timeline step, `scene_i18n.assign`): for every `definition` scene, deterministic and language-independent:
  * `example` keeps the label *Example* only when it **uses the term** (the term, or a word that starts with a stem of it: "galopín" matches "galopines"; a 1-3 letter term only as a whole word) or says "for example" in one of the nine languages. Otherwise it is shown under the neutral label **Note** (Nota, Note, Hinweis, Nota, Nota, Opmerking, Uwaga, Huomio).
  * `origin` keeps the label *Origin* only when it **looks like an origin**: a year, a century, a language name, or a cue ("from", "coined", "etymology", "del latín", "du latin", "stammt aus", "do latim", "dal greco", "afkomstig", "pochodzi", "peräisin" ...). Otherwise it is a Note.
  * A footer that **only repeats the meaning** (one contains the other, or 70 % of its content words are the meaning's) is dropped; an `example` that repeats the `origin` is dropped; an origin written in the example slot gets the *Origin* label.
  * The pass writes `props["footer"] = {"origin": kind, "example": kind}` (kind is origin | example | note) and removes the dropped texts. The renderer maps kind to the word in the video's language.
  * The owner's case (Spanish "Galopín" with a plot sentence in `example`) now shows **NOTA**, never EXAMPLE or EJEMPLO.
  * Known limit: an example that illustrates the concept without using the word ("Penicillin was discovered when mould spoiled a lab dish" for "Serendipity") is shown as a Note. It cannot be told from a plot fact without a model; the planner line below asks for the term to be used.
* **Fit.** Labels go through `text_fit.fit_line` (28 to 18 px, then cut): landscape label column 200 px, widened (at most 28 % of the card) for a long word (POCHODZENIE); portrait: label row above the text; square with both footers: the column width. German HERKUNFT and Polish POCHODZENIE are the longest of the table and are tested in all four aspects.
* **Kicker and chapter word** (the R426 overlay): extended from EN / ES to all nine languages (`style_plan.assign`, only with the knob; a language without a table still gets no kicker, never an English one).
* **Planner prompt, no extra LLM call.** Under the knob the `definition` spec gets one appended sentence: `example` is ONE short sentence that USES the term in context (never the meaning again, never a plot or side fact); `origin` says where the word or idea comes from (a language, an era, a year, who coined it); both optional, in the narration's language; and the menu line becomes "a term and its plain definition, optionally where the word comes from or one short sentence that uses the term". The registry text (`Element.doc`) is not changed: the props schema is read from it.

## 3. Hard-coded English found in the engine scenes and what was done

| Where | English text | Drawn when | Now |
|---|---|---|---|
| `text_lists.py` definition footer | ORIGIN, EXAMPLE | always | localised, guarded (above) |
| `style_plan.py` kickers, chapter word | Key number, By the numbers, In their words, Definition, Chapter (EN, ES only) | styled videos | nine languages |
| `data.py` pictogram | "1 in 5", "3 of 10" | pictogram | localised (`1 de cada 5`, `3 von 10`, ...) |
| `data.py` donut centre | Total | pie with a total | localised (Gesamt, Totale, ...) |
| `people_media.py` headline cards (2 places) | "Source: outlet" | headline scene | localised (Fuente, Quelle, ...) |
| `_mapdraw.py`, `_mapdraw2.py` (4 places) | Borders as of today | map with regions | localised through the map cache key (`note`), so a warm function never reuses another language's footnote |
| `viz_scenes.py`, `slide.py` | Image / Images / Video / Slide unavailable | only if a picture is missing and the media invariant is off | localised |
| `compare_process.py` (2 places) | VS | versus | kept: "VS" is the same in all nine languages |
| `qa_defects_r440.py` | Illustrative image | picture notice | already localised in R440 (en es fr de pt it) |
| `cover.py`, watermark | VideoMK | brand | a name, kept |
| `maps.py` fallback title "The map"; `photo_layouts.py` fallbacks "Photo", "Photos", "A photo", "photo N" | | only on an error path of `sanitize` / fallback, where no language is available (no ctx) | **not localised** (rare; the alt text or title wins whenever there is one) |

Other strings in the scene modules (error messages, notes, sample props, prompts) are never drawn.

## 4. Plumbing

* Knob `scene_i18n_on`: `common/ai_knobs.py` (BOOL), `common/plans.py` (KNOBS, stage default `PLANS_SCENE_I18N_DEFAULT`), `plans_feature.py` (QA "1", prod "0"), `scripts/plans_admin.py` (both places). Flip in production without a deploy: `plans_admin.py config set scene_i18n_on true --stage prod` (a stored value always wins).
* Timeline step (`engine/timeline.py`): with the knob on (and not for a recording) `scene_i18n.assign` runs and the timeline carries `scene_i18n: <code>`; the chunk hash gets `i18n` only then, and the chunk's timeline copy carries the field. Renderer: `SceneCtx.scene_lang`. `scenes/formats.py` hands it on to the landscape card used in other shapes.
* Knob off: no new key anywhere, `ctx.scene_lang == ""`, English words as before. The six calm pins stay green (each in its own process): `test_calm_golden_r341`, `..._text_scenes_r424`, `..._sketchboard_r434`, `test_maps_calm_golden_r425`, `..._flow_r431`, `..._text_over_picture_r432`.

## 5. Tests and stills

`backend/tests/test_scene_i18n_r447.py` (108 tests): the table is complete for every language, labels per language (EN ES FR DE PT IT), the language codes and English fallback, the guard (the Galopín case, term and stem, short terms, explicit cues in nine languages, the word "es" is no cue, repeated meaning, origins), assign, fit of every label in the four aspects for every language, byte-identical draw with the language off, pictogram / source / map note / placeholder words, kickers only with the knob, planner line only with the knob (and the rest of the menu unchanged), knob and stage-default wiring, the timeline off and on, the renderer handing on the language.

Stills (invented words, never the owner's screenshot): `python backend/scripts/scene_i18n_stills_r447.py --out <dir>` writes `before_*`, `after_*` (Spanish, 16:9 and 9:16) and `de_*` (German long labels, all four aspects). The run for this build is in the session scratchpad `scene_i18n_r447/`.

## 6. Open

* Owner: nothing is needed to ship on QA. For production the lead flips the knob after a look at the stills.
* Possible later: localise the error-path fallbacks (needs the language handed to `sanitize` / `fallback`); a model-free check for "an example of the concept without the word" does not exist.
