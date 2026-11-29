"""R227 (R226 owner requirement, G1): the optional TRIM of a long video, any length, in source time. Pure rules, range maths, property tests (no emitted chunk, window, scene, selection or cut lies outside the range), the API
(quote and start: price and plan limit follow the trimmed length, 400 `bad_trim`, idempotency, resume with the stored trim, eta by trimmed minutes) and the stage functions on a real ffmpeg video (only the range is transcribed,
scanned and rendered; the cut list and the result stay in source seconds). Moto, fakes, recorded-style model replies; no AWS, no network, no cost."""
import json
import random
import re

import pytest

import lv_api as A
import lv_handlers as H
from lv import chunks as lvchunks, cutlist, frames, jobs, media, passes, pricing, scenes as lvscenes, trim as T
from tests.test_lv_api import BUCKET, RID, UP, USER, api, call, facts  # noqa: F401  (fixture and helpers of the slice-3 API tests)
from tests.test_lv_api_slice4 import fail_video, recovery, resume  # noqa: F401
from tests.test_lv_handlers import BUCKET as HB, JOB, env, run_all, transcribe_doc, video  # noqa: F401  (fixtures of the stage tests)


# ------------------------------------------------------------------------------------------------ the rules
def test_trim_rules():
    assert T.parse(None, 600) is None
    assert T.parse({"start_s": 10, "end_s": 70}, 600) == {"start_s": 10.0, "end_s": 70.0}
    assert T.parse({"start_s": 10.12345, "end_s": 70}, 600) == {"start_s": 10.123, "end_s": 70.0}                  # milliseconds
    assert T.parse({"start_s": 10, "end_s": 601.5}, 600) == {"start_s": 10.0, "end_s": 600.0}                      # the end is clamped inside the tolerance
    for bad in ({"start_s": 10, "end_s": 10}, {"start_s": 20, "end_s": 10}, {"start_s": -1, "end_s": 30}, {"start_s": 600, "end_s": 700}, {"start_s": 700, "end_s": 800},
                {"start_s": 10, "end_s": 603.1}, {"start_s": 10, "end_s": 14.9}, {"start_s": "1", "end_s": 30}, {"start_s": True, "end_s": 30}, {"start_s": 1}, {"end_s": 30}, [], "x", 5,
                {"start_s": float("nan"), "end_s": 30}, {"start_s": 1, "end_s": float("inf")}):
        with pytest.raises(T.BadTrim):
            T.parse(bad, 600)
    assert T.parse({"start_s": 0, "end_s": 600}, 600) is None and T.parse({"start_s": 0.03, "end_s": 599.97}, 600) is None   # the whole file is no trim
    assert T.parse({"start_s": 0, "end_s": 3}, 3) is None                                                         # a source under 5 s may be taken whole
    with pytest.raises(T.BadTrim):
        T.parse({"start_s": 1, "end_s": 3}, 3)                                                                     # but not shorter than itself
    assert T.parse({"start_s": 0, "end_s": 5}, 600) == {"start_s": 0.0, "end_s": 5.0}                             # exactly the minimum
    assert T.span(600, None) == (0.0, 600.0) and T.span(600, {"start_s": 5, "end_s": 50}) == (5.0, 50.0) and T.trimmed_minutes(7200, {"start_s": 3600, "end_s": 5100}) == 25.0


# ------------------------------------------------------------------------------------------------ the range maths
def test_a_25_minute_trim_of_a_2_hour_file_chunks_from_its_start():
    ch = lvchunks.plan_chunks(1500.0, start=3600.0)
    assert [(c["start"], c["end"]) for c in ch] == [(3600.0, 4200.0), (4198.0, 4800.0), (4798.0, 5100.0)]
    assert [(c["own_start"], c["own_end"]) for c in ch] == [(3600.0, 4199.0), (4199.0, 4799.0), (4799.0, 5100.0)]
    assert media.window_plan(1500.0, start=3600.0) == [(3600.0, 5100.0)]
    assert media.window_plan(4000.0, start=100.0) == [(100.0, 1900.0), (1840.0, 3700.0), (3640.0, 4100.0)]           # 30-minute windows with a 60 s overlap, the last ends at the trim end
    # the old behaviour is untouched
    assert lvchunks.plan_chunks(1500.0) == lvchunks.plan_chunks(1500.0, start=0.0) and lvchunks.plan_chunks(1500.0)[0]["own_start"] == 0.0 and lvchunks.plan_chunks(1500.0)[-1]["own_end"] == 1500.0
    # a tail under a fifth of a chunk joins the previous chunk (as for a whole file): 610 s -> one chunk
    assert [(c["start"], c["end"]) for c in lvchunks.plan_chunks(610.0, start=50.0)] == [(50.0, 660.0)]


def test_property_no_chunk_or_window_lies_outside_the_range_and_every_moment_has_one_owner():
    rng = random.Random(227)
    for _ in range(400):
        dur = rng.choice([5.0, 12.0, 119.9, 600.0, 610.0, 721.0, 1800.0, 1859.0, 3600.0, rng.uniform(5, 7200)])
        t0 = round(rng.uniform(0, 7200 - dur), 3)
        t1 = round(t0 + dur, 3)
        ch = lvchunks.plan_chunks(t1 - t0, start=t0)
        assert ch[0]["start"] == t0 and ch[0]["own_start"] == t0 and ch[-1]["end"] == t1 and ch[-1]["own_end"] == t1
        for i, c in enumerate(ch):
            assert t0 <= c["start"] < c["end"] <= t1 and c["start"] <= c["own_start"] < c["own_end"] <= c["end"]
            if i:
                assert c["own_start"] == ch[i - 1]["own_end"] and c["start"] < ch[i - 1]["end"]                    # contiguous ownership, overlapping reads
        for _ in range(20):
            t = rng.uniform(t0, t1 - 1e-6)
            owners = [c["index"] for c in ch if c["own_start"] <= t < c["own_end"]]
            assert len(owners) == 1 and lvchunks.owner_index(ch, t) == owners[0]
        w = media.window_plan(t1 - t0, start=t0)
        assert w[0][0] == t0 and abs(w[-1][1] - t1) < 1e-6 and all(t0 <= a < b <= t1 + 1e-6 for a, b in w)


def test_scene_cuts_of_all_chunks_merge_inside_the_range_only():
    t0, t1 = 3600.0, 5100.0
    ch = lvchunks.plan_chunks(t1 - t0, start=t0)
    res = [{"cuts": [[3590.0, 0.5, "cut"], [3600.0, 0.5, "cut"], [3700.0, 0.4, "cut"], [4198.9, 0.5, "cut"]]}, {"cuts": [[4199.2, 0.4, "cut"], [4500.0, 0.6, "cut"], [4798.9, 0.3, "cut"]]},
           {"cuts": [[4799.2, 0.35, "cut"], [5000.0, 0.7, "cut"], [5100.0, 0.5, "cut"], [5200.0, 0.9, "cut"]]}]   # the cuts at 4199 and 4799 are seen by both neighbours of a join: one cut each
    cuts = lvscenes.merge_chunk_cuts(ch, res, t1, t0)
    assert all(t0 < c[0] < t1 for c in cuts) and [round(c[0]) for c in cuts] == [3700, 4199, 4500, 4799, 5000]
    sc = lvscenes.scenes_from_cuts(cuts, t1, t0)
    assert sc[0]["t0"] == t0 and sc[-1]["t1"] == t1 and all(a["t1"] == b["t0"] for a, b in zip(sc, sc[1:]))
    assert lvscenes.scenes_from_cuts([], 100.0)[0]["t0"] == 0.0                                                    # no trim: from 0, as before


# ------------------------------------------------------------------------------------------------ the cut list never leaves the range
def _random_case(rng):
    dur = rng.uniform(8, 7200)
    t0 = round(rng.uniform(0, dur - 5), 3)
    t1 = round(rng.uniform(t0 + 5, dur), 3)
    cuts = sorted(rng.uniform(t0, t1) for _ in range(rng.randint(0, 40)))
    speech = []
    t = t0
    while t < t1 - 1:
        s = t + rng.uniform(0.2, 6)
        e = min(t1, s + rng.uniform(0.6, 9))
        if e - s > 0.3:
            speech.append({"start": round(s, 2), "end": round(e, 2), "speaker": "S1", "text": "x"})
        t = e + rng.uniform(0.0, 4)
    pauses = [[round(a["end"], 2), round(min(t1, a["end"] + rng.uniform(0.25, 1.5)), 2), rng.randint(0, 1)] for a in speech[:-1]]
    segs = []
    for _ in range(rng.randint(0, 25)):      # the model may answer anywhere in the whole file, backwards, tiny or empty
        a = rng.uniform(-50, dur + 50)
        segs.append({"start_s": a, "end_s": a + rng.choice([0.0, 0.5, 2.0, rng.uniform(1, 300), rng.uniform(-5, 20)]), "importance": rng.randint(1, 5), "reason": "r"})
    return t0, t1, cuts, speech, pauses, segs


def test_property_no_selection_or_cut_lies_outside_the_range():
    rng = random.Random(2271)
    for n in range(300):
        t0, t1, cuts, speech, pauses, segs = _random_case(rng)
        target = rng.choice([None, 30.0, 90.0, rng.uniform(5, 600), (t1 - t0) * 2])
        mode = rng.choice(["summary", "highlights", "parts", "extract"])
        val = cutlist.validate_selection(segs, t1, target, cuts=cuts, speech=speech, mode=mode, pauses=pauses if n % 2 else [], start_s=t0)
        ss = val["segments"]
        for s in ss:
            assert t0 <= s["start_s"] < s["end_s"] <= t1, (n, s, t0, t1)
        assert all(ss[i + 1]["start_s"] >= ss[i]["end_s"] - 1e-6 for i in range(len(ss) - 1)), n
        cl = cutlist.build_cut_list(ss, t1, start_s=t0)
        for c in cl:
            assert t0 <= c["src_start"] < c["src_end"] <= t1 and c["out_end"] > c["out_start"], (n, c)
        assert all(cl[i + 1]["src_start"] >= cl[i]["src_end"] - 1e-6 for i in range(len(cl) - 1)), n
        assert T.clamp_segments(cl, t0, t1, keys=("src_start", "src_end")) == cl                                    # the last guard before the render has nothing left to do
        assert all(c["out_end"] == pytest.approx(cl[i + 1]["out_start"], abs=1e-3) for i, c in enumerate(cl[:-1]))


def test_a_selection_outside_the_range_is_dropped_and_one_across_its_edge_is_cut_at_it():
    segs = [{"start_s": 0, "end_s": 40, "importance": 3, "reason": "before"}, {"start_s": 90, "end_s": 130, "importance": 3, "reason": "across the start"}, {"start_s": 300, "end_s": 330, "importance": 3, "reason": "inside"},
            {"start_s": 560, "end_s": 700, "importance": 3, "reason": "across the end"}, {"start_s": 800, "end_s": 900, "importance": 3, "reason": "after"}]
    val = cutlist.validate_selection(segs, 600.0, None, start_s=100.0)
    assert [(s["start_s"], s["end_s"]) for s in val["segments"]] == [(100.0, 130.0), (300.0, 330.0), (560.0, 600.0)]
    cl = cutlist.build_cut_list(val["segments"], 600.0, start_s=100.0)
    assert cl[0]["src_start"] == 100.0 and cl[-1]["src_end"] == 600.0                                              # the pad is clipped at the range, not at 0 and the file end
    # without a range the same call behaves as before
    assert cutlist.build_cut_list([{"start_s": 0.0, "end_s": 10.0}], 28.0)[0]["src_start"] == 0.0


def test_the_selection_prompt_names_the_part_only_when_there_is_a_trim_and_a_target_is_never_longer_than_the_video():
    entries = [{"id": "e1", "start_s": 10.0, "end_s": 26.0, "importance": 3, "title": "t", "summary": "s", "speakers": []}]
    assert "The video is 28 seconds long." in passes.selection_user(entries, 28.0, "w", 20.0)
    u = passes.selection_user(entries, 16.0, "w", 16.0, span=(10.0, 26.0))
    assert "from second 10 to second 26 (16 seconds)" in u and "The video is" not in u
    seen = []

    def llm(system, user, **kw):
        seen.append(user)
        return json.dumps({"mode": "summary", "segments": [], "notes": ""}), {"model": "m", "tokens_in": 10, "tokens_out": 5, "cost_usd": 0.001, "stop_reason": "end_turn"}
    from lv.ledger import Ledger
    out = passes.selection_pass(entries, 12.0, Ledger(cap_usd=1.0), target_s=120.0, llm_call=llm)
    assert out["target_s"] == 12.0 and "Target length: about 12 seconds" in seen[0]


# ------------------------------------------------------------------------------------------------ price and limits follow the trimmed length
def test_price_and_plan_limit_follow_the_trimmed_length():
    q = pricing.quote([{"minutes": 25.0}], plan="pro")
    assert q["credits"] == 5 and q["ok"] is True
    assert pricing.quote([{"minutes": 120.0}], plan="pro")["ok"] is False                                          # the whole 2 h file is over Pro's 30 minutes
    assert pricing.quote([{"minutes": 31.4}], plan="pro")["ok"] is True and pricing.quote([{"minutes": 31.6}], plan="pro")["ok"] is False   # the usual tolerance, on the trimmed length
    assert pricing.quote([{"minutes": 100.0}], plan="max")["credits"] == 20 and pricing.quote([{"minutes": 5.0 / 60}], plan="free")["credits"] == 1


def test_quote_prices_the_trimmed_length_of_a_2_hour_file_and_refuses_the_whole_one(api, monkeypatch):
    monkeypatch.setattr(A, "probe_upload", lambda user, uid: facts(minutes=120.0))
    st, b = call("POST /long-videos/quote", {"videos": [{"upload_id": UP}]})
    assert st == 200 and b["ok"] is False and b["credits"] == 24
    st, b = call("POST /long-videos/quote", {"videos": [{"upload_id": UP, "trim": {"start_s": 3600, "end_s": 5100}}]})
    assert st == 200 and b["ok"] is True and b["issues"] == [] and b["credits"] == 5 and b["videos"][0]["minutes"] == 25.0 and b["videos"][0]["credits"] == 5
    assert b["videos"][0]["trim"] == {"start_s": 3600.0, "end_s": 5100.0, "duration_s": 1500.0} and b["videos"][0]["source_minutes"] == 120.0
    assert b["eta_minutes"]["p50"] > 0 and b["eta_minutes"]["p90"] >= b["eta_minutes"]["p50"] and b["eta_minutes"]["p50"] == pytest.approx(b["eta_seconds_p50"] / 60.0, abs=0.06)
    # the same before the upload, by minutes
    st, b2 = call("POST /long-videos/quote", {"videos": [{"minutes": 120, "trim": {"start_s": 3600, "end_s": 5100}}]})
    assert st == 200 and b2["ok"] is True and b2["credits"] == 5
    # the time follows the trimmed minutes: 6 minutes of a 2-hour file is a faster job than the whole file
    st, whole = call("POST /long-videos/quote", {"videos": [{"minutes": 120}]})
    st, small = call("POST /long-videos/quote", {"videos": [{"minutes": 120, "trim": {"start_s": 0, "end_s": 360}}]})
    assert small["eta_seconds_p50"] < whole["eta_seconds_p50"] and small["credits"] == 2
    # a trim over the limit is still a plan issue (the app offers the plan change)
    st, over = call("POST /long-videos/quote", {"videos": [{"upload_id": UP, "trim": {"start_s": 0, "end_s": 3600}}]})
    assert over["ok"] is False and over["credits"] == 12


@pytest.mark.parametrize("trim", [{"start_s": 10, "end_s": 10}, {"start_s": 50, "end_s": 20}, {"start_s": -5, "end_s": 100}, {"start_s": 7300, "end_s": 7400}, {"start_s": 100, "end_s": 7300}, {"start_s": 100, "end_s": 103},
                                  {"start_s": "a", "end_s": 100}, {"start_s": 1}, [1, 2], "all", 7])
def test_a_bad_trim_is_400_bad_trim_on_quote_and_start_and_charges_nothing(api, monkeypatch, trim):
    monkeypatch.setattr(A, "probe_upload", lambda user, uid: facts(minutes=120.0))
    st, b = call("POST /long-videos/quote", {"videos": [{"upload_id": UP, "trim": trim}]})
    assert st == 400 and b["code"] == "bad_trim" and "5 seconds" in b["message"]
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP, "trim": trim}], "client_request_id": RID})
    assert st == 400 and b["code"] == "bad_trim" and api.la.calls == [] and api.sf.started == [] and jobs.get(api.t, jobs.job_id_for(USER, RID)) is None
    es = A.handler({"routeKey": "POST /long-videos/quote", "body": json.dumps({"videos": [{"upload_id": UP, "trim": trim}]}), "headers": {"x-locale": "es"}, "pathParameters": {},
                    "requestContext": {"authorizer": {"jwt": {"claims": {"sub": USER}}}}})
    assert es["statusCode"] == 400 and "parte del video" in json.loads(es["body"])["message"]


def test_an_end_a_little_past_the_video_is_clamped_and_a_whole_range_is_no_trim(api, monkeypatch):
    monkeypatch.setattr(A, "probe_upload", lambda user, uid: facts(minutes=10.0))
    st, b = call("POST /long-videos/quote", {"videos": [{"upload_id": UP, "trim": {"start_s": 60, "end_s": 601.4}}]})
    assert st == 200 and b["videos"][0]["trim"]["end_s"] == 600.0 and b["videos"][0]["minutes"] == 9.0
    st, b = call("POST /long-videos/quote", {"videos": [{"upload_id": UP, "trim": {"start_s": 0, "end_s": 600}}]})
    assert st == 200 and "trim" not in b["videos"][0] and b["videos"][0]["minutes"] == 10.0 and b["credits"] == 2


def test_start_with_a_trim_reserves_the_trimmed_credits_and_stores_the_trim(api, monkeypatch):
    monkeypatch.setattr(A, "probe_upload", lambda user, uid: facts(minutes=120.0))
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP, "name": "offsite.mp4", "trim": {"start_s": 3600, "end_s": 5100}}], "client_request_id": RID, "prompt": "decisions"})
    assert st == 202 and b["credits"] == {"reserved": 5, "refunded": 0, "charged": 5}
    jid = b["id"]
    arn, name, inp = api.sf.started[0]
    assert inp["videos"] == [{"video_id": "v1", "key": f"orig/{USER}/{UP}", "credits": 5}] and inp["cap_usd"] == pytest.approx(0.05 + 0.025 * 25)
    row = jobs.get(api.t, jid)
    v = row["videos"][0]
    assert float(v["minutes"]) == 25.0 and float(v["source_minutes"]) == 120.0 and {k: float(x) for k, x in v["trim"].items()} == {"start_s": 3600.0, "end_s": 5100.0} and int(v["credits"]) == 5
    # the list shows what was priced and says it was trimmed; the job answer carries no trim detail beyond that
    import time
    assert A._list_item(row, "en", time.time())["source"] == {"videos": 1, "minutes": 25.0, "name": "offsite.mp4", "trimmed": True}
    # the same request id again (a retry of the app): the first job, even if the second request says another range
    st, again = call("POST /long-videos", {"videos": [{"upload_id": UP, "trim": {"start_s": 0, "end_s": 600}}], "client_request_id": RID})
    assert st == 200 and again["duplicate"] is True and again["id"] == jid and len(api.sf.started) == 1 and [c[0] for c in api.la.calls] == ["reserve"]
    assert float(jobs.get(api.t, jid)["videos"][0]["trim"]["start_s"]) == 3600.0                                    # nothing was rewritten


def test_the_whole_2_hour_file_is_refused_on_start_by_the_plan_but_the_trim_goes_through(api, monkeypatch):
    from common import lv_credits
    from lv import credits as lvcredits
    monkeypatch.setattr(A, "probe_upload", lambda user, uid: facts(minutes=120.0))

    def real_limits(user, job, videos, ctx=None, tz=None, client=None):   # the launcher's own rule, on the minutes it is given (pro plan)
        q = pricing.quote(videos, plan="pro")
        if [i for r in q["videos"] for i in r["issues"]]:
            return {"ok": False, "code": "plan_limit", "plan": "pro", "max_minutes": 30, "issues": ["x"]}
        return {"ok": True, "credits": q["credits"], "plan": "pro"}
    monkeypatch.setattr(lvcredits, "reserve", real_limits)
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "client-request-0101"})
    assert st == 403 and b["code"] == "plan_limit"
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP, "trim": {"start_s": 600, "end_s": 2100}}], "client_request_id": "client-request-0102"})
    assert st == 202 and b["credits"]["reserved"] == 5 and lv_credits is not None


def test_resume_uses_the_stored_trim_and_charges_the_trimmed_credits_again(api, recovery, monkeypatch):
    from lv import credits as lvcredits
    monkeypatch.setattr(A, "probe_upload", lambda user, uid: facts(minutes=120.0))
    jid = call("POST /long-videos", {"videos": [{"upload_id": UP, "trim": {"start_s": 3600, "end_s": 5100}}], "client_request_id": RID})[1]["id"]
    seen = []
    first = lvcredits.reserve

    def spy(user, job, videos, ctx=None, tz=None, client=None):
        seen.append((job, [dict(v) for v in videos]))
        return first(user, job, videos, ctx=ctx, tz=tz, client=client)
    monkeypatch.setattr(lvcredits, "reserve", spy)
    fail_video(api, jid)
    st, r = resume(jid)
    assert st == 202 and r["resumed"] is True
    assert seen[0][0] == f"{jid}~r1" and seen[0][1][0]["minutes"] == pytest.approx(25.0) and api.la.settled[0] == (jid, "v1", 5, "failed")
    row = jobs.get(api.t, jid)
    assert {k: float(x) for k, x in row["videos"][0]["trim"].items()} == {"start_s": 3600.0, "end_s": 5100.0}        # the row is the trim's home: the first stage of the new execution reads it from there
    assert api.sf.started[-1][2]["videos"] == [{"video_id": "v1", "key": f"orig/{USER}/{UP}", "credits": 5}]


# ------------------------------------------------------------------------------------------------ the stages, on a real video and real ffmpeg
def _llm_in_source_time(selection):
    """A model stand-in that answers in the seconds it is shown: the timeline in 8 s entries over the window it is given, the selection as given (it may point outside the range)."""
    meta = {"model": "global.anthropic.claude-sonnet-5-5", "tokens_in": 3000, "tokens_out": 300, "cost_usd": 0.006, "stop_reason": "end_turn"}

    def call_(system, user, **kw):
        if "Window:" in user:
            a, b = (float(x) for x in re.search(r"Window: ([\d.]+) to ([\d.]+) seconds", user).groups())
            ents, t = [], a
            while t < b - 0.5:
                e = min(b, t + 8)
                ents.append({"start_s": t, "end_s": e, "title": f"part {len(ents)}", "summary": "something", "speakers": [], "topics": [], "importance": 3})
                t = e
            return json.dumps({"language": "en", "entries": ents}), dict(meta)
        return json.dumps({"mode": "summary", "segments": selection, "notes": ""}), dict(meta)
    return call_


def _set_trim(env, a, b):
    from decimal import Decimal
    env.t.update_item(Key={"job_id": JOB}, UpdateExpression="SET videos[0].#t = :t, videos[0].minutes = :m",
                      ExpressionAttributeNames={"#t": "trim"}, ExpressionAttributeValues={":t": {"start_s": Decimal(str(a)), "end_s": Decimal(str(b))}, ":m": Decimal(str(round((b - a) / 60.0, 6)))})


def test_only_the_range_is_transcribed_scanned_and_rendered_and_everything_stays_in_source_time(env, monkeypatch):
    A0, B0 = 10.0, 26.0                                  # a 16 s range of the 28 s video (cuts of the video at 6, 11, 18, 22 s)
    _set_trim(env, A0, B0)
    local = [{"start": 0.5, "end": 5.5, "speaker": "S1", "text": "Welcome to the show."}, {"start": 6.2, "end": 10.7, "speaker": "S1", "text": "Today we talk about bees."},
             {"start": 11.4, "end": 15.4, "speaker": "S2", "text": "Thanks. Bees make honey."}]
    env.tc.doc = transcribe_doc(local)                   # what Transcribe would say about the 16 s of audio it is given
    seen = {"audio": [], "scenes": [], "grab": [], "render": []}
    orig_audio, orig_full, orig_fast, orig_grab, orig_run = media.extract_audio, lvscenes.detect_chunk_full, lvscenes.detect_chunk_fast, frames.grab, media.run

    def audio(src, out, start=0.0, duration=None):
        seen["audio"].append((start, duration))
        return orig_audio(src, out, start=start, duration=duration)

    def full(path, a, b, *x, **k):
        seen["scenes"].append((a, b))
        return orig_full(path, a, b, *x, **k)

    def grab(path, times, *x, **k):
        seen["grab"] += list(times)
        return orig_grab(path, times, *x, **k)

    def run(cmd, *x, **k):
        if "-frames:v" in cmd and "-ss" in cmd:
            seen["render"].append((float(cmd[cmd.index("-ss") + 1]), int(cmd[cmd.index("-frames:v") + 1])))
        return orig_run(cmd, *x, **k)
    monkeypatch.setattr(media, "extract_audio", audio)
    monkeypatch.setattr(lvscenes, "detect_chunk_full", full)
    monkeypatch.setattr(lvscenes, "detect_chunk_fast", orig_fast)
    monkeypatch.setattr(frames, "grab", grab)
    monkeypatch.setattr(media, "run", run)
    H._clients["llm"] = lambda system, user, **kw: (env.calls.append(user), _llm_in_source_time([{"start_s": 2, "end_s": 14, "importance": 4, "reason": "starts before the range"}, {"start_s": 15, "end_s": 22, "importance": 3, "reason": "inside"},
                                                                                                  {"start_s": 23, "end_s": 27.5, "importance": 3, "reason": "ends after the range"}])(system, user, **kw))[1]
    env.ctx["target_s"] = 0                                                                  # no target: the default for 16 s is 16 s
    st = run_all(env)
    pr = st["probe"]
    assert pr["trim"] == {"start_s": 10.0, "end_s": 26.0} and (pr["range_start_s"], pr["range_end_s"]) == (10.0, 26.0) and pr["duration_s"] == pytest.approx(28.0, abs=0.1)
    assert [(c["start"], c["end"], c["own_start"], c["own_end"]) for c in pr["chunks"]] == [(10.0, 26.0, 10.0, 26.0)] and pr["windows"] == [{"index": 0, "t0": 10.0, "t1": 26.0}]
    assert seen["audio"] == [(10.0, 16.0)] and seen["scenes"] == [(10.0, 26.0)]                  # the audio and the scene pass read the range and nothing else
    assert seen["grab"] and all(A0 <= t < B0 for t in seen["grab"]), seen["grab"]                # keyframes for the model: only inside the range
    js = lambda k: json.loads(env.s3.get_object(Bucket=HB, Key=f"work/{JOB}/v1/{k}.json")["Body"].read())
    facts_ = js("facts")
    assert facts_["trim"] == {"start_s": 10.0, "end_s": 26.0} and facts_["range_start_s"] == 10.0
    sc = js("scenes")
    assert sc["scenes"][0]["t0"] == 10.0 and sc["scenes"][-1]["t1"] == 26.0 and all(10.0 < c["t"] < 26.0 for c in sc["cuts"]) and [round(c["t"]) for c in sc["cuts"]] == [18, 22]   # the cut at 11 s is only 1 s from the range start: a scene under 1.5 s is merged, as at the start of a whole file
    tr = js("transcript")
    assert tr["segments"] and all(10.0 <= s["start"] and s["end"] <= 26.0 for s in tr["segments"]) and tr["segments"][0]["start"] == pytest.approx(10.5, abs=0.1)   # local seconds were made source seconds
    tl = js("timeline")
    assert tl["entries"][0]["start_s"] == 10.0 and tl["entries"][-1]["end_s"] == 26.0 and tl["range"] == {"start_s": 10.0, "end_s": 26.0}
    sel, cl = js("selection"), js("cut_list")
    assert sel["segments"] and all(10.0 <= s["start_s"] < s["end_s"] <= 26.0 for s in sel["segments"])      # the parts that stuck out of the range are cut at its edges
    assert sel["segments"][0]["start_s"] >= 10.0 and sel["segments"][-1]["end_s"] <= 26.0
    assert cl["segments"] and all(10.0 <= c["src_start"] < c["src_end"] <= 26.0 for c in cl["segments"])
    assert seen["render"] and all(10.0 <= s and s + n / cl["fps"] <= 26.0 + 0.05 for s, n in seen["render"])   # the render reads the SOURCE at source time, inside the range
    assert st["rendered"]["ok"] and abs(st["rendered"]["duration_s"] - st["select"]["expected_out_s"]) < 0.3
    res = js_res = json.loads(env.s3.get_object(Bucket=HB, Key=f"res/{JOB}/v1/result.json")["Body"].read())
    assert res["source"]["trim"] == {"start_s": 10.0, "end_s": 26.0, "duration_s": 16.0} and res["source"]["duration_s"] == pytest.approx(28.0, abs=0.1)
    assert all(10.0 <= c["src_start"] and c["src_end"] <= 26.0 for c in res["cut_list"]) and all(10.0 <= e["start_s"] and e["end_s"] <= 26.0 for e in res["timeline"]["entries"]) and js_res is res
    assert any("Window: 10 to 26 seconds." in u for u in env.calls) and any("runs from second 10 to second 26 (16 seconds)" in u for u in env.calls)
    # the job's chunk results are keyed by their window, so an untrimmed job on the same file never reuses a trimmed chunk (and the reverse)
    assert len(env.tc.started) == 1


def test_a_job_without_a_trim_is_unchanged_in_every_stage(env):
    st = run_all(env)
    pr = st["probe"]
    assert pr["trim"] is None and (pr["range_start_s"], pr["range_end_s"]) == (0.0, pr["duration_s"]) and pr["chunks"][0]["own_start"] == 0.0 and pr["windows"][0]["t0"] == 0.0
    facts_ = json.loads(env.s3.get_object(Bucket=HB, Key=f"work/{JOB}/v1/facts.json")["Body"].read())
    assert "trim" not in facts_
    res = json.loads(env.s3.get_object(Bucket=HB, Key=f"res/{JOB}/v1/result.json")["Body"].read())
    assert "trim" not in res["source"] and any("The video is 28 seconds long." in u for u in env.calls)


def test_resume_reads_the_trim_from_the_row_again_and_a_stale_trim_is_refused(env):
    _set_trim(env, 10.0, 26.0)
    ctx = dict(env.ctx)
    first = H.probe(ctx)
    again = H.probe(ctx)                                         # a resume runs the probe again on the same row
    assert first["trim"] == again["trim"] == {"start_s": 10.0, "end_s": 26.0} and first["chunks"] == again["chunks"]
    _set_trim(env, 10.0, 40.0)                                   # a range that does not fit the file (the original was replaced?): terminal, "unreadable"
    with pytest.raises(H.LvUnreadable):
        H.probe(ctx)
    _set_trim(env, 10.0, 28.9)                                   # a hair past the end (inside the tolerance) is the end
    assert H.probe(ctx)["range_end_s"] == pytest.approx(28.0, abs=0.1)


def test_credits_charged_follow_the_trim_in_the_probe_check(env):
    _set_trim(env, 10.0, 26.0)
    H.probe({**env.ctx, "credits": 1})
    with pytest.raises(H.LvPlanLimit):
        H.probe({**env.ctx, "credits": 0})                       # 16 s need 1 credit; 0 were charged
