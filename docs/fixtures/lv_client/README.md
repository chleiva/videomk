# Shared golden fixtures of the long-video client (R228)

Recorded answers and hand-made error bodies of the long-video API, plus `cases.json` (input, expected) for the pure rules.
Created by the Android client (`mobile/android/app/src/test/kotlin/com/videomk/app/LongVideo*Test.kt`); iOS and web read the same files and never rewrite them.

* `caps_*.json`: the `capabilities` answer around the `long_video` block (contract section 7; `trim` is R227's flag, absent means false).
* `quote_*.json`: `POST /long-videos/quote`; `quote_max_2h.json` is the real answer of the 2-hour run (`docs/lv_2h_run_2026-11-29/run.json`).
* `job_*.json`: the job answer (start, GET, cancel); `list_*.json`: `GET /long-videos`.
* `err_*.json`: `{status, headers, body, expect}`; `expect` is the class name of the failure.
* `result_doc_2h.json`: the real result document (`vmk.longvideo.result.v1`) of the 2-hour run: 14 moments, source time, `cut_list`.
* `cases.json`: lengths, ETA rounding, plan limit shown, stage to step, percent rule, trim arithmetic, brief clamp, polling plan, composer rules.
* R237 (library source, short videos, Trim from 15 s): `caps_pro_library.json` (`library_source`, `short_source_whole`, `trim_min_source_seconds`), `quote_library.json`, `start_library_mixed.json` (a request body with a My media video and an uploaded one), `err_library_item_not_found.json` / `err_library_item_not_video.json` / `err_library_item_not_ready.json`, `job_failed_library_gone.json`. Wording: the texts of the other fixtures no longer say "summary" (server sentences of R237).
