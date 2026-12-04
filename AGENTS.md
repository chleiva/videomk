# Agent rules

- Run tests and verifications through `scripts/record_test_run.py --by <your-agent-label> --label <suite>` and commit the
  resulting `test-evidence/` files with the work. Non-pytest checks (QA video review, load or quality review) go in with
  `--manual --result pass|fail --notes ... --artifact ...`. Never edit `test-evidence/` by hand. See `test-evidence/README.md`.
- Do not run the full backend suite on the 16 GB laptop unless the task is designed for it; one heavy process at a time.

## Spend rules for QA and any AI/API call (owner rule, 28 Nov 2026, R182)

- Prefer deterministic checks: unit tests, recorded fixtures (saved plans, saved model outputs), local rendering of stills, geometry and score
  checks, `cdk synth`/`diff`. Test logic that does not need a model WITHOUT a model.
- LLM, speech, image/video-model and render calls are paid. Before any live call, state the expected cost in your brief or plan. Hard caps:
  one agent may spend at most USD 1.00 of live model/render cost unless the lead set a higher cap in writing; stop at the cap and report.
- At most 1-2 real videos per verification, never A/B batches of many plans on QA. Reuse existing QA videos and saved plans (scratchpad,
  tests/fixtures) before making new ones. Re-run only the case that changed.
- No parallel fan-out of paid calls (do not start several paid generations at once for a repeat check). No retry loops on paid calls.
- Record the actual spend (cost_usd + c_render + c_stt + c_vidup, plus Polly/Bedrock if called directly) in your final report and in the
  `--manual` evidence note. Weekly QA ceiling: about USD 25 in total, set by the lead.
- If something needs more than the cap (a quality study, a model comparison), ask the lead first; the lead asks the owner.
- Safety testing rule (owner, 4 Dec 2026; CLAUDE.md "Account safety"): never send harmful-category test prompts (minors, terrorism, trafficking,
  weapons, explosives, drug synthesis, doxxing, fraud deepfakes, any harmful or injection eval row) to a live model; test them only with the
  stage-1 rules, unit tests and recorded replays. Live: small benign batches, once, approved. See docs/INTAKE_AND_SAFETY.md "Live testing rule".

## Pricing rule: anything that costs us money is charged in credits at the plan's typical margin (owner rule R358, 1 Dec 2026)

- Plans: Pro USD 20 a month (200 a year), 30 credits (300 in the app at the x10 scale); Max USD 100 a month (1,000 a year), 200 credits (2,000 in the app), rollover 1 month, cap 2x. No smaller plan (a USD 5 plan was rejected).
- The typical margin is the target (Pro about 74 %, Max about 65 % after the 15 % store cut). At the lowest net value of a credit (Max, 0.425) that means one credit covers about USD 0.15 of real cost.
- Every feature, model call, render, speech, storage or analysis that costs money must be priced in credits so that this typical margin holds, measured against REAL cost (P90 including retries and repair rounds), not estimates. Be strict: charge as much as needed. A new paid path ships with its credit price, a test of that price, and a line in the margin report (`backend/scripts/margin_report.py`).
- Test and comped accounts are excluded from customer margin and ROI numbers and reported as a separate test cost.
