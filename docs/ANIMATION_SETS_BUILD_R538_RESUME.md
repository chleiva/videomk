# R538 two animation sets: PAUSED work-in-progress (resume note, 4 Dec 2026)

Branch `wip-animation-sets-r538` (NOT on main). On main: only the knob `animation_sets_on` plumbing (plans, ai_knobs, plans_admin, env parity; no reader) and tracker row R538. Spend USD 0, no live call.

## Done (on this branch)
* Server: `common/animation_sets.py` + `animation_sets.json` (cast_set parse, words-asking-for-animation in 9 languages, Auto rule, human auto-cast, same-set partners, rooms by topic, drawn places, capabilities `decorate`, delivery line en/es/ko/ja); hooks in sf_launcher.validate_options, art_direction (asked/decide/fill_cast/policies/stand_backdrops), stage_background (drawn places), stage_backdrop.prepare, creative_brief, delivery, plan_handler options, capabilities_api; i18n en/es/ko/ja; thumbnails `common/animation_places_thumbs.json` + `scripts/animation_places_thumbs.py` (3 landscape places have palette cards only, not offered until rebuilt with `--dir` of catalog packages).
* Tests: `tests/test_animation_sets_r538.py` (96 pass), knob-off golden `tests/animation_sets_r538_golden.py` + fixture (byte-identical), two new calm pins `tests/test_calm_golden_animation_sets_r538.py` (fox in drawn forest, Amara in meeting room); R485 test updated for the new brief values. Related suites run once: 2195 passed (1 fixed since).
* Web: Presenters tile (lib/looks.ts sets, createV2 tile, LookPicker/SettingsSheet cast per set, backdrop by_set via `capsForSet`, makeAnother, strings 4 languages), `src/lib/animationSets.test.tsx` (13 pass); touched web suites 230 pass. Full web run: 9 failures in brand/soundPicker files, pre-existing on main, unrelated.

## Left
1. Rebase on origin/main, re-run: the existing calm pins each in own process (r341, text_scenes_r424, sketchboard_r434, maps_r425, flow_r431, text_over_picture_r432, watermark_r408), cartoon/presenter/R485/R521/R533 suites, my suites; record all via scripts/record_test_run.py --cwd backend (label prefix r538-), web via the runner.
2. Mobile: write `docs/animation_sets_r536_mobile.patch` + file/key/capabilities-field list (iOS CreateV2 tile enum, Backdrop.shown, grouped cast; Android LookPicker.kt, VideoSettingsSheet.kt; strings cx2.look.presenters / note; fields looks.sets, looks.cast.sets, members[].set, looks.backdrop.by_set, request cast_set).
3. Doc `docs/ANIMATION_SETS_BUILD_R538.md` (behaviour, Auto rule results, picker per set, risks) and tracker row R538 status update.
4. Live check plan (prepare only): two QA videos ~60 s each (~USD 0.15-0.30): (a) look cartoon, cast_set cartoon, cast ["ines"], backdrop "forest", 9:16, a children's topic; (b) look cartoon, cast_set presenters, business topic ("How to run a good sales meeting with a new client"), 16:9; scorecard: set, cast, place never mixed, record line, no credit change.
5. Then push to main (pull --rebase first) and tell the lead the sha.
