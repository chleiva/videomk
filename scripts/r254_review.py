#!/usr/bin/env python3
"""R254 review helper (local, free): from a finished check's folder (video.mp4, plan.json, timeline_r1.json) make the contact sheet (>= 15 frames with their times), the phone-size MP4 (< 3 MB) and a per-scene table:
type, what is shown, the clip with its own sound (`clip_audio`), narration words, the narration's start/end inside the scene and the audio energy (RMS dB) of the scene's seconds, so that "a speech clip plays alone with its
own sound and the narration comes before it" can be checked from numbers when nobody can listen.

  python3 scripts/r254_review.py DIR OUT_PREFIX [--frames 18] [--width 1280]
"""
import argparse
import json
import os
import re
import subprocess
import sys


def sh(*a):
    return subprocess.run(a, capture_output=True, text=True)


def dur_of(path):
    return float(sh("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path).stdout.strip() or 0)


def rms_db(path, t0, t1):
    r = sh("ffmpeg", "-hide_banner", "-ss", f"{t0:.2f}", "-t", f"{max(0.1, t1 - t0):.2f}", "-i", path, "-vn", "-af", "volumedetect", "-f", "null", "-")
    m = re.search(r"mean_volume: (-?[\d.]+|-inf) dB", r.stderr)
    return None if not m or m.group(1) == "-inf" else float(m.group(1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("prefix")
    ap.add_argument("--frames", type=int, default=18)
    ap.add_argument("--width", type=int, default=1280)
    a = ap.parse_args()
    video = os.path.join(a.dir, "video.mp4")
    d = dur_of(video)
    # contact sheet: n frames evenly spaced, tiled 6 per row, the time printed on each
    n = a.frames
    cols = 6
    rows = (n + cols - 1) // cols
    tmp = a.prefix + "_frames"
    os.makedirs(tmp, exist_ok=True)
    w = 320 if a.width >= 1000 else 180
    for i in range(n):
        t = d * (i + 0.5) / n
        sh("ffmpeg", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1", "-vf", f"scale={w}:-2,drawtext=text='{t:.0f}s':x=4:y=4:fontsize=18:fontcolor=white:box=1:boxcolor=black@0.6", os.path.join(tmp, f"f{i:02d}.jpg"))
    r = sh("ffmpeg", "-loglevel", "error", "-y", "-framerate", "1", "-i", os.path.join(tmp, "f%02d.jpg"), "-vf", f"tile={cols}x{rows}", "-frames:v", "1", "-q:v", "6", a.prefix + "_contact_sheet.jpg")
    print("sheet", os.path.getsize(a.prefix + "_contact_sheet.jpg") // 1024, "KB", r.stderr[:100])
    # phone-size mp4
    sc = "scale=-2:360" if a.width >= 1000 else "scale=360:-2"
    sh("ffmpeg", "-loglevel", "error", "-y", "-i", video, "-vf", sc, "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "48k", "-ac", "1", "-movflags", "+faststart", a.prefix + "_phone.mp4")
    print("phone", os.path.getsize(a.prefix + "_phone.mp4") // 1024, "KB")
    # per-scene table from the timeline
    tl_path = os.path.join(a.dir, "timeline_r1.json")
    if not os.path.exists(tl_path):
        return
    tl = json.load(open(tl_path))
    scenes = tl.get("scenes") or []
    out = []
    for i, s in enumerate(scenes):
        t0 = float(s.get("start", 0))
        t1 = t0 + float(s.get("duration", 0) or 0)
        pr = s.get("props") or {}
        words = s.get("words") or []
        nar = {"words": len(words), "from": round(t0 + float(words[0][1]) + 0.0, 2), "to": round(t0 + float(words[-1][2]), 2), "text": " ".join(w[0] for w in words)[:90]} if words else None
        out.append({"i": i, "type": s.get("type"), "t0": round(t0, 2), "t1": round(t1, 2), "clip": pr.get("asset", "").rsplit("/", 1)[-1] if pr.get("user_clip") else None, "clip_audio": bool(pr.get("clip_audio")), "photo": pr.get("photo") or pr.get("photos"),
                    "silent": bool(s.get("silent")), "narration": nar, "has_narration_audio": bool(s.get("audio_key")), "rms_db": rms_db(video, t0, t1) if t1 - t0 > 0.2 else None})
    json.dump({"duration": d, "scenes": out, "top_keys": list(tl)[:30]}, open(a.prefix + "_scenes.json", "w"), indent=1)
    for o in out:
        print(o)


if __name__ == "__main__":
    sys.exit(main())
