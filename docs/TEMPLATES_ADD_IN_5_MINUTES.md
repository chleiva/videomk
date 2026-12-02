# Add or change a template in 5 minutes (configuration only)

Works as long as the template uses typed fields that already exist (look, ingredients, sketch_style, layout, cutout, voice_polish, aspect, length, music, captions, own_media_only). New typed fields (narration, structure, titles, card_style) need slice 2.

1. **Edit the catalog** `backend/lambdas/common/data/templates_catalog.json`. Copy an existing entry and change: `id` (lowercase, digits, `_`), `order` (unique), `version` 1, `gated` (true until its golden sample passes), `name`, `promise`, `scaffold`, `keywords` in BOTH `en` and `es`, `slots` (kind video_own | photos_clips | deck | text | number; min, max, required, labels in both languages), `settings` (typed values, `length` is `recording`, `auto_by_media`, `deck_suggested` or like `45 s` / `1 min`), at most 3 `changeable`, `golden`, `checks`, `risks`. Planned fields go under `planned`, never `settings`.
2. **Changing an existing template?** If `settings` or `slots` change, raise its `version` (put the old number in `accepts` only if old apps stay valid). Strings, order, previews and gated may change without a bump. Always raise `catalog_version` by 1.
3. **Previews:** put the still and the 6 s loop in a folder (for example `/tmp/pv/previews/<id>-v1.jpg` and `.mp4`) and set `preview: {"image": "previews/<id>-v1.jpg", "loop": "previews/<id>-v1.mp4", "placeholder": false}`.
4. **Dry run:** `python3 backend/scripts/templates_publish.py --stage qa --previews-dir /tmp/pv` (validates with the same code as the Lambdas, checks version bumps and previews, shows what would upload; nothing is uploaded).
5. **Publish to QA:** same command with `--apply`. The Lambdas pick it up within about 60 s. If the template is gated, switch it on for QA: `plans_admin.py config set templates_gated_on <id>` (and `templates_enabled true` once per stage).
6. **Check on QA:** `GET capabilities` lists it; run its golden sample (record with `scripts/record_test_run.py --manual --result pass`).
7. **Prod:** repeat with `--stage prod --strict` (refuses placeholder previews), then `templates_gated_on` if gated.
8. **Roll back:** `python3 backend/scripts/templates_publish.py --stage qa --rollback --apply` puts the previous published version back. Emergency hide without a publish: `config set templates_off <id>`.

Commit the catalog change so the bundled fallback matches what is published.
