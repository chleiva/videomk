# Edit video: a picture of every scene (R260, 30 Nov 2026)

Owner, first time he used Edit video on Android: "It's a good feature. I think it would help to show a preview of that scene instead of just a standard icon: just a little preview that the
customer can click and look bigger, so you know exactly what it is and you know exactly what to change."

Built on branch `edit-scene-previews`: backend and Android. NOT deployed, NOT released. iPhone and web follow the contract below. Pricing of partial re-makes is the credit calculator (R258), not this.

## What it is

Every scene of a finished video has a small JPEG (about 480 px on the long side) for the editor's list and a larger one (about 1080 px) for the enlarged view, cut from the published MP4 itself.
The scene list (`GET /users/{user}/videos/{video}/plan`, the answer the editor already loads) carries signed links to both for every scene, and where the scene sits in the published video, so an app
can also play just that scene.

### Where the pictures come from, and why

| Option | Cost | Verdict |
|---|---|---|
| One frame per scene from the final MP4 (ffmpeg seek on the file, or ranged reads of the faststart MP4 over a signed link) | about 0.2 s of compute per scene, no model | chosen: it is exactly what the viewer sees (captions and mark included), needs no new render, works for every video and every scene type |
| A still from the cached render segments | segments are `working` files that expire after 7 days | rejected: gone for any video older than a week |
| A new per-scene render of the scene | a render per scene | rejected: paid for nothing the MP4 does not already hold |
| Playing a time range of the final video instead of a picture | zero (the app already gets a signed link to the final MP4) | built as an addition: the enlarged view has a Play button that plays only that scene, muted until the sound is switched on |

A picture is also the fallback when the range cannot be played. Compute only: no model, no speech, no paid API. A video's pictures cost about 0.2 s x its scenes of function time at the finalize step's
memory (22 scenes: about 4 s of a 10 GB function, about USD 0.0007); an older video pays the same once, on the first editor open, from the editor function (1 GB).

### When they are made

* **New videos and every published edit**: in the finalize step (`engine/handlers/finalize_handler.py`, right after the final MP4 is uploaded; never for a preview; never raises). A scene the edit did not change
  keeps its files (same name); only changed scenes are cut again. Limits: at most 120 scenes and 60 s in that step; whatever is left is made lazily.
* **Older videos**: lazily, on the first `GET .../plan` after this ships (`engine/handlers/editor_get.py`): at most `MAX_PER_CALL` = 8 scenes and 12 s per request. The answer says how many are still
  pending (`posters.pending`); the app asks again 1.5 s later, at most 8 times (Android does this). Until a scene has its picture the app shows the kind icon (with a shimmer while pending).
* A video with a complete set costs one small S3 read (`scenes/index.json`) per editor load, no timeline read, no ffmpeg.

### Which frame

`engine/scene_posters.py: rel_time`: a share of the scene's length, never in the first 0.8 s (or 30 percent of a short scene) and never in the last 0.6 s (the crossfade): clip and gallery 30 percent (footage
that is moving; the first photo), photo 40 percent, cartoon 60 percent, whiteboard 75 percent, everything else 40 percent but not before the last reveal cue plus 1.3 s (a bar counting up, a list drawn in). Found by
looking at real renders: with the cue plus 0.6 s a chart was still counting up its last bar.

### Storage, lifecycle, deletion

`videos/<user>/<video>/scenes/` inside the video's own folder: `<scene id>_<signature>_s.jpg`, `_l.jpg` and `index.json`. The signature is the render cache's own fingerprint of the scene plus the video's look
(theme, captions, language, size, mark), not where the scene sits. Already covered, nothing new to add: the finished-videos lifecycle rule (`prefix videos/`, tiering), `DELETE video`
(`video_retry.clear_published` clears the whole `videos/<user>/<video>/`), and account deletion (`videos/<user>/`). Tested. No new AWS resource: the main stack is untouched except two IAM statements
(`engine_v2.py`: the editor function may `PutObject` under `videos/*/scenes/*`, the finalize function may `GetObject` `videos/*/scenes/index.json`) and the editor function's timeout (20 to 28 s, under the API
Gateway limit) and memory (512 to 1024 MB) for the lazy cut.

### Ownership and expiry

The editor's own check (`load_owned_video`): token subject, path user and the video's owner must be the same person, else 401/403, before any link is made. A manifest entry whose key is not under the video's own `scenes/` folder is never
signed. Links live 3600 s, like every other link in that answer; the file names are content-addressed, so an app caches by file name (Android does) and a new link to the same picture is a cache hit.

### After an edit

* Edited but not published (a preview, or text changed in the app): the old picture stays, the card says Edited. Posters always come from the PUBLISHED video; `posters.rev` says which revision.
* Published (`mode: final`): the finalize step makes new pictures of the changed scenes only; scenes that moved keep their picture and get new `t0`/`t1`.
* A new scene (inserted) has no picture until the publish; it shows the kind icon.

## Contract for the apps (iPhone and web: not built)

`GET /users/{user}/videos/{video}/plan` (served by `engine/handlers/editor_get.py`), additive:

```
"posters": {"rev": 3 | null, "pending": 0}      rev: the revision of the published video the pictures come from (compare with final.rev); null: none. pending: pictures still being made: ask again.
beats[i].poster (absent or null: show the kind icon):
  {"small": "https://...jpg?...", "large": "https://...jpg?...", "t0": 12.5, "t1": 21.5, "w": 1080, "h": 607}
```

* `small` about 480 px long side (the list tile), `large` about 1080 (the enlarged view); `w` and `h` are the large one's size. `t0` and `t1`: where the scene is in the published video, seconds.
* To play just the scene: `final.url` (same answer) from `t0` to `t1`, only when `posters.rev == final.rev`; otherwise show the picture only.
* Cache by the URL's path (before `?`), not the whole URL; the links change on every answer.
* While `posters.pending > 0` ask the same endpoint again after about 1.5 s (8 times at most) and merge ONLY the new `poster` fields into the beats you hold, so unsent edits are kept.
* The list: the picture takes the place of the kind icon tile (same size), the kind icon becomes a small badge on it. Tap on the picture: enlarged view with the large picture, previous and next, the narration,
  "Edit words". Accessibility: "Scene 3 of 22, photo gallery, 9 seconds, preview".
* Where the editors live: iPhone `mobile/ios/VideoMK/EditorView.swift` (list row), `EditorModel.swift` (snapshot decoding), `BeatEditorView.swift` (the scene screen "Edit words" opens), the decoder in
  `mobile/ios/Packages/VideoMKCore/Sources/VideoMKCore/APIClient.swift`; web `frontend/src/components/Editor.tsx`, `frontend/src/lib/editor.ts` (types and the plan call), `SceneForm.tsx`.

## Android (this branch)

`core/ScenePreview.kt` (`ScenePoster`, `ScenePreviews`: position, arrows, cache key, playable range, merge), `core/Editor.kt` (`EditorBeat.poster`, `EditorSnapshot.postersRev/postersPending`),
`ui/EditorViewModel.kt` (the second look, bounded), `ui/EditorScreen.kt` (`BeatRow`: tile and badge, tile is its own 64 x 48 dp button when a picture exists; the rest of the card still edits),
`ui/ScenePreviewUi.kt` (tile, shimmer, badge, the enlarged sheet, muted playback of the scene with a sound switch and no audio focus while muted). Images use the Coil loader the app already has, with
cache keys by file name. 100+ scenes: only the visible rows load, small pictures (5 to 7 KB), one memory cache. Strings in English and Spanish (`editor_preview_*`).
Debug fake server: `files/fake_posters/` (+ `files/fake_video.mp4`): the pictures are drawn by the engine's own renderer (`scripts/scene_preview_fixtures.py <dir>`), `scripts/scene-preview-shots.sh <dir> <captures>` pushes them and runs `ScenePreviewUiTest` in light, dark, 200 percent text and Spanish. Captures: `docs/media/r260/`.

## Known gaps

* The pictures of a video are those of its published revision: a scene that was only previewed shows the old picture (stated in the sheet).
* A portrait video's tile crops the picture to 64 x 44 dp (the large view shows it whole).
* A video whose `timeline_r<rev>.json` is gone (retry clears the work folder) and has no pictures yet gets no pictures until its next publish: the kind icon.
* Scenes beyond the finalize step's 120 are made lazily (the editor allows 90 scenes).
* The enlarged view's playback streams from the published MP4 (ranged reads): on a slow network it buffers; the picture is shown first.
