"""The ONE rule that decides the language a video is narrated in (R394). Deterministic, no model call, no prompt rule.

Order, first that applies wins:
  1. `setting`   the typed choice (`language` in the request: one of the nine, not 'auto')
  2. `prompt`    a language the person's own words explicitly ask for ("in English", "en inglés", "auf Deutsch", "po angielsku", "englanniksi" ...), nine languages, in those languages
  3. `material`  the language of the deck / recording
  4. `locale`    the app's language
  5. English

The script, the subtitles (they are the narration text), the voice (a voice of THAT language) and the row's `language` are all derived from this one decision (`plan["language"]`).
`guard(plan)` is the last check before any speech: if the finished script is clearly written in another language than `plan["language"]`, the plan's language (and with it the
voices, via `voices.settle`) follows the script, and the reason is recorded in `plan["language_guard"]`. English text is never spoken by a Spanish voice.
Slides are never translated: they stay in their own language on screen; only the narration and the subtitles follow the decision.
"""
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional

from . import language as lang_mod, voices

CODES = ("en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi")

# How each language is called, in every one of the nine languages (lowercase, accents removed). A prefix needs a preposition before it ("in English"); the Finnish
# translative ("englanniksi") stands alone.
_NAMES: Dict[str, str] = {
    "en": "english ingles anglais englisch inglese engels angielski angielsku angielskim englanti englanniksi",
    "es": "spanish espanol castellano espagnol spanisch spagnolo espanhol spaans hiszpanski hiszpansku espanja espanjaksi",
    "fr": "french frances francais franzosisch francese frans francuski francusku ranska ranskaksi",
    "de": "german aleman allemand deutsch tedesco alemao duits niemiecki niemiecku saksa saksaksi",
    "it": "italian italiano italien italienisch italiaans wloski wlosku italia italiaksi",
    "pt": "portuguese portugues portugais portugiesisch portoghese portugees portugalski portugalsku portugali portugaliksi",
    "nl": "dutch neerlandes holandes neerlandais hollandais niederlandisch hollandisch olandese nederlands niderlandzki holenderski holendersku hollanti hollanniksi",
    "pl": "polish polaco polonais polnisch polacco polones pools polski polsku puola puolaksi",
    "fi": "finnish finlandes fines finnois finnisch finlandese fins finski finsku suomi suomeksi",
    # knob `narration_cjk_on`: an ask counts only where the language is enabled (`asked_language` checks `voices.enabled()`), so these two change nothing while it is off
    "ko": "korean coreano coreen koreanisch koreaans koreanski koreaksi",
    "ja": "japanese japones japonais japanisch giapponese japans japonski japaniksi",
}
_NAME_TO_CODE: Dict[str, str] = {n: code for code, names in _NAMES.items() for n in names.split()}
_PREPS = {"in", "en", "em", "auf", "po", "into", "to", "al", "ao", "au", "naar", "na", "op"}
_TRANSLATIVE = {n for n in _NAME_TO_CODE if n.endswith("ksi") or n == "suomeksi"}
# Words that say the sentence is about how the video is told, so "in <language>" is a request and not a description of a thing ("a video about Spanish cuisine").
_CUES = re.compile(r"\b(?:narrat|narrac|narrar|narraz|narracj|voice|voic|voz|voix|speak|spoken|speech|script|read\b|reads|lectur|locuci|locutor|audio|subtit|caption|dub|doblaj|"
                   r"translat|traduc|tradui|traduz|racont|raconte|sprech|sprich|vorles|erzahl|vertel|spreek|stem\b|lektor|czyta|mow|opowiad|selost|aani|puhu|puhe|lue\b|kerro|"
                   r"commentary|comentario|commentaire|kommentar|commento|commentaar|komentarz|kommentti|tell|cuenta|cuent|dime|di\b|say|habla|parle|erkl|spiega|explica|explique|"
                   r"explain|write|escrib|ecri|schreib|scriv|schrijf|pisz|kirjoita)", re.I)
_WRITTEN = {"written", "escrito", "escrita", "escritos", "escritas", "ecrit", "ecrite", "geschrieben", "scritto", "scritta", "geschreven", "napisane", "napisany", "kirjoitettu",
            "slides", "diapositivas", "presentation", "presentacion", "document", "documento", "deck", "file", "archivo", "texts", "textos"}
_CLAUSE = re.compile(r"[,;:.!?\n¿¡()]+|\b(?:but|although|though|however|while|aunque|pero|mais|obwohl|aber|ma|mas|maar|ale|mutta)\b", re.I)
_TOKEN = re.compile(r"[^\W\d_]+", re.UNICODE)


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", str(text or "").lower()) if not unicodedata.combining(c))


# the ask written in the language's own script: "한국어로" (in Korean), "日本語で" (in Japanese), and each one's name for the other
_NATIVE_ASK = re.compile(r"(한국어|일본어)\s*로|(韓国語|日本語)\s*で")
_NATIVE_CODE = {"한국어": "ko", "일본어": "ja", "韓国語": "ko", "日本語": "ja"}


def asked_language(prompt: str) -> Optional[str]:
    """The language code the person's words explicitly ask the video to be told in, or None. Several asks: the last one wins. A language named only as the language the
    material is written in ("although it's written in Spanish") is not an ask."""
    found: Optional[str] = None
    for m in _NATIVE_ASK.finditer(str(prompt or "")):   # Korean / Japanese in their own script (knob `narration_cjk_on`): kept below only when enabled
        found = _NATIVE_CODE[m.group(1) or m.group(2)]
    text = _plain(prompt)
    short = len(_TOKEN.findall(text)) <= 5   # "in English please": nothing else to be confused with
    for clause in _CLAUSE.split(text):
        words = _TOKEN.findall(clause)
        for i, w in enumerate(words):
            code = _NAME_TO_CODE.get(w)
            if code is None:
                continue
            if w in _TRANSLATIVE:
                ok = True
            else:
                ok = i > 0 and words[i - 1] in _PREPS or (i > 1 and words[i - 1] in ("el", "la", "het", "den", "the", "le") and words[i - 2] in _PREPS)
            if not ok:
                continue
            if any(x in _WRITTEN for x in words[max(0, i - 4):i]):   # "written in Spanish", "slides in Spanish": the material, not the narration
                continue
            if not (short or _CUES.search(clause)):
                continue
            found = code
    return found if found in voices.enabled() else None


def decide(setting: Any = None, prompt: str = "", material: Optional[Callable[[], Optional[str]]] = None, locale: Optional[str] = None) -> Dict[str, Any]:
    """{"language", "source": setting|prompt|material|locale|default, "asked": code the prompt asked for (even if a setting won), "material": code or None}. `material` is called
    only when neither the setting nor the prompt decided (it may cost a model call)."""
    enabled = voices.enabled()
    asked = asked_language(prompt)
    setting = str(setting or "").lower()[:2]
    if setting in enabled:
        return {"language": setting, "source": "setting", "asked": asked, "material": None}
    if asked:
        return {"language": asked, "source": "prompt", "asked": asked, "material": None}
    mat = material() if material else None
    if mat in enabled:
        return {"language": mat, "source": "material", "asked": None, "material": mat}
    loc = str(locale or "").lower()[:2]
    if loc in enabled:
        return {"language": loc, "source": "locale", "asked": None, "material": mat}
    return {"language": "en", "source": "default", "asked": None, "material": mat}


def requested(setting: Any, prompt: str) -> Optional[str]:
    """The language the request already fixes (a typed choice, else an explicit ask in the prompt), or None when the material or the locale must decide."""
    d = decide(setting, prompt)
    return d["language"] if d["source"] in ("setting", "prompt") else None


# ----------------------------------------------------------------------------- the guard before any speech
def script_text(plan: Dict[str, Any]) -> str:
    return " ".join(str(b.get("narration") or "") for b in plan.get("beats") or [] if not b.get("silent"))


def script_language(plan: Dict[str, Any]) -> Optional[str]:
    """The language the finished script is clearly written in (common-word evidence, free), or None when it is not clear."""
    code = lang_mod.heuristic(script_text(plan))
    return code if code in voices.enabled() else None


def guard(plan: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """Run on a finished plan BEFORE any speech is made. When the script is clearly in another language than `plan["language"]`, the plan's language becomes the script's (so the voices,
    chosen by `voices.settle`, the subtitles and the row's `language` agree with what is spoken) and `plan["language_guard"]` records why. -> the record, or None when nothing changed.
    A plan with per-line languages (polyglot) is left alone: each line has its own language."""
    if plan.get("polyglot"):
        return None
    have = voices.plan_language(plan)
    seen = script_language(plan)
    if not seen or seen == have:
        return None
    rec = {"from": have, "to": seen, "reason": "script_language"}
    plan["language"] = seen
    plan["language_guard"] = rec
    return rec


# ----------------------------------------------------------------------------- what the app may say about it
_NAMES_IN = {
    "en": {"en": "English", "es": "Spanish", "fr": "French", "de": "German", "it": "Italian", "pt": "Portuguese", "nl": "Dutch", "pl": "Polish", "fi": "Finnish"},
    "es": {"en": "inglés", "es": "español", "fr": "francés", "de": "alemán", "it": "italiano", "pt": "portugués", "nl": "neerlandés", "pl": "polaco", "fi": "finés"},
}
_NOTE = {"en": "Narration in {narr}, your slides stay in {mat}", "es": "Narración en {narr}, tus diapositivas siguen en {mat}"}


def note(narration: str, material: Optional[str], locale: str = "en") -> Optional[str]:
    """One quiet line for the app when the narration differs from the material ('Narration in English, your slides stay in Spanish'); None when they agree or the material is unknown."""
    if not material or material == narration:
        return None
    loc = "es" if str(locale or "").lower().startswith("es") else "en"
    names = _NAMES_IN[loc]
    return _NOTE[loc].format(narr=names.get(narration, narration), mat=names.get(material, material))


def quote_view(setting: Any, prompt: str, material: Optional[str], locale: str = "en") -> Dict[str, Any]:
    """The quote's `narration` block: {language, source, material, differs, note?}. Free, deterministic, no credit change."""
    d = decide(setting, prompt, lambda: material, locale)
    n = note(d["language"], material, locale)
    return {"language": d["language"], "source": d["source"], "material": material, "differs": bool(n), **({"note": n} if n else {})}


def material_language(text: str) -> Optional[str]:
    """The language of a deck's own words by the free heuristic (the planner confirms with the small model only when it needs to), or None when unsure."""
    code = lang_mod.heuristic(text) or lang_mod.weak_language(text)
    return code if code in voices.enabled() else None
