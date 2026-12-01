"""The tool registry and the Composer session. Pure (no model, no AWS).

A TOOL has a name, a plain description (the model reads this, and only this: no flow, no prompt rules), typed arguments (a JSON-schema subset), a status against today's code, a cost and a handler.
`clean_args` is the one door every argument goes through: unknown keys dropped, types enforced, numbers CLAMPED into their range, strings cut, enums checked, required keys demanded. A handler then
receives clean values only and can still refuse (the result says why, in words the agent can act on). A tool call never raises to the agent.

`Composer` is one planning session: the host facts (sources, speech words), the timeline under construction, the call budget and the tool-cost ledger. `call(name, args)` is the interface a model
or the scripted agent uses; `finish` runs the whole-timeline validator (and the quote) and only then accepts the plan.
"""
import json
import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import chunks as chunks_mod
from . import credits as credits_mod
from . import geometry as geo
from . import schema as sc
from . import validate as val

MAX_CALLS = 40
MAX_TEXT = 60


# ------------------------------------------------------------------------------------------------ typed arguments
def clean_args(schema: Dict[str, Any], args: Any) -> Tuple[Dict[str, Any], List[str]]:
    """(clean arguments, notes). Notes say what was clamped or dropped; an `ERROR:` note means the call cannot go on."""
    notes: List[str] = []
    if not isinstance(args, dict):
        return {}, ["ERROR: the arguments must be an object"]
    props = schema.get("properties", {})
    out: Dict[str, Any] = {}
    for k, v in args.items():
        if k not in props:
            notes.append(f"dropped unknown argument {k!r}")
            continue
        cv, n = _clean_value(props[k], v, k)
        notes += n
        if cv is not None:
            out[k] = cv
    for k in schema.get("required", []):
        if k not in out:
            notes.append(f"ERROR: {k!r} is required")
    return out, notes


def _clean_value(spec: Dict[str, Any], v: Any, name: str) -> Tuple[Any, List[str]]:
    t = spec.get("type")
    notes: List[str] = []
    if t == "number" or t == "integer":
        f = sc.num(v)
        if f is None:
            return None, [f"ERROR: {name!r} must be a number"]
        lo, hi = spec.get("minimum"), spec.get("maximum")
        g = f
        if lo is not None:
            g = max(lo, g)
        if hi is not None:
            g = min(hi, g)
        if g != f:
            notes.append(f"{name} clamped from {f:g} to {g:g}")
        return (int(round(g)) if t == "integer" else g), notes
    if t == "boolean":
        return (v, []) if isinstance(v, bool) else (None, [f"ERROR: {name!r} must be true or false"])
    if t == "string":
        if not isinstance(v, str):
            return None, [f"ERROR: {name!r} must be text"]
        s = sc.text_of(v, int(spec.get("maxLength", 200)))
        if "enum" in spec and s not in spec["enum"]:
            return None, [f"ERROR: {name!r} must be one of {spec['enum']}"]
        return s, notes
    if t == "array":
        if isinstance(v, str) and spec.get("items", {}).get("type") == "string":
            v = [v]
            notes.append(f"{name} was one text: taken as a list of one")
        if not isinstance(v, list):
            return None, [f"ERROR: {name!r} must be a list"]
        mx = int(spec.get("maxItems", 50))
        if len(v) > mx:
            notes.append(f"{name} cut to its first {mx} entries")
        outl = []
        for i, e in enumerate(v[:mx]):
            ce, n = _clean_value(spec.get("items", {}), e, f"{name}[{i}]")
            notes += n
            if ce is not None:
                outl.append(ce)
        mn = int(spec.get("minItems", 0))
        if len(outl) < mn:
            notes.append(f"ERROR: {name!r} needs at least {mn} entries")
        return outl, notes
    if t == "object":
        inner, n = clean_args(spec, v)
        return inner, n
    return None, [f"ERROR: unsupported schema for {name!r}"]


@dataclass
class Result:
    ok: bool
    data: Dict[str, Any] = field(default_factory=dict)
    error: str = ""
    notes: List[str] = field(default_factory=list)

    def text(self) -> str:
        d: Dict[str, Any] = {"ok": self.ok}
        if self.error:
            d["error"] = self.error
        if self.notes:
            d["notes"] = self.notes
        d.update(self.data)
        return json.dumps(d, ensure_ascii=False)


@dataclass
class ToolSpec:
    name: str
    description: str
    schema: Dict[str, Any]
    status: str               # exists | partly | to_build   (against today's code)
    where: str                # the code it maps to (or will)
    cost_usd: float = 0.0     # E, P90 paid cost of one call (0 = deterministic, no paid call)
    returns: str = ""
    read_only: bool = False
    handler: Optional[str] = None   # the Composer method; None = not implemented in the slice

    @property
    def implemented(self) -> bool:
        return self.handler is not None


def _obj(props: Dict[str, Any], required: Sequence[str] = ()) -> Dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(required)}


_T = {"type": "number", "minimum": 0, "maximum": 4 * 3600}
_SRC = {"type": "string", "maxLength": 40}
_REG = {"type": "string", "maxLength": 20}
_ANIM = {"zoom_from": {"type": "number", "minimum": 1.0, "maximum": 1.6}, "zoom_to": {"type": "number", "minimum": 1.0, "maximum": 1.6},
         "rotate_from": {"type": "number", "minimum": -6, "maximum": 6}, "rotate_to": {"type": "number", "minimum": -6, "maximum": 6},
         "pan_x": {"type": "number", "minimum": -0.12, "maximum": 0.12}, "pan_y": {"type": "number", "minimum": -0.12, "maximum": 0.12},
         "ease": {"type": "string", "enum": list(sc.EASES)}}

CATALOGUE: List[ToolSpec] = [
    ToolSpec("probe_media", "Facts about one source: kind, duration in seconds, width, height, rotation, whether it has sound, whether it is the person's own.", _obj({"source": _SRC}, ["source"]),
             "partly", "engine/recording_render.probe, vidup_analyse, understand_media step", 0.0, "the source facts", True, "t_probe_media"),
    ToolSpec("read_speech", "What is said in the person's recording, as sentences with their start and end times in seconds (from the speech transcript). Optionally only a time window; `words=true` adds the time of every word.",
             _obj({"t0": _T, "t1": _T, "words": {"type": "boolean"}, "max_sentences": {"type": "integer", "minimum": 1, "maximum": 80}}), "exists", "engine/edit_director/speech.py, recording_source (digest words)", 0.0, "sentences [{t0,t1,text}] and optionally words", True, "t_read_speech"),
    ToolSpec("find_moments", "Find moments in the speech by a deterministic rule: `keywords` (the content words worth drawing, each with the time it is said), `pauses` (silences over 0.6 s) or `sentence_starts`.",
             _obj({"kind": {"type": "string", "enum": ["keywords", "pauses", "sentence_starts"]}, "max": {"type": "integer", "minimum": 1, "maximum": 60}}, ["kind"]), "partly", "engine/edit_director/speech.py (pauses, sentences), director.hook_text", 0.0, "moments [{t, text}]", True, "t_find_moments"),
    ToolSpec("set_canvas", "Choose the frame: aspect 16:9, 9:16, 1:1 or 4:5, resolution 720p, 1080p or 2160p, and the video length in seconds. Call it first.",
             _obj({"aspect": {"type": "string", "enum": list(geo.ASPECTS)}, "resolution": {"type": "string", "enum": list(geo.RESOLUTIONS)}, "duration": {"type": "number", "minimum": 1, "maximum": val.MAX_DURATION_S},
                   "background": {"type": "string", "enum": list(sc.BACKGROUNDS)}}, ["aspect"]), "partly", "engine/frame.py (Frame.parse), recording_plan.pick_aspect", 0.0, "frame size in pixels and the safe area", False, "t_set_canvas"),
    ToolSpec("set_layout", "Divide the frame into regions. full | split_lr | split_rl | split_tb | split_bt (two panels `a` and `b`) | pip_br, pip_bl, pip_tr, pip_tl (`main` and a small `pip`). `share` is panel a's share of the split (0.2 to 0.8); "
             "`fit_source` sizes it so that source's picture is cropped little. A side-by-side layout in a tall frame becomes stacked by itself. Returns each region in pixels.",
             _obj({"layout": {"type": "string", "enum": list(geo.LAYOUTS)}, "share": {"type": "number", "minimum": 0.2, "maximum": 0.8}, "gutter": {"type": "number", "minimum": 0, "maximum": 0.1}, "fit_source": _SRC}, ["layout"]),
             "to_build", "engine/composer/geometry.py (this slice); recording_render.framing_for is the single-region case", 0.0, "regions in pixels, the safe area", False, "t_set_layout"),
    ToolSpec("place_media", "Show a video or image source in a region for an output time window. `src_in` is where in the source it starts; `speed` 0.5 to 2. `keep_audio=true` plays the source's own sound (the person's own voice: kept at normal speed). "
             "Optional slow animation across the window: zoom_from/zoom_to (1 to 1.6), rotate_from/rotate_to (degrees, at most 6), pan_x/pan_y, ease. A rotation needs a zoom large enough to hide the corners; the tool raises the start zoom when needed and says so.",
             _obj({"source": _SRC, "region": _REG, "t0": _T, "t1": _T, "src_in": _T, "speed": {"type": "number", "minimum": 0.5, "maximum": 2.0}, "keep_audio": {"type": "boolean"}, "fit": {"type": "string", "enum": ["fill", "fit"]}, "z": {"type": "integer", "minimum": 0, "maximum": 9}, **_ANIM},
                  ["source", "region", "t0", "t1"]), "partly", "engine/recording_render (spine, fit, segment_command); animation to build", 0.0, "the clip id and what was adjusted", False, "t_place_media"),
    ToolSpec("draw_board", "Draw a sketchboard in a region: a list of items, each drawn when its `say_t` (output seconds, the moment the narrator says the word that names it). kinds: heading, label, number, arrow (needs `to`: id of the item it points at), "
             "underline, box. At most 10 items per page and 45 s per page: make a new page (another call) for more. `at` ([x, y] in 0..1 of the panel) is optional: items without it are placed in reading order.",
             _obj({"region": _REG, "t0": _T, "t1": _T, "items": {"type": "array", "maxItems": 12, "minItems": 1, "items": _obj({"id": {"type": "string", "maxLength": 12}, "kind": {"type": "string", "enum": ["heading", "label", "number", "arrow", "underline", "box"]},
                  "text": {"type": "string", "maxLength": MAX_TEXT}, "say_t": _T, "to": {"type": "string", "maxLength": 12}, "at": {"type": "array", "maxItems": 2, "items": {"type": "number", "minimum": 0, "maximum": 1}}}, ["kind", "say_t"])}}, ["region", "t0", "t1", "items"]),
             "partly", "engine/whiteboard (Board, retrieval, primitives), board_scenes.py, board_anchors.reanchor (word-tied)", 0.004, "the clip id, the items as placed", False, "t_draw_board"),
    ToolSpec("make_picture", "Show a picture (stock search, a generated drawing, or the person's own photo) in a region for a window. Never a real named person's likeness as a caricature.",
             _obj({"query": {"type": "string", "maxLength": 120}, "source": _SRC, "region": _REG, "t0": _T, "t1": _T}, ["region", "t0", "t1"]), "partly", "engine/stock.py, image_ondemand.py, scenes/media_slot.py", 0.04, "the clip id", False, None),
    ToolSpec("add_chart", "Draw a chart (bar, line, pie) from data the person or the speech gave.", _obj({"region": _REG, "t0": _T, "t1": _T, "spec": {"type": "object", "properties": {}}}, ["region", "t0", "t1", "spec"]), "exists", "engine/scenes/viz_scenes.py", 0.01, "the clip id", False, None),
    ToolSpec("add_title", "A headline over the picture for a window (at most 60 characters), at the top, centre or bottom, inside the safe area.",
             _obj({"text": {"type": "string", "maxLength": 60}, "t0": _T, "t1": _T, "position": {"type": "string", "enum": ["top", "center", "bottom"]}}, ["text", "t0", "t1"]), "exists", "engine/recording_finish.py (overlays), headline_motion.py", 0.0, "the clip id", False, "t_add_title"),
    ToolSpec("add_lower_third", "A name and role strip for a window (text, optional subtext).", _obj({"text": {"type": "string", "maxLength": 60}, "subtext": {"type": "string", "maxLength": 60}, "t0": _T, "t1": _T}, ["text", "t0", "t1"]),
             "exists", "engine/recording_finish.py", 0.0, "the clip id", False, "t_add_lower_third"),
    ToolSpec("add_captions", "Subtitles from the speech, `language` = two letters or `source` (the language spoken); style plain or word_highlight.", _obj({"language": {"type": "string", "maxLength": 6}, "style": {"type": "string", "enum": ["plain", "word_highlight"]}}),
             "exists", "engine/recording_plan.build_cues, recording_render.caption_pages, scenes/captions.py", 0.0, "the clip id and the number of cues", False, "t_add_captions"),
    ToolSpec("add_music", "A music bed by mood (calm, upbeat, curious, dramatic) from the catalogue, at `gain_db` (at most -18 under a voice, or duck it under the voice and then at most -12).", _obj({"mood": {"type": "string", "maxLength": 20}, "gain_db": {"type": "number", "minimum": -40, "maximum": -6},
             "duck": {"type": "boolean"}, "t0": _T, "t1": _T}, ["mood"]), "exists", "engine/music.py, hooks.music_choice, recording_render.mix_music (ducking to build)", 0.0, "the clip id", False, "t_add_music"),
    ToolSpec("set_music_level", "Change the level of the music already added (gain in dB) and whether it ducks under the voice.", _obj({"gain_db": {"type": "number", "minimum": -40, "maximum": -6}, "duck": {"type": "boolean"}}, ["gain_db"]), "partly", "recording_render.music_graph", 0.0, "the new level", False, "t_set_music_level"),
    ToolSpec("cut_range", "Remove a range of the recording (a pause, a slip) and close the gap; the person's voice stays in step.", _obj({"source": _SRC, "t0": _T, "t1": _T}, ["source", "t0", "t1"]), "exists", "engine/recording_cut.py, edit_director.director._pause_cuts", 0.0, "the new spine", False, None),
    ToolSpec("speed_ramp", "Change speed over a window of a clip (0.5 to 2). Never on the person's own voice.", _obj({"clip": {"type": "string", "maxLength": 20}, "t0": _T, "t1": _T, "speed": {"type": "number", "minimum": 0.5, "maximum": 2.0}}, ["clip", "t0", "t1", "speed"]), "to_build", "composer chunk compositor", 0.0, "", False, None),
    ToolSpec("add_transition", "A transition between two clips: cut, fade, wipe, push (0.2 to 1 s).", _obj({"before": {"type": "string", "maxLength": 20}, "after": {"type": "string", "maxLength": 20}, "kind": {"type": "string", "enum": ["cut", "fade", "wipe", "push"]}, "seconds": {"type": "number", "minimum": 0.2, "maximum": 1.0}}, ["before", "after", "kind"]), "partly", "engine/scenes (transition field), timeline.py", 0.0, "", False, None),
    ToolSpec("grade", "A colour look for a clip or the whole video: none, warm, cool, clean, punchy. Corrects exposure and white balance first.", _obj({"look": {"type": "string", "enum": ["none", "warm", "cool", "clean", "punchy"]}}, ["look"]), "exists", "engine/recording_finish.py (grade), recording_render.color_plan", 0.0, "", False, None),
    ToolSpec("render_preview_still", "Render one low-cost still of the composed frame at a time, for the self-check (no model, local render).", _obj({"t": _T}, ["t"]), "to_build", "composer.render_local + chunk compositor", 0.0, "a still reference", False, None),
    ToolSpec("preview_check", "Check the timeline so far: returns the problems (each with a code, where, and what to change), the credits it would cost, and what is on screen. Free; use it before `finish`.", _obj({}), "to_build", "engine/composer/validate.py (this slice)", 0.0, "problems, credits", True, "t_preview_check"),
    ToolSpec("ask_user", "Ask the person ONE question and stop planning until they answer. Only when the wish is unclear or open-ended and a wrong guess would be obvious; never about what the form already says.", _obj({"question": {"type": "string", "maxLength": 200}, "options": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 60}}}, ["question"]),
             "partly", "common/intake.py (questions), video_brief.py", 0.0, "stops the session", False, "t_ask_user"),
    ToolSpec("finish", "Submit the plan. It is checked as a whole; if there are errors you get them back and may fix them. `notes` are plain sentences for the person about what was and was not done.", _obj({"notes": {"type": "array", "maxItems": 5, "items": {"type": "string", "maxLength": 160}}}), "to_build", "engine/composer/tools.py", 0.0, "the plan and its credits, or the errors", False, "t_finish"),
]
BY_NAME: Dict[str, ToolSpec] = {t.name: t for t in CATALOGUE}


def for_model(implemented_only: bool = True) -> List[Dict[str, Any]]:
    """The tools as the model sees them (Bedrock tool config): a name, a description, an input schema. Nothing else about our flows."""
    return [{"name": t.name, "description": t.description, "input_schema": t.schema} for t in CATALOGUE if t.implemented or not implemented_only]


# ------------------------------------------------------------------------------------------------ the session
STOP = {"a", "an", "the", "and", "or", "of", "to", "in", "on", "is", "are", "it", "that", "this", "for", "with", "as", "at", "by", "be", "so", "we", "i", "you", "then", "when", "what", "how", "but",
        "de", "la", "el", "los", "las", "un", "una", "y", "o", "en", "que", "se", "es", "por", "con", "para", "lo", "al", "del", "mi", "su", "como", "pero", "si", "no", "hoy", "ahora", "luego",
        "quiero", "explicar", "esto", "eso", "esta", "este", "muy", "mas", "más", "hay", "ya", "le", "me", "te", "nos", "son", "ser", "va", "vamos", "hola", "gracias", "bueno", "entonces", "poco", "cosas", "cosa", "cuando", "puede", "empieza", "forma", "conserva", "despues", "después", "mientras", "donde", "aunque", "también", "tambien", "amasamos", "amasar", "dejamos", "queremos", "vamos", "tiene", "tienen", "hacer", "hacemos"}
SENT_END = (".", "?", "!", "…", "。")


def grid(t: float, fps: int = geo.FPS) -> float:
    return round(round(t * fps) / fps, 6)


def sentences(words: Sequence[Sequence[Any]], gap: float = 0.9) -> List[Dict[str, Any]]:
    out, cur = [], []
    for w in words:
        if cur and (w[0] - cur[-1][1] >= gap):
            out.append(cur)
            cur = []
        cur.append(w)
        if str(w[2]).rstrip().endswith(SENT_END):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return [{"t0": round(s[0][0], 2), "t1": round(s[-1][1], 2), "text": " ".join(str(x[2]) for x in s)} for s in out]


def content_word(text: str) -> str:
    return re.sub(r"[^\w]", "", text.lower(), flags=re.UNICODE)


@dataclass
class Composer:
    facts: Dict[str, Any]
    max_calls: int = MAX_CALLS
    quote: Optional[Dict[str, Any]] = None
    timeline: sc.Timeline = field(default_factory=sc.Timeline)
    calls: int = 0
    tool_usd: float = 0.0
    log: List[Dict[str, Any]] = field(default_factory=list)
    finished: bool = False
    asked: Optional[Dict[str, Any]] = None
    over_budget: bool = False
    plan_out: Optional[Dict[str, Any]] = None
    _n: int = 0

    def __post_init__(self) -> None:
        for sid, s in (self.facts.get("sources") or {}).items():
            self.timeline.sources[sid] = sc.Source(id=sid, kind=s.get("kind", "video"), duration=float(s.get("duration") or 0), w=int(s.get("w") or 0), h=int(s.get("h") or 0), rotation=int(s.get("rotation") or 0),
                                                   has_audio=bool(s.get("has_audio")), ref=str(s.get("ref") or sid), own=bool(s.get("own", True)))
        self.words: List[List[Any]] = [list(w) for w in self.facts.get("words") or []]

    # -- the one door
    def call(self, name: str, args: Any = None) -> Result:
        if self.finished or self.asked:
            return Result(False, error="the session is over")
        self.calls += 1
        if self.calls > self.max_calls:
            self.over_budget = True
            self.log.append({"tool": name, "ok": False, "error": "budget"})
            return Result(False, error=f"the tool-call budget ({self.max_calls}) is used up; call finish now with what you have")
        spec = BY_NAME.get(name)
        if spec is None or not spec.implemented:
            self.log.append({"tool": name, "ok": False, "error": "unknown"})
            return Result(False, error=f"there is no tool {name!r}; the tools are {[t.name for t in CATALOGUE if t.implemented]}")
        clean, notes = clean_args(spec.schema, args if args is not None else {})
        bad = [n for n in notes if n.startswith("ERROR:")]
        if bad:
            self.log.append({"tool": name, "ok": False, "error": bad[0]})
            return Result(False, error="; ".join(b[7:] for b in bad), notes=[n for n in notes if not n.startswith("ERROR:")])
        try:
            res: Result = getattr(self, spec.handler)(**clean)
        except _Refuse as e:
            res = Result(False, error=str(e))
        res.notes = notes + res.notes
        if res.ok:
            self.tool_usd += spec.cost_usd * (len(clean.get("items", [])) if name == "draw_board" else 1)
        self.log.append({"tool": name, "ok": res.ok, **({"error": res.error} if res.error else {})})
        return res

    # -- helpers
    def _id(self, p: str) -> str:
        self._n += 1
        return f"{p}{self._n}"

    def _src(self, sid: str) -> sc.Source:
        s = self.timeline.sources.get(sid)
        if s is None:
            raise _Refuse(f"unknown source {sid!r}; the sources are {sorted(self.timeline.sources)}")
        return s

    def _region(self, name: str) -> geo.Rect:
        r = geo.regions(self.timeline.layout, self.timeline.aspect, self.timeline.share, self.timeline.gutter)
        if name not in r:
            raise _Refuse(f"region {name!r} does not exist in layout {self.timeline.layout!r}; the regions are {sorted(r)}")
        return r[name]

    def _window(self, t0: float, t1: float) -> Tuple[float, float]:
        t0, t1 = grid(t0), grid(t1)
        if t1 - t0 < val.MIN_CLIP_S:
            raise _Refuse(f"the window {t0:.2f} to {t1:.2f}s is shorter than {val.MIN_CLIP_S}s")
        if t1 > self.timeline.duration + 0.05:
            if self.timeline.duration == 0 or self.facts.get("auto_duration", True):
                self.timeline.duration = min(val.MAX_DURATION_S, t1)
            else:
                raise _Refuse(f"the window ends at {t1:.2f}s, after the end of the video ({self.timeline.duration:.2f}s)")
        return t0, t1

    # -- read-only
    def t_probe_media(self, source: str) -> Result:
        return Result(True, {"source": self._src(source).to_dict()})

    def t_read_speech(self, t0: float = 0.0, t1: float = 1e9, words: bool = False, max_sentences: int = 40) -> Result:
        ws = [w for w in self.words if w[1] > t0 and w[0] < t1]
        ss = [s for s in sentences(ws)][:max_sentences]
        d: Dict[str, Any] = {"language": self.facts.get("language", ""), "sentences": ss}
        if words:
            d["words"] = [[round(w[0], 2), round(w[1], 2), w[2]] for w in ws[:400]]
        return Result(True, d)

    def t_find_moments(self, kind: str, max: int = 20) -> Result:
        if kind == "pauses":
            m = [{"t": round(a[1], 2), "text": f"silence {b[0] - a[1]:.1f}s"} for a, b in zip(self.words, self.words[1:]) if b[0] - a[1] >= 0.6]
        elif kind == "sentence_starts":
            m = [{"t": s["t0"], "text": s["text"][:60]} for s in sentences(self.words)]
        else:
            seen, m = set(), []
            for w in self.words:
                c = content_word(str(w[2]))
                if len(c) >= 5 and c not in STOP and c not in seen:
                    seen.add(c)
                    m.append({"t": round(w[0], 2), "text": str(w[2]).strip(".,;:!?¿¡")})
        return Result(True, {"moments": m[:max]})

    def t_preview_check(self) -> Result:
        tl = self.timeline
        ps = val.validate(tl, self.quote)
        u = credits_mod.units(tl, agent_usd=0.0) if tl.duration >= 1 else {}
        return Result(True, {"problems": [p.as_dict() for p in ps], "credits": u.get("credits"), "clips": [f"{c.kind} {c.id} {c.region} {c.t0:.1f}-{c.t1:.1f}" for c in tl.clips()]})

    # -- building
    def t_set_canvas(self, aspect: str, resolution: str = "1080p", duration: float = 0.0, background: str = "paper") -> Result:
        tl = self.timeline
        tl.aspect, tl.resolution, tl.background = aspect, resolution, background
        if duration:
            tl.duration = grid(duration)
            self.facts["auto_duration"] = False
        w, h = geo.frame_size(aspect, resolution)
        sf = geo.safe_rect(aspect)
        return Result(True, {"size": [w, h], "safe_area": sf.as_list()})

    def t_set_layout(self, layout: str, share: float = 0.5, gutter: float = 0.0, fit_source: str = "") -> Result:
        tl = self.timeline
        used = geo.adapt(layout, tl.aspect)
        notes = [f"{layout} became {used} because the frame is tall"] if used != layout else []
        if fit_source:
            s = self._src(fit_source)
            if s.w and s.h:
                w, h = (s.h, s.w) if s.rotation in (90, 270) else (s.w, s.h)
                share = geo.share_for_source(w, h, tl.aspect) if used in ("split_lr", "split_rl") else share
        tl.layout, tl.share, tl.gutter = used, share, gutter
        fw, fh = geo.frame_size(tl.aspect, tl.resolution)
        regs = {k: list(v.px(fw, fh)) for k, v in geo.regions(used, tl.aspect, share, gutter).items()}
        return Result(True, {"layout": used, "share": round(share, 3), "regions_px": regs}, notes=notes)

    def t_place_media(self, source: str, region: str, t0: float, t1: float, src_in: float = 0.0, speed: float = 1.0, keep_audio: bool = False, fit: str = "fill", z: int = 0, zoom_from: float = 0.0, zoom_to: float = 0.0,
                      rotate_from: float = 0.0, rotate_to: float = 0.0, pan_x: float = 0.0, pan_y: float = 0.0, ease: str = "ease_in_out") -> Result:
        tl = self.timeline
        s = self._src(source)
        rect = self._region(region)
        t0, t1 = self._window(t0, t1)
        notes: List[str] = []
        c = sc.Clip(id=self._id("m"), kind="media", t0=t0, t1=t1, region=region, src=source, src_in=src_in, speed=speed, z=z, props={"fit": fit})
        if s.kind != "image" and c.src_out() > s.duration + 0.1:
            raise _Refuse(f"that window reads {c.src_in:.1f} to {c.src_out():.1f}s of {source!r}, which is {s.duration:.1f}s long")
        anim: Dict[str, Any] = {}
        zf, zt = zoom_from or 1.0, zoom_to or zoom_from or 1.0
        if zoom_from or zoom_to:
            anim["zoom"] = [zf, zt]
        if rotate_from or rotate_to:
            anim["rotate"] = [rotate_from, rotate_to]
        if pan_x or pan_y:
            anim["pan"] = [[0.0, 0.0], [pan_x, pan_y]]
        if anim:
            anim["ease"] = ease
            if "rotate" in anim:
                pw, ph = rect.w * geo.BASE[tl.aspect][0], rect.h * geo.BASE[tl.aspect][1]
                need = round(geo.cover_zoom(pw, ph, max(abs(v) for v in anim["rotate"])) + 0.004, 3)
                z0 = anim.get("zoom", [1.0, 1.0])
                if min(z0) < need:
                    anim["zoom"] = [max(z0[0], need), max(z0[1], need)]
                    notes.append(f"zoom raised to {anim['zoom'][0]:g}..{anim['zoom'][1]:g} so the rotation leaves no empty corners")
            c.anim = anim
        if keep_audio:
            if not s.has_audio:
                raise _Refuse(f"{source!r} has no sound to keep")
            c.audio = {"keep": True, "gain_db": 0.0}
            if s.own and not tl.audio_policy.get("keep_own_voice"):
                tl.audio_policy = {"keep_own_voice": True, "voice_source": source}
                notes.append("the person's own voice is now kept (audio policy)")
            if abs(speed - 1.0) > 1e-6 and s.own:
                raise _Refuse("the person's own voice is kept at normal speed; use speed 1")
        tl.track("video").clips.append(c)
        return Result(True, {"clip": c.id, "anim": c.anim}, notes=notes)

    def t_draw_board(self, region: str, t0: float, t1: float, items: List[Dict[str, Any]]) -> Result:
        tl = self.timeline
        self._region(region)
        t0, t1 = self._window(t0, t1)
        its = sc._board_items(items)
        for it in its:
            it["say_t"] = min(t1, max(t0, grid(it["say_t"])))
        its.sort(key=lambda i: i["say_t"])
        auto_place(its)
        c = sc.Clip(id=self._id("b"), kind="board", t0=t0, t1=t1, region=region, props={"items": its})
        tl.track("board").clips.append(c)
        return Result(True, {"clip": c.id, "items": [{"id": i["id"], "kind": i["kind"], "text": i["text"], "say_t": i["say_t"], "at": i.get("at")} for i in its]})

    def _overlay(self, kind: str, text: str, t0: float, t1: float, **props: Any) -> Result:
        t0, t1 = self._window(t0, t1)
        c = sc.Clip(id=self._id(kind[0]), kind=kind, t0=t0, t1=t1, region="full", props={"text": text, **props})
        self.timeline.track("overlay").clips.append(c)
        return Result(True, {"clip": c.id})

    def t_add_title(self, text: str, t0: float, t1: float, position: str = "top") -> Result:
        return self._overlay("title", text, t0, t1, position=position)

    def t_add_lower_third(self, text: str, t0: float, t1: float, subtext: str = "") -> Result:
        return self._overlay("lower_third", text, t0, t1, subtext=subtext)

    def t_add_captions(self, language: str = "source", style: str = "plain") -> Result:
        if not self.words:
            raise _Refuse("there is no speech to caption")
        tl = self.timeline
        c = sc.Clip(id=self._id("k"), kind="captions", t0=0.0, t1=tl.duration or grid(self.words[-1][1]), region="full", props={"language": language, "style": style, "source": "speech"})
        tl.track("overlay").clips.append(c)
        return Result(True, {"clip": c.id, "sentences": len(sentences(self.words))})

    def t_add_music(self, mood: str, gain_db: float = -22.0, duck: bool = False, t0: float = 0.0, t1: float = 0.0) -> Result:
        tl = self.timeline
        t1 = t1 or tl.duration
        if t1 <= t0:
            raise _Refuse("set the video length (set_canvas duration) or give t1 before adding music")
        c = sc.Clip(id=self._id("u"), kind="music", t0=grid(t0), t1=grid(t1), region="full", props={"mood": mood, "fade_in": 1.0, "fade_out": 2.0}, audio={"gain_db": gain_db, **({"duck_under": "voice"} if duck else {})})
        tl.track("audio").clips.append(c)
        return Result(True, {"clip": c.id})

    def t_set_music_level(self, gain_db: float, duck: bool = False) -> Result:
        ms = self.timeline.clips("music")
        if not ms:
            raise _Refuse("there is no music to change")
        for c in ms:
            c.audio = {"gain_db": gain_db, **({"duck_under": "voice"} if duck else {})}
        return Result(True, {"clips": [c.id for c in ms]})

    def t_ask_user(self, question: str, options: Optional[List[str]] = None) -> Result:
        self.asked = {"question": question, "options": options or []}
        return Result(True, {"asked": True})

    def t_finish(self, notes: Optional[List[str]] = None) -> Result:
        tl = self.timeline
        tl.notes = (notes or [])[:5]
        ps = val.validate(tl, self.quote)
        errs = val.errors(ps)
        if errs:
            return Result(False, error="the plan has errors; fix them and call finish again", data={"problems": [p.as_dict() for p in ps]})
        u = credits_mod.units(tl)
        self.finished = True
        self.plan_out = {"timeline": tl.to_dict(), "credits": u["credits"], "units": u["units"], "warnings": [p.as_dict() for p in ps]}
        return Result(True, {"credits": u["credits"], "warnings": [p.as_dict() for p in ps]})


class _Refuse(Exception):
    pass


def auto_place(items: List[Dict[str, Any]]) -> None:
    """Items without a position are placed in reading order: a heading on top, one row per label down the panel (x alternates a little so a column of words reads like a hand-written list), a number
    in the margin of the row of the label after it, arrows and underlines under the item before them. The row step shrinks (to 0.10 at the least) so the page fits; a page that still cannot fit is
    reported by the validator (`board_overlap`), never silently overdrawn. Deterministic."""
    labels = [i for i in items if i["kind"] == "label" and not i.get("at")]
    has_heading = any(i["kind"] == "heading" and not i.get("at") for i in items)
    y0 = 0.27 if has_heading else 0.10
    step = min(0.16, (0.88 - y0) / max(1, len(labels) - 1)) if len(labels) > 1 else 0.16
    step = max(0.10, step)
    y, n = y0, 0
    last_at = None
    after_number = False
    for k, it in enumerate(items):
        if it.get("at"):
            last_at = it["at"]
            continue
        if it["kind"] == "heading":
            it["at"] = [0.08, 0.07]
        elif it["kind"] == "number":
            it["at"] = [0.02, min(0.88, y)]
            after_number = True
        elif it["kind"] in ("arrow", "underline", "box") and last_at:
            it["at"] = [last_at[0], min(0.95, last_at[1] + 0.075)]
        elif it["kind"] in ("arrow", "underline", "box"):
            it["at"] = [0.08, min(0.95, y)]
        else:
            it["at"] = [(0.14 if after_number else 0.08 + 0.05 * (n % 2)), min(0.88, y)]
            after_number = False
            y += step
            n += 1
        last_at = it["at"]
