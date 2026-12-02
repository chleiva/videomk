"""Slide animations and transitions as a small typed model (R395 prototype; NOT wired into the converter yet, see docs/DECK_FIDELITY_R395.md section 6).

Reads `p:timing` (the build animations) and `p:transition` of one slide element and returns:
  * ordered build STEPS: one per click (an entrance effect group started by a click); With Previous and After Previous effects belong to the step of the click that
    started them, with their offset in milliseconds;
  * per effect: the shapes (and paragraph ranges) that appear or disappear, the effect kind mapped to the few we can render well
    (appear, fade, wipe, fly, zoom; anything else becomes fade and is listed in `notes`), delay and duration;
  * what we cannot do (`unsupported`: motion paths, emphasis, trigger-by-shape, audio/video, by-series chart and SmartArt builds, background builds), so the caller can warn;
  * the slide transition mapped to the engine's (`cut` or `crossfade`).
Pure and deterministic: only lxml elements in, plain dataclasses out; no I/O, no network, no model. Input is untrusted: every number is clamped and counts are bounded.
Any problem returns an empty model (`ok=False`), and the caller shows the final-state slide exactly as today.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "p14": "http://schemas.microsoft.com/office/powerpoint/2010/main",
}
MAX_STEPS = 60
MAX_EFFECTS = 400
MAX_MS = 60_000

# presetID -> our kind, by class. IDs are PowerPoint's preset numbering; anything not listed is substituted by fade (and noted).
_ENTR = {1: "appear", 10: "fade", 22: "wipe", 2: "fly", 23: "zoom", 53: "zoom", 31: "zoom"}
_EXIT = {1: "appear", 10: "fade", 22: "wipe", 2: "fly", 23: "zoom", 53: "zoom", 31: "zoom"}   # "appear" on an exit = disappear
_DIR = {1: "up", 2: "right", 4: "down", 8: "left"}                                          # presetSubtype for fly and wipe: the side it comes from
_SPD_MS = {"fast": 500, "med": 750, "slow": 1000}
_TRANSITIONS = {   # element local name -> (our name, mapped engine transition)
    "cut": ("cut", "cut"), "fade": ("fade", "crossfade"), "dissolve": ("dissolve", "crossfade"), "push": ("push", "crossfade"), "wipe": ("wipe", "crossfade"),
    "cover": ("cover", "crossfade"), "pull": ("pull", "crossfade"), "split": ("split", "crossfade"), "zoom": ("zoom", "crossfade"), "randomBar": ("randomBar", "crossfade"),
    "blinds": ("blinds", "crossfade"), "checker": ("checker", "crossfade"), "circle": ("circle", "crossfade"), "diamond": ("diamond", "crossfade"), "plus": ("plus", "crossfade"),
    "wedge": ("wedge", "crossfade"), "wheel": ("wheel", "crossfade"), "comb": ("comb", "crossfade"), "strips": ("strips", "crossfade"), "newsflash": ("newsflash", "crossfade"),
}


@dataclass
class Effect:
    spid: int
    kind: str                       # appear | fade | wipe | fly | zoom
    cls: str                        # entr | exit
    direction: str = ""             # for fly and wipe
    start_ms: int = 0               # offset inside its step (With Previous: 0 plus its own delay; After Previous: after the effects before it)
    dur_ms: int = 0
    paragraphs: Optional[Tuple[int, int]] = None    # (first, last) paragraph index when the effect builds part of a text box; None = the whole shape
    node: str = ""                  # clickEffect | withEffect | afterEffect
    substituted: bool = False       # the real effect is richer than the kind we draw


@dataclass
class Step:
    trigger: str                    # click | auto (starts by itself when the slide appears)
    effects: List[Effect] = field(default_factory=list)

    @property
    def duration_ms(self) -> int:
        return max((e.start_ms + e.dur_ms for e in self.effects), default=0)

    @property
    def appears(self) -> List[int]:
        return sorted({e.spid for e in self.effects if e.cls == "entr"})

    @property
    def disappears(self) -> List[int]:
        return sorted({e.spid for e in self.effects if e.cls == "exit"})


@dataclass
class Transition:
    name: str                       # cut | fade | dissolve | push | ...; "none" when the slide has no transition element
    mapped: str                     # the engine's: cut | crossfade
    dur_ms: int = 0
    advance_click: bool = True
    advance_after_ms: Optional[int] = None
    through_black: bool = False


@dataclass
class SlideTiming:
    ok: bool = True
    steps: List[Step] = field(default_factory=list)
    transition: Transition = field(default_factory=lambda: Transition("none", "crossfade"))
    unsupported: List[str] = field(default_factory=list)    # stable codes, in order of first sight, no duplicates
    notes: List[str] = field(default_factory=list)          # things drawn differently from PowerPoint (substituted effects, whole-shape chart builds)
    dropped_steps: int = 0                                   # clicks that only do something we cannot show (emphasis, motion path)

    @property
    def has_builds(self) -> bool:
        return bool(self.steps)

    def hidden_before(self) -> Tuple[Set[int], Dict[int, Set[int]]]:
        """State before the first click: shapes hidden and paragraphs hidden (spid -> paragraph indexes) because an entrance effect shows them later."""
        return self.state_after(-1)

    def state_after(self, k: int) -> Tuple[Set[int], Dict[int, Set[int]]]:
        """State after step index k (-1 = before any step; auto steps count as played only when listed up to k): (hidden shapes, hidden paragraphs)."""
        entering: Set[int] = set()
        para_entering: Dict[int, Set[int]] = {}
        for st in self.steps:
            for e in st.effects:
                if e.cls != "entr":
                    continue
                if e.paragraphs is None:
                    entering.add(e.spid)
                else:
                    para_entering.setdefault(e.spid, set()).update(range(e.paragraphs[0], e.paragraphs[1] + 1))
        hidden, hidden_p = set(entering), {s: set(v) for s, v in para_entering.items() if s not in entering}
        for st in self.steps[: k + 1]:
            for e in st.effects:
                if e.cls == "entr":
                    if e.paragraphs is None:
                        hidden.discard(e.spid)
                    elif e.spid in hidden_p:
                        hidden_p[e.spid] -= set(range(e.paragraphs[0], e.paragraphs[1] + 1))
                else:
                    if e.paragraphs is None:
                        hidden.add(e.spid)
                    else:
                        hidden_p.setdefault(e.spid, set()).update(range(e.paragraphs[0], e.paragraphs[1] + 1))
        return hidden, {s: v for s, v in hidden_p.items() if v}

    def final_state(self) -> Tuple[Set[int], Dict[int, Set[int]]]:
        """What the slide looks like when every step has played. NOTE: LibreOffice's picture is the file's drawing (every shape visible), which differs from this
        when a shape has an exit effect (it is on screen in our pictures, gone in the slideshow)."""
        return self.state_after(len(self.steps) - 1)


def _q(el, path: str):
    from lxml import etree   # not el.xpath: python-pptx's element classes override xpath() with their own namespace map

    return etree.XPath(path, namespaces=NS)(el)


def _int(v: Any, default: int = 0, hi: int = MAX_MS) -> int:
    try:
        return max(0, min(hi, int(str(v))))
    except (TypeError, ValueError):
        return default


def _cond_delay(ctn) -> Tuple[int, bool, bool]:
    """(delay ms, waits for a click ('indefinite'), starts on slide begin) from the cTn's start conditions."""
    delay, click, begin = 0, False, False
    for c in _q(ctn, "p:stCondLst/p:cond"):
        d = c.get("delay")
        if d == "indefinite":
            click = True
        else:
            delay = max(delay, _int(d))
        if c.get("evt") == "onBegin":
            begin = True
    return delay, click, begin


def _kind(cls: str, preset: int, subtype: int, filt: str) -> Tuple[str, str, bool]:
    table = _ENTR if cls == "entr" else _EXIT
    kind = table.get(preset)
    substituted = kind is None
    if kind is None:
        kind = "fade"
    direction = ""
    if kind == "fly":
        direction = _DIR.get(subtype, "")
    elif kind == "wipe":
        if filt.startswith("wipe(") and filt.endswith(")"):
            direction = filt[5:-1]
        else:
            direction = _DIR.get(subtype, "")
    return kind, direction, substituted


def _effect_node(ctn, offset: int, step_unsupported: List[str], notes: List[str]) -> List[Effect]:
    node = ctn.get("nodeType") or ""
    cls = ctn.get("presetClass") or ""
    preset, subtype = _int(ctn.get("presetID"), -1, 10_000), _int(ctn.get("presetSubtype"), 0, 100)
    own_delay, _, _ = _cond_delay(ctn)
    # behaviours below this effect
    if _q(ctn, ".//p:audio | .//p:video | .//p:cmd | .//p:sndTgt"):
        step_unsupported.append("media_trigger")
        return []   # playing a sound or video is not a build; the picture shows the video's poster frame
    if _q(ctn, ".//p:animMotion") or cls == "path":
        step_unsupported.append("motion_path")
    if cls == "emph":
        step_unsupported.append("emphasis")
    if cls not in ("entr", "exit"):
        return []
    durs = [_int(c.get("dur"), 0) for c in _q(ctn, ".//p:cTn") if c.get("dur") not in (None, "indefinite")]
    dur = max(durs, default=0)
    filt = (_q(ctn, ".//p:animEffect/@filter") or [""])[0]
    kind, direction, substituted = _kind(cls, preset, subtype, filt)
    if substituted:
        notes.append(f"effect_{cls}_{preset}_drawn_as_fade")
    out: List[Effect] = []
    seen: Set[Tuple[int, Optional[Tuple[int, int]]]] = set()
    for tgt in _q(ctn, ".//p:spTgt"):
        spid = _int(tgt.get("spid"), -1, 10**9)
        if spid < 0:
            continue
        paras: Optional[Tuple[int, int]] = None
        rg = _q(tgt, "p:txEl/p:pRg")
        if rg:
            st_ = _int(rg[0].get("st"), 0, 1000)
            paras = (st_, max(st_, _int(rg[0].get("end"), st_, 1000)))
        elif _q(tgt, "p:txEl/p:charRg"):
            paras = None
            notes.append("character_range_build_drawn_whole_paragraph_box")
        if _q(tgt, "p:bg"):
            step_unsupported.append("background_build")
            continue
        if _q(tgt, "p:graphicEl/a:chart"):
            notes.append("chart_build_by_series_drawn_whole_chart")
        elif _q(tgt, "p:graphicEl/a:dgm"):
            notes.append("smartart_build_drawn_whole_graphic")
        if (spid, paras) in seen:
            continue
        seen.add((spid, paras))
        out.append(Effect(spid, kind, cls, direction, offset + own_delay, dur, paras, node, substituted))
    return out


def parse_transition(sld) -> Transition:
    tr = (_q(sld, "mc:AlternateContent/mc:Choice/p:transition") or _q(sld, "mc:AlternateContent/mc:Fallback/p:transition") or _q(sld, "p:transition") or [None])[0]
    if tr is None:
        return Transition("none", "crossfade")
    name, mapped = "other", "crossfade"
    for child in tr:
        local = child.tag.split("}")[-1] if isinstance(child.tag, str) else ""
        if local in _TRANSITIONS:
            name, mapped = _TRANSITIONS[local]
            break
        if local and child.tag.startswith("{" + NS["p14"] + "}"):   # newer PowerPoint effects (vortex, ripple, glitter, ...): drawn as a crossfade
            name = local
            break
    dur = _int(tr.get("{%s}dur" % NS["p14"]), 0)
    if not dur:
        dur = _SPD_MS.get(tr.get("spd") or "fast", 500)
    after = tr.get("advTm")
    through_black = bool(_q(tr, "p:fade[@thruBlk='1' or @thruBlk='true']"))
    return Transition(name, mapped, dur, tr.get("advClick") not in ("0", "false"), _int(after, 0) if after is not None else None, through_black)


def parse_slide_timing(sld) -> SlideTiming:
    """`sld` is the slide's root element (python-pptx: `slide._element`). Never raises: a surprise gives `SlideTiming(ok=False)` and the caller keeps today's picture."""
    try:
        return _parse(sld)
    except Exception:
        return SlideTiming(ok=False)


def _add(lst: List[str], items: List[str]) -> None:
    for i in items:
        if i not in lst:
            lst.append(i)


def _parse(sld) -> SlideTiming:
    out = SlideTiming(transition=parse_transition(sld))
    if not _q(sld, "p:timing"):
        return out
    if _q(sld, ".//p:timing//p:seq/p:cTn[@nodeType='interactiveSeq']"):
        _add(out.unsupported, ["trigger_by_shape"])
    seqs = _q(sld, ".//p:timing//p:cTn[@nodeType='mainSeq']")
    if not seqs:
        return out
    total = 0
    for click_par in _q(seqs[0], "p:childTnLst/p:par"):
        ctn = (_q(click_par, "p:cTn") or [None])[0]
        if ctn is None:
            continue
        _, _, on_begin = _cond_delay(ctn)
        trigger = "auto" if on_begin else "click"   # PowerPoint writes an onBegin condition on a first effect that starts by itself
        step = Step(trigger)
        step_unsupported: List[str] = []
        for mid in _q(ctn, "p:childTnLst/p:par"):
            mctn = (_q(mid, "p:cTn") or [None])[0]
            if mctn is None:
                continue
            offset, _, _ = _cond_delay(mctn)
            for eff in _q(mctn, "p:childTnLst/p:par"):
                ector = (_q(eff, "p:cTn") or [None])[0]
                if ector is None:
                    continue
                total += 1
                if total > MAX_EFFECTS:
                    return SlideTiming(ok=False)
                step.effects.extend(_effect_node(ector, offset, step_unsupported, out.notes))
        _add(out.unsupported, step_unsupported)
        out.notes = list(dict.fromkeys(out.notes))
        if step.effects:
            step.effects.sort(key=lambda e: e.start_ms)
            out.steps.append(step)
            if len(out.steps) > MAX_STEPS:
                return SlideTiming(ok=False)
        else:
            out.dropped_steps += 1
    return out


def parse_deck_timing(prs) -> List[SlideTiming]:
    """One SlideTiming per slide of a python-pptx Presentation, in order, hidden slides included (the caller maps indexes)."""
    return [parse_slide_timing(s._element) for s in prs.slides]


# ---- editing a copy of a slide so LibreOffice draws one build state (see the design doc, section 3) -----------------------------------------------------------------

def _hide_shape(sld, spid: int) -> bool:
    hit = False
    for c in _q(sld, f".//p:cNvPr[@id='{int(spid)}']"):
        c.set("hidden", "1")
        hit = True
    return hit


def _transparent_runs(para) -> None:
    from lxml import etree

    a = "{%s}" % NS["a"]
    for r in _q(para, "a:r | a:fld"):
        rpr = r.find(a + "rPr")
        if rpr is None:
            rpr = etree.Element(a + "rPr")
            r.insert(0, rpr)
        for old in rpr.findall(a + "solidFill") + rpr.findall(a + "noFill") + rpr.findall(a + "gradFill"):
            rpr.remove(old)
        fill = etree.Element(a + "solidFill")
        clr = etree.SubElement(fill, a + "srgbClr", val="000000")
        etree.SubElement(clr, a + "alpha", val="0")
        # solidFill comes after ln and before effectLst/highlight/latin ...; put it after a leading ln if any
        pos = 1 if (len(rpr) and rpr[0].tag == a + "ln") else 0
        rpr.insert(pos, fill)
    ppr = para.find(a + "pPr")
    if ppr is None:
        ppr = etree.Element(a + "pPr")
        para.insert(0, ppr)
    for old in ppr.findall(a + "buClr") + ppr.findall(a + "buClrTx"):
        ppr.remove(old)
    bu = etree.Element(a + "buClr")
    c = etree.SubElement(bu, a + "srgbClr", val="000000")
    etree.SubElement(c, a + "alpha", val="0")
    later = {a + n for n in ("buSzTx", "buSzPct", "buSzPts", "buFontTx", "buFont", "buNone", "buAutoNum", "buChar", "buBlip", "tabLst", "defRPr", "extLst")}
    pos = next((i for i, ch in enumerate(ppr) if ch.tag in later), len(ppr))
    ppr.insert(pos, bu)


def apply_state(sld, hidden_shapes: Set[int], hidden_paragraphs: Dict[int, Set[int]]) -> Dict[str, int]:
    """Edit the slide element IN PLACE (the caller works on a copy of the deck): hidden shapes get `hidden="1"` (LibreOffice does not draw them and nothing else moves);
    hidden paragraphs keep their space but become fully transparent (text and bullet), so the layout is the finished slide's. Returns what was hit, for tests and logs."""
    shapes = sum(1 for s in hidden_shapes if _hide_shape(sld, s))
    paras = 0
    for spid, idxs in hidden_paragraphs.items():
        if spid in hidden_shapes:
            continue
        for sp in _q(sld, f".//p:sp[p:nvSpPr/p:cNvPr[@id='{int(spid)}']]"):
            plist = _q(sp, "p:txBody/a:p")
            for i in sorted(idxs):
                if 0 <= i < len(plist):
                    _transparent_runs(plist[i])
                    paras += 1
    return {"shapes": shapes, "paragraphs": paras}
