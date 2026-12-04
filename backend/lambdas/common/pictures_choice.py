"""The creator's picture choice: Pictures On / Off / Auto (R519 design, owner decisions of 4 Dec 2026; build R521, docs/PICTURES_CHOICE_BUILD_R521.md).

ONE knob, `pictures_choice_on` (common/plans.py; ON on QA, OFF in production). Off: nothing here is called and every video is made exactly as before.

The owner's rule:
  * the planner's "does this topic need pictures?" decides ONLY when the creator left pictures on Auto; pictures chosen = pictures delivered, no question; no pictures = none;
  * Auto gives pictures for every real-look topic (1 scene in 2 for news and ideas, 2 in 3 for visual topics) and turns them off only for a short list kept HERE in code
    (a coding tutorial, a maths derivation, the creator's own slides, a fixed script that is a quote);
  * Off keeps our own drawn charts, maps, diagrams, icons, text and the moving background, and drops only photographs, clips, web images and generated illustrations;
    media the creator attached wins over Off, with a note in the record;
  * the Real tile means pictures On (the API id stays `real`); a Mix's real scenes follow the same On rule;
  * real company logos are descoped (never found, fetched or drawn: a creator who wants one uploads it); no generated picture of a real person or of the news event as if real.

What lives here (pure: no model, no AWS, no clock):
  `parse_form`      the typed form field `pictures` (on / off / auto; absent = auto), validated, stored only when it says something (auto is never stored)
  `words`           the deterministic word reader ("with photos", "lots of pictures" = on; "no pictures", "only text" = off), nine languages, precision first
  `asked`           what the creator asked, by precedence: the form field > the tile, ingredients and attached media (form) > the words > auto
  `settle`          the RESOLVED value of one video (on / off / n/a), its tier (visual 2 in 3, news 1 in 2) and why; the planner's flag chooses the tier only
  `floor_problems`  the picture floor as ordinary beat-sheet problems (field `pictures`, never hard), repaired in the existing s1r rounds
  `enforce_off`     Off by code after the plan: a photograph, gallery, clip or annotated photograph that is not the creator's own becomes our own text card (a board in a sketch video)
  `measure` / `delivery_entry` / `timeline_delivered`  the honest record: what was asked and what the video really shows
  `illustration_ref` the credits of the generated illustrations (R358 price), a line of its own on top of the price
"""
import math
import re
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

from common import ai_knobs

KNOB = "pictures_choice_on"
CODE = "pictures_choice"   # the code of the ONE delivery line this module writes (the field `pictures` also carries other notes)
FIELD = "pictures"          # the beat-sheet problems of the floor carry this field (never hard; never a failed video)
VALUES = ("on", "off", "auto")
# a picture-class scene: something real (or drawn as a place) to look at, not our own type. A map is a picture for the floor (it shows where); `whiteboard` only in a Mix (a drawn board)
PICTURE_TYPES = ("image", "gallery", "clip", "map", "annotated_image", "photo_frame", "photo_collage")
STOCK_PICTURE_TYPES = ("image", "gallery", "clip", "annotated_image")   # what Off removes (the creator's own media in these stays)
TIERS = {"visual": (2, 3), "news": (1, 2)}   # (pictures, of beats): 2 in 3 for a visual topic (today's R430 density, Silk Road and Apollo unchanged), 1 in 2 for everything else
MAX_RUN = 2                 # never more than two beats in a row without a picture
OPEN_WITHIN = 2             # a picture in the first two beats (R519 4.6: the liked videos open on a stat, then a picture)
EVIDENCE = ("photo", "clip", "illustration", "map", "chart", "text")   # the beat sheet's `visual.evidence` (R516 4.1, without the descoped logo marks)
ILLUSTRATION_CAP = 3        # generated illustrations per video with the picture choice (owner: 3-4); the catalog serves the rest for free
ILLUSTRATION_USD = 0.05     # one generation (common/clip_config `image_price_usd`, measured 0.0442 + 0.001); a test pins the two together
USD_PER_CREDIT = 0.15       # R358: at the lowest net value of a credit (Max, 0.425 at x1) and the typical margin, one credit covers about USD 0.15 of real cost
GENERATING_PLANS = ("max", "test")   # common/clip_config.GENERATE_PLANS: Free and Pro never generate, so they never pay this line
# the short list where Auto switches pictures OFF (owner decision 2): kept in code, never a free model answer
OFF_SKILLS = ("coding-tutorial", "deck-explainer")
_MATHS = re.compile(r"\b(?:deriv(?:e|ation|ing)|proof|prove|proving|demostraci[oó]n|demostrar|demuestra|d[eé]monstration|d[eé]montrer|herleitung|beweis|dimostrazione|dimostrare|"
                    r"demonstra[cç][aã]o|afleiding|bewijs|dow[oó]d|wyprowadzenie|todistus|johdetaan)\b.{0,60}\b(?:equation|formula|theorem|integral|identity|lemma|ecuaci[oó]n|f[oó]rmula|teorema|"
                    r"[eé]quation|formule|th[eé]or[eè]me|gleichung|formel|satz|equazione|teorema|equa[cç][aã]o|vergelijking|stelling|r[oó]wnanie|wz[oó]r|twierdzenie|yht[aä]l[oö]|kaava|lause)"
                    r"|\b(?:equation|formula|theorem|ecuaci[oó]n|f[oó]rmula|teorema)\b.{0,40}\b(?:derivation|derived|proof|demostraci[oó]n|derivada paso a paso)\b", re.I)
_CODE = re.compile(r"\b(?:python|javascript|typescript|java|c\+\+|c#|rust|golang|sql|html|css|bash|regex|api|function|code|coding|programming|programar|programaci[oó]n|c[oó]digo)\b.{0,40}\b(?:tutorial|step by step|paso a paso|how to|c[oó]mo)\b"
                   r"|\b(?:tutorial|how to|c[oó]mo)\b.{0,40}\b(?:python|javascript|typescript|c\+\+|rust|golang|sql|html|css|bash|regex|code|c[oó]digo)\b", re.I)
_QUOTE_MARKS = "\"'“”‘’«»„"

_forced: Optional[bool] = None
_lock = threading.Lock()


def use(flag: Optional[bool]) -> None:
    """The launcher, the quote and the review read the knob from the plans config (no `ai` knobs are set there); None: the run's `ai` knobs decide (the plan step)."""
    global _forced
    with _lock:
        _forced = flag


def enabled() -> bool:
    return _forced if _forced is not None else ai_knobs.on(KNOB)


def on_in(cfg: Optional[Dict[str, Any]]) -> bool:
    """The knob in a plans config (the launcher, the quote)."""
    return isinstance(cfg, dict) and cfg.get(KNOB) is True


# ================================================================================================ the form field
class Invalid(ValueError):
    pass


def parse_form(body: Dict[str, Any]) -> Dict[str, Any]:
    """The typed `pictures` field of a create request: {} when absent, null or `auto` (nothing stored, the fingerprint is today's), {"pictures": "on" | "off"} otherwise.
    Raises Invalid for any other value. Called by common/look_choice.parse_pictures (the launcher calls it only while the knob is on)."""
    v = body.get("pictures") if isinstance(body, dict) else None
    if v is None or v == "auto":
        return {}
    if not isinstance(v, str) or v not in VALUES:
        raise Invalid("'pictures' must be one of: " + ", ".join(VALUES))
    return {"pictures": v}


# ================================================================================================ the words (deterministic, precision first)
_PIC_NOUN = (r"(?:photos?|photographs?|pictures?|images?|imagery|footage|b-roll|stock\s+(?:photos?|images?|footage)|fotos?|fotograf[ií]as?|im[aá]genes|imagenes|"
             r"photographies?|bilder[n]?|fotografien|foto's|afbeeldingen|beelden|immagini|fotografie|imagens|zdj[eę][cć](?:ia|iami)?|obraz(?:y|[oó]w|ami)|kuv(?:ia|illa|at|ien))")
_MANY = r"(?:lots\s+of|a\s+lot\s+of|plenty\s+of|many|more|loads\s+of|tons\s+of|muchas|muchos|m[aá]s|beaucoup\s+de|plus\s+de|viele[n]?|mehr|molte|molti|pi[uù]|muitas|muitos|mais|veel|meer|du[zż]o|wiele|wieloma|paljon|enemm[aä]n)"
_WANT_CUE = (r"(?:with|use|using|add|include|including|put\s+in|show|full\s+of|con|usa|usar|usando|a[ñn]ade|incluye|pon|muestra|avec|utilise[rz]?|ajoute[rz]?|mit|verwende|zeige|nutze|"
             r"usa|aggiungi|mostra|com|use|adicione|mostre|met|gebruik|toon|z|u[zż]yj|poka[zż]|dodaj|k[aä]yt[aä]|lis[aä][aä])")
_ON_RE = re.compile(r"(?<![\w])(?:(?P<cue>" + _WANT_CUE + r")\s+(?:(?:a|an|the|some|real|good|nice|unas?|des|de|del|las|los|vrais?|echte[n]?|vere|reais|echte|prawdziwe|oikeita)\s+)?(?:" + _MANY + r"\s+)?"
                    r"(?:(?:real|good|nice|reales|vraies|echte[n]?|vere|reais|prawdziwe|oikeita)\s+)?" + _PIC_NOUN + r"|(?P<many>" + _MANY + r")\s+(?:(?:real|reales)\s+)?" + _PIC_NOUN
                    + r"|(?:photo|picture|image)[- ]heavy|kuvien\s+kanssa|kuvilla)(?![\w])", re.I)
_OFF_STRONG = r"(?:without|w/o|with\s+no|sin|sans|ohne|senza|sem|zonder|bez|ilman)"
_OFF_BARE = r"(?:no|zero|ning[uú]na?|pas\s+de|aucune?|keine?|nessuna?|nenhuma?|geen|[zż]adnych|ei)"
_OFF_RE = re.compile(r"(?<![\w])(?P<cue>" + _OFF_STRONG + r"|" + _OFF_BARE + r")\s+(?:(?:any|stock|real|more|las|los|des|der|die|delle|de)\s+)?(?:" + _PIC_NOUN + r")(?![\w])"
                     r"|(?<![\w])(?:(?:only|just|solo|s[oó]lo|seulement|uniquement|nur|soltanto|apenas|s[oó]|alleen|tylko|vain)\s+(?:the\s+|el\s+|du\s+|de\s+)?(?:text|texto|texte|testo|tekst|teksti[aä]?)"
                     r"|(?:text|texto|texte|testo|tekst)\s+(?:only|solo|s[oó]lo|seulement|uniquement|nur|soltanto|apenas|alleen|tylko)"
                     r"|(?:text|graphics)[- ]only)(?![\w])", re.I)


def _off_sure(text: str, m: "re.Match[str]") -> bool:
    """A refusal is an instruction, not a statement about the topic ("a world with no pictures"): the same clause rules as the brief's other refusals (common/creative_brief)."""
    from common import creative_brief as cb

    cue = m.group("cue") if "cue" in (m.groupdict() or {}) else None
    if not cue:   # "only text", "text only": always an instruction
        return True
    before, after = text[:m.start()], text[m.end():]
    if re.fullmatch(_OFF_STRONG, " ".join(cue.split()), re.I):
        return not cb._TOPIC_HEAD.search(before)   # noqa: SLF001 - the one list of topic heads
    return bool(cb._CLAUSE_START.search(before) or cb._POLITE_AFTER.search(after))   # noqa: SLF001


def words(prompt: Any) -> Optional[Dict[str, Any]]:
    """The picture wish of the creator's OWN words: {value: on | off, stance: want, source: words, evidence, confidence: high} or None. A sure refusal wins over a want.
    The deterministic reader is FIRST and is used whatever the model reading says (the model reader has no picture field)."""
    text = " ".join(str(prompt or "").split())
    if not text:
        return None
    for m in _OFF_RE.finditer(text):
        if _off_sure(text, m):
            return {"value": "off", "stance": "want", "source": "words", "evidence": text[m.start():m.end()].strip()[:120], "confidence": "high"}
    m = _ON_RE.search(text)
    if m:
        from common import creative_brief as cb
        if not (m.group("cue") and cb._TOPIC_HEAD.search(text[:m.start()])):   # noqa: SLF001
            return {"value": "on", "stance": "want", "source": "words", "evidence": text[m.start():m.end()].strip()[:120], "confidence": "high"}
    return None


# ================================================================================================ what the creator asked
def _media_count(options: Dict[str, Any]) -> int:
    """The creator's own photos and videos on the request (uploads, library items, clips)."""
    return sum(len(options[k]) for k in ("media", "library_media", "video_assets") if isinstance(options.get(k), list))


def _form(options: Dict[str, Any], media: bool) -> Optional[Dict[str, Any]]:
    """The form's say, most specific first: the typed field; the Real tile, a Mix, the stock ingredients; the creator's media. None: the form said nothing about pictures."""
    from common import look_choice

    v = options.get("pictures")
    if v in ("on", "off"):
        return {"value": v, "source": "form", "by": "pictures"}
    chosen = look_choice.from_legacy(options)
    look = chosen.get("look")
    if look == "real" and options.get("fv_look") == "real" and not options.get("look"):   # R493: a look the first-video policy set is the product's choice, not the creator's
        look = None
    ings = chosen.get("ingredients") or []
    if look == "real":
        if "sketch" in ings and set(ings) - {"sketch"}:
            return {"value": "on", "source": "form", "by": "mix"}
        if set(ings) & {"stock_photo", "stock_video"}:
            return {"value": "on", "source": "form", "by": "ingredients"}
        return {"value": "on", "source": "form", "by": "real"}
    if media or options.get("own_media_only") is True:
        return {"value": "on", "source": "form", "by": "own_media"}
    return None


def asked(options: Optional[Dict[str, Any]], prompt: Any, brief: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """What the creator asked about pictures: {value: on | off | auto, source: form | words | default, by, evidence?, conflict?}. Precedence: the form beats the words, the words beat
    the default (a sure wish that lost is kept as `conflict`, as every brief field). `brief`: the resolved Creative Brief when the plan step has one (its `pictures` field is the
    same reading); else the form and the words are read here. Attached media wins over Off (the more specific act): value on, `conflict` the refusal, `why` own_media_wins."""
    o = dict(options or {})
    media = bool(_media_count(o)) or bool(o.get("own_media_only"))
    form = _form(o, media)
    said = words(prompt)
    if said is None:
        from common import creative_brief as cb
        lk = (cb.read_words(prompt) or {}).get("look") if prompt else None
        if lk and lk.get("value") == "real" and lk.get("stance") == "want" and lk.get("confidence") == "high":   # "real photos", "fotos reales": the words chose the Real look, which means pictures
            said = {"value": "on", "stance": "want", "source": "words", "evidence": lk.get("evidence"), "confidence": "high"}
    if form is not None:
        out = {"value": form["value"], "source": "form", "by": form["by"]}
        if said and said["value"] != form["value"]:
            out["conflict"] = {"value": said["value"], "source": "words", "evidence": said.get("evidence")}
            if form["by"] == "own_media" and said["value"] == "off":   # owner decision 3: the attached media wins over Off in the words, and the record says so
                out["why"] = "own_media_wins"
    elif said is not None:
        out = {"value": said["value"], "source": "words", "by": "words", "evidence": said.get("evidence")}
    else:
        out = {"value": "auto", "source": "default", "by": "default"}
    if out["value"] == "off" and media:   # owner decision 3: the creator's own pictures are the more specific act
        out = {**out, "value": "on", "why": "own_media_wins", "conflict": {"value": "off", "source": out["source"], **({"evidence": out.get("evidence")} if out.get("evidence") else {})}}
    return out


def brief_field(options: Optional[Dict[str, Any]], prompt: Any) -> Optional[Dict[str, Any]]:
    """The Creative Brief's `pictures` field (common/creative_brief, while the knob is on): the brief's usual shape; None for Auto with nothing said."""
    a = asked(options, prompt)
    if a["value"] == "auto":
        return None
    f = {"value": a["value"], "stance": "want", "source": a["source"], "evidence": a.get("evidence"), "confidence": "high"}
    if a.get("conflict"):
        f["conflict"] = {"value": a["conflict"]["value"], "stance": "want", "source": a["conflict"]["source"], "evidence": a["conflict"].get("evidence")}
    return f


# ================================================================================================ the resolved value of one video
def off_reason(prompt: Any, skill_ids: Sequence[str], options: Optional[Dict[str, Any]] = None, fixed: Optional[Sequence[str]] = None) -> Optional[str]:
    """Auto's short list (owner decision 2), in code: why a real-look Auto video has NO pictures, or None (it has them)."""
    ids = set(skill_ids or [])
    o = options or {}
    text = " ".join(str(prompt or "").split())
    if o.get("deck") or "deck-explainer" in ids:
        return "own_slides"
    if "coding-tutorial" in ids or _CODE.search(text):
        return "code_tutorial"
    if _MATHS.search(text):
        return "maths_derivation"
    if fixed:
        whole = " ".join(" ".join(str(x).split()) for x in fixed).strip()
        if len(whole) > 2 and whole[0] in _QUOTE_MARKS and whole[-1] in _QUOTE_MARKS + ".":
            core = whole.rstrip(".")
            if core and core[-1] in _QUOTE_MARKS:
                return "fixed_quote"
    return None


def settle(a: Dict[str, Any], *, look: str, visual: Optional[bool], skill_ids: Sequence[str] = (), prompt: Any = "", options: Optional[Dict[str, Any]] = None,
           fixed: Optional[Sequence[str]] = None, recipe: str = "") -> Dict[str, Any]:
    """The picture rule of ONE video, decided by code before a word is written:
    {asked, source, by, evidence?, conflict?, resolved: on | off | n/a, tier: visual | news, share: [a, b], why}. The planner's `visual` flag (S0 or a visual guide) chooses the TIER
    only. Whiteboard and cartoon looks are looks of their own (n/a), except that a sure Off removes the whiteboard's one picture per 30 s."""
    tier = "visual" if visual else "news"
    out: Dict[str, Any] = {"asked": a["value"], "source": a["source"], "by": a.get("by") or a["source"]}
    for k in ("evidence", "conflict"):
        if a.get(k):
            out[k] = a[k]
    if look == "cartoon":
        return {**out, "resolved": "n/a", "why": "cartoon_look"}
    if look == "whiteboard":
        return {**out, "resolved": "off" if a["value"] == "off" else "n/a", "why": "asked_off" if a["value"] == "off" else "whiteboard_look"}
    if a["value"] == "on":
        why = a.get("why") or {"pictures": "asked_on", "real": "real_tile", "mix": "mix_tile", "ingredients": "stock_ingredients", "own_media": "own_media", "words": "asked_in_words"}.get(out["by"], "asked_on")
        return {**out, "resolved": "on", "tier": tier, "share": list(TIERS[tier]), "why": why}
    if a["value"] == "off":
        return {**out, "resolved": "off", "why": "asked_off"}
    off = off_reason(prompt, skill_ids, options, fixed)
    if off:
        return {**out, "resolved": "off", "why": off}
    return {**out, "resolved": "on", "tier": tier, "share": list(TIERS[tier]), "why": "auto_" + tier}


def stored(plan: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The rule stored with a plan (`plan["pictures"]`): a retry, a resumed plan or an edit keeps it and never asks the planner again."""
    p = (plan or {}).get("pictures")
    return p if isinstance(p, dict) and p.get("resolved") in ("on", "off", "n/a") else None


# ================================================================================================ the floor (beat-sheet problems)
def _share_words(a: int, b: int) -> str:
    """'one beat in two', 'two beats in three' (the words of the prompt and the repair message)."""
    names = {1: "one", 2: "two", 3: "three", 4: "four"}
    return f"{names.get(a, a)} beat{'s' if a > 1 else ''} in {names.get(b, b)}"


def is_picture(beat: Dict[str, Any], boards: bool = False) -> bool:
    t = beat.get("scene_type") or (beat.get("scene") or {}).get("type")
    return t in PICTURE_TYPES or (isinstance(beat.get("media"), list) and bool(beat["media"])) or (boards and t == "whiteboard")   # (a sheet beat's `media` is the list of the creator's ids; a plan beat's is its measured media record)


_HOOK_TYPES = ("stat", "counter", "headline", "quote")
_KEEP_LAST = ("chart", "stat", "counter", "timeline", "table", "equation", "code", "quote", "map", "versus", "pie", "scatter", "area", "stacked", "bar_race")   # numbers and structures: asked to change last


def _picture_flags(beats: Sequence[Dict[str, Any]], boards: bool, diagrams: bool) -> List[bool]:
    """Which beats count as a picture for the floor. R544 (knob `diagram_v3_on`, `diagrams=True`): a diagram that is within the limits of common/diagram_caps (one per 45 s, never two in a row) is a picture
    too: diagram v3 draws it on a picture backdrop of its own, and a chain or a loop must not be turned into a photograph to meet the floor (the live run of 4 Dec: 17 beats, 0 diagrams)."""
    pic = [is_picture(x, boards) for x in beats]
    if diagrams:
        from common import diagram_caps

        for i in diagram_caps.keep_beats(beats):
            pic[i] = True
    return pic


def floor_problems(beats: Sequence[Dict[str, Any]], tier: str, *, first: bool = True, boards: bool = False, types: Sequence[str] = (), diagrams: bool = False) -> List[Dict[str, Any]]:
    """The picture floor of a beat sheet with pictures On, as ordinary problems ({beat, field: "pictures", error, hard: False}), each naming ONE beat to make a picture:
      * at least a in b beats are picture-class (TIERS; a pause counts as a beat), * a picture in the first two beats (of the video, `first`), * never three beats in a row without one.
    A Mix (`boards`): its drawn boards count as pictures (code places them; the real scenes follow the same rule). The beats named are spread over the video, plain text first."""
    n = len(beats)
    if n == 0:
        return []
    a, b = TIERS.get(tier, TIERS["news"])
    pic = _picture_flags(beats, boards, diagrams)
    flag: List[int] = []

    def add(i: int) -> None:
        if 0 <= i < n and not pic[i] and i not in flag:
            flag.append(i)

    if first and not any(pic[:OPEN_WITHIN]):
        add(1 if n > 1 and (beats[0].get("scene_type") in _HOOK_TYPES) else 0)
    i = 0
    while i < n:   # runs of beats without a picture: every third beat of a run becomes one
        if pic[i] or i in flag:
            i += 1
            continue
        j = i
        while j < n and not pic[j] and j not in flag:
            j += 1
        for k in range(i + MAX_RUN, j, MAX_RUN + 1):
            add(k)
        i = j
    need = math.ceil(n * a / b - 1e-9)
    have = sum(pic) + len(flag)
    if have < need:
        rest = [i for i in range(n) if not pic[i] and i not in flag]
        more = need - have
        chosen: List[int] = []
        plain = [i for i in rest if beats[i].get("scene_type") not in _KEEP_LAST]
        later = [i for i in rest if beats[i].get("scene_type") in _KEEP_LAST]
        for group in (plain, later):
            if len(chosen) >= more:
                break
            k = more - len(chosen)
            if k >= len(group):
                chosen += group
            else:   # spread over the video
                chosen += [group[int(x * len(group) / k)] for x in range(k)]
        for i in chosen:
            add(i)
    allowed = [t for t in ("image", "gallery", "clip", "map") if not types or t in types]
    kinds = ", ".join(f"`{t}`" for t in allowed) or "a picture type"
    msg = (f"the creator's video carries pictures (at least {_share_words(a, b)} with a picture, one of the first two beats with one, never three beats in a row without one). Make THIS beat a "
           f"picture ({kinds}), keep what its narration says, and set `visual` to the picture's evidence and a concrete subject to search for (a place, an object, a person-type at work: "
           f"'a junior analyst at a laptop'; for an abstract idea an everyday thing that stands for it: 'a padlock on a laptop keyboard'). Generic footage only for general things, "
           f"never as the news event itself; never a logo; never a made-up picture of a real person")
    return [{"beat": i + 1, "field": FIELD, "error": msg, "hard": False} for i in sorted(flag)]


def floor_verdict(beats: Sequence[Dict[str, Any]], tier: str, *, boards: bool = False, diagrams: bool = False) -> Dict[str, Any]:
    """The floor measured on beats (sheet beats or plan beats): {pictures, beats, need, first_two, longest_run, ok}."""
    n = len(beats)
    a, b = TIERS.get(tier, TIERS["news"])
    pic = _picture_flags(beats, boards, diagrams)
    run = best = 0
    for x in pic:
        run = 0 if x else run + 1
        best = max(best, run)
    need = math.ceil(n * a / b - 1e-9) if n else 0
    first_two = any(pic[:OPEN_WITHIN]) if n else True
    return {"pictures": sum(pic), "beats": n, "need": need, "first_two": first_two, "longest_run": best, "ok": sum(pic) >= need and first_two and best <= MAX_RUN}


def beat_sheet_note(tier: str, case_images: bool, case_clips: bool, web: bool) -> str:
    """The density note of the beat-sheet guide when pictures are On (replaces the visual-topic note; R430's words kept for the visual tier by genres._visual_note)."""
    a, b = TIERS.get(tier, TIERS["news"])
    parts = []
    if case_images:
        parts.append("a photograph (`image`) or a `gallery` of what the narration names; for an idea with no photograph, an everyday object or a person-type that stands for it (a padlock on code for encryption, a junior analyst at a laptop for entry-level work)")
    if case_clips:
        parts.append("a `clip` of generic footage for motion and atmosphere" + (" (an office, a data centre, people at work: labelled illustrative, never the news event itself)" if web else ""))
    parts.append("a `map` where the narration names a place")
    if ai_knobs.on("diagram_v3_on"):   # R544: a true chain or loop is not turned into a photograph
        parts.append("a `diagram` where the narration says a real chain (so, then, leads to), a loop that comes back to its start, or a hub: it is drawn on a picture of its own and counts as a picture here")
    return ("PICTURES ON (the creator chose pictures, or this topic gets them): at least " + _share_words(a, b) + " with a picture: " + "; ".join(parts) + ". One of the first two beats is a picture, "
            "and never three beats in a row without one. Numbers and ideas can sit on a picture of their subject. For EVERY beat fill `visual`: its evidence (photo, clip, illustration, map, chart "
            "or text) and a concrete subject to search for. Never a company logo (name companies in words), never a made-up picture of a real person or of the event as if real.")


# ================================================================================================ Off, by code
def enforce_off(plan: Dict[str, Any], look: str = "real") -> List[str]:
    """Pictures Off after the plan: a stock photograph, gallery, clip or annotated photograph (not the creator's own) becomes our own text card; in a whiteboard video a board.
    Maps, charts, diagrams, icons, text and the background stay. -> warnings."""
    from engine import plan as plan_mod

    out: List[str] = []
    for i, b in enumerate(plan.get("beats") or []):
        sc = b.get("scene") or {}
        t, p = sc.get("type"), sc.get("props") or {}
        if t not in STOCK_PICTURE_TYPES or p.get("user_clip") or p.get("photo") or p.get("photos") or (isinstance(b.get("media"), list) and b["media"]):
            continue
        if look == "whiteboard":
            from engine import art_direction
            try:
                b["scene"] = {"type": "whiteboard", "props": art_direction._sanitizers()[0](art_direction.as_board(sc, str(b.get("narration") or "")))}   # noqa: SLF001
            except (ValueError, TypeError):
                b["scene"] = plan_mod._fallback_scene(str(b.get("narration") or ""))   # noqa: SLF001
        else:
            b["scene"] = plan_mod._fallback_scene(str(b.get("narration") or ""))   # noqa: SLF001
        out.append(f"beat {i + 1}: {t} replaced by our own card (pictures off)")
    return out


def label_illustrative_clips(plan: Dict[str, Any]) -> int:
    """A web-researched video with pictures On may use GENERIC stock footage for its non-event beats (owner decision, R516 Q3): every such clip carries the illustrative notice."""
    n = 0
    for b in plan.get("beats") or []:
        sc = b.get("scene") or {}
        if sc.get("type") == "clip" and not (sc.get("props") or {}).get("user_clip"):
            sc.setdefault("props", {})["pic_kind"] = "illustrative"
            n += 1
    return n


def settle_plan(plan: Dict[str, Any], pic: Dict[str, Any], *, look: str, web: bool = False, boards: bool = False, language: str = "en", auto: bool = False) -> List[str]:
    """The director's one pass after the plan is written (knob on): Off by code, the illustrative notice on generic clips of a web video, the stored rule `plan["pictures"]`
    (a retry or an edit keeps it), and the honest look record (the real look's share counts pictures only; `ok` is the floor; the canned reason replaced by a true one). -> warnings."""
    from engine import art_direction

    warns: List[str] = []
    if pic.get("resolved") == "off":
        warns += enforce_off(plan, look)
    labelled = label_illustrative_clips(plan) if pic.get("resolved") == "on" and web else 0
    beats = plan.get("beats") or []
    rec = dict(pic)
    rec["planned"] = floor_verdict(beats, pic.get("tier") or "news", boards=boards, diagrams=ai_knobs.on("diagram_v3_on")) if pic.get("resolved") == "on" else plan_delivered(plan)
    if labelled:
        rec["illustrative_clips"] = labelled
    plan["pictures"] = rec
    lk = plan.get("look")
    if isinstance(lk, dict) and lk.get("applied") in ("real", "mix"):
        a, b = TIERS.get(pic.get("tier") or "news", TIERS["news"])
        lk["share"] = measure_share(lk.get("families") or {}, plan)
        lk["min_share"] = round(a / b, 3) if pic.get("resolved") == "on" else 0.0
        lk["ok"] = bool(rec["planned"].get("ok")) if pic.get("resolved") == "on" else True
        lk["pictures"] = pic.get("resolved")
        canned = {art_direction._why(k, lang) for k in ("footage", "current") for lang in ("en", "es")}   # noqa: SLF001
        if auto and lk.get("why") in canned:
            lk["why"] = art_direction._why("pictures_on" if pic.get("resolved") == "on" else "pictures_off", language)   # noqa: SLF001
    return warns


# ================================================================================================ the honest record
def _scene_is_picture(sc: Dict[str, Any]) -> bool:
    t, p = sc.get("type"), sc.get("props") or {}
    if t == "map":
        return True
    if t in ("image", "annotated_image", "photo_frame"):
        return bool(p.get("asset") or p.get("photo"))
    if t in ("gallery", "photo_collage"):
        return bool(p.get("assets") or p.get("photos"))
    if t == "clip":
        return bool(p.get("asset") or p.get("clip_asset") or p.get("user_clip"))
    return False


def timeline_delivered(tl: Dict[str, Any]) -> Dict[str, Any]:
    """What the finished timeline really shows: {scenes, of, seconds_share, illustrations, longest_without_s}."""
    scenes = [s for s in (tl.get("scenes") or []) if isinstance(s, dict)]
    total = sum(float(s.get("duration") or 0.0) for s in scenes) or 1.0
    pics = [s for s in scenes if _scene_is_picture(s)]
    run = best = 0.0
    for s in scenes:
        run = 0.0 if _scene_is_picture(s) else run + float(s.get("duration") or 0.0)
        best = max(best, run)
    return {"scenes": len(pics), "of": len(scenes), "seconds_share": round(sum(float(s.get("duration") or 0.0) for s in pics) / total, 3),
            "illustrations": sum(1 for s in pics if (s.get("props") or {}).get("illustration")), "longest_without_s": round(best, 1)}


def timeline_settle(plan: Dict[str, Any], tl: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The timeline step (knob on, a plan with the rule): what the video REALLY shows after sourcing, stored as `plan["pictures"]["delivered"]`, and the plan's delivery line
    rewritten from it ("Pictures: asked On (Real) - delivered 6 of 9 scenes, 71 % of the time"). A picture the plan asked for that no safe source had is a shortfall, said, never
    filled with a wrong picture. -> the delivered record (None: no rule on this plan)."""
    rec = stored(plan)
    if rec is None:
        return None
    got = timeline_delivered(tl)
    if rec.get("resolved") == "on":
        a, b = TIERS.get(rec.get("tier") or "news", TIERS["news"])
        asked_n = int((rec.get("planned") or {}).get("pictures") or 0)
        got["short"] = max(0, asked_n - got["scenes"])
        credit = 0
        if ai_knobs.on("diagram_v3_on"):   # R544: a diagram of diagram v3 (on its own picture backdrop, within common/diagram_caps) counts for the floor, as it did when the beat sheet was checked
            from common import diagram_caps

            sc = [s for s in (tl.get("scenes") or []) if isinstance(s, dict)]
            credit = sum(1 for i in diagram_caps.keep([s.get("type") for s in sc], sum(float(s.get("duration") or 0.0) for s in sc)) if (sc[i].get("props") or {}).get("diagram_v3"))
            got["diagrams"] = credit
        got["floor_ok"] = got["scenes"] + credit >= math.ceil(got["of"] * a / b - 1e-9)
    rec["delivered"] = got
    entry = delivery_entry(rec, got)
    rows = plan.get("delivery")
    if entry and isinstance(rows, list):
        mine = [k for k, e in enumerate(rows) if isinstance(e, dict) and e.get("field") == FIELD and e.get("code") == CODE]
        if mine:
            rows[mine[0]] = entry
        else:
            rows.append(entry)
    return got


def plan_delivered(plan: Dict[str, Any]) -> Dict[str, Any]:
    """What the plan asks for before sourcing: picture-class scenes of the plan (a picture not found later is a shortfall, `timeline_delivered`)."""
    beats = plan.get("beats") or []
    return {"scenes": sum(1 for b in beats if (b.get("scene") or {}).get("type") in PICTURE_TYPES), "of": len(beats)}


def measure_share(families: Dict[str, float], plan: Dict[str, Any]) -> float:
    """art_direction.measure with the knob on: the real look's share is the share of the time with a PICTURE (photographs, galleries, clips and maps), never our text graphics."""
    from engine import art_direction

    beats = plan.get("beats") or []
    total = sum(art_direction.beat_seconds(b) for b in beats) or 1.0
    return round(sum(art_direction.beat_seconds(b) for b in beats if (b.get("scene") or {}).get("type") in PICTURE_TYPES) / total, 3)


_ASKED_WORDS = {"on": "On", "off": "Off", "auto": "Auto"}
_BY_WORDS = {"real": "Real", "mix": "Mix", "ingredients": "stock ingredients", "own_media": "your photos and videos", "pictures": "Pictures", "words": "your words", "default": "Auto"}


def delivery_entry(rec: Optional[Dict[str, Any]], delivered: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """ONE line of the delivery record (common/delivery.py): field `pictures`, what was asked (and how), what was delivered ("6 of 9 scenes"), and the status:
    applied / adapted (`partial_no_safe_picture`, `own_media_wins`, the Auto off reason). common/delivery.line words it ("Pictures On (Real): 6 of 9 scenes, 71 % of the time.")."""
    if not isinstance(rec, dict):
        return None
    got = delivered or rec.get("delivered") or {}
    asked_txt = _ASKED_WORDS.get(rec.get("asked"), "Auto")
    by = rec.get("by")
    if by in _BY_WORDS and rec.get("asked") != "auto":
        asked_txt += f" ({_BY_WORDS[by]})"
    status, reason = "applied", "pictures_on_delivered" if rec.get("resolved") == "on" else "pictures_off_delivered" if rec.get("resolved") == "off" else None
    if rec.get("resolved") == "on":
        n, of = int(got.get("scenes") or 0), int(got.get("of") or 0)
        delivered_txt = f"{n} of {of} scenes" + (f", {int(round(100 * float(got['seconds_share'])))} % of the time" if got.get("seconds_share") is not None else "")
        if got.get("short"):
            status, reason = "adapted", "partial_no_safe_picture"
            delivered_txt += f"; {got['short']} scene(s) had no safe picture"
        elif got.get("floor_ok") is False:
            status, reason = "adapted", "partial_no_safe_picture"
        if rec.get("why") == "own_media_wins":
            reason = "own_media_wins"
    elif rec.get("resolved") == "off":
        delivered_txt = "no pictures"
        if rec.get("asked") == "auto":
            reason = rec.get("why")
    else:
        delivered_txt = "the look's own pictures"
        if rec.get("asked") in ("on", "off"):
            status, reason = "not_available", rec.get("why")
    e = {"field": FIELD, "status": status, "asked": asked_txt, "delivered": delivered_txt, "source": rec.get("source") or "default", "code": CODE}
    if rec.get("evidence"):
        e["evidence"] = rec["evidence"]
    if reason:
        e["reason"] = reason
    return e


# ================================================================================================ the price of generated illustrations (R358)
def illustration_ledger_credits(scale: int = 1, cap: int = ILLUSTRATION_CAP, usd: float = ILLUSTRATION_USD) -> int:
    """Ledger credits at the live scale for the worst case of one video (the cap of generations, P90 = the cap: a news video asks for 3 abstract pictures): ceil(cap x USD / 0.15) x scale."""
    return int(math.ceil(cap * usd / USD_PER_CREDIT - 1e-9)) * max(1, int(scale))


def illustration_ref(prompt: Any, options: Optional[Dict[str, Any]], cfg: Optional[Dict[str, Any]], plan_id: Optional[str] = None, *, unlimited: bool = False, media: bool = False) -> int:
    """Reference credits (the x10 ledger) of the illustrations line for this request, or 0: the knob on, an account that can generate (Max, test, unlimited), a request that may
    get generated pictures (not a sketch or cartoon look, not pictures Off, no media of the creator's own, not a deck). THE one function the quote and Create share; `media`: the request carries the creator's own photos or videos (the price facts: both sides count the same)."""
    if not on_in(cfg):
        return 0
    if not (unlimited or str(plan_id or "") in GENERATING_PLANS):
        return 0
    o = dict(options or {})
    from common import look_choice

    look = (look_choice.from_legacy(o) or {}).get("look")
    if look in ("whiteboard", "cartoon") or o.get("deck") or o.get("own_media_only") is True or media:
        return 0
    a = asked({k: v for k, v in o.items() if k not in ("media", "library_media", "video_assets")}, prompt)
    if a["value"] == "off":
        return 0
    return illustration_ledger_credits(1) * 10
