"""Synthetic videos for the long-video tests: ffmpeg lavfi sources with KNOWN cut times (no files in the repo, no network, no model)."""
import os
import subprocess

from lv import media

# five different pictures; the cuts are at 6, 11, 18 and 22 s of a 28 s video
SCENES = (("testsrc", 6), ("smptebars", 5), ("testsrc2", 7), ("rgbtestsrc", 4), ("mandelbrot", 6))
KNOWN_CUTS = [6.0, 11.0, 18.0, 22.0]


def ff(*args, timeout=180):
    p = subprocess.run([media.ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", *args], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")[-400:]


def src(name, d, size="320x180", r=25):
    if name == "mandelbrot":
        return ["-t", str(d), "-f", "lavfi", "-i", f"mandelbrot=s={size}:r={r}:end_scale=0.5"]
    return ["-f", "lavfi", "-i", f"{name}=d={d}:s={size}:r={r}"]


def concat_video(path, scenes=SCENES, size="320x180", r=25, audio=False, extra_vf=None, enc=None, pix_fmt="yuv420p"):
    args = []
    for name, d in scenes:
        args += src(name, d, size, r)
    n = len(scenes)
    total = sum(d for _, d in scenes)
    if audio:
        args += ["-f", "lavfi", "-t", str(total), "-i", "sine=f=440:r=48000"]
    fg = "".join(f"[{i}:v]" for i in range(n)) + f"concat=n={n}:v=1:a=0" + (f",{extra_vf}" if extra_vf else "") + "[v]"
    args += ["-filter_complex", fg, "-map", "[v]"]
    if audio:
        args += ["-map", f"{n}:a", "-c:a", "aac", "-b:a", "96k"]
    args += (enc or ["-c:v", "libx264", "-g", "25"]) + ["-pix_fmt", pix_fmt, path]
    ff(*args)
    return path


def has_encoder(name):
    p = subprocess.run([media.ffmpeg(), "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=30)
    return name in p.stdout


X264_LONG_GOP = ["-c:v", "libx264", "-g", "100", "-keyint_min", "100", "-sc_threshold", "0"]      # a keyframe every 4 s and none at the cuts
X264_ONE_KEYFRAME = ["-c:v", "libx264", "-g", "9999", "-keyint_min", "9999", "-sc_threshold", "0"]  # only the first frame is a keyframe
X265 = ["-c:v", "libx265", "-g", "25", "-x265-params", "log-level=none:keyint=25:min-keyint=25:scenecut=0"]
