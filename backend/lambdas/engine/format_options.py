"""The creation options as plain data (docs/CREATE_API.md): what a person may choose, what is ready, and the exact picture size of each format.

Pure Python, no dependencies, safe to import from the API Lambdas as well as from the engine. The geometry itself lives in `engine/frame.py` (`Frame`);
this module is the options layer on top: ids, readiness settings, capabilities and what is stored in a plan or timeline (`frame_dict`).
"""
import os
from typing import Any, Dict, List, Optional, Tuple

from .frame import SHORT_SIDE, Frame

MAX_PHOTOS = 500   # keep equal to common.photo_ids.MAX_PHOTOS (a test checks)

DEFAULT_ASPECT = "16:9"
DEFAULT_RESOLUTION = "1080p"
DEFAULT_PLATFORM = "other"

ASPECTS: List[Dict[str, str]] = [
    {"id": "16:9", "label": "Landscape"},
    {"id": "9:16", "label": "Vertical"},
    {"id": "1:1", "label": "Square"},
    {"id": "4:5", "label": "Portrait"},
]
# credits_multiplier: what a video at this resolution costs relative to the same video at 1080p. R202 (owner, 29 Nov 2026): 4K is priced by its measured cost, not limited:
# it costs 4.6x to 8.3x more to render than 1080p (docs/COST_CAP_AND_FALLBACK_2026-11-29.md section 7, "R202"), so its multiplier is 3 (it was 2). THIS NUMBER IS THE ONLY PLACE the 4K price is
# written: `common.wallet.credits_for_minutes(minutes, resolution)`, the cost thresholds (`engine.costs`), the revenue maths of the owner console, the notes below and what
# capabilities shows to the apps all derive from it. The apps read it from capabilities (`resolutions[].credits_multiplier`); none may hard-code it.
MULTIPLIER_4K = 3
RESOLUTIONS: List[Dict[str, Any]] = [
    {"id": "720p", "label": "720p", "credits_multiplier": 1},
    {"id": "1080p", "label": "1080p", "credits_multiplier": 1},
    {"id": "2160p", "label": "4K", "credits_multiplier": MULTIPLIER_4K, "note": f"4K (2160p) costs {MULTIPLIER_4K}x the credits. Best for YouTube and large screens."},
]
RESOLUTION_4K = "2160p"
PLATFORMS_4K = ("youtube", "other")   # where a 4K file is worth making (owner decision); every other platform publishes at 1080p or lower
# every language the engine can make a video in (engine/voices.READY), each named in itself; READY_LANGUAGES picks which the create form offers
LANGUAGE_LABELS = {"en": "English", "es": "Español", "fr": "Français", "de": "Deutsch", "it": "Italiano", "pt": "Português (Brasil)", "nl": "Nederlands", "pl": "Polski", "fi": "Suomi"}
CJK_LABELS = {"ko": "한국어", "ja": "日本語"}   # knob `narration_cjk_on` (docs/LANGUAGES.md): listed and accepted only while it is on


def _cjk_on() -> bool:
    try:
        from common import lang_names
        return lang_names.cjk_on()
    except Exception:   # noqa: BLE001 - a function without `common`: off
        return False


def language_labels() -> Dict[str, str]:
    """Every language a video can be made in on this run, each named in itself: the nine, and Korean and Japanese while the knob `narration_cjk_on` is on."""
    return {**LANGUAGE_LABELS, **CJK_LABELS} if _cjk_on() else dict(LANGUAGE_LABELS)

# aspect -> (width units, height units); the SHORT side is 720, 1080 or 2160 pixels
_RATIOS: Dict[str, Tuple[int, int]] = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1), "4:5": (4, 5)}
_SHORT = dict(SHORT_SIDE)

# R460: the creator's choice of scene transitions and of the poster frame (docs/CREATE_API.md "Transitions" and "Thumbnail"). Pure data and checks here (the launcher imports this module,
# never the renderer); the pictures are made by engine/transitions.py and engine/poster_frame.py. Absent = today's video: a crossfade everywhere and the automatic poster.
TRANSITIONS: Tuple[str, ...] = ("fade", "dip", "push", "wipe", "mix")
DEFAULT_TRANSITIONS = "fade"
THUMBNAIL_MAX_SCENE = 400       # a scene number of the finished video, counted from 1
THUMBNAIL_MAX_S = 7200.0        # a time in seconds from the start of the finished video


def clean_transitions(value: Any) -> Optional[str]:
    """`transitions` as stored: None for absent, null or the default (`fade`); one of TRANSITIONS otherwise. Raises ValueError on anything else."""
    if value is None or value == DEFAULT_TRANSITIONS:
        return None
    if not isinstance(value, str) or value not in TRANSITIONS:
        raise ValueError("'transitions' must be one of: " + ", ".join(TRANSITIONS))
    return value


def clean_thumbnail(value: Any) -> Optional[Dict[str, Any]]:
    """`thumbnail` as stored: None for absent, null or "auto" (the automatic poster frame); {"scene": n} (the n-th scene of the finished video, from 1) or {"time_s": seconds} otherwise.
    Raises ValueError on anything else (both keys, an unknown key, a number out of range)."""
    if value is None or value == "auto":
        return None
    if not isinstance(value, dict) or len(value) != 1:
        raise ValueError("'thumbnail' must be \"auto\", {\"scene\": n} or {\"time_s\": seconds}")
    (key, v), = value.items()
    if key == "scene" and isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= THUMBNAIL_MAX_SCENE:
        return {"scene": v}
    if key == "time_s" and isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= THUMBNAIL_MAX_S:
        return {"time_s": round(float(v), 3)}
    raise ValueError(f"'thumbnail' must be \"auto\", {{\"scene\": 1..{THUMBNAIL_MAX_SCENE}}} or {{\"time_s\": 0..{THUMBNAIL_MAX_S:g}}}")


LENGTH_PRESETS: List[float] = [0.25, 0.5, 0.75, 1, 2, 3, 5, 8, 12]   # minutes: 15 s, 30 s, 45 s, 1 min ... (the apps show them; credits are the started minutes, minimum 1)
MIN_MINUTES, MAX_MINUTES = 0.25, 12


def _p(id: str, label: str, aspect: str, other: List[str], minutes: float, max_minutes: Optional[float], dur: str) -> Dict[str, Any]:
    _PLATFORM_DUR[id] = dur
    shape = {"16:9": "Landscape", "9:16": "Vertical", "1:1": "Square", "4:5": "Portrait"}[aspect]
    return {"id": id, "label": label, "aspect": aspect, "resolution": "1080p", "recommended_minutes": minutes, "max_minutes": max_minutes, "other_aspects": other,
            "note": f"{shape} {aspect} · 1080p · about {dur}"}


_PLATFORM_DUR: Dict[str, str] = {}   # platform id -> the length text of its note ("3 min"), so the note can be rebuilt in another language


def note_4k(platform: Dict[str, Any]) -> Optional[str]:
    """What the app shows when the person picks 4K for a platform that does not deliver it (None where 4K makes sense)."""
    if platform["id"] in PLATFORMS_4K:
        return None
    return f"{platform['label']} publishes at 1080p or lower; 4K would cost {credits_multiplier(RESOLUTION_4K)}x the credits for no visible gain."


# What each platform is for. The note is shown under the chips; aspect/resolution/recommended_minutes are the RECOMMENDATION (a default in the app), never a restriction.
# max_minutes is the platform's soft limit (for a hint in the app), null when there is none; sources and doubts: docs/CREATE_OPTIONS_FLOW.md.
PLATFORMS: List[Dict[str, Any]] = [
    _p("youtube", "YouTube", "16:9", ["1:1", "4:5"], 3, None, "3 min"),
    _p("shorts", "YouTube Shorts", "9:16", ["1:1"], 0.75, 3, "45 s"),
    _p("tiktok", "TikTok", "9:16", ["1:1"], 0.5, 30, "30 s"),
    _p("reels", "Instagram Reels", "9:16", ["4:5", "1:1"], 0.5, 3, "30 s"),
    _p("instagram_feed", "Instagram feed", "4:5", ["1:1", "9:16", "16:9"], 0.5, None, "30 s"),
    _p("linkedin", "LinkedIn", "4:5", ["1:1", "16:9"], 1, 10, "1 min"),
    _p("x", "X", "16:9", ["1:1", "9:16"], 0.75, 2.33, "45 s"),
    _p("other", "Just a video", "16:9", ["9:16", "1:1", "4:5"], 3, None, "3 min"),
]
# One compact style line per platform for the director (plan.platform_hint)
PLATFORM_STYLE: Dict[str, str] = {
    "youtube": "clear explanation with a strong hook and a steady pace",
    "shorts": "hook in 2 seconds, fast cuts, one idea",
    "tiktok": "hook in 2 seconds, fast cuts, casual tone",
    "reels": "hook in 2 seconds, fast cuts, visual first",
    "instagram_feed": "visual first, short and easy to watch muted, big text, captions on",
    "linkedin": "professional but human tone, the insight first, no hype, captions on (many watch muted)",
    "x": "blunt and punchy, the point in the first sentence, captions on",
}
PLATFORM_IDS = tuple(p["id"] for p in PLATFORMS)
ASPECT_IDS = tuple(a["id"] for a in ASPECTS)
RESOLUTION_IDS = tuple(r["id"] for r in RESOLUTIONS)


def _csv(name: str, default: str) -> List[str]:
    raw = os.environ.get(name)
    raw = default if raw is None or not raw.strip() else raw
    return [x.strip() for x in raw.split(",") if x.strip()]


def ready_aspects() -> List[str]:
    """Server setting READY_ASPECTS (comma list, default 16:9): the formats the layouts are ready for. Unknown ids are ignored."""
    return [a for a in _csv("READY_ASPECTS", DEFAULT_ASPECT) if a in ASPECT_IDS]


def beta_aspects() -> List[str]:
    """Server setting BETA_ASPECTS: ready formats that still use a framed fallback for some scenes."""
    return [a for a in _csv("BETA_ASPECTS", "") if a in ASPECT_IDS]


def ready_resolutions() -> List[str]:
    """Server setting READY_RESOLUTIONS (comma list, default 720p,1080p): the resolutions on offer. 4K is switched on by adding 2160p (docs/FOUR_K.md). Unknown ids are ignored."""
    return [r for r in _csv("READY_RESOLUTIONS", "720p,1080p") if r in RESOLUTION_IDS]


def is_4k(resolution: Optional[str]) -> bool:
    return resolution == RESOLUTION_4K


def credits_multiplier(resolution: Optional[str]) -> int:
    """How many times the credits of a 1080p video a video at this resolution costs (1; 4K: `MULTIPLIER_4K`). Unknown or absent means 1."""
    return next((int(r["credits_multiplier"]) for r in RESOLUTIONS if r["id"] == resolution), 1)


def ready_languages() -> List[str]:
    """Server setting READY_LANGUAGES (comma list, default en,es). Unknown languages are ignored."""
    labels = language_labels()
    out = [x for x in _csv("READY_LANGUAGES", "en,es") if x in labels]
    return out + [x for x in CJK_LABELS if x in labels and x not in out]   # knob on: offered without a second setting (one flip)


def frame_size(aspect: Optional[str] = None, resolution: Optional[str] = None) -> Tuple[int, int]:
    """(width, height) in pixels. The short side is 720, 1080 or 2160; the long side follows the ratio. Unknown or absent values mean 16:9 1080p."""
    f = Frame.parse(aspect if aspect in _RATIOS else None, resolution if resolution in _SHORT else None)
    return f.width, f.height


def orientation(aspect: Optional[str]) -> str:
    return Frame.parse(aspect if aspect in _RATIOS else None).orientation


def frame_dict(aspect: Optional[str] = None, resolution: Optional[str] = None, platform: Optional[str] = None) -> Dict[str, Any]:
    """What is stored in the plan and the timeline (`frame`) so an edit re-renders the video at its own size."""
    aspect = aspect if aspect in _RATIOS else DEFAULT_ASPECT
    resolution = resolution if resolution in _SHORT else DEFAULT_RESOLUTION
    w, h = frame_size(aspect, resolution)
    return {"aspect": aspect, "resolution": resolution, "width": w, "height": h, "orientation": orientation(aspect), "platform": platform if platform in PLATFORM_IDS else DEFAULT_PLATFORM}


def frame_of(doc: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The frame of a stored plan or timeline; documents made before formats existed have none and mean 16:9 1080p."""
    f = (doc or {}).get("frame")
    if isinstance(f, dict):
        return frame_dict(f.get("aspect"), f.get("resolution"), f.get("platform"))
    return frame_dict()


def capabilities(locale: Optional[str] = None) -> Dict[str, Any]:
    """The body of GET /users/{user}/capabilities. `locale` ('es') translates the labels and notes only: ids, numbers and flags never change; English is byte-identical to before."""
    ready, beta = set(ready_aspects()), set(beta_aspects())
    langs = ready_languages()
    body = {
        "aspects": [{"id": a["id"], "label": a["label"], "ready": a["id"] in ready, "beta": a["id"] in ready and a["id"] in beta} for a in ASPECTS],
        # only the resolutions on offer are listed (an older app shows every listed one); each says what it costs and the formats it can be made in
        "resolutions": [{**r, "aspects": [a["id"] for a in ASPECTS if a["id"] in ready]} for r in RESOLUTIONS if r["id"] in ready_resolutions()],
        "platforms": [{**p, "other_aspects": list(p["other_aspects"]), "supports_4k": p["id"] in PLATFORMS_4K, "note_4k": note_4k(p)} for p in PLATFORMS],
        "languages": [{"id": x, "label": language_labels()[x]} for x in langs],
        "lengths": {"min_minutes": MIN_MINUTES, "max_minutes": MAX_MINUTES, "presets": list(LENGTH_PRESETS)},
        "max_photos": MAX_PHOTOS,
        "intake": os.environ.get("INTAKE_ENABLED") == "1",
    }
    from common import prompt_limits   # R407: the request text limit and the paste-to-file threshold, ONE server knob each; the apps read these, the numbers in an app are only a fallback
    body.update(prompt_limits.capabilities())
    if os.environ.get("DECKS_ENABLED") == "1":   # the apps show "make a video from a presentation" only when the server says so
        from common import deck_limits
        body["deck"] = deck_limits.limits()
        body["documents"] = deck_limits.doc_limits()   # R408: texts attached as script or notes (the same switch: the converter reads them)
        from common import web_source   # R475: a pasted link becomes a reference document (docs/WEB_ADDRESS_INPUT.md); the runtime knob `web_address_on` switches it off without a deploy
        if web_source.enabled():
            body["web_address"] = web_source.capabilities()
    return _localized(body, locale)


def _localized(body: Dict[str, Any], locale: Optional[str]) -> Dict[str, Any]:
    from common import i18n
    loc = i18n.normalize(locale) or i18n.DEFAULT
    if loc == "en":
        return body
    for a in body["aspects"]:
        a["label"] = i18n.t(f"cap.aspect.{a['id']}", loc)
    for r in body["resolutions"]:
        if r.get("note"):
            r["note"] = i18n.t(f"cap.resolution.{r['id']}.note", loc, n=r["credits_multiplier"])
    for p in body["platforms"]:
        if p["id"] == "other":
            p["label"] = i18n.t("cap.platform.other", loc)
        p["note"] = i18n.t("cap.platform_note", loc, shape=i18n.t(f"cap.aspect.{p['aspect']}", loc), aspect=p["aspect"], dur=_PLATFORM_DUR[p["id"]])
        if p.get("note_4k"):
            p["note_4k"] = i18n.t("cap.note_4k", loc, platform=p["label"], n=credits_multiplier(RESOLUTION_4K))
    return body
