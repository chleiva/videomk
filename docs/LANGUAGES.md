# Video languages: what "support all" takes, and what is supported (2026-11-27)

A video can be narrated in a language that the apps themselves are not translated into: the VIDEO can be French while the app is English. This document is about the language of the video.

**Interface languages (4 Dec 2026): English, Spanish, Korean, Japanese** (web, server messages, iOS and Android strings, Terms / Privacy / Support pages; Korean and Japanese are machine translations, not natively reviewed: `docs/I18N.md`, `docs/I18N_KO_JA_REVIEW.md`). **Video languages: eleven** (below).

## In one screen

- **Eleven narration languages since 4 Dec 2026** (owner order): the nine below plus **Korean and Japanese**, which are narrated only while the knob `narration_cjk_on` is on (OFF by default, not flipped; section "Korean and Japanese").
- Polly's generative engine offers **10 languages** (55 voices; the dated list is `docs/POLLY_GENERATIVE_VOICES_2026-11-27.md`). Japanese has no generative or long-form voice: it is spoken with Polly's **neural** engine (Kazuha, Takumi, Tomoko), the best Polly has for it.
- **READY and on by default:** English, Spanish.
- **READY, behind the config list, on for QA and production:** French, German, Italian, Brazilian Portuguese, Dutch, Polish, Finnish.
- **READY behind the knob `narration_cjk_on`:** Korean, Japanese (fonts Noto Sans KR/JP, character budgets, timing pieces, kinsoku line breaking).
- **Polly's best voices** (knob `voice_longform_on`, OFF): the long-form "Studio" voices (Gregory, Alba, Raul) can be PICKED, opt-in only and priced per minute; the default casting is unchanged. See "Voice quality audit (4 Dec 2026)" below.

## The switch

`VIDEO_LANGUAGES` (comma list) on the engine, the launcher and the request check. Default `en,es`. Only languages in `engine/voices.READY` count, so listing `ko` or `ja` there does nothing: Korean and Japanese are added by ONE switch, the runtime knob `narration_cjk_on` (`plans_admin.py config set narration_cjk_on true`, no deploy; `engine/voices.enabled`), which every handler reads per request (`common/lang_names.use`: capabilities, review, quote, Create; the plan and beat steps read it from the request's `ai` knobs). Scripts can use `NARRATION_CJK=1`.

- Stage setting: `stages.json` → `"videoLanguages"` (QA and production both have all nine: `en,es,fr,de,it,pt,nl,pl,fi`), or `-c videoLanguages=en,es,fr` at deploy. A stage without the line stays English and Spanish.
- `READY_LANGUAGES` (`readyLanguages`) is which languages the create form OFFERS and the `language` field of Create accepts as a forced narration language. Until R454 (3 Dec 2026) it was left at `en,es` everywhere, so the other seven languages worked only when the request itself was written in that language. Since R454 it defaults to the stage's `videoLanguages` (all nine on QA and prod from the next deploy of each stage); `-c readyLanguages=en,es` narrows it again, and a language the stage does not narrate fails the synth. Create also refuses a forced language the stage does not narrate (`sf_launcher._narrated_languages`). The apps need no change: web, iOS and Android build their narration-language picker from capabilities `languages`.

## What each language needs, and where it stands

| Need | How it is met | English, Spanish | French, German, Italian, Portuguese, Dutch, Polish, Finnish | Korean |
|---|---|---|---|---|
| A generative voice | Polly, `us-east-1` | 21 and 7 voices | 8, 6, 3, 3, 2, 2, 1 voices | 2 voices |
| Default voice by region | `voices.default_voice` | English as chosen by the owner, India now Kiara; Spanish since 2026-11-27: Sergio in Spain, Lupe for the Americas; since 2026-11-29 Sergio for any region in Europe and Lupe elsewhere; the text's variant wins over both; see "Which accent a video gets" | since 2026-11-27 a lively voice wherever the accent has one (French Ambre; `docs/POLLY_LIVELY_DEFAULTS_2026-11-27.md`), chosen by measurement, not by ear: owner to confirm | Seoyeon |
| Script in the language | the planner model writes in it (one line of the prompt names the language) | proven | plans made in French, German and Polish passed the plan audit; **the writing quality has not been judged by a native speaker** | not tried |
| Language detection | word lists first (free), the small model when unsure | as before | a clear request is recognised without a model call; a short one ("Roma") goes to the small model | the small model |
| Request check and safety | the check model reads any language ("Requests can be in any language; judge them the same way"); its prompt names the stage's languages | as before | works; the deterministic fallback list used only when the model call fails is English and Spanish | same |
| Refusal message | lists every enabled language | "English and Spanish" | "English, Spanish, French, ..." | - |
| Fonts for captions and on-screen text | Inter, Playfair Display, DejaVu Sans Mono, STIX | complete | **complete: every letter of every language, checked glyph by glyph in tests** (only the capital ẞ is missing, in DejaVu, STIX and the two handwriting fonts; a capitalised ß is written SS) | **no Hangul in any font** |
| Whiteboard handwriting | Patrick Hand, Caveat: the fonts, AND the pen-stroke tables the marker writes from (`assets/whiteboard/glyphs_*.json`) | complete | complete since 2026-11-27 (languages-qa-fixes): the fonts always had the letters, but **the stroke tables had no ą ć ę ł ń ś ź ż, š ž, ÿ, ĳ or „** and the earlier test only looked at the fonts, so the first Polish video had gaps ("sł ońce") and untraced letters. The tables now hold all of Latin-1 and Latin Extended-A (329 signs a hand) and the test walks every letter of every language against them; a sign still missing is written from the font at its own width with a plain pen path over it (`hand._fallback`) | none |
| Line breaking | at spaces | fine | fine (French puts a space before ? and :, so a lone "?" can be highlighted as its own caption word: cosmetic) | Korean breaks at spaces too, but lines are denser: untested |
| Word timing from the audio | `engine/align.py` | 96 and 97 ms mean error | 71 to 145 ms (table below) | 73 ms |
| Numbers | `engine/numfmt.py`; free text on screen: `engine/number_localise.py` (R537, knob `number_localise_on`) | 1,250.5 and 1250,5 | decimal comma, thousands spaced from five digits (12 345,6): the international form; French and German write 12 % | decimal point |
| Length fit (speaking rate) | `engine/length.py`, `engine/plan.words_per_s` | four voices fitted on 1,700 real beats; word budget 2.4 words a second | since 2026-11-27: the default voice of each language fitted on a 70-word passage and, for fr, de, it, pt, pl, the four beats of a QA video; the other voices are that fit scaled by their one sentence; **the word budget follows the language** (table below) | one sentence |
| Research | the Wikipedia of the language; web research told the language | as before | fr, de, it, pt, nl, pl, fi Wikipedias | ko |
| Stock photo and clip search | the planner writes the search words | in the video's language or English, as before | **told to write search words in English** | - |
| Presenter characters | a voice of the language for the character's gender (`presenter_policy.voice_for`) | English hand-picked; Spanish Lupe and Carlos (Spain: Lucia and Sergio) | a lively voice of the character's gender and the viewer's accent (Ambre, Florian, Vicki or Tina, Lennart, Beatrice, Lorenzo, Camila or Carolina, Leo); Dutch, Polish and Finnish have no male voice, so David, Mateo and the male animals get a woman's voice there | - |
| Closing card | "Made with VideoMK" in the language | yes | yes | written, unused |
| Description: "Image credits:", "Sources:", the "Intro" chapter | `engine/assets.LABELS` | yes | yes since 2026-11-27 (it was English: "Sources:" under a French description) | written |
| App strings | EN/ES, and since 4 Dec 2026 KO/JA (`docs/I18N.md`) | yes | the app is in English, Spanish, Korean or Japanese; server messages too | the app and server messages in Korean and Japanese (machine translation) |

### Word timing, measured

Polly generative returns no word timings, so words are placed from the audio. Measured against Polly's exact word marks (neural engine, the standard voice of each language, two sentences each; the fixtures of one sentence per language are in `backend/tests/fixtures/speech/` and tested):

| Language | Mean error | 90th percentile | Worst word |
|---|---|---|---|
| English | 96 ms | 213 ms | 315 ms |
| Spanish | 97 ms | 200 ms | 388 ms |
| French | 81 ms | 155 ms | 248 ms |
| German | 104 ms | 203 ms | 320 ms |
| Italian | 128 ms (was 354) | 286 ms | 535 ms (was 2,018) |
| Portuguese | 94 ms | 192 ms | 428 ms |
| Dutch | 105 ms | 242 ms | 360 ms |
| Polish | 134 ms | 247 ms | 812 ms |
| Finnish | 71 ms (was 240) | 196 ms | 305 ms (was 1,243) |
| Korean | 73 ms (was 208) | 174 ms | 338 ms |

Two changes to the aligner, both for every language: a Hangul block counts as a syllable, and a comma that was pinned to the wrong silence is released when the two phrases around it would otherwise be spoken at very different paces (Italian and Finnish hold double consonants as long as a short breath; that was the 2-second error). The 47 existing sync tests pass unchanged and the English and Spanish numbers did not move. Honest limits: the measurement is on the neural engine's audio (the generative engine has no marks to compare with) and on two sentences per language. Polish is the weakest: one word in 53 was 0.8 s late.

## Known limits of the seven new languages

1. **Nobody who speaks them has watched a video yet.** The plan audit checks structure, cast and language code, not prose quality. First step on QA: one video per language, watched by a native speaker where possible.
2. **Voices were not chosen by ear.** Since 2026-11-27 the default of each accent is a lively voice where Polly has one, chosen by measured pitch movement (`docs/POLLY_LIVELY_DEFAULTS_2026-11-27.md`); Canadian French and Polish have only steady voices. Owner's decision 2026-11-28: every Dutch video uses the lively Flemish Lisa (Laura is the second voice) and Belgian French uses Ambre (fr-FR) instead of Isabelle; neither was judged by a native listener.
3. **Few voices in three languages:** Dutch 2 and Polish 2 (all women), Finnish 1. A request for a male narrator there gets a woman's voice and the plan records it (`voice_notes`).
4. **Wishes written in the request are read in English and Spanish only** where they are read by rules: "whiteboard", "cartoon", "with a presenter", "no background", gestures cued by "first, second". In other languages the request check (a model) still understands the look asked for, but the rule-based shortcuts do not fire. The video is made; the wish may be missed.
5. **Numbers:** German, Italian, Dutch and Portuguese more often group thousands with a point (12.345,6); we write 12 345,6, which is correct and unambiguous but less customary.
6. **Filler-phrase bans** ("in this video", "welcome") are listed in English and Spanish; other languages are told "nor their equivalents".
7. **Pace and length (corrected 2026-11-27, see "Length in other languages").** The first five QA videos showed the limit was not the one written here: the time estimate from one sentence was within 5 percent; what was wrong was the budget counted in WORDS at the English rate. Non-default voices still rest on one sentence each, and Dutch and Finnish on one passage.
8. **Edit by text, captions, chapters** use the same code paths and were not separately exercised per language.

## Numbers on screen and caption pages (R537, 4 Dec 2026, knob `number_localise_on`)

**Why.** The German QA hero (video 6a84c0dd) drew **1.2 km³** over its last picture while the voice and the captions said **1,2**: the planner writes on-screen numbers as free text, the stat card had become a big word over a picture, and nothing applied the language's format to that text (`numfmt` was only used where a scene parsed and re-printed a number itself). The same video broke a caption after **Mount St.** and started the next page with **Helens,**.

**Numbers: one function, every scene.** `engine/numfmt.localise_text` rewrites the separators of each number in a text; `engine/number_localise.py` calls it at the end of the timeline build (after every repair that rewrites a scene) on every drawn text field of every scene: stat value and label, the big word over a picture, kickers, lower thirds and chapter headers (`overlay`), chart titles and category labels, table cells, comparison rows, timeline dates and labels, map captions and labels, diagram and flowchart labels, ranking, funnel and scale values, whiteboard writing, presenter points, chapter cards, quotes, headlines, dialogue, definitions, kinetic text, checklists, steps, icons. Not touched: `code` and `equation` (notation), `slide` (the creator's own slide), `vector_scene` (no text), machine fields (a counter's `value` / `from`, numeric chart values, asset keys, search words) and the sync anchors (`say`). Chart axis numbers and counter figures were already printed by the scene in the language (`numfmt.format_number`). The spoken text and the captions are never changed. Every scene type must have an entry in `number_localise.SCENES` (a test fails for a new one).

| Language | Decimal | Thousands (what we write when we convert) | Per cent | Example |
| --- | --- | --- | --- | --- |
| de, fr | comma | no-break space from five digits (12 345,6); a German-style point grouping already written (1.234,5) is kept | narrow no-break space before % (12 %) | 1.2 km³ -> 1,2 km³; 3.5% -> 3,5 % |
| es, it, pt, nl, pl, fi | comma | as above | unchanged (12% stays 12%) | 3.5% -> 3,5%; 1,234,567 -> 1 234 567 |
| en, ko, ja | point | comma (1,234,567) | unchanged | 1.234,5 -> 1,234.5; 3,5 km -> 3.5 km |

Rules (`numfmt.localise_token`): only separators change, never a digit; a number that already follows the language is returned unchanged (idempotent). Both marks: the last is the decimal mark. One mark repeated in groups of three: thousands. One mark once with 1-2 or 4+ digits after it, or a leading 0: a decimal mark. One mark once with exactly three digits after a 1-3 digit head (**1.234**, **3,300**): **ambiguous**. The voice decides when it says the same digits over that scene (German narration "10.000" makes a card's "10,000" read 10 000); otherwise the text is left as written and, in a comma language, noted in the timeline's `number_localise.notes`. Never changed: numbers with no marks (years such as 1980 get no thousands separator), dates (18.05.1980), addresses and versions (93.184.216.34, 1.2.3), a number glued to a letter or a code character (v1.2, A4.5, #3.5), a number after a version or section word (Web 2.0, iOS 17.2, Kapitel 3.1), clock times before Uhr/h (10.30 Uhr), numbers separated by ordinary spaces (phone numbers). Ranges convert each side (1.5–2.5 -> 1,5–2,5).

**Knob.** `number_localise_on` (stage default `PLANS_NUMBER_LOCALISE_DEFAULT`: "1" on QA, "0" in production until the lead flips it; needs the deploy of the code and of the stage variable). Off: the timeline is byte for byte as before. On: a timeline changes only where a text did not follow its language, and the `number_localise` record is written only then. Replays of the saved plans in the scratchpad and test evidence: 17 English and 4 Spanish timelines byte-identical with the knob on, the three German ones change only the big word (1.2 km³ -> 1,2 km³). The calm golden pins render timelines directly and are unchanged.

**Caption pages** (`engine/scenes/captions.paginate`, no knob: pages without such a word are exactly as before, the golden pins pass). A page never ends on a word glued to the next: an abbreviation or title with its period (St., Dr., Mr., Mrs., Ms., Prof., Sr., Sra., Hr., Hrn., z. B., d. h., vs., etc., approx., bzw., ca., usw., vgl., Mme., Mlle., bijv., np., esim. and others in `ABBREVIATIONS`; No., Nr., Art., p., Fig., Vol. only before a number), an initial (J. R. R.), a German or Finnish day number before its month (18. Mai), or a bare number before its unit or noun (1,2 Kubikkilometer). Such a word does not end a sentence, and at the page's word limit the page takes up to three more words. Japanese pages are untouched (their own rule); a Korean page with Hangul keeps the old rule.

**Limits.** Numbers the engine prints from parsed values (pie and chart percentages) keep 12% without the space in French and German. A version number after a word not on the list ("Office 2.0") is converted. The thousands style of the comma languages is the international no-break space (limit 5 above).

## Length in other languages (2026-11-27, branch `languages-qa-fixes`)

**What was seen:** in the first French and Portuguese 45 s videos the narration ended at 34.7 and 36.9 s; the last board and caption stood still for 8 to 11 s with music only (English: 42.5 s).

**Cause:** the writer is given a budget in words (89 for 45 s) at 2.4 words a second, an English figure. Characters predict speaking time, words do not:

| Language (default voice) | Words a second, measured | Words asked for 45 s | for 60 s |
|---|---|---|---|
| English (Ruth), Spanish (Lucia) | 2.63 (median of 174 videos); budget 2.4, unchanged | 89 | 130 |
| French (Ambre since 2026-11-27; Léa was 3.03) | 3.41 | 116 | 169 |
| Portuguese (Camila) | 3.09 | 105 | 153 |
| Dutch (Lisa since 2026-11-28, 5 beats; Laura was 2.79) | 2.83 | 95 | 138 |
| German (Vicki) | 2.66 | 90 | 131 |
| Italian (Beatrice since 2026-11-27, on real beats; Bianca was 2.59) | 2.54 | 86 | 125 |
| Polish (Ola) | 2.37 | 80 | 117 |
| Finnish (Suvi) | 1.95 (one passage) | 66 | 96 |

Measured on one explainer passage of 65 to 76 words per language (Polly generative, the default voice) and the four beats of the QA video of the language where there is one; the two agree within 1 percent for every language that has both. The 81 French words that were delivered are 26.7 s of speech; a 45 s video needs about 38.

**What changed:**
1. `plan.expected_words(minutes, photos, language)`: the budget in the prompt, the "too short, write it again" check and the "too long" check count in the language's words. English and Spanish are exactly as before.
2. `length.RATES` has a fit for the default voice of each new language (error on the QA videos and the passage: at most 5 percent; before: 4 percent long for Léa, 6 to 8 percent short for Vicki, Camila and Laura).
3. `length.extend_script` (director, before the cut step; not for English and Spanish, not for photo videos): a script estimated so short that holding every scene 1.6 s longer cannot reach the length is sent to the writer ONCE to be lengthened, beat by beat, existing sentences kept word for word. One call of the script model when it happens. Recorded in `research.length_extended` and as a plan warning.
4. `timeline.stretch_to`, every language, with the measured audio: what is still missing after every spoken scene is held 1.6 s longer goes to the last scene only if it is 2.5 s or less; more is shared by all spoken scenes. A video is still never shorter than asked (the product's promise, `docs/QUALITY_REVIEW.md` 11); it no longer reaches its length by freezing its last picture.

**Replay on the two QA plans with their real audio** (`tests/fixtures/plans/`): French, script unchanged: narration ends at 40.1 s instead of 34.8, every scene held 3.4 s instead of the last one 8.7 s; with the script lengthened as asked (+35 words): 42.2 s. Portuguese: 40.6 s instead of 37.0; lengthened (+27 words): 42.6 s. **Not measured on a real new video yet.**

## Fixed words that are still English in every language (looked for on 2026-11-27)

None of these is new with the seven languages: Spanish videos have them too. Listed so that nobody is surprised.

| Where the viewer sees it | Text | Code |
|---|---|---|
| On-screen credit of a stock photo or clip | "Photo: Ana (Unsplash License)", "Video: Ana / Pexels" | `engine/assets.credit_line`, `engine/stock.credit_line`, `engine/clips.credit_line` |
| Attribution lines of the description | "Photo by ... on Unsplash", "Video by ... on Pexels" | deliberate: the provider's own wording |
| Centre of a donut chart that is not percentages | "Total" | `scenes/elements/data.py` |
| Note on a map of today's borders | "Borders as of today" | `scenes/elements/_mapdraw.py` |
| Between the two sides of a comparison | "VS" | `scenes/elements/compare_process.py` (understood everywhere; left) |
| A whiteboard drawing the library does not have | its English name in a box ("prism") unless the director gave a `label` | `whiteboard/spec.py` |
| Photo videos: a collage or frame without a title, a photo story without chapter titles | "Photos", "Photo", "Part 2" | `scenes/elements/photo_layouts.py`, `engine/curate.py` |
| A video without a title | "Untitled" | `handlers/finalize_handler.py` |
| Presenter characters' roles | English and Spanish only ("Teacher", "Profesora") | `presenter_policy.py` (used in the director's prompt; not seen drawn in a video: not checked further) |

The closing card is in the language for all nine (tested). App and server messages (refusals, the reason a look was chosen, the maintenance notice) are English or Spanish by design (`docs/I18N.md`).

## Voice quality audit (4 Dec 2026, owner order: every voice at the best engine Polly offers)

Source: `aws polly describe-voices --engine long-form|generative|neural`, us-east-1, read-only, 4 Dec 2026 (`backend/scripts/polly_voice_catalog.py --list` and `--extra`).
Polly's engines, best first: long-form > generative > neural > standard. List prices (AWS Price List API, same day): 100, 30, 16, 4 USD per 1M characters.

| Language | Long-form | Generative | Neural only (not offered) | Best engine the product uses | Castable voices (knobs off / on) |
|---|---|---|---|---|---|
| English | en-US: Ruth F, Danielle F, Gregory M, Patrick M | 21: en-US Ruth, Danielle, Joanna, Salli, Tiffany F, Matthew, Stephen, Kenneth, Nate M; en-GB Amy F, Brian M; en-AU Olivia F, Curtis, Russell M; en-IN Kajal, Kiara F, Arjun M; en-IE Niamh F; en-NZ Aria F; en-SG Jasmine F; en-ZA Ayanda F | en-GB Arthur M, Emma F; en-US Ivy, Kendra, Kimberly F, Joey, Justin, Kevin M | generative for every voice and variant (the house voices); the long-form-only **Studio** voices Gregory and Patrick are opt-in with the knob (picked or named, priced per minute) | 21 / 23 |
| Spanish | es-ES: Alba F, Raul M | 7: es-ES Lucia F, Sergio M; es-MX Mia F, Andres M; es-US Lupe F, Carlos, Pedro M | none | generative (Sergio, Lucia for Spain; Lupe, Carlos elsewhere); the **Studio** voices Alba and Raul are opt-in with the knob (picked or named, priced per minute) | 7 / 9 |
| French | none | 8: fr-FR Ambre, Celine, Lea F, Florian, Remi M; fr-CA Gabrielle F, Liam M; fr-BE Isabelle F | none | generative (cannot be upgraded) | 8 |
| German | none | 6: de-DE Vicki, Tina F, Daniel, Lennart M; de-AT Hannah F; de-CH Sabrina F | none | generative | 6 |
| Italian | none | 3: Beatrice, Bianca F, Lorenzo M | Adriano M | generative | 3 |
| Portuguese | none | 3 (pt-BR): Camila, Carolina F, Leo M | pt-BR Thiago M, Vitoria F; pt-PT Ines F (European Portuguese exists only in neural) | generative (pt-BR) | 3 |
| Dutch | none | 2: nl-NL Laura F, nl-BE Lisa F | none (no Dutch man in any engine) | generative | 2 |
| Polish | none | 2: Ewa, Ola F | none (no Polish man) | generative | 2 |
| Finnish | none | 1: Suvi F | none | generative | 1 |
| Korean | none | 2: Seoyeon F, Hyunduk M | Jihye F | **generative** (with `narration_cjk_on`) | 2 |
| Japanese | none | **none** | Kazuha F, Takumi M, Tomoko F (Mizuki: standard only) | **neural: cannot be upgraded**, Polly has no generative or long-form Japanese | 0 / 3 |

**What could not be upgraded:** Japanese (neural only); every language other than US English and Spain Spanish has no long-form voice, so generative stays their best;
the neural-only voices above are not offered because a better-engine voice of the same language and gender exists (Jihye: Seoyeon; Arthur, Emma: Brian, Amy; Adriano: Lorenzo;
Thiago, Vitoria: Leo, Camila), and European Portuguese is not a narration language (the product speaks pt-BR). The house voices are unchanged at every knob setting: Ruth
(English, always generative), Lupe (Spanish outside Europe), Sergio (Spain). **Studio voices are opt-in only** (lead decision of 4 Dec 2026): a video gets one only when the
creator picks or names it, and pays for it.

**How it is wired** (`engine/voices.py`): the catalogue is the generative list (`voice_data.py`) plus the extra voices (`voice_data_extra.py`: the long-form voices and the
Japanese neural ones). `available(voice)`: every generative voice always; a Studio (long-form-only) voice only with `voice_longform_on`; a Japanese voice only with `narration_cjk_on`.
`names(language)`, the pool of the automatic casting, never holds a Studio voice: they speak only when picked or named. `engine_of(voice)`: generative wherever the voice has it
(Ruth and Danielle included), else its best engine (Studio voices long-form, Japanese neural). The plan step records `tts.engines` only for a
voice whose engine differs from the plan-wide one, and the speech provider uses it (and, for a voice an edit picked later, the voice's best engine when it lacks the plan's).
Saved plans keep their engine and voices: nothing in an old plan changes, and editing it keeps its sound. The wrong-language guard (`voices.settle`, `safe_voice`,
`beat_voice`) is unchanged and covers Japanese. Tests: `tests/test_voices_best_engine.py`.

## Korean and Japanese (4 Dec 2026, knob `narration_cjk_on`, OFF)

The VIDEO can be Korean or Japanese; the apps and every server message (the brief reading, the understood and delivery lines, refusals) stay English or Spanish. One knob turns
both on (no deploy once the code is deployed): capabilities `languages` then lists eleven languages (`ko` 한국어, `ja` 日本語), so the apps' language pickers need no code change.

| Need | Korean | Japanese |
|---|---|---|
| Voices (best engine) | Seoyeon F (default), Hyunduk M: generative | Kazuha F (default), Takumi M, Tomoko F: **neural** (Polly has nothing better for Japanese) |
| Picker previews | `previews/voice/ko/` (2) | `previews/voice/ja/` (3); each voice says its name in its own script |
| Detection (`engine/language.script_language`) | Hangul at least 30 % of the letters, no kana | any kana and no Hangul; kanji alone (it may be Chinese) goes to the small model |
| Explicit asks (`engine/narration_language`) | "in Korean", "한국어로" | "in Japanese", "日本語で" |
| Writer and research | the writer is told the language and the budget in characters; research reads ko.wikipedia.org | ja.wikipedia.org |
| Length unit (`engine/cjk_text.units`) | every Hangul syllable 1, a Latin word or number half its letters, spaces and punctuation 0 | every kana and kanji 1, Latin as for Korean |
| **Speaking rate, measured** (`cjk_text.CHARS_PER_S`) | **5.24 units/s** Seoyeon (Hyunduk 5.43), generative | **5.43 units/s** Kazuha (Takumi 5.14, Tomoko 5.30), neural |
| Budget | the engine keeps counting English word-equivalents (units spoken in the time of one English word: ko 1.99, ja 2.06), so every share, floor and limit means the same speaking time; the writer reads characters | same |
| Timing unit for captions (`engine/align.py`) | words at spaces (eojeol); a Hangul block is a syllable | **pieces** of at most 6 characters (7 when a small kana or ー must stay with its run): a kanji run with the hiragana after it, a hiragana run, a katakana word, a Latin word or number; weighted in morae (kana 1, small kana and ー 0.5, kanji 1.7); 、。！？ are pauses |
| **Word timing vs Polly's speech marks** (benign fixtures `tests/fixtures/speech/{ko_seoyeon3,ja_kazuha3}`, neural, 3 sentences) | mean **89 ms**, 90th percentile 243 ms, worst 295 ms (26 words) | mean **96 ms**, 90th percentile 242 ms, worst 406 ms (25 pieces; even spreading: 219 ms). Japanese word marks are morphemes (今日/は/朝/から): they are mapped to our pieces by CHARACTER offset (Polly's offsets are bytes: `engine/speech_marks.py`) |
| Fonts | Noto Sans KR Regular, SemiBold, Bold (OFL 1.1), subset to all 11,172 Hangul syllables + jamo + Latin + punctuation: 2.7 MB each | Noto Sans JP, same weights, kana + the 6,355 kanji of JIS X 0208 + Latin + punctuation: 2.5 MB each |
| Face rule | the whole video in Noto Sans KR (one face per video; `canvas.set_script_face`, set and cleared by every render; an English frame is byte-identical before and after) | Noto Sans JP |
| Missing glyph | a character outside the subset (a rare kanji) is drawn as the face's empty box and listed in the timeline's `font_note` (`brand.script_face_note`); a brand face lacking a glyph falls back to Noto with `to: noto_ko` / `noto_ja` | same |
| Line breaking (`engine/cjk_wrap.py`) | at spaces; inside a word only when one word is wider than the line, never with a hyphen | between any two characters but never inside a Latin word or number; **kinsoku**: no line starts with 、。，．・：；？！ー）」』】〕｝〉》, a small kana or 々; no line ends with （「『【〔｛〈《; prefers a break outside hiragana runs |
| Caption lines | as Latin (word pages) | up to 32 / 14 / 17 / 16 characters a line (16:9 / 9:16 / 1:1 / 4:5); a page holds 28 / 22 / 24 / 24 characters, ends at a sentence end or near a comma, pieces joined with no space |
| Numbers | decimal point, comma thousands (as English) | same; no date formatter exists in the engine |
| Fact-check finder | + 만, 억 | 年 月 か月 ヶ月 日 時間 人 回 円 ドル パーセント 万 億 キロメートル メートル, a number right after a word ("約300人") |
| Pronunciation helper | off (no model call) | off |
| Scene labels, description labels, closing card | 기원, 예시, 참고, 합계, 출처:, 챕터 ...; "VideoMK로 제작" | 由来, 例, 注, 合計, 出典：, チャプター ...; 画像クレジット：, 出典：, イントロ; "VideoMKで制作" |
| Board looks | whiteboard, mix and the board of a cartoon are not offered (the handwriting fonts have no CJK): the real look, reason `not_available_language` | same |
| Safety | stage 1 (the deterministic screen) has no Korean or Japanese rules and none were added: requests rely on the model request check (reads any language) and on Amazon Bedrock Guardrails, whose Standard tier supports Korean and Japanese (docs/GUARDRAILS_DESIGN.md) | same |

Stills (local render with the new fonts, benign text): `docs/cjk_voices_r528/ja_9x16.png`, `docs/cjk_voices_r528/ko_16x9.png`. Tests: `tests/test_cjk_text.py`,
`tests/test_cjk_render.py`, `tests/test_voices_best_engine.py`. Render package (x86): about 214 MB today + 16.4 MB of fonts = about 230 MB of the 262 MB (250 MiB) limit.

**Known limits.** Nobody who reads Korean or Japanese has watched a video; the line breaker can split a two-kanji word across lines (今|日 in a 9:16 title): correct by kinsoku,
not by word; captions and on-screen text only (the board looks are off); one sentence set per language measured the rate; the lead runs one QA video per language after the deploy.

## Adding a language later

`engine/voices.py` (`LANGUAGES`, `NATIVE`, `READY`, `_DEFAULT`; a language outside the generative engine also needs its voices in `voice_data_extra.py`: `polly_voice_catalog.py --extra`), a word list in `engine/language.py`, a sample sentence in `scripts/polly_voice_catalog.py` (then `--write --measure`), a pangram and a speech fixture in `tests/test_languages.py`, its number style in `engine/numfmt.COMMA_LANGUAGES`, a label in `format_options.LANGUAGE_LABELS`, the closing-card line in `engine/language.py`.

## Several languages in one video (switch `POLYGLOT`, QA only)

Design: `docs/MULTILINGUAL_CONVERSATIONS_DESIGN_2026-11-27.md`; request contract (`cast` entries with a language, `translation`): `docs/CREATE_API.md`.

The video keeps ONE main language (the viewer's: title, description, end card, translation row). In a cartoon conversation of 2 or 3 characters each character may speak its own language, with a voice of that language (`plan.polyglot.speakers`, `plan.voices`). Code: `engine/polyglot.py` (intent from the form, then from the words; one small model call only when the words do not settle it; languages to characters; the writer's paragraph; `prepare` and `finish` called by `director.direct`), `engine/plan_langs.py` (language of each line: heuristic, then one batched small call; one rewrite; the audit voice language equals line language), `scenes/captions.py` (the translation row, smaller, under the caption row, shown even with captions off). Without `POLYGLOT` nothing here runs and plans are unchanged.

Limits of this first stage: at most 3 languages (more are reduced to the characters' languages, with a note), cartoon conversation only (a whiteboard or footage look the person chose stays one language, with a note), no code-switching inside one line, Dutch, Polish and Finnish only with women's voices. Not yet: the length fit estimates each line with the plan's main language (`engine/length.py`, waits for the voices merge), phrasebook mode.

## Which accent a video gets (29 Nov 2026)

Owner report: a video about Cordoba, Spain, in Spanish, made from a UK phone, had a Latin American narrator. QA evidence: video `4db56573-...` had `region` GB, `language` es, `voices` `{narrator: Lupe}`; the app sent `X-Region: GB`, `default_voice("es", "GB")` was Lupe (only ES got Sergio), and the director (told the viewer's default voice was Latin American) asked for no other accent (its raw wish is not stored; no `voice:` warning was recorded, so it was `{}` or a Latin American accent).

The rule is simple, and the model decides, not a table:

1. **An explicit request in the brief** ("con una voz mexicana", "use Brian"): the director writes it in its `voices` field and `voices.resolve` honours it. There is no saved per-user voice preference yet.
2. **The subject of the text.** The language check (`language.detect_variant`) is the one small-model reply that already existed; it is now always made, gets the brief and the device region as plain context, and returns the language and, only when the text clearly points to one country, a variant tag (`es-ES`, `en-AU`, `fr-CA` ...). A tag of the video's language gives the region the voices follow (`voices.variant_region`); a junk tag (`es-419`, a tag of another language) is ignored. Cost: one 20-token reply, a few thousandths of a cent, for every video. The text wins even over a device in another country (a Spain topic on a Mexican phone gets Sergio; a Mexico topic on a UK phone gets Lupe).
3. **No tag: the device region**, as `default_voice` always did. English, French and German are unchanged. Spanish: Sergio/Lucia for a region in Europe (`voices._EUROPE`), Lupe/Carlos anywhere else or when no region is known (before 29 Nov only Spain got Sergio).

The video's `plan.region` is the region the voices follow (the variant when there was one, else the device region); research is still told the device region. The variant is kept in the plan's research info as `variant`. Tests: `tests/test_voice_variant.py` (recorded replies of the language check, no live call). Not covered: Portuguese (only Brazilian voices, so a tag changes nothing), Dutch (one voice by owner decision), a saved voice preference, decks (`deck_plan` uses the device region only).
