"""R512 (docs/QA_DEFECTS7_R512.md): deterministic helpers for the picture defects the R510 Silk Road verification video showed (docs/QA_VERIFY_R510.md, video B). No model, no network, USD 0. Words
and the records' own fields only: no picture is looked at, no face is recognised. Read only behind the existing knob `sourcing_v2_on`; with it off none of this runs.

  shot_unnamed      1   a gallery shot that stands for a named people or place ("Nisa Parthian fortress ruins") must have a record (title, entity, caption) that names it; a stock description that names
                        nothing ("brown concrete building near green trees under blue sky") is no picture of the Parthians. Such a shot is dropped and the short-gallery rule of R492 applies
  is_description    2   a picture's strap that is (mostly) its record's own description sentence ("Intricate gold embroidery with waves and floral motifs") is no name: no strap (an illustration keeps the
                        notice alone), as R492 ruled for clips
  era_clash         3+4 a record whose thing is of a LATER era than the beat's ancient one is refused: a record that names a later dynasty or century ("Ming", "16th century"), a standing monument whose
                        visible form is later than the beat's era unless the record names the beat's own period (the Great Wall as photographed is the Ming wall: refused for "Han dynasty Great Wall"),
                        and for a vessel a record that says motor, diesel, modern, the 20th or 21st century or a year from 1900 on. Only where the beat names an ancient era (its end before 1500)
  check_shots           the timeline's pass over the gallery shots of a plan (1 and 3); `vessel_illustrative` marks a vessel picture under an ancient-era beat whose record says nothing of its era as illustrative
"""
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from . import qa_defects_r440 as qd
from . import qa_defects_r487 as q87
from . import qa_defects_r492 as q92
from . import query_rewrite as qr

# ----------------------------------------------------------------------------- 1: a gallery shot for a named people or place
def _record_text(entry: Dict[str, Any]) -> str:
    r = q92._record_of(entry)   # noqa: SLF001
    return f"{r['title']}. {r['entity']}. {r['caption']}"


def _have(text: str) -> Set[str]:
    return {q92._spell(q92._stem(w)) for w in q92._words(text)}   # noqa: SLF001


def shot_unnamed(entry: Dict[str, Any], query: Any, plan: Optional[Dict[str, Any]] = None) -> str:
    """The names a gallery shot's question asks for that its record does not carry ("" when the shot may stay): the names of the question (people, dynasties, places, monuments: "nisa parthian"), less the names
    of the video's own title (its subject: "Apollo 11" in an Apollo 11 video is judged by R451) and generic words. The shot fails only when its record names NONE of them. Not judged: the person's own photo,
    a genuine picture of the mission (R451), a shot without a record (no title, no entity), a question that names nothing."""
    if not isinstance(entry, dict) or entry.get("photo") is not None or entry.get("genuine") or entry.get("pick"):
        return ""
    rec = q92._record_of(entry)   # noqa: SLF001
    if not (rec["title"] or rec["entity"]):
        return ""
    own = {w for w in q87.name_tokens(str((plan or {}).get("title") or "")) if len(w) >= 3}
    names = [w for w in q87.name_tokens(str(query or "")) if len(w) >= 3 and w not in own and not qr.is_generic(w)]
    if not names:
        return ""
    have = _have(_record_text(entry))
    if any(q92._spell(q92._stem(w)) in have for w in names):   # noqa: SLF001
        return ""
    if rec["entity"] or q87.proper_names(rec["title"], rec["title"]) or q87.proper_names(rec["caption"], rec["caption"]):   # a record that names something else ("Apollo 11 Recovery Area" for "Apollo capsule Pacific
        return ""                                                                                                        # splashdown", "The Apollo 11 Prime Crew" for Neil Armstrong) is the reviewer's and the other rounds' to judge
    return " ".join(names)


# ----------------------------------------------------------------------------- 2: a strap that is the record's own description
DESC_MIN_WORDS = 3     # a description sentence: three words or more ...
DESC_SHARE = 0.6       # ... most of whose words stand in the record's title or caption


def is_description(label: Any, record: Any) -> bool:
    """The strap is the photograph's own description, not a name: three words or more, no proper name (a lone capital at its start is no name unless the record writes it so elsewhere), and most of its
    words are the record's own ("Intricate gold embroidery with waves and floral motifs" over a record titled so). "Colosseum", "Dhow in Indian Ocean", "City walls, Xi'an", "Chinese junk": names."""
    lab = " ".join(str(label or "").split())
    rec = qd.clean_text(record)
    words = [w for w in qr.norm(lab).split() if w not in qr.STOP]
    if len(lab.split()) < DESC_MIN_WORDS or not words or not rec:
        return False
    if q87.proper_names(lab, rec):
        return False
    have = _have(rec)
    return sum(1 for w in words if q92._spell(q92._stem(w)) in have) >= DESC_SHARE * len(words)   # noqa: SLF001


# ----------------------------------------------------------------------------- 3 + 4: a later era than the beat's
# The last year of a period a beat may name (negative = BCE). Only periods; a people that outlived its state ("Chinese", "Arab", "Greek") is no era.
PERIOD_END = {"shang": -1046, "zhou": -256, "qin": -206, "han": 220, "sui": 618, "tang": 907, "song": 1279, "yuan": 1368, "achaemenid": -330, "parthian": 224, "parthians": 224, "kushan": 375,
              "sassanid": 651, "sasanian": 651, "roman": 476, "romans": 476, "byzantine": 1453, "byzantium": 1453, "umayyad": 750, "abbasid": 1258, "mongol": 1368, "mongols": 1368, "viking": 1066,
              "vikings": 1066, "ancient": 500, "antiquity": 500, "medieval": 1500, "babylonian": -539, "assyrian": -609, "phoenician": -332, "mesopotamian": -539, "pharaonic": -332, "neolithic": -2000,
              "bronze": -800}
# The first year of a period a record may name: a thing of that period is later than a beat whose era ended before it.
PERIOD_START = {"ming": 1368, "qing": 1644, "yuan": 1271, "song": 960, "tang": 618, "ottoman": 1299, "mughal": 1526, "safavid": 1501, "colonial": 1500, "victorian": 1837, "edwardian": 1901,
                "soviet": 1917, "renaissance": 1400, "baroque": 1600}
# A standing monument whose visible form is later than its name suggests: the Great Wall as photographed is the Ming wall (1368 on). It stays for a beat of that era or later, or when its own record names the
# beat's period (a Han wall section names Han).
STANDING = {"great wall": 1368}
ANCIENT_BEFORE = 1500   # a beat "names an ancient era" when the era it names ends before this year
_CENTURY = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)[\s-]+centur(?:y|ies)(\s+(?:bce|bc|b\.c\.))?", re.I)
_BCE_YEAR = re.compile(r"\b(\d{2,4})\s*(?:bce|bc|b\.c\.)\b", re.I)
_VESSEL = re.compile(r"\b(dhows?|junks?|ships?|boats?|vessels?|caravels?|galleons?|galleys?|triremes?|sailboats?|carracks?|cogs?|longships?|barges?|cruisers?|warships?|destroyers?|tankers?|ferry|ferries|yachts?|trawlers?)\b", re.I)
_MOTOR = re.compile(r"\b(motor\w*|diesel|engine[sd]?|steam\w*|modern|20th[\s-]centur\w*|21st[\s-]centur\w*|container|cargo ship|freighter|outboard)\b", re.I)
_MODERN_YEAR = 1900


def era_end(text: Any) -> Optional[int]:
    """The last year of the era a text names, the LATEST one when it names several (a gallery line naming the Han, the Parthians and Byzantium ends in 1453), or None when it names none."""
    t = qd.clean_text(text)
    ends: List[int] = [PERIOD_END[w] for w in qr.norm(t).split() if w in PERIOD_END]
    for m in _CENTURY.finditer(t):
        n = int(m.group(1))
        ends.append(-(n - 1) * 100 if m.group(2) else n * 100)
    for m in _BCE_YEAR.finditer(t):
        ends.append(-int(m.group(1)))
    return max(ends) if ends else None


def _record_start(record: str, vessel: bool) -> Tuple[Optional[int], str]:
    """(the first year of the thing a record shows, the word that says it) or (None, ""): a later period or century it names; for a vessel, motor words or a year from 1900 on."""
    words = qr.norm(record).split()
    best: Tuple[Optional[int], str] = (None, "")

    def take(y: int, why: str) -> None:
        nonlocal best
        if best[0] is None or y > best[0]:
            best = (y, why)

    for w in words:
        if w in PERIOD_START:
            take(PERIOD_START[w], w)
    for m in _CENTURY.finditer(record):
        if not m.group(2):
            take((int(m.group(1)) - 1) * 100, m.group(0).lower())
    if vessel:
        m = _MOTOR.search(record)
        if m:
            take(_MODERN_YEAR, m.group(1).lower())
        ys = [y for y in qd.prose_years(record) if _MODERN_YEAR <= y <= 2100]
        if ys:
            take(min(ys), str(min(ys)))
    return best


def era_clash(beat_text: Any, record: Any, own_period: Any = "") -> str:
    """Why a picture record is of a LATER era than the beat ("" when it is not, or when the beat names no ancient era): "era:<what the record says> after <the beat's era end>".
    `beat_text` is what the picture stands for (a gallery shot: its own question first; a picture beat: its narration, question and alt). `own_period`: the words that, when the record names them, make a
    standing monument the beat's own (the beat's period words)."""
    end = era_end(beat_text)
    if end is None or end >= ANCIENT_BEFORE:
        return ""
    rec = qd.clean_text(record)
    vessel = bool(_VESSEL.search(qd.clean_text(beat_text))) and bool(_VESSEL.search(rec))
    start, why = _record_start(rec, vessel)
    if start is not None and start > end:
        return f"era:{why} after {end}"
    low = " " + qr.norm(rec) + " "
    mine = {w for w in qr.norm(qd.clean_text(f"{beat_text} {own_period}")).split() if w in PERIOD_END}
    for name, first in STANDING.items():
        if f" {name} " in low and first > end and not any(f" {w} " in low for w in mine):
            return f"era:{name} after {end}"
    return ""


def shot_era_text(query: Any, narration: Any) -> str:
    """What a gallery shot stands for, for the era: its own question when it names an era ("Han dynasty Great Wall ruins"), else the beat's narration."""
    return str(query or "") if era_end(query) is not None else f"{query or ''}. {narration or ''}"


def vessel_illustrative(beat_text: Any, record: Any) -> bool:
    """A vessel picture under a beat that names an ancient era, whose record says nothing of its own era (no period, no century, no year): it may stay, but only as an illustration."""
    end = era_end(beat_text)
    rec = qd.clean_text(record)
    if end is None or end >= ANCIENT_BEFORE or not (_VESSEL.search(qd.clean_text(beat_text)) and _VESSEL.search(rec)):
        return False
    return _record_start(rec, True)[0] is None and not qd.years_of(rec) and era_end(rec) is None


# ----------------------------------------------------------------------------- the timeline's pass
def check_shots(plan: Dict[str, Any], infos: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Every gallery shot found by search (never the person's own, never one chosen by hand) must name what its question names (`shot_unnamed`) and be of no later era than its own question or the beat
    (`era_clash`). A shot that fails goes; the gallery is marked `cut` so the short-gallery rule (engine/qa_defects_r492.short_galleries) labels what is left, even one shot, or makes it a text scene.
    And a vessel picture of a single picture beat that names an ancient era is marked illustrative when its record says nothing of its era (`vessel_illustrative`).
    -> (infos, {"shots_refused": [{"id", "shot", "why"}], "illustrative": [ids]}); the infos are copies where something changed."""
    beats = list(plan.get("beats") or [])
    out = [dict(x) for x in infos]
    refused: List[Dict[str, Any]] = []
    marked: List[str] = []
    for i, (b, info) in enumerate(zip(beats, out)):
        sc = b.get("scene") or {}
        p = sc.get("props") or {}
        bid = str(b.get("id") or "s%d" % (i + 1))
        narration = str(b.get("narration") or "")
        if sc.get("type") == "gallery" and not p.get("photos") and isinstance(info.get("gallery"), list) and not (b.get("pick") or (b.get("media") or {}).get("pick")):
            keep = []
            for k, g in enumerate(info["gallery"]):
                if not isinstance(g, dict) or not g.get("asset") or g.get("photo") is not None:
                    keep.append(g)
                    continue
                q = g.get("query") or ""
                why = ""
                miss = shot_unnamed(g, q, plan)
                if miss:
                    why = "unnamed:" + miss
                else:
                    clash = era_clash(shot_era_text(q, narration), _record_text(g), q)
                    why = clash
                if why:
                    refused.append({"id": bid, "shot": k, "why": why[:60]})
                    continue
                keep.append(g)
            if len(keep) != len(info["gallery"]):
                info["gallery"] = keep
                info["cut"] = True
        elif sc.get("type") == "image" and not p.get("photo") and info.get("asset") and info.get("pic_kind") != "illustrative":
            m = b.get("media") or {}
            if m.get("pick") or m.get("asset") != info.get("asset"):
                continue
            text = f"{narration}. {p.get('image_query') or ''}. {p.get('alt') or ''}"
            if vessel_illustrative(text, _record_text(m)):
                info["pic_kind"] = "illustrative"
                marked.append(bid)
    rec: Dict[str, Any] = {}
    if refused:
        rec["shots_refused"] = refused[:12]
    if marked:
        rec["illustrative"] = marked[:12]
    if not rec:
        return list(infos), {}
    return out, rec
