"""Which model and effort each safety-critical small call uses: ONE place (docs/ENGINE_V3_REVIEW_2026-11-29.md section 5, the model and effort matrix).

Owner policy: a decision that blocks a request or strikes an account is not made by Haiku alone at low effort. Haiku is the first pass; the second opinion is Sonnet.
Every id can be overridden by an environment variable, read when the call is made (so a test or an operator can change it without a deploy of code).

  role              first pass / second opinion      env override
  intake_check      Haiku low                        INTAKE_CHECK_MODEL_ID
  intake_confirm    Sonnet low                       INTAKE_CONFIRM_MODEL_ID      (a zero-tolerance verdict puts the account on hold: checked again)
  upload_safety     Haiku low                        VIDUP_VISION_MODEL_ID
  upload_confirm    Sonnet low                       VIDUP_CONFIRM_MODEL_ID       (a sure unsafe verdict on an uploaded clip is an account strike: checked again)

The defaults are the same ids `engine/llm.py` uses (REVIEW_MODEL_ID for Haiku, PLAN_MODEL_ID for Sonnet); this module does not import the engine package.
"""
import os
from typing import Tuple

HAIKU_DEFAULT = "global.anthropic.claude-haiku-5-5"
SONNET_DEFAULT = "global.anthropic.claude-sonnet-5-5"

# role -> (override variable, which family when there is no override, effort)
ROLES = {
    "intake_check": ("INTAKE_CHECK_MODEL_ID", "haiku", "low"),
    "intake_confirm": ("INTAKE_CONFIRM_MODEL_ID", "sonnet", "low"),
    "upload_safety": ("VIDUP_VISION_MODEL_ID", "haiku", "low"),
    "upload_confirm": ("VIDUP_CONFIRM_MODEL_ID", "sonnet", "low"),
}


def haiku() -> str:
    return os.environ.get("REVIEW_MODEL_ID", HAIKU_DEFAULT)


def sonnet() -> str:
    return os.environ.get("PLAN_MODEL_ID", SONNET_DEFAULT)


def model_and_effort(role: str) -> Tuple[str, str]:
    var, family, effort = ROLES[role]
    return os.environ.get(var) or (haiku() if family == "haiku" else sonnet()), effort
