# R352: do videos keep their capture time and place?

Owner question (1 Dec 2026): the apps read the time and place of photos; "for videos I don't see them working properly".
Short answer: videos DID keep their time (with gaps), and NEVER kept their place. Videos do carry the same kind of metadata as photos,
just in a different place (the video file's header, not EXIF). Fixed on branch `r352-video-metadata`.

## Finding, per layer (before the fix)

| Layer | Time | Place |
|---|---|---|
| iOS device | Read from the QuickTime creation date (R296), sent with the slot. Works. | **Never read.** No code looked at `com.apple.quicktime.location.ISO6709`. |
| Android device | Gallery DATE_TAKEN, else `MediaMetadataRetriever` DATE, else file name (R296). Works. | **Never read.** No `METADATA_KEY_LOCATION`, no `ACCESS_MEDIA_LOCATION`, no `setRequireOriginal`. The system Photo Picker hides the place of photos AND videos from the app unless that permission is granted and the original is requested, so photo places were probably also lost on Android 10+. |
| Web | Browsers cannot read video headers. The whole file is uploaded as is, so the server reads it. | Same: server only. |
| Upload payloads | Video slots carry `taken`, `src`, `tz`. | Video slots (`library/items` raw video and clip `video-uploads`) had **no `lat`/`lon`**; the server ignored them anyway ("Videos never carry a place" in `library_video.py`). |
| Server | ffprobe/`ffmpeg -i` read only `creation_time` (UTC). The iPhone's local time with its zone and ALL location tags were ignored. | **Never read from the container.** The planner already reads a `where` on a video asset (`timeline.item_of`), but nothing ever set it. |

Where the place was lost: (1) nobody read it on the phone, (2) the slot had no field for it, (3) the server did not read the
container, (4) the library row had no `pl/plk/cc` for videos, (5) the digest entries and moment assets never carried `where`.
Local test: the server's own steps do NOT strip it (stream copy and a default re-encode both keep `location`;
`-map_metadata -1` strips it). The phone's 5 s clip cut (iOS `ClipCutter`, re-encode) DOES drop it, so for clips the place must be read from the original BEFORE the cut (done, as the time already was).
The whole-video road (R315) uploads the original bytes, so the container tags arrive intact.

## What was fixed

Server (`backend/lambdas`):
- New `common/video_meta.py`: ISO 6709 parser (Android `location`, iPhone `com.apple.quicktime.location.ISO6709`), container tags from ffprobe JSON and from the `ffmpeg -i` text (the Lambda layer has no ffprobe), place rounded to 2 decimals (about 1 km) like photos, and the iPhone's local creation time with its offset (`com.apple.quicktime.creationdate`) turned into the library's "UTC plus zone" form, so the timeline shows the wall clock the person saw.
- `vidup_media.parse_ffprobe` and `ffmpeg_tools.parse_ffmpeg_text` return `tags`.
- `library_video_raw`: `mark_ready` stores `pl`, `plk`, `cc` (named place, key, country; coordinates never stored, same `library.place_for` as photos) so facets, search, organize and the app's `place` field work for videos; the container's zone is stored in `tz`. A slot may also carry `lat`/`lon` from the phone (`slot_place`).
- Place flows to the planner: library item to `understand_entry` to `understand_media` entries to `moment_assets` (`where`), and for clips `assets_for_plan`. Ordering and place naming are the existing photo code (`timeline.item_of`, `curate`).
- Consent hook `video_meta.allowed(user)` (marked R352 HOOK): until the r351 consent module lands it is True (photos are not gated on main yet); r351 makes it read the time-and-place consent. When it is False the server drops the video place (defense in depth). Nothing else of r351 was touched.

iPhone (`mobile/ios`): `RawProbe.place` reads the QuickTime location metadata of the ORIGINAL (before any cut), gated by the same "use photo locations" switch as photos (`PhotoMetaSettings.locations()`); `VideoWhen`, `RawItem`, `RawInit`, clip `createBody` carry `lat`/`lon` (rounded 2 decimals). The picker already uses `.current` encoding and copies the original file, so the whole-video upload is the original bytes. Switch off = never read, never sent.

Android (`mobile/android`): manifest `ACCESS_MEDIA_LOCATION`; `MediaOriginal` (`MediaStore.setRequireOriginal` when granted); the permission is asked once, before the first picker opening, only while the location switch is on, with our own explanation dialog first (EN, ES); `VideoFilmed.place` reads `METADATA_KEY_LOCATION` through the original URI; `VideoWhen`/`RawItem`/`RawInit`/clip body carry `lat`/`lon`; photos now open the original for EXIF when allowed.

## Verified here (no real phone)

- Server: invented ffmpeg videos (Android-style and iPhone-style tags, copy, re-encode, strip). 11 tests in `backend/tests/test_video_meta_r352.py`, plus the existing video/timeline/photo-meta suites: 275 passed. Files written by Apple's AVFoundation (`mdta` and `udta`/`©xyz` forms) were read correctly by the same server code.
- iOS: package tests (`VideoPlaceTests`) pass; the app builds for the iOS Simulator. The AVFoundation read (`RawProbe.place`, identical code) was run on macOS against a movie written by AVFoundation with the location and creation-date items: it returned the location. It was NOT run inside the simulator app with a picker (the simulator Photos picker cannot be driven here).
- Android: new unit tests (`VideoPlaceTest`) and the existing CaptureTime/PhotoMeta tests; the app compiles. No emulator run.

## Only a real phone can prove

1. iPhone: that the system picker's file for a video filmed with Location Services on still holds the location atom. Note iOS 17+ shows an "Options" button in the picker with a Location toggle; if the person turns location off there, iOS strips it and nothing can bring it back.
2. Android 10+: that `ACCESS_MEDIA_LOCATION` plus `setRequireOriginal` really returns the location for Photo Picker URIs (`content://media/picker/...`) of videos and photos on a real device. If a vendor picker refuses, the fallback is the document picker (`ACTION_OPEN_DOCUMENT` URIs, converted with `MediaStore.getMediaUri`); not built.
3. The first-upload prompt wording and the r351 consent default (OFF): this branch reads the existing Settings switch; r351 changes its default. After r351 merges, replace the body of `video_meta.allowed` with the real consent read.

## Left over

- On both phones the place rides with the video's time (no time = no place for a video); phones that write a location also write a time, so this is rare.
- Android 5 s clip road (retired path): place is sent in the body but the clip cut route does not read it yet (the whole-video road does).
- Server gating of the CONTAINER time by consent is not added (the old UTC container time was never gated, same as photo times today); r351 owns that rule.
- Videos already in a library keep no place; a re-read job over stored originals (header only, no model) could add it. Not run.
