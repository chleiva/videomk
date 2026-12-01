"""UNDERSTAND (R251, docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md): what the producer reads about a long video, as data.

The digest service (R247, `common/digest_client`, schema `vmk.digest.v1`) turns a source video of any length into a gist and candidate MOMENTS (2.5 to 20 s, with what is seen and what is said). This module is the pure
glue between that document and the planner: no network, no AWS, no model.

  * `wants(item, ...)`            which library videos are understood (longer than the light threshold, stored as they are);
  * `token_budgets(durations)`    the share of the planner's digest budget of each source (sqrt of its length, one total);
  * `moment_assets(...)`          the digest of one source as PLANNER ASSETS: one entry per candidate moment, in the same shape as a short clip, so the producer references a moment exactly as it references a clip.

THE ID SCHEME (the one decision that keeps every R243 / R246 rule working): a moment is a clip id. The person's own pictures are `V1`, `V2`, ... (`vidup.CLIP_ID_RE`: V1..V999); short clips come first (as always),
then the moments of each understood video in the order the person attached the videos, and inside a video in TIME order. A moment is `V<n>`; what makes it a moment is the field `moment` of its asset
(`{src, m, source_id, start, end, score, speech, why}`), and the first moment of each video carries `source_header` (what the video is about). Nothing in the engine that takes a clip id needs to know the
difference: `is_clip_id`, `settle_fit`, the media slots, `clip_capacity`, the cartoon board, the order and sound rules all see V ids.
"""
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from common import vidup

LIGHT_S = 20.0                      # a library video up to this long keeps today's path (a clip of the first `used_seconds`); only longer ones are understood (the digest's own light threshold)
TOTAL_TOKENS = 20000                # the planner's whole budget for digests, over all sources (design 3.4)
MIN_SOURCE_TOKENS = 60              # a source always gets this much (a header and a moment or two)
WEIGHT_CAP_S = 3600.0               # a 2-hour video weighs like a 1-hour one: it cannot starve forty short ones
DEFAULT_MAX_WAIT_S = 1200           # how long the workflow waits for the digests (20 minutes), then each source that is not ready falls back to today's behaviour
MIN_DIM, DEFAULT_W, DEFAULT_H = 64, 1920, 1080
MEZZ_LONG_SIDE = vidup.MEZZ_LONG_SIDE

# ----------------------------------------------------------------------------------------------- which videos
def server_enabled(cfg: Optional[Dict[str, Any]] = None) -> bool:
    """This server understands long videos: the workflow has the steps (`UNDERSTAND_STEP=1`), the digest function is named (`DIGEST_FUNCTION`) AND the runtime knob `video_understanding` is on.
    What `capabilities.video_upload.understands_long_videos` / `whole_file` say, and what Create and the quote ask."""
    import os
    if os.environ.get("UNDERSTAND_STEP") != "1" or not os.environ.get("DIGEST_FUNCTION"):
        return False
    try:
        from common import plans
        return bool((plans.config() if cfg is None else cfg).get("video_understanding", True))
    except Exception:   # noqa: BLE001 - reading the knob never stops a request: unreadable = the default (on)
        return True


def wants(item: Optional[Dict[str, Any]], enabled: bool = True, any_length: bool = False) -> bool:
    """True for a library item that is a video stored as it is, with its hash, longer than LIGHT_S: the videos the digest understands. A short video, a photo, a legacy kept clip: False (today's path).
    R314, `any_length` (the recording of a recording-led video): a video of 20 s or less is understood too, because its spoken words are needed whatever its length."""
    if not enabled or not isinstance(item, dict):
        return False
    from common import library_video_raw as raw
    try:
        dur = float(item.get("dur") or 0.0)
    except (TypeError, ValueError):
        return False
    return bool(raw.is_raw(item) and item.get("hash") and (dur > LIGHT_S or (any_length and dur > 0)))


# ----------------------------------------------------------------------------------------------- R314: the recording of a recording-led video
RECORDING_SCHEMA = "vmk.recording.v1"
WORDS_SCHEMA = "vmk.words.v1"       # lv/digest.WORDS_SCHEMA (the digest stack's side of the same document)


def words_usable(doc: Any) -> bool:
    """May the spoken words of a digest be shown as subtitles and the speech be played as the person's own voice? Only a `words.json` that is whole (`complete`: no failed transcription) AND whose every word went through
    the text check with a model answer (`text_checked`). The rule own clips already follow: sound that was not screened is never used (vidup_analyse)."""
    return (isinstance(doc, dict) and doc.get("schema") == WORDS_SCHEMA and doc.get("complete") is True and doc.get("text_checked") is True and isinstance(doc.get("words"), list)
            and all(isinstance(w, list) and len(w) >= 3 for w in doc["words"]))


def recording_doc(item_id: str, item: Dict[str, Any], bucket: str, key: str, words: Dict[str, Any], digest_id: str = "", gist: str = "", face: Any = None) -> Dict[str, Any]:
    """`recording.json` of a video (schema vmk.recording.v1): what the plan step needs to build a recording-led plan, kept in the video's own assets. `source` = the facts of the original AS STORED (the library item's:
    `w`/`h` are the DISPLAYED size, the container's rotation already applied; `rotation` is that rotation, for information), where it lies (`s3`), and the language spoken; `words` = [start, end, text, speaker] in source
    seconds. Pure."""
    lang = str(words.get("language") or "").split("-")[0].lower()
    from engine.split_rules import clean_face   # R337b: where the speaker's head is (found once by the digest, engine/face_box.py); a key only when there is a clean box
    box = clean_face(face)
    doc = {"schema": RECORDING_SCHEMA, "screened": True, "digest_id": str(digest_id or ""), "gist": vidup.clean_line(gist, 320),
            "source": {"item": str(item_id), "s3": {"bucket": str(bucket), "key": str(key)}, "duration": round(float(item.get("dur") or words.get("duration_s") or 0.0), 2), "w": int(item.get("w") or 0), "h": int(item.get("h") or 0),
                       "rotation": int(item.get("rot") or 0), "has_audio": bool(item.get("aud")), "language": lang if words.get("words") else ""},
            "words": [[float(w[0]), float(w[1]), str(w[2]), str(w[3]) if len(w) > 3 else ""] for w in words.get("words") or []]}
    if box:
        doc["source"]["face"] = box
    return doc


def weight(duration_s: float) -> float:
    return math.sqrt(max(1.0, min(float(duration_s or 0.0), WEIGHT_CAP_S)))


def token_budgets(durations: Sequence[float], total: int = TOTAL_TOKENS, floor: int = MIN_SOURCE_TOKENS) -> List[int]:
    """`max_tokens` for the read of each source's digest: `total` shared by sqrt(min(duration, 1 h)), at least `floor` each (so with a great many sources the sum may pass `total` by the floors)."""
    ws = [weight(d) for d in durations]
    s = sum(ws) or 1.0
    return [max(int(floor), int(total * w / s)) for w in ws]


def backoff_s(polls: int) -> int:
    """Seconds to wait before the next look at the digests: 5 s at first (a cached digest is ready at once), growing to 30 s (a 2-hour source takes minutes)."""
    return int(min(30, 5 + 5 * max(0, int(polls))))


# ----------------------------------------------------------------------------------------------- the digest as planner assets
def _dims(header: Dict[str, Any]) -> Tuple[int, int]:
    """The size a moment is cut to (the mezzanine: the same shape, the long side at most 1920, never enlarged, even numbers): what the planner's placement rule must be given."""
    w, h = int(header.get("width") or 0), int(header.get("height") or 0)
    if min(w, h) < MIN_DIM:
        w, h = DEFAULT_W, DEFAULT_H
    k = min(1.0, MEZZ_LONG_SIDE / float(max(w, h)))
    return max(2, int(w * k) // 2 * 2), max(2, int(h * k) // 2 * 2)


def source_header(n: int, of: int, doc: Dict[str, Any], taken: Optional[str] = None) -> Dict[str, Any]:
    """What the producer reads about the whole video. `language` only when people speak: `header.language` alone is not trusted (older digests said "en" for a video with no speech: R247 contract section 12)."""
    h = doc.get("header") or {}
    return {"n": int(n), "of": int(of), "duration_s": round(float(h.get("duration_s") or 0.0), 1), "has_audio": bool(h.get("has_audio")), "has_speech": bool(h.get("has_speech")),
            "speech_s": round(float(h.get("speech_s") or 0.0), 1), "language": vidup.clean_line(h.get("language"), 12) if h.get("has_speech") else "", "gist": vidup.clean_line(h.get("gist"), 320),
            "moments": len(doc.get("moments") or []), "moments_stored": int(h.get("moments_stored") or len(doc.get("moments") or [])), **({"taken": str(taken)[:19]} if _stamp(taken, 0) else {})}


def _stamp(taken: Optional[str], offset_s: float) -> str:
    """The capture time of a moment: the video's own capture time (`taken`, ISO, from the library item) plus where in the video the moment starts; '' when the video has no capture time."""
    import datetime
    try:
        t = datetime.datetime.strptime(str(taken)[:19], "%Y-%m-%dT%H:%M:%S")
    except (TypeError, ValueError):
        return ""
    return (t + datetime.timedelta(seconds=float(offset_s))).strftime("%Y-%m-%dT%H:%M:%S")


def moment_assets(n: int, of: int, source_id: str, doc: Dict[str, Any], first_id: int, *, sound: bool, taken: Optional[str] = None, taken_meta: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """The planner assets of ONE source's digest (a `get` view cut to its budget): one per candidate moment, in time order, numbered `V<first_id>`, `V<first_id+1>`, ...
    `sound`: the person's sound choice for this video (default on for a bare id): a moment then carries what is said (the producer must not talk over it) and is cut with its sound.
    Every text that came from a model or a transcript is made safe for the prompt (one line, no brackets, bounded); nothing here is an instruction."""
    h = doc.get("header") or {}
    w, hgt = _dims(h)
    out: List[Dict[str, Any]] = []
    has_audio = bool(h.get("has_audio"))
    for k, m in enumerate(sorted(doc.get("moments") or [], key=lambda x: float(x.get("start_s") or 0.0))):
        try:
            start, end = float(m["start_s"]), float(m["end_s"])
        except (KeyError, TypeError, ValueError):
            continue
        length = round(max(vidup.MIN_CUT_SECONDS, min(vidup.HARD_MAX_USED_SECONDS, end - start)), 2)
        said = vidup.clean_line(m.get("what_is_said"), 200) if (sound and has_audio and m.get("has_speech")) else ""
        seen = vidup.clean_line(m.get("what_is_seen"), 110)
        a: Dict[str, Any] = {"id": f"V{first_id + len(out)}", "clip": None, "w": w, "h": hgt, "duration": length, "audio": bool(sound and has_audio), "key": None, "audio_key": None, "lines": [],
                             "summary": seen or vidup.NO_DESCRIPTION, "speech": said,
                             "moment": {"src": int(n), "m": vidup.clean_line(m.get("id"), 12), "source_id": str(source_id), "start": round(start, 2), "end": round(start + length, 2),
                                        "score": round(float(m.get("score") or 0.0), 3), "speech": bool(m.get("has_speech")), "why": vidup.clean_line(m.get("why"), 60), "sound": bool(sound and has_audio),
                                        **({"taken": _stamp(taken, start)} if _stamp(taken, start) else {}),
                                        **({"taken_src": (taken_meta or {}).get("src")} if _stamp(taken, start) and (taken_meta or {}).get("src") else {}),   # R296: the source of the video's time (container = UTC)
                                        **({"taken_tz": (taken_meta or {}).get("tz")} if _stamp(taken, start) and (taken_meta or {}).get("tz") else {})}}
        if (taken_meta or {}).get("where"):
            a["where"] = str(taken_meta["where"])[:80]   # R352: the place of the video (from its container), read by common/timeline.item_of like a photo's
        if not out:
            a["source_header"] = source_header(n, of, doc, taken)
        out.append(a)
    return out


# ----------------------------------------------------------------------------------------------- reading assets back
def is_moment(a: Dict[str, Any]) -> bool:
    return isinstance(a, dict) and isinstance(a.get("moment"), dict)


def groups(assets: Sequence[Dict[str, Any]]) -> Dict[int, List[Dict[str, Any]]]:
    """The moment assets of each source, by source number (`moment.src`), each list in time order."""
    out: Dict[int, List[Dict[str, Any]]] = {}
    for a in assets:
        if is_moment(a):
            out.setdefault(int(a["moment"]["src"]), []).append(a)
    for v in out.values():
        v.sort(key=lambda x: float(x["moment"]["start"]))
    return out


def representative(moments: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """The moment the engine adds when the producer used NONE of a source's moments and the source must still be represented: the best scored, the earliest on a tie (deterministic)."""
    return sorted(moments, key=lambda a: (-float(a["moment"].get("score") or 0.0), float(a["moment"]["start"])))[0]


def fmt_duration(seconds: float) -> str:
    s = int(round(float(seconds or 0.0)))
    if s >= 3600:
        return f"{s // 3600} h {(s % 3600) // 60:02d} min"
    if s >= 60:
        return f"{s // 60} min {s % 60:02d} s"
    return f"{s} s"


def chosen_view(assets: Sequence[Dict[str, Any]], ids: Sequence[str], flag: bool = True) -> List[Dict[str, Any]]:
    """The assets the STORY chose (R251), as the director is given them: each flagged `chosen` (a chosen moment is used once, like a short clip; a candidate nobody chose is not), in the order given, and each
    video's header (what it is about) moved onto its first CHOSEN moment with the number of moments chosen, so the director still reads what the video is.
    `flag=False` (the pool shown to the story): the same subset with each video's header moved onto its first SHOWN moment, nothing flagged. Without this the header lived on the video's first moment only and a pool that
    left that moment out also left out the video's length, sound and gist (found by the second live check: "S1: video 1, 0 s; silent; about: (unknown)")."""
    want = set(ids)
    hdr = {int(a["moment"]["src"]): a["source_header"] for a in assets if is_moment(a) and a.get("source_header")}
    out: List[Dict[str, Any]] = []
    seen_src: set = set()
    for a in assets:
        if a["id"] not in want:
            continue
        b = {k: v for k, v in a.items() if k != "source_header"}
        if flag:
            b["chosen"] = True
        if is_moment(a):
            n = int(a["moment"]["src"])
            if n not in seen_src and n in hdr:
                seen_src.add(n)
                b["source_header"] = {**hdr[n], "moments": sum(1 for x in assets if x["id"] in want and is_moment(x) and int(x["moment"]["src"]) == n)}
        out.append(b)
    return out
