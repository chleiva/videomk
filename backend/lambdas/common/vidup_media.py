"""Video upload, the media work (docs/VIDEO_UPLOAD_2026-11-28.md section 4): look inside an untrusted file, make the one normalised copy we keep, sample frames.

Rules this module keeps:
  * ffmpeg is run with FIXED arguments only. Nothing the user sent (a name, a header, a filter, a codec option) ever reaches a command line; the file is always
    `src` in a work folder we made, and `-protocol_whitelist file` stops a playlist or a container from fetching anything else;
  * the container and the video codec must be on the lists in common/vidup.py; sizes, length and frame rate are bounded BEFORE any decode;
  * the kept copy carries no metadata at all (no GPS, no device, no title, no chapters, no extra streams), is at most 5 s, at most 1080p-class, 30 fps, H.264, silent.
"""
import io
import json
import os
import random
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Sequence, Tuple

from common import vidup as V
from common import video_meta as VMETA
from common.ffmpeg_tools import _DUR, _FPS, _INPUT, _ROT, _VID, ffmpeg_bin, ffprobe_bin, parse_ffmpeg_text   # noqa: F401 - R227: moved to common/ffmpeg_tools.py (no clip-path import), re-exported here unchanged

RUN_TIMEOUT_S = 90
THREADS = 4   # the analysis function has about 3.5 vCPU (6 GB; 8 GB with 6 threads measured only 1.2 s faster); 4K HEVC decoding is the longest step and is the one that scales with them


class Remote:
    """A RAW library video read where it lies: a signed https URL of an object of ours, read by ffmpeg with ranged requests (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 4). The input
    format is forced (`mov` or `matroska`, never guessed from the bytes, so a playlist or a concat file cannot make ffmpeg open another address) and only https may be opened; `http` is allowed in tests only."""

    def __init__(self, url: str, fmt: str):
        if fmt not in ("mov", "matroska"):
            raise ValueError("input format")
        self.url, self.fmt = url, fmt

    def __str__(self) -> str:
        return self.url


def _ca_file() -> Optional[str]:
    try:
        import botocore
        p = os.path.join(os.path.dirname(botocore.__file__), "cacert.pem")
        return p if os.path.exists(p) else None
    except Exception:   # noqa: BLE001
        return None


def _protocols() -> str:
    return "https,tcp,tls,crypto" + (",http" if os.environ.get("VIDUP_ALLOW_HTTP") == "1" else "")


def _inp(src: Any, *, ss: Optional[float] = None, t: Optional[float] = None, threads: Optional[int] = None) -> List[str]:
    """The input part of an ffmpeg command: whitelist, forced format and network timeout for a Remote, the file whitelist for a local path; then the optional seek (-ss: fast, before -i),
    the length to read and the thread bound, then `-i`. Every value is a constant or a number we computed."""
    a = ["-protocol_whitelist", "file"]
    if isinstance(src, Remote):
        a = ["-protocol_whitelist", _protocols(), "-f", src.fmt, "-rw_timeout", "30000000"]
        ca = _ca_file()
        if ca and str(src).startswith("https:"):
            a += ["-ca_file", ca]   # the static ffmpeg's TLS library does not know where the system keeps its roots: give it the bundle that ships with boto3 (S3's certificate chain is in it)
    if threads:
        a += ["-threads", str(threads)]
    if ss:
        a += ["-ss", f"{max(0.0, ss):.2f}"]
    if t:
        a += ["-t", f"{t:g}"]
    return a + ["-i", str(src)]


class Rejected(Exception):
    """The file cannot be used. `code` is stable (the apps map it to wording): not_video, container, codec, too_long, too_big, too_small, fps, no_video, unreadable."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


def _run(cmd: List[str], timeout: int = RUN_TIMEOUT_S) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)


# ----------------------------------------------------------------------------- probe
def _rotation(stream: Dict[str, Any]) -> int:
    tags = (stream.get("tags") or {}).get("rotate")
    if tags is not None:
        try:
            return int(float(tags)) % 360
        except ValueError:
            pass
    for sd in stream.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                return int(round(float(sd["rotation"]))) % 360
            except (TypeError, ValueError):
                pass
    return 0


def _fraction(s: Any) -> float:
    try:
        a, b = str(s).split("/")
        return float(a) / float(b) if float(b) else 0.0
    except (ValueError, ZeroDivisionError):
        try:
            return float(s)
        except (TypeError, ValueError):
            return 0.0


def parse_ffprobe(doc: Dict[str, Any]) -> Dict[str, Any]:
    """ffprobe's JSON (-show_format -show_streams) -> {format, duration, streams, video: {codec,w,h,fps,rotation}, audio: {codec} | None}. w/h are the DISPLAYED size (rotation applied)."""
    fmt = doc.get("format") or {}
    streams = doc.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    out: Dict[str, Any] = {"format": str(fmt.get("format_name") or ""), "duration": float(fmt.get("duration") or (video or {}).get("duration") or 0.0), "streams": len(streams), "video": None, "audio": None,
                           "created": str((fmt.get("tags") or {}).get("creation_time") or "") or None, "tags": VMETA.from_tags(fmt.get("tags"))}   # R352: place and local time of the container
    if video:
        rot = _rotation(video)
        w, h = int(video.get("width") or 0), int(video.get("height") or 0)
        if rot in (90, 270):
            w, h = h, w
        out["video"] = {"codec": str(video.get("codec_name") or ""), "w": w, "h": h, "fps": _fraction(video.get("avg_frame_rate") or video.get("r_frame_rate")), "rotation": rot}
    if audio:
        out["audio"] = {"codec": str(audio.get("codec_name") or "")}
    return out


def probe(path: Any) -> Dict[str, Any]:
    """Facts about the file as the tools see it (a local path, or a `Remote`). Raises Rejected('not_video') when the tools cannot read it at all."""
    fp = ffprobe_bin()
    try:
        if fp:
            proc = _run([fp, "-v", "error", *_inp(path)[:-2], "-print_format", "json", "-show_format", "-show_streams", str(path)], timeout=60 if isinstance(path, Remote) else 30)
            if proc.returncode != 0:
                raise Rejected("not_video")
            return parse_ffprobe(json.loads(proc.stdout.decode("utf-8", "replace") or "{}"))
        proc = _run([ffmpeg_bin(), "-hide_banner", "-nostdin", *_inp(path)], timeout=60 if isinstance(path, Remote) else 30)   # exits 1 (no output file): the facts are in the text
        text = proc.stderr.decode("utf-8", "replace")
        if "Invalid data found" in text or "Stream #" not in text:
            raise Rejected("not_video")
        return parse_ffmpeg_text(text)
    except subprocess.TimeoutExpired:
        raise Rejected("unreadable", "probe timeout") from None
    except ValueError:
        raise Rejected("not_video") from None


def validate(info: Dict[str, Any], max_seconds: float = V.MAX_SOURCE_SECONDS, used: Optional[float] = None) -> Dict[str, Any]:
    """Raises Rejected for anything outside the limits; returns the facts the record keeps: {w, h, source_duration, duration, fps, has_audio, aspect, orientation, container, codec}.
    `max_seconds`: the longest source (a phone clip: 10 minutes; a RAW library video: V.LIBRARY_MAX_SOURCE_SECONDS)."""
    fmt = info.get("format") or ""
    if fmt not in V.CONTAINERS_OK:
        raise Rejected("container", fmt[:40])
    v = info.get("video")
    if not v:
        raise Rejected("no_video")
    if v["codec"] not in V.CODECS_OK:
        raise Rejected("codec", str(v["codec"])[:20])
    if int(info.get("streams") or 0) > 8:
        raise Rejected("unreadable", "too many streams")
    w, h = int(v["w"]), int(v["h"])
    if min(w, h) < V.MIN_SIDE:
        raise Rejected("too_small")
    if max(w, h) > V.MAX_SIDE or w * h > V.MAX_PIXELS:
        raise Rejected("too_big", "dimensions")
    dur = float(info.get("duration") or 0.0)
    if dur <= 0.0:
        raise Rejected("unreadable", "no duration")
    if dur > max_seconds:
        raise Rejected("too_long")
    fps = float(v.get("fps") or 0.0)
    if fps > V.MAX_FPS:
        raise Rejected("fps")
    used = min(V.USED_SECONDS if used is None else used, dur)   # `used`: the length this clip was made for (V.rec_used_seconds)
    return {"w": w, "h": h, "source_duration": round(dur, 2), "duration": round(used, 2), "fps": round(fps, 2) if fps else None, "has_audio": bool(info.get("audio")),
            "aspect": V.aspect_label(w, h), "orientation": V.orientation(w, h), "container": fmt.split(",")[0], "codec": v["codec"]}


# ----------------------------------------------------------------------------- the one kept copy
def mezzanine_scale(w: int, h: int, long_side: int = V.MEZZ_LONG_SIDE) -> Tuple[int, int]:
    """Output size: the same shape, even numbers, the long side at most `long_side`; a smaller clip keeps its own size (never enlarged)."""
    k = min(1.0, long_side / float(max(w, h)))
    return max(2, int(w * k) // 2 * 2), max(2, int(h * k) // 2 * 2)


def transcode(src: Any, out: str, info: Dict[str, Any], start: float = 0.0, used: Optional[float] = None) -> None:
    """src -> out: H.264 mp4, the FIRST `used` SECONDS only (default V.USED_SECONDS, at most V.HARD_MAX_USED_SECONDS), displayed orientation baked in, <=1080p-class, 30 fps at most, yuv420p,
    NO audio, NO metadata, faststart. Every argument is a constant or a number we computed. Raises Rejected('unreadable') if ffmpeg fails or produces nothing."""
    used = float(min(V.HARD_MAX_USED_SECONDS, V.USED_SECONDS if used is None else used))
    ow, oh = mezzanine_scale(info["w"], info["h"])
    cmd = [ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", *_inp(src, ss=start, t=used, threads=THREADS),   # only `used` s are decoded (from `start`, 0 for a phone clip); -threads before -i bounds the decoder (a 4K 10-bit HEVC clip needs 1.4 GB unbounded, 0.85 GB with 2)
           "-map", "0:v:0", "-an", "-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1",
           "-vf", f"scale={ow}:{oh}:flags=bilinear,setsar=1,fps={V.MEZZ_FPS}", "-t", f"{used:g}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-profile:v", "high", "-threads", str(THREADS),
           "-fflags", "+bitexact", "-flags:v", "+bitexact", "-movflags", "+faststart", "-fs", str(mezz_max_bytes(used)), "-f", "mp4", out]
    try:
        proc = _run(cmd, timeout=int(max(RUN_TIMEOUT_S, used * 6)))   # 90 s up to 15 s of video, 120 s for 20 s (a 4K60 HEVC decode is the slow case; the function allows 240 s)
    except subprocess.TimeoutExpired:
        raise Rejected("unreadable", "transcode timeout") from None
    if proc.returncode != 0 or not os.path.exists(out) or os.path.getsize(out) < 1000:
        raise Rejected("unreadable", "transcode failed")


MEZZ_BYTES_PER_SECOND = 4_000_000   # the ceiling of the kept copy: 20 MB for 5 s as before (a 1080p30 crf 23 copy is 0.3 to 1.5 MB a second), the same allowance per second for a longer clip


def mezz_max_bytes(used: float) -> int:
    return int(max(20_000_000, float(used) * MEZZ_BYTES_PER_SECOND))


def extract_audio(src: Any, out: str, start: float = 0.0, used: Optional[float] = None) -> bool:
    """The `used` seconds of the clip's sound (from `start`) as a small AAC file (mono, 24 kHz, no metadata). False when there is no usable sound (no stream, silent decode failure)."""
    used = float(min(V.HARD_MAX_USED_SECONDS, V.USED_SECONDS if used is None else used))
    cmd = [ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", *_inp(src, ss=start, t=used),
           "-map", "0:a:0", "-vn", "-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1", "-ac", "1", "-ar", "24000", "-c:a", "aac", "-b:a", "48k",
           "-t", f"{used:g}", "-fflags", "+bitexact", "-movflags", "+faststart", "-f", "mp4", out]
    try:
        proc = _run(cmd)
    except subprocess.TimeoutExpired:
        return False
    return proc.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 500


# ----------------------------------------------------------------------------- frames
ANALYSIS_FPS = 10        # the change detector looks at 10 small grey pictures a second
GRID_W, GRID_H = 32, 18
MAX_FRAMES = 9           # the most frames ever sent to a model for one clip (cost cap)
MAX_PEAKS = 3            # the most change moments picked; each gives the frame before and the frame after the change
PEAK_SPACING_S = 0.4     # two picked changes are at least this far apart
MIN_CHANGE = 8.0         # mean grey-level difference (0-255) between consecutive pictures below which nothing counts as a change (a static or slowly moving clip has none)


def change_scores(path: str, duration: float) -> List[float]:
    """scores[i] = mean absolute grey difference between analysis picture i and i-1 (scores[0] = 0), pictures taken at 10 per second from the start. Deterministic: the same file
    always gives the same list (fixed decode, fixed 32x18 area-averaged grey frames)."""
    cmd = [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-nostdin", "-protocol_whitelist", "file", "-t", f"{max(0.2, duration):.2f}", "-i", path, "-an",
           "-vf", f"fps={ANALYSIS_FPS},scale={GRID_W}:{GRID_H}:flags=area,format=gray", "-f", "rawvideo", "-"]
    proc = _run(cmd, timeout=40)
    size = GRID_W * GRID_H
    raw = proc.stdout
    pics = [raw[i:i + size] for i in range(0, len(raw) - size + 1, size)]
    out = [0.0]
    for prev, cur in zip(pics, pics[1:]):
        out.append(sum(abs(x - y) for x, y in zip(prev, cur)) / float(size))
    return out


def choose_times(duration: float, scores: Sequence[float], total: int = MAX_FRAMES) -> List[float]:
    """Which moments go to the checks AND the description (the same frames for both), chosen by the picture itself, never at random:
      1  the first frame and the last frame, always
      2  the top change moments (hard cuts, a sudden flash or new content): the frame just BEFORE and just AFTER each, at most MAX_PEAKS, at least PEAK_SPACING_S apart,
         only scores >= MIN_CHANGE; ties broken by the earlier time
      3  the rest evenly spaced over the clip (this is all there is for a static clip: first, last and 7 evenly spaced)
    At most `total` times, sorted, distinct (>= 0.2 s apart). Pure function of (duration, scores): reproducible and cacheable by the file's hash."""
    d = max(0.2, float(duration))
    last = round(max(0.0, d - 0.05), 2)
    times = {0.0, last}
    ranked = sorted(((-s, i) for i, s in enumerate(scores) if i > 0 and s >= MIN_CHANGE))
    picked: List[float] = []
    for _neg, i in ranked:
        t = i / float(ANALYSIS_FPS)
        if t > last or any(abs(t - p) < PEAK_SPACING_S for p in picked):
            continue
        picked.append(t)
        if len(picked) >= MAX_PEAKS:
            break
    for t in sorted(picked):
        for x in (round(max(0.0, t - 1.0 / ANALYSIS_FPS), 2), round(min(last, t), 2)):
            if len(times) < total - 1:
                times.add(x)
    for n in (8, 16, 32):   # fill: evenly spaced, coarse grid first, skipping what is too close to a chosen frame
        for j in range(n + 1):
            t = round(last * j / n, 2)
            if len(times) < total and all(abs(t - x) >= 0.2 for x in times):
                times.add(t)
    return sorted(times)[:total]


def select_times(path: str, duration: float, total: int = MAX_FRAMES) -> List[float]:
    try:
        scores = change_scores(path, duration)
    except Exception:   # noqa: BLE001 - no scores: the fixed fallback frames (still deterministic)
        scores = []
    return choose_times(duration, scores, total)


def frame_jpeg(path: Any, t: float, side: int = 512) -> bytes:
    """One frame at time t as a JPEG whose long side is at most `side` (a local path or a `Remote`: the seek reads only the index and the frames around t)."""
    cmd = [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-nostdin", *_inp(path, ss=t), "-frames:v", "1",
           "-vf", f"scale='if(gt(iw,ih),min({side},iw),-2)':'if(gt(iw,ih),-2,min({side},ih))'", "-q:v", "4", "-f", "image2pipe", "-vcodec", "mjpeg", "-"]
    proc = _run(cmd, timeout=60 if isinstance(path, Remote) else 30)
    if proc.returncode != 0 or len(proc.stdout) < 200:
        raise Rejected("unreadable", "frame")
    return proc.stdout


_SPLIT = re.compile(rb"(?<=\xff\xd9)(?=\xff\xd8)")


def frames(path: str, times: Sequence[float], side: int = 512) -> List[Tuple[float, bytes]]:
    """The frames at `times` of the kept copy (30 fps), in ONE decode pass (select by frame number, MJPEG on a pipe) instead of one process per frame. A moment past the last
    decodable frame is simply missing; fewer than 3 frames is `unreadable`."""
    want = sorted({max(0, int(round(t * V.MEZZ_FPS))) for t in times})
    pick = "+".join(f"eq(n\\,{n})" for n in want)
    cmd = [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-nostdin", "-protocol_whitelist", "file", "-threads", str(THREADS), "-i", path, "-an",
           "-vf", f"fps={V.MEZZ_FPS},select='{pick}',scale='if(gt(iw,ih),min({side},iw),-2)':'if(gt(iw,ih),-2,min({side},ih))'", "-fps_mode", "passthrough", "-q:v", "4", "-f", "image2pipe", "-vcodec", "mjpeg", "-"]
    proc = _run(cmd, timeout=40)
    jpegs = [j for j in _SPLIT.split(proc.stdout) if len(j) >= 200] if proc.returncode == 0 else []
    by_n = dict(zip(want, jpegs))   # the filter emits the chosen frames in order; the ones past the end are the missing tail
    out = [(t, by_n[max(0, int(round(t * V.MEZZ_FPS)))]) for t in times if max(0, int(round(t * V.MEZZ_FPS))) in by_n]
    if len(out) < 3:
        raise Rejected("unreadable", "too few frames")
    return out


def contact_sheet(samples: Sequence[Tuple[float, bytes]], cell: int = 400, cols: int = 3) -> bytes:
    """One JPEG with the sampled frames in a grid (cells fit in cell x cell, each labelled with its time). This is the only picture the checking model is given."""
    from PIL import Image, ImageDraw
    ims = []
    for t, raw in samples:
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        im.thumbnail((cell, cell))
        ims.append((t, im))
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * cell), (20, 20, 20))
    for i, (t, im) in enumerate(ims):
        x, y = (i % cols) * cell + (cell - im.width) // 2, (i // cols) * cell + (cell - im.height) // 2
        sheet.paste(im, (x, y))
        d = ImageDraw.Draw(sheet)
        label = f"{t:.1f}s"
        d.rectangle((x, y, x + 8 * len(label) + 8, y + 16), fill=(0, 0, 0))
        d.text((x + 4, y + 2), label, fill=(255, 255, 255))
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=80, optimize=True)
    return buf.getvalue()


def poster(raw: bytes, side: int = 360) -> bytes:
    from PIL import Image
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    im.thumbnail((side, side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=76, optimize=True)   # re-encoded: no metadata carried over
    return buf.getvalue()


# ----------------------------------------------------------------------------- the add-time sample of a RAW library video (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 4)
SAMPLE_FIRST_S = 5          # one frame a second over the first seconds: what a video made from this file would most likely show
SPREAD_MIN_S = 12.0         # a file longer than this also gets single frames spread over its body
SPREAD_AT = (0.25, 0.5, 0.75)
SAMPLE_MAX = SAMPLE_FIRST_S + len(SPREAD_AT)


def spread_times(duration: float) -> List[float]:
    """Where the body of a long file is sampled: 25, 50 and 75 % of its length (none for a file of up to 12 s). A pure function of the duration: the same file is always sampled the same way."""
    d = float(duration)
    return [round(d * f, 1) for f in SPREAD_AT] if d > SPREAD_MIN_S else []


def first_frames(src: Any, side: int = 720) -> List[Tuple[float, bytes]]:
    """The first seconds of a file (a local path or a `Remote`) at one frame a second, in ONE decode pass of at most SAMPLE_FIRST_S seconds. -> [(t, jpeg)], at least one."""
    cmd = [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-nostdin", *_inp(src, t=SAMPLE_FIRST_S, threads=THREADS), "-an", "-sn", "-dn",
           "-vf", f"fps=1,scale='if(gt(iw,ih),min({side},iw),-2)':'if(gt(iw,ih),-2,min({side},ih))'", "-frames:v", str(SAMPLE_FIRST_S), "-fps_mode", "passthrough", "-q:v", "4", "-f", "image2pipe", "-vcodec", "mjpeg", "-"]
    proc = _run(cmd, timeout=60 if isinstance(src, Remote) else 40)
    jpegs = [j for j in _SPLIT.split(proc.stdout) if len(j) >= 200] if proc.returncode == 0 else []
    if not jpegs:
        raise Rejected("unreadable", "no frames")
    return [(float(i), j) for i, j in enumerate(jpegs[:SAMPLE_FIRST_S])]


def pick_poster(frames: Sequence[Tuple[float, bytes]]) -> int:
    """Index of the frame that makes the poster: the first that is neither near-black nor flat (a fade-in or a title card is skipped), else the one with the most contrast. Deterministic."""
    from PIL import Image, ImageStat
    best, best_i = -1.0, 0
    for i, (_t, raw) in enumerate(frames):
        im = Image.open(io.BytesIO(raw)).convert("L")
        im.thumbnail((64, 64))
        st = ImageStat.Stat(im)
        mean, sd = float(st.mean[0]), float(st.stddev[0])
        if mean >= 20 and sd >= 5:
            return i
        if sd > best:
            best, best_i = sd, i
    return best_i


def sample(src: Any, duration: float) -> List[Tuple[float, bytes]]:
    """The add-time sample: the first seconds plus the spread frames of a long file (a spread frame that cannot be read is simply missing). At most SAMPLE_MAX frames."""
    out = first_frames(src)
    for t in spread_times(duration):
        try:
            out.append((t, frame_jpeg(src, t, side=720)))
        except Exception:   # noqa: BLE001 - a missing spread frame never fails the add; the first seconds are always there
            continue
    return out[:SAMPLE_MAX]
