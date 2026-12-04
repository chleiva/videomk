"""Long-video slice 3: the stage functions of the state machine (lambdas/lv_handlers.py), run in the ORDER the state machine runs them, on moto S3 and DynamoDB, a real ffmpeg on a synthetic video, a fake Transcribe client and RECORDED
model replies (the slice-1 fixtures). No AWS, no network, no model, no cost. What is checked: every stage writes its key and SKIPS when it exists (a redrive pays nothing twice), the hard cost cap on the job row, the settle rules
(failed video: all credits back, degraded: half, once), the degraded path of a failed Transcribe job, and the failure codes."""
import json
import os

import boto3
import pytest
from moto import mock_aws

import lv_handlers as H
from lv import credits as lvcredits, jobs, stt
from tests import lv_helpers as V
from tests.test_lv_ledger_passes import Recorded, reply
from tests.test_lv_pipeline import SEGMENTS

BUCKET, TABLE = "lv-test-bucket", "lv-jobs-test"
USER, JOB = "user-1", "11111111-2222-3333-4444-555555555555"


def transcribe_doc(segments, language="en-US"):
    """A Transcribe output document with one word per second of each segment (speaker labels included), the shape lv.stt.parse_transcribe reads."""
    items, labels = [], []
    for s in segments:
        words = s["text"].split()
        step = (s["end"] - s["start"]) / len(words)
        spk = f"spk_{int(s['speaker'][1:]) - 1}"
        seg_items = []
        for i, w in enumerate(words):
            a, b = s["start"] + i * step, s["start"] + (i + 1) * step - 0.05
            items.append({"type": "pronunciation", "start_time": f"{a:.2f}", "end_time": f"{b:.2f}", "alternatives": [{"content": w.strip('.,')}], "speaker_label": spk})
            seg_items.append({"start_time": f"{a:.2f}", "end_time": f"{b:.2f}", "speaker_label": spk})
            if w.endswith((".", ",")):
                items.append({"type": "punctuation", "alternatives": [{"content": w[-1]}]})
        labels.append({"speaker_label": spk, "start_time": f"{s['start']:.2f}", "end_time": f"{s['end']:.2f}", "items": seg_items})
    return {"results": {"language_code": language, "items": items, "speaker_labels": {"segments": labels, "speakers": 2}}}


class FakeTranscribe:
    """The three Transcribe calls the stages make, kept in memory: start writes the output document to S3 at once (the way Transcribe would, later), get answers COMPLETED (or FAILED)."""

    def __init__(self, s3, doc, status="COMPLETED"):
        self.s3, self.doc, self.status, self.started, self.jobs, self.deleted = s3, doc, status, [], {}, []

    def start_transcription_job(self, **kw):
        self.started.append(kw)
        self.jobs[kw["TranscriptionJobName"]] = {"TranscriptionJobName": kw["TranscriptionJobName"], "TranscriptionJobStatus": self.status, **({"FailureReason": "bad audio"} if self.status == "FAILED" else {})}
        self.s3.put_object(Bucket=kw["OutputBucketName"], Key=kw["OutputKey"], Body=json.dumps(self.doc).encode())

    def get_transcription_job(self, TranscriptionJobName):
        if TranscriptionJobName not in self.jobs:
            from botocore.exceptions import ClientError
            raise ClientError({"Error": {"Code": "BadRequestException", "Message": "no such job"}}, "GetTranscriptionJob")
        return {"TranscriptionJob": self.jobs[TranscriptionJobName]}

    def delete_transcription_job(self, TranscriptionJobName):
        self.deleted.append(TranscriptionJobName)
        self.jobs.pop(TranscriptionJobName, None)


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    d = tmp_path_factory.mktemp("lv_handlers")
    p = V.concat_video(str(d / "a.mp4"), audio=True)
    return {"path": p, "size": os.path.getsize(p)}


class Env:
    pass


@pytest.fixture
def env(video, monkeypatch):
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-west-2")
        s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
        key = f"orig/{USER}/{'a' * 32}.mp4"
        s3.upload_file(video["path"], BUCKET, key)
        db = boto3.resource("dynamodb", region_name="us-west-2")
        db.create_table(TableName=TABLE, KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
        monkeypatch.setenv("LV_BUCKET", BUCKET)
        monkeypatch.setenv("LV_JOBS_TABLE", TABLE)
        monkeypatch.setenv("LV_CREDITS", "launcher")
        H._clients.clear()
        tc, llm = FakeTranscribe(s3, transcribe_doc(SEGMENTS)), None
        refunds = []
        monkeypatch.setattr(lvcredits, "settle", lambda user, job, vid, credits, reason, client=None: (refunds.append((job, vid, credits, reason)), {"ok": True, "refunded": credits})[1])
        videos = [{"video_id": "v1", "key": key, "minutes": video["size"] and 28 / 60.0, "cls": "720p_h264", "has_audio": True, "size_bytes": video["size"], "credits": 1}]
        row = jobs.new_row(JOB, USER, videos, prompt="a 20 second summary", target_s=20, language="en", app_language="en", mixed_languages=False, render=True, locale="en", credits=1, credit_mode="launcher",
                           cap_usd=0.40)
        t = db.Table(TABLE)
        assert jobs.put_new(t, row)
        e = Env()
        e.s3, e.t, e.tc, e.refunds, e.key, e.path = s3, t, tc, refunds, key, video["path"]
        e.llm = [Recorded(reply("timeline_reply.json")), Recorded(reply("selection_reply.json"))]
        H._clients.update({"source": lambda ctx: video["path"], "transcribe": tc, "table": t, "s3": s3})
        e.calls = []
        e.safety = []
        H._clients["safety_check"] = lambda text: (e.safety.append(text), {"block": None, "source": "model", "cost_usd": 0.001})[1]

        def seq(system, user, **kw):
            e.calls.append(user)
            return e.llm[len(e.calls) - 1](system, user, **kw)
        H._clients["llm"] = seq
        e.ctx = {"job_id": JOB, "user_id": USER, "video_id": "v1", "key": key, "credits": 1, "cap_usd": 0.40, "prompt": "a 20 second summary", "target_s": 20, "language": "en", "app_language": "en", "mixed_languages": False,
                 "render": True, "locale": "en", "credit_mode": "launcher"}
        yield e
        H._clients.clear()


def run_all(e, fail_stt=False):
    """The state machine's order for one video; returns the state object it would carry."""
    ctx = dict(e.ctx)
    H.safety({"op": "prompt", "event": ctx})
    pr = H.probe(ctx)
    st = {**ctx, "probe": pr}
    for c in pr["chunks"]:
        item = {**ctx, "chunk": c, "fingerprint": pr["fingerprint"], "method": pr["method"], "has_audio": pr["has_audio"]}
        H.scenes(item)
        s = H.stt_start(item)
        if not s["done"]:
            poll = {"TranscriptionJob": e.tc.get_transcription_job(s["job_name"])["TranscriptionJob"]}
            H.stt_parse({**item, "stt": s, "poll": poll})
    st["merge"] = H.light({"op": "merge", "event": st})
    for w in pr["windows"]:
        H.timeline({**ctx, "window": w})
    H.light({"op": "reduce_timeline", "event": st})
    st["select"] = H.select(st)
    H.safety({"op": "transcript", "event": st})
    for it in st["select"]["render_items"]:
        H.render_segment({**ctx, "item": it, "fps": st["select"]["fps"]})
    st["rendered"] = H.render_join(st)
    st["result"] = H.light({"op": "write_result", "event": st})
    return st


def test_every_stage_in_order_then_settle(env):
    st = run_all(env)
    keys = {o["Key"] for o in env.s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])}
    for k in (f"work/{JOB}/v1/facts.json", f"work/{JOB}/v1/scenes.json", f"work/{JOB}/v1/transcript.json", f"work/{JOB}/v1/timeline_w0.json", f"work/{JOB}/v1/timeline.json", f"work/{JOB}/v1/selection.json",
              f"work/{JOB}/v1/cut_list.json", f"work/{JOB}/v1/mosaics/w0_m1.jpg", f"res/{JOB}/v1/result.json", f"res/{JOB}/v1/summary.mp4"):
        assert k in keys, k
    assert not any(k.startswith(f"render/{JOB}/v1/seg/") for k in keys) and not any(k.startswith("lv-scratch/") for k in keys)   # per-segment files and Transcribe scratch are deleted
    sc = json.loads(env.s3.get_object(Bucket=BUCKET, Key=f"work/{JOB}/v1/scenes.json")["Body"].read())
    assert [round(c["t"]) for c in sc["cuts"]] == [6, 11, 18, 22]
    tr = json.loads(env.s3.get_object(Bucket=BUCKET, Key=f"work/{JOB}/v1/transcript.json")["Body"].read())
    assert len(tr["segments"]) == 3 and tr["language"] == "en-US" and tr["degraded"] is False
    res = json.loads(env.s3.get_object(Bucket=BUCKET, Key=f"res/{JOB}/v1/result.json")["Body"].read())
    assert res["schema"] == H.SCHEMA_RESULT and res["outputs"]["summary_video"]["key"] == f"res/{JOB}/v1/summary.mp4" and len(res["timeline"]["entries"]) >= 2 and res["degraded"] is False
    assert st["rendered"]["ok"] and abs(st["rendered"]["duration_s"] - st["select"]["expected_out_s"]) < 0.3
    assert len(env.tc.started) == 1 and env.tc.started[0]["LanguageCode"] == "en-US" and env.tc.started[0]["Settings"]["ShowSpeakerLabels"] is True   # language set per chunk: the request says English
    assert len(env.calls) == 2 and "[0] S1: Welcome to the show." in env.calls[0]
    row = jobs.get(env.t, JOB)
    assert row["vids"]["v1"]["status"] == "done" and row["vids"]["v1"]["pct"] == 100
    # the job ledger on the row: Transcribe at the assumed price for the 28 s chunk (billed at least 15 s), the two model calls, local work as the Lambda it would run on
    assert int(row["usd_transcribe_micros"]) == round(stt.estimate_cost(28.0) * 1e6) and int(row["usd_bedrock_micros"]) > 0 and int(row["usd_compute_micros"]) > 0
    assert int(row["committed_micros"]) == int(row["usd_transcribe_micros"]) + int(row["usd_bedrock_micros"]) + int(row["usd_compute_micros"])   # every booked estimate was replaced by the actual cost
    out = H.settle({"job_id": JOB})
    assert out["state"] == "done" and env.refunds == []
    again = H.settle({"job_id": JOB})
    assert again["again"] is True and env.refunds == []


def test_a_redrive_skips_everything_already_done(env, capsys):
    run_all(env)
    n_tc, n_llm = len(env.tc.started), len(env.calls)
    before = int(jobs.get(env.t, JOB)["committed_micros"])
    ctx = dict(env.ctx)
    pr = H.probe(ctx)
    item = {**ctx, "chunk": pr["chunks"][0], "fingerprint": pr["fingerprint"], "method": pr["method"], "has_audio": True}
    assert H.scenes(item)["skipped"] is True
    assert H.stt_start(item)["done"] is True
    assert H.timeline({**ctx, "window": pr["windows"][0]})["skipped"] is True
    st = {**ctx, "probe": pr}
    sel = H.select(st)
    assert len(env.tc.started) == n_tc and len(env.calls) == n_llm   # no second Transcribe job, no second model call
    assert sel["segments"] >= 2
    # only the free local work (validate) was metered again; nothing paid
    after = jobs.get(env.t, JOB)
    assert int(after["usd_transcribe_micros"]) == int(jobs.get(env.t, JOB)["usd_transcribe_micros"]) and int(after["committed_micros"]) - before < 100


def test_chunk_results_are_shared_by_a_second_job_on_the_same_file(env):
    run_all(env)
    job2 = "99999999-2222-3333-4444-555555555555"
    row = jobs.new_row(job2, USER, [{"video_id": "v1", "key": env.key, "minutes": 0.47, "cls": "720p_h264", "has_audio": True, "size_bytes": 1, "credits": 1}], prompt="another question", target_s=None, language="en", app_language="en",
                       mixed_languages=False, render=False, locale="en", credits=1, credit_mode="launcher", cap_usd=0.4)
    jobs.put_new(env.t, row)
    ctx = {**env.ctx, "job_id": job2, "prompt": "another question"}
    pr = H.probe(ctx)
    item = {**ctx, "chunk": pr["chunks"][0], "fingerprint": pr["fingerprint"], "method": pr["method"], "has_audio": True}
    assert H.scenes(item)["skipped"] and H.stt_start(item)["done"] and len(env.tc.started) == 1   # the same person, the same file: scenes and speech are not paid again


def test_the_hard_cost_cap_stops_a_paid_step_before_it_starts(env):
    ctx = {**env.ctx, "cap_usd": 0.001}      # less than one Transcribe job
    jobs.set_job(env.t, JOB, cap_usd=0.001)
    pr = H.probe(ctx)
    item = {**ctx, "chunk": pr["chunks"][0], "fingerprint": pr["fingerprint"], "method": pr["method"], "has_audio": True}
    with pytest.raises(jobs.CostHardCapExceeded) as e:
        H.stt_start(item)
    assert type(e.value).__name__ == "CostHardCapExceeded"          # the failure code Step Functions records (a terminal code of failure_kinds)
    assert env.tc.started == [] and int(jobs.get(env.t, JOB)["committed_micros"]) == 0   # nothing was started and nothing stays booked


def test_parallel_chunks_cannot_overspend_together(env):
    led1, led2 = jobs.RowLedger(env.t, JOB, 0.40), jobs.RowLedger(env.t, JOB, 0.40)
    led1.guard("transcribe", 0.25)
    with pytest.raises(jobs.CostHardCapExceeded):     # each alone fits the cap, together they do not: the booking is atomic on the row
        led2.guard("transcribe", 0.25)
    led1.release("transcribe")
    led2.guard("transcribe", 0.25)


def test_a_failed_transcribe_job_degrades_the_chunk_and_settle_returns_half(env):
    env.tc.status = "FAILED"
    st = run_all(env)
    tr = json.loads(env.s3.get_object(Bucket=BUCKET, Key=f"work/{JOB}/v1/transcript.json")["Body"].read())
    assert tr["degraded"] is True and tr["segments"] == [] and tr["degraded_chunks"] == [0]
    assert st["result"]["status"] == "degraded"
    row = jobs.get(env.t, JOB)
    assert int(row["usd_transcribe_micros"]) == 0           # a failed Transcribe job is not billed and its booked estimate was given back
    out = H.settle({"job_id": JOB})
    assert out["state"] == "degraded" and env.refunds == []   # 1 credit // 2 = 0: nothing to give back for a one-credit video
    # a 4-credit video: half (2) goes back, once
    jobs.set_job(env.t, JOB, vids={"v1": {"status": "degraded", "pct": 100, "stage": "done"}}, videos=[{"video_id": "v1", "key": env.key, "minutes": 17, "credits": 4}], state="running", settled=False)
    jobs.set_job(env.t, JOB, settled=False)
    out = H.settle({"job_id": JOB})
    assert env.refunds == [(JOB, "v1", 2, "degraded")]


def test_a_failed_video_is_refunded_in_full_once_and_the_failure_says_what_to_do(env):
    ctx = dict(env.ctx)
    out = H.light({"op": "fail_video", "event": {**ctx, "error": {"Error": "LvUnreadable", "Cause": "{}"}}})
    assert out == {"video_id": "v1", "failed": True, "code": "LvUnreadable"}
    s = H.settle({"job_id": JOB})
    assert s["state"] == "failed" and env.refunds == [(JOB, "v1", 1, "failed")]
    row = jobs.get(env.t, JOB)
    assert int(row["credits_refunded"]) == 1 and row["error_code"] == "LvUnreadable" and row["state"] == "failed"
    H.settle({"job_id": JOB})
    H.settle({"detail": {"name": JOB}})              # the EventBridge rule's shape
    assert len(env.refunds) == 1
    v = jobs.view(row, "en")
    assert v["status"] == "failed" and v["can_retry"] is False and v["retry_kind"] == "edit" and "could not read this video" in v["user_message"] and "You were not charged" in v["user_message"]
    assert "usd" not in json.dumps(v).lower() and "committed" not in json.dumps(v)


def test_a_late_progress_write_cannot_hide_a_failed_video(env):
    H.light({"op": "fail_video", "event": {**env.ctx, "error": {"Error": "States.TaskFailed", "Cause": "x"}}})
    jobs.progress(env.t, JOB, "v1", "chunks")         # a chunk Lambda that was still running writes `running` after the failure
    assert jobs.get(env.t, JOB)["vids"]["v1"]["status"] == "running"
    s = H.settle({"job_id": JOB})
    assert s["state"] == "failed" and jobs.get(env.t, JOB)["vids"]["v1"]["status"] == "failed" and env.refunds == [(JOB, "v1", 1, "failed")]


def test_probe_errors_are_terminal_codes(env, tmp_path):
    ctx = dict(env.ctx)
    with pytest.raises(H.LvSourceMissing):
        H.probe({**ctx, "key": "orig/user-1/missing.mp4"})
    junk = tmp_path / "junk.mp4"
    junk.write_bytes(b"not a video" * 1000)
    env.s3.upload_file(str(junk), BUCKET, "orig/user-1/junk.mp4")
    H._clients["source"] = lambda c: str(junk)
    with pytest.raises(H.LvUnreadable):
        H.probe({**ctx, "key": "orig/user-1/junk.mp4"})
    H._clients["source"] = lambda c: env.path
    with pytest.raises(H.LvPlanLimit):                # longer than what was charged: a 28 s video is one credit, so 0 credits reserved is refused
        H.probe({**ctx, "credits": 0})
    from common import failure_kinds
    for name in ("LvSourceMissing", "LvUnreadable", "LvPlanLimit", "CostHardCapExceeded"):
        assert failure_kinds.classify(name).kind == failure_kinds.TERMINAL, name


def test_no_audio_video_skips_speech_and_reads_pictures_only(env, tmp_path):
    silent = V.concat_video(str(tmp_path / "s.mp4"))
    env.s3.upload_file(silent, BUCKET, "orig/user-1/silent.mp4")
    H._clients["source"] = lambda c: silent
    ctx = {**env.ctx, "key": "orig/user-1/silent.mp4"}
    pr = H.probe(ctx)
    assert pr["has_audio"] is False
    H.scenes({**ctx, "chunk": pr["chunks"][0], "fingerprint": pr["fingerprint"], "method": pr["method"], "has_audio": False})
    st = {**ctx, "probe": pr}
    m = H.light({"op": "merge", "event": st})
    assert m["segments"] == 0 and m["degraded"] is False and env.tc.started == []


def test_light_refuses_an_unknown_op(env):
    with pytest.raises(ValueError):
        H.light({"op": "nope", "event": {}})


# ------------------------------------------------------------------------------------------------ slice 4: the safety stage (the create flow's own check, reused)
def test_the_request_and_the_chosen_words_are_checked_once_each_and_the_cost_is_on_the_row(env):
    st = run_all(env)
    assert len(env.safety) == 2 and env.safety[0] == "a 20 second summary"                       # the person's request text, then the words of the chosen parts
    tr = json.loads(env.s3.get_object(Bucket=BUCKET, Key=f"work/{JOB}/v1/transcript.json")["Body"].read())
    sel = json.loads(env.s3.get_object(Bucket=BUCKET, Key=f"work/{JOB}/v1/selection.json")["Body"].read())
    assert env.safety[1] == H.chosen_text(sel, tr) and env.safety[1].strip()                     # only what the summary keeps
    assert all(s["text"] in env.safety[1] for s in tr["segments"] if any(float(s["end"]) > x["start_s"] and float(s["start"]) < x["end_s"] for x in sel["segments"]))
    row = jobs.get(env.t, JOB)
    assert int(row["usd_bedrock_micros"]) >= 2000 and int(row["committed_micros"]) == int(row["usd_transcribe_micros"]) + int(row["usd_bedrock_micros"]) + int(row["usd_compute_micros"])     # per job: 2 small-model calls
    H.safety({"op": "prompt", "event": env.ctx})
    H.safety({"op": "transcript", "event": st})
    assert len(env.safety) == 2                                                                 # a redrive or a second video does not ask again (the verdicts are stored)


def test_an_empty_request_costs_nothing_and_a_video_without_speech_has_no_words_to_check(env):
    assert H.safety({"op": "prompt", "event": {**env.ctx, "prompt": "  "}}) == {"checked": False} and env.safety == []
    assert H._slices("") == []
    assert len(H._slices("x" * 8000)) == 1 and len(H._slices("x" * 8001)) == 2
    assert len(H._slices("x" * 100_000)) == H.SAFETY_MAX_CALLS                                   # the check never costs more than four calls per video: longer text is sampled evenly


def test_a_blocked_request_is_a_terminal_failure_with_a_plain_message_and_all_credits_back(env):
    env_safety = H._clients["safety_check"]
    H._clients["safety_check"] = lambda text: {"block": "malware", "source": "model", "cost_usd": 0.001}
    with pytest.raises(H.LvBlocked):
        H.safety({"op": "prompt", "event": env.ctx})
    assert env.s3.get_object(Bucket=BUCKET, Key=f"work/{JOB}/_job/safety_prompt.json")                 # stored: the verdict stands for the other videos of the job
    out = H.light({"op": "fail_video", "event": {**env.ctx, "error": {"Error": "LvBlocked", "Cause": "request blocked: malware"}}})
    assert out["code"] == "LvBlocked"
    res = H.settle({"job_id": JOB})
    assert res["state"] == "failed" and env.refunds == [(JOB, "v1", 1, "failed")]
    view = jobs.view(jobs.get(env.t, JOB), "en")
    assert view["status"] == "failed" and view["can_retry"] is False and view["retry_kind"] == "edit" and view["error_code"] == "LvBlocked"
    assert view["user_message"] == "We can't make a video from this. If you had something else in mind, try a different request or video. You were not charged."
    assert "malware" not in json.dumps(view)                                                    # the rule is never named
    assert len(env.tc.started) == 0 and len(env.calls) == 0                                      # blocked before any paid step
    H._clients["safety_check"] = env_safety


def test_blocked_words_of_the_chosen_parts_stop_before_the_render(env):
    ctx = dict(env.ctx)
    pr = H.probe(ctx)
    st = {**ctx, "probe": pr}
    for c in pr["chunks"]:
        item = {**ctx, "chunk": c, "fingerprint": pr["fingerprint"], "method": pr["method"], "has_audio": pr["has_audio"]}
        H.scenes(item)
        s = H.stt_start(item)
        if not s["done"]:
            H.stt_parse({**item, "stt": s, "poll": {"TranscriptionJob": env.tc.get_transcription_job(s["job_name"])["TranscriptionJob"]}})
    st["merge"] = H.light({"op": "merge", "event": st})
    for w in pr["windows"]:
        H.timeline({**ctx, "window": w})
    H.light({"op": "reduce_timeline", "event": st})
    st["select"] = H.select(st)
    H._clients["safety_check"] = lambda text: {"block": "hate_harassment", "source": "model", "cost_usd": 0.001}
    with pytest.raises(H.LvBlocked):
        H.safety({"op": "transcript", "event": st})
    keys = {o["Key"] for o in env.s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])}
    assert not any(k.startswith(f"render/{JOB}") or k.startswith(f"res/{JOB}") for k in keys)       # nothing rendered, no result


def test_a_real_verdict_is_recorded_against_the_account_and_the_deterministic_screen_is_the_fallback(env, monkeypatch):
    from tests import sensitive_samples as SS
    SS.patch_stage1(monkeypatch)   # the harmful prompt is an opaque placeholder (owner order 4 Dec 2026)
    from common import intake, safety as S
    recorded = []
    monkeypatch.setattr(S, "enabled", lambda: True)
    monkeypatch.setattr(S, "record_block", lambda user, cat, src, text: recorded.append((user, cat, src)))
    del H._clients["safety_check"]
    monkeypatch.setattr(intake, "check", lambda text, **kw: intake.Check(block="malware", source="fallback", cost_usd=0.0))     # the model could not answer: the screen of common/safety.py decided
    with pytest.raises(H.LvBlocked):
        H.safety({"op": "prompt", "event": {**env.ctx, "prompt": '<SENSITIVE_SAMPLE_106 screen=malware tiers=malware:ambiguous>'}})
    assert recorded == [(USER, "malware", "fallback")]
    assert S.screen('<SENSITIVE_SAMPLE_106 screen=malware tiers=malware:ambiguous>') == "malware"                                      # the same screen the create flow uses
