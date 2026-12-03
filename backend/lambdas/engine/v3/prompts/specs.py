"""Per-type SPEC snippets for the props stage (S2): the props of ONE scene type, for the types the beat sheet chose and no others.

The ten plain types are written here (they have no registry entry). Every other type's spec is its registry entry (`engine/scenes/elements/*`, `Element.doc`), which is
also what sanitizes the props, so there is one definition. The registry stubs of the cartoon and whiteboard looks (`presenter`, `vector_scene`, `whiteboard`) are replaced by the
look's own spec below; `slide` is for the deck path only and is never offered."""
from typing import Any, Dict, Iterable, List, Optional

from common import ai_knobs

from ...scenes import ELEMENTS
from .case import Case

ACCENTS = ("accent: indigo (tech, trust), coral (energy, food, kids), teal (health, calm), amber (warmth, money, history), emerald (nature, growth), violet (creative, mystery), "
           "rose (love, people), sky (travel, science); omit = theme colour. Match style and accent to the topic and mood and vary them, never the same look twice in a row.")

BASE: Dict[str, str] = {
    "title": "- title: {title (<=70), subtitle (<=110)}.",
    "bullets": ('- bullets: {heading (<=50), items: 2-5 short strings (<=80), optional style, accent, emphasis (index of the key item), icons (one icon word per item)}. '
                'style: "rail" (default, numbered), "spotlight" (huge type, one line lit at a time: claims, mottos), "icons" (icon tiles: features, tips), "cards" (card grid: parallel ideas), '
                '"keywords" (items as "Keyword: explanation").'),
    "diagram": ('- diagram: {title (<=50), nodes: [{id, label (<=26), optional icon word}] (3-7), edges: [[from_id, to_id, optional label (<=22, 1-3 words)]], optional style, accent, emphasis (index of the key node)}. '
                'Left to right, at most 4 layers (more wraps into two rows); the node being narrated lights up. style: "cards" (default), "pills" (short steps), "ladder" (rising steps: progress, levels), '
                '"stack" (top to bottom: long labels, hierarchy).'),
    "chart": '- chart: {kind: "bar"|"line", title (<=50), labels: 3-7 strings (<=16), values: numbers, unit (<=6, e.g. "%" or "$"), highlight: optional index}. Avoid values that differ by more than 50x.',
    "timeline": "- timeline: {title (<=50), events: [{date (<=12), label (<=55)}] (3-6)}.",
    "stat": '- stat: {value (<=12: the number then its unit, e.g. "73%", "$4.2B" or "3.3 billion"), label (<=70)}. One striking number.',
    "quote": "- quote: {text (<=180), attribution (<=50)}. Only a real, well-known quote that is in the grounding notes.",
    "image": ("- image: {image_query (2-6 words describing a real photograph), alt (<=70), optional word}. One real-world photograph (place, object, person-type, scene) held for the whole beat. "
              "`photo` instead of a query when the beat shows one of the person's own photos (its id)."),
    "gallery": ("- gallery: {image_queries: 2-6 different photographs (2-6 words each), alt (<=70), optional word}. The photographs follow each other during ONE beat, each for about 2.5-5 seconds; name them in the order shown. "
                "Every query is a different, specific subject (a named landmark, not 'beautiful building')."),
    "clip": ("- clip: {clip_query (2-5 words describing generic real footage that moves), alt (<=70, a second, different wording of the same footage), optional clip_queries (a MONTAGE: 2-4 such wordings, in the order the narration talks about them), optional word}. "
             "Stock video plays full screen behind the narration. A single clip suits a beat of 10-18 words (20 at most). A montage suits 20-45 words: one clip_queries entry per idea in the narration, in order, about one per 8-12 words "
             "(20 words: 2; 30: 3; 40: 4), each a different thing to see, never the same footage worded twice; footage is never looped and a clip that is too short is thrown away, so each query is its own short clip. "
             "Every clip is checked frame by frame against its query and thrown away if it does not clearly show it, so choose what stock libraries are full of and need no interpretation: real places, nature, animals, weather, "
             "cooking, streets, crowds, transport, people working, hands doing a task, buildings, landscapes, objects in a setting. Never a metaphor or analogy, an animation, diagram, simulation or microscopic or abstract view, "
             "a specific cultural dish, ritual or historical scene, or a close-up of something very specific. When the topic itself cannot be filmed, film its setting or the people and tools around it (a laboratory with scientists at work). "
             "Write each query as a stock library titles its footage, 2-5 common generic words for what the camera sees and does (\"chef chopping vegetables\", \"aerial view of a city at night\", \"bees on a flower\"), "
             "never a brand, a person's name or a proper noun."),
}
WORD_NOTE = ("`word` (<=24 characters, only on image, gallery or clip) is optional and rare: one word of the subject (a place, a name, a number) that is the whole point of that picture. "
             "Never a word about a pause or about sound (\"silence\", \"pause\", \"listen\", \"music\").")
NUMBER_NOTE = "Numbers are plain, with a decimal POINT and no thousands separator (3.3 or 1250, never \"3,3\" or \"1,250\"), in every language: the video writes them the way the viewer's language does."

PRESENTER = ("- presenter: {heading (<=48), points: 0-4 short strings (<=60)} OR {heading, chart: {labels: 2-5 (<=14), values: numbers, unit (<=6)}} OR {heading, image_query (2-6 words describing a real photograph)}. "
             "The character stands beside the card and says the beat's narration; the points are the ones the narration says, in order. Do not write `character`, `cast` or any layout.")
PRESENTER_TALK = " A beat whose intent is \"talk\" shows nothing new: props {\"talk\": true}, and what is already shown stays on screen."
PRESENTER_BOARD = ("- presenter: {board: {items: [...]}}: a HAND-DRAWN BOARD beside the character, drawn and written by a marker while the character speaks. Items, in the order they are drawn (4 to 7 per beat, at least 2 drawings or written phrases):\n"
                   '    {"id": "<short name>", "draw": "<a simple everyday object in one or two words: sun, cloud, tree, heart, house, battery...>", "zone": "<zone>", "say": "<ONE word of this beat\'s narration>"}\n'
                   '    {"id": "...", "write": "<1 to 3 words, or a number>", "zone": "<zone>" (or "near": "<id>", "side": "below|above|left|right"), "say": "<one word>", "size": "m|l"}\n'
                   '    {"id": "...", "connect": "arrow", "from": "<id>", "to": "<id>", "say": "<one word>"}\n'
                   '    {"id": "...", "mark": "underline|circle|tick", "on": "<id>", "say": "<one word>"}\n'
                   '    {"id": "...", "chart": "bars", "values": [2 to 5 numbers], "labels": ["<short>", ...], "zone": "<zone>", "say": "<one word>"}\n'
                   "  Zones: top-left, top, top-right, left, centre, right, bottom-left, bottom, bottom-right; one drawing or text per zone. `say` is the narration word at which the item is finished; "
                   "the items are in the order the narration says them. The board is small: few, large things, the beat's title written on top, never whole sentences.")
VECTOR = ("- vector_scene: {catalog_id: one of the ids listed below, seconds: optional number 4-12}. A flat-colour cartoon landscape with gentle parallax motion, no people and no text, held for the whole beat. "
          "Scenes available for this video (use only these ids):\n{menu}")

HEADER = """You fill in the PROPS of each beat's scene. For every beat you are given its narration, its scene type and its intent. Write the props exactly as the spec of that type says. The narration never changes.
- Everything the viewer reads is in {language}.{search}
- Names, dates, numbers and quotes on screen come from the grounding notes or the person's request; never invent a statistic or a quote.
- A scene that shows items lists them in the order and in the key words of the beat's narration, a few words each.
{numbers}
Specs of the scene types used in this video:"""


def search_language_note(language: str) -> str:
    """Stock photo and clip libraries are searched in English: the words nobody sees are the exception for languages other than English and Spanish."""
    return "" if language in ("en", "es") else " The search words that nobody sees (image_query, image_queries, clip queries) are the exception: write those in English."


def vector_menu_text(candidates: Optional[List[Dict[str, Any]]]) -> str:
    return "\n".join(f"    - {c['id']}: {c.get('title', c['id'])} ({c.get('category', '')}, {c.get('mood', '')})" for c in candidates or [])


# Where a registry entry contradicts the core prompt, the generated spec is corrected here, and a test fails when the registry text changes so that the fix no longer applies.
# chapter_card: "Never as the video's first scene (use title)": the core says beat 1 is never a title or a chapter card.
FIXES = {"chapter_card": ("Never as the video's first scene (use title), for one-chapter videos, or", "Never for one-chapter videos or")}


# R447 (docs/SCENE_I18N_R447.md, knob `scene_i18n_on`): what the two optional footer props of a definition are. Appended to the registry text (the schema is read from that text, which is not changed).
DEFINITION_FOOTER = (" `example`, when you write one, is ONE short sentence that USES the term in context (never the meaning again, never a plot or side fact about the subject); "
                     "`origin`, when you write one, says where the word or idea comes from (a language, an era, a year, who coined it). Both are optional and in the narration's language: leave either out when the notes give no such text.")


def _element_spec(name: str) -> str:
    doc = ELEMENTS[name].doc.rstrip()
    old, new = FIXES.get(name, ("", ""))
    doc = doc.replace(old, new) if old else doc
    return doc + DEFINITION_FOOTER if name == "definition" and ai_knobs.on("scene_i18n_on") else doc


def type_spec(name: str, case: Optional[Case] = None, vector_candidates: Optional[List[Dict[str, Any]]] = None) -> str:
    """The spec of ONE scene type (empty for `whiteboard`: its board pass has its own prompt, prompts.whiteboard)."""
    case = case or Case()
    if name in BASE:
        return BASE[name]
    if name == "presenter":
        return PRESENTER_BOARD if case.board else PRESENTER + (PRESENTER_TALK if case.conversation else "")
    if name == "vector_scene":
        return VECTOR.replace("{menu}", vector_menu_text(vector_candidates))
    if name in ("whiteboard", "slide"):
        return ""
    if name in ELEMENTS and not ELEMENTS[name].hidden:
        return _element_spec(name)
    raise KeyError(f"no spec for scene type {name!r}")


def scene_specs(types: Iterable[str], case: Optional[Case] = None, *, vector_candidates: Optional[List[Dict[str, Any]]] = None) -> str:
    """The props prompt body: the shared header, then the spec of each chosen type once, in the given order. Unknown names raise KeyError (the schema's enum keeps them out)."""
    case = case or Case()
    seen: List[str] = []
    for t in types:
        if t not in seen:
            seen.append(t)
    specs = [(t, type_spec(t, case, vector_candidates)) for t in seen]
    body = [s for _, s in specs if s]
    notes = []
    if any(t in ("bullets", "diagram") for t in seen):
        notes.append(ACCENTS)
    if any(t in ("image", "gallery", "clip") for t in seen):
        notes.append(WORD_NOTE)
    numbers = NUMBER_NOTE if any(t in ("chart", "stat", "counter", "area", "pie", "stacked", "bar_race", "scatter", "scale_compare", "pictogram", "funnel", "ranking", "table", "matrix") for t in seen) else ""
    head = HEADER.format(language=case.language and _language_name(case.language), search=search_language_note(case.language), numbers=numbers).replace("\n\nSpecs", "\nSpecs")
    return head + "\n" + "\n".join(body) + ("\n" + "\n".join(notes) if notes else "")


def _language_name(code: str) -> str:
    from ...voices import LANGUAGES
    return LANGUAGES.get(code, "English")


def props_system(types: Iterable[str], case: Optional[Case] = None, *, vector_candidates: Optional[List[Dict[str, Any]]] = None) -> str:
    """The whole system prompt of the props stage for these types."""
    return scene_specs(types, case, vector_candidates=vector_candidates)
