# R406: "A word or name is wrong" (fix a word on a finished video)

Owner, 2 Dec 2026 (QA): the video of his son shows the board text "Preguntas a Matías" and captions with "Matías"; the real name is "Mattia" (Italian). The voice says it right; the speech-to-text (Amazon Transcribe, Spanish) wrote it the Spanish way.
This is the parked "fix a word" idea of `docs/REQUEST_REVIEW_R396.md` (it shares only the principle that a person's correction is HARD), built on the existing edit path. Backend and web are built; Android and iOS are specified in section 9.

Status: built, merged to main (14b26896) and live on QA; one real QA edit verified (section 8). Not on prod. Cost: USD 0 of model spend for the build; the one QA check cost about USD 0.009.

## 1. What the person sees

On a finished video's menu: **A word or name is wrong**. One short sheet:

1. Two fields, **Wrong** (what the video shows, e.g. Matías) and **Right** (e.g. Mattia).
2. A plain note under them: "We write it exactly as you type it, capitals included. Where the video shows the word in capitals, it stays in capitals. Accents do not matter when finding the word." (Case-sensitive note.)
3. A switch **Remember this spelling for my future videos**, OFF by default, with its GDPR words (section 6).
4. **See what will change** (nothing is written or charged yet) shows: `Matías → Mattia`, "12 places will change: 9 in captions, 2 in board text, 1 in titles", whether the sound changes ("Your own sound does not change: only the text on screen" for a video that keeps their recording; "2 spoken lines are re-voiced" or "It sounds the same, so the voice is kept" for a voiced video), the price ("Free. 2 more free fixes on this video after this one", or "This fix costs 1 credit"), then **Fix it**.
5. After Fix it: "Done. We are re-making only what changed. The earlier version stays in case you want it back." with **Undo this fix** (the old text comes back as a new revision; free).
6. The sheet also lists the spellings the person asked us to remember, each with a delete button, and "Delete all".

Errors are plain: not found ("We could not find that word in this video"), too long for the screen (names the limit, nothing is changed), not allowed text, busy (a render is running), not enough credits.

## 2. The API contract (no new route: the existing `POST /users/{u}/videos/{v}/edits`)

The main stack is at 496 of 500 resources, so the fix is a new typed op of the existing editor call (`ops: [{op: "fix_word", wrong, right, remember?}]` and `{op: "fix_word_undo"}`), alone in its `ops` list (anything else mixed in: 400; any other op on a recording-led video is still 409 `not_editable`).

| Call | Body | Answer |
|---|---|---|
| Preview | `{ops: [{op: "fix_word", wrong: "Matías", right: "Mattia"}], mode: "final", quote: true}` (`base_rev` optional: absent = the current revision) | 200 `{rev, mode, edit_quote, fix_word: {wrong, right, kind: "recording"\|"beats", places: {captions, board, titles, narration, cards}, total, beats, spoken_same, dub_skipped, warnings: ["dub_not_changed"], revoice: {lines, chars, usd}, free, free_per_video, free_left, fixes_done}}`. Writes and charges nothing; the preview of a voiced video writes nothing either. |
| Confirm | same op, `base_rev` = the preview's `rev`, `mode: "final"`, `price_token` = the preview's `edit_quote.token` when the fix is not free, `remember: true` only if the person turned the switch on | 202 `{rev, mode, message, charged?, fix_word: {..., remembered?}}`; the edit workflow starts on the new revision |
| Undo | `{ops: [{op: "fix_word_undo"}], base_rev, mode: "final"}` | 202 as above (`fix_word: {undo: true, from_rev}`); 409 `fix_word_nothing_to_undo` |

Errors (all with `code` and a localised `message`; EN and ES `fixword.*` in `common/i18n.py`): 400 `fix_word_bad_text`, `fix_word_too_long_text` (40 characters), `fix_word_blocked`, `fix_word_same`; 404 `fix_word_not_found` (`dub_skipped` says how many places are in a translated voice); 422 `fix_word_too_long` (`overflow: [{where, limit, text}]`: the new text does not fit; nothing is changed) and `fix_word_invalid`; 409 `edit_quote_required` / `price_changed` (a fix that is not free needs the quote token, as for any edit), 409 busy/stale, 402 `insufficient_credits`.

Other contract changes:
* `GET .../videos` and `GET .../videos/{id}`: `can_fix_word: true` on a finished video with a saved plan (recording-led or not). Show the menu item only then.
* `GET .../library/summary`: `spellings: [{wrong, right}]` (newest first). `POST .../library/prefs` accepts `{spellings: {remove: "<wrong>"}}` or `{spellings: {clear: true}}`; the answer is the prefs with `spellings`. Nothing else can be set there.
* New knob `fix_word_free_per_video` (default 3).

## 3. The engine (`backend/lambdas/engine/fix_word.py`, pure: no model, no speech, no network, USD 0)

* **Matching.** Whole words only, accent- and case-insensitive (Matías, MATÍAS, matias, a decomposed accent), also inside `Matías's` and `Matías-Luis`, never inside `Matíasito` or `tuMatías`; a phrase of two words is allowed. The replacement is written exactly as typed; where the found word was ALL CAPS it is written in capitals (MATÍAS → MATTIA).
* **Where.** Every string of the saved plan that is text on screen or narration: the plan title and description; recording-led plans: caption cues and their karaoke word rows, the split layout's headline, board titles and labels, inserts, chapters, lower thirds and other layer text; voiced (beat) plans: narration, chapter, every card's text (title, bullets, diagram nodes, quotes ...). Never touched: ids, picture names (`draw`), the board items' spoken `say` word (it only ties the pen to the time the word is said), file keys and S3 locations, voices and timings, the recording itself, the cut (`spine`), the cut-out, `look`, and the translated dub text (reported as `dub_skipped`, with the warning `dub_not_changed`: the second voice keeps saying it as before).
* **Safety.** `clean_term` on both words: letters of any language, digits, space, hyphen, apostrophe and full stop only; 1 to 40 characters; at least one letter; no `< > & % : ; \ / " { } $ _`, no control character, no address (`http`, `www.`, `..`); the same deterministic word screen as a prompt (`common/safety.screen`). Nothing typed is ever put into a filter graph or markup: the text is drawn by Pillow in the renderer, and the plan is edited as data.
* **Fit.** A longer name can overflow. Per-field caps (title 60, headline 110, caption cue = the frame's caption band, card fields as their sanitizers) are checked before anything is written; the cue and split checks of the plan run on the result. If any place would overflow, the whole fix is refused with `fix_word_too_long` and the list of places; nothing is half-changed. The boards re-fit by their own renderer (the label shrinks inside its box); the check is the guarantee that the text fits at all.
* **Voiced videos.** A changed narration line goes through the normal edit path: its audio is addressed by the hash of the text the voice is given, so only the changed lines are voiced again (Polly generative). A change of capitals only sounds the same: the audio is copied to the name of its new text and the beat step only measures the word times again (no Polly). A respelling kept for the old spelling (`plan.say`) is dropped, so the voice reads the right word as written. The preview says how many lines are re-voiced and the estimated cost (`revoice.usd`, from the characters).
* **Revisions.** The fix is a new plan revision (`plan_r{N+1}.json`) with a log entry `{wrong, right, from_rev}` in `plan.fix_words`; the old plan and its MP4 stay. Undo writes yet another revision whose plan is the old one (content-equal), so every chunk comes from cache.

## 4. The re-render touches only what changed (no re-planning, no speech-to-text, no new model call)

The fix writes a plan and starts `edit_video_workflow_v2` exactly as any edit does (`editor_apply.py`): EditPrep finds the beats that need audio or photos (none for a recording-led video), the timeline is rebuilt from the plan, and every render chunk is addressed by the hash of its content, so a chunk whose text did not change is a cache hit. For a recording-led video the audio step re-cuts the same sound from the original (the recording's own audio is unchanged; nothing is transcribed again because the words are in the plan). Measured and proved: section 8.

One thing the existing path does not avoid: the chunk that CONTAINS the changed text is rendered again whole, and when it holds the person cut-out the mask for that span is computed again (local compute inside the render function, no model call, no per-call cost beyond render time). A mask cache across revisions would remove it; it is not built (see "Not built").

## 5. Cost and credits (R358)

* Real cost of one fix: render of the changed chunks only (measured on QA: a 21 s 1080p video with the person cut-out, both of its chunks re-rendered, cost USD 0.0088; at the R358 value of USD 0.15 a credit that is 6 percent of one credit), plus Polly only for re-voiced lines (about USD 0.03 per 1,000 characters, a sentence is a fraction of a cent).
* So the first **3 fixes per video are free** (knob `fix_word_free_per_video`, default 3: the lead can change it without a deploy), and every undo is free and not counted. The quote says so ("Free. 2 more free fixes on this video after this one"). From the 4th fix the usual edit price applies: the minimum of an edit (`edit_min_credits`, 1 credit at today's scale) plus what a voiced video re-makes (scenes at `edit_scene_credits`, voices). A preview is always free.
* The quote token (`edit_token`) is bound to the video, the revision, the price and `fix_word.done` (how many fixes the video has), so the person is never charged more than shown and a changed count asks again (`price_changed`). Credits are taken before anything starts and returned if the edit cannot start or fails (`edit_failed_handler`, once). A free fix whose render fails does not use up a free slot (`give_back_fix`: the row's `fix_word_n` goes back by one, once, for that revision only).
* Knob off (`edit_pricing_on` false, the default): every fix is free, as every edit is.

## 6. The person's own spellings, and the feedback to us

* **Remember this spelling** (off by default). When on, the pair is stored as ONE row per person in the existing library table (`user_id` + `sk = "vocab"`; no new table or resource; `common/my_spellings.py`), at most 50 pairs. It holds only what they typed (wrong, right, time). For their LATER videos: (1) `understand_media._keep_recording` corrects the transcribed words with the pair (exact whole word, accent- and case-insensitive; logged in `recording.json stt_fixes` with reason `saved`), before captions and boards are built from them; (2) the right spellings are `saved` hint terms for the R380 speech hints. Deletable in the sheet (and `POST library/prefs`), part of the account data export (it is not an internal row) and deleted with the account (the whole partition goes). The per-video Transcribe custom vocabulary (asynchronous, minutes to become READY) stays unused, as decided in `docs/STT_HINTS_R380.md`; a saved pair is deterministic and immediate.
* **GDPR plain words** (shown under the switch): "Off by default. If on, we keep this pair, and only this pair, tied to your account, to correct the speech-to-text in your later videos. You can see and delete it in your settings, and it goes when you delete your account." One pair of words about a name is the person's own data; it is never read by other users.
* **For the lead.** Every published fix writes `{w, r, rev, n, at}` to the video row (`fix_word_log`, the last 10) and a `FIX_WORD` log line (the words themselves are only in the row). Which words the recogniser misses: scan the Videos table for `fix_word_log`. Nothing else of the video is copied.

## 6b. Interim workaround for the owner, before it ships (answered with a live probe)

* Typing the name in the prompt on a NEW video does **not** fix this case. R380's speech hints need the transcript word to be a near match of the typed name (edit distance up to 30 percent AND the same consonant skeleton); `Matías` against `Mattia` is distance 2 and skeletons `mts` against `mt`: the probe (`stt_hints.near_match`) returns no match in Spanish, Italian or English, and the transcript is left alone. And the typed name never reaches the board labels on its own: boards are built from the transcript words.
* Today the only ways to get "Mattia" on that video: wait for this feature (it is on QA after the deploy of this branch: menu **A word or name is wrong** on the video), or re-create without captions/boards for that word. After the deploy, on QA: open the video, menu, Matías, Mattia, See what will change, Fix it.
* Possible follow-up (not done, a lead decision): teach `stt_hints` double-consonant and vowel-ending slips for typed names (Matías/Mattia, Nicolás/Nicola); risky for real words, needs its own tests.

## 7. Failure and busy states

* A render running: 409 busy (the lock of the edit path, 45 minutes at most). A stale revision: 409 stale. Nothing is written on any refusal.
* Render fails: the video keeps its last good version; the edit session is marked failed; credits and a free slot come back. The failed revision's plan stays in the bucket; undo is not offered for it (it is the current revision's log that Undo reads).

## 8. Tests and verification

* `backend/tests/test_fix_word_r406.py` (54 tests, invented content, moto, no model, no render): typed-word checks (accepted names; markup, escapes, address, length, safety screen); one string (accents, capitals, boundaries, phrases, decomposed accents); a recording-led plan and the real saved plan of the golden lightboard QA video (text changes, ids/times/cut/cut-out/sources identical, input never mutated); not found, same, dub kept, overflow refused, undo; voiced plans (narration/cards/title changed, `say` dropped, only changed lines get new audio hashes), capitals-only keeps audio (copy proved, nothing re-voiced); price (3 free, 4th pays the minimum, undo free, quote token bound to the count); the editor call (preview writes nothing; fix starts a new revision, old plan kept, row counters and log; undo; remember toggle on/off, list and delete through the library prefs call; saved pairs applied to a later recording; refusal of bad text in two languages; a free fix whose render fails gets its slot back, a paid one its credit back, once; other ops still refused on a recording; account export covers the row).
* `backend/tests/test_fix_word_cdk_r406.py`: synth of the main stack: the editor function gets one variable and one Get/Put/Delete statement on the library table, no new resource (500 limit).
* Web: `frontend/src/lib/fixWord.test.ts` (typed words, preview parse, places line in EN and ES, list flag, saved spellings).
* **One real QA edit (3 Dec 2026, main 14b26896 deployed to QA)** on the golden lightboard video of the throwaway QA user (recording-led, split layout, person cut-out, 21 s, 1080p): fix `yeast` -> `Levadura` (invented words). The preview said 4 places (2 board, 2 captions), free, 2 free fixes left; the confirm started the edit workflow on rev 2 and it finished in 91 s. Results:
  * Audio: the decoded audio stream of rev 2 has the same md5 as rev 1 (`ea1c5f8d...`) and so does the compressed AAC stream (`3f8c9988...`): the recording's own sound is unchanged.
  * Row: `c_render` went from USD 0.007944 to 0.016704 (the re-render cost **USD 0.0088**); `c_stt`, `c_digest`, `c_script`, `c_intake` and `cost_usd` did not change: no speech-to-text, no model, no re-planning, no voice. `fix_word_n` 1, `fix_word_log` `[{w: yeast, r: Levadura, rev: 2, n: 4}]`. Total live spend of the check: **about USD 0.009** (cap USD 0.50, one render, no retry).
  * Picture (frames at 1, 6, 11 and 16 s, before and after side by side: `scratchpad/fwqa/before_after.png`, hashed in the evidence entry): the board label and the caption word changed, the cut-out person is intact, the pen writes the new word at the same times, the title and the other boards are the same. The board re-fits its own layout to the longer word (the header and boxes shift a little), so on this short video both of its two render chunks were made again (`cn 2 of ct 2`, scope `whole_video`); on a long video only the chunks that hold the word are.
  * Not touched: rev 1 (plan, MP4) stays, undo is available (not exercised live: one edit only).
  * Found on the way: the API Gateway request model of `/edits` required `base_rev`; it no longer does (the handler still requires it for every other edit). That was the only gateway change.

## 9. Spec for the phones (Android and iOS: later)

* Entry: video detail menu **A word or name is wrong**, only when the video record has `can_fix_word: true`.
* Sheet: two single-line fields (Wrong, Right; 40 characters; autocorrect, autocapitalisation and spell check OFF; keyboard "name"), the case note, the Remember switch (OFF), primary button **See what will change**. Check the same rules as the server before the call (letters, digits, space, hyphen, apostrophe, full stop; at least one letter; different words); the server decides.
* Preview call: `POST .../edits` with `{ops: [{op: "fix_word", wrong, right}], mode: "final", quote: true}` (omit `base_rev`); read `fix_word.places`, `total`, `free`, `free_left`, `warnings`, `revoice.lines`, `kind`, and `edit_quote.credits/token`; show them as in section 1. Confirm: same op plus `base_rev` = the preview's `rev`, `price_token` when not free, `remember: true` only when the switch is on.
* After Confirm: the existing edit-progress screen (R276) for the video; on success the video shows the new revision. Undo: `{op: "fix_word_undo"}` with the current `rev`.
* Spellings list: from `library/summary.spellings`; delete with the prefs call. Where: video settings or the library menu, wherever the app keeps "My data".
* Strings: `fix.*` keys of `frontend/src/i18n/app-library.{en,es}.json` are the reference text (plural forms for places and credits).
* Tests the apps should have: the typed-word rules, the places line, a free and a paid preview, the 422 overflow message, undo.

## 10. Not built (decisions for the lead)

* Dub text (a translated second voice) is not changed: its audio would be voiced again whole. The preview warns. A re-voice of the changed dub segments only is a small follow-up.
* Mask cache for the person cut-out across revisions (the changed chunk recomputes it).
* Fixing a word inside the recording's own picture (a sign on a wall) is out of scope: only text we drew.
* A bulk "fix several words" sheet: one fix at a time (each free up to 3, then the edit minimum).
* A smarter speech hint for sound-alike names (section 6b).
