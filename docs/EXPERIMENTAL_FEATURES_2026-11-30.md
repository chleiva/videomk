# Experimental features (R275, 30 Nov 2026)

Owner request: everything cartoon carries the label "Experimental" until we are 100% happy with it. People pay normal credits. We cannot guarantee the results. The terms must say so.

Status: built and unit-tested on branch `experimental-label` (from d9eb6838). Not deployed. The terms clause below is NOT in the legal pages yet.

## What is labelled and where

One word everywhere: **Experimental** (Spanish: **Experimental**). Never Beta, Preview, Test or Coming soon.

| Place | What the person sees |
|---|---|
| Style picker in Create (web popover, Android sheet, iOS sheet) | A small tag "Experimental" next to the name on the Cartoon tile. Not on Auto, Real or Whiteboard. |
| Under the picker, while Cartoon is chosen | One calm line. EN "Cartoon is experimental. Results can vary." ES "Animado es experimental. Los resultados pueden variar." It shows in the picker and under the pills on Create. |
| Details of a finished video (web Details sheet, Android Info sheet, iOS Info sheet) | The same small tag beside the look line, only when the video record says `experimental: true`. Not on the grid or the cards. |
| Screen readers | The tile is read as "Cartoon, Experimental". The details line reads the tag after the look. The calm line is a polite live region on web and Android. |

Not done on purpose: no dialog, no question, no confirmation step, no change to price or credits, no change to the planner or any prompt.

Cartoon sub-options (the Characters pill and sheet, the hand-drawn board switch) exist only inside the Cartoon look and are not offered as their own choice, so they carry no tag. The choice that carries it is the Cartoon tile.

ES wording note: the lead's line was "El estilo de dibujos es experimental. Los resultados pueden variar." That is 67 characters, over the 60 limit. The Spanish tile is called "Animado" (server string `cap.pick.cartoon`), so the line uses the tile's own name: "Animado es experimental. Los resultados pueden variar." (54 characters). If the owner prefers "dibujos", change `cap.experimental.note` in `common/i18n.py` and the same text in the app string files.

## The knob (server driven)

`experimental_looks`: a comma list of look ids (`auto`, `real`, `whiteboard`, `cartoon`). Default `cartoon`. Read like every other plans knob (`common/plans.KNOBS`, one SSM parameter, 60 second cache, a bad stored value falls back to the default).

Change it, no deploy and no app release:

```
python backend/scripts/plans_admin.py config set experimental_looks "cartoon" --stage qa
python backend/scripts/plans_admin.py config set experimental_looks "cartoon whiteboard" --stage qa   # label another look
python backend/scripts/plans_admin.py config set experimental_looks "" --stage prod                   # remove every label
python backend/scripts/plans_admin.py config reset experimental_looks --stage prod                    # back to cartoon
```

To remove the label when we are happy with cartoon: set it to an empty value. Apps and web drop the tag and the line within about a minute (capabilities cache is 60 seconds, apps refresh capabilities at start). Videos already made lose their tag too, because the flag is computed when the record is read.

### Payload

`GET /users/{id}/capabilities`:

```
"experimental": {"looks": ["cartoon"], "label": "Experimental",
                 "notes": {"cartoon": "Cartoon is experimental. Results can vary."},
                 "note": "Cartoon is experimental. Results can vary."}
```

Text follows the request language. Tiles of `looks.look.options` for a listed look also carry `"experimental": true`. With the knob empty: `looks: []`, `notes: {}`, `note: null`, and no tile flag.

Video record (`GET .../videos` items and `GET .../videos/{id}`): `"experimental": true` when the look the video got (`look.applied`) is in the list. Because it reads the planner's own record, a look picked by Auto counts. Absent otherwise, never `false`.

### Client fallback

If the field is missing (older server) or unreadable, every client uses its own bundled list `["cartoon"]`. An explicit empty list from the server means no tag. A video record without the flag shows no tag.

## Decision for the lead: read-time flag, not stamped at generate time

The brief asked to stamp the video when it is generated. The planner (engine function) does not read the plans config and has no permission for the parameter; giving it that is an infrastructure change (an IAM statement on the stack, which is near the 500 resource limit) that this task forbade. The video list and single-video functions already read the plans config (R259), so the flag is derived there from the record's own `look.applied`. Effect: taking the label off also takes it off old videos, and putting it on a new look labels old videos made in that look. If the lead wants a permanent stamp at generate time, that is a separate small change plus one IAM statement.

## Proposed terms clause (for the `legal-drafts` branch; nothing was edited under `frontend/src/data/legal/`)

Suggested place: Terms of Service, after the section on credits and payment, titled "Experimental features".

**English**

> **Experimental features.** Some features are marked "Experimental" in the app and on the website, for example the Cartoon style. We label them clearly where you choose them. They are still being improved, so the results and their quality can vary from one video to the next and may not be what you expected. Experimental features use credits at the normal price. If a video fails to be made, you are not charged for it. We may change, limit or withdraw an experimental feature at any time. Nothing in this section limits any right you have under the law, including consumer protection law.

**Español**

> **Funciones experimentales.** Algunas funciones están marcadas como "Experimental" en la app y en el sitio web, por ejemplo el estilo Animado. Las marcamos con claridad donde las eliges. Todavía las estamos mejorando, así que los resultados y su calidad pueden variar de un video a otro y pueden no ser lo que esperabas. Las funciones experimentales usan créditos al precio normal. Si un video no se llega a hacer, no se te cobra. Podemos cambiar, limitar o retirar una función experimental en cualquier momento. Nada de esta sección limita ningún derecho que tengas por ley, incluida la ley de protección del consumidor.

Drafting notes for the lead and the reviewer:

- It describes the feature honestly and says it is labelled where chosen, that results vary, that normal credits apply and that it may change or be withdrawn.
- It does not say "no refunds" or "no guarantee of any kind". The statutory rights line keeps it safe where consumer law cannot be waived.
- "A video that fails to be made is not charged" is how the product works today (failed videos are refunded). Keep the sentence only while that stays true.
- If the Spanish tile name changes from "Animado", change the example in the Spanish text.
- Legal review is still the owner's call; this is a draft, not legal advice.

## Tests

- Backend `backend/tests/test_experimental_r275.py` (knob default, list, empty, bad value, default not shared; capabilities payload and tile flag; empty = no labels; label changes nothing else in the picker; a broken read never stops the picker; line length and banned words; record flag, including a look picked by Auto; single-video answer). Also `test_i18n.py` (the capabilities golden now excludes `experimental`).
- Web `frontend/src/components/app/experimental.test.tsx`.
- Android `ExperimentalTest.kt` (parse, fallback, empty, junk, strings, spoken text, video flag, request unchanged), with `LookTest`, `CreateTest`, `LocalizationTest`, `StringsGuardTest`.
- iOS `ExperimentalLooksTests.swift` (same cases), plus `scripts/check_strings.py` (the word "Experimental" is allowed to be the same in both languages) and `check_literals.py`.
- Run through `scripts/record_test_run.py`; records are in `test-evidence/`.

## Not verified

- No screenshot of the picker on any device. iOS: the app built for the simulator, but the debug sign-in through `simctl` did not start a session, so only the sign-in screen rendered. Android: no emulator run. Web: no browser run (static markup tests only). Colour contrast of the tag was not measured: it reuses each client's existing tonal tag (primary on primary container on Android and iOS, secondary text on surface 2 on web), which the design systems already use for plan tags.
- The Details tag on web (`WatchPage`) has no render test; the other three details tags are covered by the record parsing tests only, not by view tests.
- `list_videos` was changed with one line and has no handler test (no existing harness); `get_video` is tested.
- Old Android menu path (a server with no look picker): no tag is drawn there.
- Pre-existing failures seen and not caused here: `tests/test_plans.py` (2 tests) and `tests/test_looks.py` (3 CDK stack tests) fail on the base commit too.
