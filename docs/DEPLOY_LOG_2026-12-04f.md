# Deploy log, round 7 (4 Dec 2026): combined release at code tip c3b33442

Plan: docs/DEPLOY_PLAN_ROUND7.md. Owner: low on credits, deploy soon; paid checks parked (docs/PARKED_2026-12-04.md).

| What | Result |
|---|---|
| QA backend `videomk-qa`, `-vidup`, `-lv`, `-lvd` | UPDATE_COMPLETE 18:11 to 18:16 UTC (about 59 s each) |
| Prod backend `videomk-prod-vidup`, `videomk-prod`, `-lv`, `-lvd` | UPDATE_COMPLETE 18:18 to 18:23 UTC |
| Web app `app.videomk.com` (`site.sh app`, R441/R446 prod values) | deployed; no QA host or client id in `build/app`; /signin 200 |
| Public site `videomk.com` (`site.sh build` + `videomk-site`) | deployed; /, /ko/, /ja/ 200; bakery present. App-site CloudFront redirect for /ko and /ja not part of this round |
| QA knobs set ON | narration_cjk_on, voice_longform_on, enumeration_check_on, number_localise_on, guardrails_shadow_on, guardrails_output_shadow_on |
| Prod knobs | none changed; before and after `config show` identical (`diff` empty). Must-nots all OFF |
| Guardrail | prod `hnrossqpga9b`, QA `jfxyyql09dri`, version DRAFT, shadow only |
| Live model/render spend | USD 0 (no QA video made; German, ja, ko, enumeration and guardrail checks parked) |

Rollback: see plan section 8 (QA 7a771762 / d310d3b6, prod d310d3b6, knob snapshots in the scratchpad `d7/knobs`, round 6 web copies).
Mobile: iOS 68 and Android 484786 (QA-pointing) run by a separate agent, results in the owner report.
