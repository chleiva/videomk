"""R476 / R477 (delivery plan W2.1, W2.2): the Voice picker and the Music picker of Create. Typed request fields, their capabilities answer, and how a choice is honoured
in the plan. Pure: no model, no AWS, no network, no engine import (the capabilities and request-check functions ship `common` only). Design: docs/VOICE_MUSIC_PICKER.md.

Request fields (all optional; absent or "auto" stores nothing, so a request that chooses nothing is stored and planned exactly as before):
    voice        a voice id of the offered set (`VOICES`): the narrator of the video speaks with it
    music_mood   a mood id (`MOODS`): the music is chosen among the tracks of that mood
    music_track  a track id of the library (`music_picker_data.TRACKS`): that track plays, no music call is made
`music: "off"` (R363, common/music_choice.py) wins over both: no music at all.

A picker choice is a FORM choice: it beats the words of the request (common/creative_brief.py: form > words), and only a non-default value is a choice.

The offered voices are a small balanced set per narration language (two or three: the default woman, a man where Polly has one, one other accent or timbre), all of them
voices of the catalogue (engine/voices.py; tests/test_sound_picker.py checks every id, gender and accent against it). A language with fewer than two voices offers no picker
(Finnish has one generative voice): the row stays "Chosen for you". Dutch and Polish have only women's voices in Polly's generative engine.

The moods are DERIVED from the library's own tags (`mood` of each track in music/catalog.json): every tag of the catalogue belongs to exactly one mood (`MOOD_TAGS`), and a
track's mood is the mood of its first tag. A tag the table does not know fails the test, so a new track is classified when it is added, never silently dropped.

Previews are static files shipped with the apps (frontend/public/previews/, built by backend/scripts/sound_previews.py): no API call per view, no cost per view.
"""
from typing import Any, Dict, List, Optional, Sequence, Tuple

from common import i18n
from common import music_picker_data

KNOB = "sound_picker_on"   # common/plans.py: true by default; false hides the pickers in the capabilities (the typed fields stay accepted, so an open app keeps working)
AUTO = "auto"
# ---- AI flow slice 8 (docs/NARRATION_PACE.md): two more typed choices, each behind its own knob (common/plans.py, OFF by default; they also travel as `ai` knobs to the plan step)
NONE = "none"                       # `voice: "none"`: NO narration (music and pictures only, the captions carry the words; owner decision 5: the same credit price at launch)
NARRATION_KNOB = "narration_off_on"
PACE_KNOB = "pace_on"
PACES = ("slower", "normal", "faster")   # `pace`: the speaking speed, three steps; "normal" (and absent) stores nothing
# The real speed change of a pace step (owner decision 4: a narrow band, about plus or minus 15 %): the speech is TIME-STRETCHED after synthesis (pitch kept, engine/audio.change_tempo),
# and every duration, word time, caption and length fit downstream is measured on the stretched audio. Polly's own `<prosody rate>` is NOT used: on the generative engine it moves in
# steps (85 % gave +29 % longer, 90 % nothing, 115 % 21 % shorter; measured 30 Nov 2026, engine/voices.REUSE_RATES), so it cannot give a band of 15 %.
TEMPO = {"slower": round(1 / 1.15, 4), "faster": 1.15}

# language -> the offered voices, in the order shown: (id, gender, locale). The first is the stage default for most viewers.
VOICES: Dict[str, Tuple[Tuple[str, str, str], ...]] = {
    "en": (("Ruth", "female", "en-US"), ("Matthew", "male", "en-US"), ("Amy", "female", "en-GB")),
    "es": (("Lupe", "female", "es-US"), ("Carlos", "male", "es-US"), ("Sergio", "male", "es-ES"), ("Lucia", "female", "es-ES")),   # Lucia since 4 Dec 2026 (owner: more Spain voices)
    "fr": (("Ambre", "female", "fr-FR"), ("Florian", "male", "fr-FR"), ("Gabrielle", "female", "fr-CA")),
    "de": (("Vicki", "female", "de-DE"), ("Lennart", "male", "de-DE"), ("Hannah", "female", "de-AT")),
    "it": (("Beatrice", "female", "it-IT"), ("Lorenzo", "male", "it-IT")),
    "pt": (("Camila", "female", "pt-BR"), ("Leo", "male", "pt-BR"), ("Carolina", "female", "pt-BR")),
    "nl": (("Lisa", "female", "nl-BE"), ("Laura", "female", "nl-NL")),     # Polly has no Dutch man in the generative engine
    "pl": (("Ola", "female", "pl-PL"), ("Ewa", "female", "pl-PL")),        # nor a Polish man
    "fi": (),                                                              # one voice (Suvi): nothing to choose, the picker hides itself
    # 4 Dec 2026 (owner order), offered only while the knob `narration_cjk_on` is on (`offered`): Korean at its best engine (generative), Japanese at its best (neural: Polly has no
    # generative or long-form Japanese)
    "ko": (("Seoyeon", "female", "ko-KR"), ("Hyunduk", "male", "ko-KR")),
    "ja": (("Kazuha", "female", "ja-JP"), ("Takumi", "male", "ja-JP"), ("Tomoko", "female", "ja-JP")),
}
CJK_LANGS = ("ko", "ja")
# 4 Dec 2026 (owner order: Polly's best voices; lead decision: Studio voices are OPT-IN ONLY), the offered set while the knob `voice_longform_on` is on: the set of before,
# in the same order with the same default first, and the Studio voices (long-form ONLY in Polly) added LAST, so the default selection is never one of them. English: + Gregory
# (man, US). Spain: + Alba and Raul. Every other language has no long-form voice: its set is unchanged. Picking one adds the "Long-form narrator voice" quote line.
LONGFORM_VOICES: Dict[str, Tuple[Tuple[str, str, str], ...]] = {
    "en": (("Ruth", "female", "en-US"), ("Matthew", "male", "en-US"), ("Amy", "female", "en-GB"), ("Gregory", "male", "en-US")),
    "es": (("Lupe", "female", "es-US"), ("Carlos", "male", "es-US"), ("Sergio", "male", "es-ES"), ("Lucia", "female", "es-ES"), ("Alba", "female", "es-ES"), ("Raul", "male", "es-ES")),
}
LONGFORM_IDS = frozenset({"Gregory", "Patrick", "Alba", "Raul"})   # the Studio voices: long-form ONLY in Polly (describe-voices, us-east-1, 4 Dec 2026); Ruth and Danielle always speak generative
MIN_VOICES = 2   # fewer offered voices than this: no picker for the language
VOICE_IDS: Dict[str, Tuple[str, str, str]] = {v[0]: (lang, v[1], v[2]) for lang, vs in list(VOICES.items()) + list(LONGFORM_VOICES.items()) for v in vs}   # id -> (language, gender, locale)

# What one preview says (about 80 characters, the voice says its own name). backend/scripts/sound_previews.py makes ONE file per offered voice from these.
SAMPLE_TEXT: Dict[str, str] = {
    "en": "Hi, I'm {name}. This is how your video will sound when I tell your story.",
    "es": "Hola, soy {name}. Así sonará tu video cuando yo cuente tu historia.",
    "fr": "Bonjour, je suis {name}. Voici comment sonnera votre vidéo quand je raconterai votre histoire.",
    "de": "Hallo, ich bin {name}. So klingt dein Video, wenn ich deine Geschichte erzähle.",
    "it": "Ciao, sono {name}. Ecco come suonerà il tuo video quando racconterò la tua storia.",
    "pt": "Olá, eu sou {name}. É assim que o seu vídeo vai soar quando eu contar a sua história.",
    "nl": "Hallo, ik ben {name}. Zo klinkt je video wanneer ik jouw verhaal vertel.",
    "pl": "Cześć, jestem {name}. Tak będzie brzmieć twój film, gdy opowiem twoją historię.",
    "ko": "안녕하세요, 저는 {name}입니다. 제가 당신의 이야기를 들려드리면 영상이 이렇게 들립니다.",
    "ja": "こんにちは、{name}です。私があなたの物語を語ると、動画はこんなふうに聞こえます。",
}
# how a voice says its own name in a language that does not write it in Latin letters (the preview text only)
SAMPLE_NAME: Dict[str, str] = {"Seoyeon": "서연", "Hyunduk": "현덕", "Kazuha": "カズハ", "Takumi": "タクミ", "Tomoko": "トモコ", "Raul": "Raúl", "Lucia": "Lucía"}


def sample_text(language: str, voice: str) -> str:
    """What the preview of `voice` says (the voice says its own name)."""
    return SAMPLE_TEXT[language].format(name=SAMPLE_NAME.get(voice, voice))

# mood -> the library tags it gathers. Every tag of the catalogue is in exactly one mood.
MOOD_TAGS: Dict[str, Tuple[str, ...]] = {
    "calm": ("calm", "still", "serene", "gentle", "wonder", "reflective", "focused", "steady", "elegant", "clever"),
    "warm": ("relaxed", "chill", "warm", "human", "romantic", "organic", "emotional", "thoughtful", "nostalgic", "sophisticated"),
    "upbeat": ("upbeat", "positive", "playful", "light", "fun", "funny", "groovy", "joyful", "jaunty", "fresh", "adventurous", "rhythmic"),
    "inspiring": ("uplifting", "motivating", "inspiring", "hopeful", "curious", "awe"),
    "dramatic": ("tense", "epic", "urgent", "intense", "mysterious", "dark", "serious", "smoky", "informative"),
    "modern": ("modern", "clean", "energetic", "driving", "bold", "urban", "confident", "retro", "futuristic"),
}
MOODS: Tuple[str, ...] = tuple(MOOD_TAGS)
_TAG_MOOD: Dict[str, str] = {tag: mood for mood, tags in MOOD_TAGS.items() for tag in tags}
TRACKS: Tuple[Dict[str, Any], ...] = tuple(music_picker_data.TRACKS)
TRACK_IDS = frozenset(t["id"] for t in TRACKS)

VOICE_PREVIEW = "voice/{language}/{id}.mp3"   # under the apps' bundled `previews/` folder
MUSIC_PREVIEW = "music/{id}.mp3"


class Invalid(ValueError):
    """A bad `voice`, `music_mood` or `music_track` value (a 400 with what is allowed)."""


def mood_of(track: Any) -> Optional[str]:
    """The mood of a library track: the mood of its first known tag (None for a track with no known tag)."""
    tags = track.get("mood") if isinstance(track, dict) else None
    for tag in tags if isinstance(tags, (list, tuple)) else ():
        m = _TAG_MOOD.get(str(tag).lower())
        if m:
            return m
    return None


def _flags(cfg: Any = None) -> Tuple[bool, bool]:
    """(voice_longform_on, narration_cjk_on) for this request: from `cfg` when given (the capabilities), else the engine's switches set for the request (common/lang_names.use)
    or the run's `ai` knobs. Both OFF when nothing can be read."""
    if isinstance(cfg, dict):
        return cfg.get("voice_longform_on") is True, cfg.get("narration_cjk_on") is True
    try:
        from engine import voices
        return bool(voices.longform_on()), bool(voices.cjk_on())
    except Exception:   # noqa: BLE001 - the request-check function ships `common` only
        pass
    try:
        from common import ai_knobs, lang_names
        return ai_knobs.on("voice_longform_on"), bool(lang_names.cjk_on())
    except Exception:   # noqa: BLE001
        return False, False


def offered(language: Any, cfg: Any = None) -> Tuple[Tuple[str, str, str], ...]:
    """The voices the picker offers for a narration language: () when the language has fewer than MIN_VOICES (the picker hides itself). Korean and Japanese only while the knob
    `narration_cjk_on` is on; the long-form set (`LONGFORM_VOICES`) while `voice_longform_on` is on. With both off: exactly the set of before (plus Lucia for Spanish)."""
    lang = str(language or "")[:2].lower()
    longform, cjk = _flags(cfg)
    if lang in CJK_LANGS and not cjk:
        return ()
    vs = LONGFORM_VOICES[lang] if longform and lang in LONGFORM_VOICES else VOICES.get(lang, ())
    return vs if len(vs) >= MIN_VOICES else ()


def _pickable(voice: str) -> bool:
    """A voice a request may name: one offered now, or one of the set offered with both knobs off (an app that read the capabilities before a knob changed keeps working);
    Korean and Japanese voices only while `narration_cjk_on` is on, the long-form-only voices only while `voice_longform_on` is on."""
    lang = VOICE_IDS[voice][0]
    if any(x[0] == voice for x in offered(lang)):
        return True
    return lang not in CJK_LANGS and len(VOICES.get(lang, ())) >= MIN_VOICES and any(x[0] == voice for x in VOICES.get(lang, ()))


def every_offered(language: Any) -> Tuple[Tuple[str, str, str], ...]:
    """Every voice the picker can offer for a language with any knob (the previews the apps bundle: backend/scripts/sound_previews.py)."""
    lang = str(language or "")[:2].lower()
    out = list(VOICES.get(lang, ()))
    out += [v for v in LONGFORM_VOICES.get(lang, ()) if v not in out]
    return tuple(out) if len(out) >= MIN_VOICES else ()


def enabled(cfg: Any = None) -> bool:
    if cfg is None:
        from common import plans
        cfg = plans.config()
    return cfg.get(KNOB, True) is not False


_forced: Optional[Dict[str, bool]] = None


def use(cfg: Any) -> None:
    """Slice 8: the request-side functions (review, quote, Create) say which of the two knobs are on for this request (the plans config); None hands the answer back to the run's
    `ai` knobs (the plan step). Called beside `creative_brief.use`: a warm function never keeps the last request's answer."""
    global _forced
    _forced = None if cfg is None else {k: (cfg or {}).get(k) is True for k in (NARRATION_KNOB, PACE_KNOB)}


def knob(name: str) -> bool:
    """`narration_off_on` / `pace_on` for this request (OFF by default everywhere)."""
    if _forced is not None:
        return bool(_forced.get(name))
    from common import ai_knobs
    return ai_knobs.on(name)


# ================================================================================================ the typed fields
def parse(body: Any) -> Dict[str, Any]:
    """The picker choices of a request: {"voice": id}, {"music_mood": id}, {"music_track": id}, any of them, or {}. "auto" and absent store nothing. With `music: "off"` a mood or
    a track is dropped (Off wins: the person switched the music off after choosing). Raises `Invalid`."""
    if not isinstance(body, dict):
        return {}
    out: Dict[str, Any] = {}
    v = body.get("voice")
    if v == NONE:   # slice 8: "No narration", the last item of the voice list (offered only while `narration_off_on` is on; the resolver says "not possible yet" otherwise)
        out["voice"] = NONE
        v = None
    p = body.get("pace")
    if p is not None and p != "normal":
        if not isinstance(p, str) or p not in PACES:
            raise Invalid("'pace' must be one of: " + ", ".join(PACES))
        out["pace"] = p
    if v is not None and v != AUTO:
        if not isinstance(v, str) or v not in VOICE_IDS or not _pickable(v):
            raise Invalid("'voice' must be 'auto' or one of: " + ", ".join(i for lang in VOICES for i, _, _ in offered(lang)))
        out["voice"] = v
    mood, track = body.get("music_mood"), body.get("music_track")
    if mood is not None and mood != AUTO and (not isinstance(mood, str) or mood not in MOODS):
        raise Invalid("'music_mood' must be 'auto' or one of: " + ", ".join(MOODS))
    if track is not None and track != AUTO and (not isinstance(track, str) or track not in TRACK_IDS):
        raise Invalid("'music_track' must be 'auto' or a track id of the music library")
    if body.get("music") != "off":
        if isinstance(mood, str) and mood != AUTO:
            out["music_mood"] = mood
        if isinstance(track, str) and track != AUTO:
            out["music_track"] = track
    return out


def chosen(options: Any) -> Dict[str, str]:
    """The picker choices in a request or an event, cleaned ({} for none). Never raises (the plan step reads a stored request)."""
    o = options if isinstance(options, dict) else {}
    out: Dict[str, str] = {}
    if isinstance(o.get("voice"), str) and (o["voice"] in VOICE_IDS or o["voice"] == NONE):
        out["voice"] = o["voice"]
    if o.get("pace") in ("slower", "faster"):
        out["pace"] = o["pace"]
    if o.get("music") != "off":
        if isinstance(o.get("music_mood"), str) and o["music_mood"] in MOODS:
            out["music_mood"] = o["music_mood"]
        if isinstance(o.get("music_track"), str) and o["music_track"] in TRACK_IDS:
            out["music_track"] = o["music_track"]
    return out


# ================================================================================================ capabilities
_REGION_OF = {"en-US": "us", "en-GB": "gb", "es-US": "latam", "es-ES": "es", "fr-FR": "fr", "fr-CA": "ca", "de-DE": "de", "de-AT": "at", "it-IT": "it", "pt-BR": "br",
              "nl-BE": "be", "nl-NL": "nl", "pl-PL": "pl", "ko-KR": "kr", "ja-JP": "jp"}


def voice_label(gender: str, locale: str, loc: str) -> str:
    """'Woman · United States': what tells two voices apart before listening."""
    return i18n.t(f"cap.voice.gender.{gender}", loc) + " · " + i18n.t(f"cap.voice.region.{_REGION_OF.get(locale, 'us')}", loc)


def track_title(track_id: Any) -> str:
    return next((t["title"] for t in TRACKS if t["id"] == track_id), str(track_id or ""))


def studio_credits_per_minute(cfg: Any) -> int:
    """What picking a Studio voice adds per started minute, in the APP's credits (the quote's own number: quote_api.longform_ref x scale / 10, rounded up, for one minute)."""
    import math
    from common import plans
    c = cfg or {}
    per_ref = float(c.get("longform_credits_per_minute", plans.KNOBS["longform_credits_per_minute"][0]))
    try:
        scale = int(plans.credit_scale(c) or 1)
    except Exception:   # noqa: BLE001
        scale = 1
    return max(1, int(math.ceil(per_ref * scale / 10.0 - 1e-9)))


def _studio_tag(loc: str, cfg: Any) -> Dict[str, Any]:
    """The keys a Studio (long-form) voice carries in `by_language`: `engine`, the badge "Studio quality" and the price in the row ("+1 credit per minute")."""
    n = studio_credits_per_minute(cfg)
    return {"engine": "long-form", "badge": i18n.t("cap.voice.studio", loc), "price_note": i18n.t("cap.voice.studio_price", loc, count=n), "extra_credits_per_minute": n}


def capabilities(loc: str, cfg: Any = None) -> Dict[str, Dict[str, Any]]:
    """What is ADDED to `capabilities.voice` and `capabilities.music` (common/music_choice.py owns the two objects): the offered voices by narration language, the moods and
    the tracks, each with the path of its bundled preview. {} for both while the knob is off: the rows stay "Chosen for you" and Auto / Off."""
    if cfg is None:
        from common import plans
        cfg = plans.config()
    if not enabled(cfg):
        return {"voice": {}, "music": {}}
    longform, _cjk = _flags(cfg)
    studio = _studio_tag(loc, cfg) if longform else {}
    by_language = {lang: [{"id": vid, "name": vid, "gender": gender, "locale": locale, "label": voice_label(gender, locale, loc),
                           "preview": VOICE_PREVIEW.format(language=lang, id=vid), **(studio if vid in LONGFORM_IDS else {})}
                           for vid, gender, locale in offered(lang, cfg)]
                   for lang in VOICES if offered(lang, cfg)}
    from common import lang_names
    no_picker = {lang: {"reason": "single_voice"} for lang in lang_names.READY if not offered(lang, cfg)}   # R493: said, not only left out: a narration language with one voice has nothing to choose
    moods = [{"id": AUTO, "label": i18n.t("cap.music.mood.auto", loc)}] + [{"id": m, "label": i18n.t(f"cap.music.mood.{m}", loc)} for m in MOODS if any(t["mood"] == m for t in TRACKS)]
    tracks = [{"id": t["id"], "title": t["title"], "mood": t["mood"], "preview": MUSIC_PREVIEW.format(id=t["id"])} for t in TRACKS]
    return {
        "voice": {"param": "voice", "default": AUTO, "auto_label": i18n.t("cap.voice.auto", loc), "by_language": by_language, "hint": i18n.t("cap.voice.hint", loc),
                  "min_voices": MIN_VOICES, "no_picker": no_picker,
                  # slice 8 (docs/NARRATION_PACE.md): each key only while its knob is on (absent: the app shows exactly what it showed before)
                  **({"no_narration": {"id": NONE, "label": i18n.t("cap.voice.none", loc), "note": i18n.t("cap.voice.none_note", loc)}} if (cfg or {}).get(NARRATION_KNOB) is True else {}),
                  **({"pace": {"param": "pace", "default": "normal", "title": i18n.t("cap.voice.pace", loc),
                               "options": [{"id": p, "label": i18n.t(f"cap.voice.pace.{p}", loc)} for p in PACES]}} if (cfg or {}).get(PACE_KNOB) is True else {})},
        "music": {"moods": {"param": "music_mood", "default": AUTO, "title": i18n.t("cap.music.mood.title", loc), "options": moods},
                  "tracks": {"param": "music_track", "default": AUTO, "title": i18n.t("cap.music.track.title", loc), "auto_label": i18n.t("cap.music.track.auto", loc), "options": tracks}},
    }


# ================================================================================================ the plan step: music
def narrow(catalog: Sequence[Dict[str, Any]], options: Any) -> Dict[str, Any]:
    """What the plan step does with the library for this request: {"catalog": the tracks the music choice may pick from, "track": the forced track id or None,
    "missed": None | "track" | "mood"}.
      * a chosen track that is in the library: it plays (`track`), and the catalogue handed on is EMPTY, so no music call is made;
      * a chosen track that is not in the library any more: its mood decides (the track's own mood, or the chosen mood), `missed: "track"`;
      * a chosen mood: only the tracks of that mood; a mood with no track left: the whole library, `missed: "mood"`;
      * nothing chosen: the library as it is (exactly as before)."""
    tracks = list(catalog or [])
    c = chosen(options)
    out: Dict[str, Any] = {"catalog": tracks, "track": None, "missed": None}
    if not tracks or not c.get("music_track") and not c.get("music_mood"):
        return out
    mood = c.get("music_mood")
    if c.get("music_track"):
        if any(t.get("id") == c["music_track"] for t in tracks):
            return {"catalog": [], "track": c["music_track"], "missed": None}
        out["missed"] = "track"
        mood = next((t["mood"] for t in TRACKS if t["id"] == c["music_track"]), mood)
    in_mood = [t for t in tracks if mood_of(t) == mood] if mood else []
    if in_mood:
        out["catalog"] = in_mood
    elif not out["missed"]:
        out["missed"] = "mood"
    return out


def settle_music(plan: Dict[str, Any], options: Any, picked: Dict[str, Any], catalog: Sequence[Dict[str, Any]]) -> None:
    """After the plan is made: a forced track is written into the plan (with its beat grid when the library has one, so the dynamic mode loops on the beat), and the plan
    remembers what was asked and what it got (`plan.music_choice`), for the delivery record and for a later version of the video. Nothing chosen: nothing is written."""
    c = chosen(options)
    if not c.get("music_track") and not c.get("music_mood"):
        return
    if picked.get("track"):
        entry = next((t for t in catalog or [] if t.get("id") == picked["track"]), {})
        grid = {k: entry[k] for k in ("beats", "downbeats") if entry.get(k)}
        plan["music"] = {"track": picked["track"], **({"grid": grid} if grid.get("beats") else {})}
        plan.pop("music_mode", None)
    got = (plan.get("music") or {}).get("track") if isinstance(plan.get("music"), dict) else None
    rec: Dict[str, Any] = {k: c[k] for k in ("music_mood", "music_track") if k in c}
    rec["track"] = got
    if picked.get("missed") or not got or (c.get("music_track") and got != c["music_track"]):
        rec["status"] = "adapted"
        rec["reason"] = "music_track_unavailable" if c.get("music_track") else "music_mood_unavailable"
    else:
        rec["status"] = "applied"
    plan["music_choice"] = rec


# ================================================================================================ the plan step: voice
def settle_voice(plan: Dict[str, Any], options: Any, language: str, *, safe_voice: Any, language_of: Any, speaker_language: Any = None) -> Optional[Dict[str, Any]]:
    """The chosen voice becomes the narrator's voice of the plan. `safe_voice(voice, language, taken)` and `language_of(voice)` are the engine's (engine/voices.py), handed in
    so this module stays free of the engine. Returns the record written to `plan.voice_choice` (None: nothing chosen).
      * the narrator (or the only speaker) takes the voice; another speaker who had it gets the narrator's earlier voice, so two speakers never share by this choice;
      * a voice of another language than the video's: the closest voice of the video's language (the same gender where the language has one) speaks, `adapted`;
      * a conversation between characters with no narrator: every character keeps its own voice, `adapted` (the choice is the narrator's)."""
    c = chosen(options)
    if not c.get("voice") or c["voice"] == NONE or (plan.get("tts") or {}).get("provider", "polly") != "polly":
        return None
    asked = c["voice"]
    cast = plan.get("voices") if isinstance(plan.get("voices"), dict) else {}
    speaker = "narrator" if "narrator" in cast or not cast else (next(iter(cast)) if len(cast) == 1 else None)
    if speaker is None:
        rec = {"asked": asked, "voice": None, "status": "adapted", "reason": "voice_conversation"}
        plan["voice_choice"] = rec
        return rec
    lang = (speaker_language(speaker) if speaker_language else None) or language
    others = [v for k, v in cast.items() if k != speaker]
    voice = asked if language_of(asked) == lang else safe_voice(asked, lang, [v for v in others])
    before = cast.get(speaker)
    cast = dict(cast)
    for k, v in cast.items():
        if k != speaker and v == voice and before and before != voice:
            cast[k] = before   # the two swap: never two speakers on one voice because of this choice
    cast[speaker] = voice
    plan["voices"] = cast
    if speaker == "narrator" or len(cast) == 1:
        plan.setdefault("tts", {})["voice"] = voice
    rec = {"asked": asked, "voice": voice, "speaker": speaker, "status": "applied" if voice == asked else "adapted", **({} if voice == asked else {"reason": "voice_other_language"})}
    plan["voice_choice"] = rec
    return rec


def settle_voice_wish(plan: Dict[str, Any], wish: Any, language: str, *, resolve: Any, language_of: Any) -> Optional[Dict[str, Any]]:
    """Slice 8: a voice asked for in WORDS ({"gender": female | male, "locale": "en-GB"}; only attributes the catalogue has) becomes the narrator's voice. `resolve(want, taken)`
    is the engine's resolver (engine/voices.resolve for the video's language and region: the closest voice there is, and a note when the wish could not be met), handed in so this
    module stays free of the engine. The words lose to a voice chosen in the form (the caller does not call this then). -> the record written to `plan.voice_choice`."""
    w = wish if isinstance(wish, dict) else {}
    want = {k: w[k] for k in ("gender", "locale") if isinstance(w.get(k), str) and w[k]}
    if not want or (plan.get("tts") or {}).get("provider", "polly") != "polly":
        return None
    cast = plan.get("voices") if isinstance(plan.get("voices"), dict) else {}
    speaker = "narrator" if "narrator" in cast or not cast else (next(iter(cast)) if len(cast) == 1 else None)
    asked = ", ".join(want[k] for k in ("gender", "locale") if k in want)
    if speaker is None:
        rec = {"asked": asked, "voice": None, "status": "adapted", "reason": "voice_conversation", "source": "words"}
        plan["voice_choice"] = rec
        return rec
    others = [v for k, v in cast.items() if k != speaker]
    voice, note = resolve({"gender": want.get("gender") or "", "accent": want.get("locale") or ""}, others)
    before = cast.get(speaker)
    cast = dict(cast)
    for k, v in cast.items():
        if k != speaker and v == voice and before and before != voice:
            cast[k] = before
    cast[speaker] = voice
    plan["voices"] = cast
    if speaker == "narrator" or len(cast) == 1:
        plan.setdefault("tts", {})["voice"] = voice
    rec = {"asked": asked, "voice": voice, "speaker": speaker, "source": "words", "status": "adapted" if note else "applied", **({"reason": "voice_closest", "note": str(note)[:160]} if note else {})}
    plan["voice_choice"] = rec
    return rec


# ================================================================================================ the delivery record lines (common/delivery.py)
def delivery(options: Any, plan: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One line per picker choice: what was asked in the form and what the video got (`applied`, or `adapted` with the reason). [] when nothing was chosen."""
    c, plan = chosen(options), plan or {}
    out: List[Dict[str, Any]] = []
    if c.get("voice") and c["voice"] != NONE:
        rec = plan.get("voice_choice") if isinstance(plan.get("voice_choice"), dict) else {}
        e = {"field": "voice", "status": rec.get("status") or "adapted", "asked": c["voice"], "source": "form"}
        if rec.get("voice"):
            e["delivered"] = rec["voice"]
        if e["status"] != "applied":
            e["reason"] = rec.get("reason") or "voice_closest"
        out.append(e)
    words = (options or {}).get("sound_words") if isinstance(options, dict) and isinstance((options or {}).get("sound_words"), list) else []
    if c.get("voice") == NONE:   # slice 8: no narration (the form's last voice item, or the words)
        e = {"field": "narration", "status": "applied" if plan.get("narration") == "none" else "adapted", "asked": "none", "source": "words" if "narration" in words else "form",
             "delivered": "none" if plan.get("narration") == "none" else "narrator"}
        if e["status"] != "applied":
            e["reason"] = "narration_kept"
        out.append(e)
    if c.get("pace"):   # slice 8: Pace
        got = (plan.get("pace_choice") or {}).get("pace") if isinstance(plan.get("pace_choice"), dict) else None
        e = {"field": "pace", "status": "applied" if got == c["pace"] else "adapted", "asked": c["pace"], "source": "words" if "pace" in words else "form", "delivered": got or "normal"}
        if e["status"] != "applied":
            e["reason"] = "pace_not_applied"
        out.append(e)
    if (c.get("music_track") or c.get("music_mood")) and "music_mood" not in words:
        rec = plan.get("music_choice") if isinstance(plan.get("music_choice"), dict) else {}
        asked = track_title(c["music_track"]) if c.get("music_track") else c["music_mood"]
        e = {"field": "music", "status": rec.get("status") or "adapted", "asked": asked, "source": "form", "delivered": track_title(rec["track"]) if rec.get("track") else "none"}
        if e["status"] != "applied":
            e["reason"] = rec.get("reason") or ("music_track_unavailable" if c.get("music_track") else "music_mood_unavailable")
        out.append(e)
    return out
