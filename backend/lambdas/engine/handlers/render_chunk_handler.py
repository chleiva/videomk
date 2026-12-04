"""Step 4 (fan-out per ~30 s chunk): render the chunk's scenes to a TS segment, unless an identical one is already cached."""
import io
import os
import re
import tempfile
import time
from typing import Any, Dict, Optional

from PIL import Image

import logging

from .. import awsio, costs, cover, edit_progress, format_options, pipeline, renderer
from ..timeline import chunk_timeline

_HASH = re.compile(r"^[0-9a-f]{24}$")


def make_image_loader(video_id: str):
    allowed = awsio.prefix(video_id) + "assets/"

    def load(key: str) -> Optional[Image.Image]:
        if not key.startswith(allowed) or ".." in key:  # timeline is data we wrote, but never trust a path
            logging.warning("IMAGE_REFUSED video=%s key=%s", video_id, key)
            return None
        return Image.open(io.BytesIO(awsio.get_bytes(key)))

    return load


def make_clip_loader(video_id: str, tmp: str):
    """Stock clips: download the normalised MP4 once per chunk, decode it to frames once."""
    allowed = awsio.prefix(video_id) + "assets/"

    def load(key: str):
        from .. import clips

        if not key.startswith(allowed) or ".." in key or not key.endswith(".mp4"):
            logging.warning("CLIP_REFUSED video=%s key=%s (only the video's own assets/ are loaded: the scene would be empty)", video_id, key)
            return None
        path = os.path.join(tmp, "clip_" + re.sub(r"[^A-Za-z0-9]", "_", key[len(allowed):]))
        with open(path, "wb") as fh:
            fh.write(awsio.get_bytes(key))
        return clips.ClipFrames(path)

    return load


def make_recording_source(video_id: str):
    """R314: where ffmpeg reads the original of a recording chunk (the checked source, engine/recording_render.source_ref): a copy in /tmp when it is small, else ranged S3 reads handed over
    on 127.0.0.1 (`source_local`). Never a signed https link here: the static ffmpeg of the arm64 render functions cannot look a host name up (live check, 1 Dec 2026)."""
    def where(src: Dict[str, Any]) -> str:
        from .. import recording_render
        return recording_render.source_local(src, video_id)

    return where


def segment_key(video_id: str, h: str, draft: bool) -> str:
    if not _HASH.match(h):
        raise ValueError("bad chunk hash")
    return f"{awsio.prefix(video_id)}segments/{'d' if draft else 'f'}_{h}.ts"


def _recording_cover(video_id: str, tl: Dict[str, Any]) -> Dict[str, Any]:
    """R314: the cover of a recording-led video is a frame of the person's recording (the frame renderer has no picture for a recording scene) under the same title design."""
    from .. import recording_render
    return recording_render.build_cover(tl, recording_render.source_local(recording_render.scene_source(tl, tl["scenes"][0]), video_id))


def ensure_cover(video_id: str, tl: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """The video's cover pictures (engine/cover.py), made here because this function already has the loaders and the catalog access the first scene needs. Named by content, so an
    edit that does not change the opening finds them. Never raises: a video without a cover is still a video (finalize copies them when they are there)."""
    try:
        ks = cover.keys(awsio.prefix(video_id), tl)
        if awsio.head(ks["og_key"]) and awsio.head(ks["own_key"]):
            return ks
        out = _recording_cover(video_id, tl) if tl.get("kind") == "recording" else None
        if out is None:
            with tempfile.TemporaryDirectory() as tmp:
                out = cover.build(tl, make_image_loader(video_id), make_clip_loader(video_id, tmp))
        awsio.put_bytes(ks["own_key"], out["own"], "image/jpeg")
        awsio.put_bytes(ks["og_key"], out["og"], "image/jpeg")   # last: its presence says both are there
        return ks
    except Exception:   # noqa: BLE001
        logging.exception("COVER_FAILED video=%s", video_id)
        return None


def _chunk_done(video_id: str, k: int, draft: bool) -> None:
    """R259: tells the row this chunk is stored (the live time left counts chunks done of all); a set that only grows, only while the video is being made, never raises."""
    if draft:
        return
    try:
        from .. import making_progress
        making_progress.chunk_done(video_id, k)
    except Exception:   # noqa: BLE001
        pass


def _chunk_started(video_id: str, k: int, draft: bool) -> None:
    """R264: tells the row this chunk has begun (the staged cancel counts it as due from here); a set that only grows, never raises, nothing for a draft or an edit."""
    if draft:
        return
    try:
        from .. import making_progress
        making_progress.chunk_started(video_id, k)
    except Exception:   # noqa: BLE001
        pass


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    if event.get("op") == "recording_selftest":   # R314: what the recording path counts on, proved on THIS function's ffmpeg (no S3 source, nothing paid: engine/recording_render.selftest)
        from .. import recording_render
        return recording_render.selftest()
    if event.get("op"):   # the per-segment watermark steps run in this function too (engine/segment_mark.py): no new function in the stack
        from . import mark_ops
        return mark_ops.run(event, context)
    t_start = time.time()
    video_id, k = str(event["video_id"]), int(event["k"])
    draft = bool(event.get("draft"))
    key = segment_key(video_id, str(event["hash"]), draft)
    first = int(event.get("lo") or 0) == 0 and int(event.get("f0") or 0) == 0 and not draft   # the chunk that opens the video makes its cover
    _chunk_started(video_id, k, draft)   # R264
    if awsio.head(key):  # same scenes, same look => reuse the segment, whatever its position in the video
        res = {"k": k, "key": key, "cached": True}
        _chunk_done(video_id, k, draft)
        if first:
            ck = ensure_cover(video_id, awsio.get_json(event["timeline_key"]))
            if ck:
                res["cover"] = ck
        return res
    if not draft:
        costs.check_total(video_id)   # R199: the TOTAL cost (tracked + render so far) is checked before this chunk spends more: past the hard cap the video fails here (CostHardCapExceeded), a finished video's edit is left alone
    tl = awsio.get_json(event["timeline_key"])
    ct = chunk_timeline(tl, int(event["lo"]), int(event["hi"]))
    if not draft and format_options.is_4k((tl.get("frame") or {}).get("resolution")):
        renderer.release_caches()   # 4K pictures are 4x the size: a warm function must not carry the last chunk's sprites and photos into this one
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "seg.ts")
        f0 = int(event.get("f0") or 0)   # a piece of a long chunk (4K, timeline.chunk_plan max_frames) starts part-way in; every other chunk at its first frame
        info = pipeline.render_chunk(ct, f0, f0 + int(event["frames"]), out, make_image_loader(video_id), draft=draft, clip_loader=make_clip_loader(video_id, tmp),
                                     recording_source=make_recording_source(video_id))
        awsio.upload(out, key, "video/mp2t", working=True)
    # GB-seconds this chunk will be billed for (wall time x the function's memory): added to the video's `c_render` just below (costs.render_cost)
    gbs = costs.priced_gbs(time.time() - t_start, context)   # R295: in x86 price units (arm64 counts 0.8)
    res = {"k": k, "key": key, "cached": False, **info, **({"gbs": gbs} if gbs > 0 else {})}
    if gbs > 0:
        costs.add_render(video_id, gbs, token="s" + costs.render_token([(key, 0)]))   # (once per segment key: a retried chunk is not counted twice) this chunk's compute goes on the video's c_render now (finalize no longer adds the sum: a finalize that timed out and ran again counted the same chunks twice)
    if first:
        ck = ensure_cover(video_id, tl)
        if ck:
            res["cover"] = ck
    _chunk_done(video_id, k, draft)
    if event.get("edit"):   # R276: this chunk of an edit was really rendered (a stored one returned above and is not counted): one write, a set that only grows
        edit_progress.chunk_done(video_id, k)
    return res
