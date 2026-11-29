#!/usr/bin/env python3
"""Scene-pass benchmark on synthetic sources with KNOWN cuts (slice 2, docs/LONG_VIDEO_SUMMARIZATION_SLICE2_2026-11-29.md section 2). No model, no network, no AWS; writes only the files you ask for.

  scripts/lv_scene_bench.py gen OUT.mp4 --codec h264|hevc|hevc10|x264 --size 3840x2160 --bitrate 30M [--gop 30]    a 180 s file, 12 segments of 15 s, cuts at 15, 30 ... 165 s, light noise
  scripts/lv_scene_bench.py run FILE.mp4 [--method fast|full] [--threads 3]                                       times lv.scenes.detect, reports the real-time multiple, recall of the 11 cuts, memory
The hardware encoders (h264_videotoolbox / hevc_videotoolbox) make a 4K file in two minutes on a Mac; `x264` is the software fallback. Delete the files when done (4K: 450 to 670 MB each).
"""
import argparse
import json
import os
import resource
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend", "lambdas"))

SRC = ["testsrc", "smptebars", "testsrc2", "rgbtestsrc", "mandelbrot", "testsrc2"]


def gen(a) -> int:
    w, h = (int(x) for x in a.size.split("x"))
    args, fg = [], []
    for i in range(12):
        n = SRC[i % 6]
        args += ["-t", "15", "-f", "lavfi", "-i", "mandelbrot=s=1920x1080:r=30:end_scale=0.5"] if n == "mandelbrot" else ["-f", "lavfi", "-i", f"{n}=d=15:s=1920x1080:r=30"]
        fg.append(f"[{i}:v]{'hue=h=120,hflip' if i // 6 else 'null'}[s{i}]")
    fmt = "p010le" if a.codec == "hevc10" else "yuv420p"
    fg.append("".join(f"[s{i}]" for i in range(12)) + f"concat=n=12:v=1:a=0,noise=alls=5:allf=t,scale={w}:{h}:flags=bicubic,format={fmt}[v]")
    enc = {"h264": ["-c:v", "h264_videotoolbox", "-profile:v", "high", "-b:v", a.bitrate], "hevc": ["-c:v", "hevc_videotoolbox", "-tag:v", "hvc1", "-b:v", a.bitrate],
           "hevc10": ["-c:v", "hevc_videotoolbox", "-profile:v", "main10", "-tag:v", "hvc1", "-b:v", a.bitrate], "x264": ["-c:v", "libx264", "-preset", "veryfast", "-threads", "3", "-crf", "24"]}[a.codec]
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin"] + args + ["-filter_complex", ";".join(fg), "-map", "[v]", "-r", "30"] + enc + ["-g", str(a.gop), "-an", a.out]
    return subprocess.run(cmd).returncode


def run(a) -> int:
    from lv import media, scenes
    info = media.probe(a.file)
    t0 = time.time()
    r = scenes.detect(a.file, info["duration_s"], method=a.method, info=info, threads=a.threads)
    wall = time.time() - t0
    cuts = [c["t"] for c in r["cuts"]]
    known = [15.0 * i for i in range(1, 12)]
    hit = sum(any(abs(c - k) <= 0.25 for c in cuts) for k in known)
    print(json.dumps({"file": os.path.basename(a.file), "codec": info.get("codec"), "size": f"{info['width']}x{info['height']}", "bit_depth": info.get("bit_depth"), "method": r["method"], "wall_s": round(wall, 2),
                      "x_real": round(info["duration_s"] / wall, 1), "recall": f"{hit}/11", "extra_cuts": [c for c in cuts if not any(abs(c - k) <= 0.25 for k in known)], "frames_decoded_at_10fps": r["frames_analysed"],
                      "examined_s": r["refined_s"], "max_rss_mb_ffmpeg": round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1e6), "max_rss_mb_python": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6)}))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen")
    g.add_argument("out")
    g.add_argument("--codec", default="h264", choices=["h264", "hevc", "hevc10", "x264"])
    g.add_argument("--size", default="1920x1080")
    g.add_argument("--bitrate", default="10M")
    g.add_argument("--gop", type=int, default=30)
    r = sub.add_parser("run")
    r.add_argument("file")
    r.add_argument("--method", default="fast", choices=["fast", "full"])
    r.add_argument("--threads", type=int, default=3)
    a = ap.parse_args(argv)
    return gen(a) if a.cmd == "gen" else run(a)


if __name__ == "__main__":
    sys.exit(main())
