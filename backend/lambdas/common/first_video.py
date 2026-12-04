"""The first-video experience, server side (R196 first slice, docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md). Deterministic: no model call, no new prompt text.

ONE switch: FIRST_VIDEO_POLICY=1 on the stack (stages / `-c firstVideoPolicy=1`; QA only, production unchanged). Off, nothing in this module changes anything and nothing here is read.

  enabled()                    the switch
  starters(loc)                the 5 vetted starter ideas (common/first_video_starters.json), localized, for capabilities
  capabilities(user, loc, ...) the `first_video` block of GET .../capabilities: starters, the policy the server applies, whether THIS account is still eligible, the budget state
  decide(...)                  the launcher's one hook: is this a person's FIRST video (or the one-tap SECOND, `from_video`)? Settles its options (length, look, no web research,
                               no treatment), stamps `first_video` / `fv_followup`. Returns the decision or None (everything else is untouched)
  engine_options(options)      after the launcher settled the treatment: no treatment for these videos
  followup_body(user, body)    `from_video`: the previous video's idea again in the other look (sketch <-> real footage), no new questions, idempotent
  budget_*                     the SEPARATE first-video budget (credits a day, knob `first_video_daily_budget`, own counter `fvbudget`; the global free budget is not touched)

What a first video is: the person has no other video that is making or finished (a FAILED, cancelled or rejected one does not count, so "Try again" and a new request after a
failure are still first videos). It is settled once, at creation, and travels with the video in its options (so Try again keeps it).
"""
import json
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from botocore.exceptions import ClientError

from common import free_grants, i18n, looks, plans

logger = logging.getLogger(__name__)

FIRST_MINUTES = 0.5   # 30 seconds
FIRST_MAX_MINUTES = 0.75   # 45 s, the Free first-video cap (plans.FREE_POLICY_MAX_SECONDS): a longer chosen length is a normal video, not a first-video case
CHOICE_KEYS = ("look", "cast", "extras", "ingredients", "sketch_style")   # the chosen video look (look_choice.parse): choosing it is choosing a normal video (R214; docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md)
FIRST_LOOK = "whiteboard"
OTHER_LOOK = "real"
COUNTS = ("COMPLETE", "STARTED_PROCESSING", "PLOT_CREATION", "ASSETS_CREATION")   # a video in one of these states makes the next one "not first" (the same states recovery.MAKING + COMPLETE)
ID_RE = re.compile(r"^[0-9a-fA-F-]{8,64}$")
BUDGET_KEY = "fvbudget"
_STARTERS: Dict[str, Any] = {}


def enabled() -> bool:
    return os.environ.get("FIRST_VIDEO_POLICY", "0") == "1"


# ----------------------------------------------------------------------------- the starter ideas
def _load() -> Dict[str, Any]:
    if not _STARTERS:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "first_video_starters.json"), encoding="utf-8") as fh:
            _STARTERS.update(json.load(fh))
    return _STARTERS


def starters(loc: Optional[str] = None) -> List[Dict[str, Any]]:
    """The starter ideas in the person's language (en or es; anything else is English): [{id, title, prompt, look, tag, second_look, second_tag}].
    Korean and Japanese (4 Dec 2026): the tags follow the app language, but the titles and prompts stay English until the ko/ja prompts are vetted
    (docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md) AND Korean and Japanese narration is enabled: a Korean prompt on a stage without Korean narration would be refused."""
    lang = "es" if loc == "es" else "en"
    tag_lang = loc if loc in ("es", "ko", "ja") else "en"
    out = []
    for s in _load()["starters"]:
        look = s.get("look") or FIRST_LOOK
        other = OTHER_LOOK if look == FIRST_LOOK else FIRST_LOOK
        out.append({"id": s["id"], "title": s["title"].get(lang) or s["title"]["en"], "prompt": s["prompt"].get(lang) or s["prompt"]["en"], "look": look, "tag": i18n.t(f"plan.fv.tag.{look}", tag_lang),
                    "second_look": other, "second_tag": i18n.t(f"plan.fv.tag.{other}", tag_lang)})
    return out


def starter_ids() -> List[str]:
    return [s["id"] for s in _load()["starters"]]


def starter_for_prompt(prompt: Any) -> Optional[str]:
    """The id of the starter whose text this request is (any of its languages), else None. Used for statistics only: a typed or spoken idea is a first video too."""
    text = " ".join(str(prompt or "").split())
    for s in _load()["starters"]:
        if text in s["prompt"].values():
            return s["id"]
    return None


# ----------------------------------------------------------------------------- is this the first video?
def _videos_table():
    return free_grants.ddb().Table(os.environ.get("VIDEOS_TABLE", "Videos"))


def has_other_video(user: str, exclude: Optional[str] = None, *, query: Any = None) -> bool:
    """Does this person have a video that is making or finished (other than `exclude`)? Reads the owner's rows through GSI_UserVideos, at most 5 pages. A read failure answers True:
    "not first" is the safe side (the normal rules apply and the first-video budget is not used). `query` is for tests: query(user) -> iterable of item dicts."""
    try:
        if query is not None:
            return any(i.get("video_id") != exclude and i.get("status") in COUNTS for i in query(user))
        kwargs: Dict[str, Any] = {"IndexName": "GSI_UserVideos", "KeyConditionExpression": "user_id = :u", "ExpressionAttributeValues": {":u": user},
                                  "ProjectionExpression": "video_id, #s", "ExpressionAttributeNames": {"#s": "status"}}
        for _ in range(5):
            res = _videos_table().query(**kwargs)
            if any(i.get("video_id") != exclude and i.get("status") in COUNTS for i in res.get("Items", [])):
                return True
            if not res.get("LastEvaluatedKey"):
                return False
            kwargs["ExclusiveStartKey"] = res["LastEvaluatedKey"]
        return True
    except Exception:   # noqa: BLE001
        logger.exception("FIRST_VIDEO_LOOKUP_FAILED user=%s", user)
        return True


def is_first(user: str, exclude: Optional[str] = None, *, query: Any = None) -> bool:
    return not has_other_video(user, exclude, query=query)


# ----------------------------------------------------------------------------- the separate first-video budget
def _day(now: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(now))


def budget_limit(cfg: Dict[str, Any]) -> int:
    return int(cfg.get("first_video_daily_budget", plans.KNOBS["first_video_daily_budget"][0]))


def budget_take(n: int, cfg: Dict[str, Any], now: Optional[float] = None) -> bool:
    """Take n free credits out of TODAY's first-video budget (all accounts, UTC day). False: it cannot cover them, nothing is taken."""
    now = time.time() if now is None else now
    if n <= 0:
        return True
    limit = budget_limit(cfg)
    return limit > 0 and free_grants._count(BUDGET_KEY, _day(now), now, limit=limit, n=n, keep_days=400)


def budget_return(n: int, now: Optional[float] = None) -> None:
    now = time.time() if now is None else now
    if n <= 0:
        return
    try:
        free_grants.usage_table().update_item(Key={"user_id": BUDGET_KEY, "day": _day(now)}, UpdateExpression="ADD #c :neg", ConditionExpression="#c >= :n",
                                              ExpressionAttributeNames={"#c": "count"}, ExpressionAttributeValues={":neg": -n, ":n": n})
    except ClientError:
        pass


def budget_state(cfg: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    limit = budget_limit(cfg)
    spent = free_grants._read(BUDGET_KEY, _day(now)) if limit > 0 else 0
    return {"limit_credits": limit, "spent_credits": spent, "paused": spent >= limit}


def refused_response(loc: str, cfg: Dict[str, Any], gate_plan: str) -> Dict[str, Any]:
    """The 429 when today's first-video budget is spent: plain words, a stable code, logged and counted for the admin console (usage table item `fstat`, field `fv_budget_refused`; metric FirstVideoBudgetRefused)."""
    from common.http import json_response
    now = time.time()
    logger.warning("FIRST_VIDEO_BUDGET_SPENT")
    free_grants.emit("FirstVideoBudgetRefused")
    free_grants.stat("fv_budget_refused", now)
    return json_response(429, {"code": "first_video_budget_spent", "message": i18n.t("plan.fv.budget_spent", loc), "plan": gate_plan, "can_upgrade": plans.PURCHASES_LIVE,
                               "resumes_at": free_grants.budget_state(cfg, now)["resumes_at"]}, {"Retry-After": "3600"})


# ----------------------------------------------------------------------------- the capabilities block
def capabilities(user: str, loc: str, *, platform: str = "web", federated: bool = False, cfg: Optional[Dict[str, Any]] = None, query: Any = None) -> Dict[str, Any]:
    """`first_video` in GET .../capabilities (only where the policy is on): what the apps show before the first Create. Read only."""
    cfg = plans.config() if cfg is None else cfg
    eligible = is_first(user, query=query)
    web_blocked = platform == "web" and not federated and not cfg.get("free_web")
    out: Dict[str, Any] = {
        "enabled": True, "eligible": bool(eligible), "allowed_here": bool(eligible and not web_blocked),
        "policy": {"length_minutes": FIRST_MINUTES, "look": FIRST_LOOK, "aspect": {"phone": "9:16", "web": "16:9"}, "questions": False, "free_max_seconds": plans.FREE_POLICY_MAX_SECONDS if plans.enabled() else None},
        "starters": starters(loc),
        "second_video": {"param": "from_video", "looks": [FIRST_LOOK, OTHER_LOOK], "note": i18n.t("plan.fv.second_note", loc)},
    }
    if plans.enabled():
        try:
            out["budget"] = {k: v for k, v in budget_state(cfg).items() if k in ("paused",)}
        except Exception:   # noqa: BLE001 - a read failure never stops the creation options
            logger.exception("FIRST_VIDEO_BUDGET_READ_FAILED")
    return out


# ----------------------------------------------------------------------------- the launcher's hook
class FollowupError(Exception):
    def __init__(self, status: int, code: str, key: str):
        super().__init__(code)
        self.status, self.code, self.key = status, code, key


def followup_body(user: str, body: Dict[str, Any], *, table: Any = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """`from_video`: the SECOND video, one tap: the same idea as the person's finished video, in the other look (sketch <-> real footage; `style` in the body overrides). The idea (prompt, length,
    shape, language) is read from the stored request, so there is no new description, no questions and no brief call. Returns (the body the launcher goes on with, {"source": id, "style": look}).
    Idempotent: without a `client_request_id` of its own the video id is derived from (source video, look), so a second tap returns the video already started. Raises FollowupError."""
    src_id = body.get("from_video")
    if not isinstance(src_id, str) or not ID_RE.match(src_id):
        raise FollowupError(400, "bad_request", "plan.fv.followup_bad")
    item = (table or _videos_table()).get_item(Key={"video_id": src_id}).get("Item")
    if not item or str(item.get("user_id") or "") != user:   # another person's video is simply not found
        raise FollowupError(404, "not_found", "plan.fv.followup_missing")
    if str(item.get("status") or "") != "COMPLETE":
        raise FollowupError(409, "not_finished", "plan.fv.followup_not_ready")
    try:
        opts = json.loads(item.get("request_json") or "{}").get("options") or {}
    except ValueError:
        opts = {}
    prev_look = opts.get("style") or ("whiteboard" if (item.get("look") or {}).get("look") == "whiteboard" else "auto")
    style = body.get("style") if body.get("style") in ("real", "whiteboard", "cartoon") else (OTHER_LOOK if prev_look == FIRST_LOOK else FIRST_LOOK)
    out: Dict[str, Any] = {"prompt": str(item.get("prompt") or ""), "style": style}
    for k in ("target_minutes", "aspect", "platform", "language", "resolution", "captions", "theme"):   # the shape of the first video; the body's own value wins
        if body.get(k) is not None:
            out[k] = body[k]
        elif opts.get(k) is not None:
            out[k] = opts[k]
    if isinstance(opts.get("brief"), dict):
        out["brief"] = opts["brief"]
    crid = body.get("client_request_id")
    out["client_request_id"] = crid if isinstance(crid, str) and 8 <= len(crid) <= 64 else f"fv2-{src_id}-{style}"[:64]
    return out, {"source": src_id, "style": style, "first_budget": item.get("first_video") is True}   # a second video made from a FIRST video draws on the first-video budget too (R196 follow-up, owner/lead 29 Nov)


def plain_first_request(options: Dict[str, Any], media_count: int = 0) -> bool:
    """THE one question 'is this request the plain default first video?', asked at launch (`decide`) and by the brief endpoint (no questions on a first video). The answer is settled once, at
    creation: it travels with the video as `first_video` in its options and on its row, and every later stage (Plan step gate, no web research, Finalize gate, the budget, Try again) reads
    THAT, never asks again. False (a normal video: no gate, no web-research suppression, no first-video budget) when the request carries photos, clips or a deck, an explicit
    `look` / `cast` / `extras` choice, or a length above 45 s."""
    if media_count or options.get("deck") or options.get("media") or options.get("library_media") or options.get("video_assets") or options.get("prepare_media"):
        return False
    if any(options.get(k) for k in CHOICE_KEYS):
        return False
    m = options.get("target_minutes")
    return m is None or float(m) <= FIRST_MAX_MINUTES + 1e-9


def _experimental_looks() -> List[str]:
    from common import experimental
    return experimental.looks()


def _refuses_first_look(prompt: str) -> bool:
    """Slice 2 of docs/AI_FLOW_REDESIGN.md (knob `creative_brief_on`; False without it): the words refuse hand-drawn boards ("no whiteboard please"), so the first video is not given that look."""
    from common import creative_brief
    return creative_brief.enabled() and creative_brief.refuses(prompt, "board_scenes")


def decide(user: str, video_id: str, prompt: str, options: Dict[str, Any], *, followup: Optional[Dict[str, Any]] = None, query: Any = None) -> Optional[Dict[str, Any]]:
    """The one hook in the launcher. Returns None (nothing changes) or the decision {"kind": "first" | "second", "starter": id | None}, having settled `options` in place:
    the length (30 s unless the person chose one), the sketch look (unless the person or the words ask for another look), no web research, and the stamps `first_video` / `fv_followup`.
    A request with photos, clips, a deck, its own look choice (`look`, `cast`, `extras`) or a length above 45 s is not a first-video case (`plain_first_request`; own media adds failure modes,
    the gate's limits are those of a 30 s sketch; the design leaves them out of the first run)."""
    if not enabled():
        return None
    if followup:
        options["fv_followup"] = followup["source"]
        if followup.get("first_budget"):
            options["fv_first_budget"] = True   # kept in the stored request: Try again charges the same budget
        kind = "second"
    else:
        if not plain_first_request(options):
            return None
        if not is_first(user, exclude=video_id, query=query):
            return None
        options["first_video"] = True
        kind = "first"
        if options.get("target_minutes") is None:
            options["target_minutes"] = FIRST_MINUTES
        if "style" not in options and "look" not in options and not looks.wishes(prompt) and not _refuses_first_look(prompt) and looks.flags().get("whiteboard") and FIRST_LOOK not in _experimental_looks():   # R278: the product never picks an experimental look for the person
            options["style"] = FIRST_LOOK
            options["fv_look"] = FIRST_LOOK   # R493: the policy chose it (engine/art_direction.asked: by "auto", policy "first_video"; the delivery record says it as delivered, not as asked)
    options["no_web_research"] = True
    return {"kind": kind, "starter": starter_for_prompt(prompt), "first_budget": kind == "first" or options.get("fv_first_budget") is True}


def engine_options(options: Dict[str, Any]) -> None:
    """After the launcher settled the treatment: a first (or second) video never writes a treatment (S1a is unproven and adds time and cost)."""
    options.pop("treatment", None)


def record(decision: Dict[str, Any]) -> Dict[str, Any]:
    """What the video row keeps (`first_video: true`; the one-tap second video keeps `fv_followup` through its request instead)."""
    out: Dict[str, Any] = {}
    if decision["kind"] == "first":
        out["first_video"] = True
        if decision.get("starter"):
            out["fv_starter"] = decision["starter"]
    else:
        out["fv_second"] = True
    return out


def uses_first_budget(decision: Optional[Dict[str, Any]] = None, options: Optional[Dict[str, Any]] = None) -> bool:
    """Do this video's free credits come out of the first-video budget? A first video, and the one-tap second video made from a first video (not one made from any later video)."""
    if decision is not None:
        return bool(decision.get("first_budget"))
    return bool(options and (options.get("first_video") is True or options.get("fv_first_budget") is True))


def web_context(ctx: Dict[str, Any]) -> Dict[str, Any]:
    """The wallet's context for a FIRST video: on the web, a verified Google or Apple account may spend its free credit (no device proof exists in a browser; the allowance itself was
    granted by free_grants.web_first_ok). Anything else is returned as it is."""
    if enabled() and ctx.get("platform") == "web" and ctx.get("federated"):
        return {**ctx, "fv_web": True}
    return ctx
