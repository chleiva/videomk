# Shared golden fixtures of the long-video client (R228)

Recorded answers and hand-made error bodies of the long-video API, plus `cases.json` (input, expected) for the pure rules.
Created by the Android client (`mobile/android/app/src/test/kotlin/com/videomk/app/LongVideo*Test.kt`); iOS and web read the same files and never rewrite them.

* `caps_*.json`: the `capabilities` answer around the `long_video` block (contract section 7; `trim` is R227's flag, absent means false).
* `quote_*.json`: `POST /long-videos/quote`; `quote_max_2h.json` is the real answer of the 2-hour run (`docs/lv_2h_run_2026-11-29/run.json`).
* `job_*.json`: the job answer (start, GET, cancel); `list_*.json`: `GET /long-videos`.
* `err_*.json`: `{status, headers, body, expect}`; `expect` is the class name of the failure.
* `result_doc_2h.json`: the real result document (`vmk.longvideo.result.v1`) of the 2-hour run: 14 moments, source time, `cut_list`.
* `cases.json`: lengths, ETA rounding, plan limit shown, stage to step, percent rule, trim arithmetic, brief clamp, polling plan, composer rules.
