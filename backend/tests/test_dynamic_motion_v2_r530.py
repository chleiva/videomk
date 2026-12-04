"""R530 (dynamic motion v2): Dynamic is visible on EVERY scene type, stays inside the rules (whole pictures, safe zones, photosensitivity, own clips untouched, boards' drawing
intact), chunks equal the whole video, captions pop on every scene, and the delivery record says what was done. Invented content, local rendering, no model, no AWS."""
import math
import os
import subprocess
import sys

import numpy as np
import pytest
from PIL import Image

from common import delivery, i18n, motion_record
from engine import dynamic_kit as K, dynamic_render as R, dynamic_scenes as DS, dynamic_scope as F, dynamic_type as DT, timeline as TL
from engine.frame import Frame
from engine.renderer import Renderer
from engine.scenes import SCENES, registry
from tests.test_calm_golden_r341 import WORDS, FakeClip, photo, timeline as calm_timeline

registry.load_all()
ASPECTS = ("9:16", "1:1", "16:9", "4:5")


def samp(n):
    el = registry.ELEMENTS[n]
    return el.sanitize(dict(el.samples[0]))


def props_for(t):
    if t == "title":
        return {"title": "Why the Silk Road changed everything", "subtitle": "Trade and ideas"}
    if t == "stat":
        return {"value": "6,400 km", "label": "from Xi'an to the sea"}
    if t == "quote":
        return {"text": "The road carried silk and stories.", "attribution": "A historian"}
    if t == "bullets":
        return {"heading": "Three things", "items": ["Fusion balances gravity", "Iron builds up", "The core collapses"]}
    if t == "chart":
        return {"kind": "bar", "title": "Mass", "labels": ["A", "B", "C"], "values": [1.4, 2.1, 10]}
    if t == "timeline":
        return {"title": "How", "events": [{"date": "1915", "label": "Relativity"}, {"date": "1971", "label": "Cygnus X-1"}, {"date": "2019", "label": "Image"}]}
    if t == "diagram":
        return {"title": "Flow", "nodes": [{"id": "a", "label": "Rain"}, {"id": "b", "label": "River"}, {"id": "c", "label": "Sea"}], "edges": [["a", "b"], ["b", "c"]]}
    if t in ("image", "photo_frame"):
        return {"asset": "P1", "title": "Golden hour"}
    if t in ("gallery", "photo_collage"):
        return {"assets": ["P1", "P2", "P3"]}
    if t == "clip":
        return {"asset": "k"}
    el = registry.ELEMENTS.get(t)
    return samp(t) if el is not None and el.samples else None


def dyn(tl, bpm=112.0):
    d = dict(tl)
    d["motion_style"], d["dyn"] = "dynamic", K.BeatGrid(60.0 / bpm, 0.11).to_dict()
    return d


def rend(tl):
    imgs = {"P1": photo(0), "P2": photo(1, 900, 1300), "P3": photo(2, 1200, 1200)}
    return Renderer(tl, image_loader=imgs.get, clip_loader=lambda k: FakeClip())


def mad(a, b):
    return float(np.abs(np.asarray(a, dtype=np.int16) - np.asarray(b, dtype=np.int16)).mean())


# ------------------------------------------------------------------ which treatment
def test_every_scene_type_has_a_dynamic_family_and_only_own_clips_stay_calm():
    for t in SCENES:
        fam = F.family({"type": t, "props": props_for(t) or {}})
        assert fam in F.FAMILIES and fam != F.OWN, t
    assert F.family({"type": "clip", "props": {"asset": "k", "user_clip": True}}) == F.OWN
    assert F.family({"type": "presenter", "props": {}}) == F.BOARD and F.family({"type": "whiteboard", "props": {}}) == F.BOARD
    assert F.family({"type": "title", "props": {"title": "x"}}) == F.TYPE and F.family({"type": "bullets", "props": {}}) == F.LIST
    assert F.family({"type": "map", "props": {}}) == F.DATA and F.family({"type": "image", "props": {}}) == F.DATA   # a picture scene without a picture: the data camera


VISIBLE = ["title", "stat", "quote", "bullets", "checklist", "steps", "icons", "ranking", "headline", "counter", "definition", "kinetic_text", "chart", "timeline", "versus",
           "table", "pie", "map", "flowchart", "image"]


@pytest.mark.parametrize("t", VISIBLE)
def test_dynamic_is_visible_on_every_scene_type(t):
    """Before R530 a text, list, chart, map or timeline scene was byte for byte calm in a dynamic video (R526). Now every frame of it moves (camera, kinetic type or reveals)."""
    p = props_for(t)
    if p is None:
        pytest.skip("no sample for %s" % t)
    tl = calm_timeline("9:16", [("title", {"title": "Before"}, 2.0, []), (t, p, 4.0, [])], "720p")
    c, d = rend(tl), rend(dyn(tl))
    diffs = [mad(c.frame_at(2.0 + lt), d.frame_at(2.0 + lt)) for lt in (0.5, 1.5, 3.0)]
    assert min(diffs) > 1.0, (t, diffs)


def test_board_scenes_keep_their_drawing_exactly_and_only_get_finish_and_cuts():
    os.environ.setdefault("PRESENTERS", "1")
    tl = calm_timeline("16:9", [("title", {"title": "x"}, 2.0, []), ("whiteboard", samp("whiteboard"), 4.0, [])], "720p")
    d = rend(dyn(tl))
    sc = d.scenes[1]
    assert d.dyn.kind(sc) == F.BOARD
    for lt in (0.5, 2.0, 3.5):
        drawn = d.dyn.fx.draw(sc, F.BOARD, lt, 2.0)
        assert drawn.tobytes() == d.dyn.fx.calm_image(sc, lt).tobytes()          # no camera, no pop: the drawing as calm draws it
    assert mad(rend(tl).frame_at(4.0), d.frame_at(4.0)) > 0.5                    # the finish layer is on (grain, vignette)


# ------------------------------------------------------------------ captions
def test_pop_captions_on_every_scene_and_nothing_added_when_captions_are_off():
    words = [list(w) for w in WORDS]
    for t in ("title", "chart", "bullets"):
        tl = calm_timeline("9:16", [(t, props_for(t), 4.0, words)], "720p")
        d = rend(dyn(tl))
        assert d.dyn.kind(d.scenes[0]) is not None
        box = [int(v) for v in R.caption_box(d.frame, d.out_w / float(d.frame.W))]
        with_words = d.frame_at(1.0).crop(box)
        no_words = rend(dyn(calm_timeline("9:16", [(t, props_for(t), 4.0, [])], "720p"))).frame_at(1.0).crop(box)
        assert mad(with_words, no_words) > 2.0, t                                    # pop captions are there over a text or chart scene
        off = dyn(calm_timeline("9:16", [(t, props_for(t), 4.0, words)], "720p"))
        off["captions"] = False
        off_nw = dyn(calm_timeline("9:16", [(t, props_for(t), 4.0, [])], "720p"))
        off_nw["captions"] = False
        assert rend(off).frame_at(1.0).tobytes() == rend(off_nw).frame_at(1.0).tobytes(), t   # captions off: nothing is added


def test_non_latin_captions_over_a_text_scene_keep_the_calm_style():
    tl = calm_timeline("9:16", [("chart", props_for("chart"), 4.0, [["你好", 0.2, 0.9], ["世界", 0.9, 1.6]])], "720p")
    assert rend(dyn(tl)).frame_at(1.0).size == (720, 1280)


# ------------------------------------------------------------------ chunks
def test_chunk_frames_equal_whole_video_frames_for_every_family():
    scenes = [("photo_frame", props_for("photo_frame"), 3.0, []), ("title", props_for("title"), 3.0, [list(w) for w in WORDS]),
              ("bullets", props_for("bullets"), 4.0, []), ("chart", props_for("chart"), 3.0, []), ("ranking", props_for("ranking"), 3.5, []),
              ("stat", props_for("stat"), 3.0, []), ("clip", {"asset": "k", "user_clip": True, "fit": "fit"}, 2.0, []), ("quote", props_for("quote"), 3.0, [])]
    tl = dyn(calm_timeline("9:16", scenes, "720p"))
    full = rend(tl)
    for lo in (1, 2, 3, 4, 6):
        ch = TL.chunk_timeline({**tl}, lo, lo + 2)
        part = rend(ch)
        base = tl["scenes"][lo]["start"]
        for dt in (0.0, 0.05, 0.12, 0.2, 0.45, 0.6, 0.75, 1.1, 1.6, 2.4):
            if dt >= tl["scenes"][lo]["duration"] + tl["scenes"][min(lo + 1, len(scenes) - 1)]["duration"]:
                continue
            if lo == 6 and dt < 0.4:   # the calm crossfade into the own clip: the CALM renderer itself differs there by up to 0.02 grey levels between chunk and whole video
                continue               # with the test clip (pre-existing, not dynamic; see docs/DYNAMIC_MOTION_V2_R530.md); the own clip's frames after it are checked
            assert full.frame_at(base + dt).tobytes() == part.frame_at(dt).tobytes(), (lo, dt)


# ------------------------------------------------------------------ safety
def onsets(tl, r):
    """Every flash or reveal-flash onset (global seconds) of a dynamic timeline: cut flashes, zoom flashes, gallery flashes and reveal glows."""
    out = []
    sc = r.scenes
    for i, s in enumerate(sc):
        T0 = float(s["start"])
        dur = float(s["duration"])
        kind = r.dyn.kind(s)
        if i > 0 and kind is not None and r.dyn.kind(sc[i - 1]) is not None:
            kt = K.transition_for(s.get("id", ""), T0, float(sc[i - 1]["duration"]), dur)
            if kt in ("cut", "glitch", "zoom") and K.transition_flash(kt, 0.01 if kt != "zoom" else K.TRANSITION_S / 2, dur, float(sc[i - 1]["duration"])) > 0:
                out.append(T0)
        if kind in ("data",):
            out += DS.reveal_onsets(r.dyn.fx, s, T0)
    return sorted(out)


def test_no_more_than_three_flash_onsets_in_any_second_with_tiny_scenes_and_many_reveals():
    rng = np.random.default_rng(7)
    types = ["chart", "timeline", "bullets", "title", "table", "pie", "photo_frame", "stat"]
    scenes = []
    for i in range(40):
        t = types[i % len(types)]
        scenes.append((t, props_for(t), float(rng.choice([0.2, 0.35, 0.5, 0.9, 1.2, 2.8])), []))
    tl = dyn(calm_timeline("9:16", scenes, "720p"))
    r = rend(tl)
    ons = onsets(tl, r)
    for a in ons:
        assert sum(1 for b in ons if a <= b < a + 1.0) <= K.MAX_FLASHES_PER_S, a
    assert DS.GLOW_ALPHA <= K.FLASH_CAP and R.FLASH_SOFT <= K.FLASH_CAP
    assert max(DS.glow_alpha(i / 100.0) for i in range(100)) <= K.FLASH_CAP


def test_measured_luminance_flashes_stay_under_three_a_second():
    """Frame-based: render 8 s of a dynamic video of short scenes at draft size and count rises of mean luminance by more than 10 percent of full scale (general flash)."""
    scenes = [(t, props_for(t), d, []) for t, d in (("title", 0.8), ("chart", 1.0), ("bullets", 0.6), ("photo_frame", 0.9), ("stat", 0.7), ("pie", 1.1), ("quote", 0.5),
                                                    ("timeline", 1.2), ("table", 0.6), ("photo_frame", 0.6))]
    tl = dyn(calm_timeline("9:16", scenes, "720p"))
    r = Renderer(tl, image_loader={"P1": photo(0)}.get, clip_loader=lambda k: FakeClip(), draft=True)
    lum = [float(np.asarray(r.frame_at(f / 30.0).convert("L"), dtype=np.float32).mean()) for f in range(int(tl["duration"] * 30))]
    rises = [i for i in range(1, len(lum)) if lum[i] - lum[i - 1] > 25.5 and not (lum[i - 1] - lum[i - 2] > 25.5 if i > 1 else False)]
    for a in rises:
        assert sum(1 for b in rises if a <= b < a + 30) <= 3, rises


@pytest.mark.parametrize("aspect", ASPECTS)
def test_the_camera_never_carries_the_content_box_out_of_the_frame(aspect):
    fr = Frame.parse(aspect, "1080p")
    for caps in (True, False):
        ss = DS.safe_scale(fr, caps)
        x0, y0, x1, y1 = fr.box(caps)
        g = K.BeatGrid(0.5, 0.0)
        for i in range(200):
            lt = i / 40.0
            s, dx, dy = DS.camera_params({"id": "x%d" % (i % 5), "duration": 5.0}, lt, 10.0, g, ss)
            assert 1.0 <= s <= max(1.0, ss) + 1e-9
            for (px, py) in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
                qx = fr.W / 2 + (px - fr.W / 2) * s + dx * fr.W
                qy = fr.H / 2 + (py - fr.H / 2) * s + dy * fr.W
                assert -0.5 <= qx <= fr.W + 0.5 and -0.5 <= qy <= fr.H + 0.5, (aspect, caps, lt)
            if s > 1.0:   # and the drift never shows past the picture's edge
                assert abs(dx) * fr.W <= (s - 1.0) * fr.W / 2 + 1e-6 and abs(dy) * fr.W <= (s - 1.0) * fr.H / 2 + 1e-6


def test_the_persons_own_clip_is_never_warped_and_cuts_into_it_crossfade():
    props = {"asset": "k", "user_clip": True, "fit": "fit"}
    tl = calm_timeline("16:9", [("chart", props_for("chart"), 2.0, []), ("clip", props, 4.0, [])], "720p")
    c, d = rend(tl), rend(dyn(tl))
    assert d.dyn.kind(d.scenes[1]) is None
    for t in (3.0, 4.5):
        assert c.frame_at(t).tobytes() == d.frame_at(t).tobytes()


# ------------------------------------------------------------------ kinetic type
def test_stat_count_never_passes_the_real_value_and_lands_with_a_size_punch():
    ps = [DT.count_progress(i / 100.0, 5.0) for i in range(0, 500)]
    assert max(ps) <= 1.0 and ps[-1] == 1.0 and all(b >= a for a, b in zip(ps, ps[1:]))
    sizes = [DT.land_scale(i / 100.0, 5.0) for i in range(0, 500)]
    assert 1.1 <= max(sizes[100:200]) <= 1.0 + DT.LAND_PUNCH + 1e-9 and sizes[-1] == pytest.approx(1.0)


def test_key_word_marker_ink_reads_on_every_theme_accent():
    from engine.theme import THEMES
    for name, th in THEMES.items():
        ink = DT.marker_ink(th.accent, th.title or th.text)
        assert DT.contrast(ink, th.accent[:3]) >= 3.0, name


def test_kinetic_title_words_arrive_one_by_one():
    tl = dyn(calm_timeline("9:16", [("title", {"title": "One two three four five six"}, 4.0, [])], "720p"))
    r = rend(tl)
    sc = r.scenes[0]
    assert DT.eligible(sc, r.frame)
    a, b, c = (DT.render(r, sc, lt, 0.5) for lt in (0.12, 0.45, 2.0))
    ink = lambda im: int((np.asarray(im.convert("L")) > 200).sum())   # noqa: E731 - bright text pixels
    assert ink(a) < ink(b) < ink(c)
    assert not DT.eligible({"type": "title", "props": {"title": "你好世界"}}, r.frame)
    assert not DT.eligible({"type": "title", "props": {"title": "x", "backdrop": {"asset": "P1"}}}, r.frame)


def test_landscape_photo_in_a_tall_frame_uses_the_full_width():
    fr = Frame.parse("9:16", "1080p")
    S = fr.width / fr.W
    rw, rh, _, _ = R.rest_geometry(photo(0, 1600, 1000), fr, S, True)
    assert rw >= 0.85 * fr.width                                             # before R530: 0.81 of the width (the content box at 93 percent)
    w, h, px, py, s = R.place(rw, rh, fr.width / 2, fr.height / 2, 1.05, 0.0, 0.0, 1.0, fr.width, fr.height)
    assert px - w / 2 >= 0 and px + w / 2 <= fr.width                          # still whole
    rw2, _, _, _ = R.rest_geometry(photo(0, 1000, 1600), fr, S, True)           # a portrait picture is unchanged
    x0, _, x1, _ = fr.box(True)
    assert rw2 <= (x1 - x0) * S * R.REST + 1


# ------------------------------------------------------------------ the record and the picker
PLAN = {"captions": True, "motion_style": "dynamic", "beats": [{"scene": {"type": t, "props": p}} for t, p in (
    ("title", {"title": "x"}), ("stat", {"value": "1"}), ("bullets", {}), ("chart", {}), ("map", {}), ("photo_frame", {"asset": "a"}), ("gallery", {"assets": ["a", "b"]}),
    ("clip", {"asset": "k", "user_clip": True}), ("presenter", {}))]}


def test_what_we_did_line_from_the_real_counts_in_english_and_spanish():
    e = motion_record.entry({"motion_style": "dynamic"}, PLAN)
    assert e["status"] == "applied" and e["n"] == 8 and e["scenes"] == 9 and e["steady"] == 1
    assert e["by"] == {"type": 2, "list": 1, "data": 2, "photo": 1, "gallery": 1, "board": 1}
    en, es = delivery.line(e, "en"), delivery.line(e, "es")
    assert en.startswith("Dynamic motion on 8 of 9 scenes: kinetic text (2), ") and "own clips (1)" in en and "pop in" in en
    assert es.startswith("Movimiento dinámico en 8 de 9 escenas: texto cinético (2), ") and "tus propios clips (1)" in es
    rec = delivery.build(event={"motion_style": "dynamic"}, plan=PLAN)
    assert any(x["field"] == "motion" for x in rec)
    v = delivery.view({"status": "COMPLETE", "delivery": delivery.dumps(rec)}, "en")
    row = next(x for x in v["delivery"] if x["field"] == "motion")
    assert row["title"] == "Motion" and row["line"] == en


def test_what_we_did_line_in_korean_and_japanese():
    e = motion_record.entry({"motion_style": "dynamic"}, PLAN)
    ko, ja = delivery.line(e, "ko"), delivery.line(e, "ja")
    assert ko.startswith("9개 장면 중 8개에 다이내믹 모션") and "(1)" in ko
    assert ja.startswith("9場面のうち8場面にダイナミックモーション") and ja.endswith("。")
    v = delivery.view({"status": "COMPLETE", "delivery": delivery.dumps(delivery.build(event={"motion_style": "dynamic"}, plan=PLAN))}, "ja")
    assert next(x for x in v["delivery"] if x["field"] == "motion")["title"] == "モーション"


def test_no_motion_entry_for_calm_and_not_applied_for_a_recording_led_video():
    assert motion_record.entry({}, {"beats": PLAN["beats"]}) is None
    assert motion_record.entry({"motion_style": "dynamic", "reduced_motion": True}, {}) is None
    assert not any(x["field"] == "motion" for x in delivery.build(event={}, plan={"beats": PLAN["beats"]}))
    e = motion_record.entry({"motion_style": "dynamic"}, {"kind": "recording", "beats": PLAN["beats"]})
    assert e["status"] == "not_available" and "own recording" in delivery.line(e, "en") and "tu propia grabación" in delivery.line(e, "es")
    own = motion_record.entry({"motion_style": "dynamic"}, {"beats": [{"scene": {"type": "clip", "props": {"asset": "k", "user_clip": True}}}]})
    assert own["status"] == "not_available" and "own clips" in delivery.line(own, "en")


def test_the_picker_note_says_what_dynamic_does_without_promising_beat_cuts():
    for loc in ("en", "es"):
        note = i18n.t("cap.motion.dynamic_note", loc)
        assert "experimental" in note.lower()
        assert "beat" not in note.lower() and "cortes al ritmo" not in note.lower()
    assert "own clips" in i18n.t("cap.motion.dynamic_note", "en") and "propios clips" in i18n.t("cap.motion.dynamic_note", "es")


def test_calm_never_imports_any_dynamic_module():
    code = ("import sys; sys.path[:0]=['lambdas','.']; from engine.renderer import Renderer; from tests.test_calm_golden_r341 import *; "
            "r=renderer(timeline('9:16',[('title',{'title':'x'},2.0,[]),('chart',{'kind':'bar','labels':['a'],'values':[1]},2.0,[])])); r.frame_at(0.5); r.frame_at(2.5); "
            "print(any(m in sys.modules for m in ('engine.dynamic_render','engine.dynamic_kit','engine.dynamic_scenes','engine.dynamic_type','engine.dynamic_scope','engine.tempo')))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."))
    assert out.stdout.strip().endswith("False"), out.stdout + out.stderr


def test_dynamic_chunk_hash_version_moved_and_calm_hash_did_not():
    base = calm_timeline("9:16", [("title", {"title": "x"}, 3.0, [])])
    assert K.VERSION == "4"
    assert TL.chunk_plan({**base, "motion_style": "calm"})[0]["hash"] == TL.chunk_plan(base)[0]["hash"]
