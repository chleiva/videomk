"""What the creator SEES of the Creative Brief and of the delivery record (docs/AI_FLOW_REDESIGN.md sections 4.8 and 7, slice 5; design docs/UNDERSTOOD_LINES.md).

Two small things, both pure (no model, no AWS, no clock):

  * `lines(prompt, options, locale)`: the quiet "we understood" lines of the review answer (`POST .../videos/brief`, key `understood`). At most four short lines, each typed:
        {"code": "music.off", "field": "music", "kind": "applied", "source": "words", "line": "No music", "evidence": "no music please"}
    `kind` is one of
        applied        the words asked for it and the video gets it ("No music", "Plain background", "Language: Spanish");
        noted          the writer is told, nothing checks it yet ("Made as a list of 5");
        setting        the words asked for something else, the form's choice is used ("No captions (your setting)");
        not_available  asked in words, not possible that way ("Cartoon is chosen from Style");
        offer          a platform or shape named in the words: NOT applied (the shape is shown and priced before Create), offered with one tap (`apply` is the form change);
        ask            slice 7 (script mode, docs/SCRIPT_MODE.md): ONE question with two answers, each a form change (`answers`: [{label, apply}]): "Use your text as written?"
                       ("As written" / "Make a video about it"). Asked only when the text clearly looks like a script and nobody said what to do with it.
    Rules kept here: a line exists only for a field the resolver (`common/creative_brief.resolve`) lists with HIGH confidence and, for the words, a quote that is in the
    request (`evidence`); a default is never a line; an unsure reading is never a line; a wish that fits no field is never a line here (it is in the delivery record).
    Knob: `creative_brief_on`. Off: `lines` is never called by the review and the answer is what it was.

  * `title(entry, locale)` and `state(record)`: the finished video's "What we did with your request" (the delivery record, `common/delivery.view`): a short label of what an
    entry is about ("No music", "Pictures"), and whether the video was made as asked (`as_asked`) or something was adapted or not available (`adapted`).

Texts are English and Spanish, short, plain, no full stop; Korean and Japanese (4 Dec 2026, machine-translated, not natively reviewed) come from common/lines_koja.py,
merged into the same tables at import (a missing ko/ja text is the English one).
"""
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

MAX_LINES = 4
KINDS = ("applied", "noted", "setting", "not_available", "offer", "ask")
# the order the lines are shown in: what the video gets first, then what stays as the form says, then what is not possible, then the one offer
_KIND_ORDER = {"applied": 0, "noted": 1, "setting": 2, "not_available": 3, "offer": 4, "ask": 5}
# which lines survive the cap of four: what will NOT be as the words say comes first (the creator must see it before Create), then what was applied, then what was only noted
_KIND_PRIORITY = {"ask": 0, "not_available": 0, "setting": 0, "offer": 0, "applied": 1, "noted": 2}
_FIELD_ORDER = ("music", "captions", "narration", "sound_effects", "look", "board_scenes", "background", "script_mode", "structure", "enumeration", "language", "voice", "pace", "music_mood", "voice_timbre", "platform", "aspect")

TEXT: Dict[str, Dict[str, str]] = {
    "music.off": {"en": "No music", "es": "Sin música"},
    "music.on": {"en": "With music", "es": "Con música"},
    "captions.off": {"en": "No captions", "es": "Sin subtítulos"},
    "captions.on": {"en": "With captions", "es": "Con subtítulos"},
    "narration.none": {"en": "No narration", "es": "Sin narración"},
    "sound_effects.off": {"en": "No sound effects", "es": "Sin efectos de sonido"},
    "look.real": {"en": "Real pictures", "es": "Imágenes reales"},
    "look.whiteboard": {"en": "Whiteboard look", "es": "Estilo pizarra"},
    "look.cartoon": {"en": "Cartoon look", "es": "Estilo dibujos animados"},
    "look.no_whiteboard": {"en": "No whiteboard", "es": "Sin pizarra"},
    "look.no_real": {"en": "No real pictures", "es": "Sin imágenes reales"},
    "board.off": {"en": "No board scenes", "es": "Sin escenas de pizarra"},
    "background.still": {"en": "Plain background", "es": "Fondo liso"},
    "background.moving": {"en": "Moving background", "es": "Fondo en movimiento"},
    "background.3d": {"en": "3D background", "es": "Fondo 3D"},
    "background.colour": {"en": "{colour} background", "es": "Fondo {colour}"},
    "background.still.colour": {"en": "Plain {colour} background", "es": "Fondo liso {colour}"},
    "background.moving.colour": {"en": "Moving {colour} background", "es": "Fondo {colour} en movimiento"},
    "background.3d.colour": {"en": "3D {colour} background", "es": "Fondo 3D {colour}"},
    "script.verbatim": {"en": "Your text, as written", "es": "Tu texto, tal como está"},
    # ---- slice 7, script mode (common/script_mode.py): the length follows the text, so the line says how long it is
    "script.as_written": {"en": "Your text, as written ({length})", "es": "Tu texto, tal como está ({length})"},
    "script.too_long": {"en": "Your text is about {length}; the longest video is {max} min", "es": "Tu texto dura unos {length}; el máximo es {max} min"},
    "script.ask": {"en": "Use your text as written?", "es": "¿Usar tu texto tal como está?"},
    "script.answer.as_written": {"en": "As written", "es": "Tal como está"},
    "script.answer.about": {"en": "Make a video about it", "es": "Hacer un video sobre él"},
    "structure.list": {"en": "Made as a list of {n}", "es": "En formato de lista de {n}"},
    "structure.comparison": {"en": "Made as a comparison", "es": "En formato de comparación"},
    "structure.steps": {"en": "Made step by step", "es": "Paso a paso"},
    "structure.story": {"en": "Told as a story", "es": "Contado como una historia"},
    # ---- A14 (knob `enumeration_check_on`): what the creator enumerated, short (digits: the noun is the creator's own word, in their language)
    "enumeration.list": {"en": "{count} {noun}: {names}", "es": "{count} {noun}: {names}"},
    "enumeration.names": {"en": "Your list: {names}", "es": "Tu lista: {names}"},
    "enumeration.count": {"en": "{count} {noun}", "es": "{count} {noun}"},
    "language.asked": {"en": "Language: {language}", "es": "Idioma: {language}"},
    "platform.for": {"en": "For {platform}", "es": "Para {platform}"},
    "aspect.9:16": {"en": "Vertical (9:16)", "es": "Vertical (9:16)"},
    "aspect.16:9": {"en": "Landscape (16:9)", "es": "Horizontal (16:9)"},
    "aspect.1:1": {"en": "Square (1:1)", "es": "Cuadrado (1:1)"},
    "aspect.4:5": {"en": "Portrait (4:5)", "es": "Retrato (4:5)"},
    # ---- asked in words, not possible that way
    "look.cartoon_in_style": {"en": "Cartoon is chosen from Style", "es": "Dibujos animados se elige en Estilo"},
    "look.whiteboard_unavailable": {"en": "The whiteboard look is not available yet", "es": "El estilo pizarra aún no está disponible"},
    "narration.unavailable": {"en": "A video without narration is not possible yet", "es": "Un video sin narración aún no es posible"},
    "voice.in_settings": {"en": "The voice is chosen in Video settings", "es": "La voz se elige en Ajustes del video"},
    "voice.unavailable": {"en": "Choosing the voice in words is not possible yet", "es": "Elegir la voz con palabras aún no es posible"},
    "script.unavailable": {"en": "Word for word is not possible yet for typed text", "es": "Palabra por palabra aún no es posible con texto escrito"},
    "sound_effects.fixed": {"en": "Sound effects cannot be turned off yet", "es": "Los efectos de sonido aún no se pueden quitar"},
    # ---- slice 8 (docs/NARRATION_PACE.md): voice, pace and music mood in words; no narration
    "voice.gender.female": {"en": "A woman's voice", "es": "Voz de mujer"},
    "voice.gender.male": {"en": "A man's voice", "es": "Voz de hombre"},
    "voice.accent": {"en": "{accent} accent", "es": "Acento {accent}"},
    "voice.gender_accent.female": {"en": "A woman's voice, {accent} accent", "es": "Voz de mujer, acento {accent}"},
    "voice.gender_accent.male": {"en": "A man's voice, {accent} accent", "es": "Voz de hombre, acento {accent}"},
    "pace.slower": {"en": "Slower narration", "es": "Narración más lenta"},
    "pace.faster": {"en": "Faster narration", "es": "Narración más rápida"},
    "pace.unavailable": {"en": "Changing the pace is not possible yet", "es": "Cambiar el ritmo aún no es posible"},
    "voice.timbre_unavailable": {"en": "Choosing a voice by how it sounds is not possible yet", "es": "Elegir una voz por cómo suena aún no es posible"},
    "captions.kept_no_narration": {"en": "Captions stay on: they carry the words", "es": "Los subtítulos se quedan: llevan las palabras"},
    "music_mood.calm": {"en": "Calm music", "es": "Música tranquila"}, "music_mood.warm": {"en": "Warm music", "es": "Música cálida"},
    "music_mood.upbeat": {"en": "Upbeat music", "es": "Música alegre"}, "music_mood.inspiring": {"en": "Inspiring music", "es": "Música inspiradora"},
    "music_mood.dramatic": {"en": "Dramatic music", "es": "Música dramática"}, "music_mood.modern": {"en": "Modern music", "es": "Música moderna"},
    # ---- the form's choice is used
    "setting": {"en": "{line} (your setting)", "es": "{line} (tu ajuste)"},
    # ---- the one offer
    "offer.platform": {"en": "Make it for {platform} ({aspect})?", "es": "¿Hacerlo para {platform} ({aspect})?"},
    "offer.aspect.9:16": {"en": "Make it vertical (9:16)?", "es": "¿Hacerlo vertical (9:16)?"},
    "offer.aspect.16:9": {"en": "Make it landscape (16:9)?", "es": "¿Hacerlo horizontal (16:9)?"},
    "offer.aspect.1:1": {"en": "Make it square (1:1)?", "es": "¿Hacerlo cuadrado (1:1)?"},
    "offer.aspect.4:5": {"en": "Make it portrait (4:5)?", "es": "¿Hacerlo en retrato (4:5)?"},
    "offer.use": {"en": "Use", "es": "Usar"},
    # ---- the finished video: names of what an entry is about, when no wish label fits
    "about.scenes": {"en": "Scenes", "es": "Escenas"},
    "about.unmapped": {"en": "Another wish", "es": "Otro deseo"},
    "about.own_media": {"en": "Only your photos and videos", "es": "Solo tus fotos y videos"},
}
ACCENT_NAMES: Dict[str, Dict[str, str]] = {   # slice 8: the accents of the catalogue's locales (common/creative_brief.ACCENTS)
    "en-GB": {"en": "British", "es": "británico"}, "en-US": {"en": "American", "es": "estadounidense"}, "en-AU": {"en": "Australian", "es": "australiano"},
    "en-IE": {"en": "Irish", "es": "irlandés"}, "en-NZ": {"en": "New Zealand", "es": "neozelandés"}, "en-ZA": {"en": "South African", "es": "sudafricano"},
    "en-IN": {"en": "Indian", "es": "indio"}, "en-SG": {"en": "Singaporean", "es": "de Singapur"}, "es-MX": {"en": "Mexican", "es": "mexicano"},
    "es-ES": {"en": "Spanish (Spain)", "es": "de España"}, "es-US": {"en": "Latin American", "es": "latinoamericano"}, "fr-CA": {"en": "Canadian", "es": "canadiense"},
    "fr-BE": {"en": "Belgian", "es": "belga"}, "de-AT": {"en": "Austrian", "es": "austriaco"}, "de-CH": {"en": "Swiss", "es": "suizo"}, "pt-BR": {"en": "Brazilian", "es": "brasileño"},
}
COLOURS: Dict[str, Dict[str, str]] = {
    "light": {"en": "light", "es": "claro"}, "dark": {"en": "dark", "es": "oscuro"}, "warm": {"en": "warm", "es": "cálido"}, "cool": {"en": "cool", "es": "frío"}, "brand": {"en": "violet", "es": "violeta"},
}
from common import lines_koja as _koja  # noqa: E402  (ko/ja texts, merged into the tables above; the en/es texts are unchanged)

for _table, _extra in ((TEXT, _koja.UNDERSTOOD_TEXT), (ACCENT_NAMES, _koja.ACCENT_NAMES), (COLOURS, _koja.COLOURS)):
    _koja.merge(_table, _extra)
_REASON_CODE = {"cartoon_select_in_form": "look.cartoon_in_style", "whiteboard_soon": "look.whiteboard_unavailable", "no_narration_soon": "narration.unavailable",
                "script_mode_soon": "script.unavailable", "sound_effects_fixed": "sound_effects.fixed", "pace_soon": "pace.unavailable", "voice_timbre_unknown": "voice.timbre_unavailable",
                "captions_needed_no_narration": "captions.kept_no_narration"}


LOCALES = ("en", "es", "ko", "ja")


def _loc(locale: Any) -> str:
    """'es', 'ko' or 'ja' for those locales ("es-MX", "ko-KR", "ja_JP"), else 'en'."""
    p = str(locale or "")[:2].lower()
    return p if p in LOCALES else "en"


def _t(code: str, loc: str, **params: Any) -> str:
    text = TEXT[code][loc].format(**params)
    return text[:1].upper() + text[1:]


def _list_n(value: Any) -> Optional[int]:
    m = re.fullmatch(r"list of (\d{1,2})", str(value or ""))
    return int(m.group(1)) if m else None


def label(field: str, value: Any, stance: str, loc: str) -> Optional[Tuple[str, str]]:
    """(code, short text) of ONE wish as a person would say it, or None when there is no plain way to say it (the caller then says nothing)."""
    refuse = stance == "refuse"
    if field in ("music", "captions"):
        code = f"{field}.{'off' if refuse else 'on'}"
    elif field == "narration":
        code = "narration.none" if value == "none" and not refuse else ""
    elif field == "sound_effects":
        code = "sound_effects.off" if refuse else ""
    elif field == "look":
        code = {("real", False): "look.real", ("whiteboard", False): "look.whiteboard", ("cartoon", False): "look.cartoon", ("whiteboard", True): "look.no_whiteboard", ("real", True): "look.no_real"}.get((value, refuse), "")
    elif field == "board_scenes":
        code = "board.off" if refuse else ""
    elif field == "background_motion":
        code = f"background.{value}" if value in ("still", "moving", "3d") and not refuse else ""
    elif field == "background_colour":
        return ("background." + str(value), _t("background.colour", loc, colour=COLOURS[value][loc])) if value in COLOURS and not refuse else None
    elif field == "script_mode":
        code = "script.verbatim" if value in ("creator_text", "creator_text_trimmed") and not refuse else ""
    elif field == "structure":
        n = _list_n(value)
        if n:
            return "structure.list", _t("structure.list", loc, n=n)
        code = f"structure.{value}" if value in ("comparison", "steps", "story") else ""
    elif field == "aspect":
        code = f"aspect.{value}"
    elif field == "pace":
        code = f"pace.{value}" if value in ("slower", "faster") else ""
    elif field == "music_mood":
        code = f"music_mood.{value}" if not refuse else ""
    elif field == "voice" and isinstance(value, dict):   # slice 8: the voice asked in words (gender, accent)
        g, acc = value.get("gender"), (ACCENT_NAMES.get(str(value.get("locale"))) or {}).get(loc)
        if g in ("female", "male") and acc:
            return f"voice.gender_accent.{g}", _t(f"voice.gender_accent.{g}", loc, accent=acc)
        if g in ("female", "male"):
            return f"voice.gender.{g}", _t(f"voice.gender.{g}", loc)
        if acc:
            return "voice.accent", _t("voice.accent", loc, accent=acc)
        code = ""
    else:
        code = ""
    return (code, _t(code, loc)) if code in TEXT else None


def _background(fields: Dict[str, Dict[str, Any]], loc: str) -> Optional[Tuple[str, str, Dict[str, Any]]]:
    """ONE line for the two background fields ("Plain light background"): (code, text, the field the evidence comes from)."""
    m, c = fields.get("background_motion"), fields.get("background_colour")
    m = m if _shown(m) and m.get("source") == "words" and m.get("value") in ("still", "moving", "3d") else None
    c = c if _shown(c) and c.get("source") == "words" and c.get("value") in COLOURS else None
    if m and c:
        return f"background.{m['value']}.{c['value']}", _t(f"background.{m['value']}.colour", loc, colour=COLOURS[c["value"]][loc]), m
    if m:
        return f"background.{m['value']}", _t(f"background.{m['value']}", loc), m
    if c:
        return f"background.{c['value']}", _t("background.colour", loc, colour=COLOURS[c["value"]][loc]), c
    return None


def _shown(f: Optional[Dict[str, Any]]) -> bool:
    """A field of the resolved brief that may become a line: sure, and (for the words) with its quote. `ignored` ("not sure") never is."""
    if not isinstance(f, dict) or f.get("confidence") != "high" or f.get("status") == "ignored":
        return False
    return f.get("source") == "form" or (f.get("source") == "words" and bool(f.get("evidence")))


def _item(code: str, field: str, kind: str, source: str, line: str, evidence: Any = None, **more: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {"code": code, "field": field, "kind": kind, "source": source, "line": line}
    if isinstance(evidence, str) and evidence.strip():
        out["evidence"] = evidence.strip()[:120]
    out.update({k: v for k, v in more.items() if v is not None})
    return out


# ------------------------------------------------------------------------------------------------ the narration language the words ask for (the R394 rule; engine/narration_language.py)
_LETTERS = re.compile(r"[^\W\d_]+", re.UNICODE)


def _lang_name(code: str, loc: str) -> str:
    from common import lang_names
    if loc in _koja.LOCALES:
        return _koja.language_name(code, loc)   # "스페인어", "スペイン語"
    return lang_names.name_of(code) if loc == "en" else lang_names.name_of(code, loc="es").lower()   # "Spanish" / "español" (Spanish writes languages in lowercase)


def _language(prompt: str, options: Dict[str, Any], app_locale: Optional[str], loc: str) -> Optional[Dict[str, Any]]:
    """"Language: Spanish" when the words EXPLICITLY ask for a narration language (the one deterministic rule the engine applies) and that is not simply the app's language;
    with a language forced in the form that differs, the form's choice is the line. The quote is the language's name as the request spells it (with the word before it)."""
    try:
        from engine import narration_language as nl
        asked = nl.asked_language(prompt)
    except Exception:   # noqa: BLE001 - no engine beside this package: no language line
        return None
    if not asked:
        return None
    text = unicodedata.normalize("NFC", prompt)
    toks = [(m.start(), m.end(), nl._plain(m.group(0))) for m in _LETTERS.finditer(text)]   # noqa: SLF001 - the rule's own folding of a word
    hit = next((i for i in range(len(toks) - 1, -1, -1) if nl._NAME_TO_CODE.get(toks[i][2]) == asked), None)   # noqa: SLF001
    if hit is None:
        return None
    evidence = " ".join(text[toks[max(0, hit - 1)][0]:toks[hit][1]].split())
    form = options.get("language") if isinstance(options.get("language"), str) and options.get("language") not in ("", "auto") else None
    if form:
        if form[:2] == asked:
            return None
        line = _t("setting", loc, line=_t("language.asked", loc, language=_lang_name(form[:2], loc)))
        return _item("language.setting", "language", "setting", "form", line, evidence)
    if asked == str(app_locale or "")[:2].lower():
        return None   # the app's own language is what the video would be told in anyway: nothing was understood "in a non-default way"
    return _item("language.asked", "language", "applied", "words", _t("language.asked", loc, language=_lang_name(asked, loc)), evidence)


# ------------------------------------------------------------------------------------------------ the one offer: a platform or shape named in the words
def _platforms() -> Dict[str, Dict[str, Any]]:
    try:
        from engine import format_options
        return {p["id"]: p for p in format_options.PLATFORMS if p.get("id") != "other"}
    except Exception:   # noqa: BLE001
        return {}


def _offer(fields: Dict[str, Dict[str, Any]], options: Dict[str, Any], loc: str) -> Optional[Dict[str, Any]]:
    """A platform or shape in the words is recorded, never applied (`platform_in_form`). It becomes a line ONLY as an offer whose tap changes the form: the platform must be
    one the product has, and it (or the shape) must differ from what the form says now. Otherwise nothing is shown."""
    def asked(name: str) -> Optional[Dict[str, Any]]:
        f = fields.get(name)
        if not isinstance(f, dict) or f.get("confidence") != "high":
            return None
        if f.get("source") == "words" and f.get("evidence") and f.get("stance") == "want":
            return {"value": f.get("value"), "evidence": f["evidence"]}
        c = f.get("conflict") if isinstance(f.get("conflict"), dict) else None   # the form names another platform: the words' one is still an offer
        if f.get("source") == "form" and c and c.get("source") == "words" and c.get("evidence") and c.get("stance") == "want":
            return {"value": c.get("value"), "evidence": c["evidence"]}
        return None

    p, a = asked("platform"), asked("aspect")
    known = _platforms()
    if p and p["value"] in known and options.get("platform") != p["value"]:
        plat = known[p["value"]]
        return _item(f"offer.platform.{plat['id']}", "platform", "offer", "words", _t("offer.platform", loc, platform=plat["label"], aspect=plat["aspect"]), p["evidence"],
                     action=_t("offer.use", loc), apply={"platform": plat["id"], "aspect": plat["aspect"]})
    if a and not p and f"offer.aspect.{a['value']}" in TEXT and (options.get("aspect") or "16:9") != a["value"]:
        return _item(f"offer.aspect.{a['value']}", "aspect", "offer", "words", _t(f"offer.aspect.{a['value']}", loc), a["evidence"], action=_t("offer.use", loc), apply={"aspect": a["value"]})
    return None


# ------------------------------------------------------------------------------------------------ the lines of the review answer
_DEFAULTS = {("music", "want"), ("captions", "want")}   # the video has music and captions unless told otherwise: asking for them is not "understood in a non-default way"


def enumeration_item(wish: Optional[Dict[str, Any]], locale: Any = None) -> Optional[Dict[str, Any]]:
    """A14: the line of what the creator enumerated ("6 companies: Amazon, Apple, Google +3"), kind `noted` (the script is checked against it), only for a SURE reading with
    its quote (common/enumeration.wish); None otherwise."""
    from common import enumeration as en
    if not isinstance(wish, dict) or wish.get("confidence") != "high" or not str(wish.get("evidence") or "").strip():
        return None
    loc, n, names = _loc(locale), wish.get("count"), list(wish.get("names") or [])
    noun = str(wish.get("noun") or "").strip()
    if n and names and noun:
        code, text = "enumeration.list", _t("enumeration.list", loc, count=n, noun=noun, names=en.line_names(names, 44))
    elif names:
        code, text = "enumeration.names", _t("enumeration.names", loc, names=en.line_names(names, 48))
    elif n and noun:
        code, text = "enumeration.count", _t("enumeration.count", loc, count=n, noun=noun)
    else:
        return None
    return _item(code, "enumeration", "noted", "words", text, wish.get("evidence"))


def from_brief(brief: Optional[Dict[str, Any]], locale: Any = None, *, options: Optional[Dict[str, Any]] = None, prompt: Any = "", app_locale: Optional[str] = None,
               voice_picker: bool = True, enumeration: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """The lines of ONE resolved brief (`creative_brief.resolve`), at most MAX_LINES, in the order they are shown. [] when nothing was understood in a non-default way.
    `enumeration` (A14): the sure reading of what the creator enumerated (common/enumeration.for_prompt), one `noted` line; None: none (the knob off)."""
    loc, o = _loc(locale), dict(options or {})
    fields = (brief or {}).get("fields") if isinstance((brief or {}).get("fields"), dict) else {}
    out: List[Dict[str, Any]] = []
    for name in ("music", "captions", "narration", "sound_effects", "look", "board_scenes", "script_mode", "structure", "voice", "pace", "music_mood", "voice_timbre"):
        f = fields.get(name)
        if not _shown(f):
            continue
        status, reason, source = f.get("status"), f.get("reason"), f.get("source")
        if reason == "captions_needed_no_narration":   # slice 8: "no captions" with no narration: said whether the words or the form asked for it (a video with neither would say nothing)
            out.append(_item("captions.kept_no_narration", name, "not_available", source or "words", _t("captions.kept_no_narration", loc), f.get("evidence")))
            continue
        if source == "form":
            c = f.get("conflict") if isinstance(f.get("conflict"), dict) else None
            got = label(name, f.get("value"), f.get("stance"), loc) if c and c.get("source") == "words" and c.get("evidence") else None
            if got:   # the R396 case: the words asked for something else and the form's choice is used. A form choice nobody contradicted is not echoed (the summary row already shows it)
                out.append(_item(got[0] + ".setting", name, "setting", "form", _t("setting", loc, line=got[1]), c["evidence"]))
            continue
        if status == "not_available":
            code = _REASON_CODE.get(str(reason)) or ({True: "voice.in_settings", False: "voice.unavailable"}[bool(voice_picker)] if reason == "voice_choice_soon" else None)
            if code:
                out.append(_item(code, name, "not_available", "words", _t(code, loc), f["evidence"]))
            continue
        if status not in ("applied", "not_checked") or (name, f.get("stance")) in _DEFAULTS:
            continue
        if name == "board_scenes" and _shown(fields.get("look")) and (fields["look"].get("value"), fields["look"].get("stance")) == ("whiteboard", "refuse"):
            continue   # "No whiteboard" already says it
        got = label(name, f.get("value"), f.get("stance"), loc)
        if got:
            out.append(_item(got[0], name, "noted" if status == "not_checked" else "applied", "words", got[1], f["evidence"]))
    bg = _background(fields, loc)
    if bg:
        out.append(_item(bg[0], "background", "applied", "words", bg[1], bg[2]["evidence"]))
    for name in ("background_colour",):   # the form's Colors against a colour in the words
        f = fields.get(name)
        c = f.get("conflict") if isinstance(f, dict) and isinstance(f.get("conflict"), dict) else None
        if _shown(f) and f.get("source") == "form" and c and c.get("source") == "words" and c.get("evidence"):
            got = label(name, f.get("value"), f.get("stance"), loc)
            if got:
                out.append(_item(got[0] + ".setting", "background", "setting", "form", _t("setting", loc, line=got[1]), c["evidence"]))
    lang = _language(str(prompt or ""), o, app_locale, loc)
    if lang:
        out.append(lang)
    offer = _offer(fields, o, loc)
    if offer:
        out.append(offer)
    en_item = enumeration_item(enumeration, loc) if enumeration else None
    if en_item:
        out.append(en_item)
    order = {n: i for i, n in enumerate(_FIELD_ORDER)}
    canon = sorted(out, key=lambda e: order.get(e["field"], len(order)))
    kept = sorted(canon, key=lambda e: _KIND_PRIORITY[e["kind"]])[:MAX_LINES]   # stable: inside a priority the field order decides
    return sorted(kept, key=lambda e: (_KIND_ORDER[e["kind"]], order.get(e["field"], len(order))))


def lines(prompt: Any, options: Optional[Dict[str, Any]] = None, locale: Any = None, *, app_locale: Optional[str] = None, flags: Optional[Dict[str, bool]] = None,
          voice_picker: bool = True, script: bool = False, enumeration: bool = False) -> List[Dict[str, Any]]:
    """The review's `understood` list for a request: the brief is resolved exactly as Create will resolve it (same words, same reading, same precedence), then worded.
    `script` (slice 7, knob `script_mode_on`): the script-mode line comes from the decision the price was made with (`with_script`), so the brief's own reading of it is left out."""
    from common import creative_brief

    o = dict(options or {})
    own = creative_brief.own_words(prompt)
    brief = creative_brief.resolve(prompt, o, flags=flags)
    if script:
        brief = {**brief, "fields": {k: v for k, v in (brief.get("fields") or {}).items() if k != "script_mode"}}
    wish = None
    if enumeration:   # A14 (knob `enumeration_check_on`): what the creator enumerated
        from common import enumeration as en
        wish = en.for_prompt(prompt)
    return from_brief(brief, locale, options=o, prompt=own, app_locale=app_locale, voice_picker=voice_picker, **({"enumeration": wish} if wish else {}))


# ------------------------------------------------------------------------------------------------ slice 7: script mode (common/script_mode.Decision.view, as the quote returns it)
def _length(seconds: Any, loc: str) -> str:
    s = max(1, int(round(float(seconds or 0))))
    u = _koja.UNITS.get(loc)
    if u:   # "1분 40초", "1分40秒"
        m, r = divmod(s, 60)
        if s < 60:
            return u["s"].format(s=s)
        return (u["min_s"].format(m=m, s=r) if r else u["min"].format(m=m)) if m < 10 else u["min"].format(m=m + (1 if r >= 30 else 0))
    if s < 60:
        return f"{s} s"
    m, r = divmod(s, 60)
    return (f"{m} min {r} s" if r else f"{m} min") if m < 10 else f"{m + (1 if r >= 30 else 0)} min"


def script_line(view: Optional[Dict[str, Any]], locale: Any = None, evidence: Any = None) -> Optional[Dict[str, Any]]:
    """ONE line for the script-mode decision of a request, or None: "Your text, as written (1 min 40 s)" (applied), "Your text is about 14 min; the longest video is 12 min"
    (not available: Create says the same and starts nothing), or the question with its two answers (ask)."""
    if not isinstance(view, dict):
        return None
    loc = _loc(locale)
    mode, source = view.get("mode"), view.get("source")
    src = "words" if source == "words" else "form"
    if mode == "creator_text":
        if view.get("too_long"):
            mx = view.get("max_minutes") or 12
            whole = max(1, -(-int(round(float(view.get("seconds") or 0))) // 60))   # rounded UP: "about 13 min" for 12 min 10 s, never "about 12 min; the longest is 12 min"
            return _item("script.too_long", "script_mode", "not_available", src, _t("script.too_long", loc, length=_koja.UNITS[loc]["min"].format(m=whole) if loc in _koja.UNITS else f"{whole} min", max=f"{float(mx):g}"), evidence,
                         answers=[{"id": "about", "label": _t("script.answer.about", loc), "apply": {"script_mode": "about"}}])   # the one way on (Create refuses the text as written: never cut)
        return _item("script.as_written", "script_mode", "applied", src, _t("script.as_written", loc, length=_length(view.get("seconds"), loc)), evidence if src == "words" else None)
    if mode == "ask":
        return _item("script.ask", "script_mode", "ask", "inferred", _t("script.ask", loc), None,
                     answers=[{"id": "as_written", "label": _t("script.answer.as_written", loc), "apply": {"script_mode": "as_written"}},
                              {"id": "about", "label": _t("script.answer.about", loc), "apply": {"script_mode": "about"}}])
    return None


def with_script(found: Optional[List[Dict[str, Any]]], view: Optional[Dict[str, Any]], locale: Any = None, evidence: Any = None) -> List[Dict[str, Any]]:
    """The review's lines with the script-mode line in its place (it always survives the cap: the creator must see the length rule or the question before paying)."""
    one = script_line(view, locale, evidence)
    rest = [e for e in (found or []) if e.get("field") != "script_mode"]
    if not one:
        return rest
    order = {n: i for i, n in enumerate(_FIELD_ORDER)}
    canon = sorted(rest, key=lambda e: order.get(e["field"], len(order)))
    kept = [one] + sorted(canon, key=lambda e: _KIND_PRIORITY[e["kind"]])[:MAX_LINES - 1]
    return sorted(kept, key=lambda e: (_KIND_ORDER[e["kind"]], order.get(e["field"], len(order))))


# ------------------------------------------------------------------------------------------------ the finished video: "What we did with your request"
def state(record: Optional[List[Dict[str, Any]]]) -> Optional[str]:
    """'adapted' when at least one entry was adapted or not available (the section opens by itself), 'as_asked' otherwise, None for no record."""
    rec = [e for e in (record or []) if isinstance(e, dict)]
    if not rec:
        return None
    return "adapted" if any(e.get("status") in ("adapted", "not_available") for e in rec) else "as_asked"


def title(entry: Dict[str, Any], locale: Any = None) -> str:
    """A short label of what a delivery entry is about, in English or Spanish: the wish as a person would say it ("No music", "Whiteboard look", "Made as a list of 5") for the
    creator's own wishes, else the name of the thing ("Pictures", "Script", "Facts"). '' when there is nothing plain to say."""
    from common import delivery

    loc = _loc(locale)
    field, asked = str(entry.get("field") or ""), str(entry.get("asked") or "").strip()
    if field.startswith("elements."):
        return _t("about.scenes", loc)
    if field == "unmapped":
        return _t("about.unmapped", loc)
    if field in ("facts.unverified", "facts.material"):   # (slice 9: what came from the creator's own material)
        field = "facts"
    if entry.get("source") in ("words", "form", "template", "inferred") and asked:
        refuse = asked.startswith("no ")
        value = (asked[3:] if refuse else asked).replace(" ", "_") if field != "structure" else asked
        if field in ("music", "captions") and asked in ("none", "off"):   # the form's switches (common/delivery.from_request)
            refuse, value = True, field
        if field == "pictures" and asked == "own media only":
            return _t("about.own_media", loc)
        if field == "language":
            from common import lang_names
            code = asked[:2].lower()
            if lang_names.has_voice(code):   # (ko, ja only with the knob `narration_cjk_on`)
                return _t("language.asked", loc, language=_lang_name(code, loc))
        if field == "platform":
            plat = _platforms().get(value)
            if plat:
                return _t("platform.for", loc, platform=plat["label"])
        if field == "aspect":
            value = asked
        got = label(field, value, "refuse" if refuse else "want", loc)
        if got:
            return got[1]
    name = (delivery.FIELD_NAMES.get(field) or {}).get(loc)
    return name or ""
