"""R425 (slice S3, docs/VISUAL_QUALITY_R423.md section 3.6): the deterministic PLACE-NOUN pass. No model, no network: the names are the ones the bundled Natural Earth data resolves offline
(engine/scenes/elements/_resolve.py).

`find_places(narration)` reads the capitalised names in a narration and keeps the ones that really are places: a name must resolve offline, must not be on the deny lists (months, weekdays,
pronouns, titles, words that are also places), must not be a person's name (a neighbouring capitalised word, a title before it), and a small town or an ambiguous name needs a locative cue
right before it ("in", "near", "to", "from", "en", "cerca de" ...). `about_where(narration)` says whether the narration is about WHERE something is (located, borders, from X to Y ...).
`plan_places(beats, short=...)` is the pass the v3 director runs on a finished plan behind the knob `maps_v2_on`: it retypes a text-like scene to a full `map` scene when the narration is about
where something is, and puts a locator inset (`props["locator"]`, scenes/elements/_locator.py) on a picture scene that names a place. Caps and spacing keep it to a few a video; every decision
is counted in `plan["maps_v2"]` (counts only).

Pure and fast: the resolver index loads once; each name is resolved once (cached).
"""
import logging
import re
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from common import ai_knobs

log = logging.getLogger(__name__)

KNOB = "maps_v2_on"
MAP_CAP_LEGACY, MAP_CAP_LONG, MAP_CAP_SHORT = 3, 5, 2
MAX_INSETS = 4
SPACING_S = 25.0               # at most one added map or inset per this many seconds of narration
WORDS_PER_S = 2.5
BIG_POP = 500_000              # a populated place under this (and not a capital) needs a locative cue
BIG_AREA = 1.0                 # an area at least this big (square degrees, cos-scaled) is a region, whatever a town of the same name is
WHERE_MIN = 0.5
SPREAD_COUNTRIES = 3            # a text scene that names this many countries is about a spread, whatever its verbs say


def enabled() -> bool:
    return ai_knobs.on(KNOB)


def map_cap(short: bool) -> int:
    """How many `map` scenes a video may have: 3 as always while the knob is off; 5 for a long video and 2 for a short-form one with it on."""
    if not enabled():
        return MAP_CAP_LEGACY
    return MAP_CAP_SHORT if short else MAP_CAP_LONG


# ----------------------------------------------------------------------------- word lists (data)
MONTHS = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december",
          "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "setiembre", "octubre", "noviembre", "diciembre"}
WEEKDAYS = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"}
# capitalised only because they start a sentence (or a title): never a place, whatever the data says
STOPWORDS = {"the", "a", "an", "in", "on", "at", "it", "he", "she", "they", "this", "that", "these", "those", "and", "but", "so", "then", "when", "while", "after", "before", "its", "his", "her",
             "we", "you", "i", "of", "for", "with", "by", "as", "if", "from", "to", "today", "now", "here", "there", "what", "why", "how", "who", "which", "where", "yes", "no", "not", "all", "some",
             "many", "most", "one", "two", "three", "during", "since", "until", "because", "although", "however", "also", "just", "even", "every", "each", "both", "such", "than", "over", "under",
             "between", "among", "across", "through", "into", "about", "around", "near", "like", "yet", "or", "nor", "our", "your", "their", "my", "me", "us", "them", "him", "is", "are", "was", "were",
             "el", "la", "los", "las", "un", "una", "unos", "unas", "en", "de", "del", "y", "o", "pero", "que", "por", "para", "con", "se", "es", "son", "como", "cuando", "donde", "este", "esta",
             "esto", "ese", "esa", "aquel", "su", "sus", "al", "lo", "mas", "hoy", "ahora", "aqui", "alli", "si", "no", "todo", "todos", "cada", "desde", "hasta", "entre", "sobre", "tras", "ya", "muy",
             "mi", "tu", "nuestro", "ellos", "ella", "ellas", "nosotros", "pues", "asi", "luego", "despues", "antes", "durante", "mientras", "aunque", "sin"}
TITLES = {"mr", "mrs", "ms", "miss", "dr", "prof", "professor", "president", "senator", "king", "queen", "sir", "dame", "lord", "lady", "prince", "princess", "pope", "emperor", "general", "captain",
          "colonel", "sergeant", "judge", "governor", "mayor", "chancellor", "minister", "saint", "st", "san", "santa", "don", "dona", "sr", "sra", "rey", "reina", "presidente", "doctor", "doctora", "papa"}
# never a place by themselves, even when the data has a tiny village of that name
HARD_DENY = MONTHS | WEEKDAYS | STOPWORDS | TITLES | {"san", "santa", "mar", "new", "old", "north", "south", "east", "west", "northern", "southern", "eastern", "western", "central", "great", "little", "big",
                                                     "english", "french", "spanish", "german", "chinese", "american", "european", "african", "asian", "christmas", "easter", "internet", "web",
                                                     "mother", "father", "god", "bible", "earth", "world", "sun", "moon", "mars", "venus", "mercury", "jupiter", "saturn", "neptune", "pluto", "tierra", "mundo",
                                                     "sol", "luna", "marte", "venus", "jupiter", "republic", "kingdom", "union", "states", "empire", "war", "king", "bank", "park", "city", "bay", "valley", "islands", "island", "unity", "jewish", "ven", "somali", "hill", "hills", "lake", "river", "mountain", "mountains", "sea", "ocean",
                                                     "gulf", "coast", "point", "creek", "forest", "shashi", "wall", "tower", "palace", "bridge", "street", "road", "square", "airport", "station", "university", "church"}
# a place, but also a word or a first name or a surname: only with a locative cue before it, and never next to another capitalised word that is not part of the place
CUE_REQUIRED = {"nice", "reading", "mobile", "orange", "bath", "mercy", "hope", "jordan", "chad", "georgia", "victoria", "florence", "charlotte", "austin", "houston", "jackson", "lincoln", "madison",
                "kingston", "alexandria", "sydney", "brooklyn", "orlando", "phoenix", "dallas", "denver", "dakota", "carolina", "virginia", "cook", "rose", "grace", "faith", "joy", "ruth", "eve", "angel",
                "mary", "jesus", "salem", "chester", "bristol", "derby", "buffalo", "cleveland", "columbus", "jersey", "lancaster", "nelson", "marion", "anderson", "sofia", "adelaide", "sierra", "bonn",
                "lyon", "santiago", "regina", "troy", "athena"}
CONNECTORS = {"of", "the", "de", "del", "da", "do", "das", "dos", "la", "las", "el", "los", "d'", "le", "les", "du", "des", "van", "von"}
LOCATIVES = {"in", "near", "to", "from", "at", "outside", "around", "of", "across", "through", "into", "throughout", "within", "toward", "towards", "beyond", "past", "inside", "reach", "reached",
             "reaches", "visit", "visited", "visits", "crossed", "enter", "entered", "enters", "leave", "left", "leaves", "between", "via", "toward", "north", "south", "east", "west", "northern",
             "southern", "eastern", "western", "central",
             "en", "cerca", "desde", "hacia", "a", "por", "entre", "dentro", "fuera", "alrededor", "hasta", "visitar", "llegar", "llegó", "cruzar", "cruzó", "norte", "sur", "este", "oeste", "través"}
# a word that makes the next capitalised word a person (Michael Jordan, President Lincoln)
PERSON_BEFORE = TITLES | {"michael", "john", "james", "robert", "david", "mary", "anna", "maria", "jose", "juan", "luis", "carlos", "pedro"}

# the narration is about WHERE something is: (regex, weight)
_WHERE_EN = [(r"\blocated\b", 0.6), (r"\bsituated\b", 0.6), (r"\blies?\b", 0.5), (r"\blying\b", 0.5), (r"\bsits?\b", 0.4), (r"\bborders?\b", 0.6), (r"\bbordered\b", 0.6), (r"\bbordering\b", 0.6),
             (r"\bneighbou?rs?\b", 0.6), (r"\bneighbou?ring\b", 0.6), (r"\bbetween\b", 0.3), (r"\b(?:north|south|east|west|northeast|northwest|southeast|southwest)(?:ern)?\s+(?:of|part)\b", 0.5),
             (r"\bstretch(?:es|ing)?\b", 0.4), (r"\bspan(?:s|ning)?\b", 0.3), (r"\bfrom\s+[A-Z][\w'\-]+(?:\s+[A-Z][\w'\-]+)?\s+to\s+[A-Z]", 0.7), (r"\broute\b", 0.5), (r"\bjourney\b", 0.5),
             (r"\btravell?ed\b", 0.4), (r"\bvoyage\b", 0.5), (r"\bflows?\s+(?:through|into|across)\b", 0.6), (r"\bcoast(?:line|al)?\b", 0.3), (r"\bpeninsula\b", 0.4), (r"\bislands?\b", 0.3),
             (r"\bstrait\b", 0.5), (r"\bwhere\s+is\b", 0.8), (r"\bon\s+the\s+map\b", 0.8), (r"\bmap\b", 0.5), (r"\bcontinent\b", 0.3), (r"\bregion\b", 0.3), (r"\bhomeland\b", 0.2),
             (r"\bthe\s+capital\s+of\b", 0.2), (r"\bmiles?\s+(?:from|away|north|south|east|west)\b", 0.4), (r"\bkilomet(?:er|re)s?\s+(?:from|away|north|south|east|west)\b", 0.4)]
_WHERE_ES = [(r"\bubicad[oa]s?\b", 0.6), (r"\bse\s+encuentra[n]?\b", 0.6), (r"\blimita[n]?\b", 0.6), (r"\bfrontera\b", 0.5), (r"\bveci[nñ]os?\b", 0.5), (r"\bentre\b", 0.3),
             (r"\bal\s+(?:norte|sur|este|oeste)\s+de\b", 0.6), (r"\bdesde\s+[A-ZÁÉÍÓÚÑ][\w'\-]+(?:\s+[A-ZÁÉÍÓÚÑ][\w'\-]+)?\s+hasta\s+[A-ZÁÉÍÓÚÑ]", 0.7), (r"\bruta\b", 0.5), (r"\bviaje\b", 0.5),
             (r"\brecorre\b", 0.5), (r"\bcosta\b", 0.3), (r"\bisla[s]?\b", 0.3), (r"\bestrecho\b", 0.5), (r"\bpen[ií]nsula\b", 0.4), (r"\bd[oó]nde\s+(?:est[aá]|queda)\b", 0.8), (r"\ben\s+el\s+mapa\b", 0.8),
             (r"\bmapa\b", 0.5), (r"\bcontinente\b", 0.3), (r"\bregi[oó]n\b", 0.3), (r"\bcruza\b", 0.4), (r"\bkil[oó]metros\s+(?:de|al)\b", 0.4)]
_WHERE_RE = [(re.compile(p, re.I if not p.startswith(r"\bfrom") and not p.startswith(r"\bdesde") else 0), w) for p, w in _WHERE_EN + _WHERE_ES]
_ROUTE_RE = re.compile(r"\b(?:from\s+[A-Z][\w'\-]+(?:\s+[A-Z][\w'\-]+)?\s+to\s+[A-Z]|route|journey|voyage|travell?ed|ruta|viaje|desde\s+[A-ZÁÉÍÓÚÑ][\w'\-]+(?:\s+[A-ZÁÉÍÓÚÑ][\w'\-]+)?\s+hasta|recorre)", re.I)
# a scene about a person is not given an inset (never crop or cover faces)
_PERSON_WORDS = re.compile(r"\b(portrait|person|people|man|woman|men|women|face|faces|child|children|boy|girl|crowd|president|leader|speaker|scientist|actor|actress|singer|player|athlete|team|family|"
                           r"retrato|persona|gente|hombre|mujer|rostro|cara|niño|niña|multitud|presidente|líder|científico|actor|actriz|cantante|jugador|equipo|familia)\b", re.I)

REPLACE_OK = ("title", "bullets", "definition", "checklist", "icons")   # text-like scenes a full map may take over
INSET_OK = ("image", "clip", "gallery")                                  # picture scenes that may carry a locator inset


def about_where(narration: str, language: str = "en") -> float:
    """0 to 1: how much the narration is about where something is (located, borders, from X to Y ...). `WHERE_MIN` and above counts."""
    text = str(narration or "")
    score = 0.0
    for rx, w in _WHERE_RE:
        if rx.search(text):
            score += w
    return round(min(1.0, score), 3)


def wants_route(narration: str) -> bool:
    return bool(_ROUTE_RE.search(str(narration or "")))


# ----------------------------------------------------------------------------- finding places
class Mention:
    __slots__ = ("surface", "start", "end", "tier", "entity", "strength", "sentence_start", "cued", "city")

    def __init__(self, surface: str, start: int, end: int, tier: str, entity: Dict[str, Any], strength: float, sentence_start: bool, cued: bool, city: bool):
        self.surface, self.start, self.end, self.tier, self.entity, self.strength = surface, start, end, tier, entity, strength
        self.sentence_start, self.cued, self.city = sentence_start, cued, city

    def __repr__(self) -> str:   # pragma: no cover
        return f"Mention({self.surface!r}, {self.tier}, {self.strength})"


_WORD = re.compile(r"[^\W\d_][\w'’\-]*\.?", re.UNICODE)


def _fold(s: str) -> str:
    from .scenes.elements import _resolve as R
    return R.fold(s)


@lru_cache(maxsize=1)
def _admin1_index() -> Dict[str, int]:
    from .scenes.elements import _geo
    return {m[_geo.A1_ID]: i for i, m in enumerate(_geo.layer("adm1").meta)}


@lru_cache(maxsize=2048)
def _admin1_area(ident: str) -> float:
    """Planar area (square degrees scaled by cos latitude) of a first-level area: a state is big, a borough is not."""
    from .scenes.elements import _geo
    fi = _admin1_index().get(ident)
    if fi is None:
        return 0.0
    return sum(_geo.ring_area_km2_like(r) for r, hole in _geo.layer("adm1").rings_of(fi) if not hole)


@lru_cache(maxsize=4096)
def _lookup(name: str) -> Optional[Tuple[str, Dict[str, Any], float, bool]]:
    """(tier, entity, population, capital) for a name the offline data knows, else None. Ambiguous names are not places we can pin: None."""
    from .scenes.elements import _geo, _resolve as R
    try:
        e = R.resolve_offline(name, "any")
    except R.ResolveError:
        return None
    ix = R._index()
    key = R.fold(name.replace(",", " "))
    pop, cap = 0.0, False
    for i in ix["place"].get(key, []):
        r = ix["pl"][i]
        pop = max(pop, float(r[_geo.P_POP]))
        cap = cap or bool(r[_geo.P_CAP] or r[_geo.P_CAP0])
    city = pop > 0
    if e["t"] == "admin1" and city and pop < BIG_POP and not cap and _admin1_area(e["id"]) >= BIG_AREA:
        city = False        # "Florida", "Texas": a state that happens to share its name with a small town is still a state
    if e["t"] == "country":
        return "country", e, float(ix["a0"].meta[R.country_by_id(e["id"])][_geo.A0_POP]), True
    if e["t"] == "frame":
        return "frame", e, 0.0, True
    if e["t"] == "admin1":
        return "admin1", e, pop, city and (pop >= BIG_POP or cap) or not city
    return "place", e, pop, pop >= BIG_POP or cap


def _sentence_start(text: str, pos: int) -> bool:
    before = text[:pos].rstrip(" \t\"'“”‘’()[]«»¿¡-–—")
    return not before or before[-1] in ".!?…\n:;"


def _prev_words(text: str, pos: int, n: int = 2) -> List[str]:
    ws = [m.group(0) for m in _WORD.finditer(text[max(0, pos - 40):pos])]
    return [w.lower().strip(".") for w in ws[-n:]]


def _has_cue(text: str, pos: int) -> bool:
    prev = _prev_words(text, pos, 3)
    if not prev:
        return False
    if text[:pos].rstrip().endswith((",", ";", ":", ".")):     # punctuation between: no cue
        return False
    if prev[-1] in LOCATIVES:
        return True
    if prev[-1] in ("the", "el", "la", "los", "las") and len(prev) >= 2 and prev[-2] in LOCATIVES:
        return True
    if len(prev) >= 2 and prev[-1] == "de" and prev[-2] in ("cerca", "lejos", "capital", "norte", "sur", "este", "oeste", "dentro", "fuera"):
        return True
    return False


_LIST_GAP = re.compile(r"^\s*(?:,|;)?\s*(?:(?:and|or|y|e|o|then|and then|luego|también)\s+)?$", re.I)


def _list_cue(text: str, pos: int, found: Optional[List[Mention]]) -> bool:
    """A place right after another place of the same list ("Hiroshima and Nagasaki", "Liverpool, Hamburg, Naples") is cued by it."""
    for m in found or []:
        if m.end <= pos and pos - m.end <= 12 and _LIST_GAP.match(text[m.end:pos]) and text[m.end:pos].strip():
            return True
    return False


def _spans(text: str) -> List[List[Tuple[str, int, int]]]:
    """Runs of capitalised words, with lowercase connectors allowed inside when a capitalised word follows ("Rio de Janeiro", "Republic of the Congo")."""
    words = [(m.group(0), m.start(), m.end()) for m in _WORD.finditer(text)]
    out: List[List[Tuple[str, int, int]]] = []
    i = 0
    while i < len(words):
        w, s, e = words[i]
        if not w[0].isupper():
            i += 1
            continue
        run = [words[i]]
        j = i + 1
        while j < len(words):
            w2, s2, e2 = words[j]
            gap = text[run[-1][2]:s2]
            if gap.strip(" ") != "" or "\n" in gap:     # a comma, a dash, a full stop breaks the run
                break
            if run[-1][0].endswith(".") and not _abbr(run[-1][0]):
                break
            if w2[0].isupper() or (w2[:2].lower() in ("d'", "d’") and len(w2) > 2 and w2[2].isupper()):   # "Côte d'Ivoire"
                run.append(words[j])
                j += 1
                continue
            if w2.lower() in CONNECTORS or w2.lower().startswith("d'"):
                k = j + 1
                while k < len(words) and words[k][0].lower() in CONNECTORS and text[words[k - 1][2]:words[k][1]].strip(" ") == "":
                    k += 1
                if k < len(words) and words[k][0][0].isupper() and text[words[k - 1][2]:words[k][1]].strip(" ") == "":
                    run.extend(words[j:k + 1])
                    j = k + 1
                    continue
            break
        out.append(run[:7])
        i = j if j > i else i + 1
    return out


def _abbr(w: str) -> bool:
    return w.lower().rstrip(".") in ("st", "mt", "ft", "pt", "ste", "dr", "mr", "mrs", "ms")


def _accept(text: str, toks: List[Tuple[str, int, int]], lo: int, hi: int, found: Optional[List[Mention]] = None) -> Optional[Mention]:
    """The mention for tokens[lo:hi] when it is a place by the rules, else None."""
    sub = toks[lo:hi]
    while sub and sub[0][0].lower().strip(".") in CONNECTORS:
        sub = sub[1:]
    while sub and sub[-1][0].lower().strip(".") in CONNECTORS:
        sub = sub[:-1]
    if not sub:
        return None
    start, end = sub[0][1], sub[-1][2]
    surface = text[start:end].rstrip(".") if not _abbr(sub[-1][0]) else text[start:end]
    end = start + len(surface)
    low = [t[0].lower().strip(".") for t in sub]
    if len(sub) == 1 and (low[0] in HARD_DENY or len(low[0]) < 3):
        return None
    if low[0] in TITLES and len(sub) > 1 and not _abbr(sub[0][0]):      # "President Lincoln", "King Charles"
        return None
    if any(t in MONTHS or t in WEEKDAYS for t in low) and len(sub) == 1:
        return None
    if len(surface.replace(".", "")) <= 3 and not surface.isupper():   # "Ven", "Sri" ...: a country code that is not written as one is a word
        return None
    got = _lookup(surface)
    if got is None:
        return None
    tier, ent, pop, big = got
    first_start = _sentence_start(text, start)
    single = len(sub) == 1
    cued = _has_cue(text, start) or _list_cue(text, start, found)
    key = " ".join(low)
    needs_cue = key in CUE_REQUIRED or (tier == "place" and not big) or (tier == "admin1" and not big)
    if first_start and single and not (tier in ("country", "frame") or (tier in ("place", "admin1") and big and key not in CUE_REQUIRED)):
        return None
    if tier == "frame" and key in ("world", "the world"):
        return None
    if needs_cue and not cued:
        return None
    if tier in ("place", "admin1") or key in CUE_REQUIRED:   # a capitalised word beside it that is not part of it: a surname ("Shashi Tharoor"), a landmark ("Berlin Wall"), a first name
        before = _prev_words(text, start, 1)
        if before and before[0] in PERSON_BEFORE:
            return None
        pre = [m for m in _WORD.finditer(text[:start])]
        if pre and pre[-1].group(0)[0].isupper() and text[pre[-1].end():start].strip(" ") == "" and pre[-1].group(0).lower() not in STOPWORDS:
            return None
        post = _WORD.match(text, end + 1) if end < len(text) and text[end] == " " else None
        if post and post.group(0)[0].isupper() and post.group(0).lower() not in STOPWORDS | CONNECTORS:
            return None
    strength = {"country": 1.0, "frame": 0.6, "place": 0.9 if big else 0.5, "admin1": 0.8 if big else 0.5}[tier]
    return Mention(surface, start, end, tier, ent, strength, first_start, cued, tier == "place" or (tier == "admin1" and pop > 0))


def find_places(narration: str, language: str = "en") -> List[Mention]:
    """The places a narration names, in spoken order. Deterministic; unresolved, ambiguous and doubtful names are left out."""
    text = str(narration or "")
    found: List[Mention] = []
    for toks in _spans(text):
        _scan(text, toks, 0, len(toks), found)
    found.sort(key=lambda m: m.start)
    return found


def _scan(text: str, toks: List[Tuple[str, int, int]], lo: int, hi: int, out: List[Mention]) -> None:
    """The longest, leftmost sub-span of toks[lo:hi] that is a place; then the same on what is left of it on either side."""
    n = hi - lo
    for size in range(n, 0, -1):
        for a in range(lo, hi - size + 1):
            m = _accept(text, toks, a, a + size, out)
            if m is not None:
                out.append(m)
                _scan(text, toks, lo, a, out)
                _scan(text, toks, a + size, hi, out)
                return


# ----------------------------------------------------------------------------- the pass
def _words(beat: Dict[str, Any]) -> int:
    return len(str(beat.get("narration") or "").split())


def _unique(ms: List[Mention]) -> List[Mention]:
    seen, out = set(), []
    for m in ms:
        k = (m.entity.get("t"), m.entity.get("id"), round(float(m.entity.get("lon", 0)), 1), round(float(m.entity.get("lat", 0)), 1))
        if k not in seen:
            seen.add(k)
            out.append(m)
    return out


def _title(names: List[str], sep: str = ", ") -> str:
    out = ""
    for n in names:
        nxt = n if not out else out + sep + n
        if len(nxt) > 50:
            break
        out = nxt
    return out or names[0][:50]


def build_map_props(narration: str, ms: List[Mention], short: bool = False) -> Optional[Dict[str, Any]]:
    """The props of a full `map` scene for the places of a narration, every place resolved offline (no Wikidata), or None. v2 look: `v2` is True."""
    from .scenes import ELEMENTS
    from .scenes.registry import load_all
    from .scenes.elements import _mapdraw as MD, _resolve as R
    from .scenes.elements import maps
    if "map" not in ELEMENTS:
        load_all()
    ms = _unique([m for m in ms if m.strength >= 0.5])
    if not ms:
        return None
    countries = [m for m in ms if m.tier == "country"]
    cities = [m for m in ms if m.city and m.tier in ("place", "admin1")]
    route = wants_route(narration)
    resolved: Dict[str, Any] = {}

    def res(role: str, m: Mention) -> bool:
        try:
            resolved[MD.entity_key(role, m.surface)] = R.resolve_offline(m.surface, role)
        except R.ResolveError:
            return False
        return True

    if route and len(ms) >= 2:
        use = [m for m in ms if m.tier != "frame"][:4]
        if len(use) < 2 or not all(res("point", m) for m in use):
            return None
        props = {"mode": "route", "stops": [m.surface for m in use], "title": _title([m.surface for m in use], " to " if len(use) == 2 else ", ")}
    elif len(countries) >= 2 or (len([m for m in ms if m.tier in ("country", "admin1") and not m.city]) >= 2):
        use = [m for m in ms if m.tier in ("country", "admin1") and (m.tier == "country" or not m.city)][:4]
        if len(use) < 2 or not all(res("shape", m) for m in use):
            return None
        props = {"mode": "regions", "regions": [m.surface for m in use], "title": _title([m.surface for m in use])}
    elif len(cities) >= 2:
        use = cities[:6]
        if not all(res("point", m) for m in use):
            return None
        props = {"mode": "points", "points": [m.surface for m in use], "title": _title([m.surface for m in use])}
    else:
        m = ms[0]
        if not res("any", m):
            return None
        props = {"mode": "focus", "focus": [m.surface], "title": m.surface[:50]}
    props["resolved"] = resolved
    clean = ELEMENTS["map"].sanitize(props)
    if len(clean.get("resolved", {})) < len(maps.needed(clean)):
        return None
    clean["v2"] = True
    return clean


def _picture_is_person(props: Dict[str, Any]) -> bool:
    if props.get("photo") or props.get("photos") or props.get("user_clip"):
        return True
    text = " ".join(str(props.get(k) or "") for k in ("image_query", "alt", "clip_query")) + " " + " ".join(str(x) for x in (props.get("image_queries") or props.get("clip_queries") or []))
    return bool(_PERSON_WORDS.search(text))


def _make_locator(m: Mention) -> Optional[Dict[str, Any]]:
    try:
        from .scenes.elements import _locator
    except Exception:   # noqa: BLE001 - the drawing half may not be there yet: the prop shape is the contract
        return {"n": m.surface[:60], "e": dict(m.entity)}
    try:
        raw = _locator.make(m.surface, m.entity)
        return _locator.sanitize(raw)
    except Exception:   # noqa: BLE001
        log.exception("MAPS_V2_LOCATOR_FAILED")
        return None


def plan_places(beats: List[Dict[str, Any]], *, short: bool = False, language: str = "en", existing_maps: Optional[int] = None) -> Dict[str, Any]:
    """Add maps and locator insets to a finished plan's beats (mutates them). Returns the counts: {'maps_added', 'insets_added', 'considered', 'skipped': {reason: n}}."""
    rep: Dict[str, Any] = {"maps_added": 0, "insets_added": 0, "considered": 0, "skipped": {}}

    def skip(reason: str) -> None:
        rep["skipped"][reason] = rep["skipped"].get(reason, 0) + 1

    n_maps = sum(1 for b in beats if (b.get("scene") or {}).get("type") == "map") if existing_maps is None else int(existing_maps)
    cap = MAP_CAP_SHORT if short else MAP_CAP_LONG
    t = 0.0
    last_t = -1e9
    for i, b in enumerate(beats):
        start_t = t
        t += _words(b) / WORDS_PER_S
        sc = b.get("scene") or {}
        typ = sc.get("type")
        if typ == "map":
            last_t = start_t
            continue
        if b.get("silent") or not str(b.get("narration") or "").strip():
            skip("silent")
            continue
        if i == 0:
            skip("first_beat")
            continue
        if i == len(beats) - 1:
            skip("last_beat")
            continue
        ms = find_places(b["narration"], language)
        if not ms:
            continue
        rep["considered"] += 1
        where = about_where(b["narration"], language) >= WHERE_MIN or (typ in REPLACE_OK and len([m for m in _unique(ms) if m.tier == "country"]) >= SPREAD_COUNTRIES)   # a spread of countries is where, too
        props = sc.get("props") or {}
        if start_t - last_t < SPACING_S:
            skip("spacing")
            continue
        if where and typ in REPLACE_OK:
            if n_maps >= cap:
                skip("cap_maps")
                continue
            if any((beats[j].get("scene") or {}).get("type") == "map" for j in (i - 1, i + 1) if 0 <= j < len(beats)):
                skip("adjacent_map")
                continue
            mp = build_map_props(b["narration"], ms, short)
            if mp is None:
                skip("unresolved_for_map")
                continue
            b["scene"] = {"type": "map", "props": mp}
            n_maps += 1
            rep["maps_added"] += 1
            last_t = start_t
        elif typ in INSET_OK:
            if rep["insets_added"] >= MAX_INSETS:
                skip("cap_insets")
                continue
            if _picture_is_person(props) or props.get("locator"):
                skip("person_or_has_inset")
                continue
            hint = " ".join(str(props.get(k) or "") for k in ("image_query", "alt", "clip_query")).lower()
            pool = [m for m in ms if m.strength >= 0.5]
            if not pool:
                skip("weak_places")
                continue
            pick = next((m for m in pool if m.surface.lower() in hint), None) or max(pool, key=lambda m: (m.strength, -m.start))
            loc = _make_locator(pick)
            if loc is None:
                skip("locator_failed")
                continue
            sc["props"] = {**props, "locator": loc}
            rep["insets_added"] += 1
            last_t = start_t
        else:
            skip("scene_type")
    return rep
