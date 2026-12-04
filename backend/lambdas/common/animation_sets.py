"""R538 (docs/ANIMATION_SETS_BUILD_R538.md, the design docs/ANIMATION_SETS_R536.md with the owner's decisions of 4 Dec 2026): the TWO ANIMATION SETS of the cartoon look.

    cartoon      "Cartoon" / "Dibujos animados": the old ten (six animals and the four people Inés, David, Priya, Mateo) on the drawn places (the catalog, the tall drawn places
                 of R458, the drawn meadow and beach floors); for children, stories and fun
    presenters   "Presenters" / "Presentadores": the five realistic humans (Amara, Elena, Daniel, Kenji, Samuel) in the five rooms of R437; for work, training and serious topics

On the wire the look stays `look: "cartoon"` for both (every engine check keys on it) and the set is the new field `cast_set`: "cartoon" | "presenters" | "auto".
  * absent (every old app, saved draft, edit, "make another"): DERIVED, never guessed: the characters picked decide (the set of the first one; a human -> presenters,
    one of the ten -> cartoon), else cartoon: exactly today's behaviour.
  * "auto": the fixed rule below picks the set (`settle`). The launcher also sets it when the look is Auto and the request ASKS for animated characters or presenters in words
    (`asks_animation`, nine languages): the only way Auto starts an animation (the owner's decision 2). A children's topic alone never does (R319 stays for it).
  * a cast that contradicts an explicit set, or mixes the sets, is refused (400) for a client that sends `cast_set`.

The Auto rule (`settle`, deterministic, no model call, never over an explicit choice, R519): explicit set or characters > children (skill kids-family, a children word, the
brief's audience) > fun or story (skill funny-light, fun or story words) > work and serious (seven skills, a work word) > the brief's tone > Cartoon.

Automatic never mixes the two worlds (engine/art_direction.stand_backdrops): Cartoon stands on drawn places only, Presenters in the rooms only (chosen by topic, `rooms_for`), and a
lone presenter's partner comes from the same set (`partners`). An explicit Background or character choice is always kept.

Knob `animation_sets_on` (QA on, production off). Off: nothing here is called; every reader returns today's answer byte for byte (tests/animation_sets_r538_golden.py).
Pure: no engine import, no AWS, no model.
"""
import json
import os
import re
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Optional

KNOB = "animation_sets_on"
STAGE_DEFAULT_ENV = "PLANS_ANIMATION_SETS_DEFAULT"
FIELD = "cast_set"
SETS = ("cartoon", "presenters")
VALUES = SETS + ("auto",)
WORDS_FLAG = "anim_words"            # set by the launcher only: the look became cartoon because the words asked for animated characters (the brief and the record say "words")
PEOPLE = ("ines", "david", "priya", "mateo")
ANIMALS = ("fox", "owl", "bear", "cat", "parrot", "turtle")
CARTOON_CAST = ANIMALS + PEOPLE     # the picker's order for the Cartoon row: animals first (doc 5.5)
PRESENTERS_CAST = ("amara", "elena", "daniel", "kenji", "samuel")
HUMAN_DEFAULT = "amara"
PARTNER_H = {"amara": "daniel", "daniel": "amara", "elena": "kenji", "kenji": "elena", "samuel": "amara"}
THIRD_H = {"amara": "kenji", "daniel": "elena", "elena": "samuel", "kenji": "amara", "samuel": "elena"}
ROOM_DEFAULT = "studio_neutral"
# The drawn places the Background picker shows for Cartoon: one catalog scene per family of shapes (landscape serves 16:9 and 1:1, tall serves 9:16 and 4:5, engine/vector_policy.SCENE_SHAPE).
# Every scene here holds one, two and three characters in both shapes of its family (tests/test_animation_sets_r538.py checks engine/stand_zone.holds) and has no held-back motion.
PLACES: Dict[str, Dict[str, str]] = {
    "forest": {"16:9": "autumn_forest_path", "9:16": "tall_forest_clearing"},
    "city": {"16:9": "suburb_street_morning", "9:16": "tall_city_street"},
    "school": {"16:9": "school_building_exterior", "9:16": "tall_classroom"},
    "space": {"16:9": "moon_base_surface", "9:16": "tall_moon_surface"},
    "rainbow": {"16:9": "rainbow_meadow", "9:16": "tall_rainbow_vertical"},
    "meadow": {"16:9": "flower_meadow"},
    "farm": {"16:9": "dairy_farm_barn"},
    "garden": {"16:9": "health_clinic_garden"},
    "mountains": {"9:16": "tall_mountain_village"},
    "harbour": {"9:16": "tall_harbour_quay"},
    "castle": {"9:16": "tall_castle_tower"},
}
PLACE_ORDER = ("forest", "city", "school", "space", "rainbow", "meadow", "farm", "garden", "mountains", "harbour", "castle")
SCENE_SHAPE = {"16:9": "16:9", "9:16": "9:16", "1:1": "16:9", "4:5": "9:16"}   # = engine/vector_policy.SCENE_SHAPE (a test pins the two together)
SHAPES = ("16:9", "9:16", "1:1", "4:5")
_THUMBS: Optional[Dict[str, Dict[str, str]]] = None


class Invalid(ValueError):
    """A `cast_set` (or a cast with it) that is not in the contract: HTTP 400 with this message."""


# ------------------------------------------------------------------------------------------------ the knob
def enabled(cfg: Optional[Dict[str, Any]] = None) -> bool:
    """The request side passes the plans config; the plan step reads the run's `ai` knobs (common/ai_knobs, set from the stored request)."""
    if cfg is not None:
        return isinstance(cfg, dict) and cfg.get(KNOB) is True
    from common import ai_knobs
    return ai_knobs.on(KNOB)


# ------------------------------------------------------------------------------------------------ data
@lru_cache(maxsize=1)
def data() -> Dict[str, Any]:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "animation_sets.json"), encoding="utf-8") as f:
        return json.load(f)


def _entry_re(entry: str) -> str:
    parts = []
    for tok in entry.strip().lower().split():
        if tok.endswith("*"):
            parts.append(re.escape(tok[:-1]) + r"\w*")
        else:
            parts.append(re.escape(tok) + r"(?:s|es)?")
    return r"\s+".join(parts)


@lru_cache(maxsize=256)
def _compiled(entries: tuple) -> Optional["re.Pattern[str]"]:
    if not entries:
        return None
    alts = sorted((_entry_re(e) for e in entries), key=len, reverse=True)
    return re.compile(r"(?<![\w'])(?:" + "|".join(alts) + r")(?![\w])", re.I | re.U)


def _langs(language: Optional[str]) -> List[str]:
    """The lists read for a request: English always, plus the request's own language (never another language's list)."""
    lang = str(language or "en").lower()[:2]
    return ["en"] + ([lang] if lang != "en" and lang in data()["langs"] else [])


def find(text: Any, kind: str, language: Optional[str] = None, *, every_language: bool = False) -> Optional[str]:
    """The first word of the list `kind` (children, story, fun, work, tone_serious, tone_fun, anim, who) in the text, or None. `every_language`: all nine lists (only for the
    narrow animation words, whose stems do not collide between languages)."""
    t = " ".join(str(text or "").split())
    if not t:
        return None
    langs = list(data()["langs"]) if every_language else _langs(language)
    for lang in langs:
        rx = _compiled(tuple(data()["langs"][lang].get(kind) or ()))
        m = rx.search(t) if rx else None
        if m:
            return m.group(0)
    return None


def _neg_before(text: str, start: int) -> bool:
    """A negation in the three words before a match ("no animated characters", "sin personajes animados", "ohne Zeichentrickfiguren")."""
    before = text[:start].split()[-3:]
    rx = _compiled(tuple(data()["negation"]))
    return bool(rx and rx.search(" ".join(before)))


def asks_animation(text: Any) -> Optional[str]:
    """Does the request ASK for animated characters or presenters in words? The evidence or None. An animation word and a character word within three words of each other, in
    either order ("animated presenters", "cartoon characters explain", "personajes animados", "animierte Figuren", "postaci animowane"), or one compound word
    ("Zeichentrickfiguren"), in any of the nine video languages, not negated. A children's topic, a story or an animal named alone never asks for it (R319, R323)."""
    t = " ".join(str(text or "").split())
    if not t:
        return None
    anim = _compiled(tuple(e for lang in data()["langs"].values() for e in lang.get("anim") or ()))
    who = _compiled(tuple(e for lang in data()["langs"].values() for e in lang.get("who") or ()))
    comp = _compiled(tuple(data()["compounds"]))
    for m in comp.finditer(t) if comp else ():
        if not _neg_before(t, m.start()):
            return m.group(0)
    if anim is None or who is None:
        return None
    for m in anim.finditer(t):
        after = " ".join(t[m.end():].split()[:3])
        w = who.search(after)
        if w and not _neg_before(t, m.start()):
            return " ".join((m.group(0) + " " + after[:w.end()]).split())
        head = t[:m.start()]
        before = " ".join(head.split()[-3:])
        w = who.search(before)
        if w:
            start = len(head.rstrip()) - len(before) + w.start()
            if not _neg_before(t, max(0, start)):
                return " ".join((before[w.start():] + " " + m.group(0)).split())
    return None


# ------------------------------------------------------------------------------------------------ the sets of characters
def set_of(cid: Any) -> Optional[str]:
    if cid in PRESENTERS_CAST:
        return "presenters"
    if cid in CARTOON_CAST:
        return "cartoon"
    return None


def set_of_cast(ids: Optional[Iterable[Any]]) -> Optional[str]:
    """The set a cast belongs to: the set of its FIRST character (an old client that mixes the sets keeps working; the first one decides the places)."""
    for cid in ids or ():
        s = set_of(cid)
        if s:
            return s
    return None


def mixed(ids: Optional[Iterable[Any]]) -> bool:
    return len({set_of(c) for c in ids or () if set_of(c)}) > 1


def members(set_id: str) -> tuple:
    return PRESENTERS_CAST if set_id == "presenters" else CARTOON_CAST


# ------------------------------------------------------------------------------------------------ the request (launcher and quote: sf_launcher.validate_options)
def parse(body: Dict[str, Any], chosen: Dict[str, Any], cfg: Optional[Dict[str, Any]], prompt: Any = None) -> Dict[str, Any]:
    """The set part of a create request, validated, while the knob is on: {} or {"look": "cartoon"?, "cast_set": ..., "anim_words"?: True}. `chosen` is what common/look_choice.parse
    already returned. Raises Invalid. `cast_set` is price-token neutral: it never changes the look (cartoon), so the price class is the cartoon one either way."""
    out: Dict[str, Any] = {}
    raw = body.get(FIELD)
    look = chosen.get("look")
    if raw is not None:
        if not isinstance(raw, str) or raw not in VALUES:
            raise Invalid(f"'{FIELD}' must be one of: " + ", ".join(VALUES))
        if look in ("real", "whiteboard"):
            raise Invalid(f"'{FIELD}' is only for the look 'cartoon'")
        cast = list(chosen.get("cast") or [])
        if raw in SETS:
            if mixed(cast):
                raise Invalid("pick characters from one set: " + ", ".join(SETS))
            if cast and set_of_cast(cast) != raw:
                raise Invalid(f"the characters picked are not in the set '{raw}'")
        if raw == "presenters":
            from common import presenter_humans
            if not presenter_humans.visible_ids(cfg):
                raise Invalid(f"'{FIELD}' must be one of: cartoon, auto")
        if not look:
            out["look"] = "cartoon"   # choosing a set IS choosing the cartoon look (as choosing a cast is)
        out[FIELD] = raw
        return out
    if look or body.get("style") in ("cartoon", "real", "whiteboard") or (isinstance(body.get("presenter"), str) and body["presenter"] not in ("auto",)):
        return out   # a look (or the older fields) was chosen: nothing is read from the words
    said = asks_animation(prompt if prompt is not None else body.get("prompt"))
    if said:
        out.update({"look": "cartoon", FIELD: "auto", WORDS_FLAG: True})
    return out


# ------------------------------------------------------------------------------------------------ the rule (the plan step: engine/art_direction._decide)
def _brief_text(brief: Any, keys: Iterable[str]) -> str:
    return " ".join(str(brief.get(k) or "") for k in keys) if isinstance(brief, dict) else ""


def settle(options: Optional[Dict[str, Any]], cast: Optional[List[str]], prompt: Any, skill_ids: Optional[Iterable[str]] = None, language: Optional[str] = None,
           *, humans_ok: bool = True) -> Dict[str, Any]:
    """The set of a cartoon video: {"set", "by": "form" | "cast" | "default" | "auto", "why": code, "evidence"?}.
      form     the creator chose the set (`cast_set` cartoon | presenters)
      cast     the characters picked decide (old clients, saved drafts, edits; also an explicit `cast` beside `cast_set: auto`)
      default  nothing said (every old client's Cartoon): Cartoon, exactly as before
      auto     `cast_set: auto` (the words asked for animated characters, or a client let Auto choose): the fixed rule, children > fun or story > work > tone > Cartoon
    `humans_ok`: the human presenters may be used in this run (knob presenter_humans_on); a rule that lands on Presenters without them is Cartoon (`presenters_not_available`)."""
    o = options or {}
    raw = o.get(FIELD)
    if raw in SETS:
        return {"set": raw, "by": "form", "why": "you"}
    by_cast = set_of_cast(cast)
    if by_cast:
        return {"set": by_cast, "by": "cast", "why": "characters"}
    if raw != "auto":
        return {"set": "cartoon", "by": "default", "why": "default"}
    ids = set(skill_ids or ())
    sk = data()["skills"]
    brief = o.get("brief") if isinstance(o.get("brief"), dict) else {}
    audience = _brief_text(brief, ("audience",))
    tone = _brief_text(brief, ("tone", "audience"))
    text = str(prompt or "")

    def pick(set_id: str, why: str, evidence: Optional[str] = None) -> Dict[str, Any]:
        if set_id == "presenters" and not humans_ok:
            return {"set": "cartoon", "by": "auto", "why": "presenters_not_available"}
        return {"set": set_id, "by": "auto", "why": why, **({"evidence": evidence} if evidence else {})}

    if ids & set(sk["children"]):
        return pick("cartoon", "children", "kids-family")
    for src in (text, audience):
        ev = find(src, "children", language)
        if ev:
            return pick("cartoon", "children", ev)
    ev = find(text, "story", language)
    if ev:
        return pick("cartoon", "story", ev)
    if ids & set(sk["fun"]):
        return pick("cartoon", "fun", "funny-light")
    ev = find(text, "fun", language)
    if ev:
        return pick("cartoon", "fun", ev)
    work = sorted(ids & set(sk["work"]))
    if work:
        return pick("presenters", "business", work[0])
    ev = find(text, "work", language)
    if ev:
        return pick("presenters", "business", ev)
    ev = find(tone, "tone_serious", language)
    if ev:
        return pick("presenters", "serious", ev)
    ev = find(tone, "tone_fun", language)
    if ev:
        return pick("cartoon", "fun", ev)
    return pick("cartoon", "default")


def human_cast(prompt: Any, skill_ids: Optional[Iterable[str]] = None, language: Optional[str] = None) -> str:
    """The presenter of a Presenters video cast by itself (doc 5.2): careers and HR -> Samuel, research -> Elena, economy and finance -> Daniel, product and tech -> Kenji, else
    by the kind of video, else Amara (business)."""
    text = " ".join(str(prompt or "").split())
    hm = data()["humans"]
    for cid in hm["_order"]:
        rx = _compiled(tuple(hm[cid]))
        if rx and rx.search(text):
            return cid
    for sid in skill_ids or ():
        if sid in data()["human_skills"]:
            return data()["human_skills"][sid]
    return HUMAN_DEFAULT


def partners(first: str) -> List[str]:
    """Who may join a lone character, best first, always from the SAME set (a human presenter is never paired with Inés)."""
    if first in PRESENTERS_CAST:
        out = [PARTNER_H[first], THIRD_H[first]]
        return out + [c for c in PRESENTERS_CAST if c not in out and c != first]
    return []


# ------------------------------------------------------------------------------------------------ places
def is_room_scene(scene_id: Any) -> bool:
    """A scene of the five presenter rooms (R437): `<room>_<shape>`."""
    from common import stage_background as sb
    return isinstance(scene_id, str) and any(scene_id == sb.catalog_id(b, a) for b in sb.BACKDROPS for a in sb.SHAPES)


def in_set(scene_id: Any, set_id: Optional[str]) -> bool:
    """May characters of this set stand on this scene under Automatic? Presenters: the rooms only. Cartoon: everything else (drawn places, the drawn floors)."""
    if set_id == "presenters":
        return is_room_scene(scene_id)
    if set_id == "cartoon":
        return not is_room_scene(scene_id)
    return True


def rooms_for(prompt: Any) -> List[str]:
    """The five rooms, the topic's own first (doc 5.2): home office for remote work, meeting room for meetings and sales, loft for start-ups, office for teams, studio otherwise."""
    from common import stage_background as sb
    text = " ".join(str(prompt or "").split())
    rm = data()["rooms"]
    first = next((b for b in rm["_order"] if _compiled(tuple(rm[b])).search(text)), ROOM_DEFAULT)
    rest = ([ROOM_DEFAULT] if first != ROOM_DEFAULT else []) + [b for b in sb.BACKDROPS if b not in (first, ROOM_DEFAULT)]
    return [first] + rest


def is_place(v: Any) -> bool:
    return isinstance(v, str) and v in PLACES


def place_scene(place: str, aspect: Any) -> Optional[str]:
    """The catalog scene of a drawn place in the video's shape, or None when the place is not drawn for that shape."""
    return (PLACES.get(place) or {}).get(SCENE_SHAPE.get(aspect if aspect in SCENE_SHAPE else "16:9", "16:9"))


def place_aspects(place: str) -> List[str]:
    return [a for a in SHAPES if place_scene(place, a)]


def place_thumbs() -> Dict[str, Dict[str, str]]:
    """{place: {aspect: data URI}} (common/animation_places_thumbs.json, built by scripts/animation_places_thumbs.py from the shipped and catalog pictures)."""
    global _THUMBS
    if _THUMBS is None:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "animation_places_thumbs.json"), encoding="utf-8") as f:
                _THUMBS = json.load(f)
        except (OSError, ValueError):
            _THUMBS = {}
    return _THUMBS


def shown_aspects(place: str) -> List[str]:
    """The shapes a drawn place is OFFERED in: drawn for the shape and with a real picture of it in the thumbnails file (a place whose picture is only a palette card, because
    its catalog package was not on hand when the file was built, is not offered in that shape until scripts/animation_places_thumbs.py is run with the packages)."""
    th = place_thumbs()
    kind = (th.get("_kind") or {}).get(place) or {}
    return [a for a in place_aspects(place) if (th.get(place) or {}).get(a) and kind.get(a, "picture") == "picture"]


def place_options(t: Any) -> List[Dict[str, Any]]:
    th = place_thumbs()
    out = []
    for p in PLACE_ORDER:
        shown = shown_aspects(p)
        if shown:
            out.append({"id": p, "label": t(f"cap.place.{p}"), "aspects": shown, "thumbnails": {a: th[p][a] for a in shown}})
    return out


# ------------------------------------------------------------------------------------------------ capabilities (capabilities_api.handler, knob on only)
def decorate(looks: Dict[str, Any], loc: str, cfg: Optional[Dict[str, Any]]) -> None:
    """Adds the two sets to `capabilities.looks` (in place), only while the knob is on: `looks.sets` (the two tiles, what each sends), `looks.cast.sets` (the cast grouped by set,
    animals first in Cartoon) and `set` on every member, `looks.backdrop.by_set` (drawn places for Cartoon, rooms for Presenters, each with its Automatic), and the cartoon tile's
    label "Cartoon". Old fields stay as they were, so an older app sees what it saw."""
    from common import i18n, presenter_humans
    t = lambda k, **kw: i18n.t(k, loc, **kw)   # noqa: E731
    humans = presenter_humans.visible_ids(cfg)
    look = looks.get("look") or {}
    cartoon_tile = next((o for o in look.get("options") or [] if o.get("id") == "cartoon"), None)
    on = bool(cartoon_tile.get("available")) if cartoon_tile else False
    if cartoon_tile is not None:
        cartoon_tile["label"] = t("cap.set.cartoon")
        cartoon_tile["sets"] = ["cartoon", "presenters"] if humans else ["cartoon"]
    looks["sets"] = {
        "param": FIELD, "default": None, "look": "cartoon", "available": on, "title": t("cap.set.title"),
        "options": [{"id": s, "label": t(f"cap.set.{s}"), "note": t(f"cap.set.{s}_note"), "look": "cartoon", "cast_set": s,
                     "cast_title": t(f"cap.set.cast_title.{s}"), "cast": list(members(s)) if s == "cartoon" else [c for c in PRESENTERS_CAST if c in humans],
                     "available": on and (s == "cartoon" or bool(humans))} for s in SETS],
        "auto": {"param_value": "auto", "note": t("cap.set.auto_note")},
    }
    cast = looks.get("cast")
    if isinstance(cast, dict):
        for m in cast.get("members") or []:
            m["set"] = set_of(m.get("id"))
        listed = {m.get("id") for m in cast.get("members") or []}
        cast["sets"] = [{"id": s, "label": t(f"cap.set.{s}"), "title": t(f"cap.set.cast_title.{s}"), "members": [c for c in members(s) if c in listed]} for s in SETS]
        cast["one_set"] = True   # a cast is picked from one set (the server refuses a mixed cast that comes with `cast_set`)
    bd = looks.get("backdrop")
    if isinstance(bd, dict) and bd.get("available"):
        bd["by_set"] = {
            "cartoon": {"auto": {"label": t("cap.backdrop.auto"), "note": t("cap.set.backdrop_auto.cartoon")}, "picked_note": t("cap.set.backdrop_picked.cartoon"),
                        "options": place_options(t), "custom": None},
            "presenters": {"auto": {"label": t("cap.backdrop.auto"), "note": t("cap.set.backdrop_auto.presenters")}, "picked_note": t("cap.set.backdrop_picked.presenters"),
                           "options": [dict(o, aspects=list(SHAPES)) for o in bd.get("options") or []], "custom": bd.get("custom")},
        }


# ------------------------------------------------------------------------------------------------ the delivery record (common/delivery.py)
SET_NAMES = {"cartoon": {"en": "Cartoon", "es": "Dibujos animados", "ko": "만화", "ja": "アニメ"},
             "presenters": {"en": "Presenters", "es": "Presentadores", "ko": "발표자", "ja": "プレゼンター"}}
WHY_TEXT = {
    "children": {"en": "the video is for children", "es": "el video es para niños", "ko": "어린이를 위한 영상이어서", "ja": "子ども向けの動画のため"},
    "story": {"en": "it is a story", "es": "es un cuento", "ko": "이야기여서", "ja": "物語のため"},
    "fun": {"en": "the topic is light and fun", "es": "el tema es ligero y divertido", "ko": "주제가 가볍고 재미있어서", "ja": "トピックが楽しく軽い内容のため"},
    "business": {"en": "the topic is business", "es": "el tema es de negocios", "ko": "주제가 비즈니스여서", "ja": "トピックがビジネスのため"},
    "serious": {"en": "the tone is serious", "es": "el tono es serio", "ko": "어조가 진지해서", "ja": "トーンが真面目なため"},
    "default": {"en": "nothing pointed to work or business", "es": "nada apuntaba a trabajo o negocios", "ko": "업무나 비즈니스 주제가 아니어서", "ja": "仕事やビジネスの話題ではないため"},
    "presenters_not_available": {"en": "the presenters are not available here yet", "es": "los presentadores aún no están disponibles aquí", "ko": "발표자를 아직 사용할 수 없어서", "ja": "プレゼンターがまだ利用できないため"},
}
LINE_TEXT = {"en": "Look: {set} (chosen automatically because {why}).", "es": "Estilo: {set} (elegido automáticamente porque {why}).",
             "ko": "스타일: {set} ({why} 자동으로 선택했어요).", "ja": "スタイル: {set}（{why}自動で選択）。"}


def record(look: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The delivery entry for a set Auto picked between the two (only then: a chosen or derived set says nothing new). None otherwise."""
    cs = (look or {}).get(FIELD) if isinstance(look, dict) else None
    if not isinstance(cs, dict) or cs.get("by") != "auto" or (look or {}).get("applied") != "cartoon":
        return None
    return {"field": "look", "status": "applied", "asked": "cartoon", "delivered": cs.get("set"), "source": "product", "reason": "look_set_auto", FIELD: cs.get("set"),
            "set_why": cs.get("why")}


def line(entry: Dict[str, Any], loc: str) -> str:
    loc = loc if loc in LINE_TEXT else "en"
    name = (SET_NAMES.get(str(entry.get(FIELD))) or {}).get(loc) or str(entry.get(FIELD) or "")
    why = (WHY_TEXT.get(str(entry.get("set_why"))) or WHY_TEXT["default"])[loc]
    return LINE_TEXT[loc].format(set=name, why=why)
