"""The delivery record of a video: what was asked, what was delivered, and why (docs/AI_FLOW_REDESIGN.md sections 4.8 and 7, slice 1).

Until now the plan step described every swap it made as a free-text sentence in a `warnings` list that only reached the server log ("beat 4: scene replaced (...)"). Nothing could
count, translate or show those sentences. This module gives them TYPED CODES and builds one list per video from what already happens:

    {"field": "elements.chart", "asked": "chart", "delivered": "text card", "status": "adapted", "reason": "scene_invalid", "code": "scene_replaced", "scene": 4}
    {"field": "music", "asked": "none", "source": "form", "delivered": "none", "status": "applied"}
    {"field": "facts", "status": "not_checked", "reason": "fact_check_own_media"}

Three pieces:
  * `note(code, text, **data)` makes a warning that is still the same sentence (a `str`, so every caller, filter and test that reads the text is unchanged) and also carries its
    code and data. `classify` reads the code of any warning: a typed note directly, an older free-text sentence through the pattern table `PATTERNS`. Nothing is ever dropped:
    a sentence nobody typed yet is `other` (counted in the log, not part of the record: it has no plain line).
  * `build(...)` composes the record of a plan from the typed notes, the typed switches of the request (music, captions, language, own media only), the look the video got, and
    (slice 2) the resolved Creative Brief. `dumps` / `loads` keep it on the video row; the plan file carries the same list as `plan["delivery"]`.
  * `view(item, locale)` is what the API returns for a FINISHED video: the same entries plus one plain line each in English or Spanish (`line`), composed here from the reason key.

Status is one of: applied, adapted, not_available, not_checked, ignored. Pure: no model, no AWS, no clock.
Knob: `delivery_record_on` (common/plans.py, travels with the `ai` knobs). Off: no record is built or stored and the API answer is what it was. The typed notes themselves are
always produced (they are the same strings as before).
"""
import json
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

KNOB = "delivery_record_on"
STATUSES = ("applied", "adapted", "not_available", "not_checked", "ignored")
MAX_ENTRIES = 40          # the row keeps a compact list: the first 40 entries (a video has rarely more than ten)
MAX_ROW_CHARS = 12000     # and never more than this as JSON (a DynamoDB row is small)
_TEXT_CAP = 160


class Note(str):
    """A plan-step warning with a typed code. It IS the sentence (`str`), so `"twice in a row" in w`, `w.startswith("look ")`, logging and JSON all work as before."""
    code: str
    data: Dict[str, Any]

    def __new__(cls, text: str, code: str, **data: Any) -> "Note":
        obj = super().__new__(cls, text)
        obj.code = code
        obj.data = {k: v for k, v in data.items() if v is not None}
        return obj


def note(code: str, text: str, **data: Any) -> Note:
    return Note(text, code, **data)


# code -> (field, status, reason, delivered). `field` may contain {asked}: the scene type the note names ("elements.chart"). status None = information only, not part of the record.
CODES: Dict[str, Tuple[str, Optional[str], Optional[str], Optional[str]]] = {
    "scene_replaced":            ("elements.{asked}", "adapted", "scene_invalid", "text card"),
    "scene_over_element_budget": ("elements.{asked}", "adapted", "element_budget", "text card"),
    "scene_over_image_budget":   ("pictures", "adapted", "image_budget", "text card"),
    "gallery_trimmed":           ("pictures", "adapted", "image_budget", "fewer photographs"),
    "clip_to_image_news":        ("elements.clip", "adapted", "no_footage_current_events", "photograph"),
    "clip_to_image_long":        ("elements.clip", "adapted", "narration_too_long_for_footage", "photograph"),
    "montage_reduced":           ("elements.clip", "adapted", "narration_too_short_for_montage", "fewer clips"),
    "photo_missing":             ("pictures", "adapted", "photo_not_found", "another scene"),
    "beat_dropped":              ("script", "adapted", "scene_dropped", "scene removed"),
    "narration_truncated":       ("script", "adapted", "scene_over_word_limit", "shortened"),
    "silence_adjusted":          ("script", "adapted", "pause_limit", "fewer pauses"),
    "voices_adjusted":           ("voice", "adapted", "voice_closest", "closest voice"),
    "length_extended":           ("length_s", "adapted", "script_lengthened", "lengthened"),
    "length_cut":                ("length_s", "adapted", "script_shortened", "shortened"),
    "facts_rewritten":           ("facts", "adapted", "fact_not_supported", "stated generally"),
    "opening_changed":           ("pictures", "adapted", "opening_picture", "opening picture"),
    "look_converted":            ("look", "adapted", "look_kept", "scenes converted"),
    "look_repair_failed":        ("look", "adapted", "look_repair_failed", "left as written"),
    "cartoon_dropped":           ("look", "adapted", "cartoon_select_in_form", "real"),
    "board_written":             ("elements.{asked}", "adapted", "written_on_board", "written on the board"),
    "board_labels":              ("elements.drawing", "adapted", "drawing_not_in_library", "written label"),
    "board_other_type":          ("look", "adapted", "board_kept_other_scene", "another scene type"),
    "board_to_normal":           ("board_scenes", "adapted", "board_limits", "normal scene"),
    "presenter_adjusted":        ("look", "adapted", "presenter_placed", "presenter scene"),
    "language_line_kept":        ("language", "adapted", "line_in_other_language", "line kept"),
    "polyglot_note":             ("language", "adapted", "languages_adapted", "adapted"),
    "own_media_converted":       ("pictures", "adapted", "own_media_only", "your own media"),
    "own_media_repaired":        ("pictures", "adapted", "own_media_missing_repaired", "your media added"),
    "own_media_placed":          ("pictures", "adapted", "own_media_placed", "placed by the rules"),
    "timeline_order":            ("pictures", "adapted", "capture_time_order", "ordered by time"),
    "vector_adjusted":           ("look", "adapted", "cartoon_scene_limit", "another scene"),
    # ---- slice 6: the degrade ladder (engine/degrade.py, knob `degrade_ladder_on`): one code per rung below the first; the reason key is the code (or the note's own `reason`)
    "chart_simpler":             ("elements.{asked}", "adapted", "chart_simpler", "simpler chart"),
    "chart_as_stat":             ("elements.{asked}", "adapted", "chart_as_stat", "key number"),
    "chart_as_text_card":        ("elements.{asked}", "adapted", "chart_as_text_card", "text card"),
    "map_simpler":               ("elements.{asked}", "adapted", "map_simpler", "simpler map"),
    "map_as_photo":              ("elements.{asked}", "adapted", "map_as_photo", "photograph of the place"),
    "map_as_photo_budget":       ("elements.{asked}", "adapted", "map_as_photo_budget", "photograph of the place"),
    "map_as_text_card":          ("elements.{asked}", "adapted", "map_as_text_card", "text card"),
    "equation_simpler":          ("elements.{asked}", "adapted", "equation_simpler", "fewer steps"),
    "equation_as_formula_card":  ("elements.{asked}", "adapted", "equation_as_formula_card", "formula as text"),
    "equation_as_formula_card_budget": ("elements.{asked}", "adapted", "equation_as_formula_card_budget", "formula as text"),
    "equation_as_text_card":     ("elements.{asked}", "adapted", "equation_as_text_card", "text card"),
    "diagram_simpler":           ("elements.{asked}", "adapted", "diagram_simpler", "simpler diagram"),
    "diagram_as_list":           ("elements.{asked}", "adapted", "diagram_as_list", "list"),
    "diagram_as_text_card":      ("elements.{asked}", "adapted", "diagram_as_text_card", "text card"),
    "timeline_as_dated_card":    ("elements.timeline", "adapted", "timeline_as_dated_card", "card with its date"),
    "element_refused_swapped":   ("elements.{asked}", "adapted", "element_refused_swapped", "another scene"),
    "script_length_off":         ("length_s", "adapted", "script_shorter_within_margin", None),
    "script_words_restored":     ("", None, None, None),    # information (slice 7): the writer answered other words for some beats; the creator's own words were put back by code (the record's script_mode line says "as written")
    "script_extra_repair":       ("", None, None, None),    # information (and cost): one more repair round was made for the length; the creator got the length asked
    "fact_sentence_dropped":     ("facts", "adapted", "fact_sentence_dropped", "sentence removed"),
    "facts_kept_unverified":     ("", None, None, None),    # information (R498): the fact check dropped and rewrote nothing; the specifics it could not confirm stay and are the record's `facts.unverified`
    "length_check_long":         ("", None, None, None),    # information (R498): the writer's text measured longer than the length asked BEFORE the length steps; a real cut is `length_cut`
    "length_check_short":        ("", None, None, None),    # information (R498): the same, shorter; a real lengthening is `length_extended`, a kept short script `script_length_off`
    "repeat_in_a_row":           ("", None, None, None),    # information for the writer's checks, not something the creator asked for
    "other":                     ("", None, None, None),    # R493: a sentence nobody typed yet is counted in the log (PLAN_NOTE_CODES), never shown: an entry the creator cannot read ("other", no line) made the video "adapted" without saying why
}

# Older free-text sentences -> code (first match wins). R498: the length and fact notes are typed where they are made (engine/v3/stages.assemble, director.py, deck_plan.py) and
# are no longer matched by text here: "length: ... Cut about 25 words" (a measure of the writer's text, nothing cut) and "grounding: 0 beat(s) had ... dropped" (nothing
# rewritten) had become "The script was shortened ..." and "... stated more generally" on every script-mode video. An untyped "length:" / "grounding:" sentence is `other`. `scene` is read from "beat N:" (0-based in the sentence, 1-based in the record); `asked` from the named group.
_B = r"^beat (?P<scene>\d+): "
PATTERNS: List[Tuple[str, "re.Pattern[str]"]] = [(code, re.compile(rx, re.I)) for code, rx in (
    ("scene_over_image_budget", _B + r"scene replaced \(image budget"),
    ("scene_replaced", _B + r"scene replaced"),
    ("scene_over_element_budget", _B + r"(?P<asked>\w+) replaced by a title card"),
    ("repeat_in_a_row", r"twice in a row"),
    ("gallery_trimmed", _B + r"gallery (?:trimmed|reduced)"),
    ("clip_to_image_news", _B + r"clip replaced by an image \(no stock footage"),
    ("clip_to_image_long", _B + r"clip replaced by an image"),
    ("montage_reduced", _B + r"montage reduced"),
    ("photo_missing", _B + r"(?P<asked>\w+) named (?:a photo|photos) that do(?:es)? not exist"),
    ("beat_dropped", _B + r"(?:not an object, dropped|narration too short, dropped|silent beat dropped)"),
    ("narration_truncated", _B + r"narration truncated"),
    ("board_written", _B + r"(?P<asked>\w+) written on the board"),
    ("board_labels", r"^whiteboard: .*not in the library"),
    ("board_other_type", r"^whiteboard video: "),
    ("board_to_normal", r"^board scenes: "),
    ("voices_adjusted", r"^voices adjusted|^voice: "),
    ("look_repair_failed", r"^look: the repair failed"),
    ("look_converted", r"^look "),
    ("cartoon_dropped", r"cartoon.*(?:not asked|dropped)"),
    ("presenter_adjusted", r"^presenter: "),
    ("language_line_kept", r"^language: "),
    ("polyglot_note", r"^polyglot: "),
    ("own_media_repaired", r"^own media missing"),
    ("own_media_converted", r"own media only|became (?:the person's|your) own"),
    ("silence_adjusted", r"silen(?:t|ce)|pause"),
    ("opening_changed", r"^opening"),
    ("timeline_order", r"timeline|capture[- ]time"),
)]


def classify(warning: Any) -> Dict[str, Any]:
    """{"code", and when known "scene" (1-based), "asked", "n"} for one warning of the plan step. A typed `Note` answers for itself; an older sentence goes through `PATTERNS`."""
    if isinstance(warning, Note):
        out = {"code": warning.code if warning.code in CODES else "other", **warning.data}
        if isinstance(out.get("scene"), int):
            out["scene"] = out["scene"] + 1   # notes carry the plan's 0-based index, like their text
        return out
    text = str(warning or "")
    for code, rx in PATTERNS:
        m = rx.search(text)
        if m:
            g = m.groupdict()
            out: Dict[str, Any] = {"code": code}
            if g.get("scene") is not None:
                out["scene"] = int(g["scene"]) + 1
            if g.get("asked"):
                out["asked"] = g["asked"].lower()
            return out
    return {"code": "other"}


def codes(warnings: Optional[Iterable[Any]]) -> List[Dict[str, Any]]:
    """The typed list of a warnings list, in order (what the plan step logs beside the sentences)."""
    return [classify(w) for w in (warnings or [])]


def _entry(field: str, status: str, *, asked: Any = None, delivered: Any = None, source: Optional[str] = None, evidence: Optional[str] = None, reason: Optional[str] = None,
           code: Optional[str] = None, scene: Optional[int] = None, n: Optional[int] = None, rung: Optional[int] = None, claims: Optional[List[str]] = None,
           scenes: Optional[int] = None) -> Dict[str, Any]:
    e: Dict[str, Any] = {"field": field, "status": status if status in STATUSES else "adapted"}
    if claims:   # slice 9: the claims themselves, short (the line names them)
        e["claims"] = [str(c)[:CLAIM_CHARS] for c in claims[:MAX_CLAIMS]]
    for k, v in (("asked", asked), ("delivered", delivered), ("source", source), ("evidence", evidence), ("reason", reason), ("code", code), ("scene", scene), ("n", n), ("rung", rung), ("scenes", scenes)):
        if v is not None and v != "":
            e[k] = v[:_TEXT_CAP] if isinstance(v, str) else v
    return e


def from_warnings(warnings: Optional[Iterable[Any]], plan: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """The record entries of the plan step's notes: one entry per (code, asked), with how many times it happened (`n`) and the scene when it happened once and the finished plan
    still shows it (a scene that was repaired in a later round is not blamed: the scene number is given only when that scene really is a text card in the finished plan)."""
    beats = (plan or {}).get("beats") or []
    grouped: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for c in codes(warnings):
        field, status, reason, delivered = CODES[c["code"]]
        if status is None:
            continue
        asked = str(c.get("asked") or "")
        key = (c["code"], asked)
        g = grouped.setdefault(key, {"n": 0, "scenes": [], "field": field.format(asked=asked or "scene"), "status": status, "reason": c.get("reason") or reason, "delivered": c.get("delivered") or delivered, "asked": asked, "rung": c.get("rung"), "to": c.get("to")})
        g["n"] += int(c.get("n") or 1)
        if isinstance(c.get("scene"), int):
            g["scenes"].append(c["scene"])
    out = []
    for (code, _), g in grouped.items():
        scene = None
        if g["n"] == 1 and len(g["scenes"]) == 1 and (g["delivered"] == "text card" or g["to"]):   # (slice 6: a ladder note names the scene type it delivered, `to`)
            i = g["scenes"][0] - 1
            if 0 <= i < len(beats) and ((beats[i].get("scene") or {}).get("type") == (g["to"] or "title")):
                scene = g["scenes"][0]
        out.append(_entry(g["field"], g["status"], asked=g["asked"] or None, delivered=g["delivered"], reason=g["reason"], code=code, scene=scene, n=g["n"] if g["n"] > 1 else None, rung=g["rung"]))
    return out


FACT_CHECK_CAP = 14   # engine/quality.MAX_BEATS_CHECKED: at most this many scenes are fact-checked with the knob `grounding_all_beats_on` off
MAX_CLAIMS = 3        # slice 9: claims named in one line ("We could not check 4 facts: "...", "...", "..." and 1 more.")
CLAIM_CHARS = 60


# The fact check's internal request "review this beat's product claims" (engine/quality.py, engine/v3/small.py: a candidate of kind "claim" whose text is an instruction to the checker,
# not words of the script). It may be kept in `plan.unverified_claims` (the checker said the beat's product claims are unsupported), but it is never quoted to the creator: deploy log 04c,
# V1 said 'We could not check 3 facts: "Rosa's Bakery", "any product feature, policy, price, guarantee or result stat", "Mill Street".'
PLACEHOLDER_KINDS = ("claim",)
PLACEHOLDER_TEXT = "any product feature, policy, price, guarantee or result"


def placeholder(row: Any) -> bool:
    """A row of the fact check that is its own placeholder, not a claim quoted from the script."""
    if not isinstance(row, dict):
        return False
    text = " ".join(str(row.get("text") or "").split()).lower()
    return str(row.get("kind") or "") in PLACEHOLDER_KINDS or text.startswith(PLACEHOLDER_TEXT)


def _claim_texts(rows: Any, keep: Any = None) -> List[str]:
    """The claims of the fact check's rows that are words of the script, each once. Placeholders (`placeholder`) are never named."""
    out: List[str] = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and (keep is None or keep(r)) and not placeholder(r):
            t = " ".join(str(r.get("text") or "").split())
            if t and t not in out:
                out.append(t)
    return out


def _unnamed_claims(rows: Any, keep: Any = None) -> int:
    """How many scenes the fact check could not confirm with only its placeholder to show for it (never named; R506: never counted as facts either)."""
    return len({r.get("beat") if r.get("beat") is not None else k for k, r in enumerate(rows if isinstance(rows, list) else []) if placeholder(r) and (keep is None or keep(r))})


def _slice9_facts(g: Dict[str, Any], plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Slice 9 (every scene checked, knob `grounding_all_beats_on`): the claims that could not be checked or confirmed, named, as INFORMATION (status not_checked: the
    video's state stays "Made as you asked" when nothing else changed), and with the creator's own media what was taken from their material."""
    out: List[Dict[str, Any]] = []
    kept = _claim_texts(plan.get("unverified_claims"), lambda r: r.get("action") == "kept") + _claim_texts(g.get("unchecked_claims"))
    kept = list(dict.fromkeys(kept))
    unnamed = _unnamed_claims(plan.get("unverified_claims"), lambda r: r.get("action") == "kept")   # the checker's placeholder: never quoted
    # R506 (deploy log 04d): a placeholder row is not a fact. With real claims the line counts and names only them ("We could not check 2 facts: “Rosa's Bakery”, “Mill Street”.", no
    # "and 1 more" for the placeholder); with only placeholders it says that a part of the narration could not be checked, with no count of "facts" (`scenes` keeps how many scenes).
    if kept:
        out.append(_entry("facts.unverified", "not_checked", reason="claims_not_checked", n=len(kept), claims=kept))
    elif unnamed:
        out.append(_entry("facts.unverified", "not_checked", reason="claims_not_checked", scenes=unnamed))
    mine = _claim_texts(g.get("from_material"))
    if mine:
        out.append(_entry("facts.material", "not_checked", reason="facts_from_material", n=len(mine), claims=mine))
    return out


def from_request(event: Optional[Dict[str, Any]], plan: Optional[Dict[str, Any]] = None, info: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """The entries of the typed switches the form sent and the engine obeyed (they already work end to end), the look the video got, and what the fact check did not cover."""
    ev, plan, info = event or {}, plan or {}, info or {}
    out: List[Dict[str, Any]] = []
    if ev.get("music") == "off":
        out.append(_entry("music", "applied" if not plan.get("music") else "adapted", asked="none", delivered="none" if not plan.get("music") else "music", source="form"))
    try:   # R476 / R477 (docs/VOICE_MUSIC_PICKER.md): the voice, the mood or the track chosen in the pickers, and what the video got
        from common import sound_choice
        out.extend(_entry(e["field"], e["status"], asked=e.get("asked"), delivered=e.get("delivered"), source="form", reason=e.get("reason")) for e in sound_choice.delivery(ev, plan))
    except Exception:   # noqa: BLE001 - the record is information
        pass
    if ev.get("captions") is False:
        out.append(_entry("captions", "applied" if plan.get("captions") is False else "adapted", asked="off", delivered="off" if plan.get("captions") is False else "on", source="form",
                          reason="captions_forced_no_narration" if plan.get("captions_forced") else None))   # slice 8: no narration keeps the captions
    lang = ev.get("language")
    if isinstance(lang, str) and lang not in ("", "auto"):
        got = str(plan.get("language") or "")
        out.append(_entry("language", "applied" if got[:2] == lang[:2] else "adapted", asked=lang, delivered=got or None, source="form", reason=None if got[:2] == lang[:2] else "language_of_the_script"))
        if plan.get("narration") == "none":   # slice 8: no speech: the line names the language of the captions and screen words, never a narration (deploy round 4, V2)
            out[-1]["voiceless"] = True
    if ev.get("own_media_only") is True:
        out.append(_entry("pictures", "applied", asked="own media only", delivered="own media only", source="form"))
    asked_sm = ev.get("script_mode") if isinstance(ev.get("script_mode"), dict) else None   # slice 7 (docs/SCRIPT_MODE.md): the creator's own text
    got_sm = plan.get("script_mode") if isinstance(plan.get("script_mode"), dict) else None
    if asked_sm and asked_sm.get("mode") == "creator_text":
        ok = bool(got_sm and got_sm.get("verified"))
        out.append(_entry("script_mode", "applied" if ok else "adapted", asked="creator text", delivered="as written" if ok else None, source="words" if asked_sm.get("source") == "words" else "form",
                          reason="script_as_written" if ok else "script_not_verified"))
    elif asked_sm and asked_sm.get("reason") in ("rewrite_asked", "no_text", "too_long"):
        out.append(_entry("script_mode", "not_available", asked="creator text", source="words", reason=str(asked_sm["reason"])))
    look = info.get("look") if isinstance(info.get("look"), dict) else {}
    chosen, applied = look.get("chosen"), look.get("applied")
    if look.get("policy") == "first_video" and applied:   # R493: the first-video policy chose the look, not the creator: said as delivered, never as asked in the form
        out.append(_entry("look", "applied", delivered=applied, source="product", reason="look_first_video"))
    elif chosen and chosen != "auto":
        same = chosen == applied or (applied == "mix" and chosen in ("real", "whiteboard"))
        set_entry = None
        if isinstance(look.get("cast_set"), dict):   # R538 (knob animation_sets_on): Auto picked between Cartoon and Presenters: ONE look line that says which and why
            from common import animation_sets
            set_entry = animation_sets.record(look) if same and not look.get("reason") else None
        if set_entry:
            set_entry["source"] = "form" if look.get("by") == "you" else "words"
            out.append(set_entry)
        else:
            out.append(_entry("look", "applied" if same and not look.get("reason") else ("not_available" if look.get("reason") == "not_available" else "adapted"), asked=chosen, delivered=applied,
                              source="form" if look.get("by") == "you" else "words", reason=None if same and not look.get("reason") else "look_" + str(look.get("reason") or "adapted")))
    try:   # R530: the dynamic motion style, from the real counts of the scenes (common/motion_record.py); calm adds nothing
        from common import motion_record
        me = motion_record.entry(ev, plan)
        if me:
            out.append(me)
    except Exception:   # noqa: BLE001 - the record is information
        pass
    own = bool(ev.get("media") or ev.get("video_assets") or plan.get("media_items") or plan.get("video_assets"))
    n_beats = len(plan.get("beats") or [])
    if plan.get("kind") != "recording" and n_beats:
        g = info.get("grounding") if isinstance(info.get("grounding"), dict) else None
        if g is not None and g.get("coverage") == "all":   # slice 9: every scene was checked; what was not is named
            out.extend(_slice9_facts(g, plan))
        elif g is None:
            out.append(_entry("facts", "not_checked", reason="fact_check_own_media" if own else "fact_check_off"))
        elif "unchecked" in g:   # R461: the check counts the scenes with claims that no call saw (0 with the setting `grounding_all_beats_on`)
            if int(g.get("unchecked") or 0) > 0:
                out.append(_entry("facts", "not_checked", reason="fact_check_cap", n=int(g["unchecked"])))
        elif n_beats > FACT_CHECK_CAP and int(g.get("checked") or 0) >= FACT_CHECK_CAP:   # a record made before R461: at most 14 scenes were checked
            out.append(_entry("facts", "not_checked", reason="fact_check_cap", n=n_beats - FACT_CHECK_CAP))
        kept = plan.get("unverified_claims") if (g or {}).get("coverage") != "all" else None   # (slice 9 names them above)
        if isinstance(kept, list) and kept:   # R461: specifics no rewrite removed, kept with the plan: said, never shipped unseen
            out.append(_entry("facts.unverified", "not_checked", reason="claims_unverified", n=len(kept)))
    return out


def build(*, event: Optional[Dict[str, Any]] = None, plan: Optional[Dict[str, Any]] = None, warnings: Optional[Iterable[Any]] = None, info: Optional[Dict[str, Any]] = None,
          brief_entries: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """The delivery record of one planned video. `brief_entries` (slice 2): the lines of the resolved Creative Brief (common/creative_brief.delivery_entries): they come first
    and a request entry about the same field is left out (the brief already says it, with its source and evidence)."""
    first = [dict(e) for e in (brief_entries or []) if isinstance(e, dict) and e.get("field")]
    said = {e["field"] for e in first}
    rest = [e for e in from_request(event, plan, info) if e["field"] not in said]
    return compact(first + rest + from_warnings(warnings, plan))


def compact(record: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """At most MAX_ENTRIES entries and MAX_ROW_CHARS of JSON: the later entries are dropped first (the creator's own wishes come first in `build`)."""
    out = list(record or [])[:MAX_ENTRIES]
    while out and len(json.dumps(out, ensure_ascii=False, separators=(",", ":"))) > MAX_ROW_CHARS:
        out.pop()
    return out


def dumps(record: List[Dict[str, Any]]) -> str:
    return json.dumps(compact(record), ensure_ascii=False, separators=(",", ":"))


def loads(raw: Any) -> List[Dict[str, Any]]:
    """The record of a video row (`delivery`, a JSON string), cleaned: only entries with a field and a known status. [] for anything else."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return []
    if not isinstance(raw, list):
        return []
    return [e for e in raw if isinstance(e, dict) and isinstance(e.get("field"), str) and e.get("status") in STATUSES][:MAX_ENTRIES]


def summary(record: List[Dict[str, Any]]) -> Dict[str, int]:
    """Counts by status (the quality measure of section 4.8 item 3: share of wishes applied, adaptations). No model."""
    out = {s: 0 for s in STATUSES}
    for e in record or []:
        if e.get("status") in out:
            out[e["status"]] += 1
    return out


# ------------------------------------------------------------------------------------------------ the creator's line (English, Spanish)
REASON_TEXT: Dict[str, Dict[str, str]] = {
    "scene_invalid": {"en": "A {asked} scene could not be drawn correctly and is shown as a text card.", "es": "Una escena de tipo {asked} no se pudo dibujar bien y se muestra como tarjeta de texto."},
    "element_budget": {"en": "The video had more {asked} scenes than fit; the extra ones are text cards.", "es": "El video tenía más escenas de tipo {asked} de las que caben; las demás son tarjetas de texto."},
    "image_budget": {"en": "The video reached its number of stock photographs; the rest is shown another way.", "es": "El video alcanzó su número de fotografías de archivo; el resto se muestra de otra forma."},
    "no_footage_current_events": {"en": "For current events a photograph is shown where stock footage could mislead.", "es": "En temas de actualidad se muestra una fotografía donde un video de archivo podría confundir."},
    "narration_too_long_for_footage": {"en": "A long scene shows a photograph, because stock footage would freeze.", "es": "Una escena larga muestra una fotografía, porque el video de archivo se quedaría congelado."},
    "narration_too_short_for_montage": {"en": "A short scene shows fewer clips.", "es": "Una escena corta muestra menos clips."},
    "photo_not_found": {"en": "A scene named a photo that was not found and is shown another way.", "es": "Una escena nombraba una foto que no se encontró y se muestra de otra forma."},
    "scene_dropped": {"en": "A scene with too little to say was removed.", "es": "Se quitó una escena con muy poco que decir."},
    "scene_over_word_limit": {"en": "A scene was longer than one scene can hold and was shortened.", "es": "Una escena era más larga de lo que cabe en una escena y se acortó."},
    "pause_limit": {"en": "The video has fewer pauses than were written.", "es": "El video tiene menos pausas de las escritas."},
    "voice_closest": {"en": "The closest available voice was used.", "es": "Se usó la voz disponible más parecida."},
    "script_lengthened": {"en": "The script was lengthened to reach the length you asked for.", "es": "El guion se alargó para llegar a la duración pedida."},
    "script_shortened": {"en": "The script was shortened to fit the length you asked for.", "es": "El guion se acortó para caber en la duración pedida."},
    "fact_not_supported": {"en": "Some specific claims could not be confirmed and are stated more generally.", "es": "Algunas afirmaciones concretas no se pudieron confirmar y se dicen de forma más general."},
    "opening_picture": {"en": "The opening scene was changed to start on a picture.", "es": "La primera escena se cambió para empezar con una imagen."},
    "look_kept": {"en": "Some scenes were converted to keep the look of the video.", "es": "Algunas escenas se convirtieron para mantener el estilo del video."},
    "look_repair_failed": {"en": "Some scenes may not match the look of the video.", "es": "Algunas escenas pueden no coincidir con el estilo del video."},
    "cartoon_select_in_form": {"en": "Cartoon: choose the Cartoon style to get it.", "es": "Dibujos animados: elige el estilo Dibujos animados para obtenerlo."},
    "written_on_board": {"en": "A {asked} scene was written on the board.", "es": "Una escena de tipo {asked} se escribió en la pizarra."},
    "drawing_not_in_library": {"en": "Some drawings are not in the library yet and are written as labels.", "es": "Algunos dibujos aún no están en la biblioteca y se escriben como etiquetas."},
    "board_kept_other_scene": {"en": "Some scenes are not drawn on the board.", "es": "Algunas escenas no se dibujan en la pizarra."},
    "board_limits": {"en": "Some board scenes became normal scenes.", "es": "Algunas escenas de pizarra pasaron a ser escenas normales."},
    "presenter_placed": {"en": "The presenter was placed where a scene could show it.", "es": "El presentador se colocó donde una escena podía mostrarlo."},
    "line_in_other_language": {"en": "A line stayed in another language.", "es": "Una línea quedó en otro idioma."},
    "languages_adapted": {"en": "The languages of the characters were adapted.", "es": "Se adaptaron los idiomas de los personajes."},
    "own_media_only": {"en": "Only your own photos and videos are shown.", "es": "Solo se muestran tus propias fotos y videos."},
    "own_media_missing_repaired": {"en": "Your photos were added to the video.", "es": "Tus fotos se añadieron al video."},
    "own_media_placed": {"en": "Some of your media was placed by our rules.", "es": "Parte de tu material se colocó según nuestras reglas."},
    "capture_time_order": {"en": "Your photos and videos are shown in the order they were taken.", "es": "Tus fotos y videos se muestran en el orden en que se tomaron."},
    "cartoon_scene_limit": {"en": "Some cartoon scenes are shown another way.", "es": "Algunas escenas de dibujos se muestran de otra forma."},
    "fact_check_own_media": {"en": "Facts were not checked: the video tells your own story from your own media.", "es": "No se comprobaron los datos: el video cuenta tu propia historia con tu propio material."},
    "fact_check_off": {"en": "Facts were not checked for this video.", "es": "No se comprobaron los datos de este video."},
    "fact_check_cap": {"en": "Facts were checked in the scenes with the most claims; the other scenes were not checked.", "es": "Se comprobaron los datos de las escenas con más afirmaciones; las demás no se comprobaron."},
    "claims_not_checked": {"en": "We could not check {n} {facts}: {claims}.", "es": "No pudimos comprobar {n} {facts}: {claims}."},   # slice 9 (the claims named, plural by n)
    "facts_from_material": {"en": "From your material, not checked against other sources: {claims}.", "es": "De tu material, sin comprobar con otras fuentes: {claims}."},   # slice 9
    "claims_unverified": {"en": "Some specific claims could not be confirmed and stay in the narration.", "es": "Algunas afirmaciones concretas no se pudieron confirmar y siguen en la narración."},
    "language_of_the_script": {"en": "The video is in the language the script was written in.", "es": "El video está en el idioma en que se escribió el guion."},
    "look_not_available": {"en": "The look you asked for is not available here yet.", "es": "El estilo que pediste aún no está disponible aquí."},
    "look_serious": {"en": "A topic about real events is shown with real pictures.", "es": "Un tema sobre hechos reales se muestra con imágenes reales."},
    "look_too_short": {"en": "The video is too short for the look you asked for.", "es": "El video es demasiado corto para el estilo que pediste."},
    "look_deck": {"en": "A presentation keeps its own pages as the look.", "es": "Una presentación mantiene sus propias páginas como estilo."},
    "look_adapted": {"en": "The look of the video was adapted to what this video can show.", "es": "El estilo del video se adaptó a lo que este video puede mostrar."},
    "look_first_video": {"en": "We chose the {look} look for your first video.", "es": "Elegimos el estilo {look} para tu primer video."},   # R493
    # ---- R493: the creator asked to hear the number of each item (engine/brief_problems.numbering_wish), checked on the finished script
    "numbers_said": {"en": "Each item is said with its number, as you asked.", "es": "Cada elemento se dice con su número, como pediste."},
    "numbers_not_said": {"en": "You asked to hear the number of each item; the script does not say every number.", "es": "Pediste oír el número de cada elemento; el guion no dice todos los números."},
    # ---- slice 2: the Creative Brief's own reasons (common/creative_brief.py)
    "form_choice_wins": {"en": "Your choice in the form was used, not the words of the request.", "es": "Se usó tu elección del formulario, no las palabras de la petición."},
    "not_sure": {"en": "We were not sure about this wish, so nothing was changed.", "es": "No estábamos seguros de este deseo, así que no se cambió nada."},
    "whiteboard_soon": {"en": "The whiteboard look is not available here yet.", "es": "El estilo pizarra aún no está disponible aquí."},
    "no_narration_soon": {"en": "A video without narration is not possible yet.", "es": "Un video sin narración aún no es posible."},
    "voice_choice_soon": {"en": "Choosing the voice in words is not possible yet; the closest voice is chosen for you.", "es": "Elegir la voz con palabras aún no es posible; se elige la voz más parecida."},
    "script_as_written": {"en": "Your text was used as written: every word, in your order.", "es": "Usamos tu texto tal como está: cada palabra, en tu orden."},
    "script_not_verified": {"en": "Your text was used, but a check could not confirm every word was kept.", "es": "Usamos tu texto, pero una comprobación no pudo confirmar que se mantuvo cada palabra."},
    "too_long": {"en": "Your text is longer than the longest video, so it was not used word for word.", "es": "Tu texto es más largo que el video más largo, así que no se usó palabra por palabra."},
    "rewrite_asked": {"en": "You asked us to rewrite or shorten the text, so it was not read word for word.", "es": "Pediste reescribir o acortar el texto, así que no se leyó palabra por palabra."},
    "no_text": {"en": "There was no text to read word for word, so the video was written for you.", "es": "No había texto para leer palabra por palabra, así que escribimos el video."},
    "script_mode_soon": {"en": "Using your text word for word is not possible yet for text in the request.", "es": "Usar tu texto palabra por palabra aún no es posible para el texto de la petición."},
    "platform_in_form": {"en": "Choose the platform or shape in the form to change the shape of the video.", "es": "Elige la plataforma o el formato en el formulario para cambiar el formato del video."},
    "sound_effects_fixed": {"en": "Sound effects cannot be changed in words yet.", "es": "Los efectos de sonido aún no se pueden cambiar con palabras."},
    "structure_noted": {"en": "You asked for {structure}; the writer was told.", "es": "Pediste {structure}; se lo dijimos al guionista."},
    "background_not_shown": {"en": "This video has no text backgrounds to change.", "es": "Este video no tiene fondos de texto que cambiar."},
    # ---- R485: the Background choice (common/stage_background.py)
    "backdrop_not_in_shape": {"en": "The place you picked is not drawn for this shape of video, so we chose a drawn place for you.", "es": "El lugar que elegiste no está dibujado para este formato de video, así que elegimos un lugar dibujado por ti."},   # R538
    "backdrop_too_small": {"en": "Your background picture was too small, so the background was chosen for you.", "es": "Tu imagen de fondo era demasiado pequeña, así que elegimos el fondo por ti."},
    "backdrop_not_suitable": {"en": "Your background picture could not be used, so the background was chosen for you.", "es": "Tu imagen de fondo no se pudo usar, así que elegimos el fondo por ti."},
    "backdrop_unreadable": {"en": "Your background picture could not be read, so the background was chosen for you.", "es": "No se pudo leer tu imagen de fondo, así que elegimos el fondo por ti."},
    "backdrop_not_shown": {"en": "This video has no scene that shows the background you chose.", "es": "Este video no tiene escenas que muestren el fondo que elegiste."},
    # ---- R476 / R477: the Voice and Music pickers (common/sound_choice.py)
    # ---- slice 8 (docs/NARRATION_PACE.md)
    "narration_kept": {"en": "A video without narration could not be made this time, so it is narrated.", "es": "Esta vez no se pudo hacer un video sin narración, así que tiene narración."},
    "captions_needed_no_narration": {"en": "Captions stay on in a video without narration: they carry the words.", "es": "En un video sin narración los subtítulos se quedan: llevan las palabras."},
    "captions_forced_no_narration": {"en": "Captions stay on in a video without narration: they carry the words.", "es": "En un video sin narración los subtítulos se quedan: llevan las palabras."},
    "no_narration": {"en": "There is no narration, so no voice was chosen.", "es": "No hay narración, así que no se eligió ninguna voz."},
    "pace_soon": {"en": "Changing the pace is not possible yet; the voice speaks at its normal speed.", "es": "Cambiar el ritmo aún no es posible; la voz habla a su velocidad normal."},
    "pace_not_applied": {"en": "The pace could not be changed this time; the voice speaks at its normal speed.", "es": "Esta vez no se pudo cambiar el ritmo; la voz habla a su velocidad normal."},
    "voice_timbre_unknown": {"en": "Choosing a voice by how it sounds is not possible yet; you can listen to the voices in Video settings.", "es": "Elegir una voz por cómo suena aún no es posible; puedes escuchar las voces en Ajustes del video."},
    "music_off": {"en": "The music is off, so no mood was used.", "es": "La música está apagada, así que no se usó ningún ambiente."},
    "voice_other_language": {"en": "The voice you chose does not speak this video's language, so the closest voice speaks.", "es": "La voz que elegiste no habla el idioma de este video, así que habla la voz más parecida."},
    "voice_conversation": {"en": "This video is a conversation, so each character keeps its own voice.", "es": "Este video es una conversación, así que cada personaje conserva su voz."},
    "music_track_unavailable": {"en": "The track you chose is not available, so the music was chosen for you.", "es": "La pista que elegiste no está disponible, así que elegimos la música por ti."},
    "music_mood_unavailable": {"en": "No track of the mood you chose is available, so the music was chosen for you.", "es": "No hay pistas del ambiente que elegiste, así que elegimos la música por ti."},
    "not_possible_yet": {"en": "This wish is not possible yet.", "es": "Este deseo aún no es posible."},
    "brand_contrast": {"en": "Your brand colour was adjusted a little so titles stay easy to read on this background.", "es": "Ajustamos un poco el color de tu marca para que los títulos se lean bien sobre este fondo."},   # docs/BRAND_KIT.md
    # ---- slice 6: the degrade ladder (engine/degrade.py) and the brief checks (engine/brief_problems.py): asked, delivered and why in one plain line
    "chart_simpler": {"en": "A {asked} scene could not be drawn as it was written, so a simpler chart shows its numbers.", "es": "Una escena de tipo {asked} no se pudo dibujar como estaba escrita, así que un gráfico más sencillo muestra sus cifras."},
    "chart_as_stat": {"en": "A {asked} scene could not be drawn from its data, so its key number is shown on a card.", "es": "Una escena de tipo {asked} no se pudo dibujar con sus datos, así que su cifra principal se muestra en una tarjeta."},
    "chart_as_text_card": {"en": "A {asked} scene could not be drawn and it had no number we could show, so it is a text card.", "es": "Una escena de tipo {asked} no se pudo dibujar y no tenía una cifra que mostrar, así que es una tarjeta de texto."},
    "map_simpler": {"en": "A map could not be drawn as it was written, so a simpler map shows the place.", "es": "Un mapa no se pudo dibujar como estaba escrito, así que un mapa más sencillo muestra el lugar."},
    "map_as_photo": {"en": "A map could not be drawn, so a photograph of the place is shown with its name.", "es": "Un mapa no se pudo dibujar, así que se muestra una fotografía del lugar con su nombre."},
    "map_as_photo_budget": {"en": "The video already has as many maps as fit, so this place is shown as a photograph with its name.", "es": "El video ya tiene todos los mapas que caben, así que este lugar se muestra como una fotografía con su nombre."},
    "map_as_text_card": {"en": "A map could not be drawn and it named no place we could show, so it is a text card.", "es": "Un mapa no se pudo dibujar y no nombraba un lugar que mostrar, así que es una tarjeta de texto."},
    "equation_simpler": {"en": "Part of an equation could not be typeset, so it is shown with the steps that could.", "es": "Parte de una ecuación no se pudo componer, así que se muestra con los pasos que sí se pudieron."},
    "equation_as_formula_card": {"en": "An equation could not be typeset, so its formula is written as text on a card.", "es": "Una ecuación no se pudo componer, así que su fórmula se escribe como texto en una tarjeta."},
    "equation_as_formula_card_budget": {"en": "The video already has as many equations as fit, so this formula is written as text on a card.", "es": "El video ya tiene todas las ecuaciones que caben, así que esta fórmula se escribe como texto en una tarjeta."},
    "equation_as_text_card": {"en": "An equation could not be typeset or written out, so it is a text card.", "es": "Una ecuación no se pudo componer ni escribir, así que es una tarjeta de texto."},
    "diagram_simpler": {"en": "A {asked} scene could not be drawn as it was written, so a simpler diagram shows its parts.", "es": "Una escena de tipo {asked} no se pudo dibujar como estaba escrita, así que un diagrama más sencillo muestra sus partes."},
    "diagram_as_list": {"en": "A {asked} scene could not be drawn, so its parts are shown as a list.", "es": "Una escena de tipo {asked} no se pudo dibujar, así que sus partes se muestran como una lista."},
    "diagram_as_text_card": {"en": "A {asked} scene could not be drawn and its parts could not be listed, so it is a text card.", "es": "Una escena de tipo {asked} no se pudo dibujar ni se pudieron listar sus partes, así que es una tarjeta de texto."},
    "timeline_as_dated_card": {"en": "A timeline had only one date, so it is shown as a card with that date.", "es": "Una línea de tiempo tenía una sola fecha, así que se muestra como una tarjeta con esa fecha."},
    "element_refused_swapped": {"en": "You asked for none of this ({what}), so a scene of that kind is shown another way.", "es": "Pediste que no hubiera esto ({what}), así que una escena de ese tipo se muestra de otra forma."},
    "script_shorter_within_margin": {"en": "The script came out a little shorter than you asked ({delivered} for {asked}). We kept it because everything else was right.", "es": "El guion quedó un poco más corto de lo pedido ({delivered} para {asked}). Lo mantuvimos porque todo lo demás estaba bien."},
    "script_longer_within_margin": {"en": "The script came out a little longer than you asked ({delivered} for {asked}). We kept it because everything else was right.", "es": "El guion quedó un poco más largo de lo pedido ({delivered} para {asked}). Lo mantuvimos porque todo lo demás estaba bien."},
    "fact_sentence_dropped": {"en": "A sentence with a claim we could not confirm was removed.", "es": "Se quitó una frase con una afirmación que no pudimos confirmar."},
    "structure_met": {"en": "The video is a list of {count}, as you asked.", "es": "El video es una lista de {count}, como pediste."},
    "structure_not_met": {"en": "You asked for a list of {count}; the script numbers {delivered}.", "es": "Pediste una lista de {count}; el guion numera {delivered}."},
    "element_shown": {"en": "The video shows what you asked for: {what}.", "es": "El video muestra lo que pediste: {what}."},
    "element_not_shown": {"en": "You asked for this: {what}. The script had nothing that could be shown that way truthfully, so the video has none.", "es": "Pediste esto: {what}. El guion no tenía nada que se pudiera mostrar así con verdad, así que el video no lo tiene."},
    "element_adapted": {"en": "You asked for this: {what}. It could not be drawn as written and is shown another way.", "es": "Pediste esto: {what}. No se pudo dibujar como estaba escrito y se muestra de otra forma."},
    "element_refused_kept": {"en": "You asked for none of this, and the video has none: {what}.", "es": "Pediste que no hubiera esto, y el video no lo tiene: {what}."},
    # R521 (common/pictures_choice.delivery_entry): the creator's picture choice, what was asked and what the video shows
    "pictures_on_delivered": {"en": "Pictures {asked}: {delivered}.", "es": "Imágenes {asked}: {delivered}."},
    "partial_no_safe_picture": {"en": "Pictures {asked}: {delivered}. For some scenes we found no picture that was safe and right, so they show text instead.",
                                "es": "Imágenes {asked}: {delivered}. Para algunas escenas no encontramos una imagen segura y adecuada, así que muestran texto."},
    "own_media_wins": {"en": "You asked for no pictures, but your own photos and videos are in the video: {delivered}.", "es": "Pediste sin imágenes, pero tus propias fotos y videos están en el video: {delivered}."},
    "pictures_off_delivered": {"en": "Pictures Off: no photographs or footage; our own charts, maps and graphics stay.", "es": "Imágenes desactivadas: sin fotografías ni vídeo; quedan nuestros gráficos, mapas y diagramas."},
    "code_tutorial": {"en": "Pictures Auto: none in this video, so the code stays in view.", "es": "Imágenes automáticas: ninguna en este video, para que el código se vea siempre."},
    "maths_derivation": {"en": "Pictures Auto: none in this video, so the steps of the maths stay in view.", "es": "Imágenes automáticas: ninguna en este video, para que los pasos de las matemáticas se vean siempre."},
    "own_slides": {"en": "Pictures Auto: your slides are the pictures of this video.", "es": "Imágenes automáticas: tus diapositivas son las imágenes de este video."},
    "fixed_quote": {"en": "Pictures Auto: none in this video, so your quote stands on its own.", "es": "Imágenes automáticas: ninguna en este video, para que tu cita se lea sola."},
    "other": {"en": "", "es": ""},
}
# slice 6: the elements a creator can ask for or refuse in words (engine/brief_problems.py), named in the line's language ({what}); a scene type that is not here is named as it is
ELEMENT_NAMES: Dict[str, Dict[str, str]] = {"chart": {"en": "chart", "es": "gráfico"}, "map": {"en": "map", "es": "mapa"}, "equation": {"en": "equation", "es": "ecuación"},
                                            "diagram": {"en": "diagram", "es": "diagrama"}, "timeline": {"en": "timeline", "es": "línea de tiempo"}}
# The engine's scene types as a person reads them inside a sentence ("Una escena de tipo gráfico ..."): Spanish needs its own word (the engine's names are English); a type
# that is not here is named as it is, with spaces for underscores (English reads fine that way).
SCENE_NAMES: Dict[str, Dict[str, str]] = {
    "chart": {"es": "gráfico"}, "pie": {"es": "gráfico circular", "en": "pie chart"}, "area": {"es": "gráfico de áreas", "en": "area chart"}, "stacked": {"es": "gráfico apilado", "en": "stacked chart"},
    "scatter": {"es": "gráfico de dispersión", "en": "scatter chart"}, "bar_race": {"es": "carrera de barras"}, "map": {"es": "mapa"}, "equation": {"es": "ecuación"},
    "diagram": {"es": "diagrama"}, "flowchart": {"es": "diagrama de flujo"}, "steps": {"es": "pasos"}, "sequence": {"es": "secuencia"}, "funnel": {"es": "embudo"}, "timeline": {"es": "línea de tiempo"},
    "quote": {"es": "cita"}, "stat": {"es": "cifra"}, "bullets": {"es": "lista"}, "comparison": {"es": "comparación"}, "table": {"es": "tabla"}, "code": {"es": "código"}, "title": {"es": "título"},
    "image": {"es": "imagen"}, "gallery": {"es": "galería"}, "clip": {"es": "clip"}, "montage": {"es": "montaje"}, "annotated_image": {"es": "imagen con notas"}, "kinetic_text": {"es": "texto animado"},
    "definition": {"es": "definición"}, "checklist": {"es": "lista de comprobación"}, "scene": {"es": "escena"},
    "versus": {"es": "comparación"}, "ranking": {"es": "clasificación"}, "matrix": {"es": "matriz"}, "scale_compare": {"es": "comparación de tamaños", "en": "size comparison"}, "pictogram": {"es": "pictograma"},
    "headline": {"es": "titular"}, "dialogue": {"es": "diálogo"}, "icons": {"es": "iconos"}, "photo_collage": {"es": "collage de fotos"}, "photo_frame": {"es": "foto enmarcada"},
    "chapter_card": {"es": "tarjeta de capítulo"}, "presenter": {"es": "presentador"}, "slide": {"es": "diapositiva"}, "counter": {"es": "contador"}, "vector_scene": {"es": "dibujos animados", "en": "cartoon"},
    "whiteboard": {"es": "pizarra"},
}
# What the creator asked for as a structure ("top 5", "step by step"), said back plainly (`structure_noted`: the writer is told, nothing counts it yet)
STRUCTURE_NAMES: Dict[str, Dict[str, str]] = {
    "list": {"en": "a list of {n}", "es": "una lista de {n}"}, "comparison": {"en": "a comparison", "es": "una comparación"}, "steps": {"en": "a step-by-step video", "es": "un video paso a paso"},
    "story": {"en": "a story", "es": "una historia"}, "": {"en": "a structure", "es": "una estructura"},
}
APPLIED_TEXT = {"en": "{field}: {delivered}.", "es": "{field}: {delivered}."}
FIELD_NAMES: Dict[str, Dict[str, str]] = {
    "music": {"en": "Music", "es": "Música"}, "captions": {"en": "Captions", "es": "Subtítulos"}, "language": {"en": "Language", "es": "Idioma"}, "look": {"en": "Look", "es": "Estilo"},
    "pictures": {"en": "Pictures", "es": "Imágenes"}, "narration": {"en": "Narration", "es": "Narración"}, "voice": {"en": "Voice", "es": "Voz"}, "board_scenes": {"en": "Board scenes", "es": "Escenas de pizarra"},
    "background_motion": {"en": "Background", "es": "Fondo"}, "background_colour": {"en": "Background colour", "es": "Color de fondo"}, "platform": {"en": "Platform", "es": "Plataforma"},
    "length_s": {"en": "Length", "es": "Duración"}, "script_mode": {"en": "Your text", "es": "Tu texto"}, "sound_effects": {"en": "Sound effects", "es": "Efectos de sonido"}, "structure": {"en": "Structure", "es": "Estructura"},
    "backdrop": {"en": "Background", "es": "Fondo"},
    "facts": {"en": "Facts", "es": "Datos"}, "script": {"en": "Script", "es": "Guion"}, "brand": {"en": "Your brand", "es": "Tu marca"}, "source": {"en": "Source", "es": "Fuente"},
    "numbering": {"en": "Numbered items", "es": "Elementos numerados"},
    "enumeration": {"en": "Your list", "es": "Tu lista"},   # A14
    "pace": {"en": "Pace", "es": "Ritmo"}, "music_mood": {"en": "Music", "es": "Música"}, "voice_timbre": {"en": "Voice", "es": "Voz"},
    "illustrations": {"en": "Drawn pictures", "es": "Ilustraciones"},   # R533 (common/illustrations_refund.py; ko/ja in common/lines_koja.FIELD_NAMES)
}
# R493: a look named inside a sentence ("We chose the whiteboard look ..."); a look that is not here is named as it is
LOOK_NAMES: Dict[str, Dict[str, str]] = {"whiteboard": {"en": "whiteboard", "es": "pizarra"}, "real": {"en": "real pictures", "es": "imágenes reales"},
                                         "footage": {"en": "real pictures", "es": "imágenes reales"}, "cartoon": {"en": "cartoon", "es": "dibujos animados"}, "mix": {"en": "mixed", "es": "mixto"}}
AS_ASKED_TEXT = {"en": "Made as you asked: {what}.", "es": "Hecho como pediste: {what}."}
LANGUAGE_TEXT = {"en": "The video is narrated in {language}.", "es": "El video está narrado en {language}."}   # R493: was "Language: en." (the code, not the name)
# deploy round 4 (docs/DEPLOY_LOG_2026-12-04c.md, V2): a video without narration said "The video is narrated in English." and "Music: music."
LANGUAGE_VOICELESS_TEXT = {"en": "The captions and the words on screen are in {language}.", "es": "Los subtítulos y los textos en pantalla están en {language}."}
MUSIC_ON_TEXT = {"en": "The video has background music.", "es": "El video tiene música de fondo."}
MUSIC_MOOD_TEXT = {"en": "{mood}: “{track}”.", "es": "{mood}: “{track}”."}   # "Upbeat music: “Bright plucks, morning”." (the mood as the app's title says it, then the track)


# W3.2 (docs/MAKE_ANOTHER.md): a video made from another finished video says so, with the first video's date and what changed
REUSE_TEXT = {
    "reuse_shape": {"en": "Made from your video of {date}: same pictures and script, new shape ({shape}).", "es": "Hecho a partir de tu video del {date}: mismas imágenes y guion, nuevo formato ({shape})."},
    "reuse_language": {"en": "Made from your video of {date}: same pictures, new language ({language}).", "es": "Hecho a partir de tu video del {date}: mismas imágenes, nuevo idioma ({language})."},
    "reuse_pictures_found_again": {"en": "{n, plural, one {One picture} other {# pictures}} of the first video had expired and {n, plural, one {was} other {were}} found again.",
                                   "es": "{n, plural, one {Una imagen} other {# imágenes}} del primer video {n, plural, one {había caducado y se buscó} other {habían caducado y se buscaron}} de nuevo."},
    "reuse_numbers_changed": {"en": "Check the numbers in {n, plural, one {one scene} other {# scenes}}: the translation wrote {n, plural, one {a number} other {numbers}} differently from your first video.",
                              "es": "Revisa las cifras de {n, plural, one {una escena} other {# escenas}}: la traducción escribió {n, plural, one {una cifra} other {cifras}} de otra forma que en tu primer video."},
    # W3.3 (docs/CLIP_SHORTS.md): a short cut from the recording of another video
    "shorts_clip": {"en": "Cut from your video of {date}: {start} to {end} of your recording, shown whole.", "es": "Recortado de tu video del {date}: de {start} a {end} de tu grabación, completa en pantalla."},
}
REUSE_TITLE = {"made_from": {"en": "Made from your video", "es": "Hecho a partir de tu video"}}
SHAPE_NAMES = {"16:9": {"en": "landscape 16:9", "es": "horizontal 16:9"}, "9:16": {"en": "vertical 9:16", "es": "vertical 9:16"},
               "1:1": {"en": "square 1:1", "es": "cuadrado 1:1"}, "4:5": {"en": "portrait 4:5", "es": "retrato 4:5"}}
_MONTHS = {"en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), "es": ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")}


def _plural(text: str, n: int) -> str:
    """The `{n, plural, one {...} other {...}}` of the reuse lines (the server's own small form of the apps' plural rule; Korean and Japanese: `other` only)."""
    def one(m: "re.Match[str]") -> str:
        return (m.group(1) if n == 1 and m.group(1) is not None else m.group(2)).replace("#", str(n))
    return re.sub(r"\{n, plural, (?:one \{([^{}]*)\} )?other \{([^{}]*)\}\}", one, text)


def _date(iso: str, loc: str) -> str:
    try:
        y, m, d = (int(x) for x in str(iso)[:10].split("-"))
        if loc in lines_koja.DATE:   # numeric: 2026년 12월 4일, 2026年12月4日
            if not (1 <= m <= 12 and 1 <= d <= 31):
                raise ValueError(iso)
            return lines_koja.DATE[loc].format(y=y, m=m, d=d)
        return f"{d} {_MONTHS[loc][m - 1]} {y}"
    except (ValueError, IndexError):
        return str(iso)[:10]


def reuse_line(entry: Dict[str, Any], loc: str) -> str:
    reason = str(entry.get("reason") or "")
    text = (REUSE_TEXT.get(reason) or {}).get(loc)
    if not text:
        return ""
    if reason == "reuse_shape":
        to = str(entry.get("delivered") or "")
        return text.format(date=_date(str(entry.get("from_date") or ""), loc), shape=(SHAPE_NAMES.get(to) or {}).get(loc) or to)
    if reason == "shorts_clip":
        try:
            t0, t1 = (float(x) for x in str(entry.get("delivered") or "").split("-"))
        except ValueError:
            t0 = t1 = 0.0
        clock = lambda t: f"{int(t // 60)}:{int(t % 60):02d}"   # noqa: E731
        return text.format(date=_date(str(entry.get("from_date") or ""), loc), start=clock(t0), end=clock(t1))
    if reason == "reuse_language":
        to = str(entry.get("delivered") or "")
        return text.format(date=_date(str(entry.get("from_date") or ""), loc), language=_language_name(to, loc) or to)
    try:
        n = max(1, int(entry.get("n") or 1))
    except (TypeError, ValueError):
        n = 1
    return _plural(text, n)


# A14 (engine/brief_problems.enumeration_entry): what the creator enumerated, said in one sentence: the head, then each typed issue. {count}, {named}, {said}: number words
# (2 to 20, else digits); {noun}: the creator's own noun ("companies"), else "items"; {names}: the names, short.
ENUMERATION_TEXT: Dict[str, Dict[str, str]] = {
    "head.count_names": {"en": "You listed {count} {noun}", "es": "Listaste {count} {noun}"},
    "head.names": {"en": "You listed {n} {noun}", "es": "Listaste {n} {noun}"},
    "head.count": {"en": "You asked for {count} {noun}", "es": "Pediste {count} {noun}"},
    "enumeration_names_missing": {"en": "the video names {named} (missing: {names})", "es": "el video nombra {named} (faltan: {names})"},
    "enumeration_count_contradicted": {"en": "it says {said}", "es": "dice {said}"},
    "enumeration_items_added": {"en": "it also names {names}", "es": "también nombra {names}"},
    "enumeration_count_not_met": {"en": "the video counts {counted}", "es": "el video cuenta {counted}"},
    "enumeration_met": {"en": "The video names all {count} {noun} you listed.", "es": "El video nombra todo lo que listaste: {count} {noun}."},
    "enumeration_met_names": {"en": "The video names everything you listed ({noun}).", "es": "El video nombra todo lo que listaste ({noun})."},
    "enumeration_met_count": {"en": "The video has the {count} {noun} you asked for.", "es": "El video tiene {count} {noun}, como pediste."},
    "enumeration_count_kept": {"en": "Nothing in the video gives another number than your {count} {noun}.", "es": "Nada en el video da otro número que tus {count} {noun}."},
}


def enumeration_line(entry: Dict[str, Any], loc: str) -> str:
    """A14: "You listed six companies; the video names four (missing: Amazon, Anthropic); it says eight." / "Listaste seis companies; el video nombra cuatro (...)"."""
    from common import enumeration as en
    T = ENUMERATION_TEXT
    W = lines_koja.ENUMERATION_WORDS.get(loc)   # Korean and Japanese: digits and their own joiners
    noun = str(entry.get("noun") or (W["items"] if W else "elementos" if loc == "es" else "items"))
    n = _count(entry.get("count"))
    names = [str(x) for x in entry.get("names") or []] if isinstance(entry.get("names"), list) else []
    w = lambda k: en.number_word(k, loc) if k >= 2 and not W else str(k)   # noqa: E731
    issues = [i for i in (entry.get("issues") if isinstance(entry.get("issues"), list) else []) if i in T]
    if not issues:
        reason = str(entry.get("reason") or "")
        if reason == "enumeration_count_kept" and n:
            return T[reason][loc].format(count=w(n), noun=noun)
        if reason != "enumeration_met":
            return ""
        if n and names:
            return T["enumeration_met"][loc].format(count=w(n), noun=noun)
        if names:
            return T["enumeration_met_names"][loc].format(noun=noun)
        return T["enumeration_met_count"][loc].format(count=w(n), noun=noun) if n else ""
    head = (T["head.count_names"] if n and names else T["head.count"] if n else T["head.names"])[loc].format(count=w(n), n=w(len(names)), noun=noun)
    parts = []
    for i in issues:
        if i == "enumeration_names_missing":
            parts.append(T[i][loc].format(named=w(_count(entry.get("named"))) if _count(entry.get("named")) else (W["none"] if W else "ninguno" if loc == "es" else "none"), names=en.line_names([str(x) for x in entry.get("missing") or []], 50)))
        elif i == "enumeration_count_contradicted":
            said = [w(_count(x)) for x in entry.get("said") or [] if _count(x)]
            parts.append(T[i][loc].format(said=(W["and"] if W else " y " if loc == "es" else " and ").join(said)))
        elif i == "enumeration_items_added":
            parts.append(T[i][loc].format(names=en.line_names([str(x) for x in entry.get("added") or []], 40)))
        elif i == "enumeration_count_not_met":
            parts.append(T[i][loc].format(counted=w(_count(entry.get("counted")))))
    sep, end = (W["sep"], W["end"]) if W else ("; ", ".")
    return head + sep + sep.join(parts) + end


def line(entry: Dict[str, Any], locale: Optional[str] = None) -> str:
    """One plain sentence for an entry, in English, Spanish, Korean or Japanese ('' when there is nothing to say: an unknown code is counted, never worded)."""
    loc = _loc(locale)
    reason = entry.get("reason")
    if reason == "illustrations_returned":   # R533: the unused part of the illustrations line came back (common/illustrations_refund.py)
        try:
            from common import illustrations_refund
            return illustrations_refund.line(entry, loc)
        except Exception:   # noqa: BLE001 - the record is information
            return ""
    if entry.get("field") == "enumeration":   # A14
        try:
            return enumeration_line(entry, loc)
        except Exception:   # noqa: BLE001 - the record is information
            return ""
    if str(reason or "") in REUSE_TEXT:   # W3.2
        return reuse_line(entry, loc)
    if entry.get("field") == "motion":   # R530 (common/motion_record.py)
        from common import motion_record
        return motion_record.line(entry, loc)
    if reason == "look_set_auto":   # R538 (common/animation_sets.py): "Look: Presenters (chosen automatically because the topic is business)."
        from common import animation_sets
        return animation_sets.line(entry, loc)
    if reason in ("claims_not_checked", "facts_from_material") and isinstance(entry.get("claims"), list) and entry["claims"]:
        return REASON_TEXT[reason][loc].format(**_claims_words(entry, loc))
    if reason == "claims_not_checked" and (_count(entry.get("n")) > 0 or _count(entry.get("scenes")) > 0):   # R502/R506: only the checker's placeholder was unconfirmed (rows stored by R502
        return NARRATION_PART_NOT_CHECKED[loc]                                                                  # carried its count as "n"): a part of the narration, never "N facts"
    if reason in ("claims_not_checked", "facts_from_material"):   # (a row without its claims: the plain sentence)
        return CLAIMS_PLAIN[reason][loc]
    if reason in REASON_TEXT:
        asked = str(entry.get("asked") or "").replace("_", " ")
        kind = asked[3:] if asked.startswith("no ") else asked
        count = "".join(re.findall(r"\d+", asked)[:1])
        scene = (SCENE_NAMES.get(str(entry.get("asked") or "")) or {}).get(loc) or asked or SCENE_NAMES["scene"].get(loc) or "scene"
        structure = STRUCTURE_NAMES["list" if count else (asked if asked in STRUCTURE_NAMES else "")][loc].format(n=count)
        got = str(entry.get("delivered") or "")
        return REASON_TEXT[reason][loc].format(asked=scene if str(entry.get("field") or "").startswith("elements.") else asked, delivered=got.replace("_", " "),
                                               what=(ELEMENT_NAMES.get(kind) or {}).get(loc) or kind, count=count, structure=structure, look=(LOOK_NAMES.get(got) or {}).get(loc) or got.replace("_", " "))
    if entry.get("field") == "language" and entry.get("status") == "applied" and entry.get("delivered"):
        name = _language_name(str(entry["delivered"]), loc)
        if name:
            return (LANGUAGE_VOICELESS_TEXT if entry.get("voiceless") else LANGUAGE_TEXT)[loc].format(language=name)
    if entry.get("field") == "music" and entry.get("status") == "applied" and entry.get("delivered") == "music":   # music on (the words asked for it): never "Music: music."
        return MUSIC_ON_TEXT[loc]
    if entry.get("field") == "music_mood" and entry.get("status") == "applied" and entry.get("delivered") not in (None, "", "none") and entry.get("asked"):
        mood = _mood_title(str(entry["asked"]), loc)
        if mood:
            return MUSIC_MOOD_TEXT[loc].format(mood=mood, track=str(entry["delivered"]))
    if entry.get("status") == "applied" and entry.get("delivered") is not None:
        name = (FIELD_NAMES.get(str(entry.get("field"))) or {}).get(loc) or str(entry.get("field"))
        got = str(entry.get("delivered"))
        if loc == "es":   # the switch values are words too: "Música: none." / "Subtítulos: off." were English inside a Spanish sentence
            got = VALUE_ES.get((str(entry.get("field")), got)) or VALUE_ES.get(("", got)) or (("página web" + got[len("web page"):]) if got.startswith("web page") else got)
        elif loc in lines_koja.VALUE_TEXT:   # the same in Korean and Japanese
            vt = lines_koja.VALUE_TEXT[loc]
            got = vt.get((str(entry.get("field")), got)) or vt.get(("", got)) or ((lines_koja.WEB_PAGE[loc] + got[len("web page"):].replace(", ", lines_koja.LIST_SEP[loc], 1)) if got.startswith("web page") else got)
        return APPLIED_TEXT[loc].format(field=name, delivered=got.replace("_", " "))
    return ""


# the delivered values the generic line names, in Spanish (by field when the word agrees with it; ("", value) for any field). Names (a voice, a track, a site) stay as they are.
VALUE_ES = {("music", "none"): "ninguna", ("narration", "none"): "ninguna", ("music_mood", "none"): "ninguna", ("narration", "narrator"): "con narrador",
            ("captions", "off"): "desactivados", ("captions", "on"): "activados", ("pace", "faster"): "más rápido", ("pace", "slower"): "más lento",
            ("background_colour", "light"): "claro", ("background_colour", "warm"): "cálido", ("background_colour", "dark"): "oscuro",
            ("background_motion", "still"): "quieto", ("background_motion", "moving"): "en movimiento", ("background_motion", "3d"): "3D",
            ("backdrop", "behind the characters"): "detrás de los personajes", ("backdrop", "behind the text scenes"): "detrás de las escenas de texto", ("backdrop", "automatic"): "automático",
            ("pictures", "own media only"): "solo tus fotos y videos", ("", "none"): "ninguno", ("", "off"): "desactivado", ("", "on"): "activado", ("", "normal"): "normal"}


CLAIMS_PLAIN = {"claims_not_checked": REASON_TEXT["claims_unverified"],
                "facts_from_material": {"en": "Some facts come from your material and were not checked against other sources.", "es": "Algunos datos vienen de tu material y no se comprobaron con otras fuentes."}}


# R506: only the fact check's placeholder (a product beat with no specific to quote) was left unconfirmed: it is no fact, so no count of facts (R502 said "We could not check 1 fact in the narration.")
NARRATION_PART_NOT_CHECKED = {"en": "We could not check part of the narration.", "es": "No pudimos comprobar una parte de la narración."}


def _count(v: Any) -> int:
    try:
        return max(0, int(v or 0))
    except (TypeError, ValueError):
        return 0


def _claims_words(entry: Dict[str, Any], loc: str) -> Dict[str, Any]:
    """Slice 9: {n, facts, claims} of a claims line: the count with its singular or plural ("1 fact", "3 facts"; "1 dato", "3 datos"), the first claims quoted, and how many more."""
    claims = [str(c) for c in entry["claims"]][:MAX_CLAIMS]
    try:
        n = max(int(entry.get("n") or len(claims)), len(claims))
    except (TypeError, ValueError):
        n = len(claims)
    if len(claims) < MAX_CLAIMS:   # R506: fewer claims than a row keeps means every real claim is quoted; a row stored by R502 whose n also counted the checker's placeholder ("and 1 more") reads right
        n = len(claims)
    cw = lines_koja.CLAIM_WORDS.get(loc)
    if cw:   # Korean and Japanese: their own quotes and separator, a counter and no plural ("“A”, “B” 외 2건", "「A」、「B」ほか2件")
        quoted = cw["sep"].join(cw["quote"].format(c=c) for c in claims)
        more = n - len(claims)
        if more > 0:
            quoted += cw["more"].format(more=more)
        return {"n": n, "facts": cw["facts"], "claims": quoted}
    quoted = ", ".join(f"“{c}”" for c in claims)
    more = n - len(claims)
    if more > 0:
        quoted += (f" y {more} más" if loc == "es" else f" and {more} more")
    facts = ("dato" if n == 1 else "datos") if loc == "es" else ("fact" if n == 1 else "facts")
    return {"n": n, "facts": facts, "claims": quoted}


def _mood_title(mood: str, loc: str) -> str:
    """"Upbeat music" / "Música alegre": the mood as the app's title of the entry says it (common/understood); '' for a mood nobody names."""
    try:
        from common import understood
        return understood._t("music_mood." + mood, loc) if ("music_mood." + mood) in understood.TEXT else ""   # noqa: SLF001
    except Exception:   # noqa: BLE001 - the record is information
        return ""


def _language_name(code: str, loc: str) -> str:
    """The name of a narration language in the creator's UI language ("English", "inglés"); '' for a code nobody names."""
    try:
        from common import lang_names
        c = code[:2].lower()
        if c not in lang_names.ENGLISH_NAME:
            return ""
        if loc in lines_koja.LOCALES:
            return lines_koja.language_name(c, loc)   # "영어", "英語"
        return lang_names.name_of(c) if loc == "en" else lang_names.name_of(c, loc="es").lower()   # Spanish writes languages in lowercase
    except Exception:   # noqa: BLE001 - the record is information
        return ""


def view(item: Optional[Dict[str, Any]], locale: Optional[str] = None) -> Dict[str, Any]:
    """What the API adds to a FINISHED video: {"delivery": [entry + "line" + "title"], "delivery_state": "as_asked" | "adapted"}; {} for a video without a record (made
    before this, the knob off, not finished). R493: an entry the creator cannot read (no plain line or no title, e.g. the untyped `other` of an older row) is left out, and the
    state is that of the entries shown (an unreadable entry never makes the video "adapted" without saying why)."""
    it = item or {}
    if str(it.get("status") or "").upper() not in ("COMPLETE", "COMPLETED"):
        return {}
    rec = loads(it.get("delivery"))
    try:   # R533: the money fact of the illustrations line, read from the row (the one place it is written), never stored twice
        from common import illustrations_refund
        refund_entry = illustrations_refund.delivery_entry(it)
        if refund_entry:
            rec = list(rec) + [refund_entry]
    except Exception:   # noqa: BLE001 - the record is information
        pass
    voiceless = any(e.get("field") == "narration" and e.get("delivered") == "none" for e in rec if isinstance(e, dict))   # (rows stored before the language entry carried it)
    named_music = any(e.get("field") in ("music_mood", "music_track") and e.get("status") == "applied" for e in rec if isinstance(e, dict))
    out, shown = [], []
    for e in rec:
        if named_music and e.get("field") == "music" and e.get("status") == "applied" and e.get("delivered") == "music":
            continue   # one music row: the one that names the mood and the track says more than "The video has background music."
        if voiceless and e.get("field") == "language" and not e.get("voiceless"):
            e = {**e, "voiceless": True}
        text = line(e, locale)
        row = {**e, **({"line": text} if text else {}), **_title(e, locale)}
        if row.get("line") and row.get("title"):
            out.append(row)
            shown.append(e)
    if not out:
        return {}
    return {"delivery": _one_background(out, locale), **_state(shown)}


def _one_background(rows: List[Dict[str, Any]], locale: Optional[str]) -> List[Dict[str, Any]]:
    """The record has one entry per field, so a "plain white background" was two rows on the video ("Plain background", "Light background") where Create said ONE thing
    ("Plain light background"). When the words asked for both and both were simply applied, the view shows one row with Create's own wording (common/understood.py); the
    stored record is not changed. Any other case (one of the two adapted, a form choice) keeps its own rows, because then they do not say the same thing."""
    try:
        from common import understood
        m = next((e for e in rows if e.get("field") == "background_motion"), None)
        c = next((e for e in rows if e.get("field") == "background_colour"), None)
        if not m or not c or any(e.get("status") != "applied" or e.get("source") != "words" for e in (m, c)):
            return rows
        fields = {"background_motion": {"value": str(m.get("asked") or ""), "stance": "want", "source": "words", "confidence": "high", "status": "applied", "evidence": m.get("evidence") or "-"},
                  "background_colour": {"value": str(c.get("asked") or ""), "stance": "want", "source": "words", "confidence": "high", "status": "applied", "evidence": c.get("evidence") or "-"}}
        got = understood._background(fields, understood._loc(locale))   # noqa: SLF001 - the one wording of the background
        if not got or "." not in got[0][len("background."):]:
            return rows
        one = {k: v for k, v in m.items() if k != "line"}
        one.update(field="background", asked=f"{m.get('asked')}, {c.get('asked')}", delivered=f"{m.get('delivered')}, {c.get('delivered')}", title=got[1],
                   line=AS_ASKED_TEXT[_loc(locale)].format(what=got[1][:1].lower() + got[1][1:]))   # R493: every row the API shows has a line
        return [one if e is m else e for e in rows if e is not c]
    except Exception:   # noqa: BLE001 - the record is information
        return rows


def _title(entry: Dict[str, Any], locale: Optional[str]) -> Dict[str, str]:
    """Slice 5 (common/understood.py): `title`, a short label of what the entry is about ("No music", "Pictures"), for the app's "What we did with your request"."""
    if entry.get("field") in REUSE_TITLE:   # W3.2: "Made from your video"
        return {"title": REUSE_TITLE[entry["field"]][_loc(locale)]}
    if entry.get("field") == "motion":   # R530
        from common import motion_record
        return {"title": motion_record.title(_loc(locale))}
    try:
        from common import understood
        text = understood.title(entry, locale)
        return {"title": text} if text else {}
    except Exception:   # noqa: BLE001 - the record is information
        return {}


def _state(record: List[Dict[str, Any]]) -> Dict[str, str]:
    """Slice 5: `delivery_state`, "as_asked" (every entry applied, or only information) or "adapted" (something was adapted or not available: the app opens the section)."""
    try:
        from common import understood
        got = understood.state(record)
        return {"delivery_state": got} if got else {}
    except Exception:   # noqa: BLE001
        return {}


# ------------------------------------------------------------------------------------------------ Korean and Japanese (4 Dec 2026, common/lines_koja.py: machine-translated, not natively reviewed)
def _loc(locale: Any) -> str:
    """'es', 'ko' or 'ja' for those locales ("es-MX", "ko-KR", "ja_JP"), else 'en'."""
    p = str(locale or "")[:2].lower()
    return p if p in ("es", "ko", "ja") else "en"


from common import lines_koja  # noqa: E402  (the ko/ja texts are merged into the tables above; the en/es texts are unchanged; a missing ko/ja text is the English one)

for _table, _extra in ((REASON_TEXT, lines_koja.REASON_TEXT), (ELEMENT_NAMES, lines_koja.ELEMENT_NAMES), (SCENE_NAMES, lines_koja.SCENE_NAMES),
                       (STRUCTURE_NAMES, lines_koja.STRUCTURE_NAMES), (FIELD_NAMES, lines_koja.FIELD_NAMES), (LOOK_NAMES, lines_koja.LOOK_NAMES),
                       (REUSE_TEXT, lines_koja.REUSE_TEXT), (REUSE_TITLE, lines_koja.REUSE_TITLE), (SHAPE_NAMES, lines_koja.SHAPE_NAMES), (CLAIMS_PLAIN, lines_koja.CLAIMS_PLAIN),
                       (ENUMERATION_TEXT, lines_koja.ENUMERATION_TEXT)):
    lines_koja.merge(_table, _extra)
for _table, _extra in ((APPLIED_TEXT, lines_koja.APPLIED_TEXT), (AS_ASKED_TEXT, lines_koja.AS_ASKED_TEXT), (LANGUAGE_TEXT, lines_koja.LANGUAGE_TEXT),
                       (LANGUAGE_VOICELESS_TEXT, lines_koja.LANGUAGE_VOICELESS_TEXT), (MUSIC_ON_TEXT, lines_koja.MUSIC_ON_TEXT), (MUSIC_MOOD_TEXT, lines_koja.MUSIC_MOOD_TEXT),
                       (NARRATION_PART_NOT_CHECKED, lines_koja.NARRATION_PART_NOT_CHECKED)):
    lines_koja.merge_flat(_table, _extra)
