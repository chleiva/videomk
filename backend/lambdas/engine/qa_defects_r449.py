"""R449 (docs/QA_DEFECTS2_R449.md): deterministic helpers for the defects the R448 verification found on a fresh Apollo 11 QA video. No model, no network, USD 0. Everything here is read only behind the existing
knobs (`sourcing_v2_on`, `media_invariant_on`, `flow_v2_on`, `text_contrast_on`); with the knobs off nothing in this module runs.

  anchor / applies        E1, density   the mission a video is about ("Apollo 11", 1969), and whether a beat is about it (a beat that names 1961 or Apollo 13 is not)
  subject_terms/ladders   E1, density   what to ask the NASA library and Wikimedia Commons for a beat of that mission: the mission, then the beat's own names and the event word of the vocabulary, most specific first
  severity                E1, E8        a guard reason is HARD (another mission number, year, ship or event: the picture is never used) or SOFT (a programme the beat does not name: used only as the last resort, marked)
  short_label             E7            a lower third never ends mid-phrase
  repair_pacing           E3            a stretch of more than 10 s with no picture is repaired from the nearest picture of the video
"""
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import qa_defects_r440 as qd
from . import query_rewrite as qr

# ----------------------------------------------------------------------------- the mission a video is about
_SPACE = frozenset({"apollo", "gemini", "soyuz", "vostok", "voskhod", "artemis", "skylab", "salyut", "sputnik", "voyager", "challenger", "sts"})


def anchor(topic: str) -> Dict[str, Any]:
    """The numbered mission the video is about, from its title and description: {"name": "Apollo 11", "prog": "apollo", "num": 11, "years": [1969]}; {} when the text names none, or two different ones
    equally often (a comparison). The year filter of the NASA library comes from the years the text names."""
    t = str(topic or "")
    count: Dict[Tuple[str, int], int] = {}
    first: Dict[Tuple[str, int], int] = {}
    for m in qd._MISSION.finditer(t):   # noqa: SLF001 - the same reading of a mission name as the guard
        name, raw = m.group(1).lower(), m.group(2)
        n = qd._num(raw) if raw else None   # noqa: SLF001
        if n is None or name not in _SPACE:
            continue
        k = (name, n)
        count[k] = count.get(k, 0) + 1
        first.setdefault(k, m.start())
    if not count:
        return {}
    best = sorted(count, key=lambda k: (-count[k], first[k]))
    if len(best) > 1 and count[best[0]] == count[best[1]] and first[best[1]] < first[best[0]] + 400 and best[0][0] != best[1][0]:
        return {}
    prog, num = best[0]
    name = f"{prog.upper()}-{num}" if prog == "sts" else f"{prog.title()} {num}"
    ys = sorted(y for y in qd.years_of(t) if 1950 <= y <= 2100)
    return {"name": name, "prog": prog, "num": num, "years": ys}


def applies(anc: Dict[str, Any], beat_text: str) -> bool:
    """The beat is about the mission: it names no other mission or number, and no year away from the video's (a beat about 1961, or Apollo 13, is not)."""
    if not anc:
        return False
    for name, nums in qd.missions(beat_text).items():
        if name != anc["prog"] or (nums and anc["num"] not in nums):
            return False
    yrs = qd.years_of(beat_text)
    ay = anc.get("years") or []
    if yrs and ay and all(min(abs(y - a) for a in ay) >= qd.YEAR_GAP for y in yrs):
        return False
    return True


def year_range(anc: Dict[str, Any]) -> Optional[Tuple[int, int]]:
    ys = anc.get("years") or []
    return (min(ys), max(ys)) if ys and max(ys) - min(ys) <= 2 else None


def beat_years(text: str) -> Optional[Tuple[int, int]]:
    """The years a beat names (query, alt or narration), as the NASA library's `year_start`, `year_end`: None when it names none or years far apart."""
    ys = sorted(y for y in qd.years_of(text) if 1800 <= y <= 2100)
    return (ys[0], ys[-1]) if ys and ys[-1] - ys[0] <= 2 else None


# ----------------------------------------------------------------------------- what to ask for
# Words of the scene -> the words the picture libraries use for the same thing (the NASA library's captions say "liftoff", "lunar module", "splashdown", "recovery").
EVENT_WORDS: Tuple[Tuple[frozenset, Tuple[str, ...]], ...] = (
    (frozenset("launch launched launches launching liftoff lifted lifting blast blasted rocket saturn pad countdown".split()), ("liftoff", "launch")),
    (frozenset("land landed landing lands touchdown touched descent lander module lm".split()), ("lunar module", "landing")),
    (frozenset("walk walked walking steps step surface standing moonwalk footprint flag".split()), ("lunar surface", "astronaut")),
    (frozenset("splash splashdown splashed parachute parachutes recovery pacific capsule carrier ocean returned return home".split()), ("splashdown", "recovery")),
    (frozenset("orbit orbited orbiting orbits command docking rendezvous".split()), ("command module", "orbit")),
    (frozenset("crew astronauts astronaut portrait".split()), ("crew",)),
)
_ING = re.compile(r"^[a-z]{3,}ing$")


def _norm_tokens(text: str) -> List[str]:
    return [w for w in qr.norm(text).split() if w]


def split_run(tokens: Sequence[str]) -> List[str]:
    """The sub-names of a long run of capitalised words ("Lunar Module Eagle Tranquility Base" is two names): the first half, the second half, then the first two words of the first half. A run of 3 words or fewer is one name."""
    toks = [t for t in tokens]
    n = len(toks)
    if n < 4:
        return []
    cut = n - n // 2
    out = [" ".join(toks[:cut]), " ".join(toks[cut:])]
    if cut >= 3:
        out.append(" ".join(toks[:2]))
    return out


def subject_terms(query: str, alt: str, anc: Dict[str, Any], narration: str = "") -> List[str]:
    """The names of the beat, most specific first, without the mission's own words and without a generic word alone ("Moon"); a run of more than three capitalised words is split into its names."""
    skip = set(_norm_tokens(anc.get("name", ""))) | {anc.get("prog", "")} if anc else set()
    out: List[str] = []
    seen: set = set()

    def add(ph: str) -> None:
        words = [w for w in ph.split() if qr.norm(w) not in skip]
        ph = " ".join(words).strip()
        n = qr.norm(ph)
        if ph and n and n not in seen and not qr.is_generic(ph) and n not in qr.COMMON_INITIAL:
            seen.add(n)
            out.append(ph)

    for e in qr.entities(query, alt, narration, generic_last=True):
        parts = split_run(e.tokens)
        for ph in (parts if parts else [e.text]):
            add(ph)
    return out


def event_terms(query: str, alt: str, narration: str) -> List[str]:
    """The picture libraries' words for what happens in the beat, the ones the beat's own words (query and alt first) hit most often first."""
    own = set(_norm_tokens(f"{query} {alt}"))
    more = set(_norm_tokens(narration))
    scored: List[Tuple[int, int, Tuple[str, ...]]] = []
    for i, (cues, words) in enumerate(EVENT_WORDS):
        s = 2 * len(own & cues) + len(more & cues)
        if s:
            scored.append((-s, i, words))
    scored.sort()
    out: List[str] = []
    for _, _, words in scored:
        for w in words:
            if w not in out:
                out.append(w)
    return out


MAX_RUNGS = 4


def ladder(query: str, alt: str, narration: str, anc: Dict[str, Any]) -> List[str]:
    """The queries for a beat of the mission, most specific first, at most MAX_RUNGS: the mission with the beat's own names ("Apollo 11 Lunar Module Eagle"), the mission with the event word ("Apollo 11 liftoff"), the mission with
    the first name and the event word, the mission alone last (every picture of it is better than a title card, the reviewer says whether it fits)."""
    a = anc["name"]
    terms, ev = subject_terms(query, alt, anc, narration), event_terms(query, alt, narration)
    rungs: List[str] = []

    def add(*parts: str) -> None:
        q = " ".join([a] + [p for p in parts if p]).strip()
        if q and all(qr.norm(q) != qr.norm(r) for r in rungs):
            rungs.append(q)

    def fresh(term: str, e: str) -> str:   # the event word is not said twice ("Lunar Module Eagle" already says "lunar module")
        return "" if e and all(w in qr.norm(term).split() for w in qr.norm(e).split()) else e

    t0 = terms[0] if terms else ""
    e0 = ev[0] if ev else ""
    if t0 and e0:
        add(t0, fresh(t0, e0))
    if e0:
        add(e0)
    if t0:
        add(t0)
    if len(terms) > 1:
        add(terms[1])
    if len(ev) > 1:
        add(ev[1])
    add()
    return rungs[:MAX_RUNGS]


def scene_terms(query: str, alt: str, years: Sequence[str] = ()) -> str:
    """The scene's own words for a text search of Wikimedia Commons or the NASA library: names and nouns, no verbs in -ing, no mood words, at most four, then the year ("Kennedy Congress 1961" for "Kennedy addressing
    Congress 1961"). "" when the scene says nothing more than a name."""
    words: List[str] = []
    for w in qr.content_words(query) + qr.content_words(alt):
        if w not in words and not _ING.match(w) and w not in qr.COMMON_INITIAL and len(w) > 2:
            words.append(w)
    ys = [y for y in years][:1]
    return " ".join(words[:4] + ys) if words else ""


# ----------------------------------------------------------------------------- guard: hard or soft
def severity(why: str) -> str:
    """"" (no mismatch), "hard" (another mission NUMBER, year, ship or event than the beat's: a wrong photograph, never used) or "soft" (a programme the beat never names: a second choice, only when nothing else exists)."""
    if not why:
        return ""
    if why.startswith("mission:") and " vs " in why:
        return "hard"
    if why.startswith(("year:", "ship:", "event:")):
        return "hard"
    return "soft"


# ----------------------------------------------------------------------------- E7: a lower third never ends mid-phrase
_PREPS = frozenset("on in into under over at with from by to near beside behind above below across through during after before as of for toward towards onto".split())


def short_label(text: str, max_words: int, max_chars: int = 80) -> str:
    """`text` when it fits; else its head phrase, cut where a participle or a preposition starts the rest ("Buzz Aldrin standing on the lunar surface" is "Buzz Aldrin"), never in the middle of a phrase; when the text
    has no such place, the words that fit with an ellipsis. Never ends on a function word, never empty."""
    words = str(text or "").split()
    if len(words) <= max_words and len(" ".join(words)) <= max_chars:
        return " ".join(words).strip(" ,.;:-–—")
    best = 0
    for j in range(1, min(len(words), max_words + 1)):
        nxt = words[j].lower().strip(",.;:")
        last = words[j - 1].lower().strip(",.;:")
        if (nxt in _PREPS or _ING.match(nxt)) and last not in qr.STOP and not _ING.match(last):
            best = j
    if best:
        return " ".join(words[:best]).strip(" ,.;:-–—")
    keep = words[:max_words]
    while len(keep) > 1 and keep[-1].lower().strip(",.;:") in qr.STOP:
        keep.pop()
    return " ".join(keep).strip(" ,.;:-–—") + "…"


# ----------------------------------------------------------------------------- E3: pacing repair
PACE_MAX_S = qd.PACE_MAX_S
_SHARP = qd._SHARP   # noqa: SLF001
_NO_REUSE = ("diagram", "map", "drawing", "illustrative")


def _runs(scenes: Sequence[Dict[str, Any]]) -> List[Tuple[float, int, int]]:
    """(seconds, first index, last index) of every stretch of scenes with no picture scene."""
    out: List[Tuple[float, int, int]] = []
    i = 0
    while i < len(scenes):
        if scenes[i].get("type") in _SHARP:
            i += 1
            continue
        j, tot = i, 0.0
        while j < len(scenes) and scenes[j].get("type") not in _SHARP:
            tot += float(scenes[j].get("duration") or 0.0)
            j += 1
        out.append((tot, i, j - 1))
        i = j
    return out


def _picture_of(sc: Dict[str, Any]) -> Optional[Tuple[str, str, str]]:
    """(asset, credit, kind) of the picture a picture scene shows (a gallery: its first shot that may be reused)."""
    p = sc.get("props") or {}
    if sc.get("type") == "image" and p.get("asset"):
        return str(p["asset"]), str(p.get("credit") or ""), str(p.get("pic_kind") or "")
    if sc.get("type") == "gallery" and p.get("assets"):
        kinds = list(p.get("pic_kinds") or [])
        for k, a in enumerate(p["assets"]):
            kind = kinds[k] if k < len(kinds) else ""
            if a and kind not in _NO_REUSE:
                cr = list(p.get("credits") or [])
                return str(a), str(cr[k] if k < len(cr) else ""), kind
    return None


def repair_pacing(scenes: List[Dict[str, Any]], plan: Dict[str, Any]) -> Dict[str, Any]:
    """While a stretch of more than PACE_MAX_S seconds has no picture scene and holds a TITLE scene (the beat whose picture was not found: its words are one line), that title scene becomes a picture scene: the picture of the nearest
    picture scene of the video (the one nearer first, a picture that may be reused: not a diagram, a map, an illustration), moving the other way than its neighbour, the title's words as its lower third and the
    notice that it only illustrates (never a backdrop, never labelled as the thing). The title scene nearest to the middle of the stretch goes first. Scenes are changed in place. -> {"converted": [scene ids], "before": s, "after": s}."""
    before = max([r[0] for r in _runs(scenes)] or [0.0])
    done: List[str] = []
    for _ in range(4):
        runs = [r for r in _runs(scenes) if r[0] > PACE_MAX_S]
        if not runs:
            break
        tot, a, b = max(runs)
        mid = (a + b) / 2.0
        titles = [k for k in range(a, b + 1) if scenes[k].get("type") == "title" and (scenes[k].get("props") or {}).get("title") and float(scenes[k].get("duration") or 0.0) >= 2.0]
        if not titles:
            break
        pics = {k: _picture_of(sc) for k, sc in enumerate(scenes) if sc.get("type") in ("image", "gallery")}
        pics = {k: v for k, v in pics.items() if v}
        done_any = False
        for k in sorted(titles, key=lambda k: (abs(k - mid), k)):
            near = sorted(pics, key=lambda j: (abs(j - k), j > k))
            if not near:
                break
            j = near[0]
            asset, credit, _kind = pics[j]
            sc = scenes[k]
            props = sc.get("props") or {}
            label = str(props.get("title") or "").strip()
            nxt = (scenes[j].get("props") or {}).get("ken_burns") or "in"
            motion = "right" if nxt in ("left", "in", "out") else "left"
            new = {"asset": asset, "alt": label, "ken_burns": motion, "pic_kind": "illustrative", "reused": True, **({"credit": credit} if credit else {})}
            if props.get("overlay"):
                new["overlay"] = props["overlay"]
            sc["type"], sc["props"] = "image", new
            done.append(str(sc.get("id")))
            done_any = True
            break
        if not done_any:
            break
    return {"converted": done, "before": round(before, 1), "after": round(max([r[0] for r in _runs(scenes)] or [0.0]), 1)}
