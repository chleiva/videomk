"""R201: a long (or 4K) video must be able to finish (docs/LONG_RENDER_COST_AND_FINALIZE_2026-11-29.md).

* c_render counted the render of a video twice when its finalize ran again (QA 29 Nov: USD 13.00 for a render of USD 6.50): idempotent now.
* The watermark pass over the whole master took 2 to 2.9 s per second of 4K in ONE function (limit 15 minutes: a 12-minute 4K video can never finish). It is cut per cached segment, in
  parallel (engine/segment_mark.py); the finalize step only concatenates. Proven with real ffmpeg: the per-segment result is the whole-master result (same frames, same mark, same ink).
* A finalize timeout is deterministic: never retried, ends with the failure code FinalizeTimeout.
* The server says how long a video takes (common/eta.py), by length and resolution, from measured wall times.
"""
import json
import os
import subprocess

import numpy as np
import pytest
from PIL import Image

from common import eta
from engine import costs, final_stage as fs, media, segment_mark as sm
from engine.frame import Frame
from engine.renderer import output_size

HERE = os.path.dirname(__file__)
ROOT = os.path.abspath(os.path.join(HERE, ".."))


# ======================================================================== cost: a finalize that runs again does not count the render twice
def test_render_compute_is_counted_once_per_run(aws):
    aws.Table("Videos").put_item(Item={"video_id": "v1"})
    parts = [("generation/v2/v1/segments/f_a.ts", 1441.86), ("generation/v2/v1/segments/f_b.ts", 2000.0)]
    tok = costs.render_token(parts)
    first = costs.add_render("v1", 3441.86, token=tok)
    again = costs.add_render("v1", 3441.86, token=tok)   # the Step Functions retry, a recovery or a resume: the same render result
    assert first == pytest.approx(3441.86 * 0.0000166667, abs=1e-5) and again == 0.0
    it = aws.Table("Videos").get_item(Key={"video_id": "v1"})["Item"]
    assert float(it["render_gbs"]) == pytest.approx(3441.86) and float(it["c_render"]) == pytest.approx(first, abs=1e-5)
    other = costs.render_token([("generation/v2/v1/segments/f_c.ts", 10.0)])   # a different run (an edit) counts
    assert other != tok and costs.add_render("v1", 10.0, token=other) > 0
    assert float(aws.Table("Videos").get_item(Key={"video_id": "v1"})["Item"]["render_gbs"]) == pytest.approx(3451.86)
    assert costs.add_render("v1", 5.0) > 0 and costs.add_render("v1", 5.0) > 0   # without a token it adds, as before
    assert costs.render_token(list(reversed(parts))) == tok   # the order of the Map results does not matter


def test_the_measured_cost_of_the_12_minute_4k_video_is_one_render_not_two():
    gbs = 390118.89   # the 170 chunks of the QA run (sum of the `gbs` each reported), counted twice by the finalize that ran twice
    assert costs.render_cost(gbs) == pytest.approx(6.50, abs=0.01) and costs.render_cost(2 * gbs) == pytest.approx(13.00, abs=0.01)


def test_try_again_forgets_the_billed_tokens():
    import video_retry
    assert "render_billed" in video_retry.COST_ATTRS


# ======================================================================== which samples belong to which segment
@pytest.mark.parametrize("frames", [[120] * 6, [139, 94, 166, 111, 127, 130, 98], [7, 8, 1, 200, 3, 77]])
def test_every_brightness_sample_belongs_to_exactly_one_segment(frames):
    fps, total = 30, sum(frames)
    seen, s = [], 0
    for n in frames:
        for k, i in sm.ticks_in(s, n, fps, total):
            assert 0 <= i < n and sm.tick_frame(k, fps) == s + i
            seen.append(k)
        s += n
    want = [k for k in range(0, total) if sm.tick_frame(k, fps) < total]
    assert seen == [k for k in want if sm.tick_frame(k, fps) < total] and len(seen) == len(set(seen))   # in order, none twice, none missing


def test_the_time_shift_moves_the_expression_to_the_segments_own_clock():
    spec = {"mode": "videomk", "presence": "moments", "windows": [[10.0, 14.0]]}
    env = fs.envelope_expr(spec, 60.0)
    shifted = sm.shift(env, 9.0)
    assert "T" in env and "(T+9.000000)" in shifted and sm.shift("clip(x,0,1)", 3.0) == "clip(x,0,1)"   # only the variable T is replaced

    def ev(expr, t):   # the same tiny interpreter idea as the final stage tests: ffmpeg's clip/min/max on floats
        py = expr.replace("clip(", "_clip(").replace("min(", "_min(").replace("max(", "_max(")
        return eval(py, {"_clip": lambda x, a, b: max(a, min(b, x)), "_min": min, "_max": max, "T": t})
    for t in (0.0, 1.0, 2.5, 4.9):   # segment time t = global time - 9
        assert ev(shifted, t) == pytest.approx(fs.envelope(spec, 60.0, 9.0 + t), abs=1e-9)


def test_which_segments_show_the_mark():
    wins = [(1.2, 5.8), (31.0, 35.6)]
    assert [sm.shows(wins, a, a + 4.0) for a in (0.0, 4.0, 8.0, 28.0, 32.0, 36.0)] == [True, True, False, True, True, False]
    assert sm.shows(None, 100.0, 104.0) and not sm.shows([], 0.0, 4.0)
    assert not sm.shows([(4.0, 8.0)], 0.0, 4.0)   # a window starting where the segment ends shows nothing in it


def test_fanout_is_chosen_by_the_work_of_the_final_stage():
    def tl(res, seconds, wm=True):
        w, h = (3840, 2160) if res == "2160p" else (1920, 1080)
        return {"scenes": [], "duration": seconds, "width": w, "height": h, "fps": 30, **({"watermark": {"mode": "videomk", "presence": "always"}} if wm else {})}
    assert sm.fanout_wanted(tl("2160p", 720)) and sm.fanout_wanted(tl("2160p", 30)) and not sm.fanout_wanted(tl("2160p", 20))
    assert sm.fanout_wanted(tl("1080p", 720)) and sm.fanout_wanted(tl("1080p", 120)) and not sm.fanout_wanted(tl("1080p", 63))
    assert not sm.fanout_wanted(tl("2160p", 720, wm=False)) and not sm.fanout_wanted(tl("2160p", 720), mode="preview")


# ======================================================================== real ffmpeg: the per-segment mark is the whole-master mark
def _segments(tmp, n=4, seconds=2.0, fps=30, size=(1280, 720)):
    """Synthetic master segments encoded like the render's (IDR first, timestamps from 0, MPEG-TS): moving colour test pattern, a bright and a dark stretch under the mark."""
    enc = media.encode_settings(size[0], size[1], False)
    out = []
    for i in range(n):
        p = os.path.join(tmp, f"seg_{i:03d}.ts")
        vf = "eq=brightness=0.35" if i == 1 else "eq=brightness=-0.15"
        subprocess.run([media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=size={size[0]}x{size[1]}:rate={fps}:duration={seconds}", "-vf", f"hue=h={i * 30},{vf}",
                        "-c:v", "libx264", "-preset", enc["preset"], "-crf", str(enc["crf"]), "-pix_fmt", "yuv420p", "-g", str(fps * 2), "-keyint_min", str(fps * 2), "-sc_threshold", "0", "-bf", "2",
                        "-x264-params", "open-gop=0", "-output_ts_offset", "0", "-muxdelay", "0", "-muxpreload", "0", "-f", "mpegts", p], check=True)
        out.append(p)
    return out


def _timeline(n, seconds, spec, fps=30):
    scenes = [{"id": f"s{i}", "type": "title", "start": i * seconds, "duration": seconds, "props": {"title": "x"}, "words": []} for i in range(n)]
    return {"scenes": scenes, "theme": "midnight", "captions": True, "duration": n * seconds, "width": 1280, "height": 720, "fps": fps, "outro": False,
            "frame": {"aspect": "16:9", "resolution": "720p"}, "watermark": spec}


def _run_new(tl, segs, audio, tmp, monkeypatch, frames):
    monkeypatch.setattr(sm, "spans", lambda t, mode="final": [{"k": i, "s": i * frames, "n": frames} for i in range(len(segs))])
    size = output_size(tl, False)
    spec = fs.spec_of(tl)
    art = sm._art(tl, spec, size, None)
    total = frames * len(segs)
    probes = [{"k": i, "m": sm.probe(p, art.rect_px, size, {"s": i * frames, "n": frames}, tl["fps"], total)} for i, p in enumerate(segs)]
    plan = sm.make_plan(tl, probes)
    body = []
    for i, p in enumerate(segs):
        if not plan["visible"][i]:
            body.append(p)
            continue
        o = os.path.join(tmp, f"m_{i:03d}.ts")
        sm.mark_segment(p, o, tl, plan, plan["spans"][i], None, tmp)
        body.append(o)
    out = os.path.join(tmp, "new.mp4")
    info = sm.assemble(tl, plan, body, audio, out, tmp=tmp)
    return out, plan, info, probes


def _frames_at(path, times, tmp, tag):
    out = []
    for t in times:
        p = os.path.join(tmp, f"{tag}_{t}.png")
        media.extract_frame(path, t, p)
        out.append(np.asarray(Image.open(p).convert("RGB"), np.int16))
    return out


def _count_frames(path):
    proc = subprocess.run([media.ffmpeg_bin(), "-hide_banner", "-i", path, "-map", "0:v:0", "-c", "copy", "-f", "null", "-"], capture_output=True, text=True)
    line = [l for l in proc.stderr.splitlines() if "frame=" in l][-1]
    return int(line.split("frame=")[1].split()[0])


@pytest.mark.parametrize("presence,card", [("always", True), ("moments", False)])
def test_the_mark_drawn_per_segment_is_the_mark_drawn_over_the_master(tmp_path, monkeypatch, presence, card):
    n, seconds, fps = 4, 2.0, 30
    tmp = str(tmp_path)
    segs = _segments(tmp, n, seconds, fps)
    spec = {"mode": "videomk", "style": "lockup", "presence": presence, "opacity": 0.9, "size": "medium", "end_card": card, **({"windows": [[0.5, 3.1]]} if presence == "moments" else {})}
    tl = _timeline(n, seconds, spec, fps)
    audio = os.path.join(tmp, "mix.m4a")
    subprocess.run([media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=330:duration={n * seconds}", "-c:a", "aac", audio], check=True)
    master = os.path.join(tmp, "master.mp4")
    media.mux_final(segs, audio, master, fps=fps)
    old = os.path.join(tmp, "old.mp4")
    fs.export(tl, master, audio, old, draft=False, tmp=tmp)

    new, plan, info, probes = _run_new(tl, segs, audio, tmp, monkeypatch, int(seconds * fps))
    assert info["end_card"] is card
    assert abs(media.ffprobe_duration(new) - media.ffprobe_duration(old)) < 0.1                       # the same length (with the card when asked)
    assert _count_frames(new) == _count_frames(old)                                                   # the same frames
    # the brightness probe per segment sees what the probe over the master sees
    whole = fs.sample_brightness(master, sm._art(tl, fs.spec_of(tl), output_size(tl, False), None).rect_px, output_size(tl, False))
    per = {int(k): m for p in probes for k, m in p["m"]}
    diffs = sorted(abs(per[k] - whole[k]) for k in range(min(len(whole), len(per))))   # a tick on a hard cut may fall on the frame before or after it (the master probe rounds timestamps): a few ticks differ, the rest agree
    assert len(per) >= len(whole) - 1 and diffs[len(diffs) // 2] < 0.005 and sum(1 for d in diffs if d > 0.04) <= max(1, len(diffs) // 10)
    # the picture: the mark is where and as strong as in the whole-master result; the rest is the master
    times = [0.4, 1.0, 2.5, 3.0, 5.0, 7.0]
    mst = _frames_at(master, times, tmp, "m")
    for t, a, b, c in zip(times, mst, _frames_at(old, times, tmp, "o"), _frames_at(new, times, tmp, "n")):
        assert float(np.abs(b - c).max(axis=2).mean()) < 3.0, f"t={t}: the per-segment video differs from the whole-master video"
        if presence == "always" and 0.8 < t < 7.2:   # the mark is visible: it changed the master in both
            assert float(np.abs(a - c).max(axis=2).max()) > 60
    if presence == "moments":
        assert plan["visible"] == [True, True, False, False]   # the windows touch the first two segments only
        untouched = _frames_at(new, [5.0, 7.0], tmp, "u")   # a segment without a visible mark is the cached one itself: not re-encoded
        for a, b in zip(_frames_at(master, [5.0, 7.0], tmp, "um"), untouched):
            assert float(np.abs(a - b).max(axis=2).mean()) < 2.0


def test_ink_follows_the_brightness_of_the_whole_video_not_of_a_segment(tmp_path, monkeypatch):
    """The ink schedule (white or ink mark) is worked out from every segment's samples together, exactly as one pass over the master would do it: the plan carries the same flips."""
    n, seconds, fps = 4, 2.0, 30
    tmp = str(tmp_path)
    segs = _segments(tmp, n, seconds, fps)
    spec = {"mode": "videomk", "style": "lockup", "presence": "always", "opacity": 0.9, "size": "medium"}
    tl = _timeline(n, seconds, spec, fps)
    master = os.path.join(tmp, "master.mp4")
    media.mux_final(segs, None, master, fps=fps)
    size = output_size(tl, False)
    art = sm._art(tl, fs.spec_of(tl), size, None)
    whole = fs.ink_schedule(fs.sample_brightness(master, art.rect_px, size), tl["scenes"], tl["duration"])
    monkeypatch.setattr(sm, "spans", lambda t, mode="final": [{"k": i, "s": i * 60, "n": 60} for i in range(n)])
    probes = [{"k": i, "m": sm.probe(p, art.rect_px, size, {"s": i * 60, "n": 60}, fps, 240)} for i, p in enumerate(segs)]
    plan = sm.make_plan(tl, probes)
    assert plan["ink"]["start"] == whole[0] and [(round(t, 3), v) for t, v in whole[1]] == [(t, v) for t, v in plan["ink"]["flips"]]


# ======================================================================== the handlers (fake S3): probe -> plan -> mark -> finalize
class FakeS3:
    def __init__(self):
        self.objects = {}

    def install(self, monkeypatch, handlers):
        from engine import awsio
        monkeypatch.setattr(awsio, "download", lambda key, path: open(path, "wb").write(self.objects[key]))
        monkeypatch.setattr(awsio, "upload", lambda path, key, ct, bkt=None, working=False: self.objects.__setitem__(key, open(path, "rb").read()))
        monkeypatch.setattr(awsio, "get_json", lambda key: json.loads(self.objects[key]))
        monkeypatch.setattr(awsio, "put_json", lambda key, obj: self.objects.__setitem__(key, json.dumps(obj).encode()))
        monkeypatch.setattr(awsio, "head", lambda key: {"ContentLength": len(self.objects[key])} if key in self.objects else None)


class Ctx:
    memory_limit_in_mb = 4096
    aws_request_id = "req-1"


def test_the_workflow_steps_give_the_same_video_as_the_single_pass(tmp_path, monkeypatch):
    from engine.handlers import finalize_handler as fin, mark_ops
    n, seconds, fps = 3, 2.0, 30
    tmp = str(tmp_path)
    segs = _segments(tmp, n, seconds, fps)
    vid = "11111111-1111-4111-8111-111111111111"
    pfx = f"generation/v2/{vid}/"
    spec = {"mode": "videomk", "style": "lockup", "presence": "moments", "opacity": 0.9, "size": "medium", "end_card": True, "windows": [[0.4, 2.6]]}
    tl = _timeline(n, seconds, spec, fps)
    s3 = FakeS3()
    s3.install(monkeypatch, None)
    s3.objects[pfx + "timeline_r1.json"] = json.dumps(tl).encode()
    segments = []
    for i, p in enumerate(segs):
        key = f"{pfx}segments/f_{i:024x}.ts"
        s3.objects[key] = open(p, "rb").read()
        segments.append({"k": i, "key": key, "cached": False, "frames": 60, "gbs": 100.0})
    audio = os.path.join(tmp, "mix.m4a")
    subprocess.run([media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=330:duration={n * seconds}", "-c:a", "aac", audio], check=True)
    s3.objects[pfx + "audio/mix_r1_final.m4a"] = open(audio, "rb").read()
    monkeypatch.setattr(sm, "spans", lambda t, mode="final": [{"k": i, "s": i * 60, "n": 60} for i in range(n)])
    base = {"video_id": vid, "timeline_key": pfx + "timeline_r1.json", "rev": 1, "mode": "final"}
    probes = [mark_ops.run({**base, "op": "mark_probe", "k": s["k"], "key": s["key"]}, Ctx()) for s in segments]
    assert all(p["k"] == i and p["m"] for i, p in enumerate(probes)) and all("gbs" in p for p in probes)
    plan_out = mark_ops.run({**base, "op": "mark_plan", "probe": probes}, Ctx())
    assert plan_out["segments"] == 3 and plan_out["shown"] == 2 and plan_out["plan_key"].startswith(pfx + "mark_plan_r1_")
    marked = [mark_ops.run({**base, "op": "mark", "plan_key": plan_out["plan_key"], "k": s["k"], "key": s["key"]}, Ctx()) for s in segments]
    assert [m["copied"] for m in marked] == [False, False, True] and marked[2]["key"] == segments[2]["key"] and marked[0]["key"].startswith(pfx + "marked/")
    again = mark_ops.run({**base, "op": "mark", "plan_key": plan_out["plan_key"], "k": 0, "key": segments[0]["key"]}, Ctx())
    assert again["cached"] is True and again["key"] == marked[0]["key"]   # a resumed run finds the marked segment and draws nothing again
    other = f"{pfx}segments/f_{99:024x}.ts"   # an edit changed the scene's picture (another cached segment, same plan): never the stale marked one
    s3.objects[other] = s3.objects[segments[0]["key"]]
    assert mark_ops.run({**base, "op": "mark", "plan_key": plan_out["plan_key"], "k": 0, "key": other}, Ctx())["key"] != marked[0]["key"]
    # finalize with the fan-out result
    done = {}
    monkeypatch.setattr(fin, "making_progress", type("M", (), {"finishing": staticmethod(lambda v: None)}))
    monkeypatch.setattr(fin, "get_video_item", lambda v: {})
    monkeypatch.setattr(fin, "set_attributes", lambda v, a, remove=None: done.update(a))
    monkeypatch.setattr(fin, "update_status", lambda v, s, extra_attributes=None: done.update({"status": s, **(extra_attributes or {})}))
    monkeypatch.setattr(fin.first_gate, "applies_item", lambda item: False)
    monkeypatch.setattr(fin, "copy_cover", lambda e, b, r: {})
    uploaded = {}
    monkeypatch.setattr(fin.awsio, "upload", lambda path, key, ct, bkt=None, working=False: uploaded.__setitem__(key, path) or s3.objects.__setitem__(key, open(path, "rb").read()))
    billed = []
    monkeypatch.setattr(fin.costs, "add_render", lambda v, g, table_name=None, token=None: billed.append((g, token)) or 0.0)
    event = {**base, "user_id": "u1", "usage_day": "2026-11-29", "plan_key": pfx + "plan_r1.json", "render": {"segments": segments, "audio": {"key": pfx + "audio/mix_r1_final.m4a"}},
             "mark_fanout": True, "probe": probes, "mark": plan_out, "marked": marked}
    res = fin.handler(event, Ctx())
    assert res["status"] == "COMPLETE" and done["status"] == "COMPLETE"
    assert abs(res["duration_s"] - (n * seconds + 2.4)) < 0.2   # the content plus the closing card, no more
    gb = billed[0][0]
    assert gb == pytest.approx(sum(p["gbs"] for p in probes) + sum(m.get("gbs", 0) for m in marked) + plan_out["gbs"], abs=0.01) and billed[0][1]   # every step's compute, once, with a token
    # the same run again (a retry): the SAME token, so c_render is not added twice
    billed.clear()
    fin.handler(event, Ctx())
    assert billed[0][1] == costs.render_token(fin._billed(event))


def test_a_failed_mark_still_delivers_the_video_without_it(tmp_path, monkeypatch):
    from engine.handlers import finalize_handler as fin
    n, seconds, fps = 2, 2.0, 30
    tmp = str(tmp_path)
    segs = _segments(tmp, n, seconds, fps)
    vid = "22222222-2222-4222-8222-222222222222"
    pfx = f"generation/v2/{vid}/"
    spec = {"mode": "videomk", "style": "lockup", "presence": "always", "opacity": 0.9, "size": "medium", "end_card": True}
    tl = _timeline(n, seconds, spec, fps)
    s3 = FakeS3()
    s3.install(monkeypatch, None)
    s3.objects[pfx + "timeline_r1.json"] = json.dumps(tl).encode()
    segments = []
    for i, p in enumerate(segs):
        s3.objects[f"{pfx}segments/f_{i:024x}.ts"] = open(p, "rb").read()
        segments.append({"k": i, "key": f"{pfx}segments/f_{i:024x}.ts"})
    audio = os.path.join(tmp, "mix.m4a")
    subprocess.run([media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=330:duration={n * seconds}", "-c:a", "aac", audio], check=True)
    s3.objects[pfx + "audio/mix_r1_final.m4a"] = open(audio, "rb").read()
    monkeypatch.setattr(fin, "making_progress", type("M", (), {"finishing": staticmethod(lambda v: None)}))
    monkeypatch.setattr(fin, "get_video_item", lambda v: {})
    monkeypatch.setattr(fin, "set_attributes", lambda v, a, remove=None: None)
    monkeypatch.setattr(fin, "update_status", lambda v, s, extra_attributes=None: None)
    monkeypatch.setattr(fin.first_gate, "applies_item", lambda item: False)
    monkeypatch.setattr(fin, "copy_cover", lambda e, b, r: {})
    monkeypatch.setattr(fin.costs, "add_render", lambda *a, **k: 0.0)
    monkeypatch.setattr(fin.final_stage, "export", lambda *a, **k: (_ for _ in ()).throw(AssertionError("the whole-master pass must not run for a long video whose mark failed")))
    event = {"video_id": vid, "user_id": "u1", "plan_key": pfx + "plan_r1.json", "rev": 1, "mode": "final", "timeline_key": pfx + "timeline_r1.json",
             "render": {"segments": segments, "audio": {"key": pfx + "audio/mix_r1_final.m4a"}}, "mark_fanout": True, "mark_failed": True, "mark_error": {"Error": "boom"}}
    res = fin.handler(event, Ctx())
    assert res["status"] == "COMPLETE" and abs(res["duration_s"] - n * seconds) < 0.2   # the master as it is: no mark, no closing card


# ======================================================================== the state machine (cdk synth)
@pytest.fixture(scope="module")
def machines():
    import sys
    import aws_cdk as cdk
    from aws_cdk.assertions import Template

    sys.path.insert(0, ROOT)
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
        from backend_stack import BackendStack
        out = {}
        for name, ctx in (("on", {}), ("off", {"videoRecovery": "0", "firstVideoPolicy": "0"})):
            app = cdk.App(context={"stage": "qa", "engine": "v2", **ctx}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), f"vmk-r201-{name}"))
            stack = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"]},
                                 env=cdk.Environment(account="123456789012", region="eu-west-1"))
            out[name] = Template.from_stack(stack).to_json()
        yield out
    finally:
        os.chdir(cwd)


def _machine(t, name="generate_video_workflow_v2"):
    sm_ = next(v for v in t["Resources"].values() if v["Type"] == "AWS::StepFunctions::StateMachine" and v["Properties"].get("StateMachineName") == name)
    parts = sm_["Properties"]["DefinitionString"]["Fn::Join"][1]
    return json.loads("".join(p if isinstance(p, str) else "arn:x" for p in parts))


@pytest.mark.parametrize("flavour,name,prefix,stage_failed", [("on", "generate_video_workflow_v2", "V2", "V2MarkFailed"), ("off", "generate_video_workflow_v2", "V2", "V2MarkFailed"),
                                                              ("on", "edit_video_workflow_v2", "Edit", "EditFailedMark")])
def test_finalize_is_never_retried_after_a_timeout_and_ends_with_its_own_code(machines, flavour, name, prefix, stage_failed):
    s = _machine(machines[flavour], name)["States"]
    fin = s[f"{prefix}Finalize"]
    retriers = fin["Retry"]
    timed = next(r for r in retriers if r["ErrorEquals"] == ["Sandbox.Timedout"])
    assert timed["MaxAttempts"] == 0 and retriers.index(timed) < min(retriers.index(r) for r in retriers if r["ErrorEquals"] == ["States.TaskFailed"]) if any(r["ErrorEquals"] == ["States.TaskFailed"] for r in retriers) else True
    first = fin["Catch"][0]
    assert first["ErrorEquals"] == ["Sandbox.Timedout"] and first["Next"] == f"{prefix}FinalizeTimedOut"   # before the catch-all that goes to Recover
    tag = s[f"{prefix}FinalizeTimedOut"]
    assert tag["Parameters"]["error"]["Error"] == "FinalizeTimeout" and tag["Parameters"]["failed_stage"] == "finishing" and tag["Next"] == stage_failed


def test_the_watermark_is_drawn_per_segment_before_finalize_for_long_videos(machines):
    for name, prefix in (("generate_video_workflow_v2", "V2"), ("edit_video_workflow_v2", "Edit")):
        s = _machine(machines["on"], name)["States"]
        assert s[f"{prefix}Render"]["Next"] == f"{prefix}MarkFanOut?"
        ch = s[f"{prefix}MarkFanOut?"]
        assert ch["Choices"][0]["Next"] == f"{prefix}MarkProbe" and ch["Default"] == f"{prefix}Finalize"   # a short video goes straight to Finalize, as before
        assert s[f"{prefix}MarkProbe"]["Next"] == f"{prefix}MarkPlan" and s[f"{prefix}MarkPlan"]["Next"] == f"{prefix}MarkSegments" and s[f"{prefix}MarkSegments"]["Next"] == f"{prefix}Finalize"
        for st in ("MarkProbe", "MarkPlan", "MarkSegments"):
            assert [c["Next"] for c in s[f"{prefix}{st}"]["Catch"]] == [f"{prefix}MarkSkipped"]   # a mark problem never loses the video
        assert s[f"{prefix}MarkSkipped"]["Next"] == f"{prefix}Finalize" and s[f"{prefix}MarkSkipped"]["ResultPath"] == "$.mark_failed"
        assert s[f"{prefix}MarkProbe"]["ItemSelector"]["op"] == "mark_probe" and s[f"{prefix}MarkSegments"]["ItemSelector"]["op"] == "mark"
        assert s[f"{prefix}MarkProbe"]["ItemsPath"] == "$.render.segments"


def test_no_resource_was_added_to_the_stack_for_the_mark_steps(machines):
    names = {v["Properties"].get("FunctionName") for v in machines["on"]["Resources"].values() if v["Type"] == "AWS::Lambda::Function"}
    assert not [n for n in names if n and (n.startswith("v2_mark") or "probe" in n.lower() or "segment" in n.lower())]   # the steps run in the render functions (op in the event)
    r = [v["Type"] for v in machines["on"]["Resources"].values()]
    assert len(r) <= 500


# ======================================================================== the ETA
MEASURED = [   # (minutes, resolution, look, p50 s, p90 s) from the QA wall times of 29 Nov (315 completed videos)
    (1.0, "1080p", None, 203, 305), (3.0, "1080p", None, 237, 340), (5.0, "1080p", None, 243, 343), (12.0, "1080p", None, 350, 419),
]


@pytest.mark.parametrize("minutes,res,look,p50,p90", MEASURED)
def test_the_estimate_is_close_to_what_was_measured(minutes, res, look, p50, p90):
    e50, e90 = eta.estimate(minutes, res, look)
    assert abs(e50 - p50) / p50 < 0.55 and e90 > e50   # a short video's median is within the spread of the measurement; the p90 is above it
    assert e90 >= p90 * 0.6


def test_a_long_4k_video_is_told_to_take_half_an_hour_not_eight_minutes():
    p50, p90 = eta.estimate(12, "2160p", "cartoon")
    assert 25 * 60 <= p50 <= 40 * 60 and 35 * 60 <= p90 <= 50 * 60                 # the QA video: 24 minutes of rendering alone, then the finish (R259: refitted on 342 QA runs)
    p50_hd, _ = eta.estimate(12, "1080p", "cartoon")
    assert p50 > 1.5 * p50_hd and p50_hd < 20 * 60                                  # 4K is slower; a 12-minute HD cartoon took 17 minutes on QA (R259: the old formula said under 10)
    assert eta.minutes_range(p50, p90) == (30, 45)
    assert eta.note(p50, p90, "en") == "This is a long video: about 30 to 45 minutes. You can leave: we will tell you when it is ready."
    assert eta.note(p50, p90, "es") == "Este es un video largo: tardará entre 30 y 45 minutos. Puedes salir: te avisaremos cuando esté listo."
    assert eta.note(p50, p90, "fr") == eta.note(p50, p90, "en")


def test_the_estimate_grows_with_length_and_resolution_and_never_shrinks():
    for res in ("720p", "1080p", "2160p"):
        prev = 0
        for m in (0.5, 1, 2, 3, 5, 8, 12, 13):
            a, b = eta.estimate(m, res)
            assert a >= prev and b > a
            prev = a
    assert eta.estimate(12, "2160p")[0] > eta.estimate(12, "1080p")[0] > eta.estimate(1, "1080p")[0]
    assert eta.estimate("junk", "1080p")[0] > 0 and eta.estimate(None, None)[0] > 0 and eta.estimate(999, "2160p")[0] == eta.estimate(15, "2160p")[0]


def _making(minutes, res, created, status="ASSETS_CREATION", look="cartoon"):
    return {"status": status, "created_at": created, "request_json": json.dumps({"options": {"target_minutes": minutes, "resolution": res, "look": look}})}


def test_the_card_fields_say_what_is_left_and_never_keep_a_stale_number_past_the_p90():
    from datetime import datetime, timezone
    t0 = datetime(2026, 11, 29, 12, 0, 0, tzinfo=timezone.utc)
    iso = "2026-11-29T12:00:00Z"
    p50, p90 = eta.estimate(12, "2160p", "cartoon")
    early = eta.fields(_making(12, "2160p", iso), "en", now=t0.timestamp() + 60)
    assert early["eta_seconds_p50"] == p50 and early["eta_seconds_p90"] == p90 and early["eta"]["left_s"]["expected"] == p50 - 60 and early["eta_seconds"] == early["eta"]["left_s"]["shown"] >= p50 - 60 and early["eta_long"] is True and "30 to 45" in early["eta_note"]
    assert early["eta"]["left_s"]["expected"] == p50 - 60 and early["eta"]["late"] is False and early["eta"]["stalled"] is False
    mid = eta.fields(_making(12, "2160p", iso), "es", now=t0.timestamp() + p50 + 10)
    assert "entre 30 y 45" in mid["eta_note"] and mid["eta"]["left_s"]["shown"] >= 30 and mid["eta_seconds"] in (0, mid["eta"]["left_s"]["shown"])              # past the median: a fresh remainder, never a stale small number
    late = eta.fields(_making(12, "2160p", iso), "en", now=t0.timestamp() + p90 + 1)
    assert late["eta"]["late"] is True and late["eta_overrun"] is True                    # the case of the 42 minutes of "about 8 min left": it is now said to be late
    short = eta.fields(_making(1, "1080p", iso, look=None), "en", now=t0.timestamp() + 30)
    assert "eta_long" not in short and "eta_note" not in short and short["eta_seconds"] >= 60 and short["eta_seconds"] == short["eta"]["left_s"]["shown"]
    for status in ("COMPLETE", "FAILED", "CANCELLED", "REJECTED"):
        assert eta.fields(_making(12, "2160p", iso, status), "en") == {}
    assert eta.fields({"status": "ASSETS_CREATION", "created_at": iso, "request_json": "{}"}) == {} and eta.fields({"status": "ASSETS_CREATION"}) == {}
    assert eta.fields({"status": "ASSETS_CREATION", "request_json": "not json"}) == {}


def test_the_list_and_the_single_video_answer_carry_the_eta():
    for fn in ("list_videos.py", "get_video.py"):
        src = open(os.path.join(ROOT, "lambdas", fn), encoding="utf-8").read()
        assert "eta.fields(" in src
