# R242 mockups: the one Create flow (30 Nov 2026)

412 x 915 phone screens at 2x, Android first (Material 3 tokens from `core/DesignTokens.kt`), dark first. Photos are drawn scenes, not real people. Spec: `docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md`. Regenerate: `cd src && python3 gen.py && ./shoot.sh && python3 beforeafter.py` (headless Chrome + Pillow from the repo `.venv`).

| File | What it shows |
|---|---|
| `r242_01_create_empty_dark.jpg` | Create, empty: prompt, three chips, attach / mic / Options / Create (inactive). No card, no badge, no hint. |
| `r242_02_create_75p_22v_dark.jpg` | The owner's case: 75 photos + 22 videos. Strip, one counter "75 photos · 22 videos", "Uploading 61%", one time line, normal chips, Create ⚡5. |
| `r242_03_attach_menu_dark.jpg` | Attach menu open, anchored 8 dp above the attach button, elevation 3, scrim, two rows. Does not touch the prompt. |
| `r242_03b_attach_menu_light.jpg` | Same, light theme. |
| `r242_04_attach_menu_offline_dark.jpg` | Menu while offline: library row disabled ("Needs a connection"), phone row works. |
| `r242_05_grid_sheet_dark.jpg` | "All items" sheet for 97 items: filter All/Photos/Videos, selection mode (4 selected), failed and uploading and waiting tiles, "Remove 4". |
| `r242_06_library_picker_dark.jpg` | VideoMK library with photos and videos together, videos selectable, album chips, "Select all 195", "Add 5". |
| `r242_07_create_one_20min_video_dark.jpg` | One 20-minute video: no warning, upload status, optional "Trim" shortcut, time line "about 15 min". |
| `r242_08_videos_list_dark.jpg` | Videos list while uploading, watching, waiting for Wi-Fi ("Use mobile data"), making, and a ready video. |
| `r242_09_progress_detail_dark.jpg` | Progress detail: current phase "Watching your videos", estimate, four phases, "You can leave the app", Cancel in a quiet text. |
| `r242_10_too_many_for_length_dark.jpg` | 200 photos + 12 videos in 2 min: one calm line with one "Use 6 min" button. |
| `r242_11_upload_failed_dark.jpg` | Two items failed to upload: red ring tiles, "2 didn't upload", "Try again". |
| `r242_12_waiting_for_wifi_dark.jpg` | Big upload on mobile data: tiles show Wi-Fi-off, "Waiting for Wi-Fi", one tap "Use mobile data". No modal. |
| `r242_13_create_75p_22v_light.jpg` | The owner's case, light theme. |
| `r242_14_grid_sheet_light.jpg` | Grid sheet, light theme. |
| `r242_15_progress_detail_light.jpg` | Progress detail, light theme. |
| `r242_16_create_75p_22v_dark_text200.jpg` | The owner's case at 200% text: prompt scrolls, attached area, estimate, chips and actions stay docked, Create full width. |
| `r242_17_before_after_75p_22v.jpg` | BEFORE (owner's screenshot, build 479403, strip thumbnails blurred) next to AFTER (this design). |
| `r242_18_create_media_empty_prompt_dark.jpg` | Media attached, prompt empty: placeholder stays "A video about…", three optional example prompts, every style still selectable. |

`src/before_owner_75p_22v_blurred.jpg` is the owner's screenshot with the photo strip blurred for privacy.
