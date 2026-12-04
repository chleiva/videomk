"""R492 (docs/QA_DEFECTS6_R492.md): deterministic helpers for the defects the R490 Silk Road verification video showed (docs/QA_VERIFY_R490.md). No model, no network, USD 0. Words and the records' own fields only:
no picture is looked at, no face is recognised. Everything is read behind the existing knobs: `sourcing_v2_on` (1, 2, 3, 6) and `maps_v2_on` (4, 5); with a knob off none of its part runs.

  spare_unfit                    1   a spare picture may be shown on a scene only when it shares the scene's meaning: a name of the scene (or two of its words) stands in the spare's record or in the question it was
                                     found for, its record names no other country than the scene does, and no other period. The Colosseum of Rome does not open a Silk Road video under "6400 km" of "desert and mountain"
  same_thing / dedupe_things /   2   one sharp use per THING, not only per file: a second photograph of one monument (the same record entity, or the same proper name in both titles) is a repeat to the eye. The video's
  fresh_spares / spare_repeats       own subject (a name of its title: "Apollo 11", "Xi'an") and a country, a city or a sea are no "thing": many different pictures show them
  short_galleries / shot_label / 3   a gallery that lost shots the narration names is never an unlabelled pair: every shot that is left carries a label its own record supports, a shot that has none goes, one shot is a
  recut / off_topic                  labelled picture, none is a text scene. Its cuts keep the place the narration gave each shot. And a search result whose record says it is a statistic or a locator map, or that only
                                     names the country and not the site asked for, is not shown to the reviewer and not stored
  map_fix                        4   a route map: a stop the beat step dropped although the offline gazetteer knows it comes back; a map that says it is a sea route joins its stops by sea (engine/scenes/elements/
                                     _searoute.py), never straight over land; a caption never names a sea or a stop that is not drawn; what was done is a trace note
  (engine/sync.py)               5   the stops of a v2 map keep the words that name them
  names_nothing                  6   a strap that only describes what is seen, in small letters, is no label
"""
import re
from functools import lru_cache
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from . import qa_defects_r440 as qd
from . import qa_defects_r451 as q51
from . import qa_defects_r487 as q87
from . import query_rewrite as qr

# ----------------------------------------------------------------------------- shared: words, places, periods
_CAPRUN = re.compile(r"(?:[A-Z][\w'’]+)(?:[ -](?:[A-Z][\w'’]+))+")
_BROAD = frozenset("ocean sea desert river mountains mountain empire dynasty war road route coast valley peninsula island islands century people culture history trade".split())
_PERIOD_SKIP = frozenset("ancient imperial stone iron bronze colonial medieval".split())   # an age, not a people or a dynasty: "ancient city walls" contradicts nothing


def _words(text: Any) -> Set[str]:
    return set(qr.norm(qd.clean_text(text)).split())


def _stem(w: str) -> str:
    return w[:-1] if len(w) >= 5 and w.endswith("s") else w


def _record_of(entry: Any) -> Dict[str, str]:
    """What a stored picture says about itself: {"title", "entity", "caption", "query"} from a plan media entry (a beat's media, a gallery shot, a spare)."""
    e = entry if isinstance(entry, dict) else {}
    led = e.get("ledger") if isinstance(e.get("ledger"), dict) else {}
    return {"title": qd.clean_text(led.get("title") or ""), "entity": qd.clean_text(led.get("entity") or ""), "caption": qd.clean_text(e.get("caption") or ""), "query": str(e.get("query") or "")}


@lru_cache(maxsize=512)
def _region(name: str) -> str:
    """The country a name stands in ("Rome", "Italy", "Xi'an"), by the offline gazetteer of the maps; "" when the name is no place it knows, or several."""
    try:
        from .scenes.elements import _mapdraw2 as M2, _geo, _resolve as R
    except Exception:   # noqa: BLE001 - no map data, no region check
        return ""
    e = None
    try:
        c = R.resolve_offline(name, "shape")   # a country by its own name first ("Italy" is also the alias of a research station)
        if c.get("t") == "country" and c.get("id"):
            return str(c["id"])
    except Exception:   # noqa: BLE001
        pass
    try:
        e = R.resolve_offline(name, "point")
    except R.ResolveError:
        try:
            key = R.fold(str(name).split(",")[0])
            row = R.HISTORIC.get(key) if len(key) >= 5 else None   # "Xi'an", "Constantinople"; never a short word that is also a name ("Han")
            e = {"t": "point", "lon": row[4], "lat": row[5]} if row else None
        except Exception:   # noqa: BLE001
            e = None
    except Exception:   # noqa: BLE001
        e = None
    if not e or e.get("t") != "point":
        return ""
    try:
        ci = M2._country_at(float(e["lon"]), float(e["lat"]))   # noqa: SLF001
        return str(_geo.layer("adm0_50").meta[int(ci)][_geo.A0_ID]) if ci is not None else ""
    except Exception:   # noqa: BLE001
        return ""


def _place_names(text: Any) -> List[str]:
    """The names of a text that may be places: its capitalised runs and their words, without a lone capital at the start of a sentence."""
    t = qd.clean_text(text)
    out: List[str] = []
    for e in qr.entities(t, "", "", generic_last=True):
        if e.weak:
            continue
        for cand in [e.text] + [tok for tok in e.tokens if len(e.tokens) > 1]:
            c = str(cand).strip(" ,.;:()[]")
            if len(c) >= 4 and c[:1].isupper() and qr.norm(c) not in qr.STOP and c not in out:
                out.append(c)
    return out


def regions_of(text: Any) -> Set[str]:
    return {r for r in (_region(n) for n in _place_names(text)) if r}


def periods_of(text: Any) -> Set[str]:
    return {w for w in _words(text) if w in qd.PERIOD and w not in _PERIOD_SKIP}


# ----------------------------------------------------------------------------- 1: a spare is shown only where it shares the scene's meaning
def scene_text(beat: Dict[str, Any], props: Dict[str, Any]) -> str:
    """The words of the scene a spare would be shown on: what is said, what the scene writes, and what its own search asked for."""
    p0 = ((beat.get("scene") or {}).get("props")) or {}
    parts = [beat.get("narration"), props.get("title"), props.get("label"), p0.get("label"), p0.get("title"), p0.get("image_query"), p0.get("clip_query"), p0.get("alt")]
    return ". ".join(str(x) for x in parts if isinstance(x, str) and x.strip())


def spare_unfit(spare: Dict[str, Any], beat: Dict[str, Any], props: Dict[str, Any], plan: Optional[Dict[str, Any]] = None) -> str:
    """Why a spare picture may NOT be shown on this scene ("" when it may):
      "meaning"  its record (title, entity, caption) and the question it was found for share no name with the scene's words and fewer than two other words of four letters or more;
      "region"   the scene names a place and the record names places of other countries only;
      "period"   the scene names a people or a dynasty ("Han") and the record another one only ("Roman").
    A genuine picture of the video's own named subject (the mission of R451: `genuine`) is not judged: it is what the video is about."""
    if spare.get("genuine"):
        return ""
    rec = _record_of(spare)
    text = scene_text(beat, props)
    own = f"{rec['title']}. {rec['entity']}. {rec['caption']}"
    have = {_stem(w) for w in _words(f"{own}. {rec['query']}")}
    names = [w for w in q87.name_tokens(text) if len(w) >= 3]
    names += [w for w in q87.name_tokens(str((plan or {}).get("title") or "")) if len(w) >= 3 and w not in names]   # the video's own named subject is every scene's meaning ("Apollo 11", "Silk Road")
    shared_names = [w for w in names if _stem(w) in have]
    want = {_stem(w) for w in qr.content_words(text) if len(w) >= 4}
    if not shared_names and len(want & have) < 2:
        return "meaning"
    here, there = regions_of(text), regions_of(own)
    if here and there and not (here & there):
        return "region"
    p_here, p_there = periods_of(text), periods_of(f"{own}. {rec['query']}")
    if p_here and p_there and not (p_here & p_there):
        return "period"
    return ""


def backdrop_fits(scenes: Sequence[Dict[str, Any]], plan: Dict[str, Any]) -> Any:
    """fits(scene index, asset) for engine/backdrop_plan.assign: False when the found picture's record fails `spare_unfit` for that scene's words (a picture without a record, the person's own photo and a
    clip are not judged)."""
    beats = {str(b.get("id") or "s%d" % (i + 1)): b for i, b in enumerate(plan.get("beats") or [])}
    entry: Dict[str, Dict[str, Any]] = {}
    for b in plan.get("beats") or []:
        m = b.get("media") or {}
        for e in [m] + [g for g in (m.get("gallery") or []) if isinstance(g, dict)]:
            if e.get("asset") and isinstance(e.get("ledger"), dict) and (e["ledger"].get("title") or e["ledger"].get("entity")):
                entry[str(e["asset"])] = e

    def fits(i: int, asset: Any) -> bool:
        e = entry.get(str(asset))
        if e is None:
            return True
        sc = scenes[i]
        try:
            beat = beats.get(str(sc.get("id"))) or {}
            if spare_unfit(e, beat, sc.get("props") or {}, plan):
                return False
            from . import qa_defects_r512 as q512   # R512 (3): nor a picture of a later era than the ancient one the scene names (the Ming wall, blurred, under "114 BCE ... Han China")
            r = _record_of(e)
            return not q512.era_clash(scene_text(beat, sc.get("props") or {}), f"{r['title']}. {r['entity']}. {r['caption']}")
        except Exception:   # noqa: BLE001
            return True

    return fits


# ----------------------------------------------------------------------------- 2: one sharp use per thing
def _is_place(name: str) -> bool:
    """A country, a state, a city, a sea: many different pictures show it."""
    try:
        from .scenes.elements import _resolve as R
    except Exception:   # noqa: BLE001
        return False
    try:
        R.resolve_offline(name, "any")
        return True
    except R.Ambiguous:
        return True
    except R.ResolveError:
        pass
    except Exception:   # noqa: BLE001
        return False
    try:
        R.resolve_marine(name, "any")
        return True
    except Exception:   # noqa: BLE001
        return False


def _runs(title: str) -> Set[str]:
    """The proper names of two words or more a title carries ("Hagia Sophia"); none for an archive dateline in capitals."""
    t = qd.clean_text(title)
    letters = [c for c in t if c.isalpha()]
    if not letters or sum(1 for c in letters if c.isupper()) >= 0.6 * len(letters):
        return set()
    out: Set[str] = set()
    for m in _CAPRUN.finditer(t):
        toks = [w for w in qr.norm(m.group(0)).split() if w not in qr.STOP]
        if len(toks) >= 2 and not any(w.isdigit() for w in toks):
            out.add(" ".join(toks))
    return out


def _own_subject(plan: Optional[Dict[str, Any]]) -> Tuple[Set[str], Set[str], str]:
    """(the words of the video's title and description, the names of its title, the name of its mission or "")."""
    p = plan or {}
    topic = f"{p.get('title') or ''}. {p.get('description') or ''}"
    try:
        from . import qa_defects_r449 as q9
        anc = q9.anchor(topic[:400])
    except Exception:   # noqa: BLE001
        anc = {}
    return _words(topic), {w for w in q87.name_tokens(str(p.get("title") or "")) if len(w) >= 4}, qr.norm(str((anc or {}).get("name") or ""))


def same_thing(a: Dict[str, str], b: Dict[str, str], plan: Optional[Dict[str, Any]] = None) -> str:
    """The name of the ONE thing two picture records both show ("colosseum", "hagia sophia"), or "": the same record entity; the entity of one as words in the other's title; a proper name of two words or more
    in both titles. Not a thing: the video's own subject (every word of the name stands in its title or description, or it names its mission), a country, a city, a sea, a kind of landscape, a generic word."""
    ea, eb = qr.norm(a.get("entity") or ""), qr.norm(b.get("entity") or "")
    ta, tb = " " + qr.norm(a.get("title") or "") + " ", " " + qr.norm(b.get("title") or "") + " "
    keys: List[str] = []
    if ea and ea == eb:
        keys.append(ea)
    if ea and f" {ea} " in tb:
        keys.append(ea)
    if eb and f" {eb} " in ta:
        keys.append(eb)
    keys += sorted(_runs(a.get("title") or "") & _runs(b.get("title") or ""))
    words, title_names, mission = _own_subject(plan)
    for k in keys:
        toks = k.split()
        if len(k) < 4 or (len(toks) == 1 and (qr.is_generic(k) or k in qr.COMMON_INITIAL)):
            continue
        if toks[-1] in _BROAD or (mission and mission in k) or all(w in words for w in toks) or any(w in title_names for w in toks):   # (a name that carries a name of the video's title: "Saturn Apollo Program" in an Apollo 11 video is an archive's heading over many different photographs)
            continue
        if _is_place(k):
            continue
        return k
    return ""


def dedupe_things(plan: Dict[str, Any], infos: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """One sharp use per thing in the video (after engine/qa_defects_r451.dedupe_infos, which keeps one use per FILE): the first picture of a thing stays; a later image beat that shows it again has no picture
    (`no_repeat`, as in R451: a calm text scene, never a neighbour's picture), a later gallery shot goes. Never touched: the person's own photos, a picture chosen by hand in the editor, clips.
    -> (infos, {"dropped": n, "at": [{"id", "shot"?, "same"}]}); the infos are copies where something changed."""
    beats = list(plan.get("beats") or [])
    out = [dict(x) for x in infos]
    seen: List[Dict[str, str]] = []
    dropped: List[Dict[str, Any]] = []

    def rec_for(media: Dict[str, Any], asset: Any) -> Optional[Dict[str, str]]:
        for e in [media] + [g for g in (media.get("gallery") or []) if isinstance(g, dict)]:
            if e.get("asset") and e.get("asset") == asset:
                r = _record_of(e)
                return r if (r["title"] or r["entity"]) else None
        return None

    for i, (b, info) in enumerate(zip(beats, out)):
        sc = b.get("scene") or {}
        t, p = sc.get("type"), sc.get("props") or {}
        media = b.get("media") or {}
        by_hand = bool(b.get("pick") or info.get("pick") or media.get("pick"))
        if t == "image" and not p.get("photo") and info.get("asset"):
            r = rec_for(media, info["asset"])
            if r is None:
                continue
            same = "" if by_hand else next((k for k in (same_thing(r, o, plan) for o in seen) if k), "")
            if same:
                info["asset"] = None
                info["no_repeat"] = True
                for key in ("credit", "pic_kind", "pic_meta", "pic_caption"):
                    info.pop(key, None)
                dropped.append({"id": str(b.get("id") or "s%d" % (i + 1)), "same": same})
            else:
                seen.append(r)
        elif t == "gallery" and not p.get("photos") and isinstance(info.get("gallery"), list):
            keep = []
            for k, g in enumerate(info["gallery"]):
                r = _record_of(g) if isinstance(g, dict) and g.get("asset") and not g.get("photo") else None
                if r is None or not (r["title"] or r["entity"]):
                    keep.append(g)
                    continue
                same = next((x for x in (same_thing(r, o, plan) for o in seen) if x), "")
                if same:
                    dropped.append({"id": str(b.get("id") or "s%d" % (i + 1)), "shot": k, "same": same})
                    continue
                seen.append(r)
                keep.append(g)
            if len(keep) != len(info["gallery"]):
                info["gallery"] = keep
                if not any(isinstance(g, dict) and g.get("asset") for g in keep):
                    info["no_repeat"] = True
    if not dropped:
        return list(infos), {"dropped": 0}
    return out, {"dropped": len(dropped), "at": dropped[:12]}


def _shown_records(plan: Dict[str, Any], scenes: Sequence[Dict[str, Any]]) -> List[Dict[str, str]]:
    by_asset: Dict[str, Dict[str, str]] = {}
    for b in plan.get("beats") or []:
        m = b.get("media") or {}
        for e in [m] + [g for g in (m.get("gallery") or []) if isinstance(g, dict)] + ([m["spare"]] if isinstance(m.get("spare"), dict) else []):
            if e.get("asset"):
                by_asset[str(e["asset"])] = _record_of(e)
    out: List[Dict[str, str]] = []
    for sc in scenes:
        p = sc.get("props") or {}
        for a in [p.get("asset")] + list(p.get("assets") or []):
            r = by_asset.get(str(a)) if a else None
            if r and (r["title"] or r["entity"]):
                out.append(r)
    return out


def fresh_spares(spares: Sequence[Tuple[int, Dict[str, Any]]], plan: Dict[str, Any], scenes: Sequence[Dict[str, Any]]) -> Tuple[List[Tuple[int, Dict[str, Any]]], List[Dict[str, Any]]]:
    """The spares that would not be a second photograph of a thing the video shows (or of another spare before it): (spares, [{"spare_of", "why": "repeat", "same"}]). A genuine picture of the video's own
    subject is kept (R487: different photographs of one mission)."""
    shown = _shown_records(plan, scenes)
    beats = list(plan.get("beats") or [])
    keep: List[Tuple[int, Dict[str, Any]]] = []
    refused: List[Dict[str, Any]] = []
    for i, sp in spares:
        r = _record_of(sp)
        same = "" if sp.get("genuine") else next((k for k in (same_thing(r, o, plan) for o in shown + [_record_of(s) for _, s in keep]) if k), "")
        if same:
            refused.append({"spare_of": str((beats[i] if i < len(beats) else {}).get("id") or ""), "why": "repeat", "same": same})
        else:
            keep.append((i, sp))
    return keep, refused


def spare_repeats(spare: Dict[str, Any], shots: Sequence[Dict[str, Any]], plan: Optional[Dict[str, Any]] = None) -> str:
    """At the beat step: the thing a gallery's spare shares with a shot of that gallery ("" when none): such a spare can never be shown beside it."""
    if spare.get("genuine"):
        return ""
    r = _record_of(spare)
    return next((k for k in (same_thing(r, _record_of(g), plan) for g in shots) if k), "")


# ----------------------------------------------------------------------------- 3: a gallery that lost shots; a search that is off the subject
def names_nothing(label: Any) -> bool:
    """The label only describes what is seen ("camels walking across sand dunes"): it names no person, thing or place."""
    return not q87.name_tokens(str(label or ""))


def _spell(w: str) -> str:
    """One spelling for a name written the German or the English way ("Kolosseum", "Colosseum")."""
    return re.sub(r"(.)\1", r"\1", w.replace("k", "c").replace("ph", "f").replace("z", "s"))


def unsupported(label: str, record: Any) -> List[str]:
    """engine/qa_defects_r487.unsupported, with a name's other spelling counted ("Colosseum" over a file titled "Rom (IT), Kolosseum")."""
    bad = q87.unsupported(label, record)
    if not bad:
        return bad
    have = {_spell(w) for w in _words(record)}
    return [w for w in bad if len(w) < 6 or _spell(w) not in have]


def shot_label(query: Any, entry: Dict[str, Any], max_words: int = 5) -> str:
    """The label of one gallery shot, or "": what its search asked for when the shot's own title supports every name of it ("Hagia Sophia Istanbul"); else the names of it the title supports ("Roman
    Colosseum" over a file titled "Rom (IT), Kolosseum": "Colosseum"); else the title itself when it is a caption (engine/qa_defects_r487.record_label); never a description in small letters, never a
    name the record does not carry. The record's `entity` is not read here: it is the question the file was found for, not something the file says."""
    rec = _record_of(entry)
    q = " ".join(str(query or "").split())
    if not rec["title"]:
        return ""
    if q and not names_nothing(q):
        bad = set(unsupported(q, rec["title"]))
        toks = q.split()
        if not bad:
            return " ".join(toks[:max_words])
        keep = [t for t in toks if qr.norm(t) not in bad]
        while keep and (not keep[0][:1].isupper() or qr.norm(keep[0]) in qr.STOP):   # a label starts with a name ("launch Kennedy Space Center" is "Kennedy Space Center")
            keep.pop(0)
        while keep and qr.norm(keep[-1]) in qr.STOP:
            keep.pop()
        out = " ".join(keep[:max_words])
        if out and not names_nothing(out) and not unsupported(out, rec["title"]):
            return out
    return q87.record_label(rec["title"], max_words)


def short_galleries(plan: Dict[str, Any], infos: Sequence[Dict[str, Any]], notice: str = "") -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """A gallery that shows fewer pictures than its narration names (the voice says four empires, two pictures were found) is never an unlabelled pair. Every shot that is left gets the label its own record
    supports (`shot_label`, with `notice` under a shot that only illustrates); a shot without one goes; the beat then is a labelled gallery, one labelled picture, or (nothing left) a beat without a picture,
    which the timeline makes a text scene with the narration's own words. A gallery that lost nothing, or lost only shots the narration does not name, is what it was.
    -> (infos, {"galleries": [{"id", "planned", "found", "kept", "labels"}]}); the infos are copies where something changed. The kept shots carry `label` (and `note`), the info `short` = {"planned", "kept"}."""
    beats = list(plan.get("beats") or [])
    out = [dict(x) for x in infos]
    recs: List[Dict[str, Any]] = []
    for i, (b, info) in enumerate(zip(beats, out)):
        sc = b.get("scene") or {}
        p = sc.get("props") or {}
        if sc.get("type") != "gallery" or p.get("photos") or not isinstance(info.get("gallery"), list):
            continue
        planned = [str(q) for q in (p.get("image_queries") or [])]
        shots = [g for g in info["gallery"] if isinstance(g, dict) and g.get("asset")]
        if (len(shots) < 2 and not info.get("cut")) or len(shots) >= len(planned) or any(g.get("photo") for g in shots):   # (one picture left is the single picture scene the timeline always made of it; R512: unless the meaning check cut the gallery to it, then it is labelled too)
            continue
        heard = {_stem(w) for w in qr.content_words(str(b.get("narration") or "")) if len(w) >= 3}
        said = sum(1 for q in planned if any(_stem(w) in heard for w in qr.content_words(q) if len(w) >= 3))   # how many of the planned shots the narration names ("Han", "Parthian", "Roman")
        if said <= len(shots):
            continue
        free = list(range(len(planned)))
        kept: List[Dict[str, Any]] = []
        kept_idx: List[int] = []
        for g in shots:
            k = next((j for j in free if planned[j] == g.get("query")), None)
            lab = shot_label(g.get("query") or (planned[k] if k is not None else ""), g)
            if not lab:
                continue
            if k is not None:
                free.remove(k)
            kept.append({**g, "label": lab, **({"note": notice} if notice and g.get("pic_kind") == "illustrative" else {})})
            kept_idx.append(k if k is not None else -1)
        info["gallery"] = kept
        info["short"] = {"planned": planned, "kept": kept_idx}
        recs.append({"id": str(b.get("id") or "s%d" % (i + 1)), "planned": len(planned), "found": len(shots), "kept": len(kept), "labels": [g["label"] for g in kept]})
    if not recs:
        return list(infos), {}
    return out, {"galleries": recs}


NAMES_WORDS, NAMES_CHARS = 16, 110


def names_line(narration: Any) -> str:
    """The words of the text scene that stands for a gallery which lost its pictures: the first sentence whole, with the names it lists ("The road crossed the Han, Parthian, Roman and later Byzantine
    empires"), when it has at most NAMES_WORDS words and NAMES_CHARS characters; "" otherwise (the caller keeps its own line)."""
    text = " ".join(str(narration or "").split())
    first = re.split(r"(?<=[.!?…。！？])\s+", text, 1)[0].strip().rstrip(".。")
    return first if first and 3 <= len(first.split()) <= NAMES_WORDS and len(first) <= NAMES_CHARS and '"' not in first and "“" not in first else ""


def recut(props: Dict[str, Any], short: Dict[str, Any], words: Sequence[Sequence[Any]], dur: float) -> None:
    """The cuts of a gallery that lost shots: each shot that is left starts where the narration reaches ITS place in the planned list (the Colosseum stays through "Han, Parthian, Roman", Hagia Sophia comes
    for "Byzantine"), not where the first words are. Written to props["cuts"] in place; nothing when the times cannot be told."""
    from . import sync as sync_mod

    planned, kept = list(short.get("planned") or []), list(short.get("kept") or [])
    n = len(props.get("assets") or [])
    if n < 2 or len(kept) != n or not words or any(k < 0 for k in kept):
        return
    times, _idx = sync_mod.anchor_times(planned, [tuple(w) for w in words], dur, after=sync_mod.GALLERY_AFTER_S, min_share=0.0)
    cuts = [0.0]
    for k in kept[1:]:
        cuts.append(round(max(float(times[k]), cuts[-1] + sync_mod.MIN_SHOT_S), 3))
    for k in range(n - 1, 0, -1):
        cuts[k] = round(min(cuts[k], dur - 0.6 - (n - 1 - k) * 1.0), 3)
    if any(b - a < 0.8 for a, b in zip(cuts, cuts[1:])):
        return
    props["cuts"] = cuts


_STAT = re.compile(r"\b(percentage|percent|proportion|number of|census|population|by region|by province|by district|by country|per capita|density|distribution|statistics?|locator|location map)\b", re.I)


def off_topic(query: Any, cand: Dict[str, Any], alt: Any = "") -> str:
    """Why a search result is obviously not a picture of what was asked ("" when it may be shown to the reviewer), from its own record:
      "kind"     its title says it is a statistic or a locator map ("Percentage Uzbek in Turkmenistan by region") and the beat asked for none;
      "country"  it was found for a country the question only mentions (its entity), and its title carries no other name of the question ("Nisa Parthian ruins Turkmenistan": Nisa and Parthian are what was asked)."""
    title = qd.clean_text(f"{cand.get('alt') or ''} {cand.get('id') or ''}")
    asked = f"{query or ''} {alt or ''}"
    if _STAT.search(title) and not _STAT.search(asked):
        return "kind"
    ent = qr.norm(str(cand.get("entity") or ""))
    if ent:
        names = [w for w in q87.name_tokens(str(query or "")) if len(w) >= 3]
        other = [w for w in names if w not in ent.split()]
        if other and len(other) < len(names) and _region(str(cand.get("entity"))) and _is_country(str(cand.get("entity"))):
            have = {_stem(w) for w in _words(title)}
            if not any(_stem(w) in have for w in other):
                return "country"
    return ""


@lru_cache(maxsize=256)
def _is_country(name: str) -> bool:
    try:
        from .scenes.elements import _resolve as R
        return R.resolve_offline(name, "shape").get("t") == "country"
    except Exception:   # noqa: BLE001
        return False


# ----------------------------------------------------------------------------- 4: the route map of a sea route
_SEA = re.compile(r"\b(sea|seas|seaborne|maritime|ocean|oceans|voyage|voyages|sail|sails|sailed|sailing|ship|ships|shipping|strait|straits|naval|mar|mares|mar[ií]tim[ao]s?|oc[eé]ano|naveg\w+|barcos?|"
                  r"navios?|mer|mers|oc[eé]an|navires?|seeweg|seeroute|schiffe?|ozean|mare|marittim[ao])\b", re.I)
_OLD = re.compile(r"\b(?:bce|bc|medieval|ancient|antiquity|dynasty|caravans?|galleons?|caravels?|dhows?|junks?)\b|\b(?:1[0-8]|[1-9])(?:st|nd|rd|th)[\s-]century\b", re.I)
LAND_MIN = 0.05   # a straight leg with more than this share over land is not a ship's way


def before_canals(text: Any) -> bool:
    """The words place the map before the Suez Canal (1869): a year before it, a century up to the 18th, BCE, caravans and caravels. A map of such a time never routes a ship through Egypt or Panama."""
    t = qd.clean_text(text)
    if _OLD.search(t):
        return True
    return any(y < 1869 for y in qd.years_of(t))


def sea_route(props: Dict[str, Any], narration: Any = "") -> bool:
    """The map's own words (title, caption, the narration of its beat) say it is a way by sea, or one of its stops is a strait or a sea of the offline gazetteer."""
    if _SEA.search(qd.clean_text(f"{props.get('title') or ''}. {props.get('caption') or ''}. {narration or ''}")):
        return True
    try:
        from .scenes.elements import _resolve as R
        return any(R.fold(str(s).split(",")[0]) in R.MARINE for s in props.get("stops") or [])
    except Exception:   # noqa: BLE001
        return False


def _inside(box: Sequence[float], pts: Sequence[Sequence[float]]) -> bool:
    return any(box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3] for p in pts)


def map_fix(props: Dict[str, Any], beat: Dict[str, Any], plan: Optional[Dict[str, Any]] = None) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """A v2 route map as the timeline shows it -> (props, trace note or None); `props` is a copy when something changed.
      * a stop the planner wrote and the beat step left out (the R490 map lost "Red Sea": the offline resolver calls the name ambiguous, a region of two countries) comes back at its place when the gazetteer of
        seas, straits and places of history knows it; one that cannot is named in the note (`dropped`);
      * a map that is a sea route (`sea_route`): every leg whose straight line runs over land is drawn by sea (`props["sea"]`: per leg a list of [lon, lat], "arc" where no way by sea is found between two
        ports: a bowed line that reads as a link, or None: the great circle as always);
      * the caption never promises what is not drawn: when it names a stop that was dropped, or a sea or strait of the gazetteer the drawn way does not reach, it becomes "<first stop> – <last stop>"."""
    if props.get("v2") is not True or props.get("mode") != "route" or not isinstance(props.get("stops"), list):
        return props, None
    try:
        from .scenes.elements import _mapdraw as MD, _resolve as R, _searoute as SR
    except Exception:   # noqa: BLE001 - no map data: the map is what it was
        return props, None
    rec: Dict[str, Any] = {}
    out = dict(props)
    resolved = dict(props.get("resolved") or {})
    drawn = [str(s) for s in props["stops"]]
    planned = [" ".join(str(s).split())[:60] for s in ((((beat.get("scene") or {}).get("props")) or {}).get("stops") or []) if isinstance(s, str)]
    lost = [s for s in planned if s not in drawn]
    if lost:
        back: List[str] = []
        for name in lost:
            try:
                e = R.resolve_marine(name, "point")
            except Exception:   # noqa: BLE001
                continue
            resolved[MD.entity_key("point", name)] = e
            back.append(name)
        if back:
            drawn = [s for s in planned if s in drawn or s in back][:8]
            out["stops"], out["resolved"] = drawn, resolved
            rec["restored"] = back
        if [s for s in lost if s not in back]:
            rec["dropped"] = [s for s in lost if s not in back]
    pts: List[Optional[Tuple[float, float]]] = []
    for s in drawn:
        e = resolved.get(MD.entity_key("point", s))
        pts.append((float(e["lon"]), float(e["lat"])) if isinstance(e, dict) and e.get("t") == "point" else None)
    way: List[Sequence[float]] = [p for p in pts if p is not None]
    narration = str(beat.get("narration") or "")
    if len(drawn) >= 2 and all(p is not None for p in pts) and sea_route(out, narration):
        topic = f"{(plan or {}).get('title') or ''}. {(plan or {}).get('description') or ''}. {out.get('title') or ''}. {out.get('caption') or ''}. {narration}"
        canals = not before_canals(topic)
        legs: List[Any] = []
        for a, b in zip(pts, pts[1:]):
            leg: Any = None
            try:
                if SR.crosses_land(a, b) > LAND_MIN:   # type: ignore[arg-type]
                    leg = SR.sea_path(a, b, canals)   # type: ignore[arg-type]
                    if leg is None and SR._snap(a, canals) is not None and SR._snap(b, canals) is not None:   # noqa: SLF001 - two ports with no way between them on this grid
                        leg = "arc"
            except Exception:   # noqa: BLE001 - a path never loses the map
                leg = None
            legs.append(leg)
        if any(legs):
            out["sea"] = legs
            rec["sea"] = {"legs": len(legs), "by_sea": sum(1 for x in legs if isinstance(x, list)), "arcs": sum(1 for x in legs if x == "arc"), **({"canals": True} if canals else {})}
            way = []
            for k, leg in enumerate(legs):
                way += list(leg) if isinstance(leg, list) else [pts[k], pts[k + 1]]   # type: ignore[list-item]
    cap = str(out.get("caption") or "")
    if cap:
        folded = " " + R.fold(cap) + " "
        missing = [s for s in rec.get("dropped") or [] if f" {R.fold(s)} " in folded]
        for key, row in R.MARINE.items():
            if f" {key} " in folded and not any(R.fold(s) == key for s in drawn) and not _inside(row[:4], SR.densify(way, 0.5) if len(way) >= 2 else way):
                missing.append(key)
        if missing and len(drawn) >= 2:
            new = f"{drawn[0]} – {drawn[-1]}"[:60]
            rec["caption"] = {"was": cap, "now": new, "not_drawn": sorted(set(missing))[:4]}
            out["caption"] = new
    if not rec:
        return props, None
    return out, rec
