"""R243, slice S0 of docs/ONE_FLOW_PHOTOS_VIDEOS_DESIGN_2026-11-30.md (docs/ONE_FLOW_S0_2026-11-30.md): own clip ids beyond V9, the capacity rule for clips and photos together,
the server-composed `left_out_line`, the clip-length knob through the whole chain, the daily clip-quota knobs. Deterministic: fixtures, moto, ffmpeg on tiny files, no model call, no network."""
import copy
import json
import shutil
import subprocess
import time
from types import SimpleNamespace

import pytest

from common import i18n, making, plans, vidup as V, vidup_media as M
from engine import clip_capacity as CC, curate, plan as plan_mod
from tests.test_plans import OPEN, USER, give_plan, plans_on  # noqa: F401  (fixtures)
from tests.test_engine_e2e import env as plan_env, start_video   # noqa: F401  (the Plan step against moto, the model stubbed)
from tests.test_making_status import USER as MS_USER, _event as ms_event, _get as ms_get, _list as ms_list, _put as ms_put, cloud   # noqa: F401  (the routes against moto)
from tests.test_media_videos import venv  # noqa: F401  (fixture)
from tests.test_media_videos_raw import A, add_raw, clips, prepare, run_clip, world  # noqa: F401  (fixtures: world, clips: My media videos against moto, ffmpeg on tiny files)
from tests.test_video_upload_engine import _ready, launch_env   # noqa: F401  (the launcher against moto)
from tests.test_video_upload import FakeLambda, Models, BUCKET, call, make_clip, rec, env as vid_env   # noqa: F401  (fixtures: the clip API, the worker, the stand-in models)


# ============================================================================ helpers
def assets(n, seconds=5.0, speech_every=0, same_summary=None):
    out = []
    for i in range(1, n + 1):
        out.append({"id": f"V{i}", "clip": f"{i:032x}", "w": 1080, "h": 1920, "duration": float(seconds), "audio": bool(speech_every and i % speech_every == 0),
                    "key": f"generation/v2/v/assets/uclip_V{i}.mp4", "audio_key": None, "lines": ["a line"], "summary": same_summary or f"Scene number {i} unique{i} thing{i} place{i} person{i}",
                    "speech": "we are here today" if speech_every and i % speech_every == 0 else ""})
    return out


def raw_plan(clip_ids, extra=()):
    beats = [{"narration": f"This is the spoken line number {i} of the video.", "scene": {"type": "clip", "props": {"user_clip": cid, "alt": f"clip {cid}"}}} for i, cid in enumerate(clip_ids)]
    beats += [{"narration": "A closing sentence for the video that is long enough.", "scene": {"type": "bullets", "props": {"heading": "H", "items": ["a", "b"]}}}]
    return {"legit": True, "title": "T", "beats": beats, **dict(extra)}


# ============================================================================ 1. own clip ids beyond V9
def test_the_id_rule_takes_v1_to_v999_and_nothing_else():
    assert all(V.is_clip_id(f"V{n}") for n in range(1, 1000)) and V.is_clip_id(" v12 ") and V.is_clip_id("V500")
    assert not any(V.is_clip_id(x) for x in ("V0", "V01", "V1000", "V", "P3", "V1a", "", None, "VV1", "V-1"))
    assert V.CLIP_ID_RE.pattern == r"^V[1-9][0-9]{0,2}$"


@pytest.mark.parametrize("n", [22, 120])
def test_every_own_clip_of_22_and_120_is_recognised_and_none_becomes_stock(n):
    ids = [f"V{i}" for i in range(1, n + 1)]
    plan, warns = plan_mod.validate_plan(raw_plan(ids))
    clip_scenes = [b["scene"] for b in plan["beats"] if b["scene"]["type"] == "clip"]
    assert [s["props"]["user_clip"] for s in clip_scenes] == ids[:plan_mod.MAX_BEATS]               # all kept, in order, as the person's own (a plan holds at most MAX_BEATS = 90 beats: the rest is added below)
    assert not any("clip_query" in s["props"] for s in clip_scenes)                                 # none fell into the stock-footage branch
    a = assets(n)
    plan_mod.ensure_video_clips(plan, a, "9:16", "1080p")
    shown = [b["scene"]["props"] for b in plan["beats"] if b["scene"]["type"] == "clip"]
    assert sorted(p["user_clip"] for p in shown) == sorted(ids) and all("clip_query" not in p for p in shown)   # every clip once, still the person's own
    assert plan_mod.clips_missing(plan, a) == [] and [x["id"] for x in plan["video_assets"]] == ids
    assert not [w for w in warns if "unknown" in w]


def test_clips_the_planner_forgot_are_all_added_as_own_clips_with_more_than_nine():
    plan, _ = plan_mod.validate_plan(raw_plan(["V1", "V2"]))
    a = assets(22)
    warns = plan_mod.ensure_video_clips(plan, a, "16:9", "1080p")
    own = [b["scene"]["props"]["user_clip"] for b in plan["beats"] if b["scene"]["props"].get("user_clip")]
    assert sorted(own, key=lambda x: int(x[1:])) == [f"V{i}" for i in range(1, 23)] and len(own) == 22 and any("unused video clips: V3," in w for w in warns)
    assert plan_mod.clips_missing(plan, a) == []


def test_clip_order_is_numeric_with_more_than_99_clips():
    beats = [{"id": f"b{i}", "narration": "x " * 6, "scene": {"type": "bullets", "props": {"heading": "H", "items": ["a", "b"]}}} for i in range(6)]
    late = [{"id": f"c{k}", "narration": "", "silent": True, "hold": 3.0, "scene": {"type": "clip", "props": {"user_clip": cid, "fit": "fit", "alt": "x"}}} for k, cid in enumerate(["V120", "V9", "V101"])]
    plan = {"beats": beats + late}
    a = assets(120)
    plan_mod.settle_clip_order(plan, a)
    order = [b["scene"]["props"]["user_clip"] for b in plan["beats"] if b["scene"]["props"].get("user_clip")]
    assert order == ["V9", "V101", "V120"]                                                          # by the person's order (the old default 99 put V101 and V120 before V9)


def test_the_v3_stage_places_a_clip_beat_with_a_two_digit_or_three_digit_id():
    from engine.v3 import stages
    run = SimpleNamespace(photo_ids=["P1"], asset_ids=[f"V{i}" for i in range(1, 121)])
    for cid in ("V10", "V22", "V120"):
        got = stages.overlay_media(run, {"media": [cid.lower()]}, "clip", {"alt": "x"})
        assert got["user_clip"] == cid


def test_the_planner_block_lists_all_clips_and_states_the_real_length():
    from engine.v3.prompts import snippets
    block = snippets.clips_snippet(assets(22), {"aspect": "9:16", "resolution": "1080p"})
    assert block.count("<<<CLIP V") == 22 and "<<<CLIP V22" in block and "(each at most 5 seconds)" in block                # short clips: exactly the text it always was
    long = snippets.clips_snippet(assets(2, seconds=14.2), {"aspect": "9:16"})
    assert "(each at most 15 seconds)" in long and "length 14.2 s" in long


# ============================================================================ 2. capacity: everything fits -> everything; else a deterministic choice
def test_when_everything_fits_every_clip_and_photo_is_used_as_before():
    d = CC.decide(0.5, 10, assets(3))                                                               # 3 clips x 5 s + 10 photos in 30 s: 25 s of the 25.5 s that pictures may fill
    assert d["fits_all"] and d["clip_ids"] == ["V1", "V2", "V3"] and d["left_out"] == [] and d["photo_cap"] is None and d["total_s"] == 25.5
    assert CC.decide(3.0, 100, assets(5, seconds=15))["fits_all"] is True and CC.decide(0.5, 0, [])["fits_all"] is True   # 5 x 6 s + 100 photos = 130 s of 153 s; no clips at all


def test_22_clips_of_15_s_and_75_photos_in_30_s_the_clips_take_half_and_the_photos_the_rest():
    d = CC.decide(0.5, 75, assets(22, seconds=15))
    assert d["fits_all"] is False and d["clip_need_s"] == 132.0 and d["photo_need_s"] == 75.0
    assert d["clip_ids"] == ["V1", "V22"] and d["clip_budget_s"] == 15.0                            # half of 30 s: two 6 s moments; the first and the last clip
    assert d["photo_cap"] == 13                                                                     # (25.5 - 12) s at 1 s a photo
    assert [x["id"] for x in d["left_out"]] == [f"V{i}" for i in range(2, 22)] and {x["reason"] for x in d["left_out"]} == {"surplus"}


def test_with_few_photos_the_clips_may_take_more_than_half_and_the_photo_rule_stays_untouched():
    d = CC.decide(0.5, 5, assets(22, seconds=15))
    assert d["clip_budget_s"] == 20.5 and len(d["clip_ids"]) == 3 and d["clip_ids"][0] == "V1" and d["clip_ids"][-1] == "V22" and d["photo_cap"] is None   # 7 photos' room left for 5 photos


def test_clips_only_may_take_the_whole_picture_share_and_120_clips_keep_30_spread_evenly():
    d = CC.decide(3.0, 0, assets(120, seconds=5))                                                   # 153 s of pictures, 5 s each
    ids = d["clip_ids"]
    assert len(ids) == 30 and ids[0] == "V1" and ids[-1] == "V120" and d["photo_cap"] is None and not d["fits_all"]
    nums = [int(x[1:]) for x in ids]
    gaps = [b - a for a, b in zip(nums, nums[1:])]
    assert nums == sorted(nums) and max(gaps) - min(gaps) <= 1                                      # evenly spread in the order the person attached them
    assert len(d["left_out"]) == 90 and len(ids) + len(d["left_out"]) == 120


def test_near_duplicate_clips_go_first_then_the_middle_thins_out():
    a = assets(10, seconds=5)
    for i in (3, 4, 5, 6):                                                                          # V4 .. V7 say the same thing
        a[i]["summary"] = "A red car drives along a long straight road at sunset"
    d = CC.decide(0.5, 0, a)                                                                        # 50 s of clips, 25.5 s of room
    reasons = {x["id"]: x["reason"] for x in d["left_out"]}
    assert {k for k, v in reasons.items() if v == "similar"} == {"V5", "V6", "V7"}                  # the later copies, never V4 (the first of them)
    assert "V1" in d["clip_ids"] and "V10" in d["clip_ids"] and "V4" in d["clip_ids"] and len(d["clip_ids"]) == 5
    assert sum(1 for x in d["left_out"] if x["reason"] == "surplus") == 2


def test_a_clip_with_speech_counts_for_its_whole_length_and_a_silent_one_for_at_most_6_s():
    assert V.clip_screen_seconds({"duration": 15, "speech": ""}) == 6.0 and V.clip_screen_seconds({"duration": 15, "speech": "hello there"}) == 15.0
    assert V.clip_screen_seconds({"duration": 3.2, "speech": ""}) == 3.2 and V.clip_screen_seconds({"duration": 1.0}) == 2.5 and V.clip_screen_seconds({"duration": 30, "speech": "x"}) == 20.0
    assert CC.decide(0.5, 0, assets(4, seconds=12))["fits_all"] is True                            # 4 x 6 s = 24 s of 25.5
    d = CC.decide(0.5, 0, assets(4, seconds=12, speech_every=1))                                    # 4 x 12 s of speech: 48 s
    assert d["fits_all"] is False and d["clip_ids"] == ["V1"] and {x["reason"] for x in d["left_out"]} == {"own_sound"}   # R256: 4 x 12 s of the person's own voices is 48 s of 30: the own-sound cap (55 % of a videos-only video = 16.5 s) keeps one (it was V1 and V4, 24 s, with no room left to narrate)


def test_at_least_one_clip_is_always_kept_and_500_clips_are_decided_the_same_way_every_time_in_well_under_a_second():
    assert CC.decide(0.25, 40, assets(5, seconds=20))["clip_ids"] == ["V1"] or len(CC.decide(0.25, 40, assets(5, seconds=20))["clip_ids"]) >= 1
    a = assets(500)
    for i, x in enumerate(a):
        x["duration"] = 3.0 + (i * 7) % 18
    t0 = time.time()
    d1, d2 = CC.decide(1.0, 120, a), CC.decide(1.0, 120, copy.deepcopy(a))
    assert time.time() - t0 < 2.0 and d1 == d2 and d1["clip_ids"][0] == "V1" and d1["clip_ids"][-1] == "V500"
    assert len(d1["clip_ids"]) + len(d1["left_out"]) == 500 and d1["photo_cap"] is not None and d1["photo_cap"] >= CC.MIN_PHOTOS
    used = sum(V.clip_screen_seconds(x) for x in a if x["id"] in set(d1["clip_ids"]))
    assert used <= d1["clip_budget_s"] + 1e-6


def test_the_photo_story_takes_the_capacity_the_clips_leave_it():
    seen = {}

    def ask(system, user):
        seen["user"] = user
        return "{}"
    photos = [{"id": f"P{i}", "caption": f"photo {i}", "quality": "ok"} for i in range(1, 76)]
    story = curate.make_story("my trip", 0.5, photos, ask, cap=13)
    assert "about 13 photos fit" in seen["user"] and len(curate.used_ids(story)) <= 13
    story = curate.make_story("my trip", 0.5, photos, ask)
    assert "about 25 photos fit" in seen["user"] and len(curate.used_ids(story)) <= 25             # not given: exactly the old rule
    curate.make_story("my trip", 0.5, photos, ask, cap=999)
    assert "about 25 photos fit" in seen["user"]                                                    # never more than the photos' own rule


# ============================================================================ the left-out line, after the video only
def _plan_with(photos, clips):
    beats = [{"id": f"p{i}", "narration": "x", "scene": {"type": "image", "props": {"photo": p}}} for i, p in enumerate(photos)]
    beats += [{"id": "g", "narration": "x", "scene": {"type": "photo_collage", "props": {"photos": ["P7", "P8"]}}}]
    beats += [{"id": f"c{i}", "narration": "", "silent": True, "scene": {"type": "clip", "props": {"user_clip": c}}} for i, c in enumerate(clips)]
    return {"beats": beats}


def test_the_accounting_counts_what_the_scenes_show_of_what_could_be_used():
    plan = _plan_with(["P1", "P2"], ["V1", "V22"])
    acc = CC.accounting(plan, [f"P{i}" for i in range(1, 11)], [f"V{i}" for i in range(1, 23)])
    assert acc == {"photos_used": 4, "clips_used": 2, "total": 32, "used": 6, "left_out": 26}      # P1, P2 and the collage's P7, P8; the 20 clips the capacity rule kept away count as left out
    assert CC.accounting(_plan_with(["P1"], []), ["P1"], []) == {"photos_used": 1, "clips_used": 0, "total": 1, "used": 1, "left_out": 0}


def test_the_calm_line_is_in_the_persons_language_only_after_the_video_and_only_when_something_was_left_out():
    row = {"status": "COMPLETE", "media_used": {"photos_used": 30, "clips_used": 8, "total": 500}}
    en, es = making.used_view(row, "en"), making.used_view(row, "es")
    assert en["used"] == {"photos": 30, "clips": 8, "total": 500} and en["left_out"] == {"count": 462}
    assert en["left_out_line"] == "Your video uses 38 of your 500 photos and videos, the ones that fit its length best."
    assert es["left_out_line"] == "Tu video usa 38 de tus 500 fotos y videos, los que mejor encajan con su duración."
    assert making.used_view({**row, "status": "STARTED_PROCESSING"}, "en") == {} and making.used_view({**row, "status": "FAILED"}, "en") == {}      # nothing while it is made
    whole = making.used_view({"status": "COMPLETE", "media_used": {"photos_used": 12, "clips_used": 3, "total": 15}}, "en")
    assert whole["left_out"] == {"count": 0} and "left_out_line" not in whole                      # all used: no line
    assert making.used_view({"status": "COMPLETE"}, "en") == {} and making.used_view({"status": "COMPLETE", "media_used": {"total": 0}}, "en") == {}
    assert "safe" not in en["left_out_line"].lower() and "warn" not in en["left_out_line"].lower() and i18n.t("video.left_out_line", "fr", n=1, total=2) == i18n.t("video.left_out_line", "en", n=1, total=2)


# ============================================================================ 3. the clip length knob through the chain
def test_the_knob_is_clamped_defaults_to_15_and_reports_itself_in_the_capabilities(plans_on):
    assert V.used_seconds(plans.config()) == 15.0 and plans.KNOBS["video_clip_seconds"] == (15, "int", 3, 20)
    for given, want in ((20, 20.0), (7, 7.0)):
        plans.set_config({**OPEN, "video_clip_seconds": given})
        assert V.used_seconds() == want
    plans.set_config({**OPEN, "video_clip_seconds": 99})                                            # out of range: the stored value is refused, the default is used
    assert V.used_seconds() == 15.0
    plans.set_config({**OPEN, "video_clip_seconds": 20})
    free = plans.public_limits(plans.rights("free"))
    c = V.capabilities(USER, free, plans.config())
    assert c["used_seconds"] == 20.0 and c["max_bytes"] == 300 * 1024 * 1024
    assert V.max_bytes_for(5) == V.MAX_BYTES == 150 * 1024 * 1024 and V.max_bytes_for(10) == 150 * 1024 * 1024 and V.max_bytes_for(15) == 225 * 1024 * 1024 and V.MAX_BYTES_HARD == 300 * 1024 * 1024
    assert V.rec_used_seconds({"used_seconds": 12}) == 12.0 and V.rec_used_seconds({}) == 15.0 and V.rec_used_seconds({"used_seconds": 99}) == 20.0 and V.rec_used_seconds(None) == 15.0


def test_the_daily_clip_knobs_override_the_plan_table_only_when_set(plans_on):
    base = {p: plans.rights(p)["video_clips_per_day"] for p in plans.ORDER}
    assert base == {"free": 3, "pro": 10, "max": 25}                                                # nothing set: the plan table, as before
    plans.set_config({**OPEN, "video_clips_per_day_pro": 100, "video_clips_per_day_max": 500})
    assert [plans.rights(p)["video_clips_per_day"] for p in plans.ORDER] == [3, 100, 500]
    assert plans.rights("max")["video_clips_per_video"] == plans.rights("max")["photos_per_video"]   # the per-video number is untouched (R241's total)
    plans.set_config({**OPEN, "video_clips_per_day_pro": 0})                                        # below the lowest: refused, the table stands
    assert plans.rights("pro")["video_clips_per_day"] == 10


def test_the_slot_is_stamped_with_the_knob_and_the_worker_cuts_exactly_that_much(vid_env, tmp_path):
    for knob, total in ((12, 30), (20, 31), (5, 32)):
        long30 = make_clip(tmp_path / f"l{total}.mp4", seconds=total)                                  # a different file each time: the same file twice is never analysed twice
        plans.set_config({**OPEN, "video_clip_seconds": knob})
        code, b = call("POST", body={"size_bytes": len(long30), "content_type": "video/mp4", "use_audio": True})
        assert code == 201 and b["used_seconds"] == float(knob) and b["max_bytes"] == V.max_bytes_for(knob)
        assert rec(b["id"])["used_seconds"] == knob                                                 # the worker has no access to the knob: it reads this
        vid_env["s3"].put_object(Bucket=BUCKET, Key=V.in_key(USER, b["id"]), Body=long30)
        code, _ = call("POST", cid=b["id"], analyse=True)
        assert code == 202
        import vidup_analyse as W
        W.handler({"user": USER, "clip": b["id"]})
        r = rec(b["id"])
        assert r["status"] == V.READY and float(r["duration"]) == float(knob) and float(r["source_duration"]) == float(total)
        assert r["audio_key"]                                                                        # the sound of the same seconds (the stand-in speech passed the checks)
    assert vid_env["m"].describe == 3 and vid_env["m"].vision == 3                                   # still ONE verdict and ONE description per clip whatever its length


def test_a_slot_above_the_knobs_allowance_is_refused_and_a_longer_knob_lets_a_bigger_file_in(vid_env):
    size = 200 * 1024 * 1024
    plans.set_config({**OPEN, "video_clip_seconds": 5})
    code, b = call("POST", body={"size_bytes": size, "content_type": "video/mp4", "use_audio": False})
    assert code == 413 and b["code"] == "too_big" and "150" in b["message"] and V.used_today(USER) == 0
    plans.set_config({**OPEN, "video_clip_seconds": 20})
    code, b = call("POST", body={"size_bytes": size, "content_type": "video/mp4", "use_audio": False})
    assert code == 201 and b["max_bytes"] == 300 * 1024 * 1024 and b["used_seconds"] == 20.0
    plans.set_config({**OPEN, "video_clip_seconds": 20})
    code, b = call("POST", body={"size_bytes": 301 * 1024 * 1024, "content_type": "video/mp4", "use_audio": False})
    assert code == 413 and "300" in b["message"]


def test_an_old_pending_record_without_the_field_is_cut_at_the_default(vid_env, tmp_path):
    import vidup_analyse as W
    long30 = make_clip(tmp_path / "l30.mp4", seconds=30, audio=False)
    code, b = call("POST", body={"size_bytes": len(long30), "content_type": "video/mp4", "use_audio": False})
    assert code == 201
    V._table().update_item(Key={"user_id": f"vidrec:{USER}", "day": b["id"]}, UpdateExpression="REMOVE used_seconds")   # a slot made before this change
    vid_env["s3"].put_object(Bucket=BUCKET, Key=V.in_key(USER, b["id"]), Body=long30)
    assert call("POST", cid=b["id"], analyse=True)[0] == 202
    W.handler({"user": USER, "clip": b["id"]})
    assert float(rec(b["id"])["duration"]) == V.USED_SECONDS == 15.0


def test_a_my_media_clip_made_for_a_shorter_knob_is_made_again_at_the_new_length(world, clips):   # noqa: F811
    mid, _ = add_raw(world, A, clips["long"])                                                       # 30 s, 160x120, no sound
    code, b = prepare(A, mid, start=1)
    assert code == 202
    cid = b["clip"]["id"]
    run_clip(cid)
    first = V.get_record(A, cid)
    assert first["status"] == V.READY and float(first["duration"]) == 15.0 and first["used_seconds"] == 15 and first["start"] == 1.0   # the default length from second 1
    code, b = prepare(A, mid, start=1)
    assert code == 200 and b["clip"]["id"] == cid                                                  # asked again: the same clip, nothing counted, nothing made
    plans.set_config({**OPEN, "video_clip_seconds": 8})
    code, b = prepare(A, mid, start=1)
    assert code == 200 and b["clip"]["id"] == cid                                                  # a shorter knob never shrinks a clip that exists (it is longer than asked)
    plans.set_config({**OPEN, "video_clip_seconds": 20})
    code, b = prepare(A, mid, start=1)
    assert code == 202 and b["clip"]["id"] != cid                                                  # a longer knob: the cached 15 s clip is not silently kept, a new one is made
    run_clip(b["clip"]["id"])
    second = V.get_record(A, b["clip"]["id"])
    assert second["status"] == V.READY and float(second["duration"]) == 20.0 and second["used_seconds"] == 20


def test_the_library_answers_report_the_live_length(plans_on, monkeypatch):
    from common import library_video_raw as raw
    monkeypatch.setenv("MEDIA_BUCKET", "media-bucket")
    plans.set_config({**OPEN, "video_clip_seconds": 12})
    assert int(V.used_seconds()) == 12 and raw.USED_SECONDS == 15
    row = {"sk": "m#" + "a" * 16, "dur": 30, "w": 640, "h": 360, "aud": True, "size_b": 1000, "added": "2026-11-30T10:00:00"}
    assert raw.video_json(USER, row)["used_seconds"] == 12


# ============================================================================ the Plan step: only the clips that fit reach the planner, the record is kept on the video
def _plan_step(plan_env, video_id, n_clips, seconds, minutes):
    from engine import awsio
    from engine.handlers import plan_handler
    seen = {}
    real = plan_handler.v3_director.direct

    def spy(*a, **k):
        seen["assets"] = [x["id"] for x in (k.get("video_assets") or [])]
        return real(*a, **k)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(plan_handler.v3_director, "direct", spy)
        out = plan_handler.handler({**start_video(plan_env, video_id), "video_assets": assets(n_clips, seconds), "target_minutes": minutes, "aspect": "9:16"}, None)
    item = plan_env.Table("Videos").get_item(Key={"video_id": video_id})["Item"]
    return out, item, awsio.get_json(item["plan_key"]), seen


def test_22_clips_of_15_s_in_30_s_the_planner_gets_the_ones_that_fit_and_nothing_fails(plan_env):
    out, item, plan, seen = _plan_step(plan_env, "cap-1", 22, 15.0, 0.5)
    assert out["plot"]["legit"] is True                                                             # no ClipDropped: the guarantee applies to the set that fits
    fit = ["V1", "V8", "V15", "V22"]                                                                # clips only: 25.5 s of pictures, 6 s a clip: four, spread evenly, the first and the last among them
    assert seen["assets"] == fit and [a["id"] for a in plan["video_assets"]] == fit
    shown = {b["scene"]["props"]["user_clip"] for b in plan["beats"] if b["scene"]["props"].get("user_clip")}
    assert shown == set(fit) and plan_mod.clips_missing(plan, plan["video_assets"]) == []
    assert item["media_used"] == {"photos_used": 0, "clips_used": 4, "total": 22}
    row = {**item, "status": "COMPLETE"}
    view = making.used_view(row, "es")
    assert view["left_out"] == {"count": 18} and view["left_out_line"] == "Tu video usa 4 de tus 22 fotos y videos, los que mejor encajan con su duración."
    assert making.used_view(item, "en") == {}                                                       # not finished: nothing shown


def test_3_clips_that_fit_are_all_used_and_no_left_out_line_is_made(plan_env):
    out, item, plan, seen = _plan_step(plan_env, "cap-2", 3, 5.0, 0.5)
    assert out["plot"]["legit"] is True and seen["assets"] == ["V1", "V2", "V3"] and [a["id"] for a in plan["video_assets"]] == ["V1", "V2", "V3"]
    assert item["media_used"] == {"photos_used": 0, "clips_used": 3, "total": 3}
    assert making.used_view({**item, "status": "COMPLETE"}, "en")["left_out"] == {"count": 0} and "left_out_line" not in making.used_view({**item, "status": "COMPLETE"}, "en")


def test_a_clip_with_speech_in_a_silent_beat_plays_whole_in_the_plan():
    a = assets(2, seconds=14.0, speech_every=1)
    plan, _ = plan_mod.validate_plan({"legit": True, "title": "T", "beats": [
        {"narration": "", "hold": 5.0, "scene": {"type": "clip", "props": {"user_clip": "V1", "alt": "people talk"}}},
        {"narration": "A spoken sentence that is long enough to count here.", "scene": {"type": "bullets", "props": {"heading": "H", "items": ["a", "b"]}}}]})
    plan_mod.ensure_video_clips(plan, a, "9:16", "1080p")
    first = next(b for b in plan["beats"] if b["scene"]["props"].get("user_clip") == "V1")
    assert first["silent"] is True and first["hold"] == 14.0                                         # not cut at the 8 s of an ordinary pause
    added = next(b for b in plan["beats"] if b["scene"]["props"].get("user_clip") == "V2")
    assert added["hold"] == 14.0                                                                     # a clip the planner left out: whole when people speak in it
    quiet = assets(1, seconds=14.0)
    plan2, _ = plan_mod.validate_plan(raw_plan([]))
    plan_mod.ensure_video_clips(plan2, quiet, "9:16", "1080p")
    assert next(b for b in plan2["beats"] if b["scene"]["props"].get("user_clip") == "V1")["hold"] == 6.0   # no speech: its first 6 s
    short = assets(1, seconds=4.0)
    plan3, _ = plan_mod.validate_plan(raw_plan([]))
    plan_mod.ensure_video_clips(plan3, short, "9:16", "1080p")
    assert next(b for b in plan3["beats"] if b["scene"]["props"].get("user_clip") == "V1")["hold"] == 4.0    # a short clip: exactly as before


def test_the_routes_return_the_left_out_line_for_a_finished_video_in_the_persons_language(cloud, monkeypatch):   # noqa: F811
    import get_video
    monkeypatch.setattr(get_video, "_bucket_region", lambda b: "us-west-2")
    ms_put(cloud, status="COMPLETE", video_id="done", with_plan=False, video_uri="s3://videomk.com/videos/u/done/r1.mp4", media_used={"photos_used": 30, "clips_used": 8, "total": 500})
    ms_put(cloud, status="COMPLETE", video_id="all", with_plan=False, video_uri="s3://videomk.com/videos/u/all/r1.mp4", media_used={"photos_used": 4, "clips_used": 1, "total": 5}, created_at="2026-11-27T11:00:00Z")
    ms_put(cloud, status="ASSETS_CREATION", video_id="busy", with_plan=False, media_used={"photos_used": 1, "clips_used": 0, "total": 9}, created_at="2026-11-27T12:00:00Z")
    code, body = ms_get(ms_event(video_id="done", locale="es"))
    assert code == 200 and body["used"] == {"photos": 30, "clips": 8, "total": 500} and body["left_out"] == {"count": 462}
    assert body["left_out_line"] == "Tu video usa 38 de tus 500 fotos y videos, los que mejor encajan con su duración."
    whole = ms_get(ms_event(video_id="all"))[1]
    assert whole["left_out"] == {"count": 0} and "left_out_line" not in whole
    code, busy = ms_get(ms_event(video_id="busy"))
    assert code == 409 and "left_out_line" not in busy and "used" not in busy                         # nothing while it is made
    code, listing = ms_list(ms_event(locale="en"))
    listed = {v["video_id"]: v for v in listing["items"]}
    assert code == 200 and listed["done"]["left_out_line"].startswith("Your video uses 38 of your 500") and "left_out_line" not in listed["all"] and "left_out_line" not in listed["busy"]
    assert "media_used" not in listed["done"]                                                       # the raw record never leaves the server


# ============================================================================ many clips: the planner's data does not travel in the workflow input
def test_a_clip_with_a_long_description_gives_the_planner_five_lines_each_with_its_own_second():
    lines = [f"line {i}" for i in range(1, 16)]
    a = V.assets_for_plan([{"clip_id": "c" * 32, "w": 1920, "h": 1080, "duration": 15.0, "lines": lines, "summary": "s", "audio_used": False}])[0]
    assert a["lines"] == ["line 1", "line 5", "line 8", "line 11", "line 15"] and a["line_at"] == [1, 5, 8, 11, 15]
    short = V.assets_for_plan([{"clip_id": "c" * 32, "w": 1920, "h": 1080, "duration": 4.0, "lines": lines[:4], "summary": "s", "audio_used": False}])[0]
    assert short["lines"] == lines[:4] and "line_at" not in short                                   # a short clip: exactly what it was
    from engine.v3.prompts import snippets
    block = snippets.clips_snippet([{**a, "audio": False, "speech": ""}], {"aspect": "16:9"})
    assert "second 1: line 1" in block and "second 8: line 8" in block and "second 15: line 15" in block and "second 5: line 5" in block and "second 4:" not in block


def test_120_clips_are_kept_in_s3_not_in_the_workflow_input_and_the_plan_step_reads_them_back(launch_env):
    L, s3 = launch_env
    ids = [f"{i:032x}" for i in range(1, 121)]
    for cid in ids:   # a clip with everything the planner is told about it: about 1.3 KB each, so 120 clips are over the 100 KB the workflow input should carry
        s3.put_object(Bucket="vidup-x", Key=V.mezz_key("u1", cid), Body=b"mp4")
        s3.put_object(Bucket="vidup-x", Key=V.audio_key("u1", cid), Body=b"m4a")
        V.put_record("u1", cid, {"status": V.READY, "w": 1920, "h": 1080, "duration": 15.0, "audio_used": True, "mezz_key": V.mezz_key("u1", cid), "audio_key": V.audio_key("u1", cid),
                                 "lines": [("a long line about what happens here " * 4)[:110]] * 15, "summary": ("the whole clip in one long sentence " * 6)[:160], "transcript": ("people say many words " * 30)[:400], "c_vidup": 0.004})
    opts = {"video_assets": list(ids)}
    err, extra = L.bring_video_clips("u1", "big1", opts, "en")
    assert err is None and extra["vidup_ids"] == ids
    assert opts["video_assets"] == [f"V{i}" for i in range(1, 121)] and opts["video_assets_key"] == "generation/v2/big1/assets/video_assets.json"   # ids only, and where the data is
    assert len(json.dumps(opts)) < 10_000                                                           # what travels in the input and the stored request
    stored = json.loads(s3.get_object(Bucket="assets-x", Key=opts["video_assets_key"])["Body"].read())
    assert [a["id"] for a in stored] == opts["video_assets"] and stored[119]["key"].endswith("uclip_V120.mp4")
    assert V.load_assets(opts, lambda key: json.loads(s3.get_object(Bucket="assets-x", Key=key)["Body"].read())) == stored
    few = {"video_assets": ids[:3]}
    L.bring_video_clips("u1", "small1", few, "en")
    assert "video_assets_key" not in few and all(isinstance(a, dict) for a in few["video_assets"])    # a few clips: in the input, exactly as before


def test_the_plan_step_reads_spilled_clip_data_and_decides_capacity_on_it(plan_env):   # noqa: F811
    from engine import awsio
    from engine.handlers import plan_handler
    data = assets(120, 5.0)
    awsio.put_json("generation/v2/big2/assets/video_assets.json", data)
    seen = {}
    real = plan_handler.v3_director.direct

    def spy(*a, **k):
        seen["assets"] = [x["id"] for x in (k.get("video_assets") or [])]
        return real(*a, **k)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(plan_handler.v3_director, "direct", spy)
        out = plan_handler.handler({**start_video(plan_env, "big2"), "video_assets": [a["id"] for a in data], "video_assets_key": "generation/v2/big2/assets/video_assets.json",
                                    "target_minutes": 3.0, "aspect": "9:16"}, None)
    assert out["plot"]["legit"] is True and len(seen["assets"]) == 30 and seen["assets"][0] == "V1" and seen["assets"][-1] == "V120"   # 153 s of pictures, 5 s a clip
    item = plan_env.Table("Videos").get_item(Key={"video_id": "big2"})["Item"]
    assert item["media_used"] == {"photos_used": 0, "clips_used": 30, "total": 120}
