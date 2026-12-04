"""R337, the SPLIT LAYOUT of a recording-led video (docs/RECORDING_LED_SPLIT_R337.md): a landscape frame, the person's recording as a clean panel on one side for the WHOLE video, shown WHOLE at its own shape (R354: never cropped, never framed on a head), and on the other side a
sketchboard that explains what is being said, drawn as strokes in step with the words. The person's own audio runs unchanged (engine/recording_render.make_audio); nothing here touches the sound.

Everything that decides is pure and needs no model (the model's board content is ONE optional typed call with a recorded answer in tests and a keyword board as the fallback):

  PLAN      `attach_plan` (called by recording_plan.build_many at a marked hook): words -> boards (`segment_boards`: one per idea, 8 to 25 s, a pause or a topic change where it can) -> the content of each
            (`keyword_board`, or `ask_boards` + `checked_board` for the optional call) -> `plan["layers"]["split"]`. The headline is the director's own hook text (the person's words), no model.
  TIMELINE  `attach_timeline` (a marked hook in recording_render.build_timeline): the geometry of the frame, the crop of each source into the panel (`panel_crop`), the boards, the captions under the panel.
  CHUNK     `timeline_view` (part of the chunk's hash), `render_chunk` (a marked hook in recording_render.render_chunk): ONE ffmpeg command with the encoder arguments of every other segment. Python draws
            everything that is not the recording (background, shadow, headline, the board with its pen, captions) and pipes it as raw frames; ffmpeg cuts the panel straight from the original, rounds its
            corners and lays it on top. A board is a pure function of its time (engine/whiteboard/board.py), so a chunk that begins in the middle of a board is reproducible from the plan alone.

The board is the whiteboard engine's own (engine/scenes/elements/whiteboard.py: sanitize, build, Board.frame); nothing new is drawn by a new path. The looks (paper today; studio, night and neon later) are the
`LOOKS` table: a look is colours only, the board area is a neutral card.
"""
import dataclasses
import hashlib
import json
import logging
import math
import os
import re
import tempfile
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from common import ai_knobs, edit_split

from .split_rules import MIN_SPLIT_S, aspect_rule, quote  # noqa: F401 - the pure rules (no numpy): re-exported here for the render code and the tests
from .split_boards import (BOARD_SCHEMA, BOARD_SYSTEM, MAX_ITEMS, MIN_ITEMS, MODEL_CEILING_USD, FIRST_AT_S, Ask, Row, ask_boards, board_props, build_user, checked_board,  # noqa: F401
                           estimate_usd, exact_drawer, keyword_board, keywords_of as keywords, meaningful, ranked_words)   # the content of a board (engine/split_boards.py)

from . import media
from .frame import Frame

log = logging.getLogger(__name__)


def _ed(name: str) -> Any:
    """A module of the edit director's package (its sentence rules, hook text, sketchboard skill and price rule, read as data)."""
    import importlib

    return importlib.import_module(f"{__package__}.edit_director.{name}")

LAYER = "split"
W_D, H_D = 1920, 1080                   # design units of the landscape frame (engine/frame.py)
MIN_BOARD_S, MAX_BOARD_S, TARGET_BOARD_S = 8.0, 25.0, 14.0   # a board needs about eight seconds to be drawn and read; past 25 s it is a wall
MAX_BOARDS = 40                         # 12 minutes at 25 s is 29 boards, at the 14 s aim 51: the cap, and the cost bound of the one optional call (the part texts are what it reads)
TRANSITION_S = 0.7                      # the gentle change between two boards: the finished board fades into the next, still empty, sheet
HEADING_WORDS = 4
LABEL_CHARS = 18                        # = the sketchboard skill's label_max_chars
HEADLINE_CHARS = 110   # the hook sentence whole (the headline band shrinks and wraps to hold it)
NOTE_UNAVAILABLE = "split_unavailable"  # edit_intent.NOTES: the layout could not be made; the recording is kept whole with one line

# ----------------------------------------------------------------------------------------------- geometry (design units of the 1920 x 1080 frame)
MARGIN_X = 56
GAP = 40
TOP = 168                               # the board card starts under the headline (the headline sits in y 24 .. 152, over the board column only)
PANEL_TOP = 36                          # (R418: no longer the panel's top: the recording panel is anchored to the frame's bottom edge and, when its shape allows, runs the frame's whole height. Kept for the insert board's card.)
BOTTOM = 1044                           # the board card's bottom (and the insert card's)
PANEL_MAX_SHARE = 0.52                  # a wide recording (16:9) never takes more than this share of the frame's width: the board keeps the rest
PANEL_SQUARE_SHARE = 0.57               # a portrait or square recording (aspect <= 1) may take this much, so that a 1:1 recording runs the whole height (1080 x 1080 = 56 %)
BOARD_EDGE = 40                         # R418: the board card's margin on the frame's edge side (the panel took the other edge), and
SPLIT_GAP = 32                          # the gap between the panel and the board card: the board must keep the room it had when the panel floated (a card is laid out for ITS size)
PANEL_MIN_SCALE = 0.5                   # the typed `panel_scale` (smaller panel) range: 0.5 .. 1.0 of the biggest panel that fits
CAPTION_H = 156                         # (R418: captions overlay the picture and reserve NO space; this is only the height of the caption box, two lines of 36-unit type)
CAPTION_BOTTOM = H_D - 50               # the baseline of the caption box: the lower third of the frame, 50 design units (4.6 %) above the edge, inside the platform safe area
CORNER = 30
SHADOW = (26, 0.30, 14)                 # blur radius, opacity, y offset (design units)
LOOKS: Dict[str, Dict[str, Any]] = {
    # a look is colours only; the board card keeps the whiteboard's own paper (engine/whiteboard/board.PAPER) so a later look (studio, night, neon) changes these numbers and the card paper, nothing else
    "paper": {"bg_top": (240, 236, 228), "bg_bottom": (226, 221, 211), "headline": (34, 36, 42), "rule": (222, 74, 52), "shadow": (40, 34, 24)},
    # R325: night is the slate sheet the board card uses (engine/whiteboard/looks.py); neon is pure black ALL OVER the frame (panel area too) so a cut-out person (an RGBA panel) sits on the same black as the board
    "night": {"bg_top": (22, 27, 37), "bg_bottom": (22, 27, 37), "headline": (236, 240, 246), "rule": (255, 126, 104), "shadow": (0, 0, 0)},
    "neon": {"bg_top": (0, 0, 0), "bg_bottom": (0, 0, 0), "headline": (236, 248, 255), "rule": (255, 72, 222), "shadow": (0, 0, 0)},
}
DEFAULT_LOOK = "paper"
LIGHTBOARD_ALIAS = "lightboard"         # R360: R344's own black look is the neon look now (ONE look): a stored plan that says "lightboard" is read as "neon"


@dataclasses.dataclass(frozen=True)
class Region:
    """A rectangle of the 1920 x 1080 design frame (the composer's unit: every panel is drawn into a Region, whatever it shows)."""
    x: int
    y: int
    w: int
    h: int

    @staticmethod
    def of(d: Dict[str, Any]) -> "Region":
        return Region(int(d["x"]), int(d["y"]), int(d["w"]), int(d["h"]))

    def scaled(self, s: float) -> Tuple[int, int, int, int]:
        """(x, y, w, h) in output pixels at scale `s`, all even (the encoder's chroma grid)."""
        return (int(round(self.x * s)) // 2 * 2, int(round(self.y * s)) // 2 * 2, int(round(self.w * s)) // 2 * 2, int(round(self.h * s)) // 2 * 2)


@dataclasses.dataclass(frozen=True)
class PanelAnim:
    """The motion of a picture panel, R354: a slow, eased breath of the WHOLE panel card (`zoom` = how much smaller the card is at its smallest, a share; it never grows past its place and nothing inside it is
    cropped: the picture is scaled with its rounded corners, not cut) over `period_s`. `rotate_deg` is kept in the typed request for old plans and ignored (a turning card is not worth a cropped picture). A
    pure function of the VIDEO's time (`at`), so a chunk that begins in the middle of a breath is drawn exactly as the whole video would. Off unless the request asked (`edit.motion`)."""
    zoom: float = 0.04
    rotate_deg: float = 0.0
    period_s: float = 16.0

    @staticmethod
    def of(d: Any) -> Optional["PanelAnim"]:
        if not isinstance(d, dict):
            return None
        def num(k: str, lo: float, hi: float, default: float) -> float:
            v = d.get(k)
            return min(hi, max(lo, float(v))) if isinstance(v, (int, float)) and not isinstance(v, bool) else default
        return PanelAnim(round(num("zoom", 0.0, 0.08, 0.04), 4), 0.0, round(num("period_s", 6.0, 60.0, 16.0), 2))

    def to_dict(self) -> Dict[str, float]:
        return {"zoom": self.zoom, "rotate_deg": 0.0, "period_s": self.period_s}

    @property
    def max_scale(self) -> float:
        return 1.0

    def at(self, t: float) -> Tuple[float, float]:
        """(scale of the card against its place, 0.0) at video time t: 1.0 at rest, 1 - zoom at the deepest point of the breath (raised cosine, slow at both ends)."""
        k = 0.5 * (1.0 - math.cos(2.0 * math.pi * t / self.period_s))
        return 1.0 - self.zoom * k, 0.0

    def expr(self, t0: float) -> str:
        """The same scale as an ffmpeg expression of the chunk's own clock + `t0` (its place in the video)."""
        T = f"(t+{t0:.6f})"
        return f"(1-{self.zoom:.5f}*0.5*(1-cos(2*PI*{T}/{self.period_s:.4f})))"


def clean_scale(v: Any) -> float:
    """The typed `panel_scale`: 0.5 .. 1.0 of the biggest panel that fits (1.0 = the default, the biggest)."""
    return min(1.0, max(PANEL_MIN_SCALE, float(v))) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else 1.0


def geometry(side: str, captions: bool, look: str = DEFAULT_LOOK, src_aspect: float = 9.0 / 16.0, panel_scale: float = 1.0) -> Dict[str, Any]:
    """Where everything sits, in design units: {panel, board, headline, captions, side}. `side` is the recording's: "left" or "right".
    R418: the panel is ANCHORED to the frame: its bottom edge is the frame's bottom edge and its outer side is the frame's side edge (no margin, no floating card, no rounded corner, no shadow), and it runs the
    frame's WHOLE height (top edge to bottom edge) whenever the recording's own shape allows: a 9:16 recording is 608 x 1080, a 1:1 one 1080 x 1080. A wide recording (16:9) is at most PANEL_MAX_SHARE of the
    frame's width and sits on the bottom edge, the board keeping the rest. The panel has the recording's OWN shape (`src_aspect` = width / height, the whole picture, no crop, no face), times `panel_scale`.
    Captions reserve NO space: they overlay the picture, in the panel's column, in the lower third (`captions` only says whether the plan has any). The board card is ALL the rest: from the panel to the
    right margin, full height under the headline; the headline sits over the board only."""
    a = min(4.0, max(0.25, float(src_aspect or 9.0 / 16.0)))
    share = PANEL_SQUARE_SHARE if a <= 1.0 else PANEL_MAX_SHARE   # a portrait or square recording may take the full height (a 1:1 one is 56 % of the width); a wide one keeps the board its room
    ph = min(float(H_D), share * W_D / a) * clean_scale(panel_scale)
    ph = int(round(ph / 2.0)) * 2
    pw = int(round(ph * a / 2.0)) * 2
    py = H_D - ph
    bw = W_D - BOARD_EDGE - SPLIT_GAP - pw
    px = 0 if side == "left" else W_D - pw
    bx = W_D - BOARD_EDGE - bw if side == "left" else BOARD_EDGE
    look = "neon" if look == LIGHTBOARD_ALIAS else look
    return {"side": side, "look": look if look in LOOKS else DEFAULT_LOOK, "aspect": round(a, 5), "scale": clean_scale(panel_scale),
            "panel": {"x": px, "y": py, "w": pw, "h": ph}, "board": {"x": bx, "y": TOP, "w": bw, "h": BOTTOM - TOP},
            "headline": {"x": bx, "y": 24, "w": bw, "h": 128},
            "captions": {"x": px, "w": pw, "bottom": CAPTION_BOTTOM, "overlay": True} if captions else None}


def content_aspect(src_w: int, src_h: int, content: Optional[Dict[str, Any]]) -> Tuple[int, int, int, int]:
    """R383: (x, y, w, h) in source pixels of what the panel shows: the whole picture, or, for a clip with flat static padding (a branded card), the live rectangle `content` found by engine.padding.content_rect."""
    from . import padding

    if content and src_w > 0 and src_h > 0:
        return padding.crop_box(src_w, src_h, content)
    return 0, 0, src_w, src_h


def panel_crop(src_w: int, src_h: int, panel_w: int, panel_h: int, content: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """How a recording fills its panel, R354: ALWAYS the whole picture, nothing cut. A source of the panel's own shape (the panel is made from it) is scaled to the panel ("fill" with the whole window); any other
    (a second recording of another shape) is shown whole over a blurred copy of itself ("fit"). There is no face finder and no head-aware crop: the person's video is trusted as it is."""
    if min(src_w, src_h, panel_w, panel_h) <= 0:
        return {"mode": "fit"}
    x, y, w, h = content_aspect(src_w, src_h, content)   # R383: flat padding is the only thing ever left out, and only when it was found with certainty (engine/padding.py): else the whole picture
    if abs(w / h - panel_w / panel_h) < 0.02:
        if (w, h) != (src_w, src_h):
            return {"mode": "fill", "x": round(x / src_w, 5), "y": round(y / src_h, 5), "w": round(w / src_w, 5), "h": round(h / src_h, 5), "box": [x, y, w, h]}
        return {"mode": "fill", "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}
    return {"mode": "fit"}


# ----------------------------------------------------------------------------------------------- the format rule
# (the format rule lives in engine/split_rules.py, which needs neither numpy nor Pillow: the quote and brief functions import it)


# ----------------------------------------------------------------------------------------------- the boards of a recording
def _sentences(rows: Sequence[Row]) -> List[Dict[str, Any]]:
    speech = _ed("speech")

    words = [[float(r["t0"]), float(r["t1"]), str(r["text"]), str(r.get("spk") or "S1")] for r in rows]
    return speech.sentences(words) if words else []


def _boundary_bonus(sents: Sequence[Dict[str, Any]], chapters: Sequence[float]) -> Dict[int, float]:
    """A better place to change boards: after a pause (0.15) and where the director sees the topic change (0.25). {sentence index: bonus}."""
    out: Dict[int, float] = {}
    for i in range(1, len(sents)):
        gap = sents[i]["t0"] - sents[i - 1]["t1"]
        b = 0.15 if gap >= 0.6 else 0.0
        if any(abs(sents[i]["t0"] - c) < 0.05 for c in chapters):
            b += 0.25
        if b:
            out[i] = b
    return out


def segment_boards(rows: Sequence[Row], duration: float) -> List[Dict[str, Any]]:
    """The boards of a recording, one per idea: [{t0, t1, s0, s1}] in output seconds, tiling [0, duration] with no gap, every one MIN_BOARD_S to MAX_BOARD_S seconds long (a recording shorter than that
    is one board), at most MAX_BOARDS. The cuts are at sentence starts, the best places (a pause, a topic change) preferred, found by dynamic programming over the lengths: the total distance of the
    lengths from TARGET_BOARD_S, less the bonus of the cuts. Pure and deterministic. [] when there is no speech to explain or the recording is under MIN_SPLIT_S."""
    speech = _ed("speech")

    if duration < MIN_SPLIT_S or not rows:
        return []
    sents = _sentences(rows)
    if not sents:
        return []
    words = [[float(r["t0"]), float(r["t1"]), str(r["text"]), "S1"] for r in rows]
    chapters = [c["t"] for c in speech.chapter_anchors(words, sents, duration, 10.0)]
    bonus = _boundary_bonus(sents, chapters)
    # candidate cuts: 0, every sentence start, and (for a sentence that is itself too long) the biggest gaps inside it
    cuts: List[Tuple[float, float]] = [(0.0, 0.0)]
    for i in range(1, len(sents)):
        cuts.append((round(sents[i]["t0"], 3), bonus.get(i, 0.0)))
    for s in sents:
        if s["t1"] - s["t0"] > MAX_BOARD_S * 0.8:
            ws = words[s["a"]:s["b"]]
            gaps = sorted(((ws[k + 1][0] - ws[k][1], ws[k + 1][0]) for k in range(len(ws) - 1)), reverse=True)[:6]
            cuts += [(round(t, 3), 0.05) for g, t in gaps if g > 0.15]
    cuts.sort()
    cuts = [c for k, c in enumerate(cuts) if k == 0 or c[0] > cuts[k - 1][0] + 0.2]
    cuts.append((round(float(duration), 3), 0.0))
    n = len(cuts)
    INF = 1e9

    def cost(i: int, j: int) -> float:
        ln = cuts[j][0] - cuts[i][0]
        if ln < MIN_BOARD_S - 1e-6 or ln > MAX_BOARD_S + 1e-6:
            return INF
        return ((ln - TARGET_BOARD_S) / TARGET_BOARD_S) ** 2 + 0.05 - (cuts[i][1] if i else 0.0)

    best: List[Dict[int, Tuple[float, int]]] = [dict() for _ in range(n)]   # best[j][k] = (cost, previous cut) of covering [0, cuts[j]) with k boards
    best[0][0] = (0.0, -1)
    for j in range(1, n):
        for i in range(j):
            c = cost(i, j)
            if c >= INF:
                continue
            for k, (base, _) in list(best[i].items()):
                if k + 1 > MAX_BOARDS:
                    continue
                v = base + c
                if k + 1 not in best[j] or v < best[j][k + 1][0]:
                    best[j][k + 1] = (v, i)
    if not best[n - 1]:   # the sentence starts do not allow the limits (or the recording is short): one board when it is under the longest, else equal parts (no cut at a sentence, but never a wall)
        k = 1 if duration <= MAX_BOARD_S else min(MAX_BOARDS, int(math.ceil(duration / (MAX_BOARD_S * 0.95))))
        edges = [round(duration * i / k, 3) for i in range(k + 1)]
        return [{"t0": edges[i], "t1": edges[i + 1], "s0": next((j for j, s in enumerate(sents) if s["t1"] > edges[i] + 0.05), 0),
                 "s1": max(1, next((j for j, s in enumerate(sents) if s["t0"] >= edges[i + 1] - 0.05), len(sents)))} for i in range(k)]
    k = min(best[n - 1], key=lambda kk: best[n - 1][kk][0])
    path: List[int] = []
    j = n - 1
    while j > 0:
        path.append(j)
        j = best[j][k][1]
        k -= 1
    path = [0] + path[::-1]
    out: List[Dict[str, Any]] = []
    for a, b in zip(path, path[1:]):
        t0, t1 = cuts[a][0], cuts[b][0]
        s0 = next((i for i, s in enumerate(sents) if s["t1"] > t0 + 0.05), 0)
        s1 = max(s0 + 1, next((i for i, s in enumerate(sents) if s["t0"] >= t1 - 0.05), len(sents)))
        out.append({"t0": round(t0, 3), "t1": round(t1, 3), "s0": s0, "s1": s1})
    return out


# ----------------------------------------------------------------------------------------------- the plan
def headline_of(rows: Sequence[Row], prompt: str = "", default: str = "") -> str:
    """The headline: the director's own hook (the first sentence of four words or more in the first seconds, a greeting skipped), else the plan's title rule (engine/recording_plan.title_of). The person's words,
    no model."""
    from . import recording_plan as rp
    director = _ed("director")

    sents = _sentences(rows)
    h = director.hook_text(sents) if sents else ""
    if not h:
        h = rp.title_of([{"text": s["text"]} for s in sents], prompt, default)
        if h.endswith("…") and sents:   # the plan title is cut near 60 characters with an ellipsis; the headline band takes the person's whole opening sentence instead (it shrinks and wraps)
            h = director._head(sents[0]["text"], HEADLINE_CHARS) or h
    h = h.rstrip("…. ,;:-")   # a headline is a phrase, not a cut-off sentence: no trailing ellipsis
    return h if len(h) <= HEADLINE_CHARS else (h[:HEADLINE_CHARS].rsplit(" ", 1)[0] or h[:HEADLINE_CHARS]).rstrip(" ,;:-")


def attach_plan(plan: Dict[str, Any], rows: Sequence[Row], layout: Any, *, motion: Any = None, look: Any = None, cutout: Any = None, ask: Optional[Ask] = None, screen: Optional[Callable[[str], Any]] = None, prompt: str = "", default_title: str = "",
                drawer: Optional[Callable[[str], Optional[str]]] = None) -> Dict[str, Any]:
    """Adds `layers.split` (and `layout`) to a recording plan, in place. -> info {boards, source, model, why, joined}. On any reason the layout cannot be made (not landscape, no speech, under MIN_SPLIT_S) the plan is
    left as it was and `note_key` says so (one line). Never raises for content: a board that cannot be built is the keyword board, and a part whose board would hold fewer than MIN_ITEMS meaningful items is JOINED
    to the neighbouring board (fewer boards, never an empty one)."""
    lay = edit_split.clean_layout(layout)
    if lay not in edit_split.SPLITS:   # "full" (or nothing): the recording fills the frame, as before
        return {"layout": lay, "boards": 0, "source": "none", "model": {"calls": 0, "est_usd": 0.0}, "why": "not_split"}
    info: Dict[str, Any] = {"layout": lay, "boards": 0, "source": "none", "model": {"calls": 0, "est_usd": 0.0}, "why": "", "joined": 0}
    if plan.get("aspect") != "16:9":
        info["why"] = "not_landscape"
    elif float(plan.get("duration") or 0.0) < MIN_SPLIT_S:
        info["why"] = "too_short"
    segs = segment_boards(rows, float(plan.get("duration") or 0.0)) if not info["why"] else []
    if not info["why"] and not segs:
        info["why"] = "no_speech"
    if info["why"]:
        plan["note_key"] = plan.get("note_key") or NOTE_UNAVAILABLE
        return info
    lang = str(plan.get("spoken_language") or plan.get("language") or "")
    rows_by = [[r for r in rows if s["t0"] - 1e-6 <= float(r["t0"]) < s["t1"] - 1e-6] for s in segs]
    parts = [{"n": i + 1, "t0": s["t0"], "t1": s["t1"], "text": " ".join(str(r["text"]) for r in rows_by[i])} for i, s in enumerate(segs)]
    answers, minfo = ask_boards(parts, rows_by, lang or "en", ask, screen)
    info["model"] = minfo
    if minfo.get("gates"):   # R366: WHY a part's model board or items were dropped, as reason codes (the model's answer itself is never logged)
        logging.warning("REC_SPLIT_BOARD_GATES %s", json.dumps({"parts": len(parts), "answered": len(answers), "salvaged": minfo.get("salvaged", 0), "gates": minfo["gates"]}, sort_keys=True))
    cands: List[Dict[str, Any]] = []   # one candidate per part: its span and content, before weak parts are joined
    used: List[str] = []
    for i, s in enumerate(segs):
        content, origin = answers.get(i + 1), "model"
        if content is None or board_props(content, s, rows_by[i]) is None:
            content, origin = keyword_board(rows_by[i] or rows[:1], s["t0"], drawer, used, lang), "keywords"
        used.append(content["heading"])
        used += [str(it["write"]) for it in content["items"] if it.get("write") and it["id"].startswith("k")][:4]   # the words this board used are not the next keyword board's (the same noun on every board explains nothing)
        cands.append({"t0": s["t0"], "t1": s["t1"], "content": content, "origin": origin, "rows": rows_by[i], "weak": content.get("n_items", 0) < MIN_ITEMS})
    # a weak board (fewer than MIN_ITEMS items) is joined to its neighbour: the stronger one keeps its content and takes the time
    k = 0
    while len(cands) > 1 and k < len(cands):
        c = cands[k]
        if not c["weak"]:
            k += 1
            continue
        nb = k - 1 if k > 0 and (k == len(cands) - 1 or cands[k - 1]["content"].get("n_items", 0) >= cands[k + 1]["content"].get("n_items", 0)) else k + 1
        a, b = min(k, nb), max(k, nb)
        if cands[b]["t1"] - cands[a]["t0"] > MAX_BOARD_S + 1e-6:
            k += 1
            continue
        keep = cands[nb]
        merged = {"t0": cands[a]["t0"], "t1": cands[b]["t1"], "content": keep["content"], "origin": keep["origin"], "rows": cands[a]["rows"] + cands[b]["rows"], "weak": keep["weak"]}
        cands[a:b + 1] = [merged]
        info["joined"] += 1
        k = max(0, a - 1)
    boards: List[Dict[str, Any]] = []
    from_model = 0
    for c in cands:
        props = board_props(c["content"], c, c["rows"])
        if props is None:
            continue
        from_model += c["origin"] == "model"
        boards.append({"t0": c["t0"], "t1": c["t1"], "title": c["content"]["heading"], "origin": c["origin"], "props": props})
    if not boards:
        info["why"] = "no_board"
        plan["note_key"] = plan.get("note_key") or NOTE_UNAVAILABLE
        return info
    # the boards tile the video: the first starts at 0 and the last ends with it (a board that could not be made is covered by the one before it)
    boards[0]["t0"] = 0.0
    for a, b in zip(boards, boards[1:]):
        a["t1"] = b["t0"]
    boards[-1]["t1"] = round(float(plan["duration"]), 3)
    plan["layout"] = lay
    cut = edit_split.clean_cutout(cutout)   # R344: the typed `edit.cutout` (off | key | person): the person is cut out of their video's background and stands on black beside the board
    plan["layers"][LAYER] = {"side": "left" if lay == "split_left" else "right", "look": edit_split.look_default({"look": look, "cutout": cut}, recording=True), "headline": headline_of(rows, prompt, default_title or plan.get("title") or ""),
                             "boards": boards, "source": "model" if from_model else "keywords", "model_usd": float(minfo.get("est_usd") or 0.0) if minfo.get("calls") else 0.0,
                             **({"motion": PanelAnim().to_dict()} if motion is True else {}), **({"cutout": cut} if cut != "off" else {}), **({"matte": "v2"} if cut == "person" and ai_knobs.on("cutout_v2_on") else {})}   # R491: the better mask, decided ONCE here for every chunk of the video (absent = the mask of before)   # the typed `edit.motion`: the recording panel zooms and turns a little (PanelAnim), only when asked
    info.update(boards=len(boards), source=plan["layers"][LAYER]["source"])
    return info


def validate(plan: Dict[str, Any]) -> List[str]:
    """The rules of `layers.split` as code (empty = valid or no split)."""
    sp = (plan.get("layers") or {}).get(LAYER) if isinstance(plan, dict) else None
    if sp is None:
        return [] if "layout" not in plan else ["layout: no split layer"]
    errs: List[str] = []
    if plan.get("aspect") != "16:9":
        errs.append("split: not a landscape frame")
    if plan.get("layout") not in edit_split.SPLITS or sp.get("side") not in ("left", "right") or (sp["side"] == "left") != (plan.get("layout") == "split_left"):
        errs.append("split: side")
    if not isinstance(sp.get("headline"), str) or not sp["headline"].strip():
        errs.append("split: headline")
    if "motion" in sp and PanelAnim.of(sp["motion"]) is None:
        errs.append("split: motion")
    if "cutout" in sp and sp["cutout"] not in ("key", "person"):
        errs.append("split: cutout")
    bs = sp.get("boards")
    if not isinstance(bs, list) or not 1 <= len(bs) <= MAX_BOARDS:
        return errs + ["split: board count"]
    dur = float(plan.get("duration") or 0.0)
    if "panel_scale" in sp and clean_scale(sp["panel_scale"]) != sp["panel_scale"]:
        errs.append("split: panel_scale")
    if "inserts" in sp and clean_inserts(sp["inserts"], dur) != sp["inserts"]:
        errs.append("split: inserts")
    if "holds" in sp and clean_holds(sp["holds"], dur) != sp["holds"]:
        errs.append("split: holds")
    at = 0.0
    for n, b in enumerate(bs, start=1):
        try:
            t0, t1 = float(b["t0"]), float(b["t1"])
        except (KeyError, TypeError, ValueError):
            errs.append(f"split board {n}: no times")
            continue
        if abs(t0 - at) > 1e-3:
            errs.append(f"split board {n}: not where the board before it ends")
        ln = t1 - t0
        if len(bs) > 1 and not (MIN_BOARD_S - 1e-3 <= ln <= MAX_BOARD_S + 1e-3):
            errs.append(f"split board {n}: {ln:.1f} s is outside {MIN_BOARD_S:g} to {MAX_BOARD_S:g} s")
        if not isinstance(b.get("props"), dict) or not b["props"].get("items"):
            errs.append(f"split board {n}: nothing on it")
        at = t1
    if abs(at - dur) > 1e-3:
        errs.append("split: the boards do not end with the video")
    return errs


# ----------------------------------------------------------------------------------------------- typed segments (R354 flexibility hooks): panel size, INSERT, HOLD
INSERT_MIN_S, INSERT_MAX_S, INSERT_FADE_S, MAX_INSERTS = 1.0, 10.0, 0.25, 6
HOLD_WHAT = ("board",)   # a board holds while the video plays. A hold of the person's VIDEO (it freezes while the board goes on) is typed in docs/RECORDING_LED_SPLIT_R337.md (R354) and not built.


def clean_inserts(raw: Any, duration: float) -> List[Dict[str, Any]]:
    """The typed INSERTS of a split video: a sketchboard shown FULL-FRAME for INSERT_MIN_S to INSERT_MAX_S seconds, crossfaded in and out over INSERT_FADE_S, then the split comes back. The person's own audio keeps
    playing under it (nothing here touches the sound). `{t0, t1, kind: "board", props}` where `props` is a board's (split_boards.board_props). Validated and clamped: sorted, at most MAX_INSERTS, none overlapping
    another, inside the video (not in its last second), a length outside the range is clamped, a bad one is dropped. A picture insert is the R333 cutaway layer (`layers.cutaways`, the same crossfade), not repeated here."""
    out: List[Dict[str, Any]] = []
    if not isinstance(raw, list):
        return out
    end = float(duration) - 1.0
    for r in sorted((x for x in raw if isinstance(x, dict)), key=lambda x: float(x["t0"]) if isinstance(x.get("t0"), (int, float)) and not isinstance(x.get("t0"), bool) else 1e9):
        try:
            t0, t1 = float(r["t0"]), float(r["t1"])
        except (KeyError, TypeError, ValueError):
            continue
        if r.get("kind") != "board" or not isinstance(r.get("props"), dict) or not r["props"].get("items") or not (math.isfinite(t0) and math.isfinite(t1)):
            continue
        t0 = max(0.0, t0)
        t1 = min(t1, t0 + INSERT_MAX_S, end)
        if t1 - t0 < INSERT_MIN_S - 1e-6 and min(t0 + INSERT_MIN_S, end) - t0 >= INSERT_MIN_S - 1e-6:
            t1 = t0 + INSERT_MIN_S
        if t1 - t0 < INSERT_MIN_S - 1e-6 or (out and t0 < out[-1]["t1"] + 0.5 - 1e-6) or len(out) >= MAX_INSERTS:
            continue
        out.append({"t0": round(t0, 3), "t1": round(t1, 3), "kind": "board", "props": r["props"]})
    return out


def clean_holds(raw: Any, duration: float) -> List[Dict[str, Any]]:
    """The typed HOLDS: `{t0, t1, what: "board"}`: the board card keeps the picture it had at t0 until t1 while the video goes on (a pause for the viewer to read). 1 to 10 s, sorted, not overlapping, inside the video."""
    out: List[Dict[str, Any]] = []
    if not isinstance(raw, list):
        return out
    for r in sorted((x for x in raw if isinstance(x, dict)), key=lambda x: float(x["t0"]) if isinstance(x.get("t0"), (int, float)) and not isinstance(x.get("t0"), bool) else 1e9):
        try:
            t0, t1 = max(0.0, float(r["t0"])), float(r["t1"])
        except (KeyError, TypeError, ValueError):
            continue
        t1 = min(t1, t0 + INSERT_MAX_S, float(duration))
        if r.get("what") not in HOLD_WHAT or not (math.isfinite(t0) and math.isfinite(t1)) or t1 - t0 < INSERT_MIN_S - 1e-6 or (out and t0 < out[-1]["t1"] - 1e-6):
            continue
        out.append({"t0": round(t0, 3), "t1": round(t1, 3), "what": "board"})
    return out


def apply_segments(plan: Dict[str, Any], *, inserts: Any = None, holds: Any = None, panel_scale: Any = None) -> Dict[str, Any]:
    """Adds the typed segments to `layers.split` of a plan, in place, cleaned and clamped (the composer's and the director's entry). -> {inserts, holds, panel_scale} as stored. A plan without a split is untouched."""
    sp = (plan.get("layers") or {}).get(LAYER) if isinstance(plan, dict) else None
    if not sp:
        return {}
    dur = float(plan.get("duration") or 0.0)
    got: Dict[str, Any] = {}
    if inserts is not None:
        ins = clean_inserts(inserts, dur)
        sp["inserts"] = ins
        got["inserts"] = len(ins)
        if not ins:
            sp.pop("inserts")
    if holds is not None:
        hs = clean_holds(holds, dur)
        sp["holds"] = hs
        got["holds"] = len(hs)
        if not hs:
            sp.pop("holds")
    if panel_scale is not None:
        sc = clean_scale(panel_scale)
        sp["panel_scale"] = sc
        got["panel_scale"] = sc
        if sc == 1.0:
            sp.pop("panel_scale")
    return got


def inserts_from_cutaways(cutaways: Sequence[Dict[str, Any]], rows: Sequence[Row], lang: str = "", drawer: Optional[Callable[[str], Optional[str]]] = None) -> List[Dict[str, Any]]:
    """The edit director's cutaway ops (`{t0, t1, kind, subject}`, engine/edit_director/cutaways.py) of kind `board` as board inserts: the content is the keyword board of the words said in that window (no model).
    Pictures stay the R333 layer. The result goes through `clean_inserts`."""
    out: List[Dict[str, Any]] = []
    for c in cutaways or []:
        if not isinstance(c, dict) or c.get("kind") != "board":
            continue
        try:
            t0, t1 = float(c["t0"]), float(c["t1"])
        except (KeyError, TypeError, ValueError):
            continue
        rs_ = [r for r in rows if t0 - 1e-6 <= float(r["t0"]) < t1]
        if not rs_:
            continue
        content = keyword_board(rs_, t0, drawer, (), lang)
        props = board_props(content, {"t0": t0, "t1": t1}, rs_)
        if props:
            out.append({"t0": t0, "t1": t1, "kind": "board", "props": props})
    return out


# ----------------------------------------------------------------------------------------------- credits (wording and numbers; the charge itself is the quote's)
# ================================================================================================ the frames the board and the captions are drawn for
@dataclasses.dataclass(frozen=True)
class BoardFrame(Frame):
    """The frame a board is laid out for: the board card, in design units. The whiteboard element reads `W`, `H` and `box` from its context's frame; the board's content box is the card minus a paper margin."""
    bw: int = 934
    bh: int = 866
    pad: int = 40
    board_k: float = 1.5      # board units per design unit (engine/split_layout.fit_board picks it: smaller = bigger writing)

    @property
    def design_w(self) -> int:
        return self.bw

    @property
    def design_h(self) -> int:
        return self.bh

    def box(self, captions: bool = True) -> Tuple[int, int, int, int]:
        return (self.pad, self.pad, self.bw - self.pad, self.bh - self.pad)


class _SplitCaptions(Frame):
    """The 16:9 frame whose caption zone is the panel's column, OVER the picture in the lower third (R418; the side is set by the subclass `caption_frame` makes)."""
    px: int = 0
    pw: int = 0
    bottom: int = CAPTION_BOTTOM

    @property
    def caption(self) -> Dict[str, float]:
        c = {"bottom": self.caption_bottom if self.caption_bottom is not None else self.bottom, "size": 36, "max_w": self.pw - 24, "x0": self.px, "x1": self.px + self.pw, "words": 6, "max_lines": 2}
        if self.caption_lines is not None:
            c["max_lines"] = self.caption_lines
        if self.caption_words is not None:
            c["words"] = self.caption_words
        return c


def caption_frame(side: str, aspect: float = 9.0 / 16.0, panel_scale: float = 1.0) -> Frame:
    g = geometry(side, True, DEFAULT_LOOK, aspect, panel_scale)
    cls = type("SplitCaptions", (_SplitCaptions,), {"px": g["panel"]["x"], "pw": g["panel"]["w"]})
    return cls("16:9", "1080p")


# ================================================================================================ the timeline
def attach_timeline(plan: Dict[str, Any], sources: Dict[str, Dict[str, Any]], width: int, height: int, duration: float, planned: Sequence[Dict[str, Any]], spine: Sequence[Dict[str, Any]],
                    caps: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """For recording_render.build_timeline (R337 hook): None unless the plan has a split layer and the frame is 16:9. -> {"view": the `split` key of the timeline, "pages": the caption pages for the column under the panel}."""
    sp = (plan.get("layers") or {}).get(LAYER) if isinstance(plan, dict) else None
    if not sp or abs(int(width) / float(height) - 16.0 / 9.0) > 0.01:
        return None
    from . import recording_render as rr

    side = sp["side"]
    pages: List[Dict[str, Any]] = []
    first = next(iter(sources.values()), None) if sources else None
    aspect = 9.0 / 16.0
    if first and int(first.get("h") or 0) > 0 and int(first.get("w") or 0) > 0:
        _, _, cw, ch = content_aspect(int(first["w"]), int(first["h"]), first.get("content"))   # R383: the shape of what the panel shows
        aspect = cw / float(ch)
    if caps and caps.get("cues"):
        pages = rr.caption_pages(caps, caption_frame(side, aspect, clean_scale(sp.get("panel_scale"))), duration, planned, spine)
    geo = geometry(side, bool(pages), sp.get("look") or DEFAULT_LOOK, aspect, clean_scale(sp.get("panel_scale")))
    pn = geo["panel"]
    panels = {sid: panel_crop(int(s["w"]), int(s["h"]), pn["w"], pn["h"], s.get("content")) for sid, s in sources.items()}
    view = {"geo": geo, "headline": sp["headline"], "boards": [{"t0": float(b["t0"]), "t1": float(b["t1"]), "props": b["props"]} for b in sp["boards"]], "panels": panels,
            **({"motion": PanelAnim.of(sp["motion"]).to_dict()} if PanelAnim.of(sp.get("motion")) else {}),
            **({"cutout": sp["cutout"]} if sp.get("cutout") in ("key", "person") else {}), **({"matte": "v2"} if sp.get("cutout") == "person" and sp.get("matte") == "v2" else {}),
            **({"inserts": clean_inserts(sp["inserts"], duration)} if sp.get("inserts") else {}), **({"holds": clean_holds(sp["holds"], duration)} if sp.get("holds") else {})}
    return {"view": view, "pages": pages}


def _boards_for(view: Dict[str, Any], a: float, d: float) -> List[Dict[str, Any]]:
    """The boards a chunk [a, a + d) needs: those on screen in it, and the one before the first (its finished picture is what the transition fades from)."""
    bs = view["boards"]
    idx = [i for i, b in enumerate(bs) if b["t0"] < a + d - 1e-6 and b["t1"] > a + 1e-6]
    if not idx:
        return []
    lo = idx[0] - 1 if idx[0] > 0 and a < bs[idx[0]]["t0"] + TRANSITION_S else idx[0]
    return [{"i": i, **bs[i]} for i in range(lo, idx[-1] + 1)]


def timeline_view(tl: Dict[str, Any], a: float, d: float, src: Optional[str]) -> Optional[Dict[str, Any]]:
    """What changes the pixels of a chunk, for its hash and its own timeline (recording_render R337 hooks): None for every plan without a split."""
    v = tl.get("split")
    if not v:
        return None
    near = lambda x: x["t0"] < a + d + 1e-6 and x["t1"] > a - 1e-6   # noqa: E731 - only the segments that touch this chunk change its pixels
    ins = [x for x in v.get("inserts") or [] if near(x)]
    hol = [x for x in v.get("holds") or [] if near(x)]
    boards = {b["i"]: b for b in _boards_for(v, a, d)}
    for h in hol:   # a hold freezes the board as it was at the hold's start, which may be a board before this chunk's own
        for b in _boards_for(v, h["t0"], 0.01):
            boards.setdefault(b["i"], b)
    return {"geo": v["geo"], "headline": v["headline"], "boards": [boards[i] for i in sorted(boards)], "panels": {src or "": v["panels"].get(src or "")}, **({"motion": v["motion"]} if v.get("motion") else {}),
            **({"cutout": v["cutout"]} if v.get("cutout") else {}), **({"matte": v["matte"]} if v.get("cutout") and v.get("matte") else {}),
            **({"inserts": ins} if ins else {}), **({"holds": hol} if hol else {})}


# ================================================================================================ drawing
def _font_path(text: str) -> Optional[str]:
    from . import recording_finish as rf

    return rf.font_for(text)


def _static_layer(sv: Dict[str, Any], size: Tuple[int, int]) -> np.ndarray:
    """Everything that never moves, at the output size, RGB: the background, the soft shadows of the two cards, the headline."""
    from . import recording_finish as rf

    geo = sv["geo"]
    look = LOOKS.get(geo.get("look")) or LOOKS[DEFAULT_LOOK]
    W, H = size
    s = W / float(W_D)
    top, bot = np.array(look["bg_top"], np.float32), np.array(look["bg_bottom"], np.float32)
    ramp = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None, None]
    base = Image.fromarray(np.broadcast_to(top + (bot - top) * ramp, (H, W, 3)).clip(0, 255).astype(np.uint8))

    def shadow(r: Dict[str, int]) -> None:
        if r["w"] <= 0 or r["h"] <= 0:
            return
        blur, op, dy = SHADOW
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).rounded_rectangle([r["x"] * s, (r["y"] + dy) * s, (r["x"] + r["w"]) * s, (r["y"] + r["h"] + dy) * s], radius=CORNER * s, fill=int(255 * op))
        m = m.filter(ImageFilter.GaussianBlur(blur * s))
        base.paste(Image.new("RGB", (W, H), tuple(look["shadow"])), (0, 0), m)

    # R418: the recording panel is flush with the frame's edges (and a cut-out person stands straight on the ground, R360): no card and no shadow under it; the board's own card keeps its
    shadow(geo["board"])
    # the headline: the person's own words, left aligned in the band above both cards, two lines at most, with a short rule under it
    hl, ss = geo["headline"], 2
    text = sv["headline"]
    path = _font_path(text) if text else None
    if path:
        big = Image.new("RGBA", (int(hl["w"] * s * ss), int(hl["h"] * s * ss)), (0, 0, 0, 0))
        lines, f = rf.fit_text(text, path, 54 * s * ss, hl["w"] * s * ss * 0.98, 2, rf.is_rtl(text), 0.7, ellipsis=False)
        d = ImageDraw.Draw(big)
        lh = f.size * 1.14
        rule_h, rule_gap = 5 * s * ss, 10 * s * ss
        block = lh * len(lines) + rule_gap + rule_h
        y0 = max(0.0, (hl["h"] * s * ss - block) / 2.0)
        for k, ln in enumerate(lines):
            d.text((0, y0 + k * lh), ln, font=f, fill=(*look["headline"], 255))
        rule_y = y0 + lh * len(lines) + rule_gap
        d.rounded_rectangle([0, rule_y, 140 * s * ss, rule_y + rule_h], radius=3 * s * ss, fill=(*look["rule"], 255))
        small = big.resize((int(hl["w"] * s), int(hl["h"] * s)), Image.LANCZOS)
        base.paste(small, (int(hl["x"] * s), int(hl["y"] * s)), small)
    return np.asarray(base, dtype=np.uint8).copy()


def _corner_masks(w: int, h: int, r: int) -> List[Tuple[slice, slice, np.ndarray]]:
    """The four corner patches of a rounded rectangle: (rows, cols, alpha 0..1 of the card inside the patch)."""
    ss = 4
    m = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=r * ss, fill=255)
    a = np.asarray(m.resize((w, h), Image.LANCZOS), np.float32) / 255.0
    out = []
    for ys, xs in ((slice(0, r), slice(0, r)), (slice(0, r), slice(w - r, w)), (slice(h - r, h), slice(0, r)), (slice(h - r, h), slice(w - r, w))):
        out.append((ys, xs, a[ys, xs]))
    return out


def mask_png(path: str, w: int, h: int, r: int) -> None:
    """The panel's rounded-corner mask (8-bit grey), drawn with 4x supersampling."""
    ss = 4
    m = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=r * ss, fill=255)
    m.resize((w, h), Image.LANCZOS).save(path)


def _ease(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u * u * u * (u * (6 * u - 15) + 10)


class BoardTrack:
    """The board card's picture at any video time, as a pure function of the plan: the board in play drawn to its time, and for TRANSITION_S after a board starts the finished picture of the board before it
    fading into the new, still empty, sheet. At most two boards are in memory."""

    def __init__(self, boards: Sequence[Dict[str, Any]], region: Any, out_w: int, tip: bool = True, look: str = DEFAULT_LOOK):
        from .scenes.base import SceneCtx

        self.look = look if look in ("night", "neon") else "paper"   # R325: the boards are drawn in this look (paper = today's, nothing added to the props)
        self.tip = tip   # the marker's tip is drawn (always, in a render; a test that counts ink may leave it out)

        self.boards = list(boards)
        bd = region if isinstance(region, dict) else dataclasses.asdict(region)   # a Region (or its dict): where the board card sits, in design units
        self.s = out_w / float(W_D)
        self.w, self.h = int(round(bd["w"] * self.s)) // 2 * 2, int(round(bd["h"] * self.s)) // 2 * 2
        self.cw, self.ch = int(bd["w"]), int(bd["h"])   # the card in design units: every board is laid out for THIS card (engine/split_layout.fit_board)
        self._built: Dict[int, Tuple[Any, Any, Any]] = {}
        self.fits: Dict[int, Dict[str, Any]] = {}
        self._final: Dict[int, np.ndarray] = {}

    def _build(self, k: int) -> Tuple[Any, Any, Any]:
        from .scenes.elements import whiteboard as wbe

        got = self._built.get(k)
        if got is None:
            b = self.boards[k]
            if len(self._built) >= 2:
                self._built.pop(next(iter(self._built)))
            from . import split_layout
            from .scenes.base import SceneCtx

            props, bk, info = split_layout.fit_board(b["props"], self.cw, self.ch)
            if self.look != "paper":
                props = {**props, "look": self.look}
            self.fits[k] = {"k": bk, "clean": info["clean"], "problems": info["problems"]}
            ctx = SceneCtx(frame=BoardFrame("16:9", "1080p", None, None, None, None, self.cw, self.ch, split_layout.PAD, bk), captions=False)
            board, cam, geo, _ = wbe.build(props, max(2.0, float(b["t1"]) - float(b["t0"])), ctx, self.w, self.h, fit="board")
            got = (board, cam, geo)
            self._built[k] = got
        return got

    def _draw(self, k: int, local: float) -> np.ndarray:
        from .scenes.elements import whiteboard as wbe

        board, cam, geo = self._build(k)
        im = board.frame(local, wbe.full_view(cam.at(local), geo), (self.w, self.h), tip=self.tip)
        return np.asarray(im, dtype=np.uint8)

    def _last(self, k: int) -> np.ndarray:
        if k not in self._final:
            b = self.boards[k]
            self._final[k] = self._draw(k, max(2.0, float(b["t1"]) - float(b["t0"])) - 0.01).copy()   # a board that has finished: everything drawn, the pen away
            if len(self._final) > 2:
                self._final.pop(next(iter(self._final)))
        return self._final[k]

    def frame(self, t: float) -> np.ndarray:
        k = next((i for i, b in enumerate(self.boards) if b["t0"] - 1e-6 <= t < b["t1"] - 1e-6), len(self.boards) - 1)
        b = self.boards[k]
        local = max(0.0, t - float(b["t0"]))
        cur = self._draw(k, local)
        if local < TRANSITION_S and k > 0 and ("i" not in b or self.boards[k - 1].get("i") == b["i"] - 1):   # a chunk's own list carries the index of each board (the one before it is only there when it is adjacent)
            u = _ease(local / TRANSITION_S)
            prev = self._last(k - 1)
            return (prev.astype(np.float32) * (1.0 - u) + cur.astype(np.float32) * u + 0.5).astype(np.uint8)
        return cur


def panel_graph(props: Dict[str, Any], crop: Dict[str, Any], pw: int, ph: int, fps: int, label: str = "p0") -> str:
    """The graph from the source to the panel picture `[label]` of a Region (pw x ph, BT.709 limited): the WHOLE source frame scaled to the panel (R354: no crop, the panel has the recording's own shape), or, for a
    source of another shape, the whole picture over a blurred copy of itself. Any motion is the card's (segment_graph), never a crop."""
    from . import recording_render as rr

    if crop.get("mode") != "fill":
        return rr.picture_graph({**props, "fit": "fit"}, pw, ph, fps, label)
    tail = rr._sdr_chain(props.get("hdr")) if props.get("hdr") else ""
    opts = rr._scale_opts(props)
    box = crop.get("box")   # R383: a clip with flat static padding: only its live rectangle (never a face crop)
    cut = f"crop={int(box[2])}:{int(box[3])}:{int(box[0])}:{int(box[1])}," if isinstance(box, (list, tuple)) and len(box) == 4 else ""
    return f"[0:v]fps={fps}:start_time=0,{cut}scale={pw}:{ph}:flags=lanczos{opts}{tail}[{label}]"


MATTE_CHOKE = 0.08   # share of alpha (0..1) pulled out of the mask's low end: the fringe where the old background still shows through a soft edge is dropped, the rest is stretched back to 1


def matte_mask_graph(pw: int, ph: int, fps: int, seconds: float, in_label: str = "3:v", out_label: str = "mkm", choke: float = MATTE_CHOKE) -> str:
    """The graph from the person's alpha video (a grey H.264, span-aligned) to the panel-sized mask `[out_label]`: scaled to the panel with a soft filter, the choke, held on its last frame."""
    c = int(round(255 * max(0.0, min(0.5, choke))))
    lut = f",lut=y='clip((val-{c})*255/{255 - c},0,255)'" if c else ""
    return f"[{in_label}]fps={fps},scale={pw}:{ph}:flags=bicubic,format=gray{lut},tpad=stop_mode=clone:stop_duration={seconds + 1.0:.3f}[{out_label}]"


def matte_over(bg: np.ndarray, panel: np.ndarray, alpha: np.ndarray, xy: Tuple[int, int] = (0, 0), *, choke: float = MATTE_CHOKE, feather: float = 0.0) -> np.ndarray:
    """R344, the contract of the cut-out in pixels: lay the person's `panel` (RGB uint8 h x w x 3, the video frame at its OWN shape, never cropped) over `bg` (the board's background: black or the board look, RGB uint8) at `xy`
    through `alpha` (uint8 h x w, the mask frame), with a soft edge (`choke` then an optional Gaussian `feather` in px). -> a new RGB uint8 frame. The ffmpeg render (segment_graph with `matte`) does the same per frame; this
    is the reference the tests hold it to, and what any Python-side layer (a poster, a cover) calls."""
    out = bg.copy()
    h, w = panel.shape[:2]
    x, y = int(xy[0]), int(xy[1])
    x0, y0, x1, y1 = max(0, x), max(0, y), min(out.shape[1], x + w), min(out.shape[0], y + h)
    if x1 <= x0 or y1 <= y0:
        return out
    a = alpha.astype(np.float32) / 255.0
    if choke > 0:
        a = np.clip((a - choke) / (1.0 - choke), 0.0, 1.0)
    if feather > 0:
        a = np.asarray(Image.fromarray((a * 255 + 0.5).astype(np.uint8), mode="L").filter(ImageFilter.GaussianBlur(feather)), np.float32) / 255.0
    a = a[y0 - y:y1 - y, x0 - x:x1 - x, None]
    fg = panel[y0 - y:y1 - y, x0 - x:x1 - x].astype(np.float32)
    out[y0:y1, x0:x1] = (out[y0:y1, x0:x1].astype(np.float32) * (1.0 - a) + fg * a + 0.5).astype(np.uint8)
    return out


def panel_alpha(src: str, mode: str, *, start: float = 0.0, duration: Optional[float] = None, out: Optional[str] = None) -> str:
    """THE CONTRACT with the neon look: the person's mask for `src` -> the path of a grey H.264 video (frame-aligned with the span [start, start + duration) of `src`, working size, the picture's own shape).
    `mode` is the typed `edit.cutout`: "person" (segmentation model) or "key" (flat backdrop keyed). The caller deletes the file. Raises matting.MattingError (the caller keeps the plain panel)."""
    from . import matting

    path = out or tempfile.mkstemp(prefix="alpha_", suffix=".mp4")[1]
    matting.make_mask(src, path, mode, start=start, duration=duration)
    return path


def matte_for(sv: Dict[str, Any], source: str, start: float, seconds: float, tmp: str, crop: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """The cut-out of a split chunk: -> {"path": mask video, "despill": ffmpeg filter or "", "stats": ...} for the typed `cutout` of the view, or None when it is off or cannot be made (the plain rounded panel then)."""
    mode = sv.get("cutout")
    if mode not in ("key", "person"):
        return None
    from . import matting

    path = os.path.join(tmp, "alpha.mp4")
    try:
        stats = matting.make_mask(source, path, mode, start=start, duration=seconds + 0.1, **({"crop": crop} if crop and crop.get("box") else {}),   # R383: the mask has the panel's shape
                                  **({"v2": True} if mode == "person" and sv.get("matte") == "v2" else {}))   # R491: the plan step's decision (knob cutout_v2_on); absent = the env var CUTOUT_V2 or the mask of before
    except Exception as e:   # noqa: BLE001 - R374: ANY failure of the cut-out (MattingError or anything the model's runtime raised) keeps the plain rounded panel; the chunk is never lost to it
        log.warning("CUTOUT_UNAVAILABLE mode=%s reason=%s", mode, matting.reason_of(e))
        return None
    if stats.get("matte") == "v1_safety":   # R515: the v2 matte looked wrong on this chunk (a region v1 does not keep, a pale block, an area jump): v1's mask was used; the chunk's info and the video row say so
        log.warning("CUTOUT_SAFETY fallback=v1 start=%.2f why=%s suspect=%s", start, (stats.get("safety") or {}).get("why"), (stats.get("safety") or {}).get("suspect"))
    return {"path": path, "despill": matting.despill_chain(tuple(stats["color"])) if mode == "key" else "", "stats": stats}


def segment_graph(props: Dict[str, Any], crop: Dict[str, Any], panel_xy: Tuple[int, int, int, int], *, seconds: float, fade_at: Optional[float], tags: Dict[str, str], fps: int = 30,
                  anim: Optional[PanelAnim] = None, t0: float = 0.0, inserts: Sequence[Dict[str, Any]] = (), matte: Optional[Dict[str, Any]] = None,
                  anchor: Optional[str] = None, caps: Optional[Tuple[int, int, int, int]] = None) -> str:
    """The whole graph of a split chunk, ending in `[v]`. R418: `anchor` ("left" | "right", the panel's side) keeps the breathing card on the frame's bottom edge and its outer side edge (it never floats); None centres it
    on its place as before. `caps` = (W, H, y, band_h) in output pixels: input 1 is then the STACKED frames of `layer_frames(stacked=True)` (the frame, then the caption band as RGB, then its alpha) and the
    band is laid over the finished picture at row y, so the captions overlay the recording. Inputs: 0 the original, 1 the raw RGB frames of everything but the recording, 2 the panel's corner mask, and (R344, only with `matte`) 3 the person's alpha
    video: then the panel is the person cut out (no rounded card), its alpha is that mask, over the board's ground."""
    from . import recording_render as rr

    px, py, pw, ph = panel_xy
    g = [panel_graph(props, crop, pw, ph, fps, "q0" if matte else "p0")]
    mk_in = "[2:v]"
    if matte:
        g.append(f"[q0]{matte['despill']}[p0]" if matte.get("despill") else "[q0]null[p0]")
        g.append(matte_mask_graph(pw, ph, fps, seconds, "3:v", "mkm", choke=float(matte.get("choke", MATTE_CHOKE))))
        mk_in = "[mkm]"
    g += [f"[p0]tpad=stop_mode=clone:stop_duration={seconds + 1.0:.3f},format=yuv420p[p1]",
          f"[p1]{mk_in}alphamerge[pan0]" if not inserts else
          f"color=c=white:s=16x16:r={fps},format=gray,geq=lum='255*{panel_factor_expr(inserts, t0)}',scale={pw}:{ph}:flags=bilinear,format=gray[fac];"
          f"{mk_in}format=gray[mk];[mk][fac]blend=all_expr='A*B/255':shortest=1[mk2];[p1][mk2]alphamerge[pan0]",
          "[1:v]scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p[base]" if not caps else
          f"[1:v]split=3[s0][s1][s2];[s0]crop={caps[0]}:{caps[1]}:0:0,scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p[base];"
          f"[s1]crop={caps[0]}:{caps[3]}:0:{caps[1]},scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p[cc];"
          f"[s2]crop={caps[0]}:{caps[3]}:0:{caps[1] + caps[3]},scale=in_range=full:out_range=full,format=gray[ca];[cc][ca]alphamerge[capband]"]
    if anim and anim.zoom > 0:   # R354: the whole card (picture and rounded corners) breathes a little, centred on its place; nothing inside it is cropped
        sc = anim.expr(t0)
        g.append(f"[pan0]scale=w='trunc({pw}*{sc}/2)*2':h='trunc({ph}*{sc}/2)*2':eval=frame:flags=bicubic[pan]")
        ox = f"'{px}+({pw}-overlay_w)/2'" if anchor not in ("left", "right") else (f"{px}" if anchor == "left" else f"'{px + pw}-overlay_w'")   # R418: anchored to the frame's side edge ...
        oy = f"'{py}+({ph}-overlay_h)/2'" if anchor not in ("left", "right") else f"'{py + ph}-overlay_h'"                                       # ... and its bottom edge
        g.append(f"[base][pan]overlay=x={ox}:y={oy}:format=yuv420:eof_action=pass[ov]")
    else:
        g.append("[pan0]null[pan]")
        g.append(f"[base][pan]overlay=x={px}:y={py}:format=yuv420:eof_action=pass[ov]")
    cur = "ov"
    if caps:   # the captions over the picture (the panel and the board are under them)
        g.append(f"[{cur}][capband]overlay=x=0:y={int(caps[2])}:format=yuv420:eof_action=pass[ovc]")
        cur = "ovc"
    if fade_at is not None:
        g.append(f"[{cur}]fade=t=out:st={max(0.0, fade_at):.3f}:d={rr.OUTRO_FADE_S}[faded]")
        cur = "faded"
    g.append(f"[{cur}]setsar=0,setparams=range={tags['range']}:color_primaries={tags['color_primaries']}:color_trc={tags['color_trc']}:colorspace={tags['colorspace']},format=yuv420p[v]")
    return ";".join(g)


def _blend_band(buf: np.ndarray, band: bytes, y: int, w: int, h: int) -> None:
    a = np.frombuffer(band, dtype=np.uint8).reshape(h, w, 4)
    if not a[..., 3].any():
        return
    alpha = a[..., 3:4].astype(np.float32) / 255.0
    reg = buf[y:y + h]
    reg[...] = (reg.astype(np.float32) * (1.0 - alpha) + a[..., :3].astype(np.float32) * alpha + 0.5).astype(np.uint8)


def insert_region() -> Dict[str, int]:
    """Where a full-frame insert's sketchboard card sits: the margins of the frame, the frame's usable height (the headline and the panel are gone for its seconds)."""
    return {"x": MARGIN_X, "y": PANEL_TOP, "w": W_D - 2 * MARGIN_X, "h": BOTTOM - PANEL_TOP}


def insert_weight(x: Dict[str, Any], t: float) -> float:
    """How much of an insert is on screen at video time t: 0 outside, ramps up and down over INSERT_FADE_S, 1 between. The panel's opacity is 1 minus this (the crossfade)."""
    return max(0.0, min(1.0, (t - float(x["t0"])) / INSERT_FADE_S, (float(x["t1"]) - t) / INSERT_FADE_S))


def panel_factor_expr(inserts: Sequence[Dict[str, Any]], t0: float) -> str:
    """The same weight as an ffmpeg expression (the variable `T` of geq is the chunk's own clock; `t0` is its place in the video), as the panel's opacity: 1 - max over the inserts."""
    tv = f"(T+{t0:.6f})"
    ws = [f"max(0,min(1,min(({tv}-{float(x['t0']):.4f})/{INSERT_FADE_S},({float(x['t1']):.4f}-{tv})/{INSERT_FADE_S})))" for x in inserts]
    return f"(1-{ws[0] if len(ws) == 1 else 'max(' + ','.join(ws) + ')'})"


def caption_strip(ct: Dict[str, Any], size: Tuple[int, int], f0: int, draft: bool) -> Any:
    """R418: the caption strip of a split chunk (None when the plan has no captions): the band of the panel's column, in the lower third, drawn by the engine's own caption drawer."""
    from . import recording_render as rr

    sv = ct["split"]
    geo = sv["geo"]
    fps = int(ct.get("fps") or rr.FPS)
    pages = ((ct.get("recording") or {}).get("captions") or {}).get("pages") or []
    if not (pages and geo.get("captions")):
        return None
    return rr.CaptionStrip(ct, pages, size, t0=float(ct.get("t0") or 0.0) + f0 / float(fps), draft=draft,
                           frame=caption_frame(geo["side"], float(geo.get("aspect") or 9.0 / 16.0), float(geo.get("scale") or 1.0)))


def layer_frames(ct: Dict[str, Any], size: Tuple[int, int], f0: int, f1: int, draft: bool, *, stacked: bool = False) -> Iterator[bytes]:
    """The raw RGB frames of everything that is not the recording for frames [f0, f1) of the chunk: the static layer and the board card (rounded).
    The captions go ABOVE the recording (R418: they overlay the picture), which ffmpeg lays on the frame, so they cannot be part of the frame: with `stacked` each yielded frame is the W x H frame followed by
    the caption band as W x band_h RGB rows and then its alpha as W x band_h grey-as-RGB rows (nothing but the frame when the plan has no captions); without it (a caller that composes the recording
    itself, scripts/neon_look_stills.py) the band is blended into the frame, as before."""
    from . import recording_render as rr

    sv = ct["split"]
    geo = sv["geo"]
    W, H = size
    s = W / float(W_D)
    fps = int(ct.get("fps") or rr.FPS)
    static = _static_layer(sv, size)
    bd = geo["board"]
    track = BoardTrack(sv["boards"], geo["board"], W, look=geo.get("look") or DEFAULT_LOOK)
    holds = sv.get("holds") or []
    inserts = sv.get("inserts") or []
    ins_tracks = [BoardTrack([{"t0": x["t0"], "t1": x["t1"], "props": x["props"]}], insert_region(), W, look=geo.get("look") or DEFAULT_LOOK) for x in inserts]
    ins_corners = [_corner_masks(t.w, t.h, max(2, int(round(CORNER * s)))) for t in ins_tracks]
    ix, iy = int(round(insert_region()["x"] * s)), int(round(insert_region()["y"] * s))
    ins_static = _static_layer({"geo": {**geo, "panel": {"x": 0, "y": 0, "w": 0, "h": 0}, "board": insert_region()}, "headline": ""}, size) if inserts else None   # no headline, no panel shadow: the board has the frame
    bx, by = int(round(bd["x"] * s)), int(round(bd["y"] * s))
    r = max(2, int(round(CORNER * s)))
    corners = _corner_masks(track.w, track.h, r)
    strip = caption_strip(ct, size, f0, draft)
    t_base = float(ct.get("t0") or 0.0)
    zero_band = bytes(strip.w * strip.h * 3) if strip is not None and stacked else b""
    for n in range(f0, f1):
        t = t_base + n / float(fps)
        buf = static.copy()
        tb = next((float(h["t0"]) for h in holds if h["t0"] - 1e-6 <= t < h["t1"] - 1e-6), t)   # a board hold: the card keeps the picture it had when the hold began
        bim = track.frame(tb).copy()
        for ys, xs, a in corners:
            under = buf[by + ys.start:by + ys.stop, bx + xs.start:bx + xs.stop].astype(np.float32)
            bim[ys, xs] = (under * (1.0 - a[..., None]) + bim[ys, xs].astype(np.float32) * a[..., None] + 0.5).astype(np.uint8)
        buf[by:by + track.h, bx:bx + track.w] = bim
        if strip is not None and not stacked and strip.state(t) is not None:
            _blend_band(buf, strip.frame_bytes(n - f0), strip.y, strip.w, strip.h)
        for x, tr, cm in zip(inserts, ins_tracks, ins_corners):   # an insert: the sketchboard full-frame, crossfaded over everything that is not the recording (the panel fades out in the same ramp, in the graph)
            w = insert_weight(x, t)
            if w > 0.0:
                im = tr.frame(t).copy()
                for ys, xs, a in cm:
                    under = ins_static[iy + ys.start:iy + ys.stop, ix + xs.start:ix + xs.stop].astype(np.float32)
                    im[ys, xs] = (under * (1.0 - a[..., None]) + im[ys, xs].astype(np.float32) * a[..., None] + 0.5).astype(np.uint8)
                full = ins_static.copy()
                full[iy:iy + tr.h, ix:ix + tr.w] = im
                buf = (buf.astype(np.float32) * (1.0 - w) + full.astype(np.float32) * w + 0.5).astype(np.uint8)
        if not stacked or strip is None:
            yield buf.tobytes()
            continue
        band = zero_band + zero_band
        if strip.state(t) is not None:   # the caption band over the recording: RGB rows, then its alpha (faded with an insert's crossfade, as the captions were before)
            a = np.frombuffer(strip.frame_bytes(n - f0), dtype=np.uint8).reshape(strip.h, strip.w, 4)
            keep = 1.0 - max([insert_weight(x, t) for x in inserts] or [0.0])
            alpha = a[..., 3] if keep >= 1.0 else (a[..., 3].astype(np.float32) * keep + 0.5).astype(np.uint8)
            band = np.ascontiguousarray(a[..., :3]).tobytes() + np.repeat(alpha[..., None], 3, axis=2).tobytes()
        yield buf.tobytes() + band


def render_chunk(ct: Dict[str, Any], f0: int, f1: int, out_path: str, *, source: str, draft: bool = False) -> Dict[str, Any]:
    """One split chunk -> an MPEG-TS segment with the encoder arguments of every other segment (recording_render.render_chunk's hook for a plan with a split layout). `source`: where ffmpeg reads the original."""
    from . import recording_render as rr

    sc = ct["scenes"][0]
    props = dict(sc["props"])
    n_all = int(props["frames"])
    f0, f1 = max(0, int(f0)), min(int(f1), n_all)
    if f1 <= f0:
        raise rr.RecordingError("empty frame range")
    fps = int(ct.get("fps") or rr.FPS)
    if (f0, f1) != (0, n_all):
        props.update({"src_start": float(props["src_start"]) + f0 / float(fps), "frames": f1 - f0})
    size = rr.out_size_of(ct, draft)
    sv = ct["split"]
    s = size[0] / float(W_D)
    px, py, pw, ph = Region.of(sv["geo"]["panel"]).scaled(s)
    py = size[1] - ph                                           # R418: flush with the frame's bottom edge at EVERY output size (the even-pixel rounding of a scaled region must not leave a row of ground under it) ...
    px = size[0] - pw if sv["geo"].get("side") == "right" else 0   # ... and with its outer side edge
    crop = sv["panels"].get(sc["props"]["src"]) or {"mode": "fit"}
    fade_at = None
    if ct.get("outro"):
        fade_at = (n_all - f0) / float(fps) - rr.OUTRO_FADE_S
        if fade_at >= (f1 - f0) / float(fps):
            fade_at = None
    n = f1 - f0
    enc = media.encode_settings(size[0], size[1], draft)
    with tempfile.TemporaryDirectory() as tmp:
        mask = os.path.join(tmp, "mask.png")
        mask_png(mask, pw, ph, 0)   # R418: the panel is flush with the frame's edges: square corners
        strip = caption_strip(ct, size, f0, draft)   # R418: the captions go over the picture, in a band laid on top by the graph
        matte = matte_for(sv, source, float(props["src_start"]), n / float(fps), tmp, crop)   # R344: this chunk's own span of the person's alpha (None = off, or it could not be made: the plain panel)
        from . import soften   # R392: "Soften skin": a softened copy of this span of the recording replaces the original as the picture's source (fail-soft: the plain recording)
        sof = soften.prepare(ct, props, source, n, fps, tmp, matte["path"] if matte and not (crop and crop.get("box")) else None, draft, crop)   # (the matte is the person's own shape; a padding-cropped mask has the content's shape: skin blobs then)
        src_in, props_in, crop_in = (sof["source"], sof["props"], sof.get("crop") or crop) if sof and sof.get("source") else (source, props, crop)   # R400: the crop is remapped to the copy's size
        cmd = [media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", *rr.input_args(src_in), "-ss", f"{float(props_in['src_start']):.6f}", "-i", src_in,
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1] + (2 * strip.h if strip is not None else 0)}", "-r", str(fps), "-i", "pipe:0",
               "-loop", "1", "-framerate", str(fps), "-t", f"{n / float(fps) + 2.0:.3f}", "-i", mask,
               *(["-i", matte["path"]] if matte else []),
               "-filter_complex", segment_graph(props_in, crop_in, (px, py, pw, ph), seconds=n / float(fps), fade_at=fade_at, tags=rr.reference_tags(), fps=fps, anim=PanelAnim.of(sv.get("motion")),
                                          t0=float(ct.get("t0") or 0.0) + f0 / float(fps), inserts=sv.get("inserts") or (), matte=matte,
                                          anchor=sv["geo"].get("side"), caps=(size[0], size[1], strip.y, strip.h) if strip is not None else None),
               "-map", "[v]", "-an", "-sn", "-dn", "-frames:v", str(n),
               *media.segment_encoder_args(gop=fps * 2, crf=enc["crf"], preset=enc["preset"], extra=enc["extra"], start_time=0.0), out_path]
        rr._run(cmd, layer_frames(ct, size, f0, f1, draft, stacked=True))
    return {"frames": n, "split": True, **({"cutout": matte["stats"]["mode"]} if matte else {}), **matte_trace(matte), **((sof or {}).get("info") or {})}


def matte_trace(matte: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """R515: the chunk's render info about the v2 matte: {"cutout_matte": "v2" | "v1_safety", "cutout_safety": why} (nothing for v1 or no cut-out); finalize writes it on the video row."""
    st = (matte or {}).get("stats") or {}
    if st.get("matte") not in ("v2", "v1_safety"):
        return {}
    return {"cutout_matte": st["matte"], **({"cutout_safety": str((st.get("safety") or {}).get("why") or "")[:40]} if st["matte"] == "v1_safety" else {})}
