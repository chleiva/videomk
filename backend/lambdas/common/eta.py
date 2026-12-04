"""How long a video takes, and how long is LEFT: one honest, transparent model (R259, docs/ETA_CALCULATOR_2026-11-30.md).

Owner, 30 Nov 2026: a 5-minute 4K video, 14 minutes old, still said "About 4 min left" at "Scene 41 of 41": "Time for completion. Again, not real at all". The old estimate was one formula by length that
never looked at what the run was really doing. This file is the time calculator: pure functions, no I/O, no model call, no ML library, only sums of `fixed + rate x driver`.

THE MODEL. A video is five phases, in this order (the names are the ones the row stamps use, engine/making_progress.py):
  understand  Create until the plan step starts: long videos are watched (digest), clips and photos are made ready.     longest of: clips in waves, photos, digest of each long source
  plan        the script:                  plan_a[look] + plan_b[look] x minutes asked
  scenes      the cut of the moments, then the voices and pictures of every scene:   beats_a + beats_b x scenes (+ the cut when long videos are used)
  render      the timeline, the picture chunks, the watermark pass:   tl + r0 + r_k x waves x chunk_s(resolution, look) + mark;   waves = ceil(chunks / par), chunks = minutes x chunks_per_min(resolution, look)
  finish      stitching, the cover, the preview:   f0 + f1 x minutes x (4 for 4K, else 1)
total expected = the sum of the five phases, each scaled by the self-calibration of its bucket (common/eta_cal.py). low and high are p20 and p90: the ratio actual / predicted of the measured runs,
per phase and for the total (`bands`). The knobs are FITTED by backend/scripts/eta_calibration.py (fit, common/eta_fit.py) on the Step Functions history of the QA stage; docs/fixtures/eta/ holds the data
and the fit. M = measured, E = estimate (labels at the knobs).

THE LIVE TIME LEFT (`live`). While a video is made the server recomputes what is left from what really happened: phases already done count 0; the current phase counts its expected remainder (or, where
the row knows real progress, scenes done of all, render chunks done of all, a remainder from that progress); later phases their expected time. A run older than its high bound is `late`: the number is then a
fresh expected remainder from real progress, never a stale small one. A run whose progress has not moved for longer than the phase's p99 is `stalled`.

Backward compatible with the first version (R201): `estimate`, `minutes_range`, `note` and the card fields `eta_seconds_p50/_p90`, `eta_seconds`, `eta_overrun`, `eta_long`, `eta_note` keep their meaning.
"""
import json
import math
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from common import i18n

PHASES = ("understand", "plan", "scenes", "render", "finish")
MAKING_STATUSES = ("STARTED_PROCESSING", "PLOT_CREATION", "ASSETS_CREATION", "RENDERING")

KNOBS: Dict[str, Any] = {
    # understand: a long source is watched by the digest service (side by side, the longest decides); a clip by the analysis (waves of the live concurrency); photos by a contact-sheet pass
    "digest_fixed_s": 60.0, "digest_per_min_s": 10.0, "digest_max_s": 480.0, "digest_cached_s": 5.0,   # M: R247 live check (10 min talk 164 s, 16 min film 144 s), 74-375 s on 30 Nov; E above 16 min
    "clip_s": 15.0, "photo_fixed_s": 15.0, "photo_per_s": 0.14, "cut_s": 13.5,                          # M clip (R243); E photos; M cut (12-25 s on 30 Nov)
    "assumed_source_min": 12.0,                                                                         # E: the live row does not know a long source's length: it assumes this
    "understand_floor_s": 3.0,
    # plan (by look class)
    "plan_a": {"other": 19.3, "cartoon": 18.3, "whiteboard": 12.7}, "plan_b": {"other": 6.12, "cartoon": 10.99, "whiteboard": 60.15},   # M: 340 QA runs (whiteboard 27, cartoon 31)
    # scenes
    "scenes_per_min": 4.67, "scenes_fixed": 1.1, "beats_a": 3.9, "beats_b": 0.51,   # M
    # render
    "tl_s": 2.4, "r0": 53.1, "r_k": 0.98, "par": 32,   # M: the render phase = r0 + r_k x waves x chunk_s; 32 chunks at a time (renderConcurrency, peak seen 32)
    "cpm": {"1:other": 3.9, "1:cartoon": 13.8, "1:whiteboard": 4.0, "4:other": 12.5, "4:cartoon": 14.1, "4:whiteboard": 12.9},   # M (4K cells: 11, 4 and 2 runs)
    "chunk_s": {"1:other": 104.0, "1:cartoon": 106.0, "1:whiteboard": 105.0, "4:other": 69.0, "4:cartoon": 219.0, "4:whiteboard": 74.0},
    "mark_work": 100.0, "mark_a": 13.9, "mark_b": 2.61,   # M: 9 runs had a watermark pass (thin)
    # finish
    "f0": 1.2, "f1": 2.21,   # M
    # bands: the ratio actual / predicted at p20 and p90, per phase and for the total by size of the run (short < 300 s, mid < 600 s, long)
    "bands": {"understand": [0.7, 1.7], "plan": [0.52, 1.78], "scenes": [0.13, 1.82], "render": [0.68, 1.54], "finish": [0.09, 1.12]},   # understand: E (the quote's 503 / 296 p90 over p50)
    "total_bands": {"short": [0.79, 1.51], "mid": [0.76, 1.57], "long": [0.8, 1.4]},   # long: 3 runs, kept from the first version
    "total_adjust": 1.046,
    # R259b (docs/ETA_TUNING_2026-11-30.md): the number SHOWN is the p80 of what is left (people forgive "done early", not "almost done" for three minutes); p80 of actual / predicted by size of run
    "total_p80": {"short": 1.34, "mid": 1.32, "long": 1.2},   # long: 3 runs, kept as an estimate (its p90 ratio is 1.4)
    # videos made of the person's own photos and clips: the v3 story step makes the plan longer by `plan_media_b` seconds per asked minute (full from `plan_media_items` photos + clips), and their runs
    # are less predictable: the shown number is widened by `media_extra` (1.0 = off: with the plan and clip terms below the history needs none; the knob stays for the next live check)
    "render_clip_x": 0.18, "render_clip_items": 5,   # clips in the story make the picture chunks slower (QA: the render of 1080p videos with clips ran 1.2x the model, chunks 155 s against 104 s; photos alone did not)
    "plan_media_b": 23.4, "plan_media_items": 40, "media_extra": 1.0, "media_from_items": 20,
    # the live part
    "stall_factor": 2.0, "stall_min_s": 120.0, "late_min_s": 20.0, "phase_late_s": 45.0, "overrun_share": 0.35, "overrun_base_s": 45.0, "min_left_s": 30.0, "almost_s": 60.0,
}

# the self-calibration (common/eta_cal.py) may scale a phase of a bucket by a factor in [CAL_MIN, CAL_MAX], and one daily step moves it by at most CAL_STEP
CAL_MIN, CAL_MAX, CAL_STEP, CAL_MIN_RUNS = 0.6, 1.8, 0.25, 8
BUCKETS = tuple(f"{p}:{l}" for p in (1, 4) for l in ("other", "cartoon", "whiteboard"))


# ------------------------------------------------------------------------------------------------ classes
def is_4k(resolution: Any) -> bool:
    return str(resolution or "").lower() in ("2160p", "4k", "uhd")


def px_of(resolution: Any) -> int:
    return 4 if is_4k(resolution) else 1


def look_class(look: Any) -> str:
    """'cartoon' | 'whiteboard' | 'other' (real, none, anything else)."""
    s = str(look or "").lower()
    return s if s in ("cartoon", "whiteboard") else "other"


def bucket_of(resolution: Any, look: Any) -> str:
    return f"{px_of(resolution)}:{look_class(look)}"


def _f(v: Any, default: float = 0.0) -> float:
    try:
        x = float(v)
        return x if x == x and abs(x) != float("inf") else default
    except (TypeError, ValueError):
        return default


def clean_minutes(minutes: Any) -> float:
    return min(15.0, max(0.25, _f(minutes, 1.0)))


def clean_cal(raw: Any) -> Dict[str, Dict[str, float]]:
    """{bucket: {phase: factor}} with every factor clamped to [CAL_MIN, CAL_MAX]; anything malformed is dropped."""
    out: Dict[str, Dict[str, float]] = {}
    scale = raw.get("scale") if isinstance(raw, dict) else None
    for b, row in (scale.items() if isinstance(scale, dict) else []):
        if b in BUCKETS and isinstance(row, dict):
            r = {ph: min(CAL_MAX, max(CAL_MIN, _f(v, 1.0))) for ph, v in row.items() if ph in PHASES and _f(v, 0.0) > 0}
            if r:
                out[b] = r
    return out


def runtime_cfg() -> Optional[Dict[str, Any]]:
    """The plans config (`eta_cal`, `eta_freeze` live there) for the functions that serve the cards; None when it cannot be read: the fitted defaults then apply. Never raises."""
    try:
        from common import plans
        return plans.config()
    except Exception:   # noqa: BLE001
        return None


def knobs(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The fitted knobs. `cfg` is the plans config: its `eta_cal` scales phases per bucket (common/eta_cal.py); `eta_freeze` true ignores it."""
    k = dict(KNOBS)
    cal = None if (not cfg or cfg.get("eta_freeze")) else cfg.get("eta_cal")
    k["cal"] = clean_cal(cal)
    return k


# ------------------------------------------------------------------------------------------------ the facts of a video
def facts(minutes: Any, resolution: Any = "1080p", look: Any = None, *, watermark: bool = True, n_photos: int = 0, n_clips: int = 0, source_minutes: Sequence[float] = (),
          cached_flags: Optional[Sequence[bool]] = None, scenes: Optional[int] = None, chunks: Optional[int] = None, concurrency: int = 5) -> Dict[str, Any]:
    """The drivers of a run, cleaned. `scenes` / `chunks` are unknown before the plan / the timeline: they are then estimated from the minutes."""
    return {"minutes": clean_minutes(minutes), "resolution": str(resolution or "1080p"), "look": str(look or ""), "watermark": bool(watermark), "n_photos": max(0, int(n_photos or 0)),
            "n_clips": max(0, int(n_clips or 0)), "sources": [max(0.0, _f(m)) for m in source_minutes], "cached": list(cached_flags) if cached_flags is not None else None,
            "scenes": int(scenes) if scenes else None, "chunks": int(chunks) if chunks else None, "concurrency": max(1, int(concurrency or 5))}


# ------------------------------------------------------------------------------------------------ the phases (expected = p50)
def digest_s(m: float, cached: bool, k: Dict[str, Any]) -> float:
    return k["digest_cached_s"] if cached else min(k["digest_max_s"], k["digest_fixed_s"] + k["digest_per_min_s"] * m)


def understand_s(f: Dict[str, Any], k: Dict[str, Any]) -> float:
    """The longest of the parts that run side by side: clips in waves, photos, the digest of each long source."""
    waves = math.ceil(f["n_clips"] / f["concurrency"]) if f["n_clips"] else 0
    photos = (k["photo_fixed_s"] + k["photo_per_s"] * f["n_photos"]) if f["n_photos"] else 0.0
    src = f["sources"]
    flags = f["cached"] if f["cached"] is not None and len(f["cached"]) == len(src) else [False] * len(src)
    digest = max([digest_s(m, c, k) for m, c in zip(src, flags)], default=0.0)
    return max(waves * k["clip_s"], photos, digest, k["understand_floor_s"])


def plan_s(f: Dict[str, Any], k: Dict[str, Any]) -> float:
    lc = look_class(f["look"])
    own = min(1.0, (f["n_photos"] + f["n_clips"]) / float(k["plan_media_items"]))   # own photos and clips: the story step reads them all
    return k["plan_a"][lc] + (k["plan_b"][lc] + k["plan_media_b"] * own) * f["minutes"]


def n_scenes(f: Dict[str, Any], k: Dict[str, Any]) -> int:
    return f["scenes"] or max(1, int(round(k["scenes_fixed"] + k["scenes_per_min"] * f["minutes"])))


def scenes_s(f: Dict[str, Any], k: Dict[str, Any]) -> float:
    return (k["cut_s"] if f["sources"] else 0.0) + k["beats_a"] + k["beats_b"] * n_scenes(f, k)


def n_chunks(f: Dict[str, Any], k: Dict[str, Any]) -> int:
    return f["chunks"] or max(1, int(math.ceil(f["minutes"] * k["cpm"][bucket_of(f["resolution"], f["look"])] - 1e-9)))


def mark_s(f: Dict[str, Any], k: Dict[str, Any]) -> float:
    """The watermark pass, only when the video is marked and its work (seconds of picture x pixels / 1080p) reaches `mark_work`."""
    px = px_of(f["resolution"])
    if not f["watermark"] or f["minutes"] * 60.0 * px < k["mark_work"]:
        return 0.0
    return k["mark_a"] + k["mark_b"] * f["minutes"] * px


def render_factor(f: Dict[str, Any], k: Dict[str, Any]) -> float:
    return 1.0 + k["render_clip_x"] * min(1.0, f["n_clips"] / float(k["render_clip_items"]))


def render_core_s(f: Dict[str, Any], k: Dict[str, Any]) -> float:
    b = bucket_of(f["resolution"], f["look"])
    core = (k["r0"] + k["r_k"] * math.ceil(n_chunks(f, k) / k["par"]) * k["chunk_s"][b]) * render_factor(f, k)
    if px_of(f["resolution"]) == 4:   # a 4K picture is never quicker than the same video in HD (the few short 4K runs measured were, by chunk luck): the HD figure is its floor
        hd = f"1:{look_class(f['look'])}"
        core = max(core, (k["r0"] + k["r_k"] * math.ceil(max(1, int(math.ceil(f["minutes"] * k["cpm"][hd] - 1e-9))) / k["par"]) * k["chunk_s"][hd]) * render_factor(f, k))
    return core


def render_s(f: Dict[str, Any], k: Dict[str, Any]) -> float:
    return k["tl_s"] + render_core_s(f, k) + mark_s(f, k)


def finish_s(f: Dict[str, Any], k: Dict[str, Any]) -> float:
    return k["f0"] + k["f1"] * f["minutes"] * px_of(f["resolution"])


PHASE_FN = {"understand": understand_s, "plan": plan_s, "scenes": scenes_s, "render": render_s, "finish": finish_s}


def phase_seconds(f: Dict[str, Any], k: Optional[Dict[str, Any]] = None) -> Dict[str, float]:
    """The expected (p50) seconds of each phase for these drivers, scaled by the self-calibration of the bucket."""
    k = k or knobs()
    scale = (k.get("cal") or {}).get(bucket_of(f["resolution"], f["look"]), {})
    adj = k["total_adjust"]   # the fitted correction of the sum of the parts (the median run is a few percent longer than its parts add up to)
    return {p: max(0.0, PHASE_FN[p](f, k) * scale.get(p, 1.0) * (1.0 if p == "understand" else adj)) for p in PHASES}


def _tier(rest: float) -> str:
    return "short" if rest < 300 else "mid" if rest < 600 else "long"


def total_bounds(ph: Dict[str, float], k: Dict[str, Any], understand_band: Optional[Tuple[float, float]] = None) -> Tuple[float, float, float]:
    """(low, expected, high) of the whole run from its phases: the understand part has its own band (sources are the least known), the rest the fitted band of runs of that size."""
    rest = sum(v for p, v in ph.items() if p != "understand")
    lo_r, hi_r = k["total_bands"][_tier(rest)]
    ulo, uhi = understand_band or tuple(k["bands"]["understand"])
    und = ph["understand"]
    return rest * lo_r + und * ulo, rest + und, rest * hi_r + und * uhi


def predict(f: Dict[str, Any], k: Optional[Dict[str, Any]] = None, understand: Optional[Tuple[float, float, float]] = None) -> Dict[str, Any]:
    """{"low", "expected", "high": seconds of the whole run after Create (p20, p50, p90), "phases": [{"phase", "expected_s", "low_s", "high_s"}]}.
    `understand` = (low, expected, high) from a caller that knows better (the quote knows which digests are cached)."""
    k = k or knobs()
    ph = phase_seconds(f, k)
    band = None
    if understand is not None:
        ph["understand"] = max(0.0, understand[1])
        band = (understand[0] / max(understand[1], 1e-9), understand[2] / max(understand[1], 1e-9)) if understand[1] > 0 else (1.0, 1.0)
    lo, ex, hi = total_bounds(ph, k, band)
    parts = [{"phase": p, "expected_s": int(round(ph[p])), "low_s": int(round(ph[p] * k["bands"][p][0])), "high_s": int(round(ph[p] * k["bands"][p][1]))} for p in PHASES]
    rest = sum(v for q, v in ph.items() if q != "understand")
    own = f["n_photos"] + f["n_clips"] >= k["media_from_items"]
    shown = ex * (k["total_p80"][_tier(rest)] * (k["media_extra"] if own else 1.0))   # the p80 of the whole run: what a Create screen shows
    return {"low": int(round(lo)), "expected": int(round(ex)), "shown": int(round(min(max(shown, ex), max(hi, ex)))), "high": int(round(max(hi, ex))), "phases": parts}


def explain(f: Dict[str, Any], k: Optional[Dict[str, Any]] = None) -> List[Tuple[str, str]]:
    """The formula with the numbers put in, one line per phase: [(phase, "12 + 5 x 5 min = 37 s")]. For the doc and for a 'Why about N min?' screen."""
    k = {**(k or knobs()), "cal": {}}
    lc, b = look_class(f["look"]), bucket_of(f["resolution"], f["look"])
    ch = n_chunks(f, k)
    waves = math.ceil(ch / k["par"])
    ph = phase_seconds(f, k)
    mk = mark_s(f, k)
    return [("understand", f"{ph['understand']:.0f} s (longest of: clips in waves, photos, digest of long videos)"),
            ("plan", f"{k['plan_a'][lc]:g} + {k['plan_b'][lc]:g} x {f['minutes']:g} min" + (f" + {k['plan_media_b'] * min(1.0, (f['n_photos'] + f['n_clips']) / float(k['plan_media_items'])):.1f} x {f['minutes']:g} min for your own photos and clips" if f["n_photos"] + f["n_clips"] else "") + f" = {ph['plan']:.0f} s"),
            ("scenes", f"{k['beats_a']:g} + {k['beats_b']:g} x {n_scenes(f, k)} scenes" + (f" + cut {k['cut_s']:g}" if f["sources"] else "") + f" = {ph['scenes']:.0f} s"),
            ("render", f"{k['tl_s']:g} + {k['r0']:g} + {k['r_k']:g} x {waves} waves ({ch} chunks, {k['par']} at a time) x {k['chunk_s'][b]:g} s" + (f" + mark {mk:.0f}" if mk else "") + f" = {ph['render']:.0f} s"),
            ("finish", f"{k['f0']:g} + {k['f1']:g} x {f['minutes']:g} min x {px_of(f['resolution'])} = {ph['finish']:.0f} s")]


# ------------------------------------------------------------------------------------------------ an edit (R276)
EDIT_KNOBS: Dict[str, Any] = {
    # M: the wall time of the render step of an edit is that of its SLOWEST chunk (a few chunks run side by side, one wave up to `par`): QA Step Functions history of edit_video_workflow_v2, 17 runs
    # (10 previews: 38 to 49 s in the current build; finals 1080p: 127 and 136 s; the one 4K final: 317 s). Hand-fitted medians, NOT a regression: 1 run of 4K.
    "chunk_wall_s": {"draft": 45.0, "1": 130.0, "4": 315.0},
    "cached_render_s": 5.0,          # M: every chunk was stored already: the render step is the timeline and the cache lookups
    "finish_s": {"draft": 13.0, "1": 25.0, "4": 68.0},   # M: the finalize step of an edit (it also cuts the scene pictures and the preview gif): previews 7 to 15 s (median 13), finals 21 and 37 s (1080p), 68 s (4K)
    "wide": 1.25,                    # E: the shown figure is the median widened a quarter (people forgive "done early")
}


def edit_estimate(mode: Any, resolution: Any, minutes: Any, chunks_new: int, *, watermark: bool = True, k: Optional[Dict[str, Any]] = None) -> Dict[str, float]:
    """R276 (docs/EDIT_PUBLISH_PROGRESS_2026-11-30.md): the seconds an edit still needs once its timeline is known: {"render": the picture chunks, "finish": the watermark pass and the finalize step}, each
    widened by EDIT_KNOBS["wide"]. `chunks_new` = the render chunks NOT already stored (an edit renders only those; a stored one is a cache hit worth a fraction of a second). The watermark pass is the Create fit (`mark_s`:
    a final render only). A run that outlasts the figure says so (`late`, engine/edit_progress.py): nothing is shown past it."""
    k = {**(k or knobs())}
    e = EDIT_KNOBS
    draft = str(mode or "final") == "preview"
    px = "draft" if draft else str(px_of(resolution))
    f = facts(minutes, resolution, None, watermark=watermark and not draft)
    render = e["chunk_wall_s"][px] * math.ceil(max(1, int(chunks_new)) / k["par"]) if chunks_new else e["cached_render_s"]
    return {"render": round(render * e["wide"], 1), "finish": round((e["finish_s"][px] + mark_s(f, k)) * e["wide"], 1)}


# ------------------------------------------------------------------------------------------------ legacy API (R201): the whole run of a plain video
def estimate(minutes: Any, resolution: Any = "1080p", look: Any = None, watermark: bool = True) -> Tuple[int, int]:
    """(p50, p90) seconds of the whole run, from the moment it started, for a video without attachments. Same meaning as before R259; now the sum of the phases above."""
    r = predict(facts(minutes, resolution, look, watermark=watermark))
    return r["expected"], r["high"]


LONG_FROM_S = 600            # the median from which a video is "long"
MIN_LEFT_S = 60

NOTE = {
    "en": "This is a long video: about {lo} to {hi} minutes. You can leave: we will tell you when it is ready.",
    "es": "Este es un video largo: tardará entre {lo} y {hi} minutos. Puedes salir: te avisaremos cuando esté listo.",
    "ko": "긴 동영상이에요. 약 {lo}~{hi}분 걸려요. 나가셔도 괜찮아요. 준비되면 알려 드릴게요.",   # ko, ja (4 Dec 2026): machine-translated, not yet reviewed
    "ja": "長い動画です。約{lo}～{hi}分かかります。この画面を離れても大丈夫です。完成したらお知らせします。",
}


def minutes_range(p50: int, p90: int) -> Tuple[int, int]:
    """The range shown to a person, in whole minutes rounded to 5: the median to the nearest 5, the p90 up to the next 5 (never promise less than the p90)."""
    lo = max(5, int(p50 / 300.0 + 0.5) * 5)
    hi = max(lo + 5, int(-(-p90 // 60) + 4) // 5 * 5)
    return lo, hi


def note(p50: int, p90: int, locale: Optional[str] = None) -> str:
    lo, hi = minutes_range(p50, p90)
    return (NOTE.get(str(locale or "en")[:2]) or NOTE["en"]).format(lo=lo, hi=hi)


# ------------------------------------------------------------------------------------------------ reading a row
def _opts(item: Dict[str, Any]) -> Dict[str, Any]:
    try:
        o = json.loads(item.get("request_json") or "{}").get("options") or {}
        return o if isinstance(o, dict) else {}
    except (ValueError, AttributeError):
        return {}


def _started(item: Dict[str, Any]) -> Optional[float]:
    from datetime import datetime
    from common import grace
    g = grace.started_at(item)   # R264: a video with a grace window counts from the moment paid work could start (the window and a hold are not "making time")
    if g:
        return g
    raw = item.get("created_at")
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).timestamp() if raw else None
    except ValueError:
        return None


def _num(v: Any) -> Optional[float]:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def facts_of_item(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The drivers of a video row (what the request asked, what the plan made, how many chunks the timeline made); None when the row does not say how long the video is."""
    from common import making
    o = _opts(item)
    m = o.get("target_minutes")
    if not isinstance(m, (int, float)) or isinstance(m, bool):
        return None
    wm = o.get("watermark")
    media = o.get("media") if isinstance(o.get("media"), list) else []
    vas = o.get("video_assets") if isinstance(o.get("video_assets"), list) else []
    plan = making._load(item.get(making.ATTR_PLAN)) if item.get(making.ATTR_PLAN) else None   # noqa: SLF001 - the one reader of the manifest
    scenes = len(plan["scenes"]) if plan else (int(_num(item.get("n_beats")) or 0) or None)
    rn = _num(item.get(making.ATTR_RN))
    u = making._count(item.get("understand_phase"))   # noqa: SLF001
    longs = [KNOBS["assumed_source_min"]] * (u["of"] if u else 0)
    look = o.get("look") or ((item.get("look") or {}).get("chosen") if isinstance(item.get("look"), dict) else None)
    return facts(m, o.get("resolution") or item.get("resolution") or "1080p", look, watermark=(wm.get("mode") not in (None, "none")) if isinstance(wm, dict) else True,   # no word on it: the cautious reading (marked)
                 n_photos=max(0, len(media) - len(vas)), n_clips=len(vas), source_minutes=longs, scenes=scenes, chunks=int(rn) if rn else None)


def actual_json(item: Dict[str, Any], now: float) -> Optional[str]:
    """The compact JSON of the real phase durations of a video that is finishing now (making_progress.actual); None when the stamps do not allow it (a resumed run, an old row)."""
    from common import making
    t0, p0, p1, last, f0 = _started(item), _num(item.get(making.ATTR_P0)), _num(item.get(making.ATTR_P1)), _num(item.get(making.ATTR_LAST)), _num(item.get(making.ATTR_F0))
    f = facts_of_item(item)
    if None in (t0, p0, p1, last, f0) or f is None or not (t0 <= p0 <= p1 <= last <= f0 <= now + 5):
        return None
    if int(_num(item.get("resumes")) or 0) or int(_num(item.get("auto_recoveries")) or 0):
        return None   # a run that was resumed has phases that do not mean what they say
    row = {"v": 1, "u": round(p0 - t0), "p": round(p1 - p0), "s": round(last - p1), "r": round(f0 - last), "f": round(now - f0), "t": round(now - t0), "m": round(f["minutes"], 2),
           "px": px_of(f["resolution"]), "lc": look_class(f["look"]), "sc": n_scenes(f, KNOBS), "wm": 1 if f["watermark"] else 0}
    rn = _num(item.get(making.ATTR_RN))
    if rn:
        row["ch"] = int(rn)
    return json.dumps(row, separators=(",", ":"))


# ------------------------------------------------------------------------------------------------ the live time left
def round_left(left_s: float, k: Dict[str, Any]) -> Tuple[Optional[int], bool]:
    """(minutes to say or None, almost): up to `almost_s` it is 'Almost done'; then whole minutes rounded UP (never 0 while work remains), in 5-minute steps above 20."""
    if left_s <= k["almost_s"]:
        return None, True
    m = int(math.ceil(left_s / 60.0 - 1e-9))
    return (int(math.ceil(m / 5.0)) * 5 if m > 20 else m), False


def line_of(minutes: Optional[int], almost: bool, late: bool, stalled: bool, locale: str) -> str:
    if stalled or (late and almost):   # a run past its high bound never says "Almost done": its number is not one to lean on
        return i18n.t("eta.line.stalled", locale)
    if almost:
        return i18n.t("eta.line.almost", locale)
    return i18n.t("eta.line.late_min" if late else "eta.line.min", locale, n=minutes)


def phase_of(item: Dict[str, Any]) -> Tuple[str, Optional[int], Optional[int]]:
    """(phase, done, total) of a video being made, from what the row says. Sub-progress where it exists: scenes done of all, render chunks done of all, long videos watched of all."""
    from common import making
    status = str(item.get("status") or "").upper()
    plan = making._load(item.get(making.ATTR_PLAN)) if item.get(making.ATTR_PLAN) else None   # noqa: SLF001
    if plan and status == making.MAKING_STATUS:
        total = len(plan["scenes"])
        done = len(making._ids(item.get(making.ATTR_DONE)) & {str(s.get("id") or "") for s in plan["scenes"]})   # noqa: SLF001
        if item.get(making.ATTR_STEP) == making.STEP_FINISH or _num(item.get(making.ATTR_F0)):
            return "finish", None, None
        if done >= total:
            rn = int(_num(item.get(making.ATTR_RN)) or 0)
            return "render", (len(item.get(making.ATTR_RD) or ()) if rn else None), (rn or None)
        return "scenes", done, total
    u = making._count(item.get("understand_phase"))   # noqa: SLF001
    if u and status in ("", "STARTED_PROCESSING"):
        return "understand", u["n"], u["of"]
    if status == making.MAKING_STATUS:   # the plan is stored but this row has no manifest of the scenes (an older row): nothing says where it is, only the clock does
        return "clock", None, None
    if status == "PLOT_CREATION" or _num(item.get(making.ATTR_P0)):
        return "plan", None, None
    return "understand", None, None


def _remaining(phase: str, exp: float, in_phase: float, done: Optional[int], total: Optional[int], f: Dict[str, Any], k: Dict[str, Any], item: Dict[str, Any], now: float) -> Tuple[float, bool]:
    """(seconds the current phase still needs, whether real progress made it). Where nothing has finished yet the remainder is the expected time minus the time spent; once scenes or chunks
    are done it comes from them, 50/50 between the model (the share of the expected time still to go) and the pace so far, so one odd scene or chunk cannot swing it."""
    from common import making
    if phase == "scenes" and total and done:
        by_model = exp * (1.0 - done / total)
        return (0.5 * by_model + 0.5 * in_phase * (total - done) / done if done >= 3 and in_phase > 0 else by_model), True
    if phase == "render" and total:
        rd, mk = int(done or 0), mark_s(f, k)
        core = max(1.0, exp - k["tl_s"] - mk)
        w = k["r_k"] * k["chunk_s"][bucket_of(f["resolution"], f["look"])] * render_factor(f, k) * (k.get("cal") or {}).get(bucket_of(f["resolution"], f["look"]), {}).get("render", 1.0)
        if rd >= total:   # every chunk is stored: the watermark pass (if any), then the last step
            last = _num(item.get(making.ATTR_RT))
            return (max(5.0, mk - (now - last)) if (mk and last) else (mk if mk else 5.0)), True
        if rd >= 1:   # chunks run `par` at a time and finish in bursts: what is left is whole waves, less the time the current one has already run (halfway between "whole waves" and "the share of one")
            left_chunks = total - rd
            if total <= k["par"]:   # one wave: every chunk is already running and they finish spread over the chunk times (36 to 320 s on QA): half the model's own clock (the first chunks take a whole chunk
                frac = rd / total   # time to come in), half the progress made (the share still to come, mixed with the pace so far)
                by_model = core * (1.0 - frac)
                progress = by_model if rd < 2 or in_phase <= 0 else 0.5 * by_model + 0.5 * in_phase * (1.0 - frac) / frac
                clock = max(core - in_phase, 0.3 * w, (k["overrun_base_s"] + k["overrun_share"] * (in_phase - core)) if in_phase > core else 0.0)
                return max(0.3 * w, 0.5 * clock + 0.5 * progress) + mk, True
            last = _num(item.get(making.ATTR_RT)) or now
            waves = 0.5 * (math.ceil(left_chunks / k["par"]) + max(1.0, left_chunks / k["par"]))
            return max(0.3 * w, waves * w - min(max(0.0, now - last), w)) + mk, True   # chunks remain: never less than a third of a chunk time (the old floor let the estimate sit at 30 s with 70 s to go)
        # no chunk is stored yet (the first ones take a whole chunk time): the model's own clock, but chunks remain, so never less than a third of a chunk time; once the clock has run out,
        # a fresh remainder that grows with the overrun
        left = max(core - in_phase, 0.3 * w)
        if in_phase > core:
            left = max(left, k["overrun_base_s"] + k["overrun_share"] * (in_phase - core))
        return left + mk, False
    return max(0.0, exp - in_phase), False


def live(item: Dict[str, Any], now: Optional[float] = None, locale: Optional[str] = None, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`eta` for a video being made: {"left_s": {low, expected, high}, "phase", "phase_done"?, "phase_total"?, "updated_at", "late", "stalled", "minutes", "almost", "line"}; {} for anything else.

    left = (the current phase's remainder) + (every later phase at its expected time). The current phase's remainder: from real sub-progress when the row has it, else its expected time minus the time
    spent in it; when it already took longer than expected, `late_min_s` plus `overrun_share` of the overrun so far (a fresh estimate, never a stale small one). Never under `min_left_s` while work remains.
    `late`: the run is older than its high bound (or the phase is, where nothing measures its progress). `stalled`: nothing has moved for longer than the phase's p99."""
    from common import making
    if str(item.get("status") or "").upper() not in MAKING_STATUSES:
        return {}
    from common import grace
    if grace.waiting(item):   # R264: nothing has started: the card says "starts in 10 s" (`grace`), not a time left
        return {}
    k = knobs(cfg)
    f = facts_of_item(item)
    t0 = _started(item)
    if f is None or t0 is None:
        return {}
    now = time.time() if now is None else now
    loc = i18n.normalize(locale) or i18n.DEFAULT
    elapsed = max(0.0, now - t0)
    ph = phase_seconds(f, k)
    phase, done, total = phase_of(item)
    if phase == "clock":   # the phase the clock says: the last one whose expected start has passed
        phase = next((p for p in reversed(PHASES) if sum(ph[q] for q in PHASES[:PHASES.index(p)]) <= elapsed), "understand")
    i = PHASES.index(phase)
    stamp = {"understand": t0, "plan": _num(item.get(making.ATTR_P0)), "scenes": _num(item.get(making.ATTR_P1)), "render": _num(item.get(making.ATTR_LAST)), "finish": _num(item.get(making.ATTR_F0))}[phase]
    if phase in ("render", "finish") and _num(item.get(making.ATTR_LAST)) is None and not item.get(making.ATTR_PLAN):
        stamp = None
    in_phase = max(0.0, now - stamp) if stamp is not None and stamp <= now else max(0.0, elapsed - sum(ph[p] for p in PHASES[:i]))   # no stamp: the time left over after the earlier phases' expected time
    if phase == "render" and not total and item.get(making.ATTR_RD):   # chunks are stored but the total was not stamped: count against the model's chunk count (never fewer than one more)
        done = len(item.get(making.ATTR_RD) or ())
        total = max(done + 1, n_chunks(f, k))
    exp = ph[phase]
    rem, known = _remaining(phase, exp, in_phase, done, total, f, k, item, now)
    phase_hi = exp * k["bands"][phase][1] + k["phase_late_s"]
    if not known and in_phase > exp and (phase != "render" or not total):   # longer than expected and nothing measures it: a fresh estimate from what it has already taken
        rem = k["overrun_base_s"] + k["overrun_share"] * (in_phase - exp)   # a phase that has run past its expected time has about this much left (QA: 45 s median beyond the p50), then growing with the overrun
    rem = max(rem, 10.0 if phase == "finish" else min(k["late_min_s"], max(exp, 5.0)))   # work remains while a phase is active: never zero
    later = sum(ph[p] for p in PHASES[i + 1:])
    left = max(rem + later, k["min_left_s"])
    # the bands of what is left narrow as the work is done: the deviation shrinks with the square root of the share left, never below 40 %
    lo_t, ex_t, hi_t = total_bounds(ph, k)
    share = min(1.0, max(0.4, math.sqrt(left / max(ex_t, 1.0))))
    low = left * (1.0 - (1.0 - lo_t / max(ex_t, 1.0)) * share)
    high = left * (1.0 + (hi_t / max(ex_t, 1.0) - 1.0) * share)
    late = elapsed > hi_t + k["late_min_s"] or (not known and in_phase > phase_hi)
    if late:
        high = max(high, left * (1.0 + k["overrun_share"]))   # a run that is late has a wider band: it may well be late again
    # the number SHOWN is the p80 of what is left (between the expected and the high bound): slightly long is forgiven, "almost done" for three minutes is not
    rest = sum(v for q, v in ph.items() if q != "understand")
    r80 = k["total_p80"][_tier(rest)] * (k["media_extra"] if f["n_photos"] + f["n_clips"] >= k["media_from_items"] else 1.0)
    shown = left * (1.0 + (r80 - 1.0) * share)
    if not known and phase != "understand":   # nothing measures this phase's progress: what is left of it can be as long as its own spread says (a render that is slow is slow to the end)
        hi_ratio = k["bands"][phase][1]
        if phase == "render":   # the spread was measured on runs of one wave: with several waves the chunk times average out
            hi_ratio = 1.0 + (hi_ratio - 1.0) / math.sqrt(max(1, math.ceil(n_chunks(f, k) / k["par"])))
        shown = max(shown, max(0.0, exp * (1.0 + 0.7 * (hi_ratio - 1.0)) - in_phase) + later * r80)
        high = max(high, max(0.0, exp * hi_ratio - in_phase) + later * k["total_bands"][_tier(rest)][1])
    if late:
        shown = max(shown, high)
    high = max(high, shown)
    # a stalled run: the marker of progress has not moved for longer than the phase's p99
    marker = {"understand": t0, "plan": stamp, "scenes": _num(item.get(making.ATTR_LAST)) or stamp, "render": _num(item.get(making.ATTR_RT)) or stamp, "finish": stamp}[phase]
    gap = now - (marker if marker is not None else t0 + sum(ph[p] for p in PHASES[:i]))
    p99 = max(k["stall_min_s"], k["stall_factor"] * (k["r_k"] * max(k["chunk_s"].values()) if phase == "render" else phase_hi))
    stalled = gap > p99
    minutes, almost = round_left(shown, k)
    out: Dict[str, Any] = {"left_s": {"low": int(round(low)), "expected": int(round(left)), "high": int(round(max(high, left))), "shown": int(round(shown))}, "phase": phase, "late": bool(late), "stalled": bool(stalled),
                           "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "almost": bool(almost), "minutes": minutes, "line": line_of(minutes, almost, bool(late), bool(stalled), loc)}
    if total:
        out["phase_done"], out["phase_total"] = int(done or 0), int(total)
    return out


# ------------------------------------------------------------------------------------------------ the card fields (R201 names kept) + the new `eta`
def fields(item: Dict[str, Any], locale: Optional[str] = None, now: Optional[float] = None, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """What a video that is being made adds to its card. {} for a finished, failed or cancelled one, and for one whose request does not say how long it is.

    eta                  the live time left (see `live`): the apps' source of truth
    eta_seconds_p50/_p90 the whole run from its start (as before): the median and the high bound
    eta_seconds          the seconds the line is made from (`left_s.shown`, the p80 of what is left; 0 when the line says "Almost done"): what a released web build shows as "About N min"; null while `stalled` (then `eta_overrun` is true: say "taking longer than usual")
    eta_long / eta_note  a run whose median is 10 minutes or more: the sentence that says so and lets the person leave"""
    if str(item.get("status") or "") not in MAKING_STATUSES:
        return {}
    f = facts_of_item(item)
    if f is None:
        return {}
    k = knobs(cfg)
    r = predict(facts(f["minutes"], f["resolution"], f["look"], watermark=f["watermark"], n_photos=f["n_photos"], n_clips=f["n_clips"], source_minutes=f["sources"]), k)
    p50, p90 = r["expected"], r["high"]
    out: Dict[str, Any] = {"eta_seconds_p50": p50, "eta_seconds_p90": p90}
    lv = live(item, now, locale, cfg)
    if lv:
        out["eta"] = lv
        if lv["stalled"]:
            out.update({"eta_seconds": None, "eta_overrun": True})
        else:
            out["eta_seconds"] = 0 if lv["almost"] else lv["left_s"]["shown"]   # follows the live line (R259b: it used to freeze at 60 while the live number kept counting)
            if lv["late"]:
                out["eta_overrun"] = True
    if p50 >= LONG_FROM_S:
        out.update({"eta_long": True, "eta_note": note(p50, p90, locale)})
    return out
