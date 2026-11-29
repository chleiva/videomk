# Engine v3: the treatment (a producer before the beat sheet) (WP9, 2026-11-29)

The owner asked for one specialised role that produces the script content: what is said, by whom (one voice or several), with the skill to give the video its shape and to bring the right
information. It takes what the person wants, what the person's photos and videos show, and what the research says (research can bring random things), and comes back with a very cohesive plain-English plan of
what the video will be and what will be said. It must **not** know about scene types, props, music or formats: that belongs to the later stages.

Until now v3 handed the raw request, the brief, the media descriptions and the research notes straight to the beat-sheet writer, which also had to know the scene-type menu. The "producer" of S0 is only a small
classifier that picks craft guides; it is not this. The new stage is **S1a, the treatment**. It is behind a switch and **off by default**.

## The flow

```
research (unchanged) -> look (unchanged) -> [S1a TREATMENT, new, one call] -> S1 beat sheet -> S1r -> S2 props -> S2r -> assembly -> S4 music
```

| | Treatment (S1a) | Beat sheet (S1) |
|---|---|---|
| Role | producer: what is said, by whom, with which facts; what to drop | writer: the spoken words of each beat and the picture type of each beat |
| Model | Sonnet 5.5 **medium**, thinking as the other S1 stages, **structured output** (`schemas.treatment_schema`), ONE call | unchanged |
| Sees | the request, the brief, length, language, the voices the video fixes, the person's own photos and videos (id, what each shows, own sound or silent, speech in it), the craft guide of the producer's pick, the research notes | menu, look rules, format, ... as before, plus the treatment |
| Does not see | scene types, look rules, music, props, formats, aspect | the notes it was not given (see below) |

### What the treatment contains (plain English, compact)

`promise`, `audience`, `opening`, `ending`; `voices` (id, role, what it says in outline); `sections`, each with a `heading` (what the viewer learns), its `purpose`, its `points` with the **specific facts and
numbers copied from the notes**, the note pages (`sources`) they come from, who speaks (`voices`), the person's own pictures placed **by id** with what each should show (`media`), and its `share` of the length;
and `dropped`: what the research brought that is left out, one line each with the reason (off topic, a namesake page, outdated, contradicted).
The schema is constant (every key required, an empty list means none): 1.3 kB of JSON schema, no optional fields, so the API's grammar for it is small.

### What S1 receives instead of the raw notes

The beat-sheet user message gets a `TREATMENT.` block (the plan rendered as plain text: promise, audience, opening, ending, voices, the numbered sections with their points, and "Left out of the research (do not use): ...")
and then **only the note pages the treatment's sections name** (`prompts.treatment.select_notes`; the pages are the `## title` blocks of the notes). The notes stay available for exact numbers and names; the
dropped pages are not in front of the writer. When the treatment names no page, or none matches, the writer gets the notes as they were. The grounding check still sees the whole notes.
The vague-request rule (pick an angle) is not sent with a treatment: the producer chose the angle. Nothing in the cached prefix of the beat sheet (`core + menu + look`) changes.
If the treatment gives the video **two or more voices** (and the look is the real one, with no fixed cast), the beat sheet is asked for a conversation as it is when the request says so: a `speaker` on every beat
and the existing dialogue snippet. With one voice nothing changes.

### Long videos (staged)

ONE treatment for the whole video, asked for exactly the number of sections the outline has (`staged.section_count`). The outline call then follows it section for section. Each section's beat-sheet call gets **its
slice**: the whole promise, voices and one-line outline, the full detail of its own section only, marked `<- THIS SECTION`. A treatment with the wrong number of sections is not used (recorded as failed).

## The rule for when it runs (the skip rule)

The stage is skipped, and the beat sheet is exactly what it was, when:

1. the video is **under 45 seconds** (`MIN_MINUTES = 0.75`): one idea and a few lines need no producer; or
2. there are **no research notes and no photos or clips of the person's own**: there is nothing to select, place or drop, so the call would only restate the request.

The reason is recorded (`skipped: "short"` or `"nothing_to_work_from"`). A **failed** treatment (an exception, a refused schema, an answer that is not JSON or not a usable plan, a staged plan with the wrong number of
sections) is never a failed video: the writer works from the raw notes as before, `failed` says why, and a call that came back and was paid for is on the video's cost.

## The switch: `treatment` (on | off)

Same mechanism as the planner switch (`docs/ENGINE_V3_SWITCH.md`, `common/treatment_switch.py`). The treatment exists only in planner v3; a v2 video ignores it.

1. **The request**, testers only (the same testers as the planner switch: `planner_beta` or an unlimited account where the stack allows them): body field `treatment` (`"on"` or `"off"`) on `POST /users/{id}/videos/generate`. For anyone else it is
   validated (a bad value is a 400, nothing is charged) and then ignored.
2. **The person's flag**: attribute `treatment` (`on` / `off`) on the person's row in the flags table (use `update-item`, never `put-item`).
3. **The stack default**: `TREATMENT_DEFAULT` on the launcher, set by `-c treatment=on` or `"treatment": "on"` in `stages.json`. Nothing set means **off**.

It is settled once, in `sf_launcher`, and travels with the video (workflow input and `request_json`, so "Try again" plans the same way). **off is what no value means**, so only `on` is written: a video made without the
treatment carries no `treatment` key anywhere. When on, the video record has `treatment: "on"` (and `GET .../videos/{id}` shows it), and the plan has `plan["treatment"] = {mode, ran, skipped | failed, seconds, sections,
voices, dropped, document}`: `document` is the treatment itself, so a plan can be read next to its treatment. The model and effort are tunable without a code change: `V3_TREATMENT_MODEL_ID`, `V3_TREATMENT_EFFORT` (`common/model_roles.treatment_model_and_effort`).
The stack gains one environment variable on the launcher and no resource. Roll back: set the default to off (one deploy), or the person's flag to off.

**With the switch off, v3 is byte for byte what it was**: `tests/test_v3_treatment.py` pins the sha256 of every request body (system, messages, schema, model, effort, thinking, max tokens) of the six recorded scenarios
to the values computed on the commit this work started from, and a v2 fallback is not handed the argument.

## Cost and where it shows

The call is recorded under the stage `treatment` in `research.v3.stages` (and `treatment+retry` after a cut-off), is part of `spend.parts.script`, and so of the video's `cost_usd`. `research.treatment` and `plan.treatment`
hold `seconds` (wall clock of the stage), `sections`, `voices`, `dropped`, `media_placed` and how much of the notes the writer still sees (`notes_chars`, `notes_kept_chars`).

## Sizes

| | characters |
|---|---|
| treatment system prompt (`TREATMENT_PROMPT`, budget 5,000) | 3,336 |
| treatment user message, EN 3 min with 3 note pages and one craft guide | about 1,300 |
| treatment schema (JSON) | 1,339 |
| S1 user message, EN 3 min fixture: without / with the treatment | 2,966 / 4,843 (the plan replaces the notes the writer would otherwise read whole: the real notes are 6.5k characters, so the writer sees less raw text, more plan) |
| S1 system prompt | 8,521, identical with and without |

## Tests (`backend/tests/test_v3_treatment.py`, deterministic, USD 0.00)

Sizes (prompt under 5,000 characters); the producer's prompt contains none of the 42 scene-type ids, no look, music or format word, and neither do its user message or the craft guides it is given (pause and music lines are
removed); off equals today's request bodies (golden hashes, six scenarios) and with the treatment on but nothing to work from the calls are the old ones; the beat sheet's input with the treatment (the plan, only the named
pages, the random page absent, the prefix untouched, no vague rule); the producer call (Sonnet medium, structured, cost in the stage and in the video's spend); the skip rule table; five failure modes plus the cut-off retry;
unknown media ids dropped, each picture placed once; `select_notes`; the rendered plan; own photos and clips placed by id and two voices turning the beat sheet into a conversation; a staged video's one treatment and per-section
slices and the wrong-count case; the switch (precedence matrix, launcher, handler passes it to v3 only when on, video status, stack variable, `stages.json`).
The stack synth test needs an `aws-cdk-lib` new enough for `catalog.py` (`aws_s3vectors`); on a machine with an older one it is skipped (as `test_planner_switch.py`'s own stack test fails there), and a source-level test of the wiring always runs.

## Risks

1. **One more call in the critical path**: about 10 to 20 s of latency and USD 0.03 to 0.04 (Sonnet medium, 1.1k tokens in, 1 to 2k out). The skip rule keeps it off short videos. Measured on the live run below.
2. **The producer can invent a fact the notes do not give**. The prompt says to copy figures exactly and the grounding check (`QUALITY_FIXES`) still checks the narration against the whole notes; the beat sheet receives the pages too, for the exact numbers.
3. **A wrong "drop"**: a page the producer calls off topic is hidden from the writer. The dropped list with its reasons is kept in the plan to audit exactly this; a treatment naming no page leaves the notes whole.
4. **Pictures**: the producer says what an own photo should show, but the scene types are chosen by S1 without the producer knowing them; the engine still places the person's photos from the beat's `media` ids, and the rule that none is dropped is unchanged.
5. **Several voices** come from the producer's reading of the request; a model that invents a conversation for an ordinary explainer would turn the beat sheet into a dialogue. The prompt says one narrator unless the request or the brief asks for more.
6. **Genre guides** were written for the beat sheet: the producer gets the same guide minus its pause and music lines; a guide whose remaining lines talk about pictures is not filtered further.

## Live comparison (one plan-only run, QA): NOT RUN YET

The run was refused by the permission system of the session that built this (a paid call on the QA account), so **no live number is claimed here**: no cost, latency or quality comparison, and no `live_en_3min_treatment*` fixture.
It is one command; the lead (or the owner) can run it, or allow it and ask for it again:

```
AWS_PROFILE=qa python3 scripts/v3_plan_only.py --prompt "How vaccines work" --minutes 3 --treatment on --out /tmp/plan_t.json --max-cost 0.25
```

Plan only: no render, no Polly, no video. Research is the encyclopedia (free). Expected cost about USD 0.15 (the saved v3 run `live_en_3min_report.json` cost 0.117, plus the producer about 0.035); the script stops at the cap (0.25).
It writes the plan, `plan_t.report.json` (wall-clock seconds of every call, the stage costs, the treatment itself in `treatment.document`, the notes the writer was given) and prints the stage table.
To compare with the saved v3 plan (`tests/fixtures/v3/live_en_3min_plan.json`, 19 beats, 8 of them specialised types): read both for cohesion, count the beats and the specialised-type share (`beats`, `scene_types`), read `treatment.document.dropped`
for what the producer ignored and why, and compare `total_usd` and the `treatment` row of the per-call timing against the saved report's 0.117.
