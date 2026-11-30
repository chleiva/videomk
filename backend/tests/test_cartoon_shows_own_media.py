"""R246, the owner's video of 30 Nov (QA, cartoon look, 84 photos, 9:16, cast of two, the hand-drawn board extra, own media only): NONE of his photos was in the video. Root causes, each pinned here:
(1) the board recipe's props path (`stages.free_props`) never applied the beat's `media` ids; (2) with `own_media_only` the beat stage skipped the presenter's prepare step ("element_failed") and its fallback stripped any
photo; (3) the unused-photo rule, made length-bound in the earlier fix, left every photo out of a video whose script already filled its length. Now: the photos of each moment of the story go on the screen of a scene
(in sequence), also in the board recipe and in every shape; a hard guard repairs a plan that shows none of the person's media. The owner's plan is reproduced as IDS AND STRUCTURE ONLY (neutral captions). No model, USD 0."""
import copy
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from engine import art_direction as ad, clip_capacity as cc, media_plan, own_media, plan as plan_mod
from engine.scenes import ELEMENTS, media_slot as MS
from engine.scenes.elements import presenter as pe
from engine.v3 import prompts as P, stages
from tests import test_v3_director as TD
from tests.test_media_any_look_m0 import stage   # noqa: F401  (autouse: the stage's look switches)
from tests.element_utils import render

CAST = ["david", "mateo"]
N_PHOTOS, N_MOMENTS = 84, 17


def owner_story():
    """17 moments, 51 photos (3 each) in 4 chapters: the shape the log of the owner's video reports ('story of 17 moments (51 photos used)'), ids only."""
    sizes = [5, 4, 4, 4]
    chapters, nxt = [], 1
    for c, n in enumerate(sizes):
        moments = []
        for _ in range(n):
            moments.append({"photos": [f"P{nxt + k}" for k in range(3)], "layout": "sequence", "role": "detail", "note": "n"})
            nxt += 3
        chapters.append({"title": f"Chapter {c + 1}", "summary": "s", "moments": moments})
    return {"story": "s", "voice": "v", "tone": "t", "chapters": chapters, "unused": []}


def owner_photos():
    return [{"id": f"P{i}", "key": f"generation/v2/vid/assets/user_P{i}.jpg", "w": 1600, "h": 1200, "orientation": "landscape", "caption": f"neutral caption {i}"} for i in range(1, N_PHOTOS + 1)]


def owner_plan(n_beats=18):
    """18 presenter scenes, each a hand-drawn board and NO photo prop: what the stored plan of the owner's video had."""
    words = " ".join(["word"] * 18)
    beats = []
    for i in range(n_beats):
        items = [{"id": "a", "write": f"Title {i}", "zone": "top", "say": "word"}, {"id": "b", "draw": "sun", "zone": "left", "say": "word"}]
        beats.append({"id": f"{i + 1:08x}", "narration": words, "speaker": CAST[i % 2],
                      "scene": {"type": "presenter", "props": {"backdrop": "ground_floor", "board": {"items": items}, "cast": CAST, "character": CAST[i % 2], "framing": "auto", "side": "left"}}})
    return {"legit": True, "title": "T", "language": "en", "beats": beats}


def run_of(look="cartoon", minutes=1.0, story=None):
    return SimpleNamespace(photos=owner_photos(), story=story if story is not None else owner_story(), case=P.Case(look=look), minutes=minutes)


# ----------------------------------------------------------------------------- the owner's plan shape
def test_the_owners_plan_shape_gets_all_51_story_photos_on_screens_moment_by_moment_and_the_accounting_is_true():
    plan = owner_plan()
    assert cc.used_media(plan) == {"photos": set(), "clips": set()}                                      # what shipped: nothing
    warns = stages.add_unused_photos(plan, run_of())
    got = cc.used_media(plan)
    story = owner_story()
    want = {x for c in story["chapters"] for m in c["moments"] for x in m["photos"]}
    assert got["photos"] == want and len(want) == 51 and not any("left out" in w for w in warns)
    assert len(plan["beats"]) == 18                                                                      # no scene added: no length cost
    order = [x for b in plan["beats"] for x in (b["scene"]["props"].get("photos") or [])]
    assert order == [x for c in story["chapters"] for m in c["moments"] for x in m["photos"]]            # the story's order is the video's order
    moments = [m["photos"] for c in story["chapters"] for m in c["moments"]]
    for ids in moments:                                                                                   # a moment's photos are on ONE screen, one after the other
        assert any(ids == [x for x in (b["scene"]["props"].get("photos") or []) if x in ids] and set(ids) <= set(b["scene"]["props"]["photos"]) for b in plan["beats"])
    acc = cc.accounting(plan, [p["id"] for p in owner_photos()], [])
    assert acc == {"photos_used": 51, "clips_used": 0, "total": 84, "used": 51, "left_out": 33}            # true: 33 photos were not in the story
    assert all("board" not in b["scene"]["props"] for b in plan["beats"] if b["scene"]["props"].get("photos"))   # the person's picture wins over the drawing
    assert any("board" in b["scene"]["props"] for b in plan["beats"]) or all(b["scene"]["props"].get("photos") for b in plan["beats"])


@pytest.mark.parametrize("aspect", ["16:9", "9:16", "1:1", "4:5"])
def test_the_board_recipe_keeps_the_photos_in_every_shape(aspect):
    plan = owner_plan()
    stages.add_unused_photos(plan, run_of())
    d = ad.Direction("conversation_board", by="you", chosen="cartoon", cast=CAST)
    assert d.board and d.conversation
    plan["voices"] = {c: {} for c in CAST}
    ad.enforce(plan, d, backdrops=[], aspect=aspect)
    assert len(cc.used_media(plan)["photos"]) == 51
    for b in plan["beats"]:
        pr = b["scene"]["props"]
        if pr.get("photos"):
            assert pr["photos"] and len(pr["photos"]) == len(set(pr["photos"])) and "board" not in pr
    assert ELEMENTS["presenter"].sanitize(copy.deepcopy(plan["beats"][0]["scene"]["props"]))                # still valid props


def test_a_moment_with_more_photos_than_a_scene_is_long_overflows_to_the_next_scene_and_nothing_is_dropped_while_there_is_room():
    plan = owner_plan(4)                                                                                  # 4 scenes of about 9 s: 9 photos each at most
    story = {"chapters": [{"title": "c", "summary": "s", "moments": [{"photos": [f"P{i}" for i in range(1, 15)], "layout": "sequence", "role": "detail", "note": "n"}]}], "unused": []}
    got = media_plan.place_photos_on_screens(plan, [story["chapters"][0]["moments"][0]["photos"]])
    assert got["left"] == [] and sorted(cc.used_media(plan)["photos"], key=lambda x: int(x[1:])) == [f"P{i}" for i in range(1, 15)]
    huge = media_plan.place_photos_on_screens(owner_plan(2), [[f"P{i}" for i in range(1, 60)]])
    assert huge["left"] and len(huge["placed"]) + len(huge["left"]) == 59                                  # too many for 2 short scenes: the rest is reported, not hidden


# ----------------------------------------------------------------------------- the planner end to end: an old beat sheet (no media ids, boards as props) is repaired
def _owner_fixture(aspect="9:16", own_only=True):
    fx = copy.deepcopy(TD.fixture("cartoon_2min"))
    fx["request"]["options"] = {"look": "cartoon", "cast": CAST, "extras": ["board"], "aspect": aspect, **({"own_media_only": True} if own_only else {})}
    fx["s1"][0]["voices"] = [{"id": c} for c in CAST]
    for i, b in enumerate(fx["s1"][0]["beats"]):
        b["speaker"] = CAST[i % 2]
        b.pop("media", None)                                                                              # what a checkpoint written by older code (or a model that ignored `media`) has
    return fx


@pytest.mark.parametrize("aspect", ["9:16", "16:9", "1:1", "4:5"])
def test_a_resumed_old_beat_sheet_without_media_still_ends_with_the_story_photos_on_screens(aspect):
    photos = owner_photos()[:30]
    story = {"story": "s", "voice": "v", "tone": "t", "chapters": [{"title": f"C{c}", "summary": "s", "moments": [{"photos": [f"P{3 * (c * 3 + m) + k + 1}" for k in range(3)], "layout": "sequence", "role": "detail", "note": "n"} for m in range(3)]}
                                                                  for c in range(3)], "unused": []}
    res, _ = TD.run(_owner_fixture(aspect), photos=photos, story=story)
    plan = res["plan"]
    assert res["legit"] and plan["look"]["recipe"] == "conversation_board" and len(cc.used_media(plan)["photos"]) == 27
    assert all(b["scene"]["type"] == "presenter" for b in plan["beats"]) and any(b["scene"]["props"].get("photos") for b in plan["beats"])


def test_the_board_recipe_applies_the_media_ids_the_writer_names():
    fx = _owner_fixture()
    fx["s1"][0]["beats"][1]["media"] = ["P5"]
    fx["s1"][0]["beats"][2]["media"] = ["P6", "P7"]
    res, _ = TD.run(fx, photos=owner_photos()[:10])
    shown = [media_plan._photo_list(b["scene"]["props"]) for b in res["plan"]["beats"]]
    assert shown[1][:1] == ["P5"] and shown[2][:2] == ["P6", "P7"]                                       # the board path used to drop them (the rule then adds the rest of the photos after them)


# ----------------------------------------------------------------------------- the hard guard
@pytest.mark.parametrize("look", ["cartoon", "real"])
def test_a_plan_that_shows_none_of_the_persons_photos_is_repaired_before_the_render(monkeypatch, look, caplog):
    fx = _owner_fixture() if look == "cartoon" else copy.deepcopy(TD.fixture("en_3min"))
    calls = []
    real_fn = stages.add_unused_photos

    def lazy(plan, run, force=False):   # the rule that places the photos does nothing, unless the guard forces it
        calls.append(force)
        return [] if not force else real_fn(plan, run, force)
    monkeypatch.setattr(stages, "add_unused_photos", lazy)
    with caplog.at_level("WARNING"):
        res, _ = TD.run(fx, photos=owner_photos()[:12])
    assert True in calls and cc.used_media(res["plan"])["photos"] and any("OWN_MEDIA_MISSING_REPAIRED" in r.getMessage() for r in caplog.records)
    assert any("repaired before the render" in w for w in res["warnings"])


# ----------------------------------------------------------------------------- own media only: the presenter's prepare step runs for the person's picture
def test_with_own_media_only_the_presenter_is_prepared_when_it_shows_the_persons_picture_and_failed_when_it_wants_stock(monkeypatch):
    from engine import awsio
    from engine.handlers import beat_handler as bh
    plan = {"own_media_only": True, "language": "en", "frame": {"aspect": "9:16", "resolution": "1080p"}, "media_items": [{"id": "P1", "key": awsio.prefix("vid") + "assets/user_P1.jpg", "w": 800, "h": 600}, {"id": "P2", "key": awsio.prefix("vid") + "assets/user_P2.jpg", "w": 800, "h": 600}],
            "beats": [{"id": "00000001", "narration": "x", "scene": {"type": "presenter", "props": {"character": "david", "photos": ["P1", "P2"], "heading": "h"}}},
                      {"id": "00000002", "narration": "x", "scene": {"type": "presenter", "props": {"character": "david", "image_query": "a train", "heading": "h"}}}]}
    monkeypatch.setattr(awsio, "get_json", lambda k: plan)
    monkeypatch.setattr(bh, "make_audio", lambda *a, **k: {"duration": 3.0})
    monkeypatch.setattr(bh.making_progress, "record_beat", lambda *a, **k: None)
    ok = bh.handler({"video_id": "vid", "beat_id": "00000001", "plan_key": "k"}, None)["media"]
    assert not ok.get("element_failed") and ok["element"]["assets"] == [awsio.prefix("vid") + "assets/user_P1.jpg", awsio.prefix("vid") + "assets/user_P2.jpg"]
    stock = bh.handler({"video_id": "vid", "beat_id": "00000002", "plan_key": "k"}, None)["media"]
    assert stock["element_failed"] is True                                                                # a stock picture is still not fetched in an own-media-only video


# ----------------------------------------------------------------------------- drawing: a moment's photos one after the other on the screen
def _tint(c):
    return Image.new("RGB", (400, 300), c)


def test_the_photos_of_a_moment_appear_one_after_the_other_on_the_screen_in_9_16_with_two_characters():
    imgs = {"a.jpg": _tint((220, 30, 30)), "b.jpg": _tint((30, 220, 30)), "c.jpg": _tint((30, 30, 220))}
    props = pe._sanitize({"character": "david", "cast": CAST, "backdrop": "ground_floor", "photos": ["P1", "P2", "P3"], "assets": ["a.jpg", "b.jpg", "c.jpg"]})
    assert props["photos"] == ["P1", "P2", "P3"] and props["assets"] == ["a.jpg", "b.jpg", "c.jpg"] and "board" not in props
    seen = []
    for lt in (0.9, 2.5, 4.4):
        im = render("presenter", props, lt, dur=6.0, theme="sunrise", captions=True, aspect="9:16", image_loader=lambda k: imgs.get(k))
        arr = np.asarray(im).astype(int)
        seen.append(tuple(int(v) for v in (arr[..., 0].max(), arr[..., 1].max(), arr[..., 2].max())))
    assert seen[0][0] > 200 and seen[1][1] > 200 and seen[2][2] > 200                                    # red, then green, then blue on the screen
    held = pe._sanitize({"character": "david", "photos": ["P1", "P2"], "assets": ["a.jpg", "b.jpg"], "held": True})
    im = render("presenter", held, 0.1, dur=3.0, theme="sunrise", captions=True, aspect="9:16", image_loader=lambda k: imgs.get(k))
    assert int(np.asarray(im)[..., 1].max()) > 200                                                        # a held line shows the last photo of the moment
