"""R260: a small poster of every scene of a finished video, for the editor's scene list ("show a preview of that scene instead of a standard icon", owner, 30 Nov 2026).

One frame per scene is cut from the FINAL MP4 (ffmpeg seek, no model, no render) a little way into the scene, after the entrance animations, and stored twice under the video's own
folder `videos/<user>/<video>/scenes/` (so account deletion, `DELETE video` and the finished-videos lifecycle rule already cover it): a small JPEG (~480 px long side, the list tile) and a
large one (~1080 px, the enlarged view). Files are named by the scene's id and a SIGNATURE of what the scene shows (the same fingerprint the render cache uses), so a scene an edit did not
change keeps its files across revisions and a changed scene gets new ones. `scenes/index.json` says, per scene id, the signature, the two files and where the scene sits in the final video
(`t0`, `t1`: the editor can also play just that range of the final video, which costs nothing). Made once when the video completes (engine/handlers/finalize_handler.py) and lazily, a few at a
time, for videos made before this (engine/handlers/editor_get.py). Compute only: about 0.2 s of ffmpeg and Pillow per scene, no AWS resource of its own."""
import hashlib
import json
import io
import logging
import re
import subprocess
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from PIL import Image

from . import awsio, media

SMALL_PX = 480
LARGE_PX = 1080
MAX_PER_CALL = 8          # the lazy path (editor_get): at most this many new posters per request, the rest on the next one
LAZY_BUDGET_S = 12.0      # ... and never more than this many seconds of the request
FINALIZE_BUDGET_S = 60.0  # the finalize step: a long video's remainder is left to the lazy path
FINALIZE_MAX = 120
MANIFEST_V = 1
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# where in a scene the frame is taken, as a share of its length. Text, charts and diagrams are drawn in by their reveal cues: the frame is taken just after the last one.
_FRACTION = {"clip": 0.30, "gallery": 0.30, "image": 0.40, "vector_scene": 0.60, "presenter": 0.40, "whiteboard": 0.75}
_DEFAULT_FRACTION = 0.40
_AFTER_CUE_S = 1.3   # the last reveal (a bar counting up, a line drawing) takes about a second to settle
_MIN_FROM_START_S = 0.8
_LEAD_OUT_S = 0.6         # never into the crossfade to the next scene


def folder(user_id: str, video_id: str) -> str:
    if not user_id or not video_id or any(bad in p for p in (user_id, video_id) for bad in ("/", "..")):
        raise ValueError("bad id")
    return f"videos/{user_id}/{video_id}/scenes/"


def manifest_key(user_id: str, video_id: str) -> str:
    return folder(user_id, video_id) + "index.json"


def rel_time(scene: Dict[str, Any]) -> float:
    """Seconds from the start of the scene at which its poster is taken."""
    dur = max(0.1, float(scene.get("duration") or 0.0))
    kind = str(scene.get("type") or "")
    t = _FRACTION.get(kind, _DEFAULT_FRACTION) * dur
    if kind not in _FRACTION:
        cues = [float(c) for c in scene.get("cues") or [] if isinstance(c, (int, float)) and 0 <= float(c) <= dur]
        if cues:
            t = max(t, max(cues) + _AFTER_CUE_S)
    t = max(t, min(_MIN_FROM_START_S, dur * 0.3))
    return round(max(0.0, min(t, dur - _LEAD_OUT_S if dur > 2 * _LEAD_OUT_S else dur * 0.5)), 3)


def signature(tl: Dict[str, Any], scene: Dict[str, Any]) -> str:
    """What the picture of this scene depends on: the render cache's own fingerprint of the scene plus the video-wide look. NOT where it sits or what comes before it."""
    fp = {k: scene.get(k) for k in ("id", "type", "duration", "props", "words", "transition")}
    for k in ("bg_t0", "translation"):
        if scene.get(k):
            fp[k] = scene[k]
    look = {k: tl.get(k) for k in ("theme", "captions", "language", "width", "height", "watermark", "background")}
    return hashlib.sha256(json.dumps({"s": fp, "l": look}, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:12]


def file_keys(user_id: str, video_id: str, scene_id: str, sig: str) -> Tuple[str, str]:
    base = f"{folder(user_id, video_id)}{scene_id}_{sig}"
    return base + "_s.jpg", base + "_l.jpg"


def load_manifest(user_id: str, video_id: str) -> Optional[Dict[str, Any]]:
    try:
        m = awsio.get_json(manifest_key(user_id, video_id))
    except Exception:   # noqa: BLE001 - not there yet (or unreadable): the posters are made again
        return None
    return m if isinstance(m, dict) and m.get("v") == MANIFEST_V and isinstance(m.get("scenes"), dict) else None


def todo(tl: Dict[str, Any], manifest: Optional[Dict[str, Any]]) -> List[int]:
    """Indexes of the scenes of `tl` that have no poster yet or whose picture changed."""
    have = (manifest or {}).get("scenes") or {}
    out = []
    for i, sc in enumerate(tl.get("scenes") or []):
        sid = str(sc.get("id") or "")
        if not _ID.match(sid):
            continue
        h = have.get(sid)
        if not isinstance(h, dict) or h.get("sig") != signature(tl, sc):
            out.append(i)
    return out


def complete_for(tl: Dict[str, Any], manifest: Optional[Dict[str, Any]]) -> bool:
    return not todo(tl, manifest)


def _grab(source: str, t: float, out_jpg: str, portrait: bool) -> None:
    """One frame at `t` seconds as a JPEG whose long side is at most LARGE_PX. `source`: a local file or an https URL (ffmpeg reads only the bytes it needs from a faststart MP4)."""
    scale = f"scale=-2:'min({LARGE_PX},ih)'" if portrait else f"scale='min({LARGE_PX},iw)':-2"
    cmd = [media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error"]
    if source.startswith("http"):
        cmd += ["-rw_timeout", "8000000"]
    cmd += ["-ss", f"{t:.3f}", "-i", source, "-frames:v", "1", "-vf", scale, "-q:v", "3", out_jpg]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
    except subprocess.TimeoutExpired:
        raise RuntimeError("ffmpeg timed out") from None
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.replace(source, "<source>")[-200:].split("?")[0])   # a signed link never reaches a log


def _jpeg(im: Image.Image, long_side: int, quality: int) -> bytes:
    w, h = im.size
    k = min(1.0, long_side / float(max(w, h)))
    if k < 1.0:
        im = im.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
    return buf.getvalue()


def make_one(source: str, tl: Dict[str, Any], scene: Dict[str, Any], user_id: str, video_id: str, tmp_dir: str) -> Dict[str, Any]:
    """Cuts, stores and describes the poster of one scene. -> the manifest entry."""
    sid, sig = str(scene["id"]), signature(tl, scene)
    t0 = float(scene.get("start") or 0.0)
    dur = float(scene.get("duration") or 0.0)
    out = f"{tmp_dir}/p_{sid}.jpg"
    _grab(source, t0 + rel_time(scene), out, portrait=int(tl.get("height") or 0) > int(tl.get("width") or 0))
    with Image.open(out) as im:
        im = im.convert("RGB")
        large, small = _jpeg(im, LARGE_PX, 82), _jpeg(im, SMALL_PX, 78)
        w, h = im.size
    ks, kl = file_keys(user_id, video_id, sid, sig)
    awsio.put_bytes(ks, small, "image/jpeg")
    awsio.put_bytes(kl, large, "image/jpeg")
    return {"sig": sig, "s": ks, "l": kl, "t0": round(t0, 3), "t1": round(t0 + dur, 3), "w": w, "h": h}


def generate(source: str, tl: Dict[str, Any], user_id: str, video_id: str, rev: int, manifest: Optional[Dict[str, Any]], *, max_new: int, budget_s: float,
             clock: Callable[[], float] = time.monotonic) -> Tuple[Dict[str, Any], int, int]:
    """Makes the missing posters of the scenes of `tl` (at most `max_new`, within `budget_s` seconds) and stores the manifest. -> (the manifest, made, still missing).
    A scene whose frame cannot be cut is skipped (the editor shows the kind icon for it); nothing here may fail the caller."""
    import tempfile

    started = clock()
    scenes = tl.get("scenes") or []
    new = {"v": MANIFEST_V, "rev": int(rev), "scenes": {}}
    have = (manifest or {}).get("scenes") or {}   # carry over every scene whose picture did not change (same id and signature) from the previous manifest
    for sc in scenes:
        sid = str(sc.get("id") or "")
        h = have.get(sid)
        if _ID.match(sid) and isinstance(h, dict) and h.get("sig") == signature(tl, sc):
            new["scenes"][sid] = {**h, "t0": round(float(sc.get("start") or 0.0), 3), "t1": round(float(sc.get("start") or 0.0) + float(sc.get("duration") or 0.0), 3)}
    missing = todo(tl, new)
    made = 0
    with tempfile.TemporaryDirectory() as tmp:
        for i in missing:
            if made >= max_new or clock() - started > budget_s:
                break
            try:
                new["scenes"][str(scenes[i]["id"])] = make_one(source, tl, scenes[i], user_id, video_id, tmp)
                made += 1
            except Exception:   # noqa: BLE001 - one scene without a poster is fine
                logging.warning("SCENE_POSTER_FAILED video=%s scene=%s", video_id, scenes[i].get("id"), exc_info=True)
    left = len(todo(tl, new))
    new["complete"] = left == 0
    try:
        awsio.put_bytes(manifest_key(user_id, video_id), json.dumps(new, separators=(",", ":")).encode("utf-8"), "application/json")
    except Exception:   # noqa: BLE001
        logging.exception("SCENE_POSTER_MANIFEST_FAILED video=%s", video_id)
    return new, made, left


def after_final(mp4_path: str, tl: Dict[str, Any], user_id: str, video_id: str, rev: int, remaining_s: Optional[float] = None) -> int:
    """The finalize step: the posters of a just finished video, reusing those of unchanged scenes of the previous revision. Never raises. -> how many were made.
    `remaining_s`: what is left of the function's time; the posters never take the time the finished video still needs (a long 4K finalize runs for minutes): they use at most what is left
    minus 150 s, and are left to the editor's lazy path when that is under 5 s."""
    try:
        budget = FINALIZE_BUDGET_S if remaining_s is None else min(FINALIZE_BUDGET_S, remaining_s - 150.0)
        if budget < 5.0:
            logging.info("SCENE_POSTERS video=%s left to the editor (no time left in this step)", video_id)
            return 0
        prev = load_manifest(user_id, video_id)
        _, made, left = generate(mp4_path, tl, user_id, video_id, rev, prev, max_new=FINALIZE_MAX, budget_s=budget)
        logging.info("SCENE_POSTERS video=%s rev=%s made=%s left=%s", video_id, rev, made, left)
        return made
    except Exception:   # noqa: BLE001 - a poster is never worth a failed video
        logging.exception("SCENE_POSTERS_FAILED video=%s", video_id)
        return 0


def public_view(manifest: Optional[Dict[str, Any]], scene_id: str, fold: str, sign: Callable[[str], str]) -> Optional[Dict[str, Any]]:
    """What the editor gets for one scene: signed links to the two pictures and the scene's range in the final video of that revision. Only files under this video's own scenes/ folder are signed."""
    h = ((manifest or {}).get("scenes") or {}).get(scene_id)
    if not isinstance(h, dict):
        return None
    ks, kl = h.get("s"), h.get("l")
    if not (isinstance(ks, str) and isinstance(kl, str)) or not (ks.startswith(fold) and kl.startswith(fold)) or ".." in ks + kl:
        return None
    return {"small": sign(ks), "large": sign(kl), "t0": h.get("t0"), "t1": h.get("t1"), "w": h.get("w"), "h": h.get("h")}
