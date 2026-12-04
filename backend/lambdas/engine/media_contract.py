"""R424 (docs/MEDIA_SOURCING_FALLBACK_R422.md): the media contract. A beat whose planned scene needs a picture (image, clip, gallery, annotated_image) must NEVER reach the renderer as a bare
text card. This module holds, slice by slice:

  S0  telemetry   `has_media`, `stats`, `report`: per video, how many picture scenes were planned, found and lost (and, once S2 lands, retyped, merged, backdropped), the searches made
                  per source and the scores. One `MEDIA_CONTRACT` log line, one CloudWatch metric line (embedded metric format: no API call), and the video row's `media_stats`.
                  Always on: it only reads.
  S1  contract    `check`, `MediaContractViolation`: the pre-render check that lists every picture scene without media (before any render money is spent).
  S2  repair      `enforce`: deterministic repair of what `check` lists (a place becomes the existing map element, the scene merges with a neighbour's verified media, else it gets a backdrop).
  S3  backdrops   `assign_backdrops`: a real background under title-like scenes.

Knobs (common/plans.py, travel in the plan's `ai` like the R308 knobs): `media_invariant_on` (S1 and S2), `text_backdrops_on` (S3). With both off nothing here changes a plan, a timeline or a frame.
"""
import json
import logging
import os
import time
from typing import Any, Dict, List, Optional, Sequence

log = logging.getLogger(__name__)

PICTURE_TYPES = ("image", "clip", "gallery", "annotated_image")   # the plan types that stand for a picture or footage found for the beat
MAX_LOST_IDS = 12


def _shots(info: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [g for g in (info.get("gallery") or []) if isinstance(g, dict) and g.get("asset")]


def has_media(beat: Dict[str, Any], info: Dict[str, Any]) -> Optional[bool]:
    """None: the beat is not a picture beat. True: the picture (or footage) was found and stored. False: it was not, and the legacy timeline would turn the scene into a title card.
    Mirrors exactly the branches of `timeline.build_timeline` that degrade to a title (image without asset, clip without clip or still, gallery without a shot, annotated_image whose
    prepare step failed)."""
    t = (beat.get("scene") or {}).get("type")
    if t == "image":
        return bool(info.get("asset"))
    if t == "gallery":
        return len(_shots(info)) >= 1
    if t == "clip":
        return bool(info.get("clip_asset") or info.get("asset"))
    if t == "annotated_image":
        el = info.get("element")
        return bool(not info.get("element_failed") and isinstance(el, dict) and el.get("asset"))
    return None


def beat_id(beat: Dict[str, Any], i: int) -> str:
    return str(beat.get("id") or f"s{i + 1}")


def picture_beats(plan: Dict[str, Any], infos: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """[{i, id, type, found}] for every picture beat, in order."""
    out = []
    for i, (beat, info) in enumerate(zip(plan.get("beats") or [], infos)):
        h = has_media(beat, info)
        if h is not None:
            out.append({"i": i, "id": beat_id(beat, i), "type": beat["scene"]["type"], "found": h})
    return out


# ----------------------------------------------------------------------------- S1: the contract
class MediaContractViolation(ValueError):
    """A picture scene reached the timeline with no verified media (and, once S2 is on, nothing repaired it). Raised BEFORE the render fan-out, so no render money is spent on a video that
    would show a bare text card. `violations`: [{i, id, type, code, query, alt}]."""

    def __init__(self, violations: Sequence[Dict[str, Any]]):
        self.violations = list(violations)
        super().__init__("%d picture scene(s) without verified media: %s" % (len(self.violations), "; ".join(
            "%s (%s %r: %s)" % (v["id"], v["type"], v.get("query") or v.get("alt") or "", v["code"]) for v in self.violations[:6])))


def _gone(info: Dict[str, Any], missing: Sequence[str]) -> bool:
    """True when the asset the beat's media names is not in storage any more (a render could only show a placeholder for it)."""
    return bool(missing) and any(k in missing for k in asset_keys(info))


def check(plan: Dict[str, Any], infos: Sequence[Dict[str, Any]], missing: Sequence[str] = ()) -> List[Dict[str, Any]]:
    """Every picture scene that would reach the renderer without a picture: [{i, id, type, code, query, alt}]. `code`: `no_asset` (the search found nothing, or nothing passed the check) or
    `asset_missing` (the beat's media names a file that is not in storage: the render would draw a placeholder). Empty = the contract holds. Pure; reads nothing."""
    missing = set(missing or ())
    out: List[Dict[str, Any]] = []
    for i, (beat, info) in enumerate(zip(plan.get("beats") or [], infos)):
        h = has_media(beat, info)
        if h is None:
            continue
        code = "no_asset" if not h else ("asset_missing" if _gone(info, missing) else "")
        if code:
            p = (beat.get("scene") or {}).get("props") or {}
            out.append({"i": i, "id": beat_id(beat, i), "type": beat["scene"]["type"], "code": code, "query": str(p.get("image_query") or p.get("clip_query") or "")[:80], "alt": str(p.get("alt") or "")[:80]})
    return out


def asset_keys(info: Dict[str, Any]) -> List[str]:
    """Every stored file the beat's media names (picture, clip, gallery shots, an element's picture), once each, in order."""
    keys = [info.get("asset"), info.get("clip_asset")] + [g.get("asset") for g in info.get("gallery") or [] if isinstance(g, dict)]
    el = info.get("element")
    if isinstance(el, dict):
        keys.append(el.get("asset"))
    out: List[str] = []
    for k in keys:
        if isinstance(k, str) and k and k not in out:
            out.append(k)
    return out


def missing_assets(infos: Sequence[Dict[str, Any]], head: Any, own: Optional[str] = None) -> List[str]:
    """The asset keys of the beats that storage no longer has (`head(key)` is None: awsio.head). A key that cannot be asked (any other error) counts as present: the check never blocks on its own failure.
    `own`: the video's own `assets/` folder; a key outside it counts as missing too, because the render only loads files of that folder (render_chunk_handler.make_image_loader,
    make_clip_loader) and would draw an empty scene (W3.2 deploy round 4: a reuse whose stock clips stayed in the first video's folder)."""
    gone: List[str] = []
    seen = set()
    for info in infos:
        for k in asset_keys(info):
            if k in seen:
                continue
            seen.add(k)
            if own and (not k.startswith(own) or ".." in k):
                gone.append(k)
                continue
            try:
                if head(k) is None:
                    gone.append(k)
            except Exception:   # noqa: BLE001
                log.warning("MEDIA_HEAD_FAILED key=%s", k)
    return gone


def repair_counts(rec: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """What the repair did, in the fields of the video's record (nothing when the knob was off)."""
    if not isinstance(rec, dict):
        return {}
    out: Dict[str, Any] = {"mode": "enforce"}
    for k in ("retyped", "merged", "backdropped", "text_backdrops"):
        out[k] = int(rec.get(k) or 0)
    if rec.get("asset_missing"):
        out["asset_missing"] = int(rec["asset_missing"])
    if rec.get("actions"):
        out["actions"] = rec["actions"][:MAX_LOST_IDS]
    return out


def _norm(s: Any) -> str:
    return " ".join(str(s or "").lower().split())


def real_look(plan: Dict[str, Any]) -> bool:
    """True for the footage look (and a plan with no look): the look whose scenes sit on the director's background and may carry a real backdrop. A whiteboard or cartoon video draws its own sheet and has no picture scenes."""
    look = plan.get("look") if isinstance(plan.get("look"), dict) else {}
    return str(look.get("applied") or "real") == "real"


def _fell_back(plan: Dict[str, Any], planned_type: Any) -> bool:
    """A planned scene that became a title card by falling back (any scene type in a real-look video; only the picture types elsewhere)."""
    return planned_type in PICTURE_TYPES or (planned_type not in (None, "title") and real_look(plan))


def mark_fallback_titles(scenes: Sequence[Dict[str, Any]], plan: Dict[str, Any]) -> int:
    """Every scene that is a title although its beat planned something else (a picture that was not found, a map whose place could not be resolved, a collage with unknown photos, ...) is marked to
    carry a real backdrop (`props.backdrop = {"kind": "auto"}`, resolved by engine/backdrop_plan.py): a fallback is a designed text scene over a picture, never a bare card. -> how many."""
    want = {beat_id(b, i): (b.get("scene") or {}).get("type") for i, b in enumerate(plan.get("beats") or [])}
    n = 0
    for sc in scenes:
        if sc.get("type") == "title" and _fell_back(plan, want.get(str(sc.get("id")))) and not (sc.get("props") or {}).get("backdrop"):
            sc["props"] = {**(sc.get("props") or {}), "backdrop": {"kind": "auto"}}
            n += 1
    return n


def check_scenes(scenes: Sequence[Dict[str, Any]], plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The assertion on the BUILT timeline scenes (what the renderer will receive), against the plan the beats came from:
      bare_card    a scene that is a title although its beat planned something else (a picture, a map, ...), carrying no backdrop (the owner's screenshot)
      placeholder  an image, clip or gallery scene with no asset (the renderer could only draw a placeholder)
      alt_text     a spoken scene retyped from a picture scene whose text is the alt or query of a picture beat (it describes a picture instead of saying anything)
    -> [{i, id, type, code, query, alt}] (`i` is the scene index). Pure."""
    want = {beat_id(b, i): (b.get("scene") or {}) for i, b in enumerate(plan.get("beats") or [])}
    out: List[Dict[str, Any]] = []
    for i, sc in enumerate(scenes):
        t, props, sid = sc.get("type"), sc.get("props") or {}, str(sc.get("id"))
        planned = want.get(sid) or {}
        ptype, pprops = planned.get("type"), planned.get("props") or {}
        code = ""
        if t == "title" and _fell_back(plan, ptype) and not props.get("backdrop"):
            code = "bare_card"
        elif t in ("image", "clip") and not props.get("asset"):
            code = "placeholder"
        elif t == "gallery" and not props.get("assets"):
            code = "placeholder"
        elif t == "title" and ptype in PICTURE_TYPES and not sc.get("silent") and _norm(props.get("title")) and _norm(props.get("title")) in {_norm(pprops.get("alt")), _norm(pprops.get("image_query")), _norm(pprops.get("clip_query"))}:
            code = "alt_text"
        if code:
            out.append({"i": i, "id": sid, "type": str(ptype or t), "code": code, "query": str(pprops.get("image_query") or pprops.get("clip_query") or "")[:80], "alt": str(pprops.get("alt") or "")[:80]})
    return out


def enforce(plan: Dict[str, Any], infos: Sequence[Dict[str, Any]], *, missing: Sequence[str] = ()) -> Dict[str, Any]:
    """The pre-render gate (knob `media_invariant_on`). Lists the violations (a picture scene without verified media, or whose file is gone from storage) and REPAIRS each one without a model
    (engine/media_repair.py: a place becomes the map element, else the scene merges with a neighbour's verified still, else it becomes a title over a real backdrop; the narration is never
    dropped), then checks again: only what no repair can fix raises MediaContractViolation (it should not happen: the last repair always works). Returns {plan, infos, record}; the plan and infos
    are COPIES when something was repaired (the plan the timeline step stored is never changed)."""
    gone = set(missing or ())
    infos2 = [_without_gone(x, gone) for x in infos]
    bad = check(plan, infos2)
    rec: Dict[str, Any] = {"checked": len(picture_beats(plan, infos2)), "violations": len(bad), "retyped": 0, "merged": 0, "backdropped": 0, "text_backdrops": 0, "actions": []}
    if gone and any(a is not b for a, b in zip(infos2, infos)):
        rec["asset_missing"] = sum(1 for a, b in zip(infos2, infos) if a is not b)
    if not bad:
        return {"plan": plan, "infos": infos2, "record": rec}
    from . import media_repair

    plan2, infos3, actions = media_repair.repair(plan, infos2, bad)
    left = check(plan2, infos3)
    if left:
        raise MediaContractViolation(left)
    rec["retyped"] = sum(1 for a in actions if a["a"] == "map")
    rec["merged"] = sum(1 for a in actions if a["a"] == "merge")
    rec["backdropped"] = sum(1 for a in actions if a["a"] == "backdrop")
    rec["actions"] = actions[:MAX_LOST_IDS]
    log.warning("MEDIA_REPAIR %s", json.dumps(rec["actions"], separators=(",", ":"))[:900])
    return {"plan": plan2, "infos": infos3, "record": rec}


def _without_gone(info: Dict[str, Any], gone: Sequence[str]) -> Dict[str, Any]:
    """The beat's media with every file that storage no longer has taken out (the same object when nothing was gone): a beat that lost its only picture is then a lost picture like any other."""
    if not _gone(info, gone):
        return info
    out = dict(info)
    if out.get("asset") in gone:
        out["asset"] = None
    if out.get("clip_asset") in gone:
        out["clip_asset"] = None
    if isinstance(out.get("gallery"), list):
        out["gallery"] = [g for g in out["gallery"] if not (isinstance(g, dict) and g.get("asset") in gone)]
    el = out.get("element")
    if isinstance(el, dict) and el.get("asset") in gone:
        out["element"], out["element_failed"] = None, True
    return out


# ----------------------------------------------------------------------------- S0: the numbers
def _search_totals(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Searches made per source, the candidates they returned and the catalog's best scores, summed over the beats' stored traces (`media["search"]`, engine/media_trace.py)."""
    att: Dict[str, int] = {}
    cands: Dict[str, int] = {}
    cat_best: List[float] = []
    verdicts: Dict[str, int] = {}
    total = 0
    for b in plan.get("beats") or []:
        s = (b.get("media") or {}).get("search")
        if not isinstance(s, dict):
            continue
        total += int(s.get("att") or 0)
        for name, v in (s.get("src") or {}).items():
            if not isinstance(v, dict):
                continue
            if name == "review":
                if v.get("out"):
                    verdicts[str(v["out"])] = verdicts.get(str(v["out"]), 0) + 1
                continue
            att[name] = att.get(name, 0) + int(v.get("calls") or 0)
            if "cands" in v:
                cands[name] = cands.get(name, 0) + int(v["cands"])
            if name == "catalog" and isinstance(v.get("best"), (int, float)) and v.get("out") != "hit":
                cat_best.append(round(float(v["best"]), 3))
    return {"att": att, "cands": cands, "searches": total, "catalog_best_of_misses": cat_best[:MAX_LOST_IDS], "review": verdicts}


def stats(plan: Dict[str, Any], infos: Sequence[Dict[str, Any]], *, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The per-video record (S0). `planned`: picture scenes in the plan; `found`: with verified media; `lost`: without (the legacy build shows a title card for each); `retyped`, `merged`,
    `backdropped`, `text_backdrops`: what the repair did (S2/S3, zero before). `extra` is merged in last (the repair's own counts)."""
    pics = picture_beats(plan, infos)
    lost = [p for p in pics if not p["found"]]
    out: Dict[str, Any] = {"v": 1, "beats": len(plan.get("beats") or []), "planned": len(pics), "found": len(pics) - len(lost), "lost": len(lost), "retyped": 0, "merged": 0, "backdropped": 0,
                           "text_backdrops": 0, "lost_ids": [p["id"] for p in lost][:MAX_LOST_IDS], **_search_totals(plan)}
    failed = [beat_id(b, i) for i, (b, inf) in enumerate(zip(plan.get("beats") or [], infos)) if inf.get("element_failed") and has_media(b, inf) is None]
    if failed:   # R430: scenes of an element (a map, a chart, ...) whose prepare step failed and that fell back to a title card: the owner's Silk Road video lost both of its maps and `lost` said 1
        out["elements_failed"] = len(failed)
        out["elements_failed_ids"] = failed[:MAX_LOST_IDS]
    if extra:
        out.update(extra)
    return out


def dumps(rec: Dict[str, Any]) -> str:
    return json.dumps(rec, separators=(",", ":"), sort_keys=True)[:1800]


METRICS = (("planned", "PicturesPlanned"), ("found", "PicturesFound"), ("lost", "PicturesLost"), ("retyped", "PicturesRetyped"), ("merged", "PicturesMerged"),
           ("backdropped", "PicturesBackdropped"))


def emit(rec: Dict[str, Any]) -> None:
    """One CloudWatch metric line (embedded metric format, as costs.emit_metric and voices._emit do: no API call, no permission, no new resource). Namespace videomk/Media
    (videomk/<stage>/Media on a stage with METRIC_STAGE). Never raises."""
    try:
        ns = "videomk/Media" if not os.environ.get("METRIC_STAGE") else "videomk/%s/Media" % os.environ["METRIC_STAGE"]
        print(json.dumps({"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{"Namespace": ns, "Dimensions": [[]], "Metrics": [{"Name": m, "Unit": "Count"} for _, m in METRICS]}]},
                          **{m: int(rec.get(k) or 0) for k, m in METRICS}}))
    except Exception:   # noqa: BLE001 - a metric never fails a video
        pass


def save_to_row(video_id: str, rec: Dict[str, Any], table_name: Optional[str] = None) -> bool:
    """The record on the video row (`media_stats`, a JSON string like `first_video_gate`): the lead reads the fallback rate from it. Best effort, never raises."""
    table = table_name or os.environ.get("VIDEOS_TABLE")
    if not table:   # not a deployed function (a script or a test with no table): nothing to write to
        return False
    try:
        import boto3

        boto3.resource("dynamodb").Table(table).update_item(
            Key={"video_id": video_id}, UpdateExpression="SET media_stats = :m", ExpressionAttributeValues={":m": dumps(rec)})
        return True
    except Exception:   # noqa: BLE001
        log.warning("MEDIA_STATS_NOT_SAVED video=%s", video_id)
        return False


def report(video_id: str, rec: Dict[str, Any], *, rev: int = 1, save: bool = True) -> None:
    """Log line + metric + (first render only) the row. A video with no picture scene still logs (planned 0): a rate needs the videos that had nothing to lose."""
    log.warning("MEDIA_CONTRACT video=%s rev=%s %s", video_id, rev, dumps(rec))   # warning level on purpose: Lambda's root logger drops info, and the line is the source of the rollup
    emit(rec)
    if save and rev == 1:
        save_to_row(video_id, rec)
