"""R435: writes tests/fixtures/upload_optimise_vectors.json, the golden vectors of the upload-optimise decision (common/upload_optimise.py `decide`). The Android JVM tests (and the iOS and web ones later)
read the same file, so the three clients cannot drift from the server's reference. Run: python backend/scripts/upload_optimise_vectors_r435.py (from the repo root). Deterministic, USD 0."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from common import upload_optimise as U  # noqa: E402

MB = 1024 * 1024


def f(w, h, fps, dur, mbps, hdr=False, **kw):
    """facts from a bitrate in Mbit/s (all streams)"""
    return {"w": w, "h": h, "fps": fps, "duration_s": dur, "size_bytes": int(mbps * 1e6 * dur / 8), "hdr": hdr, **kw}


CASES = [
    # the owner's recording: 2160x3840 HEVC 61 Mbit/s, 85 s, selected output 1080p
    ("owner 4K portrait HEVC 61 Mbps to 1080p", f(2160, 3840, 30, 85.06, 61.3), "1080p", {}),
    ("owner 4K portrait to 2160p keeps 3840", f(2160, 3840, 30, 85.06, 61.3), "2160p", {}),
    ("owner 4K portrait to 720p", f(2160, 3840, 30, 85.06, 61.3), "720p", {}),
    ("4K30 landscape H.264 60 Mbps 20 s to 1080p", f(3840, 2160, 30, 20, 60), "1080p", {}),
    ("4K60 landscape 100 Mbps 30 s to 1080p (60 fps kept)", f(3840, 2160, 60, 30, 100), "1080p", {}),
    ("4K60 landscape 100 Mbps to 2160p", f(3840, 2160, 60, 30, 100), "2160p", {}),
    ("1080p30 H.264 17 Mbps 60 s to 1080p", f(1920, 1080, 30, 60, 17), "1080p", {}),
    ("1080p30 12 Mbps 60 s is already efficient", f(1920, 1080, 30, 60, 12), "1080p", {}),
    ("1080p60 40 Mbps 30 s to 1080p", f(1920, 1080, 60, 30, 40), "1080p", {}),
    ("1080p vertical 9:16 20 Mbps to 1080p", f(1080, 1920, 30, 40, 20), "1080p", {}),
    ("720p source 20 Mbps to 1080p is never upscaled", f(1280, 720, 30, 60, 20), "1080p", {}),
    ("4:3 4000x3000 to 1080p keeps short side 1440", f(4000, 3000, 30, 30, 80), "1080p", {}),
    ("21:9 3440x1440 to 1080p keeps the 1080 short side", f(3440, 1440, 30, 30, 80), "1080p", {}),
    ("120 fps slow motion is capped at 60", f(1920, 1080, 120, 20, 80), "1080p", {}),
    ("HDR is skipped", f(3840, 2160, 30, 30, 80, hdr=True), "1080p", {}),
    ("small file is skipped", f(1920, 1080, 30, 4, 12), "1080p", {}),
    ("unknown size is skipped", {"w": 0, "h": 0, "fps": 30, "duration_s": 0, "size_bytes": 0}, "1080p", {}),
    ("knob off", f(3840, 2160, 30, 30, 60), "1080p", {"enabled_": False}),
    ("no hardware HEVC: H.264 at 1.6x", f(3840, 2160, 30, 30, 60), "1080p", {"hevc": False}),
    ("no hardware encoder at all", f(3840, 2160, 30, 30, 60), "1080p", {"hevc": False, "avc": False}),
    ("fast uplink 200 Mbps: no gain", f(3840, 2160, 30, 85, 61), "1080p", {"uplink_bps": 200_000_000}),
    ("slow uplink 8 Mbps: gain", f(3840, 2160, 30, 85, 61), "2160p", {"uplink_bps": 8_000_000}),
    ("slow encoder 0.5x: no gain at 20 Mbps", f(3840, 2160, 30, 60, 60), "2160p", {"encode_realtime": 0.5}),
    ("not enough free space", f(3840, 2160, 30, 85, 61), "1080p", {"free_bytes": 100 * MB}),
    ("not a video", {"has_video": False, "w": 100, "h": 100, "duration_s": 5, "size_bytes": 100 * MB}, "1080p", {}),
]


def build():
    out = []
    for name, facts, res, kw in CASES:
        out.append({"name": name, "facts": facts, "resolution": res, "options": kw, "expect": U.decide(facts, res, **kw)})
    return {"version": U.VERSION, "tuning": U.tuning(), "cases": out}


def main():
    doc = build()
    path = os.path.join(HERE, "..", "tests", "fixtures", "upload_optimise_vectors.json")
    with open(path, "w") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
        fh.write("\n")
    for c in doc["cases"]:
        e = c["expect"]
        print(f"{c['name'][:58]:58s} {e['action']:8s}", e.get("reason") or f"{e['profile']} {e['w']}x{e['h']} {e['fps']:.0f}fps {e['bitrate']/1e6:.1f}Mbps est {e['est_bytes']/1e6:.0f}MB {e['est_seconds']}s vs {e['orig_seconds']}s")


if __name__ == "__main__":
    main()
