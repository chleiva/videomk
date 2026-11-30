"""R247, the video digest: the stage functions in the ORDER the state machine runs them, on moto S3 and DynamoDB, a real ffmpeg on synthetic videos, a fake Transcribe, a fake model that answers in the shape of the real prompts. No AWS,
no network, no model, USD 0. What is checked: the digest of a talk, of a video with NO speech (no Transcribe job at all, the visual description still there), of a silent file, of a short clip (the light digest: ONE moment, ONE model
call, no scene pass), the library source read in place, ownership in every stage, the safety reading, the cost accounting and the hard cap, idempotent stages, the failure record and the slot."""
import json

import pytest
from moto import mock_aws

import lv_digest_handlers as DH
import lv_handlers as H
from lv import chunks as lvchunks, digest as D, digest_passes as DP, digest_store as DS, jobs, stt_chunks
from tests import lv_helpers as V
from tests.digest_helpers import *   # noqa: F401,F403


@pytest.fixture(scope="module")
def vids(tmp_path_factory):
    d = tmp_path_factory.mktemp("dgv")
    return {"talk": V.concat_video(str(d / "a.mp4"), audio=True), "silent": V.concat_video(str(d / "s.mp4")),
            "clip": V.concat_video(str(d / "c.mp4"), scenes=(("testsrc", 6), ("smptebars", 6)), audio=True),
            "portrait": V.concat_video(str(d / "p.mp4"), scenes=(("testsrc", 4), ("smptebars", 4)), size="180x320", audio=True)}


@pytest.fixture
def aws():
    with mock_aws():
        yield


def keys(w, bucket=DBUCKET):
    return sorted(o["Key"] for o in w.s3.list_objects_v2(Bucket=bucket).get("Contents", []))


# ------------------------------------------------------------------------------------------------ a talk: the full digest
def test_the_digest_of_a_talk_end_to_end(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=True)
    did, _ = new_digest(w, 28.0)
    st = run_digest(w, did)
    assert st["probe"]["light"] is False and st["merge"]["segments"] == 3 and st["merge"]["chunks_without_speech"] == 0
    doc = digest_doc(w, did)
    assert D.validate(doc) == [] and doc["schema"] == "vmk.digest.v1" and doc["digest_id"] == did
    h = doc["header"]
    assert h["duration_s"] == pytest.approx(28.0, abs=0.1) and h["has_speech"] is True and h["has_audio"] is True and h["language"] == "en" and h["kind"] == "full" and h["gist"].startswith("A short talk about bees")
    assert 3 <= len(doc["moments"]) <= 4 and h["tokens"] == D.digest_tokens(doc) and h["moments"] == len(doc["moments"])
    for m in doc["moments"]:
        assert D.MIN_MOMENT_S <= m["end_s"] - m["start_s"] <= D.MAX_MOMENT_S and m["what_is_seen"] and 0 <= m["score"] <= 1 and m["why"].startswith("reason for")
        assert m["poster_key"].startswith(f"dg/{USER}/{did}/poster/") and m["poster_key"] in keys(w)
    assert any(m["has_speech"] and m["what_is_said"] for m in doc["moments"]) and doc["moments"][0]["what_is_said"].startswith("Welcome to the show")
    # what ran: one Transcribe job, one gate call, one safety reading, ONE sheet call for the pool and ONE gist call
    assert len(w.tc.started) == 1 and len(w.gate_calls) == 1 and len(w.verdicts) == 1
    assert doc["speech"]["gate"] and doc["speech"]["gate"][0]["speech"] is True and doc["speech"]["gate"][0]["chunk"] == 0      # the numbers behind a YES are kept in the digest too
    kinds = [c["system"] for c in w.model.calls]
    assert kinds.count(DP.DESCRIBE_SYSTEM) == 1 and kinds.count(DP.GIST_SYSTEM) == 1 and len(w.model.calls) == 2 and w.model.calls[0]["images"] == 1
    assert len(w.safety) >= 1                                                                        # the words went through the create flow's text check
    # the row is the cache entry; everything of the run is under the person's prefix; the work files are gone
    row = jobs.get(w.t, did)
    assert row["state"] == "ready" and row["digest_key"] == f"dg/{USER}/{did}/digest.json" and "user_id" not in row and row["owner"] == USER and "gist" not in row
    ks = keys(w)
    assert all(k.startswith(f"dg/{USER}/{did}/") for k in ks) and not any("/c/" in k or "/w/" in k for k in ks) and f"dg/{USER}/{did}/digest.json" in ks
    assert not any(k.startswith("lv-scratch/") for k in ks) and not any(k.startswith(("work/", "res/", "orig/")) for k in ks)
    v = DS.status_view(row)
    assert v["status"] == "ready" and v["moments"] == len(doc["moments"]) and v["tokens"] == h["tokens"] and v["cost"]["c_digest_usd"] > 0 and "gist" not in v and "digest_key" not in v
    assert DS.active_count(w.t) == 0                                                                  # the slot is back


def test_the_cost_is_recorded_by_part_and_the_booked_estimates_are_replaced_by_the_actual_cost(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=True)
    did, _ = new_digest(w, 28.0)
    run_digest(w, did)
    row = jobs.get(w.t, did)
    assert int(row["usd_transcribe_micros"]) == round(0.006 * 28 / 60 * 1e6) and int(row["usd_bedrock_micros"]) > 0 and int(row["usd_compute_micros"]) > 0
    assert int(row["committed_micros"]) == int(row["usd_transcribe_micros"]) + int(row["usd_bedrock_micros"]) + int(row["usd_compute_micros"])    # every booked estimate was replaced by what it really cost
    c = digest_doc(w, did)["cost"]
    assert c["c_digest_usd"] == pytest.approx(int(row["committed_micros"]) / 1e6, abs=0.0005) and c["transcribe_seconds"] == pytest.approx(28.0, abs=0.5) and c["model_calls"] == 3 and c["images"] == 2
    assert c["bedrock_usd"] == pytest.approx(0.0006 + 0.0004 + 0.01 + 0.001 + 0.001 * 0, abs=0.0035)   # the screen, the sheet, the gist, the text check: from the model's own meta


# ------------------------------------------------------------------------------------------------ no speech: no Transcribe, still understood
def test_a_video_with_no_speech_never_starts_a_transcribe_job_and_is_still_understood(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=False)                                           # the gate says: no speech (the tone in the file is steady)
    did, _ = new_digest(w, 28.0)
    st = run_digest(w, did)
    assert w.tc.started == [] and len(w.gate_calls) == 1                                              # Transcribe is 72 % of the cost of a long run: not paid at all
    assert st["merge"]["segments"] == 0 and st["merge"]["chunks_without_speech"] == 1
    doc = digest_doc(w, did)
    assert D.validate(doc) == [] and doc["header"]["has_speech"] is False and doc["header"]["has_audio"] is True
    assert all(m["what_is_seen"] and m["what_is_said"] == "" and m["has_speech"] is False for m in doc["moments"])   # a silent trip video must still be understood
    assert doc["speech"]["chunks_without_speech"] == 1 and doc["cost"]["transcribe_usd"] == 0 and doc["header"]["language"] == ""      # nobody speaks: no language (the gist call answers "en" in the fake, as the real model did on the live trip film) and doc["cost"]["transcribe_seconds"] == 0
    assert w.safety == []                                                                             # nothing was said: no text check call
    assert len(w.model.calls) == 2                                                                    # the sheet and the gist: the description does not depend on sound


def test_a_file_with_no_audio_track_runs_no_speech_step_at_all(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["silent"], speech=True)
    did, _ = new_digest(w, 28.0, has_audio=False)
    st = run_digest(w, did)
    assert st["probe"]["has_audio"] is False and w.gate_calls == [] and w.tc.started == []
    doc = digest_doc(w, did)
    assert doc["header"]["has_audio"] is False and doc["header"]["has_speech"] is False and D.validate(doc) == [] and doc["cost"]["transcribe_usd"] == 0
    assert len(doc["moments"]) >= 3 and all(m["what_is_seen"] for m in doc["moments"])


# ------------------------------------------------------------------------------------------------ the light digest
def test_a_short_clip_is_one_moment_one_model_call_and_no_scene_pass(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["clip"], speech=False)
    did, _ = new_digest(w, 12.0)
    st = run_digest(w, did)
    assert st["probe"]["light"] is True
    doc = digest_doc(w, did)
    assert D.validate(doc) == [] and doc["header"]["kind"] == "light" and len(doc["moments"]) == 1
    m = doc["moments"][0]
    assert m["start_s"] == 0 and m["end_s"] == pytest.approx(12.0, abs=0.1) and m["what_is_seen"] and doc["header"]["gist"] == "A short clip of a garden table."
    assert [c["system"] for c in w.model.calls] == [DP.LIGHT_SYSTEM] and w.model.calls[0]["images"] == 1   # ONE call: description and gist together; no gist call
    assert w.tc.started == [] and len(w.gate_calls) == 1
    # the scene pass was skipped (the driver does not run it for a light source: the state machine's Choice): one scene = the whole clip
    assert doc["header"]["tokens"] < 120
    assert doc["cost"]["c_digest_usd"] < 0.01


def test_a_short_clip_with_speech_is_transcribed_and_its_words_are_in_the_moment(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["clip"], speech=True)
    did, _ = new_digest(w, 12.0)
    run_digest(w, did)
    doc = digest_doc(w, did)
    assert len(w.tc.started) == 1 and doc["header"]["has_speech"] is True and doc["moments"][0]["has_speech"] is True and doc["moments"][0]["what_is_said"].startswith("Welcome")


def test_a_portrait_clip_is_grabbed_portrait(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["portrait"], speech=False)
    did, _ = new_digest(w, 8.0)
    run_digest(w, did)
    assert DP.grab_size(180, 320) == DP.GRAB_PORTRAIT and DP.grab_size(1920, 1080) == DP.GRAB_LANDSCAPE and DP.grab_size(1080, 1080) == DP.GRAB_LANDSCAPE
    assert digest_doc(w, did)["moments"][0]["what_is_seen"]


# ------------------------------------------------------------------------------------------------ sources: a library video in place, and whose it is
def test_a_library_video_is_read_in_place_and_nothing_is_written_to_the_media_bucket(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=False, library=True)
    before = keys(w, MEDIA)
    did, _ = new_digest(w, 28.0, ref="ab" * 8, kind="library")
    run_digest(w, did)
    assert keys(w, MEDIA) == before == [w.key]                                                        # read only: no copy, no marker, no delete
    assert D.validate(digest_doc(w, did)) == [] and digest_doc(w, did)["source"] == {"kind": "library", "ref": "ab" * 8}


def test_another_persons_keys_are_refused_in_every_stage(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=False)
    did, _ = new_digest(w, 28.0)
    base = ctx_of(w, did)
    for key in (f"orig/{OTHER}/{UP1}", f"v/{OTHER}/{'ab' * 8}/original.mp4", f"orig/{USER}/../{OTHER}/{UP1}", "orig/x", f"work/{USER}/x"):
        ctx = {**base, "key": key}
        for stage in (lambda c: DH.probe(c), lambda c: H.src_bucket(c)):
            with pytest.raises((H.LvSourceMissing, H.LvLibrarySourceMissing, KeyError)):
                stage(ctx)
    ok = {**base, "key": f"orig/{USER}/{UP1}"}
    assert H.src_bucket(ok) == OBUCKET                                                                # the person's own upload: read from the lv upload bucket
    assert H.src_bucket({**base, "key": f"v/{USER}/{'ab' * 8}/original.mp4"}) == MEDIA
    assert H.src_bucket({k: v for k, v in base.items() if k != "digest"} | {"key": f"orig/{USER}/{UP1}"}) == DBUCKET   # (the lv job path is unchanged: its own bucket)


def test_a_missing_original_is_a_terminal_not_found_for_both_buckets(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=False)
    did, _ = new_digest(w, 28.0)
    w.s3.delete_object(Bucket=OBUCKET, Key=w.key)
    with pytest.raises(H.LvSourceMissing):
        DH.probe(ctx_of(w, did))
    assert issubclass(H.LvLibrarySourceMissing, H.LvSourceMissing)


def test_a_source_over_four_hours_or_twenty_gb_is_refused_at_the_probe(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=False)
    did, _ = new_digest(w, 28.0)
    monkeypatch.setattr(D, "MAX_SOURCE_S", -40.0)                                                      # (the limit has a minute of slack: 28 s is over a limit of -40 s)
    with pytest.raises(DH.DigestTooLong):
        DH.probe(ctx_of(w, did))
    monkeypatch.setattr(D, "MAX_SOURCE_S", 4 * 3600.0)
    monkeypatch.setattr(D, "MAX_SOURCE_BYTES", 100)
    with pytest.raises(DH.DigestTooBig):
        DH.probe(ctx_of(w, did))


# ------------------------------------------------------------------------------------------------ the safety reading
def test_a_refused_source_is_reported_with_its_reason_before_any_paid_step_and_a_real_verdict_is_a_strike(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=True)
    did, _ = new_digest(w, 28.0)
    H._clients["screen_verdict"] = lambda sheet: (False, "policy:graphic_gore", {"policy": "graphic_gore", "sure": True}, 0.0012)
    strikes = []
    from common import safety
    monkeypatch.setattr(safety, "enabled", lambda: True)
    monkeypatch.setattr(safety, "record_block", lambda user, cat, src, prompt, **kw: strikes.append((user, cat, src)))
    with pytest.raises(DH.DigestRefused):
        run_digest(w, did, until="screen")
    assert w.tc.started == [] and w.model.calls == [] and w.gate_calls == []                          # nothing paid after the refusal
    assert strikes == [(USER, "graphic_gore", "model")]
    ctx = ctx_of(w, did)
    out = DH.light({"op": "fail", "event": {**ctx, "error": {"Error": "DigestRefused", "Cause": json.dumps({"errorMessage": "policy:graphic_gore", "errorType": "DigestRefused"})}}})
    assert out["refused"] is True
    row = jobs.get(w.t, did)
    v = DS.status_view(row)
    assert row["state"] == "refused" and v["status"] == "refused" and v["reason"] == "policy:graphic_gore" and v["retryable"] is False and row["code"] == "DigestRefused"
    assert DS.claim(w.t, DS.new_row(did, USER, w.ident, w.key, duration_s=28.0, has_audio=True, light=False))[0] == "refused"      # a refusal is cached like a result: not re-run, not re-paid


def test_an_unsure_verdict_refuses_without_a_strike_and_a_failed_check_is_temporary_not_a_refusal(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=True)
    did, _ = new_digest(w, 28.0)
    from common import safety
    strikes = []
    monkeypatch.setattr(safety, "enabled", lambda: True)
    monkeypatch.setattr(safety, "record_block", lambda *a, **k: strikes.append(a))
    H._clients["screen_verdict"] = lambda sheet: (False, "policy:unsure", {}, 0.0006)
    with pytest.raises(DH.DigestRefused):
        run_digest(w, did, until="screen")
    assert strikes == []
    H._clients["screen_verdict"] = lambda sheet: (False, "policy:check failed (RuntimeError)", {}, 0.0)
    with pytest.raises(DH.DigestCheckFailed):
        run_digest(w, did, until="screen")
    DH.light({"op": "fail", "event": {**ctx_of(w, did), "error": {"Error": "DigestCheckFailed", "Cause": "{}"}}})
    v = DS.status_view(jobs.get(w.t, did))
    assert v["status"] == "failed" and v["retryable"] is True and v["code"] == "DigestCheckFailed"


def test_the_safety_sheet_is_screened_once_and_a_redrive_does_not_pay_it_again(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=False)
    did, _ = new_digest(w, 28.0)
    st = run_digest(w, did, until="screen")
    assert len(w.verdicts) == 1
    assert DH.screen(st)["skipped"] is True and len(w.verdicts) == 1


def test_words_stopped_by_the_text_check_refuse_the_digest(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=True)
    did, _ = new_digest(w, 28.0)
    H._clients["safety_check"] = lambda text: {"block": "hate_harassment", "source": "model", "cost_usd": 0.001}
    with pytest.raises(DH.DigestBlocked):
        run_digest(w, did)
    assert not any(k.endswith("digest.json") for k in keys(w))                                        # no digest is stored for blocked words


# ------------------------------------------------------------------------------------------------ degraded, caps, idempotence
def test_a_failed_model_call_gives_a_degraded_but_valid_digest_and_is_never_retried(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=True, model=FakeModel(fail=True))
    did, _ = new_digest(w, 28.0)
    run_digest(w, did)
    doc = digest_doc(w, did)
    assert D.validate(doc) == [] and doc["header"]["degraded"] is True
    assert len(w.model.calls) == 2                                                                    # one try for the sheet, one for the gist: no retry loop on a paid call
    assert all(m["what_is_seen"] for m in doc["moments"]) and doc["header"]["gist"]                   # a plain description from what was said, the gist from the moments' own text
    assert DS.status_view(jobs.get(w.t, did))["degraded"] is True


def test_the_hard_cost_cap_stops_a_paid_step_before_it_starts(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=True)
    did, _ = new_digest(w, 28.0)
    jobs.set_job(w.t, did, cap_usd=0.0001)
    with pytest.raises(jobs.CostHardCapExceeded):
        run_digest(w, did, until="screen")
    assert w.model.calls == [] and w.verdicts == [] and w.tc.started == []


def test_describe_and_finish_are_idempotent_a_redrive_pays_nothing_twice(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=True)
    did, _ = new_digest(w, 28.0)
    st = run_digest(w, did, until="describe")
    n_model = len(w.model.calls)
    again = DH.describe(st)
    assert again["skipped"] is True and len(w.model.calls) == n_model
    st["finish"] = DH.light({"op": "finish", "event": st})
    n_model, n_safety = len(w.model.calls), len(w.safety)
    f2 = DH.light({"op": "finish", "event": st})
    assert f2["skipped"] is True and len(w.model.calls) == n_model and len(w.safety) == n_safety and f2["digest_key"] == st["finish"]["digest_key"]


def test_a_second_run_on_the_same_chunk_results_does_not_pay_the_speech_again(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=True)
    did, _ = new_digest(w, 28.0)
    st = run_digest(w, did, until="merge")
    n = len(w.tc.started)
    c = st["probe"]["chunks"][0]
    item = {**ctx_of(w, did), "chunk": c, "fingerprint": st["probe"]["fingerprint"], "method": st["probe"]["method"], "has_audio": True}
    assert H.stt_start(item)["done"] is True and len(w.tc.started) == n and H.scenes(item)["skipped"] is True


# ------------------------------------------------------------------------------------------------ the merge across chunks (fabricated chunk results: a long video, no ffmpeg)
def test_the_merge_counts_the_chunks_the_gate_skipped_and_keeps_the_words_of_the_others(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=False)
    did, _ = new_digest(w, 1300.0)
    ctx = ctx_of(w, did)
    chunks = lvchunks.plan_chunks(1300.0)
    assert len(chunks) == 2
    fp = "f" * 32
    store = H._store(ctx, fp)
    plan = H._plan(ctx)
    for c, res in zip(chunks, ({"segments": [], "language": None, "billed_seconds": 0.0, "cost_usd": 0.0, "no_speech": True, "gate": {"speech": False, "reason": "no_voice"}},
                               stt_chunks.chunk_result(chunks[1], {"segments": [{"start": 5.0, "end": 12.0, "speaker": "S1", "text": "Here we are at the summit."}], "pauses": [[12.0, 12.5, 1]], "language": "en-US", "words": 6, "billed_seconds": 600.0, "cost_usd": 0.06}))):
        store.put(lvchunks.chunk_key(fp, "stt", c, stt_chunks.stt_params(plan, True)), res)
        store.put(lvchunks.chunk_key(fp, "scenes", c, H._scene_params("fast")), {"cuts": [], "scores": [], "fallback": False, "method": "fast", "analysed_s": 0})
    pr = {"duration_s": 1300.0, "has_audio": True, "fingerprint": fp, "method": "fast", "chunks": chunks, "light": False, "range_start_s": 0.0, "range_end_s": 1300.0}
    out = DH.merge({**ctx, "probe": pr})
    assert out["chunks_without_speech"] == 1 and out["segments"] == 1 and out["scenes"] == 1
    tr = H._jobstore(ctx).get("transcript")
    assert tr["chunks"] == 2 and tr["chunks_without_speech"] == 1 and tr["segments"][0]["start"] == chunks[1]["start"] + 5.0 and tr["gate"][0]["reason"] == "no_voice"


# ------------------------------------------------------------------------------------------------ the end of a digest: the failure record, the slot, the day's money
def test_a_failure_is_recorded_gives_the_slot_back_and_settles_the_reservation(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=True)
    did, _ = new_digest(w, 28.0)
    day = DS.day_of()
    assert DS.reserve_budget(w.t, USER, 0.50) is None
    w.t.update_item(Key={"job_id": did}, UpdateExpression="SET reserved_micros = :m, rday = :d", ExpressionAttributeValues={":m": 500_000, ":d": day})
    assert DS.take_slot(w.t, did) and DS.active_count(w.t) == 1
    jobs.set_job(w.t, did, state="running")
    ctx = ctx_of(w, did)
    out = DH.light({"op": "fail", "event": {**ctx, "error": {"Error": "States.TaskFailed", "Cause": "boom"}}})
    assert out["failed"] is True and out["refused"] is False
    row = jobs.get(w.t, did)
    assert row["state"] == "failed" and row["code"] and row["settled"] is True and "slot" not in row and DS.active_count(w.t) == 0
    assert DS.spent_today(w.t) == pytest.approx(0.0, abs=1e-6)                                         # nothing was spent: the whole reservation is back
    DH.light({"op": "fail", "event": {**ctx, "error": {"Error": "States.TaskFailed", "Cause": "boom"}}})   # twice: no second settlement
    assert DS.spent_today(w.t) == pytest.approx(0.0, abs=1e-6) and DS.active_count(w.t) == 0
    assert DS.status_view(row)["retryable"] is True


def test_a_finished_digest_settles_the_day_to_what_it_really_cost(aws, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=True)
    did, _ = new_digest(w, 28.0)
    day = DS.day_of()
    est = D.estimate_cost(28.0)["max_usd"]
    assert DS.reserve_budget(w.t, USER, est) is None
    w.t.update_item(Key={"job_id": did}, UpdateExpression="SET reserved_micros = :m, rday = :d", ExpressionAttributeValues={":m": int(round(est * 1e6)), ":d": day})
    run_digest(w, did)
    spent = DS.spent_today(w.t)
    assert spent == pytest.approx(int(jobs.get(w.t, did)["committed_micros"]) / 1e6, abs=1e-5) and spent < est
