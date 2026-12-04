"""R426 (docs/STYLE_ROW_R426.md): which overlay goes on which scene, for the video's visual style. Deterministic, no model, no network, decided at PLAN time (the timeline step, after the R424 backdrops) and
written as one prop that engine/overlays.py draws:

    props["overlay"] = {"style", "calm"?, "title"?, "kicker"?, "panel"?, "lt"?, "ch"?}

It reads only what the planner already wrote (the scene types, the `alt` label of a picture, the `chapter` title of a beat, the title text) and the preset table of engine/visual_style.py, so the planner
line in the prompt (`visual_style.planner_line`) and this code agree, and when the planner gave no label or no chapter the overlay for it is simply absent: the scene is the one it always was.

  title scene (over its backdrop)       -> `title` layout of the style (left: kicker, title, rule, subtitle / pop: capitals and a chip); the kicker is the chapter label when the scene opens a chapter
  stat, counter, quote, definition      -> `kicker` (a small label in the video's language: en and es), unless the scene opens a chapter (then the chapter header)
  bullets, checklist, ranking, steps,   -> `panel` (glass panel) when the list has at most `panel_max` items
  versus (over a backdrop)
  image, clip                           -> `lt` lower third from the `alt` label (and a `place` / `date` when the scene has them), at most one per `lt_gap_s` seconds, never over a scene that has its own word
                                           R499: no name line at all in a script-mode video (the creator wrote every word) or a promo (`product-marketing` guide): only the "Illustrative image" notice;
                                           a CLIP's name line must be supported by the clip's own record (its ledger title: the stock site's title or tags), else it is dropped;
                                           R504: and it must be a proper name (a capitalised name, not a lone sentence-initial capital): a clip's description is no name line
  the first scene of a chapter          -> `ch` chapter header for the `hold` seconds (never on a list scene: its heading is there, never on the opener)
Only the footage look with the paper board (engine/backdrop_plan.applies): a whiteboard, cartoon, neon or night video draws its own sheet. A scene that already has an overlay keeps it.
"""
from typing import Any, Dict, List, Optional, Sequence

from common import ai_knobs

from . import scene_i18n, visual_style

LIST_TYPES = frozenset({"bullets", "checklist", "ranking", "steps", "versus"})
KICKER_TYPES = ("stat", "counter", "quote", "definition")
PICTURE_TYPES = ("image", "clip")
HEADER_TYPES = frozenset({"image", "clip", "gallery", "stat", "counter", "quote", "definition", "kinetic_text"})   # scenes a chapter header may sit on (never a list: its heading is at the top)
KICKERS = {"stat": {"en": "Key number", "es": "Dato clave"}, "counter": {"en": "By the numbers", "es": "En cifras"}, "quote": {"en": "In their words", "es": "Sus palabras"},
           "definition": {"en": "Definition", "es": "Definición"}}
CHAPTER = {"en": "Chapter", "es": "Capítulo"}
MIN_LT_S = 3.0
MIN_CH_S = 2.0
CARRY = 2
LABEL_MAX_CHARS = 80
_CUT = ",.;:|–—("
STOP = frozenset({"a", "an", "the", "of", "in", "on", "at", "to", "for", "with", "and", "or", "by", "from", "as", "its", "their", "his", "her",
                  "el", "la", "los", "las", "un", "una", "de", "del", "en", "y", "o", "con", "por", "para", "sus", "su"})


def _text(v: Any) -> str:
    return " ".join(str(v).split()) if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""


def label_of(props: Dict[str, Any], max_words: int, smart: bool = False) -> str:
    """The short name line of a picture: the planner's `alt` (or `caption` / `label`), cut at the first comma, colon or dash when what is left is still a phrase, at most `max_words` words and
    LABEL_MAX_CHARS characters, no trailing punctuation. "" when there is none."""
    for key in ("label", "caption", "alt"):
        s = _text(props.get(key))
        if s:
            break
    else:
        return ""
    cut = len(s)
    for ch in _CUT:
        i = s.find(ch)
        if i >= 12:
            cut = min(cut, i)
    words = s[:cut].split()[:max(1, max_words)]
    if smart and len(s[:cut].split()) > max(1, max_words):   # R449 (E7): a label that is too long is its head phrase ("Buzz Aldrin"), never cut in the middle of a phrase ("Buzz Aldrin standing on the lunar")
        from . import qa_defects_r449 as q9
        words = q9.short_label(s[:cut], max(1, max_words), LABEL_MAX_CHARS).split()
    while len(words) > 1 and words[-1].lower().strip(",.;:") in STOP:   # a label never ends on "in the" or "de la"
        words.pop()
    out = " ".join(words)
    while len(out) > LABEL_MAX_CHARS and len(words) > 1:
        words.pop()
        out = " ".join(words)
    return out.strip(" ,.;:-–—")[:LABEL_MAX_CHARS]


def second_line(props: Dict[str, Any]) -> str:
    """`place` (or `where`) and `date` (or `taken`) of a picture, joined by a dot: what the scene's own props carry; no such prop, no second line."""
    parts = [_text(props.get(k)) for k in ("place", "where")][:2]
    place = next((p for p in parts if p), "")
    date = next((p for p in (_text(props.get("date")), _text(props.get("taken"))) if p), "")
    return " · ".join(p for p in (place, date) if p)


NO_NAME_SKILLS = frozenset({"product-marketing"})   # R499: a promo names the business, never the stock picture


def no_name_lines(plan: Dict[str, Any]) -> bool:
    """R499 (docs/END_HOLD_AND_PICTURE_LABELS_2026-12-04.md, lead decision (c) of 4 Dec 2026): True when the system's pictures get NO name line: a script-mode video (the creator's own text,
    `plan.script_mode.mode == "creator_text"`: a documentary-style strap reads like a file description against the creator's words) and a video made with the `product-marketing` guide.
    The "Illustrative image" notice of a second choice is not a name and stays."""
    sm = plan.get("script_mode")
    if isinstance(sm, dict) and sm.get("mode") == "creator_text":
        return True
    return bool(NO_NAME_SKILLS & {str(s) for s in (plan.get("skills") or []) if isinstance(s, str)})


def clip_record(plan: Dict[str, Any], scene_id: Any) -> str:
    """R499: the clip's own record, read from its beat's media in the plan: the ledger title of the footage (Pixabay's tags, Pexels' or NASA's title; every clip of a montage). "" when there is none."""
    for b in plan.get("beats") or []:
        if isinstance(b, dict) and str(b.get("id")) == str(scene_id):
            m = b.get("media") if isinstance(b.get("media"), dict) else {}
            leds = [x for x in (m.get("ledgers") or []) if isinstance(x, dict)] or ([m["ledger"]] if isinstance(m.get("ledger"), dict) else [])
            return ". ".join(_text(x.get("title")) for x in leds if _text(x.get("title")))[:480]
    return ""


def _chapter_starts(scenes: Sequence[Dict[str, Any]], plan: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
    """scene index -> {"n": chapter number from 1, "title": the beat's chapter title} for every scene whose beat opens a chapter."""
    beats = {str(b.get("id") or "s%d" % (i + 1)): b for i, b in enumerate(plan.get("beats") or [])}
    out: Dict[int, Dict[str, Any]] = {}
    n = 0
    for i, sc in enumerate(scenes):
        b = beats.get(str(sc.get("id")))
        title = _text((b or {}).get("chapter"))[:80]
        if title:
            n += 1
            out[i] = {"n": n, "title": title}
    return out


def _items(props: Dict[str, Any]) -> Optional[int]:
    for k in ("items", "steps", "rows", "points"):
        v = props.get(k)
        if isinstance(v, list):
            return len(v)
    return None


def assign(scenes: List[Dict[str, Any]], plan: Dict[str, Any], style: Optional[str] = None) -> Dict[str, Any]:
    """Write `props.overlay` on every scene the style gives one; -> {"style", "scenes": n, "title", "kicker", "panel", "lt", "ch"} (counts). Scenes are changed in place (their props dict is replaced)."""
    style = style or str(plan.get("visual_style") or "")
    stats: Dict[str, Any] = {"style": style, "scenes": 0, "title": 0, "kicker": 0, "panel": 0, "lt": 0, "ch": 0}
    pre = visual_style.preset(style)
    if pre is None:
        return {**stats, "style": ""}
    from . import backdrop_plan

    if not backdrop_plan.applies(plan):
        return {**stats, "style": ""}
    lang = str(plan.get("language") or "en")[:2].lower()
    i18n = ai_knobs.on("scene_i18n_on")   # R447: the kicker and the chapter word in the video's language (fr, de, pt, it, nl, pl, fi as well as en and es); a plan made without the knob is drawn as before
    v2 = ai_knobs.on("sourcing_v2_on")   # R440: the picture notices and the chapter header on a map (a plan made without the knob is drawn as before)
    header_types = HEADER_TYPES | {"map", "diagram"} if v2 else HEADER_TYPES   # R449 (E9): a flow scene carries its chapter's header too (it came 4.9 s late, on the picture after it)
    calm = bool(plan.get("reduced_motion"))
    no_names = no_name_lines(plan)   # R499
    starts = _chapter_starts(scenes, plan)
    last_lt = -1e9
    pending: Optional[Dict[str, Any]] = None   # a chapter whose first scene could not carry its header (a list, a map): the next scene of the chapter that can, within CARRY scenes
    for i, sc in enumerate(scenes):
        props = sc.get("props") or {}
        typ = sc.get("type")
        if props.get("overlay"):
            continue
        dur = float(sc.get("duration") or 0.0)
        has_bd = isinstance(props.get("backdrop"), dict) and props["backdrop"].get("kind") in ("photo", "clip", "loop", "gradient")
        ov: Dict[str, Any] = {"style": style}
        own = bool(props.get("photo") or props.get("user_clip"))   # the person's own picture or clip: never labelled or covered by a plate (the style is for the pictures the system found)
        ch = starts.get(i)
        if ch:
            pending = {**ch, "at": i}
        elif pending is not None and i - pending["at"] > CARRY:
            pending = None
        label_ch = ""
        if pending and i18n and scene_i18n.chapter(lang):
            label_ch = f"{scene_i18n.chapter(lang)} {pending['n']}"
        elif pending and lang in CHAPTER:
            label_ch = f"{CHAPTER[lang]} {pending['n']}"
        elif pending:
            label_ch = f"{pending['n']:02d}"
        if typ == "title" and has_bd and _text(props.get("title")):
            ov["title"] = pre["title"]
            if i > 0 and ch and pre["kicker"]:   # (a title that opens a chapter: its kicker is the chapter label, the header is not needed)
                ov["kicker"] = label_ch
            if ch:
                pending = None
            stats["title"] += 1
        elif typ == "gallery" and v2 and "illustrative" in (props.get("pic_kinds") or []) and dur >= 2.0 and not own and not props.get("labels"):   # (R492: a gallery whose shots carry their own labels says it there)   # R449 (E2): a gallery that shows a second choice says so, as a lower third of the notice alone
            from . import qa_defects_r451 as q51
            ov["lt"] = {"v": pre["lower_third"], "a": q51.notice(lang, i18n), "t0": 0.7}
            stats["lt"] += 1
        elif typ in PICTURE_TYPES and v2 and props.get("word") and not own and props.get("pic_kind") == "illustrative" and dur >= 2.0:   # R451 (N2): a picture under a big number has no name line, but a picture that only illustrates still says so: the small notice alone
            from . import qa_defects_r451 as q51
            ov["lt"] = {"v": pre["lower_third"], "a": q51.notice(lang, i18n), "t0": 0.7, "sm": True}
            stats["lt"] += 1
        elif typ in LIST_TYPES and has_bd and pre["panel"]:
            n = _items(props)
            if n is None or n <= int(pre["panel_max"]):
                ov["panel"] = True
                stats["panel"] += 1
        elif typ in PICTURE_TYPES and not props.get("word") and not own:
            lab = "" if no_names else label_of(props, int(pre["label_words"]), smart=v2)
            start = float(sc.get("start") or 0.0)
            illus = props.get("pic_kind") == "illustrative"
            note = ""
            if v2:
                from . import qa_defects_r440 as qd, qa_defects_r451 as q51
                note = q51.notice(lang, i18n) if illus else ""
                if illus and (props.get("illustration") or (typ == "clip" and ai_knobs.on("pictures_choice_on"))):   # R521: only set by a plan with the creator's picture rule: a generated picture says "Illustration", generic footage "Illustrative footage"
                    note = scene_i18n.text("illustration" if props.get("illustration") else "illustrative_footage", lang) or note
                meta = str(props.get("pic_meta") or "")
                if meta and lab and qd.label_conflict(lab, meta, illus):   # R440 (D7): the label names a period or people the photograph's own title does not ("Han Great Wall" on a Ming wall): the photograph's own caption, else the neutral notice
                    lab = qd.real_caption(meta, int(pre["label_words"])) or note
                cap = str(props.get("pic_caption") or "")
                if lab and (meta or cap):   # R451 (N5): "Saturn V liftoff" over a photograph whose own title or caption says rollout, checkout or assembly (and no launch): the label says what the photograph shows
                    lab = q51.stage_label(lab, f"{meta}. {cap}") or lab
                if lab and (meta or cap):   # R464 (D1): "Astronaut on Moon" over a photograph whose own title and caption name no person: the rest of what the planner wrote
                    from . import qa_defects_r464 as q64
                    swapped = q64.people_label(lab, f"{meta}. {cap}", str(props.get("alt") or ""), strict=bool(props.get("spare_of")))
                    lab = lab if swapped is None else swapped
                if lab and (meta or cap) and lab != note:   # R487 (1): "Saturn V launch" over a press crowd, "President Kennedy" over a picture whose record names nobody: a label names only what the photograph's own record names
                    from . import qa_defects_r487 as q87
                    swapped = q87.supported_label(lab, meta, cap, props.get("credit"), str(props.get("alt") or ""), int(pre["label_words"]))
                    lab = lab if swapped is None else swapped
                if lab and typ == "clip" and lab != note:   # R499 (2) + R504: a stock clip's name line is only a PROPER name its own record supports (its ledger title: the stock site's title or tags); a description
                    from . import qa_defects_r487 as q87   # ("close view of a sleeping cat breathing gently", QA round 5), a name the record does not support, or a clip without a record: no name line, never swapped for the record's words
                    rec = ". ".join(x for x in (clip_record(plan, sc.get("id")), meta, cap) if x)
                    if not q87.clip_name_supported(lab, rec):
                        lab = ""
                if lab and typ != "clip" and lab != note and (meta or cap):   # R512 (2): a photograph's strap that is its record's own description sentence ("Intricate gold embroidery with waves and floral motifs") is no name: none (an illustration keeps the notice alone), as R492 ruled for clips
                    from . import qa_defects_r512 as q512
                    if q512.is_description(lab, f"{meta}. {cap}"):
                        lab = ""
                if lab and lab != note and qd.raw_title(lab):   # R503: whatever chose it, a file's or a camera's name is never drawn ("2014-10-18 Suckling His Blankey" over a cat, QA V3)
                    lab = ""
                if illus and not lab:
                    lab = note
            regular = dur >= MIN_LT_S and start - last_lt >= float(pre["lt_gap_s"])
            if v2 and not regular and dur >= MIN_LT_S:   # R464 (D3): the gap between two lower thirds only stops crowding: a picture whose neighbour carries no label gets its own
                from . import qa_defects_r464 as q64
                regular = q64.label_due(scenes, i, start, last_lt)
            if lab and ((v2 and illus and dur >= 2.0) or regular):   # R440 (D2): the notice of an illustration is never held back by the gap between two lower thirds
                ov["lt"] = {"v": pre["lower_third"], "a": lab, **({"b": second_line(props)} if second_line(props) else {}), "t0": 0.7}
                if illus and "b" not in ov["lt"] and (v2 or lang == "en") and lab != (note or "Illustrative image"):   # R430: a picture that only illustrates the kind of thing (not the place or period) says so (R440: in the video's language)
                    ov["lt"]["b"] = note or "Illustrative image"
                stats["lt"] += 1
                if regular or not (v2 and illus):   # R449: a notice placed past the gap does not hold back the next lower third (the Buzz Aldrin label went missing behind a repaired scene's notice)
                    last_lt = start
        if pending and i > 0 and typ in header_types and dur >= MIN_CH_S and "title" not in ov and "panel" not in ov and not own:
            ov["ch"] = {"v": "plate" if (typ == "map" and pre["chapter"] != "sticker") else pre["chapter"], "n": pending["n"], "k": label_ch, "t": pending["title"], "s": float(pre["chapter_s"]), **({"side": "r"} if typ in ("map", "diagram") else {})}
            stats["ch"] += 1
            ov.pop("kicker", None)
            pending = None
        elif typ in KICKER_TYPES and has_bd and pre["kicker"] and "title" not in ov:
            k = (scene_i18n.kicker(typ, lang) if i18n else "") or KICKERS.get(typ, {}).get(lang)
            if k:
                ov["kicker"] = k
                stats["kicker"] += 1
        if len(ov) == 1:
            continue
        if calm:
            ov["calm"] = True
        sc["props"] = {**props, "overlay": ov}
        stats["scenes"] += 1
    return stats
