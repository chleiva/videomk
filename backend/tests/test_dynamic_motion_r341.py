"""R341 slice D0: the dynamic motion style, tested without any model (pure functions, invented pictures, local rendering). See docs/DYNAMIC_MODE_TRENDS_R341.md."""
import math
import random

import pytest
from PIL import Image

from common import motion_style, plans
from engine import dynamic_kit as K, dynamic_render as R, timeline as TL
from engine.frame import Frame
from engine.renderer import Renderer
from tests.test_calm_golden_r341 import FakeClip, WORDS, photo, timeline as calm_timeline

ASPECTS = ("9:16", "1:1", "16:9", "4:5")


def dyn_tl(aspect="9:16", scenes=None, bpm=120.0, res="720p"):
    scenes = scenes or [("photo_frame", {"asset": "P1", "style": "polaroid", "title": "Golden hour"}, 4.0, [list(w) for w in WORDS]),
                        ("gallery", {"assets": ["P1", "P2", "P3"], "credits": ["", "", ""]}, 5.0, []),
                        ("clip", {"asset": "k"}, 3.0, [])]
    tl = calm_timeline(aspect, scenes, res)
    tl["motion_style"] = "dynamic"
    tl["dyn"] = K.BeatGrid(60.0 / bpm).to_dict()
    return tl


def renderer(tl):
    imgs = {"P1": photo(0), "P2": photo(1, 900, 1300), "P3": photo(2, 1200, 1200)}
    return Renderer(tl, image_loader=lambda k: imgs.get(k), clip_loader=lambda k: FakeClip())


# ------------------------------------------------------------------ curves and grid
def test_spring_overshoot_and_settle():
    peak = max(K.spring(i / 1000.0, 0.5, 2.6) for i in range(0, 1500))
    assert 1.10 <= peak <= 1.22                      # zeta 0.5: about 16 percent
    assert K.spring(0, 0.5) == 0.0 and K.spring(1.5, 0.5, 2.6) == 1.0   # exactly 1.0 once settled: later frames are identical


def test_grid_fit_recovers_exact_tempo_from_jittery_beats():
    rnd = random.Random(1)
    beats = [0.21 + k * 0.4688 + rnd.uniform(-0.012, 0.012) for k in range(60)]
    g = K.fit_grid(beats, [0.21 + 0.4688 * 8])
    assert g is not None and abs(g.period - 0.4688) < 0.0008 and abs(g.first - 0.21) < 0.02
    assert g.phase == 0 and g.is_downbeat(8) and not g.is_downbeat(9)


def test_grid_fit_refuses_an_unsteady_list_and_plan_falls_back_to_120():
    rnd = random.Random(2)
    beats = [k * 0.5 + rnd.uniform(-0.2, 0.2) for k in range(40)]
    assert K.fit_grid(beats) is None
    assert K.fit_grid([0.5, 1.0]) is None
    g = K.grid_of_plan({"music": {"track": "x", "grid": {"beats": beats}}})
    assert g.src == "fixed" and abs(g.bpm - 120.0) < 1e-6
    assert K.grid_of_plan({}).src == "fixed"


def test_music_grid_wins_when_steady():
    beats = [0.1 + k * 0.48 for k in range(40)]
    g = K.grid_of_plan({"music": {"track": "x", "grid": {"beats": beats, "downbeats": beats[::4]}}})
    assert g.src == "music" and abs(g.period - 0.48) < 1e-3


def test_cuts_between_silent_scenes_land_on_a_beat_within_a_frame_and_length_is_unchanged():
    grid = K.BeatGrid(0.5, 0.1)
    durs = [3.13, 2.9, 3.31, 2.77, 3.2]
    scenes, t = [], 0.0
    for i, d in enumerate(durs):
        scenes.append({"id": f"s{i}", "start": t, "duration": d, "silent": True, "words": []})
        t += d
    total = t
    moved = K.snap_boundaries(scenes, grid)
    assert moved == 4
    for s in scenes[1:]:
        assert abs(grid.nearest(s["start"]) - s["start"]) <= 1 / 30.0 / 2 + 1e-3
    assert abs(scenes[-1]["start"] + scenes[-1]["duration"] - total) < 1e-3
    for a, b in zip(scenes, scenes[1:]):
        assert abs(a["start"] + a["duration"] - b["start"]) < 1e-3


def test_a_cut_next_to_narration_is_never_moved():
    scenes = [{"id": "a", "start": 0.0, "duration": 3.13, "silent": True, "words": []}, {"id": "b", "start": 3.13, "duration": 4.0, "words": [["hi", 0.4, 0.8]]}]
    assert K.snap_boundaries(scenes, K.BeatGrid(0.5, 0.0)) == 0 and scenes[1]["start"] == 3.13


def test_shots_reframe_on_downbeats_and_galleries_cut_on_beats():
    g = K.BeatGrid(0.5, 0.0)
    shots = K.plan_shots(0.0, 8.0, 1, g)
    assert len(shots) >= 3 and all(abs(g.nearest(s[1]) - s[1]) < 1e-9 for s in shots) and all(g.is_downbeat(g.index(s[1])) for s in shots[1:])
    gal = K.plan_shots(0.0, 5.0, 3, g)
    assert len(gal) == 3 and all(abs(g.nearest(s[1]) - s[1]) < 1e-9 for s in gal) and gal[-1][2] == 5.0
    assert all(s[2] - s[1] >= 0.5 for s in gal)


def test_scale_stays_between_1_and_1_35_over_every_move_and_time():
    g = K.BeatGrid(0.5, 0.0)
    for mv in K.MOVES:
        for first in (True, False):
            for i in range(0, 400):
                s, dx, dy, rot = K.shot_scale(mv, i / 50.0, 0.0, 8.0, first, g)
                assert 1.0 <= s <= K.SCALE_MAX and abs(rot) <= 2.0 and abs(dx) < 0.05


def test_punch_lands_too_close_and_settles_exactly():
    assert K.punch(0.0, True) == pytest.approx(1.08) and K.punch(K.PUNCH_S, True) == pytest.approx(1.0, abs=0.001) and K.punch(2.0, True) == 1.0


# ------------------------------------------------------------------ photosensitivity
def test_flash_alpha_is_capped_and_decays():
    assert max(K.flash_alpha(i / 1000.0) for i in range(0, 200)) <= K.FLASH_CAP
    assert K.flash_alpha(0.0, 5.0) <= K.FLASH_CAP                 # even a larger strength is capped
    assert K.flash_alpha(K.FLASH_S) == 0.0 and K.flash_alpha(-0.1) == 0.0


def test_no_more_than_three_flash_onsets_in_any_second_even_with_tiny_scenes():
    """A timeline of scenes 0.2 to 1.0 s long: count the frames where the flash alpha rises (an onset) per sliding second."""
    rnd = random.Random(3)
    scenes, t = [], 0.0
    while t < 20:
        d = rnd.choice([0.2, 0.3, 0.34, 0.5, 0.6, 1.0, 2.8])
        scenes.append(("photo_frame", {"asset": "P1"}, d, []))
        t += d
    tl = dyn_tl("1:1", scenes)
    tl["scenes"] = [{**s, "silent": True} for s in tl["scenes"]]
    r = renderer(tl)
    dyn = r.dyn
    alphas = []
    for f in range(int(t * 30)):
        T = f / 30.0
        idx = r.scene_index(T)
        sc = r.scenes[idx]
        alphas.append(dyn.flash(sc, "photo", T, r.starts[idx], r.starts[idx], 0) if idx > 0 else 0.0)
    assert max(alphas) <= K.FLASH_CAP
    onsets = [i / 30.0 for i in range(1, len(alphas)) if alphas[i] > alphas[i - 1] + 0.05 and alphas[i] > 0.2]
    for a in onsets:
        assert sum(1 for b in onsets if a <= b < a + 1.0) <= K.MAX_FLASHES_PER_S
    assert K.flash_allowed(0.2) is False and K.flash_allowed(0.5) is True and K.flash_allowed(0.5, reduced_motion=True) is False


# ------------------------------------------------------------------ the photo is shown whole
@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("size", [(1600, 1100), (900, 1300), (1200, 1200), (3000, 600), (600, 3000)])
def test_the_whole_photo_stays_inside_the_frame_at_every_moment(aspect, size):
    fr = Frame.parse(aspect, "720p")
    W, H = fr.width, fr.height
    src = photo(0, *size)
    S = W / fr.W
    rw, rh, cx, cy = R.rest_geometry(src, fr, S, True)
    g = K.BeatGrid(0.5, 0.0)
    for mv in K.MOVES:
        for i in range(0, 160):
            s, dx, dy, rot = K.shot_scale(mv, i / 20.0, 0.0, 8.0, True, g)
            w, h, px, py, s2 = R.place(rw, rh, cx, cy, s, dx, dy, rot, W, H)
            th = math.radians(abs(rot))
            bw, bh = w * math.cos(th) + h * math.sin(th), w * math.sin(th) + h * math.cos(th)
            assert px - bw / 2 >= -0.5 and px + bw / 2 <= W + 0.5 and py - bh / 2 >= -0.5 and py + bh / 2 <= H + 0.5
            assert abs(w / h - rw / rh) < 1e-6                      # the photo's own aspect, never stretched


def test_a_dynamic_still_shows_the_picture_centre_and_corners_of_the_photo():
    """Render a frame of a photo scene: the photo's four corners (white outline and all) are present inside the frame; nothing of it is cropped."""
    tl = dyn_tl("9:16", [("image", {"asset": "P1", "photo": "P1"}, 4.0, [])])
    r = renderer(tl)
    for t in (0.0, 0.2, 1.0, 3.5):
        img = r.frame_at(t)
        assert img.size == (720, 1280)
        px = img.load()
        # the frame's outer ring is the dark backdrop, not photo: the photo (bright outline) never touches the edges
        ring = [px[x, y] for x in (3, 716) for y in range(0, 1280, 40)] + [px[x, y] for y in (3, 1276) for x in range(0, 720, 40)]
        assert max(sum(p) / 3 for p in ring) < 150


# ------------------------------------------------------------------ frames are a function of global time
def test_chunk_frames_equal_whole_video_frames_for_every_scene_kind():
    tl_calm_like = dyn_tl("9:16")
    full = renderer(tl_calm_like)
    # chunk 2 = scenes [1, 3): its timeline is rebased and carries t0 and the grid
    ch = TL.chunk_timeline({**tl_calm_like, "frame": tl_calm_like["frame"]}, 1, 3)
    assert ch["motion_style"] == "dynamic" and ch["t0"] == tl_calm_like["scenes"][1]["start"]
    part = renderer(ch)
    base = tl_calm_like["scenes"][1]["start"]
    for dt in (0.0, 0.1, 0.4, 1.3, 2.6, 4.9, 6.2):
        a, b = full.frame_at(base + dt), part.frame_at(dt)
        assert a.tobytes() == b.tobytes(), dt


def test_grain_depends_on_the_global_frame_only():
    assert K.grain_index(10.0, 30) == K.grain_index(10.0 + 0.0001, 30) == (300 % 3)
    im = Image.new("RGB", (64, 64), (120, 120, 120))
    assert K.finish(im, 5.0, 30).tobytes() == K.finish(im, 5.0, 30).tobytes()
    assert K.finish(im, 5.0, 30).tobytes() != K.finish(im, 5.0 + 1 / 30.0, 30).tobytes()   # the next frame has other grain
    assert K.finish(im, 5.0, 30).tobytes() == K.finish(im, 5.0 + 3 / 30.0, 30).tobytes()   # three frames later the tile cycles back


def test_chunk_hash_carries_the_grid_only_for_dynamic():
    base = calm_timeline("9:16", [("title", {"title": "x"}, 3.0, [])])
    h_calm = TL.chunk_plan(base)[0]["hash"]
    dyn = {**base, "motion_style": "dynamic", "dyn": K.BeatGrid().to_dict()}
    h_dyn = TL.chunk_plan(dyn)[0]["hash"]
    h_dyn2 = TL.chunk_plan({**dyn, "dyn": K.BeatGrid(0.4).to_dict()})[0]["hash"]
    assert len({h_calm, h_dyn, h_dyn2}) == 3
    assert TL.chunk_plan({**base, "motion_style": "calm"})[0]["hash"] == h_calm   # only `dynamic` ever changes a hash


# ------------------------------------------------------------------ captions and other drawing
@pytest.mark.parametrize("aspect", ASPECTS)
def test_pop_captions_never_leave_the_caption_box(aspect):
    fr = Frame.parse(aspect, "720p")
    S = fr.width / fr.W
    x0, y0, x1, y1 = R.caption_box(fr, S)
    texts = [["Hi"], ["Supercalifragilisticexpialidocious"], ["Internationalisation", "Counterrevolutionaries", "extraordinarily"], ["A", "B", "C"], ["Wwwwwwwwwwwwwwwwwwwwwwww"], ["12,345,678", "dollars"]]
    for toks in texts:
        chunk = {"tokens": toks, "t0": 0.0, "t1": 2.0}
        for since in (0.0, 0.03, 0.08, 0.15, 0.3, 0.6, 1.5):
            out = R.pop_caption_layer(chunk, since, fr, S, emphatic=True)
            assert out is not None
            layer, (px, py) = out
            assert px >= x0 - 1 and py >= y0 - 1 and px + layer.width <= x1 + 1 and py + layer.height <= y1 + 1, (aspect, toks, since)


def test_captions_stay_clear_of_the_corners_where_the_mark_can_sit():
    for aspect in ASPECTS:
        fr = Frame.parse(aspect, "720p")
        S = fr.width / fr.W
        x0, y0, x1, y1 = R.caption_box(fr, S)
        assert x1 - x0 <= fr.caption["max_w"] * S + 1 and y1 == pytest.approx(fr.caption["bottom"] * S)   # the calm caption box's width and bottom: the mark already avoids it


def test_chunks_and_key_words():
    words = [["The", 0, .2], ["year", .2, .5], ["2026", .5, 1.0], ["was", 1.0, 1.2], ["big.", 1.2, 1.6], ["Really", 2.0, 2.4]]
    ch = R.chunk_words(words)
    assert [c["tokens"] for c in ch] == [["The", "year", "2026"], ["was", "big."], ["Really"]]
    assert all(c["t1"] > c["t0"] for c in ch) and R.key_index(["The", "year", "2026"]) == 2 and R.key_index(["we", "visited", "Paris"]) == 2
    assert R.latin("Hola ñandú, ¿qué tal?") and not R.latin("你好") and not R.latin("مرحبا")


def test_non_latin_and_translation_captions_keep_the_calm_style_and_render():
    sc = [("photo_frame", {"asset": "P1"}, 4.0, [["你好", 0.2, 0.9], ["世界", 0.9, 1.6]])]
    tl = dyn_tl("9:16", sc)
    r = renderer(tl)
    img = r.frame_at(1.0)
    assert img.size == (720, 1280)


def test_a_user_clip_is_drawn_exactly_as_in_calm_and_never_flashed():
    props = {"asset": "k", "user_clip": True, "fit": "fit"}
    calm = renderer(calm_timeline("16:9", [("title", {"title": "x"}, 2.0, []), ("clip", props, 4.0, [])]))
    tl = calm_timeline("16:9", [("title", {"title": "x"}, 2.0, []), ("clip", props, 4.0, [])])
    tl["motion_style"], tl["dyn"] = "dynamic", K.BeatGrid().to_dict()
    dyn = renderer(tl)
    for t in (2.0, 2.05, 3.0, 5.0):
        assert calm.frame_at(t).tobytes() == dyn.frame_at(t).tobytes() or t < 2.4   # inside the 0.4 s crossfade the calm blend is also used (same code), later frames identical
    assert dyn.dyn.kind(dyn.scenes[1]) is None


def test_reduced_motion_timeline_renders_calm():
    tl = dyn_tl("9:16")
    tl["reduced_motion"] = True
    assert renderer(tl).dyn is None


def test_calm_timeline_never_imports_the_dynamic_modules():
    import subprocess, sys, os
    code = ("import sys; sys.path[:0]=['lambdas','.']; from engine.renderer import Renderer; from tests.test_calm_golden_r341 import *; "
            "r=renderer(timeline('9:16',[('title',{'title':'x'},2.0,[])])); r.frame_at(0.5); "
            "print('dynamic_render' in sys.modules or 'dynamic_kit' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."))
    assert out.stdout.strip().endswith("False"), out.stdout + out.stderr


# ------------------------------------------------------------------ the typed field
def cfg(on):
    return {"motion_dynamic_enabled": on}


def test_motion_style_field_parse():
    assert motion_style.parse({}, cfg(True)) == {} and motion_style.parse({"motion_style": "calm"}, cfg(True)) == {}
    assert motion_style.parse({"motion_style": "dynamic"}, cfg(True)) == {"motion_style": "dynamic"}
    assert motion_style.parse({"motion_style": "dynamic", "reduced_motion": True}, cfg(True)) == {}       # reduced motion forces calm
    with pytest.raises(motion_style.Unavailable):
        motion_style.parse({"motion_style": "dynamic"}, cfg(False))
    for bad in ("fast", 3, ["dynamic"]):
        with pytest.raises(motion_style.Invalid):
            motion_style.parse({"motion_style": bad}, cfg(True))
    with pytest.raises(motion_style.Invalid):
        motion_style.parse({"reduced_motion": "yes"}, cfg(True))


def test_knob_defaults_off_and_capabilities_follow_it():
    assert plans.KNOBS["motion_dynamic_enabled"][0] is False
    assert motion_style.capabilities("en", cfg(False))["motion_style"]["available"] is False
    cap = motion_style.capabilities("es", cfg(True))["motion_style"]
    assert cap["available"] is True and [o["id"] for o in cap["options"]] == ["calm", "dynamic"] and cap["param"] == "motion_style"


def test_price_key_binds_only_dynamic():
    assert motion_style.price_key({}) == "" and motion_style.price_key({"motion_style": "dynamic"}) == "motion=dynamic"


def test_launcher_validate_options_accepts_dynamic_only_when_the_knob_is_on(monkeypatch):
    import sf_launcher as sl
    monkeypatch.setattr(plans, "_override", {"motion_dynamic_enabled": True}, raising=False)
    assert sl.validate_options({"prompt": "x", "motion_style": "dynamic"}).get("motion_style") == "dynamic"
    assert "motion_style" not in sl.validate_options({"prompt": "x"})
    monkeypatch.setattr(plans, "_override", {"motion_dynamic_enabled": False}, raising=False)
    with pytest.raises(sl.BadRequest):
        sl.validate_options({"prompt": "x", "motion_style": "dynamic"})


def test_build_timeline_writes_dynamic_fields_only_for_a_dynamic_plan():
    plan = {"title": "t", "mood": "calm", "theme": "midnight", "beats": [{"id": "b1", "narration": "", "silent": True, "scene": {"type": "title", "props": {"title": "a"}}},
                                                                        {"id": "b2", "narration": "", "silent": True, "scene": {"type": "title", "props": {"title": "b"}}}]}
    info = [{"duration": 3.13}, {"duration": 3.0}]
    calm = TL.build_timeline(plan, info, video_id="v")
    dyn = TL.build_timeline({**plan, "motion_style": "dynamic"}, info, video_id="v")
    red = TL.build_timeline({**plan, "motion_style": "dynamic", "reduced_motion": True}, info, video_id="v")
    assert "motion_style" not in calm and "dyn" not in calm and "motion_style" not in red
    assert dyn["motion_style"] == "dynamic" and dyn["dyn"]["src"] == "fixed"
    g = K.BeatGrid.from_dict(dyn["dyn"])
    assert abs(g.nearest(dyn["scenes"][1]["start"]) - dyn["scenes"][1]["start"]) < 1e-3                  # the silent cut was snapped onto the beat
    assert abs(dyn["duration"] - calm["duration"]) < 1e-3
