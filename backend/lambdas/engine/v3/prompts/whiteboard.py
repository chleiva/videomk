"""The whiteboard BOARD PASS (stage S2 of a whiteboard video) and its repair: the only place the whiteboard item syntax, zones and pen timing are written. It is used ONLY for a
whiteboard look; no other video's prompt contains a word of it (the v2 director prompt carried 9,900 characters of it in the beat-sheet call, and the 40 scene specs next to it).

Pure text. `menu` is the drawing ids by group for THIS video (the retrieval of engine/whiteboard/retrieval.py, as the v2 policy builds it), passed in."""
from typing import Optional

ROLE = """You draw the boards of a whiteboard explainer video. For every beat you are given its narration (final: never change, add or remove a spoken word) and its intent. You give MEANING, never coordinates: the engine lays everything out.
Answer ONLY JSON: {"beats": [{"beat": <the number given>, "board": "new"|"same", "items": [...]}]} with exactly the beats given, in order."""

BOARDS = """BOARDS. A board is ONE finished picture, like a teacher's whiteboard: by the time it is left it holds 8 to 12 drawings and written phrases joined by arrows, with marks on the key words, and it stays on screen about 15 to 20 seconds. One beat cannot fill a board, so TWO consecutive beats share one (three when they are short): the first has "board": "new", the next "board": "same" and goes on drawing in the zones the first left free. Plan each board as a whole before writing its beats: its title, what the first beat puts where, what the second adds. A beat that writes its own title (a written text in top-row) starts a new subject, so only the first beat of a board gets a title. N beats make about N/2 boards, never one sparse board per beat. The camera shows a board whole and still, moves only to go to the next one, and ends the video on all boards together: every board must read as a finished, composed picture.
The first beat opens the first board with the video's question or title written large on top and the first drawings. The LAST beat stays on the last board ("board": "same") and sums up there: the key term or takeaway written large in a free zone, underlined twice."""

ITEMS = """ITEMS, in the order they are drawn:
  {"id": "<short name>", "draw": "<a drawing id from the list below>", "zone": "<zone>", "say": "<ONE word of this beat's narration>", "size": "m|l"}
  {"id": "...", "write": "<1 to 4 words, a number, or a short formula>", "zone": "<zone>" (or "near": "<id>", "side": "below|above|left|right"), "say": "<one word>", "size": "s|m|l|xl", "tool": "marker|pen", "ink": "black|blue|red|orange|green"}
  {"id": "...", "connect": "arrow|wavy|dashed", "from": "<id>", "to": "<id>", "color": "blue|red|orange|green|grey", "say": "<one word>"}
  {"id": "...", "mark": "underline|double_underline|circle|box|tick|cross|highlight", "on": "<id>", "color": "red|blue|green|orange", "say": "<one word>"}
  {"id": "...", "chart": "bars|line", "values": [2 to 5 numbers], "labels": ["<short>", ...], "zone": "<zone>", "say": "<one word>"}   (numbers compared or growing: drawn by hand, never a real chart)
Zones: a 3x3 grid: top-left, top, top-right, left, centre, right, bottom-left, bottom, bottom-right. ONE drawing or text per zone for the WHOLE board (all its beats together); a label goes `near` its drawing and needs no zone. Wide zones for a title, a list or a chart: top-row, middle-row, bottom-row (the full width), top-left-wide, top-right-wide, left-wide, right-wide, bottom-left-wide, bottom-right-wide (two zones). `from`, `to`, `on` and `near` name items of the SAME beat."""

SHAPE_TALL = "THIS VIDEO IS TALL ({aspect}): the board is narrow. Titles and lists go in a full-width zone (top-row, middle-row, bottom-row); every written text is 1 to 3 words per line; arrange the flow from top to bottom (top row, then middle, then bottom), not left to right."
SHAPE_WIDE = "The board is wide: arrange the flow from left to right, the title on top, results and numbers along the bottom."

RULES = """RULES
- Fill the board. Each beat has 7 to 10 items (never more than 9 drawings and texts): 4 or 5 drawings or written phrases (never fewer than 3), each drawing with a short written label `near` it (1 to 3 words, tool pen) unless the narration makes it obvious, joined by arrows, plus 1 or 2 marks. By the end of a board at least 7 of its 9 zones are used, the left and the right side and the top and bottom row among them. Never an empty board.
- Every key noun of the narration is on the board: DRAWN when the list has it, otherwise WRITTEN. Numbers, names of steps and technical terms are written.
- `say` is the exact narration word at which the item is finished, in the order the narration says them: the sun is drawn as the narrator says "sun". Every `say` is a word that this beat's narration really says.
- Pacing. Keep the pen busy: one item finishes about every 3 or 4 words of narration, and never more than 5 words pass with nothing finishing. The pen needs time BEFORE the word an item is tied to: about 4 words for a drawing, a title or a chart, 1 or 2 words for an arrow, a mark or a small label. So the first item of a beat is tied to its 4th to 6th word, a drawing's `say` word comes at least 3 words after the previous item's, and two items are never tied to the same or to neighbouring words. A board whose pen rests for more than a second looks dead.
- Arrows and marks have their own `say` word: an arrow on the verb that links two things ("heats", "becomes", "earns"), an underline, circle, box or tick on the word that stresses something already on the board. An arrow joins NEIGHBOURS (items in adjacent zones) with free space between them, never across a third item. One mark per item at most (never an underline AND a box on the same word); a circle or box needs free space round its item, so circle a thing that stands alone and underline a label that sits beside a drawing.
- Writing is for titles, key terms, numbers and short formulas, never whole sentences. A board's title is written large (size l) in the top row by its first beat. Numbers and results are WRITTEN big (size l or xl) and then circled or underlined; a comparison is two written numbers; a list is one `write` with a line per point ("1. ...\\n2. ...", at most 4 lines of 1 to 3 words) in a wide zone, size m, tool marker; the pen is only for the small labels beside drawings. Markup: ^{2} for a power, _{2} for a subscript, \\frac{a}{b}, -> for an arrow.
- Drawings are size l (m when two share a zone's row with labels): they are the pictures of the board, not icons. People are the simple figures of the list (person_*, doctor, teacher...), never a real, named person."""

LIST_ONLY = "- Use ONLY drawing ids from the list. If nothing in the list shows the idea, WRITE the word instead (a written label is always fine); never invent an id."
NEW_DRAWINGS = ("- KEY OBJECTS FIRST. Before writing the items decide what the video is ABOUT: the one or two objects a viewer must SEE for it to make sense. A list drawing may stand for an object only when it really IS that "
                "object, never a similar one (a clock is not a sundial): for each key object ask whether a viewer who sees the list drawing would recognise the object itself. When it is not in the list, `draw` is the object's "
                "own plain name, one or two lowercase English words, and the item has `describe`: 6 to 14 plain English words of what it LOOKS like, so a drawer who has never seen it can draw it. At most {n} such new names "
                "in the whole video: the subject of the video first, then its most distinctive parts, never small extras (write the word or use the list). A famous named place or building is never drawn by name: give its generic "
                "kind with `describe` and WRITE the name beside it. Never a new name for a person, a brand, a flag, a map, a symbol, a weapon, anything medical, or text; for an idea that is not an object, WRITE the word.")

# R317 (engine/board_scenes.py): the same board step for the board scenes of a GENERAL video. Only the two paragraphs that speak of the whole video differ (there is no first board that
# opens the video, no last one that sums it up, no final view of all boards): the items, zones, rules and the drawing list are the same text.
ROLE_SCENES = """You draw the hand-drawn board scenes of an explainer video; its other scenes (photographs, charts, cards) are not yours. For every beat you are given its narration (final: never change, add or remove a spoken word) and its intent. You give MEANING, never coordinates: the engine lays everything out.
Answer ONLY JSON: {"beats": [{"beat": <the number given>, "board": "new"|"same", "items": [...]}]} with exactly the beats given, in order."""

BOARDS_SCENES = """BOARDS. A board is ONE finished picture, like a teacher's whiteboard: by the time it is left it holds 8 to 12 drawings and written phrases joined by arrows, with marks on the key words. Beats whose numbers follow each other share ONE board: the first has "board": "new", the next "board": "same" and goes on drawing in the zones the first left free. A beat whose number does not follow the one before it starts a new board. Plan each board as a whole before writing its beats: its title, what the first beat puts where, what the next adds. Only the first beat of a board writes a title (a written text in top-row, large): what this board explains. The camera shows a board whole and still: every board must read as a finished, composed picture."""

PATCH_NOTE = ("These boards failed a check. For each beat given, write its board again so that the complaints about it are fixed, keeping everything that already works (the same ids where the item stays). "
              "The items of a beat are in the order its narration says their words.")


def board_pass_system(aspect: str = "16:9", menu: str = "", *, new_drawings: int = 0, patch: bool = False, scenes: bool = False) -> str:
    """The system prompt of the board pass (or, with `patch`, of the repair of failing boards: the same text plus what to do with the complaints). `scenes` (R317): the boards are scenes of
    a general video, not a whiteboard video."""
    shape = SHAPE_TALL.format(aspect=aspect) if aspect in ("9:16", "4:5") else (SHAPE_WIDE if aspect == "16:9" else "")
    rule_list = RULES + "\n" + (NEW_DRAWINGS.format(n=new_drawings) if new_drawings > 0 else LIST_ONLY)
    parts = [(ROLE_SCENES if scenes else ROLE) + (("\n" + PATCH_NOTE) if patch else ""), BOARDS_SCENES if scenes else BOARDS, ITEMS + ("\n" + shape if shape else ""), rule_list, f"Drawing ids, by group:\n{menu}"]
    return "\n\n".join(p for p in parts if p)
