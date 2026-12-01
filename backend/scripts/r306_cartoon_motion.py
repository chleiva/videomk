#!/usr/bin/env python3
"""R306: clips, frame strips and joint curves of the cartoon motion (local, USD 0). usage: motion.py clip|strip|curves ..."""
import csv, math, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import r306_cartoon_harness as hz
from PIL import Image
from engine.scenes.elements import presenter as el
from engine import vector_presenter as vp

LINE = "Hello! Today we look at how rain is made. First the sun warms the sea, then clouds form, and finally the drops fall. Isn't that great?"


def tl_for(aspect, kind, n, mode, motion, dur=9.0, backdrop="ground_floor"):
    fr, tl, sc = hz.timeline(aspect, kind, n, backdrop, mode, dur)
    tl["cartoon_motion"] = motion
    return fr, tl, sc


def clip(aspect, kind, n, mode, motion, out, t0=0.0, t1=6.0, scale=None):
    fr, tl, sc = tl_for(aspect, kind, n, mode, motion)
    r = hz.renderer(tl)
    first = r._draw_spec(sc, t0).convert("RGB")
    w, h = first.size
    if scale:
        w2, h2 = (int(w * scale) // 2 * 2, int(h * scale) // 2 * 2)
    else:
        w2, h2 = w, h
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", "30", "-i", "-", "-vf", f"scale={w2}:{h2}", "-c:v", "libx264", "-crf", "23", "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
    n_f = int((t1 - t0) * 30)
    t = time.time()
    for i in range(n_f):
        im = first if i == 0 else r._draw_spec(sc, t0 + i / 30.0).convert("RGB")
        p.stdin.write(im.tobytes())
    p.stdin.close(); p.wait()
    ms = (time.time() - t) * 1000 / n_f
    print(f"{out} {n_f} frames {ms:.0f} ms/frame {os.path.getsize(out) / 1e6:.2f} MB")
    return ms


def strip(aspect, kind, n, mode, motion, out, t0=1.0, t1=5.0, step=4, cols=10):
    fr, tl, sc = tl_for(aspect, kind, n, mode, motion)
    r = hz.renderer(tl)
    ims = []
    for i in range(0, int((t1 - t0) * 30), step):
        im = r._draw_spec(sc, t0 + i / 30.0).convert("RGB")
        im.thumbnail((420, 420))
        ims.append(im)
    w, h = ims[0].size
    rows = -(-len(ims) // cols)
    sh = Image.new("RGB", (cols * w, rows * h))
    for k, im in enumerate(ims):
        sh.paste(im, ((k % cols) * w, (k // cols) * h))
    sh.save(out, quality=80)


def curves(who, motion, out_csv, dur=9.0, speaking=True, n=1, aspect="16:9", kind="talk", mode="v1"):
    """Per-frame pose values of one character for the sample line."""
    fr, tl, sc = tl_for(aspect, kind, n, mode, motion, dur)
    props = sc["props"]
    ctx = hz.ctx_for(fr, mode)
    try:
        ctx.cartoon_motion = motion
    except Exception:
        pass
    lay = el.layout(props, ctx)
    figs = lay.get("figures")
    fig = next((f for f in figs if f["character"] == who), None) if figs else None
    ch = vp.load_cached(who, 1.0, el.CAST[who]["size"])
    l2 = {**lay, **({"x": fig["x"], "ppu": fig["ppu"], "ground": fig["ground"], "lift": fig["lift"], "side": "left" if fig["content_side"] > 0 else "right"} if fig else {})}
    room = el.rooms(l2, fig, ch.g, el.CAST[who]["size"], fr.W, el.CARD_PAD)
    perf = el.performance(props, dur, l2["lift"], l2["side"], who, fig["slot"], fig["toward"], fig["content_side"], room=room, geom=ch.g, style=motion) if fig else el.performance(props, dur, l2["lift"], l2["side"], room=room, geom=ch.g, style=motion)
    rows = []
    for i in range(int(dur * 30)):
        t = i / 30.0
        pose, ex = perf.pose(t, ch.g)
        sk = vp.solve(ch.g, pose)
        row = {"t": round(t, 4), "upper_l": pose["arms"][0][0], "fore_l": pose["arms"][0][1], "wrist_l": pose["wrist"][0], "upper_r": pose["arms"][1][0], "fore_r": pose["arms"][1][1], "wrist_r": pose["wrist"][1],
               "dx": pose["dx"], "dy": pose["dy"], "lean": pose["lean"], "torso_sy": pose["torso_sy"], "shrug": pose["shrug"], "head_tilt": pose["head_tilt"], "head_dy": pose["head_dy"], "head_dx": pose["head_dx"],
               "look_x": pose["look"][0], "look_y": pose["look"][1], "blink": int(bool(pose["blink"])), "mouth": pose["mouth"], "hand_l": pose["hand_shape"][0], "hand_r": pose["hand_shape"][1]}
        for k in ("hand_l", "hand_r", "elbow_l", "elbow_r", "wrist_l", "wrist_r"):
            v = sk.get(k) if isinstance(sk, dict) else None
            if v is not None and k.startswith(("wrist", "elbow")):
                row[k + "_x" if not k.startswith("wrist") else "wr" + k[5:] + "_x"] = v[0]; row[k + "_y" if not k.startswith("wrist") else "wr" + k[5:] + "_y"] = v[1]
        rows.append(row)
    with open(out_csv, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    return rows, perf


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "clip":
        clip(a[1], a[2], int(a[3]), a[4], a[5], a[6], float(a[7]) if len(a) > 7 else 0.0, float(a[8]) if len(a) > 8 else 6.0, float(a[9]) if len(a) > 9 else None)
    elif a[0] == "strip":
        strip(a[1], a[2], int(a[3]), a[4], a[5], a[6])
    elif a[0] == "curves":
        rows, perf = curves(a[1], a[2], a[3], n=int(a[4]) if len(a) > 4 else 1, mode=a[2])
        print(perf.gestures, perf.beats[:6], sorted(rows[0].keys()))
