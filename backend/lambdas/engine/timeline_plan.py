"""R296 (docs/TIMELINE_AND_REPEATS_2026-11-30.md): the plan made to keep the person's own photos and videos true to time, in CODE after the planner has written it. No prompt rule, no model call.

  1. A picture is shown ONCE per video (one picture per MOMENT: the shots of one cluster count as one). A repeat is repaired by swapping in an alternate of the same moment, else an unused photo of the
     same moment (the closest in time); else the repeated photo is taken out of a gallery that has others; else it stays (`repeat_kept`): a scene whose narration needs its picture is never emptied.
     Not a repeat: the same clip in two beats in a row (a lead-in narrated over the first seconds, then the clip with its own sound), or a beat the plan marks `callback`.
  2. A scene's pictures come from ONE moment or from neighbouring moments (groups). A picture two or more moments away from the scene's own moment is swapped for an unused one of the scene's moment, else
     taken out when the scene has others, else kept (`span_kept`).
  3. The scenes follow the moments in time order when the pictures are a story of an event or a trip (most items have a capture time). Only the scenes that break the order are moved (the ones outside the
     longest run already in order), and only when their narration does not lean on its place (no 'then', 'later', 'the next day', 'luego', 'al día siguiente'...) and they are not the first or the last
     scene; a scene that cannot move stays (`reorder_kept_*`). The scenes without pictures keep their places.
`apply` edits the plan in place and returns the counts of what it did.
"""
import bisect
import re
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from common import timeline as TL

PHOTO_KEYS = ("photo", "photos")
SIBLINGS = ("captions", "image_queries", "orientations", "ratios", "alts")   # per-photo lists that follow `photos` index for index

_MARKERS = re.compile(
    r"\b(then|after that|afterwards|next|later|finally|meanwhile|earlier|before that|the following|that (?:morning|afternoon|evening|night)|again|once more|back (?:at|to|in)|as before|as we saw|"
    r"the day before|soon after|at last|first|second|third|last|"
    r"luego|despu[eé]s|m[aá]s tarde|al d[ií]a siguiente|a continuaci[oó]n|finalmente|por fin|de nuevo|otra vez|volvemos|volvimos|antes|al final|entonces|esa (?:ma[nñ]ana|tarde|noche)|primero|segundo|tercero|[uú]ltimo|m[aá]s adelante|"
    r"puis|ensuite|apr[eè]s|plus tard|enfin|de nouveau|encore|le lendemain|d'abord|avant|"
    r"dann|danach|sp[aä]ter|schlie[sß]lich|endlich|wieder|zuerst|davor|"
    r"poi|dopo|pi[uù] tardi|infine|di nuovo|il giorno dopo|prima|"
    r"depois|mais tarde|de novo|no dia seguinte)\b", re.I)


def item_ids(beat: Dict[str, Any]) -> List[str]:
    """The ids of the photos and the clip a scene shows, in the order its props list them."""
    pr = ((beat.get("scene") or {}).get("props")) or {}
    out: List[str] = []
    if isinstance(pr.get("photo"), str):
        out.append(pr["photo"])
    out += [x for x in (pr.get("photos") or []) if isinstance(x, str)]
    if isinstance(pr.get("user_clip"), str):
        out.append(pr["user_clip"])
    return out


def _props(beat: Dict[str, Any]) -> Dict[str, Any]:
    return ((beat.get("scene") or {}).get("props")) or {}


def _replace(beat: Dict[str, Any], old: str, new: Optional[str]) -> bool:
    """Swap `old` for `new` in the scene's photo props, or take it out when `new` is None (keeping the per-photo lists in step). False when nothing was changed (not a photo of this scene, or the last one)."""
    pr = _props(beat)
    if pr.get("photo") == old and new:
        pr["photo"] = new
        return True
    ph = pr.get("photos")
    if isinstance(ph, list) and old in ph:
        k = ph.index(old)
        if new:
            ph[k] = new
            return True
        if len(ph) <= 1:
            return False
        del ph[k]
        for key in SIBLINGS:
            if isinstance(pr.get(key), list) and len(pr[key]) == len(ph) + 1:
                del pr[key][k]
        return True
    return False


def not_lost_by_twin(lost: List[str], plan: Dict[str, Any], clips: Optional[List[Dict[str, Any]]]) -> List[str]:
    """R404: the clips `plan.clips_missing` reports that are NOT really lost: a clip whose other file of the same moment (`common/timeline.video_clusters`: two takes seconds apart that describe the same thing)
    is shown. The timeline pass shows one moment once, so the second take may leave the plan on purpose; every other missing clip stays reported."""
    if not lost:
        return lost
    try:
        twins = TL.build([], clips or []).get("video_clusters") or []
    except Exception:   # noqa: BLE001 - never a reason to fail a video: the plain list stays
        return lost
    shown = {i for b in plan.get("beats") or [] for i in item_ids(b)}
    ok = {i for ids in twins for i in ids if any(o != i and o in shown for o in ids)}
    return [i for i in lost if i not in ok]


def _swap_clip(beat: Dict[str, Any], new: str, asset: Optional[Dict[str, Any]], fit_for: Optional[Callable[[Dict[str, Any]], Optional[str]]]) -> bool:
    """The scene shows clip `new` instead of the clip it showed again (same scene type, its own fit and alt). Only a plain clip scene is changed."""
    pr = _props(beat)
    sc = beat.get("scene") or {}
    if sc.get("type") != "clip" or not isinstance(pr.get("user_clip"), str) or asset is None:
        return False
    pr["user_clip"] = new
    if fit_for:
        f = fit_for(asset)
        if f:
            pr["fit"] = f
    said = str(asset.get("summary") or "").strip().rstrip(".")
    if said:
        pr["alt"] = said[:70]
    beat.pop("media", None)   # whatever was resolved for the old clip (the plan step resolves it again)
    return True


def _lis(ranks: List[int]) -> Set[int]:
    """The positions of a longest non-decreasing run of `ranks` (patience sorting with the predecessors kept), the earliest such run: deterministic."""
    tails: List[int] = []     # tails[k] = index of the last element of the best run of length k+1
    prev: List[Optional[int]] = [None] * len(ranks)
    for i, r in enumerate(ranks):
        k = bisect.bisect_right([ranks[t] for t in tails], r)
        prev[i] = tails[k - 1] if k else None
        if k == len(tails):
            tails.append(i)
        else:
            tails[k] = i
    out: Set[int] = set()
    cur: Optional[int] = tails[-1] if tails else None
    while cur is not None:
        out.add(cur)
        cur = prev[cur]
    return out


# the person asked for another order than the clock's: the scenes are then never moved (a picture is still shown once)
_OWN_ORDER = re.compile(r"(not\s+(?:in\s+)?chronolog|non[- ]?chronolog|out of order|random order|reverse order|backwards|flashback|start(?:ing)? with the (?:best|latest|newest|end)|newest first|latest first|"
                        r"no cronol[oó]gic|sin orden cronol|orden inverso|al rev[eé]s|al azar|empieza(?:s)? por el final|desde el final|m[aá]s reciente primero|"
                        r"pas chronolog|ordre inverse|dans le d[eé]sordre|nicht chronolog|umgekehrte reihenfolge|non cronolog|ordine inverso|n[aã]o cronol|ordem inversa)", re.I)


def asked_other_order(user_text: Any) -> bool:
    return bool(_OWN_ORDER.search(str(user_text or "")))


def apply(plan: Dict[str, Any], photos: List[Dict[str, Any]], clips: Optional[List[Dict[str, Any]]] = None, story: Optional[Dict[str, Any]] = None, *, user_text: str = "",
          fit_for: Optional[Callable[[Dict[str, Any]], Optional[str]]] = None) -> Dict[str, Any]:
    """Repairs `plan["beats"]` in place. -> {"groups", "clusters", "scenes", "repeat_swapped", "repeat_dropped", "repeat_kept", "span_swapped", "span_dropped", "span_kept", "reordered", "reorder_kept_narration", "chronological"}. Nothing is changed (all counts 0) when the plan has no pictures of the person's."""
    beats: List[Dict[str, Any]] = plan.get("beats") or []
    tl = TL.build(photos or [], clips or [])
    rep = {"groups": len(tl["groups"]), "clusters": len(tl["clusters"]), "scenes": sum(1 for b in beats if item_ids(b)), "repeat_swapped": 0, "repeat_dropped": 0, "repeat_kept": 0, "span_swapped": 0, "span_dropped": 0,
           "span_kept": 0, "reordered": 0, "reorder_kept_narration": 0, "chronological": tl["dated_share"] >= TL.DATED_SHARE, "clip_swapped": 0, "clip_dropped": 0,
           "video_clusters": len(tl.get("video_clusters") or [])}
    own_order = asked_other_order(user_text)
    if own_order:
        rep["own_order"] = True
    if not rep["scenes"]:
        return rep
    by_id = {p["id"]: p for p in photos or []}
    order_ix = {i: n for n, i in enumerate(tl["order"])}
    cluster_of: Dict[str, int] = {i: n for n, ids in enumerate(tl["clusters"]) for i in ids}
    vbase = len(tl["clusters"])
    for n, ids in enumerate(tl.get("video_clusters") or []):   # two files of one moment (R404): shown once, like the shots of a burst; no alternates
        for i in ids:
            cluster_of.setdefault(i, vbase + n)
    alts_story = (story or {}).get("alternates") or {}
    alt_of: Dict[str, List[str]] = {}   # an item -> the other shots of its moment, the representative first
    rep_of: Dict[str, str] = {}         # an item of a moment with several shots -> the shot shown for it
    for n, ids in enumerate(tl["clusters"]):
        rep_id = next((r for r in alts_story if r in ids), None) or TL.representative([{**tl["by_id"][i], "quality": (by_id.get(i) or {}).get("quality"), "reviewed": (by_id.get(i) or {}).get("reviewed")} for i in ids])
        ordered = [rep_id] + [i for i in ids if i != rep_id]
        for i in ids:
            alt_of[i] = [x for x in ordered if x != i]
            rep_of[i] = rep_id

    def key(i: str) -> str:
        return f"c{cluster_of[i]}" if i in cluster_of else i

    def used_keys() -> Set[str]:
        return {key(i) for b in beats for i in item_ids(b)}

    def group_of(i: str) -> Optional[int]:
        return tl["group_of"].get(i)

    by_kind: Dict[str, List[Dict[str, Any]]] = {}
    for it in tl["by_id"].values():
        by_kind.setdefault(it.get("kind") or "", []).append(it)
    for lst in by_kind.values():
        lst.sort(key=lambda x: (int(x.get("idx") or 0), str(x["id"])))

    def time_group(i: str) -> Optional[int]:
        """The moment a picture is TIME-placed in: its own when it has a capture time; when it has none, the moment of its neighbours in the order attached if the dated one before it and the dated one after it
        (of its own kind) agree; otherwise None (no evidence: the scene it is in stays where the writer put it)."""
        it = tl["by_id"].get(i) or {}
        if it.get("at"):
            return group_of(i)
        lst = by_kind.get(it.get("kind") or "", [])
        k = next((n for n, x in enumerate(lst) if x["id"] == i), None)
        if k is None:
            return None
        prev = next((x for x in reversed(lst[:k]) if x.get("at")), None)
        nxt = next((x for x in lst[k + 1:] if x.get("at")), None)
        if prev and nxt and group_of(prev["id"]) == group_of(nxt["id"]):
            return group_of(prev["id"])
        return None

    def ok_candidate(i: str, taken: Set[str]) -> bool:
        p = by_id.get(i) or {}
        return i in by_id and key(i) not in taken and p.get("quality") != "poor" and p.get("reviewed") is not False


    def pick(old: str, group: Optional[int], taken: Set[str]) -> Optional[str]:
        """A photo to show instead of `old`: the unused photo of the group closest in time to it (in the order when a time is missing). Shots of a moment that is already shown are never offered (that would be
        the same moment twice); of a moment not shown yet, the representative is offered, an alternate only when the representative cannot be (poor quality, never read). None when there is none."""
        if group is None:
            return None
        here = tl["by_id"].get(old) or {}
        pool = [i for i in tl["order"] if i in by_id and group_of(i) == group and ok_candidate(i, taken) and (rep_of.get(i, i) == i or not ok_candidate(rep_of[i], taken))]

        def dist(i: str) -> Tuple[int, float, int]:   # closest in time when both have a time, else closest in the order
            there = tl["by_id"].get(i) or {}
            if here.get("at") and there.get("at"):
                return (0, abs((TL._dt(here["at"]) - TL._dt(there["at"])).total_seconds()), order_ix[i])
            return (1, abs(order_ix[i] - order_ix.get(old, 0)), order_ix[i])
        pool.sort(key=dist)
        return pool[0] if pool else None

    # ------------------------------------------------------------------------------------------ 1. a picture once
    seen: Set[str] = set()
    drop_beats: List[int] = []
    remap: Dict[str, str] = {}
    clip_asset = {a["id"]: a for a in clips or []}

    def pick_clip(old: str, taken: Set[str]) -> Optional[str]:
        """An unused clip (or moment of a long video) to show instead of a clip shown again: the one closest in time to it; None when every clip is shown or the clip has no time."""
        here = tl["by_id"].get(old) or {}
        if not here.get("at"):
            return None
        pool = [i for i in tl["order"] if i[:1] == "V" and i in clip_asset and key(i) not in taken and (tl["by_id"].get(i) or {}).get("at")]
        pool.sort(key=lambda i: (abs((TL._dt(here["at"]) - TL._dt(tl["by_id"][i]["at"])).total_seconds()), order_ix[i]))
        return pool[0] if pool else None
    for n, b in enumerate(beats):
        exempt = bool(b.get("callback") or _props(b).get("callback"))
        before = next((x for x in reversed(beats[:n]) if item_ids(x)), None)   # the scene before that shows something (a text scene between a lead-in and its clip does not make the clip a repeat)
        prev_clips = set(i for i in item_ids(before) if i[:1] == "V") if before else set()
        for i in list(item_ids(b)):
            k = key(i)
            if k in seen and not exempt and not (i[:1] == "V" and i in prev_clips):
                if i[:1] == "V":   # a clip is not swapped for a photo (its beat, its sound and its look are made for the clip)
                    if remap.get(i) in prev_clips:   # the second beat of a lead-in pair whose first beat was swapped: it follows the same clip
                        _swap_clip(b, remap[i], clip_asset.get(remap[i]), fit_for)
                        continue
                    new_clip = pick_clip(i, used_keys() | seen)
                    if new_clip and _swap_clip(b, new_clip, clip_asset.get(new_clip), fit_for):
                        remap[i] = new_clip
                        rep["clip_swapped"] += 1
                        seen.add(key(new_clip))
                        continue
                    if b.get("silent") and not str(b.get("narration") or "").strip() and len(item_ids(b)) == 1:   # a silent beat that only shows the clip again: gone (never a narrated one)
                        drop_beats.append(id(b))
                        rep["clip_dropped"] += 1
                        continue
                    rep["repeat_kept"] += 1
                    continue
                taken = used_keys() | seen
                new = pick(i, group_of(i), taken)
                if new and _replace(b, i, new):
                    rep["repeat_swapped"] += 1
                    seen.add(key(new))
                    continue
                if _replace(b, i, None):
                    rep["repeat_dropped"] += 1
                    continue
                rep["repeat_kept"] += 1
            seen.add(k)

    if drop_beats:
        gone = set(drop_beats)
        beats[:] = [b for b in beats if id(b) not in gone]

    # ------------------------------------------------------------------------------------------ 2. a scene from one moment, or neighbouring ones
    for b in beats:
        ids = [i for i in item_ids(b) if i[:1] == "P" and time_group(i) is not None]
        gs = [time_group(i) for i in ids]
        if len(gs) < 2 or max(gs) - min(gs) <= 1:
            continue
        counts = {g: gs.count(g) for g in set(gs)}
        anchor = sorted(counts, key=lambda g: (-counts[g], g))[0]
        for i in ids:
            if abs(time_group(i) - anchor) > 1:
                taken = used_keys()
                new = pick(i, anchor, taken)
                if new and abs((group_of(new) if group_of(new) is not None else anchor) - anchor) <= 1 and _replace(b, i, new):
                    rep["span_swapped"] += 1
                elif _replace(b, i, None):
                    rep["span_dropped"] += 1
                else:
                    rep["span_kept"] += 1

    # ------------------------------------------------------------------------------------------ 3. the scenes in time order
    if rep["chronological"] and not own_order:
        last = len(beats) - 1
        media = [n for n, b in enumerate(beats) if item_ids(b) and n not in (0, last) and not (b.get("callback") or _props(b).get("callback"))]   # the opening and the closing scene and a deliberate callback stay where they are
        rank = {}
        for n in media:
            rs = [g for g in (time_group(i) for i in item_ids(beats[n])) if g is not None]   # by MOMENT (scenes of one moment are in order enough); a picture with no time counts only when the dated ones on both sides of it agree: else its scene stays where the writer put it
            rank[n] = min(rs) if rs else None
        media = [n for n in media if rank[n] is not None]
        while len(media) >= 2:   # the scenes whose narration leans on its place stay where they are, and the others are put in order AROUND them (found again until nothing more is pinned)
            keep = {media[k] for k in _lis([rank[n] for n in media])}
            pinned = [n for n in media if n not in keep and _MARKERS.search(str(beats[n].get("narration") or ""))]
            if not pinned:
                break
            rep["reorder_kept_narration"] += len(pinned)
            media = [n for n in media if n not in pinned]
        if len(media) >= 2:
            keep = {media[k] for k in _lis([rank[n] for n in media])}
            movers = [n for n in media if n not in keep]
            if movers:
                chapters = {n: beats[n].get("chapter") for n in range(len(beats))}
                seq = [n for n in media if n not in movers]
                for m in sorted(movers, key=lambda n: (rank[n], n)):
                    at = next((k for k, o in enumerate(seq) if (rank[o], o) > (rank[m], m)), len(seq))   # among scenes of one moment the order the writer gave stays
                    seq.insert(at, m)
                if seq != media:
                    new_beats = list(beats)
                    for slot, src in zip(media, seq):
                        new_beats[slot] = beats[src]
                    rep["reordered"] = sum(1 for slot, src in zip(media, seq) if slot != src and src in movers)
                    for n, b in enumerate(new_beats):   # a chapter title belongs to its place in the video, not to the scene that was there
                        if b.get("chapter") is not None or chapters.get(n) is not None:
                            if chapters.get(n) is not None:
                                b["chapter"] = chapters[n]
                            else:
                                b.pop("chapter", None)
                    beats[:] = new_beats
    # ------------------------------------------------------------------------------------------ 4. a lead-in and its clip stay together
    chapters = {n: b.get("chapter") for n, b in enumerate(beats)}
    moved = False
    for j in range(len(beats)):
        c = next((i for i in item_ids(beats[j]) if i[:1] == "V"), None)
        if c is None or j < 2 or len(item_ids(beats[j])) != 1:
            continue
        k = j - 1
        while k >= 0 and not item_ids(beats[k]):
            k -= 1
        if k >= 0 and k < j - 1 and item_ids(beats[k]) == [c]:   # the same clip, with only scenes without pictures between: the second scene goes right after the first
            beats.insert(k + 1, beats.pop(j))
            moved = True
    if moved:
        for n, b in enumerate(beats):
            if chapters.get(n) is not None:
                b["chapter"] = chapters[n]
            else:
                b.pop("chapter", None)
    return rep
