"""R337c, WHERE THE SPEAKER'S HEAD IS, found once per recording by the digest on the frames it already grabbed (engine/face_box.py: YuNet, MIT, onnxruntime), kept in the digest header as `face`
{cx, cy, w, h, n} and read from there into recording.json (understand_media._keep_recording) for the split layout's crop.

It can only ADD a key: a missing model file, a layer without onnxruntime, a picture that cannot be read, no face in the frames, anything at all leaves the digest exactly as it was (`face_of` returns None and the
header has no `face`). Never raises. About 30 ms a frame on one CPU thread; at most MAX_FRAMES frames, spread over the whole video.
"""
import logging
from typing import Any, Dict, Optional, Sequence

log = logging.getLogger(__name__)

MAX_FRAMES = 8


def pick(times: Sequence[float], n: int = MAX_FRAMES) -> list:
    """`n` times spread evenly over the sorted times (all of them when there are fewer)."""
    ts = sorted(times)
    if len(ts) <= n:
        return ts
    return [ts[round(i * (len(ts) - 1) / (n - 1))] for i in range(n)]


def unpad(box: Dict[str, float], frame_wh: Sequence[int], source_wh: Sequence[int]) -> Optional[Dict[str, float]]:
    """The grabbed frames are the picture scaled to fit a 360x640 (or 640x360) cell and padded with black bars (lv/frames._vf): a face box measured on the cell is turned into shares of the PICTURE
    itself, which is what recording.json and the panel crop use. With no source size the cell is taken to be the picture."""
    fw, fh = float(frame_wh[0]), float(frame_wh[1])
    sw, sh = (float(source_wh[0]), float(source_wh[1])) if source_wh and source_wh[0] and source_wh[1] else (fw, fh)
    s = min(fw / sw, fh / sh)
    cw, ch = sw * s, sh * s                       # the picture's size inside the cell
    ox, oy = (fw - cw) / 2.0, (fh - ch) / 2.0
    cx, cy = (box["cx"] * fw - ox) / cw, (box["cy"] * fh - oy) / ch
    w, h = box["w"] * fw / cw, box["h"] * fh / ch
    out = {"cx": round(cx, 4), "cy": round(cy, 4), "w": round(w, 4), "h": round(h, 4)}
    if "n" in box:
        out["n"] = box["n"]
    return out


def face_of(images: Dict[float, Any], max_frames: int = MAX_FRAMES, source_wh: Sequence[int] = ()) -> Optional[Dict[str, float]]:
    """The speaker's face box from the grabbed frames ({time: RGB array}), as shares of the source picture (`source_wh`: its displayed size, to take the cell's black bars out), or None. Never raises."""
    try:
        if not images:
            return None
        from engine import face_box

        session = face_box.load_session()
        if session is None:
            log.info("FACE_SKIPPED reason=no_detector")
            return None
        frames = [images[t] for t in pick(list(images), max_frames)]
        box = face_box.speaker_face(frames, session)
        if box:
            box = face_box.clean_face(unpad(box, (frames[0].shape[1], frames[0].shape[0]), source_wh))   # a box that falls outside the picture after the bars are taken out is no box
        log.info("FACE_%s frames=%s", "FOUND" if box else "NONE", len(frames))
        return box
    except Exception:   # noqa: BLE001 - the face is a bonus: the digest never depends on it
        log.exception("FACE_FAILED (the digest is made without it)")
        return None
