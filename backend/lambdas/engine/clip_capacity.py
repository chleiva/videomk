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

R256 (docs/STORY_SEES_EVERY_CLIP_2026-11-30.md): the story is shown EVERY short clip (and every moment of every long video the digest budget let through) as one-line items, no longer a first / last / evenly spread
subset that was blind to speech: `story_view` (a token budget; beyond it the clips are ranked by `clip_value`, never by position alone). The seconds budget is applied AFTER the story chose (`curate.reconcile`: the
lowest-value items go first). What the person's own sound takes of the video is counted and capped (`own_sound_cap_s`, `own_sound`, `cap_own_sound`). Clips-only requests (no story call) get the same value ranking in `choose`.
"""
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from common import understand as U, vidup

SHARE = 0.85               # of the video's seconds that pictures may fill (curate.SHARE_FOR_PHOTOS: the rest is titles and narration without pictures)
SECONDS_PER_PHOTO = 1.0    # curate.SECONDS_PER_PHOTO
OVERSAMPLE = 2.5           # R251: a long video is offered as this many seconds of candidate moments per second it can be shown for (design 3.3: K = 2.5 x share / 6 s)
MIXED_CLIP_SHARE = 0.5     # with photos to show too, clips may take up to this share of the video's seconds (more when the photos need less)
MIN_PHOTOS = 3             # the photos' floor (curate.max_used never goes under 3)
OWN_SOUND_SHARE_PHOTOS = 0.40   # R256: of the video's seconds, the most the person's own sound (clips and moments with speech, which play whole with nobody talking over them) may take when photos tell the story too
OWN_SOUND_SHARE_VIDEOS = 0.55   # ... and when there are only videos (the footage is the content: the summary of a broadcast is mostly its own voices; the rest is the links between them)
STORY_CLIP_TOKENS = 8000        # R256: the most the story's video items may take of its prompt (about 45 tokens a clip: 22 clips 1,000, 100 clips 4,500, 300 clips 8,000 = about 175 shown); past it the lowest-value are left out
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


# ---------------------------------------------------------------------------------------------- R256: what a clip is worth, and what the person's own sound takes
def has_speech(a: Dict[str, Any]) -> bool:
    """People speak in this clip or moment AND its sound is kept (the planner asset carries `speech` only then): it plays whole, alone, with its own sound."""
    return bool(str(a.get("speech") or "").strip())


def speech_seconds(a: Dict[str, Any]) -> float:
    return vidup.clip_screen_seconds(a) if has_speech(a) else 0.0


def own_sound_cap_s(minutes: float, has_photos: bool) -> float:
    """The most seconds of the video the person's own sound may take: 40 % with photos (a trip told over its pictures), 55 % with videos only. 1 minute with photos: 24 s; 2 minutes of videos only: 66 s."""
    return round((OWN_SOUND_SHARE_PHOTOS if has_photos else OWN_SOUND_SHARE_VIDEOS) * max(1.0, float(minutes) * 60.0), 2)


def clip_value(a: Dict[str, Any], near_duplicate: bool = False) -> float:
    """Deterministic worth of one video item (0 to about 1), no model. A moment of a long video is worth its digest score. A SHORT clip has no score, so: 0.5; +0.25 when people speak in it (a family's own
    voices are what they will want back; it is also what no photo can give); +0.10 for a real description (the analysis understood it); a clip under 3 s -0.15 (a flash), 4 to 15 s +0.05 (a usable beat); a small picture
    (the short side under 480 px) -0.10; a near-duplicate of an earlier clip -0.30."""
    if isinstance(a.get("moment"), dict):
        v = float(a["moment"].get("score") or 0.5)
    else:
        v = 0.5
        if has_speech(a) and len(str(a["speech"]).split()) >= 4:
            v += 0.25
        if str(a.get("summary") or "").strip() and "no description" not in str(a.get("summary")):
            v += 0.10
        try:
            d = float(a.get("duration") or 0.0)
        except (TypeError, ValueError):
            d = 0.0
        if 0 < d < 3.0:
            v -= 0.15
        elif 4.0 <= d <= 15.0:
            v += 0.05
        try:
            if 0 < min(int(a.get("w") or 0), int(a.get("h") or 0)) < 480:
                v -= 0.10
        except (TypeError, ValueError):
            pass
    return round(v - (0.30 if near_duplicate else 0.0), 3)


def values(assets: Sequence[Dict[str, Any]]) -> List[float]:
    """`clip_value` of each asset in the order given; the LATER of two near-identical descriptions (word overlap of 0.7 or more with an earlier SHORT clip) carries the duplicate penalty (a moment of a long
    video is worth its digest score as it is)."""
    words = [_words(a) for a in assets]
    out: List[float] = []
    for i, a in enumerate(assets):
        dup = not isinstance(a.get("moment"), dict) and any(_similar(words[i], words[j]) >= DUPLICATE_SIMILARITY for j in range(i) if not isinstance(assets[j].get("moment"), dict))
        out.append(clip_value(a, dup))
    return out


def cap_own_sound(assets: Sequence[Dict[str, Any]], ids: Sequence[str], cap_s: Optional[float]) -> Tuple[List[str], List[Dict[str, str]]]:
    """`ids` (a subset of `assets`, in the order given) without the lowest-value items with speech until the speech seconds are within `cap_s` (None: no cap). -> (ids, [{"id", "reason": "own_sound"}]).
    A voice is never cut inside a word here: an item is kept whole or left out (the digest already put the edges of a moment on pauses)."""
    keep = list(ids)
    if cap_s is None:
        return keep, []
    by_id = {a["id"]: a for a in assets}
    val = dict(zip([a["id"] for a in assets], values(assets)))
    left: List[Dict[str, str]] = []
    while sum(speech_seconds(by_id[i]) for i in keep) > cap_s + 1e-9:
        spoken = [i for i in keep if has_speech(by_id[i])]
        if not spoken:
            break
        worst = min(spoken, key=lambda i: (val[i], -keep.index(i)))   # the lowest value; on a tie the later one
        keep.remove(worst)
        left.append({"id": worst, "reason": "own_sound"})
    return keep, left


def own_sound(assets: Sequence[Dict[str, Any]], minutes: float, has_photos: bool) -> Tuple[float, int]:
    """(seconds, beats) of the person's own sound that the script must make room for, from the assets the director is given: every short clip with speech and every moment the story CHOSE (`chosen`) play whole
    and alone; a candidate moment the producer may still choose (no story saw it) counts at what it is expected to use: all of the candidates' speech seconds, never more than the cap. Never more than
    `own_sound_cap_s`. Photos only: (0.0, 0), so nothing about a photo video moves."""
    cap = own_sound_cap_s(minutes, has_photos)
    sure = [a for a in assets if has_speech(a) and (not isinstance(a.get("moment"), dict) or a.get("chosen"))]
    maybe = [a for a in assets if has_speech(a) and isinstance(a.get("moment"), dict) and not a.get("chosen")]
    secs = sum(speech_seconds(a) for a in sure)
    beats = len(sure)
    if maybe:
        all_maybe = sum(speech_seconds(a) for a in maybe)
        extra = min(all_maybe, max(0.0, cap - secs))
        secs += extra
        beats += int(round(extra / (all_maybe / len(maybe)))) if extra > 0 else 0
    if secs > cap:
        beats = max(0, int(round(beats * cap / secs)))
        secs = cap
    return round(secs, 2), beats


def clip_line_tokens(a: Dict[str, Any]) -> int:
    """About how many prompt tokens the one-line item of this clip or moment takes in the story's catalogue (`curate.clip_catalogue_text`): its characters over 3.5."""
    bits = [str(a.get("summary") or "a short clip")[:160], (f'said: "{a["speech"]}"' if a.get("speech") else ""), "x" * 24 + ("x" * 22 if a.get("taken") or (a.get("moment") or {}).get("taken") else "")]
    return int(math.ceil(sum(len(b) + 2 for b in bits if b) / 3.5))


def story_view(assets: Sequence[Dict[str, Any]], token_budget: int = STORY_CLIP_TOKENS) -> Tuple[List[str], List[Dict[str, str]]]:
    """R256: which video items the story is SHOWN: EVERY one (short clips, and the moments of every long video that the digest's own budget already cut to), in the order given, while their one-line items fit
    `token_budget` prompt tokens (long videos also cost a header line each). Over it, the lowest `clip_value` go first (with the near-duplicate penalty; the first and the last item stay; ties: the later goes
    first), so what is left out is what is least worth showing, never what happens to be in the middle. -> (shown ids, [{"id", "reason": "not_shown"}])."""
    ids = [a["id"] for a in assets]
    if not ids:
        return [], []
    cost = [clip_line_tokens(a) for a in assets]
    head = 60 * len(U.groups(assets))
    if head + sum(cost) <= token_budget:
        return ids, []
    val = values(assets)
    keep = set(range(len(ids)))
    total = head + sum(cost)
    for i in sorted(range(len(ids)), key=lambda i: (val[i], -i)):
        if total <= token_budget or len(keep) <= 2:
            break
        if i in (0, len(ids) - 1):
            continue
        keep.discard(i)
        total -= cost[i]
    return [ids[i] for i in sorted(keep)], [{"id": ids[i], "reason": "not_shown"} for i in range(len(ids)) if i not in keep]


def spread(indices: Sequence[int], k: int) -> List[int]:
    """`k` of `indices` spread evenly, the first and the last always among them (k >= 2)."""
    m = len(indices)
    if k >= m:
        return list(indices)
    if k <= 1:
        return [indices[0]]
    return [indices[i] for i in sorted({int(round(j * (m - 1) / float(k - 1))) for j in range(k)})]


def choose(assets: Sequence[Dict[str, Any]], budget_s: float, speech_cap_s: Optional[float] = None) -> Dict[str, Any]:
    """The clips (by index, in the order given) that fit `budget_s` seconds: all of them when they fit; else the first and the last, no near-duplicates first, then (R256) the clips most worth showing
    (`clip_value`: speech, a real description, a usable length, a good picture; ties: spread out), not whatever sits at an even position. When every remaining clip is worth the same (the old synthetic
    tests, identical clips) the old even spread applies unchanged. `speech_cap_s`: the most seconds of clips with speech (own sound) to keep; the lowest-value ones go first.
    -> {"keep": [index], "left": [{"index", "reason"}]}, reason `similar`, `surplus` or `own_sound`. At least one clip is always kept."""
    n = len(assets)
    cost = clip_seconds(assets)
    keep = list(range(n))
    left: List[Dict[str, Any]] = []
    if n and speech_cap_s is not None:   # 0. the person's own sound is capped: the lowest-value speech clips go first
        val0 = values(assets)
        while sum(speech_seconds(assets[i]) for i in keep) > speech_cap_s + 1e-9:
            spoken = [i for i in keep if has_speech(assets[i])]
            worst = min(spoken, key=lambda i: (val0[i], -i))
            keep.remove(worst)
            left.append({"index": worst, "reason": "own_sound"})
    if n == 0 or sum(cost[i] for i in keep) <= budget_s + 1e-9:
        return {"keep": keep, "left": sorted(left, key=lambda x: x["index"])}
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
    if sum(cost[i] for i in keep) > budget_s + 1e-9:   # 2. what is left: the ones worth most, within the budget
        val = values(assets)
        if len({round(val[i], 3) for i in keep}) <= 1:   # all worth the same: the old even spread
            picked = keep[:1]
            for k in range(len(keep), 0, -1):
                cand = spread(keep, k)
                if sum(cost[i] for i in cand) <= budget_s + 1e-9:
                    picked = cand
                    break
        else:
            picked = _greedy(keep, cost, val, budget_s)
        left += [{"index": i, "reason": "surplus"} for i in keep if i not in set(picked)]
        keep = picked
    return {"keep": keep, "left": sorted(left, key=lambda x: x["index"])}


def _greedy(keep: Sequence[int], cost: Sequence[float], val: Sequence[float], budget_s: float) -> List[int]:
    """The first and the last (when both fit), then the most valuable first (ties: the one farthest from what is picked, so equal clips spread out; then the earlier), each only when it still fits."""
    first, last = keep[0], keep[-1]
    picked = [first]
    used = cost[first]
    if last != first and used + cost[last] <= budget_s + 1e-9:
        picked.append(last)
        used += cost[last]
    rest = [i for i in keep if i not in picked]
    while rest:
        best = None
        for i in rest:
            if used + cost[i] > budget_s + 1e-9:
                continue
            gap = min(abs(i - j) for j in picked)
            key = (-val[i], -gap, i)
            if best is None or key < best[0]:
                best = (key, i)
        if best is None:
            break
        picked.append(best[1])
        used += cost[best[1]]
        rest.remove(best[1])
    return sorted(picked)


def decide(minutes: float, n_photos: int, assets: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """The capacity decision for a video of `minutes` with `n_photos` photos and the clips `assets` (planner assets, in the person's order).
    -> {"fits_all": bool, "clip_ids": [ids given to the planner], "left_out": [{"id", "reason"}], "photo_cap": int | None (None = the photos' own rule, unchanged),
        "total_s", "clip_need_s", "photo_need_s", "clip_budget_s"}
    With candidate moments among the assets (R251) see `decide_sources`; `left_out` then also names whole sources (`S<n>`)."""
    if any(U.is_moment(a) for a in assets):
        return decide_sources(minutes, n_photos, assets)
    return _decide_plain(minutes, n_photos, assets)


def clip_share_s(total_s: float, photo_need_s: float, clip_need_s: float) -> float:
    """R256 (clips get their share): of the `total_s` seconds of pictures (a video's 85 %), how many the person's video clips can take when photos are shown too: at most half (MIXED_CLIP_SHARE), more when the
    photos need less (`total - photo_need`), never more than the clips need. The story is told it ("of which up to about N seconds can be video clips") and `curate.reconcile` keeps at least that much of the
    clips the story left out as surplus. 2 minutes (102 s), 60 photos, 15 clips needing 118 s: 51 s. 0 with no clips."""
    if clip_need_s <= 0:
        return 0.0
    return round(min(clip_need_s, max(MIXED_CLIP_SHARE * total_s, total_s - photo_need_s)), 2)


def story_capacity(minutes: float, n_photos: int, assets: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """R256 (the quote tells the truth): what the Plan step will use of `n_photos` photos and the short clips `assets` when the story is shown everything (`decide_pool`): everything when it fits the picture seconds
    (and the own sound is within its cap); else the clips take their share (`clip_share_s`: the most valuable that fit it, `choose`, speech inside the own-sound cap) and the photos what is left (at least 3). Photos
    only or clips only: the old rules (`decide`). -> {"fits_all", "photos", "clips", "clip_share_s", "total_s"}."""
    target = max(1.0, float(minutes) * 60.0)
    total = SHARE * target
    cost = clip_seconds(assets)
    clip_need, photo_need = sum(cost), max(0, int(n_photos)) * SECONDS_PER_PHOTO
    cap = own_sound_cap_s(minutes, n_photos > 0)
    if not assets or n_photos <= 0:
        d = decide(minutes, n_photos, assets)
        return {"fits_all": bool(d["fits_all"]), "photos": int(n_photos) if d["photo_cap"] is None else min(int(n_photos), d["photo_cap"]), "clips": len(d["clip_ids"]), "clip_share_s": round(clip_need, 2), "total_s": round(total, 2)}
    if clip_need + photo_need <= total + 1e-9 and sum(speech_seconds(a) for a in assets) <= cap + 1e-9:
        return {"fits_all": True, "photos": int(n_photos), "clips": len(assets), "clip_share_s": round(clip_need, 2), "total_s": round(total, 2)}
    share = clip_share_s(total, photo_need, clip_need)
    picked = choose(assets, share, cap)
    used = sum(cost[i] for i in picked["keep"])
    photos = min(int(n_photos), max(MIN_PHOTOS, int((total - used) / SECONDS_PER_PHOTO)))
    return {"fits_all": False, "photos": photos, "clips": len(picked["keep"]), "clip_share_s": share, "total_s": round(total, 2)}


def _decide_plain(minutes: float, n_photos: int, assets: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    target = max(1.0, float(minutes) * 60.0)
    total = SHARE * target
    cost = clip_seconds(assets)
    clip_need, photo_need = sum(cost), max(0, int(n_photos)) * SECONDS_PER_PHOTO
    cap = own_sound_cap_s(minutes, n_photos > 0)   # R256: the person's own sound takes at most this much of the video
    out: Dict[str, Any] = {"total_s": round(total, 2), "clip_need_s": round(clip_need, 2), "photo_need_s": round(photo_need, 2), "own_sound_cap_s": cap}
    if not assets or (clip_need + photo_need <= total + 1e-9 and sum(speech_seconds(a) for a in assets) <= cap + 1e-9):
        return {**out, "fits_all": True, "clip_ids": [a["id"] for a in assets], "left_out": [], "photo_cap": None, "clip_budget_s": round(clip_need, 2)}
    if n_photos <= 0:
        budget = total
    else:
        budget = min(clip_need, max(MIXED_CLIP_SHARE * target, total - photo_need))
    picked = choose(assets, budget, cap)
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
    cap = own_sound_cap_s(minutes, n_photos > 0)   # R256
    out: Dict[str, Any] = {"total_s": round(total, 2), "clip_need_s": round(own_need, 2), "photo_need_s": round(photo_need, 2), "own_sound_cap_s": cap}
    if own_need + photo_need <= total + 1e-9 and sum(speech_seconds(a) for a in plain) <= cap + 1e-9:   # (the moments a long video offers are the producer's to choose from: its own-sound cap is enforced on what the plan USES, `media_plan.cap_own_sound`)
        return {**out, "fits_all": True, "clip_ids": [a["id"] for a in assets], "left_out": [], "photo_cap": None, "clip_budget_s": round(own_need, 2), "sources": {n: len(v["ms"]) for n, v in src.items()}, "offered_s": round(own_need, 2)}
    budget = total if n_photos <= 0 else min(own_need, max(MIXED_CLIP_SHARE * target, total - photo_need))
    sel = _select_clips(assets, budget, OVERSAMPLE)
    plain_ids = {a["id"] for a in plain}
    kept_plain, gone = cap_own_sound(plain, [i for i in sel["clip_ids"] if i in plain_ids], cap)   # R256: the SHORT clips (each is used once) never carry more own sound than the video can hold
    if gone:
        ids = [i for i in sel["clip_ids"] if i not in plain_ids or i in set(kept_plain)]
        sel = {**sel, "clip_ids": ids, "left_out": sel["left_out"] + gone, "offered_s": round(sum(vidup.clip_screen_seconds(a) for a in assets if a["id"] in set(ids)), 2)}
    photo_cap: Optional[int] = None
    if n_photos > 0:
        photo_cap = max(MIN_PHOTOS, int((total - sel["used_s"]) / SECONDS_PER_PHOTO))
        if photo_cap >= n_photos:
            photo_cap = None
    return {**out, "fits_all": False, "clip_ids": sel["clip_ids"], "left_out": sel["left_out"], "photo_cap": photo_cap, "clip_budget_s": round(budget, 2),
            "sources": sel["sources"], "offered_s": sel["offered_s"]}


def _select_clips(assets: Sequence[Dict[str, Any]], budget: float, oversample: float) -> Dict[str, Any]:
    """Which of the person's videos (short clips, and the candidate moments of long videos) are offered for `budget` seconds of pictures: the short clips by the clips' rule (`choose`), the long videos by
    their share (sqrt of their length) offered as `oversample` x that share in best-scored moments, whole videos left out when not even one moment per video fits. -> {clip_ids (in the order given),
    left_out, used_s (what the offer needs at most), sources {n: offered moments}, offered_s}."""
    plain = [a for a in assets if not U.is_moment(a)]
    grp = U.groups(assets)
    plain_cost = clip_seconds(plain)
    src = {n: {"ms": ms, "need": sum(vidup.clip_screen_seconds(a) for a in ms), "dur": _source_duration(ms), "rep": U.representative(ms)} for n, ms in grp.items()}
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
        offered[n] = _offer(src[n]["ms"], oversample * share)
        src_used += min(share, src[n]["need"])
    ids = {a["id"] for a in keep_plain} | {a["id"] for ms in offered.values() for a in ms}
    return {"clip_ids": [a["id"] for a in assets if a["id"] in ids], "left_out": left, "used_s": plain_used + src_used, "sources": {n: len(ms) for n, ms in offered.items()},
            "offered_s": round(sum(vidup.clip_screen_seconds(a) for ms in offered.values() for a in ms) + plain_used, 2)}


def quote_capacity(minutes: float, n_photos: int, assets: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """What the QUOTE says fits (R251), for assets that include candidate moments (real, from a digest, or estimated from the length of each long video): everything fits when every photo and at least one
    moment of every long video (and every short clip) fits the picture seconds of the length (the story then chooses which moments); otherwise the clips take the usual share and the photos what is left.
    -> {"fits_all", "photos", "clips" (videos that fit, a long video counts once), "sources_total"}"""
    target = max(1.0, float(minutes) * 60.0)
    total = SHARE * target
    plain = [a for a in assets if not U.is_moment(a)]
    grp = U.groups(assets)
    reps = {n: vidup.clip_screen_seconds(U.representative(ms)) for n, ms in grp.items()}
    need_min = sum(clip_seconds(plain)) + sum(reps.values())
    photo_need = max(0, int(n_photos)) * SECONDS_PER_PHOTO
    total_sources = len(plain) + len(grp)
    if need_min + photo_need <= total + 1e-9:
        return {"fits_all": True, "photos": int(n_photos), "clips": total_sources, "sources_total": total_sources}
    budget = total if n_photos <= 0 else clip_share_s(total, photo_need, need_min)   # R256: the same share the story is told
    sel = _select_clips(assets, budget, 1.0)
    kept = len([i for i in sel["clip_ids"] if i in {a["id"] for a in plain}]) + len(sel["sources"])
    photos = int(n_photos) if n_photos <= 0 else min(int(n_photos), max(MIN_PHOTOS, int((total - sel["used_s"]) / SECONDS_PER_PHOTO)))
    return {"fits_all": False, "photos": photos, "clips": kept, "sources_total": total_sources}


STORY_POOL = 1.3   # curate.STORY_POOL: the story call is shown at most this many times the picture seconds of the length


def decide_pool(minutes: float, n_photos: int, assets: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """R251, photos AND videos together, now that the story call chooses among them. R256 changed what the story is SHOWN of the videos: EVERY short clip and every moment (one-line items, `story_view`: all of them while
    they fit STORY_CLIP_TOKENS prompt tokens, else the lowest `clip_value` go first), no longer a first / last / evenly spread subset. The seconds are NOT cut here: the story decides inside the one budget
    `total_s` and `curate.reconcile` trims what it brings back over (lowest value first). The photos keep their pool logic (R241/R251): STORY_POOL x the length's 85 % of picture seconds is what the story
    is shown of PHOTOS, after the share the clips can plausibly take (the same clip budget as before: at most half of the pool, more when the photos need less); that share no longer decides which clips are shown.
    -> {"pool_s", "total_s", "clip_ids" (shown to the story, in the order given), "left_out" ([{id, reason: not_shown}], only past the token budget), "photo_pool" (None: every photo), "clip_need_s", "photo_need_s",
    "sources", "everything": bool (nothing at all is left out of the story's view: clips and photos), "clip_tokens"}"""
    target = max(1.0, float(minutes) * 60.0)
    total = SHARE * target
    pool_s = STORY_POOL * total
    clip_need = sum(vidup.clip_screen_seconds(a) for a in assets)
    photo_need = max(0, int(n_photos)) * SECONDS_PER_PHOTO
    shown, left = story_view(assets)
    shown_set = set(shown)
    out: Dict[str, Any] = {"pool_s": round(pool_s, 2), "total_s": round(total, 2), "clip_need_s": round(clip_need, 2), "photo_need_s": round(photo_need, 2),
                           "clip_tokens": sum(clip_line_tokens(a) for a in assets if a["id"] in shown_set), "own_sound_cap_s": own_sound_cap_s(minutes, n_photos > 0)}
    srcs = {n: len([a for a in ms if a["id"] in shown_set]) for n, ms in U.groups(assets).items()}
    if clip_need + photo_need <= pool_s + 1e-9:
        return {**out, "everything": not left, "clip_ids": shown, "left_out": left, "photo_pool": None, "sources": srcs}
    budget = min(clip_need, max(MIXED_CLIP_SHARE * pool_s, pool_s - photo_need)) if n_photos > 0 else pool_s
    sel = _select_clips(assets, budget, 1.0)   # (only for the photos' share: what the clips could take of the pool; which clips the story sees is `story_view`)
    photo_pool: Optional[int] = None
    if n_photos > 0:
        photo_pool = max(MIN_PHOTOS, int((pool_s - min(sel["offered_s"], budget)) / SECONDS_PER_PHOTO))   # (the offer may pass its budget by one moment: the photos are not squeezed for that)
        if photo_pool >= n_photos:
            photo_pool = None
    return {**out, "everything": not left and photo_pool is None, "clip_ids": shown, "left_out": left, "photo_pool": photo_pool, "sources": srcs}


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
