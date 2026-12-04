"""W3.2 (docs/MAKE_ANOTHER.md): the SAME finished video in another shape or another language, made from its stored plan. No new planning call.

Shape:    the stored plan (its script, narration audio, pictures, research) is laid out again for the new frame by code, then only rendered. Most scenes lay themselves out
          from the frame at render time (every element lists all four shapes, docs/RESPONSIVE_LAYOUT.md); what the plan itself fixed for its shape is re-done here:
          the frame, the placement of the creator's own clips (R459: shown whole, never cropped; `vidup.settle_fit` with no planner wish = the rule of the new shape),
          and the hand-drawn boards (whiteboard_policy.compose + untangle for the new shape, then the renderer's own geometry check, score.defects: a board that still
          has an overlap or leaves the board makes the reuse refuse, before any charge is spent on a render). The narration is unchanged, so its audio is reused.
Language: one model call translates the narration and every word the scenes show (titles, labels, list items, chapter names, the title and description), keeping the
          plan's structure, its scenes and its pictures; ids, search queries, numbers, formulas and code never reach the model's answer (code copies them back). New speech
          in a voice of the target language, captions from the measured word times of that speech (the beat step), the same fact rule (every number of the narration must
          survive the translation: one repair call, then the record says how many scenes changed a number), the safety check on the translated words.

What cannot be reused (a recording-led video, characters on a stage, several languages, a chosen stage background for a new shape, the creator's own script for a new
language, a plan made before scenes kept their measured media, a board that does not fit the new shape) is said by `blockers`: the apps then offer the plain shortcut
(Create opened with the same request), never a broken reuse.

Pure functions plus `run`, which the Plan step calls with the stored plan; `Io` carries the few storage calls so the tests run without AWS.
"""
import copy
import json
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

SHAPES = ("16:9", "9:16", "1:1", "4:5")
LANGUAGES = ("en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi")   # = engine/voices.READY: the nine languages with a voice (a test keeps them equal)
CHARACTER_SCENES = ("presenter", "vector_scene", "dialogue")          # characters on a stage: their backdrops and voices are chosen per shape and per language
AUDIO_FIELDS = ("tts_hash", "audio_key", "duration", "voice", "register", "tempo", "words_key", "silent", "voiceless")   # what the beat step's speech writes into `beat.media`

# Scene prop keys whose string values are NOT words a viewer reads: ids, file keys, search queries (the pictures are kept, so their query must not change), styles,
# positions, numbers, code and formulas. Their values never come from the model's answer (copied back from the source). A key ending in one of KEEP_SUFFIXES is kept too.
KEEP_KEYS = frozenset((
    "image_query", "image_queries", "clip_query", "clip_queries", "query", "asset", "photo", "photos", "user_clip", "media", "id", "ids", "icon", "color", "colour",
    "kind", "mode", "style", "side", "size", "framing", "ink", "zone", "scene", "backdrop", "backdrop_inherited", "character", "speaker", "cast", "language", "lang",
    "emphasis", "mark", "connect", "from", "to", "fit", "ken_burns", "locator", "tool", "outlet", "code", "formula", "value", "values", "high", "low", "delta", "date",
    "url", "href", "src", "key", "type", "layout", "variant", "theme", "shape", "position", "anchor", "align", "cues", "say", "board", "draw", "pick", "chosen",
    "region", "country", "flag", "credit", "ledger", "word", "prefix", "unit_code", "format", "palette", "motion", "transition", "pose", "gesture", "expression",
    "near", "on", "accent", "target", "ref", "refs", "parent", "link", "reply", "node", "nodes_order", "series_id",
))
EDGE_KEYS = frozenset(("edges", "arcs", "links", "connections"))   # [from_id, to_id, label?]: the two ids are never words
TYPE_KEEP = {"map": frozenset(("name",))}                          # a map's place names were resolved to places when the video was made: they stay as found
KEEP_SUFFIXES = ("_id", "_ids", "_key", "_keys", "_query", "_queries", "_url", "_urls", "_color", "_colour", "_style")
SKIP_SUBTREES = frozenset(("locator", "cues", "media", "ledger", "ledgers", "element"))   # never walked: places, timings, stored media

MAX_TEXT = 1200            # one screen text longer than this is not a label: left as it is
NUM_RE = re.compile(r"\d+(?:[.,   ]\d{3})*(?:[.,]\d+)?")


class Blocked(Exception):
    """The plan cannot be reused this way; `.reason` is a stable key (docs/MAKE_ANOTHER.md, the list of reasons)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# ------------------------------------------------------------------------------------------------ what can be reused
def _types(plan: Dict[str, Any]) -> List[str]:
    return [str(((b or {}).get("scene") or {}).get("type") or "") for b in plan.get("beats") or []]


def common_blockers(plan: Dict[str, Any]) -> List[str]:
    """Reasons the plan cannot be reused at all ([] = it can)."""
    out: List[str] = []
    if not isinstance(plan, dict) or plan.get("kind") == "recording":
        return ["recording"]
    beats = plan.get("beats") or []
    if not beats:
        return ["plan_too_old"]
    if any(not ((b.get("media") or {}).get("duration")) for b in beats):   # the measured media were stored with the plan from the timeline step on: an older plan has none
        out.append("plan_too_old")
    if any(t in CHARACTER_SCENES for t in _types(plan)) or (plan.get("presenter") or {}).get("decision") == "presenter":
        out.append("characters")
    if plan.get("polyglot"):
        out.append("several_languages")
    return out


def shape_blockers(plan: Dict[str, Any], aspect: str) -> List[str]:
    out = common_blockers(plan)
    if aspect not in SHAPES:
        out.append("shape_not_ready")
    elif (plan.get("frame") or {}).get("aspect", "16:9") == aspect:
        out.append("same_shape")
    sb = plan.get("stage_background")
    if isinstance(sb, dict) and sb.get("kind") not in (None, "auto") and sb.get("shown") == "stage":   # R485: the creator's background is ONE scene of the old shape
        out.append("chosen_background")
    return out


def language_blockers(plan: Dict[str, Any], language: str) -> List[str]:
    out = common_blockers(plan)
    if language not in LANGUAGES:
        out.append("language_not_ready")
    elif str(plan.get("language") or "en")[:2] == language:
        out.append("same_language")
    if (plan.get("script_mode") or {}).get("mode") in ("as_written", "written", "theirs") or (plan.get("script_mode") or {}).get("from"):   # the creator's own words: a translation is a new text of theirs
        out.append("own_script")
    if "slide" in _types(plan):   # a deck's pages are pictures of its own words
        out.append("slides")
    return out


# ------------------------------------------------------------------------------------------------ shape
def board_groups(beats: Sequence[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """The boards of a plan: consecutive whiteboard beats where each next one says `board: same` share one board (whiteboard_policy.compose's own rule)."""
    groups: List[List[Dict[str, Any]]] = []
    prev = False
    for b in beats:
        sc = b.get("scene") or {}
        if sc.get("type") != "whiteboard" or not isinstance(sc.get("props"), dict):
            prev = False
            continue
        p = sc["props"]
        if prev and p.get("board") == "same" and groups:
            groups[-1].append(p)
        else:
            groups.append([p])
        prev = True
    return groups


def _refit_clips(node: Any, assets: Dict[str, Dict[str, Any]], aspect: str, resolution: Optional[str], settle_fit: Callable[..., str]) -> int:
    n = 0
    if isinstance(node, dict):
        if isinstance(node.get("user_clip"), str) and node["user_clip"] in assets:
            a = assets[node["user_clip"]]
            if a.get("w") and a.get("h"):
                node["fit"] = settle_fit(None, int(a["w"]), int(a["h"]), aspect, resolution)   # no planner wish: the rule of the new shape (R459: whole, never a crop of a face)
                n += 1
        for k, v in node.items():
            if k not in SKIP_SUBTREES:
                n += _refit_clips(v, assets, aspect, resolution, settle_fit)
    elif isinstance(node, list):
        for v in node:
            n += _refit_clips(v, assets, aspect, resolution, settle_fit)
    return n


def relayout(plan: Dict[str, Any], aspect: str, *, frame_dict: Callable[..., Dict[str, Any]], settle_fit: Callable[..., str],
             compose: Optional[Callable[..., Dict[str, int]]] = None, untangle: Optional[Callable[..., Dict[str, int]]] = None,
             defects: Optional[Callable[..., Dict[str, Any]]] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The plan laid out for `aspect`: a NEW dict (the source is never changed). Raises Blocked. -> (plan, stats)."""
    why = shape_blockers(plan, aspect)
    if why:
        raise Blocked(why[0])
    p = copy.deepcopy(plan)
    fr = p.get("frame") or {}
    p["frame"] = frame_dict(aspect, fr.get("resolution"), fr.get("platform"))
    if isinstance(p.get("vector"), dict):
        p["vector"]["aspect"] = aspect
    assets = {str(a.get("id")): a for a in p.get("video_assets") or [] if isinstance(a, dict) and a.get("id")}
    stats: Dict[str, Any] = {"from": fr.get("aspect", "16:9"), "to": aspect, "clips_refit": 0, "boards": 0, "boards_split": 0, "untangled": 0}
    for b in p.get("beats") or []:
        stats["clips_refit"] += _refit_clips((b.get("scene") or {}).get("props"), assets, aspect, p["frame"].get("resolution"), settle_fit)
    captions = bool(p.get("captions", True))
    if any(t == "whiteboard" for t in _types(p)):
        if compose is None or defects is None:
            raise Blocked("board_layout")
        got = compose(p["beats"], aspect, captions)
        stats["boards_split"] = int((got or {}).get("split") or 0)
        for group in board_groups(p["beats"]):
            stats["boards"] += 1
            try:
                d = defects(group, aspect, captions)
                if (d.get("overlaps") or d.get("off_board")) and untangle is not None:
                    u = untangle(group, aspect, captions)
                    stats["untangled"] += sum(int(v or 0) for k, v in (u or {}).items() if k != "left")
                    d = defects(group, aspect, captions)
            except Exception:   # noqa: BLE001 - a board the layout cannot draw is not reused
                raise Blocked("board_layout")
            if d.get("overlaps") or d.get("off_board"):
                raise Blocked("board_layout")
    return p, stats


# ------------------------------------------------------------------------------------------------ language
def _keep(key: str) -> bool:
    return key in KEEP_KEYS or key.endswith(KEEP_SUFFIXES)


def _wordy(s: str) -> bool:
    return any(ch.isalpha() for ch in s) and len(s) <= MAX_TEXT and not s.startswith(("http://", "https://", "generation/", "s3://"))


def screen_texts(props: Any, path: str = "", scene_type: str = "", _edge: bool = False) -> Dict[str, str]:
    """Every string a viewer reads in a scene's props, by path ("title", "items.2.text", ...). Ids, queries, styles, numbers, code and formulas are left out; so are the
    two ids of an edge written as a list (`["lamp", "sky", "wasted"]`: only "wasted" is a word)."""
    out: Dict[str, str] = {}
    extra = TYPE_KEEP.get(scene_type, frozenset())
    if isinstance(props, dict):
        for k, v in props.items():
            if k in SKIP_SUBTREES or _keep(str(k)) or k in extra:
                continue
            out.update(screen_texts(v, f"{path}.{k}" if path else str(k), scene_type, _edge=k in EDGE_KEYS))
    elif isinstance(props, list):
        for i, v in enumerate(props):
            if _edge and isinstance(v, list):
                out.update({f"{path}.{i}.{j}": t for j, t in enumerate(v) if j >= 2 and isinstance(t, str) and _wordy(t)})
                continue
            out.update(screen_texts(v, f"{path}.{i}" if path else str(i), scene_type))
    elif isinstance(props, str) and path and _wordy(props):
        out[path] = props
    return out


def scene_texts(scene: Dict[str, Any]) -> Dict[str, str]:
    return screen_texts((scene or {}).get("props") or {}, "", str((scene or {}).get("type") or ""))


def put_texts(props: Any, pairs: Sequence[Tuple[str, str, str]]) -> int:
    """Writes each translated text (path, old, new) where the old one was; the names a sequence's messages point at follow their actors. -> how many were written."""
    done = 0
    renamed: Dict[str, str] = {}
    for k, old, new in pairs:
        new = new[: max(MAX_TEXT, 2 * len(old) + 40)]
        if set_path(props, k, new):
            done += 1
            if k.startswith("actors."):
                renamed[old] = new
    if renamed:
        follow_names(props, renamed)
    return done


def follow_names(props: Any, renamed: Dict[str, str]) -> int:
    """A sequence's messages name their actors (`from`, `to`): when an actor's name was translated, the names that point at it follow. -> how many were changed."""
    n = 0
    if isinstance(props, dict):
        for k, v in props.items():
            if k in ("from", "to") and isinstance(v, str) and v in renamed:
                props[k] = renamed[v]
                n += 1
            else:
                n += follow_names(v, renamed)
    elif isinstance(props, list):
        for v in props:
            n += follow_names(v, renamed)
    return n


def set_path(props: Any, path: str, value: str) -> bool:
    """Writes `value` at `path` only when a string is already there (the model can never add a key or change a structure)."""
    parts = path.split(".")
    node = props
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        if isinstance(node, list):
            if not part.isdigit() or int(part) >= len(node):
                return False
            if last:
                if not isinstance(node[int(part)], str):
                    return False
                node[int(part)] = value
                return True
            node = node[int(part)]
        elif isinstance(node, dict):
            if part not in node:
                return False
            if last:
                if not isinstance(node[part], str):
                    return False
                node[part] = value
                return True
            node = node[part]
        else:
            return False
    return False


def numbers(text: str) -> List[str]:
    """The numbers of a text as digit strings, whatever the separators ("1,000" and "1.000" and "1 000" are one number: 1000; "3.5" and "3,5" are 35). Sorted."""
    return sorted(re.sub(r"\D", "", m) for m in NUM_RE.findall(text or "") if re.sub(r"\D", "", m))


def translation_request(plan: Dict[str, Any], language: str) -> Dict[str, Any]:
    """What the translation call is given: the title, the description and, per scene, the narration and the screen texts by path. Nothing else of the plan."""
    beats = []
    for n, b in enumerate(plan.get("beats") or [], start=1):
        screen = scene_texts(b.get("scene") or {})
        if isinstance(b.get("chapter"), str) and _wordy(b["chapter"]):
            screen["@chapter"] = b["chapter"]
        beats.append({"n": n, "narration": "" if b.get("silent") else str(b.get("narration") or ""), "screen": [{"k": k, "t": v} for k, v in screen.items()]})
    return {"from": str(plan.get("language") or "en")[:2], "to": language, "title": str(plan.get("title") or ""), "description": str(plan.get("description") or "")[:4000], "beats": beats}


SYSTEM = """You translate the words of a finished explainer video into another language. The video keeps its pictures, its scenes and its structure: you change ONLY the words.
Rules:
- Translate the narration of every scene naturally, as a native narrator of the target language would say it, with the same meaning, tone and person, and about the same length (never add or drop a sentence).
- Keep every number, date, quantity and percentage exactly (write them the way the target language writes numbers). Keep names of people, places, works and organisations as they are known in the target language. Add no fact and remove none.
- Translate every screen text (titles, labels, list items, captions, chapter names): short, the same register, about the same length. A text that is a proper name, a brand or a symbol stays as it is.
- Return EVERY scene in order with the same "n", and EVERY screen text with its exact "k". Never invent a "k".
Return ONLY JSON: {"title": "...", "description": "...", "beats": [{"n": 1, "narration": "...", "screen": [{"k": "...", "t": "..."}]}]}"""

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["title", "description", "beats"],
          "properties": {"title": {"type": "string"}, "description": {"type": "string"},
                         "beats": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["n", "narration", "screen"],
                                                              "properties": {"n": {"type": "integer"}, "narration": {"type": "string"},
                                                                             "screen": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["k", "t"],
                                                                                                                   "properties": {"k": {"type": "string"}, "t": {"type": "string"}}}}}}}}}


def user_message(req: Dict[str, Any], lang_name: Callable[[str], str]) -> str:
    return (f"Translate from {lang_name(req['from'])} into {lang_name(req['to'])}.\n\n" + json.dumps(req, ensure_ascii=False))


def max_tokens_for(req: Dict[str, Any]) -> int:
    """Room for the whole answer: about the request's own size in tokens, twice (a translation is about as long as its source; the JSON is repeated), plus a margin."""
    chars = len(json.dumps(req, ensure_ascii=False))
    return int(min(32000, max(2000, chars // 2 + 1500)))


def check_answer(req: Dict[str, Any], answer: Any) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """The answer as {"title", "description", "beats": {n: {"narration", "screen": {k: t}}}} or None when it cannot be used, and the problems found (a list of short codes)."""
    if not isinstance(answer, dict) or not isinstance(answer.get("beats"), list):
        return None, ["not_json"]
    got: Dict[int, Dict[str, Any]] = {}
    for b in answer["beats"]:
        if isinstance(b, dict) and isinstance(b.get("n"), int):
            got[int(b["n"])] = {"narration": str(b.get("narration") or "").strip(),
                                "screen": {str(s.get("k")): str(s.get("t") or "").strip() for s in b.get("screen") or [] if isinstance(s, dict) and s.get("k") is not None}}
    problems: List[str] = []
    for src in req["beats"]:
        mine = got.get(src["n"])
        if mine is None:
            return None, ["missing_scene"]
        if src["narration"].strip() and not mine["narration"]:
            return None, ["empty_narration"]
        if src["narration"].strip() and numbers(src["narration"]) != numbers(mine["narration"]):
            problems.append(f"numbers:{src['n']}")
        if src["narration"] and len(mine["narration"]) > 3 * len(src["narration"]) + 60:
            problems.append(f"length:{src['n']}")
    out = {"title": str(answer.get("title") or "").strip() or req["title"], "description": str(answer.get("description") or "").strip(), "beats": got}
    return out, problems


def apply_translation(plan: Dict[str, Any], req: Dict[str, Any], ans: Dict[str, Any], language: str, *, voice_for: Callable[[str, List[str]], str]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """A NEW plan in `language`: the translated words in place, the voices of the new language (the nearest voice to each old one, same gender), the beat's speech
    fields cleared (the beat step makes the new speech and its word times) and its picture kept. -> (plan, stats)."""
    p = copy.deepcopy(plan)
    stats = {"scenes": 0, "screen": 0, "screen_kept": 0, "numbers_changed": 0}
    by_n = {b["n"]: b for b in req["beats"]}
    for n, b in enumerate(p.get("beats") or [], start=1):
        src, mine = by_n[n], ans["beats"][n]
        if src["narration"].strip():
            b["narration"] = mine["narration"]
            stats["scenes"] += 1
            if numbers(src["narration"]) != numbers(mine["narration"]):
                stats["numbers_changed"] += 1
        props = (b.get("scene") or {}).get("props")
        pairs = []
        for item in src["screen"]:
            k, t = item["k"], mine["screen"].get(item["k"], "")
            if not t:
                stats["screen_kept"] += 1
            elif k == "@chapter":
                b["chapter"] = t
                stats["screen"] += 1
            else:
                pairs.append((k, item["t"], t))
        done = put_texts(props, pairs)
        stats["screen"] += done
        stats["screen_kept"] += len(pairs) - done
        b.pop("say", None)
        b.pop("translation", None)
        if isinstance(b.get("media"), dict):
            b["media"] = {k: v for k, v in b["media"].items() if k not in AUDIO_FIELDS}
    p["language"] = language
    p["title"] = ans["title"][:200]
    if ans.get("description"):
        p["description"] = ans["description"][:5000]
    p.pop("say", None)   # R297: pronunciations were written for the old language
    if isinstance(p.get("voices"), dict):
        taken: List[str] = []
        new = {}
        for role, v in p["voices"].items():
            nv = voice_for(str(v), taken)
            new[role] = nv
            taken.append(nv)
        p["voices"] = new
    p.pop("voice_rate", None)
    return p, stats


# ------------------------------------------------------------------------------------------------ storage: the new video's own copies
CLIP_RE = re.compile(r"assets/clip_[0-9a-f]{8}_[0-9a-f]{8}\.mp4$")   # a stock clip: a working file (the bucket expires it after 7 days): its copy is a working file too


def stored_keys(node: Any, prefix: str) -> List[str]:
    """Every storage key of the source video the plan names (strings that start with its prefix)."""
    out: List[str] = []
    if isinstance(node, dict):
        for v in node.values():
            out += stored_keys(v, prefix)
    elif isinstance(node, list):
        for v in node:
            out += stored_keys(v, prefix)
    elif isinstance(node, str) and node.startswith(prefix) and ".." not in node:
        out.append(node)
    return out


def rekey(node: Any, src: str, dst: str, keep: Callable[[str], bool]) -> Any:
    if isinstance(node, dict):
        return {k: rekey(v, src, dst, keep) for k, v in node.items()}
    if isinstance(node, list):
        return [rekey(v, src, dst, keep) for v in node]
    if isinstance(node, str) and node.startswith(src) and ".." not in node and not keep(node):
        return dst + node[len(src):]
    return node


class Io:
    """The storage calls `move` needs (awsio in the Lambda; a dict in the tests). `copy(src, dst, working=False)`: `working=True` marks the copy as a working file
    (the bucket's 7-day rule), as the original stock clip was."""

    def __init__(self, head: Callable[[str], Any], copy_object: Callable[..., None]):
        self.head, self.copy = head, copy_object


def move(plan: Dict[str, Any], src_prefix: str, dst_prefix: str, io: Io) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The plan with its stored files as the NEW video's own: EVERY file the plan names is copied into the new video's folder, so the new video never depends on the
    first one (its edits, its deletion, GDPR erasure, the 7-day expiry of its working files) and the render, which only loads files of the video's own folder
    (render_chunk_handler.make_image_loader / make_clip_loader), finds every one. Stock clips are copied as working files (they expire 7 days after the copy, like the
    clips of any new video; deploy round 4: a REFERENCED clip rendered as an empty scene). The person's My media library is never touched or duplicated.
    A file that is gone (an expired stock clip or picture, a source deleted meanwhile) clears that beat's picture, so the beat step finds it again from the scene's
    stored search (the record says so); its speech stays when it is there. -> (plan, stats)."""
    keys = list(dict.fromkeys(stored_keys(plan, src_prefix)))
    for k in list(keys):   # the word times of each narration file sit beside it
        if k.endswith(".wav"):
            keys.append(k[:-4] + ".words.json")
    keys = list(dict.fromkeys(keys))
    stats: Dict[str, Any] = {"copied": 0, "clips_copied": 0, "missing": 0, "refresh": []}
    missing = set()
    for k in keys:
        clip = bool(CLIP_RE.search(k))
        try:
            if clip:
                io.copy(k, dst_prefix + k[len(src_prefix):], working=True)
                stats["clips_copied"] += 1
            else:
                io.copy(k, dst_prefix + k[len(src_prefix):])
            stats["copied"] += 1
        except Exception:   # noqa: BLE001 - a file that is gone: that beat makes it again
            if not k.endswith(".words.json"):
                missing.add(k)
    stats["missing"] = len(missing)
    p = copy.deepcopy(plan)
    for b in p.get("beats") or []:
        m = b.get("media") or {}
        if missing.intersection(stored_keys(m, src_prefix)):
            b["media"] = {k: v for k, v in m.items() if k in AUDIO_FIELDS and not (isinstance(v, str) and v in missing)}   # its picture is found again; its speech stays when it is there
            stats["refresh"].append(b.get("id"))
    p = rekey(p, src_prefix, dst_prefix, keep=lambda s: False)
    left = stored_keys(p, src_prefix)
    if left:   # never: every key was moved. A plan that still named the first video's folder would render empty scenes (the loaders refuse it)
        raise ValueError(f"reuse left {len(left)} key(s) in the source folder")
    return p, stats


# ------------------------------------------------------------------------------------------------ the record
def record(kind: str, *, src_date: str, to: str, stats: Dict[str, Any], src_record: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """The delivery record of the new video: one line that says what it was made from and what changed (common/delivery.line words it), what had to be found again,
    and the creator's own wishes of the first video that still hold (the shape or the language they asked before is left out: this video changed it)."""
    out: List[Dict[str, Any]] = [{"field": "made_from", "status": "applied", "reason": f"reuse_{kind}", "delivered": to, "from_date": src_date[:10], "source": "product"}]
    if kind == "language":   # R505: the new language has its own "Language" entry, as a shape reuse carries the first video's ("The video is narrated in Spanish." / "El video está narrado en español.")
        quiet = any(isinstance(e, dict) and (e.get("field") == "narration" and e.get("delivered") == "none" or e.get("field") == "language" and e.get("voiceless")) for e in src_record or [])
        out.append({"field": "language", "status": "applied", "asked": to, "delivered": to, "source": "product", **({"voiceless": True} if quiet else {})})
    refresh = len(stats.get("refresh") or [])
    if refresh:
        out.append({"field": "pictures", "status": "adapted", "reason": "reuse_pictures_found_again", "n": refresh, "source": "product"})
    if kind == "language" and stats.get("numbers_changed"):
        out.append({"field": "facts", "status": "not_checked", "reason": "reuse_numbers_changed", "n": int(stats["numbers_changed"]), "source": "product"})
    drop = {"shape": ("aspect", "platform", "made_from"), "language": ("language", "voice", "made_from", "script", "facts.unverified")}[kind]
    for e in src_record or []:
        if isinstance(e, dict) and e.get("field") not in drop and e.get("source") in ("words", "form", "template") and len(out) < 40:
            out.append(e)
    return out


def beats_to_make(plan: Dict[str, Any], needs_media: Callable[[Dict[str, Any], Dict[str, Any]], bool]) -> List[str]:
    return [b["id"] for b in plan.get("beats") or [] if needs_media(plan, b)]


def picture_kept(plan: Dict[str, Any], beat: Dict[str, Any]) -> bool:
    """The beat step of a reused plan: True when the beat still has its picture (only its speech is made again); False when the picture must be found (a new or cleared one)."""
    if not plan.get("reuse"):
        return False
    m = beat.get("media") or {}
    t = ((beat.get("scene") or {}).get("type")) or ""
    props = (beat.get("scene") or {}).get("props") or {}
    if t == "image":
        return (bool(m.get("asset")) or bool(m.get("no_photo"))) and m.get("query") == props.get("image_query")
    if t == "gallery":
        return (bool(m.get("gallery")) or bool(m.get("no_photo"))) and m.get("query") == "|".join(props.get("image_queries") or [])
    if t == "clip":
        return bool(m.get("clip_asset") or m.get("asset") or m.get("no_photo"))
    return True   # text scenes, charts, maps: what they prepared (`element`) is kept
