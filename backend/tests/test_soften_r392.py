"""R392: "Soften skin" (Experimental, off by default): engine/soften.py (deterministic numpy, no model, no landmarks) and the typed request field `soften` (off | on), wired like `voice_polish`. Docs: docs/SOFTEN_R392.md.
Synthetic pictures only (a skin-coloured disc with a high-contrast eye and lip pattern); no real face is committed."""
import json

import pytest

from common import edit_fields, edit_intent, edit_memo, i18n, plans, pricing
import quote_api
from tests.test_hardening import launcher  # noqa: F401  (fixture)
from tests.test_media_videos import venv  # noqa: F401  (fixture)
from tests.test_media_videos_raw import world  # noqa: F401  (fixture)
from tests.test_plans import plans_on  # noqa: F401  (fixture)
from tests.test_prepare_after_create import wf  # noqa: F401  (fixture)
from tests.test_recording_create_r314 import KEEP, REC, WHOLE, create, facts, quote, rec, sent, video_row  # noqa: F401  (fixtures)
from tests.test_recording_create_r314 import PROMPT as WORDS   # noqa: E402
from tests.test_media_videos_raw import A   # noqa: E402

np = pytest.importorskip("numpy")
from engine import recording_render as rr, soften   # noqa: E402

PROMPT = {"prompt": "How do rainbows form in the sky?"}
SKIN = (205, 152, 128)


def face(noise=0.0, seed=1, size=(240, 240)):
    """A skin-coloured disc on a dark ground, with two dark eyes (white, iris, pupil) and a red mouth (all high contrast). -> (rgb uint8, dict of boolean masks)."""
    h, w = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.zeros((h, w, 3), np.float32) + 20.0
    disc = (xx - w / 2) ** 2 + (yy - h / 2) ** 2 < (0.46 * h) ** 2
    img[disc] = SKIN
    eyes = np.zeros((h, w), bool)
    for cx in (w * 0.36, w * 0.64):
        e = ((xx - cx) / 22.0) ** 2 + ((yy - h * 0.40) / 11.0) ** 2 < 1
        img[e] = (240, 240, 240)
        iris = (xx - cx) ** 2 + (yy - h * 0.40) ** 2 < 9 ** 2
        img[iris] = (50, 35, 25)
        eyes |= e
    mouth = ((xx - w / 2) / 30.0) ** 2 + ((yy - h * 0.68) / 9.0) ** 2 < 1
    img[mouth] = (190, 60, 80)
    if noise:
        img += np.random.default_rng(seed).normal(0, noise, img.shape).astype(np.float32)
    flat = (np.abs(xx - w / 2) < 16) & (np.abs(yy - h * 0.55) < 10)   # skin only, between nose and mouth
    cheek = (np.abs(xx - w * 0.30) < 14) & (np.abs(yy - h * 0.58) < 14)
    return np.clip(img + 0.5, 0, 255).astype(np.uint8), {"disc": disc, "eyes": eyes, "mouth": mouth, "flat": flat, "cheek": cheek}


def matte_of(disc):
    return (disc * 255).astype(np.uint8)


# ------------------------------------------------------------------------------------------ the engine
def test_off_is_identity():
    img, m = face(noise=3)
    assert soften.Softener(0.0)(img, matte_of(m["disc"]), 0) is img
    assert soften.Softener("off")(img, None, 0) is img


def test_strength_names_default_and_cap():
    assert soften.strength_of("soft") == 0.35 and soften.strength_of("natural") == 0.5 and soften.strength_of("off") == 0.0
    assert soften.strength_of(None) == 0.5 and soften.strength_of("weird") == 0.5 and soften.strength_of(0.9) == soften.MAX_STRENGTH == 0.6 and soften.strength_of(-1) == 0.0


def test_noise_is_reduced_on_skin_and_a_flat_region_is_unchanged():
    clean, m = face()
    noisy, _ = face(noise=4)
    out = soften.Softener(0.5)(noisy, matte_of(m["disc"]), 0).astype(np.float32)
    assert out[m["cheek"]].std(axis=0).mean() < 0.8 * noisy.astype(np.float32)[m["cheek"]].std(axis=0).mean()       # the noise falls
    assert abs(out[m["cheek"]].mean() - noisy.astype(np.float32)[m["cheek"]].mean()) < 3.0   # the tone stays
    out_clean = soften.Softener(0.5)(clean, matte_of(m["disc"]), 0)
    assert np.abs(out_clean.astype(int) - clean.astype(int))[m["flat"]].max() <= 1         # a flat skin region is left as it is


def test_eyes_and_lips_keep_their_detail_and_the_ground_is_untouched():
    noisy, m = face(noise=4)
    out = soften.Softener(0.6)(noisy, matte_of(m["disc"]), 0)
    d = np.abs(out.astype(int) - noisy.astype(int)).max(axis=2)
    inner_eyes = m["eyes"] & ~(soften._box(m["eyes"].astype(np.float32), 3) < 0.99)        # the eye region away from its border
    assert d[inner_eyes].max() <= 2 and d[m["mouth"] & (soften._box(m["mouth"].astype(np.float32), 3) > 0.99)].max() <= 2
    assert d[~m["disc"]].max() == 0                                                         # outside the matte: bit-identical
    # an edge (eye white to skin) is as sharp as before: the step across the eye border keeps its height
    row = 96
    a, b = noisy[row, :, 1].astype(float), out[row, :, 1].astype(float)
    ea = np.abs(np.diff(a)).max()
    assert np.abs(np.diff(b)).max() >= 0.8 * ea


def test_without_a_matte_only_the_largest_skin_blob_is_softened():
    img, m = face(noise=4, size=(240, 240))
    wall = np.zeros_like(img)
    wall[...] = SKIN
    wall = np.clip(wall.astype(np.float32) + np.random.default_rng(5).normal(0, 4, wall.shape), 0, 255).astype(np.uint8)
    canvas = np.zeros((240, 400, 3), np.uint8) + 20
    canvas[:, :240] = img
    canvas[200:236, 340:396] = wall[:36, :56]                       # a small skin-coloured patch far from the face: not the largest blob
    out = soften.Softener(0.5)(canvas, None, 0)
    d = np.abs(out.astype(int) - canvas.astype(int)).max(axis=2)
    assert d[:, :240][m["cheek"]].mean() > 0.5 and d[205:232, 345:392].max() == 0


def test_deterministic_and_chunk_join_is_stable():
    imgs = [face(noise=4, seed=i)[0] for i in range(24)]
    disc = matte_of(face()[1]["disc"])

    def run(lo, hi, warm):
        sf, out = soften.Softener(0.5), {}
        for i in range(max(0, lo - warm), hi):
            o = sf(imgs[i], disc, i)
            if i >= lo:
                out[i] = o
        return out

    whole, again = run(0, 24, 0), run(0, 24, 0)
    assert all((whole[i] == again[i]).all() for i in range(24))                                # identical input, identical output
    joined = run(12, 24, soften.WARMUP)
    assert max(int(np.abs(whole[i].astype(int) - joined[i].astype(int)).max()) for i in range(12, 24)) <= 2   # two chunks agree at their join (warm-up frames)


def test_the_weights_do_not_flicker_over_time():
    imgs = [face(noise=4, seed=i)[0] for i in range(16)]
    disc = matte_of(face()[1]["disc"])
    sf, prev, ds = soften.Softener(0.5), None, []
    for i, im in enumerate(imgs):
        sf(im, disc, i)
        if prev is not None:
            ds.append(float(np.abs(sf.prev_w - prev).mean()))
        prev = sf.prev_w.copy()
    assert max(ds) < 0.02


def test_skin_score_is_conservative():
    px = lambda r, g, b: soften.skin_score(np.array([[[r, g, b]]], np.float32))[0, 0]   # noqa: E731
    assert px(*SKIN) > 0.9 and px(150, 100, 80) > 0.5
    assert px(190, 60, 80) < 0.1 and px(240, 240, 240) < 0.1 and px(30, 20, 15) < 0.1 and px(40, 90, 200) < 0.1 and px(120, 140, 90) < 0.1   # lips, teeth, dark, blue clothes, green


def test_prepare_is_fail_soft_and_needs_the_flag(tmp_path):
    ct = {"recording": {"soften": {"on": True, "strength": "natural"}}}
    props = {"src_start": 1.0, "frames": 30}
    assert soften.prepare({"recording": {}}, props, "x.mp4", 30, 30, str(tmp_path)) is None
    assert soften.prepare(ct, props, "x.mp4", 30, 30, str(tmp_path), draft=True) is None        # a preview is not softened
    r = soften.prepare(ct, props, str(tmp_path / "missing.mp4"), 30, 30, str(tmp_path))
    assert r["source"] is None and r["info"]["soften"] == "unavailable" and r["info"]["soften_reason"]
    hdr = soften.prepare(ct, {**props, "hdr": "pq"}, str(tmp_path / "missing.mp4"), 30, 30, str(tmp_path))   # R400: HDR is no longer skipped (it is tone-mapped first); a missing file still fails soft
    assert hdr["source"] is None and hdr["info"]["soften"] == "unavailable"


def test_a_plan_with_the_layer_changes_the_chunk_hash_only_when_on():
    from tests.test_recording_render_r314 import _plan, _tl as build
    plain = build(_plan())
    plan = _plan()
    plan["layers"]["soften"] = {"on": True, "strength": "natural"}
    tl = build(plan)
    assert [s["props"] for s in tl["scenes"]] == [s["props"] for s in plain["scenes"]]
    tl["recording"]["soften"] = {"on": True, "strength": "natural"}
    assert [c["hash"] for c in rr.chunk_plan(tl)] != [c["hash"] for c in rr.chunk_plan(plain)]
    assert [c["hash"] for c in rr.chunk_plan(tl, draft=True)] == [c["hash"] for c in rr.chunk_plan(plain, draft=True)]
    assert rr.chunk_timeline(tl, 0, 1)["recording"]["soften"] == {"on": True, "strength": "natural"} and "soften" not in rr.chunk_timeline(plain, 0, 1)["recording"]


def test_a_real_clip_is_softened_and_keeps_its_frame_count(tmp_path):
    import shutil
    import subprocess
    ff = shutil.which("ffmpeg")
    if not ff:
        pytest.skip("no ffmpeg")
    imgs = [face(noise=4, seed=i)[0] for i in range(12)]
    src = str(tmp_path / "src.mp4")
    p = subprocess.Popen([ff, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "240x240", "-r", "30", "-i", "-", "-c:v", "libx264", "-crf", "14", "-pix_fmt", "yuv420p", src], stdin=subprocess.PIPE)
    for im in imgs:
        p.stdin.write(im.tobytes())
    p.stdin.close()
    p.wait()
    out = str(tmp_path / "out.mp4")
    st = soften.soften_video(src, out, strength="natural")
    assert st["frames"] == 12 and st["region"] == "blob" and st["size"] == [240, 240]
    st2 = soften.soften_video(src, str(tmp_path / "out2.mp4"), strength="natural")
    raw = lambda f: subprocess.run([ff, "-v", "error", "-i", f, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout   # noqa: E731
    assert raw(out) == raw(str(tmp_path / "out2.mp4")) and st2["frames"] == 12


# ------------------------------------------------------------------------------------------ the typed field
def test_parse_off_and_absent_are_no_choice_and_on_is_kept():
    assert edit_fields.parse({"soften": "off"}) == {} and edit_fields.parse({"soften": None}) == {} and edit_fields.parse({}) == {}
    assert edit_fields.parse({"soften": "on"}) == {"soften": "on"}
    assert "soften" in edit_fields.KEYS


@pytest.mark.parametrize("bad", ["ON", "yes", "", True, False, 1, ["on"], {"on": 1}, "natural"])
def test_parse_rejects_anything_else_with_the_allowed_values(bad):
    with pytest.raises(edit_fields.Invalid, match="'soften' must be one of: off, on"):
        edit_fields.parse({"soften": bad})


def test_the_launcher_validates_it_and_off_changes_nothing():
    import sf_launcher
    base = sf_launcher.validate_options(dict(PROMPT))
    assert sf_launcher.validate_options({**PROMPT, "soften": "off"}) == base
    assert sf_launcher.validate_options({**PROMPT, "soften": "on"})["soften"] == "on"
    with pytest.raises(sf_launcher.BadRequest, match="'soften' must be one of: off, on"):
        sf_launcher.validate_options({**PROMPT, "soften": "heavy"})


def test_the_brief_validates_it_in_options_and_in_credits_for():
    import video_brief
    from tests.test_quote_api import qev
    for where in ("options", "credits_for"):
        r = video_brief.handler(qev(A, {"prompt": "A calm video about my morning by the sea", where: {"soften": "maybe"}}), None)
        assert r["statusCode"] == 400 and "'soften' must be one of: off, on" in json.loads(r["body"])["message"]


def test_soften_needs_a_video_and_a_route_that_keeps_the_recording():
    e, note = edit_fields.overlay({"spine": "recording"}, {"soften": "on"}, True)
    assert e["soften"] is True and note is None
    assert edit_fields.overlay({"spine": "recording"}, {"soften": "on"}, False) == ({"spine": "recording"}, edit_intent.NOTE_FIELDS_NO_RECORDING)
    e, note = edit_fields.overlay({"spine": "story"}, {"soften": "on"}, True)
    assert e["spine"] == "story" and "soften" not in e
    assert edit_fields.overlay(None, {"soften": "on"}, True) == (None, None)


def test_the_route_carries_soften_only_when_the_stage_knob_is_on_and_it_is_free():
    cfg = plans.clean_config({})
    e = {"spine": "recording", "soften": True}
    r = quote_api.edit_route(e, facts(WHOLE), {}, cfg, fixed_s=None, understands=True)
    assert r["route"] == "recording" and r["soften"] is True and edit_intent.state_of(r)["soften"] is True
    assert edit_intent.route_of({"edit_route": edit_intent.state_of(r)})["soften"] is True
    assert "soften" not in edit_intent.state_of(quote_api.edit_route({"spine": "recording"}, facts(WHOLE), {}, cfg, fixed_s=None, understands=True))
    assert "soften" not in quote_api.edit_route(e, facts(WHOLE), {}, plans.clean_config({"soften_enabled": False}), fixed_s=None, understands=True)
    assert plans.KNOBS["soften_enabled"][0] is True
    assert quote_api.route_supplement(r) == 0 and quote_api.route_cutout(r) == 0 and quote_api.route_dub(r) == 0


def test_the_price_token_binds_to_the_choice_and_no_choice_keeps_todays_fingerprint():
    cfg = plans.clean_config({"pricing_model": "v2", "credit_scale": 10})
    route = {"route": "recording", "soften": True}
    assert edit_fields.price_key({"soften": "on"}, route) == "soften=on" and edit_fields.price_key({"soften": "on"}, {"route": "recording"}) == ""
    plain = quote_api.price_of(2, None, None, cfg)
    on = quote_api.price_of(2, None, None, cfg, fields="soften=on")
    assert on["credits"] == plain["credits"] and pricing.fingerprint(on) != pricing.fingerprint(plain)


def test_the_quote_and_create_make_it_free_and_never_send_the_field_to_the_engine(rec):
    rec.read(KEEP)
    edit_memo.put(A, WORDS, KEEP)
    code, plain = quote(rec)
    code, on = quote(rec, soften="on")
    assert code == 200 and on["credits"] == plain["credits"] and on["soften"] == {"requested": True, "applied": True, "credits": 0, "experimental": True}
    assert on["price_token"] != plain["price_token"] and "edit_cutout" not in on
    code, off = quote(rec, soften="off")
    assert off["credits"] == plain["credits"] and "soften" not in off
    code, bad = quote(rec, soften="maybe")
    assert code == 400 and "'soften' must be one of: off, on" in bad["message"]
    code, made = create(rec, soften="on")
    assert code == 202, made
    st = sent(rec)
    assert "soften" not in st and st["edit_route"]["soften"] is True and st["edit_route"]["route"] == "recording"
    assert int(video_row(rec, st["video_id"])["credits_charged"]) == 2


def test_the_knob_off_accepts_the_field_and_ignores_it(rec):
    plans.set_config({"soften_enabled": False})
    rec.read(KEEP)
    edit_memo.put(A, WORDS, KEEP)
    code, on = quote(rec, soften="on")
    assert code == 200 and on["soften"]["applied"] is False
    code, made = create(rec, soften="on")
    assert code == 202 and "soften" not in sent(rec)["edit_route"]


def test_capabilities_in_english_and_spanish_and_the_endpoint():
    en, es = edit_fields.capabilities("en")["soften"], edit_fields.capabilities("es")["soften"]
    for c in (en, es):
        assert c["param"] == "soften" and c["default"] == "off" and c["needs_recording"] is True and c["free"] is True and c["experimental"] is True and c["available"] is True and c["options"] == ["off", "on"]
    assert (en["title"], en["note"]) == ("Soften skin", "Gentle skin smoothing, natural look")
    assert (es["title"], es["note"]) == ("Suavizar piel", "Suavizado discreto, aspecto natural")
    import capabilities_api
    from tests.test_create_options import cap_event
    assert json.loads(capabilities_api.handler(cap_event(), None)["body"])["soften"]["available"] is True
    plans.set_config({"soften_enabled": False})
    try:
        assert json.loads(capabilities_api.handler(cap_event(), None)["body"])["soften"]["available"] is False
    finally:
        plans.set_config(None)


# ------------------------------------------------------------------------------------------ R400: 4K sources, HDR sources, stubble
def _clip(tmp_path, name, w, h, n=8, extra=(), pix="yuv420p", noise=3):
    import shutil
    import subprocess
    ff = shutil.which("ffmpeg")
    if not ff:
        pytest.skip("no ffmpeg")
    base = face(noise=noise, size=(240, 240))[0]
    big = np.asarray(__import__("PIL.Image", fromlist=["Image"]).fromarray(base).resize((h, h)))
    frame = np.zeros((h, w, 3), np.uint8) + 20
    x0 = (w - h) // 2
    frame[:, x0:x0 + h] = big
    out = str(tmp_path / name)
    p = subprocess.Popen([ff, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", "30", "-i", "-", *extra, "-c:v", "libx264", "-crf", "16", "-pix_fmt", pix, out], stdin=subprocess.PIPE)
    for _ in range(n):
        p.stdin.write(frame.tobytes())
    p.stdin.close()
    p.wait()
    return out


def test_remap_crop_scales_the_box_in_source_pixels_and_keeps_the_fractions():
    crop = {"mode": "fill", "x": 0.1, "y": 0.0, "w": 0.8, "h": 1.0, "box": [384, 0, 3072, 2160]}
    r = soften.remap_crop(crop, (3840, 2160), (1920, 1080))
    assert r["box"] == [192, 0, 1536, 1080] and (r["x"], r["y"], r["w"], r["h"]) == (0.1, 0.0, 0.8, 1.0) and crop["box"] == [384, 0, 3072, 2160]   # the input is not changed
    assert soften.remap_crop(crop, (1920, 1080), (1920, 1080)) is crop and soften.remap_crop({"mode": "fit"}, (3840, 2160), (1920, 1080)) == {"mode": "fit"} and soften.remap_crop(None, (2, 2), (1, 1)) is None
    odd = soften.remap_crop({"mode": "fill", "box": [101, 33, 1000, 777]}, (2000, 1500), (1000, 750))["box"]
    assert all(v % 2 == 0 for v in odd) and odd[0] + odd[2] <= 1000 and odd[1] + odd[3] <= 750   # even numbers, inside the copy


def test_a_4k_source_is_scaled_down_for_the_copy_and_the_crop_follows(tmp_path):
    src = _clip(tmp_path, "uhd.mp4", 3840, 2160, n=4)
    ct = {"recording": {"soften": {"on": True, "strength": "natural"}}}
    crop = {"mode": "fill", "x": 0.0, "y": 0.0, "w": 0.5, "h": 1.0, "box": [0, 0, 1920, 2160]}
    r = soften.prepare(ct, {"src_start": 0.0, "frames": 3}, src, 3, 30, str(tmp_path), None, False, crop)
    assert r["info"]["soften"] == "applied" and r["crop"]["box"] == [0, 0, 960, 1080] and r["crop"]["w"] == 0.5
    import subprocess
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", r["source"]], capture_output=True, text=True).stderr
    assert "1920x1080" in err


def test_an_hdr_source_is_tone_mapped_first_and_the_copy_is_plain_sdr(tmp_path):
    import shutil
    import subprocess
    if not shutil.which("ffmpeg") or "zscale" not in subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout:
        pytest.skip("this ffmpeg has no zscale (libzimg): the HDR chain cannot run here")
    src = _clip(tmp_path, "hdr.mp4", 480, 270, n=6, pix="yuv420p10le", extra=("-vf", "scale=out_range=tv,setparams=color_primaries=bt2020:color_trc=smpte2084:colorspace=bt2020nc:range=tv"))
    ct = {"recording": {"soften": {"on": True, "strength": "natural"}}}
    r = soften.prepare(ct, {"src_start": 0.0, "frames": 4, "hdr": "pq"}, src, 4, 30, str(tmp_path))
    assert r["info"]["soften"] == "applied" and r["info"]["soften_hdr"] == "tonemapped" and "hdr" not in r["props"]
    # the copy is what the render graph's own tone-map makes of the source, within a few levels (soften only touches skin)
    rr_graph = lambda f, props: subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-filter_complex", rr.picture_graph(props, 480, 270, 30), "-map", "[pic]", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout   # noqa: E731
    a = np.frombuffer(rr_graph(src, {"hdr": "pq", "fit": "fill"}), np.uint8).astype(int)
    b = np.frombuffer(rr_graph(r["source"], {"fit": "fill"}), np.uint8).astype(int)
    assert a.size == b.size and np.abs(a - b).mean() < 6.0


def _stubble(noise=0.0, seed=3):
    """A skin patch with dense small dark specks (stubble) beside a clean noisy skin patch."""
    h, w = 120, 240
    img = np.zeros((h, w, 3), np.float32) + np.array(SKIN, np.float32)
    rng = np.random.default_rng(seed)
    specks = (rng.random((h, w // 2)) < 0.09).astype(np.float32)
    specks = soften._box(specks, 1) * 9.0                      # ~3 px specks
    img[:, : w // 2] -= np.clip(specks, 0, 1)[..., None] * 70.0
    if noise:
        img[:, w // 2:] += rng.normal(0, noise, (h, w // 2, 3))
    return np.clip(img + 0.5, 0, 255).astype(np.uint8)


def test_stubble_keeps_its_texture_while_noisy_skin_next_to_it_is_smoothed():
    img = _stubble(noise=4)
    hp = lambda a, sl: float((a.astype(np.float32).mean(2) - soften._box(a.astype(np.float32).mean(2), 2))[sl].std())   # noqa: E731
    out = soften.Softener(0.5)(img, None, 0)
    left, right = (slice(20, 100), slice(15, 105)), (slice(20, 100), slice(135, 225))
    assert hp(out, left) > 0.88 * hp(img, left)       # stubble: at most about 12 percent of its high-frequency energy goes (8 percent on the owner's frame)
    assert hp(out, right) < 0.85 * hp(img, right)     # the noisy skin beside it is smoothed
