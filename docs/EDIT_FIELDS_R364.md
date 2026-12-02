# R364: the person cut-out and split layout, chosen from the Create screen (typed request fields `cutout` and `layout`)

Owner task R364. Backend and web. Cost: USD 0 (no model, no AWS). No planner or writer prompt rule was added: typed fields and code only.

## Why top-level fields and not `edit`

`edit` (the typed edit intent) comes only from the request check's reading of the words; the launcher drops any `edit` in the body ("never from the body"), so a client cannot forge it. That stays. The person's explicit choice is two NEW top-level, validated enums, laid over the check's reading on the server.

## Request fields (Create, `brief` options and `credits_for`, and the quote body)

| Field | Allowed | Default | Notes |
|---|---|---|---|
| `cutout` | `off`, `key`, `person` | `off` (send nothing) | `key`: a green or blue screen keyed out (no model). `person`: cut out of any background (small segmentation model). |
| `layout` | `auto`, `split` | `auto` (send nothing) | `split`: the person's video on one side, a sketchboard that explains it on the other (landscape frame). |

* `off` / `auto` / absent: no choice. Nothing is stored or fingerprinted; the request is exactly today's. They do NOT veto what the person's words said (a request that says "cut me out" still gets it from the check's reading).
* Any other value (`"on"`, `"PERSON"`, `""`, a boolean, a list, `"split_left"`): HTTP 400 `'cutout' must be one of: off, key, person` / `'layout' must be one of: auto, split`. The same on `POST .../videos` (Create), `POST .../videos/quote`, and `POST .../videos/brief` (in `options` and in `credits_for`).
* The fields never reach the engine and are not kept in the stored request (a draft does not restore them; the video row keeps `edit_cutout_mode` as before).

## Precedence (the rule)

1. The request check's typed `edit` (inferred from the words) is the base.
2. The person's explicit `layout: "split"` and `cutout: key|person` are laid over it and WIN: `layout split` replaces an inferred `full`; a split side the words asked for (`split_right`) is kept, otherwise the left side; `cutout` replaces an inferred cut-out mode.
3. `layout: "split"` also keeps the person's recording as the video (`spine: recording`): a split layout IS the recording beside a board.
4. A `cutout` alone is only made on a split layout (chosen here or read from the words). Without one it is ignored (note `cutout_needs_split`), never charged.
5. Both apply only when the request carries a recording (a video attached, counting `declared` videos in the quote). Without one they are ignored with one plain line and never charged: Create answers 202 with `note` (key `fields_no_recording`); the quote answers 200 with `edit_note` and `edit_fields_ignored: "fields_no_recording"`. Never an error.
6. Everything after that is the existing code: `edit_split.clean_cutout` / `clean_layout`, `quote_api.edit_route` (split supplement, the `edit_cutout` line), refunds when the board or cut-out is not made, the Experimental flag.

## Pricing (unchanged)

The cut-out is its own line (`edit_cutout`, knob `cutout_credits_per_minute`); split uses the existing extra-scenes supplement (`edit_extra_scenes`). No other charge changes. Pinned: 30 s plain 10, 3 min 30, 5 min 54, 1 min from a 64 s recording 13, 4K 1 min 60.

## Price token and re-review (R340)

When a choice shaped a recording route, the price inputs carry `edit_fields` (e.g. `cutout=person;layout=split`), so the fingerprint and the price token bind to the person's choice: change Key to Person (same credits) and the token differs, so the review is asked again. With no choice the inputs and fingerprint are exactly today's. The apps must send `cutout` / `layout` in the quote body and in `credits_for` (the web does).

## Capabilities

`GET capabilities` has two new top-level objects (EN and ES titles and notes):

```json
"cutout": {"param": "cutout", "default": "off", "title": "...", "note": "...", "needs_recording": true,
           "options": [{"id": "key", "label": "Key", "note": "...", "experimental": false},
                       {"id": "person", "label": "Person", "note": "...", "experimental": true},
                       {"id": "off", "label": "Off", "note": "...", "experimental": false}]},
"layout": {"param": "layout", "default": "auto", "title": "...", "note": "...", "needs_recording": true,
           "options": [{"id": "auto", "label": "Auto", "note": "..."}, {"id": "split", "label": "Video beside the sketchboard", "note": "..."}]}
```

`options[].experimental` follows `capabilities.experimental.cutouts` (knob `experimental_cutouts`, default `person`). Show the Experimental label from that list; a server without it: Person only.

## Quote answer additions

`edit_cutout` {credits, mode, experimental, refund_if_unavailable}, `edit_extra_scenes`, `edit_route`, as already documented (R333, R360). New: `edit_fields_ignored` (a note key) with `edit_note` when a choice could not apply.

## Notes (EN/ES, composed by the server)

`fields_no_recording`: "The cut-out and the side-by-side layout need your own video, so they were not used." `cutout_needs_split`: "The cut-out is made on the side-by-side layout, so it was not used."

## For the phone agents (iOS, Android)

* Show Cut-out Off / Key / Person and the split switch only with a video attached and the sketchboard in the video (as the web sheet does); labels and Experimental from `capabilities.cutout` / `capabilities.layout`.
* Send `cutout` only when Key or Person, `layout: "split"` only when on, as top-level fields (never inside `edit`), in Create, in the review `options`, and in the quote body and `credits_for`.
* Show `note` / `edit_note` when present.

## Deploy

Lambda code only, no CDK/infra change: launcher, quote, brief, capabilities (common/edit_fields.py, edit_intent notes, i18n). Web: `MUSIC_FIELD_ON` and `EDIT_FIELDS_ON` are now true in `createV2.ts` (the Create v2 flag itself is unchanged); deploy the backend first.

Tests: `backend/tests/test_edit_fields_r364.py`, web `createV2.test.ts`, `settingsSheet.test.tsx`, `quote.test.ts`, `experimental.test.tsx`.
