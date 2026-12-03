"""R427 S4 (docs/SOURCING_V2_R427.md): a deterministic rewrite of a picture query, no model, no network, USD 0.

The planner writes `image_query` in sentence case ("Indian subcontinent from space", "Andaman Islands tropical beach", "Hitler portrait") and an `alt` ("Portrait of Adolf Hitler"). Free picture
search engines answer short, specific queries and fail on long ones with adjectives. `variants()` gives at most three queries to try IN ORDER (the original first), `entities()` the named things
in the texts (for the Wikipedia and Commons route, engine/wiki_media.py). Both are pure functions of the words they are given.

Entity detection: a run of capitalised words (joined by "of", "de", ...), found in the query, the alt and the narration. A lone capitalised word at the START of a text is ambiguous ("Sandy beach",
"Darjeeling tea"): it counts only when the same word is never written in lower case anywhere in the three texts and is not a common word of the lists below. Years are not entities, they are
qualifiers. Nothing here checks that an entity exists: that is the lookup's job.
"""
import re
import unicodedata
from typing import Dict, List, NamedTuple, Optional, Sequence

MAX_VARIANTS = 3
MAX_QUERY_CHARS = 120

# Function words (never an entity on their own, never a qualifier).
STOP = frozenset("""a an the of in on at to for from by with and or but as is are was were be been being it its this that these those into onto over under about around between through during
after before above below up down out off near across along within without against toward towards than then there their his her our your my not no""".split())

# Words that describe a picture or a mood and kill recall when a search engine matches them literally.
KILLERS = frozenset("""tropical sandy beautiful scenic stunning gorgeous aerial vintage old ancient historic historical modern dramatic empty snowy large small big little huge tiny golden
peaceful calm quiet busy crowded colourful colorful bright dark cinematic high quality hd 4k photo photos picture pictures image images view views shot shots footage stock closeup close-up
wide panoramic generic typical beautifully lovely amazing epic majestic serene idyllic lush vibrant sunny rainy foggy misty cloudy night day morning evening summer winter spring autumn""".split())

# Capitalised only because they start a sentence or a title; never an entity.
COMMON_INITIAL = STOP | KILLERS | frozenset("""january february march april may june july august september october november december monday tuesday wednesday thursday friday saturday sunday
satellite portrait map maps chart diagram photo painting drawing illustration scene scenes people man men woman women child children soldiers troops crowd
group team city town village country world new first second third last next one two three four five six seven eight nine ten many some most all every each other another several
how why what when where who which whose whom""".split())   # R449: a question word that opens a video's title ("How Apollo 11 reached the Moon") is not a name

CONNECTORS = frozenset(("of", "de", "del", "la", "le", "von", "van", "der", "du", "da", "di", "the", "and"))
_NAME_CONNECTORS = frozenset(("of", "de", "del", "la", "le", "von", "van", "der", "du", "da", "di"))   # "and" and "the" never join two names
_TOKEN = re.compile(r"[^\W_](?:[^\W_]|[-–—'’.])*[^\W_]|[^\W_]")
_YEAR = re.compile(r"^(?:1[0-9]{3}|20[0-9]{2})s?$")


class Entity(NamedTuple):
    text: str            # "Andaman Islands"
    tokens: tuple        # ("Andaman", "Islands")
    weak: bool           # a lone capitalised word taken from the start of a text
    extended: str        # the run plus the lower-case word that follows it ("Indian army"), or ""
    count: int           # in how many of the three texts it appears (query, alt, narration)
    where: tuple         # which of ("query", "alt") it was found in (never only the narration)

    @property
    def phrases(self) -> List[str]:
        """What to look up, most specific first: "Indian army" before "Indian"."""
        return ([self.extended] if self.extended else []) + [self.text]


def norm(text: str) -> str:
    """Case, accents and punctuation removed (hyphen, en dash and em dash are spaces): the form two spellings of one name share."""
    t = unicodedata.normalize("NFKD", str(text or ""))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[\u2010-\u2015\-_/]", " ", t)
    t = re.sub(r"[^\w\s]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def tokens(text: str) -> List[str]:
    return _TOKEN.findall(str(text or ""))


def is_year(tok: str) -> bool:
    return bool(_YEAR.match(tok))


def years(text: str) -> List[str]:
    return [t for t in tokens(text) if is_year(t)]


def _cap(tok: str) -> bool:
    return bool(tok) and tok[0].isupper()


def content_words(text: str) -> List[str]:
    """Lower-cased words that say something: no function words, no years, no picture-describing adjectives."""
    out: List[str] = []
    for t in tokens(text):
        if is_year(t):
            continue
        for n in norm(t).split():
            if n and n not in STOP and n not in KILLERS and not n.isdigit():
                out.append(n)
    return out


def _runs(text: str, lower_seen: frozenset) -> List[Dict[str, object]]:
    """Capitalised runs of one text: [{toks, initial, next}]. `initial`: the run starts the text or a sentence. A run that starts a sentence loses its leading common words and the
    words that are written in lower case somewhere ("Ruins of Stalingrad" is "Stalingrad" when "ruins" appears in lower case)."""
    text = str(text or "")
    spans = [(m.start(), m.end()) for m in _TOKEN.finditer(text)]
    toks = [text[a:b] for a, b in spans]
    starts = {i for i in range(len(spans)) if i == 0 or re.search(r"[.!?:;]", text[spans[i - 1][1]:spans[i][0]])}   # a token that starts the text or a sentence
    out: List[Dict[str, object]] = []
    i = 0
    while i < len(toks):
        t = toks[i]
        if not _cap(t) or is_year(t) or norm(t) in STOP:
            i += 1
            continue
        j = i + 1
        run = [t]
        while j < len(toks):
            nxt = toks[j]
            if _cap(nxt) and not is_year(nxt) and norm(nxt) not in STOP:
                run.append(nxt)
                j += 1
            elif nxt.lower() in _NAME_CONNECTORS and j + 1 < len(toks) and _cap(toks[j + 1]) and not is_year(toks[j + 1]):
                run += [nxt, toks[j + 1]]
                j += 2
            else:
                break
        initial = i in starts
        if initial:
            while run and (norm(run[0]) in COMMON_INITIAL or norm(run[0]) in lower_seen or run[0].lower() in _NAME_CONNECTORS):
                run = run[1:]
        if run:
            nxt_word = toks[j] if j < len(toks) and not _cap(toks[j]) and not is_year(toks[j]) and norm(toks[j]) not in COMMON_INITIAL else ""
            out.append({"toks": run, "initial": initial and len(run) == len(toks[i:j]), "next": nxt_word})
        i = j
    return out


# R440 (D5): single words that name a whole class of things: as the ONLY thing left of a query they find anything ("Apollo lunar module above Moon" decayed to "Moon" and the reviewer rejected 27 pictures of the Moon). With
# `generic_last` an entity made only of these goes after the others, and `variants(broaden=True)` never ends on one.
GENERIC = frozenset("""moon earth sun sea ocean river lake mountain mountains sky space world planet star stars island islands city town village country land water desert forest road bridge tower building""".split())


def is_generic(text: str) -> bool:
    w = norm(text).split()
    return bool(w) and all(x in GENERIC or x in STOP for x in w)


def entities(query: str, alt: str = "", narration: str = "", generic_last: bool = False) -> List[Entity]:
    """The named things the QUERY and the ALT talk about, best first (in the query, in more texts, not weak, longer). The narration only confirms: an entity found nowhere else is not returned.
    A lone capitalised word that starts a text is `weak`: kept only when it is never written in lower case in the three texts and is not a common word."""
    texts = [("query", str(query or "")), ("alt", str(alt or "")), ("narration", str(narration or ""))]
    lower_seen = frozenset(norm(t) for _, txt in texts for t in tokens(txt) if t and not _cap(t))
    found: Dict[str, Dict[str, object]] = {}
    for where, txt in texts:
        for r in _runs(txt, lower_seen):
            toks = list(r["toks"])   # type: ignore[arg-type]
            weak = len(toks) == 1 and bool(r["initial"])
            if len(toks) == 1:
                n = norm(toks[0])
                if n in COMMON_INITIAL or len(n) < 2 or (weak and n in lower_seen):
                    continue
            key = norm(" ".join(toks))
            e = found.setdefault(key, {"toks": toks, "weak": True, "next": "", "where": set()})
            e["where"].add(where)   # type: ignore[union-attr]
            if not weak:
                e["weak"] = False
            if r["next"] and where != "narration" and not e["next"]:
                e["next"] = r["next"]
    out = []
    for e in found.values():
        w = e["where"]   # type: ignore[assignment]
        if not (w & {"query", "alt"}) or (e["weak"] and "query" not in w):   # type: ignore[operator]   # only the narration, or a lone sentence-initial word of the alt alone: not a name we can trust
            continue
        toks = [re.sub(r"['’]s$", "", t) if len(t) > 3 else t for t in e["toks"]]   # type: ignore[union-attr]   # R449: "Moon's" is "Moon", "Kennedy's" is "Kennedy" (an article was looked up for the possessive)
        out.append(Entity(" ".join(toks), tuple(toks), bool(e["weak"]), (" ".join(toks) + " " + str(e["next"])) if e["next"] else "", len(w),   # type: ignore[arg-type]
                          tuple(x for x in ("query", "alt") if x in w)))   # type: ignore[operator]
    out.sort(key=lambda e: (0 if "query" in e.where else 1, e.weak, -e.count, -len(e.tokens), e.text))
    uniq: List[Entity] = []
    for e in out:   # R449: "Moon's" and "Moon" are one name once the possessive is gone
        if all(norm(e.text) != norm(k.text) for k in uniq):
            uniq.append(e)
    out = uniq
    keep: List[Entity] = []
    for e in out:   # a run contained in a longer one ("Hitler" in "Adolf Hitler") is the same thing: the longer one stays
        n = norm(e.text)
        if any(n != norm(k.text) and (" " + n + " ") in (" " + norm(k.text) + " ") for k in out):
            continue
        keep.append(e)
    if generic_last:   # R440: "Apollo" before "Moon" (stable)
        keep = [e for e in keep if not is_generic(e.text)] + [e for e in keep if is_generic(e.text)]
    return keep


# R430: the nouns that end the name of a famous thing ("Great Wall", "Arabian Sea", "Indian Ocean", "Taklamakan Desert"): inside a long run of capitalised words ("Han Great Wall Gansu", "Arabian Sea Indian Ocean") they mark
# the sub-name a picture search or an encyclopedia knows. The owner's Silk Road video found nothing for the first and a hotel's dhow for the second.
HEADS = frozenset("""wall walls sea ocean river desert mountains mountain mount road bridge tower temple palace castle cathedral gate canal island islands lake valley empire dynasty war battle square city pass strait gulf bay
fort fortress mosque monastery harbour harbor port pyramid pyramids ruins falls coast""".split())


def broader(e: Entity, limit: int = 3) -> List[str]:
    """Shorter names inside the entity's run of capitalised words, longest first: "Han Great Wall Gansu" gives "Han Great Wall", "Great Wall"; "Arabian Sea Indian Ocean" gives "Arabian Sea", "Indian Ocean". Only a
    sub-name that ENDS in a head noun (HEADS) and does not START with one is returned, at least two words, and never the whole run. [] for a run of two words or fewer."""
    toks = [t for t in e.tokens]
    if len(toks) < 3:
        return []
    out: List[str] = []
    for n in range(len(toks) - 1, 1, -1):
        for a in range(0, len(toks) - n + 1):
            sub_ = toks[a:a + n]
            if norm(sub_[-1]) in HEADS and norm(sub_[0]) not in HEADS and norm(sub_[0]) not in CONNECTORS:
                out.append(" ".join(sub_))
    return out[:max(0, int(limit))]


def _qualifiers(text: str, drop: Sequence[str]) -> List[str]:
    dropped = {w for d in drop for w in norm(d).split()}
    seen: List[str] = []
    for w in content_words(text):
        if w not in dropped and w not in seen:
            seen.append(w)
    return seen


def variants(query: str, alt: str = "", narration: str = "", max_n: int = MAX_VARIANTS, broaden: bool = False, anchor_name: str = "") -> List[str]:
    """At most `max_n` queries to try in order. 1: the original. 2: the best entity with up to two qualifiers, adjectives and years dropped. 3: the entity alone (with the word that follows it when it is a lone capitalised word: \"Indian army\"); with no entity the first
    content words of the query, then of the alt. Never empty, never a repeat, never longer than 120 characters."""
    q = re.sub(r"\s+", " ", str(query or "")).strip()[:MAX_QUERY_CHARS]
    out: List[str] = [q] if q else []

    def add(v: str) -> None:
        v = re.sub(r"\s+", " ", v).strip()[:MAX_QUERY_CHARS]
        if v and norm(v) and all(norm(v) != norm(o) for o in out):
            out.append(v)

    ents = entities(query, alt, narration, generic_last=broaden)
    if ents:
        e = ents[0]
        add(" ".join([e.text] + _qualifiers(query, [e.text])[:2]))
        for ph in e.phrases:
            add(ph)
        if len(out) < max_n and broaden:   # R430: the entity alone gave nothing new ("Han Great Wall Gansu" twice): the shortest sub-name that ends in a head noun ("Great Wall")
            wide = broader(e)
            if wide:
                add(wide[-1])
        if len(out) < max_n and broaden and len(e.tokens) >= 4:   # R449: a run of five capitalised words ("Lunar Module Eagle Tranquility Base") is two names: each is a query of its own (it was ONE query, tried once, on every source)
            from . import qa_defects_r449 as q9
            for part in q9.split_run(e.tokens)[:2]:
                add(part)
    else:
        b, a = _qualifiers(q, []), _qualifiers(alt, [])
        add(" ".join(b[:3]))
        add(" ".join(a[:2]) if a else " ".join(b[:2]))
    if broaden:   # R440 (D5): never decay to a generic word ("Moon"): the original always stays, a variant that is only generic words goes
        out = [v for i, v in enumerate(out) if i == 0 or not is_generic(v)]
    if broaden and anchor_name and norm(anchor_name) not in norm(q):   # R449: a beat of the video's mission asks for the mission with its own name first ("Apollo 11 Lunar Module Eagle"), the second query
        from . import qa_defects_r449 as q9
        terms = q9.subject_terms(query, alt, {"name": anchor_name, "prog": anchor_name.split()[0].lower()}, narration)
        v = " ".join([anchor_name] + terms[:1]).strip()
        if v and all(norm(v) != norm(o) for o in out):
            out.insert(1 if out else 0, v[:MAX_QUERY_CHARS])
    return out[:max(1, int(max_n))]


def specific_phrase(e: "Entity", query: str, alt: str = "") -> str:
    """R440 (D5): a lone capitalised word that starts a text ("Apollo lunar module above Moon") is ambiguous on its own (the Greek god): the word with the scene's own next words ("Apollo lunar module") is what to ask first. "" when the
    entity is not such a word or the scene has no other words."""
    if not (e.weak and len(e.tokens) == 1):
        return ""
    names = [t for x in entities(query, alt) for t in x.tokens]
    quals = [w for w in _qualifiers(" ".join([query, alt]), names) if w not in GENERIC][:2]
    return " ".join([e.text] + quals) if quals else ""


def related_phrases(query: str, alt: str = "", narration: str = "", topic: str = "", limit: int = 3) -> List[str]:
    """R440 (D5): what to ask an encyclopedia for when the named thing itself gave no usable picture: each non-generic entity of the scene with the scene's own other words ("Apollo" + "lunar module" is
    "Apollo lunar module"), then the video's main named thing from its title ("Apollo 11"), whose own article and category hold the pictures of its parts. Deterministic; at most `limit`."""
    ents = [e for e in entities(query, alt, narration, generic_last=True) if not is_generic(e.text)]
    names = [t for e in entities(query, alt, narration) for t in e.tokens]
    quals = [w for w in _qualifiers(" ".join([query, alt]), names) if w not in GENERIC][:2]
    out: List[str] = []

    def add(v: str) -> None:
        v = re.sub(r"\s+", " ", v).strip()
        if v and all(norm(v) != norm(o) for o in out):
            out.append(v)

    for e in ents[:2]:
        if quals:
            add(" ".join([e.text] + quals))
    from . import qa_defects_r449 as q9
    anc = q9.anchor(topic)
    if anc:   # R449: the video's numbered mission ("Apollo 11") is the thing whose article and category hold the pictures of its parts
        add(anc["name"])
    tops = [x for x in entities(topic) if not is_generic(x.text)]
    tops.sort(key=lambda x: topic.find(x.text) if topic.find(x.text) >= 0 else 10 ** 6)   # the video's title leads: its first named thing
    for e in tops[:1]:
        if not anc:
            add(e.phrases[0])
    return out[:max(0, int(limit))]
