"""R457: the creator can choose the calm transitions of a video and the frame used as its thumbnail (docs/CREATE_API.md "Transitions and thumbnail").

Before: the calm renderer had ONE transition (a 0.4 s crossfade, or none) and the poster frame was always chosen by code. Deterministic: option checks, the timeline, the compositions on
small synthetic pictures and local stills of two flat scenes through the real renderer. No model, no network, no video render, USD 0.00.
"""
import hashlib
import json

import numpy as np
import pytest
from PIL import Image

import sf_launcher
import video_retry
from engine import format_options as fo, poster_frame as pf, transitions as tr
from engine.renderer import Renderer, TRANSITION_S
from engine.timeline import build_timeline

A, B = (200, 30, 30), (30, 30, 200)


def pics(size=(160, 90)):
    return Image.new("RGB", size, A), Image.new("RGB", size, B)


def px(im, x, y):
    return tuple(int(v) for v in np.asarray(im)[y, x])


# ============================================================================= 1. the options
def test_the_default_stores_nothing_and_unknown_values_are_refused():
    assert sf_launcher.validate_options({}) == {}
    assert sf_launcher.validate_options({"transitions": "fade", "thumbnail": "auto"}) == {}
    assert sf_launcher.validate_options({"transitions": None, "thumbnail": None}) == {}
    assert sf_launcher.validate_options({"transitions": "mix", "thumbnail": {"scene": 3}}) == {"transitions": "mix", "thumbnail": {"scene": 3}}
    assert sf_launcher.validate_options({"thumbnail": {"time_s": 12.3456}}) == {"thumbnail": {"time_s": 12.346}}
    for bad in ({"transitions": "spin"}, {"transitions": 3}, {"thumbnail": "first"}, {"thumbnail": {"scene": 0}}, {"thumbnail": {"scene": 401}}, {"thumbnail": {"scene": 2.5}}, {"thumbnail": {"scene": True}},
                {"thumbnail": {"time_s": -1}}, {"thumbnail": {"time_s": 7201}}, {"thumbnail": {"scene": 1, "time_s": 2}}, {"thumbnail": {"frame": 9}}, {"thumbnail": []}):
        with pytest.raises(sf_launcher.BadRequest):
            sf_launcher.validate_options(bad)


def test_the_choices_are_one_list_and_are_kept_by_change_and_try_again():
    assert fo.TRANSITIONS == ("fade", "dip", "push", "wipe", "mix") and tr.CHOICES == fo.TRANSITIONS and tr.KINDS == ("fade", "dip", "push", "wipe") and tr.DEFAULT == "fade"
    assert {"transitions", "thumbnail"} <= set(video_retry.DRAFT_OPTIONS)
    assert tr.clean("fade") is None and tr.clean(None) is None and tr.clean("spin") is None and tr.clean("Wipe") == "wipe"


def test_the_api_document_names_both_options_and_every_value():
    doc = open("../docs/CREATE_API.md", encoding="utf-8").read()
    assert "| `transitions` |" in doc and "| `thumbnail` |" in doc and "## Transitions and thumbnail (R457" in doc
    assert all(f"`{k}`" in doc for k in fo.TRANSITIONS) and '{"scene": n}' in doc and '{"time_s": seconds}' in doc


# ============================================================================= 2. the transitions as pictures
@pytest.mark.parametrize("kind", tr.KINDS)
def test_every_transition_starts_on_the_outgoing_picture_and_ends_on_the_incoming_one(kind):
    a, b = pics()
    assert tr.blend(kind, a, b, 0.0).tobytes() == a.tobytes() and tr.blend(kind, a, b, 1.0).tobytes() == b.tobytes()
    mid = tr.blend(kind, a, b, 0.5)
    assert mid.size == a.size and mid.mode == "RGB" and mid.tobytes() not in (a.tobytes(), b.tobytes())
    assert tr.blend(kind, a, b, 0.5).tobytes() == mid.tobytes()                                   # deterministic


def test_what_each_transition_looks_like_halfway():
    a, b = pics()
    assert px(tr.blend("fade", a, b, 0.5), 80, 45) == (115, 30, 115)                              # both pictures, half each
    assert px(tr.blend("dip", a, b, 0.5), 80, 45) == (0, 0, 0)                                    # through black
    q = tr.blend("dip", a, b, 0.25)
    assert 0 < px(q, 80, 45)[0] < 200 and px(q, 80, 45)[2] < 30                                   # first half: only the outgoing picture, darker
    push = tr.blend("push", a, b, 0.5)
    assert px(push, 10, 45) == A and px(push, 150, 45) == B                                       # the outgoing picture on the left half, the incoming one on the right
    wipe = tr.blend("wipe", a, b, 0.5)
    assert px(wipe, 10, 45) == B and px(wipe, 150, 45) == A                                       # revealed from the left
    edge = [px(wipe, x, 45)[0] for x in range(160)]
    assert edge == sorted(edge) and len(set(edge)) > 4                                            # one soft edge, no hard line and no banding back and forth
    assert tr.blend("unknown", a, b, 0.5).tobytes() == tr.blend("fade", a, b, 0.5).tobytes()      # a kind this build does not know is the crossfade
    assert tr.blend("push", a, b.resize((80, 45)), 0.5).size == (80, 45)                          # a held picture of another size (a draft lead scene) is fitted, never an error


# ============================================================================= 3. which scene gets which
def scenes(n, types=None):
    return [{"id": f"s{i + 1}", "type": (types or {}).get(i, "title"), "start": float(4 * i), "duration": 4.0, "transition": "none" if i == 0 else "fade"} for i in range(n)]


def test_the_default_touches_nothing():
    sc = scenes(6)
    before = json.dumps(sc)
    assert tr.assign(sc, None) == {} and tr.assign(sc, "fade") == {} and tr.assign(sc, "spin") == {} and json.dumps(sc) == before


@pytest.mark.parametrize("kind", ["dip", "push", "wipe"])
def test_one_kind_goes_on_every_scene_change_except_the_first_scene_and_the_ones_that_have_none(kind):
    sc = scenes(6)
    sc[3]["transition"] = "none"                                                                   # a board that continues the board before it (whiteboard_policy.link)
    assert tr.assign(sc, kind) == {kind: 4}
    assert [s["transition"] for s in sc] == ["none", kind, kind, "none", kind, kind]


def test_mix_is_a_fixed_rule_chapters_dip_and_every_third_other_change_is_a_push_or_a_wipe():
    sc = scenes(12)
    got = tr.assign(sc, "mix", chapter_starts=[0.0, 16.0, 32.0])
    kinds = [s["transition"] for s in sc]
    assert kinds[0] == "none" and kinds[4] == "dip" and kinds[8] == "dip"
    assert kinds == ["none", "fade", "fade", "push", "dip", "fade", "wipe", "fade", "dip", "push", "fade", "fade"]
    assert got == {"fade": 6, "push": 2, "dip": 2, "wipe": 1} and sum(got.values()) == 11
    again = scenes(12)
    tr.assign(again, "mix", chapter_starts=[0.0, 16.0, 32.0])
    assert [s["transition"] for s in again] == kinds                                               # the same video gets the same transitions every time
    assert kinds.count("fade") >= 6                                                                # calm: at least half of the changes stay a crossfade


def plan_of(n=5, **extra):
    beats = [{"id": f"b{i + 1}", "narration": "A plain sentence of narration for this beat of the video.", **({"chapter": "Part two"} if i == 3 else {}),
              "scene": {"type": "title", "props": {"title": f"Scene {i + 1}", "subtitle": ""}}} for i in range(n)]
    return {"legit": True, "title": "T", "language": "en", "beats": beats, **extra}


def timeline(plan):
    infos = [{"duration": 4.0, "audio_key": f"a{i}.wav"} for i in range(len(plan["beats"]))]
    return build_timeline(plan, infos, video_id="vid", fps=30, width=1920, height=1080)


def test_the_timeline_of_a_plan_without_a_choice_is_byte_for_byte_what_it_was():
    base = timeline(plan_of())
    assert "transitions" not in base and "thumbnail" not in base and {s["transition"] for s in base["scenes"][1:]} == {"fade"}
    same = timeline(plan_of(transitions="fade"))
    assert json.dumps(same, sort_keys=True) == json.dumps(base, sort_keys=True)


def test_the_timeline_carries_the_choice_and_only_the_transition_of_the_scenes_changes():
    base, tl = timeline(plan_of()), timeline(plan_of(transitions="mix", thumbnail={"scene": 2}))
    assert tl["transitions"] == {"choice": "mix", "fade": 3, "dip": 1} and tl["thumbnail"] == {"scene": 2}
    assert [s["transition"] for s in tl["scenes"]] == [base["scenes"][0]["transition"], "fade", "fade", "dip", "fade"]   # the chapter that starts at scene 4 dips
    assert [s["transition"] for s in timeline(plan_of(transitions="wipe"))["scenes"]][1:] == ["wipe"] * 4
    strip = lambda t: [{k: v for k, v in s.items() if k != "transition"} for s in t["scenes"]]
    assert strip(tl) == strip(base) and tl["duration"] == base["duration"]                          # nothing else moves: the same scenes, starts, lengths and sound
    assert "transitions" not in timeline(plan_of(transitions="mix", motion_style="dynamic"))        # the dynamic style has its own cuts


# ============================================================================= 4. the renderer draws them (local stills, two flat scenes)
def two_scene_renderer(kind):
    from engine import scenes as scenes_mod
    def flat(color):
        return lambda cv, props, lt, dur, th, ctx: cv.im.paste(color, (0, 0, cv.im.width, cv.im.height))
    scenes_mod.SCENES["__red__"] = (flat(A), lambda p, d: [])
    scenes_mod.SCENES["__blue__"] = (flat(B), lambda p, d: [])
    sc = [{"id": "a", "type": "__red__", "start": 0.0, "duration": 2.0, "props": {}, "words": [], "transition": "none"},
          {"id": "b", "type": "__blue__", "start": 2.0, "duration": 2.0, "props": {}, "words": [], "transition": kind}]
    tl = {"scenes": sc, "theme": "midnight", "captions": False, "duration": 4.0, "width": 1920, "height": 1080, "fps": 30, "outro": False, "frame": {"aspect": "16:9", "resolution": "1080p"}}
    return Renderer(tl, draft=True)


@pytest.fixture
def flat_scenes():
    from engine import scenes as scenes_mod
    yield
    scenes_mod.SCENES.pop("__red__", None)
    scenes_mod.SCENES.pop("__blue__", None)


@pytest.mark.parametrize("kind", ["fade", "dip", "push", "wipe"])
def test_the_renderer_draws_each_transition_between_two_scenes_and_then_the_new_scene_alone(kind, flat_scenes):
    r = two_scene_renderer(kind)
    before, mid, after = r.frame_at(1.9), r.frame_at(2.0 + TRANSITION_S / 2), r.frame_at(2.0 + TRANSITION_S + 0.05)
    w, h = mid.size
    assert px(before, w // 2, h // 2) == A and px(after, w // 2, h // 2) == B and px(after, 5, 5) == B
    want = {"fade": lambda: px(mid, w // 2, h // 2) == (115, 30, 115), "dip": lambda: px(mid, w // 2, h // 2) == (0, 0, 0),
            "push": lambda: px(mid, 10, h // 2) == A and px(mid, w - 10, h // 2) == B, "wipe": lambda: px(mid, 10, h // 2) == B and px(mid, w - 10, h // 2) == A}[kind]
    assert want(), (kind, px(mid, 10, h // 2), px(mid, w // 2, h // 2), px(mid, w - 10, h // 2))


def test_a_fade_timeline_renders_exactly_the_frames_it_rendered_before(flat_scenes):
    """The crossfade is the same arithmetic as before this change (Image.blend with the smoothstep), pinned on the bytes of three frames."""
    r = two_scene_renderer("fade")
    digest = hashlib.sha256(b"".join(r.frame_at(t).tobytes() for t in (2.05, 2.2, 2.35))).hexdigest()
    a, b = Image.new("RGB", r.frame_at(0).size, A), Image.new("RGB", r.frame_at(0).size, B)
    want = hashlib.sha256(b"".join(Image.blend(a, b, k * k * (3 - 2 * k)).tobytes() for k in ((t - 2.0) / TRANSITION_S for t in (2.05, 2.2, 2.35)))).hexdigest()
    assert digest == want


# ============================================================================= 5. the thumbnail
SCENES = [{"start": 0.0, "duration": 4.0}, {"start": 4.0, "duration": 6.0}, {"start": 10.0, "duration": 10.0}]


def test_the_chosen_moment_is_a_time_of_the_finished_video():
    assert pf.chosen_time({"scene": 1}, SCENES, 20.0) == 2.4 and pf.chosen_time({"scene": 2}, SCENES, 20.0) == 7.6 and pf.chosen_time({"scene": 3}, SCENES, 20.0) == 16.0
    assert pf.chosen_time({"time_s": 12.5}, SCENES, 20.0) == 12.5
    assert pf.chosen_time({"time_s": 99}, SCENES, 20.0) == 19.5 and pf.chosen_time({"scene": 3}, SCENES, 12.0) == 11.5     # never in the last half second
    for none in (None, "auto", {}, {"scene": 4}, {"scene": 0}, {"scene": "x"}, {"frame": 2}):
        assert pf.chosen_time(none, SCENES, 20.0) is None                                                                  # no choice, or a scene the video does not have: automatic
    assert pf.chosen_time({"scene": 1}, None, 20.0) is None


def frame(color=(90, 140, 200), flat=False):
    im = Image.new("RGB", (320, 180), color)
    if not flat:
        im.paste((250, 250, 250), (40, 40, 200, 120))
    return im


def test_the_chosen_frame_is_used_and_a_blank_or_unreadable_one_falls_back_to_the_automatic_choice():
    asked = []
    grab = lambda t: (asked.append(t), frame())[1]
    im, t = pf.choose(20.0, grab, first=7.6)
    assert t == 7.6 and asked == [7.6] and im.size == (320, 180)
    asked.clear()
    im, t = pf.choose(20.0, lambda t: (asked.append(t), frame(flat=True) if t == 7.6 else frame())[1], first=7.6)
    assert t == pf.target_time(20.0) and asked == [7.6, pf.target_time(20.0)]                    # a flat frame is never a poster: the automatic candidates are tried
    im, t = pf.choose(20.0, lambda t: None if t == 7.6 else frame(), first=7.6)
    assert t == pf.target_time(20.0)
    asked.clear()
    pf.choose(20.0, grab)
    assert asked == [pf.target_time(20.0)]                                                         # without a choice: exactly the automatic choice of before


def test_the_finalize_step_reads_the_choice_from_the_timeline_and_records_what_happened(monkeypatch):
    from engine.handlers import finalize_handler as fh
    seen, put = {}, {}
    monkeypatch.setattr(fh.media, "ffprobe_duration", lambda mp4: 20.0)
    monkeypatch.setattr(fh.media, "ffmpeg_bin", lambda: "ffmpeg")
    monkeypatch.setattr(pf, "from_video", lambda ffmpeg, src, dur, first=None: (seen.update(first=first), (frame(), first if first is not None else 4.0))[1])
    monkeypatch.setattr(fh.awsio, "put_bytes", lambda key, data, ctype, bkt=None: put.update({key: len(data)}))
    tl = {"title": "T", "theme": "midnight", "frame": {"aspect": "16:9"}, "scenes": SCENES, "thumbnail": {"scene": 2}}
    out = fh.make_poster(tl, "x.mp4", "base/", 1)
    assert seen["first"] == 7.6 and out["poster_t"] == "7.6" and out["poster_chosen"] == "yes" and len(put) == 2 and "cover_uri" in out
    out = fh.make_poster({**tl, "thumbnail": {"scene": 9}}, "x.mp4", "base/", 1)
    assert seen["first"] is None and "poster_chosen" not in out                                   # a scene the video does not have: the automatic poster, as for a video without a choice
    monkeypatch.setattr(pf, "from_video", lambda ffmpeg, src, dur, first=None: (frame(), 4.0))
    assert fh.make_poster(tl, "x.mp4", "base/", 1)["poster_chosen"] == "fallback"
    out = fh.make_poster({k: v for k, v in tl.items() if k != "thumbnail"}, "x.mp4", "base/", 1)
    assert "poster_chosen" not in out and out["poster_t"] == "4.0"


def test_the_plan_step_stores_the_choices_with_the_plan_only_when_made():
    src = open("lambdas/engine/handlers/plan_handler.py", encoding="utf-8").read()
    assert '("transitions", format_options.clean_transitions), ("thumbnail", format_options.clean_thumbnail)' in src
    tl_src = open("lambdas/engine/timeline.py", encoding="utf-8").read()
    assert 'plan.get("transitions") and plan.get("motion_style") != "dynamic"' in tl_src and '"thumbnail": plan["thumbnail"]' in tl_src
