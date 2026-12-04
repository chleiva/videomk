"""R227 task 2 (and 3): sources under 30 seconds, and the multi-video / no-photo contract. Audit of every place a tiny timeline could divide by zero, make no chunk, ask the model for a target longer than the source, or
meet a minimum segment length larger than the whole video; then the stage functions end to end on real ffmpeg videos of 12 s, 2 s and 1.2 s with a model stand-in (cost cap = the real cap of such a job).
No AWS, no network, no model, no cost. (A live smoke of a 15 s video is for the lead to run after the deploy.)"""
import json
import math
import os
import re

import pytest

import lv_api as A
import lv_handlers as H
from lv import chunks as lvchunks, cutlist, eta, frames, jobs, media, passes, pricing, scenes as lvscenes
from tests import lv_helpers as V
from tests.test_lv_api import RID, UP, USER, api, call, facts  # noqa: F401
from tests.test_lv_handlers import BUCKET as HB, JOB, env, run_all, transcribe_doc  # noqa: F401,E402

ORIG_PROBE_UPLOAD = A.probe_upload   # the api fixture replaces it with a fake

SHORT = {"12s": ((("testsrc", 6), ("smptebars", 6)), [{"start": 0.5, "end": 5.5, "speaker": "S1", "text": "Welcome to the show."}, {"start": 6.2, "end": 10.7, "speaker": "S1", "text": "Today we talk about bees."}]),
         "2s": ((("testsrc", 1), ("smptebars", 1)), [{"start": 0.2, "end": 1.8, "speaker": "S1", "text": "Hello there."}]),
         "1.2s": ((("testsrc", 1.2),), [{"start": 0.1, "end": 1.0, "speaker": "S1", "text": "Hi."}])}


@pytest.fixture(scope="module", params=list(SHORT))
def video(request, tmp_path_factory):
    scenes_, segs = SHORT[request.param]
    d = tmp_path_factory.mktemp("lv_short_" + request.param.replace(".", "_"))
    p = V.concat_video(str(d / "a.mp4"), scenes=scenes_, audio=True)
    dur = sum(x for _, x in scenes_)
    return {"path": p, "size": os.path.getsize(p), "dur": dur, "segs": segs, "name": request.param}


# ------------------------------------------------------------------------------------------------ the audit, pure
@pytest.mark.parametrize("secs", [1.0, 1.2, 2.0, 5.0, 12.0, 15.0, 29.9, 30.0])
def test_nothing_divides_by_zero_or_makes_no_chunk_for_a_short_source(secs):
    assert pricing.credits_for(secs / 60.0) == 1                                              # 1 credit minimum
    assert media.chunk_plan(secs) == [(0.0, secs)] and media.window_plan(secs) == [(0.0, secs)]
    ch = lvchunks.plan_chunks(secs)
    assert len(ch) == 1 and ch[0]["own_start"] == 0.0 and ch[0]["own_end"] == round(secs, 3)
    p50, p90 = eta.estimate(secs / 60.0, "1080p_h264", True, passes.default_target(secs) / 60.0)
    assert 0 < p50 < p90 and eta.note(p50, p90, "en") and eta.minutes_pair(p50, p90)["p50"] > 0
    est = pricing.estimate_cost(secs / 60.0, has_audio=True, cls="4k_hevc10", render_output_min=passes.default_target(secs) / 60.0)
    assert all(math.isfinite(v) and v >= 0 for v in est.values()) and est["total"] < 0.05     # far inside the job cap of such a job
    q = pricing.quote([{"minutes": secs / 60.0, "render_output_min": passes.default_target(secs) / 60.0}], plan="free")
    assert q["ok"] is True and q["credits"] == 1 and q["job_cap_usd"] > q["est_usd"]
    sc = [{"id": 0, "t0": 0.0, "t1": secs, "cut_score": None}]
    plan = frames.plan_samples(sc, secs)
    assert plan and all(0.0 <= s["t"] < secs for s in plan)


def test_the_default_target_is_never_longer_than_the_source_and_30_s_at_least_for_longer_ones():
    assert [passes.default_target(x) for x in (1.0, 12.0, 15.0, 29.9, 30.0, 31.0, 100.0, 299.0, 300.0, 3000.0, 7200.0)] == [1.0, 12.0, 15.0, 29.9, 30.0, 30.0, 30.0, 30.0, 30.0, 300.0, 300.0]


def test_a_12_second_source_validates_with_a_minimum_segment_of_2_s_and_a_snap_floor_of_10_s():
    speech = [{"start": 0.5, "end": 5.5, "speaker": "S1", "text": "a"}, {"start": 6.2, "end": 10.7, "speaker": "S1", "text": "b"}]
    pauses = [[5.5, 6.2, 1], [10.7, 11.5, 1]]
    for segs in ([{"start_s": 0, "end_s": 12, "importance": 3, "reason": "all"}], [{"start_s": 1, "end_s": 4, "importance": 3, "reason": "a"}, {"start_s": 6, "end_s": 11.9, "importance": 3, "reason": "b"}],
                 [{"start_s": 0, "end_s": 1.5, "importance": 3, "reason": "short"}], [{"start_s": 5, "end_s": 40, "importance": 3, "reason": "past the end"}]):
        v = cutlist.validate_selection(segs, 12.0, passes.default_target(12.0), cuts=[6.0], speech=speech, mode="summary", pauses=pauses)
        assert v["segments"], segs
        assert all(0.0 <= s["start_s"] < s["end_s"] <= 12.0 for s in v["segments"])
        cl = cutlist.build_cut_list(v["segments"], 12.0)
        assert cl and all(0.0 <= c["src_start"] < c["src_end"] <= 12.0 for c in cl) and cl[-1]["out_end"] <= 12.0 + 1e-6
    # the snapping keeps min(its own length, 10 s): a 12 s segment can move by 2 s at most, a 6 s one not at all inside its own length
    v = cutlist.validate_selection([{"start_s": 0, "end_s": 12, "importance": 3, "reason": "all"}], 12.0, 12.0, speech=speech, mode="summary", pauses=pauses)
    assert v["segments"][0]["end_s"] - v["segments"][0]["start_s"] >= 10.0


def test_when_nothing_can_be_chosen_a_short_video_is_used_whole_a_long_one_is_not():
    for dur in (1.2, 2.0, 12.0, 30.0):
        v = cutlist.validate_selection([], dur, passes.default_target(dur), mode="summary")
        assert [(s["start_s"], s["end_s"]) for s in v["segments"]] == [(0.0, round(dur, 2))] and "used whole" in v["notes"][0]
        assert cutlist.build_cut_list(v["segments"], dur)[0]["src_end"] == dur
    assert cutlist.validate_selection([], 45.0, 30.0, mode="summary")["segments"] == []        # unchanged: an empty choice for a longer video is still the old refusal
    assert cutlist.validate_selection([{"start_s": 1, "end_s": 1.5, "importance": 3, "reason": "tiny"}], 1.8, None)["segments"][0]["end_s"] == 1.8


def test_a_target_longer_than_the_source_is_the_source():
    seen = []

    def llm(system, user, **kw):
        seen.append(user)
        return json.dumps({"mode": "summary", "segments": [{"start_s": 0, "end_s": 12, "importance": 3, "reason": "r"}], "notes": ""}), {"model": "m", "tokens_in": 1, "tokens_out": 1, "cost_usd": 0.001, "stop_reason": "end_turn"}
    from lv.ledger import Ledger
    ents = [{"id": "e1", "start_s": 0.0, "end_s": 12.0, "importance": 3, "title": "t", "summary": "s", "speakers": []}]
    for asked, shown in ((None, "12"), (120.0, "12"), (8.0, "8")):
        passes.selection_pass(ents, 12.0, Ledger(cap_usd=1.0), target_s=asked, llm_call=llm)
        assert f"Target length: about {shown} seconds. The video is 12 seconds long." in seen[-1]


def test_the_quote_of_a_short_video_and_the_shortest_source(api, monkeypatch):
    st, b = call("POST /long-videos/quote", {"videos": [{"minutes": 0.25}]})              # 15 s
    assert st == 200 and b["ok"] is True and b["credits"] == 1 and b["eta_seconds_p50"] > 0
    assert A._render_minutes([{"minutes": 0.25}], 120.0, True) == pytest.approx(0.25) and A._render_minutes([{"minutes": 0.25}], None, True) == pytest.approx(0.25)   # a target is never longer than the video
    assert A._render_minutes([{"minutes": 20.0}], None, True) == pytest.approx(2.0)       # unchanged for a normal video: 10 %
    assert call("POST /long-videos/quote", {"videos": [{"minutes": 0.0166}]})[0] == 400   # under one second
    from common import lv_plan
    assert lv_plan.MIN_SOURCE_SECONDS == 1.0 and lv_plan.capabilities("pro", False)["min_source_seconds"] == 1.0


def test_an_uploaded_file_under_one_second_is_unreadable(api, monkeypatch):
    monkeypatch.setattr(A, "bucket", lambda: "lv-api-bucket")
    api.s3.put_object(Bucket="lv-api-bucket", Key=f"orig/{USER}/{UP}", Body=b"x" * 2000)
    monkeypatch.setattr(A.media, "probe", lambda url, size_bytes=None: {"duration_s": 0.6, "has_video": True, "has_audio": False, "width": 320, "height": 180})
    monkeypatch.setattr(A, "source_url", lambda key: "http://x")
    with pytest.raises(ValueError):
        ORIG_PROBE_UPLOAD(USER, UP)
    monkeypatch.setattr(A.media, "probe", lambda url, size_bytes=None: {"duration_s": 1.2, "has_video": True, "has_audio": False, "width": 320, "height": 180})
    assert ORIG_PROBE_UPLOAD(USER, UP)["minutes"] == pytest.approx(0.02)


# ------------------------------------------------------------------------------------------------ the stages end to end on a real short video
def _short_llm(selection):
    meta = {"model": "global.anthropic.claude-sonnet-5-5", "tokens_in": 3000, "tokens_out": 300, "cost_usd": 0.01, "stop_reason": "end_turn"}

    def call_(system, user, **kw):
        if "Window:" in user:
            a, b = (float(x) for x in re.search(r"Window: ([\d.]+) to ([\d.]+) seconds", user).groups())
            return json.dumps({"language": "en", "entries": [{"start_s": a, "end_s": b, "title": "all", "summary": "a short clip", "speakers": [], "topics": [], "importance": 3}]}), dict(meta)
        return json.dumps({"mode": "summary", "segments": selection, "notes": ""}), dict(meta)
    return call_


def _prepare(env, video, selection, target=0):
    env.tc.doc = transcribe_doc(video["segs"])
    H._clients["llm"] = lambda s, u, **kw: (env.calls.append(u), _short_llm(selection)(s, u, **kw))[1]
    minutes = video["dur"] / 60.0
    cap = jobs.cap_for_videos([{"minutes": minutes}])                                  # the REAL cap of a job this short (about USD 0.05)
    jobs.set_job(env.t, JOB, cap_usd=cap)
    env.t.update_item(Key={"job_id": JOB}, UpdateExpression="SET videos[0].minutes = :m", ExpressionAttributeValues={":m": __import__("decimal").Decimal(str(round(minutes, 6)))})
    env.ctx.update(cap_usd=cap, target_s=target, prompt="")
    return cap


def test_a_short_video_goes_through_every_stage_inside_its_own_cost_cap(env, video):
    d = video["dur"]
    cap = _prepare(env, video, [{"start_s": 0, "end_s": d, "importance": 4, "reason": "all of it"}])
    st = run_all(env)
    res = json.loads(env.s3.get_object(Bucket=HB, Key=f"res/{JOB}/v1/result.json")["Body"].read())
    assert res["cut_list"] and all(0.0 <= c["src_start"] < c["src_end"] <= d + 1e-6 for c in res["cut_list"])
    assert st["rendered"]["ok"] and abs(st["rendered"]["duration_s"] - st["select"]["expected_out_s"]) < 0.3
    assert st["select"]["target_s"] == pytest.approx(d, abs=0.01)                      # the default target of a source under 30 s is the source
    row = jobs.get(env.t, JOB)
    assert row["vids"]["v1"]["status"] == "done" and int(row["committed_micros"]) / 1e6 < cap and len(env.tc.started) <= 1
    assert H.settle({"job_id": JOB})["state"] == "done" and env.refunds == []


def test_a_short_video_whose_selection_is_unusable_is_summarised_as_itself(env, video):
    d = video["dur"]
    _prepare(env, video, [{"start_s": 50, "end_s": 90, "importance": 3, "reason": "outside the video"}, {"start_s": d, "end_s": d, "importance": 3, "reason": "empty"}], target=120)
    st = run_all(env)
    assert st["select"]["segments"] == 1 and st["select"]["target_s"] == pytest.approx(d, abs=0.01)   # a 120 s target on a short video is the video's own length
    cl = json.loads(env.s3.get_object(Bucket=HB, Key=f"work/{JOB}/v1/cut_list.json")["Body"].read())["segments"]
    assert len(cl) == 1 and cl[0]["src_start"] == 0.0 and cl[0]["src_end"] == pytest.approx(d, abs=0.01)
    assert st["rendered"]["ok"]


# ------------------------------------------------------------------------------------------------ task 3: several videos, no photos
def test_up_to_four_videos_one_summary_each_priced_per_video_and_five_are_refused(api, monkeypatch):
    sizes = iter([12.0, 4.9, 40.0 / 60.0, 29.0])
    monkeypatch.setattr(A, "probe_upload", lambda user, uid: facts(minutes=next(sizes)))
    ups = [f"{c * 32}.mp4" for c in "abcd"]
    st, b = call("POST /long-videos", {"videos": [{"upload_id": u} for u in ups], "client_request_id": RID})
    assert st == 202 and b["videos"] == 4 and b["credits"]["reserved"] == 3 + 1 + 1 + 6
    inp = api.sf.started[0][2]
    assert [(v["video_id"], v["credits"]) for v in inp["videos"]] == [("v1", 3), ("v2", 1), ("v3", 1), ("v4", 6)]          # one branch, one result, one price per video
    assert [p["video_id"] for p in b["progress"]] == ["v1", "v2", "v3", "v4"]
    # R230/R231 (38ef6b6b, 30 Nov 2026): the fixed cap of four videos is gone. The number is the plan's (the launcher's `max_videos`; tests/test_many_photos_r230.py) and, where the
    # plan cannot be read as in this fixture, the technical backstop A.MAX_VIDEOS. One more than that is refused with its own code and the real numbers, before any file is
    # probed (the probe here has no fifth answer: it would raise) and before anything is reserved or started. The test's name keeps its old count (the evidence ledger refers to it).
    assert A.MAX_VIDEOS == 500   # R241: the technical ceiling of photos and videos together
    assert A._cap_videos(None) == A.MAX_VIDEOS and A._cap_videos({"max_videos": 4}) == 4
    over = [{"upload_id": f"{k:032x}.mp4"} for k in range(A.MAX_VIDEOS + 1)]
    st, b = call("POST /long-videos", {"videos": over, "client_request_id": "client-request-0202"})
    assert st == 400 and b == {"code": "too_many_videos", "message": f"You can use up to {A.MAX_VIDEOS} videos at once. Choose {A.MAX_VIDEOS} or fewer (you picked {A.MAX_VIDEOS + 1})."}
    assert len(api.sf.started) == 1
    r = A._facts_from_request(USER, [{"upload_id": u} for u in ups + ["e" * 32 + ".mp4"]], "en", 4)   # an account whose plan allows four: five are refused, as before
    assert r["statusCode"] == 400 and json.loads(r["body"])["code"] == "too_many_videos"


@pytest.mark.parametrize("body", [{"videos": [{"upload_id": "a" * 32 + ".jpg"}]}, {"videos": [{"upload_id": "a" * 32 + ".png"}]}, {"videos": [{"upload_id": "a" * 32 + ".heic"}]}, {"photos": ["p1"]}, {"media": ["p1"], "videos": []}])
def test_photos_are_not_accepted_by_long_videos(api, body):
    assert call("POST /long-videos", {**body, "client_request_id": RID})[0] == 400 and call("POST /long-videos/quote", body)[0] == 400
    assert api.la.calls == [] and api.sf.started == []
    st, b = call("POST /long-videos/upload-slot", {"size_bytes": 5_000_000, "content_type": "image/jpeg"})
    assert st == 400
