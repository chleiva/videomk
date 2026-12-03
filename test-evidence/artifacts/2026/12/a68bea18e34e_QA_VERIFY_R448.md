# R448: one Apollo 11 verification video after the R440 fixes

Date 3 Dec 2026. QA stage only (account 552357225438, eu-west-1). Owner approved exactly one more video ("You can run Apollo verification video"). No application code changed.
QA was deployed from `6de03816` (R440 merge; the QA deploy worktree is at that commit, stack `videomk-qa` UPDATE_COMPLETE 17:17 UTC). Knobs (`plans_admin.py config show --stage qa`): `sourcing_v2_on`, `media_invariant_on`, `text_backdrops_on`,
`flow_v2_on`, `text_contrast_on`, `maps_v2_on`, `visual_style_on`, `sketchboard_layout_v3_on` all True (the plan's `ai` block confirms it); `scene_i18n_on` does not exist yet.
Same test account and request as R438 (prompt verbatim, `target_minutes` 1.0, 16:9, 1080p, `visual_style` auto, price quote token).

| | R448 | R438 Apollo |
|---|---|---|
| Video id | `a6ed796b-1b10-561d-88cf-9882aea72aee` | `d6fe5923-921b-5aba-a651-d424cf18ef29` |
| Spend (cost_usd + c_render + c_stt + c_vidup) | USD 0.1751 (0.1464 + 0.0287 + 0 + 0) | USD 0.1617 |
| Wall time | 312 s | 351 s |
| Scenes / length | 9 / 61 s | 9 / 61 s |
| Pictures | 4 distinct in 3 scenes (33 percent; a 2-photo gallery, 2 single images) | 5 in 4 scenes (44 percent) |
| `max_gap_s` | 14.7 (media_pacing over: true) | about 19 |
| Beats found / planned / lost | 3 / 5 / 2 | 4 / 5 / 1 |

Spend this run USD 0.1751 of the USD 0.30 cap. Review folder (video, contact sheets, per-scene table): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/qa_videos_r448/index.html` (not published).

## Against the R440 expectations
* No `max_gap_s` over 10 s: FAIL (14.7 s, scenes 4 and 5; also none for the first 13.9 s).
* A picture for the landing beat: FAIL (lost after one query; title 'Three days later' on a gradient).
* No Skylab for the launch: FAIL (same NASA S73-25654 file as R438).
* 'Illustrative image' notice where a second choice is used: PARTIAL (drawn on the single-image splashdown scene, missing on the gallery).
* Caption chip readable: PASS (dark pill, white text; credit chips readable). Lower-third text is cut mid-phrase.
* Rocket stack drawn as blocks: NOT EXERCISED (no stack beat planned); the one flow is a true sequence, a clean chain without icons.

## Defects (evidence in the review page; saved plan and timeline in the scratchpad `qa_videos_r448/v2/s3`)
1. E1 scene 3: Skylab double exposure for the Saturn V launch. The reviewer flags `picked_second`, kind illustrative (15 calls, 67 candidates), the pick is used anyway.
2. E2 scene 3: no 'Illustrative image' line on a gallery that used a second choice.
3. E3 `max_gap_s` 14.7, `media_pacing.over` true, nothing repairs it; first sharp picture only at 13.9 s.
4. E4 landing beat lost with a single query (wiki entity 'Selenography', NASA 2 raw hits); no shorter retry such as 'Apollo 11 lunar module' or 'Tranquility Base'.
5. E5 Kennedy beat lost; title 'In 1961' on a near-black blurred astronaut photo.
6. E6 picture density down: 3 of 9 scenes, 20.8 s of 61 s sharp.
7. E7 lower thirds cut mid-phrase ('Buzz Aldrin standing on the lunar', 'Columbia descending under parachutes into').
8. E8 Apollo XIII splashdown photo again for Apollo 11 (now labelled illustrative).
9. E9 chapter 3 plate drawn 4.9 s after the chapter starts (flow scene has no overlay).
10. E10 stack-as-blocks not checked (no such beat in this plan).

Fixed since R438: no backdrop reuse next to its sharp scene, no low-contrast date, no icons in the chain, notice on single illustrative images, larger credit chips.

## Left on QA
The test account and the video stay on QA for reuse (AGENTS.md). Remove with `r448.py`/`r438.py cleanup` in the scratchpad (credentials are kept outside the review folder, never committed).
