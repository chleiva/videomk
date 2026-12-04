"""The quality gate of a person's FIRST video (R196 WP2, docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md section 3). Deterministic: no model call (the optional still-frame review stays OFF).

Two places, both inside steps that already exist (no new workflow resource):
  * pre_render  - the Plan step, right after the plan is written and BEFORE any speech or render money is spent: length budget, beat count, the hook, leaked or unfilled text, the
                  whiteboard score. A hard failure runs the planner ONE more time, in the same step (cost cap permitting); a second failure refuses the video.
  * post_render - the Finalize step, on the finished MP4 BEFORE it is uploaded and BEFORE the video turns COMPLETE (the person still sees "making"): duration, audio peak and silences,
                  black frames, motion in the first 3 s, captions, a scene replaced by a title card. A hard failure sends the workflow back to the Plan step once (a new plan, speech and
                  render); a second failure refuses the video.
Refusing = the workflow's MarkFailed, which gives the credit back (failure code `FirstVideoGateFailed`, the apps say "We could not make this one good enough. Your free video is back").
Every run leaves `first_video_gate` on the video row (compact JSON, check names and results, about 300 bytes) for the admin console.

Cost: the second attempt is only made while both attempts fit USD 0.45 (c_script + c_speech + c_render; FIRST_VIDEO_COST_CAP_USD). Thresholds are in THRESHOLDS and are what the live
vetting run (WP3) tunes. FIRST_VIDEO_GATE_MODE=observe records everything and never regenerates or refuses (a safety valve while thresholds are unvetted).
"""
import json
import logging
import os
import re
import subprocess
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

FAILURE_CODE = "FirstVideoGateFailed"
MAX_ATTEMPTS = 2   # the plan, and ONE regeneration

THRESHOLDS: Dict[str, float] = {
    "words_lo": 0.88, "words_hi": 1.08,          # estimated length of the script against the length asked: soft inside 0.85-1.15, hard outside it
    "words_hard_lo": 0.72, "words_hard_hi": 1.30,   # R307 (1 Dec 2026): was 0.85-1.15. A new person's first video was REFUSED at 0.82 ("estimated 0.82 of the length asked", twice) and the free video came back: a script 18 percent short is not a quality failure, a refusal is. Outside 0.88-1.08 is still noted
    "beats_min": 2, "beats_max": 5,              # design: 2-4 beats at 30 s; one more allowed
    "hook_words": 14,                            # the first sentence of beat 1 is the hook (about 12 words, spoken in 3 s), and beat 1 is never a title card
    "max_seconds": 60.0,                         # a finished video is NEVER over a minute (owner, 29 Nov 2026)
    "dur_lo": 0.72, "dur_hi": 1.40,              # finished length against the asked length (the closing card adds about 2.4 s; widened by R307 together with the script window above, or a short script would pass the plan check and fail here)
    "peak_db": 0.0,                              # a max volume at or above this is clipping (hard); between the note level and this it is only noted
    "peak_note_db": -0.5,                        # the mix is limited to about -1 dBFS (measured -0.9 to -1.0 on three QA videos), so -1.0 would flag every video
    "silence_s": 1.5, "silence_db": -45.0, "closing_card_s": 2.6,   # a silent stretch this long inside the video (not the closing card) is a dropout
    "tail_s": 0.55, "outro_s": 1.4, "tail_slack_s": 0.3,           # the way a video ENDS is quiet by design: breathing room after the last word + the outro hold, then the closing card (see _structural_tail)
    "tail_max_s": 5.15,       # R494: the longest quiet the timeline itself designs after the last word, before its outro: TAIL 0.55 + MAX_SPOKEN_STRETCH 1.6 + MAX_END_FREEZE 2.5 + 0.5 slack (engine/timeline.py; a test keeps them in step)
    "quiet_tol_s": 0.4,       # R494: word times against the measured silence (alignment precision, the voice fading out)
    "black_s": 0.5, "black_head_s": 0.3,         # a black picture this long after the first 0.3 s
    "motion_window_s": 3.0, "motion_changed": 0.005,   # in the first 3 s at least this share of pixels (160x90) changes by more than 16 levels
    "narration_start_s": 1.2,                    # the first spoken word starts by then (soft)
}

LEAK = re.compile(r"(?i:\bundefined\b|lorem ipsum)|\b(?:TODO|TBD|NaN)\b|\{[A-Za-z_ ]{0,24}\}|\[(?:\.\.\.|…|[A-Z_ ]{3,})\]")   # unfilled placeholders (case matters for the bracketed ones)
_SKIP_KEYS = frozenset({"id", "tool", "ink", "zone", "size", "draw", "say", "near", "side", "connect", "from", "to", "color", "mark", "on", "type", "board", "asset", "photo", "ken_burns", "style"})


class FirstVideoGateFailed(RuntimeError):
    """The video cannot be made good enough: the workflow's MarkFailed refunds the credit. `v3_spend` lets the plan step still book what the attempts cost."""

    def __init__(self, message: str, record: Optional[Dict[str, Any]] = None, v3_spend: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.record, self.v3_spend = record or {}, v3_spend


GateFailed = FirstVideoGateFailed   # the Step Functions error name is the CLASS name, which MarkFailed stores as the failure code: it must read `FirstVideoGateFailed` (QA run 29 Nov stored `GateFailed`, so the apps' message never fired)


def applies(event: Any) -> bool:
    """Is this video gated? A first video or the one-tap second one, where the stack switched the policy on."""
    return os.environ.get("FIRST_VIDEO_POLICY", "0") == "1" and isinstance(event, dict) and bool(event.get("first_video") is True or event.get("fv_followup"))


def applies_item(item: Any) -> bool:
    """The same question for the Finalize step, which reads the video's row: `first_video` (set by the launcher) or `fv_second` (the one-tap second video)."""
    return os.environ.get("FIRST_VIDEO_POLICY", "0") == "1" and isinstance(item, dict) and bool(item.get("first_video") is True or item.get("fv_second") is True)


def mode() -> str:
    return "observe" if os.environ.get("FIRST_VIDEO_GATE_MODE", "enforce").strip().lower() == "observe" else "enforce"


def cost_cap() -> float:
    try:
        return float(os.environ.get("FIRST_VIDEO_COST_CAP_USD", "0.45"))
    except ValueError:
        return 0.45


def _check(name: str, ok: bool, detail: Any = "", hard: bool = True) -> Dict[str, Any]:
    return {"name": name, "ok": bool(ok), "hard": bool(hard), "detail": str(detail)[:160]}


def failed(checks: List[Dict[str, Any]], hard_only: bool = True) -> List[str]:
    return [c["name"] for c in checks if not c["ok"] and (c["hard"] or not hard_only)]


# ----------------------------------------------------------------------------- cost
def item_cost(item: Dict[str, Any]) -> float:
    """What the attempts cost so far, from the row: script + speech + render (the three parts the cap counts)."""
    return sum(float(item.get(k) or 0) for k in ("c_script", "c_speech", "c_render"))


RENDER_ESTIMATE_USD = 0.10   # speech + render of one 30 s video, measured 0.08-0.12 (design section 3.4)


def may_regen_pre(cost_so_far: float, cap: Optional[float] = None) -> bool:
    """Before render: the plan so far cost `cost_so_far`; a second plan of the same size plus the speech and render still fit under the cap."""
    return 2 * cost_so_far + RENDER_ESTIMATE_USD <= (cost_cap() if cap is None else cap)


def may_regen_post(cost_so_far: float, cap: Optional[float] = None) -> bool:
    """After render: a whole second attempt of the same size still fits under the cap."""
    return 2 * cost_so_far <= (cost_cap() if cap is None else cap)


# ----------------------------------------------------------------------------- pre-render checks (the plan)
PACING_KINDS = frozenset({"rest", "busy", "late"})   # whiteboard complaints that are about pace, not about a broken board (vetting 29 Nov: a 2.8 s pen rest failed an otherwise clean board)


def board_scores(plan: Dict[str, Any], aspect: str) -> List[Dict[str, Any]]:
    """The whiteboard score of every board, computed locally (no model): engine/whiteboard/score.score_plan."""
    from .whiteboard import score
    return score.score_plan(plan, aspect)


def _strings(value: Any, key: str = "") -> List[str]:
    if isinstance(value, str):
        return [] if key in _SKIP_KEYS else [value]
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in _strings(v, str(k))]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v, key)]
    return []


def pre_checks(plan: Dict[str, Any], *, target_seconds: float, aspect: str = "16:9", score_fn: Optional[Callable[..., Any]] = None) -> List[Dict[str, Any]]:
    """The plan against the first-video rules. Pure: reads the plan only (the whiteboard score is computed here, no model, unless the plan carries it)."""
    from . import length, quality
    T = THRESHOLDS
    beats = [b for b in (plan.get("beats") or []) if isinstance(b, dict)]
    out: List[Dict[str, Any]] = []
    out.append(_check("beats", T["beats_min"] <= len(beats) <= T["beats_max"], f"{len(beats)} beats"))
    try:
        ratio = length.estimate_total(plan) / max(1.0, float(target_seconds))
    except Exception as e:   # noqa: BLE001 - a plan the estimate cannot read is not a plan we can promise a length for
        ratio, _ = 0.0, logger.warning("FIRST_GATE_ESTIMATE_FAILED %s", type(e).__name__)
    out.append(_check("length_budget", T["words_hard_lo"] <= ratio <= T["words_hard_hi"], f"estimated {ratio:.2f} of the length asked"))
    if not T["words_lo"] <= ratio <= T["words_hi"]:   # outside the comfortable window: noted (soft); outside the hard window above it is refused
        out.append(_check("length_window", False, f"{ratio:.2f} outside {T['words_lo']}-{T['words_hi']}", hard=False))
    first = beats[0] if beats else {}
    opening = (length.sentences(str(first.get("narration") or "")) or [""])[0]   # the hook is the FIRST SENTENCE of beat 1 (spoken in about 3 s), not the whole beat
    hook_words = len(opening.split())
    ftype = (first.get("scene") or {}).get("type")
    out.append(_check("hook", bool(hook_words) and hook_words <= T["hook_words"] and ftype != "title", f"opening sentence: {hook_words} words, scene {ftype}"))
    texts = [str(b.get("narration") or "") for b in beats] + [s for b in beats for s in _strings((b.get("scene") or {}).get("props"))]
    leaked = [t[:40] for t in texts if LEAK.search(t) or quality.LEAK.search(t)]
    out.append(_check("no_leaks", not leaked, leaked[0] if leaked else ""))
    if any((b.get("scene") or {}).get("type") == "whiteboard" for b in beats):
        try:
            boards = (score_fn or board_scores)(plan, aspect)
        except Exception as e:   # noqa: BLE001
            boards = [{"ok": False, "kinds": ["layout"], "overlaps": [], "off_board": [], "collisions": [], "complaints": [type(e).__name__]}]
            logger.warning("FIRST_GATE_SCORE_FAILED %s", type(e).__name__)
        bad: Dict[str, int] = {}
        for k in ("overlaps", "off_board", "collisions"):   # geometry is counted on EVERY board, passing or failing (whiteboard/score.summary)
            n = sum(len(b.get(k) or []) for b in boards)
            if n:
                bad[k] = n
        hard_boards = sum(1 for b in boards if not b.get("ok") and set(b.get("kinds") or ["layout"]) - PACING_KINDS)
        if hard_boards:
            bad["failed"] = hard_boards
        kinds = sorted({k for b in boards if not b.get("ok") for k in (b.get("kinds") or [])})
        out.append(_check("whiteboard_score", not bad, (str(bad) + (f" kinds={kinds}" if kinds else "")) if bad else "0 failed boards"))
        slow = [b for b in boards if not b.get("ok") and not (set(b.get("kinds") or ["layout"]) - PACING_KINDS)]
        if slow:   # a board that only fails on pacing (the pen rests a moment, is busy part of the time, finishes an item late) is a slower board, not a broken one: noted
            out.append(_check("whiteboard_pacing", False, "; ".join(str(c)[:70] for b in slow for c in (b.get("complaints") or [])[:1]), hard=False))
    return out


# ----------------------------------------------------------------------------- post-render checks (the finished MP4)
def _ffmpeg(args: List[str], timeout: int = 90, binary: bool = False) -> Any:
    from . import media
    proc = subprocess.run([media.ffmpeg_bin(), "-hide_banner", "-nostats", *args], capture_output=True, timeout=timeout)
    return proc.stdout if binary else proc.stderr.decode("utf-8", "replace")


def audio_stats(path: str, duration: float) -> Optional[Dict[str, Any]]:
    """{max_db, silences: [(start, end)]} from ffmpeg's volumedetect and silencedetect, or None when the file has no audio."""
    T = THRESHOLDS
    err = _ffmpeg(["-i", path, "-vn", "-af", f"volumedetect,silencedetect=noise={T['silence_db']:g}dB:d={T['silence_s']:g}", "-f", "null", "-"])
    m = re.search(r"max_volume:\s*(-?[\d.]+|-inf) dB", err)
    if not m:
        return None
    starts = [float(x) for x in re.findall(r"silence_start:\s*(-?[\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*(-?[\d.]+)", err)]
    sil = [(st, ends[i] if i < len(ends) else duration) for i, st in enumerate(starts)]
    return {"max_db": float("-inf") if m.group(1) == "-inf" else float(m.group(1)), "silences": sil}


def black_intervals(path: str) -> List[Tuple[float, float]]:
    T = THRESHOLDS
    err = _ffmpeg(["-i", path, "-an", "-vf", f"blackdetect=d={T['black_s']:g}:pix_th=0.06:pic_th=0.98", "-f", "null", "-"])
    return [(float(a), float(b)) for a, b in re.findall(r"black_start:\s*([\d.]+)\s+black_end:\s*([\d.]+)", err)]


def motion_share(path: str) -> float:
    """The largest share of pixels (160x90, grey) that differs by more than 16 levels from the first frame, over the first seconds (5 frames a second)."""
    import numpy as np
    T = THRESHOLDS
    raw = _ffmpeg(["-i", path, "-t", f"{T['motion_window_s']:g}", "-an", "-vf", "fps=5,scale=160:90,format=gray", "-f", "rawvideo", "-"], binary=True)
    n = len(raw) // (160 * 90)
    if n < 2:
        return 0.0
    frames = np.frombuffer(raw[: n * 160 * 90], dtype=np.uint8).reshape(n, 160 * 90).astype(np.int16)
    return float(max((np.abs(frames[i] - frames[0]) > 16).mean() for i in range(1, n)))


def _structural_tail(a: float, b: float, duration: float, tl: Optional[Dict[str, Any]]) -> bool:
    """The fallback when the timeline carries no word times: True for a silence that reaches the end of the file and starts no earlier than a fixed estimate of the quiet ending (breathing
    room + outro hold + closing card). Production had an empty music library on 1 Dec 2026 (R360): that tail is silent in EVERY music-less video. The estimate misses a script the timeline
    pads at the end to reach the length asked (R494); `_spoken` below measures the real tail from the timeline instead."""
    T = THRESHOLDS
    outro = float((tl or {}).get("outro_s") or T["outro_s"])
    return b >= duration - 0.25 and a >= duration - (T["closing_card_s"] + outro + T["tail_s"] + T["tail_slack_s"])


def _spoken(tl: Optional[Dict[str, Any]]) -> List[Tuple[float, float]]:
    """Every spoken word of the timeline as (start, end) in video seconds, in order. [] when the timeline has no word times (the caller then falls back to `_structural_tail`)."""
    out: List[Tuple[float, float]] = []
    for sc in (tl or {}).get("scenes") or []:
        if sc.get("silent"):
            continue
        t0 = float(sc.get("start") or 0.0)
        for w in sc.get("words") or []:
            try:
                out.append((t0 + float(w[1]), t0 + float(w[2])))
            except (TypeError, ValueError, IndexError):
                continue
    return sorted(out)


def _designed_quiet(a: float, b: float, duration: float, tl: Dict[str, Any], words: List[Tuple[float, float]]) -> bool:
    """R494: True when the silence (a, b) of the finished file is a quiet stretch the TIMELINE made on purpose, measured from its own word times (not a fixed offset from the end):
      * the ending: from the last spoken word to the end of the file (breathing room, the hold that pads a short script to the length asked, the outro, the closing card). Allowed only
        when the timeline's own tail after the last word is no longer than the most it can design (`tail_max_s` + its outro): a script that stops talking at 18 s of a 30 s video is a
        defect, with or without music;
      * with NO music bed only (Music: Off, "no music" in words, an empty library): the stretch before the first word (the intro) and every gap between two words (the pause between
        scenes, a held scene, a silent pause beat). With a bed those are never silent, so a silence there is the bed dropping out and still fails.
    A silence that covers a spoken word is always a dropout (a silent mix, a voice that dies in the middle or before the end). `quiet_tol_s` absorbs the word-time precision and the
    fade of the voice into silence."""
    T = THRESHOLDS
    tol = T["quiet_tol_s"]
    tl_end = float(tl.get("duration") or 0.0) or duration
    first, last = words[0][0], words[-1][1]
    if b >= duration - 0.25 and a >= last - tol:
        outro = float(tl.get("outro_s") or T["outro_s"])
        return tl_end - last <= T["tail_max_s"] + outro
    if tl.get("music"):
        return False
    if a >= -tol and b <= first + tol:
        return True
    return any(a >= e - tol and b <= s + tol for (_, e), (s, _) in zip(words, words[1:]))


def post_checks(mp4: str, *, duration: float, target_seconds: float, tl: Optional[Dict[str, Any]] = None, plan: Optional[Dict[str, Any]] = None,
                audio: Optional[Callable[..., Any]] = None, black: Optional[Callable[..., Any]] = None, motion: Optional[Callable[..., Any]] = None) -> List[Dict[str, Any]]:
    """The finished video against the first-video rules. ffmpeg only (a few seconds, no model). The probes can be replaced (tests)."""
    T = THRESHOLDS
    out: List[Dict[str, Any]] = []
    if tl and tl.get("kind") == "recording":
        # R314: a recording-led video is the person's own recording, as long as it is: its pauses, its still picture and its length are theirs, not defects of the engine. What is still
        # checked is what the engine made: the length of the file against the timeline (the closing card adds its seconds) and a sound track that does not clip.
        want = float(tl.get("duration") or 0.0)
        out.append(_check("duration", want > 0 and -0.5 <= duration - want <= T["closing_card_s"] + 0.5, f"{duration:.1f} s for a recording of {want:.1f} s"))
        st = (audio or audio_stats)(mp4, duration)
        if st is None:
            out.append(_check("audio_present", False, "no audio stream"))
        else:
            out.append(_check("audio_peak", st["max_db"] < T["peak_db"], f"peak {st['max_db']:.1f} dB"))
        return out
    ok_len = 0 < duration <= T["max_seconds"] and T["dur_lo"] <= duration / max(1.0, float(target_seconds)) <= T["dur_hi"]
    out.append(_check("duration", ok_len, f"{duration:.1f} s for {target_seconds:.0f} s asked"))
    st = (audio or audio_stats)(mp4, duration)
    if st is None:
        out.append(_check("audio_present", False, "no audio stream"))
    else:
        loud = st["max_db"] >= T["peak_db"]
        out.append(_check("audio_peak", not loud, f"peak {st['max_db']:.1f} dB"))
        if not loud and st["max_db"] > T["peak_note_db"]:
            out.append(_check("audio_headroom", False, f"peak {st['max_db']:.1f} dB", hard=False))
        words = _spoken(tl)
        extra = duration - float((tl or {}).get("duration") or 0.0)
        card = extra if words and 0.0 <= extra <= T["closing_card_s"] + 0.5 else T["closing_card_s"]   # the closing card: what the file has beyond its own timeline
        quiet = (lambda a, b: _designed_quiet(a, b, duration, tl or {}, words)) if words else (lambda a, b: _structural_tail(a, b, duration, tl))
        if (tl or {}).get("narration") == "none" and not (tl or {}).get("music"):   # slice 8 (docs/NARRATION_PACE.md): no narration AND no music was asked: the quiet IS the video (the captions carry it)
            quiet = lambda a, b: True   # noqa: E731
        gaps = [(a, b) for a, b in st["silences"] if a < duration - card - 0.05 and not quiet(a, b)]
        out.append(_check("audio_silence", not gaps, f"{len(gaps)} gap(s), first at {gaps[0][0]:.1f} s" if gaps else "none"))
    dark = [(a, b) for a, b in (black or black_intervals)(mp4) if not (a < T["black_head_s"] and b - a < 1.0) and a < duration - 1.5]   # a fade in from black (under a second) or out to black (the last 1.5 s) is not a defect
    out.append(_check("black_frames", not dark, f"black {dark[0][0]:.1f}-{dark[0][1]:.1f} s" if dark else "none"))
    share = (motion or motion_share)(mp4)
    out.append(_check("motion_first_3s", share >= T["motion_changed"], f"{share * 100:.2f} percent of pixels changed"))
    if tl:
        scenes = [s for s in (tl.get("scenes") or []) if not s.get("silent")]
        if tl.get("captions", True) and scenes:
            bare = [s.get("id") for s in scenes if not s.get("words")]
            out.append(_check("captions", not bare, f"{len(bare)} spoken scene(s) without words" if bare else f"{len(scenes)} scenes"))
        lead = next(((float(s["start"]) + float(s["words"][0][1])) for s in scenes if s.get("words")), None)
        if lead is not None and tl.get("narration") != "none":   # (slice 8: a video with no narration has no first spoken word)
            out.append(_check("narration_start", lead <= T["narration_start_s"], f"first word at {lead:.1f} s", hard=False))
        if plan:
            want = {str(b.get("id") or f"s{i + 1}"): (b.get("scene") or {}).get("type") for i, b in enumerate(plan.get("beats") or [])}
            cards = [s.get("id") for s in (tl.get("scenes") or []) if s.get("type") == "title" and want.get(str(s.get("id"))) in ("image", "clip", "gallery", "annotated_image")
                     and not (s.get("props") or {}).get("backdrop")]   # R424: a title over a real backdrop (the repair of a lost picture) is a designed scene, not the bare card this check is about
            out.append(_check("no_fallback_card", not cards, f"{len(cards)} scene(s) became a title card" if cards else "none"))
    return out


# ----------------------------------------------------------------------------- the record on the video row
def record(*, stage: str, attempt: int, checks: List[Dict[str, Any]], cost: float, action: str, prev: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Small and readable: which checks failed (hard) or were noted (soft), how many attempts, what it cost, what the gate did (pass | regen | refund | observed)."""
    rec: Dict[str, Any] = {"stage": stage, "attempt": attempt, "action": action, "cost": round(float(cost), 4), "mode": mode(), "ok": len(checks) - len(failed(checks, hard_only=False)),
                           "n": len(checks), "fail": failed(checks), "note": [c["name"] for c in checks if not c["ok"] and not c["hard"]]}
    if rec["fail"]:
        rec["why"] = {c["name"]: c["detail"] for c in checks if not c["ok"] and c["hard"]}
    if prev:
        rec["prev"] = {k: prev[k] for k in ("stage", "attempt", "action", "fail", "why") if k in prev}
        if isinstance(prev.get("prev"), dict) and prev["prev"].get("fail"):   # the plan step regenerated before the render: what the FIRST plan failed on is kept (vetting: "how often, and on what")
            rec["first"] = prev["prev"]
    return rec


def dumps(rec: Dict[str, Any]) -> str:
    return json.dumps(rec, separators=(",", ":"), sort_keys=True)[:1800]


def loads(raw: Any) -> Optional[Dict[str, Any]]:
    try:
        v = json.loads(raw) if isinstance(raw, str) else None
        return v if isinstance(v, dict) else None
    except ValueError:
        return None


# ----------------------------------------------------------------------------- the two decisions
def merge_spend(a: Optional[Dict[str, Any]], b: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """What two planner runs cost together (the `spend` of a v3 director result: {"parts": {part: usd}, "tokens": {...}})."""
    out: Dict[str, Any] = {"parts": {}, "tokens": {}}
    for x in (a or {}, b or {}):
        for k, v in (x.get("parts") or {}).items():
            out["parts"][k] = out["parts"].get(k, 0.0) + float(v)
        for k, v in (x.get("tokens") or {}).items():
            out["tokens"][k] = out["tokens"].get(k, 0) + int(v)
    return out


def pre_render(result: Dict[str, Any], rerun: Callable[[], Dict[str, Any]], *, attempt: int, target_seconds: float, aspect: str, cost_fn: Callable[[Dict[str, Any]], float],
               prev: Optional[Dict[str, Any]] = None) -> Tuple[Dict[str, Any], Dict[str, Any], int]:
    """Called by the Plan step with the planner's answer. -> (the result to use, the gate record, the attempt number now). A plan that passes is returned as it is. A hard failure on
    the first attempt runs `rerun()` once (if the cost cap allows) and checks again, merging what both runs spent; a hard failure on the last attempt raises GateFailed. `observe`
    mode never reruns and never raises."""
    plan = result["plan"]
    checks = pre_checks(plan, target_seconds=target_seconds, aspect=aspect)
    bad = failed(checks)
    cost = cost_fn(result)
    if not bad or mode() == "observe":
        return result, record(stage="plan", attempt=attempt, checks=checks, cost=cost, action="pass" if not bad else "observed", prev=prev), attempt
    if attempt < MAX_ATTEMPTS and may_regen_pre(cost):
        logger.warning("FIRST_GATE_REGEN stage=plan failed=%s why=%s cost=%.3f", bad, {c["name"]: c["detail"] for c in checks if c["name"] in bad}, cost)
        first_rec = record(stage="plan", attempt=attempt, checks=checks, cost=cost, action="regen", prev=prev)
        again = rerun()
        again["spend"] = merge_spend(result.get("spend"), again.get("spend"))
        if not again.get("legit") or not again.get("plan"):
            raise GateFailed("the second plan was refused", record(stage="plan", attempt=attempt + 1, checks=[], cost=cost_fn(again), action="refund", prev=first_rec), again["spend"])
        checks2 = pre_checks(again["plan"], target_seconds=target_seconds, aspect=aspect)
        cost2 = cost_fn(again)
        if failed(checks2):
            raise GateFailed("the plan failed the first-video checks twice: " + ", ".join(failed(checks2)), record(stage="plan", attempt=attempt + 1, checks=checks2, cost=cost2, action="refund", prev=first_rec), again["spend"])
        return again, record(stage="plan", attempt=attempt + 1, checks=checks2, cost=cost2, action="pass", prev=first_rec), attempt + 1
    raise GateFailed("the plan failed the first-video checks: " + ", ".join(bad) + ("" if attempt >= MAX_ATTEMPTS else " (cost cap)"),
                     record(stage="plan", attempt=attempt, checks=checks, cost=cost, action="refund", prev=prev), result.get("spend"))


def post_render(checks: List[Dict[str, Any]], *, attempt: int, item: Dict[str, Any], can_replan: bool) -> Tuple[str, Dict[str, Any]]:
    """Called by the Finalize step with the finished video's checks. -> ("pass" | "regen" | "refund", the gate record). `regen`: attempts and money are left and the stored request can
    be planned again; `refund`: it cannot. `observe` mode always passes."""
    cost = item_cost(item)
    prev = loads(item.get("first_video_gate"))
    bad = failed(checks)
    if not bad:
        return "pass", record(stage="video", attempt=attempt, checks=checks, cost=cost, action="pass", prev=prev)
    if mode() == "observe":
        return "pass", record(stage="video", attempt=attempt, checks=checks, cost=cost, action="observed", prev=prev)
    if attempt < MAX_ATTEMPTS and can_replan and may_regen_post(cost):
        return "regen", record(stage="video", attempt=attempt, checks=checks, cost=cost, action="regen", prev=prev)
    return "refund", record(stage="video", attempt=attempt, checks=checks, cost=cost, action="refund", prev=prev)
