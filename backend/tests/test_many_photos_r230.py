"""R230 (docs/MANY_PHOTOS_2026-11-29.md): up to 500 photos in one video (R241: 300 before). What is checked here WITHOUT a model: the limits agree with each other, the engine's deterministic stages
(prepare in chunks, contact sheets, the story's reconcile and its mechanical fallback) behave with 200 and 300 photos, the story call's room follows the count, and the launcher-side
fan-out (uploads, HEADs, copies) is correct. Nothing here calls a paid service."""
import json
import threading

import pytest

from common import fanout, photo_ids, usage
from engine import curate, format_options, usermedia
from tests.test_curate import FakeVision, jpeg, photos_of, story_json


def test_every_limit_that_follows_the_technical_maximum_agrees():
    assert photo_ids.MAX_PHOTOS == format_options.MAX_PHOTOS == usermedia.MAX_PHOTOS == 500
    assert usermedia.PHOTO_ID_RE.match("P500")                        # three digits: the cleaned copies P1..P500 and the contact-sheet numbers


# ----------------------------------------------------------------------------- the engine with 200 and 300 photos (fake model answers)
def _curate(n, minutes, text_answer):
    ph = photos_of(n)
    vision, asked = FakeVision(), []

    def ask_text(system, user):
        asked.append((system, user))
        return text_answer(ph)
    flagged, story = curate.curate(ph, [jpeg(size=(320, 240)) for _ in ph], "Our trip to Wengen, Switzerland. Presented by Mattia", minutes, ask_vision=vision, ask_text=ask_text)
    return ph, vision, asked, flagged, story


def test_200_photos_in_3_minutes_the_best_153_are_used_and_each_photo_is_placed_once():
    ph, vision, asked, flagged, story = _curate(200, 3, lambda p: story_json(p, per=4))
    used = curate.used_ids(story)
    assert vision.calls == 20 and vision.images == 20 and len(asked) == 1 and flagged == []   # 200 photos = 20 contact sheets, one text call
    assert curate.max_used(3) == 153 and len(used) == 153 == len(set(used))                      # 3 minutes carry 153 photos: the rest is surplus, said so
    assert len(story["unused"]) == 47 and {u["reason"] for u in story["unused"]} <= {"surplus", "duplicate"}
    assert "P1" in used and "P200" in used                                                        # the first and the last stay
    assert set(used) | {u["id"] for u in story["unused"]} == {p["id"] for p in ph} and not set(used) & {u["id"] for u in story["unused"]}
    assert curate.pace(curate.max_used(3), 200)[0] == "dense"
    again = _curate(200, 3, lambda p: story_json(p, per=4))[4]
    assert curate.used_ids(again) == used                                                         # deterministic: the same answer in, the same story out


def test_300_photos_in_5_minutes_fit_when_the_length_allows_it():
    ph, vision, asked, flagged, story = _curate(300, 5, lambda p: story_json(p, per=5))
    assert curate.max_used(5) == 255 and len(curate.used_ids(story)) == 255 and vision.calls == 30
    ph8, *_, story8 = _curate(300, 8, lambda p: story_json(p, per=5))
    assert len(curate.used_ids(story8)) == 300 and story8["unused"] == []                        # 8 minutes carry 408: all 300 are used
    assert curate.minutes_for(300) == pytest.approx(5.88, abs=0.01)


def test_a_story_answer_that_was_cut_off_falls_back_to_a_mechanical_grouping_that_still_uses_the_capacity():
    cut = lambda p: story_json(p, per=3)[:4000]                                                   # what a too small output limit leaves: invalid JSON
    ph, vision, asked, flagged, story = _curate(300, 3, cut)
    used = curate.used_ids(story)
    assert len(used) == 153 == len(set(used)) and story["chapters"] and all(m["photos"] for m in curate.moments(story))
    assert max(len(m["photos"]) for m in curate.moments(story)) <= 6 and len(story["unused"]) == 147


def test_the_story_call_stays_bounded_in_size_and_its_room_follows_the_count():
    ph = photos_of(300)
    for p in ph:
        p.update({"caption": "family walking along a mountain path near the village", "place": "Wengen", "subject": "landscape", "people": True, "quality": "good", "similar": [],
                  "taken": f"2026-07-1{p['id'][1:][-1]}T10:{int(p['id'][1:]) % 60:02d}:00", "where": "Wengen, Switzerland"})
    system = curate.story_system(3, curate.max_used(3), True, 300)
    user = f"x\n\nPhotos:\n{curate._catalogue_text(ph)}"
    tokens_in = (len(system) + len(user)) / 3.6
    assert tokens_in < 25_000, tokens_in                                                          # 300 fully described photos: well inside any model's window
    assert [curate.story_max_tokens(n) for n in (1, 60, 100, 200, 300, 500)] == [4500, 4500, 6900, 12900, 18900, 30900]
    assert curate.story_max_tokens(10_000) == curate.STORY_TOKENS_MAX


def test_contact_sheets_number_photos_up_to_300():
    sheets = curate.make_sheets(photos_of(300), [jpeg(size=(80, 60)) for _ in range(300)])
    assert len(sheets) == 30 and sheets[-1][0][-1] == "P300" and all(len(ids) == 10 for ids, _ in sheets)


# ----------------------------------------------------------------------------- prepare: memory is bounded and the numbering is kept
def test_prepare_holds_only_one_chunk_of_cleaned_copies_and_numbers_in_the_order_given():
    n = usermedia.PREPARE_CHUNK * 3 + 7
    ids = [f"{i:016x}" for i in range(n)]
    lock, held, peak, store = threading.Lock(), [0], [0], {}

    def get(key):
        with lock:
            held[0] += 1
            peak[0] = max(peak[0], held[0])
        return jpeg((int(key.split("/")[-1][:-4], 16) * 3 % 255, 90, 90), (700, 500))

    def put(k, b):
        store[k] = b
        with lock:
            held[0] -= 1
    photos, thumbs, skipped = usermedia.prepare("vid", "u", ids, get=get, put=put, delete=lambda k: None, asset_prefix="a/")
    assert len(photos) == n and not skipped and [p["id"] for p in photos] == [f"P{i}" for i in range(1, n + 1)] and [p["src"] for p in photos] == ids
    assert peak[0] <= usermedia.PREPARE_CHUNK, peak                                              # never more than one chunk waiting to be stored (it was: all of them)
    assert set(store) == {f"a/user_P{i}.jpg" for i in range(1, n + 1)}


# ----------------------------------------------------------------------------- the fan-out helper and the batch quota
def test_fanout_keeps_the_order_raises_the_first_error_after_every_call_and_runs_short_lists_in_place():
    assert fanout.run(lambda x: x * 2, range(300)) == [x * 2 for x in range(300)]
    done = []

    def boom(x):
        done.append(x)
        if x == 5:
            raise ValueError("five")
        return x
    with pytest.raises(ValueError):
        fanout.run(boom, range(40))
    assert len(done) == 40                                                                        # the others finished before the error came out
    main = threading.get_ident()
    assert fanout.run(lambda x: threading.get_ident() == main, [1, 2]) == [True, True]


def test_the_daily_upload_quota_takes_a_whole_batch_or_nothing(aws):
    assert usage.consume("q:u", limit=10, n=6) == 6
    with pytest.raises(usage.QuotaExceeded):
        usage.consume("q:u", limit=10, n=5)                                                       # 6 + 5 > 10: nothing taken
    assert usage.consume("q:u", limit=10, n=4) == 10                                              # the 4 that fit
    with pytest.raises(usage.QuotaExceeded):
        usage.consume("q:u", limit=10)
    with pytest.raises(usage.QuotaExceeded):
        usage.consume("q:big", limit=3, n=4)                                                      # a batch larger than the whole day's limit is never accepted, even the first time


def test_300_upload_slots_are_one_request_with_one_quota_write_and_a_longer_expiry(bucket, monkeypatch):
    import uploads_api
    from tests.test_photos import _ev
    out = uploads_api.handler(_ev(500), None)
    body = json.loads(out["body"])
    assert out["statusCode"] == 200 and len(body["uploads"]) == 500 and len({u["id"] for u in body["uploads"]}) == 500 and 900 < body["expires_in"] <= 3600
    assert json.loads(uploads_api.handler(_ev(1), None)["body"])["expires_in"] == 908
    assert uploads_api.DAILY_PHOTOS >= 2500                                                       # five 500-item videos in one day
    monkeypatch.setattr(uploads_api, "DAILY_PHOTOS", 350)
    assert uploads_api.handler(_ev(60), None)["statusCode"] == 429                                # 501 so far + 60 > 350: refused as a whole


from tests.test_photos import bucket  # noqa: E402,F401  (the fixture)


# ======================================================================== photos AND videos are one total (owner, 29 Nov: "it can be any number")
def test_long_video_jobs_follow_the_same_total_and_an_unlimited_account_has_only_the_backstop(plans_on):
    from common import lv_plan
    assert [lv_plan.max_videos(p) for p in ("free", "pro", "max")] == [30, 200, 500] and lv_plan.max_videos("free", True) == 500 and lv_plan.MAX_VIDEOS == 500
    plans.set_config({**OPEN, "photos_per_video_free": 12, "photos_per_video_max": 40})                  # the same runtime knobs as photos
    assert [lv_plan.max_videos(p) for p in ("free", "pro", "max")] == [12, 200, 40] and lv_plan.max_videos("max", True) == 500
    i = lv_plan.info("free", False)
    assert i["max_videos"] == 12 and lv_plan.info("free", True)["max_videos"] == 500
    c = lv_plan.capabilities("free", False)
    assert c["max_videos"] == 12 and c["plans"]["max"]["max_videos"] == 40 and c["max_job_minutes"] == 600.0


def test_the_launcher_refuses_a_job_over_the_plans_total_before_charging(plans_on):
    from common import lv_credits, wallet
    plans.set_config({**OPEN, "photos_per_video_free": 3})
    wallet.grant_paid("u-lv", 30, "ref-lv")
    vids = [{"video_id": f"v{k}", "minutes": 4} for k in range(1, 5)]
    r = lv_credits.handle({"op": "lv_reserve", "user_id": "u-lv", "job_id": "j9", "videos": vids})
    assert r["ok"] is False and r["code"] == "too_many_videos" and r["max_videos"] == 3
    ok = lv_credits.handle({"op": "lv_reserve", "user_id": "u-lv", "job_id": "j10", "videos": vids[:3]})
    assert ok["ok"] is True, ok


def test_the_long_video_request_says_the_real_numbers_and_the_job_has_a_total_minutes_backstop():
    import lv_api as A
    vids = [{"minutes": 3.0} for _ in range(8)]
    r = A._facts_from_request("u", vids, "en", 5)
    assert r["statusCode"] == 400 and json.loads(r["body"]) == {"code": "too_many_videos", "message": "You can use up to 5 videos at once. Choose 5 or fewer (you picked 8)."}
    es = json.loads(A._facts_from_request("u", vids, "es", 5)["body"])
    assert es["message"] == "Puedes usar hasta 5 videos a la vez. Elige 5 o menos (elegiste 8)."
    ok = A._facts_from_request("u", vids, "en", 500)
    assert isinstance(ok, list) and len(ok) == 8                                                         # more than the old 4
    many = A._facts_from_request("u", [{"minutes": 100.0}] * 7, "en", 500)                               # 700 minutes of video in one job
    assert json.loads(many["body"])["code"] == "job_too_long" and "10 hours" in json.loads(many["body"])["message"] and "11.7 hours" in json.loads(many["body"])["message"]
    assert isinstance(A._facts_from_request("u", [{"minutes": 100.0}] * 6, "en", 500), list)             # 600 minutes: allowed
    assert A._cap_videos(None) == 500 and A._cap_videos({"max_videos": 30}) == 30 and A._cap_videos({"max_videos": 9999}) == 500


def test_the_estimate_of_a_job_counts_waves_when_there_are_more_videos_than_run_at_once():
    from lv import eta
    one = eta.estimate(10, "1080p_h264", True, 0.0)
    assert eta.job([one] * 4) == one                                                                     # up to 4 videos side by side: the slowest, as before
    assert eta.job([one] * 5) == (one[0] * 2, one[1] * 2)                                                # a fifth video waits for a free place
    assert eta.job([one] * 9)[0] == one[0] * 3
    long_, short = eta.estimate(100, "1080p_h264", True, 0.0), one
    assert eta.job([short, long_, short, short, short]) == (long_[0] + short[0], long_[1] + short[1])    # the longest go first
    assert eta.job([]) is None


from tests.test_plans import OPEN, plans_on  # noqa: E402,F401  (the fixture and the opened free plan of the plans tests)
from common import plans  # noqa: E402


# ======================================================================== R241: 500 photos and videos in one video (offline: no model)
def test_500_photos_capacity_pool_sheets_and_story_room_for_every_length():
    """What fits, what the story call is shown and what it may answer, for 500 photos at the lengths the apps offer."""
    table = {}
    for minutes in (3, 5, 8, 10, 12):
        cap = curate.max_used(minutes)
        pool = curate.pool_size(500, minutes)
        table[minutes] = (cap, pool, curate.story_max_tokens(pool))
    assert table == {3: (153, 198, 12780), 5: (255, 331, 20760), 8: (408, 500, 30900), 10: (510, 500, 30900), 12: (612, 500, 30900)}
    assert curate.minutes_for(500) == pytest.approx(9.8, abs=0.05)                                 # the shortest video that shows all 500
    assert len(curate.make_sheets(photos_of(500), [jpeg(size=(40, 30)) for _ in range(500)])) == 50   # 50 contact sheets, five at a time


def test_500_photos_in_3_minutes_the_story_is_shown_the_best_198_and_153_are_used():
    ph, vision, asked, flagged, story = _curate(500, 3, lambda p: story_json(p, per=4))
    assert vision.calls == 50 and len(asked) == 1
    import re
    shown = len(re.findall(r"(?m)^P\d+: ", asked[0][1]))
    assert shown == 198, shown                                                                    # not 500: the answer (and its time) follows what is shown
    used = curate.used_ids(story)
    assert len(used) == 153 == len(set(used)) and "P1" in used and "P500" in used
    assert len(story["unused"]) == 347 and {u["id"] for u in story["unused"]} | set(used) == {p["id"] for p in ph}


def test_500_photos_in_10_minutes_all_are_used_and_in_8_the_story_sees_all_of_them():
    ph, vision, asked, flagged, story = _curate(500, 10, lambda p: story_json(p, per=5))
    assert len(curate.used_ids(story)) == 500 and story["unused"] == []
    ph8, vision8, asked8, *_ , story8 = _curate(500, 8, lambda p: story_json(p, per=5))
    assert len(curate.used_ids(story8)) == 408 and len(story8["unused"]) == 92


def test_500_fully_described_photos_fit_the_story_prompt():
    ph = photos_of(500)
    for p in ph:
        p.update({"caption": "family walking along a mountain path near the village", "place": "Wengen", "subject": "landscape", "people": True, "quality": "good", "similar": [],
                  "taken": f"2026-07-1{p['id'][1:][-1]}T10:{int(p['id'][1:]) % 60:02d}:00", "where": "Wengen, Switzerland"})
    tokens_in = (len(curate.story_system(8, curate.max_used(8), True, 500)) + len(curate._catalogue_text(ph))) / 3.6
    assert tokens_in < 30_000, tokens_in


def test_the_launcher_side_fan_out_handles_500():
    assert fanout.run(lambda x: x + 1, range(500)) == list(range(1, 501))
