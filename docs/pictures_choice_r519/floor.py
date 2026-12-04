"""Replay of a DRAFT picture floor (design section of the review) on four saved plans. Offline, USD 0.
argv[1] = worktree backend/lambdas, argv[2] = worktree backend/tests/fixtures, argv[3] = the AI-news plan json."""
import json
import sys

sys.path.insert(0, sys.argv[1])
from engine import art_direction  # noqa: E402

PIC = {"image", "gallery", "clip", "map", "photo_frame", "photo_collage", "montage"}
F = sys.argv[2]
cases = [("AI news 292666c3", sys.argv[3], None),
         ("Silk Road R510", F + "/qa_r510/silkroad_r510.json", "plan"), ("Silk Road R490", F + "/qa_r490/silkroad_r490.json", "plan"),
         ("Apollo 11 R464", F + "/qa_r464/apollo_r464.json", "plan")]
for name, path, key in cases:
    p = json.load(open(path))
    p = p[key] if key else p
    beats = p["beats"]
    n = len(beats)
    pic = [((b.get("scene") or {}).get("type") in PIC) for b in beats]
    run = best = 0
    srun = sbest = 0.0
    for b, x in zip(beats, pic):
        s = art_direction.beat_seconds(b)
        run, srun = (0, 0.0) if x else (run + 1, srun + s)
        best, sbest = max(best, run), max(sbest, srun)
    tot = sum(art_direction.beat_seconds(b) for b in beats) or 1
    share_s = sum(art_direction.beat_seconds(b) for b, x in zip(beats, pic) if x) / tot
    on_ok = sum(pic) * 2 >= n and pic[0] and best <= 2
    vis_ok = sum(pic) * 3 >= 2 * n and best <= 2
    print(json.dumps({"plan": name, "beats": n, "picture_beats": sum(pic), "first_is_picture": pic[0], "longest_run_beats": best, "longest_run_s": round(sbest, 1),
                      "picture_seconds_share": round(share_s, 2), "floor_1_in_2": "pass" if on_ok else "FAIL", "visual_tier_2_in_3": "pass" if vis_ok else "FAIL"}))
