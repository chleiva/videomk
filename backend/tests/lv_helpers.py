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


def concat_video(path, scenes=SCENES, size="320x180", r=25, audio=False, extra_vf=None):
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
    args += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", "25", path]
    ff(*args)
    return path
