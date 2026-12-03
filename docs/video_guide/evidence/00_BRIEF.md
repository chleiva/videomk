# Shared brief: "Video creation with VideoMK" audit (read this first)

## The goal
The owner wants ONE baseline document, "Video creation with VideoMK guide", that tells everyone ABSOLUTELY ALL the possibilities a creator has to change
how a video is prepared and made, as of today (3 Dec 2026, just before going live; this is the very first MVP version).

Scope = every VARIABLE that makes a video look/sound/feel/be different:
  * every request field / setting / option a creator can send or tick (API field, web app control, iOS/Android control),
  * every prompt variation that changes the outcome (words and phrases the engine reads, language of the prompt, length of the prompt, kinds of topic,
    what the director does automatically for each kind of topic),
  * every automatic decision the engine takes that changes the look (so the guide can say "if you do not choose, we choose like this, because...").
Out of scope: app features that do not change a video (login, billing screens, settings pages about the account, admin console, feedback form, sharing UI),
EXCEPT where they change the video (watermark, plan limits, credits cost, consents that change what is used such as photo time/place).

## Your job
You own ONE slice (named in your prompt). Read the CODE (it is the truth; docs under /Users/chleiva/code/videomk/docs may be stale or describe things that
were never switched on) and the docs, and write a COMPLETE, accurate, plain-language notes file for your slice. Another person will turn all slices into the
final guide, so completeness and correctness matter more than prose. Do not skim: open the actual files, grep for every option/enum/flag.

## Rules (hard)
* READ-ONLY on the repository. Do not edit, create, commit, or push anything in /Users/chleiva/code/videomk. Do not run git commands that change state.
* NO LIVE SPEND: do not call any LLM, speech, image, video, render or AWS API. Do not deploy. Do not run the full test suite (16 GB laptop). Reading
  code, docs, tests, fixtures, test-evidence, saved plans and local greps is all you need. (Running one tiny pure-python snippet that imports a module to list
  a constant is fine, but reading is preferred.)
* Write your notes ONLY to the path given in your prompt (under the scratchpad notes folder). Your final chat reply must be SHORT (under 15 lines): the path,
  how many variables you documented, and the 5 most surprising findings. The notes file is the deliverable.
* Pronouns: use they/them for any person, never guess.

## Required format of the notes file
Start with a 5-line summary. Then sections per topic. For EVERY variable/option/behaviour give, in a compact table or bullet block:
  - Name (the label the creator sees, AND the API field/id if there is one)
  - How the creator sets it: UI control (web / iOS / Android) | API field | words in the prompt (quote the actual trigger words/phrases, EN and ES, and any other
    languages) | automatic only
  - All allowed values with a one-line plain-language meaning of each
  - Default (what happens if the creator says nothing) and WHO decides it (server default, director, policy)
  - What it changes in the finished video (be concrete: what the viewer sees/hears)
  - Limits and interactions (e.g. min/max, conflicts with other options, what overrides what, what is silently adapted, what is refused with which message)
  - Availability: always on | by plan (Free/Pro/Max) | by server switch (QA on / prod off?) | beta / experimental. Be explicit about QA vs PROD where
    stages differ (see backend/stages.json, backend/app.py, backend/cdk.context.json, backend/backend_stack.py env defaults, docs/DEPLOY.md,
    docs/REQUIREMENTS_TRACKER.csv for the go-live state). If you cannot determine prod's state, say "UNKNOWN for prod" and what file would tell.
  - Source: file:line (or doc section) for each fact, so claims can be verified.
Mark each item with one of: [LIVE] creator can use it today, [SWITCHED OFF] code exists but flag is off, [INTERNAL] automatic only, [PLANNED] only a doc/design.
Then add, at the end, two lists:
  1. "Doc vs code mismatches": where a doc says X and the code does Y (the owner is a quality reviewer; these matter).
  2. "Quality observations": inconsistencies, gaps, surprising behaviours, untested or unreachable options, silent fallbacks, anything a creator could be
     confused by or that looks like a bug. Facts only, with file:line. Do not invent.

## Useful orientation
Repo: /Users/chleiva/code/videomk. Backend python: backend/ (launcher backend/lambdas/sf_launcher.py, capabilities backend/lambdas/capabilities_api.py,
engine backend/lambdas/engine/*, shared backend/lambdas/common/*). Web: frontend/src (create flow in frontend/src/components/app/Composer.tsx,
LookPicker.tsx, MediaPicker.tsx, lib/create.ts, lib/looks.ts, SettingsPage.tsx, Editor.tsx, lib/editor.ts). iOS: mobile/ios/VideoMK. Android: mobile/android/app.
Key contract docs: docs/CREATE_API.md, docs/CREATE_OPTIONS_FLOW.md, docs/PIPELINE_V3.md, docs/ENGINE.md, docs/ELEMENTS.md, docs/DIRECTOR_CRAFT.md,
docs/PLANS.md, docs/WATERMARK.md, docs/LANGUAGES.md, docs/MUSIC.md, docs/PRESENTERS.md, docs/WHITEBOARD.md, docs/SHORT_VIDEOS.md, docs/PHOTOS.md.
Project owner memory notes are in /Users/chleiva/.claude/projects/-Users-chleiva-code-videomk/memory/ (read MEMORY.md and any file relevant to your slice:
they record owner decisions such as "never crop faces", "cartoon is experimental", "sound effects need meaning", "Polly only for speech").
Other slices run in parallel; stay inside yours but note cross-slice links in one line ("see slice X").
