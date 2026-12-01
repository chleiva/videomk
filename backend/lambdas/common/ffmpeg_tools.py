"""Where ffmpeg and ffprobe are, and the parser of the text `ffmpeg -i` prints (R227, task 0: decoupling from the 5-second clip path).

The long-video package (`lv/media.py`, `lv/cutlist.py`) needs only these three things from what used to live in `common/vidup_media.py`. They are here, with no import of `common/vidup.py` or of any other video-clip
module, so the clip path (R203, vidup) can be retired without touching long videos. `common/vidup_media.py` imports them from here and keeps exporting the same names, so nothing else changes.

  ffmpeg_bin()          FFMPEG_BIN, else the static binary of the layer (imageio-ffmpeg wheel), else PATH
  ffprobe_bin()         FFPROBE_BIN, else PATH, else None (the Lambda layer carries only the static ffmpeg)
  parse_ffmpeg_text()   the same facts as ffprobe, from the stderr of `ffmpeg -i` (format, duration, streams, video {codec, w, h, fps, rotation}, audio {codec})
"""
import os
import re
import shutil
from typing import Any, Dict

from common import video_meta as VMETA


def ffmpeg_bin() -> str:
    env = os.environ.get("FFMPEG_BIN")
    if env and os.path.exists(env):
        return env
    try:   # the static binary of the layer (imageio-ffmpeg wheel)
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:   # noqa: BLE001
        pass
    found = shutil.which("ffmpeg")
    if not found:
        raise RuntimeError("ffmpeg not found (set FFMPEG_BIN or add imageio-ffmpeg to the layer)")
    return found


def ffprobe_bin():
    env = os.environ.get("FFPROBE_BIN")
    if env and os.path.exists(env):
        return env
    return shutil.which("ffprobe")


_DUR = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_VID = re.compile(r"Stream #\S+.*?Video:\s*([A-Za-z0-9_]+).*?,\s*(\d{2,5})x(\d{2,5})")
_FPS = re.compile(r"([\d.]+)\s*fps")
_ROT = re.compile(r"rotation of (-?[\d.]+) degrees|rotate\s*:\s*(-?\d+)")
_INPUT = re.compile(r"Input #0,\s*([^,]+(?:,[a-z0-9_]+)*?),\s*from")


def parse_ffmpeg_text(stderr: str) -> Dict[str, Any]:
    """The same facts as ffprobe from `ffmpeg -i` text (the layer has no ffprobe)."""
    inp = _INPUT.search(stderr)
    d = _DUR.search(stderr)
    dur = int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3)) if d else 0.0
    vm = _VID.search(stderr)
    streams = len(re.findall(r"^\s*Stream #", stderr, flags=re.M))
    ct = re.search(r"^\s*creation_time\s*:\s*(\S+)", stderr, flags=re.M)
    out: Dict[str, Any] = {"format": inp.group(1).strip() if inp else "", "duration": dur, "streams": streams, "video": None, "audio": None, "created": ct.group(1) if ct else None, "tags": VMETA.from_tags(VMETA.tags_from_text(stderr))}   # R352
    if vm and not re.search(r"attached pic", stderr):
        line = next((ln for ln in stderr.splitlines() if "Video:" in ln and "Stream #" in ln), "")
        fps = _FPS.search(line)
        rm = _ROT.search(stderr)
        rot = int(round(float(rm.group(1) or rm.group(2)))) % 360 if rm else 0
        w, h = int(vm.group(2)), int(vm.group(3))
        if rot in (90, 270):
            w, h = h, w
        out["video"] = {"codec": vm.group(1).lower(), "w": w, "h": h, "fps": float(fps.group(1)) if fps else 0.0, "rotation": rot}
    am = re.search(r"Stream #\S+.*?Audio:\s*([A-Za-z0-9_]+)", stderr)
    if am:
        out["audio"] = {"codec": am.group(1).lower()}
    return out
