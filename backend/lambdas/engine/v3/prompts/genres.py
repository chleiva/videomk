"""Genre guides for the beat-sheet stage: how to make ONE kind of video well, trimmed to at most 1,000 characters as rendered (the v2 guides are 1,000-1,800).

They are copies of engine/skills/*.md (the v2 files stay as they are: v2 reads them) with three changes: what the core prompt already says once (the hook, the through-line, the
ending, "never invent") is gone; the `visuals:` line (scene types) is dropped when the look has only one scene type; the `music:` line moved to the music prompt (prompts.music), where it
is used. The two always-on guides (publish quality, ten principles) are not here: their rules are in the core, once. The producer's ids are the same as in v2 (`engine/skills.py`)."""
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Dict, List, Optional, Sequence

from common import ai_knobs

from .case import Case

DIR = os.path.join(os.path.dirname(__file__), "genres")
MAX_CHARS = 1000
MAX_GUIDES = 2   # as in v2 (skills.MAX_PICKED); the beat sheet is normally given one

INTRO = "Craft guide for this kind of video:"


@dataclass(frozen=True)
class Genre:
    id: str
    name: str
    body: str
    visuals: str = ""
    music: str = ""
    visual_topic: bool = False   # a topic that is mostly places, nature, animals, history or how things look: its beats are carried by real pictures


@lru_cache(maxsize=1)
def load() -> Dict[str, Genre]:
    out: Dict[str, Genre] = {}
    for fn in sorted(os.listdir(DIR)):
        if not fn.endswith(".md"):
            continue
        text = open(os.path.join(DIR, fn), encoding="utf-8").read()
        m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
        if not m:
            continue
        head = {k.strip(): v.strip() for k, v in (line.split(":", 1) for line in m.group(1).splitlines() if ":" in line)}
        out[head["id"]] = Genre(head["id"], head.get("name", head["id"]), m.group(2).strip(), head.get("visuals", ""), head.get("music", ""), head.get("visual", "").lower() == "true")
    return out


def genre_ids() -> List[str]:
    return sorted(load())


def _visual_note(case: Case) -> str:
    """The density of real pictures for a visual topic, said here and only here (v2 said it in three places and contradicted itself: 'one beat in three', 'sparingly', 'nearly every beat')."""
    parts = []
    if case.images:
        parts.append("a photograph or a gallery for what the narration names")
    if case.clips:
        parts.append("a clip or a montage for motion and atmosphere (about one beat in three, never every beat)")
    if not parts:
        return ""
    if ai_knobs.on("sourcing_v2_on"):   # R430: the density, said once and plainly (the owner's Silk Road video: 2 pictures in 6 scenes, a row of pills for five empires, a timeline with one date twice)
        return ("VISUAL TOPIC: at least two beats in three carry a real picture, about one new picture every 7 seconds: " + " and ".join(parts) + ". Name something concrete in the narration of each of these beats "
                "(a place, a building, a person, an object, a landscape: 'the walls of Xi'an', not 'the city') so there is a picture to find. A map only for where things are or a route, with the cities in order named "
                "in the narration; a diagram only for a real mechanism or structure, never for a list of places or empires, never for the parts of one thing stacked or nested; a timeline only for three or more different dates; charts, counters and cards only for a number or an idea. "
                "For a history, an event or a journey make three beats in four carry a picture. A beat that names two or three things or people (the three astronauts, the empires of a route) can carry a gallery of two or three photographs instead of one. "
                "Never more than two beats in a row without a real picture: a title, quote, statistic, kinetic text, diagram or timeline between pictures is fine, three in a row (ten seconds of story with nothing to look at) is not.")
    return "VISUAL TOPIC: most beats carry a real picture: " + " and ".join(parts) + "; charts, counters and cards only for the few beats about a number or an idea."


def genre_guide(ids: Sequence[str], case: Optional[Case] = None, *, visual_topic: Optional[bool] = None) -> str:
    """The guide text for the producer's pick(s), `ids` as returned by the skill selection (unknown ids and the always-on ones are ignored). `visual_topic` overrides the guide's own flag
    (the small decision step can mark any topic as a visual one). Empty when there is nothing to say."""
    case = case or Case()
    known = load()
    picked = [known[i] for i in dict.fromkeys(ids) if i in known][:MAX_GUIDES]
    if not picked:
        return ""
    one_look = case.look in ("whiteboard", "cartoon")
    parts = []
    for g in picked:
        text = f"### {g.name}\n{g.body}"
        if g.visuals and not one_look:
            text += f"\n- Visuals (menu types only): {g.visuals}."
        parts.append(text)
    vis = visual_topic if visual_topic is not None else any(g.visual_topic for g in picked)
    note = _visual_note(case) if vis and not one_look and not case.photos else ""
    return INTRO + "\n\n" + "\n\n".join(parts) + (("\n" + note) if note else "")


def music_hint(ids: Sequence[str]) -> str:
    """What the guides say about the music, for the music prompt."""
    known = load()
    return "; ".join(known[i].music for i in dict.fromkeys(ids) if i in known and known[i].music)


def craft_guide(ids: Sequence[str]) -> str:
    """The editorial craft of the producer's pick(s) for the treatment stage: how to make this kind of video well (its story, its facts, its care), nothing about pictures or scene types (the
    `visuals:` line and the visual-topic note stay with the beat sheet). Empty when there is nothing to say."""
    known = load()
    picked = [known[i] for i in dict.fromkeys(ids) if i in known][:MAX_GUIDES]
    if not picked:
        return ""
    return INTRO + "\n\n" + "\n\n".join(f"### {g.name}\n{_editorial(g.body)}" for g in picked)


_NOT_EDITORIAL = re.compile(r"\b(pause|pauses|music)\b", re.I)


def _editorial(body: str) -> str:
    """The guide's lines without the ones about held pictures and music (the producer plans what is said, not how it is staged or scored; those lines stay in the beat sheet's guide)."""
    return "\n".join(line for line in body.splitlines() if not _NOT_EDITORIAL.search(line))
