"""Own media only (R194) and the deterministic placement of the person's clips (R193). Model-free: no call here costs anything. docs/OWN_MEDIA_ONLY.md.

* `convert`: with `own_media_only` on, every beat whose picture would be a stock photograph or stock footage becomes one of the person's own pictures (the clip or photo that fits what the beat
  says best, else the least used one), or a text card when the person attached nothing. A clip that appears again is shown differently (a still frame at another time, then backwards).
* `place_with_match`: a clip the planner left out is put right after the narrated beat that talks about what it shows (R193: it used to be spread over the first two thirds, so the
  beat about "the green car number 86" came 30 s away from the footage of it).
* `clip_frame_index`: which frame of a decoded own clip a scene shows at time t: the effects `start`, `freeze`, `reverse`, `loop` (docs/OWN_MEDIA_ONLY.md "What exists").
"""
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

CLIP_FX = ("start", "freeze", "reverse", "loop")   # the optional props of an own clip scene that change which frames are shown
MAX_FX_SECONDS = 20.0                              # an own clip is at most this long (common/vidup.HARD_MAX_USED_SECONDS; it was 5 s while a clip was the first 5 s of a video, R243)
MATCH_MIN = 1.0                                    # the least weighted word overlap that counts as "this beat talks about this picture"
REUSE_FREEZES = (0.5, 0.2, 0.8)                    # the 2nd, 3rd and 4th use of a clip: a still frame at this share of the clip; later uses play backwards

_STOP = frozenset("""a an the of in on at to for from by with and or but is are was were be been it its this that these those how why what when where who which do does did can could will would
should your you our we my i me not no as into about up down out over under again very just more most so than then there their them they his her he she us here
child children person people one two three some any each all back along across beside behind near while his him
el la los las un una unos unas de del en y o que por para con se es son como su sus al lo mas
il lo gli di da e che per con una un nel nella
le les des du et que pour avec dans sur
der die das und ein eine mit von zu im""".split())
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def enabled(value: Any) -> bool:
    """True only for the boolean True (the request field `own_media_only`); anything else is the normal behaviour."""
    return value is True


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def content_words(*texts: Any) -> Set[str]:
    out: Set[str] = set()
    for t in texts:
        for w in _WORD.findall(str(t or "").lower()):
            if (len(w) >= 3 or w.isdigit()) and w not in _STOP:
                out.add(_stem(w))
    return out


def clip_words(a: Dict[str, Any]) -> Set[str]:
    return content_words(a.get("summary"), *(a.get("lines") or []))


def photo_words(p: Dict[str, Any]) -> Set[str]:
    return content_words(p.get("caption"), p.get("where"))


def beat_words(beat: Dict[str, Any]) -> Set[str]:
    pr = (beat.get("scene") or {}).get("props") or {}
    return content_words(beat.get("narration"), pr.get("alt"), pr.get("image_query"), pr.get("clip_query"), *(pr.get("image_queries") or []), *(pr.get("clip_queries") or []))


def _weights(sets: Sequence[Set[str]]) -> Dict[str, float]:
    df: Dict[str, int] = {}
    for s in sets:
        for w in s:
            df[w] = df.get(w, 0) + 1
    return {w: 1.0 / n for w, n in df.items()}


def _score(a: Set[str], b: Set[str], w: Dict[str, float]) -> float:
    return sum(w.get(x, 0.0) for x in a & b)


def _is_own_clip(beat: Dict[str, Any]) -> bool:
    sc = beat.get("scene") or {}
    return sc.get("type") == "clip" and bool((sc.get("props") or {}).get("user_clip"))


# ---------------------------------------------------------------------------------------------- R193: a clip goes next to the beat that talks about it
def place_with_match(plan: Dict[str, Any], added: Sequence[Dict[str, Any]], assets: Sequence[Dict[str, Any]]) -> List[str]:
    """`added`: the silent clip beats the rules put into the plan because the planner left their clips out. Each one moves to just AFTER the narrated beat whose words fit the clip's description
    best (the words come first, the footage follows at once; one clip for each beat; before it when that beat is the closing one); a clip that fits no beat stays where it is. Returns warnings."""
    beats = plan["beats"]
    by_id = {a["id"]: a for a in assets}
    movers = [b for b in added if b in beats]
    targets = [b for b in beats if not _is_own_clip(b) and not b.get("silent") and str(b.get("narration") or "").strip()]
    if not movers or not targets:
        return []
    cw = {id(b): clip_words(by_id.get(b["scene"]["props"]["user_clip"], {})) for b in movers}
    tw = {id(b): beat_words(b) for b in targets}
    w = _weights([*cw.values(), *tw.values()])
    pairs = sorted(((_score(cw[id(m)], tw[id(t)], w), mi, ti) for mi, m in enumerate(movers) for ti, t in enumerate(targets)), key=lambda x: (-x[0], x[1], x[2]))
    done_m: Set[int] = set()
    done_t: Set[int] = set()
    after: Dict[int, Dict[str, Any]] = {}
    # R246: a clip never jumps over another clip of the person that was attached on the other side of it: the order they were attached in is kept (the text match only chooses WHERE inside that room)
    rank = {a["id"]: k for k, a in enumerate(assets)}
    krank = lambda b: rank.get(b["scene"]["props"]["user_clip"], len(rank))   # noqa: E731
    at_pos = {id(b): float(i) for i, b in enumerate(beats)}
    clip_beats = [b for b in beats if _is_own_clip(b)]

    mover_ids = {id(m) for m in movers}
    fixed = [b for b in clip_beats if id(b) not in mover_ids]   # the clips already placed (the director's, or placed by the rules before)

    def room_ok(m: Dict[str, Any], tpos: float) -> bool:
        x, k = tpos + 0.5, krank(m)
        for o in fixed:
            ko, p = krank(o), at_pos[id(o)]
            if (ko < k and not p < x) or (ko > k and not p > x):
                return False
        return True

    score_of: Dict[int, float] = {}
    for sc, mi, ti in pairs:
        if sc < MATCH_MIN:
            break
        if mi in done_m or ti in done_t:
            continue
        if not room_ok(movers[mi], at_pos[id(targets[ti])]):
            continue
        done_m.add(mi)
        done_t.add(ti)
        after[id(targets[ti])] = movers[mi]
        score_of[id(movers[mi])] = sc
    place = {id(m): (at_pos[id(t)] + 0.5 if after.get(id(t)) is m else None) for t in targets for m in ([after[id(t)]] if id(t) in after else [])}   # mover -> its new place
    while place:   # the movers among themselves keep the attach order too: drop the weakest match that would reverse two of them
        now = {id(m): (place.get(id(m)) if place.get(id(m)) is not None else at_pos[id(m)]) for m in movers}
        bad = [(a, b) for a in movers for b in movers if krank(a) < krank(b) and now[id(a)] > now[id(b)] and (id(a) in place or id(b) in place)]
        if not bad:
            break
        a, b = bad[0]
        drop = min((x for x in (a, b) if id(x) in place), key=lambda x: score_of.get(id(x), 0.0))
        del place[id(drop)]
        for t_id, m in list(after.items()):
            if m is drop:
                del after[t_id]
    if not after:
        return []
    moved = {id(m) for m in after.values()}
    rest = [b for b in beats if id(b) not in moved]
    out: List[Dict[str, Any]] = []
    for k, b in enumerate(rest):
        m = after.get(id(b))
        if m is not None and k == len(rest) - 1:   # the closing beat stays last
            out += [m, b]
        else:
            out.append(b)
            if m is not None:
                out.append(m)
    plan["beats"] = out
    return ["video clips placed next to the beat that talks about them: " + ", ".join(m["scene"]["props"]["user_clip"] for m in after.values())]


# ---------------------------------------------------------------------------------------------- R194: own media only
def is_stock(beat: Dict[str, Any]) -> bool:
    """A beat whose picture would come from a stock library (a photograph, a gallery, footage, an annotated photograph)."""
    sc = beat.get("scene") or {}
    t, pr = sc.get("type"), sc.get("props") or {}
    if t == "image":
        return not pr.get("photo")
    if t == "gallery":
        return not pr.get("photos")
    if t == "clip":
        return not pr.get("user_clip")
    return t == "annotated_image"


def reuse_effect(uses: int, duration: float) -> Dict[str, Any]:
    """How the `uses`-th appearance (1 = the second) of a clip differs from the first: a still frame at another time, and after three of those the clip backwards."""
    if uses <= len(REUSE_FREEZES):
        return {"freeze": round(min(MAX_FX_SECONDS, max(0.0, float(duration))) * REUSE_FREEZES[uses - 1], 2)}
    return {"reverse": True}


def _clip_scene(a: Dict[str, Any], beat: Dict[str, Any], uses: int, aspect: str, resolution: Optional[str]) -> Dict[str, Any]:
    from common import vidup
    pr = (beat.get("scene") or {}).get("props") or {}
    alt = str(pr.get("alt") or a.get("summary") or "My video clip")[:70]
    props = {"user_clip": a["id"], "fit": vidup.settle_fit(None, a["w"], a["h"], aspect, resolution), "alt": alt, **({"word": pr["word"]} if pr.get("word") else {})}
    if uses:
        props.update(reuse_effect(uses, float(a.get("duration") or 0.0)))
    return {"type": "clip", "props": props}


def _photo_scene(p: Dict[str, Any], beat: Dict[str, Any]) -> Dict[str, Any]:
    pr = (beat.get("scene") or {}).get("props") or {}
    cap = (p.get("caption") or "a photo").rstrip(". ")[:80]
    return {"type": "image", "props": {"image_query": cap, "alt": str(pr.get("alt") or cap)[:70], "ken_burns": "in", "photo": p["id"], **({"word": pr["word"]} if pr.get("word") else {})}}


def convert(plan: Dict[str, Any], assets: Sequence[Dict[str, Any]], photos: Optional[Sequence[Dict[str, Any]]], *, aspect: str = "16:9", resolution: Optional[str] = "1080p") -> List[str]:
    """Own media only: every stock-picture beat of the plan becomes the person's own picture, in three passes. (1) a beat takes the own picture NOT yet shown that fits it best; (2) a beat that
    still has none takes the best fit among all of them, shown differently when it is a clip that was already shown; (3) the rest take the least used picture in turn. Nothing own to take (the person
    attached nothing): a text card. Narration, order and timing are untouched. Returns warnings."""
    from . import plan as plan_mod
    beats = plan["beats"]
    stock = [i for i, b in enumerate(beats) if is_stock(b)]
    if not stock:
        return []
    items: List[Tuple[str, Dict[str, Any], Set[str]]] = [("clip", a, clip_words(a)) for a in assets or []] + [("photo", p, photo_words(p)) for p in photos or []]
    warns: List[str] = []
    if not items:
        for i in stock:
            beats[i]["scene"] = plan_mod._fallback_scene(str(beats[i].get("narration") or beats[i]["scene"]["props"].get("alt") or ""))
        return [f"own media only: {len(stock)} stock picture(s) became text cards (no media of the person's own)"]
    uses: Dict[str, int] = {}
    for b in beats:
        sc, pr = b.get("scene") or {}, (b.get("scene") or {}).get("props") or {}
        if sc.get("type") == "clip" and pr.get("user_clip"):
            uses[pr["user_clip"]] = uses.get(pr["user_clip"], 0) + 1
        for pid in ([pr["photo"]] if pr.get("photo") else []) + list(pr.get("photos") or []):
            uses[pid] = uses.get(pid, 0) + 1
    bw = {i: beat_words(beats[i]) for i in stock}
    w = _weights([s for _, _, s in items] + list(bw.values()))
    chosen: Dict[int, int] = {}
    taken: Set[int] = set()

    def run_pass(unused_only: bool) -> None:
        pairs = sorted(((_score(bw[i], items[k][2], w), i, k) for i in stock for k in range(len(items))), key=lambda x: (-x[0], x[1], x[2]))
        for sc, i, k in pairs:
            if sc < MATCH_MIN:
                break
            if i in chosen or (unused_only and (k in taken or uses.get(items[k][1]["id"], 0))):
                continue
            chosen[i] = k
            taken.add(k)

    run_pass(True)
    run_pass(False)
    count = {items[k][1]["id"]: uses.get(items[k][1]["id"], 0) for k in range(len(items))}
    planned = dict(count)
    for k in chosen.values():
        planned[items[k][1]["id"]] += 1
    for i in stock:
        if i not in chosen:   # nothing fits it: the least used picture (the first one the person gave when they are all equal)
            k = min(range(len(items)), key=lambda k: (planned[items[k][1]["id"]], k))
            chosen[i] = k
            planned[items[k][1]["id"]] += 1
    for i in stock:
        kind, it, _ = items[chosen[i]]
        n = count[it["id"]]
        beats[i]["scene"] = _clip_scene(it, beats[i], n, aspect, resolution) if kind == "clip" else _photo_scene(it, beats[i])
        count[it["id"]] = n + 1
    warns.append(f"own media only: {len(stock)} stock picture(s) became the person's own media")
    return warns


# ---------------------------------------------------------------------------------------------- the clip effects, for the renderer
def clip_fx(props: Dict[str, Any]) -> Dict[str, Any]:
    """The effect props of an own clip scene, clean: `start` and `freeze` in 0..20 s (the clip's own length bounds them when it is drawn), `reverse` and `loop` booleans; nothing else, and only what is set."""
    out: Dict[str, Any] = {}
    for k in ("start", "freeze"):
        v = props.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v:
            out[k] = round(min(MAX_FX_SECONDS, max(0.0, float(v))), 2)
    for k in ("reverse", "loop"):
        if props.get(k) is True:
            out[k] = True
    return out


def clip_frame_index(props: Dict[str, Any], t: float, n: int, fps: float) -> int:
    """The frame (0..n-1) of a decoded clip of `n` frames that the scene shows `t` seconds in. Without effects: the clip plays once from its start and holds its last frame (as always).
    `freeze`: the single frame at that second. `start`: the clip plays from that second. `reverse`: the part from `start` to the end plays backwards. `loop`: the part repeats until the scene ends."""
    last = max(0, n - 1)
    fx = clip_fx(props)
    if "freeze" in fx:
        return min(last, int(fx["freeze"] * fps))
    first = min(last, int(fx.get("start", 0.0) * fps))
    span = last - first + 1
    k = int(max(0.0, t) * fps)
    if fx.get("loop"):
        k %= span
    k = min(k, span - 1)
    return last - k if fx.get("reverse") else first + k
