# Clip-led planning, a calmer question step, and a fast clip analysis (R184, 28 Nov 2026)

Branch `clip-led-planning`. Backend and docs only. The clients (multi-select, wording, "still checking" text) are another change.

## 1. What the owner saw (QA test user, 28 Nov, ~20:40 to 21:02 UTC)
Prompt `Mattia en winter wonderland`, two 4K phone clips attached. (a) a clip sat on "Still checking" for a long time; (b) a clarifying question that did not know Mattia and asked two things in one;
(c) the video (id `414509c0-d3e6-5926-808b-a705a59a2dcf`, "Mattia en Winter Wonderland: Hyde Park sin gastar de mas", 1:03, 2160p) explained the place with research and showed the two clips at the very end under the
sentence "Here is a moment from the clip."

## 2. Findings (evidence from the QA account, read-only)

### 2.1 Which models ran
No model override exists on QA (the Lambda environments of `v2_plan`, `video_brief` and `videomk-qa-vidup-analyse` carry no `PLAN_MODEL_ID`, `REVIEW_MODEL_ID` or `RESEARCH_MODEL_ID`; `/tmp/deploy_stack.sh qa` passes none), so the code defaults apply (`engine/llm.py`):

| Step | Model | Effort | Where |
|---|---|---|---|
| Request check and the clarifying question (`video_brief`) | **Haiku 5.5** (`global.anthropic.claude-haiku-5-5`), 4 s timeout, 700 tokens | low | `common/intake.bedrock_ask` (`llm.REVIEW_MODEL`) |
| Script / planning (`ask_big`) | **Sonnet 5.5** (`global.anthropic.claude-sonnet-5-5`) | medium (default) | `llm.PRIMARY_MODEL` |
| Web research agent | Sonnet 5.5 | medium | `llm.RESEARCH_MODEL` follows the script model |
| Small helpers (language, skill pick, research decision and queries, art direction, background, grounding check) | Haiku 5.5 | low | `ask_small` |
| Clip safety verdict and clip description | Haiku 5.5 | low | `vidup_analyse` |

Evidence that planning really was Sonnet: the video's `c_script` is USD 0.0915 for a 9-beat plan (about 8,200 cached tokens in and a full script out); at Haiku prices that figure is about twenty times too high. The planning model was therefore not the problem: it never saw what the clips show (2.2). The question was written by **Haiku 5.5 at low effort**, which is the intended design of the request check (one small, fast call per Create tap, also the safety gate); see 2.2 for why its question was poor.
Not on QA but worth knowing: `/tmp/deploy_stack.sh prod` pins `planModelId=us.anthropic.claude-sonnet-4-6` and `reviewModelId=us.anthropic.claude-haiku-4-5-20251001-v1:0`, so prod runs older models than QA. Not changed here (prod is out of scope); the lead should decide.
Decision: keep Haiku for the request check (every Create tap, hard 4 s budget, safety gate) and Sonnet 5.5 for planning. A Sonnet call on every tap would cost about USD 0.003 against 0.0003 and add seconds to every Create. The poor question came from missing context, not from the model class (2.2), so the fix gives the step the context.

### 2.2 The question: root cause
What the question model had: the prompt text, the form values, and the line `Photos attached: 0`. The apps send `media_count` = photos only (`IntakeRequest(text, options, totalPhotos)` on Android, `totalPhotos` on iOS), so **the two clips did not exist for it**; it had no description of them; it was not told the app language.
What its prompt said (`common/intake.py`, section 3): ask a "details" question when "the video is about the person's own life, trip, business or product but gives no concrete details **and no photos are attached**", with options such as "I will describe it" / "Make a general one" (the chips the owner got: "Describire la escena / Haz una general"). It also allowed up to 3 questions and said nothing about asking one thing at a time.
So the model followed its prompt faithfully on the information it had: a one-line prompt about "something personal", no media. Nothing in its context said that the clips already answered the question, that the question must be one thing, or that it is the app language.
Not a name problem and no name rule was added.

### 2.3 Why the video was not built around the clips, and why research ran
1. **The planner never knew what the clips show.** Both clip records have `described: false` and the summary `A short video clip (no description available)`, and so did a third earlier clip. The description call was paid (`cost_parts.describe` 0.000563 on all three, identical to the digit: the same number of output tokens every time, which is the 700-token limit; the model's own thinking counts against it) and its answer could not be read. Fixed in section 3.3.
2. **Clips were treated as an add-on to an explainer.** The planner prompt put the clip block after `Return the JSON plan now`, after the research notes, with the `explainer-education` skill; the rule was "use every clip once", nothing said the video is about them. A clip the model left out was appended before the last beat with a fixed sentence ("Here is a moment from the clip."): both clips ended in beats 7 and 8 of 9.
3. **Research ran because the notes were thin, and the guard did not count clips.** `director.direct` escalates thin encyclopedia notes to the web agent only `if ... not photos`; own clips are not photos, so `RESEARCH_ESCALATED from_chars=482 searches=4 sources=5` (USD 0.043, Sonnet 5.5). Those sources (prices, opening dates, strikes) became the video. The owner had also answered the question with free text ("Matria es el nino del video, winter wonderland es un londres hyde park"); it went to the brief notes, which fed the Hyde Park angle.
4. The same `not photos` test also let the clip video through the explainer-only steps (scene repair, grounding check against the research notes, "beat 1 is a photograph of the subject", extending the script from the notes).

### 2.4 Length
The request that reached the server carried `target_minutes: 1.0` and `resolution: 2160p` (see `request_json` on the video). The server did exactly that: 60 s asked, 63 s made (60 + the end card). **The "30 s" the owner selected did not arrive** (and 2160p is a 2-credit choice the request also carried). That is for the clients to check: what Android sends when 30 s is chosen with clips attached (the server accepts 0.5; `capabilities.lengths.presets` has 15, 30, 45 s). I could not read the Android UI state of that session. A 30 s clip-led request tested below produced 32.9 s (30 + 2.4 end card).
Server side the one thing that could cut a clip video short or out of shape is the length fit: `length.fit_script` could drop a whole middle beat, including a beat showing the person's clip. It now never drops one.

### 2.5 Clip analysis latency
The worker's own records (`vidrec`): 51 s and 53 s from `started` to `analysed_at` for the two clips (Lambda `REPORT` 50.4 s and 51.3 s, init 0.4 s, 2 GB, memory used 470 to 490 MB); an earlier clip of the same user took 62 s. The calls were minutes apart, so neither concurrency (reserved 5) nor a cold start explains it, and the upload (`created` to `started`) took 4 to 6 s. There were no phase timings in the logs (INFO is dropped by Lambda and the worker logged nothing per phase), so I measured on QA with a generated 4K clip (HEVC 10-bit, 30 fps, 5 s, 40 MB, noisy so the encoder works hard):

| Phase (ms) | before (2 GB) | after (6 GB, 4 threads, one-pass frames) |
|---|---|---|
| download + sha256 | 366 | 368 |
| probe | 76 to 321 | 76 to 307 |
| **transcode to the 1080p H.264 copy** | **22,400** | **7,300** |
| frame selection and extraction (change scores + 9 frames) | **7,700** | **1,000 to 1,200** |
| moderation | 1,000 | 200 to 620 |
| vision verdict | 1,100 | 700 to 1,000 |
| description | 2,700 to 3,000 | 1,800 to 2,700 |
| store | 200 | 140 to 160 |
| **total (Lambda duration)** | **36 to 38 s** | **11 to 14 s** |

So the time was CPU, not network and not the models: decoding and scaling 4K on 1.2 vCPU (lanczos scale + 2 threads), then nine separate ffmpeg processes for the frames (each seeking and decoding the 1080p copy again). The 90 s client hint was not exceeded on the server (the longest record is 63 s); what the owner saw as longer than that cannot be seen from here: the phone also cuts the 5 s on the device before upload (client side, not measured) and the app's own timer. Not verified.

## 3. What changed

### 3.1 The question step (`common/intake.py`, `video_brief.py`)
* It receives what the attached clips show: `video_assets` (clip ids, optional) in the `brief` body; the Lambda reads each ready clip's description (the same one the planner reads) and puts it in the user message as fenced data, next to the clip count. Clips count as media. **The clients should send `video_assets` to `brief` too** (documented in `docs/CREATE_API.md`); until they do, a clip-only request looks to the check as before.
* It is told the app language (`X-Locale`).
* One question per turn: `MAX_QUESTIONS = 1`; a question text with two question marks is dropped.
* With any own media attached, no question is asked: the pictures are the brief. This is the rule the prompt already had for photos ("never needs a details question"), made general and enforced in code (`check()`), not only in the prompt.
* Prompt: section 3 is shorter (1,894 to 1,608 characters): one question about one thing, ask nothing with own media, the four valid reasons kept; the label rules that appeared twice are said once.
* Deliberately not done (owner): no rule about names or "what is X".

### 3.2 Planning around the clips (`engine/plan.py`, `engine/director.py`, `engine/length.py`, `common/vidup.py`)
Principle: the person's own clips are treated the way their own photos already are. No new special cases.
* `director.direct`: `own = photos or video_assets` replaces `photos` at the five places where own pictures switch the explainer machinery off (web escalation on thin notes, scene repair and grounding check against research notes, the "beat 1 is a photograph" rule, script extension from the notes) and in the photo guide: `photo-memories` is added for clips too (skill text updated).
* `plan.build_user_prompt` puts the clips before the notes like the photos (`clips_prompt`), and the repair prompt keeps them (it used to lose them).
* `vidup.planner_block` rewritten (1,876 to 1,372 characters): the clips are the main pictures and the request is the brief; use each once in the scene where the story talks about it, in story order, the first early; tell the story in your own words from what the clips show, do not copy the lines, do not explain the place or the topic unless asked; a clip beat has about the clip's length of narration; a clip of unknown content is said to be unknown, nothing is said about what it shows. The old three overlapping "never read, quote, paraphrase..." sentences are gone; the model-free `scrub_narration` backstop (verbatim copies removed) stays.
* One repair attempt when a clip is not used (like unused photos).
* Model-free rules after the plan (`plan.settle_clip_order`): a clip beat in the last third moves forward (clip order, opening and closing beats stay); a clip the planner left out gets a **silent** beat (hold about its length), never a made-up sentence ("Here is a moment from the clip." is gone), placed by the same rule; a spoken clip beat that shares no word with the request or the clip is reported as a warning. `fit_script` never drops a beat that shows the person's clip.

### 3.3 Clip analysis (`vidup_analyse.py`, `common/vidup_media.py`, `vidup_stack.py`)
* The description is read robustly (`parse_description`: first JSON object, else the quoted lines are picked out of broken JSON), has a 2,500-token limit instead of 700, and is asked once more when unreadable (both costs are recorded). It runs after the verdict as before.
* The original is streamed to disk while it is hashed (never held in memory).
* Frames: one ffmpeg pass selects the chosen frames (was one process per frame); bilinear scale (a third less CPU than lanczos at 2:1); 4 decode and encode threads on a **6 GB** worker (about 3.5 vCPU; 8 GB with 6 threads measured only 1.2 s faster and cost more, so 6 GB). `ANALYSE_MEMORY_GB` is 6.0 for the cost record: the run is shorter, so the Lambda cost is about the same (USD 0.0012 to 0.0014 for the 4K clip, was 0.0012).
* Phase timings are stored on the record (`timing_ms`) and logged (`VIDUP_DONE`, logger now INFO).
* Moderation, verdict and description stay sequential: tests (and the design) state that a refused clip costs no further model call and that nothing else is asked of a model before the verdict passes; running them together would save about 3 s. A decision for the lead.
* The server message for a failed analysis no longer says "check": `vidup.failed` is "We could not prepare that clip this time. Please try again." / "No pudimos preparar ese clip esta vez. Inténtalo de nuevo." The internal code `check_failed` is unchanged (the clients map it).
* `backend/scripts/vidup_bench.py`: times the worker on QA with a file (throw-away account id, everything removed after).

## 4. Tests
`backend/tests/test_clip_led_planning.py` (15 tests, no model, no network) with the saved plan of the video as a sanitised fixture (`tests/fixtures/clip_led/mattia_plan_r1.json`):
the real plan had both clips in beats 7 and 8 of 9 and the canned sentence (asserted), and the rules now move them before the last third; a left-out clip gets a silent beat; `fit_script` keeps clip beats; an unrelated clip narration is reported; clips come before the notes, also in the repair prompt; a clip with no description is said to be unknown; thin notes plus own clips never call the web agent (and still do without clips); the question step is shown the clip descriptions and the language; no question with own media; one question; the brief endpoint reads the clip records; the description parse and retry. Existing tests updated where they pinned the old behaviour (canned sentence, prompt wording, 3 questions, 2 GB).
Run through `scripts/record_test_run.py --by clip-led-planning` (see `test-evidence/`). Two tests in `tests/test_looks.py` (CDK synth ordering) and two in `tests/test_engine.py` (live Wikipedia) fail the same way on the base commit `2fdbccb`; not touched.

## 5. QA verification (profile qa, eu-west-1)
Deployed: `videomk-qa-vidup` (code, 6 GB) and `videomk-qa` (41 Lambdas, code only: `cdk diff` showed nothing else) at `b5f6690`.
* Analysis of two small generated clips (4 s each, 1280x720 and 720x1280, text "MATTIA en el carrusel" / "MATTIA en la noria"): 6.4 s and 5.5 s, both described.
* The 4K bench clip: 36 to 38 s before, 11 to 14 s after (table in 2.5). A typical phone 4K60 HEVC clip has twice the frames to decode and was not measured.
* `brief` in Spanish for `Mattia en winter wonderland` with the two clips: `ok`, no question. Without clips (one line only): one question, in Spanish ("Es un video personal sobre Mattia en un viaje?", two chips). Better formed, still a judgement call of a small model.
* One real video, 4:5, 1080p, 30 s, Spanish, the same prompt, the two clips: 32.9 s (30 + the 2.4 s end card), 4 beats, **no research** (`c_research` absent, no sources), clips V1 and V2 in beats 1 and 2, no canned caption, title "Mattia en el carrusel y la noria". Cost USD 0.0906 (script 0.0767, render 0.0215, speech 0.0115, clips 0.0024). Video `1a52370b-fdcc-4dce-9964-1d6c7e2a13b0` of the QA test user.
* Seen in the video: (i) the narration over the second clip (the Ferris wheel card) talks about the carousel: the model got the order of its own story wrong; the check cannot catch it model-free when the clips' descriptions are in another language; (ii) each clip beat holds 7 to 8 s over a 4 s clip, so its last frame is held for a few seconds: the prompt asks for about the clip's length and the model wrote longer. Both are model behaviour to watch, not fixed with more rules.

## 6. Spend
About USD 0.14: the real video 0.091; 15 bench and e2e analyses about 0.03; about 14 description experiments 0.007; two `brief` calls 0.001; Lambda deploys free. Under the USD 0.60 cap; one real video.

## 7. Not verified
* The Android length chip and the 2160p default (the request carried 1.0 and 2160p).
* The client-side wait above 90 s (the on-device cut of a 4K clip and the app's timer).
* The description failure on the owner's actual clips: shown by the identical cost on all three records and by 700 tokens being the limit; the cause of unreadable answers on QA after the fix (about one in fourteen answers did not parse locally; not reproduced) is covered by the lenient parser and the retry, not understood.
* A 4K60 phone clip; HDR sources (not tone-mapped, as before).
* Prod: nothing deployed there.

## 8. "The attached video was not used" (29 Nov 2026, branch `clip-not-used`)
Owner, Android, QA test user: one successful video with an attached video, "only photos were used". Video `da03d3a1-6ba4-5449-b85f-b0b8d4677baa` (created 01:19:50 UTC, 14 photos, 4:5, 30 s).
* **Cause (a), client.** The video record's `request_json` has `library_media: []` and no `video_assets`; there is no `c_vidup` or `vidup_ids` on the record; the plan (`generation/v2/<id>/plan_r1.json`) has no clip beat and no `video_assets`. The launcher and the planner never saw a clip.
  The clip record of that account made at 01:17:23 (`vidrec:<user>` / `53de4c66...`) is `status: rejected, code: rejected` (verdict at 01:18:05, 1 min 45 s before the video was started). Android sends `video_assets` from `ClipController.readyIds` (ready clips only) and Create only waited while a clip was busy, so a refused (or failed, or "stalled") clip stayed on the draft with its red row and Create went on with the photos alone: the clip vanished without a word. iOS had the same rule (`isBusy` only).
  Why the clip was refused is a separate question (the vidup verdict; another branch).
* **Fix (clients, Android and iOS).** `ClipController.createGate` / `VideoClipRules.createGate`: `wait` while a clip is busy or stalled, `remove` while a failed clip is on the draft ("One of your videos could not be used. Remove it or try it again, then tap Create."), else `go`. Nothing is lost; removing the clip on purpose goes on with the photos.
* **Fix (server, belt and braces).** `plan.clips_missing` and `plan.ClipDropped`: at the very end of `director.direct` (after every repair, policy and length fit) each attached clip must be shown by a `clip` beat, else the video fails before the render with the clip ids named. The earlier model-free rule (`ensure_video_clips`: a left-out clip gets a silent beat, in the front) already placed clips also when photos are attached; tests with photos and a clip are in `tests/test_clip_led_planning.py`.
