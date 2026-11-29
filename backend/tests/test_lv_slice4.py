"""Long-video slice 4: segments never shorter than 2.5 s (on the recorded slice-3 selection), the settle rules for a cancelled job, the orphan sweeper, the daily counter, and the text catalog. No AWS, no network, no cost."""
import json
import os

import boto3
import pytest
from moto import mock_aws

from common import failure_kinds, i18n
from lv import cutlist, jobs, settle as lvsettle

HERE = os.path.dirname(os.path.abspath(__file__))
TABLE = "lv4-jobs"
USER = "user-4"


# ------------------------------------------------------------------------------------------------ short segments
@pytest.fixture(scope="module")
def recorded():
    return json.load(open(os.path.join(HERE, "fixtures", "lv", "slice3_selection.json")))


def total(segs):
    return sum(s["end_s"] - s["start_s"] for s in segs)


def test_the_recorded_slice3_selection_had_2_second_segments(recorded):
    short = [s for s in recorded["segments"] if s["end_s"] - s["start_s"] < cutlist.MIN_OUT_SEGMENT_S]
    assert len(short) == 5 and all(abs(s["end_s"] - s["start_s"] - 2.0) < 0.01 for s in short)       # the live job's weak point: 189.59-191.59, 316.48-318.48, 446.15-448.15, 458.83-460.83, 566.07-568.07


def test_lengthening_the_recorded_selection_leaves_no_segment_under_2_5_s_never_lowers_the_total_and_stays_apart(recorded):
    segs, ends, dur = recorded["segments"], recorded["scene_or_sentence_ends"], recorded["duration_s"]
    notes = []
    out = cutlist.lengthen_short(segs, dur, [0.0], ends, notes)
    assert len(out) == len(segs) and all(s["end_s"] - s["start_s"] >= cutlist.MIN_OUT_SEGMENT_S - 1e-9 for s in out)
    assert total(out) >= total(segs) and total(out) <= recorded["target_s"] * (1 + cutlist.TARGET_TOLERANCE)       # still inside the +-15 % band of the 72.9 s target
    assert all(a["end_s"] <= b["start_s"] for a, b in zip(out, out[1:])) and out[-1]["end_s"] <= dur and all(s["start_s"] >= 0 for s in out)
    assert [(a["start_s"]) for a in out] == [a["start_s"] for a in segs]                               # starts are untouched; only ends moved
    assert len([n for n in notes if n.startswith("lengthened")]) == 5
    again = cutlist.lengthen_short(out, dur, [0.0], ends)
    assert again == out                                                                                # idempotent


def test_a_short_segment_ends_at_the_nearest_sentence_end_after_the_minimum_else_at_the_minimum():
    s = lambda a, b: {"start_s": a, "end_s": b, "importance": 3, "reason": "r"}   # noqa: E731
    out = cutlist.lengthen_short([s(10.0, 12.0), s(40.0, 42.0)], 100.0, [], [11.0, 13.4, 13.9], [])
    assert out[0]["end_s"] == 13.4 and out[1]["end_s"] == 42.5      # the first: the sentence end 13.4 is the nearest end at or after 12.5; the second has none near: exactly 2.5 s


def test_no_room_after_a_short_segment_merges_it_with_the_next_and_the_last_one_grows_backwards():
    s = lambda a, b: {"start_s": a, "end_s": b, "importance": 3, "reason": "r"}   # noqa: E731
    out = cutlist.lengthen_short([s(10.0, 12.0), s(12.6, 20.0)], 100.0, [], [], [])
    assert out == [{"start_s": 10.0, "end_s": 20.0, "importance": 3, "reason": "r; r"}]               # 0.6 s apart: one segment (the whole stretch, nothing dropped)
    out = cutlist.lengthen_short([s(10.0, 20.0), s(97.5, 99.0)], 99.0, [], [], [])
    assert out[1]["start_s"] == 96.5 and out[1]["end_s"] == 99.0                                       # at the end of the video: it grows backwards over the free room
    only = cutlist.lengthen_short([s(10.0, 11.0)], 11.5, [], [], [])[0]
    assert only["start_s"] == 8.5 and only["end_s"] == 11.0


def test_validate_selection_never_trims_below_the_minimum_and_keeps_the_target_band():
    segs = [{"start_s": i * 40.0, "end_s": i * 40.0 + 10.0, "importance": 3, "reason": "r"} for i in range(17)]
    out = cutlist.validate_selection(segs, 700.0, target_s=45.0, mode="summary")                      # 170 s of picks asked to fit 45 s: every segment is trimmed hard
    lens = [s["end_s"] - s["start_s"] for s in out["segments"]]
    assert min(lens) >= cutlist.MIN_OUT_SEGMENT_S - 1e-9 and out["total_s"] <= 45.0 * 1.15 + 1e-6 and len(lens) >= 10


# ------------------------------------------------------------------------------------------------ jobs table: cancel plan, sweeper, daily counter
@pytest.fixture
def table():
    with mock_aws():
        db = boto3.resource("dynamodb", region_name="us-west-2")
        db.create_table(TableName=TABLE, KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
        yield db.Table(TABLE)


def row_for(job, n=2, credits=3, now=None, **kw):
    vids = [{"video_id": f"v{i + 1}", "key": f"orig/{USER}/{i}.mp4", "minutes": 12.0, "cls": "720p_h264", "has_audio": True, "size_bytes": 1, "credits": credits} for i in range(n)]
    r = jobs.new_row(job, USER, vids, prompt="", target_s=None, language="", app_language="", mixed_languages=False, render=True, locale="en", credits=credits * n, credit_mode="launcher", cap_usd=0.5, now=now)
    r.update(kw)
    return r


def test_the_cancel_plan_refunds_unfinished_videos_in_full_and_settles_finished_ones_as_usual():
    item = row_for("j", n=3, credits=4)
    item["vids"]["v1"]["status"] = "done"
    item["vids"]["v2"]["status"] = "degraded"
    item["vids"]["v3"]["status"] = "running"
    p = jobs.settle_plan(item, cancelled=True)
    assert p["state"] == "cancelled" and p["refunds"] == [{"video_id": "v2", "credits": 2, "reason": "degraded"}, {"video_id": "v3", "credits": 4, "reason": "cancelled"}] and p["error_code"] is None
    item["vids"]["v3"]["status"] = "done"
    assert jobs.settle_plan(item, cancelled=True)["state"] == "degraded"                                # everything had finished before the cancel landed: the normal end
    item2 = row_for("j2", n=1, credits=3)
    assert jobs.settle_plan(item2, cancelled=False)["refunds"] == [{"video_id": "v1", "credits": 3, "reason": "failed"}]       # without the cancel flag an unfinished video is a failure (as in slice 3)
    odd = row_for("j3", n=1, credits=5)
    odd["vids"]["v1"]["status"] = "degraded"
    assert jobs.settle_plan(odd)["refunds"][0]["credits"] == 2                                          # half, rounded down


class Sfn:
    def __init__(self, status):
        self.status, self.asked = status, []

    def describe_execution(self, executionArn):
        self.asked.append(executionArn)
        return {"status": self.status}


def test_the_sweeper_settles_orphans_and_leaves_running_jobs_alone(table, monkeypatch):
    from lv import credits as lvcredits
    refunds = []
    monkeypatch.setattr(lvcredits, "settle", lambda user, job, vid, credits, reason, client=None: (refunds.append((job, vid, credits, reason)), {"ok": True, "refunded": credits})[1])
    now = 1_800_000_000.0
    old = now - 6 * 3600
    orphan = row_for("orphan", now=old, state="queued")                                                 # reserved, the API died before StartExecution: no execution
    dead = row_for("dead", now=old, state="running", execution_arn="arn:x:dead")                       # its execution failed and the status event was lost
    alive = row_for("alive", now=old, state="running", execution_arn="arn:x:alive")
    fresh = row_for("fresh", now=now - 600, state="running")
    resumed = row_for("resumed", now=old, state="running", execution_arn="arn:x:r", last_start_at=jobs.now_iso(now - 300))
    done = row_for("done", now=old, state="done", settled=True)
    for r in (orphan, dead, alive, fresh, resumed, done):
        table.put_item(Item=r)
    table.put_item(Item={"job_id": f"DAY#{USER}#20261129", "n": 3})                                      # counters and upload rows are not jobs
    sfn = type("S", (), {"describe_execution": staticmethod(lambda executionArn: {"status": "RUNNING" if executionArn.endswith("alive") else "FAILED"})})
    out = lvsettle.sweep(table, sfn, now=now, hours=4)
    assert sorted(out["swept"]) == ["dead", "orphan"] and out["running"] == 1
    assert sorted(refunds) == [("dead", "v1", 3, "failed"), ("dead", "v2", 3, "failed"), ("orphan", "v1", 3, "failed"), ("orphan", "v2", 3, "failed")]
    o = jobs.get(table, "orphan")
    assert o["state"] == "failed" and o["settled"] is True and o["error_code"] == "START_FAILED" and int(o["credits_refunded"]) == 6
    assert jobs.get(table, "alive").get("settled") is None and jobs.get(table, "fresh").get("settled") is None and jobs.get(table, "resumed").get("settled") is None
    again = lvsettle.sweep(table, sfn, now=now, hours=4)                                                 # idempotent: nothing is refunded twice
    assert again["swept"] == [] and len(refunds) == 4
    assert failure_kinds.verdict({"status": "FAILED", "failure_code": "START_FAILED", "resumes": 0, "plan_key": "lv"}).kind == failure_kinds.RESUME_OK


def test_the_settle_function_dispatches_the_hourly_schedule_to_the_sweeper(table, monkeypatch):
    import lv_handlers as H
    H._clients.update({"table": table, "sfn": Sfn("RUNNING")})
    try:
        out = H.settle({"source": "aws.events", "detail-type": "Scheduled Event"})
        assert out == {"checked": 0, "swept": [], "running": 0}
        assert H.settle({"detail": {"name": "x" * 36 + "-r1"}}) == {"settled": False, "reason": "no such job"}
        assert H.settle({}) == {"settled": False, "reason": "no job"}
    finally:
        H._clients.clear()


def test_a_resumed_charge_has_its_own_credit_reference(table):
    assert jobs.credit_ref("job", None) == "job" and jobs.credit_ref("job", {"cref": "job~r1"}) == "job~r1"


def test_the_daily_counter_is_one_conditional_write_and_returns_a_count(table):
    now = 1_800_000_000.0
    assert [jobs.take_daily(table, USER, 2, now) for _ in range(3)] == [True, True, False]
    jobs.return_daily(table, USER, now)
    assert jobs.take_daily(table, USER, 2, now) is True and jobs.take_daily(table, USER, 2, now) is False
    assert jobs.take_daily(table, USER, 2, now + 86400) is True                                          # the next UTC day
    assert jobs.take_daily(table, "other", 1, now) is True
    jobs.return_daily(table, "never-started", now)                                                       # returning where nothing was taken is harmless
    assert jobs.next_day_iso(now).endswith("T00:00:00Z")


# ------------------------------------------------------------------------------------------------ text catalog
def test_every_new_key_exists_in_english_and_spanish_and_the_blocked_failure_is_terminal():
    keys = ["lv.err.daily_limit", "lv.err.not_running", "lv.err.not_resumable", "lv.err.still_settling", "lv.err.bad_upload", "lv.err.free_not_available", "lv.err.free_app_only", "lv.cancelled", "lv.cancelled_none", "fail.lv_blocked"]
    for k in keys:
        assert i18n.t(k, "en", limit=10) and i18n.t(k, "es", limit=10) and i18n.t(k, "en", limit=10) != i18n.t(k, "es", limit=10), k
    assert "10" in i18n.t("lv.err.daily_limit", "en", limit=10)
    v = failure_kinds.verdict({"status": "FAILED", "failure_code": "LvBlocked", "resumes": 0, "plan_key": "lv"})
    assert v.terminal and v.retry_kind == failure_kinds.EDIT and v.message_key == "fail.lv_blocked"
