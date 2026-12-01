"""GET /users/{user_id}/videos/{video_id}/plan : everything the editor needs, with short-lived signed media URLs."""
import logging
import os
import time
from typing import Any, Dict, List, Optional, Tuple

from common import i18n
from common.http import json_response

from ..scenes import SCENE_TYPES
from .. import awsio, edit_gate, edit_progress, format_options, library as library_mod, plan as plan_mod, scene_posters
from ..audio import PLANNER_SFX
from ..plan import MAX_BEATS
from .editor_common import load_owned_video

STALE_EDIT_S = 45 * 60
POSTER_URL_S = 3600   # the same lifetime as the other signed links of this answer


def _s3_uri_key(uri: str) -> str:
    return uri.split("/", 3)[3] if isinstance(uri, str) and uri.startswith("s3://") and uri.count("/") >= 3 else ""


def _beat_view(plan: Dict[str, Any], beat: Dict[str, Any], pfx: str) -> Dict[str, Any]:
    m = beat.get("media") or {}
    view: Dict[str, Any] = {
        "id": beat["id"], "speaker": beat.get("speaker"), "narration": beat["narration"], "silent": bool(beat.get("silent")), "hold": beat.get("hold"), "scene": beat["scene"], "chapter": beat.get("chapter"), "pick": beat.get("pick"),
        "duration": m.get("duration"), "stale": plan_mod.needs_media(plan, beat),  # true => will be re-synthesised/re-fetched on next render
        "words": edit_gate.beat_words(beat),  # R264: the counter "n of limits.max_words" under the scene's text
    }
    asset = m.get("asset")
    if beat["scene"]["type"] == "gallery":
        view["gallery"] = {"photos": [{"credit": g.get("credit"), "chosen": g.get("chosen"), "url": awsio.presign(g["asset"]) if isinstance(g.get("asset"), str) and g["asset"].startswith(pfx + "assets/") else None}
                                      for g in m.get("gallery") or []], "no_photo": bool(m.get("no_photo"))}
    if beat["scene"]["type"] == "clip":
        clip_key = m.get("clip_asset")
        view["clip"] = {"credit": m.get("credit"), "chosen": m.get("chosen"), "has_clip": bool(clip_key), "segments": m.get("segments") or (1 if clip_key else 0), "queries": plan_mod.clip_queries(beat["scene"]["props"]), "fallback_photo": bool(not clip_key and asset), "no_media": bool(m.get("no_photo"))}
    if beat["scene"]["type"] == "image":
        view["photo"] = {"url": awsio.presign(asset) if isinstance(asset, str) and asset.startswith(pfx + "assets/") else None, "credit": m.get("credit"), "chosen": m.get("chosen"), "no_photo": bool(m.get("no_photo"))}
        try:
            view["candidates"] = awsio.get_json(f"{pfx}assets/cands_{beat['id']}.json").get("candidates", [])[:8]
        except Exception:
            view["candidates"] = []
    return view


def _scene_posters(item: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """R260: (the posters manifest of the video's FINAL render, a summary for the response). A video made before posters existed gets them here, at most MAX_PER_CALL a request (the answer says
    how many are still `pending`, the app asks again); a video with its final file and a complete manifest costs one small read. Never raises: no posters = the kind icons, as before."""
    summary: Dict[str, Any] = {"rev": None, "pending": 0}
    try:
        user_id, video_id, rev = str(item["user_id"]), str(item["video_id"]), item.get("final_rev")
        vkey = _s3_uri_key(item.get("video_uri", ""))
        if rev is None or not vkey.startswith(f"videos/{user_id}/{video_id}/"):
            return None, summary
        rev = int(rev)
        manifest = scene_posters.load_manifest(user_id, video_id)
        if not (manifest and manifest.get("rev") == rev and manifest.get("complete")):
            tl = awsio.get_json(f"{awsio.prefix(video_id)}timeline_r{rev}.json")
            if scene_posters.todo(tl, manifest):
                manifest, _, _ = scene_posters.generate(awsio.presign(vkey, bkt=awsio.bucket(), expires=300), tl, user_id, video_id, rev, manifest,
                                                         max_new=scene_posters.MAX_PER_CALL, budget_s=scene_posters.LAZY_BUDGET_S)
                summary["pending"] = len(scene_posters.todo(tl, manifest))
            elif manifest and manifest.get("rev") != rev:   # nothing changed in the pictures, only the revision number moved on
                manifest = {**manifest, "rev": rev, "complete": True}
        summary["rev"] = manifest.get("rev") if manifest else None
        return manifest, summary
    except Exception:   # noqa: BLE001
        logging.warning("EDITOR_POSTERS_FAILED video=%s", item.get("video_id"), exc_info=True)
        return None, summary


def _seconds(item: Dict[str, Any], plan: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """R264: {now, allowed, plan_max, original, published, rule_on, pricing_on, by} in the engine's speech estimate (the same estimator the length rule uses), from the launcher's limits; None when it cannot be asked."""
    if not os.environ.get("EDIT_PRICING_FN"):
        return None
    try:
        from .. import length
        pfx = awsio.prefix(item["video_id"])
        base_rev = max(int(item.get("edit_paid_rev") or 0), int(item.get("final_rev") or 0), 1)
        published = length.estimate_total(awsio.get_json(f"{pfx}plan_r{base_rev}.json"))
        original = length.estimate_total(awsio.get_json(f"{pfx}plan_r1.json")) if base_rev != 1 else published
        got = edit_gate.call({"edit_op": "limits", "user_id": str(item["user_id"]), "facts": {"now_s": length.estimate_total(plan), "published_s": published, "original_s": original}})
        lim = (got or {}).get("limits")
        if not lim:
            return None
        return {"now": lim["now_s"], "allowed": lim["allowed_s"], "plan_max": lim["plan_max_s"], "original": lim["original_s"], "published": lim["published_s"], "rule_on": lim["rule_on"], "pricing_on": lim["pricing_on"], "by": lim["by"]}
    except Exception:   # noqa: BLE001
        logging.warning("EDITOR_SECONDS_UNAVAILABLE video=%s", item.get("video_id"), exc_info=True)
        return None


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    item, err = load_owned_video(event)
    if err:
        return err
    video_id = item["video_id"]
    pfx = awsio.prefix(video_id)
    plan = awsio.get_json(item["plan_key"])
    if plan.get("legit") is not True:
        return json_response(409, {"message": i18n.t("edit.nothing", i18n.pick_locale(event))})
    if plan.get("kind") == "recording":   # R314: a recording-led video has a spine and layers, not scenes: the scene editor cannot open it (slice 1)
        return json_response(409, {"code": "not_editable", "message": i18n.t("edit.recording", i18n.pick_locale(event))})

    state = item.get("edit_state")
    if state == "RENDERING" and time.time() - float(item.get("edit_started_at") or 0) > STALE_EDIT_S:
        state = "FAILED"  # a render that never reported back must not lock the editor forever
        if item.get("edit_charge") and os.environ.get("EDIT_PRICING_FN"):   # R264: a Publish that was paid for and never reported back returns its credits (once: the row's record is removed by the refund)
            edit_gate.call({"edit_op": "refund", "user_id": str(item["user_id"]), "video_id": video_id, "reason": "failed", "rev": int(item.get("edit_paid_rev") or 0)})

    def signed(uri_attr: str):
        key = _s3_uri_key(item.get(uri_attr, ""))
        return awsio.presign(key, bkt=awsio.bucket()) if key.startswith(f"videos/{item['user_id']}/") else None

    beats: List[Dict[str, Any]] = [_beat_view(plan, b, pfx) for b in plan["beats"]]
    posters, posters_info = _scene_posters(item)
    if posters:
        fold = scene_posters.folder(item["user_id"], video_id)
        sign = lambda k: awsio.presign(k, bkt=awsio.bucket(), expires=POSTER_URL_S)   # noqa: E731
        for v in beats:
            v["poster"] = scene_posters.public_view(posters, v["id"], fold, sign)
    seconds = _seconds(item, plan)   # R264: the live numbers for the counters: the video's seconds now / allowed (null when the stack has no pricing function)
    return json_response(200, {
        "video_id": video_id, "rev": int(item.get("rev", 1)), "status": item.get("status"), "edit_state": state or "READY",
        "edit_mode": item.get("edit_mode"), "edit_error": item.get("edit_error"),
        "progress": edit_progress.view({**item, "edit_state": state}) if state == "RENDERING" else None,   # R276: {phase, scope, changed_only, scenes, done, total, eta_s, late} while the edit renders
        "frame": format_options.frame_of(plan), "title": plan.get("title"), "description": plan.get("description"), "theme": plan.get("theme"), "mood": plan.get("mood"), "captions": plan.get("captions", True),
        "voice": (plan.get("tts") or {}).get("voice", ""), "voices": plan.get("voices") or {}, "beats": beats, "chapters": [b["chapter"] for b in plan["beats"] if b.get("chapter")],
        "final": {"url": signed("video_uri"), "rev": item.get("final_rev")},
        "posters": posters_info,   # {rev: the revision of the final video the pictures come from (null = none), pending: how many are still being made: ask again}
        "preview": {"url": signed("preview_uri"), "rev": item.get("preview_rev")},
        "limits": {"max_beats": MAX_BEATS, "min_words": plan_mod.MIN_BEAT_WORDS, "max_words": plan_mod.MAX_BEAT_WORDS, **({"seconds": seconds} if seconds else {})},   # `seconds`: {now, allowed, plan_max, original, published, rule_on, pricing_on, by}
        "scene_types": list(SCENE_TYPES),
        "music": plan.get("music") or {}, "music_tracks": [{k: t[k] for k in ("id", "title", "description", "energy", "seconds")} for t in library_mod.load_catalog(awsio.get_json)], "sfx": sorted(PLANNER_SFX),
    })
