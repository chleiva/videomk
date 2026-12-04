"""ffmpeg plumbing: encode a frame range to a segment, stitch segments with -c copy, mix audio, mux.

Segments are MPEG-TS with a fixed GOP and closed GOPs, so any number of independently rendered
chunks concatenate byte-for-byte with `-c copy` (no re-encode, seconds not minutes).
"""
import os
import shutil
import subprocess
import tempfile
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


def ffmpeg_bin() -> str:
    env = os.environ.get("FFMPEG_BIN")
    if env and os.path.exists(env):
        return env
    try:  # bundled static binary shipped by the layer (imageio-ffmpeg wheel)
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    found = shutil.which("ffmpeg")
    if not found:
        raise RuntimeError("ffmpeg not found (set FFMPEG_BIN or add imageio-ffmpeg to the layer)")
    return found


def ffprobe_duration(path: str) -> float:
    """Duration via ffmpeg itself (a static ffprobe is not bundled in the layer)."""
    proc = subprocess.run([ffmpeg_bin(), "-hide_banner", "-i", path], capture_output=True, text=True)
    for line in proc.stderr.splitlines():
        if "Duration:" in line:
            h, m, s = line.split("Duration:")[1].split(",")[0].strip().split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    raise RuntimeError(f"could not read duration of {path}")


UHD_PIXELS = 2560 * 1440   # a frame with more pixels than this is encoded with the 4K settings (docs/FOUR_K.md)
UHD_CRF = int(os.environ.get("UHD_CRF", "21"))
UHD_PRESET = os.environ.get("UHD_PRESET", "veryfast")
UHD_MAXRATE_K = int(os.environ.get("UHD_MAXRATE_K", "24000"))   # a ceiling for busy footage: bounds the file (12 min <= about 2.2 GB) without touching ordinary scenes


def encode_settings(width: int, height: int, draft: bool = False) -> Dict[str, Any]:
    """The x264 settings for a frame size. Up to 1080p: exactly what it always was (CRF 20 veryfast, draft CRF 28 ultrafast; profile and level left to x264).
    4K: High profile at level 5.1 (3840x2160 at 30 fps; every player and platform that takes 4K H.264 takes it), CRF 21 with a bitrate ceiling."""
    if draft:
        return {"crf": 28, "preset": "ultrafast", "extra": []}
    if width * height > UHD_PIXELS:
        return {"crf": UHD_CRF, "preset": UHD_PRESET,
                "extra": ["-profile:v", "high", "-level:v", "5.1", "-maxrate", f"{UHD_MAXRATE_K}k", "-bufsize", f"{UHD_MAXRATE_K * 2}k"]}
    return {"crf": 20, "preset": "veryfast", "extra": []}


def segment_encoder_args(*, gop: int, crf: int = 20, preset: str = "veryfast", threads: int = 0, extra: Sequence[str] = (), start_time: float = 0.0) -> List[str]:
    """The encoder and muxer arguments of EVERY render segment, from `-c:v` to `-f mpegts` (the output path comes after). One list for the Python frame renderer (`encode_segment`) and for a
    recording chunk that ffmpeg cuts straight from the original (engine/recording_render.py, R314): segments made with the same arguments from frames of the same size, rate and colour tags
    carry the same SPS and PPS, which is what lets the final stage join them with `-c copy`."""
    return [
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p", *extra,
        "-g", str(gop), "-keyint_min", str(gop), "-sc_threshold", "0", "-bf", "2",
        "-x264-params", "open-gop=0", "-threads", str(threads),
        "-output_ts_offset", f"{start_time:.6f}", "-muxdelay", "0", "-muxpreload", "0",
        "-f", "mpegts",
    ]


def encode_segment(
    frames: Iterable[bytes],
    out_path: str,
    *,
    width: int,
    height: int,
    fps: int,
    start_time: float,
    gop: int,
    crf: int = 20,
    preset: str = "veryfast",
    threads: int = 0,
    extra: Sequence[str] = (),
) -> int:
    """Encode raw rgb24 frames into an MPEG-TS segment whose timestamps start at `start_time`. `extra`: more encoder options (4K: profile, level, bitrate ceiling)."""
    cmd = [
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
        *segment_encoder_args(gop=gop, crf=crf, preset=preset, threads=threads, extra=extra, start_time=start_time), out_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    n = 0
    try:
        assert proc.stdin is not None
        for fr in frames:
            proc.stdin.write(fr)
            n += 1
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg encode failed: {err[-800:]}")
    return n


def _video_frames(list_path: str) -> Optional[int]:
    """The number of video frames of a concat list, read by a stream-copy pass to null (no decode: well under a second for a long video). None when it cannot be read."""
    try:
        proc = subprocess.run([ffmpeg_bin(), "-hide_banner", "-v", "error", "-nostdin", "-f", "concat", "-safe", "0", "-i", list_path, "-map", "0:v:0", "-c", "copy",
                               "-f", "null", "-progress", "pipe:1", "-nostats", "-"], capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.SubprocessError):
        return None
    frames = [ln.split("=", 1)[1].strip() for ln in proc.stdout.splitlines() if ln.startswith("frame=")]
    return int(frames[-1]) if proc.returncode == 0 and frames and frames[-1].isdigit() and int(frames[-1]) > 0 else None


def _mux_length(list_path: str, audio_path: str, fps: int) -> Optional[float]:
    """The length of the muxed file: the shorter of the video and the audio, as `-shortest` meant. `-shortest` itself (ffmpeg 7, threaded pipeline) now and then drops the
    LAST video frame when both streams end together (about 1 run in 10 on a 20 s recording: 599 frames for 600); an explicit `-t` never does. None: fall back to `-shortest`."""
    n = _video_frames(list_path)
    if not n or fps <= 0:
        return None
    length = n / float(fps)
    try:
        length = min(length, ffprobe_duration(audio_path))
    except (RuntimeError, ValueError, OSError):
        return None
    return length if length > 0 else None


def mux_final(segments: Sequence[str], audio_path: Optional[str], out_path: str, *, fps: int) -> None:
    """Concatenate TS segments (stream copy) and mux the mixed audio into a faststart MP4 as long as the shorter of the two (the audio is cut at the video's end)."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as lst:
        for s in segments:
            lst.write(f"file '{s}'\n")
        list_path = lst.name
    try:
        cmd = [ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", list_path]
        if audio_path:
            length = _mux_length(list_path, audio_path, fps)
            cmd += ["-i", audio_path, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy", *(["-t", f"{length:.6f}"] if length else ["-shortest"])]
        else:
            cmd += ["-map", "0:v:0"]
        cmd += ["-c:v", "copy", "-movflags", "+faststart", out_path]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg mux failed: {proc.stderr[-800:]}")
    finally:
        os.unlink(list_path)


MIX_SAMPLE_RATE = 44100     # the final mix: 44.1 kHz stereo AAC at MIX_BITRATE (what `mix_audio` has always written)
MIX_BITRATE = "192k"
LOUDNESS_TP = -1.5          # true peak ceiling (dBTP) and loudness range of the final mix's levelling (EBU R128)
LOUDNESS_LRA = 11


def loudness_filter(lufs: float, measured: Optional[Dict[str, Any]] = None) -> str:
    """The levelling of the final mix as an ffmpeg filter chain: integrated loudness `lufs`, true peak -1.5 dB, back at 44.1 kHz. Without `measured` it is the one-pass filter `mix_audio` has
    always used (byte for byte). With `measured` (the numbers a first pass of the same filter printed: input_i, input_tp, input_lra, input_thresh, target_offset) the same target is reached with
    ONE constant gain where that is possible (`linear=true`): nothing is compressed, which is what a person's own voice wants (engine/recording_render.py, R314)."""
    base = f"loudnorm=I={lufs:g}:TP={LOUDNESS_TP:g}:LRA={LOUDNESS_LRA:g}"
    if measured:
        base += (f":measured_I={float(measured['input_i']):.2f}:measured_TP={float(measured['input_tp']):.2f}:measured_LRA={float(measured['input_lra']):.2f}"
                 f":measured_thresh={float(measured['input_thresh']):.2f}:offset={float(measured.get('target_offset') or 0.0):.2f}:linear=true")
    return f"{base},aresample={MIX_SAMPLE_RATE}"


def measure_loudnorm(path: str, lufs: float, timeout: int = 180) -> Optional[Dict[str, float]]:
    """First pass of the two-pass levelling: what loudnorm measures on the whole file (input_i, input_tp, input_lra, input_thresh, target_offset), or None when it cannot be read."""
    import json
    import math

    try:
        proc = subprocess.run([ffmpeg_bin(), "-hide_banner", "-nostdin", "-i", path, "-af", f"loudnorm=I={lufs:g}:TP={LOUDNESS_TP:g}:LRA={LOUDNESS_LRA:g}:print_format=json", "-f", "null", "-"],
                              capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        text = proc.stderr
        m = json.loads(text[text.rindex("{"): text.rindex("}") + 1])
        vals = {k: float(m[k]) for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")}
        return vals if proc.returncode == 0 and all(math.isfinite(v) for v in vals.values()) else None
    except Exception:   # noqa: BLE001
        return None


def peak_db(path: str, timeout: int = 120) -> Optional[float]:
    """Highest sample level of a file in dB (ffmpeg volumedetect); -inf for digital silence, None when it cannot be read."""
    import re

    try:
        proc = subprocess.run([ffmpeg_bin(), "-hide_banner", "-nostdin", "-i", path, "-vn", "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        m = re.search(r"max_volume:\s*(-?[\d.]+|-inf) dB", proc.stderr)
        return None if not m else (float("-inf") if m.group(1) == "-inf" else float(m.group(1)))
    except Exception:   # noqa: BLE001
        return None


def mix_audio(
    narration_wav: str,
    music_wav: Optional[str],
    sfx_wav: Optional[str],
    out_path: str,
    *,
    duration: float,
    music_volume: float = 0.22,
    duck: bool = True,
    swells: Sequence[Tuple[float, float]] = (),
    swell_gain: float = 2.2,
    loudness_lufs: Optional[float] = None,
    clip_wav: Optional[str] = None,
    clip_volume: float = 0.85,
) -> None:
    """(`clip_wav`: the person's own clips' sound, already placed on the timeline, ducked under the narration like the music; docs/VIDEO_UPLOAD_2026-11-28.md.)
    Narration + (ducked) music + sfx -> AAC. Music is faded in/out and ducked under speech. With `loudness_lufs` the whole mix is levelled to that integrated
    loudness (EBU R128, true peak -1.5 dB): -14 is what YouTube plays at, so a video neither jumps nor gets turned down when it is published."""
    inputs = ["-i", narration_wav]
    graph: List[str] = []
    labels = ["[nar]"]
    taps = (["[nar_sc]"] if (music_wav and duck) else []) + (["[nar_sc2]"] if clip_wav else [])   # copies of the narration that the music and the clip sound listen to
    graph.append(f"[0:a]aresample=44100,aformat=channel_layouts=stereo,asplit={1 + len(taps)}[nar]{''.join(taps)}" if taps else "[0:a]aresample=44100,aformat=channel_layouts=stereo[nar]")
    idx = 1
    if music_wav:
        inputs += ["-stream_loop", "-1", "-i", music_wav]
        fade_out_at = max(0.0, duration - 2.5)
        # while nobody is speaking (a silent beat) the music comes up, with 0.8 s ramps so it breathes in and out
        lift = "".join(f",volume='1+({swell_gain}-1)*clip(min((t-{a:.3f})/0.8,({b:.3f}-t)/0.8),0,1)':eval=frame" for a, b in swells if b - a > 1.0)
        graph.append(
            f"[{idx}:a]aresample=44100,aformat=channel_layouts=stereo,volume={music_volume}{lift},atrim=0:{duration:.3f},"
            f"afade=t=in:d=1.5,afade=t=out:st={fade_out_at:.3f}:d=2.5[mus]"
        )
        if duck:
            graph.append("[mus][nar_sc]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=450:makeup=1[musd]")
            labels.append("[musd]")
        else:
            labels.append("[mus]")
        idx += 1
    if sfx_wav:
        inputs += ["-i", sfx_wav]
        graph.append(f"[{idx}:a]aresample=44100,aformat=channel_layouts=stereo[sfx]")
        labels.append("[sfx]")
        idx += 1
    if clip_wav:
        inputs += ["-i", clip_wav]
        graph.append(f"[{idx}:a]aresample=44100,aformat=channel_layouts=stereo,volume={clip_volume}[clp]")
        graph.append("[clp][nar_sc2]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=300:makeup=1[clpd]")
        labels.append("[clpd]")
        idx += 1
    two_pass = loudness_lufs is not None
    # Levelling is TWO-pass on the finished mix (R-eng-fixes): the one-pass loudnorm measured the narration alone window by window and, with the bed and clip sound added after it
    # was fitted, left the integrated loudness about 0.5 to 1 LU above target. Now: mix at unity (limiter only) -> measure the whole mix -> one constant gain (linear loudnorm) -> AAC.
    graph.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:normalize=0,alimiter=limit=0.95,atrim=0:{duration:.3f}[out]")
    final = out_path
    if two_pass:
        stage = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        stage.close()
        final = stage.name
    enc = ["-c:a", "pcm_s16le"] if two_pass else ["-c:a", "aac", "-b:a", "192k"]
    cmd = [ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", *inputs, "-filter_complex", ";".join(graph), "-map", "[out]", *enc, final]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg audio mix failed: {proc.stderr[-800:]}")
        if two_pass:
            level_to_target(final, out_path, float(loudness_lufs))
    finally:
        if two_pass:
            try:
                os.unlink(final)
            except OSError:
                pass
    return


def level_to_target(src: str, out_path: str, lufs: float) -> None:
    """src (a PCM mix) -> AAC at `lufs` integrated: measure, apply ONE constant gain (linear loudnorm, true peak ceiling kept), encode; then check the ENCODED file and, if the
    codec or limiter moved it by more than 0.15 LU, re-encode with the difference added (one correction at most)."""
    m = measure_loudnorm(src, lufs)
    aac = ["-c:a", "aac", "-b:a", MIX_BITRATE, "-ar", str(MIX_SAMPLE_RATE), "-ac", "2"]

    def run(af: str) -> None:
        proc = subprocess.run([ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", src, "-af", af, *aac, out_path], capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg audio mix failed: {proc.stderr[-800:]}")

    if not m or m["input_i"] <= -50.0:
        run(loudness_filter(lufs) if not m else "anull")
        return
    chain = loudness_filter(lufs, m)
    run(chain)
    got = measure_loudnorm(out_path, lufs)
    if got and abs(got["input_i"] - lufs) > 0.15:
        gain = lufs - got["input_i"]
        room = LOUDNESS_TP - got["input_tp"]          # never push the true peak over the ceiling
        gain = min(gain, room) if gain > 0 else gain
        if abs(gain) > 0.02:
            run(f"{chain},volume={gain:.3f}dB")


def extract_frame(video_path: str, t: float, out_png: str) -> None:
    proc = subprocess.run([ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", video_path, "-frames:v", "1", out_png],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[-400:])
