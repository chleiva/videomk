"""Planner v3 (docs/ENGINE_V3_REVIEW_2026-11-29.md). It may import the deterministic helpers of the v2 modules (validators, policies, length, voices), never their prompt
text, and nothing in v2 imports this package except the one dispatch in engine/handlers/plan_handler.py (tests/test_planner_switch.py checks both directions)."""
