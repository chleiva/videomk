"""Credits and cost model of long-video summarization (pure functions, no AWS, no wiring into the app; slice 2).

credits_for(minutes)   THE price rule (owner decision D1, 29 Nov 2026): 1 credit per STARTED 5 minutes of each video, at least 1. 4:59 -> 1, 5:00 -> 1, 5:01 -> 2, 12 min -> 3, 120 min -> 24.
estimate_cost(...)     the cost to us of processing one video, from the numbers MEASURED in slices 1 and 2 (labels: M measured, L list price, E estimate; see docs/LONG_VIDEO_SUMMARIZATION_SLICE2_2026-11-29.md):
                         speech to text = LV_TRANSCRIBE_USD_PER_MIN (lv.stt, ONE constant, 0.024 pending the lead's check in Cost Explorer) x audio minutes, per chunk job when the video is chunked
                         timeline pass  = Sonnet 5.5 per 30-minute window: (700 + 600 per source minute) tokens in, 177 per source minute out (M: 3,695 in / 887 out for 5 minutes = USD 0.0163)
                         selection      = (400 + 200 per source minute + transcript) tokens in, (300 + 5 per source minute) out (M: 1,213 in / 341 out for 5 minutes = USD 0.0058)
                         compute        = seconds of a 6 GB Lambda per source minute (scene pass + frames + audio, by resolution and codec, M on the Mac) at the Lambda list price; render per OUTPUT minute
quote(videos, ...)     credits, estimated cost, net revenue at the cheapest credit and the margin for a list of videos, plus the plan limits (Free 5 / Pro 30 / Max 120 minutes per video, 20 GB per file).
"""
import math
from typing import Any, Dict, List, Optional, Sequence, Union

from lv import ledger as lvledger, media, stt as lvstt

LV_TRANSCRIBE_USD_PER_MIN = lvstt.LV_TRANSCRIBE_USD_PER_MIN     # one constant, defined in lv.stt (env LV_TRANSCRIBE_USD_PER_MIN, default 0.024 pending verification)
CREDIT_MINUTES = 5.0
MIN_CREDITS = 1
PLAN_MAX_VIDEO_MIN = {"free": 5.0, "pro": 30.0, "max": 120.0}   # D3
MAX_FILE_BYTES = 20 * 1024 ** 3                                   # D3: 20 GB per file
# what a credit is worth to us (design section 7): Pro 14.99 / 30 = 0.50, Max 39.99 / 120 = 0.333, packs 0.40 to 0.50; after a 15 % store fee the CHEAPEST credit nets 0.283
CREDIT_NET_USD_CHEAPEST = 0.283
CREDIT_NET_USD_PRO = 0.50 * 0.85

SONNET_IN_USD_PER_TOKEN = 2.0 / 1e6      # llm.DEFAULT_PRICES, Sonnet 5.5 (L)
SONNET_OUT_USD_PER_TOKEN = 10.0 / 1e6
TIMELINE_FIXED_IN, TIMELINE_IN_PER_MIN, TIMELINE_OUT_PER_MIN, TIMELINE_MAX_OUT = 700, 600, 177, 6000     # M (slice 1: 3,695 in / 887 out for 5 min)
SELECT_FIXED_IN, SELECT_IN_PER_MIN, SELECT_FIXED_OUT, SELECT_OUT_PER_MIN, SELECT_MAX_OUT = 400, 200, 300, 5, 3000   # M for 5 min (1,213 / 341), E for the growth with length (entries 2 a minute at about 100 tokens)
TRANSCRIPT_TOKENS_MAX = 2300             # the selection prompt carries at most LV_SELECT_TRANSCRIPT_CHARS (8000) characters of transcript, 3.5 characters a token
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
RENDER_S_PER_OUTPUT_MIN = 0.14 * 60    # M: 9.3 s for 67 s of output at 720p (0.14x real time). NOT measured for 1080p/4K sources: see the slice-2 doc (the single-graph render decodes the whole source)
LAMBDA_USD_PER_S = lvledger.COMPUTE_GB * lvledger.LAMBDA_USD_PER_GB_S


def credits_for(minutes_per_video: Union[int, float]) -> int:
    """Credits for ONE video of this length in minutes: 1 per started 5 minutes, at least 1."""
    m = float(minutes_per_video)
    if m < 0 or math.isnan(m):
        raise ValueError("a video cannot have a negative length")
    return max(MIN_CREDITS, math.ceil(round(m / CREDIT_MINUTES, 9)))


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
    tout = min(TIMELINE_MAX_OUT, TIMELINE_OUT_PER_MIN * m * f)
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
    timeline = sum(_tl_usd((b - a) / 60.0, f) for a, b in media.window_plan(secs)) if secs > 0 else 0.0
    sel_in = (SELECT_FIXED_IN + SELECT_IN_PER_MIN * m) * f + min(TRANSCRIPT_TOKENS_MAX, 110 * m if has_audio else 0)
    sel_out = min(SELECT_MAX_OUT, (SELECT_FIXED_OUT + SELECT_OUT_PER_MIN * m) * f)
    selection = max(0, int(selections)) * (sel_in * SONNET_IN_USD_PER_TOKEN + sel_out * SONNET_OUT_USD_PER_TOKEN) if secs > 0 else 0.0
    compute = m * compute_seconds_per_min(cls) * LAMBDA_USD_PER_S
    render = max(0.0, float(render_output_min)) * RENDER_S_PER_OUTPUT_MIN * LAMBDA_USD_PER_S
    parts = {"transcribe": stt, "timeline": timeline, "selection": selection, "compute": compute, "render": render}
    out = {k: round(v, 6) for k, v in parts.items()}
    out["total"] = round(sum(parts.values()), 6)
    return out


def job_cap_usd(minutes_total: float) -> float:
    """The hard per-job cost cap of the design (section 7): 0.05 + 0.04 per source minute."""
    return round(0.05 + 0.04 * float(minutes_total), 4)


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
    rows: List[Dict[str, Any]] = []
    issues: List[str] = []
    for i, v in enumerate(videos):
        f = _facts(v)
        cr = credits_for(f["minutes"])
        est = estimate_cost(f["minutes"], has_audio=f["has_audio"], cls=f["cls"], profile=profile, render_output_min=f["render_output_min"])
        row_issues = []
        if f["minutes"] > limit + 1e-9:
            row_issues.append(f"video {i + 1} is {f['minutes']:g} min, the {plan} plan allows {limit:g} min per video")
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
            "enough_credits": None if balance is None else balance >= credits, "plan": plan, "transcribe_usd_per_min": LV_TRANSCRIBE_USD_PER_MIN}
