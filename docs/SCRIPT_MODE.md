# Script mode: the creator's own text, narrated as written (AI flow slice 7, R471)

Owner decision 3 of `docs/AI_FLOW_REDESIGN.md` (3 Dec 2026): the creator's own text is kept intact, never rewritten and never cut to a length; the length of the
video follows the text and the price follows the length, shown before Create; a text that only LOOKS like a script gets ONE question before Create ("Use your text as
written?"), never a silent rewrite. Built 4 Dec 2026: back end, engine and web app. iPhone and Android: change notes in section 8, nothing built.

Switch: **`script_mode_on`** (runtime knob, `common/plans.py`), **OFF on QA and in production**. Off, nothing anywhere changes (a document marked Script keeps its old one-line
instruction to the writer). No new CDK resource, no new route. No model call was made to build or test this (USD 0).

## 1. What the creator sees (web app)

**The text says how to treat it** ("Read this exactly: ...", "Use my text as written", "palabra por palabra", "sin cambiar nada"; or a document whose chip says Script).
The credit confirmation shows the price of the TEXT's own length and one line among "We understood":

```
This video will use 4 credits
Starts in 6 s
▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬
We understood
✓  No music
✓  Your text, as written (1 min 40 s)
                       Cancel   Pause   Start now
```

**The text only looks like a script** (nobody said what to do with it). The card asks ONE question and waits; nothing starts until it is answered:

```
This video will use 3 credits            (phone: the answers full width,
Choose an answer to continue              As written first, Cancel a quiet
✦  Use your text as written?              line under them)
           Cancel   Make a video about it   [As written]
```

- **As written**: the request is reviewed again with the answer; the card comes back with the number for the text's own length (the price change is visible: "3 credits"
  becomes "4 credits") and the line "Your text, as written (1 min 40 s)"; the countdown runs as usual.
- **Make a video about it**: the question goes, the price stays, the countdown starts. The video is written for the creator, as today.
- **While the question waits**: no bar, no Pause, no Start now, the sub-line says "Choose an answer to continue". A countdown that ended a question by itself would rewrite
  the creator's text silently, which the owner ruled out.
- **Cancel** brings the form back; a changed text forgets the answer.
- **A text longer than the longest video** (12 minutes): "Your text is about 17 min; the longest video is 12 min" before Create; Create refuses with the same words
  (`script_too_long`), nothing is started or charged, nothing is cut.
- **On the finished video** ("What we did with your request"): "Your text, as written", and on a tap "Your text was used as written: every word, in your order."

Words are short, plain and in the app's language (English, Spanish). The server words the lines; the app shows them.

## 2. How the mode is decided (`backend/lambdas/common/script_mode.py`, ONE function for the review, the quote and Create)

Precedence, highest first:

| Source | Example | Result |
|---|---|---|
| the form's answer (`script_mode` field) | As written / Make a video about it | `creator_text` / `ours` |
| a reference document marked Script (the chip, or words the document rule reads) | a `.docx` with the chip on Script | `creator_text`, the document is the text |
| words that declare it | "use my text as written", "read this exactly", "word for word", "don't change my text", "palabra por palabra", "tal cual", "sin cambiar nada", "léelo tal cual", "mot pour mot", "Wort für Wort", "parola per parola", "sem mudar nada" | `creator_text`, the request minus the sentence that declared it |
| the look of the text (heuristic) | a long, finished, spoken text with no request in it | `ask` (the question), never a decision |
| none | | `ours` (today's video) |

- A negated declaration ("don't read it word for word, summarise it") is not one; words that ALSO ask for a rewrite ("use my text but shorten it") give `ours`, reason `rewrite_asked`.
- A declaration with fewer than 12 words left to read is `ours`, reason `no_text`. A web page is always retold (R475), never read as written.
- **The heuristic** (`looks_like_script`), precision first: at least 60 words and 4 sentences; at least 80 % of the sentences finished (. ! ?); no instruction to us in the first
  sentence ("Make ...", "Explain ...", "Haz ...", "I want a video ...", "a video about ...", "can you ...") and at most one in ten after; at most one in ten sentences that direct
  the video ("the video should start with ...", "add calm music", "la narradora debe ..."); not a list of notes; not mostly questions; sentences of spoken length (6 to 40 words).
  Corpus `backend/tests/fixtures/script_mode/corpus.json`: 32 rows (12 positives, 20 negatives; English, Spanish, French, German), all right. "Make a video about ..." in front of
  a finished story never asks (tested for seven request openings in EN and ES).

**The creator's text** (`creator_text`): a document is read whole. In the request, the declaration's sentence (up to its full stop, colon or line end) is taken out: at the start
"Read this exactly: <text>" keeps what follows, at the end "<text> Please use my text as written." keeps what comes before.

## 3. The engine: the words are fixed, by code

1. **Beats by code** (`script_mode.split_beats`): whole sentences packed to about 28 words a beat (a paragraph end closes a beat), never over 45 words unless one sentence is
   longer, then cut at a comma, semicolon, colon or dash (at most 70 words, the engine's own limit); a beat under 6 words joins its neighbour; more than 84 beats packs more
   words per beat. A sentence ends at its mark only before a space, so "3.5 km" or "e.g." never split a word. `" ".join(beats).split() == text.split()`: the same words, in order,
   with their punctuation (tested on every corpus positive, a 1,900-word text, a 90-word sentence, abbreviations and decimals).
2. **The plan step** (`engine/handlers/plan_handler.script_beats`) reads the text again from where it came from (the request, or the document under the person's own prefix) and
   checks its fingerprint (sha-256 of the words) against the one Create priced. A mismatch (expected never) makes today's video and records `verified: false`.
3. **The writer** (beat sheet, `engine/v3/stages`) gets the numbered fixed beats ("THE NARRATION IS FIXED ... return EXACTLY N beats ... copy each line unchanged ... your work is
   the pictures") and chooses scene type, intent and chapter per beat FROM the text. A fixed text is written in one call (never the staged long-video path).
4. **Enforced by code after every answer** (`stages.fix_narration`): the writer's beats are matched to the fixed beats (by index, else by their opening words, never backwards);
   each keeps the writer's pictures and gets the creator's words; a beat the writer left out gets a plain picture beat; the writer's pauses go. A repair round may change the
   pictures, never the words. The beat-sheet checks of words per beat, total length and stated durations do not apply (they would ask the writer to change the words).
5. **Nothing after it touches the words**: no lengthening call, no `fit_script` cut, no audio sentence cut (`timeline_handler.fit_speech`), no stretch of the timeline to an
   estimate: the length is the measured narration (`timeline_handler.fixed_text`). `director.settle_fixed` checks the finished plan word for word, puts any changed beat back,
   and stores `plan.script_mode = {mode, beats, words, restored_beats, verified}`.
6. **Fact check still runs, as a note**: the grounding check flags against the research notes (not against the text itself) and makes no rewrite call
   (`grounding_check_and_rewrite(flag_only=True)`); every unsupported specific is kept and listed (`unverified_claims`, the record's `facts.unverified`).
7. **Safety still runs**: the request check reads the whole request (up to 10,000 characters); an attached document goes through the existing document safety gate (the whole
   text when short, else 8 samples). A stop is a stop; nothing is ever cut out of the text for safety.
8. **Speech**: Polly reads the narration as written. The pronunciation help (R297) only respells foreign NAMES for the voice, never the caption text, and refuses a respelling with
   another number of words (tested). Numbers and abbreviations are read by Polly from the text as it stands; the caption shows the creator's characters.
9. **Delivery record**: `script_mode` `applied` with reason `script_as_written` ("Your text was used as written: every word, in your order."); `adapted` with `script_not_verified`
   if the final check failed; `not_available` with `rewrite_asked`, `no_text` or `too_long` when declared but not done. The note `script_words_restored` (information) counts the
   beats the writer answered with other words.
   **R498 (4 Dec 2026): nothing else says the text changed unless something did.** QA video D (`cf3bc217`, deploy round 3) was word for word, yet its record also said "The script
   was shortened to fit the length you asked for." (`length_cut`) and "Some specific claims could not be confirmed and are stated more generally." (`facts_rewritten`), so the
   video read "adapted". Root cause: the plan's final word-count check (`stages.assemble`: `plan.length_problem` / `long_problem`) still measured the fixed text ("the narration
   totals 90 words ... a 33-second video needs about 65 ... Cut about 25 words": the speech estimate and the word rate of short videos differ), and the flag-only fact check left
   "grounding: 0 beat(s) had the unverified sentence dropped by code, 2 unverified specific(s) stay ..."; both were untyped sentences and `common/delivery.py` read them by their
   words (`^length: .*cut `, `^grounding: `). Now: the check does not run on a fixed text (no length note can exist for it); outside script mode it runs as before but its notes
   are typed information (`length_check_long` / `length_check_short`: a measure of the writer's text before the length steps; a real cut or lengthening keeps its own typed
   `length_cut` / `length_extended`); the fact check's kept-specifics line is typed where it is made: `fact_sentence_dropped` (ladder on) or `facts_rewritten` (ladder off) only
   when a sentence was really dropped, else the information code `facts_kept_unverified` (the record's `facts.unverified` already says the specifics stay); the deck planner's
   rewrite line is typed `facts_rewritten`; and the delivery table no longer matches `length:` / `grounding:` sentences by text (an untyped one is `other`: logged, never shown).
   A script-mode video whose plan changed nothing has exactly: `script_mode` applied, the form's switches (e.g. `language`), and information (`facts.unverified`): state
   `as_asked`. A real change (e.g. a picture over the image budget became a text card) still shows. Outside script mode one record changes: a video whose writer's text measured
   long but that the length step did not cut no longer says "shortened" (QA logs of 3 Dec show such videos, e.g. "66 words ... Cut about 8 words" with no cut), and a video whose
   fact check flagged beats counts them once (the kept-specifics line no longer added one to `n`).

## 4. Length, price, limits (R404, R358)

- **Length** = the estimated speech of every beat (`engine/length.estimate_speech`, the measured rates of the language's voice) plus the timeline's silences around each spoken
  beat (0.40 s + 0.55 s): `script_mode.seconds`. The minutes the price is computed for: `max(0.25, seconds / 60)`. The finished video's length is the measured audio.
- **Price**: the SAME rule as every video (credits per started minute of `common/pricing`, the resolution multiplier, the attachments and pages of a document as before). No
  credit price of its own (section 5). The quote, the review and Create read the request with `script_mode.decide`, set `target_minutes` to the text's minutes (whatever the
  form's length says) and bind `script:<words>:<fingerprint>` into the price token: a text changed after the quote is re-reviewed (`409 price_changed`), never charged silently.
- **Limits**: the longest video (12 minutes, `sf_launcher.MAX_MINUTES`) and the plan's longest video, exactly as for a length the creator chose (`explicit_length`, like a
  recording-led video): the plan's limit is an issue in the quote and its refusal at Create. Over 12 minutes: `script_too_long` (never cut). A typed request stops at 10,000
  characters (about 11 minutes of speech); a longer text comes as a document (the document's page credits apply as before).
- **Auto length**: answered `auto.reason: "script"` with the text's length (`auto_length.for_script`).

## 5. Cost (R358)

Script mode removes the lengthening call and the fact rewrite and adds the fixed text to the writer's prompt (about 1.3 tokens a word: about USD 0.005 for a 12-minute text at
the writer's input price). Speech and render are per minute, which the per-minute credits already cover. So: **no credit price of its own**; a guard line instead.
`backend/scripts/margin_report.py` prints `SCRIPT MODE (the creator's text as written ...)`: the P90 cost per started minute of the completed videos that carry the row attribute
`script_mode: "creator_text"` against the other videos', and says `OVER: needs a price` when the ratio passes 1.10 (`SCRIPT_PER_MIN_RATIO`). Pinned by
`tests/test_margin_report_r358.py`. Spend of this slice: USD 0.00 (no model, speech, render or video call).

## 6. API (additive)

- **Request field** (review `options` and `credits_for`, quote body, Create body): `script_mode`: `"as_written"` | `"about"` | `"auto"` (absent = `auto`). Anything else: 400.
- **Quote** (`POST .../videos/quote`) and the review's `credits` block: `script_mode` (only with the knob on, when something was decided):
  `{"mode": "creator_text" | "ask" | "ours", "source": "form" | "document" | "words" | "inferred", "text_from": "prompt" | "document", "evidence": "<the creator's words>",
  "words": 312, "seconds": 104, "minutes": 1.7333, "too_long": false, "max_minutes": 12.0, "reason": "form_about" | "rewrite_asked" | "no_text" | "too_long"}`;
  `minutes` of the quote is the text's length; a text over 12 minutes adds the issue `{"code": "script_too_long", "message", "minutes", "max_minutes"}` (`allowed: false`).
- **Review** `understood` (the lines of slice 5): `script.as_written` (`applied`, "Your text, as written (1 min 40 s)"), `script.too_long` (`not_available`), and the new kind
  **`ask`**: `{"code": "script.ask", "kind": "ask", "source": "inferred", "line": "Use your text as written?", "answers": [{"id": "as_written", "label": "As written",
  "apply": {"script_mode": "as_written"}}, {"id": "about", "label": "Make a video about it", "apply": {"script_mode": "about"}}]}`. An app that does not know `ask` ignores the
  line (the parsers keep known kinds only): it then makes today's video, as before.
- **Create**: 400 `{"code": "script_too_long", "message", "minutes", "max_minutes"}`; the workflow input carries `script_mode: {mode, from, source, words, seconds, fingerprint}`
  (never the words, R353); the video row carries `script_mode: "creator_text"`.
- **Video**: `delivery` entry `script_mode` as in section 3.9.

## 7. Tests and evidence (deterministic, no model, USD 0)

- `backend/tests/test_script_mode_s7.py`: the corpus, the declarations and their negations (EN, ES, FR, DE, IT, PT), the creator's text, splitting invariants, the length
  arithmetic and the engine limits, the decision's precedence and the knob, **verbatim enforcement** (a recorded-answer planner run in which the writer rewrites a beat, changes
  words in another and drops a third: the finished plan says the creator's text word for word; no lengthening call, no length cut, no rewrite call), `settle_fixed`, the fact
  check in flag-only mode, the pronunciation help, the plan step's fingerprint check, the timeline rule, the brief, the review lines (EN, ES), the delivery record, Create's field.
- `backend/tests/test_script_mode_delivery_r498.py` (R498): the recorded planner answers of the script-mode tests replayed for three scenarios (en, es, a 30-second TikTok)
  at the text's own length: exactly one `script_mode` entry, no `length_s` / `facts` / `script` entry, state `as_asked`; the case of video D (a fixed text the old check would cut)
  never runs the check, and a real change (image budget) still shows; QA video D's saved plan, logged warnings and stored record (`tests/fixtures/script_mode/video_d_r498.json`)
  rebuilt: the stored record minus the two false entries, nothing else false; outside script mode a real cut still says "shortened" once and a flag counts its beats once.
- `backend/tests/test_script_mode_price_s7.py` (moto): the quote's length and price, Create charges exactly the quote and hands the plan step the fingerprint not the words,
  a changed text is re-reviewed, the question then As written / Make a video about it, a text over the limit is never cut, the knob off changes nothing, the review's line and price.
- `backend/tests/test_margin_report_r358.py`: the SCRIPT MODE line.
- `frontend/src/lib/scriptMode.test.ts`, `frontend/src/components/app/understood.test.tsx`: the parser (the question needs exactly its two known answers), the drawn question,
  the waiting card, the phone layout, both languages. The answers are the REAL server answers (`frontend/src/lib/understood.fixture.json`, `backend/scripts/understood_fixture.py`).
- `frontend/scripts/check-script-mode.mjs`: real browser, every API call mocked with that fixture: phone 390 and desktop 1440, light and dark, English and Spanish; before
  (a server without script mode), the question (nothing starts while it waits), As written (re-review with the answer, the price changes, Create carries the answer and the new
  token), Make a video about it (keyboard, no second review, the countdown runs), declared in words, too long, the finished video; large text 150 %.
  Screenshots in `test-evidence/artifacts/2026/12/` (names `*script_*`).

## 8. iPhone and Android: change notes (not built, not run here)

Nothing breaks if they ship later: an app that does not send `script_mode` and ignores `ask` lines makes today's video.

**Model.** Add `ask` to `UnderstoodLine.kind` and `answers: [{id: "as_written" | "about", label}]` (iOS `VideoMKCore/CreateModels.swift`, Android `core/`). Parse exactly as
`frontend/src/lib/understood.ts` `parseUnderstood`: an `ask` line needs exactly the two known answers (by `id`, else `apply.script_mode`), at most one `ask`; else drop it.
Form state: `scriptAnswer: auto | as_written | about`, reset when the prompt text changes; send `script_mode` (when not `auto`) in the review's `options` AND `credits_for`, in the
quote body and in Create.

**Create UI** (iOS `VideoMK/CreditConfirm.swift`, Android `ui/CreditConfirmCard.kt`). With an `ask` line:
- The countdown does not start (no bar), Pause and Start now are hidden, the subtitle is `create.confirm_choose` ("Choose an answer to continue" / "Elige una respuesta para seguir").
- The line: SF Symbol `sparkles` / Material `auto_awesome` in the primary colour, the question in subhead semibold. No "We understood" caption when the question is the only line.
- The buttons: phone, one column, full width: the LAST answer (As written) as the filled primary button, then the other as the outlined button, then Cancel as a quiet text button
  (like Pause). Tablet/landscape wide: one row, right-aligned: Cancel, Make a video about it, As written (filled). 44 pt / 48 dp targets. VoiceOver/TalkBack: the buttons are a
  group labelled by the question.
- As written: set `scriptAnswer`, run the review again (the same call Create makes), show the new card (its price and the line "Your text, as written (…)"). Make a video about it:
  set `scriptAnswer`, drop the question line, start the countdown with the card's full time; no new review. Never call generate from an answer.
- Create returns 400 `script_too_long`: show its `message` as today's other 400s (nothing was charged).

**Strings**: `create.confirm_choose` (EN, ES). The line texts and button labels come from the server (`script.*` in `common/understood.py`): never translate them in the app.

**Tests to add**: the parser against `understood.fixture.json` (`script_ask`, `script_as_written`, `script_words`, `script_too_long`), the waiting card (no countdown, no Start now),
the answer flows (As written reviews again with `script_mode`, about does not).

## 9. Decisions made here (for the lead to confirm)

1. **The card waits for the answer** (no countdown, no Start now while the question is shown). The question exists to avoid a silent rewrite; a timer that answers it would be one.
2. **As written is the filled answer** (the creator pasted what clearly reads as a script; the higher price is shown right after, before anything starts, and Cancel is there).
3. **Too long is refused, not trimmed.** The design's "creator_text_trimmed" (whole sentences removed to fit, with a count) is NOT built: the owner's rule is "never cut", and a
   trimmed text needs its own question. A text over 12 minutes gets the plain line and the 400; open point 1.
4. **The fact check flags and lists; it never rewrites** the creator's text (the design: "a fact concern becomes a note"); the check reads the research notes, not the text itself.
5. **A long sentence is cut at a clause mark** into two beats (same words, same order): the engine's beat holds at most 70 words.
6. **The writer still sees the request as its topic** (research, language and look decisions need the content); the fixed beats come in addition. About USD 0.005 at 12 minutes.
7. **No credit price of its own**; a guard line in the margin report instead (section 5).
8. **The language of the estimate** is the form's language, else the text's own (`engine/language.heuristic`), else English.
9. **No picture name lines** (R499, lead decision 4 Dec 2026): a script-mode video shows no planner-written strap on the system's images and clips (the creator wrote every word; QA video D
   showed "bakery worker shaping dough"). The "Illustrative image" notice stays. `engine/style_plan.no_name_lines`; docs/END_HOLD_AND_PICTURE_LABELS_2026-12-04.md.

## 10. Open points

1. **Trimmed mode** ("Shorten it for me": remove whole sentences to fit, say how many) for a text over the longest video or the balance.
2. **The plan's limit** (e.g. a Free plan's 45 s) answers a long text with the plan-limit message of a chosen length; a line that says "your text is about 2 min; your plan's
   longest video is 45 s" would be clearer (needs the review to read the plan's limit).
3. **Paid check** (design section 5.2, video 2: "45 seconds from a pasted script, use my text word for word", about USD 0.15 to 0.25) waits for the lead's go: words of the narration
   equal the text, captions equal the text, measured length vs the estimate, `plan.script_mode.verified`, the row's `script_mode`, `margin_report.py` line.
4. **Documents over 6,000 words**: the writer's prompt carries the whole fixed text (up to 12 minutes, about 1,700 words), so the 36,000-character planner cut does not apply
   to the words; very long documents are refused as too long before that.
5. **Mobile** (section 8) not built.
