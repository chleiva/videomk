"""R255 (30 Nov 2026): the two failures of the owner's morning (docs/LOST_PHOTOS_AND_LENGTH_FAILURE_2026-11-30.md). No model, no network, USD 0.00.

A. A video's photos were ONE shared key per (person, photo): the first plan step to run deleted them under the other video. Now every video copies its photos to ids of its own.
B. A beat sheet with many short beats and a total far over the length asked raised V3Failure with no repair round; now a round is asked, the rest is shed by code, and one automatic fresh attempt runs.
"""
import json
import logging

import boto3
import pytest
from PIL import Image  # noqa: F401  (jpeg helper of the library tests)

from common import exec_input, failure_kinds, i18n, photo_ids
from engine import length as length_mod, plan as plan_mod, usermedia
from engine.v3 import prompts as P, stages
from engine.v3.stages import Reply
from tests.test_hardening import _event, launcher  # noqa: F401  (the fixture)
from tests.test_media_library import A, B, _setup_media, jpeg, upload  # noqa: F401  (the library harness)

ASSETS = "assets-bucket"


@pytest.fixture
def lib_launcher(launcher, monkeypatch):    # noqa: F811
    import sf_launcher

    _setup_media(monkeypatch)
    monkeypatch.setenv("ASSETS_BUCKET", ASSETS)
    s3c = boto3.client("s3", region_name="us-west-2")
    s3c.create_bucket(Bucket=ASSETS, CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    sf_launcher._s3 = s3c
    launcher.s3 = s3c
    return launcher


def create(launcher, rid, user=A, **body):
    r = launcher.handler(_event(user=user, body={"prompt": "Our holidays in Switzerland with our son", "target_minutes": 1, "client_request_id": rid, **body}), None)
    if r["statusCode"] != 202 or not launcher.fake.calls:
        return r, None
    sent = json.loads(launcher.fake.calls[-1]["input"])
    assert not {"prompt", "brief", "media_meta"} & set(sent)   # R353: not in the workflow input ...
    return r, exec_input.hydrate(sent, launcher._dynamodb.Table("Videos").get_item(Key={"video_id": sent["video_id"]}).get("Item"))   # ... the Plan step reads them back from the video's record: this is what it receives


def plan_reads(s3c, video_id, user, media):
    """What the engine's Plan step does with a video's photos (prepare: read each, store the clean copy, DELETE the original): returns (photos found, skipped)."""
    store = {}
    photos, _, skipped = usermedia.prepare(video_id, user, media, get=lambda k: s3c.get_object(Bucket=ASSETS, Key=k)["Body"].read(), put=lambda k, b: store.__setitem__(k, b),
                                           delete=lambda k: s3c.delete_object(Bucket=ASSETS, Key=k), asset_prefix=f"generation/v2/{video_id}/assets/")
    return photos, skipped


def keys(s3c, prefix):
    return sorted(o["Key"] for o in s3c.list_objects_v2(Bucket=ASSETS, Prefix=prefix).get("Contents", []))


# ---------------------------------------------------------------------------------------------- A. per-video copies
@pytest.mark.parametrize("order", ["first_then_second", "second_then_first"])
def test_two_videos_from_the_same_library_photos_each_find_all_their_photos_in_either_plan_order(lib_launcher, order, monkeypatch):
    ids = [upload(A, color=(10 * i, 100, 50), taken=f"2024-07-1{i}T10:00:00") for i in range(1, 5)]
    # R351 (589225f8, 1 Dec 2026): capture time and place are used only for an account that gave the photo time/place consent (OFF by default; the launcher drops them otherwise).
    # The first video is made WITHOUT the consent (no times at all), the second WITH it (the times come along under the video's own ids).
    from common import consents
    r1, one = create(lib_launcher, "r255-aaaa-0001", library_media=ids)
    monkeypatch.setattr(consents, "photo_meta_allowed", lambda user: True)
    r2, two = create(lib_launcher, "r255-aaaa-0002", library_media=ids, target_minutes=2)    # 70 s later in real life: the first is still understanding its videos
    assert r1["statusCode"] == r2["statusCode"] == 202 and one["video_id"] != two["video_id"]
    assert not set(one["media"]) & set(two["media"]) and len(one["media"]) == len(two["media"]) == 4
    assert "media_meta" not in one and "2024-07-1" not in json.dumps(one)                    # R351: no consent, no capture time
    assert set(two["media_meta"]) == set(two["media"]) and sorted(v["taken"] for v in two["media_meta"].values()) == [f"2024-07-1{i}T10:00:00" for i in range(1, 5)]   # the capture times came along under the video's own ids
    runs = [one, two] if order == "first_then_second" else [two, one]
    for sent in runs:
        photos, skipped = plan_reads(lib_launcher.s3, sent["video_id"], A, sent["media"])
        assert len(photos) == 4 and skipped == [], (order, skipped)
    assert keys(lib_launcher.s3, f"uploads/{A}/") == []                 # nothing is left of the shared area after both plan steps


def test_a_quick_video_plan_does_not_take_the_photos_of_a_video_still_understanding(lib_launcher):
    """The 30 Nov failure: video 1 (5 minutes) waits for its understand phase; video 2 (a minute) plans and deletes what it read; video 1's Plan step then found nothing."""
    ids = [upload(A, color=(5 * i, 60, 90)) for i in range(1, 6)]
    r, slow = create(lib_launcher, "r255-bbbb-0001", library_media=ids, target_minutes=3)
    assert r["statusCode"] == 202, r["body"]
    _, quick = create(lib_launcher, "r255-bbbb-0002", library_media=ids, target_minutes=1)
    photos, _ = plan_reads(lib_launcher.s3, quick["video_id"], A, quick["media"])
    assert len(photos) == 5
    photos, skipped = plan_reads(lib_launcher.s3, slow["video_id"], A, slow["media"])      # minutes later
    assert len(photos) == 5 and skipped == []


def test_a_second_create_from_the_same_phone_uploads_finds_the_first_videos_photos_intact_and_the_originals_are_gone(lib_launcher, monkeypatch):
    from common import consents
    monkeypatch.setattr(consents, "photo_meta_allowed", lambda user: True)   # R351 (589225f8): the account gave the photo time/place consent (without it the launcher drops `media_meta`; tests/test_consents_r351.py)
    s3c = lib_launcher.s3
    mids = ["a1" * 8, "b2" * 8]
    for m in mids:
        s3c.put_object(Bucket=ASSETS, Key=photo_ids.upload_key(A, m), Body=jpeg(), ContentType="image/jpeg")
    r1, one = create(lib_launcher, "r255-cccc-0001", media=mids, media_meta={mids[0]: {"taken": "2024-07-14T10:00:00"}})
    assert r1["statusCode"] == 202 and one["media"] == [photo_ids.video_media_id(one["video_id"], m) for m in mids]
    assert one["media_meta"] == {one["media"][0]: {"taken": "2024-07-14T10:00:00"}}
    assert keys(s3c, f"uploads/{A}/") == sorted(photo_ids.upload_key(A, m) for m in one["media"])      # the shared originals are gone (as soon as the video started), the copies are the video's
    r2, _ = create(lib_launcher, "r255-cccc-0002", media=mids)                                           # the app sends the same ids again (a draft reused)
    assert r2["statusCode"] == 400 and i18n.t("create.photo_unfinished", "en") in r2["body"]             # clean answer at Create, nothing started
    photos, skipped = plan_reads(s3c, one["video_id"], A, one["media"])
    assert len(photos) == 2 and skipped == []


def test_the_same_request_twice_is_still_one_video_and_does_not_need_the_originals_the_first_one_dropped(lib_launcher):
    s3c = lib_launcher.s3
    mids = ["c3" * 8]
    s3c.put_object(Bucket=ASSETS, Key=photo_ids.upload_key(A, mids[0]), Body=jpeg(), ContentType="image/jpeg")
    r1, one = create(lib_launcher, "r255-dddd-0001", media=mids)
    r2 = lib_launcher.handler(_event(user=A, body={"prompt": "Our holidays in Switzerland with our son", "target_minutes": 1, "client_request_id": "r255-dddd-0002", "media": mids}), None)   # a double tap: another request id, the same content
    assert r1["statusCode"] == 202 and r2["statusCode"] == 202 and json.loads(r2["body"])["video_id"] == one["video_id"] and len(lib_launcher.fake.calls) == 1


def test_a_create_that_fails_before_the_workflow_starts_leaves_the_persons_originals_for_the_next_try(lib_launcher, monkeypatch):
    s3c = lib_launcher.s3
    mid = "d4" * 8
    s3c.put_object(Bucket=ASSETS, Key=photo_ids.upload_key(A, mid), Body=jpeg(), ContentType="image/jpeg")
    monkeypatch.setattr(lib_launcher.fake, "start_execution", lambda **kw: (_ for _ in ()).throw(RuntimeError("boom")), raising=False)
    r, _ = create(lib_launcher, "r255-eeee-0001", media=[mid])
    assert r["statusCode"] == 500
    assert photo_ids.upload_key(A, mid) in keys(s3c, f"uploads/{A}/")      # still there: the person's next tap works


def test_a_photo_that_is_not_there_is_refused_at_create_and_leaves_nothing_behind(lib_launcher):
    s3c = lib_launcher.s3
    good, gone = "e5" * 8, "f6" * 8
    s3c.put_object(Bucket=ASSETS, Key=photo_ids.upload_key(A, good), Body=jpeg(), ContentType="image/jpeg")
    r, _ = create(lib_launcher, "r255-ffff-0001", media=[good, gone])
    assert r["statusCode"] == 400 and keys(s3c, f"uploads/{A}/") == [photo_ids.upload_key(A, good)] and not lib_launcher.fake.calls


def test_a_retry_gives_a_library_video_its_own_photos_back_under_its_own_ids_whatever_other_videos_did(lib_launcher, monkeypatch):
    import video_retry

    ids = [upload(A, color=(7 * i, 80, 40)) for i in range(1, 4)]
    _, one = create(lib_launcher, "r255-gggg-0001", library_media=ids)
    _, two = create(lib_launcher, "r255-gggg-0002", library_media=ids, target_minutes=2)
    plan_reads(lib_launcher.s3, one["video_id"], A, one["media"])      # video 1 planned and failed later; its originals are consumed
    plan_reads(lib_launcher.s3, two["video_id"], A, two["media"])      # video 2 used the same library photos
    monkeypatch.setattr(video_retry, "_s3", lib_launcher.s3)
    req = {"options": {k: v for k, v in one.items() if k not in ("user_id", "video_id", "prompt", "usage_day")}, "library_media": ids}
    # no kept originals and no cleaned copies here: the only source is the library, through the mapping the video id gives
    bad, opts = video_retry.restore_media(A, one["video_id"], {}, req, "en")
    assert bad is None and opts["media"] == one["media"]
    photos, skipped = plan_reads(lib_launcher.s3, one["video_id"], A, opts["media"])
    assert len(photos) == 3 and skipped == []
    assert keys(lib_launcher.s3, f"uploads/{A}/") == []


def test_an_older_video_whose_media_are_library_ids_is_still_given_its_photos_back(lib_launcher, monkeypatch):
    import video_retry

    ids = [upload(A, color=(9 * i, 20, 40)) for i in range(1, 3)]
    monkeypatch.setattr(video_retry, "_s3", lib_launcher.s3)
    bad, opts = video_retry.restore_media(A, "v-old", {}, {"options": {"media": ids}, "library_media": ids}, "en")
    assert bad is None and keys(lib_launcher.s3, f"uploads/{A}/") == sorted(photo_ids.upload_key(A, m) for m in ids)


def test_the_per_video_copies_sit_where_the_two_day_rule_and_account_deletion_already_look():
    import re
    from common import deletion

    key = photo_ids.upload_key(A, photo_ids.video_media_id("v1", "a" * 16))
    assert key.startswith(f"uploads/{A}/") and any(key.startswith(p.format(u=A)) for p in deletion.ASSET_USER_PREFIXES)
    assert photo_ids.ID_RE.match(photo_ids.video_media_id("v1", "a" * 16)) and photo_ids.video_media_id("v1", "a" * 16) != photo_ids.video_media_id("v2", "a" * 16)
    stack = open(__import__("os").path.join(__import__("os").path.dirname(__file__), "..", "backend_stack.py"), encoding="utf-8").read()
    assert re.search(r'id="expire-orphan-uploads", prefix="uploads/", expiration=Duration.days\(2\)', stack)
    assert re.search(r'actions=\["s3:PutObject", "s3:DeleteObject"\], resources=\[uploads_objects\]', stack)      # the launcher may drop the originals it copied


# ---------------------------------------------------------------------------------------------- A. every photo gone is OUR fault
def test_every_photo_missing_is_a_failure_of_ours_resumable_and_said_in_two_languages_never_a_rejection():
    item = {"video_id": "v", "status": "FAILED", "failure_code": "PhotosLost", "credits_charged": 1, "refunded": True}
    v = failure_kinds.verdict(item)
    assert v.can_retry and v.retry_kind == "try_again" and v.message_key == "fail.photos_lost" and v.kind == "retryable"
    en, es = failure_kinds.message(item, v, "en"), failure_kinds.message(item, v, "es")
    assert "our fault" in en and "not charged" in en.lower()
    assert "culpa nuestra" in es and "Not allowed" not in en and "Try different photos" not in en
    fields = failure_kinds.card_fields(item, "es")
    assert fields["can_retry"] is True and fields["retry_kind"] == "try_again" and "culpa nuestra" in fields["user_message"]
    assert failure_kinds.card_fields({**item, "status": "REJECTED"}, "en")["retry_kind"] == "none"      # what a REJECTED video says is unchanged


def test_the_plan_step_raises_photos_lost_when_every_photo_is_missing_and_still_rejects_unreadable_ones(monkeypatch):
    from engine.handlers import plan_handler

    monkeypatch.setattr(plan_handler, "_user_photos", lambda *a, **k: ([], [{"id": "x", "reason": "photo not found"}, {"id": "y", "reason": "photo not found"}], None))
    monkeypatch.setattr(plan_handler, "update_status", lambda *a, **k: None)
    monkeypatch.setattr(plan_handler.making_progress, "begin", lambda *a, **k: None)
    monkeypatch.setattr(plan_handler.awsio, "get_json", lambda *a, **k: (_ for _ in ()).throw(KeyError("x")))
    ev = {"video_id": "v1", "user_id": A, "prompt": "Our trip to Switzerland", "target_minutes": 1, "media": ["a" * 16, "b" * 16]}
    with pytest.raises(usermedia.PhotosLost):
        plan_handler.handler(ev, None)
    monkeypatch.setattr(plan_handler, "_user_photos", lambda *a, **k: ([], [{"id": "x", "reason": "not a readable photo"}], None))
    out = plan_handler.handler(ev, None)
    assert out["plot"]["legit"] is False and "None of your photos could be used" in out["plot"]["reason"]


# ---------------------------------------------------------------------------------------------- B. the length
LONG_BEATS = [
    "We left home early.", "The train climbed the valley slowly.", "Our son pressed his face to the window.", "The first snow was on the peaks.", "We stopped at a tiny station.",
    "He found a toy cow by the platform.", "Lunch was soup, bread and cheese.", "The lake was perfectly still.", "We walked the path around it.", "He counted every duck.",
    "The cable car rose through the clouds.", "At the top the whole country lay below.", "He waved at the mountains.", "We shared a hot chocolate.", "The sun set behind the ridge.", "He fell asleep on the way down.",
    "A day we will keep forever.",
]


def many_short_beats(words_each=9):
    """17 moments of one short sentence each: the shape of the failed video (a photo story), 150 words for a target of 90."""
    out = []
    for i, line in enumerate(LONG_BEATS):
        extra = " ".join(["and"] * 0)
        pad = 0 if i == len(LONG_BEATS) - 1 else max(0, words_each - len(line.split()))
        text = (line.rstrip(".") + " " + " ".join(["really", "truly", "so", "very", "much", "indeed", "again", "today"][:pad]) + ".").replace(" .", ".")
        out.append({"narration": text, "scene_type": "image", "intent": f"moment {i + 1}", "media": [f"P{i + 1}"]})
    return out


def sheet_of(beats):
    return {"legit": True, "title": "Switzerland with our son", "description": "A day in the mountains.", "mood": "bright", "theme": "sunrise", "voices": [{"id": "narrator"}], "sources_used": [], "beats": beats}


def photo_run(chat, n=17, minutes=1.0):
    photos = [{"id": f"P{i}", "key": f"k{i}", "w": 1600, "h": 1200, "orientation": "landscape", "caption": f"photo {i} of the trip"} for i in range(1, n + 1)]
    case = P.Case(look="real", language="en")
    return stages.Run(calls=stages.Calls(chat, stages.Ledger()), case=case, language="en", minutes=minutes, photos=photos, own=True)


def total_words(beats):
    return sum(len(str(b.get("narration") or "").split()) for b in beats if not b.get("pause"))


def test_the_failed_video_s_numbers_the_budget_is_90_words_and_the_answer_150():
    """30 Nov: 1 minute, 17 moments: 60 s - 2.5 s opening/ending - 17 x 0.95 s lead-in and tail = 41 s of speech x 2.4 words/s x 0.94 = 90 words."""
    assert plan_mod.expected_words(1.0, 17, "en") == 90 and plan_mod.expected_beats(1.0, 17) == 17
    beats = many_short_beats(9)
    assert 145 <= total_words(beats) <= 153 and total_words(beats) > stages.LONG_HARD * 90


def test_the_repair_round_is_asked_for_the_failed_case_and_names_every_narrated_beat_but_the_protected_ones():
    beats = many_short_beats(9)
    run = photo_run(lambda *a, **k: None)
    unit = stages.Unit(minutes=1.0)
    problems = stages.sheet_problems(run, unit, stages.normalise(sheet_of(beats)))
    named = [p["beat"] for p in problems if p["beat"] is not None]
    assert named == list(range(2, 17)) and any(p["hard"] and p["beat"] is None for p in problems)       # beats 1 and 17 (opening and closing line) are not asked to give
    msg = stages.repair_message(problems, stages.S.failing_beats(problems))
    assert msg.startswith("These beats failed checks. Answer with ONLY a patch for exactly these beats, [2, 3, 4,")
    assert "- beat 2: length: narration has 9 words and the video is over its length (the narration totals 150 words for about 90 asked): cut it to about 6 words (keep its one idea and its first sentence)" in msg


def run_stage(answers, beats=None, chat_log=None):
    """write_beat_sheet with the model replaced by `answers` (a list of texts, one per call)."""
    beats = beats or many_short_beats(9)
    calls = chat_log if chat_log is not None else []
    it = iter(answers)

    def chat(system, messages, **kw):
        calls.append({"system": system, "messages": messages, "kw": kw})
        return Reply(next(it), {"cost_usd": 0.01, "tokens_in": 10, "tokens_out": 10})
    run = photo_run(chat)
    run.language = "en"
    return stages.write_beat_sheet(run, stages.Unit(minutes=1.0)), run, calls


def test_the_round_is_run_and_a_good_patch_ends_the_stage_with_no_failure():
    beats = many_short_beats(9)
    patch = {"beats": [{"n": i + 1, "narration": " ".join(beats[i]["narration"].split()[:6]).rstrip(".") + "."} for i in range(1, 16)]}
    res, run, calls = run_stage([json.dumps(sheet_of(beats)), json.dumps(patch)])
    assert len(calls) == 2 and res.rounds == 1 and not [p for p in res.problems if p["hard"]]
    assert "These beats failed checks" in calls[1]["messages"][-1]["content"] and total_words(res.sheet["beats"]) <= 1.6 * 90
    assert res.sheet["beats"][0]["narration"] == beats[0]["narration"] and res.sheet["beats"][16]["narration"] == beats[16]["narration"]


def test_when_the_rounds_do_not_cut_enough_the_rest_is_shed_by_code_not_a_failure(caplog):
    beats = many_short_beats(9)
    with caplog.at_level(logging.WARNING):
        res, run, calls = run_stage([json.dumps(sheet_of(beats)), json.dumps({"beats": []}), json.dumps({"beats": []})])
    assert len(calls) == 3 and res.rounds == 2      # two rounds asked, nothing cut
    out = res.sheet["beats"]
    assert total_words(out) <= 110 and not [p for p in res.problems if p["hard"]]      # the silence rules allow at most a third of the beats to be holds: what is still over is carried
    assert out[0]["narration"] == beats[0]["narration"] and out[-1]["narration"] == beats[-1]["narration"] and not out[0].get("pause") and not out[-1].get("pause")
    silent = [b for b in out if b.get("pause")]
    assert 3 <= len(silent) <= 5 and not any(a.get("pause") and b.get("pause") for a, b in zip(out, out[1:])) and all(b["media"] and b["narration"] == "" for b in silent)      # photo moments become holds of the picture: none is dropped
    spoken = [b for b in out if not b.get("pause")]
    assert all(len(b["narration"].split()) >= plan_mod.MIN_BEAT_WORDS and b["narration"].endswith(".") for b in spoken)      # whole lines only, never cut mid-sentence
    assert [b["media"] for b in out] == [b["media"] for b in beats]
    assert any("V3_LENGTH_SHED" in r.message for r in caplog.records)


def test_a_script_far_beyond_double_the_length_still_fails_resumable():
    beats = many_short_beats(9)
    for b in beats:
        b["narration"] = b["narration"] + " " + " ".join(["more"] * 9) + "."      # 17 x 18 words = 306 for 90 asked: the writer ignored the length
    with pytest.raises(stages.V3Failure, match="problem"):
        run_stage([json.dumps(sheet_of(beats)), json.dumps({"beats": []}), json.dumps({"beats": []})], beats)


def test_shed_narration_keeps_whole_sentences_and_the_first_and_last_lines():
    beats = [{"narration": "We arrived at dusk. The lake was calm. A boat drifted by. We waved.", "scene_type": "image", "intent": "a", "media": ["P1"]},
             {"narration": "The first line of a long beat that goes on. Then a second sentence follows it. And a third one ends it.", "scene_type": "image", "intent": "b", "media": ["P2"]},
             {"narration": "A short single sentence beat here.", "scene_type": "image", "intent": "c", "media": ["P3"]},
             {"narration": "We said goodbye to the mountains. They stayed behind.", "scene_type": "image", "intent": "d", "media": ["P4"]}]
    out, rep = stages.shed_narration(stages.Unit(minutes=1.0), sheet_of(beats), 40, share=1 / 3)
    assert out["beats"][0]["narration"] == beats[0]["narration"] and out["beats"][3]["narration"] == beats[3]["narration"]
    assert out["beats"][1]["narration"].startswith("The first line of a long beat that goes on.") and rep["after"] <= 40 and rep["before"] > 40


def test_under_length_is_unchanged_a_short_script_that_no_beat_stands_out_in_still_fails():
    beats = [{"narration": "Short line number %d ok." % i, "scene_type": "image", "intent": f"m{i}", "media": [f"P{i + 1}"]} for i in range(17)]
    with pytest.raises(stages.V3Failure):
        run_stage([json.dumps(sheet_of(beats)), json.dumps({"beats": []}), json.dumps({"beats": []})], beats)


# ---------------------------------------------------------------------------------------------- B. the single automatic fresh attempt and the resume
def test_the_plan_step_asks_the_failed_stage_once_more_by_itself_and_only_once(monkeypatch, caplog):
    import inspect
    from engine.handlers import plan_handler

    src = inspect.getsource(plan_handler.handler)
    assert "V3_AUTO_RETRY" in src and "auto_retry = [1]" in src and 'type(e).__name__ != "V3Failure"' in src
    assert src.count("return plan_once(ckpt)") == 2      # the first attempt and the one automatic retry, no loop


def test_a_failed_stage_forgets_its_answers_so_continue_and_the_automatic_retry_ask_again_instead_of_replaying():
    from engine.v3 import checkpoint

    ck = checkpoint.Checkpoint("k")
    ck.put("s1", {"a": 1}, "the failing answer", {"cost_usd": 0.03})
    ck.put("s2.sec1", {"a": 0}, "an earlier stage", {"cost_usd": 0.001})
    assert ck.forget("s1") == 1
    assert ck.get("s1", {"a": 1}) is None and ck.get("s2.sec1", {"a": 0})[0] == "an earlier stage"


def test_the_raw_upload_slot_full_sentence_is_in_spanish_too_and_the_english_text_is_unchanged():
    from common import library as lib

    e = lib.LibraryError(402, i18n.Localized("library.transient_full"), code="transient_full", limit_bytes=1)
    assert e.message == "Too many videos waiting to be used. Try again after your video is made." and e.text("es").startswith("Hay demasiados videos esperando") and e.text("en") == e.message


def test_the_whole_director_makes_a_plan_from_the_failed_answer_and_the_script_downstream_is_sane():
    """The real path (director.direct, recorded answers): the s1 answer of 17 short moments and 150 words for 90, two empty repair rounds. Before: V3Failure. Now: a plan with every photo, the
    first and last lines intact, whole sentences only, some moments held silent, and `fit_script` finds nothing left to cut or cuts only whole sentences."""
    from tests.test_v3_director import Fake, fixture, run as direct_run

    fx = fixture("en_3min")
    beats = many_short_beats(9)
    scenes = {"beats": [{"n": i + 1, "scene_type": "image", "props": {"image_query": f"moment {i + 1}", "alt": f"moment {i + 1}"}} for i in range(17)]}
    photos = [{"id": f"P{i}", "key": f"k{i}", "w": 1600, "h": 1200, "orientation": "landscape", "caption": f"photo {i} of the trip"} for i in range(1, 18)]
    fx = dict(fx, s1=[sheet_of(beats)], s2=[scenes], request={**fx["request"], "minutes": 1.0})
    res, fake = direct_run(fx, Fake(fx), photos=photos)
    plan = res["plan"]
    assert res["legit"] and len(plan["beats"]) == 17 and len(fake.of("s1r")) == 2 and not any("silent beat dropped" in w for w in res["warnings"])
    spoken = [b for b in plan["beats"] if not b.get("silent")]
    words = sum(len(b["narration"].split()) for b in spoken)
    assert words <= 110 and plan["beats"][0]["narration"] == beats[0]["narration"] and plan["beats"][-1]["narration"] == beats[-1]["narration"]
    assert all(b["narration"].endswith((".", "!", "?")) for b in spoken)
    used = {b["scene"]["props"].get("photo") for b in plan["beats"]} | {p for b in plan["beats"] for p in b["scene"]["props"].get("photos", [])}
    assert used >= {f"P{i}" for i in range(1, 18)}      # every photo still has its place
    rep = length_mod.fit_script(plan, 60.0, min_beat_words=plan_mod.MIN_BEAT_WORDS, min_beats=plan_mod.expected_beats(1.0, 17), drop_beats=False)
    assert rep["cut_beats"] == 0 and rep["fits"] and plan["beats"][0]["narration"] == beats[0]["narration"]
