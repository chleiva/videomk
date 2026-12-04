"""R424 S2 (docs/MEDIA_SOURCING_FALLBACK_R422.md 3.6): the deterministic repair of a picture scene that has no verified media. No model, no network, no new cost. The narration is NEVER dropped: every repair keeps
the beat, its audio and its words; only the picture duty changes. In order, for each lost scene:

  1. RETYPE   a PLACE (a country, a region, a frame such as "South Asia", a city the bundled geodata knows) becomes the existing `map` element: the same words, drawn from our own geodata (no rights issue,
              verified by construction). Only when the scene is about the place (not a person or an event that merely names one), the map budget of the video allows (max_per_video), and the offline resolver
              (scenes/elements/_resolve.py, no network) knows every name.
  2. MERGE    the neighbour's verified still continues under this narration: the previous beat's picture (else the next one's), with the Ken Burns move that CONTINUES the neighbour's (it ends where theirs ends or
              starts where theirs starts: no jump at the cut). Never across a chapter boundary, never more than two merged scenes per picture, never footage (a clip would restart).
  3. BACKDROP the scene becomes a title over a real backdrop (`props.backdrop = {"kind": "auto"}`, resolved by engine/backdrop_plan.py): the narration's own first clause is the text (never the alt of the
              missing picture), so the words still read, over the video's own media or a moving background.

Works on a COPY: the plan stored by the timeline step is not changed, so an edit re-derives the same result from the same plan and media.
"""
import copy
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

# words that describe HOW a place is shown, never what is shown
VIEW_WORDS = frozenset("""satellite satellites view views from space orbit orbital earth aerial overhead top above drone map maps image images photo photos picture pictures photograph photographs shot shots seen
showing shows landscape landscapes skyline flag flags territory region regions border borders country countries nation coast coastline capital city cities continent topographic relief night lights over across
located location area areas geography geographic illustration diagram scenic famous beautiful famous panorama panoramic""".split())
STOP = frozenset("the a an of and in on at to from with by for as near around".split())
# a scene about people or an event is never turned into a map just because the words name a place
PERSON_CUES = frozenset("""portrait portraits speech speaking speaker president prime minister king queen emperor leader leaders dictator general generals soldier soldiers troops army armies crowd crowds protest protesters
people man men woman women child children signing signed meeting interview wedding family face faces team players player actor actress scientist scientists doctor doctors worker workers
battle battles war bomb bombing destroyed ruins funeral parade rally""".split())
MIN_COVER = 0.6
MAX_MAP_NAMES = 4
MERGE_PER_PICTURE = 2
OPPOSITE = {"in": "out", "out": "in", "left": "right", "right": "left"}   # Ken Burns: the move that continues a neighbour's (its end is our start, or our end is its start)

_WORD = re.compile(r"[A-Za-zÀ-ÿ0-9]+(?:['’][A-Za-z]+)?")


def _words(text: Any) -> List[str]:
    return _WORD.findall(str(text or ""))


def _key(entity: Dict[str, Any]) -> Tuple:
    return (entity.get("t"), entity.get("id") or tuple(entity.get("box") or ()) or (entity.get("lon"), entity.get("lat")), str(entity.get("n") or "").lower())


def _resolver():
    from .scenes.elements import _resolve as R   # lazy: the geodata index is loaded on first use only

    return R


def place_names(props: Dict[str, Any]) -> List[str]:
    """The names of the places the scene is ABOUT, from its alt and its search words, or [] when it is not about a place. Greedy longest span first over the words of one text; every span must resolve with the
    OFFLINE resolver (no network); the names must make up at least MIN_COVER of the text's content words (view words, filler and years do not count), and no person or event cue may appear."""
    R = _resolver()
    best: List[Tuple[str, Dict[str, Any]]] = []
    best_cover = 0.0
    for text in (props.get("alt"), props.get("image_query"), props.get("clip_query"), " ".join(props.get("image_queries") or [])):
        words = _words(text)
        low = [w.lower() for w in words]
        if not words:
            continue
        if any(w in PERSON_CUES for w in low):
            return []
        content = [i for i, w in enumerate(low) if w not in VIEW_WORDS and w not in STOP and not (w.isdigit() and len(w) == 4)]
        if not content:
            continue
        found: List[Tuple[str, Dict[str, Any]]] = []
        covered = set()
        i = 0
        while i < len(words):
            hit = None
            for n in range(min(4, len(words) - i), 0, -1):
                span = " ".join(words[i:i + n])
                if all(low[k] in STOP or low[k] in VIEW_WORDS for k in range(i, i + n)):
                    continue
                try:
                    ent = R.resolve_offline(span, "any")
                    hit = None if (ent.get("t") == "place" and span[:1].islower()) else (n, span, ent)   # a city name written in lower case is probably a common word ("reading", "nice")
                except Exception:   # noqa: BLE001 - NotFound, Ambiguous or anything else: this span is not a place we can draw
                    hit = None
                if hit:
                    break
            if hit:
                n, span, ent = hit
                found.append((span, ent))
                covered.update(range(i, i + n))
                i += n
            else:
                i += 1
        cover = len(covered & set(content)) / float(len(content))
        if found and cover > best_cover:
            best, best_cover = found, cover
    if best_cover < MIN_COVER:
        return []
    out: List[str] = []
    seen = set()
    for span, ent in best:
        k = _key(ent)
        if k not in seen:
            seen.add(k)
            out.append(span if span[:1].isupper() else span.title())
    return out[:MAX_MAP_NAMES]


def _join(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def map_scene(props: Dict[str, Any]) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """(the map props, the patch `prepare` would have stored) for a scene about places, or None. Offline only: a name the bundled data cannot resolve means no map."""
    names = place_names(props)
    if not names:
        return None
    from .scenes.elements import _mapdraw as MD, maps

    R = _resolver()
    try:
        p = maps.sanitize({"mode": "focus", "focus": names, "title": _join(names)})
        resolved = {}
        for role, name in maps.needed(p):
            resolved[MD.entity_key(role, name)] = R.resolve_offline(name, role)
        clean = maps.sanitize({**p, "resolved": resolved})
        if len(clean.get("resolved", {})) < len(maps.needed(clean)):
            return None
        v2 = _maps_v2()
        return ({**p, "v2": True} if v2 else p), {"resolved": clean["resolved"], **({"v2": True} if v2 else {})}
    except Exception:   # noqa: BLE001
        return None


def _maps_v2() -> bool:
    """R425: with the knob `maps_v2_on` a retyped map is a v2 map (full-bleed, camera, labels); off: the map of before, byte for byte."""
    try:
        from common import ai_knobs
        return ai_knobs.on("maps_v2_on")
    except Exception:   # noqa: BLE001
        return False


def _sourcing_v2() -> bool:
    try:
        from common import ai_knobs
        return ai_knobs.on("sourcing_v2_on")
    except Exception:   # noqa: BLE001
        return False


def _still_of(beat: Dict[str, Any], info: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The neighbour's verified still (never footage, never a gallery): {asset, ken, photo}, or None."""
    t = (beat.get("scene") or {}).get("type")
    p = (beat.get("scene") or {}).get("props") or {}
    if t == "image" and info.get("asset"):
        return {"asset": info["asset"], "ken": str(p.get("ken_burns") or "in"), "photo": p.get("photo")}
    if t == "clip" and not info.get("clip_asset") and info.get("asset"):   # a clip that became a still photo
        return {"asset": info["asset"], "ken": "in", "photo": None}
    return None


def _word_prop(props: Dict[str, Any]) -> Dict[str, Any]:
    return {"word": props["word"]} if props.get("word") else {}


def repair_one(i: int, beats: List[Dict[str, Any]], infos: List[Dict[str, Any]], used: Dict[str, int], maps_used: int, max_maps: int) -> Optional[Dict[str, Any]]:
    """Repair the lost picture scene `i` in place (beats[i] and infos[i] are replaced by new objects). -> {"a": "map"|"merge"|"backdrop"} (and the details)."""
    b, inf = beats[i], infos[i]
    scene, props = b.get("scene") or {}, (b.get("scene") or {}).get("props") or {}
    # 1. a place becomes the map
    if maps_used < max_maps:
        got = map_scene(props)
        if got:
            mp, patch = got
            beats[i] = {**b, "scene": {"type": "map", "props": mp}}
            infos[i] = {**inf, "asset": None, "clip_asset": None, "gallery": None, "element": patch, "element_failed": False}
            return {"a": "map", "names": mp["focus"]}
    # 2. merge with a neighbour's verified still, continuing its motion
    v2 = _sourcing_v2()   # R487 (2): with the knob no repair shows a picture twice: a lost picture is never the neighbour's found picture again, it is the calm text scene below (or a spare picture: engine/qa_defects_r464.repair_pacing)
    for j in (i - 1, i + 1):
        if j < 0 or j >= len(beats) or inf.get("no_repeat"):   # R451 (N1): a beat that lost its picture BECAUSE it repeated another scene's is not given a neighbour's picture to repeat: it becomes the calm text scene below
            continue
        if (j == i - 1 and b.get("chapter")) or (j == i + 1 and beats[j].get("chapter")):   # a chapter is a new start: its picture does not run across the boundary
            continue
        s = _still_of(beats[j], infos[j])
        if s is None or used.get(s["asset"], 0) >= MERGE_PER_PICTURE:
            continue
        if v2 and not s["photo"]:   # (the person's own photo may still run on: they chose it)
            continue
        used[s["asset"]] = used.get(s["asset"], 0) + 1
        query = str(props.get("image_query") or props.get("clip_query") or props.get("alt") or "")[:80]
        np_ = {"image_query": query, "alt": str(props.get("alt") or query)[:70], "ken_burns": OPPOSITE.get(s["ken"], "out"), **({"photo": s["photo"]} if s["photo"] else {}), **_word_prop(props)}
        beats[i] = {**b, "scene": {"type": "image", "props": np_}}
        infos[i] = {**inf, "asset": s["asset"], "credit": None, "clip_asset": None, "gallery": None, "element": None, "element_failed": False}
        return {"a": "merge", "with": beats[j].get("id") or "s%d" % (j + 1)}
    # 3. a title over a real backdrop: the words of the narration, never the alt of the missing picture
    from .plan import card_text

    narration = str(b.get("narration") or "").strip()
    text = card_text(narration) if narration else (str(props.get("word") or "").strip() or str(props.get("alt") or "").strip())
    if v2 and narration:   # R487 (4): a whole clause, never a sentence cut with an ellipsis
        from . import qa_defects_r487
        text = qa_defects_r487.card_line(narration) or text
        if inf.get("short"):   # R492 (3): a gallery none of whose pictures could be labelled: the names the voice lists are the words of the scene, the whole sentence (never cut at the first comma of the list)
            try:
                from . import qa_defects_r492
                text = qa_defects_r492.names_line(narration) or text
            except Exception:   # noqa: BLE001 - the card line stays
                pass
    beats[i] = {**b, "scene": {"type": "title", "props": {"title": text, "subtitle": "", "backdrop": {"kind": "auto"}}}}
    infos[i] = {**inf, "asset": None, "clip_asset": None, "gallery": None, "element": None, "element_failed": False}
    return {"a": "backdrop"}


def repair(plan: Dict[str, Any], infos: Sequence[Dict[str, Any]], bad: Sequence[Dict[str, Any]]) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(the repaired plan copy, the repaired infos, the actions) for the violations `bad` (media_contract.check output), in order."""
    from .scenes import ELEMENTS

    plan2 = {**plan, "beats": list(plan["beats"])}
    infos2 = [dict(x) for x in infos]
    max_maps = ELEMENTS["map"].max_per_video if "map" in ELEMENTS and ELEMENTS["map"].max_per_video else 3
    if _maps_v2():   # R425: the cap of maps v2 (5 in a long video, 2 in a short-form one: engine/place_nouns.map_cap)
        from . import place_nouns
        words = sum(len(str(b.get("narration") or "").split()) for b in plan2["beats"])
        max_maps = place_nouns.map_cap(words <= 150)
    maps_used = sum(1 for b in plan2["beats"] if (b.get("scene") or {}).get("type") == "map")
    used: Dict[str, int] = {}
    actions: List[Dict[str, Any]] = []
    for v in bad:
        i = v["i"]
        got = repair_one(i, plan2["beats"], infos2, used, maps_used, max_maps)
        if got:
            if got["a"] == "map":
                maps_used += 1
            actions.append({"id": v["id"], "from": v["type"], **got})
    return plan2, infos2, actions
