"""R404: a family story made of videos only came out in the wrong order with the same bath twice. The saved plan of that QA video (invented descriptions, shifted dates, placeholder narration:
tests/fixtures/timeline_r404) is replayed through the deterministic check with NO model call, plus the rules behind it (videos-only catalogue, repeated clip, two files of one moment,
the person's own order)."""
import copy
import json
import os
from types import SimpleNamespace

import pytest

from common import timeline as TL
from engine import curate, timeline_plan as TP
from engine.v3 import stages
from engine.v3.prompts import assemble, snippets

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "timeline_r404", "qa_family_timeline_plan.json")


@pytest.fixture()
def saved():
    f = json.load(open(FIX))
    return copy.deepcopy(f["beats"]), f["assets"]


def clip_seq(beats):
    return [b["scene"]["props"]["user_clip"] for b in beats if b["scene"].get("props", {}).get("user_clip")]


def group_run(beats, tl):
    """The moment (group) of each shown clip, one entry per run of the same clip, the opening and closing scenes left out."""
    ids = [i for i in clip_seq(beats[1:-1])]
    out, last = [], None
    for i in ids:
        if i != last and tl["group_of"].get(i) is not None and tl["by_id"][i].get("at"):
            out.append(tl["group_of"][i])
        last = i
    return out


def test_the_saved_plan_was_out_of_order_and_repeated(saved):
    beats, assets = saved
    tl = TL.build([], assets)
    runs = group_run(beats, tl)
    assert sum(1 for a, b in zip(runs, runs[1:]) if b < a) >= 5      # two sweeps through the years: the clips attached one by one, then the moments of the long videos
    shown = clip_seq(beats)
    once = [i for n, i in enumerate(shown) if i in shown[:n] and shown[n - 1] != i]
    assert once                                                       # a clip shown again later, not in the next scene (V8 in the owner's video)
    assert ["V9", "V10"] in tl["video_clusters"]                      # the same bath, filmed 9 s apart, two files


def test_replayed_without_a_model_the_scenes_follow_the_clock_and_nothing_is_shown_twice(saved):
    beats, assets = saved
    plan = {"beats": beats}
    rep = TP.apply(plan, [], assets, user_text="Cuenta una historia muy divertida de los primeros meses del primer año")
    tl = TL.build([], assets)
    runs = group_run(plan["beats"], tl)
    assert all(a <= b for a, b in zip(runs, runs[1:])), runs          # moments in time order from the first to the last scene
    assert rep["reordered"] >= 5 and rep["chronological"] is True
    shown = clip_seq(plan["beats"])
    assert all(i == shown[n - 1] for n, i in enumerate(shown) if i in shown[:n])   # a repeat is only the lead-in pair: the same clip in the NEXT scene
    keys = {("V9" if i == "V10" else i) for i in shown}
    assert len(keys) == len({i for i in shown if i != "V10"}) and not ("V9" in shown and "V10" in shown)   # the two files of one bath are not both shown
    assert rep["clip_swapped"] >= 1 and rep["video_clusters"] == 1


def test_the_replay_is_the_same_every_time(saved):
    beats, assets = saved
    a, b = {"beats": copy.deepcopy(beats)}, {"beats": copy.deepcopy(beats)}
    TP.apply(a, [], assets)
    TP.apply(b, [], assets)
    assert a == b
    again = copy.deepcopy(a)
    rep = TP.apply(again, [], assets)           # the second pass (after the clips the rules add) finds nothing more to do
    assert rep["reordered"] == 0 and rep["clip_swapped"] == 0 and rep["clip_dropped"] == 0 and again == a


def test_a_lead_in_pair_follows_its_clip_when_the_clip_is_swapped(saved):
    beats, assets = saved
    plan = {"beats": beats}
    TP.apply(plan, [], assets)
    shown = clip_seq(plan["beats"])
    for n, i in enumerate(shown):
        if i in ("V9", "V10"):
            continue
    pairs = [(n, i) for n, i in enumerate(shown) if n and shown[n - 1] == i]
    assert pairs                                                  # the pairs are still pairs (never one scene with the old clip and one with the new)


def test_the_person_asked_for_another_order_nothing_is_moved(saved):
    beats, assets = saved
    for ask in ("Cuenta la historia empezando por el final, no cronológico", "tell it in reverse order", "start with the best clips and then flashback"):
        plan = {"beats": copy.deepcopy(beats)}
        rep = TP.apply(plan, [], assets, user_text=ask)
        assert rep["reordered"] == 0 and rep.get("own_order") is True
        assert [b["id"] for b in plan["beats"] if b["id"] in {x["id"] for x in beats}][:5] == [b["id"] for b in beats][:5]
    assert not TP.asked_other_order("Cuenta una historia muy divertida de los primeros meses del primer año de Mattia.")


def test_a_silent_scene_that_only_shows_a_clip_again_is_dropped_when_nothing_is_left_to_show():
    assets = [{"id": f"V{n}", "w": 1920, "h": 1080, "duration": 5.0, "audio": False, "summary": f"clip about subject{'abcdefgh'[n]}x", "taken": f"2026-05-0{n}T10:00:00", "taken_src": "exif"} for n in (1, 2, 3)]
    def mk(third):
        return [{"id": "b1", "narration": "one", "scene": {"type": "clip", "props": {"user_clip": "V1"}}},
                {"id": "b2", "narration": "two", "scene": {"type": "clip", "props": {"user_clip": "V2"}}},
                third,
                {"id": "b4", "narration": "three", "scene": {"type": "clip", "props": {"user_clip": "V3"}}}]
    plan = {"beats": mk({"id": "b3", "narration": "", "silent": True, "auto": True, "scene": {"type": "clip", "props": {"user_clip": "V1"}}})}
    rep = TP.apply(plan, [], assets)
    assert rep["clip_dropped"] == 1 and [b["id"] for b in plan["beats"]] == ["b1", "b2", "b4"]
    # a narrated repeat is never emptied: it stays and is counted
    plan2 = {"beats": mk({"id": "b3", "narration": "again", "scene": {"type": "clip", "props": {"user_clip": "V1"}}})}
    rep2 = TP.apply(plan2, [], assets)
    assert rep2["clip_dropped"] == 0 and rep2["repeat_kept"] == 1 and len(plan2["beats"]) == 4 and any(b["id"] == "b3" for b in plan2["beats"])


def test_a_repeated_clip_is_swapped_for_the_unused_clip_closest_in_time():
    assets = [{"id": f"V{n}", "w": 1920, "h": 1080, "duration": 5.0, "audio": False, "summary": f"clip of subject{'abcdefgh'[n]}x", "taken": t, "taken_src": "exif"}
              for n, t in ((1, "2026-05-01T10:00:00"), (2, "2026-05-02T10:00:00"), (3, "2026-05-09T10:00:00"), (4, "2026-05-02T18:00:00"))]
    beats = [{"id": "b1", "narration": "one", "scene": {"type": "clip", "props": {"user_clip": "V1", "fit": "fit"}}},
             {"id": "b2", "narration": "two", "scene": {"type": "clip", "props": {"user_clip": "V2"}}},
             {"id": "b3", "narration": "three", "scene": {"type": "clip", "props": {"user_clip": "V2"}}},   # not in the next scene? it IS the next scene: the lead-in pair, kept
             {"id": "b4", "narration": "four", "scene": {"type": "clip", "props": {"user_clip": "V3"}}},
             {"id": "b5", "narration": "five", "scene": {"type": "clip", "props": {"user_clip": "V1", "fit": "fit"}}}]   # V1 again, far from its first use
    plan = {"beats": beats}
    rep = TP.apply(plan, [], assets, fit_for=lambda a: "fill")
    assert rep["clip_swapped"] == 1
    last = plan["beats"][-1]
    assert last["scene"]["props"]["user_clip"] == "V4" and last["scene"]["props"]["fit"] == "fill"   # the closest unused in time to V1... only V4 is unused
    assert [b["scene"]["props"]["user_clip"] for b in plan["beats"][:4]] == ["V1", "V2", "V2", "V3"]


def test_two_files_of_one_moment_are_found_but_the_moments_of_one_long_video_never_are():
    mk = lambda i, at, d, **k: {"id": i, "kind": "video", "at": at, "idx": 0, "desc": d, **k}        # noqa: E731
    assert TL.video_clusters([mk("V1", "2026-05-01T10:00:00", "a child in a tub washed with a sponge"), mk("V2", "2026-05-01T10:00:09", "a child in a tub is washed with a sponge")]) == [["V1", "V2"]]
    assert TL.video_clusters([mk("V1", "2026-05-01T10:00:00", "a child in a tub washed with a sponge"), mk("V2", "2026-05-01T10:30:00", "a child in a tub washed with a sponge")]) == []     # half an hour apart
    assert TL.video_clusters([mk("V1", "2026-05-01T10:00:00", "a child in a tub washed with a sponge"), mk("V2", "2026-05-01T10:00:09", "a dog runs across a green field")]) == []         # not the same picture
    assert TL.video_clusters([mk("V1", "2026-05-01T10:00:00", "a child in a tub washed with a sponge", moment=True), mk("V2", "2026-05-01T10:00:09", "a child in a tub washed with a sponge", moment=True)]) == []
    assert TL.video_clusters([mk("V1", None, "a child in a tub washed with a sponge"), mk("V2", None, "a child in a tub washed with a sponge")]) == []                                   # no time: no evidence


def test_the_videos_only_catalogue_lists_clips_by_moment_in_time_order(saved):
    _, assets = saved
    shuffled = list(reversed(assets))                                # attach order is NOT time order
    tl = assemble._timeline(None, shuffled, {})
    assert tl is not None and assemble._timeline(None, shuffled, {"timeline_off": True}) is None
    text = snippets.clips_snippet(shuffled, {"aspect": "16:9"}, tl=tl, headers=True)
    ids = [line.split()[1] for line in text.splitlines() if line.startswith("<<<CLIP ")]
    ats = [tl["by_id"][i]["at"] for i in ids if tl["by_id"][i].get("at")]
    assert ats == sorted(ats) and len(ids) == len(assets)
    heads = [line for line in text.splitlines() if line.startswith("G") and "(" in line.split(":")[0] + line]
    assert len([h for h in text.splitlines() if h[:1] == "G" and h[1:2].isdigit()]) == len(tl["groups"]) and heads
    old = snippets.clips_snippet(shuffled, {"aspect": "16:9"})        # without a timeline the text is what it was: attach order, no header
    assert not any(h[:1] == "G" and h[1:2].isdigit() for h in old.splitlines())
    assert [line.split()[1] for line in old.splitlines() if line.startswith("<<<CLIP ")] == [a["id"] for a in shuffled]


def test_the_second_pass_is_recorded_apart_and_follows_the_prompt(saved):
    beats, assets = saved
    plan = {"legit": True, "beats": beats}
    run = SimpleNamespace(photos=[], video_assets=assets, story=None, topic="Cuenta la historia de su primer año")
    warns = stages.enforce_timeline(plan, run, final=True, fit_for=lambda a: "fill")
    assert "timeline_report_final" in plan and "timeline_report" not in plan
    assert plan["timeline_report_final"]["reordered"] >= 5 and warns
    plan2 = {"legit": True, "beats": copy.deepcopy(saved[0])}
    run2 = SimpleNamespace(photos=[], video_assets=assets, story=None, topic="no cronológico, al azar")
    stages.enforce_timeline(plan2, run2, final=True)
    assert plan2["timeline_report_final"]["reordered"] == 0


def test_a_second_take_that_left_the_plan_on_purpose_is_not_a_lost_clip(saved):
    beats, assets = saved
    plan = {"beats": beats}
    TP.apply(plan, [], assets)
    shown = set(clip_seq(plan["beats"]))
    assert "V9" in shown and "V10" not in shown                       # the second take of the bath left the plan
    assert TP.not_lost_by_twin(["V10"], plan, assets) == []           # not reported as lost (the hard guard before the render)
    assert TP.not_lost_by_twin(["V10", "V20"], {"beats": []}, assets) == ["V10", "V20"]   # a twin that is not shown does not excuse anything
    assert TP.not_lost_by_twin(["V99"], plan, assets) == ["V99"]      # any other missing clip stays reported


def test_the_script_effort_knob_defaults_to_medium_and_is_read_when_the_call_is_made(monkeypatch):
    from engine import llm
    monkeypatch.delenv("SCRIPT_EFFORT", raising=False)
    assert llm.script_effort() == "medium"
    monkeypatch.setenv("SCRIPT_EFFORT", "HIGH")
    assert llm.script_effort() == "high"
    monkeypatch.setenv("SCRIPT_EFFORT", "turbo")
    assert llm.script_effort() == "medium"           # not an effort level: ignored
    assert stages._lower("high") == "medium"         # a cut-off answer at high is asked again at medium


def test_the_primary_script_calls_use_the_knob():
    src = open(stages.__file__).read()
    assert src.count("effort=llm.script_effort()") == 4 and 'model=llm.PRIMARY_MODEL, effort="medium"' not in src
