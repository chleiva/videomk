"""R283 Auto length (docs/AUTO_LENGTH_2026-11-30.md): the length VideoMK recommends for a video, from what is attached and what was asked. Pure: no model, no AWS, no network, USD 0 (owner rule R182).

The person picks "Auto" instead of 5 minutes; the quote and Create turn it into a NUMBER of minutes BEFORE planning, with this one function, and from there on it is exactly as if the person had picked
that number (the planner gets `target_minutes`, the price is the price of that length, nothing about the planner prompt changes).

    seconds = ( photos x PHOTO_S  +  short clips x their screen time  +  long videos x LONG_SHOW_S ) / SHARE        (engine/clip_capacity.SHARE = 0.85: the rest is titles and narration without pictures)
    then: the person's explicit length wins; soft words nudge x0.6 / x1.5; at least 30 s; rounded UP to 5 s (under a minute) or 15 s steps, a hair over a whole minute snaps down (credits are per started minute);
    never above the plan's longest video, 12 minutes or the cap knob; never above what the balance pays (`capped_by`).

Where each constant comes from is in the document (section "The formula"). The knobs (`plans_admin.py config set`): `auto_length_on` (the whole feature), `auto_length_photo_s`, `auto_length_max_minutes`.
"""
import math
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

SHARE = 0.85            # engine.clip_capacity.SHARE = engine.curate.SHARE_FOR_PHOTOS: of a video's seconds, pictures may fill this much; the rest is titles and narration (a test keeps the three equal)
PHOTO_S = 3.0           # seconds a photo is on screen at a natural pace = engine.curate.DENSE_SPP: from 3 s a photo the engine stops squeezing photos into collages and shows them one by one or in short sequences
CLIP_MIN_S, CLIP_SLOT_S = 2.5, 6.0   # a short clip is shown for its own length, at least 2.5 s, up to 6 s (common/vidup.clip_screen_seconds), the whole clip when people speak in it
MOMENT_S = 8.0          # a moment of a long video is about 8 s (the quote's own estimate, quote_api.Facts.assets)
LONG_SHARE = 0.6        # of the moments a long video's digest offers, the story shows about this share (recorded runs: 3 to 9 of 10 offered; docs section 3)
LONG_MIN_MOMENTS = 3
LIGHT_S = 20.0          # common/understand.LIGHT_S: a video up to this long is a short clip, longer ones are understood (digest) and shown as moments
FLOOR_S = 30.0          # the shortest Auto length for a video with media: a story needs a beginning and an end (the first-video sketch and the deck minimum are 30 s too)
MIN_ASKED_S = 15.0      # the shortest length that can be asked (sf_launcher.MIN_MINUTES)
MAX_MINUTES = 12.0      # the product maximum (sf_launcher.MAX_MINUTES)
STEP_SHORT_S, STEP_LONG_S = 5.0, 15.0   # friendly rounding: 5 s steps up to a minute, 15 s steps above
SNAP = 0.04             # a need up to 4 % (and at most SNAP_MAX_S) over a whole minute counts as that minute (the next minute costs a credit; the pace only gets 4 % brisker)
SNAP_MAX_S = 5.0
NUDGE_SHORT, NUDGE_LONG = 0.6, 1.5   # soft words move the length inside this band, never the explicit one
EPS = 1e-9


# ------------------------------------------------------------------------------------------------ the knobs
def enabled(cfg: Optional[Dict[str, Any]] = None) -> bool:
    """The knob `auto_length_on` (default on). Off: capabilities say `lengths.auto: false` and a request that still sends auto gets today's default length (reason `off`)."""
    from common import plans
    cfg = plans.config() if cfg is None else cfg
    return bool(cfg.get("auto_length_on", plans.KNOBS["auto_length_on"][0]))


def photo_seconds(cfg: Optional[Dict[str, Any]] = None) -> float:
    from common import plans
    cfg = plans.config() if cfg is None else cfg
    try:
        return max(1.0, min(10.0, float(cfg.get("auto_length_photo_s", plans.KNOBS["auto_length_photo_s"][0]))))
    except (TypeError, ValueError):
        return PHOTO_S


def max_minutes(cfg: Optional[Dict[str, Any]] = None) -> float:
    from common import plans
    cfg = plans.config() if cfg is None else cfg
    try:
        return max(0.5, min(MAX_MINUTES, float(cfg.get("auto_length_max_minutes", plans.KNOBS["auto_length_max_minutes"][0]))))
    except (TypeError, ValueError):
        return MAX_MINUTES


# ------------------------------------------------------------------------------------------------ the ask (the request text)
def _norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text or "").casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[‐-―\-_/]+", " ", t)   # "2-minute" and "2 minute" are the same
    return re.sub(r"\s+", " ", t).strip()


_NUM_WORDS: Dict[str, float] = {
    "a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30,
    "forty five": 45, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90,
    "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "doce": 12, "quince": 15, "veinte": 20,
    "treinta": 30, "cuarenta y cinco": 45, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "noventa": 90,
}
_NUM = r"(?:\d+(?:[.,]\d+)?|" + "|".join(sorted((re.escape(w) for w in _NUM_WORDS), key=len, reverse=True)) + r")"
_UNIT_S = r"(?:seconds?|secs?|segundos?|segs?|s)"
_UNIT_M = r"(?:minutes?|mins?|minutos?)"
_AMOUNT = re.compile(rf"(?<![\w.,:])(?P<n>{_NUM})\s*(?P<u>{_UNIT_M}|{_UNIT_S})(?:\s+(?P<half>and a half|y medio|y media))?(?![a-z0-9])")
_HALF = re.compile(r"(?<![a-z])(?:half an? (?:minute|min)|half minute|medio minuto|media minuto|medio min)(?![a-z])")
_NOUNS = {"video", "videos", "clip", "teaser", "trailer", "reel", "short", "cut", "edit", "version", "montage", "film", "movie", "story", "summary", "recap", "intro", "slideshow", "explainer",
          "presentation", "resumen", "avance", "corto", "cortometraje", "pelicula", "historia", "montaje", "version", "presentacion", "largo", "long", "length", "duration", "duracion"}
_AFTER_CUES = {"long", "max", "maximum", "maximo", "tops", "o", "or", "aprox", "approx", "aproximadamente", "approximately", "de", "of"}   # "2 minutes long", "2 minutos de duracion" (see _after)
_BEFORE_CUES = {"make", "hazlo", "hazme", "ponlo", "length", "duration", "duracion", "lasting", "last", "lasts", "dure", "dura", "durar", "under", "within", "max", "maximum", "maximo", "about", "around",
                "approximately", "aprox", "aproximadamente", "most", "than", "unos", "unas", "want", "wanted", "need", "quiero", "necesito", "keep", "mantenlo", "less", "menos",
                "aim", "aiming", "target", "targeting", "roughly", "apunta"}   # R557: "Aim for 45 seconds"
_VIDEO_WORDS = {"video", "videos", "reel", "teaser", "clip", "resumen", "trailer", "montaje", "avance"}   # "un video de 90 segundos", "a teaser of 30 seconds"
_SOURCE_DET = {"this", "that", "my", "the", "these", "those", "esta", "este", "estos", "estas", "mi", "mis", "el", "la", "ese", "esa", "our", "nuestro", "nuestra", "your", "su", "tu", "his", "her"}
_SOURCE_AFTER = {"of", "from", "del", "desde"}
_NO_SOURCE_AFTER_DE = {"duracion", "largo"}


_RANGE = re.compile(rf"(?<![\w.,:])(?P<a>\d+(?:[.,]\d+)?)\s+(?:(?:to|or|a|y)\s+)?(?P<b>\d+(?:[.,]\d+)?\s*(?:{_UNIT_M}|{_UNIT_S})(?![a-z0-9]))")


def _upper_of_range(t: str) -> str:
    """R557: "40-45 seconds", "40 to 45 seconds", "1-2 minutes" (the text is normalised first: the dash is a space): the ask is the upper end ("45 seconds"). Only when the first number is the smaller."""
    def one(m: "re.Match[str]") -> str:
        try:
            lo, hi = float(m.group("a").replace(",", ".")), float(re.match(r"\d+(?:[.,]\d+)?", m.group("b")).group(0).replace(",", "."))   # type: ignore[union-attr]
        except (ValueError, AttributeError):
            return m.group(0)
        return m.group("b") if lo < hi else m.group(0)
    return _RANGE.sub(one, t)


def _amount_seconds(m: "re.Match[str]") -> float:
    raw = m.group("n")
    n = float(_NUM_WORDS[raw]) if raw in _NUM_WORDS else float(raw.replace(",", "."))
    unit = m.group("u")
    secs = n * (60.0 if unit.startswith("min") else 1.0)
    if m.group("half") and unit.startswith("min"):
        secs += 30.0
    return secs


def asked_seconds(text: str) -> Optional[float]:
    """The length the request itself asks for, in seconds, or None. Deterministic, English and Spanish ("a 30 second teaser", "make it 2 minutes", "1.5 minutes", "a minute and a half", "un video de 90 segundos",
    "que dure dos minutos", "medio minuto"). A duration that describes the SOURCE ("summarize this 10 minute talk", "my 5 minute video", "30 seconds of footage") is not an ask: the number must follow a
    cue of length ("video of", "make it", "under", "lasting", "duracion") or sit right before a video noun or "long", and must not follow "this", "my", "the" ... or precede "of". First match wins."""
    t = _upper_of_range(_norm(text))
    if not t:
        return None
    toks = t.split(" ")
    for m in _AMOUNT.finditer(t):
        before = t[:m.start()].split(" ")
        before = [b for b in before if b][-3:]
        after = [a for a in t[m.end():].split(" ") if a][:3]
        prev = before[-1] if before else ""
        nxt = after[0] if after else ""
        if m.group("n") == "a" and not m.group("u").startswith("min"):
            continue   # "a minute" is a number, "a s" is not
        if prev in _SOURCE_DET or prev == "half" or nxt in _SOURCE_AFTER:
            continue
        if nxt == "de" and (len(after) < 2 or after[1] not in _NO_SOURCE_AFTER_DE):
            continue
        ok_after = any(a in _NOUNS for a in after[:2]) or nxt in ("long", "max", "maximum", "maximo", "tops") or (nxt in ("or", "o") and after[1:2] and after[1] in ("less", "menos")) \
            or (nxt == "de" and len(after) > 1 and after[1] in _NO_SOURCE_AFTER_DE)
        about_video = len(before) >= 2 and prev in ("de", "of", "en", "is", "es", "que") and before[-2] in _VIDEO_WORDS and not (len(before) >= 3 and before[-3] in _SOURCE_DET)
        ok_before = any(b in _BEFORE_CUES for b in before) or about_video
        if ok_after or ok_before:
            return round(_amount_seconds(m), 3)
    h = _HALF.search(t)
    if h and not (t[:h.start()].split(" ")[-1:] and t[:h.start()].split(" ")[-1] in _SOURCE_DET):
        return 30.0
    return _reader_hint(text)


def _reader_hint(text: Any) -> Optional[float]:
    """R559: the length the brief reader found in the instructions of THIS request (this process has read it: the quote and Create read it just before), when the words above found none ("about a minute
    please", a phrasing the rules miss). Nothing unless the knob `brief_reader_on` made a reading."""
    try:
        from common import brief_reader
        return brief_reader.cached_length(text)
    except Exception:   # noqa: BLE001
        return None


_SHORT = ("short", "quick", "brief", "teaser", "trailer", "snappy", "highlights", "highlight reel", "corto", "corta", "breve", "rapido", "rapida", "avance", "resumido")
_LONG = ("detailed", "in depth", "full story", "thorough", "comprehensive", "complete story", "detallado", "detallada", "completo", "completa", "a fondo", "historia completa", "largo", "larga")
_SHORT_NOT = re.compile(r"\bshort (?:story|stories|film|films|circuit|term|list|hair|cut)\b")


def nudge(text: str) -> Optional[str]:
    """"short" or "long" when the request has soft words that point one way (and only one way), else None. A small list, data above; the explicit length always wins over it."""
    t = " " + _norm(text) + " "
    t_short = _SHORT_NOT.sub(" ", t)
    short = any(f" {w} " in t_short or f" {w}," in t_short or f" {w}." in t_short for w in _SHORT) or any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", t_short) for w in _SHORT)
    long_ = any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", t) for w in _LONG)
    return "short" if short and not long_ else ("long" if long_ and not short else None)


# ------------------------------------------------------------------------------------------------ the formula
def clip_screen_s(duration: float, speech: bool = False) -> float:
    """engine/clip_capacity's screen time of one short clip (vidup.clip_screen_seconds): its own length, 2.5 to 6 s (the whole clip, at most 20 s, when people speak in it)."""
    top = 20.0 if speech else CLIP_SLOT_S
    return round(max(CLIP_MIN_S, min(top, duration if duration > 0 else CLIP_SLOT_S)), 2)


def long_show_s(source_s: float) -> float:
    """Seconds of one LONG video (over LIGHT_S) the finished video shows: the digest offers `moments_cap` moments (quote_api.Facts.assets: 3 at 20 s, 8 at 5 minutes, 12 at 16 minutes), the story
    shows LONG_SHARE of them (at least LONG_MIN_MOMENTS), each MOMENT_S."""
    n = max(3, min(48, int(round(2.5 * (float(source_s) / 60.0) ** 0.5)) + 2))
    return max(LONG_MIN_MOMENTS, int(round(LONG_SHARE * n))) * MOMENT_S


def picture_seconds(photos: int, videos: Sequence[Dict[str, Any]], *, photo_s: float = PHOTO_S, understands: bool = True) -> Tuple[float, int, int, float]:
    """(seconds of pictures the media needs at a natural pace, short clips, long videos, source seconds in total). `videos`: {source_s, used_s, speech, origin} as quote_api.Facts keeps them.
    A library or declared video over LIGHT_S is long only where the server understands long videos (`understands`); else it is a short clip of its first seconds, like today."""
    total = max(0, int(photos)) * photo_s
    clips = longs = 0
    src = 0.0
    for v in videos:
        s = float(v.get("source_s") or 0.0)
        src += s
        if understands and v.get("origin") in ("library", "declared") and s > LIGHT_S + EPS:
            longs += 1
            total += long_show_s(s)
        else:
            clips += 1
            total += clip_screen_s(float(v.get("used_s") or 0.0), bool(str(v.get("speech") or "").strip()))
    return total, clips, longs, src


def friendly_up(seconds: float) -> float:
    """Round UP to a friendly length: 5 s steps up to a minute, 15 s steps above. A need up to SNAP (4 %, at most 5 s) over a whole minute (from 1 minute) snaps DOWN to it."""
    s = max(0.0, float(seconds))
    if s > 60.0 + EPS:
        whole = math.floor(s / 60.0 + EPS) * 60.0
        if 0 < s - whole <= min(SNAP * whole, SNAP_MAX_S) + EPS:
            return whole
    step = STEP_SHORT_S if s <= 60.0 + EPS else STEP_LONG_S
    return float(math.ceil(s / step - EPS) * step)


def steps_down(seconds: float) -> List[float]:
    """The friendly lengths at or below `seconds`, from `seconds` down to FLOOR_S (what the balance search walks)."""
    out: List[float] = []
    s = float(seconds)
    while s >= FLOOR_S - EPS:
        out.append(s)
        s -= STEP_SHORT_S if s <= 60.0 + EPS else STEP_LONG_S
    return out


def recommend(*, photos: int, videos: Sequence[Dict[str, Any]], text: str = "", plan_max_minutes: Optional[float] = None, default_minutes: float = 3.0,
              cfg: Optional[Dict[str, Any]] = None, understands: bool = True, afford: Optional[Callable[[float], Optional[str]]] = None) -> Dict[str, Any]:
    """THE function the quote and Create both call. -> {"minutes", "seconds", "recommended_minutes" (before the plan and balance caps), "reason", "capped_by", "nudge", "asked_seconds",
    "facts": {photos, clips, long_videos, source_seconds, picture_seconds}, "enabled"}.

    reason: "asked" (the request names a length), "media" (the formula), "no_media" (nothing attached, nothing asked: today's default length), "off" (the knob is off: the default length).
    capped_by: None, "plan" (the plan's longest video), "max" (12 minutes), "setting" (the cap knob), "balance" (the balance cannot pay it: the longest length it covers), "price_limit" (above the quote limit).
    `afford(minutes)` -> None when the length can be paid, else "balance" / "price_limit" (the caller prices it with the SAME function as Create)."""
    on = enabled(cfg)
    photos = max(0, int(photos))
    pic, clips, longs, src = picture_seconds(photos, videos, photo_s=photo_seconds(cfg), understands=understands)
    facts = {"photos": photos, "clips": clips, "long_videos": longs, "source_seconds": round(src, 1), "picture_seconds": round(pic, 1)}
    ask = asked_seconds(text)
    soft = None if ask is not None else nudge(text)
    top_knob = max_minutes(cfg)
    limit_s, limit_by = top_knob * 60.0, ("max" if top_knob >= MAX_MINUTES - EPS else "setting")
    if plan_max_minutes is not None and plan_max_minutes * 60.0 <= limit_s + EPS:
        limit_s, limit_by = plan_max_minutes * 60.0, "plan"
    has_media = photos > 0 or bool(videos)
    default_s = float(default_minutes) * 60.0
    if not on:
        reason, rec = "off", default_s
    elif ask is not None:
        reason, rec = "asked", max(MIN_ASKED_S, float(round(ask)))
    elif has_media:
        raw = max(FLOOR_S, pic / SHARE)
        if soft:
            raw = max(FLOOR_S, raw * (NUDGE_SHORT if soft == "short" else NUDGE_LONG))
        reason, rec = "media", friendly_up(raw)
    else:
        reason, rec = "no_media", (friendly_up(max(MIN_ASKED_S, default_s * (NUDGE_SHORT if soft == "short" else NUDGE_LONG))) if soft else default_s)
    final, capped = (limit_s, limit_by) if rec > limit_s + EPS else (rec, None)
    if afford is not None and on:
        why = afford(final / 60.0)
        if why:
            lower = next((c for c in steps_down(final)[1:] if not afford(c / 60.0)), None)
            final, capped = (lower if lower is not None else FLOOR_S), why
    final = max(MIN_ASKED_S, final)
    return {"minutes": round(final / 60.0, 4), "seconds": int(round(final)), "recommended_minutes": round(rec / 60.0, 4), "reason": reason, "capped_by": capped, "nudge": soft,
            "asked_seconds": None if ask is None else int(round(ask)), "facts": facts, "enabled": on}


def for_deck(result: Dict[str, Any], deck_minutes: float, *, plan_max_minutes: Optional[float] = None, afford: Optional[Callable[[float], Optional[str]]] = None) -> Dict[str, Any]:
    """A request with a presentation (deck): the deck already has its own Auto (common/deck_limits.auto_minutes: about 25 s a slide, trivial slides a third, 30 s to 12 minutes), so Auto means THAT length,
    shortened to the plan's longest video and to what the balance pays like any other Auto. An explicit length in the request (reason "asked") still wins and is returned unchanged."""
    if result.get("reason") == "asked":
        return result
    rec = float(deck_minutes) * 60.0
    final, capped = rec, None
    if plan_max_minutes is not None and rec > plan_max_minutes * 60.0 + EPS:
        final, capped = plan_max_minutes * 60.0, "plan"
    if afford is not None:
        why = afford(final / 60.0)
        if why:
            lower = next((c for c in steps_down(final)[1:] if not afford(c / 60.0)), None)
            final, capped = (lower if lower is not None else FLOOR_S), why
    return {**result, "reason": "deck", "minutes": round(final / 60.0, 4), "seconds": int(round(final)), "recommended_minutes": round(rec / 60.0, 4), "capped_by": capped}


def for_recording(result: Optional[Dict[str, Any]], seconds: float) -> Dict[str, Any]:
    """R314, a recording-led video (the request keeps the person's recording as the video: common/edit_intent.resolve): its length is the recording's own, exactly, whatever Auto would recommend for a story made
    from it; it is never rounded, shortened to a plan or to a balance here (a recording cannot be shortened in slice 1: the plan and the balance are checked like for a length the person chose). `result`: the Auto
    result it replaces (its facts are kept), or None."""
    s = round(float(seconds), 2)
    base = dict(result or {})
    return {**base, "enabled": base.get("enabled", True), "reason": "recording", "minutes": round(s / 60.0, 4), "seconds": int(math.ceil(s - EPS)), "recommended_minutes": round(s / 60.0, 4), "capped_by": None, "nudge": None,
            "asked_seconds": None}


def for_script(result: Optional[Dict[str, Any]], seconds: float) -> Dict[str, Any]:
    """Slice 7 (docs/SCRIPT_MODE.md): the creator's own text narrated as written: the length is the text's speaking time, whatever Auto would recommend; like a recording it is not
    shortened to a plan or a balance here (the text is never cut): the plan's limit and the balance are checked as for a length the person chose."""
    return {**for_recording(result, seconds), "reason": "script"}
