"""R251, what the second live check found (docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md section 16): (1) the library keeps only the DATE of a photo, so a video moment with a time of day sorted before every photo of its day;
(2) a speech moment shown as a full-frame clip scene had the narrator talking over it (the sound rule existed only for boards); (3) a moment whose cut was refused was replaced by stock footage of someone else's
cabin and hiker. Deterministic, no model, no network."""
import copy

import pytest

from common import understand as U
from engine import curate, media_plan as MP
from tests.test_digest_moments_r251 import beats_showing, plain_assets, synth_doc
from tests.test_story_sees_moments_r251 import ask_with, ch, mom, photos, story_answer


def day_photos(n, date="2026-04-11"):
    return [{"id": f"P{i}", "caption": "c", "taken": date, "quality": "good"} for i in range(1, n + 1)]


# ======================================================================================== 1. date-only photos, timed moments
def test_with_date_only_photos_a_moment_with_a_time_of_day_stays_where_the_story_put_it_within_its_day():
    ph = day_photos(5) + [{"id": "P6", "caption": "c", "taken": "2026-04-12", "quality": "good"}]
    a = U.moment_assets(1, 1, "v" * 16, synth_doc(duration=300.0), 1, sound=True, taken="2026-04-11T09:00:00")
    ans = story_answer([ch("Day", mom(["P1"]), mom(["P2", "P3"], layout="sequence"), mom(clips=[a[0]["id"]]), mom(clips=[a[1]["id"]]), mom(["P4"]), mom(["P5"])), ch("Next", mom(["P6"]))])
    st = curate.make_story("trip", 2.0, ph, ask_with(ans), clips=a)
    flat = [(tuple(m["photos"]), tuple(m.get("clips") or ())) for c in st["chapters"] for m in c["moments"]]
    assert flat == [(("P1",), ()), (("P2", "P3"), ()), ((), (a[0]["id"],)), ((), (a[1]["id"],)), (("P4",), ()), (("P5",), ()), (("P6",), ())]   # the story's order inside the day (the live check had the 09:04 flight AFTER the afternoon photos)
    assert set(curate._clip_stamps(ph, a).values()) == {"2026-04-11"} and len(curate._clip_stamps(ph, a)) == len(a)


def test_with_photos_that_have_a_time_the_moments_keep_theirs_and_the_clock_decides():
    ph = [{"id": f"P{i}", "caption": "c", "taken": f"2026-04-11T{9 + i}:30:00", "quality": "good"} for i in range(1, 6)]
    a = U.moment_assets(1, 1, "v" * 16, synth_doc(duration=300.0), 1, sound=True, taken="2026-04-11T10:00:00")
    assert curate._clip_stamps(ph, a)[a[0]["id"]].startswith("2026-04-11T10:0")
    ans = story_answer([ch("Day", mom(["P3"]), mom(["P1"]), mom(clips=[a[0]["id"]]), mom(["P2"]))])
    st = curate.make_story("trip", 2.0, ph, ask_with(ans), clips=a)
    flat = [(tuple(m["photos"]), tuple(m.get("clips") or ())) for c in st["chapters"] for m in c["moments"]]
    assert flat[0] == ((), (a[0]["id"],)) and [f for f in flat[1:]] == [(("P1",), ()), (("P2",), ()), (("P3",), ()), (("P4",), ()), (("P5",), ())]   # the moment at 10:00 comes before the photos taken from 10:30 on: the clock decides


# ======================================================================================== 2. nobody narrates over people who speak, full-frame clips too
def speech_assets():
    a = U.moment_assets(1, 1, "v" * 16, synth_doc(duration=300.0, moments=((10, 19), (30, 36), (50, 58)), speech=(1,)), 1, sound=True)
    return a


def test_a_narrated_full_frame_clip_over_speech_moves_its_words_to_a_still_before_it_and_the_moment_plays_alone():
    a = speech_assets()
    beats = [{"id": "x0", "narration": "Opening words of the video here.", "scene": {"type": "title", "props": {"title": "T"}}}] + beats_showing([a[0]["id"]], silent=False) + beats_showing(["V99"], silent=False)[:0]
    plan = {"beats": copy.deepcopy(beats)}
    warns = MP.settle(plan, a)
    ids = [b["id"] for b in plan["beats"]]
    assert len(plan["beats"]) == 3 and any("has speech" in w and "narration moved" in w for w in warns)
    lead, clip = plan["beats"][1], plan["beats"][2]
    assert lead["narration"].startswith("Line 0") and lead["scene"]["props"]["freeze"] == 0.0 and "clip_audio" not in lead["scene"]["props"] and "hold" not in lead
    assert clip["narration"] == "" and clip["silent"] is True and clip["hold"] == pytest.approx(9.0, abs=0.01) and clip["scene"]["props"]["user_clip"] == a[0]["id"] and lead["id"] != clip["id"] and len(set(ids)) == 3


def test_a_clip_without_speech_keeps_its_narration_and_a_silent_speech_beat_only_gets_its_length():
    a = speech_assets()
    plan = {"beats": beats_showing([a[1]["id"]], silent=False)}                                      # ambient sound only: narration over it (the mixer ducks the clip), as before
    before = copy.deepcopy(plan)
    assert MP.settle(plan, a) == [] and plan == before
    plan2 = {"beats": beats_showing([a[0]["id"]], silent=True)}
    assert MP.settle(plan2, a) == [] and len(plan2["beats"]) == 1 and plan2["beats"][0]["hold"] == pytest.approx(9.0, abs=0.01) and plan2["beats"][0]["silent"] is True


def test_a_speech_moment_is_judged_once_and_a_short_clip_with_speech_is_the_same():
    a = speech_assets()
    plan = {"beats": beats_showing([a[0]["id"], a[0]["id"]], silent=False)}
    MP.settle(plan, a)
    assert sum(1 for b in plan["beats"] if b["scene"]["props"].get("freeze") == 0.0) == 1                # only the first appearance is split; a repeat is another rule's business (`ensure_video_clips`)
    short = [{**plain_assets(1, 8.0)[0], "speech": "we are here", "audio": True, "audio_key": "generation/v2/v/assets/uclip_V1.m4a"}]
    p2 = {"beats": beats_showing(["V1"], silent=False)}
    assert any("has speech" in w for w in MP.settle(p2, short)) and p2["beats"][-1]["silent"] is True


# ======================================================================================== 3. a refused cut shows the person's own picture, not somebody else's footage
def test_a_narrated_beat_whose_moment_was_refused_shows_the_nearest_photo_of_the_person_and_keeps_its_words():
    a = speech_assets()
    photo = lambda i, pid: {"id": i, "narration": f"About {pid} in plain words.", "scene": {"type": "image", "props": {"photo": pid, "image_query": "q", "alt": "a"}}}   # noqa: E731
    clipb = beats_showing([a[1]["id"]], silent=False)[0]
    plan = {"beats": [photo("b0", "P1"), {"id": "g", "narration": "x", "scene": {"type": "gallery", "props": {"photos": ["P2", "P3"]}}}, copy.deepcopy(clipb), photo("b3", "P4")], "video_assets": [{"id": a[1]["id"]}]}
    assert MP.drop_moment(plan, a[1]["id"]) == 0
    b = plan["beats"][2]
    assert b["scene"]["type"] == "image" and b["scene"]["props"]["photo"] == "P2" and b["narration"].startswith("Line 0") and a[1]["id"] not in MP.shown_ids(plan)   # the nearest earlier photo (the first of the gallery before it)
    first = {"beats": [copy.deepcopy(clipb), photo("b3", "P4")], "video_assets": []}
    MP.drop_moment(first, a[1]["id"])
    assert first["beats"][0]["scene"]["props"]["photo"] == "P4"                                       # no photo before it: the next one
    none = {"beats": beats_showing([a[1]["id"]], silent=False), "video_assets": []}
    MP.drop_moment(none, a[1]["id"])
    assert none["beats"][0]["scene"]["props"].get("clip_query") == f"clip {a[1]['id']}"               # no photo anywhere: the old rule (stock footage of what the scene said)
    silent = {"beats": beats_showing([a[1]["id"]], silent=True) + [photo("b3", "P4")], "video_assets": []}
    assert MP.drop_moment(silent, a[1]["id"]) == 1 and len(silent["beats"]) == 1                      # a silent beat that only showed the moment is still removed whole


# ======================================================================================== 4. a long video keeps its header when the pool leaves its first moment out
def test_the_story_is_told_what_each_video_is_even_when_the_pool_left_the_videos_first_moment_out():
    docs = [synth_doc(duration=600.0, moments=tuple((10 * k, 10 * k + 9) for k in range(1, 7)), gist="A walk through a historic village.", speech=(2,)), synth_doc(duration=3000.0, moments=tuple((30 * k, 30 * k + 9) for k in range(1, 5)), gist="A rocket launch broadcast.")]
    a = [x for n, d in enumerate(docs, start=1) for x in U.moment_assets(n, 2, f"{n:016x}", d, 1 if n == 1 else 7, sound=True)]
    shown_ids = [x["id"] for x in a if x["id"] not in ("V1", "V7")]                                  # the first moment of each video is not in the pool
    raw = curate.clip_catalogue_text([x for x in a if x["id"] in set(shown_ids)])
    assert "about: (unknown)" in raw and ", 0 s;" in raw                                             # what the live check's story was shown
    shown = U.chosen_view(a, shown_ids, flag=False)
    assert [x["id"] for x in shown] == shown_ids and not any(x.get("chosen") for x in shown)
    text = curate.clip_catalogue_text(shown)
    assert "S1: video 1, 10 min 00 s; people speak" in text and "about: A walk through a historic village." in text and "(5 moments listed)" in text
    assert "S2: video 2, 50 min 00 s; sound without speech; about: A rocket launch broadcast." in text and "(3 moments listed)" in text and "about: (unknown)" not in text
    ch_ = U.chosen_view(a, ["V3"])
    assert ch_[0]["chosen"] is True and ch_[0]["source_header"]["gist"].startswith("A walk") and ch_[0]["source_header"]["moments"] == 1
