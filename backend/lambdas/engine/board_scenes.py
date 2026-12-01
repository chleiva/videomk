"""R317 (docs/BOARD_SCENES_ANY_VIDEO_R317.md): hand-drawn BOARD scenes inside a general video.

The whiteboard look is a whole-video look (engine/whiteboard_policy.py: every beat is a board, the theme is paper). This module is the other way a board reaches a video: as ONE of the scene
types a general (real-look) video may use. The planner reads one more line in its scene menu (engine/v3/prompts/menu.py) and may choose `whiteboard` for a beat; nothing else is added to its
prompt. Everything that keeps such a video sound is here, in code, with no model:

    offered()         may THIS video's menu have the board entry (the knob, the WHITEBOARD switch, a real-look video of a minute or more, no own media, no deck, no cast of speakers)
    cap(), excess()   the limits: how many beats may be boards, how long a run is, how far apart two boards are, never beat 1, never a pause
    sheet_problems()  the same limits as repair requests for the beat sheet (the writer chooses another type for the beat: the pattern every other budget already uses)
    demote()          what the writer left over the limits, and every beat whose board could not be made, becomes a normal scene type BEFORE its props are written
    finish()          the director's last step for these scenes: the limits once more on the finished plan, the boards laid out and tied to the words (the whiteboard look's own
                      compose, retie, keep_busy), the same score and repairs, and a board that still has a hard defect becomes a normal scene. It never raises: a board is never
                      the reason a video fails.

The board keeps its paper as the background of its own scenes (the element paints the whole frame); the video's theme, captions, music and closing card stay the video's own.
"""
import logging
from typing import Any, Callable, Dict, List, Optional, Sequence

from common import ai_knobs

from . import whiteboard_policy as wp

KNOB = "board_scenes_in_any_video"
TYPE = "whiteboard"
MIN_MINUTES = 1.0           # under a minute the menu is the short-form one (no diagrams, timelines or charts either): a board needs about 15 seconds to be worth its paper
MIN_VIDEO_BEATS = 6         # a video (or a section) with fewer beats has no board
MAX_SHARE = 0.25            # of the beats: the menu's own "about one beat in four" for anything that is not a plain picture
PER_MINUTE = 2.0            # board beats per minute of video (one board of two beats a minute) ...
MAX_BEATS = 12              # ... and never more than this in one video: the cost bound (the board step's output grows with the beats it draws)
MAX_RUN = wp.BOARD_MAX_BEATS   # a board is 1 to 3 beats in a row, as in the whiteboard look (whiteboard_policy.compose)
MIN_GAP = 2                 # other scenes between two boards: a board is an insert, not a look
FALLBACK_TYPES = ("diagram", "bullets")   # what a beat becomes when it may not be, or could not be made, a board: the plain types for the same content (things joined by arrows, short points)
REVIEW_ROUNDS = 1           # rewrites of failing boards by the model (the whiteboard look allows 2): the cost bound of the score loop
HARD_DEFECTS = ("overlaps", "off_board", "collisions")   # a board that still has one of these after every repair is not shown: its beats become normal scenes

REASONS = {
    "opening": "beat 1 is never a board: choose a picture of the subject (or a number) for it",
    "pause": "a pause holds a picture, never a board: choose another type for this beat",
    "run": f"a board is at most {MAX_RUN} beats in a row: choose another type for this beat",
    "gap": f"two boards need at least {MIN_GAP} other scenes between them: choose another type for this beat",
    "share": "too many board beats (at most about one beat in four, a board or two a minute): choose another type for this beat",
}


def knob_on() -> bool:
    return ai_knobs.on(KNOB)


def offered(*, look: str, minutes: float, own: bool = False, deck: bool = False, speakers: bool = False, on: Optional[bool] = None) -> bool:
    """May the scene menu of this video have the board entry? `on` overrides the knob (tests)."""
    if not (knob_on() if on is None else on) or not wp.enabled():
        return False
    return look == "real" and float(minutes) >= MIN_MINUTES - 1e-9 and not own and not deck and not speakers


def cap(n_beats: int, minutes: float) -> int:
    """How many beats of a video (or of one section) of `n_beats` beats and `minutes` minutes may be boards."""
    if n_beats < MIN_VIDEO_BEATS:
        return 0
    return max(0, min(MAX_BEATS, int(MAX_SHARE * n_beats + 1e-9), max(MAX_RUN - 1, int(round(PER_MINUTE * float(minutes))))))


def excess(types: Sequence[str], *, minutes: float, pauses: Sequence[bool] = (), first: bool = True) -> Dict[int, str]:
    """The board beats over the limits: {beat index (0-based): reason key of REASONS}. Deterministic, in beat order: the earlier boards stay. `types` are the scene types of the beats in order,
    `pauses` which beats are silent, `first` whether index 0 is the video's first beat (False for a later section of a long video)."""
    out: Dict[int, str] = {}
    limit = cap(len(types), minutes)
    kept = 0
    run = 0                 # board beats kept in a row, ending at the beat before this one
    last: Optional[int] = None   # the last beat kept as a board
    for i, t in enumerate(types):
        if t != TYPE:
            run = 0
            continue
        why = ""
        if i == 0 and first:
            why = "opening"
        elif i < len(pauses) and pauses[i]:
            why = "pause"
        elif run >= MAX_RUN:
            why = "run"
        elif run == 0 and last is not None and i - last - 1 < MIN_GAP:
            why = "gap"
        elif kept >= limit:
            why = "share"
        if why:
            out[i] = why
            run = 0
            continue
        kept += 1
        run += 1
        last = i
    return out


def sheet_problems(beats: Sequence[Dict[str, Any]], minutes: float, first: bool = True) -> List[Dict[str, Any]]:
    """The limits as problems of a beat sheet ({beat (1-based), field, error}): the writer is asked to choose another type for exactly these beats."""
    over = excess([str(b.get("scene_type") or "") for b in beats], minutes=minutes, pauses=[bool(b.get("pause")) for b in beats], first=first)
    return [{"beat": i + 1, "field": "scene_type", "error": REASONS[why], "hard": False} for i, why in sorted(over.items())]


def fallback_type(k: int, allowed: Sequence[str]) -> str:
    """The normal scene type of the k-th beat in a row that stops being a board (they alternate, so three in a row are never three of the same)."""
    usable = [t for t in FALLBACK_TYPES if t in allowed] or [t for t in ("bullets", "title") if t in allowed] or [t for t in allowed if t != TYPE] or ["title"]
    return usable[k % len(usable)]


def demote(sheet: Dict[str, Any], idxs: Sequence[int], allowed: Sequence[str]) -> List[int]:
    """The beats `idxs` (0-based) of a beat sheet stop being boards: each gets a normal scene type whose props the props stage then writes. -> the beats changed."""
    beats = sheet.get("beats") or []
    changed: List[int] = []
    k, prev = 0, None
    for i in sorted(set(idxs)):
        if not 0 <= i < len(beats) or beats[i].get("scene_type") != TYPE:
            continue
        k = k + 1 if prev is not None and i == prev + 1 else 0
        beats[i]["scene_type"] = "image" if beats[i].get("pause") and "image" in allowed else fallback_type(k, allowed)
        changed.append(i)
        prev = i
    return changed


def settle_sheet(sheet: Dict[str, Any], minutes: float, allowed: Sequence[str], first: bool = True) -> List[int]:
    """After the beat sheet's repair rounds: what is still over the limits is demoted by code. -> the beats changed."""
    beats = sheet.get("beats") or []
    over = excess([str(b.get("scene_type") or "") for b in beats], minutes=minutes, pauses=[bool(b.get("pause")) for b in beats], first=first)
    return demote(sheet, sorted(over), allowed) if over else []


# ---------------------------------------------------------------------------------------------- the finished plan
def _is_board(b: Dict[str, Any]) -> bool:
    sc = b.get("scene") or {}
    return sc.get("type") == TYPE and isinstance(sc.get("props"), dict)


def as_plain(beat: Dict[str, Any]) -> Dict[str, Any]:
    """A board as a normal scene that shows what it wrote (a list of its written lines, else a card): the look code's own conversion (art_direction.as_real)."""
    from . import art_direction
    return art_direction.as_real(beat.get("scene") or {}, beat)


def count(plan: Dict[str, Any]) -> int:
    return sum(1 for b in plan.get("beats") or [] if _is_board(b))


def enforce_plan(plan: Dict[str, Any], minutes: float) -> List[int]:
    """The limits on the finished plan (sections joined, beats cut or dropped since the sheet): a board beat over them becomes a normal scene. -> the beats changed (0-based)."""
    beats = plan.get("beats") or []
    over = excess([(b.get("scene") or {}).get("type") or "" for b in beats], minutes=minutes, pauses=[bool(b.get("silent")) for b in beats], first=True)
    for i in sorted(over):
        beats[i]["scene"] = as_plain(beats[i])
    return sorted(over)


def drop_defective(plan: Dict[str, Any], aspect: str) -> List[int]:
    """Boards that still have a hard defect (things on top of each other, off the board, a mark through something) after every repair: their beats become normal scenes. -> the beats changed."""
    from .whiteboard import score
    beats = plan.get("beats") or []
    changed: List[int] = []
    for s in score.score_plan(plan, aspect):
        if not s.get("ok") and any(s.get(k) for k in HARD_DEFECTS):
            for n in s["beats"]:
                beats[n - 1]["scene"] = as_plain(beats[n - 1])
                changed.append(n - 1)
    return changed


def finish(plan: Dict[str, Any], policy: Any, minutes: float, review: Optional[Callable[[], List[str]]] = None) -> List[str]:
    """The director's last step for the board scenes of a general video (the narration is final here). -> warnings. Never raises: on any error every board becomes a normal scene."""
    warnings: List[str] = []
    info: Dict[str, Any] = {"written": count(plan)}
    try:
        if not info["written"]:
            plan.setdefault("whiteboard", policy.summary())["scenes"] = {**info, "kept": 0}
            return warnings
        over = enforce_plan(plan, minutes)
        if over:
            info["over_limits"] = len(over)
            warnings.append(f"board scenes: {len(over)} beat(s) over the limits became normal scenes")
        if count(plan):
            warnings += wp.settle(plan, policy)
            if review is not None:
                warnings += review()
            bad = drop_defective(plan, policy.aspect)
            if bad:
                info["defective"] = len(bad)
                logging.warning("BOARD_SCENE_DROPPED beats=%s reason=hard_defect", [i + 1 for i in bad])
                warnings.append(f"board scenes: {len(bad)} beat(s) of a board that still overlapped or left the board became normal scenes")
                if count(plan):
                    wp.compose(plan.get("beats") or [], policy.aspect, bool(plan.get("captions", True)))
    except Exception as e:  # noqa: BLE001 - a board is never the reason a video fails
        logging.exception("BOARD_SCENES_FINISH_FAILED")
        n = 0
        for b in plan.get("beats") or []:
            if (b.get("scene") or {}).get("type") == TYPE:
                try:
                    b["scene"] = as_plain(b)
                except Exception:  # noqa: BLE001
                    b["scene"] = {"type": "title", "props": {"title": " ".join(str(b.get("narration") or "").split()[:8]) or " ", "subtitle": ""}}
                n += 1
        info["error"] = f"{type(e).__name__}: {str(e)[:120]}"
        warnings.append(f"board scenes: the last step failed; {n} board beat(s) became normal scenes")
    info["kept"] = count(plan)
    info["boards"] = _boards(plan)
    plan.setdefault("whiteboard", policy.summary())["scenes"] = info
    logging.warning("BOARD_SCENES written=%s kept=%s boards=%s over_limits=%s defective=%s", info["written"], info["kept"], info["boards"], info.get("over_limits", 0), info.get("defective", 0))
    return warnings


def _boards(plan: Dict[str, Any]) -> int:
    from .whiteboard import score
    return len(score.boards_of(plan.get("beats") or []))
