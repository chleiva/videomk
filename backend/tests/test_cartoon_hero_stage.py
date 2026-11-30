"""R274, Option A "hero stage" (docs/CARTOON_MEDIA_STAGING_2026-11-30.md, engine/cartoon_hero.py): a cartoon scene that carries the person's own photo or video stages it as the hero.

Deterministic, local, USD 0.00: no model, no network. Covers
  1. the knob `cartoon_media_layout` (plan > CARTOON_MEDIA_LAYOUT > hero) and its path plan -> timeline -> chunk hash -> renderer -> scene context,
  2. the layout TABLE: for every frame shape x picture shape x cast size, the screen's area matches the design, and nothing overlaps (screen, narrators, caption band, safe zones),
  3. `classic` reproduces today's geometry (a golden taken from the code before the change),
  4. the receded world: the one filter, applied only on media scenes, eased in, held across media scenes, flags untouched by it,
  5. the rules that already existed: the picture is shown whole, nothing is drawn over it, scenes without media are unchanged, drawing is deterministic.
"""
import copy
import json
import os
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from engine import cartoon_hero as CH, presenter_policy as pp, stage_plan as sp, stand_zone as sz
from engine.frame import Frame
from engine.renderer import Renderer
from engine.scenes import media_slot as MS
from engine.scenes.elements import presenter as pe
from engine.timeline import build_timeline, chunk_plan, chunk_timeline
from tests.element_utils import render
from tests.test_create_options import _plan

ASPECTS = ("9:16", "16:9", "1:1", "4:5")
SHAPES = {"vertical": 0.5625, "portrait photo": 0.75, "square": 1.0, "photo 4:3": 1.3333, "wide clip": 1.7778, "panorama": 2.0}
CAST = ["ines", "david", "priya"]
GOLDEN = os.path.join(os.path.dirname(__file__), "fixtures", "cartoon_hero", "classic_layout_golden.json")


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.delenv(CH.ENV, raising=False)
    monkeypatch.setenv("PRESENTERS", "1")
    yield
    pe.release()


def _ctx(aspect, captions=True, mode=None):
    fr = Frame.parse(aspect, "1080p")
    return SimpleNamespace(frame=fr, captions=captions, top=fr.margin_top, bottom=fr.content_bottom(captions), box=fr.box(captions), cartoon_media_layout=mode)


def _props(aspect, ratio, n=1, backdrop="plan", kind="photo"):
    bd = {"plan": "tall_castle_tower" if aspect in ("9:16", "4:5") else "rainbow_meadow", "drawn": sz.PROC_ID, None: None}[backdrop]
    p = {"character": CAST[0], "side": "left", "ratio": ratio, **({"backdrop": bd} if bd else {}), **({"cast": CAST[:n]} if n > 1 else {})}
    p.update({"photo": "P1"} if kind == "photo" else {"user_clip": "V1", "clip_asset": "c.mp4"})
    return p


def _frac(lay, fr):
    x0, y0, x1, y1 = lay["screen"]
    return (x1 - x0) * (y1 - y0) / (fr.W * fr.H)


# ============================================================================= 1. the knob
def test_the_knob_is_read_plan_then_environment_then_hero(monkeypatch):
    assert CH.DEFAULT == "hero" and CH.MODES == ("hero", "classic")
    assert CH.resolve() == "hero" and CH.resolve("nonsense") == "hero" and CH.resolve("CLASSIC") == "classic"
    monkeypatch.setenv(CH.ENV, "classic")
    assert CH.resolve() == "classic" and CH.resolve("hero") == "hero"          # a plan value beats the environment
    monkeypatch.setenv(CH.ENV, "garbage")
    assert CH.resolve() == "hero"
    assert CH.mode(None) == "hero" and CH.mode(SimpleNamespace(cartoon_media_layout="classic")) == "classic" and CH.mode(SimpleNamespace()) == "hero"


def test_the_knob_travels_plan_to_timeline_to_chunk_hash_to_the_renderer_context():
    tl = build_timeline(_plan(), [{"duration": 3.0}] * 4, video_id="v")
    assert tl["cartoon_media_layout"] == "hero"
    classic = build_timeline({**_plan(), "cartoon_media_layout": "classic"}, [{"duration": 3.0}] * 4, video_id="v")
    assert classic["cartoon_media_layout"] == "classic"
    a, b = chunk_plan(tl, 4), chunk_plan(classic, 4)
    assert len(a) == len(b) and all(x["hash"] != y["hash"] for x, y in zip(a, b))                  # the two layouts never share a cached segment
    assert chunk_timeline(classic, 0, 2)["cartoon_media_layout"] == "classic"
    r = Renderer({**chunk_timeline(classic, 0, 2), "frame": {"aspect": "9:16", "resolution": "1080p"}, "width": 1080, "height": 1920})
    assert r.ctx.cartoon_media_layout == "classic"
    assert Renderer(chunk_timeline(tl, 0, 2)).ctx.cartoon_media_layout == "hero"
    old = {k: v for k, v in chunk_timeline(tl, 0, 2).items() if k != "cartoon_media_layout"}       # a timeline made before the knob existed: the environment / the default decides
    assert Renderer(old).ctx.cartoon_media_layout is None


def test_the_environment_switch_restores_the_classic_layout_without_a_code_change(monkeypatch):
    props = _props("9:16", 0.5625)
    hero = pe.layout(props, _ctx("9:16"))
    monkeypatch.setenv(CH.ENV, "classic")
    classic = pe.layout(props, _ctx("9:16"))
    assert hero["media_layout"] == "hero" and "media_layout" not in classic and hero["screen"] != classic["screen"]


# ============================================================================= 2. the table: geometry for every frame shape x picture shape x cast size
def _boxes(lay, aspect, props):
    return sp.real_boxes(lay, aspect, props.get("cast") or [props["character"]])


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("backdrop", ["plan", "drawn", None])
@pytest.mark.parametrize("n", [1, 2, 3])
def test_nothing_overlaps_and_everything_stays_in_its_zone(aspect, backdrop, n):
    ctx = _ctx(aspect)
    fr = ctx.frame
    cap_top = sz.caption_top(fr) * fr.H
    seen = 0
    for name, r in SHAPES.items():
        props = _props(aspect, r, n, backdrop)
        lay = pe.layout(props, ctx)
        assert lay["media_layout"] == "hero", (aspect, name)
        x0, y0, x1, y1 = lay["screen"]
        assert abs((x1 - x0) / (y1 - y0) - r) / r < 0.01, (aspect, name)                       # the screen hugs the picture: whole, never cropped, no bars
        assert 0 <= x0 < x1 <= fr.W and fr.margin_top <= y0 and y1 <= cap_top, (aspect, name)  # inside the frame, below the top safe band, above the caption band
        cx0, cy0, cx1, cy1 = lay["content"]
        assert cx0 - 1e-6 <= x0 and x1 <= cx1 + 1e-6 and cy0 - 1e-6 <= y0 and y1 <= cy1 + 1e-6
        for b in _boxes(lay, aspect, props):
            assert 0 <= b[0] and b[2] <= 1 and 0 <= b[1] and b[3] * fr.H <= cap_top + 1e-6, (aspect, name, b)      # nobody cut off, feet above the caption band
            assert b[2] * fr.W <= fr.W - fr.right_reserve + 1e-6, (aspect, name, b)                               # the platform's right column stays free (9:16: 130 px)
            assert b[2] <= x0 / fr.W + 1e-6 or b[0] >= x1 / fr.W - 1e-6 or b[3] <= y0 / fr.H + 1e-6 or b[1] >= y1 / fr.H - 1e-6, (aspect, name, b)   # the narrator never covers the screen
        figs = lay.get("figures") or [lay]
        assert len(figs) == n and all(300.0 * f["ppu"] / fr.H >= CH.MIN_FIG - 1e-6 for f in figs)               # the hero stage's own floor (K_MIN does not apply)
        bs = sorted(_boxes(lay, aspect, props), key=lambda b: b[0])
        assert all(a[2] <= c[0] + 1e-6 for a, c in zip(bs, bs[1:])) or n == 1                                   # the guides do not stand on each other
        seen += 1
    assert seen == len(SHAPES)


@pytest.mark.parametrize("aspect", ASPECTS)
def test_the_narrator_stands_beside_a_vertical_or_square_picture_and_below_a_wide_one(aspect):
    ctx = _ctx(aspect)
    for name, r in SHAPES.items():
        lay = pe.layout(_props(aspect, r, 1, "drawn"), ctx)
        x0, y0, x1, y1 = lay["screen"]
        b = _boxes(lay, aspect, {"character": CAST[0]})[0]
        if lay["media_mode"] == "beside":
            assert b[0] * ctx.frame.W >= x1 - 1e-6 and r < 1.12 or aspect == "16:9" or r >= 1.12, (aspect, name)     # at the right of the screen
            assert abs(lay["ground"] - y1) <= 0.04 * ctx.frame.H                                                    # bottom-aligned with it (within the gap the caption band leaves)
        else:
            assert b[1] * ctx.frame.H >= y1 - 1e-6 and aspect != "16:9", (aspect, name)                           # under the screen (pass 2: a square picture may take it, see the square test)
    assert {pe.layout(_props(aspect, 0.5625, 1, "drawn"), ctx)["media_mode"]} == {"beside"}
    assert {pe.layout(_props(aspect, 1.7778, 1, "drawn"), ctx)["media_mode"]} == ({"beside"} if aspect == "16:9" else {"below"})


# the design's screen areas (the doc's table, share of the frame) and what is measured on the real layout; every row has its tolerance
AREA = {("9:16", "vertical"): (0.31, 0.03), ("9:16", "wide clip"): (0.27, 0.03), ("16:9", "wide clip"): (0.40, 0.03), ("16:9", "vertical"): (0.137, 0.02),
        ("1:1", "vertical"): (0.23, 0.02), ("4:5", "vertical"): (0.33, 0.03)}


@pytest.mark.parametrize("key", sorted(AREA))
def test_the_screen_area_matches_the_design(key):
    aspect, name = key
    want, tol = AREA[key]
    ctx = _ctx(aspect)
    for backdrop in ("drawn", "plan"):
        got = _frac(pe.layout(_props(aspect, SHAPES[name], 1, backdrop), ctx), ctx.frame)
        assert abs(got - want) <= tol, (key, backdrop, round(got, 3))


def test_the_vertical_clip_in_a_vertical_frame_is_more_than_three_times_todays_area():
    ctx = _ctx("9:16")
    props = _props("9:16", 0.5625, 1, "plan")
    hero, classic = _frac(pe.layout(props, ctx), ctx.frame), _frac(pe.layout(props, _ctx("9:16", mode="classic")), ctx.frame)
    assert classic < 0.1 and hero > 3.0 * classic


def test_the_wide_screen_takes_the_width_and_the_narrator_gets_what_is_left_but_never_less_than_the_floor():
    for aspect in ("9:16", "4:5", "1:1"):
        ctx = _ctx(aspect)
        for r in (1.2, 1.333, 1.5, 1.7778, 2.0):
            lay = pe.layout(_props(aspect, r, 1, "drawn"), ctx)
            fig = 300.0 * lay["ppu"] / ctx.frame.H
            assert CH.MIN_FIG - 1e-6 <= fig <= CH.LAYOUT[aspect]["wide"][3] + 1e-6


def test_a_conversation_keeps_every_guide_beside_the_screen_and_the_speaker_is_one_of_them():
    ctx = _ctx("9:16")
    for n in (2, 3):
        props = {**_props("9:16", 0.5625, n, "drawn"), "character": CAST[n - 1]}
        lay = pe.layout(props, ctx)
        figs = lay["figures"]
        assert [f["character"] for f in figs] == CAST[:n] and [round(f["x"]) for f in figs] == sorted(round(f["x"]) for f in figs)
        assert lay["x"] == figs[n - 1]["x"] and [f["toward"] for f in figs].count(0.0) == 1
        assert all(f["content_side"] == -1 for f in figs)                                                   # the screen is at their left


def test_no_known_shape_yet_uses_the_natural_row_of_the_frame_and_a_moment_that_is_too_narrow_still_plays_as_before():
    for aspect, want in (("9:16", "beside"), ("16:9", "beside"), ("1:1", "below")):
        lay = pe.layout({"character": "ines", "photo": "P1", "backdrop": sz.PROC_ID}, _ctx(aspect))
        assert lay["media_mode"] == want and lay["screen"] == tuple(lay["content"])
    rect, fw = pe.board_rect({"character": "ines", "user_clip": "V1", "backdrop": sz.PROC_ID, "ratio": 0.4}, {"aspect": "9:16", "resolution": "1080p"})
    assert MS.video_mode(rect[2] - rect[0], fw) == "play"                                                 # the guard is measured on the region, not on the hugged screen (R274 risk 6)


def test_the_silhouette_and_size_data_of_the_table_are_honest():
    measured = sp.silhouettes()
    for cid, above in CH.ABOVE.items():                                                                     # pass 2: the heads' height the screen is spaced from
        assert above - 3.0 <= measured[cid]["above"] * 1.0 <= above + 0.5, cid
    for cid, (left, right) in CH.SIL.items():
        assert measured[cid]["right"] <= right + 0.5 and -measured[cid]["left"] <= left + 0.5, cid           # the table never understates a character's reach
        assert CH.SIZE[cid] == pe.CAST[cid]["size"], cid
    assert set(CH.SIL) == set(pe.CAST) and CH.TALLEST == sp.TALLEST and CH.MIN_FIG == sp.MIN_FIG
    for aspect, rows in CH.LAYOUT.items():
        fr = Frame.parse(aspect, "1080p")
        for name, (kind, (x0, x1, y0, y1), nx, nh, feet) in rows.items():
            assert 0 < x0 < x1 <= 1 and fr.margin_top / fr.H <= y0 < 0.3 and nh >= CH.MIN_FIG and (y1 is None or y1 * fr.H <= sz.caption_top(fr) * fr.H), (aspect, name)
            assert feet * fr.H <= sz.caption_top(fr) * fr.H and (y1 is None or kind == "beside")


# ============================================================================= 3. classic reproduces today's geometry
def test_classic_reproduces_the_layout_of_the_code_before_the_hero_stage(monkeypatch):
    monkeypatch.setenv(CH.ENV, "classic")
    golden = json.load(open(GOLDEN))
    assert len(golden) == 96
    for key, want in golden.items():
        aspect, label, n, r = key.split("|")
        props = {"character": "fox", "side": "left", "photo": "P1", "ratio": float(r)}
        bd = {"plan": "tall_castle_tower" if aspect in ("9:16", "4:5") else "rainbow_meadow", "drawn": sz.PROC_ID, "plain": None}[label]
        if bd:
            props["backdrop"] = bd
        if n == "2":
            props["cast"] = ["fox", "bear"]
        lay = pe.layout(props, _ctx(aspect, mode=None))
        got = {"screen": [round(v, 2) for v in lay["screen"]], "content": [round(v, 2) for v in lay["content"]], "ppu": round(lay["ppu"], 4), "x": round(lay["x"], 2), "ground": round(lay["ground"], 2)}
        assert got == want, key
        assert "media_layout" not in lay


# ============================================================================= 4. the receded world
def _img(w=320, h=480):
    a = np.zeros((h, w, 3), np.uint8)
    a[:, :, 0] = np.linspace(40, 240, w)[None, :]
    a[:, :, 1] = np.linspace(200, 60, h)[:, None]
    a[::8, :, 2] = 255
    a[:, ::8, 2] = 30
    return Image.fromarray(a, "RGB")


def _sat(im):
    a = np.asarray(im.convert("RGB"), float)
    return float(((a.max(axis=2) - a.min(axis=2)) / np.maximum(a.max(axis=2), 1)).mean())


def _world(im):
    """the strip along the top of the frame: nothing but the world is drawn there in any shape"""
    return im.crop((0, 0, im.width, 40))


def _detail(im):
    a = np.asarray(im.convert("L"), float)
    return float(np.abs(np.diff(a, axis=1)).mean())


def test_the_calm_filter_lowers_colour_softens_focus_hazes_and_is_the_identity_at_zero():
    im = _img()
    assert CH.calm(im, 0.0) is im
    out = CH.calm(im, 1.0)
    assert out.size == im.size and out.mode == "RGB"
    assert _sat(out) < 0.65 * _sat(im)                                                                       # colour x 0.45 and a haze on top
    assert _detail(out) < 0.35 * _detail(im)                                                                # soft focus
    sky = CH.tint(im)
    assert abs(np.asarray(out, float).mean() - (0.78 * np.asarray(ImageEnhance_color(im, CH.WORLD["sat"]), float).mean() + 0.22 * np.mean(sky))) < 6.0
    assert list(np.asarray(CH.calm(im, 1.0))[3, 3]) == list(np.asarray(out)[3, 3])                          # deterministic
    half = CH.calm(im, 0.5)
    assert _sat(out) < _sat(half) < _sat(im)                                                                # it eases between the two
    assert CH.WORLD == {"sat": 0.45, "blur": 5.0, "haze": 0.22, "ease_s": 0.45}


def ImageEnhance_color(im, k):
    from PIL import ImageEnhance
    return ImageEnhance.Color(im).enhance(k)


def test_the_world_is_eased_in_over_045_seconds_and_held_when_the_scene_before_was_a_media_scene():
    xs = [CH.ease(t / 100.0) for t in range(0, 60)]
    assert xs[0] == 0.0 and xs[45] == pytest.approx(1.0) and xs[-1] == 1.0 and all(a <= b + 1e-12 for a, b in zip(xs, xs[1:]))
    assert CH.ease(0.0, hold=True) == 1.0 and CH.ease(0.1, hold=True) == 1.0


def _scene(i, start, dur, props):
    return {"id": f"{i:08x}", "type": "presenter", "start": start, "duration": dur, "props": {"character": "ines", "backdrop": sz.PROC_ID, **props}, "words": []}


def test_the_timeline_holds_the_receded_world_across_media_scenes_and_at_the_start_of_the_video():
    media = {"photo": "P1", "asset": "a.jpg", "ratio": 0.75}
    narr = {"heading": "Hello"}
    sc = [_scene(1, 0, 4, narr), _scene(2, 4, 4, media), _scene(3, 8, 4, media), _scene(4, 12, 4, narr), _scene(5, 16, 4, {"user_clip": "V1", "clip_asset": "c.mp4"})]
    pp.link(sc)
    assert [bool(s["props"].get("calm_hold")) for s in sc] == [False, False, True, False, False]            # narrator -> media recedes; media -> media holds; media -> narrator is in full colour
    first = [_scene(1, 0, 4, media)]
    pp.link(first)
    assert first[0]["props"]["calm_hold"] is True                                                           # a video that opens on media: nothing before it to wash out of
    pp.link(sc[2:3])
    assert sc[2]["props"]["calm_hold"] is True and "calm_hold" not in _scene(9, 0, 4, narr)["props"]


def _scene_frame(props, lt, dur=7.0, mode=None, aspect="9:16", hold=False, strip=False):
    fr = Frame.parse(aspect, "1080p")
    media = Image.new("RGB", (800, 600), (230, 40, 40))
    sc = {"id": "s1", "type": "presenter", "start": 0.0, "duration": dur, "props": pe._sanitize({**props, "heading": "x"}), "words": [], "transition": "none"}
    pp.link([sc])
    sc["props"].pop("calm_hold", None)   # (link() holds the world at the start of a video: this helper asks for each case itself)
    if hold:
        sc["props"]["calm_hold"] = True
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": "1080p"}, "theme": "sunrise", "captions": False, "outro": False, "duration": dur,
          "scenes": [sc], **({"cartoon_media_layout": mode} if mode else {})}
    pe.release()
    return Renderer(tl, image_loader=lambda k: media)._draw_spec(sc, lt)


def _patch(im, x, y, s=40):
    return np.asarray(im.convert("RGB"))[y:y + s, x:x + s].tobytes()


def _has_media(aspect, ratio=0.75):
    return {"photo": "P1", "asset": "a.jpg", "ratio": ratio, "backdrop": sz.PROC_ID}


@pytest.mark.parametrize("aspect", ["9:16", "16:9"])
def test_the_calm_filter_is_applied_only_on_media_scenes(aspect):
    plain = _scene_frame({"character": "ines", "backdrop": sz.PROC_ID}, 3.0, aspect=aspect)
    media = _scene_frame(_has_media(aspect), 3.0, aspect=aspect)
    classic = _scene_frame(_has_media(aspect), 3.0, aspect=aspect, mode="classic")
    for x, y in ((0, 0), (media.width - 40, 0)):     # corners nobody draws on
        assert _sat(Image.frombytes("RGB", (40, 40), _patch(media, x, y))) < 0.8 * _sat(Image.frombytes("RGB", (40, 40), _patch(plain, x, y)))
    assert _sat(_world(media)) < 0.8 * _sat(_world(plain))
    assert _patch(classic, 0, 0) == _patch(plain, 0, 0)                                                     # the classic layout never recedes the world
    hero_plain = _scene_frame({"character": "ines", "backdrop": sz.PROC_ID}, 3.0, aspect=aspect, mode="hero")
    assert np.array_equal(np.asarray(hero_plain), np.asarray(plain))                                        # scenes WITHOUT media: the same pixels with the knob at hero or at the default


def test_a_scene_without_media_is_identical_in_hero_and_in_classic():
    props = {"character": "david", "backdrop": sz.PROC_ID, "heading": "Why?", "points": ["one", "two"]}
    for aspect in ASPECTS:
        a = _scene_frame(props, 2.0, aspect=aspect, mode="hero")
        b = _scene_frame(props, 2.0, aspect=aspect, mode="classic")
        assert np.array_equal(np.asarray(a), np.asarray(b)), aspect
        assert pe.layout(props, _ctx(aspect, mode="hero")) == pe.layout(props, _ctx(aspect, mode="classic"))


def test_the_world_recedes_at_the_start_of_a_media_scene_after_a_narrator_scene_and_does_not_flicker_between_media_scenes():
    props = _has_media("9:16")
    start = _scene_frame(props, 0.0)
    settled = _scene_frame(props, 3.0)
    plain = _scene_frame({"character": "ines", "backdrop": sz.PROC_ID}, 0.0)
    assert _patch(start, 0, 0) == _patch(plain, 0, 0)                                                       # the first frame still shows the full world (the cross-fade comes from the scene before)
    mid = _scene_frame(props, 0.2)
    assert _sat(_world(plain)) > _sat(_world(mid)) > _sat(_world(settled))                                                          # then it recedes
    held0, held3 = _scene_frame(props, 0.0, hold=True), _scene_frame(props, 3.0, hold=True)
    assert _patch(held0, 0, 0) == _patch(held3, 0, 0)                                                       # receded from the first frame: no change at the cut between two media scenes


def test_the_filter_comes_after_the_world_is_drawn_so_flags_and_every_animation_recede_with_it(monkeypatch):
    from engine import vector_scene as vs
    from engine.scenes.elements import vector_scene as vse
    seen = []
    base = Image.new("RGB", (1080, 1920), (200, 40, 40))
    monkeypatch.setattr(vs, "frame_for", lambda folder, w, h, t, dur: base)
    monkeypatch.setattr(vse, "package_folder", lambda cid: "/nowhere")
    real = CH.calm
    monkeypatch.setattr(CH, "calm", lambda im, k, scale=1.0: (seen.append((im is base, k, round(scale, 3))), real(im, k, scale))[1])
    props = {"character": "ines", "backdrop": "tall_castle_tower", "photo": "P1", "asset": "a.jpg", "ratio": 0.75}
    fr = Frame.parse("9:16", "1080p")
    sc = {"id": "s1", "type": "presenter", "start": 0.0, "duration": 7.0, "props": pe._sanitize({**props, "heading": "x"}), "words": []}
    tl = {"fps": 30, "width": 1080, "height": 1920, "frame": {"aspect": "9:16", "resolution": "1080p"}, "theme": "sunrise", "captions": False, "outro": False, "duration": 7.0, "scenes": [sc]}
    Renderer(tl, image_loader=lambda k: Image.new("RGB", (400, 300), (0, 0, 200)))._draw_spec(sc, 3.0)
    assert seen and seen[0] == (True, 1.0, 1.0)                                                             # the filter gets the world exactly as vector_scene drew it (the flag rig is upstream of it)
    assert base.getpixel((5, 5)) == (200, 40, 40)                                                            # (the cached drawing itself is never changed)


# ============================================================================= 5. the rules that already existed
def _checker(w, h):
    a = np.zeros((h, w, 3), np.uint8)
    a[:] = (230, 230, 230)
    a[: h // 8, : w // 8] = (255, 0, 0)
    a[: h // 8, -w // 8:] = (0, 255, 0)
    a[-h // 8:, : w // 8] = (0, 0, 255)
    a[-h // 8:, -w // 8:] = (255, 255, 0)
    return Image.fromarray(a, "RGB")


@pytest.mark.parametrize("aspect,size", [("9:16", (900, 1600)), ("9:16", (1600, 900)), ("16:9", (900, 1600)), ("16:9", (1600, 900)), ("1:1", (1200, 900)), ("4:5", (900, 900))])
def test_the_picture_is_shown_whole_and_nothing_is_drawn_over_it(aspect, size, monkeypatch):
    fr = Frame.parse(aspect, "1080p")
    pic = _checker(*size)
    props = pe._sanitize({"character": "ines", "backdrop": sz.PROC_ID, "heading": "x", "photo": "P1", "asset": "a.jpg", "ratio": round(size[0] / size[1], 4)})
    sc = {"id": "s1", "type": "presenter", "start": 0.0, "duration": 7.0, "props": props, "words": [["hello", 1.0, 1.4], ["there", 1.5, 1.9], ["my", 2.0, 2.2], ["friend", 2.3, 2.9]], "transition": "none"}
    pp.link([sc])
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": "1080p"}, "theme": "sunrise", "captions": True, "outro": False, "duration": 7.0, "scenes": [sc]}
    full = np.asarray(Renderer(tl, image_loader=lambda k: pic)._draw_spec(sc, 3.0)).astype(int)
    lay = pe.layout(props, SimpleNamespace(frame=fr, captions=True))
    x0, y0, x1, y1 = (int(round(v)) for v in lay["screen"])
    inner = _inner(lay, size)
    # the four coloured corners of the picture are all there: whole, not cropped
    for want in ((255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)):
        px, py = _corner(inner, want)
        assert np.abs(full[py, px] - np.array(want)).max() < 60, (aspect, size, want, full[py, px])
    # nothing over it: with no narrator and no captions the very same pixels are inside the screen
    monkeypatch.setattr(pe, "_draw_character", lambda *a, **k: None)
    tl2 = dict(tl, captions=False)
    bare = np.asarray(Renderer(tl2, image_loader=lambda k: pic)._draw_spec(dict(sc, words=[]), 3.0)).astype(int)
    inside = (slice(y0, y1), slice(x0, x1))
    assert np.array_equal(full[inside], bare[inside]), (aspect, size)


def _inner(lay, size):
    x0, y0, x1, y1 = lay["screen"]
    b = max(6.0, MS.BEZEL * min(x1 - x0, y1 - y0))
    ix0, iy0, ix1, iy1 = x0 + b, y0 + b, x1 - b, y1 - b
    ox, oy, w, h = MS.contain(ix1 - ix0, iy1 - iy0, size[0], size[1])
    return ix0 + ox, iy0 + oy, ix0 + ox + w, iy0 + oy + h


def _corner(rect, color):
    """a pixel well inside the corner patch of the picture (the patch is an eighth of each side)"""
    x0, y0, x1, y1 = rect
    fx, fy = (0.0625 if color in ((255, 0, 0), (0, 0, 255)) else 0.9375), (0.0625 if color in ((255, 0, 0), (0, 255, 0)) else 0.9375)
    return int(x0 + fx * (x1 - x0)), int(y0 + fy * (y1 - y0))


def test_drawing_is_deterministic_and_does_not_depend_on_what_was_drawn_before():
    props = _has_media("9:16")
    a = np.asarray(_scene_frame(props, 3.0))
    _scene_frame({"character": "fox", "backdrop": sz.PROC_ID, "heading": "x"}, 1.0)
    b = np.asarray(_scene_frame(props, 3.0))
    assert np.array_equal(a, b)


def test_captions_have_their_own_band_clear_of_the_screen_and_the_narrator():
    for aspect in ASPECTS:
        fr = Frame.parse(aspect, "1080p")
        band_top = sz.caption_top(fr) * fr.H
        for name, r in SHAPES.items():
            for n in (1, 3):
                props = _props(aspect, r, n, "drawn")
                lay = pe.layout(props, _ctx(aspect))
                assert lay["screen"][3] <= band_top and all(b[3] * fr.H <= band_top for b in _boxes(lay, aspect, props)), (aspect, name, n)


def test_the_heading_is_never_drawn_over_the_picture_and_the_text_does_not_move_the_layout():
    a = pe.layout({**_props("9:16", 0.5625, 1, "drawn"), "heading": "x"}, _ctx("9:16"))
    b = pe.layout({**_props("9:16", 0.5625, 1, "drawn"), "heading": "A much longer heading that has no place on the picture at all"[:48]}, _ctx("9:16"))
    assert a == b                                                                                           # media scenes keep no text of their own: the layout is a function of the shape alone


def test_the_screen_grows_from_92_percent_as_it_fades_in_and_is_full_size_from_040_seconds():
    props = _has_media("9:16")
    lay = pe.layout(pe._sanitize({**props, "heading": "x"}), _ctx("9:16"))
    x0, y0, x1, y1 = (int(v) for v in lay["screen"])
    row = (y0 + y1) // 2

    def edge(lt):   # the leftmost dark-frame pixel of the screen on its middle row (the frame is darker than the world there)
        im = np.asarray(_scene_frame(props, lt)).astype(int)
        line = im[row, max(0, x0 - 40): x0 + 40]
        dark = np.where(line.sum(axis=1) < 150)[0]
        return None if not len(dark) else max(0, x0 - 40) + int(dark[0])
    early, late = edge(0.30), edge(1.0)
    assert late is not None and abs(late - x0) <= 5
    assert early is None or early > late + 2                                                                # smaller while it is still growing


# ============================================================================= 6. pass 2: the world behind the media, the square row, the group centred, the spacing, one screen per picture
BD = sz.PROC_ID


def _linked(specs, mode=None):
    """scenes from [(has_media, backdrop or None)] -> linked scenes"""
    sc = []
    for i, (media, bd) in enumerate(specs):
        props = {"character": "ines", **({"backdrop": bd} if bd else {}), **({"photo": "P1", "asset": "a.jpg", "ratio": 0.75} if media else {"heading": "Hello"})}
        sc.append({"id": f"{i:08x}", "type": "presenter", "start": i * 4.0, "duration": 4.0, "props": props, "words": []})
    pp.link(sc, mode)
    return sc


def _bds(sc):
    return [s["props"].get("backdrop") for s in sc]


def test_a_media_scene_without_a_world_takes_the_nearest_one_earlier_first_then_later():
    # none in the whole video: the plain stage stays
    sc = _linked([(True, None), (False, None), (True, None)])
    assert _bds(sc) == [None, None, None] and not any(s["props"].get("backdrop_inherited") for s in sc)
    # only later ones: the first world the video shows
    sc = _linked([(True, None), (True, None), (False, "A"), (False, "B")])
    assert _bds(sc) == ["A", "A", "A", "B"]
    # only earlier ones
    sc = _linked([(False, "A"), (False, "B"), (True, None), (True, None)])
    assert _bds(sc) == ["A", "B", "B", "B"]
    # both: the earlier one wins, and a run of consecutive media scenes shares ONE world
    sc = _linked([(False, "A"), (True, None), (True, None), (True, None), (False, "B"), (True, None)])
    assert _bds(sc) == ["A", "A", "A", "A", "B", "B"]
    assert [bool(s["props"].get("backdrop_inherited")) for s in sc] == [False, True, True, True, False, True]
    # a media scene with a world of its own keeps it; a scene without media never gets one
    sc = _linked([(False, "A"), (True, "C"), (True, None), (False, None)])
    assert _bds(sc) == ["A", "C", "C", None]


def test_inheriting_is_data_in_the_timeline_idempotent_and_off_with_the_classic_layout():
    specs = [(True, None), (True, None), (False, BD)]
    sc = _linked(specs)
    again = copy.deepcopy(sc)
    pp.link(again)
    assert again == sc                                                                                          # the same scenes, linked twice: the same result
    classic = _linked(specs, "classic")
    assert _bds(classic) == [None, None, BD]                                                                    # classic: the stage as it was
    sc2 = copy.deepcopy(sc)
    pp.link(sc2, "classic")
    assert _bds(sc2) == [None, None, BD] and not any(s["props"].get("backdrop_inherited") for s in sc2)       # (and takes what an earlier link inherited off again)
    tl = {"fps": 30, "width": 1080, "height": 1920, "theme": "sunrise", "captions": True, "language": "en", "scenes": sc, "duration": 12.0, "outro": False}
    own = [{**s, "props": {k: v for k, v in s["props"].items() if k not in ("backdrop", "backdrop_inherited")}} for s in sc]
    assert chunk_plan(tl, 4)[0]["hash"] != chunk_plan({**tl, "scenes": own}, 4)[0]["hash"]                    # the world is part of the chunk hash


def test_the_real_timeline_hands_the_world_to_media_scenes_and_the_knob_switches_it_off():
    plan = _plan()
    beats = plan["beats"]
    assert len(beats) >= 3
    for b in beats:
        b["scene"] = {"type": "presenter", "props": {"character": "ines", "heading": "x"}}
    beats[0]["scene"]["props"].update({"photo": "P1", "asset": "a.jpg", "ratio": 1.5})
    beats[-1]["scene"]["props"]["backdrop"] = BD
    hero = build_timeline(plan, [{"duration": 3.0}] * len(beats), video_id="v")
    assert hero["scenes"][0]["props"]["backdrop"] == BD and hero["scenes"][0]["props"]["backdrop_inherited"] is True
    classic = build_timeline({**plan, "cartoon_media_layout": "classic"}, [{"duration": 3.0}] * len(beats), video_id="v")
    assert "backdrop" not in classic["scenes"][0]["props"]


def test_a_media_scene_that_inherited_a_world_is_drawn_on_it_receded():
    media = {"photo": "P1", "asset": "a.jpg", "ratio": 0.75}
    plain = _scene_frame({"character": "ines", **media}, 3.0)                                                   # no world anywhere: the plain stage
    sc = _linked([(True, None), (False, BD)])
    sc[0]["props"].update(media)
    inherited = _scene_frame({**sc[0]["props"]}, 3.0)
    own = _scene_frame({"character": "ines", "backdrop": BD, **media}, 3.0)
    assert not np.array_equal(np.asarray(plain), np.asarray(inherited))                                         # the world is there
    assert np.array_equal(np.asarray(inherited)[:200], np.asarray(own)[:200])                                   # and it is the same receded world a scene of its own would get
    assert _sat(_world(inherited)) < _sat(_world(_scene_frame({"character": "ines", "backdrop": BD, "heading": "x", "points": ["a"]}, 3.0)))


def _group(lay, aspect, props):
    """the group's vertical extent: the screen and every guide's body box"""
    fr = Frame.parse(aspect, "1080p")
    bs = _boxes(lay, aspect, props)
    return min([lay["screen"][1]] + [b[1] * fr.H for b in bs]), max([lay["screen"][3]] + [b[3] * fr.H for b in bs])


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("backdrop", ["plan", "drawn", None])
@pytest.mark.parametrize("n", [1, 2, 3])
def test_the_screen_and_the_guides_are_one_group_centred_between_the_top_safe_zone_and_the_caption_band(aspect, backdrop, n):
    ctx = _ctx(aspect)
    fr = ctx.frame
    top, bottom = float(fr.margin_top), sz.caption_top(fr) * fr.H
    for name, r in SHAPES.items():
        props = _props(aspect, r, n, backdrop)
        lay = pe.layout(props, ctx)
        g0, g1 = _group(lay, aspect, props)
        assert g0 >= top and g1 <= bottom, (aspect, name, n)
        assert abs((g0 + g1) / 2.0 - (top + bottom) / 2.0) <= 0.02 * fr.H, (aspect, name, n, round(g0), round(g1))   # centred within 2 % of the height


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("n", [1, 2, 3])
def test_the_spacing_between_the_screen_and_the_guides_is_small_and_the_same_in_every_shape(aspect, n):
    ctx = _ctx(aspect)
    fr = ctx.frame
    seen = {"below": [], "beside": []}
    for name, r in SHAPES.items():
        props = _props(aspect, r, n, "drawn")
        lay = pe.layout(props, ctx)
        scr = lay["screen"]
        bs = _boxes(lay, aspect, props)
        gap = (min(b[1] * fr.H for b in bs) - scr[3]) if lay["media_mode"] == "below" else (min(b[0] * fr.W for b in bs) - scr[2])
        want = CH.GAP_Y * fr.H if lay["media_mode"] == "below" else CH.SIDE_GAP * fr.W
        assert want - 1.0 <= gap <= want + 0.014 * (fr.H if lay["media_mode"] == "below" else fr.W), (aspect, n, name, lay["media_mode"], round(gap, 1), round(want, 1))
        seen[lay["media_mode"]].append(gap)
    for mode, gaps in seen.items():
        assert not gaps or max(gaps) - min(gaps) <= 0.012 * fr.H, (aspect, n, mode, gaps)                       # one spacing per arrangement, whatever the picture's shape


@pytest.mark.parametrize("aspect", ["9:16", "4:5", "1:1"])
@pytest.mark.parametrize("n", [1, 2, 3])
def test_the_guides_under_a_screen_take_the_height_that_is_left_up_to_the_rows_size_and_never_less_than_the_floor(aspect, n):
    ctx = _ctx(aspect)
    fr = ctx.frame
    spec = CH.LAYOUT[aspect]["wide"][3]
    for name, r in SHAPES.items():
        props = _props(aspect, r, n, "drawn")
        lay = pe.layout(props, ctx)
        if lay["media_mode"] != "below":
            continue
        fig = 300.0 * (lay.get("figures") or [lay])[0]["ppu"] / fr.H
        g0, g1 = _group(lay, aspect, props)
        assert CH.MIN_FIG - 1e-6 <= fig <= spec + 1e-6, (aspect, n, name, fig)
        assert fig >= spec - 1e-6 or (g1 - g0) >= (sz.caption_top(fr) * fr.H - fr.margin_top) - 0.07 * fr.H, (aspect, n, name)   # smaller than the row's size only when the screen needs the room


def test_the_square_row_in_a_vertical_frame_is_larger_and_balanced_and_the_numbers():
    """9:16 and 4:5: a square picture used to sit low beside the guides (9:16: y 708 to 1371, the top 40 % empty, 21.2 % of the frame; 3 guides 8.9 %)."""
    old = {("9:16", 1): 0.212, ("9:16", 2): 0.166, ("9:16", 3): 0.089}
    for aspect in ("9:16", "4:5"):
        ctx = _ctx(aspect)
        fr = ctx.frame
        for n in (1, 2, 3):
            props = _props(aspect, 1.0, n, "plan")
            lay = pe.layout(props, ctx)
            g0, g1 = _group(lay, aspect, props)
            area = _frac(lay, fr)
            if aspect == "9:16":
                assert area >= old[(aspect, n)] * 1.05 and area >= 0.22, (aspect, n, round(area, 3))       # 9:16: 0.228 (one guide: +7 %), 0.228 (two: +37 %), 0.228 (three: 2.6 x)
                assert lay["media_mode"] == "below" and lay["screen"][1] <= fr.margin_top + 30          # the width taken, the guides under it, the top of the band used
                assert (g0 - fr.margin_top) <= 0.03 * fr.H                                              # no longer 40 % of the frame empty at the top
            else:
                assert area >= 0.31, (aspect, n, round(area, 3))                                         # 4:5 stays beside (the picture is as large there as under): 0.318, centred


def test_a_scene_with_several_photos_sizes_the_screen_to_each_picture_and_the_guides_never_move():
    ratios = [1.7778, 0.75, 1.3333]
    for aspect in ("9:16", "4:5"):
        ctx = _ctx(aspect)
        for n in (1, 2):
            props = {"character": CAST[0], "photos": ["P1", "P2", "P3"], "assets": ["a", "b", "c"], "asset": "a", "ratios": ratios, "backdrop": sz.PROC_ID, **({"cast": CAST[:n]} if n > 1 else {})}
            lay = pe.layout(props, ctx)
            assert len(lay["screens"]) == 3 and lay["media_layout"] == "hero"
            for scr, r in zip(lay["screens"], ratios):
                assert abs((scr[2] - scr[0]) / (scr[3] - scr[1]) - r) / r < 0.01, (aspect, n, r)             # each screen is its picture's own shape: no bars inside it
                assert lay["content"][0] - 1e-6 <= scr[0] and scr[2] <= lay["content"][2] + 1e-6 and lay["content"][1] - 1e-6 <= scr[1] and scr[3] <= lay["content"][3] + 1e-6
            bs = _boxes(lay, aspect, props)
            for scr in lay["screens"]:
                for b in bs:   # no screen touches a guide
                    fr = ctx.frame
                    assert b[2] * fr.W <= scr[0] + 1e-6 or b[0] * fr.W >= scr[2] - 1e-6 or b[3] * fr.H <= scr[1] + 1e-6 or b[1] * fr.H >= scr[3] - 1e-6
            assert pe.layout(props, ctx) == lay                                                              # one layout per scene: the guides stand still while the pictures change


def test_before_the_shapes_are_known_the_table_row_is_used_as_before():
    for aspect in ("9:16", "16:9", "4:5"):
        lay = pe.layout({"character": "ines", "photo": "P1", "backdrop": sz.PROC_ID}, _ctx(aspect))
        assert lay["media_layout"] == "hero" and lay["screen"] == tuple(lay["content"])

