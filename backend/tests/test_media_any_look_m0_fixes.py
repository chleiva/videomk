"""R246 fixes after the live check (docs/MEDIA_ANY_LOOK_M0_2026-11-30.md section 10): (1) the photos the writer left out are SILENT holds, nobody reads a caption; (2) a held scene after a
moment shows the moment's LAST frame and is not a second use; (3) the person's clips keep the order they were attached in through every engine step; (4) the cast's real names reach the writer.
Deterministic, no model, no network, USD 0.00."""
import copy
import re
from types import SimpleNamespace

import pytest
from PIL import Image

from engine import art_direction as ad, media_plan, own_media, plan as plan_mod, presenter_policy
from engine.scenes import media_slot as MS
from engine.scenes.elements import presenter as pe
from engine.v3 import prompts as P, stages
from tests.test_one_flow_s0 import assets, raw_plan


# ============================================================================ 1. unused photos
def _run(look="real", minutes=1.0, n=6):
    photos = [{"id": f"P{i}", "caption": f"Close-up of frosted ridge number {i} on dark brown surface"} for i in range(1, n + 1)]
    return SimpleNamespace(photos=photos, story=None, case=P.Case(look=look), minutes=minutes)


def _beat(i, text, scene):
    return {"id": f"{i:08x}", "narration": text, "scene": scene}


def _img(pid):
    return {"type": "image", "props": {"image_query": "x", "alt": "x", "photo": pid}}


TEXT = "A spoken line of the story that is long enough to count as narration here."


@pytest.mark.parametrize("look", ["real", "whiteboard"])
def test_photos_the_writer_left_out_are_silent_holds_with_no_caption_and_no_canned_line(look):
    plan = {"legit": True, "beats": [_beat(1, TEXT, _img("P1")), _beat(2, TEXT, {"type": "title", "props": {"title": "End", "subtitle": ""}})]}
    warns = stages.add_unused_photos(plan, _run(look, minutes=1.0, n=4))
    added = [b for b in plan["beats"] if b["scene"]["props"].get("photo") in ("P2", "P3", "P4") or b["scene"]["props"].get("photos")]
    assert len(added) == 3 and all(b["narration"] == "" and b["silent"] and b["hold"] == 2.5 for b in added)
    assert not any("moment from the story" in (b["narration"] or "").lower() or "frosted" in (b["narration"] or "") for b in plan["beats"])
    assert any(w.startswith("added scenes for unused photos: P2, P3, P4") for w in warns)


def test_added_photos_go_where_the_persons_order_puts_them():
    plan = {"legit": True, "beats": [_beat(1, TEXT, _img("P1")), _beat(2, TEXT, _img("P4")), _beat(3, TEXT, _img("P6")), _beat(4, TEXT, {"type": "title", "props": {"title": "End", "subtitle": ""}})]}
    stages.add_unused_photos(plan, _run("real", minutes=2.0, n=6))
    order = [b["scene"]["props"].get("photo") for b in plan["beats"]]
    assert order == ["P1", "P2", "P3", "P4", "P5", "P6", None]            # P2 and P3 after P1, P5 after P4: the closing scene stays last


def test_many_photos_in_a_real_video_go_in_silent_galleries():
    plan = {"legit": True, "beats": [_beat(1, TEXT, {"type": "title", "props": {"title": "End", "subtitle": ""}})]}
    stages.add_unused_photos(plan, _run("real", minutes=3.0, n=8))
    assert [b["scene"]["type"] for b in plan["beats"][:-1]] == ["gallery", "gallery"] and all(b["silent"] for b in plan["beats"][:-1])


def test_photos_are_added_only_while_they_fit_the_length_asked_the_rest_is_reported():
    long_text = " ".join(["word"] * 60)                                  # about 26 s of speech each
    plan = {"legit": True, "beats": [_beat(1, long_text, _img("P1")), _beat(2, long_text, _img("P2"))]}   # about 52 s of a 60 s video
    warns = stages.add_unused_photos(plan, _run("real", minutes=1.0, n=6))
    added = [b for b in plan["beats"] if b.get("silent")]
    assert len(added) == 3 and 52 + 3 * 2.5 <= 60 + 1                      # the 4th would pass the 60 s
    assert any("left out for the length asked" in w and "P6" in w for w in warns)
    full = {"legit": True, "beats": [_beat(1, long_text * 3, _img("P1"))]}
    assert stages.add_unused_photos(full, _run("real", minutes=1.0, n=3)) and not [b for b in full["beats"] if b.get("silent")]


def test_a_cartoon_puts_the_photos_on_the_screens_of_its_scenes_and_adds_no_scene():
    plan = {"legit": True, "title": "T", "language": "en", "beats": [_beat(i, TEXT, {"type": "presenter", "props": {"heading": f"H{i}", "points": ["a", "b"], "character": "fox"}}) for i in range(1, 4)]}
    warns = stages.add_unused_photos(plan, _run("cartoon", minutes=1.0, n=3))
    assert len(plan["beats"]) == 3 and not any(b.get("silent") for b in plan["beats"]) and any(w.startswith("photos put on the screens") for w in warns)
    assert [b["scene"]["props"].get("photo") for b in plan["beats"]] == ["P1", "P2", "P3"] and all("points" not in b["scene"]["props"] for b in plan["beats"])
    direction = ad.Direction("presenter", by="you", chosen="cartoon", cast=["fox"])
    ad.enforce(plan, direction, backdrops=[], aspect="16:9")
    assert [b["scene"]["props"].get("photo") for b in plan["beats"]] == ["P1", "P2", "P3"] and all(b["narration"] == TEXT for b in plan["beats"])


# ============================================================================ 2. a held scene after a moment
class _Frames:
    fps = 30

    def __len__(self):
        return 90

    def __init__(self):
        self.asked = []

    def frame(self, i):
        self.asked.append(i)
        return Image.new("RGB", (16, 9), (i, 0, 0))


def _ctx(frames):
    return SimpleNamespace(resolve_clip=lambda k: frames, resolve_image=lambda k: None, frame=None, captions=True)


def test_a_held_scene_shows_the_last_frame_of_the_moment_whatever_effect_its_props_carry(monkeypatch):
    seen = []
    monkeypatch.setattr(MS, "draw_screen", lambda cv, rect, src, a, accent, **kw: seen.append((src.getpixel((0, 0))[0], a)))
    monkeypatch.setattr(pe, "media_rect", lambda rect, fr, captions=True: rect)
    for extra in ({}, {"freeze": 2.75}, {"start": 1.0}):
        fr = _Frames()
        ok = pe._draw_media(None, {"user_clip": "V1", "clip_asset": "k.mp4", "held": True, **extra}, (0, 0, 100, 100), 0.1, 5.0, SimpleNamespace(accent=(1, 2, 3)), _ctx(fr))
        assert ok and fr.asked == [89]
    assert seen == [(89, 1.0)] * 3                                                       # the last frame, fully faded in from the first frame
    fr = _Frames()
    pe._draw_media(None, {"user_clip": "V1", "clip_asset": "k.mp4"}, (0, 0, 100, 100), 1.0, 5.0, SimpleNamespace(accent=(1, 2, 3)), _ctx(fr))
    assert fr.asked == [30]                                                              # a playing moment is at its own second


def test_a_held_scene_is_not_a_second_use_and_gets_no_still_and_no_sound():
    base = {"character": "fox", "side": "left", "framing": "auto"}
    a = {"id": "V1", "key": "k", "audio_key": "a", "w": 1280, "h": 720, "duration": 5.5, "audio": True, "speech": "we are here"}
    plan = {"beats": [{"id": "00000001", "narration": "", "silent": True, "hold": 5.5, "scene": {"type": "presenter", "props": {**base, "user_clip": "V1"}}},
                      {"id": "00000002", "narration": "Now hold on to your tail.", "scene": {"type": "presenter", "props": {**base, "user_clip": "V1", "held": True, "freeze": 2.75, "clip_audio": "a"}}}]}
    warns = media_plan.settle(plan, [a])
    held = plan["beats"][1]["scene"]["props"]
    assert held["held"] is True and "freeze" not in held and "clip_audio" not in held and not any("again as a still" in w for w in warns)
    assert plan["beats"][1]["narration"] == "Now hold on to your tail."                   # its line is spoken over the held last frame


# ============================================================================ 3. the person's order
def _clip_order(plan):
    return [int(b["scene"]["props"]["user_clip"][1:]) for b in plan["beats"] if b["scene"]["type"] == "clip" and b["scene"]["props"].get("user_clip")]


def _inversions(order):
    return {(a, b) for i, a in enumerate(order) for b in order[i + 1:] if a > b}


def _plan(n_beats=8, placed=()):
    beats = [{"id": f"{i:08x}", "narration": f"A spoken line about topic number {i} of the day, long enough.", "scene": {"type": "bullets", "props": {"heading": "H", "items": ["a", "b"]}}} for i in range(1, n_beats + 1)]
    for pos, cid in placed:
        beats[pos] = {"id": beats[pos]["id"], "narration": f"Here is clip {cid} with a line about it, long enough.", "scene": {"type": "clip", "props": {"user_clip": cid, "fit": "fit", "alt": cid}}}
    return {"legit": True, "title": "T", "beats": beats}


@pytest.mark.parametrize("n", [22, 120])
def test_clips_the_rules_add_keep_the_attach_order(n):
    plan = _plan(10)
    plan_mod.ensure_video_clips(plan, assets(n), "16:9", "1080p")
    assert _clip_order(plan) == list(range(1, n + 1))


@pytest.mark.parametrize("n", [22, 120])
def test_a_clip_the_director_placed_does_not_pull_the_others_out_of_order(n):
    # the director used V16 and V5 only (V16 first: explicit); the rules add the rest around them
    plan = _plan(10, placed=[(2, "V16"), (6, "V5")])
    plan_mod.ensure_video_clips(plan, assets(n), "16:9", "1080p")
    order = _clip_order(plan)
    assert sorted(order) == list(range(1, n + 1)) and _inversions(order) == {(16, 5), *{(16, k) for k in range(6, 16)}}   # V16 stays before V5; V6..V15 follow V5, so only the pairs the plan itself reversed are inverted
    plan = _plan(10, placed=[(2, "V5"), (6, "V16")])
    plan_mod.ensure_video_clips(plan, assets(n), "16:9", "1080p")
    assert _clip_order(plan) == list(range(1, n + 1))


def test_the_text_match_cannot_put_a_later_clip_before_an_earlier_one():
    a = assets(4)
    a[0]["summary"], a[3]["summary"] = "pelicans over the harbour sunrise", "kayaks near the harbour sunset"
    plan = _plan(8)
    plan["beats"][1]["narration"] = "The kayaks near the harbour at sunset were the best of the whole trip."     # talks about V4
    plan["beats"][6]["narration"] = "Pelicans over the harbour at sunrise woke everyone up that morning."          # talks about V1, LATER in the story
    plan_mod.ensure_video_clips(plan, a, "16:9", "1080p")
    assert _clip_order(plan) == [1, 2, 3, 4]


def test_the_late_clips_move_forward_together_in_their_order_and_the_directors_clips_stay_where_they_are():
    plan = _plan(9, placed=[(1, "V16"), (7, "V1"), (8, "V23")])
    plan["beats"].append({"id": "0000ffff", "narration": "Goodbye and thanks for watching this video.", "scene": {"type": "bullets", "props": {"heading": "H", "items": ["a", "b"]}}})
    plan_mod.settle_clip_order(plan, assets(23))
    order = _clip_order(plan)
    assert order == [16, 1, 23]                                                      # the director's order (V16, V1, V23) is the story: nothing re-sorted, nothing leapfrogged
    assert plan["beats"][-1]["id"] == "0000ffff"


def test_the_clips_the_rules_added_after_the_last_beat_move_forward_in_attach_order_with_the_directors_clip_in_front():
    plan = _plan(9, placed=[(3, "V2")])
    plan_mod.ensure_video_clips(plan, assets(12), "16:9", "1080p")
    assert _clip_order(plan) == list(range(1, 13))
    assert max(i for i, b in enumerate(plan["beats"]) if b["scene"].get("props", {}).get("user_clip")) < len(plan["beats"]) - 1


# ============================================================================ 4. the cast's names
def test_the_cast_has_fixed_names_and_the_writer_is_given_them():
    assert {c: presenter_policy.CAST[c]["name"] for c in ("fox", "owl", "bear", "cat", "parrot", "turtle")} == {"fox": "Fox", "owl": "Otto", "bear": "Bruno", "cat": "Mika", "parrot": "Paco", "turtle": "Tula"}
    case = P.Case(look="cartoon", cast=("fox", "owl"), conversation=True)
    built = P.beat_sheet_prompt("Cartoon friends watch my trip videos", "", 0.75, case)
    assert "Fox (speaker id \"fox\"" in built.system + built.user and "Otto (speaker id \"owl\"" in built.system + built.user    # the names reach the writer as data
    assert "Otto" in presenter_policy.CAST["owl"]["name"]
