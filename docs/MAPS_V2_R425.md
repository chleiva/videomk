# R425: maps v2 (slice S3 of docs/VISUAL_QUALITY_R423.md)

Owner order, 3 Dec 2026: improve the visual quality of videos made from one prompt with nothing uploaded, before launch, and use the maps we have much more. Built behind the knob `maps_v2_on` (ON on QA through the stage default, OFF in production until the lead flips it). USD 0 live spend: no model, speech, image or render-service call, no video made; local rendering only.

## What changed

| Area | Before | Now (knob on) |
|---|---|---|
| Planner menu | `map` not offered under about a minute; one clause in the menu line | `map` offered in short-form too (a 2-4 s insert); the line says "when the narration says where something is, how places lie to each other, or a journey between places" |
| Cap per video | 3 | 5 in a long video, 2 in a short one (`place_nouns.map_cap`, used by `plan.enforce_elements` and the beat-sheet check); maps are exempt from the "one specialised beat in four" share |
| Place nouns | none: 34 % of beats name a place, 10 % of those got a map | deterministic pass `engine/place_nouns.py` after the length fit (director hook): adds a full `map` scene to a text-like scene (title, bullets, definition, checklist, icons) when the narration is about where something is, or a locator inset to a picture scene (image, clip, gallery); one added item per 25 s at most, 5 maps (2 short) and 4 insets at most, never beat 1, the last beat, a silent beat or next to a map |
| Look | beige rounded card | full-bleed map, palette from the active theme (dark and light), subject filled and outlined with a glow, neighbours muted |
| Layers | land, borders, admin-1 | plus coast (land outline and a shore halo), rivers and lakes (Natural Earth, public domain) |
| Camera | starts at world scale | van Wijk and Nuij zoom-pan (rho 1.42) from the REGION to the subject (a start view of 28 to 75 degrees, never the world unless the narration is global); 2.3 s at most, 0.9 s in a short scene |
| Labels | collide ("PakistanBhutanChina") | greedy placement by priority (subject, named places, neighbours, cities), at most 10 / 8 / 8 / 7 labels (16:9 / 1:1 / 4:5 / 9:16), each sized through `text_fit.fit_line`, never over another label, the title, the caption chip, the platform button column or the frame edge; a label that sits away from its region gets a leader line that never crosses another label; a crowded map drops its neighbours' names |
| Pins and routes | disc that grows | pin that drops with a soft bounce (one overshoot of about 10 %) and a contact shadow; route with a moving head (as before, now with a halo) |
| Unresolved place | an empty world map or a silent title card | NEVER an empty world: `prepare` raises `maps.MapUnresolved` (a `ResolveError`) carrying a retype signal; `maps.retype_signal(props)` and `maps.unresolved_names(props)` are pure and offline for the repair path; at render a map with nothing to draw logs `MAPS_V2_UNRESOLVED`, counts it (`_mapdraw2.stats()`), and draws the old fallback title |
| Locator inset | none | `props["locator"] = {"n", "e"}` on an image, clip or gallery scene: a small globe (22 % of the short side) with the place centred, its country filled and a pin, in the first corner of the content box that avoids the watermark rectangle (pinned in tests/test_watermark_r408.py), the credit line, the platform button column and the caption band; pops in at 0.6 s, leaves 0.35 s before the end; not drawn over a scene that shows a big word |
| Straits and seas | unresolved offline | `_resolve.MARINE` (about 35 straits, canals and seas; v2 only): a frame for the camera plus a pin |

## Interfaces for the R422/R424 repair path

* `maps.retype_signal(props, narration="") -> Optional[dict]`: None when every place resolves, else `{"retype": True, "from": "map", "reason", "unresolved": [names], "kind", "options": ["image_of_place", "title_over_backdrop", "merge_with_neighbour"], "image_query", "title"}`.
* `maps.unresolved_names(props) -> List[str]`.
* `maps.MapUnresolved(ResolveError).signal` raised by `maps.prepare` for a v2 map (the beat handler already turns any prepare error into `element_failed`).
* `media_repair.map_scene` makes a v2 map under the knob and uses the v2 cap (R424 code, one small edit, tested).
* The timeline carries `locator` through the clip and gallery rebuilds (3 lines in `timeline.build_timeline`).

## Calm pin

`tests/test_maps_calm_golden_r425.py` pins 17 frames of the CURRENT map (every mode, two themes, 16:9, 9:16, 1:1, 4:5, mid-flight and settled), recorded before any v2 code: exact SHA-256 when the Pillow and numpy major.minor match the recorder (pillow11.1 numpy2.2), else a 16x16 difference hash with at most 14 differing bits (this Mac renders the older R341 pin differently, so that one still skips on its stack). A map without the `v2` prop never imports `_mapdraw2`. Result: unchanged.

## Cost per frame and memory (1080p, ss 2, as the render function draws it; `/private/tmp/.../scratchpad/tools/perf_mem.py`)

| Case | v1 flight frame (mean / max) | v2 flight | v1 settled | v2 settled | v1 scene (240 frames) | v2 scene | peak RSS v1 / v2 |
|---|---|---|---|---|---|---|---|
| India 16:9 | 0.13 / 0.36 s | 0.19 / 0.51 s | 0.07 s | 0.045 s | 21.2 s | 21.0 s | 321 / 424 MB |
| South Asia 9:16 | 0.16 / 0.45 s | 0.27 / 0.64 s | 0.12 s | 0.16 s | 30.7 s | 45.5 s | 261 / 425 MB |

The worst case is +48 % draw time for a 9:16 map scene with several named countries (about 15 s of CPU once per map scene). The render functions stay as configured (HD 4096 MB, a render peaks at about 1.4 GB): the +100 to +165 MB of a map frame does not raise memory. Speedups used: shore halo and subject glow from a blurred quarter-resolution fill (a wide stroke with round joints cost a pie slice per vertex), label sprites cached per text, the settled base cached per theme, no round joints on thin lines.

## Package size

Data added: `rivers_50.npz` 55 KB, `rivers_110.npz` 6 KB, `lakes_50.npz` 44 KB, `lakes_110.npz` 3 KB (108 KB; the geo folder is 2.4 MB). Built by `backend/scripts/build_geo_extra.py` from `ne_50m_rivers_lake_centerlines`, `ne_50m_lakes`, `ne_110m_rivers_lake_centerlines`, `ne_110m_lakes` (public domain). The engine function package is about 33 MB against the 250 MB unzipped limit. No new AWS resource (the main stack stays at 496 of 500).

## Knob

`maps_v2_on` (`common/plans.py`, travels in the request with the `ai_*` knobs, `ai_knobs.on("maps_v2_on")`). Unset = the stage default `PLANS_MAPS_V2_DEFAULT` (`plans_feature.py`: "1" on QA, "0" in production); a stored value always wins: `plans_admin.py config set maps_v2_on true` for production when the lead says so. The planner reads it at the plan step, `maps.prepare` at the beat step writes `v2: true` into the map scene (the renderer reads only the prop), the timeline carries the locator. A video made without the knob is rendered exactly as before.

## Not done / for the lead

* The place-noun pass resolves countries, areas and Natural Earth cities only; straits and seas of the new gazetteer are known to the renderer and `prepare` but not yet to `place_nouns.find_places`.
* A world map on a tall frame (9:16) is a wide strip with empty sea above and below.
* Rivers are the 1:50m set (about 360 rivers): national-scale detail of small countries is thin; the 1:10m set would add about 0.6 MB.
* Before and after pictures: `scratchpad/maps_r425/` (before_after_*, flight_india_16x9_paper.png, matrix_*, locator_insets.png, unresolved_card.png).
