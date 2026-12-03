# Delivery plan, December 2026: committed features after the AI flow redesign

Owner instruction 3 Dec 2026: every item below is a committed deliverable, none is "later" or optional. Order is set by dependencies and by the Mac limit (about three agents doing local heavy work, one mobile build at a time, disk watched). Estimates are rough, from before the code was read; each agent re-sizes its item in its first hour and reports.

Foundation (running now): the deterministic fixes (nine narration languages, safety fallback, QA/prod parity, coverage table, photos whole, thumbnail, transitions, fact-check cap) and AI flow slices 1-2 (delivery record, Creative Brief and resolver). Spec: docs/AI_FLOW_REDESIGN.md. New features attach to the brief fields instead of adding new readers of the request.

## Wave 1 (starts when slice 2 has landed on main)

| # | Feature | Est. | Notes |
|---|---|---|---|
| W1.1 | Brand kit | 3-5 days | Brand colour, logo, font from a short list, end card with logo, in the brief as `brand_profile`. Every custom colour goes through the text-contrast guard. Owner priority. |
| W1.2 | Web address as input | 2-3 days | Fetch, extract article text, pass as a document. Block internal addresses (SSRF), limit size and redirects, say clearly when a page is empty or paywalled. |

## Wave 2

| # | Feature | Est. | Notes |
|---|---|---|---|
| W2.1 | Voice picker | 2 days | 2-3 voices per language with preview; hides itself for a language without voices. Needs the nine-language work. |
| W2.2 | Music picker | 1-2 days | Mood, track or no music; preview works offline. Fields are in the brief. |
| W2.3 | "Make another version" shortcut | 1-2 days | Same prompt and sources, other shape or language preselected; full credits. |

## Wave 3

| # | Feature | Est. | Notes |
|---|---|---|---|
| W3.1 | Pace choice | about 1 week | Narrow band (about +-15 %), behind a flag, length and captions recomputed from measured audio, tested on recorded audio. |
| W3.2 | Real "same video in another shape or language" | 1-3 weeks | Plan reuse, re-layout per shape, new script and voice per language; own credit price and margin line. |
| W3.3 | Clipping a recording into shorts | 1-3 weeks | Highlight selection and cutting on top of the long-video slices. |

## Held for a decision or for lifting the spend pause

- AI flow slices 3 and 4 and the paid checks of slices 6 and 7 (a model call): waiting for "no live spend now" to be lifted; budget about USD 0.10 for the reading eval, under USD 0.60 in total.
- AI flow slice 5 (apps show "understood" and "what we did"): starts after slices 1-2, one mobile build at a time.
- AI flow slices 6-9: recorded-answer parts start after slice 2.
- Presenter characters (illustrated): needs the owner's go/no-go and the Amara lip colour.
- Parked unless the owner says otherwise: talking-head avatar, AI twin and voice cloning, generative video, batch/team seats/public API, SCORM.

## Rules every agent follows

No live model, render or speech call without the cost stated and the cap respected; every paid path ships with its credit price, a test of it and a margin-report line (R358). Tests through scripts/record_test_run.py; commit only your own files; pull --rebase before pushing; one heavy process at a time; check `df -h /System/Volumes/Data` before big work; never stop the owner's simulator or emulator.
