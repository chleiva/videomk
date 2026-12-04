# The creator sees what was understood and what was delivered (AI flow slice 5, R469)

Owner decision 1 of `docs/AI_FLOW_REDESIGN.md` (3 Dec 2026): quiet "we understood" lines before Create and a "what we did with your request" section on the video,
only when something is non-default or was adapted. Built 4 Dec 2026: back end and web app. iPhone and Android: change notes in section 8, nothing built.
No model call, no render, no new cost: both are worded by code from data that already exists (the Creative Brief of slice 2, the delivery record of slice 1).

Switches: there is no new one. The lines exist only with `creative_brief_on`; the record only with `delivery_record_on`. Both are OFF on QA and production today, so
nothing changes anywhere until the lead turns them on (section 7).

## 1. Before Create: "We understood" (web app)

When the creator taps Create, the request is reviewed and the credit confirmation appears ("This video will use 3 credits", R340). The lines sit **inside that card**,
between the bar and the buttons, under a small caption "We understood":

```
This video will use 3 credits
Starts in 9 s
▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬
We understood
✓  No music
ⓘ  A video without narration is not possible yet
ⓘ  Cartoon is chosen from Style
✦  Make it for TikTok (9:16)?   Use
                       Cancel   Pause   Start now
```

- **At most four lines**, one per thing, each a few words, no full stop. Nobody has to reply.
- **Only when something was understood in a non-default way.** A plain request shows no block at all and the card is, to the pixel, the card of before (checked).
  Music and captions are on by default, so asking for them is not a line. A choice made in Video settings is not echoed (the summary row already shows it).
- **Five kinds**, each with its own small mark:

| Kind | Mark | When | Examples |
|---|---|---|---|
| `applied` | check | asked in words, the video gets it | No music · No captions · Plain light background · No whiteboard · Language: Spanish |
| `noted` | check | the writer is told, nothing checks it yet | Made as a list of 5 · Made as a comparison |
| `setting` | sliders | the words ask for one thing, Video settings says another: the setting is used | No captions (your setting) |
| `not_available` | info | asked in words, not possible that way | Cartoon is chosen from Style · A video without narration is not possible yet · The voice is chosen in Video settings |
| `offer` | sparkle | a platform or shape named in the words | Make it for TikTok (9:16)? **Use** |

- **The offer.** A platform or shape in the words is recorded, never applied (the shape is shown and priced before Create). It is shown only when a tap makes a real
  change: the platform is one this stage has and the form does not already say it. **Use** changes the platform and the shape in the form (the length and quality the
  person chose stay), reviews again, and the card comes back with the number for the new shape. Nothing starts by the tap. At most one offer.
- **The countdown** gets one more second per line (5 s with none, 9 s with four): five seconds is enough for one number, not for a number and four lines. Reaching Use
  with the keyboard pauses it, like the card's own buttons (the lines are inside the card for that reason).
- **States.** While the request is checked: nothing (the capsule "Checking your request…" as before). No lines: nothing. The review failed, timed out, or the server is
  older: nothing, and Create goes on exactly as it did. Questions, a stop, not enough credits: no lines. After Cancel the form is back without the lines.
- **Not a dialog.** Nothing is blocked, focus is not moved, nothing above the card moves (checked: the prompt area has the same height before and after).
- **Why inside the card, not above it.** One surface and one reveal (the card's own 280 ms settle; a fade under reduced motion), so the composer moves once, not twice;
  the review answer only exists after the tap, so nothing can appear or shift while the person types.

Tone: short, plain, warm, in the app's language (English, Spanish). The server words the lines; the app shows them.

## 2. On the finished video: "What we did with your request" (web app, watch page)

In the side column, under "The prompt", above "Make another":

- **Made exactly as asked:** one calm line with a green check, "Made as you asked", closed. A tap (or Enter) opens the rows.
- **Something adapted or not available:** "Made with a few changes", open by itself. What changed comes first, each row with its reason; then what was done as asked;
  then information ("Facts were not checked for this video").
- **No record** (a video made before this, or with the switch off): the section is not there at all.

A row is the wish as a person would say it ("Whiteboard look", "No music", "Made as a list of 5") or the name of the thing ("Scenes", "Pictures", "Script"), and, when
it was not simply done, one sentence that says what happened and why ("The look you asked for is not available here yet."). At most eight rows.

## 3. API (additive; full text in `docs/CREATE_API.md`)

**Review**, `POST /users/{user}/videos/brief`, only on the answer that lets the video go on (`status: "ok"`), only with `creative_brief_on`, only when there is a line:

```json
"understood": [
  {"code": "music.off", "field": "music", "kind": "applied", "source": "words", "line": "No music", "evidence": "No music please"},
  {"code": "captions.off.setting", "field": "captions", "kind": "setting", "source": "form", "line": "No captions (your setting)", "evidence": "with subtitles"},
  {"code": "look.cartoon_in_style", "field": "look", "kind": "not_available", "source": "words", "line": "Cartoon is chosen from Style", "evidence": "as a cartoon"},
  {"code": "offer.platform.tiktok", "field": "platform", "kind": "offer", "source": "words", "line": "Make it for TikTok (9:16)?", "evidence": "for TikTok",
   "action": "Use", "apply": {"platform": "tiktok", "aspect": "9:16"}}
]
```

`code` is stable (for tests and analytics); `line` and `action` are in the app's language (`X-Locale`, else the request's); `source` says whether the line comes from the
words or from the form; `evidence` is the exact piece of the request (the creator's own words); `apply` is the form change of an offer. Unknown `kind`: ignore the line.

**Video**, `GET /users/{user}/videos/{id}`, only with a record: each `delivery` entry gains `title` (the short label), and the body gains
`delivery_state`: `"as_asked"` or `"adapted"`. `line` is unchanged.

## 4. Rules the code keeps (`backend/lambdas/common/understood.py`)

1. **Never invent.** A line exists only for a field the resolver lists with high confidence and, for the words, a quote that is in the request. An unsure reading
   ("not sure", status `ignored`) is never a line. A thing that is only the topic ("A world without music") is never a line. A wish that fits no field is not a line
   before Create (it is in the delivery record afterwards).
2. **The same reading as Create.** The lines are worded from `creative_brief.resolve(prompt, form)`: the same words, the same reading (the model's when one is kept,
   else the keyword rules), the same precedence (form > words) the plan step applies. A line cannot contradict the video.
3. **Language.** "Language: Spanish" comes from the one deterministic narration rule (R394, `engine/narration_language.asked_language`), only when the words ask for it
   explicitly and it is not simply the app's language.
4. **Which four.** What will NOT be as the words say is kept first (not available, the form's choice, the offer), then what was applied, then what was only noted.
   Shown in a fixed order: applied, noted, setting, not available, offer; inside a kind: music, captions, narration, sound effects, look, background, text, structure,
   language, voice, platform.
5. **One line per thing.** "No whiteboard" covers the look and the board scenes; "Plain light background" covers the background's motion and colour.
6. **A failure is silence.** Any error while wording: no `understood` key, the review answers as before.

## 5. Accessibility

- The block is a labelled group ("We understood") with a list; the marks are decorative. The lines are said once by the composer's existing polite status region
  ("We understood: No music. No captions."), not by a live region of their own.
- Use is a real button, 44 pt, with the app's focus ring; the countdown rests while it has the focus.
- The video section is a heading, a button with `aria-expanded` and `aria-controls`, and a list; each row says its status to a screen reader ("Adapted: Whiteboard look").
- Text 14 px or more, 4.5:1; marks 3:1; light and dark; tokens only.
- Large text (150 %): lines wrap inside the card, Use goes under the question, and Cancel and Start now stack (before this they pushed out of the card at that size).
- Reduced motion: the card and the lines only fade; no bar; the chevron does not turn.

## 6. Tests and evidence (deterministic, no model, USD 0)

- `backend/tests/test_understood_lines.py`: one line per field in English and Spanish; the 305 requests of the negation corpus with the keyword rules and again with the
  recorded model readings (every line quotes the request, never a line for a topic or an absent field, at most four, fixed order); the form wins; offer rules; the cap;
  the review endpoint with the knob off (answer unchanged) and on; a failure is silence; delivery titles and states.
- `frontend/src/lib/understood.test.ts`, `frontend/src/components/app/understood.test.tsx`: parsing (lenient), the offer's form change, the countdown, the drawn states,
  both languages, the stylesheet (tokens, targets, focus, reduced motion).
- `frontend/src/lib/understood.fixture.json` holds REAL answers of the server code (`backend/scripts/understood_fixture.py`), used by the web tests and the browser check,
  so the two sides cannot drift.
- `frontend/scripts/check-understood.mjs`: real browser, every API call mocked with that fixture: phone 390 and desktop 1440, light and dark, English and Spanish;
  before (a server without the lines), no lines, one, four, the offer (keyboard, Use, the second review), mixed kinds, the form's choice; the watch page with no record,
  made as asked (closed and open), adapted; a failed review; large text; reduced motion. Screenshots in `test-evidence/artifacts/2026/12/`.

## 7. Deploy and switches

Needs a deploy of main (back end and web). Then, on QA first: `plans_admin.py config set creative_brief_on true` (the lines; this is slice 2's switch, so it also turns
on what slice 2 does) and `plans_admin.py config set delivery_record_on true` (the record: only videos made after it have one). Off again with `false`; no deploy.
Old apps ignore the new keys. To verify on QA (costs one normal video): Create "…No music please, for TikTok" shows two lines and the offer; the finished video shows
"Made as you asked" with "No music" inside.

## 8. iPhone and Android: change notes (not built, not run here)

Both mirror sections 1 and 2. Nothing breaks if they ship later: the keys are optional and ignored today.

**Model.** iOS `VideoMKCore/CreateModels.swift` (next to `BriefOutcome.ok(brief:credits:)`), Android `core/` (next to `ReviewCredits`, `core/CreditConfirm.kt`):
`UnderstoodLine { code, kind (applied | noted | setting | not_available | offer), line, source (words | form), action?, apply? { platform?, aspect? } }`.
Parse `understood` of an `ok` answer leniently, exactly as `frontend/src/lib/understood.ts` `parseUnderstood`: known kinds only, one per code, at most four, at most one
offer, an offer needs `action` and a platform or aspect; anything else is "no lines". Add `understood: [UnderstoodLine]` to the `ok` case (default empty).

**The offer.** Port `applyOffer`: set the form's platform and its shape (or the shape alone); keep length and quality; return nil when the platform is not in
capabilities, the shape is not ready, or nothing would change; drop an offer that returns nil before showing it (`usableLines`). On Use: cancel the countdown, apply the
change to the form state, run the review again (the same call Create makes), show the confirmation with the new answer. Never call generate from Use.

**Create UI.** iOS `VideoMK/CreditConfirm.swift` (`CreditConfirmCard`), Android `ui/CreditConfirmCard.kt`: between the bar and the buttons, a `VStack`/`Column`
(spacing 4) with the caption (`create.understood_title`, footnote size, semibold, tertiary) and one row per line: a 16 pt symbol, 8 pt gap, the text (subhead; primary
for applied, noted and offer; secondary for setting and not_available), top-aligned so the symbol sits beside the first line when text wraps.
Symbols: iOS SF Symbols `checkmark` (applied, noted; success colour), `slider.horizontal.3` (setting), `info.circle` (not_available), `sparkles` (offer; primary colour);
Android the matching Material Symbols (`check`, `tune`, `info`, `auto_awesome`). The offer row ends with a text button (primary colour, semibold, 44 pt / 48 dp target)
titled `action`. No lines: draw nothing; the card must be identical to today's.
Countdown: `5 + lines.count` seconds (at most 9); the assistive minimum of 10 s stays. VoiceOver / TalkBack: the block is one group labelled by the caption; post ONE
polite announcement when the card appears: `create.understood_a11y` with the lines joined by ". ". Dynamic Type / font scale: rows wrap; Use moves under the question.
Reduce Motion: no extra animation (the card's own).

**Video UI.** iOS `VideoMK/VideoDetailView.swift` (under the prompt, near `leftOutLine`), Android `ui/VideoDetailScreen.kt`: parse `delivery` as
`parseDelivery` does (rows: status, `title`, `line`; applied rows show the title only; a row without a title uses its line; duplicates once; changed rows first, then
applied, then information; at most eight; state adapted when any shown row is adapted or not_available). Section title `watch.did_title` (the eyebrow style of "The
prompt"); one row button (44 pt): symbol (`checkmark` in success colour for as asked, `arrow.left.arrow.right` for adapted) + `watch.did_as_asked` or
`watch.did_adapted` + a chevron that points down when open; iOS `DisclosureGroup`-like behaviour without its default styling, Android `AnimatedVisibility`. Open by
default only when adapted. Rows: symbol (`checkmark`, `arrow.left.arrow.right`, `minus.circle` for not_available, `info.circle` for not_checked and ignored), title
(subhead; medium weight for adapted and not_available), reason under it (footnote, secondary). Accessibility label of a row: `watch.did_st.<status>` + ": " + title +
reason. No `delivery`: no section.

**Strings** (same keys and texts as the web, `frontend/src/i18n/app-create.*.json` and `app-player.*.json`): `create.understood_title`, `create.understood_a11y`,
`watch.did_title`, `watch.did_as_asked`, `watch.did_adapted`, `watch.did_st.applied | adapted | not_available | not_checked | ignored`. iOS:
`VideoMKCore/Strings/Localizable.xcstrings`; Android: a new `res/values/strings_understood.xml` and `values-es/`. The lines themselves come from the server: never
translate or rebuild them in the app.

**Tests to add** (unit, no device): the parser against `frontend/src/lib/understood.fixture.json` (copy it into the test resources), `applyOffer` cases of
`understood.test.ts`, the countdown seconds, the delivery parser's order and states.

## 9. Decisions made here

- Lines inside the credit card, single column on every width (a two-column grid on desktop was tried and looked ragged with lines of different length).
- A form choice nobody contradicted is not a line; a form choice the words contradict is ("your setting").
- Not-available wishes ARE lines (the creator should know before paying), and they are kept ahead of applied ones when more than four compete.
- Structure ("top 5") is shown although nothing checks it yet (the owner's own example), as kind `noted`.
- The offer keeps the chosen length (picking a platform in the menu also suggests a length; an offer taken at the last second should change only what it says).
- "Made as you asked" also when the record holds only information (facts not checked): information is not an adaptation.
- The countdown grows by one second per line.

## 10. Open points

1. **A wish that fits no field** (`unmapped`, only with the model reading) is not shown before Create. It could be a fifth kind ("not possible yet") once we see real
   ones on QA; they are free text from a model, so they need a look first.
2. **The offer for Cartoon.** "Cartoon is chosen from Style" is a plain line (R323: cartoon only when chosen). An "Open Style" button on it would be one tap closer;
   it needs the owner's word because it nudges towards an experimental look.
3. ~~Two background rows on the video~~ **Closed 4 Dec 2026 (with slice 7):** the video shows ONE row worded as Create words it ("Plain light background") when the words
   asked for both and both were applied (`delivery.view`, field `background`); the stored record keeps one entry per field, and two rows stay when they differ (one adapted).
4. **Spanish word for the request**: the web says "solicitud" (Create) and "La idea" (watch page); the server's older sentences say "petición". Not changed here.
5. **Recording-led videos and decks** get no lines (they have no brief yet; their own note says what was read).
6. ~~A scene type inside a Spanish sentence was the engine's English word~~ **Closed 4 Dec 2026 (with slice 7):** `delivery.SCENE_NAMES` names every scene type in
   Spanish ("Una escena de tipo gráfico…"; a test walks the engine's whole list); slice 6's golden file was regenerated for it. The structure line is plain too:
   "You asked for a list of 5; the writer was told." in place of "The structure you asked for was passed to the writer."
7. Web unit test `src/lib/leaveGuard.test.ts` reports an unhandled error on main with Node 22 (its four tests pass; the full `npx vitest run` exits 1 because of it since 3 Dec; not touched here; main-health).
