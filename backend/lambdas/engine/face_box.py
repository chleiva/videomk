"""R337b, WHERE THE HEAD IS in a recording (for the split layout's panel crop, engine/recording_split.panel_crop).

A face box is looked for ONCE per recording, at understand time, on a few frames the digest already grabs, and stored in recording.json as `source.face` = {cx, cy, w, h, n} (shares of the picture; `n` = frames that
had a face). It is NEVER looked for at render time. A recording with no `face` (not looked for, no face found, the detector not available) is cropped as before: head-biased, or shown whole.

Detector: YuNet (Shiqi Yu), the ONNX weights of opencv_zoo `face_detection_yunet_2023mar.onnx`: code and weights are MIT-licensed (engine/assets/yunet/LICENSE-MIT.txt), 232 KB, CPU only; run by onnxruntime (MIT). The
decoding below is the one of OpenCV's FaceDetectorYN, written in numpy, so nothing but onnxruntime, numpy and Pillow is needed (no OpenCV: its manylinux wheel is 141 MB unzipped, past the long-video layer's room).

Pure functions apart from `load_session` (imports onnxruntime when it is there, else None).
"""
import math
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from .split_rules import clean_face  # noqa: F401 - the pure check of a `face` (no numpy): the plan reads it through split_rules

MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "yunet", "face_detection_yunet_2023mar.onnx")
SIZE = 640                 # the model's fixed input
STRIDES = (8, 16, 32)
SCORE_MIN = 0.6            # a face the detector is sure of (the demo's own default is 0.9 for a still; 0.6 keeps a face turned away a little)
NMS_IOU = 0.3
MIN_FACE = 0.04            # a face smaller than this share of the picture's short side is not the speaker
MIN_FRAMES = 2             # the box is the median over the frames that had a face; it needs at least this many when more than one frame was looked at


def load_session(path: str = MODEL_PATH) -> Any:
    """An onnxruntime session on the YuNet weights (CPU, one thread: a few frames, once), or None when onnxruntime or the file is not there. Never raises."""
    try:
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.log_severity_level = 3
        return ort.InferenceSession(path, sess_options=opts, providers=["CPUExecutionProvider"])
    except Exception:   # noqa: BLE001 - no detector is today's crop, never a failed video
        return None


def _letterbox(rgb: np.ndarray) -> Tuple[np.ndarray, float, int, int]:
    """The picture scaled to fit SIZE x SIZE (aspect kept, padded with the picture's mean grey) -> (BGR float CHW 1 x 3 x S x S, scale, pad x, pad y)."""
    from PIL import Image

    h, w = rgb.shape[:2]
    s = SIZE / float(max(h, w))
    nw, nh = max(1, int(round(w * s))), max(1, int(round(h * s)))
    im = np.asarray(Image.fromarray(rgb).resize((nw, nh), Image.BILINEAR), dtype=np.float32)
    canvas = np.full((SIZE, SIZE, 3), 114.0, np.float32)
    px, py = (SIZE - nw) // 2, (SIZE - nh) // 2
    canvas[py:py + nh, px:px + nw] = im
    return canvas[..., ::-1].transpose(2, 0, 1)[None].copy(), s, px, py   # BGR, 0..255 as the model was trained


def decode(outputs: Sequence[np.ndarray], score_min: float = SCORE_MIN) -> List[Tuple[float, float, float, float, float]]:
    """The model's twelve outputs -> [(x1, y1, x2, y2, score)] in input pixels, before non-maximum suppression. OpenCV FaceDetectorYN's decoding: score = sqrt(cls * obj), the centre at (cell + offset) * stride, the
    size exp(size) * stride."""
    cls, obj, bbox = outputs[0:3], outputs[3:6], outputs[6:9]
    out: List[Tuple[float, float, float, float, float]] = []
    for k, st in enumerate(STRIDES):
        n = SIZE // st
        c = np.clip(np.asarray(cls[k], np.float32).reshape(-1), 0, 1)
        o = np.clip(np.asarray(obj[k], np.float32).reshape(-1), 0, 1)
        score = np.sqrt(c * o)
        b = np.asarray(bbox[k], np.float32).reshape(-1, 4)
        for i in np.nonzero(score >= score_min)[0]:
            r, col = divmod(int(i), n)
            cx, cy = (col + b[i, 0]) * st, (r + b[i, 1]) * st
            w, h = math.exp(float(np.clip(b[i, 2], -10, 6))) * st, math.exp(float(np.clip(b[i, 3], -10, 6))) * st
            out.append((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, float(score[i])))
    return out


def nms(boxes: Sequence[Tuple[float, float, float, float, float]], iou: float = NMS_IOU) -> List[Tuple[float, float, float, float, float]]:
    keep: List[Tuple[float, float, float, float, float]] = []
    for b in sorted(boxes, key=lambda x: -x[4]):
        ok = True
        for k in keep:
            ix = max(0.0, min(b[2], k[2]) - max(b[0], k[0]))
            iy = max(0.0, min(b[3], k[3]) - max(b[1], k[1]))
            inter = ix * iy
            union = (b[2] - b[0]) * (b[3] - b[1]) + (k[2] - k[0]) * (k[3] - k[1]) - inter
            if union > 0 and inter / union > iou:
                ok = False
                break
        if ok:
            keep.append(b)
    return keep


def detect(rgb: np.ndarray, session: Any) -> List[Dict[str, float]]:
    """The faces of one picture (an H x W x 3 uint8 RGB array) as shares of it, best first: [{cx, cy, w, h, score}]. A face smaller than MIN_FACE of the short side is dropped."""
    if rgb.ndim != 3 or rgb.shape[2] != 3 or min(rgb.shape[:2]) < 16:
        return []
    h, w = rgb.shape[:2]
    x, s, px, py = _letterbox(np.ascontiguousarray(rgb))
    outs = session.run(None, {session.get_inputs()[0].name: x})
    res = []
    for x1, y1, x2, y2, sc in nms(decode(outs)):
        x1, x2 = (x1 - px) / s, (x2 - px) / s
        y1, y2 = (y1 - py) / s, (y2 - py) / s
        x1, y1, x2, y2 = max(0.0, x1), max(0.0, y1), min(float(w), x2), min(float(h), y2)
        if x2 - x1 < MIN_FACE * min(w, h) or y2 - y1 < MIN_FACE * min(w, h):
            continue
        res.append({"cx": float(((x1 + x2) / 2) / w), "cy": float(((y1 + y2) / 2) / h), "w": float((x2 - x1) / w), "h": float((y2 - y1) / h), "score": float(sc)})
    return res


def speaker_face(frames: Sequence[np.ndarray], session: Any) -> Optional[Dict[str, float]]:
    """The face of the person who is speaking, from a few frames of ONE recording: in each frame the largest face (a selfie has one person near the camera), then the MEDIAN box over the frames that had a face
    (a head moves a little; the median ignores a frame where a hand or a turned head fooled the detector). None when no frame had a face, or fewer than MIN_FRAMES of several did. {cx, cy, w, h, n}."""
    got = []
    for f in frames:
        try:
            faces = detect(f, session)
        except Exception:   # noqa: BLE001 - a frame that cannot be read is one frame fewer
            continue
        if faces:
            got.append(max(faces, key=lambda d: d["w"] * d["h"]))
    if not got or (len(frames) > 1 and len(got) < min(MIN_FRAMES, len(frames))):
        return None
    med = {k: float(np.median([float(g[k]) for g in got])) for k in ("cx", "cy", "w", "h")}
    return clean_face({**med, "n": len(got)})
