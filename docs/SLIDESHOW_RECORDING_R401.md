# Slideshow recording template (R401, 2 Dec 2026)

Catalog entry `slideshow_recording` (version 1, `catalog_version` 2, `gated: true` until a golden sample passes). Config only: no new typed field.

## What it sets
| Field | Value | Why |
|---|---|---|
| slot `video` | one `video_own`, 30 s to 60 min (`min_s` 30, `max_s` 3600), speech NOT required | a silent export is allowed (see below) |
| `layout` | `auto` | the typed values today are only `auto` and `split`; `auto` keeps the recording whole (never cropped), `split` is only for a cut-out |
| `cutout` | `off` | no cut-out of a slide |
| `voice_polish` | `on`, in `changeable` (the person can turn it off) | tidy sound when there is a voice |
| `captions` | `true` | |
| `length` | `recording` | the video is as long as the recording |
| aspect | not set | no typed value "from the recording" exists (`ASPECT_IDS` are 16:9, 9:16, 1:1, 4:5). The recording is kept whole at its own aspect by the recording-led flow; the output shape is the create default. Listed under `risks` |
| `planned.narration.who` | `own` | reserved (slice 2), not sent |

Promise EN: "Upload the recording of your slideshow (PowerPoint: Export > Create a Video). We keep your animations and add captions." ES: "Sube la grabación de tu presentación (PowerPoint: Exportar > Crear un vídeo). Mantenemos tus animaciones y añadimos subtítulos."

Not built: "deck plus own voice" (owner decision 4).

## A silent export (no speech)
PowerPoint's Export > Create a Video without narration has no voice. What the recording-led flow does (`engine/recording_plan.py` around line 589, note `no_speech` in `common/edit_intent.py`, i18n `rec.note.no_speech`): the recording is kept whole with its own sound, **no captions**, and the person sees the typed note "No speech was found, so there are no subtitles." / "No se encontró voz, así que no hay subtítulos." So a silent export becomes the same recording, unchanged (animations intact), with the note; the promise "we add captions" cannot be kept for it. This is why the slot does not set `needs_speech` (that would refuse the silent case at the template level; decide after the golden sample whether to refuse or keep the note). Not verified live (USD 0 rule): taken from the code and R326's table in `docs/RECORDING_LED_EDIT_ANALYSIS_2026-12-01.md`.

## Help text (how to export), for the app once a template help line exists
EN: "PowerPoint: File > Export > Create a Video (Full HD), tick 'Use recorded timings and narration' if you recorded your voice. Keynote: File > Export To > Movie. Google Slides: Slides has no video export; record the slideshow with your screen recorder (or File > Download > PDF and use Slides to video instead)."
ES: "PowerPoint: Archivo > Exportar > Crear un vídeo (Full HD); marca 'Usar intervalos y narraciones grabados' si grabaste tu voz. Keynote: Archivo > Exportar a > Película. Google Slides: no exporta vídeo; graba la presentación con tu grabador de pantalla (o Archivo > Descargar > PDF y usa Presentación a vídeo)."
(Menu names are from the products' public behaviour; check them once on a real machine.) The catalog has no help field today; adding one is a schema change, so the text waits here.

## Deploy
Backend (catalog bundled copy) then `python3 backend/scripts/templates_publish.py --stage qa --apply`, then `plans_admin.py config set templates_gated_on slideshow_recording`. Golden sample: an invented 60 s slideshow export (with builds) and the same one silent, kept outside the repo.
