# AI flow redesign: one reading of the request, honoured everywhere, with a record of what was delivered

3 Dec 2026. Investigation and design only. No code was changed, no model, speech or render call was made (owner rule: no live spend now). Costs below are estimates from numbers already measured in our own docs; they are marked as estimates.

Who this is for: the product owner. Plain words first; file references are in the appendix.

---

## 0. Summary

1. All eight reported symptoms are real. Two were proved by running our own word rules offline: "No whiteboard please" is read as a whiteboard wish, and "plain white background" is read as a moving 3D loop with the paper theme.
2. The root cause is not a set of bugs. It is one missing design property: **the creator's wishes are never read once, into one typed object, that every stage must obey.** Today about ten separate readers look at the same words (seven sets of keyword rules and three or four small model calls), each for its own stage, and they do not share results. Two of them can disagree about the same sentence, and the earlier one wins.
3. We already built the right pattern, but only for one route: when the creator keeps their own recording, the request check returns a typed "edit intent", code enforces it, the explicit form choice wins over the words, and the creator gets a line saying what was done differently. Narrated videos (most videos) have no equivalent.
4. Our working hypothesis was partly wrong in two places. The writer does receive the whole request. And a repair loop with validator feedback does exist (two rounds per stage). The real gaps are that the stages owning music, voice, captions and background never see the request, that the validators check form and never intent, and that when repair runs out the only outcomes are a silent text card or a failed video.
5. Proposal: a **Creative Brief** (typed, with a quote from the request as evidence for each field, refusals as first-class values) produced by one small model call at the request check, resolved by code (form choice > explicit words > inferred > default), and read by every stage in place of the raw text.
6. After the model has understood, everything is enforced by code. "No music" takes the same path as the Music = Off switch, which already works.
7. Repair gets one more kind of problem ("the brief asked for X and the plan does not have it") inside the existing two rounds, and a **degrade ladder** replaces the jump from "chart" to "text card" and from "script problem" to "failed video".
8. A **delivery record** (asked / delivered / why) is stored with every video and shown to the creator: a quiet "we understood" line before Create and "what we did with your request" on the finished video.
9. Added model cost: about USD 0.0005 to 0.003 per video (estimate), which is at most 2 % of what one credit covers. Folding four existing small calls into the brief makes the net change close to zero. No price change is needed; a margin-report line is.
10. Nine small slices. The first two need no model at all. Five depend on owner decisions (section 7).

---

## 1. What is true: the symptoms, checked in code

| # | Symptom | Verdict | What the code does |
|---|---|---|---|
| S1 | "no music", "no captions", "no narration", platform names, music styles do nothing | **True** for narrated videos | Music is switched off only by the typed form field. Captions follow the form switch only. There is no "no narration" option at all. Platform words set the shape only for a kept recording. Music styles are never read. For a kept recording, "no music" in words does work: proof that the pattern exists and was not generalised. |
| S2a | "No whiteboard please" makes a whiteboard | **True** (run offline) | One reader knows the negation and says "no". Another, which decides first, has no negation and says "whiteboard asked". The pre-video note is produced by that second reader too. |
| S2b | "plain white background" gives a moving 3D loop and the paper theme | **True** (run offline) | "plain background" is understood as "still". "plain white background" is not, because the word "white" sits in between; then "white" is treated as a colour wish, and any colour wish means a 3D loop. Colour and motion are one field. |
| S3 | A pasted script is always rewritten; a "verbatim" document is cut | **True** | A pasted script is handed to the writer as the topic. Verbatim exists only for an attached document and is one sentence of instruction to the writer; afterwards the length step still removes sentences and scenes, and any scene over 70 words is cut. |
| S4 | Only the first 600 characters decide the kind of video and the language | **True** for the kind of video and the look; **partly** for language | Five places cut the request at 600 characters: the kind-of-video call, three look classifiers and the research queries. The language rule that looks for "in Spanish" reads the whole text; only the model's own guess is limited to 600. |
| S5 | No voice or music choice; "slow/fast" barely matters; music never sees the request | **True** | The app is told "voice: chosen for you". The voice comes from what the writer inferred, then the variant of the language, then the phone region. A pace word is the weakest factor in choosing a voice and never changes the speaking speed. The music call receives title, mood, length, chapters and the first line, never the request. |
| S6 | Silent swaps: a failed chart, map or equation becomes a text card; calm videos have one transition; no signal | **True** | A scene that fails its check after two repair rounds becomes a title card. So does a scene over an element budget or the photo budget. The reasons are written to the server log only. Calm videos use one 0.4 second crossfade. A partial guard exists behind a knob (a picture scene never becomes a bare card), on QA only. |
| S7 | Fact check is partial; an unrepairable script fails the video | **True** | At most 14 scenes are checked, and none when the creator attached photos or videos. A script with a hard problem after two rounds fails the plan step; one automatic fresh attempt follows, then the video is failed and refunded. |
| S8 | No web address input, no brand look, no reuse in another shape or language | **True** | No code and no tracker rows. Nearest things: own-logo watermark (R105), dubbing for recordings (off), the editor. |

---

## 2. Why: five whys per cluster

File and line references for every step are in the appendix (A1 to A6).

### Cluster A. Wishes that do nothing or backfire (S1, S2, S5)

1. **Why does "no music" do nothing?** Because the only thing that turns music off is the typed field `music = off`, set by the form.
2. **Why do the words not set that field?** Because the request check reads production wishes only when they are about the creator's own recording. Its instruction says the typed intent is empty "unless the request says how the person's own video recording is to be used".
3. **Why only then?** Because the typed intent was designed for one feature (recording-led edits, R314) and solved that feature's problem well. Each other wish got its own local reader when its feature was built: look words, whiteboard words, background words, language words, length words, verbatim words, pace words.
4. **Why is that a problem and not just untidy?** Because each reader serves one stage, has its own rules for "asked", "refused" and "merely mentioned", and nothing reconciles them. The whiteboard case shows it: two readers, opposite answers, and the order of the code decides.
5. **Why did nothing catch it?** Because there is no single place where "what the creator asked" exists as data. There is nothing to test against, nothing to show the creator, and nothing a later stage could be checked against. **Root: no single typed reading of the request with one owner.**

The same chain explains S5. The music call and the voice choice are separate stages that were never given the request, because there was no contract to hand them; handing them raw text would have added an eleventh reader.

### Cluster B. The script is not the creator's (S3)

1. **Why is a pasted script rewritten?** The whole request reaches the writer under the label "Topic".
2. **Why "Topic"?** The flow has one content mode: "write a video about this". "Speak this text" is not a mode; it is a sentence of advice attached to a document.
3. **Why is even that advice not kept?** The steps after the writer (fit to length, 70 words per scene, fact rewrite) do not know the text is the creator's. They treat every script as ours to edit.
4. **Why do they not know?** The mode lives in a prompt sentence, not in the plan. Nothing typed says "these words are fixed".
5. **Why was it built as advice?** Because the length is sold first (credits per started minute) and the script must fit it. Verbatim reverses that: the text decides the length. The R404 design says so ("the video length follows the text") but that part was not built. **Root: content ownership (ours to write, or the creator's to keep) is not a typed property of the video, so no stage can respect it.**

### Cluster C. Only the start of the request counts (S4)

1. **Why 600 characters?** The small classifier calls were written when requests were at most a few hundred characters.
2. **Why was the cut kept when the limit rose to 10,000?** Each call belongs to a different stage; nobody owns "how the request is read".
3. **Why are there four such calls?** Each stage that needed a judgement about the request added its own call (kind of video, whiteboard fit, cartoon fit, auto look). Our own AI audit already noted "three classifiers on the same 600 characters" and suggested folding them.
4. **Why does the cut hurt most at the end?** Creators put the instruction last ("...make it a funny top 5"). The cut keeps the background and drops the instruction.
5. **Why does the writer not fix it?** The writer does see everything, but the kind of video, the look and the craft guide were already chosen from the first 600 characters. **Root: again no single reading; the request is re-read in pieces by stages with different views of it.**

### Cluster D. Silent swaps and all-or-nothing failure (S6, S7)

1. **Why does a chart become a text card?** After two repair rounds the scene still fails its check, and the fallback for every scene type is the same title card.
2. **Why the same card for everything?** The checks answer "valid or not". They do not know what the scene was for, so they cannot choose a nearer substitute (the key number as a stat card, a picture with the figure, a simpler map).
3. **Why does the creator not hear about it?** The swap is written as a sentence into a warnings list that goes to the server log. It is free text, so nothing can count it, translate it or show it.
4. **Why does a script problem fail the video while a scene problem is hidden?** Each stage chose its own ending. The script stage raises an error (refund); the scene stage hides the problem (card). There is no shared rule for "how far may we degrade, and what do we say".
5. **Why is there no shared rule?** There is no definition of "delivered as asked" to measure against. Without the brief, a degrade cannot be described as "you asked for a chart, you got the number on a card". **Root: validators check form, not intent; degradation is unplanned and unrecorded.**

The fact check belongs here too. It is capped at 14 scenes and skipped with own media as a cost and safety-of-rewrite measure, which is reasonable, but the video does not say which claims were checked. The gap is the missing record, more than the cap.

### Cluster E. Missing inputs and outputs (S8)

1. **Why no web address, brand look or reuse?** They were never built.
2. **Why would each be expensive to add today?** Each would need its own reader, its own precedence against the form, its own note to the creator and its own price, as documents (R404) and templates (R387) each did.
3. **Why did those two each need their own?** There is no general contract for "a source of content" or "a standing preference".
4. **Why does reuse need a new render path?** The finished plan does not record which choices were the creator's and which were ours, so "same video, vertical, in French" cannot tell what must be kept.
5. **Root:** the same missing contract. With it, a web address is one more content source, a brand look is one more layer of defaults, and reuse is "same brief, two fields changed".

---

## 3. The root design flaws, as missing properties

| # | Missing property | Today |
|---|---|---|
| P1 | **One reading.** The request is understood once, as a whole, into one typed object. | About ten readers, five of them cut at 600 characters. |
| P2 | **Refusals are values.** "No X" is stored as a refusal of X, distinct from "X not mentioned" and from "a video about X". | Negation exists in some keyword lists and not in others. |
| P3 | **One precedence rule.** Form choice > explicit words > inferred > default, applied in one place. | Applied per feature (templates, edit fields, look), absent elsewhere. |
| P4 | **Every stage is a reader of the brief.** Music, voice, captions, background, look, length, language and the writer take their instructions from it. | Each stage reads the raw words or nothing. |
| P5 | **Content ownership is typed.** A script is either ours to write or the creator's to keep, and every later step knows. | One prompt sentence, then ordinary cutting. |
| P6 | **Checks know the intent.** A validator can say "the brief asked for a chart here". | Checks know only form and length. |
| P7 | **Degrading is planned.** Each kind of scene and each stage has an ordered list of fallbacks, ending in "fail and refund" only when nothing honest is left. | Card or failure. |
| P8 | **Asked versus delivered is recorded and shown.** | Free-text warnings in a log; pre-video notes computed by a second implementation that can contradict the video. |

What already exists and is kept (this design builds on it, it does not replace it):

- The typed edit intent for recordings, its cleaning by code, its 30-minute memo between review and Create, and its "what was done differently" line.
- The form-beats-words overlay (R364) and the hard/soft rule of templates (R387).
- The look object returned by the request check (`asked`, `adapted`, `note`).
- The repair rounds with validator feedback (two per stage) and the answer checkpoint that makes a resume free.
- Typed switches that already work end to end: `music`, `captions`, `language`, `own_media_only`.
- The request-review design R396 (questions only on a real contradiction; low severity becomes "one quiet line"), which the brief makes buildable.
- Owner rules: cartoon only when selected in the form (R323); no new prompt rules for behaviour; refuse only for safety and language (R314); no question unless it changes the video (R338); nobody has to reply to the credit card (R340).

---

## 4. Target design

### 4.1 The flow in one picture

```
 Creator: words + form + attachments
        |
        v
 REQUEST CHECK (app taps Create)                      one endpoint, two small calls side by side
   safety check ............. unchanged prompt, unchanged verdict
   request reading .......... NEW, structured answer -> raw brief (with a quote per field)
        |
        v
 RESOLVE (code, no model)   form choice > explicit words > template > inferred > default
        |                   availability on this stage, owner rules (R323 ...)
        v
 CREATIVE BRIEF  --------->  "we understood" lines back to the app (quiet, no reply needed)
        |                    kept 30 minutes for Create; stored on the video
        v
 PLAN STEP reads the brief only
   kind of video, look, whiteboard yes/no .... from the brief (4 small calls removed)
   writer ..................................... brief block + whole request
   script mode ................................ ours | creator's text (fixed)
   checks + repair (2 rounds, as today) ....... form problems AND brief problems
   degrade ladder ............................. planned fallbacks, each one recorded
   music / voice / background / captions ...... typed values from the brief, enforced by code
        |
        v
 DELIVERY RECORD (asked, delivered, why)  ---> stored on the video ---> shown in the app
```

### 4.2 The Creative Brief contract

One object. Every field has the same small shape:

```
{ "value": <typed value>,           what is wanted (an enum, a number, true/false, a short list)
  "stance": "want" | "refuse",      a refusal is a value: "no music" is {value: "music", stance: "refuse"}
  "source": "form" | "words" | "template" | "inferred" | "default",
  "evidence": "<exact words from the request>" | null,      required when source is "words"
  "confidence": "high" | "low" }
```

Fields (first version; every one maps to something the engine can already do or can honestly say it cannot do yet):

| Group | Field | Values | Enforced by |
|---|---|---|---|
| Content | `subject` | at most 200 characters, composed for the small steps | replaces every 600-character cut |
| | `kind` | one or two craft guides | today's kind-of-video call |
| | `script_mode` | ours / creator_text / creator_text_trimmed | section 4.6 |
| | `structure` | free / list of N / comparison / steps / story | writer, then checked |
| | `tone`, `audience`, `focus` | as today's brief | writer |
| Sound | `music` | want or refuse; optional mood, energy | the Music = Off path; the music call gets mood and energy |
| | `narration` | narrator / none / own voice | none = music and pictures only (new typed option) |
| | `voice` | gender, accent, pace, named voice | voice casting; pace becomes a real speed step (owner decision) |
| | `sound_effects` | want or refuse | existing effects policy |
| Picture | `look` | real / whiteboard / cartoon, want or refuse | look decision; R323 stays: cartoon in words is recorded as "asked, not available by words" |
| | `board_scenes` | want or refuse | board offer |
| | `background_motion` | still / moving / 3d | background choice |
| | `background_colour` | light / dark / warm / cool / brand | theme. Separate from motion, which fixes S2b by construction |
| | `captions` | on / off, optional language | the captions switch |
| | `elements` | wanted: chart, map, timeline, equation ...; refused likewise | writer menu, then checked |
| | `pictures` | stock or own only, photos per minute | existing typed fields |
| Shape | `platform`, `aspect` | as the form | frame |
| | `length_s` | seconds, or "follows the text" | length |
| | `language` | the nine languages | the R394 rule, unchanged in order |
| Sources | `sources[]` | request text, document, later: web address | section 4.9 |
| Other | `unmapped[]` | wishes that fit no field, each with its quote | shown as "not possible yet"; they become the backlog |

Rules of the contract:

1. **Precedence** is applied by code in one function: a form control the creator touched > explicit words > a template's soft setting > something inferred > the default. A field touched in the form can never be changed by the words. When the two contradict, that is exactly the R396 case: a quiet line, or one question when it changes the video materially.
2. **Evidence must be real.** For `source: words` the quote must be found in the request text (after whitespace clean-up). If it is not, code drops the field. The model cannot invent a wish.
3. **Low confidence never enforces a refusal.** A low-confidence reading is shown as "we were not sure" and treated as inferred. A wrong "no narration" is worse than a missed one.
4. **Unknown keys and values are dropped** by code, as the edit intent does today. Unlike today, a wish that fits no field is kept in `unmapped`. Dropping wishes silently is what the agentic design (R343) criticised.
5. **Stage availability and owner rules** are applied in the resolver, not in prompts. Whiteboard switched off on this stage, cartoon in words, a language we lack: the brief records the wish and the status "not available", with a reason key.
6. **The brief is data, never instructions.** It is built from untrusted text, so the fencing rules of the request check apply unchanged.

### 4.3 Where it is produced

The literal "merge it into the existing check call" is **not** recommended, for a reason already decided: the check's instruction for the edit intent is at its size limit (2,249 of 2,250 characters, enforced by a test), and R396 concluded that adding to it "would risk the request check's accuracy". The check is the safety gate; we should not dilute it.

Recommended: a second small call, **the request reading**, made by the same endpoint at the same moment (side by side, so the creator waits no longer). It uses a structured answer (the planner already uses these), so its format cannot be malformed.

- Model: the small model, same role as the check. It reads the **whole** request (up to 10,000 characters is about 2,500 tokens).
- It is kept for 30 minutes under the same key as today's edit memo, so Create does not pay again. If the memo is missing (old app, expired), Create's own gate makes the same call.
- If the call fails: the brief is built from the form plus today's keyword readers, marked `source: inferred, confidence: low`. A failed reading never stops a video. The keyword readers survive only as this fallback and as a cross-check in tests.
- Cost neutrality: the reading replaces the planner's first small call (language, kind, visual topic) and the three look classifiers. That is four calls out, one in.
- Later slice: the recording "edit" reading and the "look" reading move from the safety prompt into the reading call. The safety prompt gets shorter, and the brief becomes the only intent object.

### 4.4 How each stage consumes it

| Stage | Today reads | Will read |
|---|---|---|
| Kind of video, visual topic | first 600 characters | `kind`, `subject` (no call) |
| Look and whiteboard decision | keyword lists + classifier on 600 characters | `look`, `board_scenes` with stance |
| Writer | whole request as "Topic" + audience/tone | the same, plus a short typed block: structure, elements wanted or refused, script mode, tone. Data, not new rules |
| Length | the form; words only under Auto | `length_s`; a contradiction with the form is a quiet line |
| Language | the R394 rule | the same rule; the brief carries its result and reason |
| Music | title, mood, chapters | plus `music.mood`, `music.energy`; a refusal means no call at all |
| Voice | the writer's guess, variant, region | `voice` first, then variant, then region. The creator's words beat the writer's guess |
| Background | keyword wish, then a small call | `background_motion` and `background_colour`; the small call only when both are empty |
| Captions | form switch | `captions` |
| Pre-video note | a second implementation of the look rules | composed from the resolved brief. One source, so the note cannot contradict the video |

Enforcement is deterministic: once resolved, the brief is turned into the same typed options the form produces today (`music: off`, `captions: false`, `style: whiteboard` ...). The engine paths behind those options are already tested. No stage asks a model whether to honour a brief field.

### 4.5 Repair loop and degrade ladder

**Repair (bounded, no new budget).** The two existing rounds per stage stay. The list of problems sent back to the writer gains brief problems, produced by code:

- "the brief asks for a top-5 list; the sheet has 3 items"
- "the brief refuses charts; scene 4 is a chart"
- "the brief wants a map of the route; no scene shows one"
- "creator's text: scene 6 changes the sentence ..."

No extra round, no retry loop (owner rule). A proposed guardrail from the cost audit is adopted: one repair budget per video, so a long video cannot multiply rounds per section.

**Degrade ladder.** When repair is used up, code walks an ordered list and records the rung it lands on. A rung is taken only if it still tells the truth of the scene.

| Asked | Rung 1 | Rung 2 | Rung 3 | Last |
|---|---|---|---|---|
| Chart | repaired chart | simpler chart (fewer points, bar for line) | the key number as a stat card, with its label | picture with the figure in the caption, then text card |
| Map | route map | single-place map or locator inset | photograph of the place with its name | text card |
| Equation | equation element | formula typeset on a card (the formula text rules exist) | spoken only, formula in captions | text card |
| Diagram / timeline | repaired | fewer nodes or events | numbered list | text card |
| Script, ours | repaired in two rounds | deterministic trim or extend (exists) | accept the best valid sheet if only length is off by a stated margin, and say so | fail and refund only when no valid sheet exists |
| Script, creator's text | split differently at sentence ends | length follows the text (re-priced before Create) | offer "shorten for me" (becomes trimmed mode) | never rewritten silently |
| Fact claim | supported by notes | well known | stated generally (rewrite exists) | kept, and listed as "not checked" |

Every rung below the first writes a line into the delivery record. Rung "fail" stays for safety, for "nothing valid at all" and for the cost cap, as today.

Fact check coverage: instead of "the 14 scenes with most candidates, none with own media", check all scenes with candidates in batches of 14, and with own media check only claims about the outside world (never the creator's own story). What was not checked is recorded. This costs one extra small call per 14 scenes (owner decision, section 7).

### 4.6 Script mode (the creator's own text)

`script_mode` is typed and stored in the plan, so every step knows:

- **ours**: today's behaviour.
- **creator_text**: the words are fixed. The model only marks where scenes break (at sentence ends) and chooses pictures. Code verifies that the spoken text equals the creator's text, sentence for sentence. The length step, the 70-word cut and the fact rewrite do not touch it; a fact concern becomes a note, never a rewrite. Length follows the text (words at the measured speaking rate), which is the R404 design. The price is the price of that length, shown before Create and bound into the price token. If it exceeds the plan's longest video or the balance, the creator is offered trimmed mode.
- **creator_text_trimmed**: whole sentences may be removed to fit a chosen length, none rewritten, and the record says how many.

How the mode is chosen: the form (the Script / Notes switch that exists for long pastes and documents) > words ("use my script", "word for word") > inferred (the text looks like a script: first person, spoken sentences, no request verbs; low confidence, so it becomes one question under the R396 rules, not a guess). Default: ours. This applies to text pasted in the prompt as well as attached documents.

Cost effect: creator_text removes the most expensive writer call (about USD 0.06 of the USD 0.157 planner average) and replaces it with a small segmentation call.

### 4.7 Long input

- The reading call reads the whole request. No head and tail trick is needed at 10,000 characters; it costs a fraction of a cent.
- For an attached document (up to 36,000 characters go to the writer) the reading call gets the request in full, plus the document's first part, last part and an evenly spaced sample. The sampling function already exists for the safety check. This is enough to decide kind, mode and language. No summarisation call.
- Downstream small steps never see raw text again; they get `subject` and typed fields. That removes every 600-character cut by construction. A test forbids new ones.
- The writer keeps receiving the whole text, as today.

### 4.8 The delivery record and how it reaches the app

One list per video, written by code as the brief is consumed and as rungs are taken:

```
{ "field": "music", "asked": "none", "source": "words", "evidence": "no music please",
  "delivered": "none", "status": "applied" }
{ "field": "elements.chart", "asked": "chart of prices 2020-2025", "source": "inferred",
  "delivered": "stat card", "status": "adapted", "reason": "chart_data_incomplete", "scene": 4 }
{ "field": "look", "asked": "cartoon", "source": "words", "delivered": "real",
  "status": "not_available", "reason": "cartoon_select_in_form" }
```

Status is one of: applied, adapted, not_available, not_checked, ignored (with a reason). Reasons are keys with English and Spanish texts, like today's notes. The free-text warnings list becomes typed codes feeding this record.

Where the creator sees it:

1. **Before Create**: the request-check answer gains `understood[]`, a few short lines ("No music. Vertical for TikTok. Your text, word for word. Cartoon: choose the Cartoon style to get it."). It goes in the quiet-note slot R396 already designed. Nobody has to reply; it does not delay the credit card (R340). Only non-default fields are shown, at most four lines.
2. **On the finished video**: `delivery` in the video's data, shown as "What we did with your request", collapsed by default, opened automatically when something was adapted or not available.
3. **For us**: the same record is the measure of quality (share of wishes applied, most common adaptations, most common unmapped wishes). It needs no model to compute.

Refund rule (owner decision): today a line that was paid and not delivered is returned (extra scenes, cut-out, dub). The record makes the same rule possible for any priced field.

### 4.9 How brand look and web address fit later

- **Brand look** is a saved partial brief: fonts, colours, logo, intro and outro as default values with `source: brand`. It sits in the precedence order between "template" and "inferred" (the form and explicit words still win). No new reader, no new notes; the delivery record shows "from your brand look".
- **Web address** is one more entry in `sources[]`, treated exactly as a reference document: fetched by the existing safe fetcher, fenced as data, sampled for the reading call, priced like document pages. The creator's words say what to do with it.
- **Reuse in another shape or language** is "the stored brief with one or two fields changed, the script kept". Because the brief and the delivery record say which choices were the creator's, code knows what must stay (their text, their refusals) and what can be re-made (layout, voice).

---

## 5. Cost and tests, element by element

Reference numbers from our docs: request check about USD 0.0002 to 0.0012 per call; planner USD 0.157 per video on average; whole AI cost about USD 0.30 per video; one credit covers about USD 0.15 of real cost (R358). All "added cost" figures are estimates until the one paid check in 5.2 measures them.

| Element | Added model cost per video | In credits | Test without a model |
|---|---|---|---|
| Request reading call | + USD 0.0005 typical, up to 0.003 for a 10,000-character request | 0.003 to 0.02 credit | recorded answers replayed; schema test; evidence-must-be-a-substring test |
| Folding four small calls into it | minus USD 0.001 to 0.004 | saves about the same | the existing planner replays with a brief fixture in place of the calls |
| Resolver, precedence, availability | 0 | 0 | table tests: every field x every source pair; R323 and stage switches |
| Stage consumption and enforcement | 0 | 0 | for each field, a fixture brief gives the same plan as the typed form option gives today |
| Brief problems in repair | 0 new calls (same two rounds; repair is used by about 31 % of videos today, may rise a little) | P90 to be measured; a per-video repair budget caps it | saved beat sheets + fixture briefs give the expected problem list |
| Degrade ladder | 0 | 0 | invalid chart, map, equation fixtures land on the expected rung and write the expected record line |
| Delivery record, "understood" lines | 0 | 0 | record-completeness test: every non-default brief field has exactly one line in the record of a replayed plan; text keys exist in both languages |
| Script mode | minus about USD 0.05 (no writer call) plus speech for the text's real length, which the per-minute credits already cover | priced by resulting length, shown before Create | spoken text equals the creator's text for fixture scripts; length and price arithmetic |
| Fact check on all scenes | + about USD 0.001 per extra 14 scenes | under 0.01 credit per batch | candidate finder and batching are code; recorded verdicts replayed |
| Voice pace as real speed, music mood | 0 (same calls) | 0 | casting tests; rate-step table |
| Web address (later) | fetch and read, like a document | same rule as documents: 1 credit per started 10 pages after the free ones | fetcher fixtures |
| Brand look (later) | 0 | owner decision (plan feature or free) | resolver tests |

Under R358 a new paid path needs a price, a test of the price and a margin-report line. Proposal: the reading call is part of every video's base cost (it is under 2 % of one credit even at P90), reported as its own line `c_brief` in `backend/scripts/margin_report.py`, with a test that fails if its recorded P90 passes USD 0.005. No credit price changes except script mode, where the length (and so the credits) follows the text.

### 5.1 The negation corpus (deterministic)

A file of about 150 short requests in English and Spanish, each with the expected brief fields. For every field, four kinds of sentence: asked ("with calm music"), refused ("no music", "sin música", "without any background music"), mentioned as the topic ("a video about film music"), and absent. Plus the two proven failures and the end-of-request instruction ("...make it a funny top 5"). It is used three ways, the first two free:

1. against the keyword fallback, to know exactly what the fallback gets wrong;
2. against recorded model answers, in every test run;
3. once against the live small model when spend is allowed (below).

### 5.2 Minimal paid checks (only after "no live spend" is lifted)

| Check | What | Expected cost |
|---|---|---|
| Reading eval | the 150-request corpus through the small model once; answers are saved and become the recorded fixtures | about USD 0.08 to 0.15 |
| Video 1 | 30 seconds: "...no music, no captions, plain white background, not a whiteboard, for TikTok" | about USD 0.11 to 0.20 |
| Video 2 | 45 seconds from a pasted script, "use my text word for word" | about USD 0.15 to 0.25 |

Total under USD 0.60, inside the USD 1.00 per-agent cap, two real videos, no batches, no repeats. Everything else runs on saved plans and recorded answers.

---

## 6. Alternatives considered

| Alternative | Why not (or not now) |
|---|---|
| **Fix each keyword list** (add "no whiteboard" here, "plain white" there) | This is the patch route the owner ruled out. It keeps ten readers and guarantees the next contradiction. The lists survive only as the fallback when the model call fails. |
| **Put the brief into the existing safety check call** | The check's prompt is at its size limit by test, and R396 already decided not to grow it because safety accuracy is at stake. A side-by-side call costs the same wait and about USD 0.0005. |
| **Give every stage the raw request** | Eleven model readers in place of ten keyword readers: more cost, contradictions remain, nothing to show the creator, and untrusted text reaches more prompts. |
| **A free planning agent with tools (R343)** | Designed and partly built, with seven owner decisions still open. It costs more per video (its own cap is up to USD 0.40 of planning), and it is harder to test offline. Two earlier reviews concluded "a fixed workflow of small steps, not a free agent. Keep it." It is not rejected here: an agent also needs a statement of what the creator asked and a record of what was delivered. The brief and the delivery record are the right input and output for it if it is adopted later. One point of R343 is taken over: wishes must not be dropped silently (`unmapped`). |
| **Ask the creator to confirm every reading** | Against R338 and R340 (no reply needed). The brief is shown quietly; a question is asked only under the R396 conditions. |
| **More form controls in place of reading words** | Controls are right for common choices and still win over words. But creators write wishes whatever the form offers, and the form cannot hold every wish. Also a rule we already have: "a control that cannot change the video is not on the sheet". |
| **Summarise long requests before classifying** | An extra call that can lose the instruction at the end, which is the very failure of S4. The small model reads 10,000 characters for a fraction of a cent. |
| **Fail and refund on every unmet wish** | Honest but hostile; against "a failed video never leaves the person at a dead end". Degrade with a record is better; refund only what was priced and not delivered. |

---

## 7. Implementation sequence

Each slice ships on its own, behind a knob, with tests that need no model. "Owner" marks a slice that waits for a decision in section 8.

| # | Slice | What changes for the creator | Needs a model? | Depends on |
|---|---|---|---|---|
| 1 | **Delivery record from what already happens.** Typed codes in place of free-text warnings; the record stored on the video and returned by the API. | Nothing yet (data only), then visible with slice 5. | No | none |
| 2 | **The brief contract and the resolver**, filled from the form, the existing typed readings (look, edit) and today's keyword readers. All stages switch to reading the brief. | Contradictions between readers disappear (the whiteboard case). Colour and motion of the background are separated. Words that already have a typed switch start working where the keyword fallback catches them. | No | none |
| 3 | **The request reading call** at the check, kept for Create, with evidence and the corpus. Keyword readers become fallback only. | "no music", "no captions", platform words, structure ("top 5"), the end of long requests are understood. | Yes: the reading eval, about USD 0.10 | 2 |
| 4 | **Fold the four small planner calls** into the brief; remove the 600-character cuts; test forbids new ones. | The kind of video follows the whole request. Slightly faster planning. | Recorded answers only | 3 |
| 5 | **"Understood" lines and "what we did" in the apps.** | The creator sees what was read and what was delivered. | No | 1, 2. Owner (Q1) |
| 6 | **Brief problems in repair; the degrade ladder** for charts, maps, equations, diagrams; best-valid script in place of failure. | Fewer text cards, fewer failed videos, every swap visible. | Recorded answers; paid video 1 | 2. Owner (Q2) |
| 7 | **Script mode** for pasted text and documents; length follows the text; price shown before Create. | "Use my text" works and stays intact. | Paid video 2 | 2. Owner (Q3) |
| 8 | **Voice and music through the brief**: gender, accent, real pace; music mood and energy from the request; "no narration" as a typed option. | Voice and music wishes work in words; a picker can be added on the same fields. | Recorded answers | 3. Owner (Q4, Q5) |
| 9 | **Fact check on all scenes**, own-media rule, "not checked" in the record. | Clearer trust. | Recorded verdicts | 1. Owner (Q6) |
| later | Move the recording "edit" and "look" readings out of the safety prompt into the reading call; brand look; web address; reuse in another shape or language. | | | 3. Owner (Q7) |

Slices 1 and 2 are pure code and can start while live spend is paused.

---

## 8. Open owner questions

1. **Showing the brief.** Are quiet "we understood" lines before Create (up to four, no reply needed) and a "what we did with your request" section on the video acceptable in the apps?
2. **Degrade or fail.** When a script is valid but off the asked length by a stated margin after repair, do we deliver it with a note (proposed, up to 10 %) or keep failing and refunding?
3. **Script mode.** Is "length follows the text, price shown before Create" approved (the R404 design)? And when a text looks like a script but the creator did not say so: one question, or default to rewriting as today?
4. **Pace.** May a pace wish change the real speaking speed (two steps, slower and faster)? Today speed is fixed and the rate knob is off.
5. **No narration.** Do we want a music-and-pictures-only video as a product option? How is it priced (it has no speech cost but the same render)?
6. **Fact check.** Check every scene (about USD 0.001 more per 14 scenes) and list unchecked claims to the creator, or keep the cap and only disclose it?
7. **Refunds.** Should any priced item that was asked and not delivered be returned automatically, as extra scenes, cut-out and dub are today?
8. **The agentic design (R343).** Its seven decisions are still open. This design does not need them, but if the agent is adopted the brief becomes its input. Is R343 parked or still a candidate?
9. **Cartoon in words (R323).** Stays as decided here (recorded as asked, answered with "choose the Cartoon style"). Confirm.

---

## Appendix: file references

Paths are under `backend/lambdas/`. Line numbers are from the working tree of 3 Dec 2026 and can shift by a few lines; function names are given so they can be found again. Other work was changing `common/intake.py` and `sf_launcher.py` on the same day.

### A1. The request check and what exists already

- `video_brief.py`: `handler` (185-270) calls `intake.check` once (249); keeps the edit reading for 30 minutes (255-259); builds the look note with `looks.resolve` (35-48). Comment at 250: the system prompt "is at its size guard".
- `common/intake.py`: one small-model call (`check`, 505-545); what it returns (`_RETURN`, 209-213): `block`, `unsupported`, `look {wish, serious}`, `edit`, `questions`. `_EDIT_READ` (226): "edit is null unless the request says how the person's own video recording is to be used", and it includes `"music": music asked for (true) or refused (false)`. `clean_options` (68-92) passes the form values. `BRIEF_KEYS` (30): audience, tone, focus, notes only.
- Size limit: `backend/tests/test_recording_create_r314.py:34` (`len(intake._EDIT_READ) < 2250`).
- `common/edit_intent.py`: the typed edit intent, `clean` (85), `resolve` (138), note keys (48-69). `common/edit_memo.py`: the 30-minute memo. `common/edit_note.py`: `compose(done, missing)`.
- `sf_launcher.py`: Create runs its own gate, a second check call with scope `safety_look` (about 827); `settle_edit_route` (386) overlays the form choice on the reading and applies typed Music = Off to a recording (403); `look_note` (835) calls `looks.resolve`.
- `common/music_choice.py`: `music` is `auto | off` only (8, 16-23); `capabilities` says voice is `chosen_for_you` with no options (35).
- `common/templates.py`: decided-settings block and hard/soft notes (about 520).

### A2. Cluster A (wishes ignored or reversed)

- Music off only by the typed field: `engine/handlers/plan_handler.py:559` (`music_off = event.get("music") == "off"`), kept on the plan at 681-683.
- Captions only by the form: `engine/handlers/plan_handler.py:700`.
- Platform words only for recordings: `common/intake.py:226` (`orientation`), `common/edit_split.py:5`.
- Look words, no negation for whiteboard: `common/looks.py:66-68` (`_WHITEBOARD_RE`), `wishes` (88-100). Negation exists only for cartoons (`_REAL_RE`, 63-65).
- The reader that knows "no whiteboard": `engine/whiteboard_policy.py:25` (`_NOT_RE`), `wish` (44-54).
- The reader that decides first: `engine/art_direction.py` `asked` (119-152): `"whiteboard" in looks.wishes(prompt)` gives look whiteboard "by words"; `decide` (320 onward) returns the whiteboard direction.
- Offline run, 3 Dec 2026, switches on: "Explain photosynthesis. No whiteboard please." gives `looks.wishes = ['whiteboard']`, `looks.resolve.style = 'whiteboard'`, `whiteboard_policy.wish = 'no'`, `art_direction.asked = {'look': 'whiteboard', 'by': 'words'}`.
- Background: `engine/background_wish.py`: `_NONE_RE` (14-17) needs "plain" directly before "background"; `_COLOUR_BG_RE` (24); `WISH_WORDS["light"]` contains "white" (32); line 53: any colour means `kind: "loop"`; `wish_theme` (56-59): light means the paper theme. Applied in `engine/v3/director.py:369-372`. Offline run: "Explain inflation on a plain white background" gives `{'kind': 'loop', 'look': 'light'}`, theme `paper`; "explain taxes, plain background" gives `{'kind': 'none'}`.
- Voice: `engine/voices.py`: `default_voice` by region (70-78); pace words (173-174) and their weight `W_PACE = 0.5` (175), used only to score a voice (269-270); `cast_voices` (369) takes the writer's `voices` object.
- Music call inputs: `engine/v3/small.py` `music_choice` (256-272): title, mood, minutes, chapters, pauses, a hint from the kind of video, the opening line. No request.
- Length words only under Auto: `common/auto_length.py` (`asked_seconds`, 100; `recommend`, 199); `sf_launcher.py:135` and about 994.
- Language rule (whole text, kept): `engine/narration_language.py` (order at 3-8).

### A3. Cluster B (script)

- The request as "Topic": `engine/v3/prompts/assemble.py` `beat_sheet_prompt`, piece `("request", f"Topic: {topic}")`.
- Verbatim is one sentence: `common/documents.py:141` (`_LINES["verbatim"]`), `planner_text` (146-153); words that ask for it (`_VERBATIM`, 24-25) are read only when a document is attached (`resolve`, 71). Attached in `engine/handlers/plan_handler.py` `attach_documents` (416-440).
- Cut afterwards: `engine/v3/director.py:394-399` (`length_mod.fit_script` removes sentences and scenes); `engine/plan.py:633-639` (over 70 words per scene); `engine/v3/small.py` `REWRITE_SYSTEM` (150) can rewrite sentences.
- Design that says length follows the text: `docs/REFERENCE_DOCUMENTS_R404.md` section 3; as built: `docs/PROMPT_PASTE_ATTACH_R407.md` section 4.

### A4. Cluster C (600 characters)

- `engine/v3/small.py:88` (kind of video, language guess, visual topic).
- `engine/art_direction.py:267` (auto look), `engine/whiteboard_policy.py:196` (whiteboard fit), `engine/vector_policy.py:85` (cartoon scenes), `engine/research.py:53` (research queries).
- Request limit: `common/prompt_limits.py` (server knob), `engine/handlers/plan_handler.py` (`prompt[:prompt_limits.MAX_ALLOWED]`).
- Earlier finding: `docs/AI_AUDIT_2026-12-01.md` section 7.3.

### A5. Cluster D (swaps, fact check, failure)

- Scene fails its check, becomes a title card: `engine/plan.py:656-660`, `_fallback_scene` (593-594). Element budget: `enforce_elements` (517-543, card at 537). Photo budget: `enforce_image_budget` (809-834, card at 832).
- Repair rounds exist: `engine/v3/stages.py` `MAX_ROUNDS = 2` (39), `write_beat_sheet` (985-1079), `structured_props` (1201-1236), `repair_message` (932).
- Failure: `V3Failure` (50), raised at 1077-1078 when a hard problem remains or over 40 % of scenes still fail. One automatic fresh attempt: `engine/handlers/plan_handler.py` `run_direct` (about 592-607).
- Warnings go to the log only: `engine/handlers/plan_handler.py:646`.
- Fact check: `engine/quality.py:20` (`MAX_BEATS_CHECKED = 14`); `engine/v3/small.py` `grounding_check_and_rewrite` (161-237, the cut to 14 at 196-197); skipped with own media: `engine/v3/director.py:347` (`if quality_fixes() and not own`).
- One transition: `engine/renderer.py:37` (`TRANSITION_S = 0.4`), `engine/dynamic_render.py:22`.
- Partial guard behind a knob: R424 `docs/MEDIA_INVARIANT_R424.md`; scene checks at `engine/v3/director.py:450-457`.

### A6. Cluster E and the docs consulted

- No code for a web address, a creator brand look or reuse in another shape or language. `docs/BRAND.md` is VideoMK's own brand.
- Docs read for prior decisions: `docs/VIDEO_CREATION_GUIDE.md` (section 5 and `docs/video_guide/`), `docs/CREATOR_MARKET_FIT_2026-12-03.md` (section 7), `docs/AGENTIC_VIDEO_ARCHITECTURE_R343.md`, `docs/REQUEST_REVIEW_R396.md`, `docs/ASK_WHEN_UNCLEAR.md`, `docs/INTAKE_AND_SAFETY.md`, `docs/CREATE_API.md`, `docs/MUSIC_FLAG_R363.md`, `docs/REFERENCE_DOCUMENTS_R404.md`, `docs/PROMPT_PASTE_ATTACH_R407.md`, `docs/EDIT_FIELDS_R364.md`, `docs/TEMPLATES_R387.md`, `docs/RECORDING_LED_EDIT_ANALYSIS_2026-12-01.md`, `docs/NO_HARD_STOPS_2026-11-30.md`, `docs/COST_CAP_AND_FALLBACK_2026-11-29.md`, `docs/AI_AUDIT_2026-12-01.md`, `docs/ENGINE_V3_REVIEW_2026-11-29.md`, `docs/COST_AND_PRICING_AUDIT_2026-12-01.md`, `docs/PRICING_MARGIN_R358.md`, `docs/CREDIT_CONFIRM_R340.md`, `docs/LANGUAGES.md`.
- Cost figures used: request check USD 0.0002 to 0.0012 (`docs/INTAKE_EVAL.md`, `docs/ENGINE_V3_REVIEW_2026-11-29.md` section 1b); planner USD 0.157 and whole AI USD 0.30 per video (`docs/AI_AUDIT_2026-12-01.md` sections 5.2, 13); repairs used by 31 % and 24 % of videos (`docs/COST_AND_PRICING_AUDIT_2026-12-01.md` section 2.4); one credit covers about USD 0.15 (`docs/PRICING_MARGIN_R358.md`, `common/plans.py` `cost_per_credit_usd`).
- Not done here: no tracker row was added (this task was limited to this one file); no evidence was recorded with `scripts/record_test_run.py` because no test or verification suite was run, only two offline calls of pure word-rule functions.

### A7. Status after the owner's decisions (3 Dec 2026)

The owner approved all nine questions of section 8:

1. "We understood" lines before Create and "what we did" on the video: yes, quiet, only when something is non-default or was adapted.
2. A valid script off the asked length after repair: delivered with a note within 10 %; beyond that one more repair, then fail and refund.
3. Script mode: the length follows the text and the price is shown before Create; text that looks like a script without saying so: one question.
4. A pace wish changes the real speaking speed in a narrow band (about plus or minus 15 %), behind a flag, only if length and captions are recomputed from measured audio.
5. "No narration" is a typed option at the same credit price at launch.
6. The fact check covers all scenes and lists unchecked claims.
7. Automatic refund only for items with their own explicit price that were asked and not delivered.
8. The agentic design (R343) is parked.
9. Cartoon in words (R323) stays.

Built on main, both behind knobs that are OFF by default on QA and production (no model, no spend):

- **Slice 1, delivery record** (knob `delivery_record_on`): `common/delivery.py`; typed notes in `engine/plan.py` and `engine/v3/director.py`; built and stored by `engine/handlers/plan_handler.py`; returned by `get_video.py`. Tests `tests/test_delivery_record.py`. API: `docs/CREATE_API.md` "Delivery record".
- **Slice 2, Creative Brief and resolver** (knob `creative_brief_on`): `common/creative_brief.py`; the older readers (`common/looks.wishes`, `engine/whiteboard_policy.wish`, `engine/background_wish.request_wish`) answer from its one reading; Auto (`engine/art_direction.py`), board scenes and the background (`engine/v3/director.py`), the first-video look (`common/first_video.py`), the look note of the review, the quote and Create (`video_brief.py`, `quote_api.py`, `sf_launcher.py`) follow it; the plan step resolves, applies and stores it. Tests `tests/test_creative_brief.py`; corpus `tests/fixtures/creative_brief/negation_corpus.json` (305 requests, nine languages).

Where slice 2 differs from the text above, and why:

- **Keyword readings are enforced when they are sure.** Section 4.3 marks the keyword fallback as "inferred, low confidence" once the model reading exists. In slice 2 there is no model, and the slice is meant to make "no music" and "no whiteboard" work, so an explicit keyword match is `source: words, confidence: high` with its quote; anything the rules doubt (a topic such as "a world without music") is `low` and changes nothing.
- **The form's default is not a form choice.** The apps send default values too, so a "touched" control cannot be told from an untouched one. Only a non-default form value (`music: off`, `captions: false`, a `style` or `look`, a `theme`, a forced `language`) beats the words.
- **A platform or shape in words is recorded, not applied** (`platform_in_form`). The shape is shown and priced before Create; words should change it only when the creator sees that before paying (slices 3 and 5).
- **"plain white background" is a still background in the light theme (`paper`).** The defect was the moving 3D loop; the light theme is the product's only white-ish background, so the colour wish keeps it.
- **Stages read the brief through views.** The stages that took the raw words still call their old reader functions; with the knob on those functions answer from the brief's one reading (and from the creator's own words when a document is attached). Passing the typed object through every signature is left for slice 4, when the small model calls are folded in.
- **Recording-led videos** keep their own typed edit intent and note (the pattern this design generalises); they get no brief and no delivery record yet.

What the keyword reader gets wrong is measured, not guessed: `KNOWN_MISSES` in `tests/test_creative_brief.py` (7 of 305; 6 are misses that leave today's behaviour, 1 is a harmless "wants captions"; none reverses a refusal). On the 20 held-out phrasings written after the reader was finished, 14 are read right and 6 are missed. These are the cases slice 3's model reading is for.

### A8. Slices 3 and 4 as built (3 and 4 Dec 2026)

Built on main behind ONE knob, `creative_brief_model_on` (OFF by default on QA and production; it needs `creative_brief_on`). Nothing is deployed and no knob was flipped.

**Slice 3, the request reading call** (`common/brief_reading.py`):

- One small structured call (the small model at medium effort, thinking off, a JSON schema, the fixed prompt cached; role `BRIEF_ROLE` in `common/model_roles.py`, override `BRIEF_READING_MODEL_ID`). It has its own prompt; the safety prompt is untouched (its size guard still passes). One attempt, a hard timeout (6 s at the review, 4 s at Create), no retry.
- Where: the review endpoint (`video_brief.py`) starts it on its own thread beside the safety check; Create (`sf_launcher.py`) first looks for the kept reading and makes the call beside its own gate only when none is kept. The quote never calls a model; it binds the kept reading (one table read).
- Kept 30 minutes in the usage table, keyed by a hash of the whole request (`briefread:<user>`); the row holds the typed reading (the quotes of the wishes, the one-line subject), not the request.
- It travels to the plan step in the request (`brief_reading`, never accepted from the body) and is checked against the request again there.
- Validation by code: known fields and values only; the evidence must be one piece of the request, else the wish is dropped; music, captions and sound effects take their value from the field (whatever the model wrote there is ignored); "no narration" is the wish for none; "no cartoons" asks for real pictures; a sure refusal of the whiteboard also refuses board scenes; low confidence never enforces.
- **The keyword rules are the fallback and a cross-check.** No reading (failed, slow, malformed, knob off): the keyword rules answer exactly as in slice 2. With a reading: a sure model reading becomes "not sure" when the keyword rules saw the same wish and judged it a topic, or are sure of the opposite stance. The paid eval showed why: the model read "Films without subtitles: how to learn a language" and "No music in space: ..." as refusals (4 rows of 305); the keyword rules know these are topics.
- The resolver and its precedence are slice 2's, unchanged. The resolved brief says which reader answered (`reader: model | keywords`).

**Slice 4, the small planner calls and the 600-character cuts:**

- The reading also returns `language`, `variant`, `kind` (craft guides), `visual`, `subject`, `whiteboard_fit` and `cartoon {fit, kind, scene}`, judged on the whole request. With a reading bound, the planner's first small call (`engine/v3/small.small_decisions`), the Auto look choice (`art_direction.choose_auto`), the whiteboard fit (`whiteboard_policy._classify`) and the cartoon-scene classifier (`vector_policy.classify`) are answered from it and make no call. The code around them is unchanged (the R394 language rule, the heuristic, the R225 "other" rule, the default guide).
- No reading (or a document attached, where the plan step's text is longer than the creator's words): the calls are made as before, and they see the request through `creative_brief.small_text(text, limit)`: the subject, the start AND the end, in no more characters than before.
- Every request cut found is gone: `small.py` (600 and 1,500), `art_direction.py`, `whiteboard_policy.py`, `vector_policy.py` (600 and 300), `research.py`, `skills.py`, `language.py` (400), `background.py` (400), `polyglot.py` (700), `curate.py` (300 and 500), `quality.py` and `researcher.py` (1,500), `whiteboard/retrieval.py` (300). Knob off: `small_text` returns the first characters, byte for byte.
- `tests/test_no_request_cuts.py` fails on a new `prompt[:N]`, `request[:N]` or `topic[:N]` anywhere under `lambdas/` (three listed exceptions that are not model inputs of the request).

**The paid reading eval** (`scripts/brief_reading_eval.py`; real small model, one call per request, sequential, no retry; answers saved in `tests/fixtures/creative_brief/reading_recorded.json` and replayed by `tests/test_brief_reading.py` in every run):

| | Keyword rules (slice 2) | Model reading + code (slice 3) |
|---|---|---|
| Corpus, 305 rows | 298 right, 7 missed | 302 right, 3 not |
| The 7 known keyword misses | 0 of 7 | 7 of 7 |
| Corpus held-out, 20 rows | 14 | 20 |
| Topic read as a sure refusal (reversals) | 0 | 0 (4 before the cross-check) |
| Long requests, instruction at the end of 5,000 characters, 3 rows | not read by the small steps | 3 of 3, and the kind of video follows it |
| Fresh batch written before the final run, 15 rows | not measured | 14 of 15 |

- The three corpus rows the model path gets wrong (`MODEL_MISSES`, strict in the test): es-152 "No estilo pizarra: ..." (the model read a wish; the keyword rules are sure of the refusal, so it is "not sure": today's Auto); es-165 "sin dibujos" (the model refuses the hand-drawn look where the corpus says "real pictures wanted": the same video); en-170 "a solid black background" (the colour is read, the stillness only with low confidence).
- The fresh-batch miss: "Bitte nicht im Whiteboard-Look." The model reads the refusal; the keyword rules read a wish (their own reversal, in German, live in slice 2), so the cross-check makes it "not sure". Open choice for the lead: let a refusal stand when the two sure readings disagree. Not done here because it would be tuned on one held-out row.
- No corpus expectation was changed. The first run of the eval (a free-text `value`) scored 238 of 305 against the contract, almost all of it value format ("none", "off", "epic" where the field name was expected), so the prompt and schema were revised once (typed `value`, `n` for a list) and the corpus was run a second time. The corpus's own held-out rows had been seen by then, which is why the fresh batch exists.
- Spend: USD 0.0857 in total for 631 calls (0.0402 first run, 0.0455 second run), from the API usage. No video, no render, no speech.

**Cost (`c_brief`, R358).** Measured on the 323 requests of the final run, at the small model's prices: P90 USD 0.00016 with the prompt read from the cache, 0.00055 with no cache, 0.00066 when the call writes the cache; the dearest request seen (5,000 characters, cold) USD 0.0009, under 1 % of one credit. The guard of section 5 (P90 at most USD 0.005) holds with a wide margin, so the call is base cost with no credit price. The video row carries `c_brief` (inside `cost_usd`, like `c_intake`); `scripts/margin_report.py` prints its line and says OVER when the P90 passes the guard; `tests/test_margin_report_r358.py` pins both. A reading made at a review that never becomes a video is not on any video row (the same as the safety check there).

**Where this differs from the text above, and why:**

- **One knob for slices 3 and 4.** The folded calls need the reading, and the cuts change only with it; a second knob would add states nobody tests.
- **The keyword fallback still enforces what it is sure of** (as slice 2 decided), instead of "inferred, low" for everything. A failed reading must not make "no music" stop working.
- **A document attached to the request is not sampled into the reading yet** (4.7). The reading reads the creator's own words; with a document the plan step's small calls run as before on the longer text (through `small_text`). It belongs with script mode (slice 7).
- **Requests over 12,000 characters** (not reachable through the form, whose limit is 10,000) are read as start, end and an even sample.
- **A narrator asked for and the creator's own voice are not brief fields**: the first is the default, the second is the recording route's typed edit intent.
- **A platform or shape in words is still recorded, not applied** (slice 2's decision; slice 5 shows it before Create).

**Switching on (lead, after a deploy of main):** `plans_admin.py config set creative_brief_on true`, then `plans_admin.py config set creative_brief_model_on true`, on QA first. Off again with `false`; no deploy. To verify on QA: (1) a review and a Create of "…I hate background music, leave it out. As for subtitles, leave them out too." gives a video with no music and no captions, `plan.creative_brief.reader == "model"`, and `c_brief` on the video row; (2) the log line `BRIEF_READING source=model|memo|fallback ms=… usd=…` at the review and at Create (Create should say `memo` after a review); (3) the plan step's ledger has no `s0` stage for a plain request; (4) a 5,000-character request ending in "make it a funny top 5" is planned as a list; (5) the review's latency is not higher than before (the two calls run side by side); (6) `margin_report.py` shows the `c_brief` line.

### A9. Slice 6 as built (4 Dec 2026): brief problems in repair, the degrade ladder, the best valid script, the refund hook

Built on main behind ONE knob, `degrade_ladder_on` (OFF by default on QA and production; the brief problems also need `creative_brief_on`, the creator sees the lines only with `delivery_record_on`). Nothing is deployed and no knob was flipped. Tracker R470. Owner decisions 2 and 7 of A7 apply, plus the rule "every swap is visible; never a silent text card in place of a chart, map, equation or diagram".

**1. Brief problems** (`engine/brief_problems.py`, called from `engine/v3/stages.sheet_problems`):

- The beat sheet's checks now also know what the creator asked. The problem list sent to the repair round carries lines such as `beat 8: brief: the brief asked for no chart ("No charts"); this beat is a `chart`: choose another scene type that shows the same thing`.
- Checked: the size of a list ("top 5": counted from the numbering the narration and the chapter titles carry), an element asked for and not shown (chart, map, equation, diagram, timeline; only when this video's menu has it and a beat's narration carries what it would show), an element refused and present, a hand-drawn board when the words refuse it.
- They ride inside the two existing rounds. No round is added for them. They are never hard: a wish the rounds did not meet never fails a video and is not counted in the "too many beats still failing" rule. At most 40 % of the beats are named in one round.
- After the rounds, code enforces what it can (`enforce_refusals`: a refused element still in the plan goes to the ladder's "another visual" rung) and the delivery record says what became of each wish (`record_entries`).
- Music, captions, the background and the look are typed switches enforced by code since slice 2; `plan_violations` only guards them (log line `BRIEF_VIOLATION`, expected never).
- The element wishes are read by keyword rules here (English and Spanish; corpus `tests/fixtures/degrade_ladder/wishes_corpus.json`, 34 rows: asked, refused, topic, absent). The model reading of slice 3 has no element field yet.

**2. The degrade ladder as data** (`engine/degrade.py`, `LADDERS`):

| Element | Rung 1 | Rung 2: simpler, same kind | Rung 3: another visual, same information | Rung 4: last |
|---|---|---|---|---|
| Chart (chart, pie, area, stacked, scatter, bar race) | the repair rounds | bar chart of the pairs that are numbers | the key number on a card with its label | text card |
| Map | the repair rounds | map of the one place named | photograph of the place with its name | text card |
| Equation | the repair rounds | the steps that typeset | the formula as readable text on a card | text card |
| Diagram (diagram, flowchart, steps, sequence, funnel, timeline) | the repair rounds | diagram or timeline of the parts named | list of the parts (numbered when they follow one another) | text card |
| Script | the repair rounds | deterministic trim or extend (exists) | best valid sheet within 10 % of the length, with a note | one more repair round, then fail and refund |
| Fact claim | supported | stated generally (`facts_rewritten`) | sentence removed by code (`fact_sentence_dropped`) | kept and listed (`facts.unverified`) |

- A rung only shows what the writer's own props or the narration hold: no number, name or formula is invented (tested for every row of the table test). Typesetting commands are never shown as text.
- Every rung below the first is a typed note with asked, delivered, rung and why, and one plain line in English and Spanish (`docs/CREATE_API.md`, "Delivery record codes of the degrade ladder").
- The props stage hands the writer's last refused answer to the plan validation (`Run.ladder_raw`), so rung 2 and 3 are made from it, not from nothing.
- No rung makes a model call.

**3. Best valid script** (`engine/v3/stages.length_ladder`, `degrade.script_verdict`):

- A patch that breaks the sheet's structure no longer fails the stage: the sheet as it stood before that patch is kept.
- When the only hard problem left is the total length: within 10 % it is delivered with the note `script_length_off`; beyond, ONE more repair round (stage `s1x`, a request of its own, nothing written to the prompt cache), the deterministic shed again when it is over, then delivered when the length is no longer a hard problem, else the stage fails with `v3_ladder` attached. The plan step then makes no fresh attempt (the automatic fresh attempt of R255 stays for every other failed stage), writes `plan_failed_code` on the row, and the video is refunded by the existing failure path.

**4. The silent fallbacks, and what replaced them** (knob on; knob off is byte for byte the old code):

| Where | Before | Now |
|---|---|---|
| `engine/plan._validate_plan` (sanitizer refuses a scene; also props that never came back from the props stage) | title card, note `scene_replaced` | the ladder for chart, map, equation and diagram families; other types as before |
| `engine/plan.enforce_elements` (a 4th map or equation) | title card, note `scene_over_element_budget` | photograph of the place / formula as text (`*_budget` codes); `code`, `annotated_image`, `kinetic_text` as before |
| `engine/v3/stages.write_beat_sheet`: "the patch broke the beat sheet" | `V3Failure`, then one fresh attempt | the sheet before the patch is kept |
| `engine/v3/stages.write_beat_sheet`: hard length problem after two rounds | `V3Failure`, then one fresh attempt of the whole stage, then a failed video | the 10 % rule above; no fresh attempt |
| `engine/scene_checks_r430` (timeline with one date) | dated card, only a count in the plan | the same card, with the note `timeline_as_dated_card` |
| `engine/v3/director` grounding: unverified sentence dropped | free-text warning counted as `facts_rewritten` | its own code `fact_sentence_dropped` |
| `v3_fallback` | does not exist any more: since R210 planner v3 is the only planner; `v3_fallback_reason` is only read from old rows | nothing to replace |

Found and left as they are, because they are not a chart, map, equation or diagram and already carry a typed code since slice 1: stock photographs over the budget (`scene_over_image_budget`), a photo that does not exist (`photo_missing`), look conversions (`look_converted`, `cartoon_dropped`, `board_to_normal`, `presenter_adjusted`), a board that became a normal scene, and the R424 media repair of the timeline step (retype to a map, merge with the neighbour, title over a backdrop), which runs after the plan step and has no record line yet.

**5. Refund hook** (`degrade.refunds_due`, `degrade.refund_hook`, called by the plan step):

- `PRICED` is the whole list of items with their own price: extra scenes (`edit_supplement`), cut-out (`edit_cutout`), dub (`edit_dub`). The hook calls the existing `common/edit_refund.supplement` / `cutout` / `dub` (once, claim, wallet, marker) for a record entry that names such an item (`item`), was not delivered, and was charged on this video's row; it writes `refund` on the entry.
- No element of the ladder has a price, so no swap is refunded; a record of swaps does not even read the row (tested for every swap code).
- Today nothing in a narrated video writes an entry with `item`: the three priced items belong to recording-led videos, which keep their own note and their own refund calls (unchanged). The hook is the one place a later priced item of a narrated video plugs into.

**Cost (R358).** The rungs are code: USD 0. Two model paths belong to the ladder, both ordinary beat-sheet repair calls: the extra round (`s1x`, at most one per unit) and a round that exists only for brief problems (`s1b`, inside the two rounds). The row carries their cost as `c_ladder` (inside `cost_usd`), `scripts/margin_report.py` prints the line and says OVER when the P90 of the videos that carry it passes USD 0.061 (two repair rounds at the measured mean of USD 0.0305 a call, 0.4 credit); `tests/test_margin_report_r358.py` pins it. No credit price: they are repair rounds like `s1r`, inside the class costs the price floors are computed from. Expected, computed from the audit's measured numbers, not measured live: the extra round replaces a whole fresh attempt of the stage (a full beat-sheet call and its rounds), so that case gets cheaper; a brief-only round costs USD 0.02 to 0.03, at most two, only for a request with a checkable wish the first sheet missed. Real P90 comes with the first QA rows.

**Spend of this slice.** USD 0.00. No model, speech, render or video call was made; every test replays the recorded answers of `tests/fixtures/v3`.

**Decisions made while building, for the lead to confirm:**

- **Where the 10 % rule applies.** At the point where the stage used to fail (a hard length problem: under 50 % or over 160 % of the words, after the shed). A script the engine delivers today (between those limits, then extended or cut by code, and padded by the timeline so the video is never shorter than asked) is not failed by this slice. Under today's limits "within 10 %" can therefore only be reached after the extra round; the rule and its note are in place for any tighter limit.
- **The extra round replaces the automatic fresh attempt** for a length-only failure, as the owner's wording says ("one more repair round, then fail and refund").
- **A map's third rung is a photograph of the place**, a chart's is the key number, an equation's is the formula as text, a diagram's is a list. The design's "picture with the figure in the caption" for charts was left out: a stock picture does not carry the chart's information.
- **A scene whose items the narration never says** keeps going to the last rung (its props are valid but would show what is not said).
- **Element wishes are keyword-read**, precision first, and only checked when measurable; "not counted" stays `not_checked`.
- **No credit price for the ladder's repair rounds**; a guard line in the margin report.

**Switching on (lead, after a deploy of main):** `plans_admin.py config set degrade_ladder_on true` on QA (with `creative_brief_on` and `delivery_record_on` true). Off again with `false`; no deploy.

**To verify on QA (lead; two videos at most, about USD 0.11 to 0.20 each at 30 seconds, sketch or real look, nothing in parallel):**

1. Request text, 30 seconds: `Explain how inflation eats into savings, for beginners. No charts please.` Expected: no chart scene in the video; `GET video` has a `delivery` entry `elements.chart` with `asked: "no chart"`, `status: "applied"`, `reason: "element_refused_kept"` (and an entry with `code: "element_refused_swapped"` only if the writer kept a chart through both rounds); the row's `v3_stages` shows at most two beat-sheet repair calls in total (`s1r` plus `s1b`), never a third.
2. Request text, 30 seconds: `Top 5 mistakes people make when learning to swim. Say the number of each one.` Expected: the `structure` entry is `applied` with `reason: "structure_met"` and the line "The video is a list of 5, as you asked."; if the first script numbered fewer, `v3_stages` has `s1b` and the row has `c_ladder`.
3. No video needed: in the plan step's log of the two videos, `PLAN_NOTE_CODES` lists typed codes only (no `other` from the ladder), and no line `BRIEF_VIOLATION`, `BRIEF_PROBLEMS_FAILED` or `BRIEF_REFUSALS_FAILED`.
4. No video needed: `backend/scripts/margin_report.py` prints the line `DEGRADE LADDER REPAIR ROUNDS (c_ladder ...)`.
5. A rung of a scene (a refused chart, map, equation or diagram) and the failing script cannot be forced from a request; they are covered by the recorded-answer tests. Watch `PLAN_NOTE_CODES` for `chart_*`, `map_*`, `equation_*`, `diagram_*` and the row attribute `plan_failed_code` over the first week instead of making videos for them.
6. Knob off again (`plans_admin.py config set degrade_ladder_on false`): the next video has no `rung` in its `delivery`, no `s1b` or `s1x` stage and no `c_ladder` (seen on any later QA video; no extra video for this).

### A10. Slice 5 as built (4 Dec 2026)

Built on main, back end and web app; nothing deployed, no knob flipped, no model call (USD 0). Full description, API, accessibility, tests and the phone apps' change notes: `docs/UNDERSTOOD_LINES.md`. Tracker R469.

- **Before Create** (`common/understood.py` `lines`, added to the review answer by `video_brief.py` as `understood`): at most four typed lines (`code`, `kind`, `line` in English or Spanish, `source` words or form, the quote), worded from `creative_brief.resolve` of the same words, reading and form values Create will use. Kinds: applied, noted, setting, not_available, offer. Knob: `creative_brief_on` (no new knob).
- **On the finished video** (`delivery.view`): each entry gains `title`, the answer gains `delivery_state` (`as_asked` or `adapted`). Knob: `delivery_record_on`.
- **Web:** the lines sit inside the credit confirmation (R340), between the bar and the buttons; "What we did with your request" sits under the prompt on the watch page, one calm line when made as asked, open when something was adapted.

Where it differs from sections 4.2 and 4.8, and why:

- **A platform or shape in the words is still not applied** (slices 2 to 4 left it for this slice). It is now an OFFER: shown only when a tap changes the form, applied only by that tap, followed by a new review so the creator confirms the price of the new shape. The resolver is unchanged (`platform_in_form`).
- **"The quiet-note slot R396 designed"** became the credit card itself: the review answer exists only after the Create tap, so the card is the one place where the lines can appear without moving the composer while the person types.
- **The countdown of the card** grows by one second per line (5 s to 9 s).
- **"Language: Spanish"** is not a brief field read from words; it comes from the deterministic narration rule (R394), which is what the engine applies.
- **Unmapped wishes** are not shown before Create (open point 1 of the design note); they are in the delivery record.
- **Not-available wishes are lines**, and outrank applied ones under the cap: the creator should know before paying what will not be as written.

### A11. Slice 7 as built (4 Dec 2026): script mode

Built on main, back end, engine and web app, behind the knob `script_mode_on` (OFF on QA and production; nothing deployed, no knob flipped, no model call, USD 0). Full
description, API, tests, the phone apps' change notes and open points: `docs/SCRIPT_MODE.md`. Tracker R471.

- **One decision** (`common/script_mode.decide`) for the review, the quote and Create: form answer > document marked Script > words (EN, ES, FR, DE, IT, PT, NL; negations
  and "but rewrite it" excluded) > a text that only looks like a script (deterministic heuristic, corpus of 32 rows; only ever a QUESTION) > ours.
- **Beats by code** at sentence ends (a long sentence at a clause mark), the same words in order; the writer gets them as fixed beats and chooses the pictures; code puts the
  creator's words back after every answer and checks the finished plan (`plan.script_mode.verified`); the length, lengthening, audio-cut and stretch steps do not apply; the
  fact check flags and lists, never rewrites; safety unchanged.
- **Length follows the text, price follows the length** (the per-minute rule, no price of its own; guard line `SCRIPT MODE` in the margin report: P90 per started minute at most
  1.1 x the other videos'), bound into the price token; over 12 minutes refused before any charge, never cut.
- **Web**: the question "Use your text as written?" inside the credit confirmation; the card WAITS for the answer (no countdown, no Start now); As written reviews again and the
  new price shows; "Your text, as written (1 min 40 s)" among "We understood"; "Your text, as written" on the finished video.

Where it differs from section 4.6, and why: **trimmed mode is not built** (owner: never cut; a text over the limit gets a plain line and "Make a video about it");
**the card waits for the answer** (a countdown that answered the question would be the silent rewrite the owner ruled out); **the Script / Notes chip** of an attached document
is the form's choice (unchanged), and "As written" on a pasted text is the same choice in words.

### A12. Slice 8 as built (4 Dec 2026): voice and music in words, Pace, No narration

Built on main, back end, engine and web app; knobs `pace_on` and `narration_off_on` (OFF on QA and production; nothing deployed, no knob flipped). Full description,
proof, API, phone change notes and open points: `docs/NARRATION_PACE.md`. Tracker R495. Spend USD 0.0034 (20 recorded small-model answers).

- Words read into typed fields with quotes (keyword rules EN/ES, 68-row corpus, all right; the reading call, 20 recorded answers, all right): voice gender and accent
  (only locales of the catalogue), pace, music mood (the library's six moods), voice timbre (always "not possible yet"), no narration. Form > words > default.
- **Pace is a real speed change, and correct**: the speech is time-stretched after synthesis (pitch kept, +-15 %), and every duration, word time, caption, pause fit,
  overrun cut and gate check is measured on the stretched audio; proved on recorded Polly speech with exact marks. Polly's own rate is not used (it moves in steps).
- **No narration**: no speech (cheaper: no `c_speech`), scene time = reading time, captions forced on and said; margin report line `NO NARRATION` (guard ratio <= 1.0).

Where it differs from section 4.2: `pace`, `music_mood` and `voice_timbre` are fields of their own (not inside `voice` / `music`), so a form voice and a word pace, or a
form mood and the words' music refusal, resolve independently.

### A13. Slice 9 as built (4 Dec 2026): the fact check on every scene; and the element field of the reading call

**Slice 9** (owner decision 6), behind the existing knob `grounding_all_beats_on` (OFF on QA and production; nothing deployed, no knob flipped). Full description, the answers to the
seven questions of R461, the creator's lines and the measured cost: `docs/FACT_CHECK_COVERAGE_R461.md` "Slice 9 as built". Tracker R473 and R461.

- Every beat with a candidate is checked (14 per call); what no call saw is named. Own-media videos are checked: the creator's material (request, brief, captions, clip summaries and words)
  is evidence for what it says, its specifics are listed "from your material", what the writer added is checked. A specific also on screen is checked and, when unsupported, kept and
  listed. Assertions (cures, proofs, guarantees, records) are candidates. The finder reads FR, DE, IT, PT, NL, PL, FI, KO.
- The record names the claims ("We could not check 3 facts: ..."), as information: "Made as you asked" still holds when nothing else changed.
- Knob off: byte for byte the check of before (8 recorded scenarios, golden written on the old code).
- Cost (R358): 4 real calls, USD 0.0138. Worst case USD 0.0057 a minute (0.038 credit); real plans USD 0.0001 to 0.0002 a minute. Base cost while the P90 per minute is at most
  USD 0.0075 (row `c_ground`, margin-report line "FACT CHECK ON EVERY SCENE"); no credit price.

Where it differs from section 4.5 ("with own media check only claims about the outside world"): the creator's own material is used as evidence instead, because "outside world" cannot
be told apart by code; a specific about their own life that their material does not give is treated as added by the writer and checked, and what their material gives is listed, not
checked against the web. Recording-led videos keep their own path (no check).

**The element field** (knob `creative_brief_model_on`, as slices 3 and 4): the reading call has typed `elements` (chart, map, equation, diagram, timeline; want or refuse) and `numbering`
fields with evidence and confidence (`brief_reading.extras_of`), carried in the packed reading and bound for the plan step (`creative_brief.model_extras`). `brief_problems.element_wishes`
and `numbering_wish` merge them with the keyword rules: the model wins when sure and the rules are not sure of the opposite; both sure and opposite, the refusal stands (the lead's rule
of the earlier cross-check); unsure changes nothing; no reading: the keyword rules exactly. The brief checks, the ladder's refusals and the record use the merged wishes. Corpus of 40 rows
(EN, ES and the seven other languages; topics such as "The chart of the year"; numbering asked and not asked), 40 real answers recorded once (USD 0.0075): model 40 of 40, keyword
rules 21 of 40, merged 40 of 40. The prompt grew to 6,337 characters and the schema to 3,240: their size guards were raised deliberately (6,000 to 6,500; 2,800 to 3,300). Tests
`tests/test_reading_elements.py`.


### A14. What the creator enumerated (4 Dec 2026, tracker R525): a count and a named list, read and checked

**Why.** R524 (docs/QA_VERIFY_R524.md section 5): the request said "Six companies - Amazon, Apple, Google, Microsoft, OpenAI and Anthropic - signed ..."; the video said "Eight
tech giants, including Apple, Google, Microsoft and OpenAI" and showed "8". Root cause: the brief carried no typed "what the creator enumerated", and the checks of 4.5 knew only
"top N" numbering; the research notes (a news item naming other signatories) won over the creator's own list and nothing compared them.

**Built** (knob `enumeration_check_on`, OFF on QA and production; it needs `creative_brief_on` and `degrade_ladder_on`, and `creative_brief_model_on` for the model reading;
nothing deployed, no knob flipped):

- **The reading** (`common/enumeration.py`). One shape `{count, noun, names, evidence, confidence, by}`. The reading call (`common/brief_reading.py`) gets one more typed field
  `enumeration` `{count, noun, items, evidence, confidence}`, added to the prompt and the schema ONLY with the knob (off: both byte for byte as before). Code validates it: every
  item must be in the request (accent- and case-insensitive; it is its own quote), at most 12, two or more to be a list; the count (2 to 20) must be written in its evidence quote
  as a digit or a number word of any of the nine languages, else it is dropped; unsure never enforces. It travels in the packed reading (`extras.enumeration`) and is checked
  against the words again when unpacked. Keyword fallback (English and Spanish, precision first): "<number> <noun> <: , - ( such as / como> A, B and C" with exactly that many
  items, units and lengths excluded ("30 seconds"). Merge: a sure model reading wins; it borrows the keyword list only when it has no names and the counts agree.
- **The checks** (`engine/brief_problems.enumeration_problems`, pure): (a) another count of the creator's things: a number (digits or the script language's number words, English
  always: "due" is two only in Italian, "elf" eleven only in German) followed within three words by the creator's noun ("8 tech companies"), or standing before the first of two or
  more named items in one sentence ("Eight tech giants, including Apple, Google ..."); not a count: 1, units, years, decimals, percentages, money, "two of them", "two other
  companies", "top 5", "step 3"; (b) every named item appears in the narration, the chapter title or (beat sheet) the picture intent / (finished plan) the words on screen; a
  variant counts only when the creator wrote both ("Meta (Facebook)"), no alias table; (c) when the creator gave N names and the count N, no other capitalised item stands in the
  creator's list ("Apple, Google, Meta and OpenAI": Meta; "Today, Apple and Google" is not a list item; lowercase lists are not judged); (d) a count without names: a numbered
  script numbers N (the list-of-N logic, with the creator's words), unless the "top N" check already counts the same list.
- **In the repair rounds** (4.5): the problems ride in the existing two rounds of the beat sheet, one per beat, capped by CAP_SHARE with the other brief problems, never hard:
  "the brief lists six companies ("Six companies - Amazon, ..."): Amazon, Apple, Google, Microsoft, OpenAI, Anthropic; the script names Apple, Google, Microsoft, OpenAI and says
  eight: in this beat name all six (add Amazon, Anthropic), and say six". The beat chosen is the one that names most of the items. Script mode (4.6, `fixed`): no problem is sent
  (the creator's words are never edited); the record still says what the text does.
- **The record** (`enumeration_entry`, after the rounds, on the finished plan including the words on screen and the title): field `enumeration`, `applied` / `enumeration_met`
  (or `enumeration_count_kept`), or `adapted` with typed `issues` (`enumeration_names_missing`, `enumeration_count_contradicted`, `enumeration_items_added`,
  `enumeration_count_not_met`) and EN/ES lines: "You listed six companies; the video names four (missing: Amazon, Anthropic); it says eight." Never silent.
- **Before Create** (`common/understood.enumeration_item`, through the review endpoint with the knob): one `noted` line, "6 companies: Amazon, Apple, Google, Microsoft, OpenAI,
  Anthropic" (digits and the creator's own noun, so the line reads in either app language), only for a sure reading with its quote.

**The six-company video replayed** (offline, `tests/test_enumeration_r525.py`, fixture `tests/fixtures/creative_brief/enumeration_r524_case_c.json` = the run's request, its
packed reading, its beat sheet and its finished plan): with the knob off nothing changes (as on QA); with it on the keyword fallback reads "six companies" and the six names (the
QA reading was made before A14), beat 1 gets the problem above in the first repair round, a repaired beat passes; the finished plan as QA made it is recorded `adapted`
(`missing` Amazon, Anthropic; `said` 8, from the narration and the stat card). With a recorded model reading (corpus row en-01) the same.

**Corpus and spend.** Reading: 30 requests (EN 12, ES 8, FR 2, DE 3, IT 2, PT 2, NL 1; companies, planets, countries, cities, fruits, tips, steps; counts, names only,
counts only, lengths that are not counts), 30 real Haiku 5.5 answers recorded once (USD 0.00639, no failure, no retry): merged reading 30 of 30, keyword fallback alone 12 of 30.
Checks: 24 deterministic rows (EN, ES, FR, DE, IT, PT: met, another count, an item left out, an item added, a count on screen only, numbers that are not counts, "due", "Today,",
an alias, names only, count only numbered and unnumbered, low confidence), plus the v3 director with the recorded writer: two rounds, never a third, an unmet list never fails
the video; an obeying writer needs one round. Cost per request with the knob on: the prompt grows by 867 characters (5,854 cached tokens instead of 5,372) and the answer by about
40 output tokens (the field averages 146 characters): about USD 0.00003 a request, inside `c_brief` (no new margin line; P90 guard USD 0.005 unchanged). A repair round made for
an enumeration problem alone is an `s1b` round and is already on the row as `c_ladder`. The prompt guard for the knob-on prompt is 7,300 characters (7,204 now) and the schema's
3,700 (3,609); the knob-off guards are unchanged.

Not done (out of scope): the writer is not told the list up front (the request already holds it; a line in the writer's prompt would change its cache); the research notes are not
filtered against the creator's list; the props stage (on-screen words) has no round of its own for this, so a wrong number written only on screen is recorded, not repaired.
