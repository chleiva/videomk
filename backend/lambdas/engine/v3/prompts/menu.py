"""The scene MENU of the beat-sheet prompt: one line for each scene type this video may use, nothing else (the v2 prompt listed all 40 types with their props, whatever the look).

`allowed_scene_types(case)` is the single list: it feeds the menu here and is what the schema's `scene_type` enum is built from (a whiteboard video cannot choose `chart`).
The props of a type are NOT here: they come from `specs.scene_specs`, for the types the beat sheet chose, in the props stage. A test checks that every scene type the registry
offers to a director has a line here, so a new element cannot be left out of the menu by accident."""
from typing import Dict, List

from common import ai_knobs
from ...scenes import media_slot
from .case import Case

# One line each: what it shows and when. Order is the order of the menu. The plain types come first: they are the default.
PLAIN: Dict[str, str] = {
    "title": "a card with a heading and subtitle; a chapter opener or section break",
    "bullets": "2-5 short points; lists and key points",
    "diagram": "3-7 nodes joined by arrows; causes and effects, flows, architectures",
    "chart": "bars or a line of real numbers",
    "timeline": "3-6 dated events; history, sequences over time",
    "stat": "one striking number with its label",
    "quote": "a real, well-known quote with its author",
    "image": "one real photograph of a named place, object or person-type (or the person's own photo)",
    "gallery": "2-6 photographs in sequence within one beat; narration that names or compares several places, objects or moments",
    "clip": "stock footage of generic things that move (places, nature, animals, work, weather) for general or atmospheric narration of under about 35 words; never a named person, place, brand or event, never a number or an idea",
}
SPECIAL: Dict[str, str] = {
    "steps": "a numbered procedure",
    "flowchart": "a procedure with decisions and branches",
    "sequence": "who sends what to whom, in order",
    "funnel": "stages that narrow, with a value each",
    "checklist": "requirements, dos and don'ts, what is included",
    "ranking": "a top-N list counted down from last to first",
    "table": "specs, prices, schedules; up to 6 rows and 4 columns",
    "versus": "two things compared row by row",
    "matrix": "options placed on two qualities (cost against value)",
    "pie": "shares of one whole",
    "stacked": "how a total is made of parts across categories or years",
    "area": "one value over time as a smooth trend",
    "bar_race": "who led when: bars that re-rank over periods",
    "scale_compare": "things drawn to the same scale (sizes, heights, areas)",
    "scatter": "a relationship between two measures",
    "pictogram": "one proportion ('1 in 5') as a grid of icons",
    "counter": "one big number that counts up",
    "definition": "a term, its plain definition, an example",
    "kinetic_text": "one sentence to remember, word by word (at most 3 per video)",
    "icons": "2-6 features or categories that each have an obvious everyday symbol",
    "map": "named places, a route, a spread or connections",
    "annotated_image": "one real photograph with numbered pins on its named parts (at most 3 per video)",
    "dialogue": "chat bubbles for two or three voices that really talk",
    "headline": "news headlines of a named outlet that appear in the notes",
    "code": "a real, short snippet or command, typed on (at most 4 per video)",
    "equation": "a standard formula or a derivation, step by step (at most 3 per video)",
}
PHOTO_TYPES: Dict[str, str] = {   # only when the person's own photos are the pictures
    "photo_frame": "ONE of the person's photos as a framed piece: the opening, the high point",
    "photo_collage": "3-9 of the person's photos together on one screen",
    "chapter_card": "a full-screen opener for one chapter of the person's story, only with 3 or more chapters",
}
CARTOON: Dict[str, str] = {
    "presenter": "the character beside a card (a heading and 0-4 points, a small chart or a picture) that it speaks about; every beat",
    "vector_scene": "a cartoon landscape for a general, atmospheric beat (a place, a mood, a transition); never a named real thing, a number or a serious moment; at most one beat in five, never the first or the last, never twice in a row",
}
WHITEBOARD: Dict[str, str] = {"whiteboard": "a board a marker draws and writes on while the narrator speaks; every beat"}
# R317: the same scene as ONE entry of a general video's menu (Case.board_scenes), read like every other line. It sits with the other pictures of an idea (after diagram, chart and timeline).
BOARD_SCENE: Dict[str, str] = {"whiteboard": "a hand-drawn board: a marker draws simple pictures, labels and arrows as the narration names them; how something works, a process, a cycle, cause and effect; two or three beats in a row share one board"}
BOARD_SCENE_AFTER = "timeline"

NEEDS_IMAGES = ("image", "gallery", "annotated_image")
SHORT_FORM_SIMPLE = {"title", "bullets", "stat", "quote", "image", "gallery", "clip", "counter", "kinetic_text", "checklist"}   # under a minute: no timelines, diagrams, charts, maps, code, equations, long lists

MENU_INTRO = ("SCENE TYPES. Choose the type of each beat's picture from this list only. The plain types come first and are the default. For structured content prefer a diagram, chart or timeline to bullets. Use a specialised type only where it makes the idea clearer "
              "than a plain one and only when the narration at that moment names what it shows: at most about one beat in four. "
              "Photographs are for named people, places and things, clips for motion and atmosphere, charts, diagrams and text for numbers and ideas. What the person's request says about pictures "
              "(many photos, only photos, footage, no text cards) wins over these defaults.")


MAP_LINE_V2 = ("named places, a route, a spread or connections; use it when the narration says where something is, how places lie to each other, or a journey between places "
               "(in a video under a minute a map is a 2 to 4 second insert)")


DEFINITION_LINE_I18N = "a term and its plain definition, optionally where the word comes from or one short sentence that uses the term"


# R521 (common/pictures_choice.py): with pictures On the intro no longer sends numbers and ideas to text, and a web video's clip line says what generic footage may show
MENU_INTRO_PICTURES = ("SCENE TYPES. Choose the type of each beat's picture from this list only. The plain types come first and are the default. For structured content prefer a diagram, chart or timeline to bullets. Use a specialised type only where it makes the idea clearer "
                       "than a plain one and only when the narration at that moment names what it shows: at most about one beat in four. "
                       "This video carries pictures: photographs for people, places and things, and for an idea an everyday object or a person-type that stands for it; clips for motion and atmosphere; "
                       "charts and diagrams where the structure or the number is the point.")
CLIP_LINE_WEB = ("generic stock footage (an office, a data centre, people at work, a city street) for general or atmospheric narration of under about 35 words; shown as illustrative, "
                 "never as the news event itself, never a named person, brand or event")


DIAGRAM_LINE_V3 = ("a real mechanism, causal chain, loop (a cycle that returns to its start), hub or process, 3-6 nodes, whose arrows the narration says out loud (so, then, makes, sends, feeds, leads to); "
                   "use it whenever the narration IS such a chain or loop (it counts as a picture); never a list, places, dates, people or the parts of one thing; about one per 45 seconds, never two beats in a row")
LIST_ADVICE_V3 = "For a list use bullets or icons, for dates a timeline, for numbers a chart; a diagram only where an arrow is true and the narration says it."
OLD_ADVICE = "For structured content prefer a diagram, chart or timeline to bullets."


def diagram_v3() -> bool:
    """R541 (docs/DIAGRAM_V3_R541.md): the knob `diagram_v3_on` of this run: a diagram must earn its arrow. Off: the menu is exactly what it was."""
    return ai_knobs.on("diagram_v3_on")


def maps_v2() -> bool:
    """R425 (slice S3): the knob `maps_v2_on` of this run (common/ai_knobs.py). Off: the menu is exactly what it was."""
    return ai_knobs.on("maps_v2_on")


def _lines(case: Case) -> Dict[str, str]:
    if case.look == "whiteboard":
        return dict(WHITEBOARD)
    if case.look == "cartoon":
        out = {"presenter": CARTOON["presenter"]}
        if case.photos or case.video_clips:   # R246: the line says it takes the person's media: the sentence is generated from the element's declared slot (scenes/media_slot.py), not written here
            out["presenter"] += "; " + media_slot.menu_note("presenter")
        if case.cartoon_scenes:
            out["vector_scene"] = CARTOON["vector_scene"]
        return out
    out = {**PLAIN, **SPECIAL}
    if case.board_scenes:
        out = {}
        for k, v in {**PLAIN, **SPECIAL}.items():
            out[k] = v
            if k == BOARD_SCENE_AFTER:
                out.update(BOARD_SCENE)
    if case.photos:
        out.update(PHOTO_TYPES)
    if not case.images:   # no stock photographs: the person's own photos still need image and gallery
        out = {k: v for k, v in out.items() if k not in NEEDS_IMAGES or (case.photos and k != "annotated_image")}
    if not case.clips and not case.video_clips:   # no stock footage (current events, own media only) leaves `clip` on the menu when the person's own clips need it: they can only be placed as `clip` beats (R193)
        out.pop("clip", None)
    if case.short and not case.photos:
        keep_map = maps_v2()   # R425: a short-form video may have a map insert
        out = {k: v for k, v in out.items() if k in SHORT_FORM_SIMPLE or k in case.keep or (keep_map and k == "map")}
    if maps_v2() and "map" in out:
        out["map"] = MAP_LINE_V2
    if case.pictures == "on" and case.web and "clip" in out and not case.video_clips:   # R521: generic, labelled footage in a web-researched video
        out["clip"] = CLIP_LINE_WEB
    if "diagram" in out and diagram_v3():   # R541: a diagram must earn its arrow
        out["diagram"] = DIAGRAM_LINE_V3
    if "definition" in out and ai_knobs.on("scene_i18n_on"):   # R447: the example is a sentence that uses the term, never "an example" of anything loosely related
        out["definition"] = DEFINITION_LINE_I18N
    return out


def allowed_scene_types(case: Case) -> List[str]:
    """The scene types the beat sheet may choose for this video, in menu order."""
    return list(_lines(case))


def scene_menu(case: Case) -> str:
    """The menu text. Static for a given look, format and set of allowed pictures, so it can sit in the cached prefix."""
    lines = _lines(case)
    if case.look in ("whiteboard", "cartoon"):   # one look for the whole video: the intro about plain and specialised types does not apply
        head = "SCENE TYPES. This whole video is in one look; choose only from this list.\n"
    else:
        head = (MENU_INTRO_PICTURES if case.pictures == "on" else MENU_INTRO) + "\n"   # (R521: "" = the knob off, the intro as it was)
        if diagram_v3():   # R541: no "prefer a diagram to bullets"
            head = head.replace(OLD_ADVICE, LIST_ADVICE_V3)
    return head + "\n".join(f"- {k}: {v}" for k, v in lines.items())
