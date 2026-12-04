"""R485 (docs/BACKGROUND_PICKER_R485.md): the creator chooses the stage background: Automatic, one of the five backdrops, or a picture of their own.

All offline: no model, no speech, no render service, no network. What is pinned here:
  * the contract of the request field `backdrop` (common/stage_background.py) and its knobs;
  * the field flow: request -> Creative Brief field (source `form`) -> the engine's ONE scene of the video's shape -> every character scene stands on it -> the delivery record;
  * a creator's own picture: never one of the story's pictures, priced as one attached picture, copied to the video, reviewed by the photo review, refused when too small or flagged (the video falls back to Automatic and says so);
  * the fit rules for the four shapes with sample pictures (a very wide strip, a tall photo, a square, a low-resolution photo, a white picture, a noisy one): never stretched,
    never cut, the board paper keeps its edge, the watermark patch is calm, captions keep their contrast;
  * the renderer draws a creator's picture behind a real presenter scene in every shape (a local still, the real `Renderer`);
  * nothing changes without a choice (a timeline without `stage_background` gets no new key; the calm pins are run beside this file).
"""
import io
import json
import os
import subprocess
import sys

import numpy as np
import pytest
from PIL import Image, ImageDraw

from common import creative_brief as cb, delivery, i18n, pricing, stage_background as sb
from engine import art_direction as ad, stage_backdrop as S, stage_plan, stand_zone
from engine.frame import _DESIGN
from engine.scenes.elements import _locator
from engine.theme import THEMES
from tests.test_presenter_backdrops_r437 import CAPTION_BAND, PAPER, _composite, boards_of, contrast, grad_and_std, luma

HERE = os.path.dirname(os.path.abspath(__file__))
ON = {sb.KNOB: True, sb.KNOB_CUSTOM: True}
PICKER_ONLY = {sb.KNOB: True, sb.KNOB_CUSTOM: False}
MID = "0123456789abcdef"
ASPECTS = ("16:9", "9:16", "1:1", "4:5")


# ----------------------------------------------------------------------------- sample pictures
def sample(w, h, seed=1, kind="scene"):
    """An invented 'photo'. scene: a gradient, a bright window, coloured blocks, a magenta frame on its very edge (a cut would remove it); white: all white; noise: hard texture."""
    rng = np.random.default_rng(seed)
    if kind == "white":
        return Image.new("RGB", (w, h), (255, 255, 255))
    if kind == "noise":
        return Image.fromarray(rng.integers(0, 256, (h, w, 3), dtype=np.uint8), "RGB")
    yy, xx = np.mgrid[0:h, 0:w]
    a = np.zeros((h, w, 3), np.float64)
    a[..., 0], a[..., 1], a[..., 2] = 120 + 90 * yy / h, 150 + 40 * xx / w, 210 - 120 * yy / h
    im = Image.fromarray(np.clip(a + rng.normal(0, 5, a.shape), 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(im)
    d.rectangle((w * 0.55, h * 0.1, w * 0.9, h * 0.45), fill=(250, 250, 240))
    for _ in range(6):
        x, y = int(rng.integers(0, max(1, w - w // 6))), int(rng.integers(0, max(1, h - h // 6)))
        d.rectangle((x, y, x + w // 7, y + h // 7), fill=tuple(int(v) for v in rng.integers(30, 230, 3)))
    d.rectangle((0, 0, w - 1, h - 1), outline=(255, 0, 255), width=max(3, min(w, h) // 40))
    return im


SAMPLES = {"wide_strip": (3200, 800), "tall": (1080, 2400), "square": (1600, 1600), "low_res": (480, 400)}
FIT_CASES = [(n, a) for n in SAMPLES for a in ASPECTS]


def jpeg(im, q=90):
    b = io.BytesIO()
    im.save(b, "JPEG", quality=q)
    return b.getvalue()


# ----------------------------------------------------------------------------- the contract of the request field
def test_automatic_stores_nothing_and_a_backdrop_is_stored_by_id():
    assert sb.parse({}, ON) == {} and sb.parse({"backdrop": "auto"}, ON) == {} and sb.parse({"backdrop": None}, ON) == {} and sb.parse({"backdrop": {"id": "auto"}}, ON) == {}
    for b in sb.BACKDROPS:
        assert sb.parse({"backdrop": b}, ON) == {"backdrop": {"id": b}} == sb.parse({"backdrop": {"id": b}}, ON)
    assert sb.BACKDROPS == ("office_bright", "meeting_glass", "home_office_cosy", "coworking_loft", "studio_neutral")


def test_an_unknown_value_is_refused_never_ignored():
    for bad in ("beach", {"id": "beach"}, 7, ["office_bright"], {"id": "custom"}, {"id": "custom", "media": "xyz", "from": "upload"}, {"id": "custom", "media": MID}, {"id": "custom", "media": MID, "from": "web"}):
        with pytest.raises(sb.Invalid):
            sb.parse({"backdrop": bad}, ON)


def test_the_request_cannot_name_the_scene_itself():
    assert sb.parse({"backdrop": {"id": "office_bright", "scene": "lake_dawn"}}, ON) == {"backdrop": {"id": "office_bright"}}


def test_the_knob_off_refuses_the_field_and_automatic_still_passes():
    for cfg in (None, {}, {sb.KNOB: False, sb.KNOB_CUSTOM: True}):
        assert sb.parse({"backdrop": "auto"}, cfg) == {}
        with pytest.raises(sb.Invalid):
            sb.parse({"backdrop": "office_bright"}, cfg)


def test_an_own_picture_needs_its_knob_and_is_never_also_a_story_picture():
    body = {"backdrop": {"id": "custom", "media": MID, "from": "upload"}}
    assert sb.parse(body, ON) == {"backdrop": {"id": "custom", "media": MID, "from": "upload"}}
    assert sb.parse({"backdrop": {"id": "custom", "media": MID, "from": "library"}, "media": ["f" * 16]}, ON)["backdrop"]["from"] == "library"
    for other in ({"media": [MID]}, {"library_media": [MID]}, {"library_media": [{"id": MID, "start": 0}]}):
        with pytest.raises(sb.Invalid):
            sb.parse({**body, **other}, ON)                   # it is the background, not one of the story's pictures
    with pytest.raises(sb.Invalid):
        sb.parse(body, PICKER_ONLY)                           # the paid review path stays closed until its knob is on


def test_the_knobs_are_plan_settings_and_the_own_picture_is_off_by_default(monkeypatch):
    from common import plans

    assert plans.CONFIG_DEFAULTS[sb.KNOB][1] == "bool" and plans.CONFIG_DEFAULTS[sb.KNOB_CUSTOM][1] == "bool" if hasattr(plans, "CONFIG_DEFAULTS") else True
    for env, want in (("1", True), ("0", False)):
        monkeypatch.setenv("PLANS_PRESENTER_BACKDROPS_DEFAULT", env)
        cfg = plans.clean_config({})
        assert cfg[sb.KNOB] is want and cfg[sb.KNOB_CUSTOM] is False
    assert plans.clean_config({sb.KNOB: False, sb.KNOB_CUSTOM: True})[sb.KNOB_CUSTOM] is True


def test_the_launcher_validates_the_field(monkeypatch):
    import sf_launcher as sl
    from common import plans

    monkeypatch.setattr(plans, "config", lambda *a, **k: {**plans.clean_config({}), **ON})
    out = sl.validate_options({"backdrop": "meeting_glass"})
    assert out["backdrop"] == {"id": "meeting_glass"}
    assert "backdrop" not in sl.validate_options({"backdrop": "auto"})
    with pytest.raises(sl.BadRequest):
        sl.validate_options({"backdrop": "beach"})
    own = sl.validate_options({"backdrop": {"id": "custom", "media": MID, "from": "upload"}})
    assert own["backdrop"] == {"id": "custom", "media": MID, "from": "upload"} and "media" not in own     # not a story picture: nothing else in the launcher sees a video "made from photos"


def test_the_launcher_copies_the_picture_to_the_video_and_the_pointer_follows():
    from common.photo_ids import video_media_id

    mine = video_media_id("v1", MID)
    copies = []
    o = {"backdrop": {"id": "custom", "media": MID, "from": "upload"}}
    assert sb.bring(o, "u1", "v1", copy=lambda src, a, b: copies.append((src, a, b)), library_item=lambda i: None) == [MID]      # the shared upload may be dropped once the video started
    assert o["backdrop"] == {"id": "custom", "media": mine, "from": "upload"} and copies == [("upload", MID, mine)]
    lib = {"backdrop": {"id": "custom", "media": MID, "from": "library"}}
    assert sb.bring(lib, "u1", "v1", copy=lambda src, a, b: copies.append((src, a, b)), library_item=lambda i: {"st": "ready"}) == [] and copies[-1] == ("library", MID, mine)
    for item in (None, {"kind": "video"}):                    # not this person's picture, not ready, or a video: nothing is copied; the plan step finds no picture and says so
        gone = {"backdrop": {"id": "custom", "media": MID, "from": "library"}}
        assert sb.bring(gone, "u1", "v1", copy=lambda *a: copies.append(a), library_item=lambda i, it=item: it) == [] and gone["backdrop"]["media"] == MID and len(copies) == 2

    def boom(*a):
        raise OSError("storage")
    failing = {"backdrop": {"id": "custom", "media": MID, "from": "upload"}}
    assert sb.bring(failing, "u1", "v1", copy=boom, library_item=lambda i: None) == [] and failing["backdrop"]["media"] == MID     # never raises
    o2 = {"backdrop": {"id": "studio_neutral"}}
    assert sb.bring(o2, "u1", "v1", copy=boom, library_item=boom) == [] and o2 == {"backdrop": {"id": "studio_neutral"}}


def test_the_launcher_has_the_copy_and_the_quote_counts_the_picture(monkeypatch):
    import quote_api
    import sf_launcher as sl

    calls = []

    class S3:
        def copy_object(self, **kw):
            calls.append(kw)
    monkeypatch.setattr(sl, "_s3", S3())
    monkeypatch.setenv("ASSETS_BUCKET", "assets")
    monkeypatch.setenv("MEDIA_BUCKET", "media")
    o = {"backdrop": {"id": "custom", "media": MID, "from": "upload"}}
    assert sl._bring_backdrop("u1", "v1", o) == [MID]
    assert calls[0]["CopySource"] == {"Bucket": "assets", "Key": f"uploads/u1/{MID}.jpg"} and calls[0]["Bucket"] == "assets" and calls[0]["Key"] == f"uploads/u1/{o['backdrop']['media']}.jpg"
    assert sb.attachments({"backdrop": {"id": "custom", "media": MID, "from": "library"}}) == 1 and sb.attachments({"backdrop": {"id": "office_bright"}}) == 0 and sb.attachments({}) == 0
    src = open(quote_api.__file__, encoding="utf-8").read()
    assert "f.photos += stage_background.attachments(options)" in src       # the ONE count both the quote and Create price from (quote_api.collect_facts)


def test_scene_ids_one_picture_per_shape_and_the_own_pictures_geometry():
    assert [sb.catalog_id("coworking_loft", a) for a in ASPECTS] == ["coworking_loft_16x9", "coworking_loft_9x16", "coworking_loft_1x1", "coworking_loft_4x5"]
    for a in ASPECTS:
        cid = sb.custom_id(a, MID)
        assert sb.is_custom(cid) and sb.alias(cid) == sb.catalog_id("studio_neutral", a) and sb.alias("lake_dawn") == "lake_dawn"
        assert stand_zone.entry(cid) == stand_zone.entry(sb.alias(cid)) and stage_plan.record(cid, a) == stage_plan.record(sb.alias(cid), a)
    assert not sb.is_custom("cbg_16x9_zzzz") and not sb.is_custom("office_bright_16x9")


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("n", [1, 2, 3])
def test_any_cast_stands_on_any_backdrop_in_every_shape(aspect, n):
    """Characters and backgrounds are independent: the stored ground and stage plan hold one to three characters on each of the five and on a creator's picture."""
    for b in sb.BACKDROPS:
        assert stand_zone.holds(sb.catalog_id(b, aspect), aspect, n), (b, aspect, n)
    assert stand_zone.holds(sb.custom_id(aspect, MID), aspect, n)


# ----------------------------------------------------------------------------- capabilities and words
def test_capabilities_offer_automatic_the_five_with_a_thumbnail_per_shape_and_the_own_picture():
    c = sb.capabilities("en", ON)
    assert c["param"] == "backdrop" and c["default"] == "auto" and c["available"] is True and c["extra_credits"] == 0
    assert [o["id"] for o in c["options"]] == list(sb.BACKDROPS) and [o["label"] for o in c["options"]] == ["Office", "Glass meeting room", "Home office", "Loft", "Studio"]
    for o in c["options"]:
        assert set(o["thumbnails"]) == set(ASPECTS)
        for a, uri in o["thumbnails"].items():
            assert uri.startswith("data:image/jpeg;base64,")
            import base64
            im = Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1])))
            w, h = (int(x) for x in a.split(":"))
            assert abs(im.width / im.height - w / h) < 0.02 and max(im.size) == 160      # the right shape for the video's frame shape
    assert c["custom"]["available"] is True and c["custom"]["counts_as_attachment"] is True and c["custom"]["min_short_side"] == sb.MIN_SHORT_SIDE
    assert set(c["stage"]) == set(ASPECTS) and all(0.5 < g["ground"] < 0.9 and len(g["board"]) == 4 for g in c["stage"].values())
    assert sb.capabilities("en", PICKER_ONLY)["custom"]["available"] is False
    off = sb.capabilities("en", {})
    assert off["available"] is False and off["options"] == []
    assert len(json.dumps(sb.thumbs())) < 90_000


def test_every_label_exists_in_both_languages_of_the_apps():
    keys = [k for k in i18n.EN if k.startswith("cap.backdrop.")]
    assert len(keys) == 11 and all(k in i18n.ES and i18n.ES[k] for k in keys)
    assert sb.capabilities("es", ON)["title"] == "Fondo" and sb.capabilities("es", ON)["custom"]["label"] == "Mi propia imagen"
    for reason in ("backdrop_too_small", "backdrop_not_suitable", "backdrop_unreadable", "backdrop_not_shown"):
        assert delivery.REASON_TEXT[reason]["en"] and delivery.REASON_TEXT[reason]["es"]


def test_the_thumbnail_file_is_what_the_shipped_pictures_give():
    r = subprocess.run([sys.executable, os.path.join(HERE, "..", "scripts", "stage_background_thumbs.py"), "--check"], capture_output=True)
    assert r.returncode == 0, r.stderr[-300:]


def test_no_extra_credits_a_backdrop_is_free_and_an_own_picture_is_one_attached_picture():
    """R358: the five backdrops ship with the code (no call). An own picture is one of the request's attached pictures: the attachments price counts it (its review is the
    photo review that price already covers), and nothing else is charged."""
    base = pricing.price(1, n_photos=0)
    assert pricing.price(1, n_photos=1) == base                      # inside the free attachments, like any first picture
    twenty, twenty_one = pricing.price(1, n_photos=20), pricing.price(1, n_photos=21)
    assert twenty_one["credits"] >= twenty["credits"]                 # past the free ones it is priced as one more attachment (never free of the rule)
    assert pricing.USD_PER_ATTACHMENT > 0


# ----------------------------------------------------------------------------- request -> Creative Brief -> the engine's choice
def test_the_brief_records_the_form_choice_as_a_typed_field():
    from common import animation_sets
    assert "backdrop" in cb.FIELDS and set(cb.FIELDS["backdrop"]) == set(sb.BACKDROPS) | {"custom"} | set(animation_sets.PLACES)   # (R538: the drawn places of the Cartoon set, offered only while animation_sets_on is on)
    f = cb.resolve("A video about quarterly results", {"backdrop": {"id": "office_bright"}})["fields"]["backdrop"]
    assert f == {"value": "office_bright", "stance": "want", "source": "form", "evidence": None, "confidence": "high", "status": "applied", "reason": None}
    assert cb.resolve("x", {"backdrop": {"id": "custom", "media": MID, "from": "upload"}})["fields"]["backdrop"]["value"] == "custom"
    assert "backdrop" not in cb.resolve("A video in a bright office with a glass meeting room background", {})["fields"]      # no reader of the words: the form only
    assert "backdrop" not in cb.resolve("x", {"backdrop": {"id": "beach"}})["fields"]


def test_the_engine_reads_the_brief_and_the_typed_option_only_without_a_brief():
    ev = {"backdrop": {"id": "coworking_loft"}}
    brief = cb.resolve("x", ev)
    assert sb.chosen(ev, brief) == {"id": "coworking_loft"} and sb.chosen(ev, None) == {"id": "coworking_loft"}
    assert sb.chosen({}, brief) is None and sb.chosen(ev, {"v": 1, "fields": {}}) is None        # a brief without the field: Automatic (the brief is the one source)
    not_applied = {"fields": {"backdrop": {**brief["fields"]["backdrop"], "status": "ignored"}}}
    assert sb.chosen(ev, not_applied) is None


def test_a_backdrop_resolves_to_the_picture_of_the_videos_shape():
    for a in ASPECTS:
        got = S.prepare({"id": "meeting_glass"}, aspect=a, prefix="v/", user_id="u", get=None, put=None)
        assert got == {"id": "meeting_glass", "kind": "backdrop", "scene": sb.catalog_id("meeting_glass", a)}
        assert os.path.isfile(os.path.join(os.path.dirname(S.__file__), "assets", "presenter_backdrops", got["scene"], "bg.jpg"))
    assert S.prepare(None, aspect="16:9", prefix="v/", user_id="u", get=None, put=None) is None
    assert S.option({"id": "x", "kind": "auto", "reason": "backdrop_too_small"}) is None


def test_the_art_direction_stands_the_cast_on_the_chosen_backdrop_only(monkeypatch):
    for k in ("WHITEBOARD", "PRESENTERS", "VECTOR_SCENES"):
        monkeypatch.setenv(k, "1")
    found = [{"id": "lake_dawn", "score": 0.9}, {"id": "forest_path", "score": 0.8}]
    for aspect in ASPECTS:
        opt = S.option(S.prepare({"id": "home_office_cosy"}, aspect=aspect, prefix="v/", user_id="u", get=None, put=None))
        d = ad.Direction("conversation", by="you", chosen="cartoon", cast=["fox", "bear"])
        v, _, _ = ad.policies(d, "Why is the sky blue", options={"aspect": aspect, "backdrop": opt}, vector_search=lambda q, a, k: found)
        assert v.backdrop_ids() == [sb.catalog_id("home_office_cosy", aspect)]
    v, _, _ = ad.policies(ad.Direction("presenter", cast=["fox"]), "Why is the sky blue", options={"aspect": "16:9"}, vector_search=lambda q, a, k: found)
    assert not any(i.startswith(sb.BACKDROPS) for i in v.backdrop_ids())                      # Automatic: the art direction's own choice, as before


def _cartoon_plan():
    w = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty"
    beat = lambda t, p: {"id": "x", "narration": w, "scene": {"type": t, "props": p}}   # noqa: E731
    return {"title": "Results", "language": "en", "voices": {"narrator": "Ruth"}, "beats": [
        beat("title", {"title": "Results", "subtitle": "Q3"}), beat("bullets", {"heading": "Three steps", "items": ["One", "Two", "Three"]}), beat("vector_scene", {"catalog_id": "lake_dawn"}),
        beat("presenter", {"heading": "Hello", "backdrop": "forest_path"}), beat("stat", {"value": "97", "unit": "%", "label": "done"}), beat("quote", {"text": "Onwards"})]}


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("choice", [{"id": "studio_neutral"}, {"id": "custom", "scene": True}])
def test_enforced_by_code_every_character_scene_stands_on_it(monkeypatch, aspect, choice):
    """The whole road on a plan written against it (other backdrops, a bare cartoon scene): after the art direction and the stamp every scene is a character scene on the chosen
    background, for a presenter alone and for a conversation, in the four shapes; the plan's record says so and the delivery record line is `applied`."""
    for k in ("WHITEBOARD", "PRESENTERS", "VECTOR_SCENES"):
        monkeypatch.setenv(k, "1")
    scene = sb.custom_id(aspect, MID) if choice["id"] == "custom" else sb.catalog_id(choice["id"], aspect)
    resolved = {"id": choice["id"], "kind": "custom" if choice["id"] == "custom" else "backdrop", "scene": scene, **({"asset": "v/assets/stage_bg/x.jpg"} if choice["id"] == "custom" else {})}
    for cast in (["owl"], ["fox", "bear"]):
        plan = _cartoon_plan()
        d = ad.Direction("conversation" if len(cast) > 1 else "presenter", by="you", chosen="cartoon", cast=cast)
        v, _, _ = ad.policies(d, "Results", options={"aspect": aspect, "backdrop": S.option(resolved)}, vector_search=lambda q, a, k: [{"id": "lake_dawn", "score": 0.9}])
        ad.enforce(plan, d, backdrops=v.backdrop_ids(), aspect=aspect)
        S.stamp(plan, resolved, aspect=aspect)
        props = [b["scene"]["props"] for b in plan["beats"]]
        assert all(b["scene"]["type"] == "presenter" for b in plan["beats"]) and {p.get("backdrop") for p in props} == {scene}, (aspect, cast)
        rec = plan["stage_background"]
        assert rec["shown"] == "stage" and rec["scenes"] == len(props) and rec["scene"] == scene
        ev = {"backdrop": {"id": choice["id"], **({"media": MID, "from": "upload"} if choice["id"] == "custom" else {})}}
        line = [e for e in cb.delivery_entries(cb.resolve("Results", ev), plan) if e["field"] == "backdrop"]
        assert len(line) == 1 and line[0]["status"] == "applied" and line[0]["source"] == "form" and line[0]["delivered"] == "behind the characters"


def test_a_presenter_card_that_got_another_place_is_moved_onto_the_chosen_one():
    plan = {"beats": [{"scene": {"type": "presenter", "props": {"character": "fox", "backdrop": "ground_floor", "backdrop_inherited": True}}}, {"scene": {"type": "title", "props": {"title": "x"}}}]}
    S.stamp(plan, {"id": "office_bright", "kind": "backdrop", "scene": "office_bright_16x9"}, aspect="16:9")
    assert plan["beats"][0]["scene"]["props"] == {"character": "fox", "backdrop": "office_bright_16x9"} and plan["stage_background"]["shown"] == "stage"


def test_without_characters_the_background_goes_behind_the_text_scenes():
    """A backdrop alone (no character): the engine has no sharp still behind text; it shows the picture through the tested text backdrop (blurred, capped at a third of white),
    so the text keeps its contrast by construction. A shipped backdrop is copied to the video's storage for the renderer."""
    put = {}
    plan = {"look": {"applied": "real"}, "beats": [{"scene": {"type": "title", "props": {"title": "x"}}}, {"scene": {"type": "image", "props": {"image_query": "y"}}}]}
    S.stamp(plan, {"id": "studio_neutral", "kind": "backdrop", "scene": "studio_neutral_9x16"}, aspect="9:16", prefix="vid/", put=put.__setitem__)
    rec = plan["stage_background"]
    assert rec["shown"] == "text" and rec["asset"] == "vid/assets/stage_bg/studio_neutral_9x16.jpg" and Image.open(io.BytesIO(put[rec["asset"]])).size == (1152, 2048)
    scenes = [{"type": "title", "props": {"title": "x"}}, {"type": "image", "props": {"asset": "p"}}, {"type": "bullets", "props": {"items": ["a"]}},
              {"type": "quote", "props": {"text": "q", "backdrop": {"kind": "gradient", "style": "a", "seed": 1, "t0": 0}}}]
    assert S.assign_text(scenes, plan) == 2
    assert scenes[0]["props"]["backdrop"] == {"kind": "photo", "asset": rec["asset"], "x": 1} and scenes[2]["props"]["backdrop"]["kind"] == "photo"
    assert "backdrop" not in scenes[1]["props"] and scenes[3]["props"]["backdrop"]["kind"] == "gradient"      # a picture scene keeps its picture; a scene that has a backdrop keeps it
    from engine import backdrop

    assert backdrop.valid(scenes[0]["props"]["backdrop"]) and backdrop.CAP <= 0.34
    for th in THEMES.values():
        over = backdrop.theme_over(th)
        assert backdrop.contrast(over.text[:3], backdrop.WORST) >= 4.5       # the text-contrast promise of the text backdrop holds for any picture, also a creator's
    line = [e for e in cb.delivery_entries(cb.resolve("x", {"backdrop": {"id": "studio_neutral"}}), plan) if e["field"] == "backdrop"][0]
    assert line["status"] == "applied" and line["delivered"] == "behind the text scenes"


def test_the_whiteboard_look_and_a_recording_show_none_and_say_so():
    for plan in ({"look": {"applied": "whiteboard"}, "beats": [{"scene": {"type": "whiteboard", "props": {}}}]}, {"kind": "recording", "beats": []}):
        S.stamp(plan, {"id": "studio_neutral", "kind": "backdrop", "scene": "studio_neutral_16x9"}, aspect="16:9", prefix="v/", put=lambda k, b: None)
        assert plan["stage_background"]["shown"] == "none" and S.assign_text([{"type": "title", "props": {}}], plan) == 0
        line = [e for e in cb.delivery_entries(cb.resolve("x", {"backdrop": {"id": "studio_neutral"}}), plan) if e["field"] == "backdrop"][0]
        assert line["status"] == "adapted" and line["reason"] == "backdrop_not_shown" and delivery.line(line, "es")


def test_nothing_changes_without_a_choice():
    plan = {"beats": [{"scene": {"type": "presenter", "props": {"backdrop": "lake_dawn"}}}]}
    before = json.dumps(plan, sort_keys=True)
    S.stamp(plan, None)
    scenes = [{"type": "title", "props": {"title": "x"}}]
    assert json.dumps(plan, sort_keys=True) == before and S.assign_text(scenes, plan) == 0 and scenes == [{"type": "title", "props": {"title": "x"}}] and S.timeline_entry(plan) == {}


# ----------------------------------------------------------------------------- a creator's own picture in the plan step
def _prepare(im, aspect="16:9", verdict=None):
    store, asked, deleted = {}, [], []

    def ask(system, user, images):
        asked.append(len(images))
        return json.dumps({"photos": [{"n": 1, "caption": "a room", "people": False, "exclude": bool(verdict), "reason": verdict or ""}]})
    got = S.prepare({"id": "custom", "media": MID, "from": "upload"}, aspect=aspect, prefix="vid/", user_id="u1", get=lambda k: jpeg(im), put=store.__setitem__, ask_vision=ask, delete=deleted.append)
    return got, store, asked, deleted


@pytest.mark.parametrize("aspect", ASPECTS)
def test_an_own_picture_is_reviewed_composed_for_the_shape_and_stored_with_the_video(monkeypatch, aspect):
    monkeypatch.setenv("PHOTO_REVIEW", "on")
    got, store, asked, deleted = _prepare(sample(1600, 1200), aspect)
    scene = sb.custom_id(aspect, MID)
    assert got == {"id": "custom", "kind": "custom", "scene": scene, "asset": f"vid/assets/stage_bg/{scene}.jpg"}
    assert asked == [1] and len(deleted) == 1 and deleted[0].endswith(f"{MID}.jpg")           # ONE review call for the one picture; the upload is not kept
    assert Image.open(io.BytesIO(store[got["asset"]])).size == S.SIZES[aspect] and len(store[got["asset"]]) < 900_000
    assert S.option(got) == {"id": "custom", "scene": scene}


def test_a_flagged_picture_is_not_used_and_the_video_says_so(monkeypatch):
    monkeypatch.setenv("PHOTO_REVIEW", "on")
    got, store, asked, deleted = _prepare(sample(1600, 1200), verdict="identity document")
    assert got == {"id": "custom", "kind": "auto", "reason": "backdrop_not_suitable"} and store == {} and asked == [1] and deleted
    plan = {"beats": []}
    S.stamp(plan, got)
    line = [e for e in cb.delivery_entries(cb.resolve("x", {"backdrop": {"id": "custom", "media": MID, "from": "upload"}}), plan) if e["field"] == "backdrop"][0]
    assert line["status"] == "adapted" and line["reason"] == "backdrop_not_suitable" and "background" in delivery.line(line, "en").lower()


def test_a_picture_that_is_too_small_is_refused_with_a_message_before_any_review():
    assert [sb.size_verdict(*s) for s in ((359, 2000), (360, 360), (719, 4000), (720, 720), (4000, 3000), (None, 1))] == ["too_small", "soft", "soft", "ok", "ok", "too_small"]
    got, store, asked, _ = _prepare(sample(320, 240))
    assert got == {"id": "custom", "kind": "auto", "reason": "backdrop_too_small"} and asked == [] and store == {}       # nothing is paid for a picture that cannot be used
    assert "too small" in delivery.REASON_TEXT["backdrop_too_small"]["en"] and "pequeña" in delivery.REASON_TEXT["backdrop_too_small"]["es"]
    soft, _, _, _ = _prepare(sample(480, 400))
    assert soft["kind"] == "custom" and soft["soft"] is True


def test_an_unreadable_file_never_fails_the_video():
    store = {}
    got = S.prepare({"id": "custom", "media": MID, "from": "upload"}, aspect="16:9", prefix="v/", user_id="u", get=lambda k: b"not a picture", put=store.__setitem__, ask_vision=lambda *a: "{}")
    assert got == {"id": "custom", "kind": "auto", "reason": "backdrop_unreadable"} and store == {}

    def boom(k):
        raise OSError("gone")
    assert S.prepare({"id": "custom", "media": MID, "from": "upload"}, aspect="16:9", prefix="v/", user_id="u", get=boom, put=store.__setitem__)["reason"] == "backdrop_unreadable"


def test_the_plan_steps_one_call_without_a_choice_is_free_of_side_effects():
    ev = {"aspect": "16:9", "media": ["a" * 16]}
    assert S.resolve(ev, None, "vid", "u") == (ev, None)
    out, got = S.resolve({"aspect": "4:5", "backdrop": {"id": "office_bright"}}, None, "vid", "u")       # a backdrop: no storage, no model
    assert got["scene"] == "office_bright_4x5" and out["backdrop"] == {"id": "office_bright", "scene": "office_bright_4x5"}
    out, got = S.resolve({"aspect": "4:5", "backdrop": {"id": "office_bright"}}, {"v": 1, "fields": {}}, "vid", "u")
    assert got is None and "backdrop" not in out


# ----------------------------------------------------------------------------- the fit rules
@pytest.mark.parametrize("name,aspect", FIT_CASES)
def test_never_stretched_never_cut_whole_inside_the_always_visible_middle(name, aspect):
    w, h = SAMPLES[name]
    W, H = S.SIZES[aspect]
    x0, y0, x1, y1 = S.placement(w, h, aspect)
    assert abs((x1 - x0) / (y1 - y0) - w / h) / (w / h) < 0.01                                   # its own shape: never stretched
    mx, my = W * (1 - sb.SAFE_SHARE) / 2, H * (1 - sb.SAFE_SHARE) / 2
    assert x0 >= mx - 1 and y0 >= my - 1 and x1 <= W - mx + 1 and y1 <= H - my + 1               # whole, inside the part of the frame that is always on screen
    assert abs((x0 + x1) / 2 - W / 2) <= 1 and abs((y0 + y1) / 2 - H / 2) <= 1
    assert (x1 - x0) >= W * sb.SAFE_SHARE - 2 or (y1 - y0) >= H * sb.SAFE_SHARE - 2              # as large as that allows


@pytest.mark.parametrize("aspect", ASPECTS)
def test_the_always_visible_middle_is_what_the_stage_motion_shows(aspect):
    """The stage draws a raster 12 % x 8 % larger than the frame and pushes in (engine/vector_scene.py). With a creator's picture's motion the visible share of the picture is
    never under SAFE_SHARE, from the first frame to the last."""
    from engine import vector_scene as vs

    z = 0.4
    for p in (0.0, 0.5, 1.0):
        s = 1.0 + S.MOTION["push"] * (0.25 + 0.75 * z) * p
        visible = (vs.RS / s) / (vs.MARGIN * vs.RS)
        assert visible >= sb.SAFE_SHARE and S.MOTION["pan"] == 0.0, (p, visible)
    assert S.manifest(sb.custom_id(aspect, MID), aspect)["layers"][0] == {"file": "bg.jpg", "name": "backdrop", "z": z, "raster": True}


@pytest.fixture(scope="module")
def fitted():
    cache = {}

    def get(name, aspect, kind="scene"):
        key = (name, aspect, kind)
        if key not in cache:
            w, h = SAMPLES.get(name, (1920, 1080))
            cache[key] = (sample(w, h, kind=kind), S.fit(sample(w, h, kind=kind), aspect))
        return cache[key]
    return get


@pytest.mark.parametrize("name,aspect", FIT_CASES)
def test_the_composed_picture_has_the_frames_size_and_shows_the_whole_picture(fitted, name, aspect):
    src, out = fitted(name, aspect)
    assert out.size == S.SIZES[aspect] and out.mode == "RGB"
    x0, y0, x1, y1 = S.placement(src.width, src.height, aspect)
    got = np.asarray(out.crop((x0, y0, x1, y1)).convert("L").resize((64, 64), Image.BOX), np.float64).ravel()
    want = np.asarray(src.convert("L").resize((64, 64), Image.BOX), np.float64).ravel()
    assert np.corrcoef(got, want)[0, 1] > 0.80, (name, aspect)                                  # the picture itself, where placement says, in its own orientation
    flipped = np.asarray(src.convert("L").transpose(Image.FLIP_LEFT_RIGHT).resize((64, 64), Image.BOX), np.float64).ravel()
    assert np.corrcoef(got, want)[0, 1] > np.corrcoef(got, flipped)[0, 1]
    a = np.asarray(out, np.int16)
    fw = max(3, int(max(3, min(src.size) // 40) * (x1 - x0) / src.width))                         # the sample's magenta frame, in composed pixels
    for strip in (a[y0:y0 + fw, x0 + (x1 - x0) // 4:x0 + (x1 - x0) // 2], a[y0 + (y1 - y0) // 3:y0 + (y1 - y0) // 2, x0:x0 + fw]):
        assert ((strip[..., 0] - strip[..., 1]) > 25).mean() > 0.4, (name, aspect)               # the frame on the sample's own top and left edge is still there: nothing was cut off
    edge = a[2:10, 2:W_(aspect) - 2]                                                             # the frame's own border is the blurred extension: no hard edge
    gy, gx = np.gradient(edge.mean(axis=2))
    assert np.abs(gx).max() < 12


def W_(aspect):
    return S.SIZES[aspect][0]


@pytest.mark.parametrize("kind", ["scene", "white", "noise"])
@pytest.mark.parametrize("aspect", ASPECTS)
def test_the_board_paper_keeps_its_edge_the_mark_is_calm_and_captions_read(fitted, kind, aspect):
    """The R437 measures on a creator's picture, for an ordinary picture, an all-white one (the worst for paper and captions) and hard noise (the worst for the mark)."""
    _, out = fitted("x", aspect, kind)
    im = np.asarray(out)
    y = luma(im)
    h, w = y.shape
    lp = float(luma(np.array(PAPER)))
    rects = boards_of(stage_plan.record(sb.custom_id(aspect, MID), aspect), [])
    assert rects
    for bx0, by0, bx1, by1 in rects:
        r = y[int(by0 * h):int(by1 * h), int(bx0 * w):int(bx1 * w)]
        assert contrast(lp, float(np.median(r))) >= 1.30 and contrast(lp, float(np.percentile(r, 90))) >= 1.15, (kind, aspect)
    dw, dh = _DESIGN[aspect]
    x0, y0, x1, y1 = _locator._WM_RECTS[aspect]
    for m in (0.0, 0.02):
        g, sd = grad_and_std(im[max(0, int((y0 / dh - m) * h)):int(np.ceil((y1 / dh + m) * h)), max(0, int((x0 / dw - m) * w)):int(np.ceil((x1 / dw + m) * w))])
        assert g < 0.5 and sd < 19.0, (kind, aspect, m, g, sd)
    c0, c1 = CAPTION_BAND[aspect]
    band = im[int(c0 / dh * h):int(c1 / dh * h)]
    bright = band.reshape(-1, 3)[int(np.argmax(luma(band)))]
    for th in THEMES.values():
        chip = _composite(tuple(float(v) for v in bright), th.caption_bg)
        assert contrast(float(luma(np.array(th.caption_text))), float(luma(np.array(chip)))) >= 7.0, (kind, aspect, th.name)


def test_the_fit_is_the_same_bytes_for_the_same_picture():
    a, b = S.fit(sample(900, 700), "4:5"), S.fit(sample(900, 700), "4:5")
    assert a.tobytes() == b.tobytes()


def test_a_sideways_phone_photo_is_turned_upright_first():
    im = sample(1200, 800)
    ex = im.getexif()
    ex[0x0112] = 6          # rotate 90 degrees clockwise to show
    b = io.BytesIO()
    im.save(b, "JPEG", exif=ex)
    out_p = S.placement(800, 1200, "9:16")
    got = S.fit(Image.open(io.BytesIO(b.getvalue())), "9:16")
    x0, y0, x1, y1 = out_p
    assert (y1 - y0) > (x1 - x0) and got.size == (1152, 2048)


# ----------------------------------------------------------------------------- the renderer: a local still of the stage with a creator's picture and a presenter
def _still(aspect, backdrop, tmp, t=3.2, cast=("fox", "owl")):
    os.environ["PRESENTERS"] = "1"
    from engine.renderer import Renderer, release_caches
    from tests.test_calm_golden_r341 import FakeClip
    from tests.test_calm_golden_sketchboard_r434 import POINTS, _pres, _scene, _timeline

    release_caches()
    sc = _scene("presenter", _pres(list(cast), POINTS, backdrop) if backdrop else {"character": cast[0], "cast": list(cast), **POINTS})
    tl = _timeline(aspect, sc, "720p", "v2")
    if backdrop and sb.is_custom(backdrop):
        tl["stage_background"] = {"scene": backdrop, "asset": f"vid/assets/stage_bg/{backdrop}.jpg"}
    r = Renderer(tl, image_loader=lambda k: None, clip_loader=lambda k: FakeClip())
    return r.frame_at(t) if hasattr(r, "frame_at") else r.frame(int(t * 30)), sc


@pytest.mark.parametrize("aspect", ASPECTS)
def test_a_presenter_stands_on_the_creators_picture_in_every_shape(monkeypatch, tmp_path, aspect):
    from engine.scenes.elements import vector_scene as vse

    monkeypatch.setattr(vse, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(vse, "_FOLDERS", {})
    monkeypatch.setattr(S, "_KEYS", {})
    scene = sb.custom_id(aspect, MID)
    src = sample(1600, 1200)
    composed = S.fit(src, aspect)
    fetched = []

    def get(key):
        fetched.append(key)
        return jpeg(composed, 92)
    from engine import awsio
    monkeypatch.setattr(awsio, "get_bytes", get)
    assert vse.package_folder(scene) is None and scene not in vse._FOLDERS          # nothing bound yet: not remembered as missing
    frame, sc = _still(aspect, scene, tmp_path)
    assert fetched == [f"vid/assets/stage_bg/{scene}.jpg"] and sc["props"]["backdrop"] == scene
    assert json.load(open(tmp_path / scene / "manifest.json"))["motion"] == S.MOTION
    plain, _ = _still(aspect, None, tmp_path)
    f, p = np.asarray(frame.convert("RGB"), np.float64), np.asarray(plain.convert("RGB"), np.float64)
    assert f.shape == p.shape and np.abs(f - p).mean() > 6.0                          # the picture is behind the stage (not the plain themed background)
    h, w = f.shape[:2]
    want = np.asarray(composed.resize((w, h), Image.BOX), np.float64)
    # the top strip of the frame (above the board, away from the cast) is the composed picture, a little enlarged by the stage's over-scan: same colours
    assert np.abs(f[: h // 14].mean(axis=(0, 1)) - want[: h // 10].mean(axis=(0, 1))).max() < 30
    frame.save(tmp_path / f"still_{aspect.replace(':', 'x')}.jpg")
    _still(aspect, scene, tmp_path)
    assert len(fetched) == 1                                                           # fetched once per container


def test_the_timeline_carries_where_an_own_picture_is_stored_and_nothing_for_a_backdrop():
    custom = {"stage_background": {"id": "custom", "kind": "custom", "scene": sb.custom_id("1:1", MID), "asset": "vid/assets/stage_bg/x.jpg", "shown": "stage", "scenes": 3}}
    assert S.timeline_entry(custom) == {"stage_background": {"scene": sb.custom_id("1:1", MID), "asset": "vid/assets/stage_bg/x.jpg"}}
    assert S.timeline_entry({"stage_background": {"id": "office_bright", "kind": "backdrop", "scene": "office_bright_1x1", "shown": "stage"}}) == {}
    assert S.timeline_entry({"stage_background": {"id": "custom", "kind": "auto", "reason": "backdrop_too_small"}}) == {}


def test_the_hooks_in_the_shared_files_are_there():
    """The thin hooks (one statement each) that carry the choice through the shared files: a merge that drops one fails here, not in a video."""
    root = os.path.join(HERE, "..", "lambdas")
    for path, needle in (("engine/handlers/plan_handler.py", "stage_backdrop.resolve(event, cbrief"),
                         ("engine/handlers/plan_handler.py", "stage_backdrop.stamp(plan, stage_bg"), ("engine/handlers/plan_handler.py", '(("backdrop",) if stage_bg else ())'),
                         ("engine/art_direction.py", "stage_backdrop.force(v, o, len(d.cast))"), ("engine/timeline.py", "stage_backdrop.assign_text(scenes, orig_plan)"),
                         ("engine/timeline.py", "_stage_background(orig_plan)"), ("engine/renderer.py", "stage_backdrop.bind(timeline)"),
                         ("engine/scenes/elements/vector_scene.py", "stage_backdrop.folder(cid, CACHE_DIR)"), ("sf_launcher.py", "stage_background.parse(body, plans.config())"),
                         ("sf_launcher.py", "_bring_backdrop(user_id, video_id, options)"), ("quote_api.py", "stage_background.attachments(options)"), ("capabilities_api.py", 'body["looks"]["backdrop"] = stage_background.capabilities('),
                         ("common/creative_brief.py", 'out["backdrop"] = _field(stage_background.form_value(options)')):
        assert needle in open(os.path.join(root, path), encoding="utf-8").read(), (path, needle)
