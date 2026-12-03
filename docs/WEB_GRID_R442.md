# R442: the Videos grid showed no pictures and a video would not open (3 December 2026)

Owner screenshots, about 16:30 UTC on 3 Dec 2026: on `app.videomk.com/generations` every card was a plain purple gradient with a play icon, the "making" banner had empty film-strip tiles frozen at "Scene 1 of 31", and opening "El legado de los tres oros: El asedio de Pucela" (0:42, 9:16) said "Couldn't load this video. Try again" in a wide 16:9 pane.

Labels: **[measured]** an answer from a tool; **[code]** read or changed in the repo. Cost of this investigation: USD 0 (no video made, no model, speech or render call; only read calls with the R438 QA test account, and read-only status reads of QA table rows).

## 1. Root cause: not the pictures, not the files, not the player. The web build was switched to the production back end while this browser still held a QA session.

| Fact | Evidence |
|---|---|
| The live web app now talks to production, not QA. | [measured] `https://app.videomk.com/_astro/config.DCt4fq4c.js` (last-modified Thu 3 Dec 16:27:37 GMT) has `PUBLIC_API_BASE: https://backend.videomk.com`, `PUBLIC_AUTH_DOMAIN: https://login.videomk.com`, client `3cso41rg3c5sdsmirgis0e13a1`. The QA-built config of 1 Dec (`config.teipuH8n.js`) is no longer referenced by any page. `backend.videomk.com` is the custom domain of REST API `4a7hmr33ek`, stage `prod` of stack `videomk-prod` (own Cognito pool `eu-west-1_aMcJ8a2Rm`, own VideosTable). `docs/WEB_LIVE_2026-12-01.md` is therefore out of date. |
| The owner's data is in the QA stack. | [measured] The Pucela row (9:16, 42 s, created 16:07:57Z) and the 7 minute banner video (created 16:26:02Z, 31 scenes) are in `videomk-qa-VideosTable`. |
| A QA token is refused by the production API. | [measured] QA test-account token against `https://backend.videomk.com/users/<id>/videos`, `/wallet`, `/ai-consent`: HTTP 401 each. |
| The page kept showing the QA cards anyway. | [code] `useVideos` starts from `sessionStorage["vmk_tasks"]` (the list as last seen) and, when the first reload fails, "keeps showing what we have". Pictures (`thumbs`) and the film-strip pictures are filled only by a successful reload, and the cache strips scene links, so every card was a gradient and the banner tiles were empty. The banner stayed on "Scene 1 of 31" because no poll ever succeeded: the same video is `COMPLETE` in the QA table now. |
| The video page failed for the same reason. | [code] `WatchPage` asks `GET /users/<id>/videos/<id>`; a 401 is `!r.ok`, so `view.state = "error"` and the pane says "Couldn't load this video". The pane was 16:9 because `.watch-state` was a fixed 16:9 box (the player takes its shape from the file's pixels, which it never got to read). |
| Reproduction on the live site. | [measured] Playwright (installed Chrome) on `https://app.videomk.com` with the QA test account's tokens and a cached two-card list: cards 2, picture images 0; `/watch?id=<9:16 video>` says "Couldn't load this video / Try again" in a 668x376 pane; network log: 401 on `/videos`, `/videos/<id>`, `/wallet`, `/ai-consent`. Script in the session scratchpad (`r442/repro.mjs`). |

## 2. What was ruled out (all with the QA stack and the QA test account) [measured]

* The list API sends pictures. `GET /users/<id>/videos` items have `preview_gif_url` (presigned, 3600 s, `image/gif`, `access-control-allow-origin: *`, 200 to 1.4 MB), `cover_url` (`image/jpeg`) and `video_url` (`video/mp4`); every link answers 206 on a range request. The web reads `video_id`, `preview_gif_url`, `cover_url` correctly (`normalizeItem`).
* The CSP of the app site allows it. `curl -I https://app.videomk.com/...`: `img-src 'self' data: blob: https:`, `media-src 'self' blob: https:`, `connect-src` includes `https://*.s3.eu-west-1.amazonaws.com` and `https://*.execute-api.eu-west-1.amazonaws.com`. `backend/app_site_stack.py` is the source.
* The web app built against QA with the test account works. Local dev server on port 4442 (`PUBLIC_*` of QA), real Chrome: both cards show their GIF (320 px wide, complete), no 4xx/5xx, and the player on a QA video reaches `readyState 4`, 1920x1080, no media error.
* The Pucela video is not a render problem. Its QA row: `status COMPLETE`, `aspect 9:16`, `duration_s 42`, `edit_state READY`, `resolution 1080p`, planner v3, no failure fields. S3 (HEAD only): `r1.mp4` 14,764,282 bytes `video/mp4`, `r1.gif` 1,407,691 bytes, `r1_poster.jpg` 155,989 bytes, `r1_poster_og.jpg` 96,560 bytes, `plan_r1.json` 11,315 bytes: all present. The two older Pucela videos in the same account (16:9) are also complete with all files. Nothing is broken on the render or storage side.
* The 7 minute video: the banner's scene pictures exist on the server side while it runs (`making_thumbs` held 8 of 31 scenes before it finished, stored under `generation/v2/<video>/thumbs/`). It is now `COMPLETE`.

## 3. What was changed (web only, no backend change, no deploy)

| Change | Where |
|---|---|
| A token issued to another app client (`aud` of the id token differs from this build's client id) is never sent: the session is cleared and the person is sent to sign in. `signOut()` also clears the cached video list. A token without `aud` (older test sessions) is trusted as before. | `frontend/src/lib/auth.ts`: `tokensAreForeign`, `getTokensIfAvailable`, `signOut` |
| `authedCall`: a 401 forces ONE token refresh and repeats the call; a session that cannot be renewed goes to sign-in (never a ghost screen); offline stays a connection problem. Used by the Videos list and the video page. | `lib/auth.ts`, `components/app/useVideos.ts`, `components/WatchPage.tsx` |
| Pictures on a card: the first link, then the list's current GIF link, then the designed cover (`cover_url`), then the gradient. A cached card (no fresh thumbnail yet) shows its own link instead of a bare gradient. | `components/ui.tsx` (`Thumb`), `components/app/VideosPage.tsx` |
| The loading and "Couldn't load this video" pane takes the video's own shape from the list (`aspect`), like the player and the editor stage (W0). A 9:16 video is a tall narrow box; an unknown shape stays 16:9. The making state keeps its wide layout. | `WatchPage.tsx`, `lib/player.ts` (`aspectRatioOf`), `styles/app.css` (`.watch-state.is-shaped`) |

Not done on purpose: `GET /videos/{id}` does not return `aspect`, so a cold deep link to a 9:16 video shows the wide pane until the player knows the pixels. Adding `aspect` to `lambdas/get_video.py` is a one-line, safe change; it needs a QA deploy and was left out of this round.

## 4. Tests and evidence

* `frontend/src/lib/authForeign.test.ts` (6 tests: foreign `aud`, cache cleared, 401 then refresh then repeat with the new header, a 401 that cannot be renewed goes to sign-in), `frontend/src/lib/player.test.ts` (`aspectRatioOf`), existing `capsAuth.test.ts` still green.
* Real browser, `frontend/scripts/check-videos-grid-r442.mjs`: 10 mocked checks (another sign-in's session goes to sign-in and sends no token; 401 refreshes once and the grid appears; picture fallback gif, cover, none; 9:16 error pane has ratio 0.5625 and Try again asks the server again; unknown shape stays 16:9) plus 3 real-account checks with `TOKENS_FILE` (every card has its picture, the player gets a frame, no 4xx/5xx): 13 of 13.
* Full frontend vitest: 1450 passed, 1 failed, 1 unhandled error, both older and unrelated (`catalog.test.ts` key `share.title`, `leaveGuard.test.ts` beforeunload).

## 5. For the owner and the lead

1. The live web app is on the production back end since 16:27 UTC. The QA videos the owner sees on the phone are not in that account. After this fix, the first visit asks to sign in again (production sign-in); the Videos page there starts empty. If the owner expects his QA videos on the web, the lead must decide between pointing `app.videomk.com` back at QA or moving data; this is not a web-code question. Who deployed at 16:27 is not recorded here.
2. Anyone still holding a QA session in a browser tab will, with the fixed build, be sent to sign in instead of seeing a frozen list.
3. Not deployed: the fix is on `main` only after merge; `app.videomk.com` was not touched (another agent owns the web switch).
