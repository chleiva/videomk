# Share as a link, watch only (R349), 1 Dec 2026

Owner's decision, 1 Dec 2026: "Share as a LINK to a video on our server instead of only sending the file. (1) When the person shares the link they must know they are sharing the video with ANYONE who has the link. (2) Anyone watching by the link must NOT be able to download the video. (3) At any point the person must be able to REVOKE the link." Download stays available to the owner as a separate option. The Share button offers: **Share link** (default), **Share video file**, **Download** (owner only).

Branch `r349-share-link`. Nothing is deployed, no app build was made, no live call was made (USD 0).

## 1. Audit: what existed before R349

Read from the code at `origin/main` (03d20dcc). Sources: `backend/share_stack.py`, `backend/lambdas/share/*`, `backend/lambdas/common/share_revoke.py`, `frontend/src/lib/share.ts`, `frontend/src/components/WatchPage.tsx`, `mobile/ios/VideoMK/VideoDetailView.swift`, `mobile/android/.../VideoDetailScreen.kt`, `frontend/src/data/legal/{privacy,terms}.ts`, `docs/SHARE_PREVIEWS_2026-11-28.md`, `docs/WATERMARK.md`.

**What a share link was.** `https://<share host>/<token>`, token = 128 random bits (22 URL-safe characters, `secrets.token_urlsafe(16)`), one link per video. `POST .../videos/{id}/share` COPIED the finished MP4 and the two cover JPEGs into a private bucket under `<token>/` and wrote a static `index.html` there. CloudFront (Origin Access Control, HTTPS only, CSP, `X-Robots-Tag: noindex`) served that bucket; a CloudFront Function mapped `/<token>` to `/<token>/index.html`. The page was rendered once at share time (no JavaScript).

**How the page played the video.** A plain `<video controls src="https://<host>/<token>/video.mp4">`: a **direct, permanent, public MP4 address** next to the page, the same for everyone, with no signature and no expiry. Not guessable without the token, but anyone who can open the page has the file address. It can be downloaded with a right click, the browser's own overflow menu, `curl`, or by anyone the address is forwarded to. There was nothing to stop it.

**Revoke and expiry.** `DELETE .../share` deleted the four objects, cleared the row and asked CloudFront to invalidate `/<token>` and `/<token>/*` (a failed invalidation was only logged). Sharing again made a new token. Video delete and account delete also revoked (R-weekly-and-deletion, strict mode). **No expiry** and no owner-visible list. Real revoke delay: S3 objects gone at once, but CloudFront edges and browsers kept copies: page `max-age=300`, video `max-age=3600`, so a revoked video could keep playing from an edge or a browser for up to about an hour, and longer if an invalidation failed (the distribution used the managed `CachingOptimized` policy).

**Preview (OG) tags.** Title (escaped, 90 characters), description (first paragraph of the video's description, links removed, 200 characters), `og:image` 1200x630 designed cover (a still, never the file), `twitter:card summary_large_image`, canonical, `og:locale`, `robots noindex`, `no-referrer`. No `og:video`. Nothing personal (no user id, email or video id) on the page.

**What the Share button sent, per platform.**

| Platform | Before R349 |
|---|---|
| Web | **Share** button: `navigator.share({url})` of the video's *presigned S3 address* (valid about 1 hour; it contains the owner's user id and the video id in its path, cannot be revoked, and is a direct download). The More menu had "Share link with preview" and "Stop sharing the link", **hidden unless `PUBLIC_SHARE_API_BASE` was set at build time (the production web build did not set it; docs/WEBSITE_AUDIT W03)**. |
| iOS | `ShareLink(SharedVideo)`: downloads the MP4 and hands the **file** to the system sheet. No link, no share-service address in the app. |
| Android | `shareVideo()`: downloads the MP4, `ACTION_SEND` of the **file** through FileProvider. No link, no share-service address in the app. |

**Watermark and credit rules for shared videos.** The watermark is drawn into the delivered MP4 by the final render stage (`engine/final_stage.py`, docs/WATERMARK.md), forced for free plans, so any copy or stream of that file carries it; the share copy was a byte copy of `video_uri`. Stock-media credits are burned into the video's credit line and listed in the video's description; the share page showed only the first paragraph of the description (the credit list was not on the page).

**Privacy gaps found.**

1. A permanent public MP4 address on the share page: anyone could download the video. Violates rule 2.
2. Revocation was not immediate: edge and browser caches of up to about 1 hour (longer if an invalidation failed). Violates rule 3 in spirit.
3. No warning before a link existed. The only wording was a toast after copying (web) and a sentence in the Privacy page. Violates rule 1.
4. The web **Share** button shared a presigned S3 address: a direct download for an hour, not revocable, and it leaks the user id and the video id (they are in the S3 key).
5. iOS and Android had no way to make a link, and no way to see or turn one off.
6. No owner-visible state of the link ("is this video shared right now?") in any app.
7. The report form checked "is it shared" by looking for `index.html` in the bucket (fine then, replaced now).
8. Privacy and Terms text said recipients "can watch" and "may copy" without saying what a link does or that it can be turned off in the apps.
9. No rate limit or abuse protection in front of the pages (guessing a 128-bit token is not realistic; a flood of requests was only limited by CloudFront itself).
10. A link made before R349 (a static copy) still exists on QA if any was made: see "Links made before R349" below.

## 2. What R349 built

### 2.1 The link and its record

* One row per link in a new DynamoDB table in the share stack (`LinksTable`, key `token`): `token`, `video_id`, `user_id`, `created_at`, `revoked`, `revoked_at`, optional `expires_at`, `notice` (version of the warning the owner saw), `ttl` (set only when revoked: the row is removed 30 days later).
* Token: 128 random bits (22 characters), never derived from the video id or the user id (tested). A malformed token is refused before any table is read.
* **One active link per video.** `POST` with a live link returns it unchanged (a double tap changes nothing). `POST {"replace": true}` turns the old link off first (the old address is dead before the new one exists) and makes a new one. After a turn-off, `POST` makes a NEW address; the old one stays dead.
* **The warning is enforced by the server too.** Creating (or replacing) a link requires `{"notice": "v1"}` in the body, the version of the warning the app showed; without it the answer is `400 notice_required` and nothing is created. A client that forgets the warning cannot make a public link.
* The video row keeps the current token (`share_token`), so a deleted video or account takes its link with it: the watch function checks the row on every request (exists, same owner, names this token, COMPLETE).

### 2.2 The owner's API (JWT, owner only)

`POST | GET | DELETE /users/{user_id}/videos/{video_id}/share` (same routes as before).

| Call | Answer |
|---|---|
| `POST` `{notice:"v1"}` | `200 {shared:true, token, url, created_at, notice}`; `400 notice_required`; `404 not_found` (not your video); `409 not_ready` |
| `GET` | `200 {shared:true, ...}` or `{shared:false}`; `404` for another person's video |
| `DELETE` | `200 {shared:false, was_shared}`. Order: record marked revoked FIRST (that alone kills every request), then the row forgets the token, then the two stills are deleted and the CDN told. If a later step fails the link is already dead and the error is raised so the app can say so; repeating is safe. |

Ownership: the JWT `sub` must equal the path user and own the row; another person's video answers 404 (not 403) on every call; a body that names another user, video or token is ignored (tested). Only files inside `videos/<user>/<video>/` are ever referenced, so a tampered row cannot point the link at anything else.

### 2.3 The public side: watch without download

A new public function `videomk-<stage>-share-watch` behind its own HTTP API, reached through the share host's CloudFront as the default behavior, **never cached** (`CachingDisabled`; `Cache-Control: no-store` on every answer).

| Route | Live link | Link off / unknown / expired / malformed / video changed |
|---|---|---|
| `GET /{token}` | the watch page (HTML 200) | the "This link was turned off" page, **HTTP 404**, same bytes for all of those cases |
| `GET /{token}/stream` | `302` to a **signed S3 address that lives 60 seconds**, `Content-Disposition: inline`, `Cache-Control: no-store` | `404` empty |
| `GET /{token}/url` | JSON `{stream_url, expires_in: 60, title, aspect}` | `404 {"code":"not_found"}` |

* **404, never 403**, and the same body whether the token never existed, was turned off, expired, or its video was deleted: the page never reveals which.
* "Live" = the link record is not revoked/expired (consistent read) **and** the video row still exists, belongs to the same owner, names this token and is COMPLETE, **and** the file is inside that owner's folder.
* **No permanent file address exists anywhere.** The video is not copied any more. The page's player source is `/<token>/stream`, which makes a new 60-second address for every request. `og:video` is not written. The bucket behind the CDN serves only `*/og.jpg` and `*/poster.jpg` (the preview still and the poster); there is no route to a video file.
* The watch function can only read: IAM is `dynamodb:GetItem` on the links table and the videos table and `s3:GetObject` on `<assets bucket>/videos/*` (needed to sign the address). It cannot write, delete, list or invalidate (tested against the synthesized template).
* **Page:** the title, the first paragraph of the description (escaped), a native `<video controls controlsList="nodownload noplaybackrate" disablePictureInPicture playsinline>`, "Made with VideoMK · Make your own video", and the report link (R269). `noindex, nofollow, noarchive, noimageindex` in a meta tag and in the `X-Robots-Tag` header; `no-referrer`; no sitemap and no listing exist. **No owner name, email, user id or video id** on the page, and none in the preview. The free-plan watermark is in the streamed file (it is the same final MP4). Languages: the page words in the video's language (en, es, fr, de, it, pt, nl, pl, fi) and the "turned off" page in en or es by the browser's language.
* **One 10-line script** (`PLAYER_JS`, allowed by its SHA-256 in the page's content security policy; no other script can run). Reason: a 60-second address and a browser that asks for later parts of the file at the address it was redirected to would stop a long video after a minute. When the player errors, the script asks `/<token>/stream` for a fresh address and goes on from where it was (at most 5 times; a turned-off link answers 404 and the player then stays stopped). **This needs a real browser check** (see section 6).
* `X-Share-Host`: the address the viewer used reaches the function through a CloudFront Function (it replaces anything a viewer sends), so the page can write absolute preview addresses without a dependency cycle between the distribution and the function.
* **Abuse protection:** malformed tokens are rejected before any read; the HTTP API stage is throttled to 100 requests a second (burst 200); the watch function has a reserved concurrency of 50 so a flood cannot use the account's concurrency; a failure answers 503 with no detail, never opens a link; tokens are 128 bits. Logs carry the first 6 characters of a token only (tested), never the viewer's address. Not built: a WAF rate rule per address (see open decisions).

### 2.4 What we guarantee and what we do not (plain words)

**We guarantee:**

* People who open the link can watch the video in their browser. The page has no download button and sets "no download" on the player (a courtesy: it only hides the browser's own button).
* There is **no permanent address of the video file**. Every address that exists for the file expires 60 seconds after it was made, is marked for in-browser viewing, and is made only while the link is on.
* The link is **not listed anywhere**: search engines are told not to index it, there is no list or sitemap, and the preview shows one picture, not the video.
* The owner can **turn the link off at any time**, and it takes effect at the next request (section 3).
* The page shows **no name, email or account details** of the owner.
* A turned-off, unknown or expired link looks the same (a 404 page), so it reveals nothing.
* The owner always sees whether the link is on or off when they open the share options, and the warning is shown before every new link.

**We do not guarantee, and say so:**

* That nobody can keep a copy. **A determined person can always capture a video that plays on their screen** (screen recording, a phone camera pointed at a screen, or browser developer tools while the video is playing). "They can't download it" means: no download button, no file link, short-lived addresses. It does not mean copying is impossible. HLS or encrypted streaming would not change that (see 2.5).
* That someone who already saved or recorded the video loses it when the link is turned off.
* That chat apps forget the preview. WhatsApp, LinkedIn, iMessage and others cache the title, description and preview picture on their own servers, often for days. Turning the link off removes the video and the page at once; it cannot recall a preview that a platform has already stored.
* That a video that is already playing stops at the second the link is turned off (section 3).
* Anything about people the owner sent the link to, who can forward it.

### 2.5 HLS and segmented delivery: what it would take, and why it was not done

The render produces a single faststart MP4 (`final_stage`). HLS would need: (a) an extra render step (`ffmpeg -f hls` or MediaConvert) writing `playlist.m3u8` plus segments per video, doubling stored files; (b) CloudFront signed cookies or per-segment signed URLs with a key group (a secret in Secrets Manager); (c) a playlist endpoint that rewrites each segment address to a fresh signed one; (d) Safari plays HLS natively, Chrome and Firefox need a bundled hls.js (self-hosted, under our CSP hash rules). Estimated 3 to 5 days plus the extra render time and storage. What it adds: casual "Save video as" would no longer give one playable file (a tool such as a browser extension or `ffmpeg` could still stitch the segments while the link is on). It does not prevent capture. **Recommendation: not now.** The next best, used here: signed 60-second addresses, `Content-Disposition: inline`, no file path anywhere, `nodownload` as a courtesy.

## 3. Revocation: the real delay

| Thing | After "Turn off link" |
|---|---|
| The watch page, `/stream`, `/url` | **404 at the very next request.** Consistent DynamoDB reads, no API cache, CDN `CachingDisabled`, `no-store`. |
| A stream address already handed out | Works for **at most 60 more seconds** for a new request. A transfer that already started before it expired continues until it ends (S3 checks the time when a request starts). |
| A video already playing in someone's open page | Keeps playing what the browser has already loaded; its next request for more of the file fails once the 60 seconds are over, and the refresher then gets a 404 and stops. So: **stops within about a minute for anything not yet downloaded.** |
| The preview picture (`og.jpg`, `poster.jpg`) | Deleted and invalidated at once; CloudFront edges may serve a cached copy for **up to 60 seconds**; platforms' own preview caches (WhatsApp, LinkedIn, Slack) can keep it for days and cannot be recalled. |
| Copies already saved or recorded | Not affected. |

If the owner's turn-off call fails (offline), the app says "Couldn't turn the link off. It is still on." and keeps the link shown as ON. It never pretends.

## 4. The apps

All three platforms have the same sheet: **Share link** (first, "Recommended", the default), **Share video file**, **Download** (owner only; saves to the device). Choosing a row shows its one-line explanation; only the chosen row explains itself so the link stays on screen on a phone.

**The warning** (en): "Anyone with this link can watch this video. They can't download it. You can turn the link off at any time." (es): "Cualquiera con este enlace puede ver este video. No puede descargarlo. Puedes desactivar el enlace cuando quieras." It is in a highlighted box titled "Before you share" that is **on screen in every state of the link panel**, so it is always visible before a link is made and every time one is created. The create call carries `notice: "v1"`, and the server refuses without it.

**States:** checking (the state is read from the server every time the sheet opens) -> **Link is off** with **Create link** (or **Create new link** after a turn-off in the same sheet) -> creating -> **Link is on** with the link, **Copy**, **Share** (system share sheet; the link only, never the file) and **Turn off link** -> an in-sheet confirmation "Turn off this link?" with the sentence "Anyone who has the link will no longer be able to watch this video. You can create a new link later." and two plain buttons of the same size, **Keep link on** first and focused, **Turn off link** second (not a trap) -> turning off -> Link is off ("Link turned off. Nobody can watch with it any more." announced). Failures keep where the person was and offer Try again.

| Platform | Code | Tests |
|---|---|---|
| Web | `frontend/src/components/ShareSheet.tsx` (+ `LinkPanel`), `lib/share.ts`, `lib/shareSheet.ts`, `styles/share.css`, strings en/es in `i18n/app-player.*.json`; the watch page's Share button opens it (`WatchPage.tsx`; the More-menu link items are gone) | vitest `ShareSheet.test.tsx`, `shareSheet.test.ts`, `share.test.ts` |
| iOS | `VideoMKCore/ShareLink.swift` (rules, `ShareLinkClient`, `ShareLinkModel`), `VideoMK/ShareSheet.swift`, `AppModel.makeShareLink`, `VideoDetailView` (Share opens the sheet), strings en/es, `AppConfig.shareBase` from Info.plist `VMKShareApiBase` (`VMK_SHARE_API_BASE`: QA value set in Debug and Beta, empty in Release) | Swift Testing `ShareLinkTests.swift` (13 tests, run) |
| Android | `core/ShareLink.kt` (rules, `ShareLinkFlow`), `ApiClient` share calls, `ui/ShareLinkSheet.kt`, `VideoDetailScreen` (Share opens the sheet), `strings_sharelink.xml` en/es, `AppConfig.shareBase` from `BuildConfig.SHARE_API_BASE` (`-PvmkProdShareApiBase`) | JUnit `ShareLinkTest.kt` (14 tests, run) |

Accessibility: every choice is one VoiceOver/TalkBack element ("Share link. Recommended. People watch it in their browser. They can't download it."), selected state announced; the link is read as "Link to this video: <address>"; Copy and Share have their own spoken labels; every button is at least 44 pt/dp; failures and the "turned off" result are announced (live region); colors and spacing are the design-system tokens (`Theme`, `Vmk`, `tokens.css`). Large text: the Copy/Share and Keep/Turn off buttons wrap to two rows (`ViewThatFits`, `FlowRow`, flex-wrap).

The "Share video file" choice keeps today's behavior on iOS and Android (download, then hand the file to the system sheet) and the old behavior on web (a link to the file that stops working after about an hour). **Note for the owner:** on the web the "file" choice shares a presigned S3 address that carries the owner's user id and video id in its path; that is the old behavior kept unchanged, flagged as an open decision below.

## 5. Terms and privacy: proposed text (for the owner's review; the legal pages were NOT edited)

Why: today the pages say a shared file or link "can watch it and may copy it" and mention only a web link that is a "copy" which "can be switched off ('Stop sharing the link')". After R349 the link is not a copy, there is a share sheet with three choices, and the promises are specific.

**`privacy.ts`, section "Sharing a video", replace both paragraphs with** (Spanish for `privacy.es.ts` follows):

1. "Your videos are private to your account. You choose how to share a video. In the Share options you can share a link, share the video file, or download it to your device."
2. "Share link: the link opens a page where anyone who has the link can watch the video in a web browser, without signing in. The page has no download button and never gives out a permanent address of the video file; it plays the video from short-lived addresses that expire after about a minute. The page shows the video, its title and a short description, and no account details such as your name or email. The link is not listed anywhere and search engines are told not to index it, but anyone you give it to can pass it on. You can turn the link off at any time in the Share options; the page and the video then stop working at the next request, within about a minute for a video that is already playing. Turning a link off does not remove a preview that a messaging or social app has already saved, and it cannot take back a copy that someone made by recording their screen. Deleting the video or your account also turns the link off."
3. "Share video file: the app downloads the video file and hands it to your phone's share sheet, so what leaves your phone is the video file itself. Anyone who receives a file can watch it, and a file can be copied and passed on, which we cannot control. Share only what you are happy to be public."
4. "We keep one record per link (the link's code, the video it belongs to, when it was made and whether it is turned off) so the link can work and be turned off; a turned-off record is deleted after 30 days. We do not record who watches a link."

(Spanish for `privacy.es.ts`: "Tus videos son privados para tu cuenta. Tú eliges cómo compartir un video. En las opciones de Compartir puedes compartir un enlace, compartir el archivo de video o descargarlo en tu dispositivo." / "Compartir enlace: el enlace abre una página donde cualquiera que lo tenga puede ver el video en un navegador, sin iniciar sesión. La página no tiene botón de descarga y nunca da una dirección permanente del archivo de video; reproduce el video desde direcciones de corta duración que caducan en aproximadamente un minuto. La página muestra el video, su título y una descripción breve, y ningún dato de tu cuenta como tu nombre o correo. El enlace no aparece en ningún listado y se indica a los buscadores que no lo indexen, pero cualquiera a quien se lo des puede reenviarlo. Puedes desactivar el enlace en cualquier momento en las opciones de Compartir; la página y el video dejan de funcionar en la siguiente solicitud, en aproximadamente un minuto si el video ya se está reproduciendo. Desactivar un enlace no elimina una vista previa que una app de mensajería o redes sociales ya haya guardado, ni puede deshacer una copia hecha grabando la pantalla. Eliminar el video o tu cuenta también desactiva el enlace." / "Compartir archivo de video: la app descarga el archivo de video y se lo entrega al menú de compartir de tu teléfono, así que lo que sale de tu teléfono es el propio archivo. Cualquiera que reciba un archivo puede verlo, y un archivo se puede copiar y reenviar, algo que no podemos controlar. Comparte solo lo que no te importe que sea público." / "Guardamos un registro por enlace (el código del enlace, el video al que pertenece, cuándo se creó y si está desactivado) para que el enlace funcione y pueda desactivarse; el registro de un enlace desactivado se elimina a los 30 días. No registramos quién ve un enlace.")

**`terms.ts`, section "Sharing", replace the paragraph with:** "Your videos are private until you share them. If you share a link, anyone who has the link can watch the video until you turn the link off; the link does not let them download it from VideoMK, but we cannot stop someone from recording what plays on their screen or from passing the link on. If you share the video file, the people who get it can keep and copy it. You are responsible for what you share and with whom, and you can turn a link off at any time in the Share options." (es: "Tus videos son privados hasta que los compartes. Si compartes un enlace, cualquiera que lo tenga puede ver el video hasta que lo desactives; el enlace no les permite descargarlo desde VideoMK, pero no podemos impedir que alguien grabe lo que se reproduce en su pantalla ni que reenvíe el enlace. Si compartes el archivo de video, quienes lo reciban pueden guardarlo y copiarlo. Eres responsable de lo que compartes y con quién, y puedes desactivar un enlace en cualquier momento en las opciones de Compartir.")

Also check with the owner: the store listings' privacy answers (Apple "data used to track", Play data safety) are unchanged (no new data about viewers is collected).

## 6. What only a live check or a device can prove

* The CloudFront and HTTP API wiring (the `X-Share-Host` header, the default behavior to the HTTP API origin, the two image behaviors, the CSP with the media host and the script hash, `CachingDisabled`) was tested on the synthesized template only. It needs one `cdk deploy` of the share stack to QA and a check with `curl -I` of the page, `/stream`, `/url`, and an image.
* The stream refresher script, and that a long video keeps playing across the 60-second expiry in Chrome, Safari and iOS Safari, Firefox, Android Chrome. This is the riskiest piece: if a browser does not recover, raise `STREAM_TTL` (one constant) or do HLS.
* Real crawlers (WhatsApp, LinkedIn Post Inspector, iMessage, Slack) against a deployed page, and what they cache after a turn-off.
* Revocation in the real chain: turn off while a video plays, and measure how long the player lasts.
* The iOS and Android sheets on a device or simulator (VoiceOver and TalkBack, large text, dark mode); the app targets were type-checked (iOS: `swiftc -typecheck` of the whole app against the iOS SDK) and the Android app compiled and unit-tested with Gradle; no app was run.
* The throttle numbers (100 requests a second, burst 200) under load.

## 7. Deploying (after the owner reads this; not done)

1. `cdk deploy videomk-<stage>-share ...` as before (same context flags; the stack now has a links table, the watch function and API, and changes the distribution's behaviors; the bucket stays). New physical names (frozen list in `tests/fixtures/qa_physical_names_r265.json` updated, three additions): `videomk-qa-share-watch` (function), its HTTP API, the log group.
2. **Links made before R349** (static copies with `video.mp4` and `index.html`) stop working at once: the CDN no longer serves them and they have no link record. Their files stay in the bucket until the owner turns each link off or makes a new link (create deletes the old copy), so run a one-time cleanup of `<token>/video.mp4` and `index.html` in the share bucket on QA. There are no customers yet.
3. Web: build with `PUBLIC_SHARE_API_BASE=<ShareApiUrl>` (the production web build still does not pass it: WEBSITE_AUDIT W03). iOS: `VMK_SHARE_API_BASE` (QA value is in `project.yml` Debug and Beta; Release empty; `scripts/testflight.sh --prod` passes `VMK_SHARE_API_BASE` from the environment). Android: `-PvmkProdShareApiBase=...` (QA value built in for debug and `-PvmkReleaseBackend=qa`). **Without the address the app shows only Share video file and Download.**
4. The main stack is untouched. It still deletes a shared link's files on video and account delete (`share_revoke`); with `LINKS_TABLE` wired in later it would also mark the record, but that is not needed because the watch function checks the video row.
5. Then the legal text above, after the owner has approved it.

## 8. Tests and evidence

Backend (`backend/tests`): `test_share.py` (page tags, escaping, the one script, create needs the notice, only stills copied, one live link, replace, revoke order, old-design links, expiry, ownership and tampering, the stack's shape), `test_share_watch_r349.py` (live page, stream redirect with `X-Amz-Expires=60` and `inline`, JSON, page-load courtesy refusal, revoked answers 404 at once, unknown/malformed/revoked/expired look identical, a malformed token touches no table, changed video = dead link, failures never open a link, no full token in logs, CDN never caches pages, stills at most 60 s, CSP, throttle, **IAM audit per function: every AWS call granted, no extra action, every env var set**), `test_report_r269.py` and `test_share_revoke_on_delete.py` updated. Web: vitest `share.test.ts`, `shareSheet.test.ts`, `ShareSheet.test.tsx`. iOS: `ShareLinkTests.swift`. Android: `ShareLinkTest.kt`. Runs are recorded in `test-evidence/` (`scripts/record_test_run.py --by r349-share`).

Screenshots (web sheet, light and dark, phone and desktop widths, the notice, link on, link off, confirmation, failure, Spanish, file choice; the watch page; the turned-off page; invented content): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r349/`.

## 9. Open decisions for the owner

1. **Terms and privacy text** (section 5): approve or edit.
2. **Credits.** The link is free for now. Each view streams the file straight from S3 (no CDN), about USD 0.09 per GB after the free tier: a 30 second vertical video of roughly 10 MB costs about USD 0.001 a view. A link that goes viral is uncapped. I think it can stay free for owners, but it should have an alarm on the watch function's invocations and on S3 egress; if it ever costs real money, cap views per link per day rather than charging credits.
3. **WAF.** A per-address rate rule on CloudFront (about USD 5 a month plus per request) would limit scraping and floods better than the stage throttle. Recommended before public launch.
4. **Expiry.** Optional `expires_at` is supported by the record and honored by the watch function; no app offers it. Add "expires after 7 / 30 days" later, or a default?
5. **The web "Share video file" choice** still shares a presigned S3 address (about 1 hour) that contains the owner's user id and video id. Options: keep, or turn it into "download and attach the file" like the phones, or remove it on web. I recommend removing the address and using the Web Share API with the file (`navigator.share({files})`) where the browser supports it.
6. **Streaming from S3 vs HLS** (section 2.5): not now.
7. **Custom share host** (`share.videomk.com`): the `*.cloudfront.net` address in chats looks less trustworthy; still manual DNS.
8. **Viewer count** ("watched N times"): not built; it would need a counter write on the public path (the watch function is read-only on purpose).
9. The deploy of the share stack to QA, then the device and browser checks of section 6.
