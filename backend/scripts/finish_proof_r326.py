#!/usr/bin/env python3
"""R326 local proof (no AWS, no model, no network, USD 0): measured before/after statistics for the grade, clip consistency, overlay stills (Latin, Spanish, Arabic, Hebrew), the SPS/PPS and stitch
check, the loudness check and the render time with and without the finish layers.

  python backend/scripts/finish_proof_r326.py OUTDIR [SOURCE_MP4]

SOURCE_MP4 is an invented neutral recording (default: the R314 live test clip in the scratchpad). Writes OUTDIR/proof.json, OUTDIR/grade_sheet.png, OUTDIR/overlay_sheet.png.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, os.path.join(HERE, ".."))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from engine import final_stage as fs  # noqa: E402
from engine import media, pipeline  # noqa: E402
from engine import recording_finish as rf  # noqa: E402
from engine import recording_render as rr  # noqa: E402
from engine.timeline import chunk_plan, chunk_timeline  # noqa: E402
from tests.test_recording_finish_r326 import FF, OV, _clip, _measure_fn, _stats  # noqa: E402
from tests.test_recording_render_r314 import _frame, _frames, _pcm, _plan, _py_segment, _speech_cue, _tl  # noqa: E402

DEFAULT_SRC = "/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r314live/src/rec_es_test.mp4"


def seg(src, out, layers=None, captions=None, dur=3.0, size=(720, 1280), start=0.0, resolution="720p", measure=True):
    plan = _plan(duration=64.0 if size[1] > 1500 else dur, size=size, aspect="9:16", resolution=resolution, captions=captions,
                 spine=[{"src": "R1", "src_start": start, "src_end": start + dur, "out_start": 0.0, "out_end": dur}])
    plan["layers"] = {**plan["layers"], **(layers or {})}
    tl = _tl(plan)
    rf.attach(tl, plan, _measure_fn(src) if measure else None)
    ct = chunk_timeline(tl, 0, 1)
    t = time.time()
    pipeline.render_chunk(ct, 0, int(ct["scenes"][0]["props"]["frames"]), out, recording_source=lambda s: src)
    return tl, time.time() - t


def still(path, n, w, h):
    return Image.fromarray(_frame(path, n, (w, h)).astype(np.uint8))


def main(out_dir, src):
    os.makedirs(out_dir, exist_ok=True)
    res = {"grade": {}, "looks": {}, "group": {}, "overlay": {}}
    with tempfile.TemporaryDirectory() as tmp:
        spec = {"good": (1.0, 0.0, 128, 128), "dark": (0.45, 0.0, 128, 128), "bright": (1.0, 55.0, 128, 128), "cast": (1.0, 0.0, 141, 118), "blue": (1.0, 0.0, 166, 104)}
        clips = {}
        for k, a in spec.items():
            clips[k] = os.path.join(tmp, k + ".mp4")
            _clip(clips[k], *a)
        tiles = []
        for k in spec:
            b = os.path.join(tmp, k + "_b.ts")
            a_ = os.path.join(tmp, k + "_a.ts")
            seg(clips[k], b, {"grade": "none"}, size=(720, 1280))
            tl, _ = seg(clips[k], a_, {}, size=(720, 1280))
            sb, sa = _stats(b), _stats(a_)
            res["grade"][k] = {"params": (tl.get("finish") or {}).get("grade", {}).get("sources", {}).get("R1"), "before": sb, "after": sa, "same_bytes": open(b, "rb").read() == open(a_, "rb").read()}
            tiles.append((k, still(b, 45, 720, 1280).resize((180, 320)), still(a_, 45, 720, 1280).resize((180, 320))))
        for look in ("warm", "cool", "punchy", "faded"):
            b = os.path.join(tmp, f"lk_b_{look}.ts")
            a_ = os.path.join(tmp, f"lk_a_{look}.ts")
            seg(clips["good"], b, {"grade": "none"})
            seg(clips["good"], a_, {"grade": look})
            res["looks"][look] = {"before": _stats(b), "after": _stats(a_)}
            tiles.append((look, still(b, 45, 720, 1280).resize((180, 320)), still(a_, 45, 720, 1280).resize((180, 320))))
        sheet = Image.new("RGB", (len(tiles) * 184, 2 * 324 + 18), (30, 30, 30))
        d = ImageDraw.Draw(sheet)
        for i, (name, b, a_) in enumerate(tiles):
            sheet.paste(b, (i * 184 + 2, 16))
            sheet.paste(a_, (i * 184 + 2, 340))
            d.text((i * 184 + 4, 2), name + " (top: before, bottom: after)" if i == 0 else name, fill=(255, 255, 255))
        sheet.save(os.path.join(out_dir, "grade_sheet.png"))
        # consistency of several clips
        where = {"R1": clips["dark"], "R2": clips["good"]}
        plan = _plan(duration=6.0, size=(720, 1280), aspect="9:16", resolution="720p", spine=[{"src": "R1", "src_start": 0.0, "src_end": 3.0, "out_start": 0.0, "out_end": 3.0},
                                                                                         {"src": "R2", "src_start": 0.0, "src_end": 3.0, "out_start": 3.0, "out_end": 6.0}])
        plan["sources"].append({**plan["sources"][0], "id": "R2", "s3": {"bucket": "media-bucket", "key": "v/user-1/0123456789abcdef/second.mp4"}, "duration": 3.0})
        plan["sources"][0]["duration"] = 3.0
        tl = _tl(plan)
        rf.attach(tl, plan, lambda sid, times, props: rf.measure_source(where[sid], times, props, ffmpeg=FF, input_args=rr.input_args))
        st = tl["finish"]["grade"]["stats"]
        res["group"] = {"stats_before": st, "params": tl["finish"]["grade"]["sources"], "gap_before": round(st["R2"]["YAVG"] - st["R1"]["YAVG"], 2)}
        after = {}
        for sid in ("R1", "R2"):
            one = _plan(duration=3.0, size=(720, 1280), aspect="9:16", resolution="720p")
            one["layers"] = {}
            t1 = _tl(one)
            if tl["finish"]["grade"]["sources"].get(sid):
                t1["finish"] = {"grade": {"sources": {"R1": tl["finish"]["grade"]["sources"][sid]}}}
            p = os.path.join(tmp, f"gr_{sid}.ts")
            pipeline.render_chunk(chunk_timeline(t1, 0, 1), 0, 90, p, recording_source=lambda s, sid=sid: where[sid])
            after[sid] = _stats(p)["YAVG"]
        res["group"]["yavg_after"] = after
        res["group"]["gap_after"] = round(after["R2"] - after["R1"], 2)

        # ---- overlays on the invented recording
        W, H = 720, 1280
        spk = _speech_cue(t0=0.4)
        caps = {"language": "en", "from": "speech", "cues": [spk]}
        base = os.path.join(tmp, "o_base.ts")
        full = os.path.join(tmp, "o_full.ts")
        tl_b, t_b = seg(src, base, {"grade": "none"}, captions=caps, dur=6.0, size=(1080, 1920), start=2.0)
        ov = [{"kind": "lower_third", "text": "Ana Pérez, garden notes", "start_s": 0.5, "end_s": 5.5}, {"kind": "title", "text": "A quiet morning", "start_s": 0.5, "end_s": 3.0},
              {"kind": "callout", "text": "Day 3", "start_s": 1.0, "end_s": 5.0}]
        tl_f, t_f = seg(src, full, {"overlays": ov}, captions=caps, dur=6.0, size=(1080, 1920), start=2.0)
        py = os.path.join(tmp, "py.ts")
        n_py = _py_segment(py)
        ref = rr.parameter_sets(py)
        got = rr.parameter_sets(full)
        a0, a1 = os.path.join(tmp, "a0.m4a"), os.path.join(tmp, "a1.m4a")
        pipeline.make_audio(tl_b, [], a0, recording_source=lambda s: src)
        pipeline.make_audio(tl_f, [], a1, recording_source=lambda s: src)
        padded = os.path.join(tmp, "a1p.m4a")
        fs.pad_audio(a1, padded, 2.0)
        joined = os.path.join(tmp, "joined.mp4")
        media.mux_final([full, py], padded, joined, fps=30)
        m0, m1 = rr.measure_loudness(a0, -14.0), rr.measure_loudness(a1, -14.0)
        res["overlay"] = {"sps_equal": got[7] == ref[7], "pps_equal": got[8] == ref[8], "frames_joined": _frames(joined), "frames_expected": 180 + n_py, "audio_pcm_identical": bool(np.array_equal(_pcm(a0), _pcm(a1))),
                          "lufs_without": m0["input_i"] if m0 else None, "lufs_with": m1["input_i"] if m1 else None, "render_s_without": round(t_b, 2), "render_s_with": round(t_f, 2),
                          "finish": {k: v for k, v in (tl_f.get("finish") or {}).items() if k != "grade"}}
        # stills: with / without; Spanish and right-to-left variants
        sets = [("no overlay", base, 60), ("lower third + title + callout (EN)", full, 60), ("end of out animation", full, 150)]
        for name, text_kind in (("ES", ("Ana Pérez · jardinera", "Una mañana tranquila", "Día 3")), ("AR", ("آنا بيريز، بستانية", "صباح هادئ في الحديقة", "اليوم ٣")), ("HE", ("אנה פרז, גננית", "בוקר שקט בגינה", "יום 3"))):
            p = os.path.join(tmp, f"o_{name}.ts")
            seg(src, p, {"grade": "none", "overlays": [{"kind": "lower_third", "text": text_kind[0], "start_s": 0.5, "end_s": 5.5}, {"kind": "title", "text": text_kind[1], "start_s": 0.5, "end_s": 5.0},
                                                       {"kind": "callout", "text": text_kind[2], "start_s": 0.5, "end_s": 5.0}]}, captions=caps, dur=6.0, size=(1080, 1920), start=2.0)
            sets.append((name, p, 60))
        cell = (270, 480)
        sheet = Image.new("RGB", (len(sets) * (cell[0] + 4), cell[1] + 20), (30, 30, 30))
        d = ImageDraw.Draw(sheet)
        for i, (name, p, n) in enumerate(sets):
            sheet.paste(still(p, n, W, H).resize(cell, Image.LANCZOS), (i * (cell[0] + 4), 18))
            d.text((i * (cell[0] + 4) + 2, 3), name[:38], fill=(255, 255, 255))
        sheet.save(os.path.join(out_dir, "overlay_sheet.png"))
        for name, p, n in sets[1:2] + sets[3:]:
            still(p, n, W, H).save(os.path.join(out_dir, f"still_{name.split(' ')[0]}.png"))
    json.dump(res, open(os.path.join(out_dir, "proof.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps(res, indent=1, ensure_ascii=False)[:6000])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else DEFAULT_SRC)
