"""R426 (docs/STYLE_ROW_R426.md, plan: docs/VISUAL_QUALITY_R423.md section 3): the VISUAL STYLE of a no-upload video. Pure data and pure functions: no model, no AWS, no canvas, no clock.

    visual_style  auto | editorial | documentary | social        (the typed request field; common/style_choice.py)

`resolve` turns the request into the style a video is made with (or "" = today's look, byte for byte):
  * the person's own choice (editorial | documentary | social) is never changed;
  * `auto` (or no field) is decided here, on the server, from the aspect, the platform, the length and the content type of the request: SOCIAL only for a 9:16 short-form video
    (a short or a minute and less, or the shorts / tiktok / reels platforms), EDITORIAL for LinkedIn / X and for the content types that are news, finance, health, business, biography,
    comparison, deck-like and product ones, DOCUMENTARY for everything else;
  * the knob `visual_style_on` (common/plans.py, ON on QA, OFF in production) gates the whole feature: knob off = "" whatever the request says.
`reduced_motion` (the app's accessibility setting) never removes the style, it removes its motion: the overlays are drawn at rest (`calm`), nothing slides, pops or punches in.

`PRESETS` is the one table the planner prompt, the timeline step (engine/style_plan.py) and the renderer (engine/overlays.py) read, so a new style is data, not code. The numbers come from
docs/VISUAL_QUALITY_R423.md section 3.2 (editorial = restrained, documentary = lower thirds and chapter headers, social = bold captions and stickers).
"""
from typing import Any, Dict, Optional, Sequence

STYLES = ("editorial", "documentary", "social")
VALUES = ("auto",) + STYLES
DEFAULT = "auto"

SHORT_FORM_PLATFORMS = ("shorts", "tiktok", "reels")
EDITORIAL_PLATFORMS = ("linkedin", "x")
# The content types (engine/skills/*.md ids) whose natural look is the restrained editorial one (R423 3.3); every other one is documentary.
EDITORIAL_SKILLS = frozenset({"news-explainer", "finance-business", "health-wellbeing", "biography-profile", "comparison-versus", "deck-explainer", "recap-summary", "product-marketing"})

# Overlay vocabulary by style. title: how a title scene is laid out over its backdrop (left = kicker, title, rule at the bottom left; pop = centred uppercase with a highlight chip);
# lower_third: strap (accent bar, dark glass) | plain (one quiet line, hairline) | chip (accent sticker); chapter: plate (half width) | full (wide, large) | sticker;
# kicker: the small label above a stat, quote or definition; panel: a glass panel under lists of at most `panel_max` items; gap_s: the least time between two lower thirds.
PRESETS: Dict[str, Dict[str, Any]] = {
    "editorial": {"title": "left", "lower_third": "plain", "lt_gap_s": 25.0, "chapter": "plate", "chapter_s": 2.6, "kicker": True, "panel": True, "panel_max": 5, "label_words": 6},
    "documentary": {"title": "left", "lower_third": "strap", "lt_gap_s": 12.0, "chapter": "full", "chapter_s": 3.0, "kicker": True, "panel": True, "panel_max": 5, "label_words": 8},
    "social": {"title": "pop", "lower_third": "chip", "lt_gap_s": 8.0, "chapter": "sticker", "chapter_s": 2.0, "kicker": False, "panel": False, "panel_max": 0, "label_words": 4},
}

# The planner line (appended to the request part of the beat-sheet prompt, only when a style applies): it reuses the planner's existing fields (`alt` of a picture, `chapter` of a beat,
# the title text) so the overlays are chosen by the code from what the planner wrote, with no extra call and no new field.
PLANNER_LINE = {
    "editorial": ("Visual style: editorial (calm, restrained, sentence case). Give the first beat of each part a short `chapter` title. Give every picture a specific `alt` label "
                  "(subject and place, at most 6 words): the video prints it as a quiet caption. Titles are a short phrase, never a full sentence."),
    "documentary": ("Visual style: documentary. Give the first beat of each part a `chapter` title. Give every picture a specific `alt` label (subject, place, year; 3 to 8 words, no full "
                    "sentence): the video prints it as a lower-third strap over the picture."),
    "social": ("Visual style: social (fast, bold). Titles are 1 to 4 punchy words. Give every picture a short `alt` label of at most 4 words: the video prints it as a sticker. "
               "A new part may start with a `chapter` title of 1 to 3 words."),
}


def valid(value: Any) -> bool:
    return isinstance(value, str) and value in VALUES


def is_short_form(aspect: Optional[str], platform: Optional[str], minutes: Optional[float]) -> bool:
    """A 9:16 video that is short-form: under a minute, or made for a short-video platform."""
    if (aspect or "16:9") != "9:16":
        return False
    return (platform or "") in SHORT_FORM_PLATFORMS or (minutes is not None and float(minutes) < 1.0 - 1e-9)


def auto_style(aspect: Optional[str] = None, platform: Optional[str] = None, minutes: Optional[float] = None, skills: Optional[Sequence[str]] = None) -> str:
    """What `auto` means for this request (deterministic, no model)."""
    if is_short_form(aspect, platform, minutes):
        return "social"
    if (platform or "") in EDITORIAL_PLATFORMS:
        return "editorial"
    if EDITORIAL_SKILLS.intersection(skills or ()):
        return "editorial"
    return "documentary"


def resolve(explicit: Any = None, *, aspect: Optional[str] = None, platform: Optional[str] = None, minutes: Optional[float] = None, skills: Optional[Sequence[str]] = None) -> str:
    """The style of the video: the person's own choice when it names one, else `auto_style`. Never "" (the knob and the look decide whether any style is used at all: `for_request`)."""
    if isinstance(explicit, str) and explicit in STYLES:
        return explicit
    return auto_style(aspect, platform, minutes, skills)


def for_request(options: Optional[Dict[str, Any]], minutes: Optional[float], skills: Optional[Sequence[str]] = None) -> str:
    """The style the plan step stores for this request, or "" (today's look): the knob `visual_style_on` is on in the request's `ai` (common/ai_knobs.py) and the look is the real one.
    A whiteboard, cartoon or sketch-board look draws its own sheet, so it never gets overlays."""
    from common import ai_knobs

    if not ai_knobs.on("visual_style_on"):
        return ""
    o = options or {}
    if (o.get("style") or "") in ("cartoon", "whiteboard"):
        return ""
    return resolve(o.get("visual_style"), aspect=o.get("aspect"), platform=o.get("platform"), minutes=minutes, skills=skills)


def planner_line(style: str) -> str:
    return PLANNER_LINE.get(style, "")


def preset(style: str) -> Optional[Dict[str, Any]]:
    return PRESETS.get(style)
