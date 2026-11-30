"""Long-video summarization by plan (R222): what each plan may do, from the plans config, with NO heavy imports (this module is imported by the capabilities Lambda, which has no numpy layer; R217).

  PLAN_MAX_VIDEO_MIN       longest video per plan (D3: Free 5 / Pro 30 / Max 120 minutes) and the tolerance rule; `lv.pricing` re-exports them (ONE definition).
  enabled(plan)            the runtime knob `lv_enabled_<plan>` of the plans config (common/plans.py KNOBS, one SSM parameter, no deploy): False = quote, start and resume answer 403 `plan_no_long_video`.
  daily_jobs(plan)         the runtime knob `lv_jobs_per_day_<plan>` (Free 2, Pro 10, Max 30): started jobs per person per UTC day. The `lv` stack's env LV_JOBS_PER_DAY, when set, is an upper bound on top of it.
  info(user)               {plan, unlimited, enabled, daily_jobs, requires_plan, ...} of one account: the answer of the launcher operation `lv_plan` (common/lv_credits.py), which is how the `lv` stack (it has no plans config) learns it.
  capabilities(...)        the `long_video` block of GET /users/{id}/capabilities.
Plans switched off (PLANS_ENABLED=0): every account is treated as Pro (the same rule as the credits operations), long videos are enabled and the daily limit is the stack's own setting.
Unlimited (staff and test) accounts are never held by the plan table: enabled, and the daily limit of the best plan.
"""
from typing import Any, Dict, Optional, Union

from common import plans
from common.photo_ids import MAX_PHOTOS as TECHNICAL_MAX_ITEMS   # the one technical ceiling of photos + videos in one video (R230)

PLAN_MAX_VIDEO_MIN = {"free": 5.0, "pro": 30.0, "max": 120.0}   # D3
LIMIT_TOLERANCE_S = 90.0     # slice 5a: a video is within the limit up to the limit + max(90 s, 3 %)
LIMIT_TOLERANCE_FRAC = 0.03
CREDIT_MINUTES = 5.0         # 1 credit per started 5 minutes of each video (lv.pricing.credits_for)
MAX_VIDEOS = TECHNICAL_MAX_ITEMS   # R230: the technical backstop of videos in one job (it was 4). The per-plan number is the SAME runtime knob as photos (`photos_per_video_<plan>`: photos and videos share one total); an unlimited account has only this backstop
MAX_JOB_MINUTES = 600.0      # R230: a job holds at most this many minutes of (trimmed) source video in all, whatever their number: 4 videos of the longest Max length (123.6 min) were 494 minutes, so nothing that worked is refused. A workflow keeps at most 25,000 history events and 13 chunks of a long video use hundreds of them: unmeasured beyond this, tune the constant after a live check
MAX_FILE_GB = 20
MIN_SOURCE_SECONDS = 1.0     # R227: the shortest source accepted (a video under one second is refused as unreadable); anything from 1 s up is summarised, 1 credit minimum, a short one is used whole when nothing else can be chosen
TRIM_MIN_SOURCE_SECONDS = 15.0   # R237: the app offers a Trim control only for videos at least this long (owner, 30 Nov); the server still accepts any valid trim
MIN_TRIM_SECONDS = 5.0       # R227: the shortest trimmed range (a source shorter than that may be taken whole); lv.trim.MIN_TRIM_S
PAUSE_SWITCH = "stop_long_video"   # the owner's pause (ops-switches item): read by the `lv` stack (lv_api.SWITCH) and shown in capabilities as `paused`


def limit_allowed_seconds(limit_minutes: Union[int, float]) -> float:
    """The longest video a plan limit accepts, in seconds: the limit + max(90 s, 3 % of the limit). 30 min -> 31:30, 5 min (Free) -> 6:30, 120 min -> 123:36."""
    secs = float(limit_minutes) * 60.0
    return secs + max(LIMIT_TOLERANCE_S, LIMIT_TOLERANCE_FRAC * secs)


def limit_allowed_minutes(limit_minutes: Union[int, float]) -> float:
    return round(limit_allowed_seconds(limit_minutes) / 60.0, 4)


def max_minutes(plan: str) -> float:
    return PLAN_MAX_VIDEO_MIN.get(plan, PLAN_MAX_VIDEO_MIN["free"])


def enabled(plan: str, cfg: Optional[Dict[str, Any]] = None) -> bool:
    return bool(plans.rights(plan, cfg)["lv_enabled"])


def daily_jobs(plan: str, cfg: Optional[Dict[str, Any]] = None) -> int:
    return int(plans.rights(plan, cfg)["lv_jobs_per_day"])


def max_videos(plan: str, unlimited: bool = False, cfg: Optional[Dict[str, Any]] = None) -> int:
    """Videos in one job for this account: the plan's total of photos and videos per video (knob `photos_per_video_<plan>`), the technical backstop for an unlimited account. Never above the backstop."""
    if unlimited:
        return MAX_VIDEOS
    return min(MAX_VIDEOS, int(plans.rights(plan, cfg)["photos_per_video"]))


def requires_plan(cfg: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """The cheapest plan with long videos on (what the refusal names as the upgrade), or None when no plan has it."""
    return plans.lowest_plan(lambda x: x["lv_enabled"], cfg)


def best_daily_jobs(cfg: Optional[Dict[str, Any]] = None) -> int:
    return max(daily_jobs(p, cfg) for p in plans.ORDER)


def info(plan: str, unlimited: bool = False, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """What one account may do with long videos now. `unlimited` accounts are never held by the plan table. With plans switched off `daily_jobs` is None (the stack's setting decides)."""
    if not plans.enabled():
        return {"plan": plan, "unlimited": bool(unlimited), "enabled": True, "daily_jobs": None, "requires_plan": None, "max_minutes": max_minutes(plan), "max_videos": MAX_VIDEOS}
    cfg = plans.config() if cfg is None else cfg
    on = True if unlimited else enabled(plan, cfg)
    return {"plan": plan, "unlimited": bool(unlimited), "enabled": on, "daily_jobs": best_daily_jobs(cfg) if unlimited else daily_jobs(plan, cfg),
            "requires_plan": None if on else requires_plan(cfg), "max_minutes": max_minutes("max" if unlimited else plan), "max_videos": max_videos(plan, unlimited, cfg)}


def refusal(i: Dict[str, Any], locale: Optional[str]) -> Dict[str, Any]:
    """The 403 body of a plan without long videos, the same shape as every other plan refusal (plans.PlanError.body): `.top` sentence when no plan has the feature."""
    err = plans.PlanError("plan_no_long_video", "lv.err.plan_no_long_video", plan=str(i.get("plan") or "free"), requires_plan=i.get("requires_plan"), feature="long_video")
    return err.body(locale)


def capabilities(plan: str, unlimited: bool, paused: bool = False, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`long_video` of GET .../capabilities (docs/LONG_VIDEO_CLIENT_CONTRACT_2026-11-29.md section 7). `enabled`: the plan has it; `available`: and nothing pauses it (the owner's stop_long_video switch).
    Show the entry point when `available`; when `enabled` is false and `requires_plan` is set, a locked entry that opens the paywall. No cost, margin or model name ever appears here."""
    i = info(plan, unlimited, cfg)
    top = max_minutes(plan if not unlimited else "max")
    return {"enabled": i["enabled"], "available": bool(i["enabled"] and not paused), "paused": bool(paused), "requires_plan": i["requires_plan"], "max_minutes": top, "max_minutes_allowed": limit_allowed_minutes(top),
            "daily_jobs": i["daily_jobs"], "credits_per_5min": 1, "credit_minutes": CREDIT_MINUTES, "max_videos": i["max_videos"], "max_job_minutes": MAX_JOB_MINUTES, "max_file_gb": MAX_FILE_GB,
            "short_source_whole": True, "trim_min_source_seconds": TRIM_MIN_SOURCE_SECONDS,   # R237: a short video is NEVER refused or warned about (any source from `min_source_seconds` up is used as it is: the result is at most the video itself); offer Trim only for sources at least `trim_min_source_seconds` long (15)
            "library_source": True,   # R237: this server accepts `videos[i].library_item_id` (a My media video read in place, no upload); an app shows My media videos as footage only when it is true (absent = the old rule: choose from the phone)
            "trim": True, "min_trim_seconds": MIN_TRIM_SECONDS, "min_source_seconds": MIN_SOURCE_SECONDS,   # R227: this server accepts `videos[i].trim {start_s, end_s}`; the clients draw the Trim control only when `trim` is true
            "plans": {p: {"enabled": enabled(p, cfg), "max_minutes": max_minutes(p), "daily_jobs": daily_jobs(p, cfg), "max_videos": max_videos(p, False, cfg)} for p in plans.ORDER}}
