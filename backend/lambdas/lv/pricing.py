"""Credits and cost model of long-video summarization (pure functions, no AWS, no wiring into the app; slice 2).

credits_for(minutes)   THE price rule (owner decision D1, 29 Nov 2026): 1 credit per STARTED 5 minutes of each video, at least 1. 4:59 -> 1, 5:00 -> 1, 5:01 -> 2, 12 min -> 3, 120 min -> 24.
estimate_cost(...)     the cost to us of processing one video, from the numbers MEASURED in slices 1 and 2 (labels: M measured, L list price, E estimate; see docs/LONG_VIDEO_SUMMARIZATION_SLICE2_2026-11-29.md):
                         speech to text = LV_TRANSCRIBE_USD_PER_MIN (lv.stt, ONE constant, 0.006 = the AWS Price List value, read 29 Nov 2026) x audio minutes, per chunk job when the video is chunked
                         timeline pass  = Sonnet 5.5 per 30-minute window: (2000 + 350 per source minute) tokens in, (400 + 50 per source minute) out (slice 5a, fitted to the measured jobs, see BEDROCK_SAFETY)
                         selection      = (400 + 200 per source minute + transcript) tokens in, (300 + 5 per source minute) out (M: 1,213 in / 341 out for 5 minutes = USD 0.0058); both Bedrock parts are multiplied by BEDROCK_SAFETY
                         compute        = seconds of a 6 GB Lambda per source minute (scene pass + frames + audio, by resolution and codec, M on the Mac) x COMPUTE_CALIBRATION (R213, the real Lambda bill) at the Lambda list price; render per OUTPUT minute (R213: 33 s)
quote(videos, ...)     credits, estimated cost, net revenue at the cheapest credit and the margin for a list of videos, plus the plan limits (Free 5 / Pro 30 / Max 120 minutes per video, 20 GB per file).
"""
import math
from typing import Any, Dict, List, Optional, Sequence, Union

from common import lv_plan
from lv import entries as lventries, ledger as lvledger, media, stt as lvstt

LV_TRANSCRIBE_USD_PER_MIN = lvstt.LV_TRANSCRIBE_USD_PER_MIN     # one constant, defined in lv.stt (env LV_TRANSCRIBE_USD_PER_MIN, default 0.006, the Price List value)
CREDIT_MINUTES = 5.0
MIN_CREDITS = 1
PLAN_MAX_VIDEO_MIN = lv_plan.PLAN_MAX_VIDEO_MIN   # D3 (R222: defined in common/lv_plan.py, which the capabilities Lambda can import without heavy modules)
# slice 5a, owner rule "features are not blocked, they are priced": a video is within the plan limit when its length is at most the limit + max(90 s, 3 %). A "30-minute" phone video is 30.27 minutes.
JOB_CAP_FIXED_USD, JOB_CAP_USD_PER_MIN = 0.05, 0.025
LIMIT_TOLERANCE_S = lv_plan.LIMIT_TOLERANCE_S
LIMIT_TOLERANCE_FRAC = lv_plan.LIMIT_TOLERANCE_FRAC
MAX_FILE_BYTES = 20 * 1024 ** 3                                   # D3: 20 GB per file
# what a credit is worth to us (design section 7): Pro 20.00 / 30 = 0.667, Max 100.00 / 200 = 0.500 (25 percent below Pro, owner 1 Dec 2026), after a 15 % store fee the CHEAPEST credit (Max yearly 1000 / 12 / 200) nets 0.354
CREDIT_NET_USD_CHEAPEST = 0.354
CREDIT_NET_USD_PRO = 0.50 * 0.85

SONNET_IN_USD_PER_TOKEN = 2.0 / 1e6      # llm.DEFAULT_PRICES, Sonnet 5.5 (L)
SONNET_OUT_USD_PER_TOKEN = 10.0 / 1e6
# slice 5a: fitted to the measured Bedrock cost (timeline + selection) of the real jobs: 33 s USD 0.0121 (slice 3 smoke), 5 min 0.0221 (slice 1), 12.15 min 0.0520 (slice 3, eleven concatenated clips: profile C), 30.27 min 0.0511 (the live test of 29 Nov);
# the old constants (700 + 600 per minute in, 177 per minute out) put the 30-minute job at 0.113, 2.2x its real cost. The base fit is about 1.0x to 1.4x of those four jobs; BEDROCK_SAFETY then lifts it to at least 1.3x of each.
TIMELINE_FIXED_IN, TIMELINE_IN_PER_MIN, TIMELINE_FIXED_OUT, TIMELINE_OUT_PER_MIN, TIMELINE_MAX_OUT = 2000, 350, 400, 50, 6000
BEDROCK_SAFETY = 1.4
SELECT_FIXED_IN, SELECT_IN_PER_MIN, SELECT_FIXED_OUT, SELECT_OUT_PER_MIN, SELECT_MAX_OUT = 400, 200, 300, 5, 3000   # M for 5 min (1,213 / 341), E for the growth with length (entries 2 a minute at about 100 tokens)
# R231: the selection prompt carries at most LV_SELECT_TRANSCRIPT_CHARS (24000, it was 8000) characters of transcript text plus about 12 characters of line prefix per 1,000 (one line per scene or per 60 s slice), 3.5 characters a token (the guard's count);
# continuous speech is about 1,170 characters a minute with its speaker and time markers (R231 measure on 10 minutes of the StarTalk interview: 1,034 of text, 1,166 with markers), so 330 tokens a minute until the cap
TRANSCRIPT_TOKENS_MAX = int(lventries.TRANSCRIPT_CHARS * 1.03 / 3.5) + 1
TRANSCRIPT_TOKENS_PER_MIN = 330
PROFILE_TOKEN_FACTOR = {"A": 0.8, "B": 1.0, "C": 1.5}   # E: A lecture (few frames), B phone vlog (the measured one), C fast cuts / 4K (more frames and entries)

# seconds of a 6 GB Lambda per source minute: scene pass (60 / x, x = real-time multiple of the keyframe-first pass, M on the 16 GB Mac, 3 threads, other agents running (load average 4 to 8), synthetic 3-minute files with a cut every 15 s: 22 % of the video was examined at full rate) + frame grabbing (M) + audio (M, 0.12)
VIDEO_CLASSES = {
    "720p_h264": {"scene_x": 146.0, "frames_s_per_min": 0.68},      # frames: slice 1 (streamed decode, 3.4 s for 5 min)
    "1080p_h264": {"scene_x": 38.7, "frames_s_per_min": 0.40},      # frames: seek per frame, 24 frames per 3 min, 1.2 s
    "4k_h264": {"scene_x": 13.1, "frames_s_per_min": 1.17},
    "4k_hevc": {"scene_x": 10.9, "frames_s_per_min": 1.43},
    "4k_hevc10": {"scene_x": 7.4, "frames_s_per_min": 1.60},        # frames: E (as 4k_hevc, a little more for 10-bit)
}
AUDIO_S_PER_MIN = 0.12
# R213: the compute estimate follows the real Lambda bill. The tables above are seconds of a 6 GB Lambda MEASURED ON THE MAC; the two live jobs (CloudWatch REPORT lines, billed seconds x memory, QA, 29 Nov 2026) cost more:
#   120 min, 720p class: scenes 175 s x 6 GB + timeline (4 windows) 212 s x 6 GB + stt 50 s x 3 GB + the small functions = 2,494 GB-s before the render (1,946 GB-s with the timeline function at 3,008 MB instead of 6,144, see lv_stack.py),
#   estimate was 145 s x 6 GB = 871 GB-s: 2.2x. 30 min: 292 GB-s at the new size against an estimate of 220: 1.3x (a 30-minute clip with fewer cuts). One factor for all classes, set from the worse job (E for 1080p and 4K: not measured live).
#   Render of 14 segments + the join for a 5-minute cut: 994 GB-s = 166 s of 6 GB, 33 s per output minute (it was 8.4: every segment pays its own ffmpeg start, the source read and the upload; the 30-minute job: 534 GB-s).
COMPUTE_CALIBRATION = 2.25
RENDER_S_PER_OUTPUT_MIN = 33.0         # 6 GB seconds per OUTPUT minute, M on the 2-hour run (R213); it was 0.14 x 60 from a Mac run of 67 s of output
LAMBDA_USD_PER_S = lvledger.COMPUTE_GB * lvledger.LAMBDA_USD_PER_GB_S


def credits_for(minutes_per_video: Union[int, float]) -> int:
    """Credits for ONE video of this length in minutes: 1 per started 5 minutes, at least 1."""
    m = float(minutes_per_video)
    if m < 0 or math.isnan(m):
        raise ValueError("a video cannot have a negative length")
    return max(MIN_CREDITS, math.ceil(round(m / CREDIT_MINUTES, 9)))


def limit_allowed_seconds(limit_minutes: Union[int, float]) -> float:
    """The longest video a plan limit accepts, in seconds: the limit + max(90 s, 3 % of the limit). 30 min -> 31:30, 5 min (Free) -> 6:30, 120 min -> 123:36. ONE rule for the quote (here) and for the launcher-side reserve
    (common/lv_credits.py): features are not blocked, they are priced, and a phone video called "30 minutes" is often 30:16. Defined in common/lv_plan.py."""
    return lv_plan.limit_allowed_seconds(limit_minutes)


def limit_allowed_minutes(limit_minutes: Union[int, float]) -> float:
    return lv_plan.limit_allowed_minutes(limit_minutes)


def within_plan_limit(minutes: Union[int, float], limit_minutes: Union[int, float]) -> bool:
    """True when a video of `minutes` is within the plan limit with the tolerance (the credits still follow the REAL length, see credits_for)."""
    return float(minutes) * 60.0 <= limit_allowed_seconds(limit_minutes) + 1e-6


def credits_for_seconds(seconds: float) -> int:
    return credits_for(float(seconds) / 60.0)


def video_class(width: int = 0, height: int = 0, codec: str = "h264", bit_depth: int = 8) -> str:
    """The measured class a video falls in: by the long edge (up to 1280: 720p, up to 1920: 1080p, above: 4K) and by codec/bit depth for 4K."""
    edge = max(int(width or 0), int(height or 0))
    if edge <= 1280:
        return "720p_h264"
    if edge <= 1920:
        return "1080p_h264"
    if str(codec or "").lower() in ("hevc", "h265"):
        return "4k_hevc10" if int(bit_depth or 8) > 8 else "4k_hevc"
    return "4k_h264"


def compute_seconds_per_min(cls: str) -> float:
    c = VIDEO_CLASSES[cls]
    return 60.0 / c["scene_x"] + c["frames_s_per_min"] + AUDIO_S_PER_MIN


def _tl_usd(m: float, f: float) -> float:
    tin = (TIMELINE_FIXED_IN + TIMELINE_IN_PER_MIN * m) * f
    tout = min(TIMELINE_MAX_OUT, (TIMELINE_FIXED_OUT + TIMELINE_OUT_PER_MIN * m) * f)
    return tin * SONNET_IN_USD_PER_TOKEN + tout * SONNET_OUT_USD_PER_TOKEN


def estimate_cost(minutes: float, *, has_audio: bool = True, cls: str = "1080p_h264", profile: str = "B", render_output_min: float = 0.0, selections: int = 1, chunked: Optional[bool] = None,
                  transcribe_usd_per_min: Optional[float] = None) -> Dict[str, float]:
    """Cost to us of one video of `minutes`, in USD, by part. `render_output_min` is the length of a rendered cut (0 = timeline and selection only). `selections` counts selection calls (the first one is part of the job,
    re-selections are included free up to 3 by the design, so they count here). `chunked` defaults to a video longer than 30 minutes (one Transcribe job per 10-minute chunk, each billed for its overlap too)."""
    m = max(0.0, float(minutes))
    secs = m * 60.0
    f = PROFILE_TOKEN_FACTOR.get(profile, 1.0)
    rate = LV_TRANSCRIBE_USD_PER_MIN if transcribe_usd_per_min is None else float(transcribe_usd_per_min)
    chunked = (secs > media.WINDOW_S) if chunked is None else chunked
    if not has_audio or secs <= 0:
        stt = 0.0
    elif chunked:
        stt = sum(lvstt.billed_seconds(b - a) for a, b in media.chunk_plan(secs)) / 60.0 * rate
    else:
        stt = lvstt.billed_seconds(secs) / 60.0 * rate
    timeline = BEDROCK_SAFETY * sum(_tl_usd((b - a) / 60.0, f) for a, b in media.window_plan(secs)) if secs > 0 else 0.0
    sel_in = (SELECT_FIXED_IN + SELECT_IN_PER_MIN * m) * f + min(TRANSCRIPT_TOKENS_MAX, TRANSCRIPT_TOKENS_PER_MIN * m if has_audio else 0)
    sel_out = min(SELECT_MAX_OUT, (SELECT_FIXED_OUT + SELECT_OUT_PER_MIN * m) * f)
    selection = BEDROCK_SAFETY * max(0, int(selections)) * (sel_in * SONNET_IN_USD_PER_TOKEN + sel_out * SONNET_OUT_USD_PER_TOKEN) if secs > 0 else 0.0
    compute = m * compute_seconds_per_min(cls) * COMPUTE_CALIBRATION * LAMBDA_USD_PER_S
    render = max(0.0, float(render_output_min)) * RENDER_S_PER_OUTPUT_MIN * LAMBDA_USD_PER_S
    parts = {"transcribe": stt, "timeline": timeline, "selection": selection, "compute": compute, "render": render}
    out = {k: round(v, 6) for k, v in parts.items()}
    out["total"] = round(sum(parts.values()), 6)
    return out


def job_cap_usd(minutes_total: float) -> float:
    """The hard per-job cost cap (slice 5a): 0.05 + 0.025 per source minute. It was 0.05 + 0.04 while Transcribe was assumed at 0.024 a minute; at the real 0.006 the estimate of a job is about 0.0099 a minute
    (profile B, 1080p, a render of 10 %), so the cap is 2.8x to 3.1x the estimate for profile B at any length (2.1x to 2.3x for the worst profile C, 4K HEVC 10-bit) and about 3.3x the real cost of the 30-minute live job
    (0.245 against a cap of 0.807, it was 1.26). It still stops a runaway loop: about three complete jobs of paid steps."""
    return round(JOB_CAP_FIXED_USD + JOB_CAP_USD_PER_MIN * float(minutes_total), 4)


def _facts(v: Union[int, float, Dict[str, Any]]) -> Dict[str, Any]:
    if isinstance(v, dict):
        minutes = float(v["minutes"]) if "minutes" in v else float(v.get("duration_s", 0.0)) / 60.0
        return {"minutes": minutes, "has_audio": bool(v.get("has_audio", True)), "size_bytes": int(v.get("size_bytes") or 0),
                "cls": v.get("cls") or video_class(v.get("width", 0), v.get("height", 0), v.get("codec", "h264"), v.get("bit_depth", 8)), "render_output_min": float(v.get("render_output_min", 0.0))}
    return {"minutes": float(v), "has_audio": True, "size_bytes": 0, "cls": "1080p_h264", "render_output_min": 0.0}


def quote(videos: Sequence[Union[int, float, Dict[str, Any]]], *, plan: str = "pro", credit_net_usd: float = CREDIT_NET_USD_CHEAPEST, profile: str = "B", balance: Optional[int] = None) -> Dict[str, Any]:
    """The quote for a list of videos (each: minutes, or {minutes | duration_s, has_audio, width, height, codec, bit_depth, size_bytes, render_output_min}).
    Returns {videos: [{minutes, credits, est_usd, breakdown, issues}], credits, est_usd, net_revenue_usd, margin_x (net revenue / cost), gross_margin_pct, job_cap_usd, ok, issues, enough_credits}.
    `issues` are the plan limits hit (video longer than the plan allows, file over 20 GB) and a cost above the job cap; `ok` is False when there is any. Credits are the exact price (a pure function of the lengths); est_usd is an estimate."""
    limit = PLAN_MAX_VIDEO_MIN.get(plan, PLAN_MAX_VIDEO_MIN["free"])
    allowed = limit_allowed_minutes(limit)
    rows: List[Dict[str, Any]] = []
    issues: List[str] = []
    for i, v in enumerate(videos):
        f = _facts(v)
        cr = credits_for(f["minutes"])
        est = estimate_cost(f["minutes"], has_audio=f["has_audio"], cls=f["cls"], profile=profile, render_output_min=f["render_output_min"])
        row_issues = []
        if not within_plan_limit(f["minutes"], limit):
            row_issues.append(f"video {i + 1} is {f['minutes']:.2f} min, the {plan} plan allows {limit:g} min per video ({allowed:g} min with the usual tolerance)")
        if f["size_bytes"] > MAX_FILE_BYTES:
            row_issues.append(f"video {i + 1} is over 20 GB")
        issues += row_issues
        rows.append({"minutes": round(f["minutes"], 3), "credits": cr, "est_usd": est["total"], "breakdown": est, "issues": row_issues})
    credits = sum(r["credits"] for r in rows)
    usd = round(sum(r["est_usd"] for r in rows), 6)
    minutes_total = sum(r["minutes"] for r in rows)
    cap = job_cap_usd(minutes_total)
    if usd > cap:
        issues.append(f"estimated cost {usd:.2f} USD is above the job cap {cap:.2f} USD")
    revenue = round(credits * credit_net_usd, 4)
    return {"videos": rows, "credits": credits, "est_usd": usd, "net_revenue_usd": revenue, "margin_x": round(revenue / usd, 2) if usd > 0 else None,
            "gross_margin_pct": round(100.0 * (revenue - usd) / revenue, 1) if revenue > 0 else None, "job_cap_usd": cap, "ok": not issues, "issues": issues,
            "enough_credits": None if balance is None else balance >= credits, "plan": plan, "max_video_minutes": limit, "max_video_minutes_allowed": allowed, "transcribe_usd_per_min": LV_TRANSCRIBE_USD_PER_MIN}
