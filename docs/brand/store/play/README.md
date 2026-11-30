# Google Play listing art (R298, 30 Nov 2026)

Design source: the Claude Design canvas "VideoMK Google Play listing", https://claude.ai/artifact/4rFpiRLDqu8ewAKTZN2vto (private to the owner).
Everything here is real: the screens are captures of the Android debug build on the QA backend, and the video frames come from two videos made with VideoMK.

## What to upload

| Play Console field | File | Size |
|---|---|---|
| App icon | `../videomk-play-store-icon-512.png` (the brand's own file; `out/Icon.png` is the same art) | 512x512 PNG |
| Feature graphic, English | `out/Feature-EN.png` | 1024x500 PNG |
| Feature graphic, Spanish (es-ES, es-419) | `out/Feature-ES.png` | 1024x500 PNG |
| Phone screenshots, English | `out/EN-1-Create.png` to `out/EN-8-Account.png`, in that order | 1080x1920 PNG, no alpha |
| Phone screenshots, Spanish | `out/ES-1-Create.png` to `out/ES-8-Account.png` | 1080x1920 PNG, no alpha |
| Promo video (optional) | `promo/videomk-play-promo-30s.mp4`: upload to YouTube (public or unlisted, no ads, not age-restricted) and paste the link | 1920x1080, 30 s |
| Foreground service declaration video | `demo/background-upload-demo-draft.mp4` is a DRAFT, see below | 1080x2404, 77 s |

Captions are the ones in `docs/STORE_SUBMISSION_PACKAGE_2026-11-30.md` section 9. Screen 7 shows the Settings sheet "AI data use" (it has the Withdraw
button, which fits the caption better than the first-run sheet). Screen 1 uses the "Video" format chip, so no other company's name is on screen.

## How it was made

- `src/`: sixteen screen captures (Pixel 10 Pro XL emulator, 1344x2992, light theme, clean status bar), frames of the two sample videos, the white logo.
- `design/`: a copy of each artboard of the canvas (`*.dc.html`) and its index. `blobs.json` maps the canvas's uploaded pictures to the files in `src/`.
- `python3 render.py` draws every artboard with headless Chrome at the store's size and writes `out/`. Change a caption on the canvas, copy the artboard
  into `design/`, run it again.
- `python3 promo/build.py` builds the promo: six scenes, the sample video playing in step with its own narration and music.
- Sample content: fifteen landscape photos with no people from picsum.photos (Unsplash licence; ids 10, 13, 15, 16, 29, 37, 49, 62, 82, 106, 108, 110, 112,
  124, 128), uploaded to the QA account `qa-tester6`. Prompt: "A calm week on the coast: beaches, quiet coves and golden sunsets." (and the same in Spanish),
  six photos, Shorts format, 30 s, Real look. The videos: `promo/sample_en.mp4`, `promo/sample_es.mp4`.
- Spend: two videos, USD 0.136 (cost_usd 0.0501 + 0.0519, c_render 0.0168 + 0.0172); about 34 photo uploads and three searches, under USD 0.05 by the
  list prices in `docs/COSTS.md`. Total under USD 0.20.

## Known limits

- Spanish screenshot 6: the search chip under the field reads "beach at sunset" although the person typed "playa al atardecer". That is the app (the chip
  shows the English reading of the query, and its accessibility label is English too), not the art. Retake the capture once the chip is localised.
- Screenshots 4: the credits pill shows the QA account's unlimited credits.
- Screen 8 shows version 0.1.0 (the debug build).
- The upload demo is a draft: on the emulator nine large photos upload in about 4 seconds, so Android never shows the foreground-service notification
  (it holds such notifications back for the first 10 seconds). Google wants to see the notification. Record it again on a phone with one long video.
- Per the store package (B5), check that Whiteboard and Cartoon are on in production before publishing screenshot 3.

## Sending the listing through the Play API

`./publish_listing.sh <service-account-key.json> check` validates with Google and saves nothing; without `check` it saves the texts in `listing/`
(English, es-ES, es-419), the icon, the feature graphics and the sixteen screenshots. It never touches a build or a track. The service account needs
"Manage store presence" on the app (on 30 Nov 2026 it had only "Release apps to testing tracks"). Not possible through the API, so done by hand in Play
Console: content rating, target audience, app access, ads, AI and foreground-service declarations, category and contact details, countries, the payments
profile, and the first production release (the 12-tester closed test if the account is personal).
