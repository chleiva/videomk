"""Brief problems: the checks of a beat sheet that know what the creator ASKED (docs/AI_FLOW_REDESIGN.md section 4.5 and appendix A9, slice 6; property P6 "checks know the intent").

The validators of the plan step checked form only (word counts, budgets, schemas). These check the script against the Creative Brief's reading of the request (common/creative_brief.py)
and say so in the words the repair round is sent: "the brief asked for a list of 5 ...". They ride INSIDE the existing repair rounds of the beat sheet (engine/v3/stages.py, at most two):
no round is added for them, they are never hard (a wish that the rounds did not meet never fails a video), and what was not met is said in the delivery record.

What is checked (only what the WRITER decides; music, captions and the background are typed switches enforced by code, checked by `plan_violations` only as a guard):
    structure        "top 5", "7 tips": the script numbers that many items (counted from the numbering the narration and the chapter titles really carry; not counted = not checked)
    elements wanted  "with a chart", "show a map": a beat shows one, when the menu of this video has it and a beat's narration carries what it would show
    elements refused "no charts", "sin mapas": no beat is one (and `enforce_refusals` swaps by code what the rounds left: the ladder's "another visual" rung)
    no whiteboard    "no whiteboard please": no beat is a hand-drawn board

The element wishes are read here by keyword rules (English and Spanish, precision first, the same cues as the brief's own rules), merged with the request reading's typed
`elements` and `numbering` fields when a reading is bound (`element_wishes`, `numbering_wish`; docs/AI_FLOW_REDESIGN.md A13).

Knobs: `degrade_ladder_on` AND `creative_brief_on` (there is no brief to check against without it). Off: nothing here is called. Pure: no model, no AWS, no clock.
"""
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from common import creative_brief
from common.delivery import note as _note

from . import degrade

FIELD = "brief"
CAP_SHARE = 0.4   # at most this share of the beats is named by brief problems in one round (the share the other checks use)

ELEMENT_TYPES: Dict[str, Tuple[str, ...]] = {"chart": ("chart", "pie", "area", "stacked", "scatter", "bar_race"), "map": ("map",), "equation": ("equation",),
                                             "diagram": ("diagram", "flowchart", "steps", "sequence", "funnel"), "timeline": ("timeline",)}
_NOUNS: Dict[str, str] = {
    "chart": r"(?:(?:bar|line|pie)\s+)?(?<!flow\s)(?<!flow)(?:charts?|graphs?)|gr[aá]fic[oa]s?(?:\s+de\s+(?:barras|l[ií]neas|pastel|tarta))?",
    "map": r"maps?|mapas?",
    "equation": r"equations?|formulas?|formulae|ecuaci[oó]n(?:es)?|f[oó]rmulas?",
    "diagram": r"diagrams?|flow\s?charts?|diagramas?(?:\s+de\s+flujo)?|esquemas?",
    "timeline": r"timelines?|l[ií]neas?\s+de(?:l)?\s+tiempo|cronolog[ií]as?",
}
_WANT = creative_brief._WANT[:-1] + r"|show|showing|draw|drawing|muestra|mostrar|mostrando|dibuja|dibujar)"   # noqa: SLF001 - the brief's own cues, plus the verbs of a picture
_FILL = r"(?:\s+(?:a|an|the|some|any|more|un|una|unos|unas|el|la|los|las|" + creative_brief._W + r"{3,14})){0,4}?"   # noqa: SLF001 - "with a chart", "con un gráfico", "with a chart and a map"
_NEG: Dict[str, "re.Pattern[str]"] = {}
_ASK: Dict[str, "re.Pattern[str]"] = {}
for _e, _n in _NOUNS.items():
    _NEG[_e] = re.compile(r"(?<![\w])(?P<cue>" + creative_brief._STRONG + r"|" + creative_brief._BARE + r")" + creative_brief._FILL + r"\s*(?P<noun>(?<![\w])(?:" + _n + r"))(?![\w])", re.I)   # noqa: SLF001
    _ASK[_e] = re.compile(r"(?<![\w])(?P<cue>" + _WANT + r")" + _FILL + r"\s+(?P<noun>(?:" + _n + r"))(?![\w])", re.I)
_HOW_TO = re.compile(r"(?:\bhow\s+to|\bc[oó]mo|\blearn(?:ing)?\s+to|\baprender\s+a|\babout|\bsobre)\s+$", re.I)   # "how to use a map", "a video about using charts": the thing is the topic


def element_wishes(prompt: Any) -> Dict[str, Dict[str, Any]]:
    """element -> {"stance": "want" | "refuse", "evidence"}: what the words say for sure, by the keyword rules (`keyword_element_wishes`) merged with the request reading's
    `elements` field when one is bound (knob `creative_brief_model_on`; common/brief_reading.extras_of). The merge, per element:
      * the model's reading wins when it is sure and the keyword rules are not sure of the opposite stance (they saw nothing, the same stance, or only a topic);
      * both sure and opposite: a refusal stands (the lead's rule of the earlier cross-check: never show what the creator may have refused);
      * an unsure model reading changes nothing (the keyword result stands, or no wish).
    No reading bound: exactly the keyword result."""
    kw = keyword_element_wishes(prompt)
    model = (creative_brief.model_extras(creative_brief.own_words(prompt)).get("elements") or {})
    if not model:
        return kw
    out = dict(kw)
    for e in _NOUNS:
        m, k = model.get(e), kw.get(e)
        if not isinstance(m, dict) or m.get("confidence") != "high" or m.get("stance") not in ("want", "refuse"):
            continue
        if k is not None and k["stance"] == m["stance"]:
            continue   # both agree: the keyword quote stays (the same wish)
        if k is None or m["stance"] == "refuse":
            out[e] = {"stance": m["stance"], "evidence": str(m.get("evidence") or "")[:120], "by": "model"}
    return {e: out[e] for e in _NOUNS if e in out}


def keyword_element_wishes(prompt: Any) -> Dict[str, Dict[str, Any]]:
    """element -> {"stance": "want" | "refuse", "evidence"}: only what the keyword rules read for sure. A refusal wins over a wish for the same element; a thing that is the topic
    ("how to read a map", "a world without maps") is no wish."""
    text = creative_brief.own_words(prompt)
    out: Dict[str, Dict[str, Any]] = {}
    for e in _NOUNS:
        spans: List[Tuple[int, int]] = []
        for m in _NEG[e].finditer(text):
            before, after = text[:m.start()], text[m.end():]
            strong = bool(creative_brief._STRONG_RE.match(" ".join(m.group("cue").split())))   # noqa: SLF001
            sure = (strong and not creative_brief._TOPIC_HEAD.search(before)) or (not strong and (creative_brief._CLAUSE_START.search(before) or creative_brief._POLITE_AFTER.search(after))   # noqa: SLF001
                                                                                 and not creative_brief._PLACE_AFTER.search(after))   # noqa: SLF001
            spans.append((m.start(), m.end()))
            if sure and e not in out:
                out[e] = {"stance": "refuse", "evidence": text[m.start():m.end()].strip()[:120]}
        if e in out:
            continue
        for m in _ASK[e].finditer(text):
            if any(s <= m.start() < t or s < m.end() <= t for s, t in spans) or _HOW_TO.search(text[:m.start()]) or creative_brief._TOPIC_HEAD.search(text[:m.start()]):   # noqa: SLF001
                continue
            out[e] = {"stance": "want", "evidence": text[m.start():m.end()].strip()[:120]}
            break
    return out


def list_size(prompt: Any) -> Optional[Tuple[int, str]]:
    """(N, the creator's words) when the brief's reading says the video is a list of N ("top 5", "7 tips"), surely; else None."""
    f = creative_brief.read_words(prompt).get("structure")
    m = re.fullmatch(r"list of (\d{1,2})", str((f or {}).get("value") or ""))
    if not m or not creative_brief.sure(f) or f.get("stance") != "want" or not 2 <= int(m.group(1)) <= 20:
        return None
    return int(m.group(1)), str(f.get("evidence") or "")


# R493: "Say the number of each one", "number each item", "di el número de cada uno": the creator wants to HEAR each item's number (checked on the finished script, below)
_NUMBERING = re.compile(
    r"(?<![\w])(?:(?:say|state|read\s+out|announce|call\s+out|mention)\s+(?:out\s+)?(?:the\s+)?(?:item\s+|step\s+|place\s+)?numbers?\s+of\s+(?:each|every|all)(?:\s+(?:one|item|step|of\s+them))?"
    r"|(?:say|state|read\s+out|announce|call\s+out|mention)\s+(?:out\s+)?(?:each|every|its|their)\s+(?:item'?s?\s+|step'?s?\s+)?numbers?"
    r"|numbers?\s+(?:each|every|all)\s+(?:one|item|step|of\s+them)|number\s+(?:them|the\s+(?:items|steps|points))"
    r"|(?:di|diga|digan|decir|dime|menciona|mencionar|anuncia|anunciar)\s+(?:el|los)\s+n[uú]meros?\s+de\s+(?:cada|todos|todas)(?:\s+(?:uno|una|elemento|paso))?"
    r"|(?:di|diga|digan|decir|dime|menciona|mencionar|anuncia|anunciar)\s+(?:su|sus)\s+n[uú]meros?|num[eé]r(?:a|ad|ando)(?:los|las)|num[eé]r(?:a|ad)\s+(?:cada|los|las|todos|todas)|con\s+su\s+n[uú]mero)(?![\w])", re.I)


def numbering_wish(prompt: Any) -> Optional[str]:
    """The creator's words when they ask to hear the number of each item, else None: the keyword rules (English and Spanish, precision first), else the request reading's
    `numbering` field when it is sure (any language; a wish only, there is nothing to refuse)."""
    kw = keyword_numbering_wish(prompt)
    if kw is not None:
        return kw
    m = creative_brief.model_extras(creative_brief.own_words(prompt)).get("numbering")
    return str(m.get("evidence") or "")[:120] or None if isinstance(m, dict) and m.get("confidence") == "high" else None


def keyword_numbering_wish(prompt: Any) -> Optional[str]:
    """The keyword rules alone: the creator's words when they ask to hear the number of each item, else None."""
    text = creative_brief.own_words(prompt)
    for m in _NUMBERING.finditer(text):
        if not _HOW_TO.search(text[:m.start()]):   # "how to number the pages", "cómo numerar": the topic, not a wish
            return m.group(0).strip()[:120]
    return None


def no_whiteboard(prompt: Any) -> Optional[str]:
    """The creator's words when they surely refuse the hand-drawn board, else None."""
    words = creative_brief.read_words(prompt)
    for name in ("board_scenes", "look"):
        f = words.get(name)
        if creative_brief.sure(f) and f.get("stance") == "refuse" and (name == "board_scenes" or f.get("value") == "whiteboard"):
            return str(f.get("evidence") or "")
    return None


# ------------------------------------------------------------------------------------------------ counting what a script numbers
_WORD_NUM = {w: i + 1 for i, w in enumerate("one two three four five six seven eight nine ten".split())}
_WORD_NUM.update({w: i + 1 for i, w in enumerate("uno dos tres cuatro cinco seis siete ocho nueve diez".split())})
_ORDINAL = {w: i + 1 for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split())}
for _i, _w in enumerate("primer segund tercer cuart quint sext séptim octav noven décim".split()):
    for _end in (("o", "a", "") if _w.endswith("r") else ("o", "a")):
        _ORDINAL[_w + _end] = _i + 1
_NUMW = "|".join(sorted(_WORD_NUM, key=len, reverse=True))
_ORDW = "|".join(sorted(_ORDINAL, key=len, reverse=True))
_MARKS = [re.compile(r"(?<![\w])(?:number|no\.|nº|n\.º|n[uú]mero|#)\s*(?P<d>\d{1,2}|" + _NUMW + r")(?![\w])", re.I),
          re.compile(r"(?:^|(?<=[.!?…:])\s+)(?P<d>\d{1,2})[.):]\s", re.I),
          re.compile(r"(?:^|(?<=[.!?…])\s+)[¡¿\"“]?(?P<o>" + _ORDW + r")(?![\w])\s*[,:]", re.I),
          re.compile(r"(?<![\w])(?:in|at|en(?:\s+el)?)\s+(?P<o>" + _ORDW + r")\s+(?:place|lugar|puesto)(?![\w])", re.I)]
_CHAPTER_MARK = re.compile(r"^\s*#?(?P<d>\d{1,2})\s*[.):\-–—]?\s+\S")


def numbers_of(narration: Any, chapter: Any = None) -> List[int]:
    """The item numbers one beat says out loud or carries in its chapter title ("Number three", "3. Sleep", "Third, ...", "en segundo lugar")."""
    out: List[int] = []
    text = " ".join(str(narration or "").split())
    for rx in _MARKS:
        for m in rx.finditer(text):
            g = m.groupdict()
            raw = str(g.get("d") or g.get("o") or "").lower()
            n = int(raw) if raw.isdigit() else _WORD_NUM.get(raw) or _ORDINAL.get(raw)
            if n and 1 <= n <= 20 and n not in out:
                out.append(n)
    m = _CHAPTER_MARK.match(str(chapter or ""))
    if m and 1 <= int(m.group("d")) <= 20 and int(m.group("d")) not in out:
        out.append(int(m.group("d")))
    return out


def _view(beats: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Beats of a beat sheet ({scene_type, pause, media}) or of a plan ({scene: {type}, silent}) as one shape."""
    out = []
    for b in beats or []:
        sc = b.get("scene") if isinstance(b.get("scene"), dict) else {}
        out.append({"narration": str(b.get("narration") or ""), "type": str(b.get("scene_type") or sc.get("type") or ""), "chapter": b.get("chapter"),
                    "quiet": bool(b.get("pause") or b.get("silent")), "media": bool(b.get("media") or (sc.get("props") or {}).get("photo") or (sc.get("props") or {}).get("photos") or (sc.get("props") or {}).get("user_clip"))})
    return out


def numbered_items(beats: Sequence[Dict[str, Any]]) -> Dict[int, List[int]]:
    """item number -> the beats (0-based) that say it."""
    got: Dict[int, List[int]] = {}
    for i, b in enumerate(_view(beats)):
        for n in numbers_of(b["narration"], b["chapter"]):
            got.setdefault(n, []).append(i)
    return got


_YEAR = re.compile(r"(?<!\d)(1[0-9]{3}|20[0-9]{2})(?!\d)")
_SCORES: Dict[str, Any] = {
    "chart": lambda t: len([m for m in degrade._NUMBER.finditer(t) if m.group(1) or m.group(3) or len(re.sub(r"\D", "", m.group(2))) >= 2]),   # noqa: SLF001
    "map": lambda t: len(re.findall(r"(?<![\w])(?:in|from|to|across|near|between|en|desde|hasta|entre)\s+(?:the\s+|el\s+|la\s+)?[A-ZÁÉÍÓÚÑ][\w'’-]+", t)),
    "equation": lambda t: 2 * len(re.findall(r"=|(?<![\w])(?:equals?|squared|formula|equation|igual\s+a|al\s+cuadrado|f[oó]rmula|ecuaci[oó]n)(?![\w])", t, re.I)),
    "diagram": lambda t: len(re.findall(r"(?<![\w])(?:first|then|next|finally|steps?|stages?|leads?\s+to|flows?|primero|luego|despu[eé]s|finalmente|pasos?|etapas?)(?![\w])", t, re.I)),
    "timeline": lambda t: len(set(_YEAR.findall(t))),
}


def _problem(beat: int, error: str) -> Dict[str, Any]:
    return {"beat": beat, "field": FIELD, "error": error, "hard": False}


def _quote(evidence: str) -> str:
    return f' ("{evidence}")' if evidence else ""


def sheet_problems(prompt: Any, beats: Sequence[Dict[str, Any]], types: Sequence[str], *, whole: bool = True) -> List[Dict[str, Any]]:
    """The brief problems of a beat sheet, each {beat (1-based), field: "brief", error: "the brief asked for ...", hard: False}. `whole`: the sheet is the whole video (a section of
    a long video is judged only for what one section can break: a refused element, a board). At most CAP_SHARE of the beats are named."""
    v = _view(beats)
    n = len(v)
    if not n:
        return []
    out: List[Dict[str, Any]] = []
    cap = max(1, int(n * CAP_SHARE))
    wishes = element_wishes(prompt)
    wb = no_whiteboard(prompt)
    if wb is not None:
        for i, b in enumerate(v):
            if b["type"] == "whiteboard":
                out.append(_problem(i + 1, f"the brief asked for no whiteboard{_quote(wb)}; this beat is a hand-drawn board: choose another scene type"))
    for e, w in wishes.items():
        if w["stance"] == "refuse":
            for i, b in enumerate(v):
                if b["type"] in ELEMENT_TYPES[e]:
                    out.append(_problem(i + 1, f"the brief asked for no {e}{_quote(w['evidence'])}; this beat is a `{b['type']}`: choose another scene type that shows the same thing"))
    if whole:
        for e, w in wishes.items():
            menu = [t for t in ELEMENT_TYPES[e] if t in types]
            if w["stance"] != "want" or not menu or any(b["type"] in ELEMENT_TYPES[e] for b in v):
                continue
            scored = sorted(((-_SCORES[e](b["narration"]), i) for i, b in enumerate(v) if not b["quiet"] and not b["media"]))
            if scored and -scored[0][0] >= 2:
                out.append(_problem(scored[0][1] + 1, f"the brief asked for a {e}{_quote(w['evidence'])} and no beat shows one: make this beat a `{menu[0]}` (its narration carries what a {e} shows)"))
        size = list_size(prompt)
        if size:
            want, ev = size
            got = numbered_items(beats)
            have = sorted(k for k in got if k <= max(want, 10))
            if len(have) >= 2 and len([k for k in have if k <= want]) < want:
                missing = [k for k in range(1, want + 1) if k not in got]
                free = [i for i, b in enumerate(v) if 0 < i < n - 1 and not b["quiet"] and not numbers_of(b["narration"], b["chapter"])]
                picks = [free[int((j + 0.5) * len(free) / len(missing))] for j in range(len(missing))] if len(free) >= len(missing) else free
                for i, k in zip(dict.fromkeys(picks), missing):
                    out.append(_problem(i + 1, f"the brief asked for a list of {want}{_quote(ev)}; the script numbers only {len(have)} items: make this beat item number {k} of the {want} and say its number"))
            extra = sorted(k for k in got if k > want and k <= 20)
            if len(have) >= 2 and extra and all(k in got for k in range(1, want + 1)):
                for k in extra:
                    out.append(_problem(got[k][0] + 1, f"the brief asked for a list of {want}{_quote(ev)}; this beat is item number {k}: fold it into one of the {want} items, without its number"))
    seen: set = set()
    kept = []
    for p in out:   # one brief problem per beat, the first found
        if p["beat"] not in seen and len(kept) < cap:
            seen.add(p["beat"])
            kept.append(p)
    return kept


# ------------------------------------------------------------------------------------------------ after the rounds: enforce what code can, and say what was delivered
def enforce_refusals(plan: Dict[str, Any], prompt: Any) -> List[Any]:
    """A refused element the rounds left in the plan is swapped by code for the ladder's "another visual" rung (the key number, a list of the parts, a photograph of the place;
    the text card last). -> typed notes (`element_refused_swapped`)."""
    out: List[Any] = []
    refused = {e for e, w in element_wishes(prompt).items() if w["stance"] == "refuse"}
    for i, b in enumerate(plan.get("beats") or []):
        sc = b.get("scene") or {}
        e = next((e for e in refused if sc.get("type") in ELEMENT_TYPES[e]), None)
        if e is None:
            continue
        got = degrade.scene(sc["type"], sc.get("props") or {}, str(b.get("narration") or ""), start="other_visual")
        if got is None:
            continue
        b["scene"] = got[0]
        out.append(_note("element_refused_swapped", f"beat {i}: {sc['type']} shown as {got[1]['delivered']} (the brief asked for no {e})", scene=i, asked=e, delivered=got[1]["delivered"], rung=got[1]["rung"], to=got[0]["type"]))
    return out


def record_entries(prompt: Any, plan: Dict[str, Any], record: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """The delivery-record lines of the checked wishes, measured on the FINISHED plan: the list size (met or not, with what the script numbers), each element asked for (shown, shown
    another way, or not shown) and each element refused. `record`: the record built so far; its `structure` line (the brief's "passed to the writer") is settled in place."""
    v = _view(plan.get("beats") or [])
    out: List[Dict[str, Any]] = []
    size = list_size(prompt)
    if size:
        want, ev = size
        got = numbered_items(plan.get("beats") or [])
        have = len([k for k in got if k <= want])
        if len(got) >= 2 or have == want:
            met = have == want and not [k for k in got if want < k <= 20]
            settled = {"status": "applied" if met else "adapted", "reason": "structure_met" if met else "structure_not_met", "delivered": str(len([k for k in got if k <= 20]))}
            line = next((e for e in record or [] if e.get("field") == "structure"), None)
            if line is not None:
                line.update(settled)
            else:
                out.append({"field": "structure", "asked": f"list of {want}", "source": "words", **({"evidence": ev} if ev else {}), **settled})
    ask_numbers = numbering_wish(prompt)
    if ask_numbers:   # R493: the script says each item's number (counted from the narration only: a chapter title is not heard)
        said = sorted({n for b in v for n in numbers_of(b["narration"])})
        want_n = size[0] if size else None
        met = len(said) >= 2 and (said == list(range(1, want_n + 1)) if want_n else said == list(range(1, len(said) + 1)))
        out.append({"field": "numbering", "asked": "say each number", "source": "words", "evidence": ask_numbers, "status": "applied" if met else "adapted",
                    "delivered": ", ".join(str(n) for n in said[:20]) or "none", "reason": "numbers_said" if met else "numbers_not_said"})
    swapped = {str(e.get("field") or "")[len("elements."):] for e in record or [] if str(e.get("field") or "").startswith("elements.") and e.get("status") == "adapted" and e.get("code") != "element_refused_swapped"}
    for e, w in element_wishes(prompt).items():
        base = {"field": f"elements.{e}", "source": "words", "evidence": w["evidence"]}
        shown = any(b["type"] in ELEMENT_TYPES[e] for b in v)
        if w["stance"] == "refuse":
            out.append({**base, "asked": f"no {e}", "status": "applied" if not shown else "adapted", "delivered": "none" if not shown else e, **({"reason": "element_refused_kept"} if not shown else {})})
        elif shown:
            out.append({**base, "asked": e, "status": "applied", "delivered": e, "reason": "element_shown"})
        elif swapped & set(ELEMENT_TYPES[e]):
            out.append({**base, "asked": e, "status": "adapted", "delivered": "another visual", "reason": "element_adapted"})
        else:
            out.append({**base, "asked": e, "status": "adapted", "delivered": "none", "reason": "element_not_shown"})
    return out


def _squash(text: Any) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", str(text or "").lower()).split())


def covered(unmapped: Dict[str, Any], entries: Sequence[Dict[str, Any]]) -> bool:
    """R493: is this `unmapped` wish ("no charts", "Say the number of each one") the same wish a checked entry already answers? One entry per wish: the reading model has no
    element or numbering field, so it keeps those wishes in `unmapped` ("not possible yet") while this module checks them. Same wish = the checked entry's quote and the wish's
    quote are one inside the other, and the wish's own words name the same thing (so a longer quote that also holds another wish is never dropped)."""
    wish, quote = str(unmapped.get("asked") or ""), _squash(unmapped.get("evidence") or unmapped.get("asked"))
    if not quote:
        return False
    for e in entries:
        ev = _squash(e.get("evidence"))
        if not ev or not (ev in quote or quote in ev):
            continue
        field = str(e.get("field") or "")
        if field.startswith("elements."):
            w = element_wishes(wish).get(field[len("elements."):])
            if w and ("no " in str(e.get("asked") or "")) == (w["stance"] == "refuse"):
                return True
        elif field == "numbering" and numbering_wish(wish):
            return True
        elif field == "structure" and list_size(wish):
            return True
    return False


def merge(record: List[Dict[str, Any]], entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The record with the checked entries added and every `unmapped` wish they answer left out (one entry per wish)."""
    return [e for e in record if not (e.get("field") == "unmapped" and covered(e, entries))] + list(entries)


def plan_violations(brief: Optional[Dict[str, Any]], plan: Dict[str, Any]) -> List[str]:
    """A guard, not a repair: the typed switches the brief turned on are enforced by code (music off, captions off, a still background, no board); this lists any the finished plan
    still breaks, as "<field>: asked <x>, plan has <y>" (the log line BRIEF_VIOLATION; expected: none)."""
    out: List[str] = []
    fields = (brief or {}).get("fields") or {}

    def applied(name: str) -> Optional[Dict[str, Any]]:
        f = fields.get(name)
        return f if f and f.get("status") == "applied" else None
    m, c, bg, boards = applied("music"), applied("captions"), applied("background_motion"), applied("board_scenes")
    if m and m["stance"] == "refuse" and plan.get("music"):
        out.append("music: asked none, plan has music")
    if c and c["stance"] == "refuse" and plan.get("captions") is not False:
        out.append("captions: asked off, plan has captions")
    if bg and bg["value"] == "still" and isinstance(plan.get("background"), dict) and plan["background"].get("style") not in (None, "none"):
        out.append("background_motion: asked still, plan has a moving background")
    if boards and boards["stance"] == "refuse" and any((b.get("scene") or {}).get("type") == "whiteboard" for b in plan.get("beats") or []):
        out.append("board_scenes: asked none, plan has a board")
    return out
