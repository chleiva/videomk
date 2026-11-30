# The person's media in ANY look: slice M0 (R246, 30 Nov 2026)

Branch `media-any-look-m0` (from the merged tip `df70c86`). **BUILT, NOT DEPLOYED.** Backend and tests only; no CDK, no deploy, no paid call (spend USD 0.00). Design: `docs/ONE_FLOW_PHOTOS_VIDEOS_DESIGN_2026-11-30.md` section 7 (slice M0, plus the M4 guard tests for it).

Owner (30 Nov): "The producer can produce ANY video. Maybe a video with the animated cartoons, and it's projecting that other video inside another square. ... The prompt of the user is what directs what to do with the videos or the images."

## 1. What changed

| # | Change | Where |
|---|---|---|
| 1 | **Look gate.** A look the person chose (field `look`, the old `style` / `presenter`, or words) is KEPT when photos or videos are attached. Only a deck (its own pages are the look) still turns a chosen look into `real`. | `common/look_choice.py` `resolve` (the `own_photos` reason is no longer produced), `common/looks.py` `resolve` (new `deck` argument; `media_count` no longer adapts a wish), `engine/art_direction.py` `decide` (own media no longer overrides; the photo guide the engine adds for own media is not a "serious" kind of video), `sf_launcher.py` (passes `deck` separately). |
| 2 | **Auto rule.** With no look asked, own media still gives the real look (the photo story): `art_direction.candidates` offers footage only, exactly as before; a plain "tell the story of my trip" stays a photo story. Only words ("as a cartoon", "explained by a fox", "whiteboard") or a `look` choice change it. | `engine/art_direction.py` (same Direction and the same "Made from your own photos." reason as before). |
| 3 | **Capabilities flag.** `capabilities.looks.looks_with_media: true` (ONE constant: `look_choice.CAP_FLAG_LOOKS_WITH_MEDIA`). Every look tile also says `with_photos: true` now, so already released apps that read the per-tile flag stop hiding tiles. `with_deck` is unchanged (real/auto only). | `common/look_choice.py` `capabilities`. |
| 4 | **Media slots.** `scenes/media_slot.py` (new): an element declares its slots (`Element.media`; `PLAIN` for `image`, `gallery`, `clip`); ONE generic `fill` places a beat's `media` ids into them (a photo id to a photo-capable slot, a video id to a video-capable one). `stages.overlay_media` is now that routine. The six types that always honoured `media` get exactly what they got (a 216-case equivalence test against the old code, kept in the test file). | `engine/scenes/media_slot.py`, `registry.py` (`Element.media`), `photo_layouts.py`, `presenter.py`, `engine/v3/stages.py`. |
| 5 | **Cartoon board shows the person's photo or video.** A `presenter` scene takes `photo` (P#) or `user_clip` (V#): the board becomes a SCREEN (dark bezel with a thin accent line over a shadow) at the board rectangle the stage plan already computes, the picture shown WHOLE (contain, over the screen's own mat), nothing drawn over it. A moment plays once from the scene's start (no loop, no reverse), then holds its last frame. Works in 16:9, 9:16, 1:1, 4:5, with the 4 recipes (also the hand-drawn-board recipe: the person's picture wins over a drawing). | `engine/scenes/elements/presenter.py` (`_sanitize`, `_prepare_photo`, `_prepare_moment`, `_draw_media`, `media_rect`), `engine/art_direction.py` (`_own_media`, `as_presenter`, `_enforce_cartoon`), `registry.PrepareCtx.video_assets`, `handlers/beat_handler.py` (passes the clips to `prepare`). |
| 6 | **Plan rules for a moment inside a slot** (model-free): a clip shown on a board is shown (not added again, not reported lost); an unknown id is dropped; a moment shown twice is a still frame the second time; the sound rule (section 3). | `engine/media_plan.py` (new), `engine/v3/director.py` (three small hooks). |
| 7 | **Director awareness, data not rules.** The `presenter` menu line says it takes media, generated from the element's declared slot (`media_slot.menu_note`), only when media is attached; for the cartoon look one generated sentence says where the person's media goes (`media_slot.look_note`). The request-check prompt no longer claims characters are "not for the person's own photos". | `engine/v3/prompts/menu.py`, `assemble.py`, `common/looks.py` `prompt_block`. |

Files that R243 (`one-flow-s0`) may also touch: **none of the functions it owns were edited** (`plan.py` untouched: no change to `ensure_video_clips`, `clips_missing`, the `V[1-9]` regex). The director now calls `ensure_video_clips` with the clips that are NOT in a slot and `clips_missing` the same way (`engine/v3/director.py`, three hooks marked R246): if R243 changes those calls, keep `media_plan.not_on_slots(plan, video_assets)` as the set passed in, and `plan["video_assets"] = media_plan.asset_records(video_assets)` after it (the record keys are `media_plan.ASSET_KEYS`, the same as `plan.ensure_video_clips` writes: update both if R243 adds a key). Own clip ids above V9 are accepted by the slot code (`^V\d{1,3}$`), but the planner's own `V[1-9]` check for full-frame `clip` scenes is R243's.

## 2. Rules chosen

* **Look gate:** chosen look kept with photos, with clips, with both; deck still decides; auto with media = real (photo story) unless words or a choice say otherwise. "Explainer" is not a look in this system (the looks are auto, real, whiteboard, cartoon); the real look is the explainer/photo-story look.
* **R184 (research took over a personal video):** unchanged by construction. `own = photos or video_assets` in `director.direct` still switches off web escalation, the grounding check and script extension and adds the `photo-memories` guide, whatever the look; the look gate only stops OVERRIDING a chosen look. Tested on the saved Mattia plan fixture with a chosen cartoon look (no web search, no grounding, photo guide kept) and the real-look plan of the same fixture unchanged. Letting research follow the request instead of the mere presence of media is M2 (risk R-a).
* **Fit:** the whole picture, always (no face detector exists); a screen is never cropped.
* **No text in the slot:** the heading of the beat is kept in the props (editor, fallback card) and never drawn over the picture.
* **Size:** a video slot narrower than 30 % of the frame's width shows a still frame of the moment and plays no sound. Measured on all 425 stored stage plans and the plain layouts: no board is narrower than 33.7 % (16:9) or 88 % (tall, square, 4:5), so the guard has not fired anywhere yet; it is there for new backdrops.
* **Caption band:** the screen is the board rectangle, additionally clamped above the caption band (the plain 1:1 single-character layout let the board reach 12 units into it; the screen does not).
* **Counting:** at most 2 moving slots per scene, at most 1 with sound (pure `limit_scene`); M0 has one slot per scene, so a scene is always inside the limits; the functions are there and tested for M1/M2.
* **A moment** plays once, 2.5 to 20 s; a clip longer than 20 s is shown for at most 20 s (today's clips are cut to 5 s anyway).
* **Sound (design 3.2, verified in the mixer):** `media.mix_audio` already takes `props.clip_audio` from ANY scene and ducks it under the narration (sidechain, ratio 6); a test mixes a presenter scene. Rule in `media_plan.settle`: a moment WITH SPEECH (the clip record has a transcript) keeps its own sound and nobody narrates over it: the beat's narration moves to a beat BEFORE it (the character says it while the screen holds the moment's first frame) and the moment's own beat is silent for its length; a moment with only ambient sound keeps the narration over it (ducked); a mute clip has no sound. The clip's own sound is left out whenever an effect (still, start) or a held scene is used, and when the screen is too small.
* **Silent beat of an unplaced clip in a cartoon video** (the rule that every attached clip is shown) is converted to a silent presenter beat with the moment on the board, not a full-frame clip scene.
* A cartoon or whiteboard video with photos has no music-over-silence photo intro/outro (`intro_s`/`outro_s` only for the real look): the character greets at once.

## 3. Guards and tests

`backend/tests/test_media_any_look_m0.py` (see the record in `test-evidence/`): look gate (each look with photos, clips, both; words; deck; auto rule; the flag; launcher and brief answers; request-check prompt), slot registry and generic fill (equivalence for the six types over 216 combinations; other types ignore ids; the first id for the board; generated menu lines), geometry in the four shapes for every stage backdrop and cast size and every plain layout (inside the frame, above the caption band, clear of every character, width and still rule), counting and moment guards, fit, no text in a slot, screen drawn before every figure, props, prepare (own folder only), sound rule and plan rules, a presenter scene in the mixer and the timeline, the planner end to end on recorded answers (cartoon with photos and clips in 16:9, 9:16, 1:1, 4:5; a conversation; a clip the planner left out; the saved Mattia plan with a chosen cartoon look; the real look unchanged).

Counts: the new file has 291 tests (all pass, run `media-any-look-m0-new`). The relevant suites run (`media-any-look-m0-relevant-suites`, 34 files: look choice, looks, art direction, presenters and stage plans, vector presenter, v3 schemas, prompts and director, scene elements, photos, own media, video upload, clip-led planning, formats, i18n, capabilities) gave 1,889 passed and 8 failed. The same 8 fail identically on the unmodified base `df70c86` run in the same order (1,598 passed there): `test_formats::test_landscape_pixel_identical_to_before`, three CDK tests in `test_looks`, two in `test_v3_treatment`, `test_wp8_media_intake::test_every_intake_eval_case_replays_through_the_full_scope`, and `test_own_media_only::test_the_plan_step_stamps_...` (that last one passes alone and in pairs and fails only in this long order, also on the base: order-dependent, not mine). An earlier recorded attempt of the suites with a typo (two test files that do not exist) is the first `fail` row of that label in the ledger: no test ran.

## 4. Measurements (local, free)

Final-quality render (`draft=False`, 1080p, `ss=2`) of one presenter scene on the drawn ground, laptop (16 GB, other work running, so the runs are noisy: three runs are shown), median ms per frame over 36 frames after a 4-frame warm-up (script `measure.py`, scratchpad):

| Scene | 16:9 (3 runs) | 9:16 (3 runs) |
|---|---|---|
| card with 3 points (before: no media on the board) | 55.3 / 72.8 / 55.6 | 69.8 / 74.3 / 66.2 |
| own photo on the board | 65.2 / 88.7 / 63.0 | 56.3 / 73.2 / 55.9 |
| own video moment on the board | 63.8 / 66.0 / 61.1 | 57.6 / 75.2 / 55.0 |
| (reference) full-frame own clip scene | 68.0 / 75.1 / 65.4 | |

Reading: the inset costs about +6 to +10 ms per frame in 16:9 (+10 to 15 %, one JPEG decode and one resize; the worst run +16 ms) and nothing in 9:16 (the screen is cheaper than the text card there); it is in the same range as a full-frame clip scene (the design estimated +5 to 15 %: confirmed on this machine; Lambda is about 3.3x slower per frame, so about +20 to +35 ms there, **not measured on Lambda or in 4K**). No change to chunking. Memory: one decoded frame at screen size per frame; the clip's frames are the same JPEG list a `clip` scene already holds (about 3.3 MB per second of 720p footage).

## 5. Evidence

In `docs/media/r246/` (synthetic test material made with ffmpeg and PIL, no person's media, no paid call, every JPG under 30 KB):

| File | Shows |
|---|---|
| `before_stock_empty_169.jpg`, `before_stock_empty_916.jpg` | before: the board with its points card (the stock-picture path needs the network and a stock key; not run) |
| `photo_on_board_169.jpg`, `photo_on_board_916.jpg` | a 4:3 own photo on the screen, whole, in 16:9 and 9:16 |
| `video_on_board_169_t0.jpg`, `_t2.jpg`, `video_on_board_916_t0.jpg`, `_t2.jpg` | an own video moment on the screen at 0.5 s and 2.5 s (the white square moves: it plays) |
| `video_portrait_clip_on_board_169.jpg` | a portrait clip on a landscape screen: whole, bars of the screen's mat |
| `photo_portrait_on_board_916.jpg` | a portrait photo on the wide 9:16 screen: whole, small (the 9:16 board is a wide strip above the heads) |
| `r246_photo_then_video_on_board_169.mp4` (50 KB, 6 s, 640x360, no sound) | the fox with a photo on the screen for 2 s, then a video moment for 4 s, rendered by the project's own `Renderer` |

Not verified: audio of the clip on the board in a real render (the mixer is tested with a tone on a presenter scene), a real 4K render, a real person's footage, any live model, catalog backdrops other than the three that exist on this machine (the stage-plan geometry is tested for all 425).

## 6. What is unverified without a live run

* The director's choice: whether the real model, told (by one generated menu sentence and one generated look sentence) that the `presenter` takes `media`, places the ids well and writes sensible heading-only props. The photos snippet still says "as an `image` beat" in its own words; the generated sentence tells the cartoon case where the ids go. If the live check shows the model ignoring `media` in the cartoon look, the next step is to pass the case into `photos_snippet` / `clips_snippet` (a prompt change, deliberately not made here).
* **Whiteboard (and the other looks without a slot yet):** the chosen whiteboard look is now KEPT with photos attached (tested end to end on a recorded plan: no failure, look `whiteboard`), but its boards have no picture item until M3: the photos are not pinned on the board, only the whiteboard's own rule (one real picture now and then) applies, and a photo the plan does not place can be left out. Cartoon is the look with media in M0. The apps should not promise "photos on the whiteboard" yet.
* Speech detection depends on the clip record's transcript (`speech`), which exists only when the person chose to keep the sound and the check passed.
* A character "reacting" to a moment: the line before a speech moment is the same narration; there is no model-written reaction after it in M0.
* Vector backdrops of the catalog are not on this machine (three packages): stills use the drawn ground; the stage plans (geometry) are tested for all backdrops.

## 7. What M1 / M2 need next

* **M1** (photo types over video): `photo_frame`, `gallery`, `photo_collage` (one moving tile), `chapter_card` with a video: declare a `video` kind on their `Element.media`, add a `video` branch to their draw (a frame instead of a photo in the existing rectangle) and a prepare step like `presenter._prepare_moment` (move it into `media_slot` for reuse); the fill, the guards, `media_plan.settle` and the sound rule already apply.
* **M2** (explainer inset and split screen): a second layout (text beside a slot) in 4 aspects for `bullets`, `stat`, `quote`, `checklist`, `steps`, `kinetic_text`; a two-slot split (the counting guards are ready); research that follows the REQUEST, not the presence of media (R-a), tested on the Mattia fixture before any live call.
* Apps (R242): the look picker stays enabled with media (`looks_with_media`); the client name of the flag is the one constant above.

## 8. Live check proposal (ONE, after the lead deploys; cost cap USD 1.00)

Throwaway QA user; look `cartoon`, cast `["fox", "owl"]` (a conversation), prompt "Cartoon friends watch my trip videos on a big screen and comment", 3 short CC0 clips (one with speech, one with ambient sound, one mute; 4 to 5 s each, 16:9) plus 6 public-domain photos, 16:9, 1080p, 45 s. Expected cost about USD 0.25 to 0.40 (script and look decisions about 0.12, clips analysis 3 x 0.003, photos 6 x 0.0007, speech about 0.05, render about 0.07 per 45 s at 1080p); cap USD 1.00, stop at the cap, one video, no retry loop. Check: look applied `cartoon`; the screen shows photos and the three moments; the speech moment plays with its own sound and the characters speak before and after it, never over it; the ambient moment has the narration over low sound; no clip missing; no research (`c_research` absent); the screen is inside the safe area and the whole picture is visible. Then re-run only the case that changed. Record with `record_test_run.py --manual`.

## 9. Live check result (30 Nov 2026, QA, after the merge with R243: `a36983be`)

ONE video, throwaway Max user (deleted), no retry, script `scripts/r246_live_cartoon_media.py` (derived from `r243_live_one_flow.py`; it changes no runtime knob). Video `7a30e0fe-5328-5f48-a37d-ab6415e32830` (deleted after the download). Request: `look: cartoon`, `cast: [fox, owl]`, 16:9, 1080p, 0.75 min, prompt "Cartoon friends watch my trip videos on a big screen and comment". Inputs (real, not colour bars): 6 photos of Yosemite and the Grand Canyon (Wikimedia Commons, CC0 / public domain); 3 clips of 5 to 5.5 s: V1 NASA "Space Station Astronauts Offer Holiday Greetings" (public domain, REAL speech, sound kept), V2 Madrid street music at dusk (CC0, sound kept), V3 Laiuse castle ruins (CC0, mute).

**Spend: USD 0.154** (`cost_usd` 0.0894 = script 0.0374, speech 0.0383, photos 0.0088, clip analysis 0.0049, intake 0.0001; `c_render` 0.0648). Cap USD 1.00. Wall time 187 s, 47.6 s video, 1 credit.

| Check | Result |
|---|---|
| look applied | `cartoon`, recipe `conversation`, cast fox + owl, `by: you`, `enforced: true`; `capabilities.looks.looks_with_media` was `true` on QA |
| the model placed media on presenter beats | YES: 11 beats, all `presenter`; photos P1, P2, P3, P5 and clips V2, V1, V3 on boards, chosen by the model (`media` ids), the rest by the rules; no prompt change was needed |
| screens show the photos and the three moments | yes (contact sheet): photos whole (portrait ones pillarboxed on the dark mat), the street video plays, the astronaut clip plays, the castle clip plays |
| speech moment | beat 3 is a SILENT 5.5 s beat on V1 (no caption, no narration, characters idle); the line that follows is on a still of it. Audio energy is continuous across the moment (the clip's own sound plays); I could not listen, so "nobody speaks over it" is read from the captions and the timeline, not by ear |
| ambient moment | V2 has the characters' line over it ("Ooh, a dusk by a lake!"); the clip's street music is ducked under the voice (mixer rule; not listened to either) |
| mute clip | V3: the owl talks over it ("Even I like a castle, Fox.") |
| no clip missing, accounting | 3 of 3 clips and 6 of 6 photos used; `used {photos 6, clips 3, total 9}`, `left_out 0`, no left-out line |
| no research | `c_research` absent; no web sources |
| safe area, whole picture | inside the frame, above the caption band, never behind a character; nothing cropped |

Files in `docs/media/r246/`: `r246_live_contact_sheet.jpg` (16 frames, one every 3 s), `r246_live_cartoon_media_phone.mp4` (640x360, 47.7 s, 1.4 MB), `r246_live_run.json` (plan beats, costs, inputs with licences).

What I saw that is worth a fix (not made, not a prompt change):
1. **Unused photos are read aloud by the characters.** P4 and P6 were not placed by the model, so the existing unused-photo rule (`engine/v3/stages.py` ~line 1214: "<caption>. A moment from the story.") added two beats and the fox and the owl SAY "Close-up of white frosted ridges on dark brown surface." and "A moment from the story." In the real look that rule is already a spoken caption; in the cartoon look it is worse. Smallest fix: when the look is cartoon, make those added beats silent (a short hold with the photo on the screen) or give them a line of the character's own; a data-side change in that one function.
2. A "held" talk beat after a video moment copies the moment's props and so is counted as a second use: it correctly becomes a still frame (`freeze 2.75`, the middle of the clip), where holding the moment's last frame would read better. Cosmetic.
3. The model gave the owl "Splendid, Fox." style lines with names Otto/Fox mixed ("Otto, the big screen is on!"): the model invented a name for the owl; not a media matter.

Cleanup read back: video deleted (200), clip records deleted, uploads and generation prefixes empty (0 objects), usage rows, wallet and entitlements and the Cognito user removed.

### Capacity (R243) and the cartoon case
`engine/clip_capacity.used_media` already counts a `photo` or `user_clip` prop of ANY scene, so a photo or clip on a board counts as used (tests in `tests/test_media_any_look_m0_capacity.py`; no code change was needed; also confirmed live: `used 6 photos, 3 clips`). `clip_capacity.decide` for 45 s (38.25 s of pictures) with 3 clips of 5 s and 6 photos: everything fits (21 s needed), all 3 clips and all 6 photos are kept, `photo_cap` none. With 3 clips and 60 photos: all 3 clips kept, photos capped at 23. With 10 clips of 5 s and 6 photos: 6 clips kept (the first and the last always, the rest spread), photos not capped.

## 10. Fixes after the live check (branch `media-any-look-m0-fixes`, built, not deployed)

1. **Unused photos are silent holds** (`engine/v3/stages.py` `add_unused_photos`). What it spoke before, in EVERY look: the photo's catalogue caption plus "A moment from the story." (or, for a group, "More moments from the story." plus the captions): the narrator read it in the real look too, a character in the cartoon look. Now: a silent hold of 2.5 s with the photo on screen (a gallery group of up to four, silent, 0.8 x the photos x 2.5 s capped at 8 s, only in the real look when there are more than six; a cartoon video gets one beat per photo because a character scene shows one picture); added only while they fit the length asked (the video's estimated seconds plus the hold must stay within the minutes asked; what does not fit is left out and the plan says so: `left out for the length asked ...`; the video's `left_out` count and line report it as for any left-out media); each goes where the person's order puts it: after the scene of the nearest earlier photo (else before the first later one, else before the closing scene). The test `test_photos::test_a_photo_the_writer_left_out_is_added_rather_than_dropped` now pins the silent holds.
2. **A held scene after a moment** holds the moment's LAST frame (the draw ignores any effect the copied props carry) and is neither a second use (no still frame, no repeat warning) nor given sound (`engine/media_plan.py`, `presenter._draw_media`).
3. **Order of the person's clips.** R243's live check came out V16, V1, V23, V5, V10. Causes (`engine/plan.py`): the late-clip move sorted every moved clip by attach order and dropped them in spread slots even when other clips of the person stayed behind in the first two thirds (the rules add the missing clips in a row at the end, so the first of them stayed and the rest jumped in front); an inserted clip had no regard for the clips around it; the text match could put a clip after a beat that sits on the wrong side of another clip. Now: `settle_clip_order` keeps the director's order and puts only the silent clips the rules added in attach order, moves silent clips that sit just before the late ones together with them, and never moves a clip forward past another clip; new `plan.slot_added_by_order` puts each added clip right after the nearest earlier-attached clip (else right before the first later one); `own_media.place_with_match` chooses the beat only inside that room (and drops the weakest match that would reverse two clips). Tests: 22 and 120 clips added by the rules (attach order), a director who used V16 and V5 (only the pairs the plan itself reversed are inverted), a text match that tempts V4 before V1, late clips in the director's order. The old test that pinned the old spread (`test_own_media_only::test_old_spread...`) now pins the new positions (V3 at beat 4, not beat 2). Photos follow the same rule (1.).
4. **Cast names.** Nothing was invented: the catalogue's owl IS called Otto (`presenter_policy.CAST`: Fox, Otto, Bruno, Mika, Paco, Tula) and the writer is given the names as data ("Otto (speaker id "owl": a cartoon owl professor)", `snippets.look_details`, only for a conversation). No change; a test pins the names and that they reach the prompt.
