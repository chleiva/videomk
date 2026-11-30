"""The plan-level rules for the person's own media placed INSIDE a scene (R246, docs/MEDIA_ANY_LOOK_M0_2026-11-30.md): a video moment on the cartoon board is a scene of type `presenter` that carries
`user_clip`, not a `clip` scene. Model-free and pure (no call, no network): the rules the full-frame `clip` scene gets from `plan.ensure_video_clips` / `plan.clips_missing`, applied to the slots.

  * `on_slots`       the ids of the clips shown inside another scene's slot;
  * `not_on_slots`   the attached clips that are NOT in a slot: the set `ensure_video_clips` and `clips_missing` still look after (a clip in a slot is shown, so it is neither added again nor reported lost);
  * `settle`         after the plan is final: an id the video does not have is dropped (the board keeps its heading), a moment shown twice is shown again as a still frame, and the SOUND RULE
                     (design 3.2): a moment with speech keeps its own sound and nobody narrates over it: the narration moves to the beat BEFORE it (the character says it while the board shows the
                     moment's first frame) and the moment's own beat is silent for its length (2.5 to 20 s, it plays once and never loops); a moment with only ambient sound keeps the narration over it (the
                     mixer ducks the clip under the voice); the counting guards of `scenes/media_slot.py` are applied per scene.
"""
import copy
from typing import Any, Dict, List, Sequence, Set

# R251 live check: this module is imported by the LAUNCHER's cut step (shown_ids, drop_moment, moments_to_cut), which runs on a function WITHOUT the engine layer (no numpy). The scene package pulls numpy in, so
# the two imports below are made where they are needed (`settle`), never at import time.


ASSET_KEYS = ("id", "key", "audio_key", "w", "h", "duration", "audio")   # what the plan keeps of each attached clip (`plan.ensure_video_clips` writes the same record for the clips it handles)


def asset_records(assets: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{k: a.get(k) for k in ASSET_KEYS} for a in assets]


def _props(b: Dict[str, Any]) -> Dict[str, Any]:
    return (b.get("scene") or {}).get("props") or {}


def _slot_beat(b: Dict[str, Any]) -> bool:
    """A beat whose scene shows a video moment inside a slot (any type that is not the full-frame `clip`)."""
    sc = b.get("scene") or {}
    return sc.get("type") != "clip" and bool((sc.get("props") or {}).get("user_clip"))


def shown_ids(plan: Dict[str, Any]) -> Set[str]:
    """The ids of the person's clips (and moments) any scene of the plan shows: a full-frame `clip` scene or a slot (the cartoon board)."""
    out: Set[str] = set()
    for b in plan.get("beats") or []:
        v = _props(b).get("user_clip")
        if isinstance(v, str) and v.strip():
            out.add(v.strip())
    return out


def required_ids(plan: Dict[str, Any], assets: Sequence[Dict[str, Any]]) -> Set[str]:
    """The clips the engine must see shown (R251): every short clip, as always; of a long video's candidate moments, ONE per video that the producer used none of (`understand.representative`: the best scored,
    the earliest on a tie). A video is REPRESENTED when at least one of its moments is shown: the producer is free to use many moments of one video, one, or (when the capacity rule offers the videos that
    fit) never fewer than one per offered video. Never forces every candidate in."""
    from common import understand as U

    shown = shown_ids(plan)
    need = {a["id"] for a in assets if a.get("id") and (not U.is_moment(a) or a.get("chosen"))}   # R251: a moment the story chose is required like a short clip (each used once); a candidate nobody chose is not
    for ms in U.groups(assets).values():
        if not any(a["id"] in shown for a in ms):
            need.add(U.representative(ms)["id"])
    return need


def annotate_moments(plan: Dict[str, Any], assets: Sequence[Dict[str, Any]]) -> None:
    """R251: the plan's own record of each clip (ASSET_KEYS) also keeps where a MOMENT comes from (`moment`: source item, start, end, sound), so the CUT step needs nothing but the plan: it cuts the moments the
    plan SHOWS from the originals and fills the record's `key` / `audio_key` / size / length. A candidate moment the plan does not show is dropped from the record. In place."""
    by_id = {a["id"]: a for a in assets if a.get("id") and isinstance(a.get("moment"), dict)}
    if not by_id:
        return
    shown = shown_ids(plan)
    keep = []
    for rec in plan.get("video_assets") or []:
        a = by_id.get(rec.get("id"))
        if a is None:
            keep.append(rec)
        elif rec["id"] in shown:   # a candidate the plan does not show is not kept: it is never cut, and the plan stays small
            rec["moment"] = dict(a["moment"])
            keep.append(rec)
    plan["video_assets"] = keep


def moments_to_cut(plan: Dict[str, Any]) -> List[str]:
    """The ids of the moments the plan SHOWS that are not cut yet (no `key`): the only ones that are ever cut from an original (V numbering order)."""
    shown = shown_ids(plan)
    out = [str(r["id"]) for r in plan.get("video_assets") or [] if isinstance(r.get("moment"), dict) and not r.get("key") and str(r.get("id")) in shown]
    return sorted(out, key=lambda i: int(i[1:]) if i[1:].isdigit() else 10**6)


def _neighbour_photo(plan: Dict[str, Any], beat: Dict[str, Any]) -> str:
    """The id of the person's own photo shown by the nearest beat before `beat` (else after it): what a narrated beat whose video moment could not be cut shows instead. '' when the plan shows no photo."""
    import re
    beats = plan.get("beats") or []
    at = next((i for i, x in enumerate(beats) if x is beat), -1)

    def photo_of(x: Dict[str, Any]) -> str:
        pr = _props(x)
        for v in ([pr.get("photo")] if pr.get("photo") else []) + (list(pr.get("photos")) if isinstance(pr.get("photos"), list) else []):
            if isinstance(v, str) and re.match(r"^P\d{1,3}$", v.strip().upper()):
                return v.strip().upper()
        return ""
    for rng in (range(at - 1, -1, -1), range(at + 1, len(beats))):
        for i in rng:
            got = photo_of(beats[i])
            if got:
                return got
    return ""


def drop_moment(plan: Dict[str, Any], cid: str) -> int:
    """A moment could not be cut (its source went away, the cut was refused, it took too long): it is taken out of the plan and the plan goes on, shorter by that beat; the video is never failed for it.
    A beat that only showed the moment (silent, added by the rules, or a clip scene with no words) is removed; a clip scene with narration keeps its words over the person's nearest photo (stock footage of
    what it said only when the plan shows no photo at all: the way an unknown clip id is handled, `plan.ensure_video_clips`); a slot (the cartoon board) keeps its heading and loses the picture. Returns how many beats were removed."""
    removed = 0
    keep: List[Dict[str, Any]] = []
    for b in plan.get("beats") or []:
        sc = b.get("scene") or {}
        pr = sc.get("props") or {}
        if pr.get("user_clip") != cid:
            keep.append(b)
            continue
        if sc.get("type") == "clip":
            if b.get("silent") or not str(b.get("narration") or "").strip():
                removed += 1
                continue
            alt = str(pr.get("alt") or "").strip()
            pid = _neighbour_photo(plan, b)   # live check 2: four refused cuts became stock footage of another person's cabin and hiker: the person's own nearest photo is shown instead (their words keep playing)
            if pid:
                b["scene"] = {"type": "image", "props": {"image_query": alt or "scene", "alt": alt[:70], "ken_burns": "in", "photo": pid}}
            else:
                b["scene"] = {"type": "clip", "props": {"clip_query": alt, "alt": alt[:70]}} if alt else {"type": "title", "props": {"title": "", "subtitle": ""}}
        else:
            for k in ("user_clip", "clip_asset", "clip_audio", "start", "freeze"):
                pr.pop(k, None)
            if isinstance(b.get("media"), list):
                b["media"] = [x for x in b["media"] if str(x).strip().upper() != cid]
        keep.append(b)
    plan["beats"] = keep
    plan["video_assets"] = [r for r in plan.get("video_assets") or [] if r.get("id") != cid]
    return removed


def cap_own_sound(plan: Dict[str, Any], assets: Sequence[Dict[str, Any]], cap_s: float) -> List[str]:
    """R256: the person's own sound takes at most `cap_s` seconds of the video (`clip_capacity.own_sound_cap_s`: 40 % with photos, 55 % with videos only). When the finished plan plays more of it ALONE (silent
    beats that show a clip or moment with speech, whole), the lowest-value moments go, one beat at a time (a video of 120 s that played 9 moments for 79 s: 142 s in all). Never cut inside a word: a moment
    is kept whole or its beat is removed. Only a MOMENT of a long video goes (the producer chose among candidates), never a short clip (each is used once), never the last moment of its video that plays with its own sound, never
    the first or last beat. A moment that was introduced by a narrated still of its first frame keeps that still (the narration stays, the clip no longer plays). In place. Returns warnings."""
    from . import clip_capacity as CC
    by_id = {a["id"]: a for a in assets if a.get("id")}
    val = dict(zip([a["id"] for a in assets if a.get("id")], CC.values([a for a in assets if a.get("id")])))
    warns: List[str] = []
    def spoken() -> List[int]:
        return [i for i, b in enumerate(plan["beats"]) if b.get("silent") and _props(b).get("user_clip") in by_id and CC.has_speech(by_id[_props(b)["user_clip"]]) and (b.get("scene") or {}).get("type") == "clip"]
    def secs(i: int) -> float:
        b = plan["beats"][i]
        return max(float(b.get("hold") or 0.0), CC.speech_seconds(by_id[_props(b)["user_clip"]]))
    while True:
        idx = spoken()
        if sum(secs(i) for i in idx) <= cap_s + 1e-9:
            break
        playing = [_props(plan["beats"][i])["user_clip"] for i in idx]   # the silent beats that play a moment with speech (a narrated still of its first frame, if any, stays)
        cands = []
        for i in idx:
            cid = _props(plan["beats"][i])["user_clip"]
            a = by_id[cid]
            if not isinstance(a.get("moment"), dict) or i in (0, len(plan["beats"]) - 1):
                continue
            src = a["moment"]["src"]
            if sum(1 for c in playing if isinstance(by_id[c].get("moment"), dict) and by_id[c]["moment"]["src"] == src) <= 1:
                continue   # the last moment of a video that plays with its own sound stays
            cands.append((val[cid], -i, i, cid))
        if not cands:
            break
        _, _, i, cid = min(cands)
        gone = plan["beats"].pop(i)
        if gone.get("chapter") and i < len(plan["beats"]) and not plan["beats"][i].get("chapter"):
            plan["beats"][i]["chapter"] = gone["chapter"]
        warns.append(f"own sound: moment {cid} left out (the person's own sound may take {cap_s:g} s of this video)")
    return warns


def on_slots(plan: Dict[str, Any]) -> Set[str]:
    return {str(_props(b).get("user_clip")) for b in plan.get("beats") or [] if _slot_beat(b)}


def not_on_slots(plan: Dict[str, Any], assets: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`assets` without the clips a slot scene already shows (order kept)."""
    shown = on_slots(plan)
    return [a for a in assets if a.get("id") not in shown]


def settle(plan: Dict[str, Any], assets: Sequence[Dict[str, Any]]) -> List[str]:
    """Apply the slot rules to the final plan (in place). Returns warnings."""
    from . import own_media, plan as plan_mod
    from .scenes import media_slot as MS

    by_id = {a["id"]: a for a in assets if a.get("id")}
    warns: List[str] = []
    beats = plan.get("beats") or []
    seen: Set[str] = set()
    out: List[Dict[str, Any]] = []
    taken = {b.get("id") for b in beats}
    for b in beats:
        if not _slot_beat(b):
            cp = _props(b)
            a0 = by_id.get(str(cp.get("user_clip"))) if (b.get("scene") or {}).get("type") == "clip" and cp.get("user_clip") else None
            if a0 is not None and str(cp["user_clip"]) not in seen and MS.sound_mode(a0) == "speech":   # R251 live check 2: people speak in this moment and the beat is a full-frame clip scene: the same rule as on a board (nobody narrates over them)
                seen.add(str(cp["user_clip"]))
                if bool(str(b.get("narration") or "").strip()) and not b.get("silent"):
                    bid = plan_mod.new_beat_id(None, taken)
                    taken.add(bid)
                    lead = copy.deepcopy(b)
                    lead["id"] = bid
                    lead["scene"]["props"]["freeze"] = 0.0   # the narration is said while the screen shows the moment's first frame
                    lead.pop("hold", None)
                    for k in ("clip_asset", "clip_audio", "start"):
                        lead["scene"]["props"].pop(k, None)
                    out.append(lead)
                    b["narration"] = ""
                    warns.append(f"beat {b.get('id')}: video {cp['user_clip']} has speech: the narration moved to the beat before it")
                b["silent"] = True
                b["hold"] = MS.moment_seconds(a0.get("duration"))
                b.pop("pause", None)
            out.append(b)
            continue
        pr = _props(b)
        cid = str(pr["user_clip"])
        a = by_id.get(cid)
        if a is None:   # an id this video does not have: the screen is not drawn, the scene keeps its heading (never a hole)
            for k in ("user_clip", "clip_asset", "clip_audio", "start", "freeze"):
                pr.pop(k, None)
            if not (pr.get("heading") or pr.get("points") or pr.get("chart") or pr.get("board") or pr.get("photo") or pr.get("talk")):
                pr["heading"] = str(pr.get("alt") or b.get("narration") or "…")[:48]
            warns.append(f"beat {b.get('id')}: video {cid} is unknown, not shown on the board")
            out.append(b)
            continue
        if pr.get("held"):   # a line that keeps showing what the scene before showed: the LAST frame of the moment, held; it is not a second use and plays no sound
            for k in ("freeze", "start", "clip_audio"):
                pr.pop(k, None)
            out.append(b)
            continue
        if cid in seen:   # a moment is shown once: its next appearance is a still frame of it (never a second playback, never a loop)
            pr.update(own_media.reuse_effect(1, a.get("duration") or 0.0))
            pr.pop("clip_audio", None)
            warns.append(f"beat {b.get('id')}: video {cid} shown again as a still frame")
            out.append(b)
            continue
        seen.add(cid)
        mode = MS.sound_mode(a)
        spoken = bool(str(b.get("narration") or "").strip()) and not b.get("silent")
        if mode == "speech":   # nobody narrates over people who speak in the moment
            if spoken:
                bid = plan_mod.new_beat_id(None, taken)
                taken.add(bid)
                lead = copy.deepcopy(b)
                lead["id"] = bid
                lead["scene"]["props"]["freeze"] = 0.0   # the character says the line while the screen shows the moment's first frame
                for k in ("clip_asset", "clip_audio", "start"):
                    lead["scene"]["props"].pop(k, None)
                out.append(lead)
                b["narration"] = ""
                warns.append(f"beat {b.get('id')}: video {cid} has speech: the narration moved to the beat before it")
            b["silent"] = True
            b["hold"] = MS.moment_seconds(a.get("duration"))
            b.pop("pause", None)
        elif b.get("silent"):
            b["hold"] = MS.moment_seconds(max(float(b.get("hold") or 0.0), float(a.get("duration") or 0.0)))
        out.append(b)
    plan["beats"] = out
    return warns


def scrub_placed(plan: Dict[str, Any], assets: Sequence[Dict[str, Any]], user_text: str = "") -> List[str]:
    """The description of a clip is context for the planner, never narration: what `plan.ensure_video_clips` does for the clips it handles, for the clips shown inside slots."""
    from common import vidup

    shown = on_slots(plan)
    mine = [a for a in assets if a.get("id") in shown]
    warns: List[str] = []
    if not mine:
        return warns
    for b in plan.get("beats") or []:
        clean, dropped = vidup.scrub_narration(b.get("narration") or "", mine, user_text)
        if dropped:
            b["narration"] = clean
            warns.append(f"beat {b.get('id')}: narration copied the clip description, removed: " + " | ".join(d[:60] for d in dropped))
    return warns


# ----------------------------------------------------------------------------- the person's photos on the screens of a cartoon video (R246: the owner's 84 photos were all missing)
def _photo_list(pr: Dict[str, Any]) -> List[str]:
    return ([pr["photo"]] if pr.get("photo") else []) + [x for x in (pr.get("photos") or []) if isinstance(x, str)]


def place_photos_on_screens(plan: Dict[str, Any], groups: Sequence[Sequence[str]], seconds_per_photo: float = 1.2) -> Dict[str, List[str]]:
    """Put the photos of `groups` (one group per moment of the story, in the story's order; or one photo each) on the screens of the cartoon scenes, deterministically and without a model: moment k of G goes
    to scene floor(k * E / G) of the E scenes that can carry it (a `presenter` scene that is not a held line and shows no video moment), so the story's order is the video's order; the photos of
    a moment appear one after the other on that one screen (the screen never drops a moment's photos); a scene holds as many photos as it is long (each on screen at least 1.2 s, at most 12), the rest of
    a full scene goes on to the next scene. A photo already on a screen is not placed again. The person's picture wins over a drawing: a scene that gets photos loses its hand-drawn board, card or chart
    (its heading stays). -> {"placed": [ids], "left": [ids that fitted nowhere]}."""
    from . import art_direction   # (imported here: this module is also imported where numpy is not available, see the note at the top)
    from .scenes import ELEMENTS, media_slot as MS

    beats = [b for b in plan.get("beats") or [] if (b.get("scene") or {}).get("type") == "presenter" and not _props(b).get("held") and not _props(b).get("user_clip")]
    shown = {x for b in plan.get("beats") or [] for x in _photo_list(_props(b))}
    todo = [[x for x in g if x not in shown] for g in groups]
    todo = [g for g in todo if g]
    if not beats or not todo:
        return {"placed": [], "left": [x for g in todo for x in g]}
    cap = [max(1, min(MS.BOARD_PHOTOS, int(art_direction.beat_seconds(b) / max(0.2, seconds_per_photo)))) - len(_photo_list(_props(b))) for b in beats]
    got: List[List[str]] = [[] for _ in beats]
    left: List[str] = []
    E, G = len(beats), len(todo)
    for k, g in enumerate(todo):
        at = min(E - 1, int(k * E / G))
        for x in g:
            j = at
            while j < E and len(got[j]) >= cap[j]:
                j += 1
            if j >= E:   # nothing at or after the moment's scene has room: look before it (a short scene near the end)
                j = next((q for q in range(at - 1, -1, -1) if len(got[q]) < cap[q]), E)
            if j >= E:
                left.append(x)
            else:
                got[j].append(x)
    placed: List[str] = []
    for b, extra in zip(beats, got):
        if not extra:
            continue
        pr = _props(b)
        ids = _photo_list(pr) + extra
        base = {k: v for k, v in pr.items() if k not in ("photo", "photos", "asset", "assets", "ratio", "points", "chart", "board", "image_query", "credit", "talk")}
        b["scene"]["props"] = ELEMENTS["presenter"].sanitize({**base, "photos": ids})
        placed += extra
    return {"placed": placed, "left": left}


def _set_photos(b: Dict[str, Any], ids: Sequence[str]) -> None:
    """The scene shows exactly these photos (a board, card, chart or stale picture data is dropped; the beat stage fills in the pictures again)."""
    from .scenes import ELEMENTS

    pr = _props(b)
    base = {k: v for k, v in pr.items() if k not in ("photo", "photos", "asset", "assets", "ratio", "ratios", "points", "chart", "board", "image_query", "credit", "talk")}
    b["scene"]["props"] = ELEMENTS["presenter"].sanitize({**base, "photos": list(ids)})


def fit_photo_sequences(plan: Dict[str, Any]) -> List[str]:
    """A photo of a moment is on screen at least `media_slot.MIN_PHOTO_S` (1.2 s). A scene that has more photos than it can show (the writer named more than its length holds) keeps the first ones, in order,
    and the overflow goes on to the NEXT scenes that have room (then to the ones before it), as `place_photos_on_screens` does; a photo is left out only when no scene at all has room for it, and the warning
    says so, so the video's `left_out` count stays true. Returns warnings."""
    from . import art_direction
    from .scenes import media_slot as MS

    beats = [b for b in plan.get("beats") or [] if (b.get("scene") or {}).get("type") == "presenter" and not _props(b).get("held") and not _props(b).get("user_clip")]
    cap = [max(1, min(MS.BOARD_PHOTOS, int(art_direction.beat_seconds(b) / MS.MIN_PHOTO_S))) for b in beats]
    over: List[Any] = []
    for j, b in enumerate(beats):
        ids = _photo_list(_props(b))
        if len(ids) > cap[j]:
            over.append((j, ids[cap[j]:]))
            _set_photos(b, ids[:cap[j]])
    if not over:
        return []
    room = [cap[j] - len(_photo_list(_props(b))) for j, b in enumerate(beats)]
    got: List[List[str]] = [[] for _ in beats]
    left: List[str] = []
    for src, ids in over:
        for x in ids:
            j = next((q for q in range(src + 1, len(beats)) if room[q] > len(got[q])), None)
            if j is None:
                j = next((q for q in range(src - 1, -1, -1) if room[q] > len(got[q])), None)
            if j is None:
                left.append(x)
            else:
                got[j].append(x)
    for j, b in enumerate(beats):
        if got[j]:
            _set_photos(b, _photo_list(_props(b)) + got[j])
    moved = [x for g in got for x in g]
    warns: List[str] = []
    if moved:
        warns.append(f"{len(moved)} photo(s) did not fit their scene at {MS.MIN_PHOTO_S} s each and went on to the next scenes with room: " + ", ".join(moved))
    if left:
        warns.append("left out (no scene has room for them on its screen): " + ", ".join(left))
    return warns
