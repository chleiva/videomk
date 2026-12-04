# R462: the wording of the photo time and place question (4 Dec 2026)

The owner approved a new text for the one-time question "may we use the time and place of your photos and videos". It says what the person gets, in plain words. It is a copy change only: no layout,
no flow and no default changed. **The default stays OFF** (GDPR decision of 1 Dec 2026): nothing is read or kept until the person answers Allow.

Status: on main, **not deployed** (server, web) and **not in a mobile build** yet.

## The text (wording version 2)

| Piece | English | Spanish |
|---|---|---|
| Title | Use the time and place of your photos? | ¿Usar la hora y el lugar de tus fotos? |
| Ask (bold) | With the time and place of your photos and videos, your video can tell the story day by day and name the places you visited. | Con la hora y el lugar de tus fotos y videos, tu video puede contar la historia día a día y nombrar los sitios que visitaste. |
| Why | The time puts your media in order and makes chapters such as ‘Day 1’ and ‘Day 2’. The place lets the story say ‘Lisbon’ instead of ‘a city’. Without them the video is still made, in the order you added the files and without place names. | La hora pone tus fotos y videos en orden y crea capítulos como «Día 1» y «Día 2». El lugar permite que la historia diga «Lisboa» en vez de «una ciudad». Sin ellos el video se hace igual, en el orden en que añadiste los archivos y sin nombres de lugares. |
| Unchanged | We never sell it. We keep only the time and a place rounded to about 1 km, never the exact spot. You can switch it off in Settings at any time and ask us to delete it. | Nunca lo vendemos. Guardamos solo la hora y un lugar redondeado a unos 1 km, nunca el punto exacto. Puedes desactivarlo en Ajustes cuando quieras y pedirnos que lo borremos. |
| Unchanged | Choosing “Not now” changes nothing else: VideoMK works fully without it. | Elegir «Ahora no» no cambia nada más: VideoMK funciona completo sin esto. |

Notes on the copy: the quotation marks are typographic (‘ ’ in English, « » in Spanish, as the Spanish strings already use), so Android needs no escaping. The Spanish says "tus fotos y videos" where the
English says "your media": "tus medios" is not how people say it. English and Spanish are the only languages the three clients ship for these keys.

## Wording register

| Version | In force | Text (the Ask line) | Why it changed |
|---|---|---|---|
| 1 | 1 Dec 2026 to 4 Dec 2026 | It is very important for us to get the location and time of your photos and videos: do you mind sharing them so we can enrich your video properly? | First text (R351) |
| 2 | from 4 Dec 2026 | With the time and place of your photos and videos, your video can tell the story day by day and name the places you visited. | Owner (R462): say what the person gets, not what we want |

`consents.WORDING["photo_meta"]` is now 2 (`backend/lambdas/common/consents.py`). Effect: a consent given for version 1 is no longer a consent (`is_granted` compares the version), so **everybody is asked
again** and, until they answer, the server drops time and place as for any account without consent. There are no customers yet; the owner approved asking again. `terms` and `marketing` stay at 1.

## Where it changed

| Client | Strings | Version sent with "Allow" |
|---|---|---|
| Web | `frontend/src/i18n/common.en.json`, `common.es.json`: `consent.photo_title`, `consent.photo_ask`, `consent.photo_why` | `frontend/src/lib/consents.ts`: `WORDING.photo_meta` 2 |
| Android | `mobile/android/app/src/main/res/values/strings_consent.xml` and `values-es/strings_consent.xml`: `consent_photo_title`, `consent_photo_ask`, `consent_photo_why` | `core/Consents.kt`: `ConsentsRules.wording(PhotoMeta)` 2 |
| iOS | `mobile/ios/Packages/VideoMKCore/Sources/VideoMKCore/Strings/Localizable.xcstrings`: `consent.photo.title`, `consent.photo.ask`, `consent.photo.why` (en, es) | `Consents.swift`: `ConsentsRules.wording(.photoMeta)` 2 |

Not changed anywhere: `consent.photo_not` / `consent_photo_not` / `consent.photo.not`, `consent.photo_works` (and its twins), the "Allow" button, the Settings rows, any layout.

## For the next mobile build (nothing was built or run on a simulator for this change)

The next sequential iOS and Android builds pick up, with no other work:

* Android: the three strings above in `values` and `values-es`, and `ConsentsRules.wording` (PhotoMeta 2). Unit test `ConsentsTest.kt` was updated to the new text and version; it was **not run** here.
* iOS: the three keys above in `Localizable.xcstrings` (en, es), and `ConsentsRules.wording` (.photoMeta 2). `ConsentsTests.swift` was updated to the new text and version; it was **not run** here.
* To check on a device: the sheet before the first attach. The Why paragraph is about 70 characters longer than before (English 236, Spanish 250): look at the smallest phone with the largest text
  size in both languages; the sheet scrolls, so nothing should be cut.

## Order of release

The server refuses (409 `consent_version`) an "Allow" that carries another wording version, and the client then shows "The text changed. Please read it again, then agree."

* Deploy the **server and the web together**: the web at version 2 against a server at version 1 (or the reverse) cannot record "Allow" until both are out.
* App builds in testers' hands today show the old text and send version 1: after the server deploy their "Allow" is refused with the message above until they install the next build. "Not now" and
  everything else keep working, and no time or place is kept meanwhile (the safe side). No customers are affected.

## Checks

* `backend/tests/test_consents_r351.py`: version 2 in force, version 1 refused, an old grant is asked again, the default is off, and the three clients carry the same approved text in both languages
  with version 2.
* `frontend`: `consents.test.ts`, `photoMetaConsent.test.tsx` (text and version).
* The web sheet at phone width (390 x 844), light and dark, English and Spanish: no overflow; screenshots in `test-evidence/artifacts/` (record `consent-wording-r462-web-sheet`).
