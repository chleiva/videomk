"""R436 (docs/PRESENTER_CHARACTERS_R436.md): the catalog of the HUMAN presenters of the "corporate illustration" system, HIDDEN until the owner approves them.

Five invented adults of one flat-vector family, one shared body rig (engine/vector_presenter.py), swappable heads, hair, outfits and palettes (backend/scripts/presenter_humans_r436.py draws them from
the recipes below; the drawings are committed under engine/assets/vector_characters/<id>/). They are ONLY used when the person picks the cartoon look and names one (the create option `presenter`
or a `cast` entry): never cast by the topic, never by `auto` (the cartoon cast rule, R319).

HIDDEN: `HIDDEN = True` and the knob `presenter_humans_on` (QA on, production off; the stage-default pattern of R424 to R434: `PLANS_PRESENTER_HUMANS_DEFAULT` "1" on QA, "0" in production, a stored value
wins, `plans_admin.py config set presenter_humans_on true|false` flips it without a deploy). While the knob is off a request that names one of these ids is refused as an unknown value (the launcher,
`common/look_choice.py`), the capabilities do not list them and the policy's `clean_option` drops them. The engine itself can always DRAW them (a saved plan, the tests, the review sheets).

Pure data and tiny pure functions (no engine import: the request-check function ships `common` only).
"""
import os
from typing import Any, Dict, List, Tuple

KNOB = "presenter_humans_on"
STAGE_DEFAULT_ENV = "PLANS_PRESENTER_HUMANS_DEFAULT"
HIDDEN = True            # catalog flag: not listed anywhere a person can pick from, until the owner approves and this goes False

_ES_F, _ES_M = ["Lupe", "Mia", "Lucia"], ["Carlos", "Pedro", "Andres", "Sergio"]

# id -> the catalog entry. `recipe` is what the generator draws; everything else is the registry contract the other ten characters have in engine/presenter_policy.CAST, cartoon_hero (SIL, ABOVE, SIZE),
# character_gestures (PERSONALITY, FOLDERS) and scenes/elements/presenter.CAST (size).
HUMANS: Dict[str, Dict[str, Any]] = {
    "amara": {
        "name": "Amara", "role": {"en": "Executive host", "es": "Presentadora ejecutiva"}, "gender": "f", "age_group": "adult", "style": "formal",
        "voices": {"en": ["Danielle", "Salli"], "es": _ES_F, "de": ["Tina", "Vicki"], "pt": ["Camila", "Carolina"]},
        "tags": ["presenter", "executive", "business", "formal", "serious", "warm"], "personality": "composed, warm, direct",
        "topics": ["business", "finance", "leadership", "strategy", "reports"],
        "outfit": "camel blazer over an ivory shell, charcoal trousers, brown oxfords", "skin": "deep brown", "hair": "short natural curls, black",
        "size": 1.07, "energy": (0.95, 1.00, 0.95),
        "recipe": {"face_style": "contrast", "face": "soft", "hair": "puff", "skin": "#7a4a35", "hair_c": "#2a2322", "iris": "#4a2f22", "lashes": True,
                   "outfit": {"top": "blazer_tee", "waist": 23.4, "neck_w": 31.0, "jacket": "#b48a63", "shirt": "#f2ece0", "trouser": "#636b7a", "shoe": "oxford", "shoe_c": "#5a3d30"}},
    },
    "elena": {
        "name": "Elena", "role": {"en": "Senior analyst", "es": "Analista senior"}, "gender": "f", "age_group": "senior", "style": "casual",
        "voices": {"en": ["Ruth", "Amy"], "es": _ES_F, "de": ["Vicki", "Tina"], "pt": ["Camila", "Carolina"]},
        "tags": ["presenter", "analyst", "business-casual", "calm", "experienced", "warm"], "personality": "patient, precise, kind",
        "topics": ["research", "data", "education", "health", "planning"],
        "outfit": "ochre knit sweater over a pale shirt collar, slate trousers, dark shoes", "skin": "fair", "hair": "silver-grey bob with a side part",
        "size": 1.07, "energy": (0.85, 0.95, 0.90),
        "recipe": {"face_style": "classic", "face": "oval", "hair": "bob", "ears_behind": True, "lines_age": 1.0, "skin": "#efc7a5", "hair_c": "#a3a7b0", "hair_hi": "#c9ccd2", "iris": "#58808c", "brow": "#8a8d95", "lashes": True,
                   "outfit": {"top": "sweater_v", "waist": 23.0, "neck_w": 31.0, "sweater": "#c4963f", "shirt": "#eef2f6", "trouser": "#4d5864", "shoe": "oxford", "shoe_c": "#3f3a3c"}},
    },
    "daniel": {
        "name": "Daniel", "role": {"en": "Keynote speaker", "es": "Conferenciante"}, "gender": "m", "age_group": "adult", "style": "formal",
        "voices": {"en": ["Stephen", "Matthew"], "es": _ES_M},
        "tags": ["presenter", "keynote", "business", "formal", "serious", "confident"], "personality": "confident, clear, steady",
        "topics": ["business", "economy", "law", "technology", "reports"],
        "outfit": "navy suit, pale blue shirt, burgundy tie, black oxfords", "skin": "light", "hair": "short brown with grey temples",
        "size": 1.07, "energy": (0.95, 1.00, 0.95),
        "recipe": {"face_style": "classic", "face": "square", "hair": "short_part", "temples": "#a09c99", "lines_age": 0.6, "skin": "#e8b894", "hair_c": "#4b3a30", "iris": "#4d3b2c", "lashes": False,
                   "outfit": {"top": "suit", "tie": True, "waist": 25.5, "neck_w": 32.0, "jacket": "#35487a", "shirt": "#e4edf7", "tie_c": "#8c3a46", "trouser": "#35487a", "shoe": "oxford", "shoe_c": "#2d2a2e", "square": "#e9eef7"}},
    },
    "kenji": {
        "name": "Kenji", "role": {"en": "Product lead", "es": "Responsable de producto"}, "gender": "m", "age_group": "young adult", "style": "casual",
        "voices": {"en": ["Matthew", "Stephen"], "es": _ES_M},
        "tags": ["presenter", "product", "business-casual", "friendly", "modern", "energetic"], "personality": "friendly, quick, curious",
        "topics": ["technology", "product", "startups", "design", "how it works"],
        "outfit": "sky-blue open-collar shirt with rolled sleeves, stone trousers, white sneakers", "skin": "light warm", "hair": "black, swept to the side",
        "size": 1.07, "energy": (1.05, 1.02, 1.08),
        "recipe": {"face_style": "classic", "face": "long", "hair": "sweep", "skin": "#efcfa6", "hair_c": "#1e1c22", "iris": "#2f2420", "lashes": False,
                   "outfit": {"top": "open_collar", "waist": 24.5, "neck_w": 32.0, "shirt": "#8fb4d9", "trouser": "#a39a88", "shoe": "sneaker", "shoe_c": "#f0eee8", "sole_c": "#e1ddd3", "sole_line": "#b9b4a8", "lace": "#9a958b"}},
    },
    "samuel": {
        "name": "Samuel", "role": {"en": "Mentor", "es": "Mentor"}, "gender": "m", "age_group": "senior", "style": "casual",
        "voices": {"en": ["Brian", "Stephen"], "es": _ES_M},
        "tags": ["presenter", "mentor", "business-casual", "glasses", "calm", "wise"], "personality": "calm, thoughtful, reassuring",
        "topics": ["history", "careers", "education", "ethics", "stories"],
        "outfit": "burgundy sweater over a pale shirt collar, charcoal trousers, brown shoes, rectangular glasses", "skin": "medium-dark brown", "hair": "short white-grey hair and a short beard",
        "size": 1.07, "energy": (0.80, 0.92, 0.82),
        "recipe": {"face_style": "classic", "face": "square", "hair": "crew", "beard": True, "glasses": True, "lines_age": 1.0, "skin": "#8d5a3d", "hair_c": "#cfd0d3", "hair_hi": "#e7e8ea", "iris": "#3a2a20", "brow": "#a0a1a4", "frame": "#3b3236", "lashes": False,
                   "outfit": {"top": "sweater_crew", "waist": 26.0, "neck_w": 32.0, "sweater": "#8a4452", "shirt": "#ebe6da", "trouser": "#54504c", "shoe": "oxford", "shoe_c": "#5a3f34"}},
    },
}
# The MEASURED silhouette of each (engine/stage_plan.silhouettes(): left, right, height above the feet at rest and in the gestures, drawing units per ppu x size, rounded up). A test keeps them honest.
MEASURED: Dict[str, Tuple[float, float, float]] = {"amara": (41.0, 40.0, 268.0), "elena": (41.0, 40.0, 267.0), "daniel": (40.0, 40.0, 266.0), "kenji": (40.0, 40.0, 269.0), "samuel": (39.0, 40.0, 265.0)}
for _cid, (_l, _r, _a) in MEASURED.items():
    HUMANS[_cid]["sil"], HUMANS[_cid]["above"] = (_l, _r), _a
IDS: Tuple[str, ...] = tuple(HUMANS)
# The role names in Korean and Japanese (4 Dec 2026, docs/I18N_KO_JA_GLOSSARY.md; machine-translated, not yet reviewed), apart from HUMANS so that `role` (shared with engine/presenter_policy.CAST) keeps en and es only.
# capabilities_api.role_of reads them; a missing one is English.
ROLE_KOJA: Dict[str, Dict[str, str]] = {
    "amara": {"ko": "비즈니스 진행자", "ja": "ビジネスプレゼンター"}, "elena": {"ko": "수석 애널리스트", "ja": "シニアアナリスト"}, "daniel": {"ko": "기조연설자", "ja": "基調講演者"},
    "kenji": {"ko": "제품 책임자", "ja": "プロダクトリード"}, "samuel": {"ko": "멘토", "ja": "メンター"},
}


def default_on() -> bool:
    """The stage default of the knob: "1" on QA, "0" in production and everywhere the variable is not set (scripts, tests)."""
    return os.environ.get(STAGE_DEFAULT_ENV, "0") == "1"


def visible_ids(cfg: Any = None) -> List[str]:
    """The ids a person may pick now: all five when the knob is on in `cfg` (the plans config, or the request's `ai` knobs), none while it is off."""
    on = bool((cfg or {}).get(KNOB)) if isinstance(cfg, dict) else False
    return list(IDS) if on else []


FACE_STYLES: Tuple[str, ...] = ("classic", "contrast")


def face_style(cid: str) -> str:
    """R436c: how a character's face is drawn. `classic` = the original face (thin warm lips, a soft nose line), exactly as before R436b; `contrast` = the R436b drawing (filled lips with a cupid's bow, a shaded nose with
    wings and nostrils, a tip highlight) with the chroma lip colour. The owner's taste (3 Dec 2026): the original faces for four of the five, the contrast face for Amara, whose mouth and nose were invisible."""
    return HUMANS[cid]["recipe"].get("face_style", "classic")


def is_human(cid: Any) -> bool:
    return isinstance(cid, str) and cid in HUMANS
