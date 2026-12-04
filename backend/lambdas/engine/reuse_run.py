"""W3.2 (docs/MAKE_ANOTHER.md): the Plan step of a video made from another finished video (`event.reuse`, written by the launcher, lambdas/video_reuse_api.py).

No planning call. The stored plan of the source video is read, laid out for the new shape or translated (one model call, at most one repair call), checked (the
board geometry; the numbers of the narration; the safety check on the translated words), its stored files become the new video's own, and it is stored as this
video's `plan_r1.json`. The workflow then goes on exactly as for any video: Beats (only what must be made: nothing for a new shape, the speech for a new language),
Timeline, Render, Finalize. `run` takes its outside calls as arguments, so the tests replay recorded answers without AWS or a model.
"""
import json
import logging
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import reuse

MAX_CALLS = 2   # the translation and, when its answer cannot be used or changed a number, ONE repair call. Never more (R182: no retry loops on paid calls)


class Deps:
    """Everything `run` needs from outside (the Plan step passes the real ones)."""

    def __init__(self, *, get_json: Callable[[str], Any], put_json: Callable[[str, Any], None], prefix: Callable[[str], str], io: reuse.Io,
                 frame_dict: Callable[..., Dict[str, Any]], settle_fit: Callable[..., str], needs_media: Callable[[Dict[str, Any], Dict[str, Any]], bool],
                 compose: Any = None, untangle: Any = None, defects: Any = None,
                 complete: Optional[Callable[..., Tuple[str, Dict[str, Any]]]] = None, safety: Optional[Callable[[str], Tuple[bool, float]]] = None,
                 voice_for: Optional[Callable[[str, str, Optional[str], List[str]], str]] = None, lang_name: Callable[[str], str] = lambda c: c,
                 add_cost: Callable[[float], None] = lambda usd: None, now: Callable[[], float] = time.time):
        self.get_json, self.put_json, self.prefix, self.io = get_json, put_json, prefix, io
        self.frame_dict, self.settle_fit, self.needs_media = frame_dict, settle_fit, needs_media
        self.compose, self.untangle, self.defects = compose, untangle, defects
        self.complete, self.safety, self.voice_for, self.lang_name, self.add_cost, self.now = complete, safety, voice_for, lang_name, add_cost, now


def translate(plan: Dict[str, Any], language: str, deps: Deps) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """-> (answer, request, spend {usd, calls, problems}). Raises reuse.Blocked("translation_failed") when no usable answer came in MAX_CALLS calls."""
    assert deps.complete is not None
    req = reuse.translation_request(plan, language)
    spend: Dict[str, Any] = {"usd": 0.0, "calls": 0, "tokens_in": 0, "tokens_out": 0, "problems": []}
    user = reuse.user_message(req, deps.lang_name)
    best: Optional[Dict[str, Any]] = None
    best_problems: List[str] = []
    for attempt in range(MAX_CALLS):
        text, meta = deps.complete(reuse.SYSTEM, user, max_tokens=reuse.max_tokens_for(req), output_format=reuse.SCHEMA, effort="low")
        spend["usd"] += float(meta.get("cost_usd") or 0.0)
        spend["calls"] += 1
        spend["tokens_in"] += int(meta.get("tokens_in") or 0)
        spend["tokens_out"] += int(meta.get("tokens_out") or 0)
        try:
            raw = json.loads(text)
        except (TypeError, ValueError):
            raw = None
        ans, problems = reuse.check_answer(req, raw)
        spend["problems"].append(problems)
        if ans is not None and (best is None or len(problems) < len(best_problems)):
            best, best_problems = ans, problems
        if ans is not None and not any(p.startswith("numbers:") for p in problems):
            break
        if attempt + 1 < MAX_CALLS:   # the repair: the same request, told exactly what was wrong (never a loop)
            fix = ", ".join(p.split(":")[1] for p in problems if p.startswith("numbers:"))
            user = reuse.user_message(req, deps.lang_name) + ("\n\nYour last answer could not be used: return every scene and every screen text." if ans is None else
                                                              f"\n\nYour last answer changed a number in scene(s) {fix}: keep every number of the narration exactly.")
    if best is None:
        raise reuse.Blocked("translation_failed")
    return best, req, spend


def _f(v: Any) -> float:
    try:
        x = float(v or 0)
    except (TypeError, ValueError):
        return 0.0
    return round(x, 1) if x > 0 else 0.0


def _asked_seconds(src: Dict[str, Any]) -> float:
    """The length the first video was made to (its plan's `target_seconds`); 0 when it had none (then neither does the reuse)."""
    x = _f(src.get("target_seconds"))
    return int(x) if x == int(x) else x


def run(event: Dict[str, Any], video_id: str, deps: Deps) -> Dict[str, Any]:
    """-> {"plan", "plan_key", "beat_ids", "attributes", "record", "stats", "spend"} or {"blocked": reason} (nothing stored) or {"rejected": reason} (the safety check)."""
    r = event.get("reuse") or {}
    kind, src_id = str(r.get("kind") or ""), str(r.get("from") or "")
    src_prefix, dst_prefix = deps.prefix(src_id), deps.prefix(video_id)
    src_key = str(r.get("plan_key") or "")
    if kind not in ("shape", "language") or not src_id or src_id == video_id or not src_key.startswith(src_prefix) or ".." in src_key:
        return {"blocked": "bad_request"}
    try:
        src = deps.get_json(src_key)
    except Exception:   # noqa: BLE001 - the source's working files are gone (deleted, cleared): nothing to reuse
        return {"blocked": "expired"}
    stats: Dict[str, Any] = {"kind": kind}
    spend: Dict[str, Any] = {"usd": 0.0, "calls": 0}
    try:
        if kind == "shape":
            plan, st = reuse.relayout(src, str(r.get("aspect") or ""), frame_dict=deps.frame_dict, settle_fit=deps.settle_fit,
                                      compose=deps.compose, untangle=deps.untangle, defects=deps.defects)
            to = plan["frame"]["aspect"]
        else:
            language = str(r.get("language") or "")
            why = reuse.language_blockers(src, language)
            if why:
                raise reuse.Blocked(why[0])
            ans, req, spend = translate(src, language, deps)
            if spend["usd"] > 0:
                deps.add_cost(spend["usd"])
            region = src.get("region")
            plan, st = reuse.apply_translation(src, req, ans, language, voice_for=lambda v, taken: deps.voice_for(v, language, region, taken) if deps.voice_for else v)
            to = language
            if deps.safety is not None:   # the same safety gate as any request, on the words the new video will say and show
                words = " ".join([plan.get("title") or ""] + [str(b.get("narration") or "") for b in plan.get("beats") or []]
                                 + [t for b in plan.get("beats") or [] for t in reuse.scene_texts(b.get("scene") or {}).values()])
                blocked, usd = deps.safety(words)
                if usd > 0:
                    deps.add_cost(usd)
                    spend["safety_usd"] = round(usd, 6)
                if blocked:
                    return {"rejected": "safety"}
    except reuse.Blocked as e:
        return {"blocked": e.reason}
    stats.update(st)
    plan, moved = reuse.move(plan, src_prefix, dst_prefix, deps.io)
    stats.update({k: moved[k] for k in ("copied", "clips_copied", "missing")}, refresh=moved["refresh"])
    src_seconds = round(sum(float((b.get("media") or {}).get("duration") or 0) for b in src.get("beats") or []), 1)
    asked = _asked_seconds(src)
    plan["reuse"] = {"from": src_id, "kind": kind, "to": to, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(deps.now())), "src_seconds": src_seconds,
                     **({"target_seconds": asked} if asked else {}), **({"src_duration": _f(r.get("seconds"))} if _f(r.get("seconds")) else {})}
    # The length: the first video's ASKED length, so the timeline holds and paces the scenes exactly as it did for the first video (deploy round 4: the reuse plan carried
    # none and a 30.4 s video came back 26.3 s). The speech itself is never cut in a reuse (timeline_handler: no `fit_speech` for a plan with `reuse`): a new shape has
    # the first video's speech, already fitted; a translation keeps every sentence. The measured length of the first video (`src_duration`) is kept for the record.
    plan["target_seconds"] = asked
    plan.pop("delivery", None)
    rec = reuse.record(kind, src_date=str(r.get("src_date") or ""), to=to, stats={**stats, **({"numbers_changed": stats.get("numbers_changed", 0)})}, src_record=src.get("delivery"))
    plan["delivery"] = rec
    key = dst_prefix + "plan_r1.json"
    deps.put_json(key, plan)
    return {"plan": plan, "plan_key": key, "beat_ids": reuse.beats_to_make(plan, deps.needs_media), "record": rec, "stats": stats, "spend": spend}


def real_deps(video_id: str) -> Deps:
    """The Lambda's own calls."""
    import boto3
    from botocore.exceptions import ClientError

    from common import intake, lang_names, model_roles, safety  # noqa: F401
    from common import vidup
    from . import awsio, costs, format_options, llm, plan as plan_mod, voices, whiteboard_policy
    from .whiteboard import score

    s3 = boto3.client("s3")

    def copy_object(src: str, dst: str, working: bool = False) -> None:
        """Inside the video bucket only. A stock clip's copy is a working file like the original (`retention=working`: the bucket deletes it after 7 days); every other
        file is copied without tags (no expiry: it lives as long as the new video). Writing a tag needs `s3:PutObjectTagging`, which the plan function is granted from the
        stack of 4 Dec 2026 (engine_v2.py); on a stack without it the clip is copied untagged (kept until the video is deleted) rather than lost."""
        kw = dict(Bucket=awsio.bucket(), Key=dst, CopySource={"Bucket": awsio.bucket(), "Key": src}, MetadataDirective="COPY", TaggingDirective="REPLACE")
        if working:
            try:
                s3.copy_object(**kw, Tagging=awsio.WORKING_TAG)
                return
            except ClientError as e:
                if (e.response.get("Error") or {}).get("Code") not in ("AccessDenied", "AccessDeniedException"):
                    raise
                logging.warning("REUSE_CLIP_COPY_UNTAGGED key=%s (no s3:PutObjectTagging: the copy is kept until the video is deleted)", dst)
        s3.copy_object(**kw)

    def complete(system: str, user: str, **kw: Any) -> Tuple[str, Dict[str, Any]]:
        return llm.complete(system, user, **kw)

    def check(text: str) -> Tuple[bool, float]:
        if not safety.enabled():
            return False, 0.0
        chk = intake.check(text[:12000], options={}, attempts=1, scope="safety")
        return bool(chk.block), float(chk.cost_usd or 0.0)

    def voice_for(v: str, language: str, region: Optional[str], taken: List[str]) -> str:
        return voices.safe_voice(v, language, region, taken)

    return Deps(get_json=awsio.get_json, put_json=awsio.put_json, prefix=awsio.prefix, io=reuse.Io(awsio.head, copy_object),
                frame_dict=format_options.frame_dict, settle_fit=vidup.settle_fit, needs_media=plan_mod.needs_media,
                compose=whiteboard_policy.compose, untangle=whiteboard_policy.untangle, defects=score.defects,
                complete=complete, safety=check, voice_for=voice_for, lang_name=lambda c: lang_names.ENGLISH_NAME.get(c, c),
                add_cost=lambda usd: costs.add_cost(video_id, usd, part="reuse"))
