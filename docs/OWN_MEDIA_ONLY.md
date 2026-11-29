# Own media only, and the order of a person's clips (R193, R194; built 29 Nov 2026)

Owner request (29 Nov): a video made from the person's own phone videos and photos brought completely random stock pictures (a Chinese tourist train credited to Unsplash, unrelated to the fun fair
in the footage), and the scene that talks about a clip came 30 seconds away from the clip. This document covers the two fixes: R193 (order) and R194 (the choice "only my media").
Everything here is deterministic: no model call, no stock call, no cost. The prompts of the engine (`engine/prompts`, `engine/v3/prompts`) were NOT changed.

## 1. R193: why the text about the green car came long after the footage

QA video "Mattia at Winter Wonderland London: One Pound In" (9:16, 63 s, planner v3, treatment off), made from 6 own clips (V1..V6, 2.3 to 5 s):

1. The request needed facts (ticket price, dates), so research ran in web mode. Web mode means "current events": stock footage is off (`allow_clips = False`), and `engine/v3/prompts/menu.py`
   removed `clip` from the scene menu **even though the person's own clips can only be placed as `clip` beats** (`media: ["V3"]`).
2. The model therefore wrote its beats over `image` scenes (stock queries such as "child green kiddie car ride") whose narration describes the clips ("Car number 86 goes full speed ahead!"),
   and placed no clip.
3. `plan.ensure_video_clips` never drops a clip: all six were added as **silent** beats at the end (hold = the clip's own length: 5.0, 3.85, 2.5, 5.0, 3.8, 5.0 s), and `settle_clip_order` then spread the
   four that sat in the last third over slots 1, 2, 4, 5 of the first two thirds (V1 and V2 stayed at the end). Beat order in the saved plan: stat (0 s), **V3 clip (5.0 s, "about 0:07")**, V4,
   stock image "gold poles", V5, V6, stock image "wet wander", **"Car number 86" (28.7 s, the stock image found no photo, so the scene became the text card "Child in green car number 86")**,
   cabin, fence, train (a stock photo "Yue WU / Unsplash"), V1, V2.
   The words about each clip and the clip were six beats and 20 to 25 seconds apart, and the image beats between them were stock photographs of other things.

Fixes (both deterministic):

* **The menu keeps `clip` when the person has own clips**, whatever the stock-footage setting (`menu._lines`: `if not case.clips and not case.video_clips`). The model can now place a clip beside the
  words that talk about it, which is the real fix. If it still picks a stock clip beat, the existing rules turn it into an image (current events) as before.
* **A clip the rules have to add goes next to the beat that talks about it** (`own_media.place_with_match`, called by `plan.ensure_video_clips`): the words of the clip's description (overall line plus
  the second-by-second lines) are matched with the words of each narrated beat (narration, alt, search query), rarer words weigh more (one over the number of clips and beats that use the word), the best
  pairs are taken one by one, and the clip is put right after its beat (just before it when that beat is the closing one). Below a score of 1.0 the clip keeps the old place (before the last third).
  On the saved plan all six clips land next to their words (tests: `tests/test_own_media_only.py`, fixture `tests/fixtures/own_media/fun_fair_plan.json`).

It is the model's choice (not a code bug) that the narration was written over stock images; the guard above only fixes where the footage goes. A prompt change would be the next lever (the clip
snippet already says "use EVERY clip once, as a `clip` beat"), not made here by the owner's rule.

## 2. R194: the choice "Only use my media"

### API

`POST /users/{user}/videos` accepts `own_media_only` (boolean). Absent = today's behaviour (nothing is written). `false` is the same as absent. Anything but a boolean is a 400.

* In the workflow input and `request_json` (so "Try again" repeats it), on the video item (`own_media_only: true`, only when set), in the stored plan (`plan.own_media_only: true`).
* `GET .../videos/{id}` returns `own_media_only: true` only when set.
* Default: if the request does not say, the person's flag `own_media_only_default` (FLAGS_TABLE, admin-written like `planner`) or the stack default `OWN_MEDIA_ONLY_DEFAULT=1` turns it on **when the
  request has at least one own photo or clip**; both are off unless set. An explicit `false` always wins. (`common/own_media_only.py`; a user-writable Settings endpoint does not exist yet, so the
  clients should keep the default themselves and send the field.)
* Credits and cost are unchanged: a video costs the same credits; no stock fetch happens, so `c_stock` stays 0.

### What the engine does when it is on

| Step | What |
|---|---|
| Menu (planner v3) | `Case.own_only`: no stock photographs and no stock footage on the scene menu: `image`, `gallery` and `annotated_image` go (they stay when the person has own photos, which they need), `clip` stays for own clips. A menu subset, no new prose. |
| Assembly | the image budget is not applied (`max_images=None`) so stock beats the model still wrote reach the next step instead of becoming empty text cards. |
| Conversion (`own_media.convert`, v3 and v2 directors, before `ensure_video_clips`) | every beat whose picture is a stock photograph, gallery, stock clip or annotated photograph becomes the person's own picture: 1) the best-fitting own picture that is not used yet (words of the beat against the clip description / photo caption), 2) else the best fit among all of them (a clip shown again is shown differently, see below), 3) else the least used one, in turn. Narration, order and timing stay. Nothing own at all: a text card. A beat that is already text, a chart, a diagram or a stat is not touched. |
| Beat stage | `plan.own_media_only` makes `make_photo`, `make_gallery` and `make_clip` search nothing (no Unsplash, Pexels, Pixabay, Openverse, catalog, on-demand image or clip), also for a candidate picked in the editor and for an own clip that cannot be read; the scene falls back to the existing "no photo, text card". The elements that fetch a stock photograph (`annotated_image`, `presenter` picture) are not prepared. |
| Research | unchanged: facts may still be searched on the web. The option is only about pictures. |

## 3. What exists for the person's clips (render pipeline inventory)

| Effect | Before | Now |
|---|---|---|
| Cut / shorter: show only the first part | exists: the scene lasts as long as the narration, so a longer clip is cut at its end; only the first 5 s of an upload are ever used (`vidup.USED_SECONDS`) | same |
| Hold the last frame | exists: footage shorter than the scene holds its last frame | same |
| Placement `fill` / `fit` (blurred copy) / `card`, slow push-in | exists (`vidup.settle_fit`, `draw_clip`) | same |
| Own sound under the narration | exists (`clip_audio`) | dropped when an effect below is on (it would not match the picture) |
| Start later in the clip | missing | `start` (seconds, 0 to 5) on the clip scene |
| Single frame (freeze frame) at a time | missing | `freeze` (seconds, 0 to 5) |
| Reuse of the same clip in another beat | missing: a repeated clip became stock footage | allowed with `own_media_only`; the engine shows the 2nd, 3rd, 4th appearance as a still frame at 50 %, 20 %, 80 % of the clip, later ones backwards |
| Backwards | missing | `reverse` (true): from `start` to the end of the clip |
| Repeat / loop | missing (the code said "never looped") | `loop` (true): repeats until the scene ends |

All four new ones are frame-index choices over the clip's decoded frames (`engine/clips.ClipFrames` keeps every frame of the at most 5 s normalised copy in memory with random access), so they cost no
ffmpeg step, no extra storage and no money, and the longest effect is bounded by the clip itself (5 s). They are optional props of a `clip` scene with `user_clip` (`engine/own_media.clip_fx`,
sanitised in `plan.sanitize_props`, carried by `timeline`, drawn by `draw_clip` through `own_media.clip_frame_index`). The planner prompts do not mention them: only the deterministic
conversion sets them (a model could be taught later, a prompt change for the lead to decide). Without any of the props the render is exactly what it was.

## 4. What the clients must add

* Create Options sheet: a toggle **"Only use my media"** (off: **"Add stock photos and clips"**). Default **on** when the person has attached any photo or video, off otherwise; send
  `own_media_only: true` or `false` explicitly (an explicit `false` beats any server default). Hide the toggle when nothing is attached. Short helper line: "Extra pictures from open libraries are not
  added. Your clips and photos may repeat as still frames."
* Settings: a default "Only use my media when I attach something" (stored by the client until a server setting exists; the server flag `own_media_only_default` is the safety net).
* Show the state on the video (get_video `own_media_only`), keep it for "Try again" (the server does).

## 5. Tests

`backend/tests/test_own_media_only.py` (deterministic, USD 0.00): the saved plan as fixture (order before and after), menu with and without own clips, the case flag, the conversion (clips by words,
photos by caption, reuse effects, text cards when nothing is attached), the effect props through sanitising, timeline and the frame index, `draw_clip` picking the frames, no stock call of any kind
in the beat stage, the request field (valid, invalid, resolution of the default), get_video, the plan step stamping the plan and the item, v2 director conversion, v3 assembly.

Known: `tests/test_v3_director.py::test_v2_files_are_byte_identical_to_the_commit_wp3_started_from` compares `plan.py` and `director.py` with the merge-base of the branch, so it fails on any branch
that edits those two files (the clip-led planning commit did the same). The changes here are inert without the option (and the clip placement only moves a rule-added clip).

## 6. Clients built (29 Nov 2026, branch `options-build`, R194 client part)
Android and iOS: the toggle "Only use my media" (ES "Usar solo mis medios") is the first row of Create Options, shown only when the person's own photos, clips or library items are attached (a presentation does not count, and it replaces the Presentation row), on by default; the last explicit choice is kept on the phone and is the next default. The request always carries `own_media_only` true or false when the toggle was shown and nothing when it was not. Off-state line: "Add stock photos and clips". Web has no toggle yet. "Edit and send again" brings back the library items (with the 5 seconds and sound chosen), the ready clips and, for a request that failed before upload finished, the photos still in memory; an item the server no longer has is left out with one line, a question that cannot be answered keeps the item. The memory lasts for the app session only.
