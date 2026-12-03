# Human presenters and presenter backdrops live in production (R483)

Owner, 3 Dec 2026: "Make them live. Go with all those. Go ahead." The five human presenters (R436, R443, R443c: Amara with the contrast face and the default coral lip, the classic face for Elena, Daniel, Kenji and Samuel) and the five business backdrops (R437, 20 pictures) go to production. The cartoon cast rule (R319) stays: a character is used only when the person picks the cartoon look or asks for it.

Status: see section 6 (filled in after the deploy).

## 1. What was found before the deploy

| Fact | Value |
|---|---|
| Production server code | `a0f57435` (deployed 3 Dec 2026 13:06 UTC); it has no presenter or backdrop code, catalog entries or assets, so a deploy was needed |
| Server switch `PRESENTERS` (stages.json `presenters`) | already `1` on every production function; the cartoon look and the first ten characters were already offered in production |
| Knobs `presenter_humans_on`, `presenter_backdrops_on` | not stored in production (stage default off) |
| Gap in the code on main | the knob only let a request NAME one of the five; capabilities did not list them, and all three apps draw the cast from `capabilities.looks.cast.members`. Nobody could pick them in an app, on QA either |

## 2. The code change (commit `4fa8b793`)

* `capabilities_api.presenter(loc, on, humans)`: while `presenter_humans_on` is on, the five are listed after the first ten in `looks.presenter.cast`, and so in `looks.cast.members` (`look_choice.capabilities`), each with name, role (en, es), kind `person`, a topic line (`look_choice.HUMAN_TOPICS`, new strings `cap.cast.topic.business|research|economy|product|careers` in en and es), the languages it can speak and a 112 px face picture.
* Face pictures: `common/presenter_human_thumbs.json` (5 PNG data URIs, about 2 KB each), made by `scripts/presenter_thumbs.py --humans`. A file of its own: the ten pictures of the first cast are byte for byte what they were (sha256 pinned in the test).
* Knob off: the answer is what it was (test). They are still not in `presenter_policy.ORDER`, `OPTIONS` or `look_choice.CAST_IDS`: nothing casts them by topic, by `auto` or by words. They are only picked.
* Test: `backend/tests/test_presenters_live_r483.py` (7).
* Two stale test lookups fixed in `8dc0cc53` (tests only): `test_presenters.py::test_memory_is_bounded_and_the_cache_is_used` looked up the rig cache without the `feet` keyword R434 added (it read an empty entry); `test_looks.py` counted the raw catalog file, which has 20 more items since R437.

## 3. Rollback (taken before the deploy)

Before: server code `a0f57435`; stored knobs: `docs/presenters_live_r483/prod_config_before.json` (the SSM parameter `/videomk/prod/plans/config`, version 30, 28 keys; `plans_admin.py config show` output beside it).

| What to undo | Command (from `backend/`, venv on PATH) |
|---|---|
| Only the presenters and backdrops (no deploy, takes effect within the config cache time) | `python scripts/plans_admin.py config set presenter_humans_on false --stage prod && python scripts/plans_admin.py config set presenter_backdrops_on false --stage prod` |
| The whole deploy | `/tmp/deploy_prod_commit.sh a0f57435` (about 25 minutes; check `pgrep -fl 'cdk|deploy_'` first). The two knobs can stay: the old code does not know them |
| The stored knobs exactly as before | `aws ssm put-parameter --profile qa --region eu-west-1 --name /videomk/prod/plans/config --type String --overwrite --value file://docs/presenters_live_r483/prod_config_before.json` |

## 4. What else ships with this deploy (`a0f57435..8dc0cc53`, 190 commits)

Everything below was on main and on QA. Production keeps every knob it had; a feature whose knob is off in production is byte for byte off (each has its own "knob off" tests and the calm pins).

Changes a customer can see or get WITHOUT a knob, or behind a knob that is already ON in production:

| Change | Tests |
|---|---|
| R454: the create form can force any of the nine narration languages (`languages` in capabilities was en, es; now en, es, fr, de, it, pt, nl, pl, fi; stack variable `READY_LANGUAGES`) | `test_forced_language_r454.py`, `test_languages.py` |
| R455: the safety fallback screen (used only when the model check cannot run) also knows fr, de, it, pt, nl, pl, fi; the en and es rules run first and are unchanged | `test_safety_screen_i18n_r455.py`, `test_intake_safety.py` |
| R459: the creator's own photo, clip or recording is shown whole at its own shape over its blurred copy, never cropped to fill the frame | `test_never_crop_r459.py`, calm pins (one pin re-recorded on purpose in R459) |
| R460: create options `transitions` (fade default, dip, push, wipe, mix) and `thumbnail` (auto, scene, time); API only, no app shows them, the default is byte for byte unchanged | `test_transitions_thumbnail_r460.py` |
| R461: a script whose unverified claim cannot be repaired is degraded (the sentence dropped or kept and recorded) instead of failing the video; the every-beat mode stays off (`grounding_all_beats_on`) | `test_fact_check_coverage_r461.py` |
| R458: a whiteboard video with the creator's own narrated clip no longer fails (ClipDropped) | `test_coverage_matrix_r458.py` |
| R430, R440, R449 parts that ride on `media_invariant_on` (ON in production): the timeline and flow checks of a finished plan | `test_silkroad_r430.py`, `test_qa_defects_r440.py`, `test_qa_defects_r449_*.py` |
| R450 wallet: a credit bucket that is revoked gets a time (`revoked_at`); a won dispute restores only what that dispute removed. Payment code of R444 and R450 (Stripe adapter) ships dormant: every payment switch stays off, the pay stacks and Stripe were not touched | `test_pay_*_r279.py`, `test_pay_stripe_fixtures_r444.py` |

Shipped but OFF in production (knob not set, stage default off): `visual_style_on` (R426), `sourcing_v2_on` and the R430/R440/R449/R451/R453 fixes that ride on it (R427), `text_contrast_on` (R432), `flow_v2_on` (R431), `sketchboard_layout_v3_on` (R434), `upload_optimise_on` (R435), `sfx_library_on` (R428), `scene_i18n_on` (R447), `maps_v2_on` (R425), `grounding_all_beats_on` (R461), `delivery_record_on`, `creative_brief_on` (AI flow slices 1 and 2).

Note for the lead: the human presenters were designed with the v3 sketchboard stage (`sketchboard_layout_v3_on`, off in production). With it off they stand in the layout of the first cast (`cartoon_layout` v2, already set in production). Not flipped: the brief says no other knob.

## 5. Tests and evidence (USD 0)

Recorded with `scripts/record_test_run.py --by agent-r483-presenters-live`. At `4fa8b793` (the code that is deployed): `r483-calm-r341`, `r483-calm-text-scenes-r424`, `r483-calm-sketchboard-r434`, `r483-calm-maps-r425`, `r483-calm-flow-r431`, `r483-calm-text-over-picture-r432`, `r483-watermark-r408` (each in its own process, all pass), `r483-presenters-live` (7), `r483-presenter-faces` (211), `r483-presenter-backdrops` (247), `r483-knobbed-off-neighbours` (600), `r483-pay-wallet` (249). At `8dc0cc53` (same server code, two test lookups fixed): `r483-presenters-live-deploy-commit` (7), `r483-presenter-humans-deploy-commit` (170), `r483-looks-capabilities-minus-7-old-failures` (580), `r483-shipped-unknobbed-minus-1-old-failure` (505).

Seven tests fail on main and are NOT from this work; they fail the same way on production's own commit `a0f57435` (run on a checkout of it), so this deploy changes nothing about them. They are stale assertions (capabilities gained keys, `brief` forwarding, stack statements): `test_intake_safety.py::test_generate_validates_and_forwards_the_brief`, `test_looks.py::test_the_stack_switches_the_cartoon_scenes_on_only_where_asked_and_only_with_the_catalog`, `::test_the_stack_switches_the_whiteboard_look_on_with_a_variable_and_one_read_right_and_no_new_resource`, `::test_no_moving_background_means_none_and_a_wish_beats_the_data_heavy_rule`, `test_create_options.py::test_every_valid_value_is_forwarded`, `::test_capabilities_shape_and_defaults`, `test_i18n.py::test_capabilities_handler_spanish_and_english`. The first recorded runs (`r483-looks-capabilities`, `r483-shipped-unknobbed`, `r483-presenter-humans`, result fail) show them with their output.

## 6. Deploy and verification

(filled in after the deploy)

## 7. Apps and web: where a character is chosen, and the request fields

No app or web build is needed: all three clients draw the cast from `capabilities.looks.cast.members` (id, name, role, kind, topic, thumbnail) and send the ids back.

| Client | Files |
|---|---|
| Web | `frontend/src/components/app/LookPicker.tsx` (look tiles and the cast row, opened from the Look and Characters pills of `Composer.tsx`), `frontend/src/lib/looks.ts` (`parseLooks`, `castGroups`, `toggleCast`, `lookRequest`) |
| Android | `mobile/android/app/src/main/kotlin/com/videomk/app/ui/LookPicker.kt`, `ui/CreateScreen.kt`, `core/Looks.kt` (`LookCaps`, `CastCaps`, `CastMember`, `LookChoice`) |
| iOS | `mobile/ios/VideoMK/LookPickerSheet.swift`, `CreateView.swift`, `mobile/ios/Packages/VideoMKCore/Sources/VideoMKCore/LookChoice.swift` |

Request fields (`POST .../generate`, the quote and the brief check; `docs/CREATE_API.md` "Video look"): `look` (`auto | real | whiteboard | cartoon`), `cast` (`"auto"` or a list of 1 to 3 ids from `capabilities.looks.cast.members`; an entry may be `{"id", "language"}`), `extras` (`["board"]`), and the older `presenter` (`auto | none | <id>`). Human ids: `amara`, `elena`, `daniel`, `kenji`, `samuel`. Validation: `sf_launcher.py` (about line 246) and `common/look_choice.parse` / `_human_allowed`.

Backdrops: there is NO request field and no picker today. The plan step chooses the backdrop of a cast video by search over the catalog (`engine/art_direction.stand_backdrops`, `common/vector_catalog.search` / `load_index`, which lists the presenter backdrops only while `presenter_backdrops_on` is on) and writes the catalog id into the scene (`props.backdrop` of a presenter scene, `props.catalog_id` of a `vector_scene`). Backdrop ids: `<office_bright|meeting_glass|home_office_cosy|coworking_loft|studio_neutral>_<16x9|9x16|1x1|4x5>` (`category: business`, `kind: raster`, one shape each; assets in `engine/assets/presenter_backdrops/`; zones and stage plans in `common/vector_stand_zones.json`, `vector_stage_plans.json`). A background picker needs a new create option, its capabilities list (with thumbnails) and a line in the plan step.
