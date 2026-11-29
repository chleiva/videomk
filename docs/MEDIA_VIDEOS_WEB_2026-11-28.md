# Videos in My media on the web (R185), built 2026-11-28

> R186 (29 Nov): the Add flow and the viewer below are replaced by `docs/MEDIA_VIDEOS_RAW_WEB_2026-11-29.md` (raw videos, no questions at add, bulk queue).

Branch `media-videos-web`, `frontend/` and docs only, not published. Contract and UX brief: `docs/MEDIA_VIDEOS_2026-11-28.md` (sections 7 and 11). Clip pipeline reused as it is: `docs/VIDEO_UPLOAD_WEB_2026-11-28.md`.

## What the person gets
- **Filter**: under the search bar a radiogroup `All | Photos | Videos` with counts (1.2k above 999), arrows/Home/End select, one tab stop, sticky under the search bar (the month headers stick right under it). The choice is kept for the **session** (`sessionStorage`; the brief says "per device", the task said "per session"). Counts come from `summary.counts`, and from `search.counts` or `items?counts=1` while searching or filtering. The year/place/collection chips are now plain toggles (the old "All" chip is gone: it clashed with the new All).
- **Always `kind`**: every list, search and picker call sends `kind=photo|video|all` (`listQueryString`, `searchLibrary`); tested.
- **Add**: one "Add" button. With videos on offer it opens a menu Photos / Videos; `summary.videos.enabled` false, no clip address in `capabilities.video_upload`, or paused: no Videos item (a plain "Add photos" button; the Videos empty state says it is paused); `can_add` false, plan, no clips left today, no space: the item stays, disabled, with the limit line (`library_videos_full` and `storage_full` as the server words them, `video_upload_plan`, quota).
- **Pick**: `ClipSheet` reused as is (type and size pre-checks, 5 s notice, ONE sound question for the whole batch with a per-row override, local cut with MediaRecorder over the size limit), `context="media"` swaps the Create-only lines. Files dropped or pasted on the page go the same way. At most as many as the library and today's clips allow.
- **Adding**: `VideoAdder` (lib/mediaVideos.ts) wraps `ClipUploader`: when a clip is `ready` it calls `POST /library/items {clip_id}` (once; `duplicate` counts as added), reloads the list, then the tile goes. Tiles appear at once with the device poster; ONE word, "Adding"; a ring with the percent only while bytes move, a soft sweep while preparing; a failed one shows a retry mark (or a warning when it cannot be retried), the line under says why in the server's words for limits, Try again / Remove. A polite live region says "Adding 2 videos…" then "1 video added".
- **Tiles**: poster, 28 px play badge, `0:04` chip, speaker only when the sound was kept. Hover (mouse, after 350 ms), a touch hold (480 ms) or the visible **Preview** button play the stored copy muted and looping inside the tile (signed link cached 8 min per id). Reduced motion or data-saver: nothing plays by itself; the Preview button still does. Enter opens, Space selects.
- **Viewer**: the signed mp4 with the browser's controls, loop, muted unless the sound was kept (see "Not verified"), one-line description, "What happens" (per-second lines, collapsed), facts (length, size, sound, date, collections), actions Use in a video / Add to collection / Delete. Arrow keys move between items but not while the player has focus.
- **Multi-select across kinds**, delete says "Delete 3 photos and 1 video?" (one `POST /library/items/delete`), "Make a video" shows how many videos fit (`capabilities.video_upload.clips_per_video`), over it the button is disabled with the reason and "See plans" only when `can_upgrade`.
- **Create**: the hand-off and the picker carry `kind`; a library video counts as a clip of the video (not a photo, no clip of today), goes in `library_media` with the photos, and the request check (`/videos/brief`) carries the video ids as `library_media`. A clip uploaded in Create shows **Keep in my media** (POST `/library/items`), then "In My media"; a file the server says is already kept shows "In My media" at once.
- **Empty states** per filter (No videos yet + "Videos keep their first 5 seconds." + Add a video; No photos yet; no match per filter), search shows both kinds respecting the filter.

## Wording gate
No video string says check, scan, verify, safe, safety, review or moderation, EN and ES: `clips.test.tsx` "wording gate: videos in My media" covers every `media.*` and `upload.*` key and every sentence made for a failure or a limit.

## Tests and looks
- `npm test` (vitest): `lib/mediaVideos.test.ts`, `lib/libraryVideos.test.ts`, `components/app/mediaVideos.test.tsx`, plus the extended gate.
- Browser checks against a mocked API: `docs/web_2026/src/check_media_videos.mjs` (25 checks: kind on every call, keyboard, remembered filter, hover and reduced motion, the Add gate, the whole add path to `POST /library/items`, delete numbers, Create `library_media` and brief, Keep in my media). Screenshots: `docs/web_2026/src/shoot_media_videos.mjs` (light/dark, 320/390/820/1440, EN/ES) into `~/Downloads/videomk-looks/web/media-videos/`. Mock data: `media_videos_mock.mjs`.

## Not verified
- No run against the real QA backend (creating a QA test user was not allowed in this session): the live field names (`lines`, `kept`, `library_id`, `item` shapes) are read leniently from the contract and only checked against the mock.
- The stored mp4 is silent (the sound is a separate m4a the API does not link), so the viewer cannot play kept sound; it says "Sound kept" and plays the silent copy.
- Real phone clips and long files, Safari/Firefox, touch long-press on a real device, a screen reader pass.
