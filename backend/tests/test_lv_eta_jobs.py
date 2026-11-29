"""Long-video slice 3: how long it takes (eta, the pattern of common/eta.py), the settle rules, the view, the https input of ffmpeg commands, the S3 store, the shared stt helpers. Pure functions and moto; no model, no cost."""
import time

import boto3
import pytest
from moto import mock_aws

from lv import chunks as lvchunks, eta, jobs, media, s3store, stt, stt_chunks


def row(state="running", minutes=12.0, created=None, **kw):
    return {"job_id": "j", "state": state, "created_at": created or jobs.now_iso(), "videos": [{"video_id": "v1", "minutes": minutes, "credits": 3, "cls": "1080p_h264", "has_audio": True}], "vids": {"v1": {"status": "running", "stage": "chunks", "pct": 15}},
            "credits": 3, "credits_refunded": 0, **kw}


def test_eta_is_waves_not_proportional_to_length():
    p50_12, p90_12 = eta.estimate(12, "1080p_h264", render_output_min=1.2)
    p50_120, _ = eta.estimate(120, "1080p_h264", render_output_min=5)
    assert 120 < p50_12 < 400 and p90_12 == pytest.approx(p50_12 * 1.5, abs=1) and p50_120 < p50_12 * 4         # 10x the length is nowhere near 10x the time: chunks run side by side
    assert eta.estimate(120, "4k_hevc10")[0] > eta.estimate(120, "1080p_h264")[0] - 1
    assert eta.estimate(12, "1080p_h264", has_audio=False)[0] < p50_12


def test_chunk_concurrency_covers_a_max_plan_video_in_one_wave_and_the_table_of_r213(monkeypatch):
    """R213: a 123.6-minute video (the Max limit with the tolerance) is 13 chunks; all 13 run at once, so the 2-hour estimate has no second wave (it was 335 / 503 s at a concurrency of 10)."""
    from lv import passes, pricing
    assert eta.CHUNK_CONCURRENCY == 13 and len(media.chunk_plan(pricing.limit_allowed_seconds(120))) == 13 == eta.CHUNK_CONCURRENCY
    table = {m: eta.estimate(m, "1080p_h264", True, passes.default_target(m * 60.0) / 60.0) for m in (5, 30, 60, 120, 123.6)}
    assert table == {5: (148, 221), 30: (220, 330), 60: (260, 390), 120: (260, 390), 123.6: (260, 390)}      # 5 / 30 / 60 minutes did not change: they never had a second wave
    monkeypatch.setattr(eta, "CHUNK_CONCURRENCY", 10)
    assert eta.estimate(120, "1080p_h264", True, 5.0) == (335, 503)                                          # the old numbers, one wave of 12 chunks needing 2 waves
    monkeypatch.setattr(eta, "CHUNK_CONCURRENCY", 13)
    assert eta.minutes_range(*table[120]) == (4, 7) and "4 to 7 minutes" in eta.note(*table[120], "en")


def test_the_note_says_long_only_when_it_is_long_and_the_range_never_promises_less_than_the_p90():
    lo, hi = eta.minutes_range(480, 720)
    assert (lo, hi) == (8, 12)
    assert "You can leave" in eta.note(900, 1350, "en") and "Puedes salir" in eta.note(900, 1350, "es") and "You can leave" not in eta.note(240, 360, "en")
    lo, hi = eta.minutes_range(61, 91)
    assert hi * 60 >= 91 and hi >= lo + 2


def test_fields_count_down_then_say_it_is_taking_longer_than_usual():
    p50, p90 = eta.estimate(12, "1080p_h264")
    t0 = float(int(time.time()))
    r = row(created=jobs.now_iso(t0))
    f = eta.fields(r, "en", now=t0 + 30)
    assert f["eta_seconds"] == p50 - 30 and f["eta_seconds_p50"] == p50
    assert eta.fields(r, now=t0 + p50 + 10)["eta_seconds"] == max(60, p90 - p50 - 10)         # past the median: counts to the p90
    over = eta.fields(r, now=t0 + p90 + 5)
    assert over["eta_seconds"] is None and over["eta_overrun"] is True                         # never a made-up number
    assert eta.fields(row(state="done")) == {} and eta.fields(row(state="failed")) == {}


def test_settle_plan_follows_the_design_rules():
    def j(*statuses, credits=(4, 4)):
        vs = [{"video_id": f"v{i}", "credits": credits[i]} for i in range(len(statuses))]
        return {"videos": vs, "vids": {f"v{i}": {"status": s, **({"failure_code": "LvUnreadable"} if s == "failed" else {})} for i, s in enumerate(statuses)}}
    assert jobs.settle_plan(j("done", "done")) == {"state": "done", "refunds": [], "error_code": None}
    p = jobs.settle_plan(j("done", "failed"))
    assert p["state"] == "degraded" and p["refunds"] == [{"video_id": "v1", "credits": 4, "reason": "failed"}] and p["error_code"] == "LvUnreadable"     # the other video is delivered, this one is refunded in full
    p = jobs.settle_plan(j("failed", "failed"))
    assert p["state"] == "failed" and sum(r["credits"] for r in p["refunds"]) == 8
    p = jobs.settle_plan(j("degraded", "done", credits=(5, 4)))
    assert p["state"] == "degraded" and p["refunds"] == [{"video_id": "v0", "credits": 2, "reason": "degraded"}]                # half, rounded down
    assert jobs.settle_plan(j("running", "done"))["refunds"][0]["reason"] == "failed"                                           # unfinished = failed


def test_view_never_shows_cost_or_keys_and_the_cap_is_the_designs_formula():
    r = row(committed_micros=123456, usd_bedrock_micros=1, cap_usd=1.0, charge="x", execution_arn="arn")
    v = jobs.view(r, "en")
    assert set(v) >= {"id", "status", "stage", "progress", "credits", "created_at", "eta_seconds_p50"} and "committed" not in str(v) and "cap" not in str(v) and "arn" not in str(v)
    assert jobs.cap_for_videos([{"minutes": 12}, {"minutes": 3}]) == pytest.approx(0.05 + 0.025 * 15)


def test_job_id_is_stable_per_account_and_request():
    assert jobs.job_id_for("a", "r1") == jobs.job_id_for("a", "r1") != jobs.job_id_for("b", "r1") != jobs.job_id_for("a", "r2")


def test_https_inputs_get_the_whitelist_timeout_and_certificates_local_ones_do_not(monkeypatch):
    local = ["ffmpeg", "-i", "/tmp/a.mp4", "-t", "5", "out.mp4"]
    assert media.adapt_cmd(local) == local
    url = "https://bucket.s3.amazonaws.com/orig/u/x.mp4?X-Amz-Signature=abc"
    out = media.adapt_cmd(["ffmpeg", "-ss", "3", "-i", url, "-an", "o.mp4"])
    i = out.index("-i")
    assert out[i - 6:i - 4] == ["-protocol_whitelist", "https,tcp,tls,crypto"] and out[i - 4:i - 2] == ["-rw_timeout", "30000000"] and out[i - 2] == "-ca_file" and out[i + 1] == url and out[:3] == ["ffmpeg", "-ss", "3"]
    assert "http" not in out[out.index("-protocol_whitelist") + 1].split(",")
    assert media.is_url("http://x/y") is False                      # plain http is never read (tests may switch it on)
    monkeypatch.setenv("LV_ALLOW_HTTP", "1")
    assert media.is_url("http://127.0.0.1/y") is True and "http" in media.adapt_cmd(["ffmpeg", "-i", "http://127.0.0.1/y"])[2].split(",")
    two = media.adapt_cmd(["ffmpeg", "-i", "/tmp/joined.mp4", "-i", url, "-c", "copy", "o.mp4"])
    assert two.count("-protocol_whitelist") == 1 and two.index("-protocol_whitelist") > two.index("/tmp/joined.mp4")     # only the URL input is touched


def test_s3_store_is_the_chunk_store_interface_and_resumes_run_chunks():
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-west-2")
        s3.create_bucket(Bucket="bkt-test", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
        st = s3store.S3Store("bkt-test", "work/u/fp/", s3)
        assert st.get("k") is None and st.has("k") is False
        st.put("k", {"a": [1, 2], "t": "é"})
        assert st.has("k") and st.get("k") == {"a": [1, 2], "t": "é"} and st.sub("x/").prefix == "work/u/fp/x/"
        calls = []
        ch = lvchunks.plan_chunks(1500)
        fn = lambda c: (calls.append(c["index"]), {"i": c["index"]})[1]    # noqa: E731
        r1 = lvchunks.run_chunks(ch, fn, st, "fp", "scenes", {"m": 1})
        r2 = lvchunks.run_chunks(ch, fn, st, "fp", "scenes", {"m": 1})
        assert r1["computed"] == [0, 1, 2] and r2["computed"] == [] and r2["skipped"] == [0, 1, 2] and calls == [0, 1, 2]
        s3.put_object(Bucket="bkt-test", Key="scratch/a", Body=b"1")
        s3.put_object(Bucket="bkt-test", Key="scratch/b", Body=b"1")
        assert s3store.delete_prefix(s3, "bkt-test", "scratch/") == 2
        assert s3store.fingerprint("b", "k", '"etag1"', 5) == s3store.fingerprint("b", "k", "etag1", 5) != s3store.fingerprint("b", "k", "etag2", 5)


def test_chunk_result_and_assemble_are_what_transcribe_chunks_does():
    c = {"index": 1, "start": 598.0, "end": 1200.0, "own_start": 599.0, "own_end": 1200.0}
    r = stt_chunks.chunk_result(c, {"segments": [{"start": 2.0, "end": 5.0, "speaker": "S1", "text": "hola"}], "language": "es-US", "billed_seconds": 602.0, "cost_usd": 0.24, "words": 1})
    assert r["segments"][0] == {"start": 600.0, "end": 603.0, "speaker": "S1", "text": "hola", "chunk": 1} and r["language"] == "es-US"
    a = stt_chunks.assemble([c], [r], computed=[1])
    assert a["language"] == "es-US" and a["cost_usd_this_run"] == 0.24 and a["speakers_scope"] == "chunk" and len(a["segments"]) == 1
    assert stt_chunks.stt_params({"mode": "fixed"}) == {"plan": {"mode": "fixed"}, "speakers": True}


@pytest.mark.parametrize("minutes", [0.55, 5, 12.15, 30, 120])
def test_the_guards_estimates_of_a_typical_job_fit_under_its_own_cap(minutes):
    """The first live run stopped a 33-second video on its own cap: the guard had reserved the worst case of the model call (max_tokens) on top of Transcribe. With expected output tokens, the sum of the estimates the guard
    books one after the other (Transcribe, one timeline call per window, the selection call, and the local work) stays under the job cap at every length, so a normal job is never stopped by its own guard."""
    from common import model_roles
    from lv import passes, pricing
    model, _ = model_roles.lv_model_and_effort("lv_timeline")
    secs = minutes * 60.0
    chunks = media.chunk_plan(secs)
    stt_usd = sum(stt.estimate_cost(b - a) for a, b in chunks)
    tl = 0.0
    for a, b in media.window_plan(secs):
        m = (b - a) / 60.0
        user_chars = int(1000 * m)                      # transcript, cuts and the legend of a window (about 1,000 characters a minute)
        n_img = min(passes.MAX_IMAGES_PER_CALL, max(1, int(m * 6 / 36 + 0.99)))
        tl += passes.estimate_call_usd(model, "x" * user_chars, passes.TIMELINE_SYSTEM, n_img, passes.TIMELINE_MAX_TOKENS, out_tokens=passes.expected_out_tokens("timeline", m, passes.TIMELINE_MAX_TOKENS))
    sel = passes.estimate_call_usd(model, "x" * min(30000, int(600 * minutes + 2000)), passes.SELECT_SYSTEM, 0, passes.SELECT_MAX_TOKENS, out_tokens=passes.expected_out_tokens("selection", minutes, passes.SELECT_MAX_TOKENS))
    compute = pricing.estimate_cost(minutes)["compute"] + pricing.estimate_cost(minutes, render_output_min=min(5, minutes * 0.1))["render"]
    total = stt_usd + tl + sel + compute
    assert total <= jobs.cap_for_videos([{"minutes": minutes}]), (minutes, round(total, 4), jobs.cap_for_videos([{"minutes": minutes}]))
    assert passes.expected_out_tokens("timeline", 30, 8000) < 8000 and passes.expected_out_tokens("timeline", 1000, 8000) == 8000 and passes.expected_out_tokens("selection", 0, 3000) >= 600
