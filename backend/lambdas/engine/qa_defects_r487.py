"""R487 (docs/QA_DEFECTS5_R487.md): deterministic helpers for the defects the R464 verification video showed (docs/QA_VERIFY_R464.md). No model, no network, USD 0. Everything here is read only behind the existing
knob `sourcing_v2_on`; with the knob off nothing in this module runs. No picture is looked at and no face is recognised: only words are compared.

  unsupported / supported_label   1   a label names only what the photograph's OWN record names (title, caption, credit): "Saturn V launch" over a press crowd whose record says "Kennedy Space Center" is
                                      "Kennedy Space Center, 1969"; "President Kennedy" over a picture whose record names nobody is no name at all (the notice alone)
  missing_person                  1   a second choice (an illustration) for a beat that asks for a person by office and name ("President Kennedy") must name that person in its record, or it is not used
  no_repeat                       2   the last net: a picture scene that shows a file (or another scan of it) an earlier scene already shows sharp, and that nobody chose by hand, becomes a text scene
  spare_candidates                3   which reviewed pictures may be stored as a beat's spare: also beside a second choice, and a second choice itself when it is a genuine picture of the video's own subject
  card_line                       4   the words of a text scene that stands for a lost picture: a whole clause ("Armstrong became the first human to walk on the Moon"), never a sentence cut with an ellipsis
"""
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from . import qa_defects_r440 as qd
from . import qa_defects_r451 as q51
from . import query_rewrite as qr

# ----------------------------------------------------------------------------- 1: a label names only what the record names
_SEG = re.compile(r"\s*[,;:|–—]\s*|\s+-\s+")
_ID_PAREN = re.compile(r"\s*\((?=[^)]*\d)[^)]*\)")                                  # "(KSC-69PC-401)", "(48275159806)", "(NASM2016-04274)"
_ID_TAIL = re.compile(r"\s+[-–]\s+[A-Za-z]{0,6}[-_ ]?\d[-\dA-Za-z_]*$")              # " - GPN-2002-000051"
_EXT = re.compile(r"\.(?:jpe?g|png|tiff?|gif|webp)$", re.I)
_YEAR = re.compile(r"^(?:1[0-9]{3}|20[0-9]{2})$")


def _record(record: Any) -> Tuple[Set[str], Set[int]]:
    words = set(qr.norm(qd.clean_text(record)).split())
    nums = {n for n in (qd._num(w) for w in words) if n is not None}   # noqa: SLF001 - "V" and "5", "XI" and "11" are one number
    return words, nums


def _has(tok: str, words: Set[str], nums: Set[int]) -> bool:
    w = qr.norm(tok)
    if not w or w in words:
        return True
    if len(w) >= 4 and (w[:-1] in words if w.endswith("s") else w + "s" in words):   # "Astronauts" and "astronaut"
        return True
    n = qd._num(w)   # noqa: SLF001
    return n is not None and n in nums


def name_tokens(label: str) -> List[str]:
    """The words of a label that NAME something: the capitalised runs ("Saturn V", "President Kennedy", "Lunar Module Eagle"), without the words that only say what kind of thing it is (president, crew, astronaut:
    engine/qa_defects_r464.people_label looks at those) and without a generic word alone ("Moon", "Earth")."""
    out: List[str] = []
    for e in qr.entities(str(label or ""), "", "", generic_last=True):
        if len(e.tokens) == 1 and (qr.is_generic(e.text) or qr.norm(e.text) in qr.COMMON_INITIAL):
            continue
        for t in e.tokens:
            w = qr.norm(t)
            if w and w not in q51._PEOPLE and w not in qr.STOP and w not in out and (len(w) >= 3 or qd._num(w) is not None):   # noqa: SLF001
                out.append(w)
    return out


def proper_names(label: str, record: Any = "") -> List[str]:
    """R504 (docs/END_HOLD_AND_PICTURE_LABELS_2026-12-04.md, "Stock-clip name lines"): the words of a label that are a PROPER name: a capitalised run that is not a lone sentence-initial capital
    ("Golden Gate Bridge", "Longs Peak", "Torre Eiffel", "NASA"), without a generic word alone. A lone capitalised first word ("Domestic cat resting ...", "Gato doméstico ...", "Paris at night")
    counts only when the record itself writes it with a capital away from its own start ("... over Longs Peak, Colorado"); a stock site's lower-case tags never make a description a name."""
    raw = qd.clean_text(record)
    rec_caps = {qr.norm(t) for t in raw.split()[1:] if t[:1].isupper()}
    out: List[str] = []
    for e in qr.entities(str(label or ""), "", "", generic_last=True):
        if len(e.tokens) == 1 and (qr.is_generic(e.text) or qr.norm(e.text) in qr.COMMON_INITIAL):
            continue
        if e.weak and not (str(e.text).isupper() and len(e.text) >= 2) and qr.norm(e.text) not in rec_caps:
            continue
        for t in e.tokens:
            w = qr.norm(t)
            if w and w not in q51._PEOPLE and w not in qr.STOP and w not in out and (len(w) >= 3 or qd._num(w) is not None):   # noqa: SLF001
                out.append(w)
    return out


def clip_name_supported(label: str, record: Any) -> bool:
    """R504: True when a stock clip may carry `label` as its name line: the label holds a proper name (`proper_names`) and every one of its naming words stands in the clip's own record (its ledger
    title: the stock site's title or tags; every clip of a montage). A descriptive phrase ("close view of a sleeping cat breathing gently", "campo abierto bajo cielo despejado") or a clip without a
    record: False (no name line; a photograph keeps its own rules)."""
    words, nums = _record(record)
    if not words:
        return False
    names = proper_names(label, record)
    return bool(names) and all(_has(w, words, nums) for w in name_tokens(label) + names)


def unsupported(label: str, record: Any) -> List[str]:
    """The naming words of `label` the record does not contain ([] when it supports the label, or when the record is empty: nothing to compare with)."""
    words, nums = _record(record)
    if not words:
        return []
    return [w for w in name_tokens(label) if not _has(w, words, nums)]


def _trim(label: str, bad: Sequence[str], words: Set[str], nums: Set[int]) -> str:
    """The label without its unsupported words, when they stand at its start or its end and a supported name is left ("Lunar Module Eagle" is "Lunar Module"); "" when nothing that names the picture is left
    ("Saturn V launch" would be "launch") or the words to drop stand in the middle."""
    toks = str(label).split()
    keep = [qr.norm(t) not in bad for t in toks]
    if True not in keep:
        return ""
    a, b = keep.index(True), len(keep) - 1 - keep[::-1].index(True)
    if not all(keep[a:b + 1]):
        return ""
    rest = toks[a:b + 1]
    while rest and qr.norm(rest[-1]) in qr.STOP:
        rest.pop()
    while rest and qr.norm(rest[0]) in qr.STOP:
        rest.pop(0)
    out = " ".join(rest).strip(" ,.;:-–—")
    left = name_tokens(out)
    return out if left and all(_has(w, words, nums) for w in left) and len(out.split()) >= 2 else ""


def record_label(title: Any, max_words: int = 5) -> str:
    """A short label in the record's OWN words, or "": the title without its id numbers; an archive dateline in capitals is its place ("KENNEDY SPACE CENTER, FLA (KSC-69PC-401)" is "Kennedy Space Center"); a title
    that names nothing (a stock library's description of what is seen, all in small letters; a file name) is no label."""
    t = _EXT.sub("", qd.clean_text(title).strip("[] "))
    t = _ID_TAIL.sub("", _ID_PAREN.sub("", t)).strip(" ,.;:-–—")
    if qd.raw_title(t):   # R503: a file's or a camera's name ("2014-10-18 Suckling His Blankey", "IMG_2041") is no label (an archive's id number, cut above, is not what makes it one)
        return ""
    if not t or re.search(r"\d{5,}|_", t):
        return ""
    letters = [c for c in t if c.isalpha()]
    if letters and sum(1 for c in letters if c.isupper()) >= 0.8 * len(letters):   # a dateline: the place before the first comma, in normal writing (short words stay as written: AFB, USS)
        t = " ".join(w if len(w) <= 3 else w.capitalize() for w in _SEG.split(t)[0].split())
    if not name_tokens(t):
        return ""
    if len(t.split()) > max_words:
        from . import qa_defects_r449 as q9
        t = q9.short_label(t, max_words)
    return t if len(t.split()) >= 2 and not t.endswith("…") else ""


def supported_label(label: str, title: Any = "", caption: Any = "", credit: Any = "", alt: Any = "", max_words: int = 5) -> Optional[str]:
    """None when the label is fine: every word of it that names a person, a thing or a place stands in the photograph's own record (its title, its caption, its credit). Else the label to show instead, "" for none:
      1. the label without the unsupported words, when a supported name is left ("Lunar Module Eagle" over "Final checkout of Apollo 11 Lunar Module" is "Lunar Module");
      2. else the other parts of what the planner wrote that the record supports, with the year when the record says it ("Saturn V launch, Kennedy Space Center, 1969" over the Kennedy Space Center press site is
         "Kennedy Space Center, 1969");
      3. else the record's own title as a label (`record_label`);
      4. else nothing ("President Kennedy" over "man in black suit standing on red and white flag": no name; a picture that only illustrates then carries the notice alone).
    A picture without a record (no title, no caption) is not judged."""
    lab = " ".join(str(label or "").split())
    record = f"{qd.clean_text(title)}. {qd.clean_text(caption)}. {qd.clean_text(credit)}"
    words, nums = _record(f"{qd.clean_text(title)} {qd.clean_text(caption)}")
    if not lab or not words:
        return None
    words, nums = _record(record)
    bad = [w for w in name_tokens(lab) if not _has(w, words, nums)]
    if not bad:
        return None
    out = _trim(lab, bad, words, nums)
    if out:
        return out
    years = {y for y in qd.years_of(qd.clean_text(f"{title} {caption}")) if 1000 <= y <= 2100}
    parts: List[str] = []
    year = ""
    for seg in (s.strip() for s in _SEG.split(str(alt or "")) if s.strip()):
        if _YEAR.match(seg):
            year = year or (seg if int(seg) in years else "")
            continue
        names = name_tokens(seg)
        if names and all(_has(w, words, nums) for w in names):
            parts.append(seg)
    if parts:
        out = parts[0] if len(parts[0].split()) <= max_words else ""
        if out:
            return f"{out}, {year}" if year else out
    out = record_label(title, max_words)
    if out and len(years) == 1 and str(next(iter(years))) not in out:
        out = f"{out}, {next(iter(years))}"
    return out


_OFFICE = r"(?:President|Vice President|Prime Minister|King|Queen|Emperor|Empress|Pope|Chancellor|Senator|Governor|General|Admiral|Captain|Commander|Colonel|Professor|Sir|Saint|Prince|Princess|Duke|Tsar|Czar|Sultan|Pharaoh)"
_PERSON = re.compile(r"\b" + _OFFICE + r"\s+((?:[A-Z][\w'’.-]*\s+){0,2}[A-Z][\w'’-]+)")


def missing_person(query: Any, alt: Any, record: Any) -> str:
    """The name of a person the beat asks for by office and name ("President Kennedy", "Queen Victoria") that the picture's own record does not contain; "" when the beat names nobody that way or the record names
    him. Used for a SECOND choice only (a picture the reviewer called an illustration): another man at a lectern is not an illustration of a named person. Words only; no face is looked at."""
    words, nums = _record(record)
    for text in (str(alt or ""), str(query or "")):
        for m in _PERSON.finditer(text):
            last = m.group(1).split()[-1]
            if len(qr.norm(last)) >= 3 and not _has(last, words, nums):
                return last
    return ""


# ----------------------------------------------------------------------------- 2: no repair shows a picture twice
_ONE = ("image", "photo_frame")


def no_repeat(scenes: List[Dict[str, Any]], plan: Dict[str, Any], text_of: Optional[Callable[[str], str]] = None) -> Dict[str, Any]:
    """The last net behind every repair: when a found picture file (or another scan of it: engine/qa_defects_r464.clusters) is sharp in two scenes or more, ONE scene keeps it and every other `image` scene that shows
    it becomes a text scene over a backdrop, with the words of its narration. Which one keeps it: a scene that is never retyped (a gallery, the person's own photo, a picture somebody chose in the editor: `pick`
    stays, even twice), else the first scene that did not get the picture from a repair (`reused`), else the first. Scenes are changed in place. -> {"retyped": [scene ids]}."""
    from . import qa_defects_r464 as q64

    try:
        twin = q64.clusters(plan)
    except Exception:   # noqa: BLE001 - never loses the timeline
        twin = {}
    beats = {str(b.get("id") or "s%d" % (i + 1)): b for i, b in enumerate(plan.get("beats") or [])}

    def fid(a: Any) -> str:   # only stored pictures with a content hash count, as in R451 (a library drawing or a person's photo is only ever equal to itself and is not judged here)
        f = q51.file_id(a)
        return twin.get(f, f) if f else ""

    uses: Dict[str, List[Tuple[int, bool]]] = {}   # file -> [(scene index, may be retyped)]
    for k, sc in enumerate(scenes):
        p = sc.get("props") or {}
        t = sc.get("type")
        files = [p.get("asset")] if t in ("image", "clip", "photo_frame") else list(p.get("assets") or []) if t in ("gallery", "photo_collage") else []
        beat = beats.get(str(sc.get("id"))) or {}
        own = bool(p.get("photo") or p.get("user") or p.get("user_clip") or beat.get("pick") or (beat.get("media") or {}).get("pick"))
        for f in {fid(a) for a in files if a} - {""}:
            uses.setdefault(f, []).append((k, t in _ONE and not own))
    drop: Set[int] = set()
    for f, us in uses.items():
        if len(us) < 2:
            continue
        soft = [k for k, can in us if can]
        if len(soft) == len(us):   # every use may go: the first that no repair made stays
            keep = next((k for k in soft if not (scenes[k].get("props") or {}).get("reused")), soft[0])
            soft = [k for k in soft if k != keep]
        drop.update(soft)
    done: List[str] = []
    for k in sorted(drop):
        sc = scenes[k]
        p = sc.get("props") or {}
        beat = beats.get(str(sc.get("id"))) or {}
        narration = str(beat.get("narration") or "").strip()
        text = (text_of or card_line)(narration) if narration else str(p.get("alt") or "").strip()
        sc["type"], sc["props"] = "title", {"title": text, "subtitle": "", "backdrop": {"kind": "auto"}}
        done.append(str(sc.get("id")))
    return {"retyped": done}


# ----------------------------------------------------------------------------- 3: which reviewed pictures may be a spare
def spare_candidates(also: Sequence[Dict[str, Any]], seconds: Sequence[Dict[str, Any]], chosen: str, exact: bool, key: Callable[[Dict[str, Any]], str], guard: Callable[[Dict[str, Any]], str],
                     genuine: Callable[[Dict[str, Any]], bool]) -> List[Dict[str, Any]]:
    """The pictures that may be stored as a beat's spare, best first; every one of them was LOOKED AT by the reviewer and passed (nothing nobody reviewed is ever used):
      * `also`: the other pictures the reviewer named beside its choice;
      * `seconds`: the second choices the reviewer took in the groups it was shown ({"c": candidate, "kind", "guard"?}) and that were not used for the beat: photographs only (never a diagram, a map, a drawing).
    Gates here: not the beat's own picture, nothing the mission and year guard has anything against, a record of its own (a title: its label can only come from there), and
      * beside an EXACT pick: an `also` as it is (R464), a second choice only when it is a genuine picture of the video's own subject;
      * beside a SECOND choice (R487: four of the five pictures of the R464 video): only genuine pictures of the video's own subject, from either list.
    The size and strip gate and the scan signature are applied where the picture is downloaded (engine/qa_defects_r464.pick_spare)."""
    out: List[Dict[str, Any]] = []
    seen = {str(chosen or "")}

    def take(c: Dict[str, Any], need_genuine: bool) -> None:
        k = key(c)
        if k in seen or not str(c.get("alt") or "").strip() or guard(c):
            return
        if need_genuine and not genuine(c):
            return
        seen.add(k)
        out.append(c)

    for c in also or []:
        take(c, not exact)
    for s in seconds or []:
        if isinstance(s, dict) and isinstance(s.get("c"), dict) and str(s.get("kind") or "") == "illustrative" and not s.get("guard"):
            take(s["c"], True)
    return out


def spare_rank(spare: Dict[str, Any], beat: Dict[str, Any], props: Dict[str, Any]) -> Tuple[int, int]:
    """How well a spare suits the scene it would be shown on, smaller is better: (0 for a genuine picture of the video's own subject else 1, minus the number of words its record shares with the beat). The beat's
    words are its narration's and label's names and the picture libraries' words for what happens in it (engine/qa_defects_r449.event_terms: "walk on the Moon" is "lunar surface"); the record is the spare's title,
    id, caption and the question it was found for. Words only."""
    from . import qa_defects_r449 as q9

    text = " ".join([str(beat.get("narration") or ""), str(props.get("title") or props.get("label") or "")])
    want = {w for w in qr.content_words(text) if len(w) >= 4}
    for term in q9.event_terms("", str(props.get("label") or props.get("title") or ""), str(beat.get("narration") or "")):
        want.update(qr.norm(term).split())
    led = spare.get("ledger") or {}
    have = set(qr.norm(qd.clean_text(f"{led.get('title') or ''} {led.get('id') or ''} {led.get('entity') or ''} {spare.get('caption') or ''}")).split())
    return (0 if spare.get("genuine") else 1, -len(want & have))


# ----------------------------------------------------------------------------- 4: the words of a text scene that stands for a lost picture
_LEAD = re.compile(r"^(?:and then|and so|then|and|but|so|next|after that|afterwards|later|finally|meanwhile)[,]?\s+", re.I)
CARD_WORDS = 12
CARD_CHARS = 64


def card_line(narration: str) -> str:
    """A whole thought for the text scene of a beat whose picture was not found: the first sentence, or its first clause, without the word that only joins it to the sentence before ("Then"), when it has at most
    CARD_WORDS words and CARD_CHARS characters ("Armstrong became the first human to walk on the Moon"); else what engine/plan.card_text gives (a short clause, or the first words with an ellipsis)."""
    from .plan import card_text

    text = " ".join(str(narration or "").split())
    first = re.split(r"(?<=[.!?…。！？])\s+", text, 1)[0].strip().rstrip(".。")
    for cand in (first, re.split(r"\s*[,;:—–]\s+|\s+-\s+", first, 1)[0].strip()):
        c = _LEAD.sub("", cand, count=1).strip()
        if c and c != cand:
            c = c[:1].upper() + c[1:]
        if c and 3 <= len(c.split()) <= CARD_WORDS and len(c) <= CARD_CHARS and '"' not in c and "“" not in c:
            return c
    return card_text(text)
