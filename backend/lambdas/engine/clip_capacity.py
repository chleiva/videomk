"""Capacity of a video for the person's own clips AND photos together (R243, slice S0 of docs/ONE_FLOW_PHOTOS_VIDEOS_DESIGN_2026-11-30.md). Model-free: nothing here costs anything.

Rule (the same share as the photos' rule in engine/curate.py: `max_used(minutes)` = 85 % of the seconds, 1.0 s a photo):

* `total` = SHARE x the video's seconds. A photo needs SECONDS_PER_PHOTO of it, a clip `vidup.clip_screen_seconds` (its own length up to 6 s, the whole clip when people speak in it).
* Everything fits (photos + clips <= total): EVERY clip is used, exactly as before ("the clip-not-used fix": plan.clips_missing and ensure_video_clips).
* It does not fit: nobody is refused and nothing fails. Clips only: they may take all of `total`. Clips and photos: the clips may take up to half of the video's seconds (MIXED_CLIP_SHARE,
  the design's f = 0.5) and more when the photos need less; the photos keep the rest (`photo_cap`, at least MIN_PHOTOS). Which clips: the first and the last always, near-duplicates (almost the same
  description) go first, then the middle thins out evenly in the order the person attached them. No model decides this. The ones not chosen are LEFT OUT: they are never given to the planner,
  so `ensure_video_clips` / `clips_missing` apply to the set that fits, not to everything attached.

R251 (docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md): the attached videos may also be understood LONG videos, given to the planner as candidate MOMENTS (`common/understand.py`: clip ids `V<n>` whose asset has a `moment`).
Then the same arithmetic works on seconds, per SOURCE:
* a moment counts at `clip_screen_seconds` like a clip (its own length up to 6 s, the whole moment when people speak in it);
* the own-footage budget is the same one (`total`, or the mixed share when there are photos), shared by the sources (a short clip is a source too) by sqrt(its length, at most an hour): a 2-hour video cannot starve forty clips;
* a source is OFFERED up to OVERSAMPLE x its share of seconds, as its best-scored moments in time order, so the producer has room to choose; the engine never forces them all in (see `plan.ensure_video_clips(required=)`);
* a source is REPRESENTED when at least one of its moments is shown (the rule behind `accounting` and the one-per-source insertion), and when even one moment per source does not fit, whole sources are left out by the
  clips' own rule (near-duplicate gists first, then evenly in the order attached; the first and the last always stay);
* the photos keep what the footage leaves (`photo_cap`).
"""
import re
from typing import Any, Dict, List, Optional, Sequence, Set

from common import understand as U, vidup

SHARE = 0.85               # of the video's seconds that pictures may fill (curate.SHARE_FOR_PHOTOS: the rest is titles and narration without pictures)
SECONDS_PER_PHOTO = 1.0    # curate.SECONDS_PER_PHOTO
OVERSAMPLE = 2.5           # R251: a long video is offered as this many seconds of candidate moments per second it can be shown for (design 3.3: K = 2.5 x share / 6 s)
MIXED_CLIP_SHARE = 0.5     # with photos to show too, clips may take up to this share of the video's seconds (more when the photos need less)
MIN_PHOTOS = 3             # the photos' floor (curate.max_used never goes under 3)
DUPLICATE_SIMILARITY = 0.7  # word overlap (Jaccard) of two clips' descriptions from which the later one counts as a near-duplicate of the earlier

_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_NO_DESCRIPTION = "A short video clip (no description available)."


def _words(a: Dict[str, Any]) -> Set[str]:
    text = str(a.get("summary") or "")
    if text.strip() == _NO_DESCRIPTION:
        return set()
    return {w.lower() for w in _WORD.findall(text) if len(w) > 2}


def _similar(x: Set[str], y: Set[str]) -> float:
    if len(x) < 3 or len(y) < 3:   # too little said to call it a duplicate
        return 0.0
    return len(x & y) / float(len(x | y))


def clip_seconds(assets: Sequence[Dict[str, Any]]) -> List[float]:
    from common import vidup
    return [vidup.clip_screen_seconds(a) for a in assets]


def spread(indices: Sequence[int], k: int) -> List[int]:
    """`k` of `indices` spread evenly, the first and the last always among them (k >= 2)."""
    m = len(indices)
    if k >= m:
        return list(indices)
    if k <= 1:
        return [indices[0]]
    return [indices[i] for i in sorted({int(round(j * (m - 1) / float(k - 1))) for j in range(k)})]


def choose(assets: Sequence[Dict[str, Any]], budget_s: float) -> Dict[str, Any]:
    """The clips (by index, in the order given) that fit `budget_s` seconds: all of them when they fit; else the first and the last, no near-duplicates first, then evenly spread.
    -> {"keep": [index], "left": [{"index", "reason"}]}, reason `similar` or `surplus`. At least one clip is always kept."""
    n = len(assets)
    cost = clip_seconds(assets)
    keep = list(range(n))
    if n == 0 or sum(cost) <= budget_s + 1e-9:
        return {"keep": keep, "left": []}
    left: List[Dict[str, Any]] = []
    words = [_words(a) for a in assets]
    while len(keep) > 2 and sum(cost[i] for i in keep) > budget_s + 1e-9:   # 1. the most alike (to an earlier kept clip) goes first; first and last stay
        worst, at = DUPLICATE_SIMILARITY, None
        for pos in range(1, len(keep) - 1):
            sim = max(_similar(words[keep[pos]], words[keep[q]]) for q in range(pos))
            if sim >= worst:   # ties: the later clip goes first
                worst, at = sim, pos
        if at is None:
            break
        left.append({"index": keep.pop(at), "reason": "similar"})
    if sum(cost[i] for i in keep) > budget_s + 1e-9:   # 2. what is left thins out evenly
        picked = keep[:1]
        for k in range(len(keep), 0, -1):
            cand = spread(keep, k)
            if sum(cost[i] for i in cand) <= budget_s + 1e-9:
                picked = cand
                break
        left += [{"index": i, "reason": "surplus"} for i in keep if i not in set(picked)]
        keep = picked
    return {"keep": keep, "left": sorted(left, key=lambda x: x["index"])}


def decide(minutes: float, n_photos: int, assets: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """The capacity decision for a video of `minutes` with `n_photos` photos and the clips `assets` (planner assets, in the person's order).
    -> {"fits_all": bool, "clip_ids": [ids given to the planner], "left_out": [{"id", "reason"}], "photo_cap": int | None (None = the photos' own rule, unchanged),
        "total_s", "clip_need_s", "photo_need_s", "clip_budget_s"}
    With candidate moments among the assets (R251) see `decide_sources`; `left_out` then also names whole sources (`S<n>`)."""
    if any(U.is_moment(a) for a in assets):
        return decide_sources(minutes, n_photos, assets)
    return _decide_plain(minutes, n_photos, assets)


def _decide_plain(minutes: float, n_photos: int, assets: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    target = max(1.0, float(minutes) * 60.0)
    total = SHARE * target
    cost = clip_seconds(assets)
    clip_need, photo_need = sum(cost), max(0, int(n_photos)) * SECONDS_PER_PHOTO
    out: Dict[str, Any] = {"total_s": round(total, 2), "clip_need_s": round(clip_need, 2), "photo_need_s": round(photo_need, 2)}
    if not assets or clip_need + photo_need <= total + 1e-9:
        return {**out, "fits_all": True, "clip_ids": [a["id"] for a in assets], "left_out": [], "photo_cap": None, "clip_budget_s": round(clip_need, 2)}
    if n_photos <= 0:
        budget = total
    else:
        budget = min(clip_need, max(MIXED_CLIP_SHARE * target, total - photo_need))
    picked = choose(assets, budget)
    keep = [assets[i] for i in picked["keep"]]
    used_s = sum(cost[i] for i in picked["keep"])
    photo_cap: Optional[int] = None
    if n_photos > 0:
        photo_cap = max(MIN_PHOTOS, int((total - used_s) / SECONDS_PER_PHOTO))
        if photo_cap >= n_photos:
            photo_cap = None
    return {**out, "fits_all": False, "clip_ids": [a["id"] for a in keep], "left_out": [{"id": assets[x["index"]]["id"], "reason": x["reason"]} for x in picked["left"]],
            "photo_cap": photo_cap, "clip_budget_s": round(budget, 2)}


def _source_duration(ms: Sequence[Dict[str, Any]]) -> float:
    hdr = next((m.get("source_header") for m in ms if m.get("source_header")), None) or {}
    return float(hdr.get("duration_s") or max(float(m["moment"]["end"]) for m in ms))


def _offer(ms: Sequence[Dict[str, Any]], seconds: float) -> List[Dict[str, Any]]:
    """The moments of one source offered to the producer: the best scored (ties: earlier) until their screen time reaches `seconds` (at least two, or all when fewer), in time order."""
    ranked = sorted(ms, key=lambda a: (-float(a["moment"].get("score") or 0.0), float(a["moment"]["start"])))
    keep: List[Dict[str, Any]] = []
    got = 0.0
    for a in ranked:
        if len(keep) >= 2 and got >= seconds - 1e-9:
            break
        keep.append(a)
        got += vidup.clip_screen_seconds(a)
    return sorted(keep, key=lambda a: float(a["moment"]["start"]))


def decide_sources(minutes: float, n_photos: int, assets: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """`decide` for assets that include candidate moments of understood long videos (R251). Same keys as `decide`, plus `sources` ({n: how many of its moments are offered}) and `offered_s`.
    Everything fits when the seconds of ALL candidates and photos are within `total` (a rare case: only for videos barely over the light threshold); otherwise the clips' budget is shared by source as the
    module docstring says. Deterministic, no model."""
    target = max(1.0, float(minutes) * 60.0)
    total = SHARE * target
    plain = [a for a in assets if not U.is_moment(a)]
    grp = U.groups(assets)
    plain_cost = clip_seconds(plain)
    src = {n: {"ms": ms, "need": sum(vidup.clip_screen_seconds(a) for a in ms), "dur": _source_duration(ms), "rep": U.representative(ms)} for n, ms in grp.items()}
    own_need = sum(plain_cost) + sum(v["need"] for v in src.values())
    photo_need = max(0, int(n_photos)) * SECONDS_PER_PHOTO
    out: Dict[str, Any] = {"total_s": round(total, 2), "clip_need_s": round(own_need, 2), "photo_need_s": round(photo_need, 2)}
    if own_need + photo_need <= total + 1e-9:
        return {**out, "fits_all": True, "clip_ids": [a["id"] for a in assets], "left_out": [], "photo_cap": None, "clip_budget_s": round(own_need, 2), "sources": {n: len(v["ms"]) for n, v in src.items()}, "offered_s": round(own_need, 2)}
    budget = total if n_photos <= 0 else min(own_need, max(MIXED_CLIP_SHARE * target, total - photo_need))
    w_plain = [U.weight(float(a.get("duration") or 0.0)) for a in plain]
    w_src = {n: U.weight(v["dur"]) for n, v in src.items()}
    wsum = (sum(w_plain) + sum(w_src.values())) or 1.0
    src_need = sum(v["need"] for v in src.values())
    plain_budget = min(sum(plain_cost), budget * sum(w_plain) / wsum)
    src_budget = budget - plain_budget
    if src_need <= src_budget:   # the sources need less than their share: what is left goes to the short clips
        plain_budget = min(sum(plain_cost), budget - src_need)
        src_budget = budget - plain_budget
    left: List[Dict[str, Any]] = []
    keep_plain = list(plain)
    plain_used = sum(plain_cost)
    if plain:
        picked = choose(plain, plain_budget)
        keep_plain = [plain[i] for i in picked["keep"]]
        plain_used = sum(plain_cost[i] for i in picked["keep"])
        left += [{"id": plain[x["index"]]["id"], "reason": x["reason"]} for x in picked["left"]]
    all_src = sorted(src)
    kept = list(all_src)
    reps = {n: {**v["rep"], "summary": next((m["source_header"].get("gist") for m in v["ms"] if m.get("source_header")), "") or v["rep"].get("summary")} for n, v in src.items()}
    if sum(vidup.clip_screen_seconds(reps[n]) for n in kept) > src_budget + 1e-9 and len(kept) > 1:   # not even one moment of every source fits: whole sources are left out, by the clips' rule
        pseudo = [reps[n] for n in kept]
        picked = choose(pseudo, src_budget)
        left += [{"id": f"S{all_src[x['index']]}", "reason": x["reason"]} for x in picked["left"]]
        kept = [all_src[i] for i in picked["keep"]]
    wk = sum(w_src[n] for n in kept) or 1.0
    offered: Dict[int, List[Dict[str, Any]]] = {}
    src_used = 0.0
    for n in kept:
        share = src_budget * w_src[n] / wk
        offered[n] = _offer(src[n]["ms"], OVERSAMPLE * share)
        src_used += min(share, src[n]["need"])
    ids = {a["id"] for a in keep_plain} | {a["id"] for ms in offered.values() for a in ms}
    photo_cap: Optional[int] = None
    if n_photos > 0:
        photo_cap = max(MIN_PHOTOS, int((total - plain_used - src_used) / SECONDS_PER_PHOTO))
        if photo_cap >= n_photos:
            photo_cap = None
    return {**out, "fits_all": False, "clip_ids": [a["id"] for a in assets if a["id"] in ids], "left_out": left, "photo_cap": photo_cap, "clip_budget_s": round(budget, 2),
            "sources": {n: len(ms) for n, ms in offered.items()}, "offered_s": round(sum(vidup.clip_screen_seconds(a) for ms in offered.values() for a in ms) + plain_used, 2)}


# ---------------------------------------------------------------------------------------------- what the finished plan used
PHOTO_ID = re.compile(r"^P\d{1,3}$")


def used_media(plan: Dict[str, Any]) -> Dict[str, Set[str]]:
    """The person's own pictures a plan shows: {"photos": {P ids}, "clips": {V ids}} (scenes only: what the viewer sees)."""
    photos: Set[str] = set()
    clips: Set[str] = set()
    for b in plan.get("beats") or []:
        pr = ((b.get("scene") or {}).get("props")) or {}
        for v in ([pr.get("photo")] if pr.get("photo") else []) + (list(pr.get("photos")) if isinstance(pr.get("photos"), list) else []):
            if isinstance(v, str) and PHOTO_ID.match(v.strip().upper()):
                photos.add(v.strip().upper())
        uc = pr.get("user_clip")
        if isinstance(uc, str) and uc.strip():
            clips.add(uc.strip().upper())
    return {"photos": photos, "clips": clips}


def accounting(plan: Dict[str, Any], photo_ids: Sequence[str], clip_ids: Sequence[str], assets: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, int]:
    """What the finished video used of what it could use: `photo_ids` (the photos that stayed after the safety review) and `clip_ids` (EVERY ready clip of the request, the ones left out
    by the capacity rule included). -> {"photos_used", "clips_used", "total", "used", "left_out"}; `left_out` is what no scene shows, never negative.
    R251: with `assets` that include candidate moments, a long video counts ONCE, as a source: it is USED when at least one of its moments is shown. `clips_used` then counts videos (short clips and used
    sources: the number the after-video line speaks of), `total` counts photos + short clips + sources, and the record also says `sources_used`, `sources_total` and `moments_used` (the segments shown; a short clip is one)."""
    got = used_media(plan)
    if assets and any(U.is_moment(a) for a in assets):
        by_id = {str(a["id"]).upper(): a for a in assets}
        plain = [str(a["id"]).upper() for a in assets if not U.is_moment(a)]
        grp = U.groups(assets)
        shown_moments = [c for c in got["clips"] if c in by_id and U.is_moment(by_id[c])]
        src_used = {int(by_id[c]["moment"]["src"]) for c in shown_moments}
        pu = len([p for p in photo_ids if str(p).upper() in got["photos"]])
        cu_plain = len([c for c in plain if c in got["clips"]])
        cu = cu_plain + len(src_used)
        total = len(set(map(str, photo_ids))) + len(plain) + len(grp)
        return {"photos_used": pu, "clips_used": cu, "total": total, "used": pu + cu, "left_out": max(0, total - pu - cu), "sources_used": cu, "sources_total": len(plain) + len(grp), "moments_used": cu_plain + len(shown_moments)}
    pu = len([p for p in photo_ids if str(p).upper() in got["photos"]])
    cu = len([c for c in clip_ids if str(c).upper() in got["clips"]])
    total = len(set(map(str, photo_ids))) + len(set(map(str, clip_ids)))
    return {"photos_used": pu, "clips_used": cu, "total": total, "used": pu + cu, "left_out": max(0, total - pu - cu)}
