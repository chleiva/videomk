"""The timeline validator: every rule code enforces on a timeline, whoever wrote it (a model or a script). Pure.

`validate(timeline, quote=None)` returns a list of Problem (level "error" blocks the render, "warn" is told to the agent and kept in the plan notes). Each problem has a stable code, a path into the
timeline and a plain message the agent can act on. The agent never sees a raw exception: it sees these.
"""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from . import geometry as geo
from .schema import ANIM_KEYS, KINDS, Clip, Timeline

MAX_DURATION_S = 720.0           # the product's longest video
MIN_DURATION_S = 1.0
MIN_CLIP_S = 0.2
MAX_TRACKS = 12
MAX_CLIPS = 400
MAX_BOARD_ITEMS = 10             # per board clip (one page of the sketchboard); more means a new page
MAX_BOARD_CLIP_S = 45.0
ZOOM_RANGE = (1.0, 1.6)
ROTATE_MAX_DEG = 6.0
PAN_MAX = 0.12
SPEED_RANGE = (0.5, 2.0)
MAX_GRAPHICS_AT_ONCE = 2         # titles, lower thirds and stickers at the same moment (one graphic at a time is the rule of thumb; two is the cap)
TITLE_MAX_CHARS = 60
GAP_S = 0.07                     # a gap of more than two frames in what must be covered
VOICE_MIN_GAIN_DB = -3.0
MUSIC_MAX_GAIN_DB = -18.0
MUSIC_DUCKED_MAX_GAIN_DB = -12.0
EPS = 1e-6


@dataclass
class Problem:
    code: str
    path: str
    message: str
    level: str = "error"

    def as_dict(self) -> Dict[str, str]:
        return {"code": self.code, "path": self.path, "message": self.message, "level": self.level}


def errors(problems: Sequence[Problem]) -> List[Problem]:
    return [p for p in problems if p.level == "error"]


def _union_gaps(wins: Sequence[Any], lo: float, hi: float) -> List[Any]:
    """Parts of [lo, hi] that no (t0, t1) window covers."""
    gaps, cur = [], lo
    for a, b in sorted(wins):
        if a > cur + GAP_S:
            gaps.append((cur, min(a, hi)))
        cur = max(cur, b)
    if cur < hi - GAP_S:
        gaps.append((cur, hi))
    return [g for g in gaps if g[1] - g[0] > GAP_S]


def _fmt(x: float) -> str:
    return f"{x:.2f}s"


def validate(tl: Timeline, quote: Optional[Dict[str, Any]] = None) -> List[Problem]:
    P: List[Problem] = []

    def err(code: str, path: str, msg: str, level: str = "error") -> None:
        P.append(Problem(code, path, msg, level))

    if tl.version != 1:
        err("version", "version", f"version {tl.version} is not supported (1)")
    if tl.aspect not in geo.ASPECTS:
        err("aspect", "aspect", f"aspect {tl.aspect!r} is not one of {geo.ASPECTS}")
        return P
    if tl.fps != geo.FPS:
        err("fps", "fps", f"the render grid is {geo.FPS} fps")
    if tl.layout not in geo.LAYOUTS:
        err("layout", "layout", f"layout {tl.layout!r} is not one of {sorted(geo.LAYOUTS)}")
        return P
    if not (MIN_DURATION_S <= tl.duration <= MAX_DURATION_S + 1.0):
        err("duration", "duration", f"duration {tl.duration:.2f}s is outside {MIN_DURATION_S:.0f} to {MAX_DURATION_S:.0f} seconds")
    if len(tl.tracks) > MAX_TRACKS:
        err("too_many_tracks", "tracks", f"{len(tl.tracks)} tracks, at most {MAX_TRACKS}")
    all_clips = tl.clips()
    if len(all_clips) > MAX_CLIPS:
        err("too_many_clips", "tracks", f"{len(all_clips)} clips, at most {MAX_CLIPS}")
    regs = geo.regions(tl.layout, tl.aspect, tl.share, tl.gutter)
    safe = geo.safe_rect(tl.aspect)
    seen_ids: Dict[str, str] = {}
    for ti, tr in enumerate(tl.tracks):
        for ci, c in enumerate(tr.clips):
            path = f"tracks[{ti}].clips[{ci}] ({c.id})"
            if c.id in seen_ids:
                err("duplicate_id", path, f"clip id {c.id!r} is used twice")
            seen_ids[c.id] = path
            if KINDS[c.kind]["track"] != tr.kind:
                err("wrong_track", path, f"a {c.kind} clip belongs on a {KINDS[c.kind]['track']} track, not on a {tr.kind} track")
            _clip(tl, c, path, regs, safe, err)

    # coverage: what is on screen at every moment (media, pictures, charts): a gap is black frames
    shown = [(c.t0, c.t1) for c in all_clips if KINDS[c.kind]["track"] == "video"]
    boards = [(c.t0, c.t1) for c in all_clips if c.kind == "board"]
    if tl.duration >= MIN_DURATION_S and not shown and not boards:
        err("empty", "tracks", "nothing is shown: no media, picture, chart or board clip")
    elif shown or boards:
        for a, b in _union_gaps(shown + boards, 0.0, tl.duration):
            err("gap", "tracks", f"nothing is shown from {_fmt(a)} to {_fmt(b)}")
    # per region: collisions (same z overlapping) and empty regions
    by_region: Dict[str, List[Clip]] = {}
    for c in all_clips:
        if KINDS[c.kind]["track"] in ("video", "board") and isinstance(c.region, str):
            by_region.setdefault(c.region, []).append(c)
    for rname, cs in by_region.items():
        cs = sorted(cs, key=lambda x: (x.t0, x.z))
        for i, a in enumerate(cs):
            for b in cs[i + 1:]:
                if b.t0 >= a.t1 - EPS:
                    break
                if a.z == b.z:
                    err("collision", f"region {rname}", f"clips {a.id} and {b.id} overlap from {_fmt(b.t0)} to {_fmt(min(a.t1, b.t1))} in region {rname!r} at the same layer")
    if tl.layout != "full":
        for rname in regs:
            cs = by_region.get(rname, [])
            if rname == "pip":
                continue
            gaps = _union_gaps([(c.t0, c.t1) for c in cs], 0.0, tl.duration)
            if gaps and sum(b - a for a, b in gaps) > 0.5:
                err("region_empty", f"region {rname}", f"region {rname!r} is empty for {sum(b - a for a, b in gaps):.1f}s of the video (the background shows)", "warn")
    # graphics at once
    gfx = [c for c in all_clips if c.kind in ("title", "lower_third", "sticker")]
    for c in gfx:
        n = sum(1 for o in gfx if o.t0 < c.t1 - EPS and c.t0 < o.t1 - EPS)
        if n > MAX_GRAPHICS_AT_ONCE:
            err("too_many_graphics", f"clip {c.id}", f"{n} titles, lower thirds or stickers are on screen together at {_fmt(c.t0)} (at most {MAX_GRAPHICS_AT_ONCE})")
            break
    _audio(tl, all_clips, err)
    if quote:
        _quote(tl, quote, err)
    return P


def _region_rect(tl: Timeline, c: Clip, regs: Dict[str, geo.Rect]) -> Optional[geo.Rect]:
    if isinstance(c.region, str):
        return regs.get(c.region) if c.region != "full" or "full" in regs else geo.FULL
    x, y, w, h = c.region
    return geo.Rect(x, y, w, h)


def _clip(tl: Timeline, c: Clip, path: str, regs: Dict[str, geo.Rect], safe: geo.Rect, err: Any) -> None:
    if not (c.t0 >= -EPS and c.t1 <= tl.duration + 0.05 and c.t1 - c.t0 >= MIN_CLIP_S - EPS):
        err("clip_time", path, f"{c.kind} clip window {_fmt(c.t0)} to {_fmt(c.t1)} is outside the video (0 to {_fmt(tl.duration)}) or shorter than {MIN_CLIP_S}s")
    rect = _region_rect(tl, c, regs)
    if rect is None:
        err("unknown_region", path, f"region {c.region!r} does not exist in layout {tl.layout!r}; the regions are {sorted(regs)}")
    elif not isinstance(c.region, str) and not rect.inside(geo.FULL):
        err("region_outside_frame", path, "the rectangle is not inside the frame")
    if rect is not None and KINDS[c.kind]["track"] in ("video", "board") and geo.panel_too_small(rect, tl.aspect):
        err("panel_too_small", path, f"region {c.region!r} is under {geo.MIN_PANEL_PX}px on a side in {tl.aspect}: use another layout (stacked panels in a tall frame)")
    if rect is not None and KINDS[c.kind]["track"] == "overlay" and not isinstance(c.region, str) and not rect.inside(safe):
        err("outside_safe_area", path, f"the {c.kind} is outside the safe area of {tl.aspect} (it would sit under a platform bar or be cut off)")
    # source window
    if c.kind in ("media", "voice", "music", "sfx", "picture") and c.src:
        s = tl.sources.get(c.src)
        if s is None:
            err("unknown_source", path, f"source {c.src!r} is not in the timeline's sources {sorted(tl.sources)}")
        else:
            if c.kind == "media" and s.kind == "audio":
                err("wrong_source_kind", path, f"media clip {c.id} uses an audio-only source")
            if not (SPEED_RANGE[0] - EPS <= c.speed <= SPEED_RANGE[1] + EPS):
                err("speed", path, f"speed {c.speed} is outside {SPEED_RANGE}")
            if s.kind in ("video", "audio") and (c.src_in < -EPS or c.src_out() > s.duration + 0.1):
                err("source_window", path, f"source window {_fmt(c.src_in)} to {_fmt(c.src_out())} is outside source {c.src!r} (0 to {_fmt(s.duration)})")
            if c.audio.get("keep") and not s.has_audio:
                err("no_audio_in_source", path, f"audio is kept from {c.src!r}, which has no sound")
    elif c.kind in ("media", "voice", "music", "sfx") and not c.src and not (c.kind == "music" and c.props.get("mood")):
        err("missing_source", path, f"{c.kind} clip {c.id} names no source")
    # animation
    a = c.anim or {}
    z = a.get("zoom")
    if z and not all(ZOOM_RANGE[0] - EPS <= v <= ZOOM_RANGE[1] + EPS for v in z):
        err("zoom_range", path, f"zoom {z} is outside {ZOOM_RANGE}")
    r = a.get("rotate")
    if r and not all(abs(v) <= ROTATE_MAX_DEG + EPS for v in r):
        err("rotate_range", path, f"rotation {r} degrees is beyond {ROTATE_MAX_DEG}")
    p = a.get("pan")
    if p and not all(abs(v) <= PAN_MAX + EPS for pt in p for v in pt):
        err("pan_range", path, f"pan {p} is beyond {PAN_MAX} of the panel")
    if r and rect is not None and c.kind in ("media", "picture"):
        pw, ph = rect.w * geo.BASE[tl.aspect][0], rect.h * geo.BASE[tl.aspect][1]
        need = geo.cover_zoom(pw, ph, max(abs(v) for v in r))
        zmin = min(z) if z else 1.0
        if zmin < need - 0.003:
            err("corners_exposed", path, f"a rotation of {max(abs(v) for v in r):.1f} degrees in a {int(pw)}x{int(ph)} panel needs a zoom of at least {need:.3f} so the corners stay filled; the animation starts at {zmin:.3f}")
    # board
    if c.kind == "board":
        items = c.props.get("items") or []
        if not items:
            err("board_empty", path, "a board clip needs items")
        if len(items) > MAX_BOARD_ITEMS:
            err("board_too_many_items", path, f"{len(items)} items on one board page, at most {MAX_BOARD_ITEMS}: start a new page")
        if c.t1 - c.t0 > MAX_BOARD_CLIP_S:
            err("board_page_too_long", path, f"one board page runs {c.t1 - c.t0:.0f}s, at most {MAX_BOARD_CLIP_S:.0f}s: start a new page", "warn")
        ids = [i["id"] for i in items]
        if len(set(ids)) != len(ids):
            err("board_duplicate_item", path, "two board items share an id")
        last = -1.0
        for it in items:
            if not it["text"] and it["kind"] in ("heading", "label", "number"):
                err("board_item_text", path, f"item {it['id']} has no text")
            if not (c.t0 - 0.05 <= it["say_t"] <= c.t1 + 0.05):
                err("board_item_time", path, f"item {it['id']} is drawn at {_fmt(it['say_t'])}, outside its page ({_fmt(c.t0)} to {_fmt(c.t1)})")
            if it["say_t"] < last - EPS:
                err("board_item_order", path, f"item {it['id']} is drawn before the item before it: keep the items in the order they are said")
            last = max(last, it["say_t"])
            at = it.get("at")
            if at and not (0 <= at[0] <= 1 and 0 <= at[1] <= 1):
                err("board_item_place", path, f"item {it['id']} is placed outside its panel")
            if it.get("to") and it["to"] not in ids:
                err("board_arrow_target", path, f"arrow {it['id']} points at {it['to']!r}, which is not on this page")
        if rect is not None:
            _board_layout(tl, c, rect, path, err)
    # overlay text
    if c.kind in ("title", "lower_third"):
        t = c.props.get("text", "")
        if not t:
            err("overlay_text", path, f"a {c.kind} needs text")
        if len(t) > TITLE_MAX_CHARS:
            err("overlay_too_long", path, f"the text is {len(t)} characters, at most {TITLE_MAX_CHARS} (it must fit on one or two lines)")


BOARD_FONT = {"heading": 0.10, "label": 0.07, "number": 0.07}   # share of the panel height: the same numbers the board renderer uses (render_local.BoardPanel)
CHAR_W = 0.56                                                    # average glyph width as a share of the font size (a sans bold face)


def _board_boxes(items: Sequence[Dict[str, Any]], pw: float, ph: float) -> List[Any]:
    out = []
    for it in items:
        if it["kind"] in BOARD_FONT and it.get("at"):
            size = BOARD_FONT[it["kind"]] * ph
            x, y = it["at"][0] * pw, it["at"][1] * ph
            out.append((it["id"], x, y, x + max(1, len(it["text"])) * CHAR_W * size, y + size * 1.5))
    return out


def _board_layout(tl: Timeline, c: Clip, rect: geo.Rect, path: str, err: Any) -> None:
    """Two text items drawn on top of each other, or text past the panel edge: what the self-check would see in a still, found without rendering one."""
    pw, ph = rect.w * geo.BASE[tl.aspect][0], rect.h * geo.BASE[tl.aspect][1]
    boxes = _board_boxes(c.props.get("items") or [], pw, ph)
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            if a[1] < b[3] and b[1] < a[3] and a[2] < b[4] - 2 and b[2] < a[4] - 2:
                err("board_overlap", path, f"items {a[0]} and {b[0]} are drawn on top of each other: fewer items on this page, shorter text, or a new page", "error")
                return
    for bid, x0, y0, x1, y1 in boxes:
        if x1 > pw * 0.98 or y1 > ph * 1.0:
            err("board_text_overflow", path, f"item {bid} runs past the edge of its panel (the renderer will shrink the text)", "warn")


def _audio(tl: Timeline, clips: Sequence[Clip], err: Any) -> None:
    pol = tl.audio_policy or {}
    vs = pol.get("voice_source") or ""
    voice = []
    if pol.get("keep_own_voice"):
        s = tl.sources.get(vs)
        if s is None or not s.has_audio:
            err("voice_source", "audio_policy", "the person's own voice is to be kept but the voice source is missing or has no sound")
            return
        for c in clips:
            if c.src != vs:
                continue
            if c.kind == "voice" or (c.kind == "media" and c.audio.get("keep")):
                voice.append(c)
                if abs(c.speed - 1.0) > 1e-6:
                    err("voice_speed", f"clip {c.id}", "the person's own voice would change speed; own voice is kept at normal speed")
                if (c.audio.get("gain_db") or 0.0) < VOICE_MIN_GAIN_DB:
                    err("voice_quiet", f"clip {c.id}", f"the person's own voice is lowered by {-(c.audio.get('gain_db') or 0.0):.0f} dB; at most {-VOICE_MIN_GAIN_DB:.0f} dB")
        for a, b in _union_gaps([(c.t0, c.t1) for c in voice], 0.0, tl.duration):
            err("voice_gap", "audio_policy", f"the person's own voice is missing from {_fmt(a)} to {_fmt(b)}")
        # the voice must be in step with its picture: a kept voice clip's source time must be the same as the output time shifted by one constant per chunk of the person's recording; sync is the renderer's
        # job, but a speed change on the picture of the voice source is caught above.
    has_voice = bool(voice) or any(c.kind == "media" and c.audio.get("keep") for c in clips)
    for c in clips:
        if c.kind != "music":
            continue
        g = c.audio.get("gain_db")
        g = -20.0 if g is None else g
        if g > -6.0:
            err("music_loud", f"clip {c.id}", f"music at {g:.0f} dB would cover speech")
        elif has_voice and c.audio.get("duck_under") != "voice" and g > MUSIC_MAX_GAIN_DB:
            err("music_over_voice", f"clip {c.id}", f"music at {g:.0f} dB under a voice must be at most {MUSIC_MAX_GAIN_DB:.0f} dB, or ducked under the voice (then at most {MUSIC_DUCKED_MAX_GAIN_DB:.0f} dB)")
        elif has_voice and c.audio.get("duck_under") == "voice" and g > MUSIC_DUCKED_MAX_GAIN_DB:
            err("music_over_voice", f"clip {c.id}", f"ducked music must be at most {MUSIC_DUCKED_MAX_GAIN_DB:.0f} dB")


def _quote(tl: Timeline, quote: Dict[str, Any], err: Any) -> None:
    mx = quote.get("max_s")
    if mx is not None and tl.duration > float(mx) + 1.0:
        err("over_quoted_length", "duration", f"the video runs {tl.duration:.1f}s; the length that was quoted allows {float(mx):.1f}s")
    cr = quote.get("credits")
    if cr is not None:
        from . import credits as cr_mod
        got = cr_mod.units(tl)["units"]
        if got > int(cr):
            err("over_quoted_credits", "tracks", f"this plan costs {got} units; the quote allows {int(cr)}: remove paid elements or shorten it")
