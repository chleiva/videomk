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
