"""The Making status: what the apps show while a video is being built (docs/CREATE_API.md "Making status", docs/DESIGN_BAR_2026.md section 3 item 3).

Where each part comes from (nothing here calls a model, nothing is estimated):
  * the plan step writes a compact MANIFEST of the planned scenes on the video record (`making_plan`): per scene its kind, a short subject and the first sentence of its narration;
  * every beat of the pictures-and-voice step adds its id to `making_done` when its voice and its picture are stored, and to `making_thumbs` when a small picture of the scene
    was stored at generation/v2/<video>/thumbs/<beat>.jpg (engine/making_progress.py). Both are DynamoDB sets that only grow, so the counter can never go down during a run;
  * the last step sets `making_step = "finish"` when it starts stitching, and removes all of this when the video is complete.

`shape()` turns the record into the `making` object of the API. It is pure: the route passes a `sign` function that turns a thumbnail key into a short-lived URL.
"""
import json
import os
import re
import time
from typing import Any, Callable, Dict, List, Optional

from . import i18n

ATTR_PLAN, ATTR_DONE, ATTR_THUMBS, ATTR_STEP = "making_plan", "making_done", "making_thumbs", "making_step"
# R259 (docs/ETA_CALCULATOR_2026-11-30.md): the stamps the live time-left reads, written next to the progress above (engine/making_progress.py), removed with it when the video is complete.
# Epoch seconds, except the render counters: p0 the plan step began, p1 the plan was stored (the scenes begin), last the latest scene finished, rn the render chunks in all,
# rd the chunks finished (a set of their numbers: it only grows), rt when the latest chunk finished, f0 the last step began (stitching).
ATTR_P0, ATTR_P1, ATTR_LAST, ATTR_RN, ATTR_RD, ATTR_RT, ATTR_F0 = "making_p0", "making_p1", "making_last", "making_rn", "making_rd", "making_rt", "making_f0"
ATTR_RS = "making_rs"   # R264 (staged cancel, common/stage_cancel.py): the render chunks whose function has STARTED (a set that only grows); a chunk is due when it starts, `rd` says when it ended
STAMPS = (ATTR_P0, ATTR_P1, ATTR_LAST, ATTR_RN, ATTR_RD, ATTR_RT, ATTR_F0, ATTR_RS)
ATTRS = (ATTR_PLAN, ATTR_DONE, ATTR_THUMBS, ATTR_STEP) + STAMPS
STEP_FINISH = "finish"
MAKING_STATUS = "ASSETS_CREATION"   # the record's status from the moment the plan exists until the video is complete (the only state in which progress is written)
# a video in one of these states has no Making status: nothing is planned yet, or nothing is being made any more
NOT_MAKING = ("", "STARTED_PROCESSING", "PLOT_CREATION", "COMPLETE", "COMPLETED", "FAILED", "REJECTED", "CANCELLED")

THUMB_URL_SECONDS = int(os.environ.get("MAKING_THUMB_URL_SECONDS", "600"))   # the apps poll every few seconds and get fresh URLs each time
MAX_LINE_WORDS = 8          # the live line: one short plain sentence
MAX_SUBJECT_WORDS, MAX_SUBJECT_CHARS = 5, 40
MAX_NARRATION_CHARS = 180
MAX_SCENES = 500            # R241: was 200; a bound, not a feature (12 minutes is about 50 scenes; 500 photos can make up to 500 scenes; at about 250 bytes a scene it is 125 KB of the video row, which holds 400 KB)

_BEAT_ID = re.compile(r"^[0-9A-Za-z]{1,32}$")
_VIDEO_ID = re.compile(r"^[0-9A-Za-z-]{1,64}$")
_SENTENCE_END = re.compile(r"([.!?…]+[\"'”’»)\]]*)\s+(?=[\"'“‘«(\[¿¡]*[A-ZÁÉÍÓÚÑÜ0-9])")
_ES_MARKS = re.compile(r"[áéíóúñü¿¡]|\b(?:de|del|la|las|el|los|en|con|un|una|y|para|por|su|sus|al)\b|\w{3,}(?:ando|iendo)\b", re.IGNORECASE)

OWN_PHOTO_SCENES = ("photo_collage", "photo_frame", "photo_chapter")


# ----------------------------------------------------------------------------- text helpers
def _clean(text: Any) -> str:
    return " ".join(str(text or "").split())


def first_sentence(text: Any, max_chars: int = MAX_NARRATION_CHARS) -> str:
    """The first sentence of a narration, whole. A fragment that is not a sentence on its own ("Dr.", "No.") is joined with what follows; a very long one is cut at a word with an ellipsis."""
    s = _clean(text)
    if not s:
        return ""
    out = s
    for m in _SENTENCE_END.finditer(s):
        cand = s[: m.end(1)]
        if len(cand.split()) >= 2 and len(cand) >= 8:
            out = cand
            break
    if len(out) <= max_chars:
        return out
    cut = out[: max_chars - 1].rsplit(" ", 1)[0].rstrip(",;:—-")
    return cut + "…"


def _subject(text: Any) -> str:
    """A subject short enough for the live line, or '' (the generic line is used instead; a phrase is never cut in the middle)."""
    s = _clean(text).strip(" .,:;")
    if not s or len(s) > MAX_SUBJECT_CHARS or len(s.split()) > MAX_SUBJECT_WORDS or any(c in s for c in "{}<>\n"):
        return ""
    return s


def looks_spanish(text: str) -> bool:
    return bool(_ES_MARKS.search(text or ""))


# ----------------------------------------------------------------------------- the manifest (written once, by the plan step)
def _kind(scene: Dict[str, Any]) -> str:
    typ, props = str(scene.get("type") or ""), scene.get("props") or {}
    if typ == "slide":
        return "slide"
    if props.get("photo") or props.get("photos") or typ in OWN_PHOTO_SCENES:
        return "own"
    if typ == "clip":
        return "clip"
    if typ in ("image", "gallery"):
        return "image"
    return "words"


def manifest(plan: Dict[str, Any]) -> str:
    """The planned scenes as compact JSON for the video record: {"v":1,"lang":"en","scenes":[{"id","k","q"?,"t"?,"n"?}]}.
    k: clip | image | own (the person's photos) | slide | words (a scene drawn by the engine); q: what the stock search looks for; t: the scene's own title;
    n: the first sentence of the narration. About 250 bytes per scene."""
    scenes: List[Dict[str, str]] = []
    for b in (plan.get("beats") or [])[:MAX_SCENES]:
        scene = b.get("scene") or {}
        props = scene.get("props") or {}
        k = _kind(scene)
        row: Dict[str, str] = {"id": str(b.get("id") or ""), "k": k}
        if k == "clip":
            qs = [q for q in (props.get("clip_queries") or []) if isinstance(q, str)]
            q = _subject(props.get("clip_query")) or _subject(qs[0] if qs else "") or _subject(props.get("alt"))
        elif k == "image":
            qs = [q for q in (props.get("image_queries") or []) if isinstance(q, str)]
            q = _subject(props.get("image_query")) or _subject(qs[0] if qs else "") or _subject(props.get("alt"))
        else:
            q = ""
        t = (_subject(props.get("title")) or _subject(props.get("heading"))) if k == "words" else ""
        n = first_sentence(b.get("narration"))
        if q:
            row["q"] = q
        if t:
            row["t"] = t
        if n:
            row["n"] = n
        scenes.append(row)
    return json.dumps({"v": 1, "lang": str(plan.get("language") or "en")[:5], "scenes": scenes}, ensure_ascii=False, separators=(",", ":"))


def _load(raw: Any) -> Optional[Dict[str, Any]]:
    try:
        m = json.loads(raw) if isinstance(raw, str) else None
    except ValueError:
        return None
    if not isinstance(m, dict) or not isinstance(m.get("scenes"), list) or not m["scenes"]:
        return None
    m["scenes"] = [s for s in m["scenes"][:MAX_SCENES] if isinstance(s, dict)]
    return m if m["scenes"] else None


# ----------------------------------------------------------------------------- the thumbnail of a scene
def thumb_key(video_id: str, beat_id: str) -> Optional[str]:
    """Where a scene's small picture lives: inside the video's own working folder, under thumbs/. None for an id that is not an id (a key is never built from odd input)."""
    if not (_VIDEO_ID.match(str(video_id or "")) and _BEAT_ID.match(str(beat_id or ""))):
        return None
    return f"generation/v2/{video_id}/thumbs/{beat_id}.jpg"


_signer_client = None


def presign_thumb(key: str) -> Optional[str]:
    """A short-lived GET URL for one thumbnail, signed with the calling function's own role (which may read generation/v2/*/thumbs/* and nothing else of the working files)."""
    global _signer_client
    bucket = os.environ.get("ASSETS_BUCKET", "")
    if not bucket or "/thumbs/" not in key or ".." in key or not key.startswith("generation/v2/"):
        return None
    try:
        if _signer_client is None:
            import boto3
            from botocore.config import Config

            _signer_client = boto3.client("s3", region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1",
                                          config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
        return _signer_client.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key, "ResponseContentType": "image/jpeg"}, ExpiresIn=THUMB_URL_SECONDS)
    except Exception:   # noqa: BLE001 - a thumbnail is never worth a failed status call
        return None


# ----------------------------------------------------------------------------- the live line
def _line(key: str, locale: str, **params: Any) -> str:
    return i18n.t(f"making.line.{key}", locale, **params)


def live_line(scene: Optional[Dict[str, Any]], video_lang: str, locale: str, *, all_done: bool = False, step: str = "") -> str:
    """One short plain sentence in the app's language for what is really happening now. The scene's subject is named only when it is written in that language
    (stock searches are worded in English, titles in the video's language); otherwise the plain sentence without it. Never more than MAX_LINE_WORDS words."""
    loc = i18n.normalize(locale) or i18n.DEFAULT
    if step == STEP_FINISH:
        return _line("finish", loc)
    if all_done or not scene:
        return _line("assemble", loc)
    k = str(scene.get("k") or "words")
    if k == "own":
        return _line("own", loc)
    if k == "slide":
        return _line("slide", loc)
    if k in ("clip", "image"):
        q = _subject(scene.get("q"))
        q_lang = "es" if looks_spanish(q) else "en"
        if q and q_lang == loc:
            text = _line(f"{k}_of", loc, subject=q)
            if len(text.split()) <= MAX_LINE_WORDS:
                return text
        return _line(k, loc)
    t = _subject(scene.get("t"))
    if t and (i18n.normalize(video_lang) or "") == loc:
        text = _line("words_of", loc, subject=t)
        if len(text.split()) <= MAX_LINE_WORDS:
            return text
    return _line("words", loc)


# ----------------------------------------------------------------------------- the API object
def _ids(value: Any) -> set:
    return {str(x) for x in value} if isinstance(value, (set, frozenset, list, tuple)) else set()


def shape(item: Dict[str, Any], locale: str, sign: Optional[Callable[[str], Optional[str]]] = None) -> Optional[Dict[str, Any]]:
    """The `making` object for a video record, or None when there is nothing honest to say (no plan yet, or the video is not being made).

    scene_total   the planned scenes
    scene_done    scenes whose voice and picture are stored (counted from a set that only grows: it never goes down during a run)
    live_line     what is happening now, in `locale`
    narration_line  the first sentence of the scene being worked on (the first scene not yet done); once every scene is done, of the opening scene
    scenes        [{index, done, thumb_url?}] in story order; thumb_url only for a scene whose small picture exists
    """
    try:
        if str(item.get("status") or "").upper() in NOT_MAKING:
            return None
        m = _load(item.get(ATTR_PLAN))
        if not m:
            return None
        video_id = str(item.get("video_id") or "")
        scenes = m["scenes"]
        known = [str(s.get("id") or "") for s in scenes]
        done_ids = _ids(item.get(ATTR_DONE)) & set(known)
        thumb_ids = _ids(item.get(ATTR_THUMBS)) & done_ids   # a picture is only shown for a scene that is done
        out_scenes: List[Dict[str, Any]] = []
        current: Optional[Dict[str, Any]] = None
        for i, s in enumerate(scenes):
            sid = known[i]
            done = sid in done_ids
            row: Dict[str, Any] = {"index": i + 1, "done": done}
            if done and sid in thumb_ids and sign is not None:
                key = thumb_key(video_id, sid)
                url = sign(key) if key else None
                if url:
                    row["thumb_url"] = url
            if not done and current is None:
                current = s
            out_scenes.append(row)
        total, n_done = len(scenes), sum(1 for r in out_scenes if r["done"])
        all_done = n_done >= total
        out: Dict[str, Any] = {"scene_total": total, "scene_done": n_done,
                               "live_line": live_line(current, str(m.get("lang") or "en"), locale, all_done=all_done, step=str(item.get(ATTR_STEP) or ""))}
        narration = str((current or scenes[0]).get("n") or "")
        if narration:
            out["narration_line"] = narration
        out["scenes"] = out_scenes
        return out
    except Exception:   # noqa: BLE001 - the Making status is an extra: it must never break the list or the status call
        return None


SKIP_REASONS = ("gone", "unusable", "limit", "slow", "unavailable")   # plain codes of a library video left out of a video (prepare_media.py)


def _count(v: Any) -> Optional[Dict[str, int]]:
    try:
        n, of = int(v.get("n") or 0), int(v.get("of") or 0)
    except (AttributeError, TypeError, ValueError):
        return None
    return {"n": max(0, min(n, of)), "of": of} if of > 0 else None


def prepare_view(item: Dict[str, Any], locale: str = "en") -> Dict[str, Any]:
    """What the Create workflow's PrepareMedia step shows on a card (R192, docs/CREATE_FIRE_AND_FORGET_DESIGN.md): `phase: "preparing"` while the library videos of the request are being
    made ready (before any plan exists), and `skipped_media: [{id, reason}]` on a video that was made without some of them (the app says "Made without 1 clip"). Empty for every other video.
    R251 (docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md): `phase: "understanding"` with `phase_done` / `phase_total` (videos watched, of all the long ones) and the server text `phase_line` ("Watching your videos
    (1 of 3)") while the long videos are understood, before any plan; `phase: "cutting"` (same fields) after the plan, while the moments it shows are cut from the originals. Both are extra to `making`."""
    out: Dict[str, Any] = {}
    status = str(item.get("status") or "").upper()
    u, c = _count(item.get("understand_phase")), _count(item.get("cut_phase"))
    if u and status in ("", "STARTED_PROCESSING"):
        out.update(phase="understanding", phase_done=u["n"], phase_total=u["of"], phase_line=i18n.t("making.phase.understanding", locale, n=u["n"], total=u["of"]))
    elif c and status == MAKING_STATUS:
        out.update(phase="cutting", phase_done=c["n"], phase_total=c["of"], phase_line=i18n.t("making.phase.cutting", locale, n=c["n"], total=c["of"]))
    elif item.get("prepare_phase") == "preparing" and status in ("", "STARTED_PROCESSING"):
        out["phase"] = "preparing"
    retry = auto_retry_view(item, locale)
    if retry:
        out.update(retry)
    skipped = item.get("skipped_media")
    if isinstance(skipped, list) and skipped:
        out["skipped_media"] = [{"id": str(s.get("id") or ""), "reason": s.get("reason") if s.get("reason") in SKIP_REASONS else "unavailable"} for s in skipped[:12] if isinstance(s, dict)]
        n_cap = sum(1 for s in skipped if isinstance(s, dict) and s.get("deferred") == "upload_daily_limit")
        if n_cap:   # R397: some were left out because the account's daily upload allowance is spent: additive, typed, plain words; those videos stay in My media and are read after 00:00 UTC
            nxt = (int(time.time()) // 86400 + 1) * 86400
            out["upload_limit"] = {"code": "upload_daily_limit", "deferred": n_cap, "resets_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(nxt)), "message": i18n.t("vidup.daily_limit.create", locale, n=n_cap)}
    return out


def auto_retry_view(item: Dict[str, Any], locale: str = "en") -> Dict[str, Any]:
    """R257 (docs/NO_HARD_STOPS_2026-11-30.md): while the workflow retries a temporary failure by itself the video stays being made and says so quietly: `phase: "retrying"`, the server text `phase_line`
    ("Taking a little longer. We are trying again.") and `retry_in_s` (seconds until the next attempt starts; 0 once it is running). Nothing is shown as a failure. Empty for any other video."""
    status = str(item.get("status") or "").upper()
    if status not in ("STARTED_PROCESSING", "PLOT_CREATION", "ASSETS_CREATION") or not item.get("auto_retry_at"):
        return {}
    try:
        left = int(float(item["auto_retry_at"]) - time.time())
    except (TypeError, ValueError):
        return {}
    return {"phase": "retrying", "phase_line": i18n.t("making.retrying", locale), "retry_in_s": max(0, left)}


def used_view(item: Dict[str, Any], locale: str) -> Dict[str, Any]:
    """What a finished video says once, quietly, under its title: what it used of the person's photos and videos (`_used_view`, R243) and, when nothing was left out, the ONE line of a recording-led request that was made
    differently from what was asked (`note_view`, R314). The R243 line wins when both exist (one line, never two)."""
    out = _used_view(item, locale)
    if "left_out_line" not in out:
        out.update(note_view(item, locale))
    return out


def note_view(item: Dict[str, Any], locale: str) -> Dict[str, Any]:
    """R314 (docs/RECORDING_LED_SLICE1_PLAN.md): the note of a recording-led request on a FINISHED video, from the key the plan or the understand step kept on the row (`rec_note`, one of common/edit_intent.NOTES; the text
    is composed here, en / es, never stored). It travels in the fields the apps already show after a video: `left_out_line` (with `left_out.count` 1, which is what makes iOS show the line), and as `note` for a client that
    reads it by name. {} for any other video."""
    from common import edit_intent
    key = item.get("rec_note")
    cut = item.get("cutout_not_made") is True and str(item.get("status") or "").upper() == "COMPLETE"   # R374: the cut-out fell back while rendering (its credits were returned): the plain note is added to whatever else the video says
    if (not key and not cut) or str(item.get("status") or "").upper() != "COMPLETE":
        return {}
    if not key:
        key = edit_intent.NOTE_CUTOUT_NOT_MADE
    if key == edit_intent.NOTE_DIRECTED:   # R333: composed from the row's lists of what was done and what is not available yet
        from common import edit_note
        text = edit_note.from_row(item, locale) or edit_intent.note_text(key, locale)
        text = " ".join(x for x in (edit_note.split_from_row(item, locale), text) if x)   # R337b: a split video that the director also touched says both
    elif int(item.get("split_boards") or 0) > 0:   # R337b: a split video says what the layout really made (the row's counts, and the plan's other note after it), nothing it did not
        from common import edit_note
        text = edit_note.split_from_row(item, locale) or edit_intent.note_text(key, locale)
    else:
        text = edit_intent.note_text(key, locale)
    if cut and key != edit_intent.NOTE_CUTOUT_NOT_MADE:
        text = " ".join(x for x in (text, edit_intent.note_text(edit_intent.NOTE_CUTOUT_NOT_MADE, locale)) if x)
    return {"note": text, "left_out": {"count": 1}, "left_out_line": text} if text else {}


def _used_view(item: Dict[str, Any], locale: str) -> Dict[str, Any]:
    """R243 (docs/ONE_FLOW_PHOTOS_VIDEOS_DESIGN_2026-11-30.md section 1, "Done"): what a FINISHED video used of the person's photos and videos. `used: {photos, clips, total}` and `left_out: {count}` always
    (when the plan recorded it), plus the server text `left_out_line` in the person's language ONLY when something was left out. Shown once, after the video; nothing before Create, nothing while it is made.
    Empty for a video that is not finished or has no record (made before this, or without photos and clips)."""
    u = item.get("media_used")
    if not isinstance(u, dict) or str(item.get("status") or "").upper() != "COMPLETE":
        return {}
    try:
        pu, cu, total = int(u.get("photos_used") or 0), int(u.get("clips_used") or 0), int(u.get("total") or 0)
    except (TypeError, ValueError):
        return {}
    if total <= 0:
        return {}
    left = max(0, total - pu - cu)
    out: Dict[str, Any] = {"used": {"photos": pu, "clips": cu, "total": total}, "left_out": {"count": left}}
    if u.get("moments_used") is not None:   # R251: the video used long videos by their moments: `sources` = videos used (a long video counts once, when at least one of its moments is shown; = `clips`), `moments` = the segments shown
        try:
            out["used"].update(sources=cu, moments=int(u.get("moments_used") or 0))
        except (TypeError, ValueError):
            pass
    if left > 0:
        out["left_out_line"] = i18n.t("video.left_out_line", locale, n=pu + cu, total=total)
    return out


def for_owner(item: Dict[str, Any], user_id: Optional[str], locale: str) -> Optional[Dict[str, Any]]:
    """What the routes call: the Making status with signed thumbnail URLs, only when `user_id` (the authenticated caller) owns the record. Thumbnails are the person's own
    content (their photos, their slides): nobody else ever gets a URL, and the URLs are short-lived."""
    if not user_id or str(item.get("user_id") or "") != str(user_id):
        return None
    return shape(item, locale, presign_thumb)
