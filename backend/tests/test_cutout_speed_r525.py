"""R525: the person cut-out v2 made affordable on the render Lambdas (docs/CUTOUT_SPEED_R525.md).

R524 measured a 10 s upright v2 chunk at 444-452 s on the 4,096 MB render function (600 s limit). R525, all inside the v2 path of `matting.alpha_video`:
  * the multiclass model (three runs on an upright frame) runs on every V2_KEY_EVERY-th frame; a frame between two key frames takes their answers blended in time, moved by the small model's own
    change where the picture moves (`between`);
  * the v2 mask is made at most at V2_MAX_FPS (a 60 fps phone clip: half the frames; the render re-times the mask to its 30 fps);
  * the model's thread count follows the Lambda's real CPU share (`v2_threads`: memory / 1,769 MB);
  * the safety net's v1 file gets its edge step only when the chunk really falls back (a second decode), not on every frame.
v1 is byte for byte the mask of before (pinned here with a fake model, and against origin/main in the doc's run). USD 0: no AWS, no model (a fake interpreter), ffmpeg only for the tiny invented clips.
"""
import os
import subprocess
import sys

import numpy as np
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "lambdas"))

from engine import matting, media  # noqa: E402


# ---------------------------------------------------------------------------------------------- threads, rate, key frames
def test_threads_follow_the_lambda_cpu_share():
    assert matting.v2_threads({"AWS_LAMBDA_FUNCTION_MEMORY_SIZE": "4096"}) == 2      # 2.3 vCPU (R524 ran 4 threads there)
    assert matting.v2_threads({"AWS_LAMBDA_FUNCTION_MEMORY_SIZE": "10240"}) == 4     # 5.8 vCPU, capped at V2_THREADS
    assert matting.v2_threads({"AWS_LAMBDA_FUNCTION_MEMORY_SIZE": "1769"}) == 1
    assert matting.v2_threads({"AWS_LAMBDA_FUNCTION_MEMORY_SIZE": "1024"}) == 1      # never 0
    assert matting.v2_threads({"AWS_LAMBDA_FUNCTION_MEMORY_SIZE": "4096", "CUTOUT_V2_THREADS": "3"}) == 3   # the env override wins
    assert matting.v2_threads({"CUTOUT_V2_THREADS": "junk"}) == matting.V2_THREADS == 4   # off Lambda: the constant
    assert matting.v2_threads({}) == 4 and matting.LAMBDA_MB_PER_VCPU == 1769.0


def test_the_v2_mask_rate_is_capped_at_30_fps():
    assert matting.V2_MAX_FPS == 30.0
    assert matting.v2_fps(60.0) == 30.0 and matting.v2_fps(59.94) == 30.0 and matting.v2_fps(50.0) == 30.0
    assert matting.v2_fps(30.0) == 30.0 and matting.v2_fps(29.97) == 29.97 and matting.v2_fps(25.0) == 25.0 and matting.v2_fps(30.3) == 30.3   # under the cap: the source's own
    assert matting.v2_fps(60.0, fps=60.0) == 60.0     # the caller's rate wins
    assert matting.v2_fps(60.0, max_fps=0) == 60.0    # 0 = no cap
    assert matting.v2_fps(0.0) == 30.0


def test_key_frames_every_second_frame_and_always_the_last():
    assert matting.V2_KEY_EVERY == 2
    ks = [i for i in range(11) if matting.is_key(i, 11, 2)]
    assert ks == [0, 2, 4, 6, 8, 10]
    ks = [i for i in range(10) if matting.is_key(i, 10, 2)]
    assert ks == [0, 2, 4, 6, 8, 9]                   # the last frame of the span runs the model: the frames before it are blended, never held
    assert [i for i in range(7) if matting.is_key(i, 7, 3)] == [0, 3, 6]
    assert all(matting.is_key(i, 5, 1) for i in range(5)) and matting.is_key(5, None, 2) is False


# ---------------------------------------------------------------------------------------------- the between-frame
def _disc(cx, h=64, w=64, r=12):
    y, x = np.mgrid[:h, :w]
    return ((x - cx) ** 2 + (y - 32) ** 2 <= r * r)


def test_a_still_picture_keeps_the_blend_and_the_small_models_shimmer_stays_out():
    a = np.where(_disc(32), 0.9, 0.05).astype(np.float32)
    b = a.copy()
    g = np.full((64, 64), 120.0, np.float32)
    noisy = np.clip(a + np.random.default_rng(1).normal(0, 0.2, a.shape), 0, 1).astype(np.float32)   # the small model shimmers, the picture holds still
    out = matting.between(a, b, 0.5, noisy, a, b, g, g, g)
    assert np.abs(out - a).max() < 1e-6


def test_a_fast_hand_follows_the_small_model_where_the_picture_moves():
    # key a: the hand (a disc) at x 16; key b: at x 48; the frame between: at x 32. The blend alone shows two half hands; the small model sees it where it is.
    big_a, big_b = np.where(_disc(16), 0.95, 0.02).astype(np.float32), np.where(_disc(48), 0.95, 0.02).astype(np.float32)
    c1_a, c1_b, c1 = (np.where(_disc(x), 0.9, 0.05).astype(np.float32) for x in (16, 48, 32))
    g_a, g_b, g = (np.where(_disc(x), 40.0, 200.0).astype(np.float32) for x in (16, 48, 32))
    out = matting.between(big_a, big_b, 0.5, c1, c1_a, c1_b, g, g_a, g_b)
    blend = 0.5 * (big_a + big_b)
    now = _disc(32) & ~_disc(16) & ~_disc(48)
    gone = (_disc(16) | _disc(48)) & ~_disc(32)
    assert (blend[now] < 0.5).all() and (out[now] > 0.5).mean() > 0.9      # the hand is where it is now
    assert (out[gone] < 0.5).mean() > 0.9                                    # and not where it was
    assert out.dtype == np.float32 and 0.0 <= out.min() and out.max() <= 1.0


# ---------------------------------------------------------------------------------------------- alpha_video with a fake model (no LiteRT)
class FakeInterp:
    """Stands in for LiteRT: the person is the dark part of the input (multiclass: 6 logits, class 0 = background). Counts its runs."""
    runs = {"multi": 0, "square": 0, "landscape": 0}

    def __init__(self, kind):
        self.kind = kind
        self.x = None

    def set_tensor(self, i, x):
        self.x = x

    def invoke(self):
        FakeInterp.runs[self.kind] += 1

    def get_tensor(self, i):
        p = np.clip((0.6 - self.x[0].mean(-1)) * 4.0, 0.0, 1.0)   # dark = person
        if self.kind == "multi":
            out = np.full(p.shape + (6,), -30.0, np.float32)
            out[..., 0] = np.log(np.clip(1.0 - p, 1e-4, 1.0))
            out[..., 4] = np.log(np.clip(p, 1e-4, 1.0))
            return out[None]
        return p[None, ..., None].astype(np.float32)


@pytest.fixture
def fake_model(monkeypatch):
    FakeInterp.runs = {"multi": 0, "square": 0, "landscape": 0}
    monkeypatch.setattr(matting, "_interpreter", lambda kind, threads: (FakeInterp(kind), 0, 0))
    monkeypatch.setattr(matting, "_SESSIONS", {})
    monkeypatch.delenv("CUTOUT_V2", raising=False)
    monkeypatch.delenv("CUTOUT_V2_THREADS", raising=False)
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_MEMORY_SIZE", raising=False)
    return FakeInterp


def _clip(path, w, h, fps, seconds):
    """An invented clip: a dark figure (a tall ellipse) swaying on a pale wall, plus a fast dark 'hand'. No person, no face."""
    n = int(round(fps * seconds))
    y, x = np.mgrid[:h, :w]
    p = subprocess.Popen([media.ffmpeg_bin(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", f"{fps:g}", "-i", "-", "-c:v", "libx264", "-crf", "16",
                          "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    for t in range(n):
        cx = w / 2 + 0.08 * w * np.sin(t / fps * 2.0)
        body = ((x - cx) / (0.22 * w)) ** 2 + ((y - 0.62 * h) / (0.42 * h)) ** 2 <= 1.0
        hx = (t * 7) % w
        hand = ((x - hx) ** 2 + (y - 0.3 * h) ** 2) <= (0.06 * w) ** 2
        fr = np.where((body | hand)[..., None], np.array([40, 35, 30], np.uint8), np.array([215, 210, 200], np.uint8)).astype(np.uint8)
        p.stdin.write(fr.tobytes())
    p.stdin.close()
    p.wait()
    return path


def _frames(path):
    info = matting.probe(path)
    raw = subprocess.run([media.ffmpeg_bin(), "-v", "error", "-i", path, "-vf", "format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, info["h"], info["w"])


def test_v2_runs_the_big_model_on_every_second_upright_frame_and_v1_on_every_frame(tmp_path, fake_model):
    src = _clip(str(tmp_path / "up.mp4"), 180, 320, 30, 2.0)
    st = matting.alpha_video(src, str(tmp_path / "a.mp4"), v2=True, start=0.0, duration=2.0)   # the render always gives the span
    assert st["matte"] == "v2" and st["frames"] == 60 and st["key_every"] == 2 and st["tiles"] == 3 and st["threads"] == 4, st
    assert fake_model.runs["square"] == 60                         # the small model: every frame (rescue, the between-frames, the safety net)
    assert fake_model.runs["multi"] == 3 * 31                      # three runs (two tiles + the whole frame) on 31 key frames (0, 2, ..., 58 and the last, 59): not 3 x 60
    assert st["key_frames"] == 31
    assert len(_frames(str(tmp_path / "a.mp4"))) == 60
    assert not os.path.exists(str(tmp_path / "a.mp4.v1.mp4"))     # R525: no v1 file is written when the chunk keeps v2


def test_key_every_1_is_the_r517_path(tmp_path, fake_model, monkeypatch):
    src = _clip(str(tmp_path / "up.mp4"), 180, 320, 30, 1.0)
    monkeypatch.setattr(matting, "V2_KEY_EVERY", 1)
    st = matting.alpha_video(src, str(tmp_path / "a.mp4"), v2=True)
    assert fake_model.runs["multi"] == 3 * 30 and st["key_every"] == 1 and st["key_frames"] == 30


def test_a_60_fps_clip_gets_a_30_fps_v2_mask_and_v1_keeps_its_own_rate(tmp_path, fake_model):
    src = _clip(str(tmp_path / "f60.mp4"), 180, 320, 60, 1.0)
    st = matting.alpha_video(src, str(tmp_path / "v2.mp4"), v2=True)
    assert st["fps"] == 30.0 and st["frames"] == 30 and matting.probe(str(tmp_path / "v2.mp4"))["fps"] == 30.0
    st1 = matting.alpha_video(src, str(tmp_path / "v1.mp4"), v2=False)
    assert st1["fps"] == 60.0 and st1["frames"] == 60           # v1 untouched
    st2 = matting.alpha_video(src, str(tmp_path / "v2b.mp4"), v2=True, start=0.2, duration=0.5)
    assert st2["frames"] == 15                                     # a chunk's span at the capped rate


def test_a_chunk_that_falls_back_writes_exactly_v1s_mask(tmp_path, fake_model, monkeypatch):
    """The safety net's file is made after the verdict now (edge step on a second decode): for an upright, unrotated 30 fps clip it is v1's mask byte for byte, as the R515 net wrote it."""
    src = _clip(str(tmp_path / "up.mp4"), 180, 320, 30, 1.5)
    keep = matting.safety_verdict
    monkeypatch.setattr(matting, "safety_verdict", lambda f: {**keep(f), "fallback": True, "why": "flicker"})
    st = matting.alpha_video(src, str(tmp_path / "v2.mp4"), v2=True, start=0.5, duration=0.8)
    st1 = matting.alpha_video(src, str(tmp_path / "v1.mp4"), v2=False, start=0.5, duration=0.8)
    assert st["matte"] == "v1_safety" and st["frames"] == st1["frames"] == 24
    assert open(str(tmp_path / "v2.mp4"), "rb").read() == open(str(tmp_path / "v1.mp4"), "rb").read()
    assert not os.path.exists(str(tmp_path / "v2.mp4.v1.mp4"))


def test_v1_is_byte_for_byte_the_mask_of_before(tmp_path, fake_model):
    """v1 never reads the R525 settings: the same file whatever they are."""
    src = _clip(str(tmp_path / "up.mp4"), 180, 320, 30, 1.0)
    a = matting.alpha_video(src, str(tmp_path / "a.mp4"), v2=False)
    old = (matting.V2_KEY_EVERY, matting.V2_MAX_FPS)
    try:
        matting.V2_KEY_EVERY, matting.V2_MAX_FPS = 5, 10.0
        b = matting.alpha_video(src, str(tmp_path / "b.mp4"), v2=False)
    finally:
        matting.V2_KEY_EVERY, matting.V2_MAX_FPS = old
    assert open(str(tmp_path / "a.mp4"), "rb").read() == open(str(tmp_path / "b.mp4"), "rb").read()
    assert "key_every" not in a and "key_every" not in b and fake_model.runs["multi"] == 0


def test_the_mask_of_a_between_frame_stays_close_to_the_every_frame_mask(tmp_path, fake_model, monkeypatch):
    src = _clip(str(tmp_path / "up.mp4"), 180, 320, 30, 2.0)
    matting.alpha_video(src, str(tmp_path / "k2.mp4"), v2=True)
    monkeypatch.setattr(matting, "V2_KEY_EVERY", 1)
    matting.alpha_video(src, str(tmp_path / "k1.mp4"), v2=True)
    a, b = _frames(str(tmp_path / "k2.mp4")) > 127, _frames(str(tmp_path / "k1.mp4")) > 127
    iou = [(x & y).sum() / max(1, (x | y).sum()) for x, y in zip(a, b)]
    assert min(iou) > 0.9, min(iou)                                # including the frames where the fast 'hand' crosses (7 px a frame)


# ---------------------------------------------------------------------------------------------- the safety net, calibrated on the real files in render chunks
NET = os.path.join(os.path.dirname(__file__), "fixtures", "cutout_net_r525.npz")
WHY = ["", "extra_region", "bright_block", "area_jump", "core_loss"]


def _net_chunks():
    """fixtures/cutout_net_r525.npz: per-frame NUMBERS of every 5 s render chunk of the five clips (v2 K=2), measured through the real alpha_video (Davos = the original webm cropped to its content as
    production does; the others the R515 proxies): v2 and v1 flicker on still pixels, the R515/R517 frame verdict, the full-height core-loss flag. No picture, no mask, no face."""
    z = np.load(NET)
    out = {}
    for name in sorted({k.rsplit("__", 1)[0] for k in z.files}):
        fl, has, cf, why = z[name + "__fl"], z[name + "__has"], z[name + "__cf"], z[name + "__why"]
        rows = []
        for i in range(len(cf)):
            d = {"bad": bool(why[i]), "why": WHY[int(why[i])], "extra": 0.0, "ratio": 1.0, "core_full": bool(cf[i])}
            if has[i]:
                d["fl2"], d["fl1"] = float(fl[i, 0]), float(fl[i, 1])
            rows.append(d)
        out[name] = rows
    return out


def test_the_net_now_hands_the_real_davos_clip_back_to_v1_and_stays_quiet_where_v2_is_right():
    ch = _net_chunks()
    davos = {k: v for k, v in ch.items() if k.startswith("davos_orig")}
    rest = {k: v for k, v in ch.items() if not k.startswith("davos_orig")}
    assert len(davos) == 12 and len(rest) == 40   # call 4, chair 12, drawn 6, new_rot 18
    got = {k: matting.safety_verdict(v) for k, v in davos.items()}
    caught = [k for k, v in got.items() if v["fallback"]]
    assert len(caught) == 11 and "davos_orig__55" not in caught, caught    # the last 5 s: v2 calmer than v1, the jacket lost on 25 % of frames only: kept (said in the doc)
    assert got["davos_orig__0"]["why"] == "core_full" and got["davos_orig__10"]["why"] == "flicker"
    for k, v in rest.items():
        r = matting.safety_verdict(v)
        assert r["why"] not in ("flicker", "core_full"), (k, r)                # no new fallback anywhere v2 is right
        assert r["fallback"] == (k in ("call__0", "call__5")), (k, r)          # the call clip's first 10 s: R515's extra_region (hands at the frame edge), as before


def test_the_old_bar_missed_the_real_davos_chunks():
    """R524: on the original file the R517 bar (1.75 x v1 + 0.1, set on 3 s spans of a 1280 px proxy) kept v2 on chunks where it drops the jacket."""
    ch = _net_chunks()
    old = (matting.SAFE_FLICKER_RATIO, matting.SAFE_CORE_FULL_FRAMES)
    try:
        matting.SAFE_FLICKER_RATIO, matting.SAFE_CORE_FULL_FRAMES = 1.75, 9.0
        kept = [k for k, v in ch.items() if k.startswith("davos_orig") and not matting.safety_verdict(v)["fallback"]]
    finally:
        matting.SAFE_FLICKER_RATIO, matting.SAFE_CORE_FULL_FRAMES = old
    assert {"davos_orig__0", "davos_orig__10", "davos_orig__15"} <= set(kept)


def test_the_calibrated_bar_and_the_core_full_rule():
    assert matting.SAFE_FLICKER_RATIO == 1.25 and matting.SAFE_FLICKER_ABS == 0.1
    assert matting.SAFE_CORE_FULL_FRAMES == 0.5 and matting.SAFE_CORE_FULL_FLICKER == 1.0
    ok = {"bad": False, "why": "", "extra": 0.0, "ratio": 1.0}
    lost_calm = [{**ok, "fl2": 0.24, "fl1": 1.0, "core_full": True} for _ in range(150)]    # the call clip's toy and door: v2 drops what v1 keeps, and is far calmer (v2 is right)
    assert not matting.safety_verdict(lost_calm)["fallback"]
    lost = [{**ok, "fl2": 0.33, "fl1": 0.2, "core_full": i % 3 != 0} for i in range(150)]   # 2/3 of the frames lose v1's core, v2 not calmer
    v = matting.safety_verdict(lost)
    assert v["fallback"] and v["why"] == "core_full" and v["core_full"] == pytest.approx(0.667, abs=0.001)
    assert not matting.safety_verdict([{**f, "core_full": i % 3 == 0} for i, f in enumerate(lost)])["fallback"]   # a third of the frames: kept
    assert not matting.safety_verdict([{**ok, "fl2": 0.18, "fl1": 0.09} for _ in range(89)])["fallback"]         # R517's calm chair case: still under the bar
    assert matting.safety_verdict([{**ok, "fl2": 0.45, "fl1": 0.23} for _ in range(126)])["why"] == "flicker"   # the real Davos chunk 0-10 s (R524: 0.462 / 0.228)


def test_safety_frame_flags_a_loss_over_the_whole_height():
    h, w = 160, 96
    a1 = np.zeros((h, w), np.uint8)
    a1[20:150, 28:68] = 255                          # v1: head to the bottom of the frame
    a2 = a1.copy()
    a2[110:150, 28:68] = 0                           # v2 drops the lower body (the Davos jacket under the captions): below the 45 % band
    rgb = np.where(a1[..., None] > 0, 40, 220).astype(np.uint8).repeat(3, 2)
    f = matting.safety_frame(a2, a1, rgb, {})
    assert f["core_full"] is True and f["core_loss"] == 0.0 and not f["bad"]   # the upper-band check (R517) does not see it; the chunk rule does
    assert matting.safety_frame(a1, a1, rgb, {})["core_full"] is False


# ---------------------------------------------------------------------------------------------- shorter chunks for the v2 cut-out
def _r344():
    import importlib.util
    spec = importlib.util.spec_from_file_location("t344", os.path.join(ROOT, "tests", "test_matting_r344.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _secs(tl):
    return [round(s["duration"], 2) for s in tl["scenes"]]


def test_a_v2_cut_out_video_gets_5_s_chunks_and_every_other_plan_keeps_its_chunks():
    import copy
    from engine import recording_plan as rp
    from engine import recording_render as rr
    t = _r344()
    os.environ["WHITEBOARD_DIR"] = os.path.join(ROOT, "tests", "fixtures", "whiteboard")

    def plan(cutout, matte=None, seconds=23.0):
        p, _ = rp.build_many([t.rec(seconds)], captions=None, layout="split_left", cutout=cutout)
        if matte:
            p["layers"]["split"]["matte"] = matte
        return p

    def tl_of(p, res="1080p", w=1920, h=1080):
        p = copy.deepcopy(p)
        p["frame"] = {"aspect": "16:9", "resolution": res}
        return rr.build_timeline(p, video_id="v", width=w, height=h, frame=p["frame"])

    assert rr.CHUNK_S_CUTOUT_V2 == 5.0 and rr.MIN_TAIL_S_CUTOUT_V2 == 2.0 and rr.CHUNK_S == 10.0
    v2 = plan("person", "v2")
    assert rr.cutout_v2(v2) and not rr.cutout_v2(plan("person")) and not rr.cutout_v2(plan("key", "v2")) and not rr.cutout_v2(plan(None))
    assert _secs(tl_of(v2)) == [5.0, 5.0, 5.0, 5.0, 3.0]                      # the 3 s tail stays its own chunk (>= 2 s): the longest chunk is 5 s
    assert _secs(tl_of(plan("person", seconds=21.5))) == [10.0, 11.5]          # v1 cut-out: exactly the chunks of before (10 s, the 1.5 s tail joins)
    assert _secs(tl_of(plan(None, seconds=21.5))) == [10.0, 11.5]
    assert _secs(tl_of(plan("person", "v2", seconds=21.5))) == [5.0, 5.0, 5.0, 6.5]   # a tail under 2 s joins: at most 7 s
    assert max(_secs(tl_of(v2, "4k", 3840, 2160))) <= 5.0                      # a 4K output: min(6 s, 5 s)
    tl = tl_of(v2)
    assert all(rr.chunk_timeline(tl, k, k + 1)["split"].get("matte") == "v2" for k in range(len(tl["scenes"])))


# ---------------------------------------------------------------------------------------------- the benchmark script
def test_the_benchmark_script_times_a_chunk_per_variant(tmp_path, fake_model):
    import importlib.util
    spec = importlib.util.spec_from_file_location("cutout_speed_bench", os.path.join(ROOT, "scripts", "cutout_speed_bench.py"))
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    assert b.parse_clip("/x/a.mp4:5:10:0.1,0.2,0.8,0.6") == ("/x/a.mp4", 5.0, 10.0, {"x": 0.1, "y": 0.2, "w": 0.8, "h": 0.6})
    assert b.parse_clip("/x/a.mp4") == ("/x/a.mp4", 0.0, 10.0, None)
    src = _clip(str(tmp_path / "up.mp4"), 180, 320, 30, 1.2)
    rows = b.main([f"{src}:0:1", "--variants", "v1,v2", "--threads", "1"])
    v1, v2 = rows
    assert v1["variant"] == "v1" and v2["variant"] == "v2" and v2["key_every"] == 2 and v2["threads"] == 1
    assert v2["model_runs_per_frame"]["model_multi"] < 2.0 and v1["model_runs_per_frame"].get("model_multi", 0) == 0
    assert v2["frames"] == 33 and v2["lambda_estimate_s"]   # the span + 0.1 s, as the render chunk asks > 0 and "guided_alpha" in v2["stages_ms_per_frame"]
    assert matting.V2_KEY_EVERY == 2 and "CUTOUT_V2_THREADS" not in os.environ     # the script puts the settings back
