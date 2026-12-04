"""Polly generative voices, per language, and how a voice is chosen for a speaker.

The catalogue is EVERY generative voice Polly offers (engine/voice_data.py, rebuilt from `describe-voices --engine generative` by scripts/polly_voice_catalog.py:
55 voices, 10 languages on 2026-11-27). The director never sees the list: it states what it WANTS for each speaker in a few fields
({"accent": "British", "gender": "male", "pace": "slow"}, or {"name": "Brian"} when the brief names a voice) and `resolve` (plain code, no model call) casts the
closest voice there is, says what it substituted when the wish cannot be met exactly, and falls back to the default of the viewer's region. So the catalogue can
grow without the prompt growing (docs/SELECTION_ARCHITECTURE.md). They are the voices of the `polly` TTS provider; other providers ignore the cast.
"""
import json
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from . import voice_data
from . import voice_data_extra

# What the catalogue knows about a voice, and nothing more: language, accent, gender, measured pace. Polly publishes no description of a voice's character
# ("warm", "calm"), nobody has listened to all of them, so there are no such labels here and the resolver does not pretend to match on them.
# 4 Dec 2026 (owner order: Korean and Japanese, more Spain voices, every voice at Polly's best engine): the generative catalogue plus the EXTRA voices of other engines
# (engine/voice_data_extra.py): the long-form-only "Studio" voices (en-US Gregory, Patrick; es-ES Alba, Raul; Ruth and Danielle also exist in long-form but always speak
# generative here) and the Japanese neural voices (Polly has no generative or long-form Japanese). An extra voice can be named only behind its knob (`available`), and a Studio
# voice is never chosen by the automatic casting (`names`): with any knob setting, a video that picks no voice is cast exactly as before.
INFO: Dict[str, Dict[str, Any]] = {v["id"]: v for v in list(voice_data.VOICES) + [x for x in voice_data_extra.VOICES if x["id"] not in {y["id"] for y in voice_data.VOICES}]}
_GENERATIVE = frozenset(v["id"] for v in voice_data.VOICES)
# The order voices are offered in when nothing else decides (after gender, accent and family: see `resolve`): the order the English and Spanish catalogue always
# had (Ruth first for US English), then Polly's own order for the languages added on 2026-11-27.
_FIRST = ("Ruth Danielle Joanna Salli Tiffany Matthew Stephen Kenneth Nate Amy Brian Olivia Russell Curtis Kajal Kiara Arjun Niamh Aria Ayanda Jasmine "
          "Lucia Sergio Mia Andres Lupe Pedro Carlos Lea Remi Celine Ambre Florian Gabrielle Liam Isabelle Vicki Daniel Tina Lennart Hannah Sabrina "
          "Bianca Lorenzo Beatrice Camila Leo Carolina Laura Lisa Ola Ewa Suvi Seoyeon Hyunduk").split()
# the extra voices come after every generative voice, in this order (a tie between equals is never decided in their favour over a voice that was there before)
_FIRST += "Gregory Patrick Alba Raul Kazuha Takumi Tomoko".split()
_ORDER = [n for n in _FIRST if n in INFO] + [n for n in INFO if n not in _FIRST]
# name -> (language, accent, gender)
CATALOG: Dict[str, tuple] = {n: (INFO[n]["language"], INFO[n]["accent"], INFO[n]["gender"]) for n in _ORDER}
# every language Polly has a generative voice for, and Japanese (neural only); which of them a video may be made in is `enabled()`
LANGUAGES = {"en": "English", "es": "Spanish", "fr": "French", "de": "German", "it": "Italian", "pt": "Portuguese", "nl": "Dutch", "pl": "Polish", "fi": "Finnish", "ko": "Korean",
             "ja": "Japanese"}
NATIVE = {"en": "English", "es": "Español", "fr": "Français", "de": "Deutsch", "it": "Italiano", "pt": "Português (Brasil)", "nl": "Nederlands", "pl": "Polski", "fi": "Suomi", "ko": "한국어",
          "ja": "日本語"}
# The languages the whole engine is ready for (voice, fonts, word timing, numbers: docs/LANGUAGES.md). Korean and Japanese (`CJK`) are added by their knob only (`enabled`).
READY = ("en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi")
DEFAULT_ENABLED = "en,es"

# ----------------------------------------------------------------------------- the two knobs of 4 Dec 2026 (common/plans.py, OFF by default; off = exactly as before)
# `narration_cjk_on`: Korean and Japanese narration (fonts, character budgets, timing pieces: docs/LANGUAGES.md). `voice_longform_on`: the Studio voices (long-form only: Gregory,
# Alba, Raul, Patrick) may be PICKED or NAMED by the creator (opt-in only, lead decision of 4 Dec 2026), priced per started minute (quote_api.longform_voice); the default
# casting and every other voice's engine do not change.
# Each is read, in order: the value set for this request (`set_cjk` / `set_longform`: the launcher, the quote and the capabilities set it from the plans config), the server
# switch (NARRATION_CJK=1 / VOICE_LONGFORM=1, for scripts), the run's `ai` knobs (the plan and beat steps).
CJK = ("ko", "ja")
CJK_KNOB = "narration_cjk_on"
LONGFORM_KNOB = "voice_longform_on"
_cjk: Optional[bool] = None
_longform: Optional[bool] = None


def set_cjk(on: Optional[bool]) -> None:
    global _cjk
    _cjk = on


def set_longform(on: Optional[bool]) -> None:
    global _longform
    _longform = on


def _knob(forced: Optional[bool], env: str, name: str) -> bool:
    if forced is not None:
        return bool(forced)
    if os.environ.get(env, "") == "1":
        return True
    try:
        from common import ai_knobs
        return ai_knobs.on(name)
    except Exception:   # noqa: BLE001 - a script without `common` on the path: off
        return False


def cjk_on() -> bool:
    return _knob(_cjk, "NARRATION_CJK", CJK_KNOB)


def longform_on() -> bool:
    return _knob(_longform, "VOICE_LONGFORM", LONGFORM_KNOB)


def enabled() -> List[str]:
    """The languages a video may be made in on this stage: server setting VIDEO_LANGUAGES (comma list, default en,es), limited to READY; Korean and Japanese while the knob
    `narration_cjk_on` is on (one switch: they need no line in VIDEO_LANGUAGES)."""
    asked = [x.strip().lower() for x in os.environ.get("VIDEO_LANGUAGES", DEFAULT_ENABLED).split(",")]
    out = [x for x in READY if x in asked]
    out = out or ["en", "es"]
    return out + list(CJK) if cjk_on() else out


# ----------------------------------------------------------------------------- engines: every voice at the best engine Polly has for it
ENGINE_RANK = ("long-form", "generative", "neural", "standard")   # best first (Polly: long-form > generative > neural > standard)


def is_studio(voice: str) -> bool:
    """A long-form-only voice (Gregory, Patrick, Alba, Raul): "Studio quality" in the picker, priced per started minute. OPT-IN ONLY (lead decision of 4 Dec 2026): it speaks
    only when the creator picks it in the voice picker or names it in the request; the automatic casting never chooses it (`names` leaves it out)."""
    v = INFO.get(voice)
    return bool(v) and voice not in _GENERATIVE and "long-form" in v["engines"]


def available(voice: str) -> bool:
    """Whether a voice may be NAMED now (a picker choice, a name in the request, `canonical`): every generative voice always (as before); a Studio voice (`is_studio`) while
    `voice_longform_on` is on; a Japanese voice while `narration_cjk_on` is on. A voice already stored in a plan is never refused by this (`safe_voice`, `beat_voice` keep it)."""
    if voice in _GENERATIVE:
        return True
    v = INFO.get(voice)
    if not v:
        return False
    if v["language"] in CJK:
        return cjk_on()
    return is_studio(voice) and longform_on()


def engine_of(voice: str) -> str:
    """The Polly engine a synthesis of `voice` uses: generative wherever the voice has it (every voice of the nine languages and Korean, Ruth and Danielle included: exactly as
    before, whatever the knobs say); else the best engine it has (Gregory, Patrick, Alba, Raul: long-form, the only engine Polly has them in; Japanese: neural). An unknown voice:
    generative. The knobs decide only which voices may be named (`available`), never the engine of a voice."""
    eng = (INFO.get(voice) or {}).get("engines") or ["generative"]
    if "generative" in eng:
        return "generative"
    return next((e for e in ENGINE_RANK if e in eng), "generative")


def engines_for(plan: Dict, base: str = "generative") -> Dict[str, str]:
    """{voice: engine} for every voice of the plan's cast whose engine is not `base` (the plan-wide engine, `plan.tts.engine`); {} when every voice speaks with `base`, which is
    the case for every video while both knobs are off (the plan then records nothing new)."""
    out: Dict[str, str] = {}
    cast = list((plan.get("voices") or {}).values()) + [(plan.get("tts") or {}).get("voice") or ""]
    for v in cast:
        if v and v in INFO and v not in out:
            e = engine_of(v)
            if e != base:
                out[v] = e
    return out


def uses_longform(plan: Dict) -> bool:
    """True when a voice of the plan is synthesised with the long-form engine (recorded by the plan step in `plan.tts.engines`, or the plan-wide engine)."""
    tts_cfg = plan.get("tts") or {}
    return tts_cfg.get("engine") == "long-form" or any(e == "long-form" for e in (tts_cfg.get("engines") or {}).values())


def codes() -> List[str]:
    """Every language code that has voices, for an enumeration sent to a model (a schema's enum): Japanese only while `narration_cjk_on` is on, so with the knob off every
    request is byte for byte what it was (Korean was always listed)."""
    return [c for c in LANGUAGES if c != "ja" or cjk_on()]


def language_names(codes: Optional[List[str]] = None, native: bool = False) -> List[str]:
    return [(NATIVE if native else LANGUAGES)[c] for c in (codes or enabled())]


# Where the viewer is decides the default accent; the brief can always ask for another ("with a British voice").
# There is no Canadian English generative voice, so Canada (and anywhere unlisted) gets American.
# South Africa has one voice, Ayanda, of the steady family (see STEADY): kept, there is no other South African voice. India was Kajal (steady) until 2026-11-27.
_EN_BY_REGION = {"GB": "Amy", "IE": "Niamh", "AU": "Olivia", "NZ": "Aria", "ZA": "Ayanda", "IN": "Kiara", "SG": "Jasmine"}
_LATAM = set("MX AR CO CL PE VE EC GT CU BO DO HN PY SV NI CR PA UY PR".split())
# The other languages: a LIVELY voice of the viewer's accent wherever Polly has one (every voice measured on 2026-11-27: docs/POLLY_LIVELY_DEFAULTS_2026-11-27.md).
# French (France) was Léa (steady) and is Ambre. An accent whose voices are all steady keeps its own voice, never another accent's lively one: Canadian French
# (Gabrielle; Liam measures the same) and Polish (Ola; Ewa measures the same). Two owner decisions of 2026-11-28 set that rule aside: ALL Dutch videos use the
# lively Flemish Lisa (nl-BE; Laura, nl-NL, steady, is the second voice: Polly has no Dutch man) and Belgian French uses Ambre (fr-FR, lively) instead of
# Isabelle (steady, still in the catalogue for a brief that names her).
_BY_REGION = {"fr": {"CA": "Gabrielle"}, "de": {"AT": "Hannah", "CH": "Sabrina"}}
_DEFAULT = {"fr": "Ambre", "de": "Vicki", "it": "Beatrice", "pt": "Camila", "nl": "Lisa", "pl": "Ola", "fi": "Suvi", "ko": "Seoyeon", "ja": "Kazuha"}
# Polly's "generative" engine is two families of voices, and they do not speak alike (measured 2026-11-27, docs/VOICE_QUALITY_IT_ES_2026-11-27.md).
# These 18 give the same audio every time for the same text, read each sentence alone, ignore what the text is about, and move their pitch about as little as
# the neural engine does (Bianca: 2.8 semitones of spread on a children's passage, Lucia 3.3, Mia 3.2). The other 37 (Vicki, Ruth, Amy, Beatrice, Lorenzo,
# Lupe, Carlos ...) give a new take each time, lift their voice for a question or a lively text, and move twice as much (Beatrice 6.6, Lupe 5.2, Vicki 5.6).
# They are also exactly the voices missing from eu-west-2 and ca-central-1 (voice_data.PARTIAL_REGIONS). A default is never one of these when its accent
# has another voice (Italian Beatrice, French Ambre, Indian English Kiara, Spanish Lupe), and `resolve` prefers the other family inside an accent. They stay in
# the catalogue: a brief that names one gets it. Spain has only Lucia and Sergio, both of this family: Sergio, who moves a little more, is its default.
STEADY = frozenset("Andres Ayanda Bianca Celine Daniel Ewa Gabrielle Isabelle Kajal Laura Lea Liam Lucia Mia Ola Pedro Remi Sergio".split())


def default_voice(language: str, region: Optional[str] = None) -> str:
    """The voice for a viewer in `region` (ISO 3166 alpha-2, any case) when the brief doesn't ask for one."""
    r = (region or "").strip().upper()
    if language == "es":   # owner: Spain Spanish (Sergio; the woman is Lucia) for a viewer in Europe, Latin American (Lupe; the man is Carlos) anywhere else or unknown. Never a hard rule: the subject decides first
        return "Sergio" if r in _EUROPE else "Lupe"
    if language in _DEFAULT:
        return _BY_REGION.get(language, {}).get(r, _DEFAULT[language])
    return _EN_BY_REGION.get(r, "Ruth")


# The accent of a video: the brief's own request (the director's {"accent"} wish, honoured by `resolve`), else the variant tag the language check read from the text
# (es-ES: its country code IS the region `default_voice` takes), else the device region (docs/LANGUAGES.md "Which accent a video gets").
_EUROPE = set("AD AL AT BA BE BG BY CH CY CZ DE DK EE ES FI FO FR GB GG GI GR HR HU IE IM IS IT JE LI LT LU LV MC MD ME MK MT NL NO PL PT RO RS RU SE SI SK SM UA VA XK".split())


def variant_region(language: str, variant: object) -> Optional[str]:
    """The country code of a variant tag of `language` ('es-ES' -> 'ES'); None for anything else ('es-419', 'en-GB' for Spanish, junk)."""
    m = re.fullmatch(r"([a-z]{2})[-_]([A-Za-z]{2})", str(variant or "").strip())
    return m.group(2).upper() if m and m.group(1).lower() == language else None


def lively(voice: str) -> bool:
    """A voice of the family that gives a new take each time and moves its pitch about twice as much (see STEADY)."""
    return voice in CATALOG and voice not in STEADY


def second_voice(language: str, region: Optional[str] = None) -> str:
    """The default voice of the other gender for this viewer (the second speaker of a conversation when nothing else is asked): the resolver's own answer.
    A language with voices of one gender only gives another voice of that gender, and a language with one voice gives that voice."""
    first = default_voice(language, region)
    other = "male" if CATALOG[first][2] == "female" else "female"
    return resolve({"gender": other}, language, region, [first])[0]


def clean_region(raw: object) -> Optional[str]:
    r = str(raw or "").strip().upper()
    return r if re.fullmatch(r"[A-Z]{2}", r) else None


MAX_SPEAKERS = 4  # up to 3 speaking characters plus an optional narrator
_BY_LOWER = {n.lower(): n for n in CATALOG}
_ID_RE = re.compile(r"[^a-z0-9_]")


def language_of(voice: str) -> Optional[str]:
    return CATALOG[voice][0] if voice in CATALOG else None


def canonical(name: object, language: Optional[str] = None) -> Optional[str]:
    """The catalogue spelling of a voice name; None if unknown, not `available` now (an extra voice behind its knob), or (when `language` is given) a voice of another language."""
    v = _BY_LOWER.get(str(name or "").strip().lower())
    return v if v and available(v) and (language is None or CATALOG[v][0] == language) else None


def names(language: str) -> List[str]:
    """The voices the AUTOMATIC casting may choose for `language` (defaults, a gender or accent wish, a second speaker): every generative voice (exactly as before, whatever the
    knobs say) and the Japanese voices while `narration_cjk_on` is on. A Studio (long-form-only) voice is never in it: it speaks only when picked or named (`canonical`)."""
    return [n for n, (lang, _, _) in CATALOG.items() if lang == language and available(n) and not is_studio(n)]


def prompt_list(language: str = "en") -> str:
    return "; ".join(f"{n} ({CATALOG[n][1]}, {CATALOG[n][2]})" for n in names(language))


def gender_counts(language: str) -> str:
    f = sum(CATALOG[n][2] == "female" for n in names(language))
    return f"{f} women's voices and {len(names(language)) - f} men's voices"


def speaker_id(raw: object) -> str:
    return _ID_RE.sub("", str(raw or "").strip().lower())[:20]


# ----------------------------------------------------------------------------- the resolver: what was wanted -> the closest voice there is
# An accent as people and models write it -> Polly locales, best first. A locale we have no voice for maps to the nearest one we do have, and the note says so.
_ACCENTS: List[Tuple[str, List[str]]] = [
    (r"latin|latam|latino|hispano", ["es-US", "es-MX"]),   # before "american"; es-US first since 2026-11-27 (Lupe and Carlos are the lively voices: see STEADY)
    (r"american|\bu\.?s\.?a?\b|united states|estadounidense|am[eé]ricain|amerikanisch", ["en-US", "es-US"]),
    (r"british|\bu\.?k\b|england|english \(uk\)|brit[aá]nic|britannique|britisch|\bgb\b|london", ["en-GB"]),
    (r"scottish|scotland|welsh|wales", ["~en-GB"]),
    (r"australian|aussie|australia", ["en-AU"]),
    (r"new zealand|kiwi|\bnz\b", ["en-NZ"]),
    (r"irish|ireland", ["en-IE"]),
    (r"south african|south africa", ["en-ZA"]),
    (r"singapor", ["en-SG"]),
    (r"indian|india|hindi", ["en-IN"]),
    (r"canadian|canada|qu[eé]b[eé]c|canadien|kanad", ["fr-CA", "~en-US"]),
    (r"mexican|mexico|m[eé]xic|mejic", ["es-MX"]),
    (r"castilian|castellan|peninsular|spain|espa[ñn]a|\bde espa|european spanish|iberian", ["es-ES"]),
    (r"argentin|colombia|chile|peru|venez|ecuador|urugua|cuba|caribe|caribbean|centroam|central america", ["~es-US", "~es-MX"]),   # no such voice: the Latin American ones, the lively pair first
    (r"belgian|belgium|belgi|flemish|vlaams|wallon", ["fr-BE", "nl-BE"]),
    (r"swiss|switzerland|suisse|schweiz", ["de-CH", "~fr-FR"]),
    (r"austrian|austria|[oö]sterreich|autrich", ["de-AT"]),
    (r"brazil|brasil|br[eé]sil", ["pt-BR"]),
    (r"portugal|european portuguese|lusitan", ["~pt-BR"]),
    (r"parisian|paris|\bfrance\b|metropolitan french", ["fr-FR"]),
    (r"germany|deutschland|hochdeutsch|standard german", ["de-DE"]),
    (r"netherlands|holland|nederland", ["nl-NL"]),
]
# when the wanted accent has no free voice (or none of the wanted gender): the accents nearest to it, nearest first
_NEAR = {"en-IE": ["en-GB"], "en-NZ": ["en-AU", "en-GB"], "en-AU": ["en-NZ", "en-GB"], "en-ZA": ["en-GB"], "en-SG": ["en-GB"], "en-GB": ["en-IE", "en-AU"], "en-IN": [], "en-US": [],
         "es-MX": ["es-US"], "es-US": ["es-MX"], "es-ES": [], "fr-BE": ["fr-FR"], "fr-CA": ["fr-FR"], "fr-FR": ["fr-BE"],
         "de-AT": ["de-DE"], "de-CH": ["de-DE"], "de-DE": ["de-AT"], "nl-BE": ["nl-NL"], "nl-NL": ["nl-BE"]}
_FEMALE = re.compile(r"\b(female|woman|women|girl|she|her|feminine|mujer|femenin[ao]|chica|femme|f[eé]minin|frau|weiblich|donna|femminile|mulher|feminin[ao]|vrouw|kobiet|nainen)\b", re.I)
_MALE = re.compile(r"\b(male|man|men|boy|he|his|masculine|hombre|masculin[ao]|chico|homme|masculin|mann|m[aä]nnlich|uomo|maschile|homem|mannelijk|m[eę][zż]czyzn|mies)\b", re.I)
_SLOW = re.compile(r"\b(slow|slower|slowly|calm|unhurried|relaxed|gentle|measured|lento|lenta|despacio|pausad[oa]|tranquil[oa]|lent|lente|langsam|ruhig)\b", re.I)
_FAST = re.compile(r"\b(fast|faster|quick|brisk|lively|energetic|upbeat|snappy|r[aá]pid[oa]|[aá]gil|en[eé]rgic[oa]|rapide|vif|schnell|lebhaft)\b", re.I)
W_GENDER, W_ACCENT, W_NEAR, W_REGION, W_DEFAULT, W_PACE = 6.0, 5.0, 3.0, 2.0, 1.0, 0.5   # a wrong gender is heard at once, a neighbouring accent is not
# A lively voice before a steady one (see STEADY) of the same gender and accent: more than pace, and less than the viewer's own accent (W_REGION) or the step
# from the accent asked to its neighbour (W_ACCENT - W_NEAR) even with pace against it, so a Castilian or Mexican wish is never answered with another accent.
W_LIVELY = 0.9
# With no accent asked, after the viewer's own accent: a Latin American viewer's next voice is Mexican before Castilian (a tie-breaker, smaller than everything else).
_HOME_NEAR = {"es-US": ["es-MX"]}
W_HOME_NEAR = 0.6


def accents(language: str) -> List[str]:
    """The accent words of a language, default first: all the director is told about the catalogue."""
    out: List[str] = []
    for n in names(language):
        if CATALOG[n][1] not in out:
            out.append(CATALOG[n][1])
    return out


def _wanted_locales(text: str, language: str) -> Tuple[List[str], bool]:
    """(locales of this language that fit the accent words, best first; True when only a neighbour of what was asked exists)."""
    low = text.lower()
    have = {INFO[n]["locale"] for n in names(language)}
    for n in names(language):   # the catalogue's own accent word or locale code, exactly
        if CATALOG[n][1].lower() == low.strip() or INFO[n]["locale"].lower() == low.strip():
            return [INFO[n]["locale"]], False
    for pattern, locales in _ACCENTS:
        if re.search(pattern, low):
            exact = [x for x in locales if not x.startswith("~") and x in have]
            if exact:
                return exact, False
            near = [x.lstrip("~") for x in locales if x.lstrip("~") in have]
            if near:
                return near, True
    return [], False


def intent(raw: object, language: str = "en") -> Dict[str, Any]:
    """What was asked for a speaker, in the resolver's own terms: {name, locales, near, gender, pace, said}. `raw` is the director's object
    ({"accent", "gender", "pace", "name"}), a voice name, or a few free words ("a British woman")."""
    d = raw if isinstance(raw, dict) else {"name": raw} if canonical(raw) else {"accent": str(raw or "")}
    out: Dict[str, Any] = {"name": canonical(d.get("name") or d.get("voice")), "locales": [], "near": False, "gender": None, "pace": None, "accent": ""}
    words = " ".join(str(d.get(k) or "") for k in ("accent", "gender", "pace", "manner", "age_feel", "style") if isinstance(d.get(k), (str, int, float)))[:200]
    acc = str(d.get("accent") or "") if isinstance(d.get("accent"), str) else ""
    if acc.strip() and acc.strip().lower() not in ("any", "default", "none", "neutral"):
        out["locales"], out["near"] = _wanted_locales(acc, language)
        out["accent"] = acc.strip()[:40]
    g = str(d.get("gender") or "") + " " + (acc if not isinstance(raw, dict) else "")
    out["gender"] = "female" if _FEMALE.search(g) else "male" if _MALE.search(g) else None
    out["pace"] = "slow" if _SLOW.search(words) else "fast" if _FAST.search(words) else None
    return out


def resolve(raw: object, language: str = "en", region: Optional[str] = None, taken: Optional[List[str]] = None, avoid_gender: Optional[str] = None,
            locale: Optional[str] = None, keep_gender: bool = False) -> Tuple[str, str]:
    """(voice, note). The closest free voice of `language` to what was asked; `note` is "" when the wish was met (or nothing was asked) and one plain
    sentence when something had to be substituted. `avoid_gender`: in a dialogue, the gender of the speaker before, used only when no gender was asked.
    `locale`: the one variant of the video (see `video_locale`): every voice comes from it, and when it has no free voice left a voice is REUSED, never taken from
    another variant (and never from another language). `keep_gender` (a character, not the narrator): when the variant has no FREE voice of the gender asked, a voice of that
    gender is REUSED (told apart by its rate) rather than giving the character a voice of the other gender."""
    taken = list(taken or [])
    default = default_voice(language, region)
    want = intent(raw, language)
    base = [n for n in names(language) if locale is None or INFO[n]["locale"] == locale] or names(language) or [default]
    pool = [n for n in base if n not in taken] or base
    named = want["name"]
    if named and not want["gender"] and (CATALOG[named][0] != language or (locale is not None and INFO[named]["locale"] != locale)):
        want["gender"] = CATALOG[named][2]   # a voice asked for by name that this video cannot use (another language, another variant): its replacement is a voice of the same gender
    if keep_gender and locale is not None and want["gender"] and not any(INFO[n]["gender"] == want["gender"] for n in pool):
        pool = [n for n in base if INFO[n]["gender"] == want["gender"]] or pool
    if named and CATALOG[named][0] == language and named not in taken and (locale is None or INFO[named]["locale"] == locale):
        return named, ""
    home = INFO[default]["locale"] if default in INFO else ""
    rates = sorted(INFO[n].get("wpm") or 0 for n in pool)
    median = rates[len(rates) // 2] if rates else 0

    def score(n: str) -> float:
        v, sc = INFO[n], 0.0
        if want["gender"]:
            sc += W_GENDER if v["gender"] == want["gender"] else 0.0
        elif avoid_gender:
            sc += 1.5 if v["gender"] != avoid_gender else 0.0
        if want["locales"]:
            if v["locale"] in want["locales"]:
                sc += W_ACCENT - 0.1 * want["locales"].index(v["locale"])
            elif any(v["locale"] in _NEAR.get(loc, []) for loc in want["locales"]):
                sc += W_NEAR
        elif v["locale"] == home:
            sc += W_REGION
        elif v["locale"] in _HOME_NEAR.get(home, ()):
            sc += W_HOME_NEAR
        if n == default and (not want["locales"] or v["locale"] in want["locales"]):   # the viewer's default counts only inside the accent asked
            sc += W_DEFAULT
        if n not in STEADY:
            sc += W_LIVELY
        if want["pace"] and v.get("wpm") and median:
            sc += W_PACE * max(-1.0, min(1.0, (v["wpm"] - median) / 15.0)) * (1 if want["pace"] == "fast" else -1)
        return sc

    best = max(pool, key=lambda n: (score(n), -_ORDER.index(n)))
    v = INFO[best]
    missed: List[str] = []
    if named and best != named:
        missed.append(f"{named} is " + ("already speaking" if named in taken else f"not a voice for {LANGUAGES.get(language, language)}" if CATALOG[named][0] != language
                                         else f"not of this video's {locale} accent"))
    if want["gender"] and v["gender"] != want["gender"]:
        missed.append(f"no free {want['gender']} voice in {LANGUAGES.get(language, language)}")
    if want["accent"] and (want["near"] or not want["locales"] or v["locale"] not in want["locales"]):
        missed.append(f"no {want['accent']} voice" + (f" for a {want['gender']} speaker" if want["gender"] and want["locales"] and not want["near"] else ""))
    note = (f"{'; '.join(missed)}: {best} ({v['accent']}, {v['gender']}) speaks instead" if missed else "")
    return best, note


# ----------------------------------------------------------------------------- ONE spoken language and ONE variant per video (R297)
# Spanish has three variants in Polly (es-ES, es-MX, es-US) with 2, 2 and 3 generative voices (docs/VOICE_LANGUAGE_2026-11-30.md): a cast of three in Spain
# used to take Lucia and Sergio (es-ES) and, for the third speaker, Carlos (es-US) from another variant. So the variant is decided ONCE for the video, from the
# whole cast, and every speaker's voice comes from it. The other languages keep their accent rules (docs/LANGUAGES.md).
VARIANT_LOCKED = frozenset({"es"})
# OFF by default (owner decision of 30 Nov 2026: who gets which voice does not change): the stack's knob `speech_variant_lock` (common/plans.py, no new resource) reaches the plan step as
# `variant_lock: true` in the event and `set_variant_lock` is called with it at the start of each plan step; the environment variable VOICE_VARIANT_LOCK=1 is the same switch for scripts.
_lock: Optional[bool] = None


def set_variant_lock(on: Optional[bool]) -> None:
    global _lock
    _lock = on


def variant_lock() -> bool:
    return _lock if _lock is not None else os.environ.get("VOICE_VARIANT_LOCK", "0") == "1"
# a voice that has to be REUSED (a cast larger than the variant's voices) is told apart by its speaking rate, the one prosody attribute the generative engine
# takes besides volume (`<prosody pitch>` is not available to it: Polly documentation, 2026-11-30); the first speaker of a voice keeps its own rate. MEASURED on QA
# 2026-11-30 (Sergio, generative, one sentence): the generative engine takes `rate` in steps, not continuously: 70% and 85% gave the same slow speech (+29% longer), 90%
# gave exactly the plain speech (no effect), 115% gave 21% shorter, 150% 29% shorter. So the two rates that do something are 85% and 115%.
REUSE_RATES = ("85%", "115%")


def locale_of(voice: str) -> Optional[str]:
    return INFO[voice]["locale"] if voice in INFO else None


def locales(language: str) -> List[str]:
    out: List[str] = []
    for n in names(language):
        if INFO[n]["locale"] not in out:
            out.append(INFO[n]["locale"])
    return out


def video_locale(language: str, region: Optional[str] = None, genders: Optional[List[Optional[str]]] = None, prefer: Optional[str] = None) -> Optional[str]:
    """The variant (Polly locale) a video of `language` speaks in; None for a language whose variants are not locked (`VARIANT_LOCKED`). `genders`: the gender of every
    speaker of the video, in order (None = not known). The variant is: `prefer` (what the brief asked for, when it is a variant of this language); else the one whose
    voices can give every speaker a voice of their own (counting women and men separately), the viewer's own variant first, then its nearest, among equals."""
    if language not in VARIANT_LOCKED or not variant_lock():
        return None
    locs = locales(language)
    if not locs:
        return None
    if prefer in locs:
        return prefer
    gs = [g for g in (genders or [])]
    home = locale_of(default_voice(language, region)) or locs[0]
    near = _NEAR.get(home, []) + _HOME_NEAR.get(home, [])

    def covered(loc: str) -> int:
        have = {"female": sum(CATALOG[n][2] == "female" for n in names(language) if INFO[n]["locale"] == loc),
                "male": sum(CATALOG[n][2] == "male" for n in names(language) if INFO[n]["locale"] == loc)}
        got = 0
        for g in ("female", "male"):
            k = min(sum(1 for x in gs if x == g), have[g])
            got += k
            have[g] -= k
        return got + min(sum(1 for x in gs if x not in ("female", "male")), have["female"] + have["male"])

    return min(locs, key=lambda loc: (-covered(loc), 0 if loc == home else 1 if loc in near else 2, locs.index(loc)))


def _wished_gender(w: Any, language: str) -> Optional[str]:
    """The gender a speaker's wish implies: the one asked for, else the gender of the voice named (of any language), else None."""
    want = intent(w, language)
    return want["gender"] or (CATALOG[want["name"]][2] if want["name"] else None)


def _wished_locale(wanted: Dict[str, Any], language: str) -> Optional[str]:
    """The variant the brief itself asked for: the variant of the voices it names and the accents it asks for in this language, when they all agree on ONE; wishes that
    name voices of several variants decide nothing (the cast's voices then decide: `video_locale`)."""
    found: List[str] = []
    for w in wanted.values():
        named = canonical(w.get("name") or w.get("voice") if isinstance(w, dict) else w, language)
        loc = [INFO[named]["locale"]] if named else intent(w, language)["locales"][:1]
        if loc and loc[0] not in found:
            found.append(loc[0])
    return found[0] if len(found) == 1 else None


def cast_voices(raw: object, language: str = "en", region: Optional[str] = None) -> Tuple[Dict[str, str], List[str]]:
    """({speaker id: voice}, notes), at most MAX_SPEAKERS. Each value of `raw` says what is wanted for that speaker (see `intent`). Every voice is real, in the
    video's language, of ONE variant for the whole video (`video_locale`), and no two speakers share one while the variant has a free voice; a speaker whose wish
    cannot be met keeps their id and gets the closest free voice (a note says what changed), so a dialogue never loses a character."""
    wanted: Dict[str, Any] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            sid = speaker_id(k)
            if sid and sid not in wanted and len(wanted) < MAX_SPEAKERS:
                wanted[sid] = v
    if not wanted:
        return {"narrator": default_voice(language, region)}, []
    out: Dict[str, str] = {}
    taken: List[str] = []
    notes: List[str] = []
    locale = video_locale(language, region, [_wished_gender(w, language) for w in wanted.values()], _wished_locale(wanted, language))
    # voices asked for by name are kept out of everyone else's reach; then characters choose, the narrator last: if voices of one gender run out, it is the
    # narrator who changes, not a character.
    reserved = [canonical(v.get("name") or v.get("voice") if isinstance(v, dict) else v, language) for v in wanted.values()]
    order = [s for s in wanted if s != "narrator"] + [s for s in wanted if s == "narrator"]
    for sid in order:
        w = wanted[sid]
        mine = canonical(w.get("name") or w.get("voice") if isinstance(w, dict) else w, language)
        blocked = taken + [r for r in reserved if r and r != mine and r not in taken]
        empty = (isinstance(w, dict) and not any(w.get(k) for k in ("name", "voice", "accent", "gender", "pace"))) or w in (None, "", "default")
        if empty and not taken and len(wanted) == 1:
            voice, note = default_voice(language, region), ""
        else:
            last_gender = CATALOG[taken[-1]][2] if taken else None
            pool_n = len([n for n in names(language) if locale is None or INFO[n]["locale"] == locale])
            voice, note = resolve(w, language, region, blocked if len(blocked) < pool_n else taken, avoid_gender=last_gender, locale=locale, keep_gender=sid != "narrator")
            if voice in taken:   # the variant has fewer voices than the cast: two speakers must share one (told apart by their speaking rate: `reuse_rates`)
                note = f"{LANGUAGES.get(language, language)}{f' ({locale})' if locale else ''} has {pool_n} voice{'s' if pool_n != 1 else ''} in all: {voice} speaks for more than one character"
        if note:
            notes.append(f"{sid}: {note}")
        out[sid] = voice
        taken.append(voice)
    return {sid: out[sid] for sid in wanted}, notes   # the director's own order


def clean_cast(raw: object, language: str = "en", region: Optional[str] = None) -> Dict[str, str]:
    return cast_voices(raw, language, region)[0]


def plan_language(plan: Dict) -> str:
    return str(plan.get("language") or "en").lower()[:2]


def beat_language(plan: Dict, beat: Dict) -> str:
    """The language a beat is spoken in: its own `lang`, else its speaker's (`polyglot.speakers`), else the video's ONE language (engine/plan_langs.beat_lang, kept
    here so that this module has no import of it)."""
    own = beat.get("lang")
    if isinstance(own, str) and own:
        return own.lower()[:2]
    poly = plan.get("polyglot")
    sp = (poly.get("speakers") if isinstance(poly, dict) and isinstance(poly.get("speakers"), dict) else {}).get(beat.get("speaker") or "")
    return str(sp).lower()[:2] if sp else plan_language(plan)


def stored_voice(plan: Dict, beat: Dict) -> str:
    cast = plan.get("voices") or {}
    sp = beat.get("speaker")
    if sp and sp in cast:
        return cast[sp]
    if cast:
        return cast.get("narrator") or next(iter(cast.values()))
    return (plan.get("tts") or {}).get("voice", "")


def safe_voice(voice: str, language: str, region: Optional[str] = None, taken: Optional[List[str]] = None, locale: Optional[str] = None) -> str:
    """`voice` when it is a voice of `language`; else the voice of `language` nearest to it (same gender), free of `taken` where the language has one. Pure."""
    if language not in LANGUAGES:
        return voice
    if voice in CATALOG and CATALOG[voice][0] == language and (locale is None or INFO[voice]["locale"] == locale):
        return voice
    gender = CATALOG[voice][2] if voice in CATALOG else None
    return resolve({"gender": gender} if gender else {}, language, region, taken, locale=locale)[0]


def beat_voice(plan: Dict, beat: Dict) -> str:
    """The voice that speaks this beat: its speaker's voice, else the narrator (or first speaker), else the plan-wide voice. It is ALWAYS a voice of the language the
    beat is spoken in (R297): a voice of another language in the cast is replaced, here, by the voice `repair_cast` would give that speaker, and a plan with no voice at all
    speaks with its language's default (never Polly's own fallback, an English voice)."""
    if (plan.get("tts") or {}).get("provider", "polly") != "polly":  # the cast is Polly voices; other providers use the plan-wide voice
        return (plan.get("tts") or {}).get("voice", "")
    v = stored_voice(plan, beat)
    lang = beat_language(plan, beat)
    if lang not in LANGUAGES:
        return v
    if v in CATALOG and CATALOG[v][0] == lang:
        return v
    if not v and lang == "en":   # Polly's own fallback for an empty voice is the English default: what every plan made before the cast existed has always had
        return v
    cast = repair_cast(plan.get("voices") or {}, lambda sp: beat_language(plan, {"speaker": sp}) if plan.get("polyglot") else lang, plan.get("region"), variants=False)[0]
    sp = beat.get("speaker")
    if sp and sp in cast:
        return cast[sp]
    if cast:
        return cast.get("narrator") or next(iter(cast.values()))
    return default_voice(lang, plan.get("region"))


# ----------------------------------------------------------------------------- the guard before synthesis (R297)
def repair_cast(cast: Dict[str, str], language_of_speaker: Any, region: Optional[str] = None, variants: bool = True) -> Tuple[Dict[str, str], List[Dict[str, Any]]]:
    """(the cast with every speaker's voice a voice of THAT speaker's language, the repairs). `language_of_speaker(speaker) -> code`. A speaker whose voice is of another
    language (or, with `variants`, of another variant than the rest of the video's speakers of that language) gets the closest free voice of the right language and
    variant, of the same gender: decided here, once, from the cast alone, so every line of a speaker has the same voice, and the same cast always gives the same answer.
    With `variants` False only the language is enforced (an edit of a finished video keeps every voice that is already of the right language). Pure."""
    cast = dict(cast or {})
    repairs: List[Dict[str, Any]] = []
    by_lang: Dict[str, List[str]] = {}
    for sp in cast:
        by_lang.setdefault(str(language_of_speaker(sp) or "en").lower()[:2], []).append(sp)
    for lang, sps in by_lang.items():
        if lang not in LANGUAGES:
            continue
        ok = [sp for sp in sps if cast[sp] in CATALOG and CATALOG[cast[sp]][0] == lang]
        locale: Optional[str] = None
        if variants and lang in VARIANT_LOCKED and variant_lock():
            have = []
            for sp in ok:
                if INFO[cast[sp]]["locale"] not in have:
                    have.append(INFO[cast[sp]]["locale"])
            locale = have[0] if len(have) == 1 else video_locale(lang, region, [CATALOG[cast[sp]][2] if cast[sp] in CATALOG else None for sp in sps])
        for sp in sps:
            v = cast[sp]
            good = v in CATALOG and CATALOG[v][0] == lang and (locale is None or INFO[v]["locale"] == locale)
            if good:
                continue
            others = [cast[x] for x in cast if x != sp and cast[x] in CATALOG and CATALOG[cast[x]][0] == lang and (locale is None or INFO[cast[x]]["locale"] == locale)]
            new = safe_voice(v, lang, region, others, locale)
            repairs.append({"speaker": sp, "from": v, "from_language": language_of(v), "to": new, "language": lang})
            cast[sp] = new
    return cast, repairs


def reuse_rates(cast: Dict[str, str]) -> Dict[str, str]:
    """{speaker: speaking rate} for the speakers that share a voice with an earlier speaker (a cast larger than the variant's voices): the second one slower, the third faster
    (`REUSE_RATES`), so two characters on one voice are still two characters. {} when every speaker has a voice of their own."""
    seen: Dict[str, int] = {}
    out: Dict[str, str] = {}
    if not variant_lock():   # (knob off: a shared voice is said at its own rate, as it always was)
        return out
    for sp, v in (cast or {}).items():
        k = seen.get(v, 0)
        seen[v] = k + 1
        if k:
            out[sp] = REUSE_RATES[(k - 1) % len(REUSE_RATES)]
    return out


def beat_rate(plan: Dict, beat: Dict) -> str:
    """The speaking rate of this beat's speaker when their voice is shared (`reuse_rates`, recorded in the plan as `voice_rate`), else ''."""
    r = plan.get("voice_rate")
    return str(r.get(beat.get("speaker") or "narrator") or "") if isinstance(r, dict) else ""


def line_problems(plan: Dict) -> List[str]:
    """Every spoken line whose voice is not a voice of the line's language, in words: [] when the plan is clean. For tests and audits (the plan as it is stored, not as
    `beat_voice` would repair it)."""
    out: List[str] = []
    if (plan.get("tts") or {}).get("provider", "polly") != "polly":
        return out
    for i, b in enumerate(plan.get("beats") or []):
        if b.get("silent") or not str(b.get("narration") or "").strip():
            continue
        v, lang = stored_voice(plan, b), beat_language(plan, b)
        if lang in LANGUAGES and (language_of(v) != lang):
            out.append(f"beat {i}: spoken by {v or 'no voice'} ({language_of(v)}) but in {lang}")
    return out


def settle(plan: Dict, *, variants: bool = True, emit: Any = None) -> Dict[str, Any]:
    """The guard of the speech request, run on a finished plan before any speech is made and again after every edit: repairs `plan.voices` in place so that every spoken
    line of every speaker has a voice of its language (and, for a new video, of one variant), writes `plan.voice_rate` for voices that had to be shared, and counts what it
    repaired (log line and one metric, `emit(name, **facts)`; a test passes its own). -> {"repaired": n speakers, "lines": n lines affected, "details": [...]}; a plan with
    nothing to repair is left byte for byte as it was."""
    res: Dict[str, Any] = {"repaired": 0, "lines": 0, "details": []}
    if (plan.get("tts") or {}).get("provider", "polly") != "polly" or not isinstance(plan.get("voices"), dict) or not plan["voices"]:
        return res
    poly = bool(plan.get("polyglot"))
    cast, repairs = repair_cast(plan["voices"], lambda sp: beat_language(plan, {"speaker": sp}) if poly else plan_language(plan), plan.get("region"), variants)
    if repairs:
        plan["voices"] = cast
        if isinstance(plan.get("presenter"), dict) and isinstance(plan["presenter"].get("voices"), dict):
            plan["presenter"]["voices"] = {k: cast.get(k, v) for k, v in plan["presenter"]["voices"].items()}
        fixed = {r["speaker"] for r in repairs}
        lines = sum(1 for b in plan.get("beats") or [] if not b.get("silent") and str(b.get("narration") or "").strip() and (b.get("speaker") or "narrator") in fixed)
        res = {"repaired": len(repairs), "lines": lines, "details": [{k: r[k] for k in ("speaker", "from", "from_language", "to", "language")} for r in repairs]}
        plan["voice_guard"] = {"repaired": res["repaired"], "lines": lines}
        logging.warning("VOICE_LANGUAGE_REPAIRED speakers=%s lines=%s details=%s", res["repaired"], lines, json.dumps(res["details"]))
        (emit or _emit)("VoiceLanguageRepaired", speakers=res["repaired"], lines=lines)
    rates = reuse_rates(plan["voices"])
    if rates:
        plan["voice_rate"] = rates
    else:
        plan.pop("voice_rate", None)
    return res


def _emit(name: str, **facts: Any) -> None:
    """One CloudWatch metric through the function's log (embedded metric format: no API call, no permission), the facts ride along in the same line."""
    try:
        print(json.dumps({"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{"Namespace": "videomk/Voice", "Dimensions": [[]], "Metrics": [{"Name": name, "Unit": "Count"}]}]},
                          name: 1, **facts}))
    except Exception:   # noqa: BLE001 - a metric never fails a video
        pass
