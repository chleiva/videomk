"""The price of a video, in ONE place (R248, docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md; the model is docs/CREDITS_VS_COST_AUDIT_2026-11-30.md section 4).

Pure functions, no I/O, no model call, nothing imported that is heavy (the capabilities function may import this file). Every number is a runtime knob of the plans config (`common/plans.KNOBS`).

  price(...)        the credits of a video. Two models, chosen by the knob `pricing_model`:
                      v1 (default, DARK): started minutes (at least 1, at most 12) x the 4K multiplier x the ledger scale. EXACTLY what the launcher always charged (`wallet.credits_for_minutes`):
                         released apps compute 1 credit per started minute on the phone and do not call the quote, so nothing a released app does may change while v1 is on.
                      v2: the output part (started minutes x credits_per_output_minute x the 4K multiplier) + the SOURCES part (every video longer than source_free_seconds pays
                         max(source_min_credits, started minutes x source_minute_credits)) + the ATTACHMENTS part (photos and videos together above attachments_free: one credit per
                         started block of attachments_per_credit). The three are added in REFERENCE units (the x10 ledger: 10 credits a minute) and rounded UP once to the live ledger:
                         credits = ceil(units x credit_scale / 10). With credit_scale 10 the knobs are literally what is charged; with credit_scale 1 (the ledger not migrated yet) a v2
                         price of a plain video is the same number as v1 (10 units = 1 credit a minute), and only the extras round up to whole credits.
                      R262 (price list v3, docs/CREDIT_CALCULATOR_DESIGN_2026-11-30.md section 1): minutes 4 and up have their own rate (knobs credits_per_output_minute_long, credits_4k_per_minute_long; 0 = the rate of
                      minutes 1 to 3, today's), and the result carries `lines`: the line items of the "Why N credits?" sheet, the receipt and the ledger, from the SAME arithmetic.
  price_list(...)   the public price list (rates, free allowances, minimums, worked examples) from the same knobs and the same `price()`: what the apps' sheet and the website calculator show.
  capacity(...)     what fits the chosen length (`engine.clip_capacity.decide` for clips and photos together), the smallest standard length where everything fits.
  eta(...)          seconds after the upload from MEASURED timings (labels M measured, E estimate in the returned `model`).
  token / verify    the signed, short-lived price token: the price shown is the price charged.
  extras_cost_estimate_usd(...)   what attachments and sources cost us (estimate), for the R199 alarm.
"""
import base64
import hashlib
import hmac
import json
import math
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

REFERENCE_SCALE = 10      # the knobs `credits_per_output_minute`, `source_*`, `attachments_*` are written in the x10 ledger; credit_scale 1 divides them by this
LONG_FROM_MINUTE = 4      # R258: minutes 1 to 3 at the first rate, minutes 4 to 12 at the "long" rate
MAX_MINUTES = 12          # = common.wallet.MAX_MINUTES (a test keeps the two equal): the longest video that is priced
EPS = 1e-9

# ---- the estimate of what the extras cost US, for the R199 alarm (docs/CREDITS_VS_COST_AUDIT_2026-11-30.md section 3(b))
USD_PER_ATTACHMENT = 0.00114        # E: blended cost of one photo or short video (22 videos + 75 photos, and the 500 mix)
USD_PER_SOURCE_MINUTE = 0.0085      # M: long-video understanding, 0.0082 to 0.0095 per source minute (Transcribe + Bedrock + compute)
USD_PER_SOURCE_FIXED = 0.03         # M: the fixed part of one source (a 33 s source cost 0.030)

# ---- the ETA model: seconds AFTER the upload. M = measured on QA runs, E = estimate (labels are returned to the caller)
ETA_CLIP_S = (15.0, 38.0)           # M: analysis of one phone clip, median 15.0 s, a 20 s 4K60 HEVC clip 38.3 s (R243 live run, docs/ONE_FLOW_S0_2026-11-30.md section 12)
ETA_PHOTO_FIXED_S, ETA_PHOTO_PER_S = 15.0, 0.14   # E: prepare 15 s + contact sheets about 70 s per 500 photos (docs/MANY_PHOTOS_2026-11-29.md section 12)
ETA_SOURCE_FIXED_S, ETA_SOURCE_PER_MIN_S = 60.0, 2.5   # M for one 120 minute source: 296 s start to done (docs/LONG_VIDEO_2H_RUN_2026-11-29.md); sources of one job run side by side (E)
ETA_DIGEST_FIXED_S, ETA_DIGEST_PER_MIN_S, ETA_DIGEST_MAX_S = 60.0, 10.0, 480.0   # R251: UNDERSTAND a long source through the digest service: M on QA (R247 live check: a 10 min talk 164 s, a 16 min film 144 s), E for 2 hours (6 to 8 minutes); a source whose digest is cached costs about 0
ETA_DIGEST_CACHED_S = 5.0           # a cached digest: a table read and one `get`
ETA_CUT_S = (20.0, 60.0)            # E: the cut of the moments the plan shows (up to 20 at a time, each about 15 s: ETA_CLIP_S) after the plan
LAZY_FIRST_READ_S = (3.0, 8.0)      # E (R285, no measurement was possible at zero spend): the extra seconds the FIRST reading of a video adds to its clip analysis under lazy (9 ranged frame reads, the provider moderation and the vision verdict; the add path measured "ready 4.4 s" for all of that plus poster and embedding): median, worst
ETA_SOURCE_P90 = 1.7                # M: the same run's quoted p90 over its p50 (503 / 296)


# ------------------------------------------------------------------------------------------------ small helpers
def started_source_minutes(seconds: float, cap_minutes: int = 240) -> int:
    """Started minutes of ONE source, at least 1, at most the knob source_max_minutes."""
    return max(1, min(int(cap_minutes), _ceil(float(seconds) / 60.0)))


def multipliers(resolution: Any, cfg: Optional[Dict[str, Any]] = None) -> Tuple[float, float]:
    """(v1 multiplier, v2 multiplier) of a resolution: v1 follows engine.format_options (3 for 4K), v2 the knob credits_4k_multiplier (default 6: 60 a minute, flat). 1 and 1 for everything but 4K."""
    from engine import format_options
    v1 = float(format_options.credits_multiplier(resolution))
    return v1, (float(knobs(cfg)["credits_4k_multiplier"]) if v1 != 1 else 1.0)


def started_minutes(minutes: Any) -> int:
    """Started minutes, at least 1, at most MAX_MINUTES: 0.2 -> 1, 1 -> 1, 1.01 -> 2, 99 -> 12 (the rule the wallet always had)."""
    try:
        m = float(minutes)
    except (TypeError, ValueError):
        m = 1.0
    return max(1, min(MAX_MINUTES, math.ceil(round(m, 6))))


def _f(cfg: Dict[str, Any], name: str) -> float:
    try:
        return float(cfg[name])
    except (KeyError, TypeError, ValueError):
        from common import plans
        return float(plans.KNOBS[name][0])


def _ceil(x: float) -> int:
    return int(math.ceil(x - EPS))


def knobs(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The live pricing knobs, cleaned (the plans config)."""
    from common import plans
    cfg = plans.config() if cfg is None else cfg
    names = ("pricing_model", "credit_scale", "credits_per_output_minute", "credits_per_output_minute_long", "credits_4k_per_minute_long", "credits_4k_multiplier", "source_free_seconds", "source_minute_credits", "source_min_credits", "source_max_minutes",
             "attachments_free", "attachments_per_credit", "quote_max_credits", "quote_token_ttl_s", "quote_analysis_concurrency", "net_credit_value_usd",
             "price_floor", "price_floor_margin", "price_floor_table")
    return {n: cfg.get(n, plans.KNOBS[n][0]) for n in names}


# ------------------------------------------------------------------------------------------------ the price
def price(minutes: Any, *, multiplier: float = 1.0, n_photos: int = 0, source_seconds: Sequence[float] = (), cfg: Optional[Dict[str, Any]] = None, model: Optional[str] = None,
          v1_multiplier: Optional[float] = None, look: Optional[str] = None) -> Dict[str, Any]:
    """The credits of ONE video and how they add up.

    `minutes` the length asked; `multiplier` the resolution's multiplier of the OUTPUT part (4K); `n_photos` photos; `source_seconds` the duration in seconds of EVERY attached video
    (a video of at most `source_free_seconds` is an attachment only, a longer one is a source); `v1_multiplier` the multiplier v1 uses (engine.format_options.credits_multiplier; defaults to
    `multiplier`). `model` forces 'v1' or 'v2' (default: the knob). R321 `look`: the PRICE CLASS of the request (common/price_floor.class_for_request; today only 'whiteboard'): while the knob
    `price_floor` is on and the class has a row, the video part is never under the floor (common/price_floor.py: min multiplier of today's credits, and margin x P90 cost); the result then carries
    `floor` and a line `look_<class>` with the credits the floor added. None, the knob off or a class without a row: exactly today's price, today's fingerprint. Returns:
      {"model", "scale", "credits": int, "too_big": bool, "parts": [{"kind", "credits"}], "breakdown": {...}, "inputs": {...}}
    `parts` are in ledger credits (floats, 2 decimals) and add up to the unrounded total; `credits` is that total rounded up. `breakdown` is for the server and the admin console, never for an app."""
    k = knobs(cfg)
    model = model or ("v2" if k["pricing_model"] == "v2" else "v1")
    scale = max(1, int(k["credit_scale"]))
    mins = started_minutes(minutes)
    videos = [max(0.0, float(s or 0.0)) for s in source_seconds]
    n_att = max(0, int(n_photos)) + len(videos)
    inputs = {"minutes": mins, "multiplier": float(multiplier), "attachments": n_att}
    from common import price_floor
    floor_rule = price_floor.rule(look, k) if look else None   # R321: None = no floor for this request (the knob is off, no class, or a class without a row)
    net = float(k["net_credit_value_usd"]) / scale
    if model == "v1":
        v1m = float(multiplier if v1_multiplier is None else v1_multiplier)
        credits = int(mins * v1m * scale)   # the wallet's rule, times the ledger scale
        line = _line("video_4k" if v1m != 1 else "video", mins, "minute", 1, v1m * scale, credits)
        out = {"model": "v1", "scale": scale, "credits": credits, "too_big": False, "parts": [{"kind": "video", "credits": float(credits)}], "lines": [line], "rounding": 0.0, "total": credits,
               "rates_version": rates_version(k),
               "breakdown": {"minutes": mins, "multiplier": v1m, "scale": scale}, "inputs": {"minutes": mins, "multiplier": v1m}}
        if floor_rule:
            fl = price_floor.floor_credits(credits, mins, v1m != 1, floor_rule, net, scale)
            total = max(credits, _ceil(fl["credits"]))
            extra = fl["credits"] - credits
            out.update({"credits": total, "total": total, "parts": [{"kind": "video", "credits": float(credits)}, {"kind": f"look_{look}", "credits": round(extra, 2)}],
                        "lines": [line, _line(f"look_{look}", mins, "minute", 1, extra / mins, extra, detail={"by": fl["by"]})], "rounding": round(total - fl["credits"], 4),
                        "floor": {"class": look, "base_credits": credits, **{x: fl[x] for x in ("by", "need", "per_minute", "p90_usd_per_min", "min_multiplier", "margin", "net_credit_usd")}}})
            out["breakdown"]["look"], out["inputs"]["look"] = look, look
        return out
    four_k = float(multiplier) != 1.0
    base = _f(k, "credits_per_output_minute")
    r1 = base * float(multiplier)                                           # reference credits per started minute, minutes 1 to LONG_FROM_MINUTE - 1
    r_long_knob = _f(k, "credits_4k_per_minute_long" if four_k else "credits_per_output_minute_long")
    r2 = r_long_knob if r_long_knob > 0 else r1                             # minutes LONG_FROM_MINUTE and up (0 = same as the first rate)
    n1, n2 = min(mins, LONG_FROM_MINUTE - 1), max(0, mins - (LONG_FROM_MINUTE - 1))
    out_units = n1 * r1 + n2 * r2 if r2 != r1 else mins * r1
    factor = scale / float(REFERENCE_SCALE)
    floor_info, floor_units = None, 0.0
    if floor_rule:   # R321: the video part is lifted to the floor; sources and attachments are priced as always and added on top
        fl = price_floor.floor_credits(out_units * factor, mins, four_k, floor_rule, net, scale)
        floor_units = max(0.0, fl["credits"] / factor - out_units)
        floor_info = {"class": look, "base_credits": round(out_units * factor, 4), **{x: fl[x] for x in ("by", "need", "per_minute", "p90_usd_per_min", "min_multiplier", "margin", "net_credit_usd")}}
    free_s, per_min, floor, cap_min = _f(k, "source_free_seconds"), _f(k, "source_minute_credits"), _f(k, "source_min_credits"), int(_f(k, "source_max_minutes"))
    sources: List[Dict[str, Any]] = []
    for s in videos:
        if s > free_s + EPS:
            sm = max(1, min(cap_min, _ceil(s / 60.0)))
            sources.append({"seconds": round(s, 2), "minutes": sm, "units": max(floor, sm * per_min)})
    src_units = sum(x["units"] for x in sources)
    free_n, per_credit = int(_f(k, "attachments_free")), _f(k, "attachments_per_credit")
    billed = max(0, n_att - free_n)
    att_units = float(_ceil(billed / per_credit)) if billed and per_credit > 0 else 0.0
    raw = out_units + floor_units + src_units + att_units
    credits = max(1, _ceil(raw * factor))
    parts = [{"kind": "video", "credits": round(out_units * factor, 2)}]
    if floor_info:
        parts.append({"kind": f"look_{look}", "credits": round(floor_units * factor, 2)})
        inputs["look"] = look
    if src_units:
        parts.append({"kind": "long_sources", "credits": round(src_units * factor, 2)})
    if att_units:
        parts.append({"kind": "attachments", "credits": round(att_units * factor, 2)})
    ceiling = _f(k, "quote_max_credits") * factor
    inputs.update({"sources": sorted(x["minutes"] for x in sources)})
    # R262 the line items (the "Why N credits?" sheet, the receipt, the ledger): rates and credits in LIVE ledger credits, `quantity` in `unit`, `per` = how many units one `rate` covers
    kind = "video_4k" if four_k else "video"
    lines: List[Dict[str, Any]] = [_line(kind, n1, "minute", 1, r1 * factor, n1 * r1 * factor, detail={"from_minute": 1, "to_minute": min(mins, LONG_FROM_MINUTE - 1)})]
    if n2:
        lines.append(_line(kind + "_long", n2, "minute", 1, r2 * factor, n2 * r2 * factor, detail={"from_minute": LONG_FROM_MINUTE, "to_minute": mins}))
    if floor_info:
        lines.append(_line(f"look_{look}", mins, "minute", 1, floor_units * factor / mins, floor_units * factor, detail={"by": floor_info["by"]}))
    if sources:
        src_minutes = sum(x["minutes"] for x in sources)
        floored = sum(1 for x in sources if x["units"] > x["minutes"] * per_min + EPS)
        lines.append(_line("sources", src_minutes, "minute", 1, per_min * factor, src_units * factor,
                           detail={"videos": len(sources), "minimum_each": round(floor * factor, 4), "minimum_applied": floored, "free_seconds": int(free_s)}))
    if att_units:
        lines.append(_line("items", billed, "attachment", per_credit, 1.0 * factor, att_units * factor, detail={"attachments": n_att, "free": free_n}))
    rounding = round(credits - sum(x["credits"] for x in lines), 4)
    return {"model": "v2", "scale": scale, "credits": credits, "too_big": credits > ceiling + EPS, "parts": parts, "lines": lines, "rounding": rounding, "total": credits, "rates_version": rates_version(k),
            **({"floor": floor_info} if floor_info else {}),
            "breakdown": {"minutes": mins, "multiplier": float(multiplier), "output_units": round(out_units, 4), "sources": sources, "source_units": round(src_units, 4), "attachments": n_att,
                          "attachments_billed": billed, "attachment_units": att_units, "raw_units": round(raw, 4), "scale": scale, "rounded_up_by": round(credits - raw * factor, 4),
                          "max_credits": round(ceiling, 2), **({"look": look, "floor_units": round(floor_units, 4)} if floor_info else {})},
            "inputs": inputs}


def _line(key: str, quantity: Any, unit: str, per: Any, rate: float, credits: float, detail: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """One line item. `label_key` names the words in `common/pricing_labels.py` (English and Spanish); numbers are never in the label. `credits` = quantity x rate / per, before the single rounding."""
    return {"key": key, "label_key": f"credits.line.{key}", "quantity": quantity, "unit": unit, "per": int(per) if per == int(per) else round(float(per), 4), "rate": round(rate, 4), "credits": round(credits, 4),
            **({"detail": detail} if detail else {})}


def rates_version(k: Dict[str, Any]) -> str:
    """A short fingerprint of every number the v2 price depends on: a receipt that stores it can say which price list it was made under."""
    names = ("credit_scale", "credits_per_output_minute", "credits_per_output_minute_long", "credits_4k_per_minute_long", "credits_4k_multiplier", "source_free_seconds", "source_minute_credits",
             "source_min_credits", "source_max_minutes", "attachments_free", "attachments_per_credit")
    from common import price_floor
    raw = json.dumps([float(k.get(n) or 0) for n in names] + price_floor.version_part(k), separators=(",", ":"))   # R321: the floor's numbers are part of the list only while the floor is on
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]


# ------------------------------------------------------------------------------------------------ the price of an edit (R264)
def edit_price(facts: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The credits of PUBLISHING an edit (the preview stays free), as lines like the price of a video (docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md section 3):

        scenes   every scene whose words, picture or look changed and must be rendered again           edit_scene_credits (2) per scene at 1080p; at 4K x credits_4k_multiplier (like the video minute); all scenes when the
                 look of the whole video changed (theme, mood, subtitles), the total of this line never above `edit_cap_share` (0.6) of what a NEW video of this length costs
        voices   scenes whose voice only changed (same words and picture: speech, no new render)       edit_voice_credits (0.5) per scene
        length   the seconds this edit ADDS beyond the video as last published, at the normal per-minute rate of the price list (the first rate while the video is under 3 minutes, the long rate after)
        minimum  the least a chargeable edit costs                                                       edit_min_credits (10 reference credits = 1 of today's credits)
    Free (0 credits, no lines): title, description, chapter names, reorder, delete, sound effect, music: nothing is made again. Rates are reference credits (the x10 ledger), the total is rounded up ONCE to the live
    ledger like a video's. `facts`: {scenes_remade, scenes_voice, scenes_added, look_all, added_s, scenes_total, now_s, resolution (or four_k)}. -> {credits, lines, rounding, total, chargeable, rates_version}"""
    from common import plans
    k = knobs(cfg)
    c = plans.config() if cfg is None else cfg
    scale = max(1, int(k["credit_scale"]))
    factor = scale / float(REFERENCE_SCALE)
    fw = facts.get("fix_word") if isinstance(facts.get("fix_word"), dict) else None   # R406 (docs/FIX_A_WORD_R406.md): fix a word. The first `fix_word_free_per_video` fixes of a video and every undo cost nothing (the real cost is cents); later fixes pay the usual price of what they make again, at least the minimum
    if fw and (fw.get("undo") or int(fw.get("done") or 0) < max(0, int(c.get("fix_word_free_per_video", 3)))):
        return {"credits": 0, "lines": [], "rounding": 0.0, "total": 0, "chargeable": False, "rates_version": rates_version(k)}
    four_k = bool(facts.get("four_k")) or str(facts.get("resolution") or "").lower() in ("2160p", "4k")
    mult = _f(k, "credits_4k_multiplier") if four_k else 1.0
    n_remade = max(0, int(facts.get("scenes_remade") or 0))   # an ADDED scene pays by its length below, not twice
    if facts.get("look_all"):
        n_remade = max(n_remade, int(facts.get("scenes_total") or 0) - max(0, int(facts.get("scenes_added") or 0)) - max(0, int(facts.get("scenes_voice") or 0)))
    n_voice = max(0, int(facts.get("scenes_voice") or 0))
    added_s = max(0.0, float(facts.get("added_s") or 0.0))
    scene_rate = float(c.get("edit_scene_credits", 2.0)) * mult
    voice_rate = float(c.get("edit_voice_credits", 0.5))
    base = _f(k, "credits_per_output_minute")
    r1 = base * mult
    r_long_knob = _f(k, "credits_4k_per_minute_long" if four_k else "credits_per_output_minute_long")
    r_long = r_long_knob if r_long_knob > 0 else r1
    rate_min = r_long if float(facts.get("original_s") or facts.get("now_s") or 0.0) >= 3 * 60.0 else r1   # the minutes added after the third pay the long rate
    rate_s = rate_min / 60.0
    cap = None
    scenes_units = n_remade * scene_rate
    if n_remade and facts.get("now_s"):   # editing everything never costs more than a share of making the video again
        cap = float(c.get("edit_cap_share", 0.6)) * max(1.0, float(facts["now_s"]) / 60.0) * r1
        scenes_units = min(scenes_units, cap)
    length_units = math.ceil(added_s - EPS) * rate_s if added_s > EPS else 0.0
    voice_units = n_voice * voice_rate
    raw = scenes_units + voice_units + length_units
    chargeable = raw > EPS or bool(fw)
    lines: List[Dict[str, Any]] = []
    if not chargeable:
        return {"credits": 0, "lines": [], "rounding": 0.0, "total": 0, "chargeable": False, "rates_version": rates_version(k)}
    if scenes_units > EPS:
        lines.append(_line("edit_scenes", n_remade, "scene", 1, (scenes_units / n_remade) * factor, scenes_units * factor, detail={"per_scene": round(scene_rate * factor, 4), **({"capped_at": round(cap * factor, 4)} if cap is not None and scenes_units >= cap - EPS else {})}))
    if voice_units > EPS:
        lines.append(_line("edit_voices", n_voice, "scene", 1, voice_rate * factor, voice_units * factor))
    if length_units > EPS:
        lines.append(_line("edit_length", int(math.ceil(added_s - EPS)), "second", 1, rate_s * factor, length_units * factor, detail={"per_minute": round(rate_min * factor, 4)}))
    floor = float(c.get("edit_min_credits", 10.0))
    if raw < floor - EPS:
        lines.append(_line("edit_minimum", 1, "edit", 1, (floor - raw) * factor, (floor - raw) * factor))
    total_units = max(raw, floor)
    credits = max(1, _ceil(total_units * factor))
    rounding = round(credits - sum(x["credits"] for x in lines), 4)
    return {"credits": credits, "lines": lines, "rounding": rounding, "total": credits, "chargeable": True, "rates_version": rates_version(k)}


# ------------------------------------------------------------------------------------------------ the public price list (R262)
def _ex(key: str, minutes: float, *, four_k: bool = False, photos: int = 0, videos: Sequence[float] = ()) -> Dict[str, Any]:
    return {"id": key, "minutes": minutes, "four_k": four_k, "photos": photos, "source_seconds": list(videos)}


# The worked cases of docs/CREDIT_CALCULATOR_DESIGN_2026-11-30.md section 1.2 (ex1 to ex8 are the public ones, ex9 and ex10 the two long-video flags). Inputs only: the numbers come from `price()`.
EXAMPLES: List[Dict[str, Any]] = [
    _ex("ex1", 1, four_k=True, photos=84),                                                    # 84 photos, 1 min, 4K
    _ex("ex2", 5, four_k=True, photos=84, videos=[15] * 13 + [600] * 3),                       # 84 photos + 13 clips of 15 s + 3 long videos of 10 min, a 5 min 4K video
    _ex("ex3", 0.5, photos=75, videos=[15] * 22),                                              # 22 short videos + 75 photos, 30 s
    _ex("ex4", 2, photos=40, videos=[960]),                                                    # one 16 min video + 40 photos, 2 min
    _ex("ex5", 5, videos=[2400] * 3),                                                          # three 40 min videos, 5 min
    _ex("ex6", 1),                                                                             # a plain 1 min video, text only
    _ex("ex7", 5, videos=[7200]),                                                              # a 2 hour talk, 5 min summary
    _ex("ex8", 10, photos=400, videos=[15] * 100),                                             # 500 attachments (400 photos and 100 clips of 15 s), 10 min
    _ex("ex9", 12, four_k=True, photos=20),                                                    # 12 min 4K
    _ex("ex10", 12, photos=20),                                                                # 12 min 1080p
]


def reference_multiplier(four_k: bool, cfg: Optional[Dict[str, Any]] = None) -> float:
    """The v2 multiplier of a resolution the way the price list names it: 1 or the knob credits_4k_multiplier."""
    return float(knobs(cfg)["credits_4k_multiplier"]) if four_k else 1.0


def example_price(ex: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None, *, model: str = "v2") -> Dict[str, Any]:
    return price(ex["minutes"], multiplier=reference_multiplier(bool(ex.get("four_k")), cfg), n_photos=int(ex.get("photos") or 0), source_seconds=ex.get("source_seconds") or (), cfg=cfg, model=model)


def price_list(cfg: Optional[Dict[str, Any]] = None, *, examples: int = 8) -> Dict[str, Any]:
    """The PUBLIC price list: every rate, allowance and minimum of the formula and the worked examples, from the same knobs and the same `price()` that charge. No account data: safe to publish (a website
    calculator, the apps' "How credits are priced" sheet). Rates are in LIVE ledger credits (credit_scale applied); `credit_scale` and `rates_version` say which ledger and which list.
    `active` is true only when the live model is v2: while it is false (the default) the list describes a price that is not charged yet and an app must not show it.
    The formula in ten lines (also in docs/CREDITS_LEDGER_AND_USAGE_API_2026-11-30.md):
        minutes   = clamp(ceil(asked minutes), 1, 12)
        video     = min(minutes, 3) x rate1 + max(0, minutes - 3) x rate2          (rate1/rate2 of 1080p, or of 4K)
        sources   = sum over attached videos longer than 20 s of max(3, ceil(seconds / 60) x 1)      (at most 240 minutes each)
        items     = ceil(max(0, photos + all attached videos - 20) / 7)
        credits   = max(1, ceil((video + sources + items) x credit_scale / 10))       (rounded up ONCE, never per line)"""
    k = knobs(cfg)
    scale = max(1, int(k["credit_scale"]))
    factor = scale / float(REFERENCE_SCALE)
    base = _f(k, "credits_per_output_minute")
    r4 = base * _f(k, "credits_4k_multiplier")
    long_hd = _f(k, "credits_per_output_minute_long") or base
    long_4k = _f(k, "credits_4k_per_minute_long") or r4
    free_n, per_credit = int(_f(k, "attachments_free")), _f(k, "attachments_per_credit")
    live = price(1, cfg=cfg, model="v2")["credits"]
    ex_out = []
    for ex in EXAMPLES[:max(0, int(examples))]:
        r = example_price(ex, cfg)
        ex_out.append({**ex, "credits": r["credits"], "lines": r["lines"], "rounding": r["rounding"], "total": r["total"]})
    from common import pricing_labels
    return {"version": 1, "active": bool(price(1, cfg=cfg)["model"] == "v2"), "model": "v2", "credit_scale": scale, "rates_version": rates_version(k), "unit": "credits",
            "rates": {"video": {"first": round(base * factor, 4), "long": round(long_hd * factor, 4), "first_minutes": LONG_FROM_MINUTE - 1, "long_from_minute": LONG_FROM_MINUTE, "per": "started minute"},
                      "video_4k": {"first": round(r4 * factor, 4), "long": round(long_4k * factor, 4), "first_minutes": LONG_FROM_MINUTE - 1, "long_from_minute": LONG_FROM_MINUTE, "per": "started minute"},
                      "sources": {"per_minute": round(_f(k, "source_minute_credits") * factor, 4), "minimum_each": round(_f(k, "source_min_credits") * factor, 4), "free_seconds": int(_f(k, "source_free_seconds")),
                                  "max_minutes": int(_f(k, "source_max_minutes")), "per": "started minute of each attached video longer than free_seconds"},
                      "items": {"free": free_n, "credits": round(1.0 * factor, 4), "per": per_credit if per_credit != int(per_credit) else int(per_credit), "per_unit": "photos and short videos together"}},
            "rules": {"rounding": "up_once", "minimum_credits": live, "max_minutes": MAX_MINUTES, "max_credits": round(_f(k, "quote_max_credits") * factor, 2), "committed": True, "line_order": ["video", "video_long", "video_4k", "video_4k_long", "sources", "items"]},
            "free": ["first_attachments", "browsing_and_searching_my_media", "price_check", "sharing", "try_again_after_our_failure"],
            "examples": ex_out, "labels": pricing_labels.labels()}


def fingerprint(result: Dict[str, Any]) -> str:
    """A short hash of the facts the price depends on (model, scale, length, multiplier and, for v2, the attachments and the source minutes). Two requests with the same fingerprint have the same price
    under the same knobs; this is what the price token binds to. NOT the knobs: knob drift is handled by the 'never more than quoted' rule."""
    raw = json.dumps([result["model"], result["scale"], result["inputs"]], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


# ------------------------------------------------------------------------------------------------ the price token
TOKEN_VERSION = "q1"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_token(user: str, result: Dict[str, Any], mac: Callable[[str, str], str], *, ttl_s: int, now: Optional[float] = None) -> str:
    """`q1.<payload>.<signature>`. The payload binds the account, the credits, the model, the scale, the fingerprint and the expiry; the signature is `mac("price_token", payload)` (an HMAC with a
    server key that never leaves the server). Opaque to the apps: they send it back as `price_token` on Create."""
    now = time.time() if now is None else now
    body = {"u": user, "c": int(result["credits"]), "m": result["model"], "s": int(result["scale"]), "f": fingerprint(result), "x": int(now) + int(ttl_s)}
    payload = _b64(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    return f"{TOKEN_VERSION}.{payload}.{mac('price_token', payload)[:40]}"


def read_token(token: Any, user: str, mac: Callable[[str, str], str], *, now: Optional[float] = None) -> Tuple[Optional[Dict[str, Any]], str]:
    """(the payload, "ok"), (the payload, "expired") (valid signature, too late) or (None, why) with why `malformed`, `tampered` or `other_account`. Never raises."""
    now = time.time() if now is None else now
    try:
        if not isinstance(token, str) or len(token) > 600:
            return None, "malformed"
        ver, payload, sig = token.split(".")
        if ver != TOKEN_VERSION:
            return None, "malformed"
        if not hmac.compare_digest(sig, mac("price_token", payload)[:40]):
            return None, "tampered"
        body = json.loads(_unb64(payload))
        if not isinstance(body, dict) or not all(x in body for x in ("u", "c", "m", "s", "f", "x")):
            return None, "malformed"
    except Exception:   # noqa: BLE001 - any shape problem is a bad token, never a crash
        return None, "malformed"
    if body["u"] != user:
        return None, "other_account"
    if int(body["x"]) < now:
        return body, "expired"   # the signature is valid: the quoted credits can still be read (Create only lets them cap a charge)
    return body, "ok"


def charge_for(result: Dict[str, Any], token_body: Optional[Dict[str, Any]]) -> Tuple[int, str]:
    """(the credits to charge, the rule that decided): the price shown is the price charged, never higher.
      no token                      -> the price now ("no_token"; released apps and v1 callers)
      token, same facts             -> at most the quoted credits ("quoted"): a knob raised after the quote cannot raise the charge; a price that fell is charged lower
      token, other facts (the person changed the request after the quote) -> the price now when it is not above the quote ("changed_lower"); above it: "changed_higher" (the caller refuses with
                                       409 `price_changed` and the new price, nothing is charged)
      token from another model or scale (a flip happened in between) -> treated as other facts."""
    now_credits = int(result["credits"])
    if not token_body:
        return now_credits, "no_token"
    quoted = int(token_body["c"])
    same = token_body["f"] == fingerprint(result)
    if same:
        return min(now_credits, quoted), "quoted"
    return (now_credits, "changed_lower") if now_credits <= quoted else (now_credits, "changed_higher")


# ------------------------------------------------------------------------------------------------ what fits
def photo_slots(minutes: float) -> int:
    """The most photos a video of this length can show (engine.curate.max_used: 85 % of the seconds, 1.0 s a photo, at least 3). Kept here without importing PIL; a test keeps the two equal."""
    from engine import clip_capacity as cc
    return max(3, int(float(minutes) * 60 * cc.SHARE / cc.SECONDS_PER_PHOTO))


def capacity(minutes: float, n_photos: int, assets: Sequence[Dict[str, Any]], *, presets: Sequence[float], plan_max_minutes: Optional[float] = None, max_items: Optional[int] = None) -> Dict[str, Any]:
    """What fits a video of `minutes`: {"fits_all", "photos_fit", "clips_fit", "would_leave_out", "suggested_minutes", "plan_cap", "limited_by"}.
    `assets` are the person's videos as the planner sees them (`id`, `duration` = the part used, `speech`); `engine.clip_capacity.decide` decides for clips and photos together; photos alone
    follow the photos' own rule (`photo_slots`). `suggested_minutes`: the smallest standard length longer than the chosen one (and within the plan) where everything fits; None when it
    already fits or none does (a plan's item cap is never lifted by a longer video, so it suggests nothing then).
    R254 `max_items` (the plan's items per video, `limits.max_total`): photos and videos together never go above it, whatever the length (clips first, then the photos that are left); `plan_cap` echoes it and
    `limited_by` says what holds the video back: "plan" (the item cap, even when the length would fit them), "length" (the length) or None (everything fits)."""
    from engine import clip_capacity as cc

    from common import understand as U
    has_moments = any(U.is_moment(x) for x in assets)
    units = (len({x["moment"]["src"] for x in assets if U.is_moment(x)}) + len([x for x in assets if not U.is_moment(x)])) if has_moments else len(assets)   # a long video counts once
    room = None if max_items is None else max(0, int(max_items))
    over_cap = room is not None and int(n_photos) + units > room

    def raw(m: float) -> Dict[str, Any]:   # what the length alone allows
        if has_moments:   # R251: long videos are counted by their moments (a long video counts once: it fits when at least one of its moments does)
            q = cc.quote_capacity(m, n_photos, assets)
            return {"fits_all": q["fits_all"], "photos": q["photos"], "clips": q["clips"]}
        if not assets:
            return {"fits_all": n_photos <= photo_slots(m), "photos": min(n_photos, photo_slots(m)), "clips": 0}
        d = cc.story_capacity(m, n_photos, assets)   # R256: the Plan step's own arithmetic (the story sees every clip; the clips take their share; the photos what is left), so the fit line on Create tells the truth
        return {"fits_all": bool(d["fits_all"]), "photos": d["photos"], "clips": d["clips"]}

    def fit(m: float) -> Dict[str, Any]:
        f = raw(m)
        if over_cap:   # the item cap: nothing above it is used, so not everything fits at any length
            clips = min(f["clips"], room)
            f = {"fits_all": False, "photos": min(f["photos"], room - clips), "clips": clips}
        return f
    now = fit(float(minutes))
    out = {"fits_all": now["fits_all"], "photos_fit": now["photos"], "clips_fit": now["clips"], "would_leave_out": (n_photos - now["photos"]) + (units - now["clips"]), "suggested_minutes": None,
           "plan_cap": room, "limited_by": "plan" if over_cap else (None if now["fits_all"] else "length")}
    if not now["fits_all"] and not over_cap:
        for m in sorted(float(x) for x in presets):
            if m > float(minutes) + EPS and (plan_max_minutes is None or m <= plan_max_minutes + EPS) and fit(m)["fits_all"]:
                out["suggested_minutes"] = m
                break
    return out


# ------------------------------------------------------------------------------------------------ how long
def eta(minutes: Any, *, resolution: Any = "1080p", look: Any = None, n_photos: int = 0, n_short_videos: int = 0, source_minutes: Sequence[int] = (), concurrency: int = 5,
        watermark: bool = True, digest: bool = False, cached_sources: int = 0, cached_flags: Optional[Sequence[bool]] = None, cfg: Optional[Dict[str, Any]] = None,
        first_read_s: Optional[Tuple[float, float]] = None, n_read_now: Optional[int] = None) -> Dict[str, Any]:
    """Seconds AFTER the upload: {"low", "expected", "high", "phases", "model"} (p20, p50, p90 of the run). R259: ONE model for the quote and for the live time left (common/eta.py: plan, scenes, render
    and finish by length, resolution and look, fitted on the Step Functions history of QA, docs/ETA_CALCULATOR_2026-11-30.md) plus the understanding of what the person attached, which the quote knows
    best: short videos by count at the live analysis concurrency (waves of ETA_CLIP_S), photos by count, long sources by minutes (the longest: they run side by side; with the digest, cached ones about 0,
    then the cut of the moments the plan shows). Upload time is NOT included (the app measures it)."""
    from common import eta as model
    k = model.knobs(cfg)
    conc = max(1, int(concurrency))
    waves = math.ceil(max(0, int(n_short_videos if n_read_now is None else n_read_now)) / conc)   # R285 lazy: `n_read_now` = the unread videos read now; `n_short_videos` stays what the video may hold (plan and render)
    extra = first_read_s or (0.0, 0.0)   # R285: lazy: the videos counted here are the UNREAD ones, each wave also reads its videos for the first time
    clips_lo, clips_hi = waves * (ETA_CLIP_S[0] + extra[0]), waves * (ETA_CLIP_S[1] + extra[1])
    photos = (ETA_PHOTO_FIXED_S + ETA_PHOTO_PER_S * int(n_photos)) if n_photos > 0 else 0.0
    cut_lo = cut_hi = 0.0
    if digest and source_minutes:   # R251: long sources are understood by the digest service (side by side, 8 at a time: the longest decides) and only the moments the plan shows are cut after the plan
        def own(m: int) -> float:
            return min(ETA_DIGEST_MAX_S, ETA_DIGEST_FIXED_S + ETA_DIGEST_PER_MIN_S * m)
        if cached_flags is not None and len(cached_flags) == len(source_minutes):   # R254: the digest service said which sources are cached: each one is read as it is
            per = [ETA_DIGEST_CACHED_S if c else own(int(m)) for m, c in zip(source_minutes, cached_flags)]
        else:
            mins = sorted((int(m) for m in source_minutes), reverse=True)
            cached = min(max(0, int(cached_sources)), len(mins))
            per = [ETA_DIGEST_CACHED_S] * cached + [own(m) for m in mins[cached:]]   # the shortest ones are the cached ones (the optimistic reading)
        src_lo, cut_lo, cut_hi = max(per), ETA_CUT_S[0], ETA_CUT_S[1]
    else:
        src_lo = max([ETA_SOURCE_FIXED_S + ETA_SOURCE_PER_MIN_S * int(m) for m in source_minutes], default=0.0)
    und_exp = max(max(clips_lo, photos, src_lo) + cut_lo, k["understand_floor_s"])
    und_hi = clips_hi + photos + src_lo * ETA_SOURCE_P90 + cut_hi
    f = model.facts(minutes, resolution or "1080p", look, watermark=watermark, n_photos=n_photos, n_clips=n_short_videos, source_minutes=[float(m) for m in source_minutes], concurrency=conc)
    r = model.predict(f, k, understand=(und_exp * k["bands"]["understand"][0], und_exp, max(und_hi, und_exp)))
    model_info = {"upload": "excluded", "plan_and_render": "M: common/eta.py phases, fitted on the Step Functions wall time of the completed QA videos (docs/fixtures/eta/qa_fit.json), by length, resolution and look",
                  "clip_analysis": f"M: {ETA_CLIP_S[0]:g} s median, {ETA_CLIP_S[1]:g} s worst measured per clip, in waves of {conc} (concurrency knob quote_analysis_concurrency)",
                  **({"first_read": f"E (R285 lazy): +{extra[0]:g} s median, +{extra[1]:g} s worst per wave for the first reading of videos not read yet"} if first_read_s else {}),
                  "photo_analysis": f"E: {ETA_PHOTO_FIXED_S:g} s + {ETA_PHOTO_PER_S:g} s per photo",
                  **({"digest": f"M/E: {ETA_DIGEST_FIXED_S:g} s + {ETA_DIGEST_PER_MIN_S:g} s per source minute (at most {ETA_DIGEST_MAX_S:g} s), {ETA_DIGEST_CACHED_S:g} s when cached, then the cut {ETA_CUT_S[0]:g} to {ETA_CUT_S[1]:g} s"} if digest and source_minutes else {}),
                  "long_sources": f"M for one 120 min source (296 s): {ETA_SOURCE_FIXED_S:g} s + {ETA_SOURCE_PER_MIN_S:g} s per source minute, sources side by side (E), p90 x{ETA_SOURCE_P90}",
                  "bands": "low = p20, expected = p50, high = p90 of actual / predicted on the measured runs", "formula": [{"phase": p, "line": t} for p, t in model.explain(f, k)]}
    return {"low": r["low"], "expected": r["expected"], "shown": r["shown"], "high": r["high"], "phases": r["phases"], "model": model_info}


# ------------------------------------------------------------------------------------------------ the R199 alarm
def extras_cost_estimate_usd(n_attachments: int, source_seconds: Sequence[float] = (), *, free_seconds: float = 20.0) -> float:
    """What the attachments and the sources of one video are estimated to cost US (USD): the alarm's thresholds gain room for it (engine/costs.py). 0 for a video with neither, so a plain video's
    thresholds do not move. Attachments: E; sources: M per minute and per source (labels at the constants)."""
    n = max(0, int(n_attachments))
    longs = [float(s) for s in source_seconds if float(s or 0) > free_seconds]
    minutes = sum(max(1, _ceil(s / 60.0)) for s in longs)
    return round(n * USD_PER_ATTACHMENT + minutes * USD_PER_SOURCE_MINUTE + len(longs) * USD_PER_SOURCE_FIXED, 6)


def net_credit_value_usd(scale: int = 1, cfg: Optional[Dict[str, Any]] = None) -> float:
    """What one PAID credit of ledger scale `scale` nets us (the knob is per credit of scale 1)."""
    return float(knobs(cfg)["net_credit_value_usd"]) / max(1, int(scale))
