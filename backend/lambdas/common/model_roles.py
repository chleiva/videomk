"""Which model and effort each safety-critical small call uses: ONE place (docs/ENGINE_V3_REVIEW_2026-11-29.md section 5, the model and effort matrix).

Owner policy: a decision that blocks a request or strikes an account is not made by Haiku alone at low effort. Haiku is the first pass; the second opinion is Sonnet.
Every id can be overridden by an environment variable, read when the call is made (so a test or an operator can change it without a deploy of code).

  role              first pass / second opinion      env override
  intake_check      Haiku medium                        INTAKE_CHECK_MODEL_ID
  intake_confirm    Sonnet low                       INTAKE_CONFIRM_MODEL_ID      (a zero-tolerance verdict puts the account on hold: checked again)
  upload_safety     Haiku medium                        VIDUP_VISION_MODEL_ID
  upload_confirm    Sonnet low                       VIDUP_CONFIRM_MODEL_ID       (a sure unsafe verdict on an uploaded clip is an account strike: checked again)

Planner v3 (engine/v3/small.py, docs/ENGINE_V3_REVIEW_2026-11-29.md section 5) has its own table, V3_ROLES, below: the model and the effort of each small call of the plan step. Both are tunable
without a code change: the id by `<variable>` and the effort by the same name ending in `_EFFORT` instead of `_MODEL_ID`.

The defaults are the same ids `engine/llm.py` uses (REVIEW_MODEL_ID for Haiku, PLAN_MODEL_ID for Sonnet); this module does not import the engine package.
"""
import os
from typing import Any, Optional, Tuple

HAIKU_DEFAULT = "global.anthropic.claude-haiku-5-5"
SONNET_DEFAULT = "global.anthropic.claude-sonnet-5-5"

# role -> (override variable, which family when there is no override, effort)
ROLES = {
    "intake_check": ("INTAKE_CHECK_MODEL_ID", "haiku", "medium"),
    "intake_confirm": ("INTAKE_CONFIRM_MODEL_ID", "sonnet", "low"),
    "upload_safety": ("VIDUP_VISION_MODEL_ID", "haiku", "medium"),
    "upload_confirm": ("VIDUP_CONFIRM_MODEL_ID", "sonnet", "low"),
}


# Owner directive (2 Dec 2026): Haiku is never run below medium effort ("We cannot use low effort of Haiku. That's very bad."). ONE floor, applied where each request body is built
# (engine/llm.py complete / complete_tools, engine/v3/stages._converse, common/intake._ask_model) through floor_effort below; a call site that still says "low" is raised, not trusted.
EFFORT_RANK = {"none": 0, "minimal": 0, "low": 1, "medium": 2, "high": 3, "xhigh": 4, "max": 5}
HAIKU_MIN_EFFORT = "medium"
HAIKU_THINKING_ROOM = 2500   # tokens added to max_tokens of a Haiku call that may think: at medium the thinking counts against the limit and a cut answer reads as a refusal (media_policy)


def is_haiku(model_id: Optional[str]) -> bool:
    return "haiku" in (model_id or "").lower()


def floor_effort(model_id: Optional[str], effort: Optional[str]) -> Optional[str]:
    """The effort that is really sent. Haiku: anything below medium (low, minimal, none) and a missing value become medium; every other model and every higher effort is returned as given."""
    if not is_haiku(model_id):
        return effort
    if effort is None or EFFORT_RANK.get(str(effort).lower(), 2) < EFFORT_RANK[HAIKU_MIN_EFFORT]:
        return HAIKU_MIN_EFFORT
    return effort


def thinking_is_off(thinking: Any) -> bool:
    if isinstance(thinking, dict):
        return thinking.get("type") in ("disabled", "between_tools")
    return thinking is False or str(thinking).lower() == "off"


def haiku_max_tokens(model_id: Optional[str], max_tokens: int, thinking: Any = None) -> int:
    """max_tokens as sent: a Haiku call whose thinking is not switched off gets HAIKU_THINKING_ROOM on top of the answer's own budget (it is a limit, not a spend: unused room costs nothing)."""
    if is_haiku(model_id) and not thinking_is_off(thinking):
        return int(max_tokens) + HAIKU_THINKING_ROOM
    return max_tokens


def haiku() -> str:
    return os.environ.get("REVIEW_MODEL_ID", HAIKU_DEFAULT)


def sonnet() -> str:
    return os.environ.get("PLAN_MODEL_ID", SONNET_DEFAULT)


def model_and_effort(role: str) -> Tuple[str, str]:
    var, family, effort = ROLES[role]
    return os.environ.get(var) or (haiku() if family == "haiku" else sonnet()), effort


# Long-video summarization (lv/passes.py, docs/LONG_VIDEO_SUMMARIZATION_SLICE1_2026-11-29.md): ONE visual+transcript call per window (the timeline) and ONE selection call. A separate table (not ROLES) so the safety-role test
# that pins ROLES stays as it is; the id by `<variable>`, the effort by the same name ending in `_EFFORT`.
LV_ROLES = {
    "lv_timeline": ("LV_TIMELINE_MODEL_ID", "sonnet", "low"),
    "lv_select": ("LV_SELECT_MODEL_ID", "sonnet", "low"),
    "digest_describe": ("DIGEST_DESCRIBE_MODEL_ID", "haiku", "medium"),   # R247, the video digest: what each candidate moment shows (contact sheets of 10, like the photo catalogue)
    "digest_gist": ("DIGEST_GIST_MODEL_ID", "sonnet", "low"),          # R247: the one-paragraph gist of a source and the reason of each kept moment (ONE call per source)
}


def lv_model_and_effort(role: str) -> Tuple[str, str]:
    var, family, effort = LV_ROLES[role]
    return os.environ.get(var) or (haiku() if family == "haiku" else sonnet()), os.environ.get(var.replace("MODEL_ID", "EFFORT")) or effort


# Planner v3 small calls: role -> (override variable, which family when there is no override, effort). Thinking is OFF for all of them (a short answer inside a small max_tokens must not be eaten
# by the thinking; the structured S0 call and the rewrites do not need it). Haiku decides what is easy and reversible; what changes the words the person hears, or the look of the whole video, is Sonnet.
V3_ROLES = {
    "s0": ("V3_S0_MODEL_ID", "haiku", "medium"),                          # language + variant + producer + visual topic, ONE structured call
    "look": ("V3_LOOK_MODEL_ID", "sonnet", "low"),                     # art direction and the cartoon-scene classifier: one decision shapes the whole video
    "ground_flag": ("V3_GROUND_FLAG_MODEL_ID", "haiku", "medium"),        # which specifics of the narration the notes do not support
    "ground_rewrite": ("V3_GROUND_REWRITE_MODEL_ID", "sonnet", "low"),  # the rewrite of the flagged beats only: it changes what is said
    "polyglot_extract": ("V3_POLYGLOT_EXTRACT_MODEL_ID", "sonnet", "low"),
    "polyglot_finish": ("V3_POLYGLOT_FINISH_MODEL_ID", "sonnet", "low"),   # spoken lines in another language
    "music": ("V3_MUSIC_MODEL_ID", "haiku", "medium"),                    # a pick from a catalogue
    "background": ("V3_BACKGROUND_MODEL_ID", "haiku", "medium"),          # cosmetic
    "length_extension": ("V3_LENGTH_MODEL_ID", "sonnet", "low"),       # adds sentences from the notes to given beats
}


def v3_model_and_effort(role: str) -> Tuple[str, str]:
    var, family, effort = V3_ROLES[role]
    return os.environ.get(var) or (haiku() if family == "haiku" else sonnet()), os.environ.get(var.replace("MODEL_ID", "EFFORT")) or effort


# The producer of planner v3 (stage S1a, docs/ENGINE_V3_TREATMENT.md): the plan of what is said, by whom, with which facts, written before the beat sheet. A stage of the plan, not a small call, so it is
# not in V3_ROLES; the same rules: the id by V3_TREATMENT_MODEL_ID, the effort by V3_TREATMENT_EFFORT, no code change.
TREATMENT_ROLE = ("V3_TREATMENT_MODEL_ID", "sonnet", "medium")


def treatment_model_and_effort() -> Tuple[str, str]:
    var, family, effort = TREATMENT_ROLE
    return os.environ.get(var) or (haiku() if family == "haiku" else sonnet()), os.environ.get(var.replace("MODEL_ID", "EFFORT")) or effort


# R314, recording-led videos (engine/recording_plan.py): the ONE model call of a recording-led plan, the translation of the subtitle cues (typed JSON in and out, thinking off, checked in code). What the person
# reads over their own video: Sonnet, like the other calls that change words. Not in V3_ROLES (it is not a planner call); the same rules: the id by REC_TRANSLATE_MODEL_ID, the effort by REC_TRANSLATE_EFFORT.
REC_TRANSLATE_ROLE = ("REC_TRANSLATE_MODEL_ID", "sonnet", "low")


def rec_translate_model_and_effort() -> Tuple[str, str]:
    var, family, effort = REC_TRANSLATE_ROLE
    return os.environ.get(var) or (haiku() if family == "haiku" else sonnet()), os.environ.get(var.replace("MODEL_ID", "EFFORT")) or effort


# The request reading call (common/brief_reading.py, docs/AI_FLOW_REDESIGN.md slice 3): the Creative Brief of one request, read beside the safety check. Not a safety role (it never
# blocks anything), so it is not in ROLES; the same rules: the id by BRIEF_READING_MODEL_ID, the effort by BRIEF_READING_EFFORT, no code change. Structured answer, thinking off.
BRIEF_ROLE = ("BRIEF_READING_MODEL_ID", "haiku", "medium")


def brief_model_and_effort() -> Tuple[str, str]:
    var, family, effort = BRIEF_ROLE
    return os.environ.get(var) or (haiku() if family == "haiku" else sonnet()), os.environ.get(var.replace("MODEL_ID", "EFFORT")) or effort


# W3.3 (docs/CLIP_SHORTS.md): the ONE selection call of "Make shorts" (common/clip_shorts.SYSTEM; typed JSON in and out, thinking off, checked in code; any trouble = the deterministic choice).
# Sonnet low by the recorded comparison (tests/fixtures/clip_shorts/select_calls.json: Haiku medium 20x cheaper but kept fewer clips and opened one on the greeting); the id by
# SHORTS_SELECT_MODEL_ID, the effort by SHORTS_SELECT_EFFORT, no code change.
SHORTS_ROLE = ("SHORTS_SELECT_MODEL_ID", "sonnet", "low")


def shorts_model_and_effort() -> Tuple[str, str]:
    var, family, effort = SHORTS_ROLE
    return os.environ.get(var) or (haiku() if family == "haiku" else sonnet()), os.environ.get(var.replace("MODEL_ID", "EFFORT")) or effort
