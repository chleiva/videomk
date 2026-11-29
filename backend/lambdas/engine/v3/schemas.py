"""Planner v3 schemas (WP2, docs/ENGINE_V3_REVIEW_2026-11-29.md sections 4.3 and 4.5): the JSON schemas the staged director asks the model to fill, and the validators that say
which beats are wrong so a patch call repairs only those.

Pure functions, no model, no network. Two jobs:

* BUILD a schema for a given set of allowed scene types (`beat_sheet_schema`, `scenes_schema`, `patch_schema`, `music_schema`, and the tiny S0/producer replies). The `scene_type`
  enum is built per video, so a whiteboard video cannot choose `chart`. The props of a scene type come from ONE place each:
    - a registry element (scenes/elements/*): its own `samples` (realistic props, the same ones the tests and the preview sheet draw) give the shape and types, its director-facing
      `doc` gives the names of keys that no sample shows, which keys are optional and the enums (`"a"|"b"`);
    - the ten built-in types (title ... clip) live in BUILTIN_PROPS below, checked in tests against `plan.sanitize_props`, which is what really cleans them.
  Schemas carry no length or range limits: strict structured output does not support them, and the code owns them anyway (`sanitize_props` truncates, the validators below count).
  Every object has `additionalProperties: false` and every key is `required` unless it is documented as optional, because that is what the model's grammar needs (and the API
  allows only a limited number of optional fields per request; the schemas here stay well inside it).
* VALIDATE an answer and return a list of problems (never raise), each `{"beat": <1-based n or None>, "field": ..., "error": ...}`, so the caller sends back
  `[{beat: 4, error: "..."}]` and gets a patch for beats 4 only (`failing_beats`, `repair_request`, `apply_patch`).

v3 rule (tests/test_planner_switch.py): this module never reads v2 prompt text; it uses v2's deterministic helpers (`plan.sanitize_props`, hold limits) only.
"""
import copy
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

Schema = Dict[str, Any]
Problem = Dict[str, Any]

MOODS = ("calm", "bright", "tense")
MAX_TITLE_CHARS = 60
MAX_INTENT_CHARS = 120

_STR: Schema = {"type": "string"}
_INT: Schema = {"type": "integer"}
_NUM: Schema = {"type": "number"}
_BOOL: Schema = {"type": "boolean"}


def _obj(properties: Dict[str, Schema], required: Optional[Sequence[str]] = None) -> Schema:
    """A closed object: every property required unless `required` says which are."""
    return {"type": "object", "properties": properties, "required": list(properties) if required is None else list(required), "additionalProperties": False}


def _arr(items: Schema) -> Schema:
    return {"type": "array", "items": items}


def _enum(values: Iterable[str]) -> Schema:
    return {"type": "string", "enum": list(values)}


# ---------------------------------------------------------------------------------------------- props per scene type
# The built-in types. Mirrors plan.sanitize_props (the truth, which accepts and cleans these); tests feed samples of each through both.
BUILTIN_PROPS: Dict[str, Schema] = {
    "title": _obj({"title": _STR, "subtitle": _STR}, ["title"]),
    "bullets": _obj({"heading": _STR, "items": _arr(_STR), "style": _STR, "accent": _STR, "emphasis": _INT, "icons": _arr(_STR)}, ["heading", "items"]),
    "diagram": _obj({"title": _STR, "nodes": _arr(_obj({"id": _STR, "label": _STR, "icon": _STR}, ["id", "label"])), "edges": _arr(_arr(_STR)),
                     "style": _STR, "accent": _STR, "emphasis": _INT}, ["title", "nodes", "edges"]),
    "chart": _obj({"kind": _enum(("bar", "line")), "title": _STR, "labels": _arr(_STR), "values": _arr(_NUM), "unit": _STR, "highlight": _INT}, ["kind", "title", "labels", "values", "unit"]),
    "timeline": _obj({"title": _STR, "events": _arr(_obj({"date": _STR, "label": _STR}))}),
    "stat": _obj({"value": _STR, "label": _STR}),
    "quote": _obj({"text": _STR, "attribution": _STR}),
    "image": _obj({"image_query": _STR, "alt": _STR, "word": _STR, "photo": _STR}, ["image_query", "alt"]),
    "gallery": _obj({"image_queries": _arr(_STR), "alt": _STR, "word": _STR}, ["image_queries", "alt"]),
    "clip": _obj({"clip_query": _STR, "alt": _STR, "clip_queries": _arr(_STR), "word": _STR}, ["clip_query", "alt"]),
}


def _registry() -> Dict[str, Any]:
    from ..scenes import registry as reg
    if not reg.ELEMENTS:
        reg.load_all()
    return reg.ELEMENTS


def known_scene_types(include_hidden: bool = False) -> List[str]:
    """Every scene type the engine can draw and the director may be offered (built-ins first, then the registry in registration order). Hidden types (slide, presenter,
    vector_scene, whiteboard) are written only by special paths and are listed only on request."""
    from .. import scenes
    els = _registry()
    return [t for t in scenes.SCENE_TYPES if t in BUILTIN_PROPS or (t in els and (include_hidden or not els[t].hidden))]


def _infer(values: List[Any], optional_names: Optional[set] = None) -> Schema:
    """One schema that accepts every sample value: objects merged key by key (a key missing from some sample, or documented optional, is not required), arrays by item,
    int+float is `number`, different kinds are `anyOf`."""
    optional_names = optional_names or set()
    values = [v for v in values if v is not None]
    if not values:
        return dict(_STR)
    kinds = []
    for v in values:
        k = "boolean" if isinstance(v, bool) else "integer" if isinstance(v, int) else "number" if isinstance(v, float) else "string" if isinstance(v, str) else "array" if isinstance(v, (list, tuple)) else "object" if isinstance(v, dict) else "string"
        if k not in kinds:
            kinds.append(k)
    if set(kinds) == {"integer", "number"}:
        kinds = ["number"]
    branches: List[Schema] = []
    for k in kinds:
        same = [v for v in values if (k == "number" and isinstance(v, (int, float)) and not isinstance(v, bool)) or (k != "number" and _kind_of(v) == k)]
        if k == "object":
            keys: List[str] = []
            for v in same:
                keys += [x for x in v if x not in keys]
            props = {x: _infer([v[x] for v in same if x in v], optional_names) for x in keys}
            req = [x for x in keys if x not in optional_names and all(x in v for v in same)]
            branches.append(_obj(props, req))
        elif k == "array":
            branches.append(_arr(_infer([i for v in same for i in v], optional_names)))
        else:
            branches.append({"type": k})
    return branches[0] if len(branches) == 1 else {"anyOf": branches}


def _kind_of(v: Any) -> str:
    return "boolean" if isinstance(v, bool) else "integer" if isinstance(v, int) else "number" if isinstance(v, float) else "string" if isinstance(v, str) else "array" if isinstance(v, (list, tuple)) else "object" if isinstance(v, dict) else "string"


def _doc_keys(doc: str) -> List[Tuple[str, str]]:
    """(key, text of its segment) for the top-level keys inside the first {...} of an element doc line `- name: {key (<=50), key2: [...], optional key3}`."""
    start = doc.find("{")
    if start < 0:
        return []
    depth, seg, segs = 0, "", []
    for ch in doc[start:]:
        if ch in "{[(":
            depth += 1
            if depth == 1:
                continue
        elif ch in "}])":
            depth -= 1
            if depth == 0:
                segs.append(seg)
                break
        if ch == "," and depth == 1:
            segs.append(seg)
            seg = ""
        else:
            seg += ch
    out = []
    for s in segs:
        m = re.match(r"\s*(?:optional\s+)?([a-z_][a-z_0-9]*)", s)
        if m:
            out.append((m.group(1), s))
    return out


def _doc_optional_names(doc: str) -> set:
    names = set(re.findall(r"\boptional\s+\"?([a-z_][a-z_0-9]*)", doc))
    names |= set(re.findall(r"\b([a-z_][a-z_0-9]*)\b[^,{}\[\]]{0,40}\(?[<>=\d \-]*,? ?optional", doc))
    return names - {"a", "the", "of", "to", "and", "or", "in", "is", "an"}


def _scalar_from_doc(seg: str) -> Optional[Schema]:
    """The schema of a documented key no sample shows, when its shape is a plain scalar; None when it is a list or an object (then it is left out, see loose_keys)."""
    body = seg.split(":", 1)[1] if ":" in seg else seg
    if "[" in body or "{" in body or re.search(r"\b\d+\s*-\s*\d+\s+(strings|names|labels|ids|lists)\b", body) or re.search(r"\blist\b", body):
        return None
    alts = re.findall(r"\"([a-z_]+)\"", body)
    if "|" in body and len(alts) >= 2:
        return _enum(alts)
    if re.search(r"\b(true|false)\b", body) or "bool" in body:
        return dict(_BOOL)
    if re.search(r"\binteger\b|\bindex\b", body):
        return dict(_INT)
    if re.search(r"\bnumber\b", body):
        return dict(_NUM)
    return dict(_STR)


_PROPS_CACHE: Dict[str, Tuple[Schema, List[str]]] = {}


def _element_props(stype: str) -> Tuple[Schema, List[str]]:
    el = _registry()[stype]
    optional = _doc_optional_names(el.doc)
    samples = [s for s in (el.samples or []) if isinstance(s, dict)]
    inferred = _infer(samples, optional)
    props = dict(inferred.get("properties", {}))
    required = [k for k in inferred.get("required", []) if k in props]
    loose: List[str] = []
    for key, seg in _doc_keys(el.doc):
        if key in props:
            continue
        sc = _scalar_from_doc(seg)
        if sc is None:
            loose.append(key)
        else:
            props[key] = sc
    # an enum written in the doc ("a"|"b") narrows a string the samples showed
    for key, seg in _doc_keys(el.doc):
        alts = re.findall(r"\"([a-z_]+)\"", seg.split(":", 1)[1] if ":" in seg else "")
        if key in props and props[key] == {"type": "string"} and "|" in seg and len(alts) >= 2:
            props[key] = _enum(alts)
    return _obj(props, required), loose


def props_schema(stype: str) -> Schema:
    """The closed JSON schema of one scene type's props. Unknown type: ValueError."""
    if stype in BUILTIN_PROPS:
        return copy.deepcopy(BUILTIN_PROPS[stype])
    if stype not in _registry():
        raise ValueError(f"unknown scene type {stype!r}")
    if stype not in _PROPS_CACHE:
        _PROPS_CACHE[stype] = _element_props(stype)
    return copy.deepcopy(_PROPS_CACHE[stype][0])


def loose_keys(stype: str) -> List[str]:
    """Documented keys of an element that the schema does not carry (lists and objects no sample shows): optional by construction, left to `sanitize_props`."""
    if stype in BUILTIN_PROPS:
        return []
    props_schema(stype)
    return list(_PROPS_CACHE[stype][1])


def _types(allowed: Optional[Sequence[str]]) -> List[str]:
    types = list(allowed) if allowed is not None else known_scene_types()
    if not types:
        raise ValueError("no scene types allowed")
    for t in types:
        if t not in BUILTIN_PROPS and t not in _registry():
            raise ValueError(f"unknown scene type {t!r}")
    return list(dict.fromkeys(types))


# ---------------------------------------------------------------------------------------------- the schemas
def beat_sheet_schema(allowed_types: Optional[Sequence[str]] = None, *, speakers: Optional[Sequence[str]] = None, moods: Sequence[str] = MOODS) -> Schema:
    """S1: `{legit, reason?, title, description, mood, chapters?, beats: [{narration, scene_type, intent, chapter?, speaker?, pause?: {hold, why}}]}`.
    `scene_type` is the enum of what THIS video may use; `speaker` the cast ids when there are any (omit `speakers` for a plain narrator video: the key is then left out)."""
    types = _types(allowed_types)
    beat_props: Dict[str, Schema] = {"narration": _STR, "scene_type": _enum(types), "intent": _STR, "chapter": _STR}
    beat_req = ["narration", "scene_type", "intent"]
    if speakers:
        beat_props["speaker"] = _enum(speakers)
    beat_props["pause"] = _obj({"hold": _NUM, "why": _STR})
    return _obj({"legit": _BOOL, "reason": _STR, "title": _STR, "description": _STR, "mood": _enum(moods), "chapters": _arr(_STR),
                 "beats": _arr(_obj(beat_props, beat_req))}, ["legit", "title", "description", "mood", "beats"])


def _scene_branches(types: Sequence[str], extra: Optional[Dict[str, Schema]] = None, extra_required: Sequence[str] = ()) -> List[Schema]:
    out = []
    for t in types:
        props = {"n": _INT, "scene_type": {"type": "string", "enum": [t]}, **(extra or {}), "props": props_schema(t)}
        out.append(_obj(props, ["n", "scene_type", *extra_required, "props"]))
    return out


def scenes_schema(allowed_types: Optional[Sequence[str]] = None) -> Schema:
    """S2: `{beats: [{n, scene_type, props}]}`, one entry per beat of the beat sheet; each entry is one branch per allowed type, so `props` has that type's keys. The model echoes
    the beat's `scene_type` (the validator checks it against the beat sheet), because a grammar cannot look up the type of beat n."""
    branches = _scene_branches(_types(allowed_types))
    return _obj({"beats": _arr(branches[0] if len(branches) == 1 else {"anyOf": branches})})


def patch_schema(allowed_types: Optional[Sequence[str]] = None, *, beats: Optional[Sequence[int]] = None) -> Schema:
    """S1r/S2r: `{beats: [{n, narration?, scene_type?, props?}]}`. With `beats` the listed beat numbers are the only ones `n` may take (replace only the failing beats).
    An entry changes a beat's narration, or its scene (scene_type and props together), or both: the two entry shapes are separate branches."""
    types = _types(allowed_types)
    n_schema: Schema = {"type": "integer", "enum": sorted(set(int(b) for b in beats))} if beats else dict(_INT)
    narr = _obj({"n": n_schema, "narration": _STR}, ["n", "narration"])
    scene_branches = []
    for t in types:
        scene_branches.append(_obj({"n": n_schema, "narration": _STR, "scene_type": {"type": "string", "enum": [t]}, "props": props_schema(t)}, ["n", "scene_type", "props"]))
    branches = [narr, *scene_branches]
    return _obj({"beats": _arr({"anyOf": branches})})


def music_schema(track_ids: Sequence[str]) -> Schema:
    """S4: `{track, changes?: [{beat, track}]}` (what `plan.sanitize_music` reads). The ids are the catalogue's."""
    ids = list(dict.fromkeys(track_ids))
    if not ids:
        raise ValueError("no music tracks")
    return _obj({"track": _enum(ids), "changes": _arr(_obj({"beat": _INT, "track": _enum(ids)}))}, ["track"])


def language_variant_schema(codes: Sequence[str]) -> Schema:
    """S0: the language of the text and, when it clearly points to one country, the tag (`es-ES`). `variant` is "" when there is none."""
    return _obj({"language": _enum(codes), "variant": _STR})


def producer_schema(skill_ids: Sequence[str], max_picked: int = 2) -> Schema:
    """S0 producer: which craft guides apply (ids). The cap is checked by `validate_producer`; the grammar cannot count."""
    return _obj({"skills": _arr(_enum(skill_ids))})


def direction_schema(directions: Sequence[str]) -> Schema:
    """S0 look: `{direction, why}`."""
    return _obj({"direction": _enum(directions), "why": _STR})


# ---------------------------------------------------------------------------------------------- a small validator (the subset the schemas above use)
def check(value: Any, schema: Schema, path: str = "$") -> List[str]:
    """Problems of `value` against `schema` as `path: message` strings; [] when it fits. Supports type, enum, properties, required, additionalProperties false, items, anyOf."""
    if "anyOf" in schema:
        results = [check(value, s, path) for s in schema["anyOf"]]
        if any(not r for r in results):
            return []
        best = min(results, key=len)   # the branch that came closest explains the failure best
        return best if len(schema["anyOf"]) == 1 else [f"{path}: matches none of {len(results)} shapes (closest: {best[0] if best else '?'})"]
    t = schema.get("type")
    ok = {"string": isinstance(value, str), "boolean": isinstance(value, bool), "integer": isinstance(value, int) and not isinstance(value, bool),
          "number": isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and value not in (float("inf"), float("-inf")),
          "array": isinstance(value, list), "object": isinstance(value, dict), None: True}.get(t, True)
    if not ok:
        return [f"{path}: expected {t}, got {type(value).__name__}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{path}: {value!r} is not one of {schema['enum'] if len(schema['enum']) <= 12 else str(schema['enum'][:12])[:-1] + ', ...]'}"]
    problems: List[str] = []
    if t == "object":
        props = schema.get("properties", {})
        for k in schema.get("required", []):
            if k not in value:
                problems.append(f"{path}.{k}: missing")
        for k, v in value.items():
            if k in props:
                problems += check(v, props[k], f"{path}.{k}")
            elif schema.get("additionalProperties") is False:
                problems.append(f"{path}.{k}: not allowed here")
    elif t == "array" and "items" in schema:
        for i, v in enumerate(value):
            problems += check(v, schema["items"], f"{path}[{i}]")
    return problems


# ---------------------------------------------------------------------------------------------- validators (problems, never raises)
def _problem(beat: Optional[int], field: str, error: str) -> Problem:
    return {"beat": beat, "field": field, "error": error}


def _beat_of(path: str) -> Tuple[Optional[int], str]:
    m = re.match(r"\$\.beats\[(\d+)\](.*)", path)
    return (int(m.group(1)) + 1, m.group(2).lstrip(".") or "beat") if m else (None, path.replace("$.", "", 1))


def _from_check(messages: List[str], key: str = "beats") -> List[Problem]:
    out = []
    for msg in messages:
        path, _, err = msg.partition(": ")
        b, f = _beat_of(path)
        out.append(_problem(b, f, err))
    return out


def validate_beat_sheet(sheet: Any, allowed_types: Optional[Sequence[str]] = None, *, speakers: Optional[Sequence[str]] = None, moods: Sequence[str] = MOODS) -> List[Problem]:
    """Structure and the checks a grammar cannot make: scene types allowed, title and intent length, speakers in the cast, pause hold in range, narration present unless the
    beat is a pause (a silent beat). Beats are numbered from 1 in the problems. Length of the video, word counts and items said in order are the director's (WP3)."""
    if not isinstance(sheet, dict):
        return [_problem(None, "sheet", "the answer is not an object")]
    problems = _from_check(check(sheet, beat_sheet_schema(allowed_types, speakers=speakers, moods=moods)))
    if problems:
        return problems
    if sheet.get("legit") is False:   # a refusal: nothing else to check
        return []
    if len(sheet["title"].strip()) == 0 or len(sheet["title"]) > MAX_TITLE_CHARS:
        problems.append(_problem(None, "title", f"title must be 1-{MAX_TITLE_CHARS} characters (it is {len(sheet['title'])})"))
    if not sheet["beats"]:
        problems.append(_problem(None, "beats", "no beats"))
    from ..plan import MAX_HOLD_S, MIN_HOLD_S
    for i, b in enumerate(sheet["beats"], start=1):
        pause = b.get("pause")
        if not str(b["narration"]).strip() and not pause:
            problems.append(_problem(i, "narration", "empty narration without a pause"))
        if str(b["narration"]).strip() and pause:
            problems.append(_problem(i, "pause", "a pause beat has no narration"))
        if pause and not (MIN_HOLD_S <= float(pause["hold"]) <= MAX_HOLD_S):
            problems.append(_problem(i, "pause.hold", f"hold must be {MIN_HOLD_S:g}-{MAX_HOLD_S:g} seconds (it is {pause['hold']:g})"))
        if pause and not str(pause["why"]).strip():
            problems.append(_problem(i, "pause.why", "a pause needs its reason"))
        if not str(b["intent"]).strip() or len(b["intent"]) > MAX_INTENT_CHARS:
            problems.append(_problem(i, "intent", f"intent must be 1-{MAX_INTENT_CHARS} characters"))
    return problems


def validate_scenes(scenes: Any, beat_types: Sequence[str], *, sanitize: bool = True) -> List[Problem]:
    """`scenes` = the S2 answer, `beat_types` = the scene type of beat 1, 2, ... from the beat sheet. Checks: one entry per beat (no gaps, no repeats, no strangers), the echoed
    scene_type matches, props fit the type's schema and, with `sanitize`, are accepted by `plan.sanitize_props` (what the render path does, so a bad one would become a title card)."""
    if not isinstance(scenes, dict) or not isinstance(scenes.get("beats"), list):
        return [_problem(None, "scenes", "the answer must be {\"beats\": [...]}")]
    types = list(dict.fromkeys(beat_types))
    out: List[Problem] = []
    seen: Dict[int, Dict[str, Any]] = {}
    for idx, e in enumerate(scenes["beats"]):
        n = e.get("n") if isinstance(e, dict) else None
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= len(beat_types):
            out.append(_problem(n if isinstance(n, int) and not isinstance(n, bool) else None, "n", f"entry {idx + 1} has no valid beat number (1-{len(beat_types)})"))
            continue
        if n in seen:
            out.append(_problem(n, "n", "beat given twice"))
            continue
        seen[n] = e
    from ..plan import sanitize_props
    for n, stype in enumerate(beat_types, start=1):
        e = seen.get(n)
        if e is None:
            out.append(_problem(n, "props", "no scene for this beat"))
            continue
        if e.get("scene_type") != stype:
            out.append(_problem(n, "scene_type", f"must be {stype!r} (the beat sheet's choice), not {e.get('scene_type')!r}"))
            continue
        errs = check(e.get("props"), props_schema(stype), "$")
        if errs:
            out += [_problem(n, "props." + m.partition(": ")[0].replace("$", "").lstrip("."), m.partition(": ")[2]) for m in errs]
            continue
        if sanitize:
            try:
                sanitize_props(stype, e["props"])
            except (ValueError, TypeError, KeyError, AttributeError) as ex:
                out.append(_problem(n, "props", f"unusable for {stype}: {ex}"))
    return out


def validate_patch(patch: Any, failing: Sequence[int], beat_types: Sequence[str], allowed_types: Optional[Sequence[str]] = None) -> List[Problem]:
    """A patch may only name beats in `failing` (once each); a scene change must carry a scene_type from the allowed set with props that fit it (and `plan.sanitize_props`
    accepts), a narration change a non-empty string."""
    if not isinstance(patch, dict) or not isinstance(patch.get("beats"), list):
        return [_problem(None, "patch", "the answer must be {\"beats\": [...]}")]
    allowed = list(allowed_types) if allowed_types is not None else known_scene_types()
    out: List[Problem] = []
    seen = set()
    from ..plan import sanitize_props
    for idx, e in enumerate(patch["beats"]):
        n = e.get("n") if isinstance(e, dict) else None
        if not isinstance(n, int) or isinstance(n, bool):
            out.append(_problem(None, "n", f"entry {idx + 1} has no beat number"))
            continue
        if n not in failing:
            out.append(_problem(n, "n", f"beat {n} was not asked for (only {sorted(failing)})"))
            continue
        if n in seen:
            out.append(_problem(n, "n", "beat given twice"))
            continue
        seen.add(n)
        extra = set(e) - {"n", "narration", "scene_type", "props"}
        if extra:
            out.append(_problem(n, "fields", f"not allowed: {sorted(extra)}"))
        if not ("narration" in e or "scene_type" in e):
            out.append(_problem(n, "patch", "an entry changes narration or the scene"))
        if "narration" in e and (not isinstance(e["narration"], str) or not e["narration"].strip()):
            out.append(_problem(n, "narration", "empty narration"))
        if "scene_type" in e or "props" in e:
            st = e.get("scene_type")
            if st not in allowed:
                out.append(_problem(n, "scene_type", f"{st!r} is not allowed for this video"))
                continue
            errs = check(e.get("props"), props_schema(st), "$")
            if errs:
                out += [_problem(n, "props." + m.partition(": ")[0].replace("$", "").lstrip("."), m.partition(": ")[2]) for m in errs]
                continue
            try:
                sanitize_props(st, e["props"])
            except (ValueError, TypeError, KeyError, AttributeError) as ex:
                out.append(_problem(n, "props", f"unusable for {st}: {ex}"))
    for n in failing:
        if n not in seen and not any(p["beat"] == n for p in out):
            out.append(_problem(n, "patch", "no replacement for this beat"))
    return out


def validate_music(choice: Any, track_ids: Sequence[str], n_beats: int, max_segments: int = 3) -> List[Problem]:
    if not isinstance(choice, dict):
        return [_problem(None, "music", "the answer is not an object")]
    out = _from_check(check(choice, music_schema(track_ids)))
    if out:
        return out
    changes = choice.get("changes") or []
    if len(changes) > max_segments - 1:
        out.append(_problem(None, "changes", f"at most {max_segments - 1} changes"))
    for c in changes:
        if not 2 <= c["beat"] <= n_beats:
            out.append(_problem(c["beat"], "changes.beat", f"a change falls on a beat from 2 to {n_beats}"))
    return out


def validate_language_variant(reply: Any, codes: Sequence[str]) -> List[Problem]:
    if not isinstance(reply, dict):
        return [_problem(None, "language", "the answer is not an object")]
    out = _from_check(check(reply, language_variant_schema(codes)))
    v = reply.get("variant") if not out else ""
    if v and not (re.fullmatch(r"[a-z]{2,3}-[A-Z]{2}", v) and v.split("-")[0] == reply.get("language")):
        out.append(_problem(None, "variant", f"variant {v!r} must look like 'es-ES' and start with the language"))
    return out


def validate_producer(reply: Any, skill_ids: Sequence[str], max_picked: int = 2) -> List[Problem]:
    if not isinstance(reply, dict):
        return [_problem(None, "skills", "the answer is not an object")]
    out = _from_check(check(reply, producer_schema(skill_ids)))
    if not out and len(set(reply["skills"])) > max_picked:
        out.append(_problem(None, "skills", f"at most {max_picked} guides"))
    return out


# ---------------------------------------------------------------------------------------------- the repair loop's helpers
def failing_beats(problems: Iterable[Problem]) -> List[int]:
    """The beat numbers (1-based) named by problems, sorted. Problems without a beat (title, music...) are not about a beat."""
    return sorted({p["beat"] for p in problems if isinstance(p.get("beat"), int)})


def repair_request(problems: Iterable[Problem]) -> List[Dict[str, Any]]:
    """What goes back to the model: `[{beat: 4, error: "..."}]`, one entry per problem."""
    return [{"beat": p["beat"], "error": f"{p['field']}: {p['error']}"} if p.get("beat") is not None else {"error": f"{p['field']}: {p['error']}"} for p in problems]


def apply_patch(sheet: Dict[str, Any], patch: Dict[str, Any], only: Sequence[int]) -> Dict[str, Any]:
    """A copy of the beat sheet with the patch applied to the listed beats and nothing else: narration replaced, `scene_type` replaced (and the scene's props kept alongside
    as `props` for the Scenes stage). Beats the patch names that are not in `only` are ignored."""
    out = copy.deepcopy(sheet)
    for e in patch.get("beats", []):
        n = e.get("n")
        if n not in only or not isinstance(n, int) or not 1 <= n <= len(out["beats"]):
            continue
        beat = out["beats"][n - 1]
        if "narration" in e:
            beat["narration"] = e["narration"]
        if "scene_type" in e:
            beat["scene_type"] = e["scene_type"]
            if "props" in e:
                beat["props"] = e["props"]
    return out


# ---------------------------------------------------------------------------------------------- the treatment (stage S1a, docs/ENGINE_V3_TREATMENT.md)
TREATMENT_MAX_SECTIONS = 12


def treatment_schema() -> Schema:
    """The producer's plan, in plain English: the promise, the opening and ending, who speaks, the sections (each with its points, the facts and numbers to use, its sources, who speaks, the person's own
    pictures placed by id and what each shows) and what the research brought that is left out. Nothing about pictures, effects or music. Constant (it does not depend on the request), every key required
    (an empty list says "none"), so the API's grammar for it is small and cached."""
    voice = _obj({"id": _STR, "role": _STR, "says": _STR})
    placed = _obj({"id": _STR, "shows": _STR})
    section = _obj({"heading": _STR, "purpose": _STR, "points": _arr(_STR), "sources": _arr(_STR), "voices": _arr(_STR), "media": _arr(placed), "share": _NUM})
    return _obj({"promise": _STR, "audience": _STR, "opening": _STR, "ending": _STR, "voices": _arr(voice), "sections": _arr(section), "dropped": _arr(_obj({"item": _STR, "why": _STR}))})


def check_treatment(raw: Any) -> List[str]:
    """Problems of a treatment answer ([] when it can be used): it fits the schema, has at least one section with at least one point, and a promise."""
    if not isinstance(raw, dict):
        return ["$: the answer is not an object"]
    errs = check(raw, treatment_schema())
    if errs:
        return errs[:4]
    out = []
    if not str(raw["promise"]).strip():
        out.append("$.promise: empty")
    secs = raw["sections"]
    if not secs or len(secs) > TREATMENT_MAX_SECTIONS:
        out.append(f"$.sections: {len(secs)} sections (1 to {TREATMENT_MAX_SECTIONS} wanted)")
    elif not any(s["points"] for s in secs):
        out.append("$.sections: no section has a point")
    return out
