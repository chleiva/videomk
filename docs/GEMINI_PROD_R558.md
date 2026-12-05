# On-demand media on prod: key, config, catalog copy (R558, 5 Dec 2026)

Owner order: paid on-demand clips and images are on in QA and off in prod; move the Gemini key to prod and copy the Gemini-generated media from QA to prod.

## Findings
* **There is no Gemini key anywhere in AWS** (SSM, Secrets Manager, Lambda environments, all checked by name, no value read). QA never had one in AWS: the clip proof used the key in a local `.env`. Nothing to move.
* **Images and sketch objects are not Gemini.** They use OpenAI (`gpt-image-2.6-flare`) with `/videomk/openai_api_key`, which is account-wide and already works for prod. Only CLIPS use Gemini Omni (`/videomk/gemini_api_key`), and clips are `enabled: false` on QA too. QA has 0 clip files (`cliplib/` empty on both stages): there are no Gemini clips to copy.
* QA's config is only `{"image_enabled": true, "object_enabled": true}` (code defaults for caps). The prod Lambdas (v2_plan, v2_beat) already carry `CLIPS_ON_DEMAND=1` and `CLIPS_CONFIG_PARAM=/videomk/prod/clips/config`: no deploy needed.

## Set in prod
SSM `/videomk/prod/clips/config` (String, as on QA), version 1:
`image_enabled true, object_enabled true, image_day_usd 3.0, object_day_usd 1.0, image_test_day_usd 0.5, object_test_day_usd 0.25, image_month_usd 40, object_month_usd 10`.
Worst case per UTC day, all generation: 3 + 1 + 0.5 + 0.25 = USD 4.75 (under the USD 5 ceiling). Per-account and per-video caps stay at the code defaults (image 1.00 per account per month, 4 per video; object 0.15, 1 per video). Clips stay off (`enabled` unset = false); the master switch defaults on.

## Copied QA to prod
Tool: `backend/scripts/catalog_promote.py --from qa --to prod --no-dry-run --yes-prod` (copies original, preview, thumbnail; the vector from the source index, no re-embedding; row written last with `promoted_from=qa`; checksum verified; approved items only). Same schema, same `catalog-images` index, same table key (`id`).
* QA 136 items, prod 121 before, **15 copied** (45 objects, 4.5 MB), prod 136 after; a second dry run says 0 to copy, 136 already there, 0 refused.
* All 15 are generic `on-demand` library images keyed by prompt hash; provenance holds only a hashed demand-video id, no user id; no user uploads, library items, per-user generations or review videos moved. Prompts scanned for sensitive terms: none (bakery, shoreline, cat, bedroom, sailing ship, prism, bee and similar). 5 samples HEAD-checked (o, p, t jpeg, sizes plausible).
* No Gemini or OpenAI call was made.

## Rollback
`aws ssm delete-parameter --name /videomk/prod/clips/config` (or set image_enabled and object_enabled false; live within 60 s). Copied items: the 15 rows with `promoted_from=qa` and `promoted_at` of 2026-12-05 in `videomk-prod-catalog-items`, objects `o|p|t/<id>.jpg` and their vectors in `catalog-images`; remove by those ids.

## Still needed (owner)
For Gemini clips on prod (and QA): create SecureString `/videomk/gemini_api_key` (owner signs up; never paste in chat), then `clips_admin.py config set enabled true --stage prod` with caps. Not done: no key exists.
