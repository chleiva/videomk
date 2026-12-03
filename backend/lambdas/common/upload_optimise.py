"""R435 (docs/UPLOAD_OPTIMISE_R435.md): the phone makes a smaller copy of a video it attaches to ONE Create before sending it, and the server only RECORDS that it did.

This module is the single place that states the cross-platform contract, so Android, iOS and web follow the same rules:
  * `capabilities(cfg)`  -> `capabilities.upload_optimise` (the knob `upload_optimise_on`, the tuning numbers the apps use);
  * `decide(...)`        -> the REFERENCE decision function (pure; the apps implement it natively and are checked against the golden vectors in
                            tests/fixtures/upload_optimise_vectors.json, which the Android JVM tests read too);
  * `clean_note(body)`   -> the validated `optimised` object a phone sends with the slot of a transient video (kept on the item, never read by the engine);
  * `row_fields(note)`   -> the support fields of the video row (`src_opt`).
Nothing here is read by the engine, the quote or the price: the credits follow the length, the output resolution and the counts of what is attached, as before
(tests/test_upload_optimise_r435.py proves the billing inputs do not change). No model, no AWS, no network.

The rules (owner, 3 Dec 2026): only for a video made FROM local files (a Create); a file added to MY MEDIA stays byte-identical to the original; never below what the
output needs; never upscale; frame rate kept (cap 60); audio copied untouched; HDR / 10-bit / Dolby Vision are skipped (never tone-mapped on the phone); an already efficient
or small file is skipped; any error falls back to the original; never blocks the person.
"""
import math
import os
from typing import Any, Dict, Optional

from common import i18n

VERSION = 1                      # bump when the table or the rules change in a way an app must know about
KNOB = "upload_optimise_on"
MIB = 1024 * 1024

# output resolution -> (short side, long side) of the frame the engine renders. The copy is never smaller than the SHORT side (a cover crop needs it) and never longer than the LONG side
# (unless keeping the short side needs it: a 21:9 source).
FRAMES = {"720p": (720, 1280), "1080p": (1080, 1920), "2160p": (2160, 3840)}
RES_ORDER = ("720p", "1080p", "2160p")

# bits per pixel per frame (at 30 fps) of the near-visually-lossless copy, by codec family. HEVC: 720p 5.0 / 1080p 9.95 / 2160p 24.9 Mbit/s at 30 fps. H.264 (when the phone has no hardware HEVC encoder) needs 1.6x.
BPP_HEVC = {"720p": 0.18, "1080p": 0.16, "2160p": 0.10}
AVC_FACTOR = 1.6
FPS_CAP = 60
FPS_EXPONENT = 0.75              # bitrate grows with (fps / 30) ** 0.75: 60 fps costs 1.68x, not 2x
MIN_BYTES = 25 * MIB             # a smaller file is sent as it is
EFFICIENT_RATIO = 1.3            # source bitrate <= target * this: not worth re-encoding
NEVER_BIGGER = 0.8               # the copy's bitrate is at most this share of the source's
MIN_GAIN = 0.8                   # estimated time (encode + send the copy) must be at most this share of sending the original
DEFAULT_UPLINK_BPS = 20_000_000  # what is assumed when the phone has not measured its own upload speed yet
DEFAULT_ENCODE_REALTIME = 3.0    # hardware encode speed assumed for a 4K source into a smaller copy: seconds of video per second of work (flagship phones 3 to 6; the app learns its own after the first copy)

SKIP_REASONS = ("off", "hdr", "small", "unknown", "no_encoder", "efficient", "no_gain", "space", "not_video")


def enabled(cfg: Any = None) -> bool:
    from common import plans

    cfg = plans.config() if cfg is None else cfg
    return cfg.get(KNOB, False) is True


def tuning() -> Dict[str, Any]:
    """The numbers an app uses (and may take from the server so a tuning change needs no app release; the apps clamp what they read)."""
    return {"version": VERSION, "bpp_hevc": dict(BPP_HEVC), "avc_factor": AVC_FACTOR, "fps_cap": FPS_CAP, "fps_exponent": FPS_EXPONENT, "min_bytes": MIN_BYTES,
            "efficient_ratio": EFFICIENT_RATIO, "never_bigger": NEVER_BIGGER, "min_gain": MIN_GAIN, "default_uplink_bps": DEFAULT_UPLINK_BPS, "default_encode_realtime": DEFAULT_ENCODE_REALTIME,
            "frames": {k: {"short": v[0], "long": v[1]} for k, v in FRAMES.items()}}


def capabilities(loc: str, cfg: Any = None) -> Dict[str, Dict[str, Any]]:
    """`capabilities.upload_optimise`: apps hide the row 'Upload quality' and never optimise when `available` is false (the knob is off: production until the lead flips it)."""
    on = enabled(cfg)
    return {"upload_optimise": {"available": on, "default": "optimised", "title": i18n.t("cap.upload_opt.title", loc), "note": i18n.t("cap.upload_opt.note", loc),
                                "options": [{"id": "optimised", "label": i18n.t("cap.upload_opt.optimised", loc)}, {"id": "original", "label": i18n.t("cap.upload_opt.original", loc)}],
                                **({"tuning": tuning()} if on else {})}}


def _even(x: float) -> int:
    return max(2, int(math.floor(x / 2.0 + 0.5)) * 2)   # half up, like every client (Python's round() is half-even)


def out_size(w: int, h: int, resolution: str) -> Dict[str, int]:
    """The size of the copy: scaled down by one factor (aspect kept), never up; long side at most the frame's long side, short side never below the frame's short side."""
    short_t, long_t = FRAMES[resolution]
    long_s, short_s = max(w, h), min(w, h)
    scale = min(1.0, max(long_t / long_s, short_t / short_s))
    if scale >= 1.0:
        return {"w": int(w), "h": int(h)}
    return {"w": _even(w * scale), "h": _even(h * scale)}


def target_bitrate(w: int, h: int, fps: float, resolution: str, codec: str) -> int:
    f = min(max(float(fps or 30.0), 1.0), FPS_CAP)
    bpp = BPP_HEVC[resolution] * (AVC_FACTOR if codec == "avc" else 1.0)
    return int(math.floor(bpp * w * h * 30.0 * (f / 30.0) ** FPS_EXPONENT + 0.5))


def decide(facts: Dict[str, Any], resolution: str, *, enabled_: bool = True, hevc: bool = True, avc: bool = True, uplink_bps: Optional[float] = None,
           encode_realtime: Optional[float] = None, free_bytes: Optional[int] = None) -> Dict[str, Any]:
    """The reference decision. `facts`: w, h (DISPLAYED size, rotation applied), fps, duration_s, size_bytes, hdr (HDR, 10-bit or Dolby Vision), has_video (default true).
    -> {"action": "skip", "reason": one of SKIP_REASONS} or {"action": "optimise", "profile", "codec", "w", "h", "fps", "bitrate", "est_bytes", "est_seconds", "orig_seconds"}."""
    if not enabled_:
        return {"action": "skip", "reason": "off"}
    if facts.get("has_video") is False:
        return {"action": "skip", "reason": "not_video"}
    w, h, dur, size = int(facts.get("w") or 0), int(facts.get("h") or 0), float(facts.get("duration_s") or 0.0), int(facts.get("size_bytes") or 0)
    if w <= 0 or h <= 0 or dur <= 0 or size <= 0 or resolution not in FRAMES:
        return {"action": "skip", "reason": "unknown"}
    if facts.get("hdr"):
        return {"action": "skip", "reason": "hdr"}
    if size < MIN_BYTES:
        return {"action": "skip", "reason": "small"}
    codec = "hevc" if hevc else ("avc" if avc else None)
    if codec is None:
        return {"action": "skip", "reason": "no_encoder"}
    fps = min(float(facts.get("fps") or 30.0), float(FPS_CAP))
    sz = out_size(w, h, resolution)
    src_bps = size * 8.0 / dur
    tgt = target_bitrate(sz["w"], sz["h"], fps, resolution, codec)
    if src_bps <= tgt * EFFICIENT_RATIO:   # already about as small as the copy would be
        return {"action": "skip", "reason": "efficient"}
    bps = min(tgt, int(src_bps * NEVER_BIGGER))
    est_bytes = int(bps * dur / 8.0)
    up = float(uplink_bps) if uplink_bps and uplink_bps > 0 else float(DEFAULT_UPLINK_BPS)
    rt = float(encode_realtime) if encode_realtime and encode_realtime > 0 else float(DEFAULT_ENCODE_REALTIME)
    orig_s = size * 8.0 / up
    est_s = dur / rt + est_bytes * 8.0 / up
    if est_s > MIN_GAIN * orig_s:
        return {"action": "skip", "reason": "no_gain"}
    if free_bytes is not None and free_bytes < est_bytes * 1.25 + 50 * MIB:
        return {"action": "skip", "reason": "space"}
    return {"action": "optimise", "profile": f"{resolution}-{codec}", "codec": codec, "w": sz["w"], "h": sz["h"], "fps": fps, "bitrate": int(bps), "est_bytes": est_bytes,
            "est_seconds": math.floor(est_s * 10 + 0.5) / 10.0, "orig_seconds": math.floor(orig_s * 10 + 0.5) / 10.0, "est_encode_seconds": dur / rt}


def clean_note(body: Any) -> Optional[Dict[str, Any]]:
    """The `optimised` object a phone sends with a TRANSIENT video's slot: {"orig_bytes": int, "profile": "<res>-<codec>", "w": int, "h": int}. Anything unreadable is dropped (never an error: the video
    is still added). Library (kept) uploads never carry it: they are byte-identical to the original."""
    if not isinstance(body, dict):
        return None
    o = body.get("optimised")
    if not isinstance(o, dict):
        return None
    prof = o.get("profile")
    ob = o.get("orig_bytes")
    if not isinstance(prof, str) or prof.split("-")[0] not in FRAMES or prof.split("-")[-1] not in ("hevc", "avc") or prof.count("-") != 1:
        return None
    if isinstance(ob, bool) or not isinstance(ob, int) or ob <= 0 or ob > 20_000_000_000 * 4:
        return None
    out: Dict[str, Any] = {"orig_b": ob, "prof": prof}
    for k, key in (("w", "w"), ("h", "h")):
        v = o.get(k)
        if isinstance(v, int) and not isinstance(v, bool) and 16 <= v <= 8192:
            out[key] = v
    return out


def row_fields(notes: Any) -> Dict[str, Any]:
    """The video row's support field: {"src_opt": {"n": videos optimised, "orig_bytes": total sent-from, "bytes": total sent, "profiles": [..]}}; {} when none was optimised. `notes`: [{"orig_b", "b", "prof"}]."""
    ns = [n for n in (notes or []) if isinstance(n, dict) and n.get("orig_b")]
    if not ns:
        return {}
    return {"src_opt": {"n": len(ns), "orig_bytes": int(sum(int(n["orig_b"]) for n in ns)), "bytes": int(sum(int(n.get("b") or 0) for n in ns)), "profiles": sorted({str(n.get("prof")) for n in ns if n.get("prof")})}}


def note_of(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """A library item row -> its note for [row_fields] (None when the item was not optimised)."""
    o = item.get("opt") if isinstance(item, dict) else None
    if not isinstance(o, dict) or not o.get("orig_b"):
        return None
    return {"orig_b": int(o["orig_b"]), "b": int(item.get("size_b") or 0), "prof": o.get("prof")}


def stage_default() -> bool:
    return os.environ.get("PLANS_UPLOAD_OPTIMISE_DEFAULT", "0") == "1"
