"""The Creative Brief: ONE typed reading of what the creator asked for, resolved by code, read by every stage (docs/AI_FLOW_REDESIGN.md sections 4.2, 4.4 and 7, slice 2).

Before this, about ten readers looked at the same words, each for its own stage, and two of them could disagree ("No whiteboard please" was a whiteboard wish for one and a
refusal for another; "plain white background" was a moving 3D loop). Here the words are read once (`read_words`), a refusal is a VALUE ("no music" is
{value: "music", stance: "refuse"}), the colour and the motion of the background are two fields, and one function (`resolve`) applies the precedence:

    a form control the creator set  >  explicit words  >  a template's soft setting  >  something inferred  >  the default

Every field has the same shape:
    {"value": ..., "stance": "want" | "refuse", "source": "form" | "words" | "template" | "inferred" | "default", "evidence": "<exact words of the request>" | None,
     "confidence": "high" | "low", "status": "applied" | "not_available" | "not_checked" | "ignored", "reason": <key> | None}

Rules of the contract kept by code here:
  * evidence must be real: a field read from words carries a quote that IS in the request, or it is dropped (`clean`);
  * low confidence never enforces a refusal: it is recorded as "not sure" (`status: ignored`, `reason: not_sure`) and nothing changes;
  * unknown keys and values are dropped; a wish that fits no field is kept in `unmapped` with its quote, never dropped silently;
  * availability and owner rules are applied here, not in prompts: cartoon in words is "asked, choose the Cartoon style" (R323), a whiteboard on a stage without it is
    "not available yet", "no narration" and a voice in words are "not possible yet" (later slices);
  * the brief is data, never instructions.

Slice 3 (knob `creative_brief_model_on`, common/brief_reading.py): the request reading call's answer, once bound for a request's words (`set_reading`), is what `read_words`
and every view return; the keyword rules below are then its fallback (no reading: they answer) and its cross-check. Slice 4: `planner` hands the plan step the reading's
small decisions and `small_text` is how a small step sees the request (never only its first characters).

THIS MODULE MAKES NO MODEL CALL. The words are read by keyword rules (nine languages for the common refusals, English and Spanish for the rest), precision first: a wish the
rules are not sure about is not enforced. Slice 3 adds the model reading; these rules then stay as its fallback and as a cross-check in tests (tests/fixtures/creative_brief/).

How the stages read it (knob `creative_brief_on`, common/plans.py; OFF = the old readers, byte for byte):
  * `common/looks.wishes`, `engine/whiteboard_policy.wish`, `engine/background_wish.request_wish` are VIEWS of this one reading, so the look decision, the whiteboard policy,
    the pre-video note and the background can no longer disagree;
  * the plan step resolves the brief (`resolve`), turns it into the typed switches the form already sends (`apply`: `music: off`, `captions: false`), stores it with the
    plan (`plan["creative_brief"]`) and writes one delivery-record line per non-default field (`delivery_entries`, common/delivery.py);
  * `bind` makes the readers of the plan step's longer text (the request plus an attached document) answer with the reading of the creator's OWN words.

Pure: no model, no AWS, no clock, no heavy imports (the capabilities and request-check functions import it).
"""
import copy
import re
import threading
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from common import ai_knobs

KNOB = "creative_brief_on"
MODEL_KNOB = "creative_brief_model_on"   # slices 3 and 4: the request reading call (common/brief_reading.py) fills the brief, the planner's small decisions come from it and no small step cuts the request; needs KNOB too
SOURCES = ("form", "words", "template", "inferred", "default")
PRECEDENCE = {s: i for i, s in enumerate(SOURCES)}   # lower wins
STANCES = ("want", "refuse")

# field -> the values it may carry (None: free short text or a number, cleaned by `clean`)
FIELDS: Dict[str, Optional[Tuple[str, ...]]] = {
    "music": ("music",), "captions": ("captions",), "narration": ("narrator", "none", "own_voice"), "sound_effects": ("sound_effects",),
    "look": ("real", "whiteboard", "cartoon"), "board_scenes": ("board_scenes",),
    "background_motion": ("still", "moving", "3d"), "background_colour": ("light", "dark", "warm", "cool", "brand"),
    "platform": ("youtube", "shorts", "tiktok", "reels", "instagram_feed", "linkedin", "facebook", "x"), "aspect": ("16:9", "9:16", "1:1", "4:5"),
    "backdrop": ("office_bright", "meeting_glass", "home_office_cosy", "coworking_loft", "studio_neutral", "custom",   # R485: the stage background, a form choice only (common/stage_background.py)
                 "forest", "city", "school", "space", "rainbow", "meadow", "farm", "garden", "mountains", "harbour", "castle"),   # R538: the drawn places of the Cartoon set (common/animation_sets.PLACES; the launcher accepts them only while animation_sets_on is on)
    "voice": None,   # slice 8: {"gender": female | male, "locale": a Polly locale of the catalogue ("en-GB")} from words; a voice id (the Voice picker) from the form
    "pace": ("slower", "faster"),   # slice 8 (docs/NARRATION_PACE.md): the speaking speed, a real speed change of about 15 % (knob `pace_on`)
    "music_mood": ("calm", "warm", "upbeat", "inspiring", "dramatic", "modern"),   # slice 8: the six moods of the music library (common/sound_choice.MOODS, derived from the library's own tags)
    "voice_timbre": ("deep", "warm", "soft", "raspy", "young", "old"),   # slice 8: how a voice SOUNDS: the catalogue has no such attribute (engine/voices.py), so it is always "not possible yet"
    "script_mode": ("ours", "creator_text", "creator_text_trimmed"), "structure": None, "length_s": None, "language": None,
    "source": ("web_page",),   # R475 (docs/WEB_ADDRESS_INPUT.md; section 4.9): the video is made from a web page the creator linked: set by the launcher from the typed field, never read from words
    "brand": ("brand",),   # the creator's saved brand kit applies to this video (docs/BRAND_KIT.md; section 4.9 of the design): set by the launcher, never read from words
    "pictures": ("on", "off"),   # R521 (knob `pictures_choice_on`, common/pictures_choice.py): Pictures On / Off (absent = Auto); the form field, the Real tile, Mix, stock ingredients, attached media, the words
}

_forced: Optional[bool] = None
_forced_model: Optional[bool] = None
_lock = threading.Lock()


def use(flag: Optional[bool], model: Optional[bool] = None) -> None:
    """The request-side functions (launcher, request check) say whether the knob is on for this request (they read the plans config); None hands the answer back to the `ai`
    knobs of the run (the plan step). A warm function never keeps the last request's answer: every handler sets it. `model`: the same for MODEL_KNOB (slices 3 and 4);
    a caller that does not pass it leaves the model reading OFF for this request."""
    global _forced, _forced_model
    _forced = None if flag is None else bool(flag)
    _forced_model = None if flag is None else bool(model)


def enabled() -> bool:
    return _forced if _forced is not None else ai_knobs.on(KNOB)


def model_enabled() -> bool:
    """Slices 3 and 4 (knob `creative_brief_model_on`): the model's reading of the request is used where one was made, and no small step cuts the request. Only with the brief itself on."""
    return enabled() and (_forced_model if _forced_model is not None else ai_knobs.on(MODEL_KNOB))


# ================================================================================================ reading the words
def norm(text: Any) -> str:
    """The request as the reader sees it: NFC, whitespace collapsed (evidence is checked against this text)."""
    return " ".join(unicodedata.normalize("NFC", str(text or "")).split())


_W = r"[^\W\d_]"   # a letter of any language
# Words that may stand between a negation and the thing ("no background music", "sin ninguna música", "without any kind of captions")
_FILL = (r"(?:\s+(?:any|a|an|the|some|more|background|backing|added|extra|kind of|sort of|of|ning[uú]n|ninguna?|la|el|los|las|una?|de fondo|tipo de|de|d'|le|les|du|des|aucune?|"
         r"il|lo|gli|i|alcuna?|o|os|as|um|uma|qualquer|het|een|enige|eine?[nrm]?|jede?|żadn\w+|mit[aä][aä]n))*")
# Refusals that are instructions by themselves: a preposition ("without"), or a verb that tells us what to do.
_STRONG = (r"(?:without|w/o|with\s+no|with\s+zero|sin|sans|ohne|senza|sem|zonder|bez|ilman"
           r"|(?:please\s+)?(?:do\s+not|don['’]?t|dont|never)\s+(?:use|add|include|put|want|need|have|play|show|give\s+me|make\s+(?:it|this)|turn\s+(?:it|this)\s+into)"
           r"|i\s+(?:do\s+not|don['’]?t)\s+(?:want|need)|(?:i['’]?d\s+|i\s+would\s+)?rather\s+not\s+have|preferir[ií]a\s+(?:que\s+)?no\s+(?:tener|tuviera|tenga|llevara|lleve)|we\s+(?:do\s+not|don['’]?t)\s+(?:want|need)|no\s+need\s+for|(?:there\s+)?(?:should|must)\s+be\s+no|should\s+not\s+have|shouldn['’]?t\s+have"
           r"|skip|omit|remove|drop|disable|mute|avoid|exclude|leave\s+out|get\s+rid\s+of|turn\s+off|switch\s+off|hold\s+the|lose\s+the"
           r"|no\s+(?:quiero|queremos|uses|usar|pongas|poner|incluyas|incluir|a[ñn]adas|agregues|necesito|necesita|lleve|tenga|hagas|utilices)|que\s+no\s+(?:tenga|lleve|haya)"
           r"|quita(?:r|me)?|elimina(?:r)?|evita(?:r)?|omite|omitir|desactiva(?:r)?|apaga(?:r)?"
           r"|ne\s+(?:mets|mettez|veux|utilise|utilisez|ajoute)\s+pas|n['’]utilise[zs]?\s+pas|je\s+ne\s+veux\s+pas|enl[eè]ve|supprime|[eé]vite"
           r"|bitte\s+keine?[nrm]?|verzichte\s+auf|ich\s+will\s+keine?[nrm]?|nicht\s+(?:als|mit)"
           r"|non\s+(?:usare|voglio|mettere|aggiungere|inserire)|togli|evita"
           r"|n[aã]o\s+(?:use|usar|quero|coloque|colocar|adicione|inclua|ponha)|tire|remova|evite"
           r"|gebruik\s+geen|ik\s+wil\s+geen|nie\s+(?:u[zż]ywaj|chc[eę]|dodawaj)|usu[nń]|[aä]l[aä]\s+(?:k[aä]yt[aä]|lis[aä][aä]))")
# A bare negative: an instruction only at the start of a clause ("No music." / "..., no captions") or when followed by a polite word; "has no captions" is a statement.
_BARE = r"(?:no|not|zero|neither|ni|nada\s+de|ning[uú]n|ninguna?|pas\s+de|pas\s+d['’]|aucune?|keine?[nrm]?|niente|nessun[ao]?|nenhum[a]?|geen|[zż]adn\w+|ei)"
_CLAUSE_START = re.compile(r"(?:^|[.,;:!?()—–\-\n]|\b(?:and|but|also|plus|so|then|please|y|e|pero|tambi[eé]n|adem[aá]s|et|mais|und|aber|ed|ma|en|maar|i|ale|ja|mutta))\s*$", re.I)
_POLITE_AFTER = re.compile(r"^\s*(?:,?\s*(?:please|pls|plz|thanks|thank\s+you|por\s+favor|gracias|s['’]il\s+(?:vous|te)\s+pla[iî]t|merci|bitte|danke|per\s+favore|grazie|"
                           r"obrigad[oa]|alsjeblieft|alstublieft|prosz[eę]|kiitos))\b", re.I)
_PLACE_AFTER = re.compile(r"^\s+(?!at\s+all\b)(?:in|on|at|during|inside|en|durante|dans|im|nel|em|na|w)\s+" + _W, re.I)   # "No music in space: explain why" is a topic
# The thing that lacks it is the TOPIC, not our video: "a world without music", "life without subtitles", "vivir sin música"
_TOPIC_HEAD = re.compile(r"\b(?:worlds?|life|lives|live|living|survive|exist|days?|weeks?|years?|films?|movies?|cinema|era|times?|towns?|cit(?:y|ies)|part(?:y|ies)|weddings?|people|countr(?:y|ies)|"
                         r"mundos?|vidas?|vivir|vive[ns]?|d[ií]as?|pel[ií]culas?|cine|[eé]pocas?|fiestas?|bodas?|gente|ciudad(?:es)?|pueblos?|pa[ií]s(?:es)?|"
                         r"mondes?|vie|vivre|welt|leben|mondo|vita|vivere|wereld|leven|[sś]wiat|[zż]ycie|maailma|el[aä]m[aä])\s*$", re.I)
_OFF_AFTER = r"\s*(?::|=|-|\bis\b|\bare\b|\best[aá]n?\b)?\s*(?:off|disabled|none|not\s+needed|not\s+required|not\s+necessary|not\s+wanted|unwanted|isn['’]?t\s+(?:necessary|needed|required)|no\s+hace\s+falta|no\s+es\s+necesari[ao]|apagad[ao]s?|desactivad[ao]s?|aus|uit|d[eé]sactiv[eé]e?s?|no(?=\s*(?:[,.;!]|$|gracias|por\s+favor|grazie|obrigad[oa])))\b"
# Asking FOR the thing needs an explicit cue: "with calm music", "add subtitles", "con música"
_WANT = (r"(?:with|add|adding|include|including|use|using|put|play|want|need|give\s+me|plus|featuring|con|a[ñn]ade|a[ñn]adir|agrega(?:r)?|incluye|incluir|pon(?:er)?|usa(?:r)?|quiero|"
         r"avec|ajoute[zr]?|mit|f[uü]ge|com|adicione|met|voeg|z|dodaj)")
_WANT_FILL = r"(?:\s+(?:a|an|the|some|any|more|" + _W + r"{3,14})){0,3}?"
_ON_AFTER = r"\s*(?::|=|-)?\s*(?:on|enabled|activad[ao]s?|encendid[ao]s?)(?=\s*(?:[,.;!]|$|please|por\s+favor))"

# concept -> the nouns that name it (nine languages where cheap: en es fr de it pt nl pl fi)
NOUNS: Dict[str, str] = {
    "music": r"(?:music|soundtrack|songs?|jingles?|m[uú]sica|canci[oó]n(?:es)?|banda\s+sonora|musique|musik|hintergrundmusik|musica|muziek|achtergrondmuziek|muzyk[aiię]|musiikki[a]?|taustamusiikki[a]?)",
    "captions": (r"(?:captions?|subtitles?|subs|closed\s+captions|cc|on[- ]screen\s+captions|subt[ií]tulos?|sous[- ]titres?|untertitel[n]?|sottotitoli|legendas?|ondertitels?|ondertiteling|"
                 r"napis(?:y|[oó]w)|tekstity(?:s|kset|ksi[aä])|tekstej[aä])"),
    "narration": (r"(?:narration|narrator|voice[- ]?overs?|voice|talking|speech|spoken\s+words?|narraci[oó]n|narrador(?:a)?|voz(?:\s+en\s+off)?|locuci[oó]n|voix(?:\s+off)?|sprecher(?:stimme)?|"
                  r"erz[aä]hler|stimme|narrazione|voce(?:\s+fuori\s+campo)?|narra[cç][aã]o|locu[cç][aã]o|vertelstem|gesproken\s+tekst|narracj[aię]|lektora?|g[lł]os[u]?|kertoj(?:a|aa)|selostus(?:ta)?|puhe(?:tta)?)"),
    "sound_effects": r"(?:sound\s+effects?|sfx|sound\s+fx|efectos\s+de\s+sonido|effets\s+sonores|soundeffekte|effetti\s+sonori|efeitos\s+sonoros|geluidseffecten|efekt(?:y|[oó]w)\s+d[zź]wi[eę]kow(?:e|ych)|[aä][aä]nitehoste(?:et|ita))",
    "whiteboard": (r"(?:white\s?boards?(?:[- ](?:style|video|animation|look|explainer))?|hand[- ]drawn(?:\s+(?:video|style|look|animation))?|drawings?|sketch(?:es)?|doodles?|marker\s+drawings?|"
                   r"pizarr(?:a|[oó]n)(?:\s+blanc[ao])?|dibujos(?:\s+a\s+mano)?|bocetos?|tableau\s+blanc|whiteboard[- ]stil|tafel[- ]stil|lavagna|quadro\s+branco|lousa|tablic[aęy]|valkotaulu[a]?)"),
}

_ANY_NOUN = r"(?:" + "|".join(NOUNS.values()) + r")"
_NEG_RE: Dict[str, "re.Pattern[str]"] = {}
_OFF_RE: Dict[str, "re.Pattern[str]"] = {}
_WANT_RE: Dict[str, "re.Pattern[str]"] = {}
for _c, _n in NOUNS.items():
    # "no music or captions", "sin música ni subtítulos", "neither music nor subtitles": the refusal covers every thing in the list
    _NEG_RE[_c] = re.compile(r"(?<![\w])(?P<cue>" + _STRONG + r"|" + _BARE + r")" + _FILL + r"(?:\s*(?<![\w])" + _ANY_NOUN + r"\s*(?:\bor\b|\bnor\b|\band\b|\bni\b|\bo\b|\by\b|\bou\b|\bet\b|\bund\b|\boder\b|\be\b|\bof\b|\bja\b|\btai\b)" + _FILL + r"){0,2}"
                              r"\s*(?P<noun>(?<![\w])" + _n + r")(?![\w])", re.I)
    _OFF_RE[_c] = re.compile(r"(?<![\w])(?P<noun>" + _n + r")(?:" + _OFF_AFTER + r"|[- ]free\b|\s*\?\s*no\b|,\s*no\s+(?:thanks|gracias))", re.I)
    _WANT_RE[_c] = re.compile(r"(?<![\w])(?:(?P<cue>" + _WANT + r")" + _WANT_FILL + r"\s+(?P<noun>" + _n + r")(?![\w])|(?P<noun2>" + _n + r")" + _ON_AFTER + r")", re.I)
_STRONG_RE = re.compile(r"^(?:" + _STRONG + r")$", re.I)
_NOT_A_RE = re.compile(r"(?<![\w])(?:not\s+(?:a|as\s+a|in\s+a|like\s+a)|anything\s+but(?:\s+a)?|instead\s+of(?:\s+a)?|rather\s+than(?:\s+a)?|no\s+(?:como|en|tipo|estilo(?:\s+de)?)|en\s+lugar\s+de(?:\s+una?)?|que\s+no\s+sea(?:\s+(?:una?|de|estilo|tipo))?)\s+"
                       r"(?P<noun>" + NOUNS["whiteboard"] + r")(?![\w])", re.I)
# a whiteboard that is the SUBJECT of the video: "a video about whiteboard markers", "the history of the whiteboard"
_WB_TOPIC_BEFORE = re.compile(r"\b(?:about|history\s+of|invention\s+of|invented|buy(?:ing)?|sell(?:ing)?|clean(?:ing)?|sobre|acerca\s+de|historia\s+de|invent[oó]|comprar|limpiar)\s+(?:(?:the|a|an|my|our|la|el|las|los|una?|mi)\s+)?(?:" + _W + r"+\s+)?$", re.I)
_WB_TOPIC_AFTER = re.compile(r"^\s*(?:markers?|pens?|erasers?|cleaners?|brands?|compan(?:y|ies)|sales|industry|rotuladores|borrador(?:es)?|marcas?)\b", re.I)
# more ways to ask for the whiteboard look than common/looks._WHITEBOARD_RE knows (the other seven languages, where cheap)
_WB_WANT_MORE = re.compile(r"\b(?:style\s+tableau\s+blanc|sur\s+un\s+tableau\s+blanc|whiteboard[- ]stil|im\s+whiteboard[- ]stil|stile\s+lavagna|su\s+una\s+lavagna|estilo\s+(?:de\s+)?(?:quadro\s+branco|lousa)|"
                           r"whiteboard[- ]stijl|op\s+een\s+whiteboard|w\s+stylu\s+tablicy|na\s+tablicy|valkotaulutyyli(?:ll[aä])?|valkotaululla)\b", re.I)


def _evidence(text: str, start: int, end: int) -> str:
    return text[start:end].strip()[:120]


def _field(value: Any, stance: str, evidence: Optional[str], confidence: str = "high", source: str = "words") -> Dict[str, Any]:
    return {"value": value, "stance": stance, "source": source, "evidence": evidence, "confidence": confidence}


def _refusals(text: str, concept: str) -> List[Tuple[int, int, str]]:
    """Every place the words refuse the concept: (start, end, confidence). A bare "no" that is not an instruction (a statement about the topic) is not listed at all."""
    out: List[Tuple[int, int, str]] = []
    for m in _NEG_RE[concept].finditer(text):
        before, after = text[:m.start()], text[m.end():]
        strong = bool(_STRONG_RE.match(" ".join(m.group("cue").split())))
        if strong:
            conf = "low" if _TOPIC_HEAD.search(before) else "high"
        elif _CLAUSE_START.search(before) or _POLITE_AFTER.search(after):
            conf = "low" if _PLACE_AFTER.search(after) and not _POLITE_AFTER.search(after) else "high"
        else:
            continue
        out.append((m.start(), m.end(), conf))
    for m in _OFF_RE[concept].finditer(text):
        if not any(s <= m.start() < e for s, e, _ in out):
            out.append((m.start(), m.end(), "high"))
    return out


def _stance_of(text: str, concept: str) -> Optional[Dict[str, Any]]:
    """want / refuse of one plain concept (music, captions, narration, sound effects), with the quote. A refusal wins over a want in the same request only when it is sure."""
    refs = _refusals(text, concept)
    sure = next((r for r in refs if r[2] == "high"), None)
    if sure:
        return _field(concept, "refuse", _evidence(text, sure[0], sure[1]))
    for m in _WANT_RE[concept].finditer(text):
        if any(s <= m.start() < e or s < m.end() <= e for s, e, _ in refs):
            continue
        if m.group("cue") and _TOPIC_HEAD.search(text[:m.start()]):
            continue
        return _field(concept, "want", _evidence(text, m.start(), m.end()))
    if refs:
        return _field(concept, "refuse", _evidence(text, refs[0][0], refs[0][1]), "low")
    return None


def _whiteboard(text: str) -> Optional[Dict[str, Any]]:
    """The whiteboard look in the words: refused ("no whiteboard please", "not a whiteboard video", "sin pizarra"), wanted ("as a whiteboard video", "estilo pizarra"), or None
    (not mentioned, or the whiteboard is the topic). The want side is the product's own list (common/looks._WHITEBOARD_RE) so nothing that worked stops working."""
    from common import looks

    refs = _refusals(text, "whiteboard") + [(m.start(), m.end(), "high") for m in _NOT_A_RE.finditer(text)]
    sure = next((r for r in refs if r[2] == "high"), None)
    if sure:
        return _field("whiteboard", "refuse", _evidence(text, sure[0], sure[1]))
    for rx in (looks._WHITEBOARD_RE, _WB_WANT_MORE):   # noqa: SLF001 - the one list of ways to ask
        for m in rx.finditer(text):
            if any(s <= m.start() < e for s, e, _ in refs):
                continue
            if _WB_TOPIC_BEFORE.search(text[:m.start()]) or _WB_TOPIC_AFTER.search(text[m.end():]):
                continue
            return _field("whiteboard", "want", _evidence(text, m.start(), m.end()))
    if refs:
        return _field("whiteboard", "refuse", _evidence(text, refs[0][0], refs[0][1]), "low")
    return None


# ------------------------------------------------------------------------------------------------ the background: colour and motion are two fields
_BG_NOUN = r"(?:backgrounds?|backdrops?|fondos?|arri[eè]re[- ]plan|hintergrund|sfondo|fundo|achtergrond|t[lł]o|tausta)"
_BG_RE = re.compile(r"(?<![\w])" + _BG_NOUN + r"(?![\w])", re.I)
_BG_NOT_OURS = re.compile(r"^\s*(?:music|m[uú]sica|musique|musik|musica|noise|ruido|sounds?|sonido|check|story|historia|information|informaci[oó]n|knowledge|actors?|vocals?|singers?)\b", re.I)
_MOTION_WORDS: Dict[str, Tuple[str, ...]] = {
    "still": ("plain", "still", "static", "fixed", "simple", "solid", "clean", "flat", "blank", "liso", "lisa", "fijo", "fija", "estático", "estatico", "estática", "estatica", "quieto", "sencillo", "simple", "sólido", "solido",
              "uni", "fixe", "einfarbig", "ruhig", "statisch", "fisso", "statico", "liso", "fixo", "effen", "jednolite", "tasainen"),
    "moving": ("animated", "moving", "motion", "live", "smoke", "smoky", "gas", "nebula", "flowing", "dynamic", "animado", "animada", "movimiento", "humo", "dinámico", "dinamico"),
    "3d": ("3d", "3-d", "tridimensional", "three-dimensional"),
}
COLOUR_WORDS: Dict[str, Tuple[str, ...]] = {
    "light": ("light", "white", "bright", "pale", "cream", "claro", "clara", "blanco", "blanca", "luminoso", "luminosa", "blanc", "blanche", "clair", "weiß", "weiss", "hell", "bianco", "chiaro", "branco", "wit", "biały", "białe", "valkoinen"),
    "dark": ("dark", "black", "night", "oscuro", "oscura", "negro", "negra", "noir", "sombre", "dunkel", "schwarz", "scuro", "nero", "escuro", "preto", "donker", "zwart", "ciemne", "czarne", "tumma", "musta"),
    "warm": ("warm", "orange", "fire", "fiery", "ember", "embers", "red", "amber", "yellow", "cálido", "calido", "cálida", "calida", "naranja", "fuego", "brasas", "rojo", "ámbar", "ambar", "amarillo"),
    "cool": ("green", "teal", "aurora", "turquoise", "emerald", "cool", "verde", "turquesa", "esmeralda"),
    "brand": ("purple", "violet", "blue", "indigo", "brand", "morado", "morada", "violeta", "azul", "púrpura", "purpura", "lila"),
}
# brief colour -> the older background look key (engine/background_wish.WISH_LOOKS) and the theme that carries it
COLOUR_LOOK = {"light": "light", "warm": "ember", "cool": "aurora", "brand": "brand", "dark": None}
COLOUR_THEME = {"light": "paper", "warm": "sunrise", "cool": "midnight", "brand": "midnight", "dark": "midnight"}
_NO_MOTION = re.compile(r"(?<![\w])(?:no|without|sin|sans|ohne|senza|sem|zonder|bez)\s+(?:(?:a|an|any|the|un|una)\s+)?(?:moving|animated|3[\s-]?d|motion|animad[oa]|en\s+movimiento|en\s+3[\s-]?d)\s*$", re.I)
_NO_BG_MOTION_AFTER = re.compile(r"^\s+(?:animations?|motion|movement|movimiento|animaci[oó]n|animad[oa]|en\s+movimiento|(?:en\s+)?3[\s-]?d|that\s+moves|que\s+se\s+mueva)\b", re.I)
_NO_BEFORE = re.compile(r"(?<![\w])(?:no|without|sin)\s+(?:(?:a|an|any|un|una|ning[uú]n)\s+)?$", re.I)
_BG_AFTER_STILL = re.compile(r"^\s+(?:sin\s+(?:movimiento|animaci[oó]n)|that\s+(?:does\s+not|doesn['’]?t)\s+move|with\s+no\s+(?:motion|movement|animation)|without\s+(?:motion|movement|animation)|que\s+no\s+se\s+mueva)\b", re.I)
_BG_AFTER_MOVE = re.compile(r"^\s+(?:that\s+moves|animations?|in\s+motion|en\s+movimiento|con\s+movimiento|que\s+se\s+mueve|de\s+humo|de\s+gas)\b", re.I)
_LOOSE_STILL = re.compile(r"(?<![\w])(?:no|without|sin)\s+(?:motion|animations?|movement|animaci[oó]n|movimiento)(?![\w])", re.I)
_TOKEN = re.compile(r"[\w'’-]+", re.UNICODE)


def _class_of(word: str, table: Dict[str, Tuple[str, ...]]) -> Optional[str]:
    w = word.lower().strip("'’-")
    return next((k for k, words in table.items() if w in words), None)


def _background(text: str) -> Dict[str, Dict[str, Any]]:
    """`background_motion` (still | moving | 3d) and `background_colour` (light | dark | warm | cool | brand), each only when the words say it AT the word background:
    up to three words before it ("plain white background", "white plain background", "a purple 3D background") and up to four after it ("fondo blanco liso",
    "background in white"). A colour says nothing about motion and motion says nothing about colour."""
    out: Dict[str, Dict[str, Any]] = {}
    for m in _BG_RE.finditer(text):
        after = text[m.end():]
        if _BG_NOT_OURS.search(after):   # "background music", "background noise": not the picture's background
            continue
        before = text[:m.start()]
        pre = [t.group(0) for t in _TOKEN.finditer(before)][-3:]
        cut = re.split(r"[.,;:!?()\n]", before)[-1]
        pre = [w for w in pre if w in cut]   # never across a sentence end
        post_text = re.split(r"[.,;:!?()\n]", after)[0]
        post = [t.group(0) for t in _TOKEN.finditer(post_text)][:4]
        start = m.start() - len(" ".join(pre)) - (1 if pre else 0)
        motion, colour, ev_end = None, None, m.end()
        if _NO_MOTION.search(before) or (_NO_BEFORE.search(before) and _NO_BG_MOTION_AFTER.search(after)) or _BG_AFTER_STILL.search(after):
            motion = "still"
            nm = _NO_MOTION.search(before) or _NO_BEFORE.search(before)
            start = min(start, nm.start()) if nm else start
            ev_end = m.end() + (len(post_text) if _BG_AFTER_STILL.search(after) or _NO_BG_MOTION_AFTER.search(after) else 0)
        elif _BG_AFTER_MOVE.search(after):
            motion = "moving"
            ev_end = m.end() + _BG_AFTER_MOVE.search(after).end()
        used_post = 0
        for w in pre:
            motion = motion or _class_of(w, _MOTION_WORDS)
            colour = colour or _class_of(w, COLOUR_WORDS)
        for i, w in enumerate(post):
            mo, co = (None if motion else _class_of(w, _MOTION_WORDS)), (None if colour else _class_of(w, COLOUR_WORDS))
            if mo or co:
                motion, colour, used_post = motion or mo, colour or co, i + 1
        if used_post:
            ends = [t.end() for t in _TOKEN.finditer(post_text)][:used_post]
            ev_end = max(ev_end, m.end() + ends[-1])
        if any(_class_of(w, _MOTION_WORDS) == "3d" for w in pre + post[:used_post]) and motion != "still":
            motion = "3d"
        loose = None if motion else _LOOSE_STILL.search(text)   # "on a white background, no motion": said about the picture, beside the background
        if loose:
            motion = "still"
        ev = _evidence(text, max(0, start), ev_end)
        if motion and "background_motion" not in out:
            out["background_motion"] = _field(motion, "want", ev)
        if colour and "background_colour" not in out:
            out["background_colour"] = _field(colour, "want", ev)
    return out


# ------------------------------------------------------------------------------------------------ the smaller fields (recorded; enforced by later slices)
_PLATFORM_RE = re.compile(r"(?<![\w])(?:for|on|to\s+post\s+on|para|en|pour|sur|f[uü]r|auf|per|su|voor|op|na|dla)\s+(?:(?:my|our|a|an|the|mi|mis|nuestro|un|una|el|la|los|las|mon|ma|mein|il|o)\s+)?"
                          r"(?P<p>tik\s?tok|instagram\s+reels?|reels?|youtube\s+shorts?|shorts|instagram(?:\s+feed)?|linkedin|facebook|youtube|twitter)(?![\w])", re.I)
_PLATFORM_ID = (("tiktok", r"tik\s?tok"), ("reels", r"(?:instagram\s+)?reels?"), ("shorts", r"(?:youtube\s+)?shorts?"), ("instagram_feed", r"instagram(?:\s+feed)?"), ("linkedin", r"linkedin"), ("facebook", r"facebook"),
                ("youtube", r"youtube"), ("x", r"twitter"))
_ASPECT_RE = re.compile(r"(?<![\w])(?P<a>vertical|portrait|9\s?[:x]\s?16|horizontal|landscape|widescreen|16\s?[:x]\s?9|square|cuadrad[oa]|1\s?[:x]\s?1|4\s?[:x]\s?5)(?:\s+(?:video|v[ií]deo|format|formato))?(?![\w])", re.I)
_ASPECT_ID = (("9:16", r"vertical|portrait|9\s?[:x]\s?16"), ("16:9", r"horizontal|landscape|widescreen|16\s?[:x]\s?9"), ("1:1", r"square|cuadrad[oa]|1\s?[:x]\s?1"), ("4:5", r"4\s?[:x]\s?5"))
_SCRIPT_RE = re.compile(r"(?<![\w])(?:word\s+for\s+word|verbatim|use\s+my\s+(?:script|text|words)|read\s+(?:my|this|the)\s+(?:script|text)(?:\s+(?:exactly|as\s+(?:it\s+is|written)))?|exactly\s+as\s+written|do\s+not\s+(?:change|rewrite)\s+(?:my|the)\s+(?:text|script|words)|"
                        r"don['’]?t\s+(?:change|rewrite)\s+(?:my|the)\s+(?:text|script|words)|palabra\s+por\s+palabra|tal\s+cual|usa\s+mi\s+(?:gui[oó]n|texto)|lee\s+mi\s+(?:gui[oó]n|texto)|no\s+cambies\s+(?:mi|el)\s+(?:texto|gui[oó]n))(?![\w])", re.I)
_STRUCTURE_RE = re.compile(r"(?<![\w])(?:(?:a\s+|un\s+|el\s+)?top\s+(?P<n>\d{1,2})|(?P<n2>\d{1,2})\s+(?:tips|reasons|ways|steps|facts|things|mistakes|ideas|consejos|razones|formas|pasos|datos|cosas|errores|ideas)|"
                           r"(?:step[- ]by[- ]step|paso\s+a\s+paso)|(?P<cmp>\bcomparison\b|\bversus\b|\bvs\.?\b|comparaci[oó]n))(?![\w])", re.I)
_NO_VOICE_OWN = re.compile(r"\b(?:my|mi|our|nuestra)\s+(?:own\s+)?(?:voice|voz|narration|narraci[oó]n)\b", re.I)


# ------------------------------------------------------------------------------------------------ slice 8: voice, pace and music mood in words (docs/NARRATION_PACE.md)
# Only what the real catalogue has (engine/voices.py): a gender, and an accent that IS a locale of a generative voice. How a voice sounds ("deep", "warm") is not in the catalogue:
# it is read as `voice_timbre`, always "not possible yet". Precision first, as everywhere in this module: a wish the rules are not sure about is not read.
_NEG_NEAR = re.compile(r"(?:\bno|\bnot|\bwithout|\bsin|\bnada\s+de|\bni)\s+(?:\w+\s+){0,2}$", re.I)
_SPEAK = r"(?:speak|speaking|talk|talking|narrate|narrated|narrating|read|reading|say\s+it|tell\s+it|told|explain(?:ed)?(?:\s+it)?)"
_PACE_RE = re.compile(
    r"(?<![\w])(?:(?P<slow>" + _SPEAK + r"\s+(?:a\s+(?:bit|little)\s+|more\s+|very\s+|nice\s+and\s+)?(?:slow(?:ly|er)?|calmly|unhurriedly)|(?:slow(?:er)?|unhurried|relaxed|calm)\s+(?:narration|voice(?:-?over)?|pace|pacing|speech|delivery|narrator)"
    r"|slow[- ]paced|at\s+an?\s+(?:slow|slower|gentle|relaxed|unhurried)\s+pace|slowly,?\s+please"
    r"|(?:habla(?:r)?|h[aá]blame|narra(?:r|lo)?|lee(?:r|lo)?|cu[eé]nta(?:lo)?|expl[ií]ca(?:lo|me)?|dilo)\s+(?:un\s+poco\s+)?(?:m[aá]s\s+|muy\s+|bien\s+)?(?:despacio|lento|pausad[oa]|tranquilo)"
    r"|(?:narraci[oó]n|voz|ritmo|locuci[oó]n)\s+(?:m[aá]s\s+)?(?:lent[oa]|pausad[oa]|tranquil[oa]|calmad[oa])|(?:a|con)\s+(?:un\s+)?ritmo\s+(?:m[aá]s\s+)?(?:lento|pausado|tranquilo)|despacio,?\s+por\s+favor)"
    r"|(?P<fast>" + _SPEAK + r"\s+(?:a\s+(?:bit|little)\s+|more\s+|very\s+)?(?:fast(?:er)?|quick(?:ly|er)?|briskly|rapidly)|(?:fast(?:er)?|quick(?:er)?|brisk|rapid|snappy)\s+(?:narration|voice(?:-?over)?|pace|pacing|speech|delivery|narrator)"
    r"|fast[- ]paced|at\s+an?\s+(?:fast|faster|quick|brisk|rapid|lively)\s+pace|quickly,?\s+please"
    r"|(?:habla(?:r)?|h[aá]blame|narra(?:r|lo)?|lee(?:r|lo)?|cu[eé]nta(?:lo)?|expl[ií]ca(?:lo|me)?|dilo)\s+(?:un\s+poco\s+)?(?:m[aá]s\s+|muy\s+)?(?:r[aá]pido|deprisa|r[aá]pidamente)"
    r"|(?:narraci[oó]n|voz|ritmo|locuci[oó]n)\s+(?:m[aá]s\s+)?(?:r[aá]pid[oa]|[aá]gil|din[aá]mic[oa]|vivo)|(?:a|con)\s+(?:un\s+)?ritmo\s+(?:m[aá]s\s+)?(?:r[aá]pido|[aá]gil|vivo|din[aá]mico)|r[aá]pido,?\s+por\s+favor))(?![\w])", re.I)
_GENDER_RE = re.compile(r"(?<![\w])(?:(?P<female>(?:an?\s+)?(?:female|woman['’]?s?|feminine|women['’]?s)\s+(?:voice(?:-?over)?|narrator|narration|speaker|presenter)|(?:narrated|voiced|told|read)\s+by\s+a\s+(?:woman|female(?:\s+voice)?)"
                        r"|voz\s+(?:femenina|de\s+mujer)|narradora|locutora|narraci[oó]n\s+femenina|(?:narrad[oa]|contad[oa]|le[ií]d[oa])\s+por\s+una\s+mujer)"
                        r"|(?P<male>(?:an?\s+)?(?:male|man['’]?s?|masculine|men['’]?s)\s+(?:voice(?:-?over)?|narrator|narration|speaker|presenter)|(?:narrated|voiced|told|read)\s+by\s+a\s+(?:man|male(?:\s+voice)?)"
                        r"|voz\s+(?:masculina|de\s+hombre)|narrador\s+(?:hombre|masculino)|locutor\s+(?:hombre|masculino)|narraci[oó]n\s+masculina|(?:narrad[oa]|contad[oa]|le[ií]d[oa])\s+por\s+un\s+hombre))(?![\w])", re.I)
# accent word -> the Polly locale (ONLY locales that have a generative voice: engine/voice_data.py; tests/test_narration_pace.py checks every one against the catalogue)
ACCENTS: Tuple[Tuple[str, str], ...] = (
    ("en-GB", r"british|english(?=\s+accent)|brit[aá]nic[oa]|ingl[eé]s(?:a)?\s+brit[aá]nic[oa]|del\s+reino\s+unido"), ("en-US", r"american|estadounidense|americano|americana|norteamerican[oa]"),
    ("en-AU", r"australian|aussie|australian[oa]"), ("en-IE", r"irish|irland[eé]s(?:a)?"), ("en-NZ", r"new\s+zealand|kiwi|neozeland[eé]s(?:a)?"), ("en-ZA", r"south\s+african|sudafrican[oa]"),
    ("en-IN", r"indian|hind[uú]|indi[oa]"), ("en-SG", r"singaporean|singapurense"), ("es-MX", r"mexican|mexican[oa]|mejican[oa]"),
    ("es-ES", r"castilian|spanish\s+\(spain\)|peninsular|from\s+spain|castellan[oa]|espa[ñn]ol(?:a)?\s+de\s+espa[ñn]a|de\s+espa[ñn]a|espa[ñn]ol(?:a)?|ib[eé]ric[oa]"),
    ("es-US", r"latin\s+american|latino|latina|latinoamerican[oa]|neutral\s+spanish|espa[ñn]ol\s+neutro|neutr[oa]"), ("fr-CA", r"canadian|qu[eé]b[eé]cois|canadiense|quebequense"),
    ("fr-BE", r"belgian|belga"), ("de-AT", r"austrian|austr[ií]ac[oa]"), ("de-CH", r"swiss|suiz[oa]"), ("pt-BR", r"brazilian|brasile[ñn][oa]"),
)
_ACC_ALT = "|".join(f"(?P<a{i}>{rx})" for i, (_, rx) in enumerate(ACCENTS))
_ACCENT_RE = re.compile(r"(?<![\w])(?:(?:an?\s+|with\s+an?\s+|in\s+an?\s+)?(?:" + _ACC_ALT + r")\s+(?:accent|voice(?:-?over)?|narrator|narration|speaker|woman|man|female\s+voice|male\s+voice)"
                        r"|accent\s*:\s*(?:" + _ACC_ALT.replace("(?P<a", "(?P<b") + r")|(?:con\s+)?acento\s+(?:" + _ACC_ALT.replace("(?P<a", "(?P<c") + r")"
                        r"|(?:una?\s+)?(?:voz|narrador(?:a)?|locutor(?:a)?)\s+(?:de\s+(?:mujer|hombre)\s+)?(?:" + _ACC_ALT.replace("(?P<a", "(?P<d") + r"))(?![\w])", re.I)
# how a voice sounds: not in the catalogue (recorded, "not possible yet")
_TIMBRE_RE = re.compile(r"(?<![\w])(?:(?P<w>deep|warm|soft|smooth|gentle|husky|raspy|gravelly|young|youthful|old|older|elderly)\s+(?:voice|narrator|voice-?over)"
                        r"|(?:voz|narrador(?:a)?)\s+(?P<e>grave|profunda|c[aá]lida|suave|dulce|ronca|joven|mayor))(?![\w])", re.I)
_TIMBRE_OF = {"deep": "deep", "grave": "deep", "profunda": "deep", "warm": "warm", "cálida": "warm", "calida": "warm", "soft": "soft", "smooth": "soft", "gentle": "soft", "suave": "soft",
              "dulce": "soft", "husky": "raspy", "raspy": "raspy", "gravelly": "raspy", "ronca": "raspy", "young": "young", "youthful": "young", "joven": "young", "old": "old", "older": "old",
              "elderly": "old", "mayor": "old"}
# music mood words -> the library's six moods (common/sound_choice.MOOD_TAGS: every library tag is one of them; the words below are those tags and their everyday synonyms)
MOOD_WORDS: Dict[str, Tuple[str, ...]] = {
    "calm": ("calm", "calming", "peaceful", "soothing", "gentle", "soft", "quiet", "serene", "relaxing", "ambient", "mellow", "low-key", "tranquil", "still",
             "tranquila", "tranquilo", "relajante", "suave", "calmada", "calmado", "serena", "sereno", "pacífica", "pacifica", "apacible", "ambiental"),
    "warm": ("warm", "chill", "chilled", "relaxed", "romantic", "emotional", "nostalgic", "heartfelt", "tender", "acoustic",
             "cálida", "calida", "cálido", "calido", "romántica", "romantica", "emotiva", "emotivo", "nostálgica", "nostalgica", "tierna", "acústica", "acustica"),
    "upbeat": ("upbeat", "happy", "cheerful", "fun", "funny", "playful", "joyful", "joyous", "bouncy", "jaunty", "light-hearted", "lighthearted", "groovy",
               "alegre", "divertida", "divertido", "animada", "animado", "feliz", "optimista", "juguetona", "festiva"),
    "inspiring": ("inspiring", "inspirational", "uplifting", "motivational", "motivating", "hopeful", "triumphant",
                  "inspiradora", "inspirador", "motivadora", "motivador", "esperanzadora", "edificante"),
    "dramatic": ("epic", "dramatic", "cinematic", "intense", "tense", "suspenseful", "mysterious", "dark", "serious", "ominous",
                 "épica", "epica", "épico", "epico", "dramática", "dramatica", "cinematográfica", "cinematografica", "intensa", "misteriosa", "oscura", "solemne", "de suspense", "de suspenso"),
    "modern": ("modern", "energetic", "high-energy", "driving", "bold", "urban", "electronic", "futuristic", "punchy",
               "moderna", "moderno", "enérgica", "energica", "electrónica", "electronica", "urbana", "futurista", "potente", "con energía", "con energia"),
}
_MOOD_OF = {w: m for m, ws in MOOD_WORDS.items() for w in ws}
_MOOD_ALT = "|".join(sorted((re.escape(w) for w in _MOOD_OF), key=len, reverse=True))
_MUSIC_N = NOUNS["music"]
_MOOD_RE = re.compile(r"(?<![\w])(?:(?P<m1>" + _MOOD_ALT + r")(?:,?\s+(?:and\s+|y\s+)?(?:" + _MOOD_ALT + r"))?\s+(?:background\s+|backing\s+|piano\s+|instrumental\s+)?" + _MUSIC_N
                      + r"|" + _MUSIC_N + r"(?:\s+de\s+fondo)?\s+(?:(?:that\s+is|that['’]s|which\s+is|should\s+be|que\s+sea|muy|bien|algo|m[aá]s|bastante|really|very|quite|a\s+bit|kind\s+of)\s+)?(?P<m2>" + _MOOD_ALT + r")"
                      + r"|(?:for\s+the\s+music|as\s+music|music\s*:|de\s+m[uú]sica|como\s+m[uú]sica|m[uú]sica\s*:)\s*,?\s*(?:something|algo)\s+(?P<m3>" + _MOOD_ALT + r")"
                      + r"|(?:something|algo)\s+(?P<m4>" + _MOOD_ALT + r")\s+(?:for\s+the\s+music|as\s+(?:the\s+)?music|de\s+m[uú]sica|como\s+m[uú]sica|para\s+la\s+m[uú]sica))(?![\w])", re.I)
_ENERGY_RE = re.compile(r"(?<![\w])(?:(?P<hi>high[- ]energy|lots\s+of\s+energy|mucha\s+energ[ií]a|muy\s+en[eé]rgic[oa])|(?P<lo>low[- ]energy|low[- ]key|poca\s+energ[ií]a))(?:\s+(?:music|m[uú]sica|soundtrack|track))(?![\w])", re.I)


def _accent_of(m: "re.Match[str]") -> Optional[str]:
    for k, v in m.groupdict().items():
        if v and k[:1] in "abcd" and k[1:].isdigit():
            return ACCENTS[int(k[1:])][0]
    return None


# the voice, the accent or the music as the SUBJECT of the video: "The female voice in opera", "La historia de la música épica", "Why calm music helps you study"
_SOUND_TOPIC_BEFORE = re.compile(r"(?:^|[\s(])(?:the|la|el|los|las|why|how|about|sobre|de\s+la|del|history\s+of(?:\s+the)?|historia\s+de(?:\s+la|l)?|origins?\s+of(?:\s+the)?|or[ií]gen(?:es)?\s+de(?:\s+la|l)?|por\s+qu[eé])\s*$", re.I)


def _sure_here(text: str, m: "re.Match[str]") -> str:
    before = text[:m.start()]
    return "low" if _NEG_NEAR.search(before) or _SOUND_TOPIC_BEFORE.search(before) or re.search(r"(?:\bwithout|\bsin)\s*$", before, re.I) and _TOPIC_HEAD.search(before[:-8]) else "high"


def _sound_words(text: str) -> Dict[str, Dict[str, Any]]:
    """Slice 8: the voice (gender, accent), the pace, the music mood and the voice timbre the words ask for. Each with its quote; a wish under a negation ("not a female voice")
    or about the topic is LOW (recorded, never enforced)."""
    out: Dict[str, Dict[str, Any]] = {}
    voice: Dict[str, str] = {}
    ev: Optional[Tuple[str, str]] = None
    m = _GENDER_RE.search(text)
    if m:
        voice["gender"] = "female" if m.group("female") else "male"
        ev = (_evidence(text, m.start(), m.end()), _sure_here(text, m))
    a = _ACCENT_RE.search(text)
    if a and _accent_of(a):
        voice["locale"] = _accent_of(a)   # type: ignore[assignment]
        word = a.group(0).lower()
        who = re.search(r"(?<![\w])(?:an?|una?)\s+(?P<g>woman|man|mujer|hombre)\s+(?:(?:with|con)\s*)?$", text[:a.start()], re.I)   # "a woman with a British accent"
        if who and "gender" not in voice:
            voice["gender"] = "female" if who.group("g").lower() in ("woman", "mujer") else "male"
            a_start = who.start()
        else:
            a_start = a.start()
        if "gender" not in voice and re.search(r"\b(?:woman|female|mujer)\b", word):
            voice["gender"] = "female"
        elif "gender" not in voice and re.search(r"\b(?:man|male|hombre)\b", word):
            voice["gender"] = "male"
        if ev is None or len(_evidence(text, a_start, a.end())) > len(ev[0]):
            ev = (_evidence(text, a_start, a.end()), _sure_here(text, a))
    if voice and ev:
        out["voice"] = _field(voice, "want", ev[0], ev[1])
    m = _PACE_RE.search(text)
    if m:
        out["pace"] = _field("slower" if m.group("slow") else "faster", "want", _evidence(text, m.start(), m.end()), _sure_here(text, m))
    m = _TIMBRE_RE.search(text)
    if m:
        w = (m.group("w") or m.group("e") or "").lower()
        if _TIMBRE_OF.get(w):
            out["voice_timbre"] = _field(_TIMBRE_OF[w], "want", _evidence(text, m.start(), m.end()), _sure_here(text, m))
    m = _MOOD_RE.search(text)
    if m:
        w = next(g for g in (m.group("m1"), m.group("m2"), m.group("m3"), m.group("m4")) if g).lower()
        out["music_mood"] = _field(_MOOD_OF.get(w) or _MOOD_OF.get(w.replace("-", " "), "calm"), "want", _evidence(text, m.start(), m.end()), _sure_here(text, m))
    else:
        e = _ENERGY_RE.search(text)
        if e:   # energy alone: the library's mood of that energy (the tag "energetic" is a Modern track, "calm" a Calm one)
            out["music_mood"] = _field("modern" if e.group("hi") else "calm", "want", _evidence(text, e.start(), e.end()), _sure_here(text, e))
    return out


def _first_id(table: Tuple[Tuple[str, str], ...], word: str) -> Optional[str]:
    return next((i for i, rx in table if re.fullmatch(rx, word.strip(), re.I)), None)


def _read(text: str) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for concept in ("music", "captions", "sound_effects"):
        f = _stance_of(text, concept)
        if f:
            out[concept] = f
    nar = _stance_of(text, "narration")
    if nar and nar["stance"] == "refuse" and not _NO_VOICE_OWN.search(text):
        out["narration"] = {**nar, "value": "none", "stance": "want"}   # "no narration" is the WISH for a video without a narrator (a typed option of a later slice)
    wb = _whiteboard(text)
    from common import looks
    real = looks._REAL_RE.search(text)   # noqa: SLF001
    cartoon = looks._CARTOON_RE.search(text)   # noqa: SLF001
    if real and wb and wb["stance"] == "refuse" and sure(wb) and real.group(0).lower() in wb["evidence"].lower() and len(wb["evidence"]) > len(real.group(0)):
        out["look"] = wb   # "sin dibujos a mano" refuses the hand-drawn look; the shorter "sin dibujos" inside it is not a second wish
    elif real:
        out["look"] = _field("real", "want", _evidence(text, real.start(), real.end()))
    elif wb and wb["stance"] == "want":
        out["look"] = wb
    elif cartoon:
        out["look"] = _field("cartoon", "want", _evidence(text, cartoon.start(), cartoon.end()))
    elif wb:
        out["look"] = wb   # a refusal is a value: {value: whiteboard, stance: refuse}
    if wb and wb["stance"] == "refuse":
        out["board_scenes"] = {**wb, "value": "board_scenes"}
    out.update(_background(text))
    m = _PLATFORM_RE.search(text)
    if m and _first_id(_PLATFORM_ID, " ".join(m.group("p").split())):
        out["platform"] = _field(_first_id(_PLATFORM_ID, " ".join(m.group("p").split())), "want", _evidence(text, m.start(), m.end()))
    m = _ASPECT_RE.search(text)
    if m and _first_id(_ASPECT_ID, m.group("a")):
        out["aspect"] = _field(_first_id(_ASPECT_ID, m.group("a")), "want", _evidence(text, m.start(), m.end()))
    out.update(_sound_words(text))   # slice 8: voice (gender, accent), pace, music mood, voice timbre
    m = _SCRIPT_RE.search(text)
    if not m:
        from common import script_mode   # slice 7: the declarations of script mode in the app's languages ("sin cambiar nada", "read this exactly", "mot pour mot" ...), negation-aware
        m = script_mode.declared(text)
    if m:
        out["script_mode"] = _field("creator_text", "want", _evidence(text, m.start(), m.end()))
    m = _STRUCTURE_RE.search(text)
    if m:
        n = m.group("n") or m.group("n2")
        out["structure"] = _field(f"list of {int(n)}" if n else ("comparison" if m.group("cmp") else "steps"), "want", _evidence(text, m.start(), m.end()))
    return out


_alias: Dict[str, str] = {}
_cache: Dict[str, Dict[str, Dict[str, Any]]] = {}


def bind(full_text: Any, own_text: Any) -> None:
    """The plan step's longer text (the request plus an attached document) is read as the creator's OWN words: a document that mentions a whiteboard asks for nothing.
    One video per process at a time (a Lambda); the last few are kept."""
    full, own = norm(full_text), norm(own_text)
    with _lock:
        if len(_alias) > 8:
            _alias.clear()
        if full and full != own:
            _alias[full] = own


def own_words(prompt: Any) -> str:
    """The text the older readers must look at: the creator's own words when the plan step bound a longer text to them (`bind`), else the text itself (normalised)."""
    text = norm(prompt)
    return _alias.get(text, text)


# ------------------------------------------------------------------------------------------------ slice 3: the model's reading of the same words (common/brief_reading.py)
_model: Dict[str, Dict[str, Any]] = {}   # the request's words -> {"fields": the cleaned reading, "planner": {language, variant, skills, visual, subject, whiteboard_fit, cartoon}}


def set_reading(prompt: Any, fields: Optional[Dict[str, Dict[str, Any]]], planner: Optional[Dict[str, Any]] = None) -> None:
    """The request reading call's answer for these words, already cleaned (`brief_reading.fields_of`): from now on `read_words` and every view answer with it (knob
    `creative_brief_model_on`); the keyword rules stay the answer for words no reading was made of (the call failed: fail open). None forgets it."""
    text = norm(prompt)
    with _lock:
        if fields is None:
            _model.pop(text, None)
            return
        if len(_model) > 16:
            _model.clear()
        _model[text] = {"fields": copy.deepcopy(fields), "planner": copy.deepcopy(planner or {})}


def _model_of(prompt: Any) -> Optional[Dict[str, Any]]:
    if not model_enabled():
        return None
    text = norm(prompt)
    return _model.get(_alias.get(text, text))


def reader_of(prompt: Any) -> str:
    """'model' when the request reading call's answer is what `read_words` returns for these words, else 'keywords'."""
    return "model" if _model_of(prompt) is not None else "keywords"


def planner(prompt: Any) -> Dict[str, Any]:
    """Slice 4: what the reading call decided for the plan step's small decisions (language, craft guides, visual topic, subject, whiteboard fit, cartoon scenes), for the
    creator's OWN words only: {} when no reading is bound, the knob is off, or the text is the request plus an attached document (the small calls then run as before)."""
    text = norm(prompt)
    if text in _alias:
        return {}
    got = _model_of(text)
    return copy.deepcopy(got["planner"]) if got else {}


def model_extras(prompt: Any) -> Dict[str, Any]:
    """The request reading's element and numbering readings for these words (common/brief_reading.extras_of): {"elements": {...}, "numbering": {...}}; {} when no reading
    is bound or the knob `creative_brief_model_on` is off (engine/brief_problems then reads the words by its keyword rules alone, as before)."""
    got = _model_of(prompt)
    x = ((got or {}).get("planner") or {}).get("extras")
    return copy.deepcopy(x) if isinstance(x, dict) else {}


TAIL_SHARE = 0.4


def small_text(prompt: Any, limit: int) -> str:
    """Slice 4: the request as a SMALL step may see it, in at most `limit` characters. Knob off: the first `limit` characters, exactly as before. Knob on: a request that fits is
    whole; a longer one is its subject (from the reading, when there is one), its start and its END ("...make it a funny top 5"), so the end of a long request counts and the
    step costs no more than before. The writer keeps receiving the whole text. tests/test_no_request_cuts.py forbids a bare `prompt[:N]` in a model input."""
    s = str(prompt or "")
    if len(s) <= limit or not model_enabled():
        return s[:limit]
    subject = str((planner(s) or (_model_of(s) or {}).get("planner") or {}).get("subject") or "").strip()
    lead = f"[Subject: {subject[:200]}] " if subject and limit >= 400 else ""
    mark = " [...] "
    room = max(0, limit - len(lead) - len(mark))
    tail = int(room * TAIL_SHARE)
    return (lead + s[:room - tail].rstrip() + mark + s[len(s) - tail:].lstrip())[:limit]


def read_words(prompt: Any) -> Dict[str, Dict[str, Any]]:
    """What the words of the request say, field by field ({} for none). Each field: {value, stance, source: "words", evidence, confidence}. Cached: the same words are read once.
    Slice 3: the model's reading of these words when one is bound (`set_reading`) and the knob `creative_brief_model_on` is on; else the keyword rules of this module."""
    text = norm(prompt)
    text = _alias.get(text, text)
    bound = _model_of(text)
    if bound is not None:
        return copy.deepcopy(bound["fields"])
    got = _cache.get(text)
    if got is None:
        got = _read(text)
        with _lock:
            if len(_cache) > 64:
                _cache.clear()
            _cache[text] = got
    return copy.deepcopy(got)


# ================================================================================================ the views the older readers answer with (knob on)
def sure(field: Optional[Dict[str, Any]]) -> bool:
    return bool(field) and field.get("confidence") == "high"


def whiteboard_stance(prompt: Any) -> Optional[str]:
    """'want' | 'refuse' | None: what the words say about the whiteboard look, only when the reading is sure."""
    words = read_words(prompt)
    if sure(words.get("board_scenes")):
        return "refuse"
    look = words.get("look")
    if sure(look) and look["value"] == "whiteboard":
        return look["stance"]
    return None


def refuses(prompt: Any, field: str) -> bool:
    f = read_words(prompt).get(field)
    return sure(f) and f["stance"] == "refuse"


def background_wish(prompt: Any) -> Optional[Dict[str, Any]]:
    """The background wish in the shape the engine already reads (engine/background_wish.request_wish), from the two separate fields:
    motion still -> {"kind": "none"}; moving -> "animated"; 3d -> "loop"; a colour ALONE -> {"kind": "colour"} (the theme follows it; the motion is chosen as if nothing was asked).
    `look` is the older palette key when the colour has one; `colour` the brief's own value. None when the words say nothing about the background."""
    words = read_words(prompt)
    motion, colour = words.get("background_motion"), words.get("background_colour")
    if not sure(motion) and not sure(colour):
        return None
    kind = {"still": "none", "moving": "animated", "3d": "loop"}[motion["value"]] if sure(motion) else "colour"
    out: Dict[str, Any] = {"kind": kind}
    if sure(colour):
        out["colour"] = colour["value"]
        if COLOUR_LOOK.get(colour["value"]):
            out["look"] = COLOUR_LOOK[colour["value"]]
    return out


def background_theme(wish: Optional[Dict[str, Any]]) -> Optional[str]:
    """The theme a background colour needs (light -> paper, warm -> sunrise, dark and the others -> midnight); None when the wish names no colour."""
    return COLOUR_THEME.get((wish or {}).get("colour"))


# ================================================================================================ the contract: cleaning a raw reading
def clean(raw: Any, prompt: Any) -> Dict[str, Any]:
    """A raw reading (a model's, in slice 3; a test's) as the contract allows it: known fields and values only, evidence that IS in the request (else the field is dropped),
    a wish that fits no field kept in `unmapped` with its quote. -> {"fields": {...}, "unmapped": [{"wish", "evidence"}]}."""
    text = norm(prompt).casefold()
    fields: Dict[str, Dict[str, Any]] = {}
    unmapped: List[Dict[str, str]] = []
    src = raw if isinstance(raw, dict) else {}
    for name, f in src.items():
        if name == "unmapped":
            continue
        if not isinstance(f, dict):
            continue
        ev = norm(f.get("evidence"))[:120] if isinstance(f.get("evidence"), str) else None
        source = f.get("source") if f.get("source") in SOURCES else "words"
        if source == "words" and (not ev or ev.casefold() not in text):
            continue   # the reader cannot invent a wish
        if name not in FIELDS:
            if ev:
                unmapped.append({"wish": str(name)[:40], "evidence": ev})
            continue
        allowed, value = FIELDS[name], f.get("value")
        if allowed is not None and value not in allowed:
            continue
        if allowed is None and not isinstance(value, (str, int, float, dict)):
            continue
        fields[name] = {"value": value, "stance": f.get("stance") if f.get("stance") in STANCES else "want", "source": source, "evidence": ev, "confidence": "high" if f.get("confidence") == "high" else "low"}
    for u in (src.get("unmapped") if isinstance(src.get("unmapped"), list) else []):
        ev = norm(u.get("evidence")) if isinstance(u, dict) and isinstance(u.get("evidence"), str) else ""
        if ev and ev.casefold() in text:
            unmapped.append({"wish": norm(u.get("wish"))[:80], "evidence": ev[:120]})
    return {"fields": fields, "unmapped": unmapped[:8]}


# ================================================================================================ resolve: precedence, availability, owner rules
def _form_fields(options: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """What the form says. Only a value that differs from the form's default is a choice (the apps send the defaults too, so a default cannot be told from an untouched control)."""
    from common import look_choice

    out: Dict[str, Dict[str, Any]] = {}
    if options.get("music") == "off":
        out["music"] = _field("music", "refuse", None, source="form")
    from common import sound_choice
    picked = sound_choice.chosen(options)   # R476 / R477 (docs/VOICE_MUSIC_PICKER.md): a voice, a mood or a track chosen in the pickers is a form choice (never set while Music is Off)
    if picked.get("music_track") or picked.get("music_mood"):
        out["music"] = {**_field("music", "want", None, source="form"), **{k[6:]: picked[k] for k in ("music_mood", "music_track") if k in picked}}
    if picked.get("voice") == sound_choice.NONE:   # slice 8: "No narration", the last item of the Voice list
        out["narration"] = _field("none", "want", None, source="form")
    elif picked.get("voice"):
        out["voice"] = _field(picked["voice"], "want", None, source="form")
    if picked.get("music_mood") and not picked.get("music_track"):   # slice 8: the mood chosen in the Mood row is a form choice of the mood field too (it beats a mood in the words)
        out["music_mood"] = _field(picked["music_mood"], "want", None, source="form")
    if picked.get("pace"):   # slice 8: Pace slower / faster (normal is the default: not a choice)
        out["pace"] = _field(picked["pace"], "want", None, source="form")
    if options.get("captions") is False:
        out["captions"] = _field("captions", "refuse", None, source="form")
    chosen = (look_choice.from_legacy(options) or {}).get("look") or (options.get("style") if options.get("style") in ("cartoon", "real", "whiteboard") else None)
    if chosen == "cartoon" and options.get("anim_words") is True:   # R538 (common/animation_sets.parse, knob animation_sets_on): the WORDS asked for animated characters, the launcher made it the cartoon look
        out["look"] = _field(chosen, "want", None, source="words")
    elif chosen in FIELDS["look"] and not (options.get("fv_look") == chosen and not options.get("look")):   # R493: a look the first-video policy set (common/first_video.decide) is the product's choice, not the creator's
        out["look"] = _field(chosen, "want", None, source="form")
    if options.get("platform") in FIELDS["platform"]:
        out["platform"] = _field(options["platform"], "want", None, source="form")
    if options.get("aspect") in FIELDS["aspect"] and options.get("aspect") != "16:9":
        out["aspect"] = _field(options["aspect"], "want", None, source="form")
    if isinstance(options.get("language"), str) and options["language"] not in ("", "auto"):
        out["language"] = _field(options["language"], "want", None, source="form")
    from common import stage_background
    if stage_background.form_value(options):   # R485: the Background the creator chose in the form (no words name it)
        out["backdrop"] = _field(stage_background.form_value(options), "want", None, source="form")
    if options.get("theme") in ("midnight", "paper", "sunrise"):
        out["background_colour"] = _field({"paper": "light", "sunrise": "warm", "midnight": "dark"}[options["theme"]], "want", None, source="form")
    web = next((d for d in (options.get("documents") or []) if isinstance(d, dict) and d.get("kind") == "web"), None) if isinstance(options.get("documents"), list) else None
    if web is not None:   # R475: a linked web page is the source of this video (the launcher resolved it; `site` is the page's cleaned site name, for the delivery record)
        out["source"] = {**_field("web_page", "want", None, source="form"), "site": str(web.get("site") or "")[:80]}
    sm = options.get("script_mode")
    if isinstance(sm, dict) and sm.get("mode") == "creator_text" and sm.get("source") in ("form", "document"):   # slice 7: As written (the answer to the question) or a document marked Script
        out["script_mode"] = _field("creator_text", "want", None, source="form")
    if isinstance(options.get("brand"), dict):   # docs/BRAND_KIT.md: the launcher settled that this video uses the creator's saved brand (a brand exists and "Use my brand" was not switched off)
        out["brand"] = _field("brand", "want", None, source="form")
    return out


def _availability(name: str, f: Dict[str, Any], flags: Dict[str, bool], options: Dict[str, Any]) -> Tuple[str, Optional[str]]:
    """(status, reason) of a field that won the precedence: what this stage and the owner rules allow. Words only: a form choice was already validated by the launcher."""
    if f["confidence"] != "high":
        return "ignored", "not_sure"
    if name in ("narration", "pace"):   # slice 8 (docs/NARRATION_PACE.md): each behind its own knob, form or words alike (an app shows the control only while it is on)
        from common import sound_choice
        if name == "narration" and f["value"] == "none":
            return ("applied", None) if sound_choice.knob(sound_choice.NARRATION_KNOB) else ("not_available", "no_narration_soon")
        if name == "pace":
            return ("applied", None) if sound_choice.knob(sound_choice.PACE_KNOB) else ("not_available", "pace_soon")
    if f["source"] == "form":
        return "applied", None
    v, stance = f["value"], f["stance"]
    if name == "look":
        if v == "cartoon" and stance == "want" and options.get("anim_words") is True:   # R538: animated characters asked in words (the only words that make an animation, owner decision of 4 Dec 2026)
            return "applied", None
        if v == "cartoon" and stance == "want":
            return "not_available", "cartoon_select_in_form"   # R323: cartoon is selected in the form, never asked for in words
        if v == "whiteboard" and stance == "want" and not flags.get("whiteboard"):
            return "not_available", "whiteboard_soon"
        return "applied", None
    if name == "narration":
        return "not_available", "no_narration_soon"
    if name == "voice":   # slice 8: a gender and an accent of the catalogue are cast by the plan step (engine/voices.resolve); what could not be met is said on the video
        return ("applied", None) if isinstance(v, dict) and (v.get("gender") in ("female", "male") or v.get("locale")) else ("not_available", "voice_choice_soon")
    if name == "voice_timbre":
        return "not_available", "voice_timbre_unknown"
    if name == "script_mode":
        sm = options.get("script_mode")
        if isinstance(sm, dict):   # slice 7 (knob `script_mode_on`): the launcher decided with common/script_mode.decide (the review and the quote decided the same way)
            return ("applied", None) if sm.get("mode") == "creator_text" else ("not_available", str(sm.get("reason") or "script_mode_soon"))
        return ("applied", None) if options.get("documents") else ("not_available", "script_mode_soon")
    if name in ("platform", "aspect"):
        return "not_available", "platform_in_form"   # the shape of the video is shown and priced before Create: words change it only once the creator can see that (slice 3 and 5)
    if name == "sound_effects":
        return "not_available", "sound_effects_fixed"
    if name == "structure":
        return "not_checked", "structure_noted"
    return "applied", None


def resolve(prompt: Any, options: Optional[Dict[str, Any]] = None, *, flags: Optional[Dict[str, bool]] = None, reading: Optional[Dict[str, Any]] = None,
            template: Optional[Dict[str, Any]] = None, inferred: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The resolved brief of one request: {"v": 1, "fields": {name: field + status + reason (+ conflict)}, "unmapped": [...]}. Only non-default fields are listed.
    `reading`: a raw reading of the words in the contract's shape (slice 3's model answer); absent, the keyword reading of this module. `template` / `inferred`: fields of
    those sources, same shape. The precedence is applied HERE and nowhere else: form > words > template > inferred > default. A sure wish that lost to the form is kept on the
    winning field as `conflict` (the R396 case: a quiet line)."""
    from common import looks

    o = dict(options or {})
    flags = looks.flags() if flags is None else flags
    words = clean(reading, prompt) if reading is not None else {"fields": read_words(prompt), "unmapped": []}
    layers = [_form_fields(o), words["fields"], clean({k: {**v, "source": "template"} for k, v in (template or {}).items() if isinstance(v, dict)}, prompt)["fields"],
              clean({k: {**v, "source": "inferred"} for k, v in (inferred or {}).items() if isinstance(v, dict)}, prompt)["fields"]]
    fields: Dict[str, Dict[str, Any]] = {}
    for name in FIELDS:
        cands = [layer[name] for layer in layers if name in layer]
        cands = [c for c in cands if c.get("confidence") == "high"] or cands[:1]   # an unsure reading never beats a sure one of a lower source
        if not cands:
            continue
        win = min(cands, key=lambda c: PRECEDENCE[c["source"]])
        status, reason = _availability(name, win, flags, o)
        f = {**win, "status": status, "reason": reason}
        lost = next((c for c in cands if c is not win and c.get("confidence") == "high" and (c["value"], c["stance"]) != (win["value"], win["stance"])), None)
        if lost is not None:
            f["conflict"] = {"value": lost["value"], "stance": lost["stance"], "source": lost["source"], "evidence": lost.get("evidence")}
            if win["source"] == "form":
                f["reason"] = "form_choice_wins"
        fields[name] = f
    _sound_pass(fields)
    from common import pictures_choice
    if pictures_choice.enabled():   # R521: the picture choice is read by its own deterministic reader FIRST (the model reading has no picture field), with the form's tiles, ingredients and media
        pf = pictures_choice.brief_field(o, prompt)
        if pf:
            fields["pictures"] = {**pf, "status": "applied", "reason": "form_choice_wins" if pf.get("conflict") and pf["source"] == "form" else None}
    out = {"v": 1, "fields": fields, "unmapped": words["unmapped"]}
    if model_enabled():   # slice 3: which reader answered (the model's reading, or the keyword rules when the call failed or was never made)
        out["reader"] = "model" if reading is not None else reader_of(prompt)
        if reading is None and out["reader"] == "model":
            out["unmapped"] = copy.deepcopy((_model_of(prompt) or {}).get("planner", {}).get("unmapped") or [])
    return out


def _sound_pass(fields: Dict[str, Dict[str, Any]]) -> None:
    """Slice 8: what one sound field means for another, after the precedence: with NO narration applied there is no voice to cast and no speech to pace (a voice or pace wish
    is recorded, `ignored`, reason `no_narration`); with the music off (form or words) a mood is `ignored` (`music_off`)."""
    nar = fields.get("narration")
    if nar and nar.get("status") == "applied" and nar.get("value") == "none":
        for name in ("voice", "pace", "voice_timbre"):
            f = fields.get(name)
            if f and f.get("status") in ("applied", "not_available"):
                f["status"], f["reason"] = "ignored", "no_narration"
        cap = fields.get("captions")
        if cap and cap.get("stance") == "refuse" and cap.get("status") == "applied":   # owner rule: with no narration the captions carry the content, so they stay on, and the creator is told
            cap["status"], cap["reason"] = "not_available", "captions_needed_no_narration"
    mus, mood = fields.get("music"), fields.get("music_mood")
    if mood and mood.get("status") == "applied" and mus and mus.get("stance") == "refuse" and mus.get("status") == "applied":
        mood["status"], mood["reason"] = "ignored", "music_off"


def for_event(event: Dict[str, Any], own_prompt: Any, full_prompt: Any = None) -> Dict[str, Any]:
    """The brief of a Create request as the plan step sees it (the event carries the form's typed options). `full_prompt`: the request plus an attached document, bound to
    the creator's own words (`bind`)."""
    if full_prompt is not None:
        bind(full_prompt, own_prompt)
    return resolve(own_prompt, event)


def apply(event: Dict[str, Any], brief: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The event with the brief turned into the typed switches the form already sends (the engine paths behind them are the tested ones): a sure refusal of music is
    `music: "off"`, of captions `captions: False`. Nothing else is touched; a field that is not `applied` changes nothing. A new dict (the caller's event is not changed)."""
    out = dict(event)
    fields = (brief or {}).get("fields") or {}
    m, c = fields.get("music"), fields.get("captions")
    if m and m["status"] == "applied" and m["stance"] == "refuse":
        out["music"] = "off"
    if c and c["status"] == "applied" and c["stance"] == "refuse":
        out["captions"] = False
    # ---- slice 8 (docs/NARRATION_PACE.md): the words take the path of the typed fields the form sends (`voice: "none"`, `pace`, `music_mood`); a form choice is already there
    from common import sound_choice
    words: List[str] = []
    nar, pace, mood, voice = fields.get("narration"), fields.get("pace"), fields.get("music_mood"), fields.get("voice")
    if nar and nar["status"] == "applied" and nar["value"] == "none" and nar["source"] == "words":
        out["voice"] = sound_choice.NONE
        words.append("narration")
    if pace and pace["status"] == "applied" and pace["source"] == "words" and pace["value"] in ("slower", "faster"):
        out["pace"] = pace["value"]
        words.append("pace")
    if mood and mood["status"] == "applied" and mood["source"] == "words" and out.get("music") != "off" and not out.get("music_track"):
        out["music_mood"] = mood["value"]
        words.append("music_mood")
    if voice and voice["status"] == "applied" and voice["source"] == "words" and isinstance(voice["value"], dict) and not sound_choice.chosen(out).get("voice"):
        out["voice_wish"] = {k: voice["value"][k] for k in ("gender", "locale") if voice["value"].get(k)}
        words.append("voice")
    if words:
        out["sound_words"] = words   # which of the typed sound fields came from the words (the delivery record says "your words", never "your setting")
    return out


# ================================================================================================ the delivery record lines of the brief
def _asked(f: Dict[str, Any]) -> str:
    v = f["value"]
    if isinstance(v, dict) and set(v) <= {"gender", "locale"}:   # slice 8: "female, en-GB" (the voice asked in words)
        return ", ".join(str(v[k]) for k in ("gender", "locale") if v.get(k))
    if isinstance(v, dict):
        v = ", ".join(f"{k} {x}" for k, x in sorted(v.items()))
    return ("no " if f["stance"] == "refuse" else "") + str(v).replace("_", " ")


def _brand_delivered(plan: Dict[str, Any]) -> Tuple[Optional[str], bool]:
    """(what the video got from the brand, whether its colour had to be adjusted for contrast on the plan's theme). Pure (engine/brand_spec.py and the theme table)."""
    b = plan.get("brand") if isinstance(plan.get("brand"), dict) else None
    if not b:
        return None, False
    try:
        from engine import brand_spec
        from engine.theme import theme_for, sketch_style_of_plan
        th = theme_for(plan.get("theme", "midnight"), sketch_style_of_plan(plan))
        got = brand_spec.theme_colours(brand_spec.parse_colour(b.get("colour")), bg_top=th.bg_top, bg_bottom=th.bg_bottom, card=th.card, text=th.text, accent=th.accent, accent2=th.accent2, caption_bg=th.caption_bg)
        adjusted = any(n["what"] in ("accent", "title") for n in got["notes"])
    except Exception:   # noqa: BLE001 - the record is information: never a failed plan
        adjusted = False
    return ("colour, font and closing card" if b.get("closing_card") else "colour and font"), adjusted


def delivery_entries(brief: Optional[Dict[str, Any]], plan: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """One delivery-record line per non-default field of the brief (asked, delivered, status, reason; source and evidence), checked against the finished plan where the plan
    can say (music, captions, theme, background, look). Exactly one line per field; then one per unmapped wish (`not_available`, "not possible yet")."""
    plan = plan or {}
    out: List[Dict[str, Any]] = []
    from common import pictures_choice
    pic_line = pictures_choice.delivery_entry(plan.get("pictures")) if isinstance(plan.get("pictures"), dict) else None   # R521: present only when the knob wrote the plan's picture rule
    for name, f in ((brief or {}).get("fields") or {}).items():
        if name == "pictures":   # R521: ONE line, from the plan's own record (what was asked, what the plan shows)
            if pic_line:
                out.append(pic_line)
                pic_line = None
            continue
        status, reason, delivered = f["status"], f.get("reason"), None
        if f["source"] == "form" and (name == "voice" or (name == "music" and (f.get("mood") or f.get("track")))):   # R476 / R477: a picker choice: what the plan step did with it (common/sound_choice.py)
            from common import sound_choice
            got = sound_choice.delivery({"voice": f["value"]} if name == "voice" else {"music_mood": f.get("mood"), "music_track": f.get("track")}, plan)
            if got:
                e = dict(got[0])
                if f.get("conflict") and e["status"] == "applied":   # the words asked for something else: the form's choice was used, and the line says so
                    e["reason"] = "form_choice_wins"
                    if (f["conflict"].get("evidence")):
                        e["evidence"] = f["conflict"]["evidence"]
                out.append(e)
                continue
        if status == "applied":
            if name == "music":
                delivered = "none" if not plan.get("music") else "music"
                status = "applied" if (f["stance"] == "refuse") == (not plan.get("music")) or f["stance"] == "want" else "adapted"
            elif name == "captions":
                delivered = "off" if plan.get("captions") is False else "on"
                status = "applied" if (f["stance"] == "refuse") == (plan.get("captions") is False) else "adapted"
                if status == "adapted" and plan.get("captions_forced"):   # slice 8: a video with no narration keeps its captions (they carry the words): said, never silent
                    reason = "captions_forced_no_narration"
            elif name == "narration":   # slice 8: no speech was made; the captions carry the words
                delivered = "none" if plan.get("narration") == "none" else "narrator"
                if delivered != "none":
                    status, reason = "adapted", "narration_kept"
            elif name == "pace":   # slice 8: the speech was time-stretched (engine/audio.change_tempo); every length and caption follows the measured audio
                got = (plan.get("pace_choice") or {}).get("pace") if isinstance(plan.get("pace_choice"), dict) else None
                delivered = got or "normal"
                if got != f["value"]:
                    status, reason = "adapted", "pace_not_applied"
            elif name == "music_mood":   # slice 8: the words' mood narrowed the library (common/sound_choice.narrow); what the video got
                rec = plan.get("music_choice") if isinstance(plan.get("music_choice"), dict) else {}
                from common import sound_choice
                delivered = sound_choice.track_title(rec["track"]) if rec.get("track") else ("none" if not plan.get("music") else None)
                if rec.get("status") != "applied":
                    status, reason = "adapted", rec.get("reason") or "music_mood_unavailable"
            elif name == "voice" and f["source"] == "words":   # slice 8: the gender and accent asked in words, cast by the plan step (common/sound_choice.settle_voice_wish)
                rec = plan.get("voice_choice") if isinstance(plan.get("voice_choice"), dict) else {}
                delivered = rec.get("voice")
                if rec.get("status") != "applied":
                    status, reason = "adapted", rec.get("reason") or "voice_closest"
            elif name == "background_colour":
                theme = plan.get("theme") or "midnight"
                delivered = {"paper": "light", "sunrise": "warm", "midnight": "dark"}.get(theme, theme)
                if COLOUR_THEME.get(f["value"]) != theme:
                    status, reason = "adapted", "background_not_shown" if plan.get("media_items") else reason
            elif name == "background_motion":
                bg = plan.get("background") if isinstance(plan.get("background"), dict) else None
                delivered = "still" if not bg else ("3d" if bg.get("loop") else "moving")
                if (f["value"] == "still") != (not bg):
                    status, reason = "adapted", "background_not_shown"
            elif name == "look":
                applied = ((plan.get("look") or {}).get("applied") if isinstance(plan.get("look"), dict) else None)
                delivered = applied
                if applied and f["stance"] == "want" and applied not in (f["value"], "mix"):
                    status, reason = "adapted", "look_not_available"
                if applied and f["stance"] == "refuse" and applied == f["value"]:
                    status = "adapted"
            elif name == "backdrop":   # R485: the plan's own record (engine/stage_backdrop.stamp)
                sbg = plan.get("stage_background") if isinstance(plan.get("stage_background"), dict) else {}
                delivered = {"stage": "behind the characters", "text": "behind the text scenes"}.get(sbg.get("shown"), "automatic")
                if sbg.get("kind") == "auto" or sbg.get("shown") not in ("stage", "text"):
                    status, reason = "adapted", sbg.get("reason") or "backdrop_not_shown"
            elif name == "board_scenes":
                delivered = "none"
            elif name == "script_mode" and isinstance(plan.get("script_mode"), dict):   # slice 7: the plan step narrated the creator's text word for word (checked by code, engine/v3/stages.fix_narration)
                sm = plan["script_mode"]
                delivered = "as written"
                reason = "script_as_written"
                if not sm.get("verified", True):
                    status, reason = "adapted", "script_not_verified"
            elif name == "source":   # R475: the page was read and handed to the writer as fenced data
                delivered = ("web page, " + f["site"]) if f.get("site") else "web page"
            elif name == "brand":   # docs/BRAND_KIT.md: the brand colour is used as given, or moved a little in lightness so titles and accents can be read on this video's theme
                delivered, adjusted = _brand_delivered(plan)
                if adjusted:
                    status, reason = "adapted", "brand_contrast"
            else:
                delivered = str(f["value"]).replace("_", " ") if not isinstance(f["value"], dict) else None
        e = {"field": name, "status": status, "asked": _asked(f), "source": f["source"]}
        for k, v in (("delivered", delivered), ("evidence", f.get("evidence")), ("reason", reason)):
            if v:
                e[k] = v
        out.append(e)
    if pic_line:   # R521: Auto (no brief field) still says what the video got
        out.append(pic_line)
    for u in (brief or {}).get("unmapped") or []:
        out.append({"field": "unmapped", "status": "not_available", "asked": u.get("wish") or "", "source": "words", "evidence": u.get("evidence"), "reason": "not_possible_yet"})
    return out
