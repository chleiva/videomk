# R438: fresh QA videos after R430 to R435 (Silk Road and Apollo 11)

Date 3 Dec 2026. QA stage only (account 552357225438, eu-west-1). Owner approved two fresh videos. No application code changed.
Setup: a throwaway Cognito test user with the `unlimited` flag (a test account, excluded from stats by R356), made like `prod_smoke_one.py` does; the request was
`prompt`, `target_minutes` 1.0, `aspect` 16:9, `resolution` 1080p, `visual_style` auto, a price quote token, nothing else. Knobs (`plans_admin.py config show --stage qa`): `media_invariant_on`, `text_backdrops_on`,
`maps_v2_on`, `sourcing_v2_on`, `visual_style_on`, `flow_v2_on`, `text_contrast_on`, `sketchboard_layout_v3_on` all True (the plan's `ai` block confirms it). Planner v3, 9 beats each (F9 on).

| | Silk Road | Apollo 11 |
|---|---|---|
| Video id | `6e427e16-cd59-5a24-8121-e0b02d7100ed` | `d6fe5923-921b-5aba-a651-d424cf18ef29` |
| Spend (cost_usd + c_render + c_stt + c_vidup) | USD 0.1426 (0.1005 + 0.0421 + 0 + 0) | USD 0.1617 (0.1248 + 0.0370 + 0 + 0) |
| Wall time | 393 s | 351 s |
| Scenes / length | 9 / 61 s | 9 / 61 s |
| Distinct pictures | 5 (4 photos, 1 stock clip) | 5 (4 picture scenes, one a 2-photo gallery) |
| Maps | 2, complete (6 and 4 places, Xi'an resolved) | 0 (2 locator insets) |
| Flows | 0 | 1 (chain of 3 cards) |
| Text-only scenes | 1 (plus a counter) | 5 of 9 (3 in a row) |
| Bare cards, duplicate labels | 0, 0 | 0, 0 |
| `elements_failed` | absent | absent |

Total spend USD 0.3043 of the USD 0.70 cap. Review folder (videos, contact sheets, per-scene tables): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/qa_videos_r438/index.html`.

## Against the baselines
* **Silk Road R430 baseline** (6 beats, 1 picture, 2 maps failed, one photo as 4 backdrops, duplicate-date timeline): now 9 beats, 5 pictures, 2 maps resolved and drawn to Venice, 2 backdrops from 2 different pictures (neither next to its sharp scene). Clear improvement. One scene still falls back to a title (the empires beat) over a Venice photo.
* **Owner's Apollo still** (Saturn V line drawing under a low-contrast date): no drawing, no low-contrast date. But the "Saturn V" photo is a 1973 Skylab double exposure of two rockets on pads, and the landing scene has no picture.

## Verdicts
* Density: V1 56 percent of scenes are pictures, V2 44 percent; F9 asks for 2 in 3. Not met in either (one beat lost in each, others became cards).
* Match (strict): V1 one clear mismatch (scene 5), two loose (2, 6). V2 two wrong pictures (2 Skylab, 8 Apollo XIII) and the lost landing beat (4).
* Maps pass. Flows: decision poor in V2. Backdrops: V1 pass, V2 fail (D1). Contrast pass. Timeline: no timeline scene was planned, so F7 is not exercised; the render timeline is sound.

## Defects (evidence in the review page and the saved plan/timeline under the scratchpad `v1/s3`, `v2/s3`)
1. D1 V2 scenes 2 to 4: the flow scene's backdrop (flow_v2) and the title after it both use the photo of scene 2, shown sharp one scene earlier. The R430 spread rule does not cover flow backdrops.
2. D2 V2 scene 8: `pic_kind` illustrative but no overlay at all, so "Illustrative image" is never drawn.
3. D3 V2 scene 2: reviewer called a Skylab (SL-1/SL-2) double exposure "exact" for "Saturn V launch"; lower third says "Saturn V lifting off".
4. D4 V2 scene 8: Apollo XIII splashdown used for Apollo 11.
5. D5 lost beats fall back to a title over another beat's picture (V2 landing, V1 empires); the ladder decays to "Moon" and never tries "Apollo 11 Eagle" or "Tranquility Base".
6. D6 V2 scenes 3 to 5: 19 s with no sharp picture in the middle of the story.
7. D7 V1 scene 2: lower third "Han Great Wall" on a Ming-era photo (second line says Illustrative).
8. D8 V1 scene 6: trace says picked_second via unsplash, result is a library image (planned as a clip).
9. D9 V1 chapter 2 header drawn 8 s after the chapter starts.
10. D10 V2 scene 3: a stack drawn as an arrow chain, arbitrary icons.
11. D11 V1 ledger keeps raw HTML in an Openverse title. D12 tiny credit chips, blue word highlight on the dark caption panel.

## Left on QA
The test account and both videos stay on QA so they can be reused (AGENTS.md: reuse QA videos). Remove with `scripts` runner `r438.py cleanup` in the scratchpad `qa_videos_r438/work/` (credentials are kept outside the review folder, never committed).
