"""A scripted stand-in for the planning model: deterministic, no model, and it uses ONLY the tool interface (`Composer.call`), exactly as the model does. It exists to prove the contract end to end
(tools -> timeline -> validator -> chunk plan -> render) and to be the deterministic FALLBACK plan when the agent fails or goes over budget.

`compose(facts, wish)` -> the finished Composer. `wish` is a small typed dict only THIS script reads (the model reads natural language and the tool descriptions):
    layout        "split" (default): the person's recording on one side, a sketchboard on the other
    person_side   "left" | "right"
    aspect        "16:9" | "9:16" | "1:1" | "4:5"
    animate       slow zoom and rotation of the person's panel (default True)
    captions      subtitles (default False)
    music         a mood or None
    title         a headline text or None
"""
from collections import Counter
from typing import Any, Dict, List, Optional

from . import tools
from .tools import Composer, content_word, sentences

SEGMENT_S = 8.0
PAGE_MAX_S = 30.0
LABELS_PER_PAGE = 4


class ScriptError(RuntimeError):
    pass


def _do(c: Composer, name: str, **args: Any) -> Dict[str, Any]:
    r = c.call(name, args)
    if not r.ok:
        raise ScriptError(f"{name}: {r.error}")
    return r.data


def _keywords(words: List[List[Any]]) -> List[Dict[str, Any]]:
    out, seen = [], set()
    for w in words:
        t = content_word(str(w[2]))
        if len(t) >= 5 and t not in tools.STOP and t not in seen:
            seen.add(t)
            out.append({"t": float(w[0]), "text": str(w[2]).strip(".,;:!?¿¡"), "key": t})
    return out


def _heading(words: List[List[Any]], kws: List[Dict[str, Any]]) -> Optional[str]:
    cnt = Counter(content_word(str(w[2])) for w in words if len(content_word(str(w[2]))) >= 5 and content_word(str(w[2])) not in tools.STOP)
    if not cnt:
        return None
    best = max(cnt.items(), key=lambda kv: (kv[1], -next((i for i, k in enumerate(kws) if k["key"] == kv[0]), 99)))[0]
    return next((k["text"] for k in kws if k["key"] == best), best).capitalize()


def pages(words: List[List[Any]], end: float) -> List[Dict[str, Any]]:
    """Board pages: consecutive stretches of the speech of at most PAGE_MAX_S, each with the keywords said in it (at most LABELS_PER_PAGE, at least 1.2 s apart)."""
    ss = sentences(words)
    if not ss:
        return []
    groups: List[List[Dict[str, Any]]] = [[]]
    for s in ss:
        if groups[-1] and s["t1"] - groups[-1][0]["t0"] > PAGE_MAX_S:
            groups.append([])
        groups[-1].append(s)
    kws = _keywords(words)
    out = []
    for gi, g in enumerate(groups):
        t0 = g[0]["t0"]
        t1 = groups[gi + 1][0][0]["t0"] if False else (groups[gi + 1][0]["t0"] if gi + 1 < len(groups) else end)
        ks = [k for k in kws if t0 - 1e-6 <= k["t"] < t1]
        picked: List[Dict[str, Any]] = []
        for k in ks:
            if not picked or k["t"] - picked[-1]["t"] >= 1.2:
                picked.append(k)
        out.append({"t0": t0, "t1": t1, "labels": picked[:LABELS_PER_PAGE]})
    out[0]["t0"] = 0.0 if out[0]["t0"] < 1.5 else out[0]["t0"]
    return out


def compose(facts: Dict[str, Any], wish: Optional[Dict[str, Any]] = None, quote: Optional[Dict[str, Any]] = None) -> Composer:
    wish = wish or {}
    c = Composer(facts, quote=quote)
    person = next((sid for sid, s in facts["sources"].items() if s.get("kind", "video") == "video" and s.get("own", True)), None)
    if person is None:
        raise ScriptError("no recording to put beside a board")
    src = facts["sources"][person]
    words = facts.get("words") or []
    if not words:
        raise ScriptError("no speech: nothing to draw in step with")
    end = round(min(float(src["duration"]), float(words[-1][1]) + 1.2), 2)
    aspect = wish.get("aspect", "16:9")
    _do(c, "set_canvas", aspect=aspect, resolution="1080p", duration=end)
    side = wish.get("person_side", "left")
    _do(c, "set_layout", layout="split_lr" if side == "left" else "split_rl", fit_source=person)
    # the person's panel: the recording kept whole with its own voice, in windows of about SEGMENT_S with a slow zoom in then out and a slight turn the other way each time
    n = max(1, round(end / SEGMENT_S))
    edges = [tools.grid(end * i / n) for i in range(n + 1)]
    for i in range(n):
        up = i % 2 == 0
        args: Dict[str, Any] = dict(source=person, region="a", t0=edges[i], t1=edges[i + 1], src_in=edges[i], keep_audio=True)
        if wish.get("animate", True):
            args.update(zoom_from=1.0 if up else 1.12, zoom_to=1.12 if up else 1.0, rotate_from=-1.5 if up else 1.5, rotate_to=1.5 if up else -1.5, ease="ease_in_out")
        _do(c, "place_media", **args)
    # the board: a page per stretch of speech; each item drawn when its word is said
    heading = _heading(words, _keywords(words))
    for pi, pg in enumerate(pages(words, end)):
        items: List[Dict[str, Any]] = []
        used_heading = None
        if pi == 0 and heading:
            used_heading = heading.lower()
            items.append({"id": "h1", "kind": "heading", "text": heading, "say_t": pg["t0"]})
        prev = None
        for k, lab in enumerate(l for l in pg["labels"] if l["text"].lower() != used_heading):
            lid = f"l{pi}{k}"
            if prev:
                items.append({"id": f"a{pi}{k}", "kind": "arrow", "to": lid, "say_t": lab["t"]})
            items.append({"id": lid, "kind": "label", "text": lab["text"].capitalize(), "say_t": lab["t"]})
            prev = lid
        if not items:
            continue
        _do(c, "draw_board", region="b", t0=pg["t0"], t1=pg["t1"], items=items)
    if wish.get("captions"):
        _do(c, "add_captions", language="source", style="word_highlight")
    if wish.get("title"):
        _do(c, "add_title", text=str(wish["title"]), t0=0.5, t1=min(end, 4.5), position="top")
    if wish.get("music"):
        _do(c, "add_music", mood=str(wish["music"]), gain_db=-24.0, duck=True)
    r = c.call("finish", {"notes": ["Your recording is kept whole with your own voice; a sketchboard beside it draws what you say."]})
    if not r.ok:
        raise ScriptError("finish: " + r.text())
    return c
