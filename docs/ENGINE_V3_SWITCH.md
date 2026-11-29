# Planner switch (v2 / v3): HISTORICAL

> **Removed in R210** (docs/ENGINE_V1_DECOMMISSION_2026-11-29.md). Planner v2 and the switch no longer exist: planner v3 is the only planner, a `planner` in a request is ignored, `-c planner=v3` does nothing and `-c planner=v2` is refused. This page is kept as the record of how the switch worked (old rows still carry `planner` values `v2` and `v2-fallback`; `scripts/v3_fallback_report.py` still reads them).

WP0 of `docs/ENGINE_V3_REVIEW_2026-11-29.md` (section 6). The switch ships **inert**: `v3` runs exactly the v2 director until the staged director lands in `engine/v3/`.
"Planner" means the prompts and flow inside the Plan step only. Beats, Timeline, Render, edits and everything the person sees are shared.

Values: `v2` (today) and `v3`. Anything else is rejected (request) or treated as `v2` (stored value).

## Which planner a new video gets (first that applies)

1. **The request**, testers only: body field `planner` (`"v2"` or `"v3"`) on `POST /users/{id}/videos/generate`. A tester is an account whose row in the flags table
   (`FLAGS_TABLE`, written only with admin credentials) has `planner_beta = true`, or `unlimited = true` on a stack that allows unlimited accounts (not prod). For anyone else
   the field is validated (a bad value is a 400, nothing is charged) and then ignored.
2. **The person's flag**: attribute `planner` (`"v2"` or `"v3"`) on the person's row in the flags table.
3. **The stack default**: `PLANNER_DEFAULT` on the launcher, set by `-c planner=v3` or `"planner": "v3"` in `stages.json` for the stage. Nothing set means `v2`.

The result is settled once, in `sf_launcher`, and travels with the video: it is in the workflow input and in `request_json`, the Plan step reads it, and the stored plan
(`plan["planner"]`) and the video record (`planner`) are stamped with it. `v2` is what "no value" means, so a `v2` video carries no `planner` key in its input or request
(nothing changes for v2 videos); `GET .../videos/{id}` shows `"planner": "v3"` only for v3 videos.

## How to select v3

- **One request** (tester account): `{"prompt": "...", "planner": "v3"}`.
- **One user**: with admin credentials, set the attribute on the person's flags row. Use `update-item`, not `put-item`: a put replaces the whole row (and would drop `unlimited`).
  `aws dynamodb update-item --table-name <FLAGS_TABLE> --key '{"user_id":{"S":"<cognito sub>"}}' --update-expression 'SET planner = :p' --expression-attribute-values '{":p":{"S":"v3"}}'`
  To let a person choose per request instead, set `planner_beta` to `{"BOOL": true}`.
- **The whole stack**: deploy with `-c planner=v3`, or add `"planner": "v3"` to the stage in `backend/stages.json`.

No new CloudFormation resource: one environment variable on the launcher (the main stack stays at the same resource count).

## What stays on its planner

- **Try again** (`POST .../retry`) re-plans from the stored request, so a video keeps the planner it was made with. A video made before the switch (no value) stays v2 even if
  the stack default is v3 today.
- **Resume** (`POST .../resume`) and the recovery re-entry (`V2ReEnter`) start after the Plan step from the stored plan: no planner runs.
- **Edits** (`edit_video_workflow_v2`) copy the stored plan, so `plan["planner"]` survives.
- The deck path (`DECK_TO_VIDEO`) has its own planner and is stamped `v2`.

## Roll back with one flag

- Stack: set the default back (`-c planner=v2`, or remove it from `stages.json`), one deploy, no code change. Videos already planned on v3 finish as they are.
- Faster, per account: remove or set `planner` to `v2` and clear `planner_beta` on the person's flags row. A flag of `v2` wins over a stack default of `v3`.

## Checking fallbacks

When v3 cannot write a request it hands it to v2 and the video is stamped `planner = v2-fallback`. To see how many videos did that, why, and what the failed v3 calls cost (read-only, free, projection-only scan, no user ids or emails):

```
python scripts/v3_fallback_report.py --days 7            # profile qa, region eu-west-1; --table or $VIDEOS_TABLE to name the table
```

It prints the count of videos by planner (`v2`, `v3`, `v2-fallback`, none for videos from before the stamp), the v3 fallback rate, and the reasons grouped (first 80 characters, numbers shown as N) with counts and total wasted cost.

What the plan step keeps on the video item (`engine/handlers/plan_handler.py`, `_v3_attributes`):

| Attribute | Meaning |
|---|---|
| `planner` | `v2`, `v3` or `v2-fallback`. `get_video` returns it for every video that has it. |
| `v3_fallback_reason` | Fallback only: `[stage] ExceptionType: message`, at most 300 characters. The stage is the one whose model call started last. |
| `v3_fallback_cost` | Fallback only: USD the failed v3 calls cost (already inside `c_script`, with v2's own cost). |
| `v3_stages` | Any v3 attempt: compact JSON string, `{stage: [calls, usd, tokens_in, tokens_out, cache_read, cache_write]}`. About 1 KB. |

`v3_*` attributes are never in the `get_video` answer; read them from the table. A re-plan (Try again) removes the old values. If v2 fails after v3 fell back, the video fails and keeps no fallback record (the cost is still in `c_script`).

## Guarantees checked by `backend/tests/test_planner_switch.py`

Precedence matrix; invalid values rejected; v2 as default; stamping of plan and video; the v2 prompt text is byte-identical (golden SHA-256, so v3 work cannot change v2);
v2 never imports `engine/v3` except the one dispatch in `engine/handlers/plan_handler.py`, and v3 never reads v2 prompt text; retry, resume and edits keep the planner;
the stack gains an environment variable and no resource.

## A second switch: `treatment` (on | off)

Whether planner v3 writes a producer's plan (the treatment) before the beat sheet has its own switch with the same mechanism (request option for testers, the person's flag, `TREATMENT_DEFAULT` on the launcher, off where nothing
is set, only `on` is written, "Try again" keeps it): `docs/ENGINE_V3_TREATMENT.md`.
