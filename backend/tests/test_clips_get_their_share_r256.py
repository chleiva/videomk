"""R256 (clips get their share): the live check of 30 Nov (15 clips, 60 photos, 2 minutes) showed the story the 15 clips and the story used 2: it filled the 102 picture seconds with photos and called 11 clips "surplus". Now the
capacity DATA line tells the story the share videos can take, `reconcile` brings the most valuable "surplus" clips back up to that share (speech first within the own-sound cap, never off-topic, placed by capture time or
spread through the story, photos trimmed to what is left), and the quote's `capacity` uses the Plan step's own arithmetic. Model-free: the recorded story of the live check (docs/media/r256), recorded answers."""
import json
import os

import pytest

from common import pricing, vidup as V
from engine import clip_capacity as CC, curate, media_plan as MP
from tests.test_story_sees_moments_r251 import ask_with, ch, mom, photos as r251_photos, plan_env, _run, story_answer  # noqa: F401

R256 = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "media", "r256")
FILES = ["c01", "c02", "c04", "c05", "c06", "c07", "c08", "c09", "c10", "c11", "c12", "c13", "c14", "c15", "c16"]   # the ready clips of the live check, in the order they became V1..V15
CREATED = ["2026-04-11T09:10", "2026-04-11T11:40", "2026-04-12T09:30", "2026-04-12T13:05", "2026-04-12T16:45", "2026-04-13T10:15", "2026-04-13T12:50", "2026-04-13T17:30", "2026-04-14T09:55", "2026-04-14T14:10",
           "2026-04-14T18:05", "2026-04-15T10:40", "2026-04-15T15:25", "2026-04-16T10:00", "2026-04-16T14:30"]
DESCS = ["Snowy mountain road seen through a car windshield", "A car driving on a snowy road below peaks", "Snowy mountains and a bridge over water from a car", "Hikers walking a trail with a ranger voice-over",
         "Road passing between tall rock cliffs", "Hikers on a canyon trail, narrator speaking", "Smiling woman wearing a flower lei beside a sign", "Airport board with a boarding announcement",
         "Large crowd on grass, a performer in a long coat", "Hikers at a rim, narrator about waste", "Waterfall over rocks with green plants", "Hikers descending a canyon trail, narrator speaking",
         "Tree trunk with rocky ground in warm light", "Layered canyon cliffs with haze from the rim", "Hikers with headlamps, narrator talking"]


def live_clips():
    """The 15 ready clips of the live check: lengths, sound and speech from the clip records of `r256_live_run.json`; creation times as set on the files."""
    recs = json.load(open(os.path.join(R256, "r256_live_run.json")))["steps"]["clip_records"]
    out = []
    for i, f in enumerate(FILES, 1):
        r = recs[f + ".mp4"]
        out.append({"id": f"V{i}", "w": int(r["w"]), "h": int(r["h"]), "duration": float(r["duration"]), "audio": bool(r.get("audio_used")), "lines": [], "summary": DESCS[i - 1] + f" v{i}",
                    "speech": "so remember to walk at least eighty paces from water and sensitive places" if r.get("audio_state") == "speech" else "", "taken": CREATED[i - 1] + ":00"})
    return out


def live_photos():
    return [{"id": f"P{i}", "caption": f"national park view number {i} trail rim forest", "place": "", "subject": "landscape", "people": False, "quality": "good", "similar": [],
             "taken": f"2026-04-{11 + (i - 1) * 6 // 60:02d}T{8 + i % 10:02d}:{(i * 7) % 60:02d}:00"} for i in range(1, 61)]


def live_answer():
    """The story the model wrote in the live check (`story_ids` of the stored plan): 2 clips (V1, V12), the rest of the clips unused: surplus for 11, off-topic for V11, V13 and V14."""
    live = json.load(open(os.path.join(R256, "r256_live_plan_r1.json")))["story_ids"]
    chapters = [{"title": c["title"], "summary": "", "moments": [{"layout": m["l"], "role": m["r"], "note": "n", **({"photos": m["p"]} if "p" in m else {}), **({"clips": m["c"]} if "c" in m else {})} for m in c["moments"]]}
                for c in live["chapters"]]
    return json.dumps({"story": "A week-long road trip across the American West.", "voice": "first_person", "tone": "warm", "title_idea": "Six days", "chapters": chapters, "unused": live["unused"] + live["clips_unused"]}), live


def secs(ids, by):
    return sum(V.clip_screen_seconds(by[c]) for c in ids)


# ======================================================================================== the share, and what the story is told
def test_the_share_for_the_live_shape_and_for_22_clips_and_75_photos_at_1_2_and_5_minutes():
    clips = live_clips()
    need = sum(V.clip_screen_seconds(a) for a in clips)
    assert round(need, 1) == 118.1 and CC.clip_share_s(102, 60, need) == 51.0                                  # 15 clips, 60 photos, 2 minutes: up to 51 of the 102 picture seconds
    assert CC.clip_share_s(102, 0, need) == 102 and CC.clip_share_s(102, 60, 0) == 0.0 and CC.clip_share_s(102, 60, 20) == 20.0   # photos need less: more; no more than the clips need
    big = [{"id": f"V{i}", "duration": 5.0 + (i * 3) % 9, "speech": "Look at that, come over here everybody, the view is amazing today" if i % 4 == 0 else "", "summary": f"scene {i}"} for i in range(1, 23)]
    need22 = sum(V.clip_screen_seconds(a) for a in big)
    assert round(need22, 1) == 139.0
    assert [CC.clip_share_s(curate.max_used(m), 75, need22) for m in (1, 2, 5)] == [25.5, 51.0, 139.0]        # 22 clips + 75 photos: 1 minute 25.5 s, 2 minutes 51 s, 5 minutes everything (139 s of 255)


def test_the_capacity_line_says_how_much_of_the_pictures_can_be_video_clips_only_when_clips_are_present():
    sent = {}
    curate.make_story("Tell the story of our trip", 2.0, live_photos(), ask_with(live_answer()[0], sent), clips=live_clips())
    line = sent["user"].splitlines()[1]
    assert line == ("Video length: 2 minutes (about 102 seconds of pictures fit, of which up to about 51 seconds can be video clips, in at most 19 moments; "
                    "clips with speech play whole with their own sound, at most about 48 seconds of them).")
    sent2 = {}
    curate.make_story("trip", 2.0, r251_photos(10, False), ask_with(story_answer([ch("A", mom(["P1"]))]), sent2), cap=curate.max_used(2.0))
    assert "video clips" not in sent2["user"]                                                                   # photos only: the line is what it was


# ======================================================================================== the live shape, replayed
def test_the_live_story_with_2_clips_gets_its_share_back_speech_first_surplus_only_and_the_length_holds():
    clips, by = live_clips(), {a["id"]: a for a in live_clips()}
    ans, live = live_answer()
    assert live["clips"] if "clips" in live else True
    st = curate.make_story("Tell the story of our trip", 2.0, live_photos(), ask_with(ans), clips=clips)
    used = st["clips"]
    assert st["clips_topped_up"] == {"n": 3, "speech": 3, "ids": ["V4", "V6", "V8"]} and used == ["V1", "V4", "V6", "V8", "V12"]                                # the story's V1 and V12 + the three most valuable surplus clips with speech (V4, V6, V8); chosen in story order
    assert 48.0 <= secs(used, by) <= 51.0 and sum(CC.speech_seconds(by[c]) for c in used) <= 48.0                  # the share 51 s, the own-sound cap 48 s
    reasons = {u["id"]: u["reason"] for u in json.loads(ans)["unused"]}
    assert not {"V11", "V13", "V14"} & set(used) and all(reasons.get(c) == "surplus" or c in ("V1", "V12") for c in used)   # never the clips the story called off-topic
    photos_used = curate.used_ids(st)
    assert secs(used, by) + len(photos_used) <= curate.max_used(2.0) and len(photos_used) == 52 and len(photos_used) == len(set(photos_used))   # photos are trimmed to what is left: 100.1 s of 102
    flat = [m for c in st["chapters"] for m in c["moments"]]
    assert sum(1 for m in flat if m.get("clips")) == 5 and all(m["layout"] == "clip" and len(m["clips"]) == 1 and not m["photos"] for m in flat if m.get("clips"))


def test_the_added_clips_sit_where_they_were_filmed_among_the_photos_of_those_days_not_at_the_end():
    clips = live_clips()
    ans, _ = live_answer()
    st = curate.make_story("Tell the story of our trip", 2.0, live_photos(), ask_with(ans), clips=clips)
    by_photo = {p["id"]: p for p in live_photos()}
    seq = []
    for c in st["chapters"]:
        for m in c["moments"]:
            if m.get("clips"):
                seq.append(("clip", clips[int(m["clips"][0][1:]) - 1]["taken"]))
            else:
                seq.append(("photo", min(by_photo[i]["taken"] for i in m["photos"])))
    days = [t[:10] for _, t in seq]
    assert days == sorted(days)                                                                                # the story runs through the days in order, the clips inside their days
    first_clip_day = {c: clips[int(c[1:]) - 1]["taken"][:10] for c in st["clips"]}
    assert first_clip_day["V4"] == "2026-04-12" and first_clip_day["V6"] == "2026-04-13" and first_clip_day["V8"] == "2026-04-13"
    last = [k for k, _ in seq].index("photo", 0) if False else None
    assert seq[-1][0] == "photo" and seq[0][0] in ("photo", "clip")                                           # the video still ends on a photo (the closing), no clip appended after it


def test_undated_clips_are_spread_through_the_story_in_the_order_they_were_attached():
    clips = [{k: v for k, v in a.items() if k != "taken"} for a in live_clips()]
    ph = [{k: v for k, v in p.items() if k != "taken"} for p in live_photos()]
    ids = [p["id"] for p in ph]
    moms = [mom(ids[k:k + 5], layout="sequence") for k in range(0, 60, 5)]
    ans = story_answer([ch("A", *moms[:6]), ch("B", *moms[6:])], unused=[{"id": c["id"], "reason": "surplus"} for c in clips])
    st = curate.make_story("trip", 2.0, ph, ask_with(ans), clips=clips)
    flat = [m for c in st["chapters"] for m in c["moments"]]
    pos = [i for i, m in enumerate(flat) if m.get("clips")]
    assert len(pos) >= 4 and pos[0] > 0 and pos[-1] < len(flat) - 1                                            # inside the story, not first, not last
    assert max(b - a for a, b in zip(pos, pos[1:])) <= max(3, len(flat) // 2) and [m["clips"][0] for m in flat if m.get("clips")] == sorted((m["clips"][0] for m in flat if m.get("clips")), key=lambda c: int(c[1:]))


def test_nothing_is_added_when_the_story_already_used_its_share_or_called_the_clips_something_else():
    clips = live_clips()
    ids = [a["id"] for a in clips]
    ph = live_photos()
    pid = [p["id"] for p in ph]
    many = [ch("A", *[mom(pid[k:k + 5], layout="sequence") for k in range(0, 40, 5)], *[mom(clips=[c]) for c in ("V1", "V2", "V3", "V5", "V7", "V9", "V11", "V13", "V14")])]
    st = curate.make_story("trip", 2.0, ph, ask_with(story_answer(many, unused=[{"id": c, "reason": "surplus"} for c in ids])), clips=clips)
    assert "clips_topped_up" not in st                                                                          # 9 clips of 6 to 9 s: over the share already
    few = ch("A", *[mom(pid[k:k + 5], layout="sequence") for k in range(0, 60, 5)], mom(clips=["V1"]))
    for reason in ("off-topic", "duplicate", "blurry", "not relevant"):
        st = curate.make_story("trip", 2.0, ph, ask_with(story_answer([few], unused=[{"id": c, "reason": reason} for c in ids[1:]])), clips=clips)
        assert st["clips"] == ["V1"] and "clips_topped_up" not in st                                            # a clip the story judged off-topic (or anything but surplus) stays out
    st = curate.make_story("trip", 2.0, ph, ask_with(story_answer([few])), clips=clips)                         # clips it did not mention at all are left alone too
    assert st["clips"] == ["V1"]


def test_no_clip_with_speech_comes_back_over_the_own_sound_cap():
    clips = live_clips()
    for a in clips:
        a["speech"] = "so remember to walk at least eighty paces from water" if a["id"] in ("V4", "V6", "V8", "V10", "V12", "V15") else ""   # 6 speech clips: 10 to 12 s each
    ans, _ = live_answer()
    st = curate.make_story("trip", 2.0, live_photos(), ask_with(ans), clips=clips)
    by = {a["id"]: a for a in clips}
    assert sum(CC.speech_seconds(by[c]) for c in st["clips"]) <= 48.0


def test_the_plan_step_gives_the_director_the_topped_up_clips_each_required_and_in_the_stories_order(plan_env, monkeypatch):
    clips = live_clips()
    ans, _ = live_answer()
    from tests.test_story_sees_moments_r251 import photos as p251
    out, item, plan, seen = _run(plan_env, "share-1", clips, 2.0, ans, n_photos=60, monkeypatch=monkeypatch)
    assert out["plot"]["legit"] is True and [x["id"] for x in seen["story_clips"]] == [x["id"] for x in clips]
    got = [x["id"] for x in seen["assets"]]
    assert len(got) >= 2 and all(x.get("chosen") for x in seen["assets"])
    assert MP.shown_ids(plan) == set(got)                                                                        # every clip the story ended with is in the video


# ======================================================================================== the quote tells the same truth
def test_the_quote_capacity_is_the_plan_steps_arithmetic_for_the_live_shape_and_for_22_clips_and_75_photos():
    clips = live_clips()
    c = pricing.capacity(2.0, 60, clips, presets=[1, 2, 3, 5])
    assert (c["fits_all"], c["clips_fit"], c["photos_fit"]) == (False, 6, 51) and c["would_leave_out"] == (60 - 51) + (15 - 6)                # was: clips_fit 6, photos_fit 47 (R254 live)
    st = curate.make_story("Tell the story of our trip", 2.0, live_photos(), ask_with(live_answer()[0]), clips=clips)
    by = {a["id"]: a for a in clips}
    assert abs(len(st["clips"]) - c["clips_fit"]) <= 2 and abs(len(curate.used_ids(st)) - c["photos_fit"]) <= 1   # what the plan step really did: 5 clips and 52 photos (the story's own choice is not predictable to the clip)
    big = [{"id": f"V{i}", "duration": 5.0 + (i * 3) % 9, "speech": "Look at that, come over here everybody, the view is amazing today" if i % 4 == 0 else "", "summary": f"scene {i}"} for i in range(1, 23)]
    rows = {m: pricing.capacity(m, 75, big, presets=[1, 2, 3, 5]) for m in (1, 2, 5)}
    assert [(r["fits_all"], r["clips_fit"], r["photos_fit"]) for r in rows.values()] == [(False, 4, 26), (False, 7, 52), (True, 22, 75)]
    assert rows[1]["suggested_minutes"] == 5 and rows[5]["suggested_minutes"] is None
    only = pricing.capacity(2.0, 0, big, presets=[1, 2, 3, 5])                                                    # clips only: the old rule (no story call), unchanged
    assert only["photos_fit"] == 0 and only["clips_fit"] == len(CC.decide(2.0, 0, big)["clip_ids"])
    assert pricing.capacity(1, 200, [], presets=[1, 2, 3, 5])["photos_fit"] == 51                                  # photos only: unchanged


def test_everything_fits_is_still_everything_and_the_share_never_exceeds_the_picture_seconds():
    few = live_clips()[:3]
    c = pricing.capacity(5.0, 20, few, presets=[1, 2, 3, 5])
    assert c["fits_all"] is True and c["clips_fit"] == 3 and c["photos_fit"] == 20
    for m in (0.5, 1, 2, 3, 5):
        d = CC.story_capacity(m, 75, live_clips())
        assert d["clip_share_s"] <= d["total_s"] and (d["fits_all"] or d["photos"] + sum(V.clip_screen_seconds(a) for a in live_clips()[: d["clips"]]) <= d["total_s"] + 12)


def test_which_clips_the_share_brought_back_is_logged_and_kept_in_story_ids(plan_env, monkeypatch, caplog):
    """R256 (stale-bad-hash branch, item 2): a check can tell the story's own choice from the share's: `STORY_CLIPS ... topped_up=3 topped_up_speech=3` and `story_ids.clips_topped_up {n, speech, ids}`."""
    import logging
    clips = live_clips()
    ans, _ = live_answer()
    with caplog.at_level(logging.WARNING):
        out, item, plan, seen = _run(plan_env, "share-2", clips, 2.0, ans, n_photos=60, monkeypatch=monkeypatch)
    line = [r.getMessage() for r in caplog.records if r.getMessage().startswith("STORY_CLIPS seen=")]
    assert len(line) == 1 and "topped_up=3 topped_up_speech=3" in line[0] and "chosen=5" in line[0]
    assert plan["story_ids"]["clips_topped_up"] == {"n": 3, "speech": 3, "ids": ["V4", "V6", "V8"]}
    ids = curate.story_ids({"chapters": [], "unused": [], "clips_topped_up": {"n": 1, "speech": 0, "ids": ["V9"]}})
    assert ids["clips_topped_up"] == {"n": 1, "speech": 0, "ids": ["V9"]} and "clips_topped_up" not in curate.story_ids({"chapters": [], "unused": []})
