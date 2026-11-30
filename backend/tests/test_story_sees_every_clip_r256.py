"""R256 (docs/STORY_SEES_EVERY_CLIP_2026-11-30.md): the story sees EVERY short clip; the story is one the length can narrate; the person's own sound is counted and capped; no research where it cannot help;
the true span of the trip is data and a wrong duration is corrected. Model-free: recorded story answers, the R254 plan JSONs (docs/media/r254), the R255 150-for-90 shape, the real QA digests.
"""
import copy
import json
import os
import types

import pytest

from common import understand as U, vidup as V
from engine import clip_capacity as CC, curate, length as length_mod, media_plan as MP, plan as plan_mod, research, researcher
from engine.v3 import director as v3, stages
from engine.v3.prompts import snippets
from engine.v3.prompts.assemble import beat_sheet_prompt
from tests.test_story_sees_moments_r251 import ask_with, ch, mom, photos, story_answer
from tests.test_digest_moments_r251 import all_assets, plain_assets
from tests.test_story_sees_moments_r251 import plan_env, _run  # noqa: F401  (the Plan step with the photo stage replaced by the real story code)

R254 = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "media", "r254")


# ----------------------------------------------------------------------------------------------- fixtures
DESCS = ["Airport announcement board with travellers waiting", "Plane window view of clouds over the coast", "Fish swimming in the aquarium tank", "Family at the aquarium looking at sharks",
         "Hiker on the Rainier trail talking about the view", "Mountain stream with rocks", "Canyon overlook at sunset with a wide valley", "Arches National Park red rock arch close up",
         "Road passing between tall rock cliffs", "Kids laughing in the car", "Wildflowers in a meadow near the lake", "Smoky Mountains cabin porch"]
DUR = [13.0, 5.0, 4.0, 7.0, 9.0, 3.0, 8.0, 6.0, 10.0, 2.2, 5.0, 6.0]
SAID = {0: "Attention passengers the flight to Seattle is now boarding at gate twelve please have your passes ready", 3: "Wow look at the size of that shark kids come see",
        4: "It is so beautiful up here we should have come earlier in the summer", 8: "Are we nearly there yet dad tell her to stop kicking my seat"}


def owner_clips(taken=True):
    """The shape of R254 case 1: 12 phone clips, four of them with speech (V1 an announcement of 13 s), one a flash of 2.2 s, three of them filmed on the first day."""
    out = []
    for i in range(12):
        a = {"id": f"V{i + 1}", "clip": f"{i + 1:032x}", "w": 1080, "h": 1920, "duration": DUR[i], "audio": True, "key": f"k{i}", "audio_key": f"a{i}", "lines": [], "summary": DESCS[i], "speech": SAID.get(i, "")}
        if taken:
            a["taken"] = f"2026-04-{11 + i // 4:02d}T{9 + i % 4 * 2:02d}:10:00"
        out.append(a)
    return out


def many_clips(n, speech_every=3, dated=True):
    out = []
    for i in range(1, n + 1):
        a = {"id": f"V{i}", "w": 1080, "h": 1920, "duration": 6.0 + (i * 7) % 14, "summary": f"Family walking along a mountain path with a lake and snow capped peaks behind them view{i} spot{i} bend{i}", "speech": "", "audio": True, "lines": []}   # (distinct enough not to be near-duplicates of each other)
        if dated:
            a["taken"] = f"2026-04-{11 + i // 20:02d}T{9 + i % 9:02d}:{(i * 7) % 60:02d}:00"
        if speech_every and i % speech_every == 0:
            a["speech"] = "Look at that view, the kids are loving it, we should come back here next summer for sure"
        out.append(a)
    return out


# ======================================================================================== item 1: the story sees every short clip
def test_the_story_is_shown_all_12_clips_of_the_owners_shape_it_was_shown_3():
    a = owner_clips()
    p = CC.decide_pool(1.0, 30, a)
    assert p["clip_ids"] == [x["id"] for x in a] and p["left_out"] == [] and p["clip_tokens"] < 600
    budget = min(p["clip_need_s"], max(CC.MIXED_CLIP_SHARE * p["pool_s"], p["pool_s"] - 30))
    old = CC._select_clips(a, budget, 1.0)                                  # what R254 measured: the pool rule picked a few by position
    assert len(old["clip_ids"]) <= 5 < len(p["clip_ids"]) and p["photo_pool"] is None                           # the photos keep their pool logic: all 30 are shown


def test_the_prompt_lists_every_clip_as_one_line_with_what_is_seen_what_is_said_the_length_and_the_time():
    a = owner_clips()
    sent = {}
    curate.make_story("Tell the story of our trip", 1.0, photos(30, True), ask_with(story_answer([ch("A", mom(["P1"]))]), sent), clips=a, pool_photos=None)
    lines = sent["user"].split("Short clips:\n")[1].split("\n\nReturn the JSON now.")[0].splitlines()
    assert len(lines) == 12
    for x, line in zip(a, lines):
        assert line.startswith(f"  {x['id']}: {x['summary']}") and f"{x['duration']:g} s clip, taken " in line
        assert (f'said: "{x["speech"]}"' in line) == bool(x["speech"])
    assert "clips with speech play whole with their own sound, at most about 24 seconds of them" in sent["user"] and "in at most 9 moments" in sent["user"]


@pytest.mark.parametrize("n,lo,hi,shown_all", [(22, 800, 1200, True), (100, 3600, 5100, True), (300, 7000, 8300, False)])
def test_token_numbers_for_22_100_and_300_clips_and_the_bound(n, lo, hi, shown_all):
    a = many_clips(n)
    p = CC.decide_pool(2.0, 60, a)
    text = curate.clip_catalogue_text([x for x in a if x["id"] in set(p["clip_ids"])])
    tokens = len(text) / 3.5
    assert lo <= tokens <= hi and (len(p["clip_ids"]) == n) is shown_all
    assert p["clip_tokens"] <= CC.STORY_CLIP_TOKENS and p == CC.decide_pool(2.0, 60, a)                         # bounded and deterministic
    if not shown_all:
        assert 100 <= len(p["clip_ids"]) < n and len(p["left_out"]) == n - len(p["clip_ids"]) and {x["reason"] for x in p["left_out"]} == {"not_shown"}


def test_beyond_the_token_budget_the_ranking_keeps_speech_and_drops_flashes_and_copies_wherever_they_are():
    a = many_clips(300, speech_every=0)
    for i in (5, 80, 150, 220, 290):                                        # flashes spread through the run
        a[i]["duration"] = 1.5
    for i in range(100, 140):                                               # forty near-identical clips in the middle
        a[i]["summary"] = "A red car drives along a long straight road at sunset"
    for i in (3, 77, 160, 240, 299):                                        # speech, anywhere
        a[i]["speech"] = "We made it to the top, look at the whole valley below us now"
    shown, left = CC.story_view(a, token_budget=5000)
    gone = {x["id"] for x in left}
    assert "V1" in shown and "V300" in shown                                # the first and the last stay
    assert all(a[i]["id"] in shown for i in (3, 77, 160, 240, 299))         # every clip with speech survived
    assert {a[i]["id"] for i in (5, 80, 150, 220, 290)} <= gone             # the flashes went
    copies = [x["id"] for x in a[101:140]]
    assert len([i for i in copies if i in gone]) >= 35                      # the later copies of the near-identical clips went
    idx = sorted(int(i[1:]) - 1 for i in gone)
    assert idx != list(range(idx[0], idx[0] + len(idx)))                   # not a block of the middle
    assert len(set(round(i / 30) for i in idx)) >= 8                        # and not only one stretch of the video: it is value, not position


def test_what_a_short_clip_is_worth_is_speech_a_description_a_usable_length_and_no_copies():
    base = {"id": "V1", "w": 1080, "h": 1920, "duration": 8.0, "summary": "kids on a swing at the park", "speech": ""}
    v = CC.clip_value
    assert v(base) == 0.65                                                  # 0.5 + a real description 0.10 + a usable length 0.05
    assert v({**base, "speech": "come on higher higher says the little girl"}) == 0.9                                  # people speak: +0.25
    assert v({**base, "speech": "hi"}) == 0.65                              # a word or two is not speech worth a whole clip
    assert v({**base, "duration": 2.0}) == 0.45 and v({**base, "w": 320, "h": 240}) == 0.55 and v(base, near_duplicate=True) == 0.35
    assert v({**base, "summary": "A short video clip (no description available)."}) == 0.55
    assert v({"id": "V9", "moment": {"score": 0.8, "src": 1, "start": 0.0, "end": 8.0}, "duration": 8.0, "summary": "x", "speech": "a b c d e f g"}) == 0.8                # a moment is worth its digest score
    vals = CC.values([base, {**base, "id": "V2"}, {**base, "id": "V3", "summary": "Kids on a swing at the park"}])
    assert vals == [0.65, 0.35, 0.35]                                       # the later copies carry the penalty, the first does not


def test_the_trim_after_the_story_chose_drops_the_lowest_value_clip_first_not_the_last_one():
    a = owner_clips(taken=False)
    by = {x["id"]: x for x in a}
    ms = [{"photos": [], "clips": [x["id"]], "layout": "clip", "role": "detail", "note": ""} for x in a[1:9]]      # V2..V9: V2 V3 V6 V7 V8 are silent, V4 V5 V9 speak
    kept = curate.trim_clips(ms, by, room_s=30.0)
    ids = [m["clips"][0] for m in kept]
    assert sum(V.clip_screen_seconds(by[i]) for i in ids) <= 30.0 and {"V4", "V5", "V9"} <= set(ids)                  # the voices stay
    assert "V10" not in ids
    uniform = plain_assets(8, 5.0)                                          # clips that are all worth the same: what it always was, the later ones go first
    by2 = {x["id"]: x for x in uniform}
    ms2 = [{"photos": [], "clips": [x["id"]], "layout": "clip", "role": "detail", "note": ""} for x in uniform]
    kept2 = [m["clips"][0] for m in curate.trim_clips(ms2, by2, room_s=25.0)]
    assert kept2 == ["V1", "V2", "V3", "V4", "V5"]


def test_the_story_choosing_too_much_own_sound_is_cut_to_the_cap_lowest_value_first_and_nothing_is_cut_in_a_word():
    a = owner_clips(taken=False)                                            # speech: V1 13 s, V4 7 s, V5 9 s, V9 10 s = 39 s; the cap of a 60 s video with photos is 24 s
    ans = story_answer([ch("A", mom(["P1"]), mom(clips=["V1"]), mom(["P2"]), mom(clips=["V4"]), mom(["P3"]), mom(clips=["V5"]), mom(["P4"]), mom(clips=["V9"]), mom(["P5"]))])
    st = curate.make_story("trip", 1.0, photos(5, False), ask_with(ans), clips=a, pool_photos=None)
    kept = st["clips"]
    spoken = [i for i in kept if i in {"V1", "V4", "V5", "V9"}]
    assert sum(V.clip_screen_seconds(next(x for x in a if x["id"] == i)) for i in spoken) <= 24.0 and len(spoken) == 2
    assert {u["id"] for u in st["clips_unused"]} >= {"V5", "V9"}            # equal value: the later ones went (V1 and V4 stay)


def test_the_plan_step_with_the_story_seeing_all_clips_the_chosen_ones_are_required_and_keep_their_place(plan_env, monkeypatch):
    a = owner_clips(taken=False)
    ans = story_answer([ch("A", mom(["P1"]), mom(clips=["V3"], note="fish"), mom(["P2", "P3"], layout="sequence"), mom(clips=["V8"], note="the arch"), mom(["P4", "P5", "P6"], layout="sequence"), mom(clips=["V11"], note="flowers"), mom(["P6"]))])
    out, item, plan, seen = _run(plan_env, "ev-1", a, 1.0, ans, monkeypatch=monkeypatch)
    assert out["plot"]["legit"] is True and [x["id"] for x in seen["story_clips"]] == [x["id"] for x in a]            # the story saw all 12
    assert [x["id"] for x in seen["assets"]] == ["V3", "V8", "V11"] and all(x.get("chosen") for x in seen["assets"])  # the director got what the story chose, each used once
    assert MP.shown_ids(plan) == {"V3", "V8", "V11"}
    order = [b["scene"]["props"]["user_clip"] for b in plan["beats"] if b["scene"]["props"].get("user_clip")]
    assert order == ["V3", "V8", "V11"]                                      # where the story put them (the rules do not move a clip the story chose)
    assert item["media_used"]["clips_used"] == 3 and item["media_used"]["total"] == 6 + 12                              # 6 photos + 12 clips: all counted
    from common import making
    v = making.used_view({**item, "status": "COMPLETE"}, "en")
    assert v["left_out"]["count"] == 9 and "Your video uses 9 of your 18" in v["left_out_line"]


def test_when_the_story_gave_no_usable_answer_the_engine_cuts_the_candidates_to_the_length_by_value(plan_env, monkeypatch):
    a = owner_clips(taken=False)
    out, item, plan, seen = _run(plan_env, "ev-2", a, 1.0, "not json", monkeypatch=monkeypatch)
    cap = CC.decide(1.0, 6, a)
    assert out["plot"]["legit"] is True and [x["id"] for x in seen["assets"]] == cap["clip_ids"] and len(cap["clip_ids"]) < 12 and not any(x.get("chosen") for x in seen["assets"])
    assert sum(CC.speech_seconds(x) for x in a if x["id"] in cap["clip_ids"]) <= cap["own_sound_cap_s"]


def test_clips_only_the_directors_candidates_are_chosen_by_value_not_by_position():
    a = owner_clips(taken=False)
    d = CC.decide(1.0, 0, a)                                                 # 51 s of pictures for 12 clips that need 76.5 s
    assert d["fits_all"] is False and d["own_sound_cap_s"] == 33.0
    kept = set(d["clip_ids"])
    assert "V1" in kept and "V12" in kept and {"V4", "V5"} <= kept          # first, last and the voices
    assert "V10" not in kept                                                 # the 2.2 s flash goes
    assert sum(CC.speech_seconds(x) for x in a if x["id"] in kept) <= 33.0 and {x["reason"] for x in d["left_out"] if x["id"] == "V9"} == {"own_sound"}
    u = plain_assets(22, 15.0)                                               # clips that are all alike: the old even spread, unchanged (R243)
    assert CC.decide(0.5, 0, u)["clip_ids"] == ["V1", "V8", "V15", "V22"]


# ======================================================================================== item 2: a story the length can narrate
def test_the_moments_a_length_can_narrate_1_2_3_and_5_minutes_with_84_photos():
    rows = {m: (curate.max_used(m), plan_mod.moment_capacity(m), plan_mod.expected_words(m, plan_mod.moment_capacity(m))) for m in (1, 2, 3, 5)}
    assert rows == {1: (51, 9, 109), 2: (102, 19, 230), 3: (153, 29, 351), 5: (255, 49, 593)}
    assert all(round(w / n, 1) == 12.1 for _, n, w in rows.values())         # every moment gets about 12 words, the photo-beat rule's own floor
    assert plan_mod.expected_words(1.0, 17) == 90 and plan_mod.moment_capacity(1.0) == 9                     # the failed video: 17 moments left 90 words
    assert plan_mod.moment_capacity(1.0, silent_s=13.0) == 6 and plan_mod.moment_capacity(0.1) == 3          # the person's own sound takes room too; never under 3


def test_the_capacity_line_says_the_bound_only_when_the_items_could_make_more_moments_than_that():
    def line(minutes, n):
        sent = {}
        curate.make_story("trip", minutes, photos(n, False), ask_with(story_answer([ch("A", mom(["P1"]))]), sent), cap=curate.max_used(minutes))
        return sent["user"].splitlines()[1]
    assert line(1.0, 84) == "Video length: 1 minutes (about 51 photos fit, in at most 9 moments)."
    assert line(2.0, 84) == "Video length: 2 minutes (about 102 photos fit, in at most 19 moments)."
    assert line(3.0, 84) == "Video length: 3 minutes (about 153 photos fit, in at most 29 moments)."
    assert line(5.0, 84) == "Video length: 5 minutes (about 255 photos fit, in at most 49 moments)."
    assert line(1.0, 8) == "Video length: 1 minutes (about 51 photos fit)."                   # 8 photos make at most 8 moments, under the 9 a minute can narrate: the line is what it always was
    assert line(5.0, 40) == "Video length: 5 minutes (about 255 photos fit)."


def _answer_17(n_photos, per=5, n=17, dated=False):
    ph = photos(n_photos, dated)
    ids = [p["id"] for p in ph]
    moms = [mom(ids[k * per:(k + 1) * per], layout="single" if per == 1 else "sequence", role="opening" if k == 0 else "closing" if k == n - 1 else "detail", note=f"m{k}") for k in range(n)]
    return ph, story_answer([ch("A", *moms[: n // 2]), ch("B", *moms[n // 2:])])


def test_17_moments_for_a_minute_are_merged_to_the_9_the_length_can_hold_and_no_photo_vanishes_that_fits():
    ph, ans = _answer_17(84)
    st = curate.make_story("trip", 1.0, ph, ask_with(ans))
    flat = [m for c in st["chapters"] for m in c["moments"]]
    used = [i for m in flat for i in m["photos"]]
    assert len(flat) == 9 and len(used) == 51 == len(set(used)) and st["moments_bound"]["limit"] == 9 and st["moments_bound"]["before"] > 9 and st["moments_bound"]["merged"] >= 1
    assert all(1 <= len(m["photos"]) <= curate.MAX_PER_MOMENT for m in flat)
    assert flat[0]["role"] == "opening" and flat[-1]["role"] == "closing"                               # the protected moments keep their roles
    words = plan_mod.expected_words(1.0, len(flat))
    assert words >= 100 and words / len(flat) >= 11                                                    # the script stage starts from a feasible story: 12 words a moment, not 5


def test_merging_only_joins_neighbours_of_the_same_day_and_a_story_of_many_days_loses_its_least_valuable_moments():
    ph, ans = _answer_17(84, dated=True)                                                                # photos() dates them over 15 days: more days than the 9 moments of a minute
    st = curate.make_story("trip", 1.0, ph, ask_with(ans))
    flat = [m for c in st["chapters"] for m in c["moments"]]
    by = {p["id"]: p for p in ph}
    assert 9 <= len(flat) <= 11 and st["moments_bound"]["after"] == len(flat)
    for m in flat:
        assert len({by[i]["taken"][:10] for i in m["photos"]}) == 1                                    # a moment never mixes days
    assert flat[0]["role"] == "opening" and flat[-1]["role"] == "closing"
    two = curate.make_story("trip", 2.0, *(lambda p, a: (p, ask_with(a)))(*_answer_17(84, dated=False)))
    assert sum(len(c["moments"]) for c in two["chapters"]) <= 19


def test_a_moment_is_left_out_only_when_nothing_can_join_and_the_story_is_over_by_more_than_15_percent():
    ph = [{"id": f"P{i}", "caption": f"day {i}", "place": "", "subject": "landscape", "people": False, "quality": "good", "similar": [], "taken": f"2026-04-{i:02d}T10:00:00"} for i in range(1, 18)]   # one photo a day for 17 days
    ans = story_answer([ch("Days", *[mom([f"P{i}"], role="opening" if i == 1 else "closing" if i == 17 else "detail", note=f"d{i}") for i in range(1, 18)])])
    st = curate.make_story("trip", 1.0, ph, ask_with(ans), cap=51)
    flat = [m for c in st["chapters"] for m in c["moments"]]
    assert st["moments_bound"] == {"merged": 0, "dropped": len(ph) - len(flat), "before": 17, "after": len(flat), "limit": 9} and len(flat) == 11       # 17 days cannot join; 11 = the limit of 9 + 15 %
    assert flat[0]["photos"] == ["P1"] and flat[-1]["photos"] == ["P17"]                                         # the first and the last moment stay
    assert {u["id"] for u in st["unused"]} == {f"P{i}" for i in range(1, 18)} - {m["photos"][0] for m in flat}   # what was left out is in `unused`, nothing vanished
    five = curate.make_story("trip", 2.0, ph, ask_with(ans), cap=102)                                             # 17 moments are under the limit of 19 for 2 minutes
    assert "moments_bound" not in five


def test_a_story_that_fits_is_untouched_and_the_mechanical_story_is_bounded_too():
    ph, ans = _answer_17(84, per=3, n=6)
    st = curate.make_story("trip", 2.0, ph, ask_with(ans))
    assert "moments_bound" not in st and sum(len(c["moments"]) for c in st["chapters"]) <= 19
    fb = curate.make_story("trip", 1.0, photos(84, False), ask_with("not json"))                        # no usable story: the mechanical grouping, collages of up to nine
    n = sum(len(c["moments"]) for c in fb["chapters"])
    assert n <= 9 and sum(len(m["photos"]) for c in fb["chapters"] for m in c["moments"]) == 51


def test_the_length_line_shares_the_words_over_the_moments_it_has():
    one = snippets.length_snippet(1.0, 9, "en")
    assert "about 109" in one and "of roughly 12 words each" in one
    seventeen = snippets.length_snippet(1.0, 17, "en")
    assert "about 90" in seventeen and "of roughly 6 words each" in seventeen                           # (before: "roughly 20 words each" for 17 moments sharing 90)
    plain = snippets.length_snippet(3.0, 0, "en")
    assert "words each" in plain and snippets.length_snippet(3.0, 0, "en", 0.0, 0) == plain
    assert snippets.length_snippet(1.0, 0, "en").endswith("a shorter script makes a shorter video.") and "6 to 8 beats of roughly 21 words each" in snippets.length_snippet(1.0, 0, "en")   # no pictures of the person's: the old rule and number


# ======================================================================================== item 3: the person's own sound is counted before the script is written
def _fixture(case):
    p = json.load(open(os.path.join(R254, f"case{case}_plan.json"), encoding="utf-8"))
    beats = p["beats"]
    return beats, [b for b in beats if b.get("silent") and (b.get("scene") or {}).get("props", {}).get("user_clip")]


def _length(minutes, slots, silent_s, silent_n, factor=1.0):
    words = plan_mod.expected_words(minutes, slots, "en", silent_s, silent_n)
    nar = max(1, plan_mod.expected_beats(minutes, slots) - silent_n)
    frame = plan_mod.photo_frame_s(minutes) if slots else 0.0
    return words, round(frame + silent_s + nar * plan_mod.BEAT_OVERHEAD_S + words * factor / plan_mod.SPOKEN_WORDS_PER_S, 1)


def test_the_three_r254_fixtures_finish_within_10_percent_when_the_whole_clip_is_counted_before_the_script():
    b1, holds1 = _fixture(1)                                                # 1 minute, 30 photos + 12 clips: V1, an announcement, plays whole for 13.03 s
    s1, n1 = sum(b["hold"] for b in holds1), len(holds1)
    assert (round(s1, 2), n1, len(b1)) == (13.03, 1, 16)
    w, est = _length(1.0, len(b1), 0.0, 0)
    assert est + s1 > 1.10 * 60                                             # what the writer was asked: 93 words and the clip on top: about 73 s (the live video was 75.9 s: +26 %)
    w, est = _length(1.0, len(b1), s1, n1)
    assert w == 64 and est <= 1.10 * 60 and _length(1.0, len(b1), s1, n1, 1.05)[1] <= 1.10 * 60            # asked 64 words: about 60 s, 61 s with a writer 5 % over
    b2, holds2 = _fixture(2)                                                # the cartoon: no own sound, nothing changes
    assert holds2 == [] and _length(1.0, len(b2), 0.0, 0)[1] <= 1.10 * 60 and plan_mod.expected_words(1.0, len(b2), "en", 0.0, 0) == plan_mod.expected_words(1.0, len(b2), "en")
    b3, holds3 = _fixture(3)                                                # 2 minutes of one broadcast, no photos: nine moments played whole for 79.5 s
    s3, n3 = sum(b["hold"] for b in holds3), len(holds3)
    assert (round(s3, 1), n3) == (79.5, 9)
    assert _length(2.0, 0, 0.0, 0)[1] + s3 > 1.10 * 120                      # asked 260 words on top of 79.5 s of voices: about 199 s
    cap = CC.own_sound_cap_s(2.0, False)
    assert cap == 66.0 and s3 > cap                                          # the cap makes the director leave one moment out (below)
    w, est = _length(2.0, 0, cap, 8)
    assert est <= 1.10 * 120 and _length(2.0, 0, cap, 8, 1.05)[1] <= 1.10 * 120


def test_own_sound_counts_the_short_clips_and_the_moments_the_story_chose_and_never_more_than_the_cap():
    a = owner_clips(taken=False)
    assert CC.own_sound(a, 1.0, True) == (24.0, 2)                           # 39 s of voices in four clips, capped at 40 % of the minute
    one = [x for x in a if x["id"] == "V1"]
    assert CC.own_sound(one, 1.0, True) == (13.0, 1)
    assert CC.own_sound([x for x in a if not x["speech"]], 1.0, True) == (0.0, 0)
    assert CC.own_sound([], 1.0, True) == (0.0, 0)
    ms = all_assets(docs=[json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "docs", "fixtures", "digest_live", "talk.json")))["digest"]])
    chosen = [{**ms[1], "chosen": True}, {**ms[2], "chosen": True}]
    secs, n = CC.own_sound(chosen, 2.0, True)
    assert n == 2 and secs == sum(CC.speech_seconds(x) for x in chosen)
    cand = CC.own_sound(ms, 2.0, False)                                      # candidates nobody chose yet: counted at what is expected, never over the cap
    assert cand[0] <= CC.own_sound_cap_s(2.0, False) and cand[1] >= 1


def test_the_run_gives_the_length_checks_the_own_sound_so_the_writer_is_asked_for_fewer_words():
    clips = [{**x, "chosen": False} for x in owner_clips(taken=False)[:1]]    # V1: 13 s of announcement
    run = stages.Run(calls=stages.Calls(lambda *a, **k: None, stages.Ledger()), case=__import__("engine.v3.prompts", fromlist=["Case"]).Case(look="real", language="en"), language="en", minutes=1.0,
                     photos=[{"id": f"P{i}"} for i in range(1, 10)], video_assets=clips, own=True)
    assert run.own_sound == (13.0, 1) and run.silent_s == 13.0 and run.silent_beats == 1
    assert run.own_sound_for(0.5) == (6.5, 0)
    pr = beat_sheet_prompt("trip", "", 1.0, run.case, photos=[{"id": f"P{i}", "caption": "c"} for i in range(1, 10)], video_assets=clips)
    assert "about 80" in pr.user and f"about {plan_mod.expected_words(1.0, 9)}" not in pr.user                  # 80 words, not the 109 of a video with no voices in it
    photos_only = beat_sheet_prompt("trip", "", 1.0, run.case, photos=[{"id": f"P{i}", "caption": "c"} for i in range(1, 10)])
    assert "about 109" in photos_only.user and "of roughly 12 words each" in photos_only.user


def test_the_director_leaves_the_lowest_value_moments_out_when_the_finished_plan_plays_more_own_sound_than_the_cap():
    beats, holds = _fixture(3)                                              # R254 case 3: nine moments, 79.5 s of own voices in 120 s
    assets = []
    for k, b in enumerate(holds):
        cid = b["scene"]["props"]["user_clip"]
        assets.append({"id": cid, "w": 1280, "h": 720, "duration": b["hold"], "summary": f"moment {k}", "speech": "the crew is talking about the launch procedure now", "audio": True, "lines": [],
                       "moment": {"src": 1, "m": f"m{k}", "start": 10.0 * k, "end": 10.0 * k + b["hold"], "score": 0.5 + 0.04 * k, "speech": True}})
    plan = {"beats": copy.deepcopy(beats)}
    n0 = len(plan["beats"])
    warns = MP.cap_own_sound(plan, assets, 66.0)
    left = [w for w in warns if w.startswith("own sound")]
    assert [w.split()[3] for w in left] == ["V1", "V2"] and len(plan["beats"]) == n0 - 2                # the two lowest scores went (V1 0.50, V2 0.54): 79.5 s - 15.3 s = 64.2 s
    kept = [b for b in plan["beats"] if b.get("silent") and b["scene"]["props"].get("user_clip")]
    s_kept = sum(b["hold"] for b in kept)
    assert s_kept <= 66.0 and len(kept) == 7
    assert MP.cap_own_sound(plan, assets, 66.0) == []                                                   # idempotent
    w, est = _length(2.0, 0, s_kept, len(kept))
    assert est <= 1.10 * 120 and _length(2.0, 0, s_kept, len(kept), 1.05)[1] <= 1.10 * 120              # and the script is asked for what is left: 120 s
    one = {"beats": copy.deepcopy(beats)}
    assert len(MP.cap_own_sound(one, assets, 1.0)) == len(holds) - 1                                    # the last shown moment of a video is never removed, whatever the cap
    shorts = [{k: v for k, v in x.items() if k != "moment"} for x in assets]
    assert MP.cap_own_sound({"beats": copy.deepcopy(beats)}, shorts, 10.0) == []                         # a short clip is never removed (each is used once)


def test_a_long_videos_offer_is_not_cut_by_the_cap_only_the_short_clips_are():
    a = all_assets(docs=[json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "docs", "fixtures", "digest_live", "talk.json")))["digest"]])
    d = CC.decide(2.0, 0, a)
    assert d["left_out"] == [] or all(x["reason"] != "own_sound" for x in d["left_out"])               # the producer chooses among them; the plan is capped after


# ======================================================================================== item 4: research where it can help
@pytest.mark.parametrize("prompt,own,expect", [("Tell the story of our trip", True, "personal_story"), ("Summarize this broadcast", True, "personal_story"), ("Our trip to Switzerland in 2026", True, "personal_story"),
                                               ("Mi viaje a Suiza con la familia", True, "personal_story"), ("Explain how the Eiffel Tower was built, with my photos", True, ""),
                                               ("A guide to the best time to visit Kyoto, with my photos", True, ""), ("How does a rocket work", False, ""), ("Tell the story of our trip", False, "")])
def test_the_research_rule(prompt, own, expect):
    assert researcher.skip_reason(prompt, own=own) == expect


def test_own_media_only_never_researches_whatever_the_request_says():
    assert researcher.skip_reason("Explain the history of Rome", own=True, own_media_only=True) == "own_media_only"
    assert researcher.skip_reason("Explain the history of Rome", own=False, own_media_only=True) == "own_media_only"


def _direct(prompt, assets, photos_=None, options=None, minutes=1.0):
    from tests.test_clip_led_planning import _recorded, _words
    from tests.v3_fake import Fake
    calls = []
    line = "Mattia en la noria, mirando las luces de todo el parque desde muy alto, con la ciudad brillando a lo lejos y una sonrisa enorme."
    fx = _recorded([{"narration": _words(2, line), "scene_type": "kinetic_text", "intent": "title"}, {"narration": line, "scene_type": "clip", "intent": "the wheel", "media": ["V1"]},
                    {"narration": line, "scene_type": "kinetic_text", "intent": "close"}], [{"scene_type": "kinetic_text", "props": {"text": "Winter Wonderland", "emphasis": "Winter"}}, {"scene_type": "clip", "props": {"clip_query": "wheel", "alt": "wheel"}},
                                                                                           {"scene_type": "kinetic_text", "props": {"text": "Hasta pronto", "emphasis": "Hasta"}}])

    def research_web(*a, **k):
        calls.append("web")
        return types.SimpleNamespace(sources=[], searches=0, reads=0, iterations=0, seconds=0.0, cost_usd=0.0, error="", notes="")

    class Provider:
        pass
    asked = []
    r = None
    with pytest.MonkeyPatch.context() as m:
        m.setattr(research, "gather_notes", lambda *a, **k: ("thin", []))
        m.setattr(researcher, "research_web", research_web)
        r = v3.direct(prompt, minutes=minutes, language="en", today="2026-11-30", chat=Fake(fx), ask_small=lambda s, u, n=120: '{"mode":"web"}', ask_big=lambda s, u, **k: "{}", web_provider=Provider(),
                      ask_tools=lambda *a, **k: (asked.append(1), ([], "end", {}))[1], video_assets=assets, photos=photos_, options={"aspect": "9:16", **(options or {})})
    return r, calls, asked


CLIP = [{"id": "V1", "clip": "a" * 32, "w": 1080, "h": 1920, "duration": 4.5, "audio": False, "key": "k1", "audio_key": None, "lines": ["a wheel"], "summary": "A Ferris wheel at night.", "speech": ""}]


def test_a_personal_story_with_own_media_makes_no_research_decision_and_no_web_call():
    r, calls, asked = _direct("Our trip to the winter fair in 2026, the best time to visit", copy.deepcopy(CLIP), options={"own_media_only": True})   # a year AND a practical cue: still no research, own media only
    assert r["legit"] and calls == [] and asked == [] and r["research"]["research_skipped"] == "own_media_only" and "decided" not in r["research"]
    r, calls, asked = _direct("Tell the story of our evening at the fair in 2026", copy.deepcopy(CLIP))
    assert r["legit"] and calls == [] and r["research"]["research_skipped"] == "personal_story" and "decided" not in r["research"]


def test_a_topic_video_that_shows_a_few_photos_keeps_its_research_as_before():
    r, calls, asked = _direct("Explain how the new 2026 Ferris wheel works, with my clip", copy.deepcopy(CLIP))
    assert r["legit"] and calls == ["web"] and "research_skipped" not in r["research"] and r["research"]["decided"] == "web"


# ======================================================================================== item 5: the true span, and a wrong duration
def test_the_span_of_the_trip_counts_photos_and_videos_and_trusts_only_dated_media():
    ph = photos(30, True)
    clips = owner_clips()
    s = curate.capture_span(ph, clips)
    assert s["span_days"] == 6 and s["days_with"] == 6 and str(s["first"]) == "2026-04-11" and str(s["last"]) == "2026-04-16"
    assert curate.capture_span(photos(30, False), None) is None and curate.capture_span(photos(30, False), owner_clips(taken=False)) is None
    assert curate.trip_summary(photos(30, True)) == curate.trip_summary(photos(30, True), None)           # photos only: the line is what it was
    assert "6 days, 6 with photos or videos" in curate.trip_summary(ph, clips)


SPAN = {"span_days": 6, "days_with": 6}


@pytest.mark.parametrize("text,fixed,n", [("Eleven days, four landscapes.", "Six days, four landscapes.", 1), ("We spent eleven days exploring the Smokies.", "We spent six days exploring the Smokies.", 1),
                                          ("A 11-day road trip.", "A 6-day road trip.", 1), ("In 2 weeks we saw it all.", "In 6 days we saw it all.", 1), ("Pasamos once días recorriendo la costa.", "Pasamos seis días recorriendo la costa.", 1),
                                          ("After three days of rain we left.", "After three days of rain we left.", 0), ("Six days, four landscapes.", "Six days, four landscapes.", 0),
                                          ("Seven days of mountains.", "Seven days of mountains.", 0), ("Five nights in the mountains.", "Five nights in the mountains.", 0)])
def test_a_wrong_duration_is_found_and_corrected_in_the_same_style(text, fixed, n):
    assert len(curate.duration_claims(text, SPAN)) == n and curate.fix_duration_claims(text, SPAN) == (fixed, n)


def test_the_beat_sheet_check_names_the_beat_and_the_stage_corrects_what_the_repair_did_not_remove(caplog):
    from tests.test_r255_lost_photos_and_length import photo_run, sheet_of
    phs = [{"id": f"P{i}", "key": f"k{i}", "w": 1600, "h": 1200, "orientation": "landscape", "caption": f"photo {i}", "taken": f"2026-04-{11 + (i - 1) // 3:02d}T10:00:00"} for i in range(1, 19)]   # 6 days
    run = photo_run(lambda *a, **k: None, n=18, minutes=2.0)
    run.photos = phs
    beats = [{"narration": "Eleven days, four landscapes, one family on the road together.", "scene_type": "image", "intent": "open", "media": ["P1"]},
             {"narration": "The valley opened up in front of us and we just stood there.", "scene_type": "image", "intent": "valley", "media": ["P2"]}]
    problems = stages.sheet_problems(run, stages.Unit(minutes=2.0), {**sheet_of(beats), "beats": beats})
    dur = [p for p in problems if "Eleven days" in p["error"]]
    assert len(dur) == 1 and dur[0]["beat"] == 1 and dur[0]["hard"] is False and "span 6 days (11 Apr to 16 Apr" in dur[0]["error"]
    ok = [{**beats[0], "narration": "Six days, four landscapes, one family on the road together."}, beats[1]]
    assert not [p for p in stages.sheet_problems(run, stages.Unit(minutes=2.0), {**sheet_of(ok), "beats": ok}) if "span" in p["error"]]


def test_the_writer_is_given_the_true_span_as_data_and_a_photos_only_story_prompt_is_otherwise_unchanged():
    ph = [{"id": f"P{i}", "caption": "c", "taken": f"2026-04-{11 + (i - 1) // 3:02d}T10:00:00", "orientation": "landscape"} for i in range(1, 19)]
    story = {"story": "A trip.", "voice": "first_person", "chapters": [{"title": "A", "summary": "", "moments": [{"photos": ["P1"], "layout": "single", "role": "opening", "note": "n"}]}], "unused": []}
    span = curate.capture_span(ph)
    with_span = snippets.photos_snippet(ph, story, 2.0, span)
    without = snippets.photos_snippet(ph, story, 2.0)
    line = "WHEN (from the dates of the person's own photos and videos): 11 Apr 2026 to 16 Apr 2026, 6 days in all (6 with something)."
    assert line in with_span and with_span.replace(line + "\n", "") == without
