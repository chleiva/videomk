"""Timeline v1: the ONE contract between the planning agent and the renderer. Pure data, JSON in and out.

    Timeline  version, aspect, resolution, fps, duration, layout (+ share), background, audio policy, sources, tracks
    Source    a media file the timeline may use (video, audio, image) with the facts a renderer needs (size, rotation, duration, sound)
    Track     one lane: kind video | board | overlay | audio, an ordered list of clips
    Clip      kind, region (a layout region name or a rectangle), output window [t0, t1), source window (src, src_in, speed), z order, transform animation, kind-specific props, audio settings

Clip kinds (what each needs in `props`): see KINDS. Times are seconds of OUTPUT time on the 30 fps grid; the validator checks the grid. `from_dict` is the only way a model's output enters: it keeps known keys
and types, clamps nothing silently that the validator can judge, and never keeps free-form values it does not know (`clean`).
"""
import copy
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .geometry import ASPECTS, FPS, RESOLUTIONS

VERSION = 1
TRACK_KINDS = ("video", "board", "overlay", "audio")
KINDS: Dict[str, Dict[str, Any]] = {
    "media": {"track": "video", "props": ("fit",), "doc": "a video or image clip placed in a region; src window and speed; own audio kept or muted"},
    "board": {"track": "board", "props": ("items", "page"), "doc": "sketchboard panel: items drawn in step with output times (the word that names them)"},
    "title": {"track": "overlay", "props": ("text", "position", "size"), "doc": "a headline over the picture"},
    "lower_third": {"track": "overlay", "props": ("text", "subtext", "position"), "doc": "name and role strip"},
    "captions": {"track": "overlay", "props": ("language", "style", "source"), "doc": "subtitles from the speech words (style: plain | word_highlight)"},
    "picture": {"track": "video", "props": ("query", "asset", "fit"), "doc": "a still picture (stock, generated or the person's own)"},
    "chart": {"track": "video", "props": ("spec",), "doc": "a chart drawn from data"},
    "sticker": {"track": "overlay", "props": ("asset", "text"), "doc": "a small drawing or emoji-like mark"},
    "voice": {"track": "audio", "props": (), "doc": "the person's own voice from a source (kept)"},
    "music": {"track": "audio", "props": ("mood", "fade_in", "fade_out"), "doc": "a music bed"},
    "sfx": {"track": "audio", "props": ("name",), "doc": "a sound effect"},
}
ANIM_KEYS = ("zoom", "rotate", "pan", "ease")
EASES = ("linear", "ease_in", "ease_out", "ease_in_out")
SAFE_ID = re.compile(r"[^A-Za-z0-9_.:-]")
_CTRL = re.compile("[\\x00-\\x1f\\x7f\\u200b-\\u200f\\u2028-\\u202e\\u2066-\\u2069\\ufeff]")


def text_of(v: Any, limit: int = 120) -> str:
    """Text as the renderer may draw it: no control or direction characters, one line of blanks, cut at `limit`."""
    if not isinstance(v, str):
        return ""
    return re.sub(r"\s+", " ", _CTRL.sub(" ", v)).strip()[:limit]


def num(v: Any, default: Optional[float] = None) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return default
    f = float(v)
    return f if f == f and abs(f) != float("inf") else default


def ident(v: Any, default: str = "") -> str:
    return SAFE_ID.sub("", str(v))[:40] if isinstance(v, (str, int)) else default


@dataclass
class Source:
    id: str
    kind: str = "video"            # video | audio | image
    duration: float = 0.0
    w: int = 0
    h: int = 0
    rotation: int = 0
    has_audio: bool = False
    ref: str = ""                  # where the host finds the file (a library item, a path in tests); never a URL the model wrote
    own: bool = True               # the person's own media (true) or stock / generated (false)

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "duration": round(self.duration, 3), "w": self.w, "h": self.h, "rotation": self.rotation, "has_audio": self.has_audio, "ref": self.ref, "own": self.own}


@dataclass
class Clip:
    id: str
    kind: str
    t0: float
    t1: float
    region: Any = "full"            # a region name of the layout, or [x, y, w, h] normalised
    src: str = ""
    src_in: float = 0.0
    speed: float = 1.0
    z: int = 0
    anim: Dict[str, Any] = field(default_factory=dict)       # zoom [z0, z1], rotate [deg0, deg1], pan [[x0, y0], [x1, y1]] (fractions of the panel), ease
    props: Dict[str, Any] = field(default_factory=dict)
    audio: Dict[str, Any] = field(default_factory=dict)      # keep (bool), gain_db, duck_under ("voice")

    def duration(self) -> float:
        return self.t1 - self.t0

    def src_out(self) -> float:
        return self.src_in + self.duration() * self.speed

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {"id": self.id, "kind": self.kind, "t0": round(self.t0, 4), "t1": round(self.t1, 4), "region": self.region, "z": self.z}
        if self.src:
            d.update(src=self.src, src_in=round(self.src_in, 4), speed=self.speed)
        for k in ("anim", "props", "audio"):
            if getattr(self, k):
                d[k] = copy.deepcopy(getattr(self, k))
        return d


@dataclass
class Track:
    id: str
    kind: str
    clips: List[Clip] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "clips": [c.to_dict() for c in self.clips]}


@dataclass
class Timeline:
    aspect: str = "16:9"
    resolution: str = "1080p"
    fps: int = FPS
    duration: float = 0.0
    layout: str = "full"
    share: float = 0.5
    gutter: float = 0.0
    background: str = "paper"                                  # a named theme colour, never a free value
    audio_policy: Dict[str, Any] = field(default_factory=lambda: {"keep_own_voice": False, "voice_source": ""})
    sources: Dict[str, Source] = field(default_factory=dict)
    tracks: List[Track] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)             # what the plan did and did not do, in plain words for the person (the app shows them)
    version: int = VERSION

    def clips(self, kind: Optional[str] = None) -> List[Clip]:
        return [c for t in self.tracks for c in t.clips if kind is None or c.kind == kind]

    def track(self, kind: str, create: bool = True) -> Optional[Track]:
        for t in self.tracks:
            if t.kind == kind:
                return t
        if not create:
            return None
        t = Track(id=f"{kind[0]}{len(self.tracks) + 1}", kind=kind)
        self.tracks.append(t)
        return t

    def to_dict(self) -> Dict[str, Any]:
        return {"version": self.version, "aspect": self.aspect, "resolution": self.resolution, "fps": self.fps, "duration": round(self.duration, 4), "layout": self.layout,
                "share": round(self.share, 4), "gutter": round(self.gutter, 4), "background": self.background, "audio_policy": dict(self.audio_policy),
                "sources": {k: s.to_dict() for k, s in self.sources.items()}, "tracks": [t.to_dict() for t in self.tracks], "notes": list(self.notes)}


BACKGROUNDS = ("paper", "midnight", "sunrise", "white", "black")


def _anim(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, Any] = {}
    for k in ("zoom", "rotate"):
        v = raw.get(k)
        if isinstance(v, (list, tuple)) and len(v) == 2 and all(num(x) is not None for x in v):
            out[k] = [float(v[0]), float(v[1])]
    v = raw.get("pan")
    if isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(p, (list, tuple)) and len(p) == 2 and all(num(x) is not None for x in p) for p in v):
        out["pan"] = [[float(v[0][0]), float(v[0][1])], [float(v[1][0]), float(v[1][1])]]
    if raw.get("ease") in EASES:
        out["ease"] = raw["ease"]
    return out


def _region(v: Any) -> Any:
    if isinstance(v, str):
        return ident(v, "full") or "full"
    if isinstance(v, (list, tuple)) and len(v) == 4 and all(num(x) is not None for x in v):
        return [float(x) for x in v]
    return "full"


def _board_items(raw: Any) -> List[Dict[str, Any]]:
    out = []
    for it in raw if isinstance(raw, list) else []:
        if not isinstance(it, dict):
            continue
        at = it.get("at")
        item = {"id": ident(it.get("id")) or f"i{len(out) + 1}", "kind": it.get("kind") if it.get("kind") in ("heading", "label", "arrow", "underline", "box", "number") else "label",
                "text": text_of(it.get("text"), 60), "say_t": num(it.get("say_t"), 0.0)}
        if isinstance(at, (list, tuple)) and len(at) == 2 and all(num(x) is not None for x in at):
            item["at"] = [float(at[0]), float(at[1])]
        if it.get("to"):
            item["to"] = ident(it["to"])
        out.append(item)
    return out


def _props(kind: str, raw: Any) -> Dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    allowed = KINDS[kind]["props"]
    out: Dict[str, Any] = {}
    for k in allowed:
        if k not in raw:
            continue
        v = raw[k]
        if k == "items":
            out[k] = _board_items(v)
        elif k in ("text", "subtext", "query", "name", "mood", "language", "style", "source", "position", "size", "fit", "asset", "page"):
            out[k] = text_of(v, 200 if k in ("query", "text") else 60)
        elif k in ("fade_in", "fade_out"):
            out[k] = min(10.0, max(0.0, num(v, 0.0) or 0.0))
        elif k == "spec" and isinstance(v, dict):
            out[k] = {kk: vv for kk, vv in list(v.items())[:12] if isinstance(vv, (str, int, float, list)) and len(str(vv)) < 800}
    return out


def from_dict(raw: Any) -> Timeline:
    """A timeline as the code trusts it: known keys, known kinds, numbers as numbers, text cleaned. Whatever is wrong in VALUE (a time out of range, a region that does not exist) stays for the validator to report."""
    raw = raw if isinstance(raw, dict) else {}
    ap = raw.get("audio_policy") if isinstance(raw.get("audio_policy"), dict) else {}
    tl = Timeline(aspect=raw.get("aspect") if raw.get("aspect") in ASPECTS else "16:9", resolution=raw.get("resolution") if raw.get("resolution") in RESOLUTIONS else "1080p",
                  fps=int(num(raw.get("fps"), FPS) or FPS), duration=num(raw.get("duration"), 0.0) or 0.0, layout=ident(raw.get("layout"), "full") or "full",
                  share=num(raw.get("share"), 0.5) or 0.5, gutter=num(raw.get("gutter"), 0.0) or 0.0, background=raw.get("background") if raw.get("background") in BACKGROUNDS else "paper",
                  audio_policy={"keep_own_voice": bool(ap.get("keep_own_voice")), "voice_source": ident(ap.get("voice_source"))}, version=int(num(raw.get("version"), VERSION) or VERSION))
    for sid, s in (raw.get("sources") or {}).items() if isinstance(raw.get("sources"), dict) else []:
        if isinstance(s, dict):
            tl.sources[ident(sid)] = Source(id=ident(sid), kind=s.get("kind") if s.get("kind") in ("video", "audio", "image") else "video", duration=num(s.get("duration"), 0.0) or 0.0,
                                            w=int(num(s.get("w"), 0) or 0), h=int(num(s.get("h"), 0) or 0), rotation=int(num(s.get("rotation"), 0) or 0), has_audio=bool(s.get("has_audio")),
                                            ref=str(s.get("ref") or "")[:300], own=bool(s.get("own", True)))
    for t in raw.get("tracks") or [] if isinstance(raw.get("tracks"), list) else []:
        if not isinstance(t, dict) or t.get("kind") not in TRACK_KINDS:
            continue
        tr = Track(id=ident(t.get("id")) or f"t{len(tl.tracks) + 1}", kind=t["kind"])
        for c in t.get("clips") or [] if isinstance(t.get("clips"), list) else []:
            if not isinstance(c, dict) or c.get("kind") not in KINDS:
                continue
            a = c.get("audio") if isinstance(c.get("audio"), dict) else {}
            tr.clips.append(Clip(id=ident(c.get("id")) or f"c{len(tr.clips) + 1}", kind=c["kind"], t0=num(c.get("t0"), 0.0) or 0.0, t1=num(c.get("t1"), 0.0) or 0.0, region=_region(c.get("region")),
                                 src=ident(c.get("src")), src_in=num(c.get("src_in"), 0.0) or 0.0, speed=num(c.get("speed"), 1.0) or 1.0, z=int(num(c.get("z"), 0) or 0), anim=_anim(c.get("anim")),
                                 props=_props(c["kind"], c.get("props")), audio={k: v for k, v in (("keep", a.get("keep")), ("gain_db", num(a.get("gain_db"))), ("duck_under", a.get("duck_under"))) if v is not None and (k != "keep" or isinstance(v, bool))}))
        tl.tracks.append(tr)
    tl.notes = [text_of(n, 200) for n in raw.get("notes", [])[:20]] if isinstance(raw.get("notes"), list) else []
    return tl
