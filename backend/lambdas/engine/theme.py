from dataclasses import dataclass
from typing import Dict, Optional, Tuple

RGB = Tuple[int, int, int]


@dataclass(frozen=True)
class Theme:
    name: str
    bg_top: RGB
    bg_bottom: RGB
    text: RGB
    muted: RGB
    accent: RGB
    accent2: RGB
    card: Tuple[int, int, int, int]       # RGBA fill for cards
    card_outline: Tuple[int, int, int, int]
    shadow_alpha: float
    caption_bg: Tuple[int, int, int, int]
    caption_text: RGB
    title: Optional[RGB] = None            # brand kit (docs/BRAND_KIT.md): the colour of titles and headings; None = `text`, as always
    on_accent: RGB = (255, 255, 255)       # the ink of a numeral or tick drawn ON an accent-coloured disc; white as always, dark only for a light brand colour (engine/brand.py)


THEMES: Dict[str, Theme] = {
    "midnight": Theme(
        "midnight", (10, 14, 32), (30, 27, 75), (248, 250, 252), (148, 163, 184), (99, 102, 241), (34, 211, 238),
        (255, 255, 255, 20), (255, 255, 255, 46), 0.45, (8, 10, 24, 205), (255, 255, 255),
    ),
    "paper": Theme(
        "paper", (251, 248, 243), (238, 230, 218), (31, 41, 55), (107, 114, 128), (225, 29, 72), (37, 99, 235),
        (255, 255, 255, 235), (31, 41, 55, 28), 0.16, (31, 41, 55, 225), (255, 255, 255),
    ),
    "sunrise": Theme(
        "sunrise", (28, 16, 66), (122, 31, 92), (255, 247, 237), (253, 186, 116), (251, 146, 60), (253, 224, 71),
        (255, 255, 255, 24), (255, 255, 255, 50), 0.45, (22, 10, 48, 210), (255, 255, 255),
    ),
}


def get_theme(name: str) -> Theme:
    return THEMES.get(name or "", THEMES["midnight"])


# R366: the theme of a video whose sketch boards are drawn in a dark style. `neon` and `night` are NOT choices of the person (they are not in THEMES: the Create
# options, edits and backgrounds never see them); they are derived from the video's sketch style (plan["look"]["sketch_style"]), so the cards, lists, kinetic text and
# title cards of the same video sit on the board's own sheet with the board's own inks instead of jumping to a pale card. `paper` has no entry: today's look, untouched.
# Colours come from engine/whiteboard/looks.py (one source): neon inks are at least 7:1 (WCAG) on the sheet, night inks at least 4.5:1 (tests pin both).
SKETCH_THEMES: Dict[str, Theme] = {
    "neon": Theme(
        "neon", (0, 0, 0), (0, 0, 0), (236, 248, 255), (150, 172, 190), (0, 238, 255), (255, 72, 222),
        (255, 255, 255, 16), (0, 238, 255, 90), 0.0, (0, 0, 0, 215), (255, 255, 255),
    ),
    "night": Theme(
        "night", (22, 27, 37), (22, 27, 37), (236, 240, 246), (150, 160, 176), (112, 176, 255), (255, 186, 82),
        (255, 255, 255, 18), (255, 255, 255, 46), 0.35, (14, 18, 26, 215), (255, 255, 255),
    ),
}


def sketch_style_of_plan(plan) -> str:
    """The sketch style the plan names (`look.sketch_style`: paper | night | neon); anything else is paper."""
    look = plan.get("look") if isinstance(plan, dict) else None
    st = look.get("sketch_style") if isinstance(look, dict) else None
    st = st.strip().lower() if isinstance(st, str) else ""
    return st if st in SKETCH_THEMES else "paper"


def theme_for(name: str, sketch_style=None) -> Theme:
    """The Theme a video is drawn with: the sketch style's dark theme when it is neon or night, else the plan's own theme (paper stays exactly as before)."""
    st = sketch_style.strip().lower() if isinstance(sketch_style, str) else ""
    return SKETCH_THEMES[st] if st in SKETCH_THEMES else get_theme(name)
