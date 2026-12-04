#!/usr/bin/env python3
"""Realized margin per price class and per plan, from the stage's videos table (R358, docs/PRICING_MARGIN_R358.md).

  python scripts/margin_report.py [--profile qa] [--region eu-west-1] [--stage qa] [--since 2026-11-24] [--no-lv] [--emit-table] [--json]

READ-ONLY. One scan of the videos table with a PROJECTION of numeric / structural fields only: never the prompt, title, narration, request JSON, e-mail. The user id is read only
to decide "test account" (an entitlement with source `admin`, an AccountFlags row with `unlimited` or `test_account`, a video row whose plan is `test`, the `qa-selft` self-test users)
and is never printed or stored: only the boolean survives.

The owner's rule (R358, 1 Dec 2026): Pro USD 20 for 30 credits, Max USD 100 for 200 credits a month; after the 15 % store cut the lowest net per credit is Max monthly 85 / 200 = 0.425
(Pro monthly 17 / 30 = 0.567). The TYPICAL margin is the target (Max about 65 %), so one credit must cover about USD 0.15 of real cost: 0.425 x (1 - 0.65) = 0.149.
  required credits of a class = ceil(P90 real cost / 0.15)  (n >= 5),  ceil(max x SAFETY / 0.15)  (n < 5, a stated safety factor)
Real cost of a video = `cost_usd` + `c_render` (c_render is NOT inside cost_usd; c_stt, c_vidup, c_intake, c_script, c_speech, c_research, c_photos are) + `--allowance` (default 0.02 per
completed video: what the row does not track, the same allowance price_floor uses).

The class table is per STARTED minute (what a credit pays for: a 45 s video is billed one minute), so classes of mixed length compare.
Pure functions (`classify`, `facts`, `analyse`) take plain dicts: the tests feed fixtures, no AWS.
"""
import argparse
import collections
import json
import math
import sys
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

NET_PER_CREDIT = {"free": 0.0, "pro": 17.0 / 30.0, "max": 85.0 / 200.0}   # monthly plans after the 15 % store cut; yearly is lower (see the doc)
USD_PER_CREDIT = 0.15          # the cost one credit may cover at the Max monthly typical margin
SAFETY = 1.3                   # n < 5: the worst row seen times this (a small sample hides its tail)
MIN_N = 5                      # P90 needs at least this many rows
V2_PER_MIN = {"hd": 1.0, "4k": 6.0}   # the v2 knobs at scale 10 (credits_per_output_minute 10, credits_4k_multiplier 6) in credit-minutes: the price a class would have after the flip, extras (sources, attachments) not included
ALLOWANCE = 0.02               # USD per completed video that the row does not track
MAX_MINUTES = 12
OVERPRICED_RATIO = 1.5         # charged per minute above this times the need = overpriced
C_BRIEF_P90_MAX = 0.005        # USD: the request reading call (docs/AI_FLOW_REDESIGN.md section 5, R358) is part of every video's base cost while its P90 stays under this (under 4 % of one credit); above it the line says OVER and it needs a price
C_BRIEF_MEASURED = {"n": 323, "warm_p90": 0.00016, "plain_p90": 0.000551, "cold_p90": 0.00066, "cold_max": 0.000903}   # USD per request, the reading eval of 3 Dec 2026 (tests/fixtures/creative_brief/reading_recorded.json, tokens from the API): prompt read from the cache / no cache / written to the cache; pinned by tests/test_margin_report_r358.py
# The degrade ladder's own repair rounds (docs/AI_FLOW_REDESIGN.md appendix A9, knob `degrade_ladder_on`; R358): the extra round of the 10 % rule (stage s1x) and a round made only for what
# the brief asked (stage s1b). They are repair rounds like s1r, inside cost_usd and so inside every class's P90 and price floor; no credit price of their own while the P90 of the videos that
# carry the line stays at or under two repair rounds at the measured mean of one (USD 0.0305 a call: 27 calls, USD 0.824, docs/AI_AUDIT_2026-12-01.md section 5) = 0.4 credit.
C_LADDER_P90_MAX = 0.061
C_LADDER_ROUND_MEAN = 0.0305   # USD, one beat-sheet repair call, measured before the knob `ai_repair_as_new_request` made it a smaller request
# Script mode (docs/SCRIPT_MODE.md, AI flow slice 7, knob `script_mode_on`; R358): the creator's text is narrated as written and the length (so the credits per started minute) follows the text.
# It removes the lengthening call and the fact rewrite and adds the text to the writer's prompt (about USD 0.005 for a 12-minute text): no price of its own while a script-mode
# video costs per started minute at most SCRIPT_PER_MIN_RATIO times what the other videos cost (P90 against P90); above it the line says OVER and it needs a price.
SCRIPT_PER_MIN_RATIO = 1.10
# The fact check on every scene (docs/FACT_CHECK_COVERAGE_R461.md "Slice 9", knob `grounding_all_beats_on`; R358): one small FLAG call per 14 beats and one REWRITE call per batch with a
# flagged beat. Measured 4 Dec 2026 (tests/fixtures/fact_check_s9/live_calls.json, 4 real calls): a FLAG call USD 0.00028 to 0.00066, the REWRITE of 14 flagged beats USD 0.0125; worst case
# (every beat of every batch flagged and rewritten) USD 0.0132 per 14 beats = about USD 0.0057 per minute at 6 beats a minute. Base cost (inside cost_usd and every class's P90) while the P90 per
# started minute of the videos that carry `c_ground` stays at or under C_GROUND_PER_MIN_MAX (5 % of a credit a minute, above the measured worst case); above it the line says OVER: needs a price.
C_GROUND_PER_MIN_MAX = 0.0075
C_GROUND_MEASURED = {"calls": 4, "flag_min": 0.0002833, "flag_max": 0.0006562, "rewrite_14": 0.012532, "worst_per_14_beats": 0.0131882, "beats_per_min": 6}
# No narration (docs/NARRATION_PACE.md, AI flow slice 8, knob `narration_off_on`; owner decision 5: the SAME credit price at launch): no speech is made (no `c_speech`, no pronounce
# call) and the render is the same, so a no-narration video must cost per started minute NO MORE than the narrated ones (P90 against P90); above it the line says OVER and the
# same-price decision must be revisited. Pace (knob `pace_on`) adds a local time-stretch of the speech (ffmpeg, a few ms a beat): no line of its own.
NARRATION_OFF_PER_MIN_RATIO = 1.00
# W3.2 (docs/MAKE_ANOTHER.md): "the same video in another shape or language" (rows with `reuse_kind`) is a price class of its own, priced by its own knobs (common/video_reuse.price):
# its real cost per started minute (P90) must stay under what its price covers at USD 0.015 a reference credit; above it the line says OVER: the reuse_* knobs need new numbers.
REUSE_KINDS = ("shape", "language")
# R523 (docs/GUARDRAILS_DESIGN.md section 9): Amazon Bedrock Guardrails, the INPUT check (request text, document sample; inside c_intake) and the OUTPUT check of the finished
# plan (and its one rewrite), together `c_guard` on the video row (inside cost_usd). Price list eu-west-1, 4 Dec 2026: USD 0.15 per 1,000 text units for content filters and
# the same for denied topics (a text unit is up to 1,000 characters). A plain request: 2 units = USD 0.0003; a 12-minute script read on the way out: about USD 0.005.
# Base cost while the P90 of the videos that carry c_guard stays at or under C_GUARD_P90_MAX (5 % of a credit); above it the line says OVER: needs a price.
C_GUARD_P90_MAX = 0.0075
# Speech by Polly engine (4 Dec 2026, knob `voice_longform_on`, docs/VOICE_MUSIC_PICKER.md "Long-form voices and their price"; R358): c_speech per started minute grouped by the engine the
# narration used (row `speech_engine`, written by the plan step; a row without it is generative, the engine of every video before the knob). Long-form (USD 100 per 1M characters, list) costs
# about 3.33x generative (30): a long-form video pays `longform_credits_per_minute` on top (row `price_longform`, ledger credits). The line checks the surcharge against the MEASURED extra
# (long-form P90 minus generative P90, per started minute) at USD_PER_CREDIT a credit, and counts the long-form videos the quote did not foresee (absorbed: no `price_longform`).
LONGFORM_EXPECTED_EXTRA_PER_MIN = 0.1155   # USD: P90 1,100 characters a spoken minute x 1.5 (register retakes, repair rounds) x (100 - 30) per 1M characters
C_GUARD_EXPECTED = {"request": 0.0003, "document_10_pages": 0.0012, "script_per_minute": 0.0004, "script_12_min": 0.0048, "rewrite_haiku": 0.002}
PROJECTION = ["status", "created_at", "look", "resolution", "duration_s", "auto_minutes_resolved", "credits_charged", "free_credits", "quoted_credits", "credit_scale", "cost_usd", "c_render",
              "c_stt", "c_vidup", "c_script", "c_intake", "c_guard", "c_brief", "c_ladder", "c_ground", "c_polly", "c_speech", "c_research", "c_photos", "c_stock", "c_deck", "c_digest", "n_attach", "own_media_only", "script_mode", "narration", "plan", "edit_route", "reuse_kind", "reuse_units", "c_reuse", "shorts_of", "shorts_units", "c_shorts_select", "shorts_offer_usd", "shorts_made",
              "speech_engine", "price_longform",
              "refunded", "planner", "user_id", "media_stats", "illus_line", "illus_made", "illus_generated", "illus_refund_credits"]   # (R521: media_stats carries the picture choice's delivered record and the illustrations made; R533: the line, the counts, what came back)
LV_PROJECTION = ["state", "credits", "credits_refunded", "usd_bedrock_micros", "usd_compute_micros", "usd_transcribe_micros", "render_output_min", "target_s", "settled", "user_id"]


def num(v: Any) -> float:
    if isinstance(v, bool):
        return 0.0
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def pct(xs: Sequence[float], p: float) -> float:
    """Nearest rank, no interpolation: with a small n the P90 is a real video (usually the worst or second worst)."""
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, math.ceil(p / 100.0 * len(xs)) - 1))] if xs else float("nan")


def median(xs: Sequence[float]) -> float:
    xs = sorted(xs)
    if not xs:
        return float("nan")
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2.0


def started_minutes(r: Dict[str, Any]) -> int:
    asked = num(r.get("auto_minutes_resolved")) or num(r.get("duration_s")) / 60.0 or 1.0
    return max(1, min(MAX_MINUTES, math.ceil(round(asked, 6))))


def recording_state(r: Dict[str, Any]) -> Optional[str]:
    """None when the video is not recording-led, else 'plain' | 'split' | 'director' (R328 director with cutaways, R346 split layout)."""
    er = r.get("edit_route")
    if not isinstance(er, dict) or er.get("route") != "recording":
        return None
    director = er.get("director") if isinstance(er.get("director"), dict) else {}
    split = er.get("split") if isinstance(er.get("split"), dict) else {}
    layout = str(er.get("layout") or "")
    if split or "split" in layout.lower():
        return "split"
    if director.get("cutaways") or num(director.get("supplement")) > 0:
        return "director"
    return "plain"


def classify(r: Dict[str, Any]) -> str:
    """The price class of a finished video row: base class + ' 4K' at 2160p."""
    look = r.get("look") if isinstance(r.get("look"), dict) else {}
    applied = look.get("applied")
    rec = recording_state(r)
    if r.get("shorts_of"):   # W3.3: a short cut from a recording (its own price: common/clip_shorts.price); never mixed into the recording-led class of the first video
        return "shorts" + (" 4K" if (r.get("resolution") or "1080p") == "2160p" else "")
    if r.get("reuse_kind") in REUSE_KINDS:   # W3.2: its own class (a render of a stored plan, or one translation and new speech): never mixed into the class of the first video
        return f"reuse: {r['reuse_kind']}" + (" 4K" if (r.get("resolution") or "1080p") == "2160p" else "")
    media = num(r.get("c_photos")) > 0 or num(r.get("c_vidup")) > 0 or num(r.get("n_attach")) > 0 or bool(r.get("own_media_only"))
    if rec:
        base = {"plain": "recording-led plain", "split": "recording-led split layout", "director": "recording-led director extras"}[rec]
    elif num(r.get("c_deck")) > 0:
        base = "deck"
    elif applied == "cartoon":
        base = "cartoon"
    elif applied == "whiteboard":
        base = "whiteboard (sketch)"
    elif media:
        base = "photo / own-media montage"
    elif applied == "real":
        base = "real stock footage"
    else:
        base = "look not recorded"
    return base + (" 4K" if (r.get("resolution") or "1080p") == "2160p" else "")


def facts(r: Dict[str, Any], allowance: float = ALLOWANCE) -> Optional[Dict[str, Any]]:
    """The numbers of one completed, not refunded row (nothing personal). None for anything else."""
    if r.get("status") != "COMPLETE" or r.get("refunded"):
        return None
    scale = max(1.0, num(r.get("credit_scale")) or 1.0)
    started = started_minutes(r)
    cost = num(r.get("cost_usd")) + num(r.get("c_render")) + allowance
    return {"class": classify(r), "plan": str(r.get("plan") or "?"), "started": started, "cost": cost, "per_min": cost / started, "has_render": "c_render" in r,
            "charged": (num(r.get("credits_charged")) - num(r.get("illus_refund_credits"))) / scale, "free": num(r.get("free_credits")) / scale,   # R533: the returned part of the illustrations line is not revenue
            "res": r.get("resolution") or "1080p", "day": str(r.get("created_at") or "")[:10], "test": bool(r.get("_test"))}


def required_credits_per_min(costs_per_min: Sequence[float], usd_per_credit: float = USD_PER_CREDIT) -> Tuple[Optional[float], str]:
    """(credits per started minute needed, basis). P90 for n >= MIN_N, else the worst row x SAFETY; rounded UP to 0.1 (the x10 ledger step)."""
    if not costs_per_min:
        return None, "no data"
    if len(costs_per_min) >= MIN_N:
        basis, c = "P90", pct(costs_per_min, 90)
    else:
        basis, c = f"max x {SAFETY:g}", max(costs_per_min) * SAFETY
    return math.ceil(round(c / usd_per_credit * 10, 6)) / 10.0, basis


def verdict(charged_per_min: float, required: Optional[float], median_per_min: float = 0.0) -> str:
    """LOSES MONEY: what Max pays (charged x 0.425) is below the MEDIAN cost; UNDER TARGET: below the credits the rule needs; OVERPRICED: more than 1.5x the need; else ok."""
    if required is None:
        return "no data"
    if charged_per_min * NET_PER_CREDIT["max"] + 1e-9 < median_per_min:
        return "LOSES MONEY"
    if charged_per_min + 1e-9 < required:
        return "UNDER TARGET"
    if charged_per_min > required * OVERPRICED_RATIO + 1e-9:
        return "OVERPRICED"
    return "ok"


def margin(credits: float, cost: float, net: float) -> Optional[float]:
    rev = credits * net
    return (rev - cost) / rev if rev > 0 else None


def analyse(rows: Iterable[Dict[str, Any]], allowance: float = ALLOWANCE, render_only: bool = False) -> Dict[str, Any]:
    """rows: video dicts (a `_test` boolean says test account). -> classes (all completed rows: cost is account independent), realized margin per plan (real accounts), test cost."""
    rows = list(rows)
    fs = [f for f in (facts(r, allowance) for r in rows) if f]
    if render_only:   # c_render is on the row only since 28 Nov 2026 (R199): older rows lack the render, which is about half the cost, so they understate it
        fs = [f for f in fs if f["has_render"]]
    by_class: Dict[str, List[Dict[str, Any]]] = collections.defaultdict(list)
    for f in fs:
        by_class[f["class"]].append(f)
    classes = []
    for name, v in sorted(by_class.items()):
        pm = [x["per_min"] for x in v]
        req, basis = required_credits_per_min(pm)
        v2 = V2_PER_MIN["4k" if name.endswith(" 4K") else "hd"]
        paid = [x for x in v if x["charged"] > 0]   # credits per started minute on rows that were charged (free first videos excluded)
        cm = sum(x["charged"] for x in paid) / max(1, sum(x["started"] for x in paid)) if paid else 0.0
        classes.append({"class": name, "n": len(v), "n_render": sum(1 for x in v if x["has_render"]), "median": median([x["cost"] for x in v]), "p90": pct([x["cost"] for x in v], 90),
                        "max": max(x["cost"] for x in v), "pm_median": median(pm), "pm_p90": pct(pm, 90), "pm_max": max(pm), "charged_per_min": cm, "required_per_min": req, "basis": basis,
                        "margin_at_max_p90": margin(cm, pct(pm, 90), NET_PER_CREDIT["max"]), "margin_at_max_median": margin(cm, median(pm), NET_PER_CREDIT["max"]),
                        "verdict": verdict(cm, req, median(pm)), "v2_per_min": v2, "verdict_v2": verdict(v2, req, median(pm)), "margin_v2_at_max_p90": margin(v2, pct(pm, 90), NET_PER_CREDIT["max"])})
    real = [f for f in fs if not f["test"]]
    plans: Dict[str, Dict[str, Any]] = {}
    for f in real:
        p = plans.setdefault(f["plan"], {"n": 0, "credits": 0.0, "cost": 0.0, "free_credits": 0.0})
        p["n"] += 1
        p["credits"] += f["charged"]
        p["free_credits"] += f["free"]
        p["cost"] += f["cost"]
    for name, p in plans.items():
        key = name if name in NET_PER_CREDIT else "free"
        paid_credits = max(0.0, p["credits"] - p["free_credits"]) if key != "free" else 0.0
        p["revenue"] = round(paid_credits * NET_PER_CREDIT[key], 4)
        p["margin"] = margin(paid_credits, p["cost"], NET_PER_CREDIT[key]) if paid_credits > 0 else None
    tests = [f for f in fs if f["test"]]
    return {"n": len(fs), "classes": classes, "plans": plans, "test": {"n": len(tests), "cost": round(sum(f["cost"] for f in tests), 4)},
            "real": {"n": len(real), "cost": round(sum(f["cost"] for f in real), 4)}, "c_brief": brief_line(rows), "illustrations": illustrations_line(rows), "c_ladder": ladder_line(rows), "c_ground": ground_line(rows), "c_guard": guard_line(rows), "reuse": reuse_line(rows, allowance), "shorts": shorts_line(rows, allowance), "script_mode": script_line(rows, allowance), "narration_off": narration_line(rows, allowance), "speech_engine": speech_engine_line(rows, allowance)}



def engine_of_row(r: Dict[str, Any]) -> str:
    e = str(r.get("speech_engine") or "").strip().lower()
    return e if e in ("long-form", "generative", "neural", "standard") else "generative"


def speech_engine_line(rows: Iterable[Dict[str, Any]], allowance: float = ALLOWANCE) -> Dict[str, Any]:
    """c_speech per started minute by Polly engine (completed narrated videos that carry c_speech), and the long-form surcharge against the measured extra.
    -> {engines: {engine: {n, median_per_min, p90_per_min}}, longform: {n, charged, absorbed, extra_p90_per_min, surcharge_per_min_usd, verdict}}."""
    rows = [r for r in rows if r.get("status") == "COMPLETE" and not r.get("refunded") and r.get("narration") != "none" and num(r.get("c_speech")) > 0]
    by: Dict[str, List[float]] = collections.defaultdict(list)
    for r in rows:
        by[engine_of_row(r)].append(num(r.get("c_speech")) / max(1, started_minutes(r)))
    engines = {e: {"n": len(xs), "median_per_min": median(xs), "p90_per_min": pct(xs, 90)} for e, xs in sorted(by.items())}
    lf = [r for r in rows if engine_of_row(r) == "long-form"]
    if not lf:
        return {"engines": engines, "longform": {"n": 0, "verdict": "no data"}}
    charged = [r for r in lf if num(r.get("price_longform")) > 0]
    gen = engines.get("generative", {}).get("p90_per_min")
    extra = engines["long-form"]["p90_per_min"] - (gen if gen is not None else engines["long-form"]["p90_per_min"] * 0.3)   # no generative rows: list ratio 30/100
    per_min = [num(r.get("price_longform")) / max(1, int(num(r.get("credit_scale")) or 1)) / max(1, started_minutes(r)) for r in charged]   # in scale-1 credits a started minute
    covered = (min(per_min) * USD_PER_CREDIT) if per_min else None
    verdict_ = "no charged long-form video yet" if covered is None else ("ok" if covered + 1e-12 >= extra else "OVER: raise longform_credits_per_minute")
    return {"engines": engines, "longform": {"n": len(lf), "charged": len(charged), "absorbed": len(lf) - len(charged), "extra_p90_per_min": extra, "surcharge_per_min_usd": covered, "verdict": verdict_}}


def script_line(rows: Iterable[Dict[str, Any]], allowance: float = ALLOWANCE) -> Dict[str, Any]:
    """Script mode (slice 7): the cost per started minute of the completed videos that narrate the creator's own text (row attribute `script_mode`), against the other completed
    videos. -> {n, of, p90_per_min, others_p90_per_min, ratio, verdict}: "ok" while the ratio is at most SCRIPT_PER_MIN_RATIO (the per-minute credits cover it, no price of its own),
    "OVER: needs a price" above it, "no data" when no video carries it (the knob is off)."""
    rows = list(rows)
    mine = [f for r in rows if r.get("script_mode") == "creator_text" for f in [facts(r, allowance)] if f]
    others = [f for r in rows if r.get("script_mode") != "creator_text" for f in [facts(r, allowance)] if f]
    if not mine:
        return {"n": 0, "of": len(mine) + len(others), "p90_per_min": None, "others_p90_per_min": None, "ratio": None, "verdict": "no data"}
    a, b = pct([f["per_min"] for f in mine], 90), (pct([f["per_min"] for f in others], 90) if others else None)
    ratio = (a / b) if b else None
    return {"n": len(mine), "of": len(mine) + len(others), "p90_per_min": a, "others_p90_per_min": b, "ratio": ratio,
            "verdict": "no data" if ratio is None else ("ok" if ratio <= SCRIPT_PER_MIN_RATIO + 1e-12 else "OVER: needs a price")}


def narration_line(rows: Iterable[Dict[str, Any]], allowance: float = ALLOWANCE) -> Dict[str, Any]:
    """No narration (slice 8): the cost per started minute of the completed videos with no narration (row attribute `narration: none`) against the narrated ones, and the
    speech cost those videos did not have. -> {n, of, p90_per_min, others_p90_per_min, ratio, speech_saved_p90_per_min, verdict}: "ok" while the ratio is at most
    NARRATION_OFF_PER_MIN_RATIO (the same price covers it with a wider margin), "OVER: revisit the same price" above it, "no data" when none exists (the knob is off)."""
    rows = list(rows)
    mine = [f for r in rows if r.get("narration") == "none" for f in [facts(r, allowance)] if f]
    narrated = [r for r in rows if r.get("narration") != "none"]
    others = [f for r in narrated for f in [facts(r, allowance)] if f]
    speech = [num(r.get("c_speech")) / max(1, started_minutes(r)) for r in narrated if facts(r, allowance) and num(r.get("c_speech")) > 0]
    saved = pct(speech, 90) if speech else None
    if not mine:
        return {"n": 0, "of": len(others), "p90_per_min": None, "others_p90_per_min": None, "ratio": None, "speech_saved_p90_per_min": saved, "verdict": "no data"}
    a, b = pct([f["per_min"] for f in mine], 90), (pct([f["per_min"] for f in others], 90) if others else None)
    ratio = (a / b) if b else None
    return {"n": len(mine), "of": len(mine) + len(others), "p90_per_min": a, "others_p90_per_min": b, "ratio": ratio, "speech_saved_p90_per_min": saved,
            "verdict": "no data" if ratio is None else ("ok" if ratio <= NARRATION_OFF_PER_MIN_RATIO + 1e-12 else "OVER: revisit the same price")}


def ladder_line(rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """`c_ladder`: what the degrade ladder's own repair rounds cost per completed video that carries the line (inside cost_usd, like c_brief), and the share of completed videos that carry it.
    -> {n, of, share, mean, p90, max, credits_p90, verdict}: "ok" while the P90 is at most C_LADDER_P90_MAX, "OVER: needs a price" above it, "no data" when no video carries it (the knob is off)."""
    done = [r for r in rows if r.get("status") == "COMPLETE" and not r.get("refunded")]
    xs = [num(r.get("c_ladder")) for r in done if num(r.get("c_ladder")) > 0]
    if not xs:
        return {"n": 0, "of": len(done), "share": None, "mean": None, "p90": None, "max": None, "credits_p90": None, "verdict": "no data"}
    p90 = pct(xs, 90)
    return {"n": len(xs), "of": len(done), "share": len(xs) / len(done), "mean": sum(xs) / len(xs), "p90": p90, "max": max(xs), "credits_p90": p90 / USD_PER_CREDIT,
            "verdict": "ok" if p90 <= C_LADDER_P90_MAX + 1e-12 else "OVER: needs a price"}


def _started_minutes(r: Dict[str, Any]) -> int:
    d = num(r.get("duration_s"))
    m = math.ceil(d / 60.0) if d > 0 else int(num(r.get("auto_minutes_resolved")) or 0)
    return max(1, min(MAX_MINUTES, int(m) or 1))


def ground_line(rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """`c_ground`: what the fact check (FLAG and REWRITE calls) cost per started minute on the completed videos that carry the line (knob `grounding_all_beats_on`; inside cost_usd).
    -> {n, of, p90_per_min, max_per_min, credits_p90_per_min, verdict}: "ok" while the P90 per started minute is at most C_GROUND_PER_MIN_MAX, "OVER: needs a price" above it,
    "no data" when no video carries it (the knob is off)."""
    done = [r for r in rows if r.get("status") == "COMPLETE" and not r.get("refunded")]
    xs = [num(r.get("c_ground")) / _started_minutes(r) for r in done if num(r.get("c_ground")) > 0]
    if not xs:
        return {"n": 0, "of": len(done), "p90_per_min": None, "max_per_min": None, "credits_p90_per_min": None, "verdict": "no data"}
    p90 = pct(xs, 90)
    return {"n": len(xs), "of": len(done), "p90_per_min": p90, "max_per_min": max(xs), "credits_p90_per_min": p90 / USD_PER_CREDIT,
            "verdict": "ok" if p90 <= C_GROUND_PER_MIN_MAX + 1e-12 else "OVER: needs a price"}


def reuse_line(rows: Iterable[Dict[str, Any]], allowance: float = ALLOWANCE) -> Dict[str, Any]:
    """W3.2: per kind (shape, language), the real cost per started minute of the completed reuse rows (cost_usd + c_render + the allowance; c_reuse, the translation and its
    safety check, is inside cost_usd) against what their price covers (`reuse_units` x USD 0.015 a reference credit, per started minute). -> {kind: {n, p90_per_min, covered_per_min,
    verdict}}: "ok" while the P90 is at most the cover, "OVER: raise the reuse_* knobs" above it, "no data" when no row carries it (knob video_reuse_on off)."""
    out: Dict[str, Any] = {}
    done = [r for r in rows if r.get("status") == "COMPLETE" and not r.get("refunded") and r.get("reuse_kind") in REUSE_KINDS]
    for kind in REUSE_KINDS:
        mine = [r for r in done if r.get("reuse_kind") == kind]
        if not mine:
            out[kind] = {"n": 0, "verdict": "no data"}
            continue
        cost = [(num(r.get("cost_usd")) + num(r.get("c_render")) + allowance) / _started_minutes(r) for r in mine]
        cover = [num(r.get("reuse_units")) * 0.015 / _started_minutes(r) for r in mine if num(r.get("reuse_units")) > 0]
        p90 = pct(cost, 90)
        low = min(cover) if cover else None
        out[kind] = {"n": len(mine), "p90_per_min": p90, "max_per_min": max(cost), "covered_per_min": low, "c_reuse_p90": pct([num(r.get("c_reuse")) for r in mine], 90),
                     "verdict": "no price recorded" if low is None else ("ok" if p90 <= low + 1e-12 else "OVER: raise the reuse_* knobs")}
    return out


def shorts_line(rows: Iterable[Dict[str, Any]], allowance: float = ALLOWANCE) -> Dict[str, Any]:
    """W3.3 (docs/CLIP_SHORTS.md): the completed shorts (rows with `shorts_of`): real cost per started minute (cost_usd, which holds the selection call on the first short of a make,
    + c_render + the allowance) against what their price covers (`shorts_units` x USD 0.015, per started minute); and the selection calls that no make followed (the source rows
    with `shorts_offer_usd` and no `shorts_made`: a cost with no revenue, kept small by one call per video). -> {n, p90_per_min, max_per_min, covered_per_min, verdict, offers, offers_usd,
    unmade, unmade_usd}."""
    rows = list(rows)
    mine = [r for r in rows if r.get("status") == "COMPLETE" and not r.get("refunded") and r.get("shorts_of")]
    offers = [r for r in rows if num(r.get("shorts_offer_usd")) > 0]
    unmade = [r for r in offers if num(r.get("shorts_made")) <= 0]
    base = {"offers": len(offers), "offers_usd": round(sum(num(r.get("shorts_offer_usd")) for r in offers), 5), "unmade": len(unmade), "unmade_usd": round(sum(num(r.get("shorts_offer_usd")) for r in unmade), 5)}
    if not mine:
        return {"n": 0, "verdict": "no data", **base}
    cost = [(num(r.get("cost_usd")) + num(r.get("c_render")) + allowance) / _started_minutes(r) for r in mine]
    cover = [num(r.get("shorts_units")) * 0.015 / _started_minutes(r) for r in mine if num(r.get("shorts_units")) > 0]
    ratio = [(num(r.get("cost_usd")) + num(r.get("c_render")) + allowance) / (num(r.get("shorts_units")) * 0.015) for r in mine if num(r.get("shorts_units")) > 0]   # each short against its OWN price (the first of a make also paid the selection)
    return {"n": len(mine), "p90_per_min": pct(cost, 90), "max_per_min": max(cost), "covered_per_min": pct(cover, 90) if cover else None, "cost_to_price_p90": pct(ratio, 90) if ratio else None, **base,
            "verdict": "no price recorded" if not ratio else ("ok" if pct(ratio, 90) <= 1.0 + 1e-12 else "OVER: raise the shorts_* knobs")}


def guard_line(rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """R523 `c_guard`: what the guardrail calls (INPUT and OUTPUT check, the one rewrite) cost per completed video that carries the line (inside cost_usd).
    -> {n, of, mean, p90, max, credits_p90, verdict}: "ok" while the P90 is at most C_GUARD_P90_MAX, "OVER: needs a price" above it, "no data" when no video carries it (knobs off)."""
    done = [r for r in rows if r.get("status") == "COMPLETE" and not r.get("refunded")]
    xs = [num(r.get("c_guard")) for r in done if num(r.get("c_guard")) > 0]
    if not xs:
        return {"n": 0, "of": len(done), "mean": None, "p90": None, "max": None, "credits_p90": None, "verdict": "no data"}
    p90 = pct(xs, 90)
    return {"n": len(xs), "of": len(done), "mean": sum(xs) / len(xs), "p90": p90, "max": max(xs), "credits_p90": p90 / USD_PER_CREDIT,
            "verdict": "ok" if p90 <= C_GUARD_P90_MAX + 1e-12 else "OVER: needs a price"}


def illustrations_line(rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """R521 (common/pictures_choice.py, knob `pictures_choice_on`): the generated illustrations of the videos made with the picture rule (row `media_stats.pictures.illustrations`), at USD 0.05
    each, against what their own price line covers (common/pictures_choice.illustration_ledger_credits: ceil(cap x 0.05 / 0.15) credits = USD 0.15 at the rule's 0.15 per credit).
    -> {n, with_any, mean, p90, max, covered_usd, verdict}: "ok" while the P90 per video is at most what the line covers; "OVER: raise the line" above it; "no data" without such videos."""
    import json as _json
    import os as _os
    import sys as _sys

    _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "lambdas"))
    from common import pictures_choice

    xs: List[float] = []
    charged = returned = cost = 0.0   # R533: the line's credits (x1) charged, returned after the video, and the generation cost of the rows that carry the line
    n_line = n_returned = 0
    for r in rows:
        if r.get("status") != "COMPLETE" or r.get("refunded"):
            continue
        if num(r.get("illus_line")) > 0:   # R533 (common/illustrations_refund.py): the line charged up front, what came back, what was really generated (used or not)
            scale = max(1.0, num(r.get("credit_scale")) or 1.0)
            back = num(r.get("illus_refund_credits"))
            charged += num(r.get("illus_line")) / scale
            returned += back / scale
            n_line += 1
            n_returned += 1 if back > 0 else 0
            cost += num(r.get("illus_generated") if r.get("illus_generated") is not None else r.get("illus_made")) * pictures_choice.ILLUSTRATION_USD
        try:
            ms = _json.loads(r["media_stats"]) if isinstance(r.get("media_stats"), str) else (r.get("media_stats") or {})
        except (ValueError, KeyError):
            ms = {}
        pic = ms.get("pictures") if isinstance(ms, dict) else None
        if r.get("illus_generated") is not None:   # R533: the generations paid for this video (a library picture reused is free; a generated picture dropped later still cost)
            xs.append(num(r.get("illus_generated")) * pictures_choice.ILLUSTRATION_USD)
        elif isinstance(pic, dict) and pic.get("resolved") == "on":
            xs.append(num(pic.get("illustrations")) * pictures_choice.ILLUSTRATION_USD)
    covered = pictures_choice.illustration_ledger_credits(1) * USD_PER_CREDIT
    net = {"videos": n_line, "returned_videos": n_returned, "charged_credits": round(charged, 4), "returned_credits": round(returned, 4), "net_credits": round(charged - returned, 4),
           "net_usd": round((charged - returned) * USD_PER_CREDIT, 4), "cost_usd": round(cost, 4),
           "net_verdict": "no data" if not n_line else ("ok" if cost <= (charged - returned) * USD_PER_CREDIT + 1e-9 else "OVER: the generations cost more than the line keeps")}
    if not xs:
        return {"n": 0, "with_any": 0, "mean": None, "p90": None, "max": None, "covered_usd": covered, "verdict": "no data", "net": net}
    p90 = pct(xs, 90)
    return {"n": len(xs), "with_any": sum(1 for x in xs if x > 0), "mean": sum(xs) / len(xs), "p90": p90, "max": max(xs), "covered_usd": covered,
            "verdict": "ok" if p90 <= covered + 1e-12 else "OVER: raise the line", "net": net}


def brief_line(rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """`c_brief`: what the request reading call (common/brief_reading.py, knob `creative_brief_model_on`) cost per completed video that carries it (inside cost_usd, like c_intake).
    -> {n, mean, p90, max, credits_p90 (in credits at USD 0.15 per credit), verdict}: "ok" while the P90 is at most C_BRIEF_P90_MAX (base cost, no credit price of its own),
    "OVER: needs a price" above it, "no data" when no video carries the line (the knob is off)."""
    xs = [num(r.get("c_brief")) for r in rows if r.get("status") == "COMPLETE" and not r.get("refunded") and num(r.get("c_brief")) > 0]
    if not xs:
        return {"n": 0, "mean": None, "p90": None, "max": None, "credits_p90": None, "verdict": "no data"}
    p90 = pct(xs, 90)
    return {"n": len(xs), "mean": sum(xs) / len(xs), "p90": p90, "max": max(xs), "credits_p90": p90 / USD_PER_CREDIT, "verdict": "ok" if p90 <= C_BRIEF_P90_MAX + 1e-12 else "OVER: needs a price"}


def floor_table(classes: List[Dict[str, Any]]) -> Dict[str, Dict[str, float]]:
    """The generalised price floor (R358): {class: {"mult": 1, "hd": USD per started minute at 1080p, "4k": the same at 4K}} for the knob `price_floor_table`;
    credits of a video part = ceil(that x started minutes / 0.15). P90 for n >= MIN_N, else max x SAFETY. Classes with no data are left out (no floor)."""
    out: Dict[str, Dict[str, float]] = {}
    for c in classes:
        base = c["class"][:-3] if c["class"].endswith(" 4K") else c["class"]
        key = "4k" if c["class"].endswith(" 4K") else "hd"
        tag = "_".join("".join(ch if ch.isalnum() else " " for ch in base.lower().replace("(sketch)", "")).split())
        pm = c["pm_p90"] if c["n"] >= MIN_N else c["pm_max"] * SAFETY
        out.setdefault(tag, {"mult": 1.0, "hd": 0.0, "4k": 0.0})[key] = round(pm, 3)
    return out


def lv_class(jobs: Iterable[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Long-video summarisation jobs: real cost = the three micro-USD counters; charged = credits - credits_refunded (job ledger unit). Per JOB (no started minute exists)."""
    done = [j for j in jobs if str(j.get("state")).lower() in ("done", "complete", "completed", "succeeded") and not j.get("_test")]
    if not done:
        return None
    costs = [(num(j.get("usd_bedrock_micros")) + num(j.get("usd_compute_micros")) + num(j.get("usd_transcribe_micros"))) / 1e6 for j in done]
    charged = [num(j.get("credits")) - num(j.get("credits_refunded")) for j in done]
    req, basis = required_credits_per_min(costs)
    return {"class": "long-video summarisation (per job)", "n": len(done), "median": median(costs), "p90": pct(costs, 90), "max": max(costs), "charged_median": median(charged), "required": req, "basis": basis}


# ------------------------------------------------------------------------------------------------ AWS (never run by the tests)
def _plain(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return v


def _scan(session, table: str, fields: Sequence[str]) -> List[Dict[str, Any]]:
    names = {f"#f{i}": f for i, f in enumerate(fields)}
    kw: Dict[str, Any] = {"ProjectionExpression": ", ".join(names), "ExpressionAttributeNames": names}
    t, out = session.resource("dynamodb").Table(table), []
    while True:
        r = t.scan(**kw)
        out += r["Items"]
        if "LastEvaluatedKey" not in r:
            return out
        kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]


def test_users(entitlements: Iterable[Dict[str, Any]], flags: Iterable[Dict[str, Any]]) -> Set[str]:
    """Ids of test accounts: entitlement source `admin`, or flags `unlimited` / `test_account`. Used only for the boolean; never printed."""
    out = {str(e.get("user_id")) for e in entitlements if e.get("source") == "admin"}
    out |= {str(f.get("user_id")) for f in flags if f.get("unlimited") is True or f.get("test_account") is True}
    return out


def mark_tests(rows: List[Dict[str, Any]], tests: Set[str]) -> List[Dict[str, Any]]:
    """Replace the user id by the `_test` boolean (the id never leaves this function)."""
    out = []
    for r in rows:
        uid = str(r.pop("user_id", "") or "")
        r["_test"] = uid in tests or uid.startswith("qa-selft") or r.get("plan") == "test"
        out.append(r)
    return out


def load(profile: str, region: str, stage: str, since: str, with_lv: bool) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    import boto3
    s = boto3.Session(profile_name=profile, region_name=region)
    names: List[str] = []
    kw: Dict[str, Any] = {}
    while True:
        r = s.client("dynamodb").list_tables(**kw)
        names += r["TableNames"]
        if "LastEvaluatedTableName" not in r:
            break
        kw = {"ExclusiveStartTableName": r["LastEvaluatedTableName"]}

    def one(prefix: str) -> str:
        m = [n for n in names if n.startswith(f"videomk-{stage}-{prefix}")]
        if len(m) != 1:
            sys.exit(f"expected one table {prefix} for stage {stage}, found {len(m)}")
        return m[0]
    tests = test_users(_plain(_scan(s, one("PlansEntitlementsTable"), ["user_id", "source"])), _plain(_scan(s, one("AccountFlagsTable"), ["user_id", "unlimited", "test_account"])))
    rows = mark_tests([_plain(r) for r in _scan(s, one("VideosTable"), PROJECTION)], tests)
    rows = [r for r in rows if str(r.get("created_at") or "") >= since]
    jobs: List[Dict[str, Any]] = []
    if with_lv:
        jobs = mark_tests([_plain(r) for r in _scan(s, one("lv-jobs"), LV_PROJECTION)], tests)
    return rows, jobs


def fmt(x: Optional[float], d: int = 3) -> str:
    return "-" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{d}f}"


def render(res: Dict[str, Any], lv: Optional[Dict[str, Any]], note: str = "") -> str:
    out = [f"MARGIN REPORT {note}".strip(),
           f"completed, not refunded: {res['n']} videos; real accounts {res['real']['n']} (cost USD {res['real']['cost']:.2f}); TEST accounts {res['test']['n']} (test cost USD {res['test']['cost']:.2f}, reported only here)",
           f"rule: net per credit Pro {NET_PER_CREDIT['pro']:.3f} / Max {NET_PER_CREDIT['max']:.3f}; a credit covers USD {USD_PER_CREDIT:.2f} of cost; P90 for n >= {MIN_N}, else max x {SAFETY:g}",
           "", "BY CLASS (all completed rows: cost does not depend on who paid; USD per video and per started minute; credits per started minute)",
           f"{'class':34s} {'n':>4s} {'med/vid':>8s} {'P90/vid':>8s} {'max/vid':>8s} {'med/min':>8s} {'P90/min':>8s} {'chg/min':>8s} {'v2/min':>7s} {'need/min':>9s} {'mgn@P90 Max':>11s}  verdict today | verdict v2"]
    for c in res["classes"]:
        mg = ("%.0f%%" % (c["margin_at_max_p90"] * 100)) if c["margin_at_max_p90"] is not None else "-"
        out.append(f"{c['class']:34s} {c['n']:4d} {fmt(c['median']):>8s} {fmt(c['p90']):>8s} {fmt(c['max']):>8s} {fmt(c['pm_median']):>8s} {fmt(c['pm_p90']):>8s} {fmt(c['charged_per_min'], 2):>8s} {fmt(c['v2_per_min'], 1):>7s} "
                   f"{fmt(c['required_per_min'], 1):>9s} {mg:>11s}  {c['verdict']} | {c['verdict_v2']} ({c['basis']})")
    if lv:
        out.append(f"{lv['class']}: n {lv['n']}, cost median {fmt(lv['median'])} / P90 {fmt(lv['p90'])} / max {fmt(lv['max'])}; charged median {fmt(lv['charged_median'], 1)} credits; need {fmt(lv['required'], 1)} ({lv['basis']})")
    il = res.get("illustrations") or {"n": 0, "verdict": "no data", "covered_usd": 0.15}
    out += ["", "ILLUSTRATIONS (R521, the picture choice: generated pictures at USD 0.05, their own price line covers USD " + f"{fmt(il['covered_usd'], 2)} a video): " + (
        f"n {il['n']} videos with pictures On, {il['with_any']} with at least one; per video mean USD {fmt(il['mean'], 3)}, P90 {fmt(il['p90'], 3)}, max {fmt(il['max'], 3)}: {il['verdict']}"
        if il["n"] else "no video carries it yet (knob pictures_choice_on off); worst case 3 x 0.05 = USD 0.15 = the line (1 credit at x1, 10 in the app)")]
    ilnet = il.get("net") or {}
    if ilnet.get("videos"):   # R533: the line is charged up front and its unused part comes back when the video is ready: what it really kept against what the generations cost
        out.append(f"  after the R533 returns: {ilnet['videos']} videos charged {fmt(ilnet['charged_credits'], 2)} credits (x1), {ilnet['returned_videos']} got {fmt(ilnet['returned_credits'], 2)} back; "
                   f"kept {fmt(ilnet['net_credits'], 2)} = USD {fmt(ilnet['net_usd'], 3)} against USD {fmt(ilnet['cost_usd'], 3)} of generations: {ilnet['net_verdict']}")
    b = res.get("c_brief") or {"n": 0, "verdict": "no data"}
    out += ["", "REQUEST READING (c_brief, inside cost_usd; all completed rows that carry it): " + (
        f"n {b['n']}, mean USD {fmt(b['mean'], 5)}, P90 {fmt(b['p90'], 5)}, max {fmt(b['max'], 5)} = {fmt(b['credits_p90'], 4)} credit at P90; guard P90 <= {C_BRIEF_P90_MAX:g}: {b['verdict']}"
        if b["n"] else f"no video carries it yet (knob creative_brief_model_on off); guard P90 <= {C_BRIEF_P90_MAX:g}; measured in the reading eval of 3 Dec 2026 (n {C_BRIEF_MEASURED['n']} requests): P90 USD {C_BRIEF_MEASURED['warm_p90']:.6f} warm cache, {C_BRIEF_MEASURED['plain_p90']:.6f} no cache, {C_BRIEF_MEASURED['cold_p90']:.6f} cold; max {C_BRIEF_MEASURED['cold_max']:.6f}")]
    sm = res.get("script_mode") or {"n": 0, "verdict": "no data"}
    out += ["", "SCRIPT MODE (the creator's text as written; credits per started minute of the text's own length): " + (
        f"n {sm['n']} of {sm['of']}, P90 USD {fmt(sm['p90_per_min'], 4)} a started minute against {fmt(sm['others_p90_per_min'], 4)} for the other videos (ratio {fmt(sm['ratio'], 2)}); guard ratio <= {SCRIPT_PER_MIN_RATIO:g}: {sm['verdict']}"
        if sm["n"] else f"no video carries it yet (knob script_mode_on off); guard: P90 per started minute at most {SCRIPT_PER_MIN_RATIO:g} x the other videos'; no credit price of its own")]
    nn = res.get("narration_off") or {"n": 0, "verdict": "no data"}
    saved = f"; the narrated videos' speech (c_speech) P90 USD {fmt(nn.get('speech_saved_p90_per_min'), 4)} a started minute is what a no-narration video does not spend" if nn.get("speech_saved_p90_per_min") is not None else ""
    out += ["", "NO NARRATION (music and pictures, captions carry the words; same credits per started minute as narrated): " + (
        f"n {nn['n']} of {nn['of']}, P90 USD {fmt(nn['p90_per_min'], 4)} a started minute against {fmt(nn['others_p90_per_min'], 4)} narrated (ratio {fmt(nn['ratio'], 2)}); guard ratio <= {NARRATION_OFF_PER_MIN_RATIO:g}: {nn['verdict']}{saved}"
        if nn["n"] else f"no video carries it yet (knob narration_off_on off); guard: P90 per started minute at most {NARRATION_OFF_PER_MIN_RATIO:g} x the narrated videos'{saved}")]
    d = res.get("c_ladder") or {"n": 0, "verdict": "no data"}
    out += ["", "DEGRADE LADDER REPAIR ROUNDS (c_ladder, inside cost_usd; completed rows that carry it): " + (
        f"n {d['n']} of {d['of']} ({d['share'] * 100:.0f} %), mean USD {fmt(d['mean'], 4)}, P90 {fmt(d['p90'], 4)}, max {fmt(d['max'], 4)} = {fmt(d['credits_p90'], 2)} credit at P90; guard P90 <= {C_LADDER_P90_MAX:g}: {d['verdict']}"
        if d["n"] else f"no video carries it yet (knob degrade_ladder_on off); guard P90 <= {C_LADDER_P90_MAX:g} (two repair rounds at the measured mean of USD {C_LADDER_ROUND_MEAN:g}); the rungs themselves are code, USD 0")]
    gl = res.get("c_ground") or {"n": 0, "verdict": "no data"}
    out += ["", "FACT CHECK ON EVERY SCENE (c_ground, inside cost_usd; per started minute): " + (
        f"n {gl['n']} of {gl['of']}, P90 USD {fmt(gl['p90_per_min'], 4)} a minute, max {fmt(gl['max_per_min'], 4)} = {fmt(gl['credits_p90_per_min'], 3)} credit a minute at P90; guard <= {C_GROUND_PER_MIN_MAX:g}: {gl['verdict']}"
        if gl["n"] else f"no video carries it yet (knob grounding_all_beats_on off); measured worst case USD {C_GROUND_MEASURED['worst_per_14_beats']:g} per 14 beats (about 0.0057 a minute); guard P90 <= {C_GROUND_PER_MIN_MAX:g} a minute")]
    gd = res.get("c_guard") or {"n": 0, "verdict": "no data"}
    out += ["", "GUARDRAILS (c_guard, inside cost_usd: the INPUT check of the request and its documents, the OUTPUT check of the script, the one rewrite): " + (
        f"n {gd['n']} of {gd['of']}, mean USD {fmt(gd['mean'], 5)}, P90 {fmt(gd['p90'], 5)}, max {fmt(gd['max'], 5)} = {fmt(gd['credits_p90'], 4)} credit at P90; guard P90 <= {C_GUARD_P90_MAX:g}: {gd['verdict']}"
        if gd["n"] else f"no video carries it yet (knobs guardrails_on / guardrails_output_on off); expected USD {C_GUARD_EXPECTED['request']:g} a request, {C_GUARD_EXPECTED['script_per_minute']:g} a script minute, "
        f"{C_GUARD_EXPECTED['script_12_min']:g} for a 12-minute script; guard P90 <= {C_GUARD_P90_MAX:g}")]
    se = res.get("speech_engine") or {"engines": {}, "longform": {"n": 0}}
    eng = "; ".join(f"{e} n {v['n']}, median USD {fmt(v['median_per_min'], 4)}, P90 {fmt(v['p90_per_min'], 4)} a started minute" for e, v in se["engines"].items()) or "no narrated video with c_speech"
    lf = se["longform"]
    out += ["", f"SPEECH BY ENGINE (c_speech, inside cost_usd): {eng}. LONG-FORM: " + (
        f"n {lf['n']} ({lf['charged']} charged, {lf['absorbed']} absorbed: the quote did not foresee them), measured extra P90 USD {fmt(lf['extra_p90_per_min'], 4)} a minute, surcharge covers "
        f"{fmt(lf['surcharge_per_min_usd'], 4)}: {lf['verdict']}" if lf["n"] else
        f"no video yet (knob voice_longform_on off); expected extra USD {LONGFORM_EXPECTED_EXTRA_PER_MIN:g} a started minute at P90, covered by longform_credits_per_minute 10 (1 credit a minute at scale 1)")]
    ru = res.get("reuse") or {}
    for kind in REUSE_KINDS:
        k = ru.get(kind) or {"n": 0, "verdict": "no data"}
        out += ["", f"SAME VIDEO, NEW {kind.upper()} (reuse_kind {kind}; cost_usd + c_render + allowance per started minute, against its price at USD 0.015 a reference credit): " + (
            f"n {k['n']}, P90 USD {fmt(k['p90_per_min'], 4)} a minute, max {fmt(k['max_per_min'], 4)}, price covers {fmt(k['covered_per_min'], 4)}: {k['verdict']}" if k["n"] else
            "no video carries it yet (knob video_reuse_on off); priced from the measured P90 (docs/MAKE_ANOTHER.md section 3)")]
    sh = res.get("shorts") or {"n": 0, "verdict": "no data", "offers": 0, "offers_usd": 0.0, "unmade": 0, "unmade_usd": 0.0}
    out += ["", "SHORTS FROM A RECORDING (shorts_of; cost_usd + c_render + allowance per started minute, against its price at USD 0.015 a reference credit): " + (
        f"n {sh['n']}, P90 USD {fmt(sh['p90_per_min'], 4)} a minute, max {fmt(sh['max_per_min'], 4)}, cost / own price P90 {fmt(sh['cost_to_price_p90'], 2)}: {sh['verdict']}" if sh["n"] else
        "no short yet (knob clip_shorts_on off); priced from the measured recording-led render P90 (docs/CLIP_SHORTS.md section 4)") +
        f"; selection calls {sh['offers']} (USD {sh['offers_usd']:.4f}), {sh['unmade']} with no short made (USD {sh['unmade_usd']:.4f}, a cost with no revenue)"]
    out += ["", "BY PLAN (real accounts only; revenue = paid credits x net per credit of the monthly plan)", f"{'plan':8s} {'n':>4s} {'credits':>8s} {'cost USD':>9s} {'revenue':>8s} {'margin':>9s}"]
    for name, p in sorted(res["plans"].items()):
        out.append(f"{name:8s} {p['n']:4d} {p['credits']:8.1f} {p['cost']:9.2f} {p['revenue']:8.2f} {('%.0f%%' % (p['margin'] * 100)) if p['margin'] is not None else 'free/none':>9s}")
    if not res["plans"]:
        out.append("(no real-account videos in this selection)")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="qa")
    ap.add_argument("--region", default="eu-west-1")
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--since", default="")
    ap.add_argument("--allowance", type=float, default=ALLOWANCE)
    ap.add_argument("--all-in", action="store_true", help="only rows that carry c_render (the all-in sample); the default also counts older rows, which understate the cost")
    ap.add_argument("--no-lv", action="store_true")
    ap.add_argument("--emit-table", action="store_true", help="print the price_floor_table JSON (USD per started minute per class)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    rows, jobs = load(a.profile, a.region, a.stage, a.since, not a.no_lv)
    res = analyse(rows, a.allowance, a.all_in)
    lv = lv_class(jobs) if jobs else None
    if a.json:
        print(json.dumps({**res, "lv": lv}, indent=1, default=str))
    elif a.emit_table:
        print(json.dumps(floor_table(res["classes"]), indent=1, sort_keys=True))
    else:
        print(render(res, lv, f"[{a.stage}, since {a.since or 'start'}]"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
