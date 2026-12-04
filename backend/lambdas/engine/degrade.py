"""The degrade ladder: planned, recorded fallbacks in place of "text card or failed video" (docs/AI_FLOW_REDESIGN.md section 4.5 and appendix A9, slice 6).

Until now a chart, map, equation or diagram whose props the checks refused after the two repair rounds became the same title card as every other scene, and a script whose only fault
was its length failed the video. Here each ELEMENT has an ordered list of rungs, as data (`LADDERS`):

    retry          the existing repair rounds with the validator's feedback (engine/v3/stages.py, at most two per stage; nothing is recorded: the creator got what was asked)
    simpler        a simpler variant of the same kind, made by code from what the writer answered (a bar chart of the pairs that are numbers, a map of the one place, the steps that typeset)
    other_visual   a different visual that still carries the same information (the key number on a card, a photograph of the place with its name, the formula as text, a list of the parts)
    text_card      LAST: the title card of before, never silent: it has its own typed code

A rung is taken only when it still tells the truth of the scene: every number, name and formula it shows comes from the writer's own props or from the narration; nothing is invented.
Every rung below the first writes a typed note (common/delivery.py `note`) with what was asked, what was delivered, the rung and why; the delivery record turns it into one plain line in
English or Spanish.

The script and the fact claim have ladders too (the same table, so the order is data and is tested as data):
    script   repair rounds -> deterministic trim or extend (exists) -> the best valid sheet when only the length is off by at most LENGTH_MARGIN (10 %), delivered with an honest note ->
             beyond that ONE more repair round -> fail and refund (never silently). Owner decision 2 of 3 Dec 2026. `script_verdict` is the rule; engine/v3/stages.write_beat_sheet applies it.
    fact     supported by the notes -> stated generally (the rewrite) -> the unverified sentence dropped by code -> kept, and listed as not checked (R461; the codes exist)

Refunds (owner decision 7): only an item with its OWN explicit price that was asked and not delivered is returned, through the existing mechanism (common/edit_refund.py). No element of
these ladders has a price of its own, so no swap made here is ever refunded: `PRICED` is the whole list and `refunds_due` is the only place that decides.

Knob `degrade_ladder_on` (common/plans.py, travels with the `ai` knobs). OFF: nothing here is called and the plan step is byte for byte what it was.
Pure: no model, no AWS, no clock. No new model call is made by a rung; the one new paid path is the script's extra repair round (see `EXTRA_ROUND` and docs/AI_FLOW_REDESIGN.md A9).
"""
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from common import ai_knobs
from common.delivery import note as _note

KNOB = "degrade_ladder_on"
LENGTH_MARGIN = 0.10      # owner decision 2: a valid script within this share of the asked length is delivered with a note
EXTRA_ROUND = 1           # beyond the margin: this many more repair rounds (one), then fail and refund
RUNG_KINDS = ("retry", "simpler", "other_visual", "text_card")
RAW = "_ladder_raw"       # the key under which the props stage hands the writer's last, refused answer to the plan validation (engine/v3/stages.write_unit)


def on() -> bool:
    return ai_knobs.on(KNOB)


def _rung(n: int, kind: str, delivered: Optional[str], code: Optional[str]) -> Dict[str, Any]:
    return {"rung": n, "kind": kind, "delivered": delivered, "code": code}


# element -> its rungs, in order. `code` None: nothing is recorded (the creator got what was asked, or an older code already says it).
LADDERS: Dict[str, List[Dict[str, Any]]] = {
    "chart": [_rung(1, "retry", "chart", None), _rung(2, "simpler", "simpler chart", "chart_simpler"), _rung(3, "other_visual", "key number", "chart_as_stat"),
              _rung(4, "text_card", "text card", "chart_as_text_card")],
    "map": [_rung(1, "retry", "map", None), _rung(2, "simpler", "simpler map", "map_simpler"), _rung(3, "other_visual", "photograph of the place", "map_as_photo"),
            _rung(4, "text_card", "text card", "map_as_text_card")],
    "equation": [_rung(1, "retry", "equation", None), _rung(2, "simpler", "fewer steps", "equation_simpler"), _rung(3, "other_visual", "formula as text", "equation_as_formula_card"),
                 _rung(4, "text_card", "text card", "equation_as_text_card")],
    "diagram": [_rung(1, "retry", "diagram", None), _rung(2, "simpler", "simpler diagram", "diagram_simpler"), _rung(3, "other_visual", "list", "diagram_as_list"),
                _rung(4, "text_card", "text card", "diagram_as_text_card")],
    "script": [_rung(1, "retry", "script", None), _rung(2, "deterministic", "trimmed or lengthened", None), _rung(3, "best_valid", "kept, a little off the length", "script_length_off"),
               _rung(4, "extra_repair", "repaired once more", "script_extra_repair"), _rung(5, "fail", "failed and refunded", "script_failed_length")],
    "fact": [_rung(1, "supported", "supported", None), _rung(2, "stated_generally", "stated generally", "facts_rewritten"), _rung(3, "sentence_dropped", "sentence removed", "fact_sentence_dropped"),
             _rung(4, "kept_unchecked", "kept, listed as not checked", None)],
}
# scene type -> the element whose ladder it walks
FAMILY: Dict[str, str] = {**{t: "chart" for t in ("chart", "pie", "area", "stacked", "scatter", "bar_race")}, "map": "map", "equation": "equation",
                          **{t: "diagram" for t in ("diagram", "flowchart", "timeline", "steps", "sequence", "funnel")}}
ORDERED = ("flowchart", "steps", "sequence", "funnel", "timeline")   # their parts follow one another: a list of them is numbered by its order
BUDGET_CODES = {"map_as_photo": "map_as_photo_budget", "equation_as_formula_card": "equation_as_formula_card_budget"}   # the same rung reached because the video had its number of maps / equations


def ladder_of(stype: str) -> Optional[List[Dict[str, Any]]]:
    return LADDERS.get(FAMILY.get(stype, ""))


def rung(element: str, kind: str) -> Dict[str, Any]:
    return next(r for r in LADDERS[element] if r["kind"] == kind)


# ================================================================================================ what the writer's own answer still holds
_LABEL_KEYS = ("label", "name", "title", "text", "category", "x", "date", "year", "stage", "step", "event", "what")
_VALUE_KEYS = ("value", "y", "amount", "count", "n", "percent", "share", "total", "size", "number")
_LIST_KEYS = ("data", "points", "series", "items", "bars", "slices", "segments", "values", "rows", "nodes", "events", "steps", "stages", "entries", "blocks", "parts", "layers")
_NUMBER = re.compile(r"(?<![\w.,])([$€£]\s?)?(\d[\d.,]*\d|\d)(\s?(?:%|percent|por ciento|million|billion|trillion|millones|mil millones|thousand|mil|k|m|bn|°C|°F|km|kg|years|años))?", re.I)


def _text(v: Any, n: int = 80) -> str:
    return " ".join(str(v).split())[:n].strip() if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""


def _number(v: Any) -> Optional[float]:
    from . import plan as plan_mod
    try:
        return plan_mod._num(v)   # noqa: SLF001 - the sanitizer's own reading of a number (locale-aware)
    except (ValueError, TypeError):
        return None


def _first(d: Dict[str, Any], keys: Sequence[str], want: Callable[[Any], Any]) -> Any:
    for k in keys:
        if k in d and want(d[k]) not in (None, ""):
            return want(d[k])
    return None


def pairs(props: Any) -> List[Tuple[str, float]]:
    """(label, number) pairs the writer's props really hold, whatever their shape: `labels` beside `values` (the shorter of the two), or a list of {label, value}-like objects or
    [label, value] rows under any usual key. Only pairs whose value IS a number; nothing is guessed."""
    if not isinstance(props, dict):
        return []
    out: List[Tuple[str, float]] = []
    labels, values = props.get("labels"), props.get("values")
    if isinstance(labels, (list, tuple)) and isinstance(values, (list, tuple)):
        for lab, val in zip(labels, values):
            if _text(lab, 16) and _number(val) is not None:
                out.append((_text(lab, 16), _number(val)))
    if len(out) >= 2:
        return out[:8]
    for key in _LIST_KEYS:
        rows = props.get(key)
        got: List[Tuple[str, float]] = []
        for row in rows if isinstance(rows, (list, tuple)) else []:
            if isinstance(row, dict):
                lab, val = _first(row, _LABEL_KEYS, lambda v: _text(v, 16)), _first(row, _VALUE_KEYS, _number)
            elif isinstance(row, (list, tuple)) and len(row) >= 2:
                lab, val = _text(row[0], 16), _number(row[1])
            else:
                continue
            if lab and val is not None:
                got.append((lab, val))
        if len(got) > len(out):
            out = got
    return out[:8]


def labels(props: Any) -> List[str]:
    """The named parts the writer's props really hold (nodes, events, steps ...), in order, without repeats."""
    if not isinstance(props, dict):
        return []
    best: List[str] = []
    for key in _LIST_KEYS:
        rows = props.get(key)
        got: List[str] = []
        for row in rows if isinstance(rows, (list, tuple)) else []:
            if isinstance(row, dict):
                lab = _first(row, ("label", "title", "text", "name", "step", "stage", "event", "what"), lambda v: _text(v, 70)) or ""
                date = _first(row, ("date", "year", "when"), lambda v: _text(v, 12)) or ""
                lab = f"{date}: {lab}" if date and lab else (lab or date)
            else:
                lab = _text(row, 70)
            if lab and lab.lower() not in {g.lower() for g in got}:
                got.append(lab)
        if len(got) > len(best):
            best = got
    return best[:8]


def events(props: Any) -> List[Dict[str, str]]:
    """{date, label} of a timeline's events, read from odd shapes too ("1969: the landing", {year, text})."""
    out: List[Dict[str, str]] = []
    rows = props.get("events") if isinstance(props, dict) else None
    for row in rows if isinstance(rows, (list, tuple)) else []:
        if isinstance(row, dict):
            date = _first(row, ("date", "year", "when"), lambda v: _text(v, 12)) or ""
            lab = _first(row, ("label", "title", "text", "event", "what", "name"), lambda v: _text(v, 80)) or ""
        else:
            m = re.match(r"^\s*([^:–—-]{1,12})\s*[:–—-]\s+(.+)$", _text(row, 100))
            date, lab = (m.group(1).strip(), m.group(2).strip()) if m else ("", "")
        if date and lab:
            out.append({"date": date, "label": lab})
    return out[:6]


def places(props: Any) -> List[str]:
    """The place names a map's props hold, in order, without repeats (any mode, any usual key)."""
    if not isinstance(props, dict):
        return []
    out: List[str] = []

    def add(v: Any) -> None:
        if isinstance(v, dict):
            for k in ("name", "place", "from", "to"):
                add(v.get(k))
        elif isinstance(v, (list, tuple)):
            for x in v[:8]:
                add(x)
        else:
            s = _text(v, 60)
            if s and not re.fullmatch(r"[\d\s.,-]+", s) and s.lower() not in {o.lower() for o in out}:
                out.append(s)
    for key in ("focus", "regions", "points", "stops", "places", "locations", "place", "location"):
        add(props.get(key))
    for arc in props.get("arcs") if isinstance(props.get("arcs"), (list, tuple)) else []:
        add(arc[:2] if isinstance(arc, (list, tuple)) else arc)
    return out[:6]


def formulas(props: Any) -> List[Dict[str, str]]:
    """{formula, note} of an equation's steps as the writer gave them (a single `formula` is one step)."""
    if not isinstance(props, dict):
        return []
    raw = props.get("steps") if isinstance(props.get("steps"), (list, tuple)) else ([{"formula": props.get("formula"), "note": props.get("note")}] if props.get("formula") else [])
    out = []
    for st in raw:
        st = {"formula": st} if isinstance(st, str) else st
        if isinstance(st, dict) and _text(st.get("formula"), 80):
            out.append({"formula": _text(st.get("formula"), 80), "note": _text(st.get("note"), 60)})
    return out[:6]


def key_number(props: Any, narration: str) -> Optional[Tuple[str, str]]:
    """(value, label) of the one number a chart was about: the highlighted or first pair of its props, else a single `value`, else the first number the narration says, with the
    clause that says it as its label. None when neither holds a number: a card must not invent one."""
    from . import plan as plan_mod
    p = props if isinstance(props, dict) else {}
    got = pairs(p)
    if got:
        i = p.get("highlight") if isinstance(p.get("highlight"), int) and not isinstance(p.get("highlight"), bool) and 0 <= p.get("highlight") < len(got) else 0
        lab, val = got[i]
        unit = _text(p.get("unit"), 6)
        value = (f"{val:g}" + ("" if not unit else (unit if unit in ("%", "°") else " " + unit)))[:12]
        return value, " ".join(x for x in (lab, ("· " + _text(p.get("title"), 50)) if _text(p.get("title"), 50) else "") if x)[:70]
    single = _first(p, ("value", "number", "total"), lambda v: _text(v, 12))
    if single and re.search(r"\d", single):
        return single, (_text(p.get("label"), 70) or _text(p.get("title"), 70) or plan_mod.card_text(narration))
    for sentence in re.split(r"(?<=[.!?…])\s+", " ".join(str(narration or "").split())):
        m = _NUMBER.search(sentence)
        if m and (m.group(1) or m.group(3) or len(re.sub(r"\D", "", m.group(2))) >= 2):   # a number that says something: with a unit or a sign, or of two digits or more
            value = re.sub(r"\s+", " ", m.group(0)).strip()
            if len(value) <= 12:
                return value, plan_mod.card_text(sentence, max_words=12)
    return None


# ================================================================================================ the rungs of a scene
def _try(stype: str, props: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from . import plan as plan_mod
    try:
        return {"type": stype, "props": plan_mod.sanitize_props(stype, props)}
    except (ValueError, TypeError, AttributeError, KeyError):
        return None


def _simpler(element: str, stype: str, p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    title = _text(p.get("title") or p.get("heading"), 50)
    if element == "chart":
        got = pairs(p)
        if len(got) < 2:
            return None
        return _try("chart", {"kind": "line" if str(p.get("kind")) == "line" else "bar", "title": title, "labels": [g[0] for g in got[:6]], "values": [g[1] for g in got[:6]], "unit": _text(p.get("unit"), 6)})
    if element == "map":
        names = places(p)
        return _try("map", {"mode": "focus", "focus": names[:1], **({"title": title} if title else {})}) if names else None
    if element == "equation":
        from .scenes.elements import code_math
        good = []
        for st in formulas(p):
            try:
                code_math.layout_formula(code_math._clean_text(st["formula"], 80))   # noqa: SLF001 - the typesetter's own check, one step at a time
                good.append({k: v for k, v in st.items() if v})
            except (ValueError, TypeError):
                continue
        return _try("equation", {"steps": good[:3], **({"title": title} if title else {})}) if good else None
    if element == "diagram":
        if stype == "timeline":
            ev = events(p)
            return _try("timeline", {"title": title, "events": ev}) if len(ev) >= 2 else None
        names = labels(p)
        if len(names) < 2:
            return None
        nodes = [{"id": f"n{i + 1}", "label": lab} for i, lab in enumerate(names[:6])]
        edges = [[f"n{i + 1}", f"n{i + 2}"] for i in range(len(nodes) - 1)] if stype in ORDERED else []
        return _try("diagram", {"title": title, "nodes": nodes, "edges": edges})
    return None


def _other(element: str, stype: str, p: Dict[str, Any], narration: str) -> Optional[Dict[str, Any]]:
    title = _text(p.get("title") or p.get("heading"), 50)
    if element == "chart":
        num = key_number(p, narration)
        return _try("stat", {"value": num[0], "label": num[1]}) if num else None
    if element == "map":
        names = places(p)
        if not names:
            return None
        shown = ", ".join(names[:3])
        return _try("image", {"image_query": names[0], "alt": (title + ": " + shown if title else shown)[:70]})
    if element == "equation":
        fs = formulas(p)
        plain = next((f for f in fs if not re.search(r"[\\{}]", f["formula"]) and len(f["formula"]) <= 60), None)   # only a formula a person can read as text ("E = mc^2"), never typesetting commands
        return _try("title", {"title": plain["formula"], "subtitle": plain["note"] or title}) if plain else None
    if element == "diagram":
        names = labels(p) or [f"{e['date']}: {e['label']}" for e in events(p)]
        if len(names) < 2:
            return None
        items = [(f"{i + 1}. " if stype in ORDERED and not re.match(r"^\d", lab) else "") + lab for i, lab in enumerate(names[:5])]
        return _try("bullets", {"heading": title, "items": items})
    return None


def scene(stype: str, props: Any, narration: str, *, start: str = "simpler") -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """The rung a scene of `stype` lands on once the repair rounds are used up: (the scene, {"element", "rung", "kind", "code", "delivered", "to"}); None for a scene type
    without a ladder (the caller keeps what it did). `props`: what the writer answered, unsanitized (or the valid props of a scene over its budget). `start`: "simpler", or
    "other_visual" when the same kind is not allowed at all (the video already has its number of maps, the brief refuses charts). The last rung always holds: the text card."""
    from . import plan as plan_mod
    element = FAMILY.get(stype)
    if element is None:
        return None
    p = props if isinstance(props, dict) else {}
    if isinstance(p.get(RAW), dict):
        p = p[RAW]
    made: Optional[Dict[str, Any]] = None
    for r in LADDERS[element][1:]:
        if r["kind"] == "simpler" and start == "simpler":
            made = _simpler(element, stype, p)
        elif r["kind"] == "other_visual":
            made = _other(element, stype, p, narration)
        elif r["kind"] == "text_card":
            made = plan_mod._fallback_scene(narration)   # noqa: SLF001 - the card of before, now the LAST rung
        if made is not None:
            return made, {"element": element, "rung": r["rung"], "kind": r["kind"], "code": r["code"], "delivered": r["delivered"], "to": made["type"]}
    return None   # not reached: the text card always holds


def scene_note(i: int, stype: str, step: Dict[str, Any], why: str, *, budget: bool = False) -> Any:
    """The typed note of a rung (0-based beat index, like every note of the plan step). A scene that ends as a text card keeps the sentence of before ("scene replaced"), so the
    guard that fails a plan whose scenes were mostly refused still counts it; the code is the ladder's."""
    code = BUDGET_CODES.get(step["code"], step["code"]) if budget else step["code"]
    why = " ".join(str(why or "").split())[:120]
    text = f"beat {i}: scene replaced ({why})" if step["kind"] == "text_card" else f"beat {i}: {stype} shown as {step['delivered']} ({why})"
    return _note(code, text, scene=i, asked=stype, delivered=step["delivered"], rung=step["rung"], to=step["to"])


# ================================================================================================ the script: the 10 % rule
def script_verdict(have: int, target: int, extra_rounds_used: int = 0) -> str:
    """What to do with a VALID beat sheet whose only hard problem is its length, after the repair rounds and the deterministic trim (owner decision 2, 3 Dec 2026):
        "deliver"       the narration is within LENGTH_MARGIN of the words the asked length needs: delivered, with an honest note (`script_note`);
        "repair"        beyond the margin and the one extra repair round was not used yet;
        "fail"          beyond the margin after it: the stage fails and the video is refunded (never silently: `script_failure`)."""
    if target <= 0:
        return "deliver"
    if abs(have - target) <= LENGTH_MARGIN * target + 1e-9:
        return "deliver"
    return "repair" if extra_rounds_used < EXTRA_ROUND else "fail"


def script_note(have: int, target: int, seconds: float) -> Any:
    """The honest note of a script kept a little off its length: asked and delivered in seconds (the words scaled to the asked length), shorter or longer."""
    got = round(float(seconds) * have / max(1, target))
    code = "script_length_off"
    return _note(code, f"length: the script is kept with {have} words for about {target} asked ({'shorter' if have < target else 'longer'} than asked, within {int(LENGTH_MARGIN * 100)} %)",
                 asked=f"{round(float(seconds))} s", delivered=f"{got} s", reason="script_shorter_within_margin" if have < target else "script_longer_within_margin", rung=3)


def extra_repair_note(have: int, target: int) -> Any:
    return _note("script_extra_repair", f"length: one more repair round was made for the length ({have} words for about {target} asked)", rung=4)


def script_failure(stage: str, have: int, target: int) -> Dict[str, Any]:
    """What the failed stage says when the ladder ran out (attached to the error as `v3_ladder`; the Plan step records it and makes no fresh attempt: fail and refund)."""
    return {"element": "script", "code": "script_failed_length", "stage": stage, "have": int(have), "target": int(target), "off": round(abs(have - target) / max(1, target), 3), "final": True}


# ================================================================================================ cost (R358): what the ladder's own model calls cost
LADDER_STAGES = ("s1x", "s1b")   # the extra repair round of the 10 % rule, and a repair round made only for what the brief asked (engine/v3/stages.py); every rung of a scene is code: USD 0


def ladder_cost(stages_summary: Optional[Dict[str, Any]]) -> float:
    """USD of the ladder's own model calls in a planner run (`research["v3"]["stages"]`: stage -> {cost_usd ...}): the video row's `c_ladder` (inside cost_usd; its line in
    backend/scripts/margin_report.py). 0.0 with the knob off (those stages do not exist)."""
    total = 0.0
    for name, v in (stages_summary or {}).items():
        if str(name).split(".")[0].split("+")[0] in LADDER_STAGES and isinstance(v, dict):
            total += float(v.get("cost_usd") or 0.0)
    return round(total, 6)


# ================================================================================================ refunds: only what has its own price
# item -> (the row's field that holds its own line of the price, the function of common/edit_refund.py that returns that line). The WHOLE list (owner decision 7).
PRICED: Dict[str, Tuple[str, str]] = {"extra_scenes": ("edit_supplement", "supplement"), "cutout": ("edit_cutout", "cutout"), "dub": ("edit_dub", "dub")}
NOT_DELIVERED = ("adapted", "not_available")


def refunds_due(record: Optional[Sequence[Dict[str, Any]]], row: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The priced items of a delivery record that were asked and not delivered, and were really charged on this video's row: [{"item", "field", "credits"}]. An entry is about a
    priced item only when it SAYS so (`item` in PRICED); a swapped chart, map, equation, diagram, script or fact has no price of its own and is never here."""
    out: List[Dict[str, Any]] = []
    for e in record or []:
        item = e.get("item") if isinstance(e, dict) else None
        if item not in PRICED or e.get("status") not in NOT_DELIVERED or any(o["item"] == item for o in out):
            continue
        try:
            credits = int((row or {}).get(PRICED[item][0]) or 0)
        except (TypeError, ValueError):
            credits = 0
        if credits > 0:
            out.append({"item": item, "field": PRICED[item][0], "credits": credits})
    return out


def refund_hook(video_id: str, record: Optional[List[Dict[str, Any]]], row: Optional[Dict[str, Any]], refund: Optional[Dict[str, Callable[[str], Dict[str, Any]]]] = None) -> List[Dict[str, Any]]:
    """Returns each priced item that was asked and not delivered through the EXISTING mechanism (common/edit_refund.supplement / cutout / dub: once, claim then wallet then marker)
    and writes what happened on its record entry (`refund`: {"item", "credits", "returned"}). -> what was returned. Nothing is called when nothing is due. Never raises."""
    due = refunds_due(record, row)
    done: List[Dict[str, Any]] = []
    for d in due:
        try:
            if refund is None:
                from common import edit_refund
                fn = getattr(edit_refund, PRICED[d["item"]][1])
            else:
                fn = refund[d["item"]]
            r = fn(video_id)
            back = int(r.get("credits") or 0) if not r.get("failed") else 0
        except Exception:   # noqa: BLE001 - money bookkeeping never loses the video (the refund functions log and flag their own failures)
            back = 0
        res = {"item": d["item"], "credits": back, "returned": back > 0}
        for e in record or []:
            if isinstance(e, dict) and e.get("item") == d["item"] and e.get("status") in NOT_DELIVERED:
                e["refund"] = res
                break
        done.append(res)
    return done
