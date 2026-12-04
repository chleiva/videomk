"""R464 (docs/QA_DEFECTS4_R464.md): deterministic helpers for the defects the R457 verification video showed (docs/QA_VERIFY_R457.md, D1 to D6). No model, no network, USD 0. Everything here is read only behind the
existing knob `sourcing_v2_on`; with the knob off nothing in this module runs.

  unfit / fit_group / stored_unfit   D1   a picture too small for the frame (it would be blown up more than MAX_UPSCALE times) or a thin strip (wider than MAX_STRIP to 1) is refused: the next candidate, else a text scene
  people_label                       D1   a label that names people ("Astronaut on Moon") over a photograph whose own title and caption name none says the rest of what the planner wrote ("Tranquility Base, 1969")
  sig / same_sig / clusters          D2   two scans of ONE photograph (another crop, another size, another source) are one picture: a small grey signature of every stored picture, compared crop-tolerantly
  group_picture / split_group        D2   a gallery shot about one person looks at the group portrait last
  distinct_shots                     D2   a gallery never shows one photograph twice; the shot that names its own subject stays
  label_due                          D3   a picture scene whose neighbour carries no label gets its own; the gap between two lower thirds only stops crowding
  credit_name                        D4   "Creator:National Aeronautics and Space Administration (NASA)" is "NASA": field prefixes go, an agency is its short name, a credit fits its line at full size
  parse_also / pick_spare            D5   a second photograph the reviewer accepted for a beat is kept as a spare (no further model call)
  repair_pacing                      D5   a number or title scene in a stretch without a picture (more than PACE_TARGET_S, or the opening more than FIRST_MAX_S) shows a spare: a file no other scene shows
"""
import base64
import io
import json
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import qa_defects_r440 as qd
from . import qa_defects_r451 as q51
from . import query_rewrite as qr

# ----------------------------------------------------------------------------- D1: size and shape
MAX_UPSCALE = 2.5     # a stored picture is never enlarged more than this to cover the frame (the R457 strip: 7.2 times)
MAX_STRIP = 3.0       # wider than 3 to 1 (or taller than 1 to 3) is a strip: a frame can only show a slice of it
_FRAMES = {"9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350)}


def frame_px(aspect: Any = "", big: bool = False) -> Tuple[int, int]:
    """The output frame in pixels (1080p; twice that for a 4K video)."""
    w, h = _FRAMES.get(str(aspect or ""), (1920, 1080))
    return (w * 2, h * 2) if big else (w, h)


def upscale(w: int, h: int, aspect: Any = "", big: bool = False) -> float:
    """How many times a w x h picture is enlarged to COVER the frame (1.0 or less: not at all)."""
    fw, fh = frame_px(aspect, big)
    return max(fw / float(w), fh / float(h)) if w > 0 and h > 0 else 0.0


def unfit(w: Any, h: Any) -> str:
    """"strip" for a picture wider than MAX_STRIP to 1 or taller than 1 to MAX_STRIP, else "" (unknown sizes say nothing)."""
    try:
        w, h = int(w or 0), int(h or 0)
    except (TypeError, ValueError):
        return ""
    if w <= 0 or h <= 0:
        return ""
    r = w / float(h)
    return "strip" if r > MAX_STRIP or r < 1.0 / MAX_STRIP else ""


def stored_unfit(size: Sequence[int], aspect: Any = "", big: bool = False) -> str:
    """Why the picture AS STORED cannot fill the frame: "strip", or "too_small" (a landscape frame covers with the picture: it would be enlarged more than MAX_UPSCALE times). "" when it can."""
    w, h = int(size[0]), int(size[1])
    why = unfit(w, h)
    if why:
        return why
    if str(aspect or "") not in _FRAMES and upscale(w, h, aspect, big) > MAX_UPSCALE:
        return "too_small"
    return ""


def fit_group(group: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
    """The candidates that are not strips (by the size their source states) and how many were refused."""
    kept = [c for c in group if not unfit(c.get("width"), c.get("height"))]
    return kept, len(group) - len(kept)


_PEOPLE_MORE = frozenset("eva moonwalk moonwalker walks walking stands standing salutes saluting poses climbs descends descending waves waving portrait himself herself".split())
_SEG = re.compile(r"\s*[,;:|–—]\s*|\s+-\s+")


def people_label(label: str, file_text: str, alt: str = "", strict: bool = False) -> Optional[str]:
    """None when the label is fine. Else the label to show instead ("" for none): the label names people ("Astronaut on Moon") and the photograph's own title and caption, which say enough to tell (six words or
    more), name no person-word at all: the parts of the planner's alt that name no people ("Tranquility Base, 1969"), else nothing. Words only; no picture is looked at."""
    lab = " ".join(str(label or "").split())
    if not lab or not (set(qr.norm(lab).split()) & q51._PEOPLE):   # noqa: SLF001
        return None
    ft = qd.clean_text(file_text)
    words = qr.norm(ft).split()
    if (len(words) < 6 and not strict) or (set(words) & (q51._PEOPLE | _PEOPLE_MORE)):   # noqa: SLF001  (`strict`: a spare picture shown on another beat: any title is enough to tell)
        return None
    rest = [s.strip() for s in _SEG.split(str(alt or "")) if s.strip() and not (set(qr.norm(s).split()) & q51._PEOPLE)]   # noqa: SLF001
    out = ", ".join(rest[:2])
    return out if len(out) >= 4 and re.search(r"[^\W\d]{3,}", out) else ""


# ----------------------------------------------------------------------------- D2: one photograph, however it was scanned
SIG_W = 32            # the signature: the picture in grey, this many pixels wide, 4 bits a pixel (about 0.5 KB in the plan)
SIG_SAME = 22.0       # mean absolute difference (0 to 255) of the best crop match under which two signatures are one photograph (the two crew scans: 16.6; every other pair of the R448 to R457 pictures: 32 or more)
SIG_SURE = 12.0       # under this no word is needed
FLAT = 14.0           # standard deviation of the grey signature under which a picture says too little to be compared
_SCALES = tuple(k / 20.0 for k in range(12, 37))


def _grey(jpeg: bytes):
    from PIL import Image, ImageFilter, ImageOps

    im = Image.open(io.BytesIO(jpeg))
    im.draft("L", (SIG_W * 4, SIG_W * 4))
    im = im.convert("L")
    im = im.resize((SIG_W * 4, max(8, round(SIG_W * 4 * im.height / im.width))), Image.BILINEAR).filter(ImageFilter.GaussianBlur(SIG_W / 24.0))
    return ImageOps.autocontrast(im.resize((SIG_W, max(4, min(96, round(SIG_W * im.height / im.width)))), Image.BILINEAR), cutoff=1)


def sig(jpeg: bytes) -> str:
    """The signature of a stored picture: "<height>.<base64 of the grey picture, SIG_W wide, 4 bits a pixel>". "" when the bytes are no picture."""
    try:
        im = _grey(jpeg)
    except Exception:   # noqa: BLE001 - a signature never loses a picture
        return ""
    px = list(im.getdata())
    if len(px) % 2:
        px.append(0)
    packed = bytes(((px[i] >> 4) << 4) | (px[i + 1] >> 4) for i in range(0, len(px), 2))
    return "%d.%s" % (im.height, base64.b64encode(packed).decode("ascii"))


def _unpack(s: Any):
    import numpy as np

    try:
        h, b = str(s or "").split(".", 1)
        h = int(h)
        raw = base64.b64decode(b)
        if h < 4 or h > 96 or len(raw) * 2 < h * SIG_W:
            return None
        a = np.frombuffer(raw, dtype=np.uint8)
        px = np.empty(len(a) * 2, dtype=np.float32)
        px[0::2] = (a >> 4) * 17.0
        px[1::2] = (a & 15) * 17.0
        return px[: h * SIG_W].reshape(h, SIG_W)
    except Exception:   # noqa: BLE001
        return None


def _inside(x: Any, y: Any) -> float:
    """The smallest mean difference between the middle of `x` (70 percent each way) and any window of `y` at any scale from 0.6 to 1.8: small when x is the same photograph as y, cropped or scanned wider."""
    import numpy as np
    from numpy.lib.stride_tricks import sliding_window_view
    from PIL import Image

    xh, xw = x.shape
    tw, th = int(round(xw * 0.7)), int(round(xh * 0.7))
    left, top = (xw - tw) // 2, (xh - th) // 2
    t = x[top:top + th, left:left + tw]
    yim = Image.fromarray(y.astype("uint8"), "L")
    best = 255.0
    for s in _SCALES:
        yw = int(round(SIG_W * s))
        yh = int(round(y.shape[0] * yw / float(y.shape[1])))
        if yw < tw or yh < th:
            continue
        ys = np.asarray(yim.resize((yw, yh), Image.BILINEAR), dtype=np.float32)
        d = np.abs(sliding_window_view(ys, (th, tw)) - t).mean(axis=(2, 3))
        best = min(best, float(d.min()))
    return best


def sig_distance(a: Any, b: Any) -> float:
    """0 (the same picture) to 255; 255.0 when either signature is missing or unreadable."""
    x, y = _unpack(a), _unpack(b)
    if x is None or y is None or float(x.std()) < FLAT or float(y.std()) < FLAT:   # a picture with almost no structure (a black sky, a blank card) matches anything: it is never called a twin
        return 255.0
    try:
        return min(_inside(x, y), _inside(y, x))
    except Exception:   # noqa: BLE001 - a comparison never loses a picture
        return 255.0


_TITLE_SKIP = frozenset("the a an of and in on at file jpg jpeg png tif image photo photograph picture official prime portrait cropped crop retouched restored original version".split())


def title_words(title: Any) -> frozenset:
    """The words of a picture's own title that name its subject (no id numbers, no file words)."""
    return frozenset(w for w in qr.norm(qd.clean_text(title)).split() if w not in _TITLE_SKIP and not (w.isdigit() and len(w) >= 4) and not re.fullmatch(r"[a-z]{1,4}\d{3,}[a-z0-9]*", w))


def same_sig(a: Any, b: Any, title_a: Any = "", title_b: Any = "") -> bool:
    """Two stored pictures are ONE photograph: their signatures match closely, or match and their own titles share two subject words or more (or a title is unknown)."""
    d = sig_distance(a, b)
    if d <= SIG_SURE:
        return True
    if d > SIG_SAME:
        return False
    ta, tb = title_words(title_a), title_words(title_b)
    return not ta or not tb or len(ta & tb) >= 2


def _pictures(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every stored picture of the plan's measured media that has a content hash: [{"f": file id, "sig", "title"}] (image beats and the shots of a gallery)."""
    out: List[Dict[str, Any]] = []
    for b in plan.get("beats") or []:
        m = b.get("media") or {}
        for e in [m] + [g for g in (m.get("gallery") or []) if isinstance(g, dict)]:
            f = q51.file_id(e.get("asset"))
            if f:
                out.append({"f": f, "sig": e.get("sig"), "title": (e.get("ledger") or {}).get("title") or ""})
    return out


def clusters(plan: Dict[str, Any]) -> Dict[str, str]:
    """file id -> the file id that stands for its photograph, for the files that are another scan of an EARLIER file of the plan (files that stand for themselves are not listed). {} when no picture carries a signature."""
    pics = [p for p in _pictures(plan) if p["sig"]]
    rep: Dict[str, str] = {}
    heads: List[Dict[str, Any]] = []
    for p in pics:
        if p["f"] in rep or any(h["f"] == p["f"] for h in heads):
            continue
        for h in heads:
            if same_sig(h["sig"], p["sig"], h["title"], p["title"]):
                rep[p["f"]] = h["f"]
                break
        else:
            heads.append(p)
    return rep


_GROUP = frozenset("crew crews team teams group family families members cast delegation squad band".split())


def group_picture(text: Any, own: Sequence[str] = ()) -> bool:
    """The picture's own title says a group ("Apollo 11 Crew", "The Apollo 11 Prime Crew") and does not name the shot's own subject."""
    words = set(qr.norm(qd.clean_text(text)).split())
    return bool(words & _GROUP) and not q51.names_subject(list(own), str(text or ""))


def split_group(cands: Sequence[Dict[str, Any]], own: Sequence[str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(the candidates a shot about one person looks at first, the group pictures it looks at last). A shot that names nobody, or that asks for the group itself ("Apollo 11 crew portrait"), keeps its order."""
    if not own or any(set(qr.norm(t).split()) & _GROUP for t in own):
        return list(cands), []
    groups = [c for c in cands if group_picture(f"{c.get('alt') or ''}", own)]
    return [c for c in cands if c not in groups], groups


def distinct_shots(shots: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The shots of one gallery, one per photograph: of two scans of one picture the shot whose own title names its query's subject stays, else the first. Shots without a signature are kept."""
    out: List[Dict[str, Any]] = []
    for g in shots:
        title = (g.get("ledger") or {}).get("title") or ""
        twin = next((k for k, o in enumerate(out) if g.get("sig") and o.get("sig") and same_sig(o["sig"], g["sig"], (o.get("ledger") or {}).get("title") or "", title)), None)
        if twin is None:
            out.append(g)
            continue
        o = out[twin]
        mine = q51.names_subject([e.text for e in qr.entities(str(g.get("query") or ""), "", "", generic_last=True)], str(title))
        theirs = q51.names_subject([e.text for e in qr.entities(str(o.get("query") or ""), "", "", generic_last=True)], str((o.get("ledger") or {}).get("title") or ""))
        if mine and not theirs:
            out[twin] = g
    return out


# ----------------------------------------------------------------------------- D3: a label is held back only to stop crowding
LT_CROWD_S = 5.0      # two lower thirds never start closer than this


def label_due(scenes: Sequence[Dict[str, Any]], i: int, start: float, last_lt: float) -> bool:
    """A picture scene whose style gap has not passed still gets its label when the scene before it carries no lower third (the viewer has seen no label on the picture before) and the last one started at least
    LT_CROWD_S ago. (The R457 lunar module scene had none: the strap two scenes earlier started 11.85 s before, the style asks for 12.)"""
    if start - last_lt < LT_CROWD_S:
        return False
    prev = (scenes[i - 1].get("props") or {}).get("overlay") if i > 0 else None
    return not (isinstance(prev, dict) and prev.get("lt"))


# ----------------------------------------------------------------------------- D4: the credit line
CREDIT_NAME_MAX = 28   # characters of the name: "Photo: <name> (CC BY-SA 4.0)" then fits its 720 px line at the full 28 px
_PREFIX = re.compile(r"^\s*(?:(?:creator|author|artist|photographer|photo(?:graph)?(?:\s+by)?|image(?:\s+by)?|credit|source|uploader|by)\s*[:：]\s*|(?:photo(?:graph)?|image|picture)\s+by\s+)+", re.I)
_ABBR = re.compile(r"\(([A-Z][A-Z0-9&.\-]{1,9})\)")
_AGENCIES = (("national aeronautics and space administration", "NASA"), ("european space agency", "ESA"), ("national oceanic and atmospheric administration", "NOAA"), ("united states geological survey", "USGS"),
             ("u s geological survey", "USGS"), ("library of congress", "Library of Congress"), ("smithsonian institution", "Smithsonian"), ("department of defense", "U.S. Department of Defense"))
_UNKNOWN = re.compile(r"^(?:unknown|anonymous|not provided|n/?a)\b|unknown author", re.I)


def credit_name(creator: Any) -> str:
    """The author or agency of a credit line, short: field prefixes dropped ("Creator:", "Photographer:"), a long agency by its short name ("National Aeronautics and Space Administration (NASA)" is "NASA"; a NASA
    centre keeps the agency: "NASA"), "from <place>" and what follows a slash-less second sentence dropped, at most CREDIT_NAME_MAX characters, cut at a word. "Unknown" when the source names nobody."""
    t = qd.clean_text(creator)
    for _ in range(3):
        t2 = _PREFIX.sub("", t).strip()
        if t2 == t:
            break
        t = t2
    if not t or _UNKNOWN.search(t):
        return "Unknown"
    n = " " + qr.norm(t) + " "
    for long, short in _AGENCIES:
        if " " + long + " " in n:
            return short
    m = _ABBR.search(t)
    if m and len(t) > CREDIT_NAME_MAX:   # "Some Very Long Institute of Things (SVLIT)"
        return m.group(1)
    t = re.split(r"\s+from\s+(?=[A-Z])", t, maxsplit=1)[0].strip(" ,;")
    if len(t) > CREDIT_NAME_MAX:
        cut = t[:CREDIT_NAME_MAX + 1]
        for ch in ("/", ",", ";", " - ", "("):
            i = cut.find(ch)
            if i >= 8:
                cut = cut[:i]
        if len(cut) > CREDIT_NAME_MAX:
            cut = cut[:CREDIT_NAME_MAX].rsplit(" ", 1)[0]
        t = cut.strip(" ,;/-(")
    return t or "Unknown"


def credit_line(creator: Any, licence: Any, unsplash: bool = False) -> str:
    """"Photo: NASA (CC0)": the on-screen credit with the short name."""
    name = credit_name(creator)
    if unsplash:
        return f"Photo: {name} / Unsplash"
    lic = " ".join(str(licence or "").split())
    return f"Photo: {name} ({lic})" if lic else f"Photo: {name}"


# ----------------------------------------------------------------------------- D5: a spare picture, and the pacing repair that shows it
ALSO_RULE = """
Add one more field to the JSON: "also": [<1-based numbers of at most 2 OTHER images that are also real photographs fitting this moment as well as your choice does (exactly, when your choice is exact) and that show a clearly different view than your choice>], or [] when there is none."""


def parse_also(text: Any, n: int, chosen: Optional[int]) -> List[int]:
    """The 0-based indexes the reviewer named in "also" (other pictures that fit exactly), at most two, never the chosen one. [] for anything else."""
    try:
        m = re.search(r"\{.*\}", str(text or ""), flags=re.S)
        also = (json.loads(m.group(0)) if m else {}).get("also")
    except ValueError:
        return []
    out: List[int] = []
    for v in also if isinstance(also, list) else []:
        if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= n and v - 1 != chosen and v - 1 not in out:
            out.append(v - 1)
    return out[:2]


def pick_spare(cands: Sequence[Dict[str, Any]], main_jpeg: bytes, fetch: Callable[[Dict[str, Any]], Tuple[bytes, Tuple[int, int]]], aspect: Any = "", big: bool = False) -> Optional[Dict[str, Any]]:
    """The first of `cands` (pictures the reviewer accepted and the guard has nothing against) that downloads, fits the frame and is not the main picture again: {"c": candidate, "jpeg", "sig"}."""
    main = sig(main_jpeg)
    for c in list(cands)[:2]:
        if unfit(c.get("width"), c.get("height")):
            continue
        try:
            jpeg, size = fetch(c)
        except Exception:   # noqa: BLE001 - a spare never loses the beat's picture
            continue
        if stored_unfit(size, aspect, big):
            continue
        s = sig(jpeg)
        if not s or same_sig(main, s):
            continue
        return {"c": c, "jpeg": jpeg, "sig": s}
    return None


PACE_TARGET_S = 8.0   # a stretch without a picture longer than this is repaired when a spare exists (the hard limit of R440 stays 10 s)
FIRST_MAX_S = 4.0     # the opening: the first picture comes by this second when a spare exists


def _spares(plan: Dict[str, Any], scenes: Sequence[Dict[str, Any]]) -> List[Tuple[int, Dict[str, Any]]]:
    """(beat index, spare) of every spare picture no scene shows: not the same file, not another scan of a file a scene shows or the plan stored."""
    shown = set()
    for sc in scenes:
        p = sc.get("props") or {}
        for a in [p.get("asset")] + list(p.get("assets") or []):
            if a:
                shown.add(q51.ident(a))
    mains = [p for p in _pictures(plan) if p["sig"]]
    out: List[Tuple[int, Dict[str, Any]]] = []
    for i, b in enumerate(plan.get("beats") or []):
        sp = (b.get("media") or {}).get("spare")
        if not isinstance(sp, dict) or not sp.get("asset") or q51.ident(sp["asset"]) in shown:
            continue
        title = (sp.get("ledger") or {}).get("title") or ""
        if sp.get("sig") and any(same_sig(m["sig"], sp["sig"], m["title"], title) for m in mains):
            continue
        if any(q51.ident(o["asset"]) == q51.ident(sp["asset"]) or (sp.get("sig") and o.get("sig") and same_sig(o["sig"], sp["sig"], (o.get("ledger") or {}).get("title") or "", title)) for _, o in out):
            continue
        out.append((i, sp))
    return out


def _word_of(props: Dict[str, Any]) -> str:
    from .plan import MAX_WORD_CHARS

    v = " ".join(str(props.get("value") or "").split())
    return v if 0 < len(v) <= MAX_WORD_CHARS else ""


_DATELINE = re.compile(r"^(?:[A-Z][A-Z.\-]+[,\s]+){2,}")


def own_label(meta: Any) -> str:
    """A short label from a photograph's own title, or "" when the title is no caption: a file name, or an archive dateline in capitals ("JOHNSON SPACE CENTER, HOUSTON, TEXAS - A view of ...")."""
    t = qd.clean_text(meta).strip("[] ")
    if not t or _DATELINE.match(t):
        return ""
    return qd.real_caption(t, 5)


def _lost_picture(beat: Dict[str, Any]) -> bool:
    return str(((beat.get("scene") or {}).get("type")) or "") in ("image", "clip", "gallery")


def repair_pacing(scenes: List[Dict[str, Any]], plan: Dict[str, Any]) -> Dict[str, Any]:
    """While the opening has no picture for more than FIRST_MAX_S, or any stretch has none for more than PACE_TARGET_S, a scene of that stretch becomes a picture scene showing a SPARE: a second photograph the
    reviewer accepted for a beat of this video, which no scene shows (one sharp use per file stays true), which passes the guard for THIS beat, the spare of the nearest beat first. Which scenes:
      * a number scene (`stat`): it keeps its number as the big word over the picture (low when the picture shows people);
      * a title scene that stands for a picture that was lost (the beat planned an image, a clip or a gallery): the spare is labelled by its OWN title, or not at all (the lost picture's words named another picture).
    Never a quote, a list, a timeline or a title the planner wrote (their words are the scene). A spare that is not a picture of the video's own named subject says "Illustrative image". Scenes are changed in place.
    -> {"converted": [scene ids], "spares": how many existed}."""
    from . import qa_defects_r449 as q9

    spares = _spares(plan, scenes)
    done: List[str] = []
    refused: List[Dict[str, Any]] = []
    q92 = None
    try:   # R492 (1, 2): a spare is shown only where it shares the scene's meaning, and never as a second photograph of a thing the video shows (engine/qa_defects_r492.py)
        from . import qa_defects_r492 as q92
        spares, refused = q92.fresh_spares(spares, plan, scenes)
    except Exception:   # noqa: BLE001 - a check never loses the timeline
        q92 = None
    if not spares:
        return {"converted": done, "spares": 0, **({"refused": refused} if refused else {})}
    beats = list(plan.get("beats") or [])
    index = {str(b.get("id") or "s%d" % (i + 1)): i for i, b in enumerate(beats)}
    topic = (str(plan.get("title") or "") + ". " + str(plan.get("description") or ""))[:400]
    total = len(spares)

    def beat_of(k: int) -> Tuple[int, Dict[str, Any]]:
        bi = index.get(str(scenes[k].get("id")), k)
        return bi, (beats[bi] if bi < len(beats) else {})

    def can(k: int) -> bool:
        sc = scenes[k]
        if float(sc.get("duration") or 0.0) < 2.0:
            return False
        if sc.get("type") == "stat":
            return bool(_word_of(sc.get("props") or {}))
        return sc.get("type") == "title" and _lost_picture(beat_of(k)[1])

    for _ in range(4):
        runs = [(tot - (FIRST_MAX_S if a == 0 else PACE_TARGET_S), a, b) for tot, a, b in q9._runs(scenes) if tot > (FIRST_MAX_S if a == 0 else PACE_TARGET_S)]   # noqa: SLF001
        fixed = False
        for _over, a, b in sorted(runs, key=lambda r: (-r[0], r[1])):
            mid = a if a == 0 else (a + b) / 2.0
            for k in sorted([k for k in range(a, b + 1) if can(k)], key=lambda k: (abs(k - mid), k)):
                sc = scenes[k]
                props = sc.get("props") or {}
                bi, beat = beat_of(k)
                text = " ".join([str(beat.get("narration") or ""), str(props.get("title") or props.get("label") or "")])
                ok = [(i, sp) for i, sp in spares if not qd.mismatch(text, f"{(sp.get('ledger') or {}).get('title') or ''} {(sp.get('ledger') or {}).get('id') or ''}", topic)]
                if ok and q92 is not None:   # R492 (1): the floor. Before, the ranking below only ORDERED the spares: with one spare in the plan it was taken whatever it showed
                    fits = []
                    for i, sp in ok:
                        try:
                            why = q92.spare_unfit(sp, beat, props, plan)
                        except Exception:   # noqa: BLE001
                            why = ""
                        if why:
                            note = {"at": str(sc.get("id") or ""), "spare_of": str(beats[i].get("id") or ""), "why": why}
                            if note not in refused:
                                refused.append(note)
                        else:
                            fits.append((i, sp))
                    ok = fits
                if not ok:
                    continue
                try:   # R487 (3): a genuine picture of the video's own subject first, then the spare whose record says most of what this beat is about, then the nearest beat's (before: the nearest only)
                    from . import qa_defects_r487 as q87
                    i, sp = min(ok, key=lambda t: (*q87.spare_rank(t[1], beat, props), abs(t[0] - bi), t[0]))
                except Exception:   # noqa: BLE001 - a ranking never loses the repair
                    i, sp = min(ok, key=lambda t: (abs(t[0] - bi), t[0]))
                spares = [t for t in spares if t[1] is not sp]
                meta = str((sp.get("ledger") or {}).get("title") or "")[:120]
                new: Dict[str, Any] = {"asset": sp["asset"], "ken_burns": "in", "spare_of": str(beats[i].get("id") or ""), **({"credit": sp["credit"]} if sp.get("credit") else {}),
                                       **({"pic_meta": meta} if meta else {}), **({"pic_caption": str(sp["caption"])[:240]} if sp.get("caption") else {})}
                if not sp.get("genuine"):   # not a picture of the video's own named subject (R451 N4): it only illustrates, and says so
                    new["pic_kind"] = "illustrative"
                if sc.get("type") == "stat":
                    new["alt"] = str(props.get("label") or props.get("value") or "").strip()
                    new["word"] = _word_of(props)
                    new["word_at"] = "low"   # R487: always the lower band over a spare (before: only when its record said people): nobody chose this picture for the number, and a record that names three men by name says no "people" word
                else:
                    new["alt"] = own_label(meta)
                sc["type"], sc["props"] = "image", new
                done.append(str(sc.get("id")))
                fixed = True
                break
            if fixed:
                break
        if not fixed or not spares:
            break
    return {"converted": done, "spares": total, **({"refused": refused} if refused else {})}


def spare_ledgers(plan: Dict[str, Any], scenes: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The credit-ledger entries of the spare pictures the timeline really shows."""
    used = {str((sc.get("props") or {}).get("asset")) for sc in scenes if (sc.get("props") or {}).get("spare_of")}
    out: List[Dict[str, Any]] = []
    for b in plan.get("beats") or []:
        sp = (b.get("media") or {}).get("spare")
        if isinstance(sp, dict) and sp.get("asset") in used and isinstance(sp.get("ledger"), dict):
            out.append(sp["ledger"])
    return out
