"""R314, recording-led videos: the spoken WORDS of a recording, from the digest service to the Plan step's input.

  1. the digest stack (moto S3 + DynamoDB, a real ffmpeg on synthetic videos, a fake Transcribe that answers an INVENTED Spanish talk about bread, fake models): a digest asked with `words` keeps `words.json`
     beside the digest, skips the speech gate, checks ALL the words, and is another digest (its own id) than the one made without; a digest asked as before is exactly what it was;
  2. the digest API: `words: true` on a source of `start` / `estimate`, `words: true` on `get`;
  3. the understand steps of the generate workflow (the launcher on moto, the digest service faked at its contract): the recording's digest is asked with the words, `recording.json` is kept for the Plan step, and
     anything that makes the words unusable turns the route back to today's story video, by today's rules;
  4. the editor does not open a recording-led video.
No AWS, no network, no model, USD 0."""
import json

import pytest
from moto import mock_aws

import lv_digest_api as API
import lv_digest_handlers as DH
import lv_handlers as H
from common import digest_client as DC, edit_intent as EI, understand as U
from lv import chunks as lvchunks, digest as D, digest_store as DS, jobs, stt_chunks
from tests import lv_helpers as V, rec_helpers as RH
from tests.digest_helpers import DBUCKET, UP1, USER, FakeModel, ctx_of, digest_doc, make_world, new_digest, run_digest   # noqa: F401
from tests.test_lv_handlers import FakeTranscribe

TALK_ES = RH.BREAD_ES[:5]                      # ends at about 22 s: inside the 28 s synthetic video
N_WORDS = sum(len(s.split()) for s, _ in TALK_ES)
ITEM_FIELDS = ("job_id", "user_id", "locale", "prompt", "target_s", "language", "app_language", "mixed_languages", "render", "cap_usd", "credit_mode", "video_id", "key", "credits", "digest", "speech_gate")   # backend/lv_digest_stack.py ctx_fields: what the state machine gives a chunk stage


@pytest.fixture(scope="module")
def vids(tmp_path_factory):
    d = tmp_path_factory.mktemp("recw")
    return {"talk": V.concat_video(str(d / "a.mp4"), audio=True), "silent": V.concat_video(str(d / "s.mp4")),
            "clip": V.concat_video(str(d / "c.mp4"), scenes=(("testsrc", 6), ("smptebars", 6)), size="180x320", audio=True)}


@pytest.fixture
def aws_():
    with mock_aws():
        yield


def keys(w, bucket=DBUCKET):
    return sorted(o["Key"] for o in w.s3.list_objects_v2(Bucket=bucket).get("Contents", []))


def words_digest(w, duration_s, has_audio=True):
    import os
    ident = D.source_ident("upload", UP1, os.path.getsize(w.path), duration_s)
    did = D.digest_id(USER, ident, D.WORDS_VERSION)
    row = DS.new_row(did, USER, ident, w.key, duration_s=duration_s, has_audio=has_audio, light=D.is_light(duration_s), words=True)
    assert jobs.put_new(w.t, row)
    return did, row


def run_words(w, did, until="finish"):
    """The state machine's order, with the execution input the starter really builds and the chunk stages given ONLY the fields the state machine's item selector passes (so `keep_words` reaches them from the row)."""
    row = jobs.get(w.t, did)
    ctx = {**DH.execution_input(row), "cap_usd": float(DS.num(row["cap_usd"]))}
    pr = DH.probe(ctx)
    st = {**ctx, "probe": pr}
    DH.screen(st)
    for c in pr["chunks"]:
        item = {**{k: ctx[k] for k in ITEM_FIELDS}, "chunk": c, "fingerprint": pr["fingerprint"], "method": pr["method"], "has_audio": pr["has_audio"]}
        if not pr["light"]:
            H.scenes(item)
        if pr["has_audio"]:
            s = H.stt_start(item)
            if not s["done"]:
                H.stt_parse({**item, "stt": s, "poll": {"TranscriptionJob": w.tc.get_transcription_job(s["job_name"])["TranscriptionJob"]}})
    st["merge"] = DH.light({"op": "merge", "event": st})
    if until == "merge":
        return st
    st["describe"] = DH.describe(st)
    st["finish"] = DH.light({"op": "finish", "event": st})
    return st


def words_json(w, did):
    return json.loads(w.s3.get_object(Bucket=DBUCKET, Key=f"dg/{USER}/{did}/words.json")["Body"].read())


def spanish(w, sentences=TALK_ES, status="COMPLETED"):
    w.tc = FakeTranscribe(w.s3, RH.transcribe_doc(sentences), status)
    H._clients["transcribe"] = w.tc


# ================================================================================================ 1. the digest stack
def test_a_digest_asked_with_words_keeps_every_spoken_word_and_skips_the_speech_gate(aws_, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=False)                                        # the gate WOULD say "no speech": it is not asked
    spanish(w)
    did, row = words_digest(w, 28.0)
    assert row["words"] is True and DH.execution_input(row)["speech_gate"] is False and DH.execution_input(row)["keep_words"] is True
    st = run_words(w, did)
    assert w.gate_calls == [] and len(w.tc.started) == 1 and st["merge"]["chunks_without_speech"] == 0
    doc = words_json(w, did)
    assert doc["schema"] == "vmk.words.v1" == U.WORDS_SCHEMA and doc["digest_id"] == did and doc["language"] == "es-US" and doc["duration_s"] == pytest.approx(28.0, abs=0.1)
    assert doc["has_speech"] is True and doc["complete"] is True and doc["text_checked"] is True and doc["count"] == len(doc["words"]) == N_WORDS and U.words_usable(doc)
    assert doc["words"][0] == [0.5, 0.84, "Hola", "S1"] and [x[2] for x in doc["words"][:3]] == ["Hola", "a", "todos."] and doc["words"] == [[a, b, t.lstrip("¿"), "S1"] for t, a, b in RH.word_times(TALK_ES)]
    assert " ".join(w.safety) == " ".join(x[2] for x in doc["words"])                              # ALL the words went through the text check
    row = jobs.get(w.t, did)
    assert row["state"] == "ready" and row["words_key"] == f"dg/{USER}/{did}/words.json" and row["digest_key"] == f"dg/{USER}/{did}/digest.json"
    assert D.validate(digest_doc(w, did)) == [] and digest_doc(w, did)["header"]["has_speech"] is True          # the digest itself is the usual one
    ks = keys(w)
    assert f"dg/{USER}/{did}/words.json" in ks and all(k.startswith(f"dg/{USER}/{did}/") for k in ks) and not any("/c/" in k or "/w/" in k for k in ks)   # under the person's prefix; the work files are gone
    v = DS.status_view(row)
    assert v["words"] is True and "words_key" not in v


def test_a_digest_asked_as_before_is_exactly_what_it_was(aws_, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"], speech=True)
    spanish(w)
    did, row = new_digest(w, 28.0)
    assert "words" not in row and did == D.digest_id(USER, w.ident) and did != D.digest_id(USER, w.ident, D.WORDS_VERSION) and D.ID_RE.match(D.digest_id(USER, w.ident, D.WORDS_VERSION))
    assert DH.execution_input(row) == {"job_id": did, "user_id": USER, "video_id": "v1", "key": w.key, "credits": 0, "credit_mode": "off", "cap_usd": float(DS.num(row["cap_usd"])), "prompt": "", "target_s": 0, "language": "",
                                       "app_language": "", "mixed_languages": False, "render": False, "locale": "en", "digest": True, "speech_gate": True}
    st = run_digest(w, did, until="merge")
    pr = st["probe"]
    plan = H._plan(ctx_of(w, did))
    chunk = H._store(ctx_of(w, did), pr["fingerprint"]).get(lvchunks.chunk_key(pr["fingerprint"], "stt", pr["chunks"][0], stt_chunks.stt_params(plan, True)))
    assert "word_list" not in chunk and chunk["words"] == N_WORDS and H._jobstore(ctx_of(w, did)).get("words") is None      # the chunk result and the work files hold no word list
    DH.describe(st)
    DH.light({"op": "finish", "event": st})
    assert len(w.gate_calls) == 1 and not any(k.endswith("words.json") for k in keys(w)) and len(w.safety) == 1
    row = jobs.get(w.t, did)
    assert "words_key" not in row and "words" not in DS.status_view(row) and H.keep_words(ctx_of(w, did)) is False and H.keep_words({"job_id": "x"}) is False


def test_words_that_the_text_check_could_not_read_are_marked_not_checked(aws_, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"])
    spanish(w)
    H._clients["safety_check"] = lambda text: {"block": None, "source": "fallback", "cost_usd": 0.0}           # the model did not answer: the word screen decided
    did, _ = words_digest(w, 28.0)
    run_words(w, did)
    doc = words_json(w, did)
    assert doc["text_checked"] is False and doc["complete"] is True and U.words_usable(doc) is False


def test_blocked_words_are_never_kept(aws_, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"])
    spanish(w)
    H._clients["safety_check"] = lambda text: {"block": "other_harm", "source": "model", "cost_usd": 0.001}
    did, _ = words_digest(w, 28.0)
    with pytest.raises(DH.DigestBlocked):
        run_words(w, did)
    assert f"dg/{USER}/{did}/words.json" not in keys(w) and "words_key" not in jobs.get(w.t, did)            # (the run's work files stay under the person's prefix until the 30-day rule, like the transcript of any failed digest)


def test_a_failed_transcription_marks_the_words_incomplete(aws_, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"])
    spanish(w, status="FAILED")
    did, _ = words_digest(w, 28.0)
    run_words(w, did)
    doc = words_json(w, did)
    assert doc["complete"] is False and doc["words"] == [] and U.words_usable(doc) is False


def test_a_file_with_no_sound_keeps_an_empty_word_list(aws_, vids, monkeypatch):
    w = make_world(monkeypatch, vids["silent"])
    did, _ = words_digest(w, 28.0, has_audio=False)
    run_words(w, did)
    doc = words_json(w, did)
    assert doc["words"] == [] and doc["has_speech"] is False and doc["complete"] is True and doc["text_checked"] is True and U.words_usable(doc) and w.tc.started == []


def test_a_recording_of_twenty_seconds_or_less_takes_the_same_path(aws_, vids, monkeypatch):
    w = make_world(monkeypatch, vids["clip"])
    spanish(w, RH.BREAD_ES[:3])
    did, row = words_digest(w, 12.0)
    st = run_words(w, did)
    doc = words_json(w, did)
    assert st["probe"]["light"] is True and w.gate_calls == [] and len(w.tc.started) == 1 and U.words_usable(doc) and doc["words"][0][2] == "Hola" and doc["count"] == sum(len(s.split()) for s, _ in RH.BREAD_ES[:3])
    assert digest_doc(w, did)["header"]["kind"] == "light"


# ================================================================================================ 2. the digest API
@pytest.fixture
def api(aws_, vids, monkeypatch):
    w = make_world(monkeypatch, vids["talk"])
    spanish(w)
    monkeypatch.setenv("DIGEST_STARTER_WAIT_S", "0")
    w.sent = []
    API._clients.clear()
    API._clients.update({"table": w.t, "s3": w.s3, "send": lambda ids: w.sent.extend(ids)})
    yield w
    API._clients.clear()


def call(op, **kw):
    return API.handler({"op": op, "user_id": USER, **kw}, None)


def test_start_with_words_is_another_digest_of_the_same_source(api):
    r = call("start", sources=[{"ref": "plain", "upload_id": UP1, "duration_s": 28.0}, {"ref": "rec", "upload_id": UP1, "duration_s": 28.0, "words": True}, {"ref": "rec2", "upload_id": UP1, "duration_s": 28.0, "words": True},
                               {"ref": "junk", "upload_id": UP1, "duration_s": 28.0, "words": "yes"}])
    by = {x["ref"]: x for x in r["results"]}
    assert r["ok"] is True and by["plain"]["digest_id"] != by["rec"]["digest_id"] and by["rec"]["digest_id"] == by["rec2"]["digest_id"] and by["junk"]["digest_id"] == by["plain"]["digest_id"]
    assert sorted(api.sent) == sorted({by["plain"]["digest_id"], by["rec"]["digest_id"]}) and r["summary"]["new"] == 2
    plain, rec = jobs.get(api.t, by["plain"]["digest_id"]), jobs.get(api.t, by["rec"]["digest_id"])
    assert "words" not in plain and rec["words"] is True and by["rec"]["words"] is True and "words" not in by["plain"]
    est = D.estimate_cost(28.0, True)
    assert by["plain"]["est_usd"] == est["typical_usd"] and by["rec"]["est_usd"] == est["max_usd"]             # no gate: all the sound is transcribed
    e = call("estimate", sources=[{"ref": "a", "upload_id": UP1, "duration_s": 28.0}, {"ref": "b", "upload_id": UP1, "duration_s": 28.0, "words": True}])
    assert [x["typical_usd"] for x in e["results"]] == [est["typical_usd"], est["max_usd"]] and [x["cached"] for x in e["results"]] == [False, False]


def test_get_answers_the_words_only_when_asked_and_only_for_a_digest_that_kept_them(api):
    r = call("start", sources=[{"ref": "plain", "upload_id": UP1, "duration_s": 28.0}, {"ref": "rec", "upload_id": UP1, "duration_s": 28.0, "words": True}])
    plain, rec = r["results"][0]["digest_id"], r["results"][1]["digest_id"]
    run_words(api, rec)
    run_digest(api, plain)
    got = call("get", digest_ids=[rec, plain], inline=True, words=True)["results"]
    assert got[0]["status"] == "ready" and got[0]["words"]["schema"] == "vmk.words.v1" and got[0]["words"]["count"] == N_WORDS and U.words_usable(got[0]["words"]) and got[0]["digest"]["moments"]
    assert got[1]["status"] == "ready" and "words" not in got[1]
    assert all("words" not in x or x["words"] is True for x in call("get", digest_ids=[rec, plain], inline=True)["results"])   # not asked: only the flag of the status view
    assert "words" not in json.dumps(call("get", digest_ids=[plain], inline=True))                              # a digest of before answers exactly as before
    assert call("get", digest_ids=[rec], words=True) == {"ok": False, "code": "too_many_words", "max": 4}       # the words travel inline only
    assert call("get", digest_ids=[rec, plain] + ["dg" + f"{i:030x}" for i in range(3)], inline=True, words=True)["code"] == "too_many_words"
    assert call("estimate", sources=[{"ref": "b", "upload_id": UP1, "duration_s": 28.0, "words": True}])["results"][0]["cached"] is True
    assert call("get", digest_ids=[rec], inline=True, words=True, user_id="99999999-aaaa-4bbb-8ccc-333333333333")["results"] == [{"digest_id": rec, "status": "not_found"}]   # another person's


def test_the_client_passes_the_flag(monkeypatch):
    seen = []
    monkeypatch.setattr(DC, "_invoke", lambda payload, client=None: (seen.append(payload), {"ok": True})[1])
    DC.get("u1", ["dg1"], inline=True, max_tokens=60, words=True)
    DC.get("u1", ["dg1"], inline=True, max_tokens=60)
    assert seen == [{"op": "get", "user_id": "u1", "digest_ids": ["dg1"], "words": True, "inline": True, "max_tokens": 60}, {"op": "get", "user_id": "u1", "digest_ids": ["dg1"], "inline": True, "max_tokens": 60}]


# ================================================================================================ 3. the understand steps of the generate workflow
import understand_media as UM  # noqa: E402
from tests.test_digest_moments_r251 import A, FakeDigest, ent, run_understand, synth_doc, urow, ustate, ustep  # noqa: E402
from tests.test_prepare_after_create import video_row, wf  # noqa: E402,F401  (fixture: wf)
from tests.test_media_videos_raw import world  # noqa: E402,F401  (fixture)
from tests.test_plans import plans_on  # noqa: E402,F401  (fixture)
from tests.test_hardening import launcher  # noqa: E402,F401  (fixture)
from tests.test_media_videos import venv  # noqa: E402,F401  (fixture)

REC = "ab" * 8
ROUTE = {"route": "recording", "source_id": REC, "captions": "en"}
ITEM = {"user_id": A, "sk": f"m#{REC}", "kind": "video", "raw": True, "st": "ready", "ext": "mov", "w": 2160, "h": 3840, "dur": 22.5, "aud": True, "rot": 90, "hash": "h" * 64}


def words_doc(words=None, **kw):
    rows = [[a, b, t.lstrip("¿"), "S1"] for t, a, b in RH.word_times(TALK_ES)] if words is None else words
    return {**D.words_doc("dg" + REC.ljust(30, "0"), rows, language="es-US", duration_s=22.5, complete=True, text_checked=True), **kw}


class RecDigest(FakeDigest):
    """The digest service with the R314 additions of its contract: `words: true` on a source of `start`, `words: true` on `get`."""

    def __init__(self):
        super().__init__()
        self.words, self.started, self.word_gets = {}, [], []

    def _start(self, p):
        self.started.append(p["sources"])
        return super()._start(p)

    def _get(self, p):
        out = super()._get(p)
        if p.get("words"):
            self.word_gets.append(list(p["digest_ids"]))
            by = {self.did(k): v for k, v in self.words.items()}
            for r in out["results"]:
                if r.get("status") == "ready" and by.get(r["digest_id"]) is not None:
                    r["words"] = by[r["digest_id"]]
        return out


@pytest.fixture
def rec(wf, monkeypatch):
    f = RecDigest()
    monkeypatch.setenv("DIGEST_FUNCTION", "videomk-qa-lvd-api")
    monkeypatch.setenv("UNDERSTAND_STEP", "1")
    monkeypatch.setenv("MEDIA_BUCKET", "media-rec-test")
    monkeypatch.setattr(DC, "_invoke", f)
    from common import library as lib
    f.items = {REC: dict(ITEM)}
    monkeypatch.setattr(lib, "get_item", lambda user, mid, ready_only=True: f.items.get(mid) if user == A else None)
    f.wf = wf
    return f


def test_the_recordings_digest_is_asked_with_the_words_and_recording_json_is_kept_for_the_plan(rec):
    rec.add(REC, "ready", synth_doc(duration=22.5, gist="A person talks about bread in a kitchen."), after=1, cost=0.05)
    rec.words[REC] = words_doc()
    urow(rec.wf, "r-1")
    s = run_understand(ustate("r-1", [ent(REC, 22.5)], edit_route=dict(ROUTE)))
    assert rec.started == [[{"ref": REC, "library_item_id": REC, "words": True}]] and rec.word_gets == [[FakeDigest.did(REC)]]
    assert s["understand_done"] is True and s["recording"] == {"key": "generation/v2/r-1/assets/recording.json", "words": N_WORDS, "has_speech": True} and s["edit_route"] == ROUTE
    assert s["understand"]["ready"] == 0 and s["understand"]["fallback"] == 0 and s["understand"]["key"] == "" and s["understand"]["cost"] == 0.05 and "prepare_media" not in s and "understand_media" not in s
    assert [(e["id"], e["s"]) for e in s["understand"]["entries"]] == [(REC, "rec")]                            # kept whole: no moments, no clip path
    doc = UM._get_json(s["recording"]["key"])
    assert doc["schema"] == "vmk.recording.v1" and doc["screened"] is True and doc["gist"] == "A person talks about bread in a kitchen." and doc["digest_id"] == FakeDigest.did(REC)
    assert doc["source"] == {"item": REC, "s3": {"bucket": "media-rec-test", "key": f"v/{A}/{REC}/original.mov"}, "duration": 22.5, "w": 2160, "h": 3840, "rotation": 90, "has_audio": True, "language": "es"}
    assert len(doc["words"]) == N_WORDS and doc["words"][0] == [0.5, 0.84, "Hola", "S1"]
    out = ustep("merge", s)                                                                                     # nothing to plan with as assets, and that is right: the recording IS the video
    assert out["recording"] == s["recording"] and out["edit_route"] == ROUTE and "video_assets" not in out and "understand" not in out and out["understood"] == {"sources": 0, "moments": 0, "fallback": 0, "dropped": 0}
    row = video_row(rec.wf, "r-1")
    assert float(row["c_digest"]) == pytest.approx(0.05) and "understand_phase" not in row and "rec_note" not in row
    from engine import recording_plan as RP
    plan, info = RP.build(doc, captions="source")                                                               # what the Plan step does with it
    assert RP.validate(plan) == [] and info["words"] == N_WORDS and plan["sources"][0]["s3"]["key"].endswith("/original.mov")


@pytest.mark.parametrize("words", [None, words_doc(text_checked=False), words_doc(complete=False), words_doc(schema="other"), {"words": "x"}, words_doc(words=[[1, 2]])])
def test_words_that_cannot_be_used_turn_the_route_back_to_the_story_video(rec, words):
    rec.add(REC, "cached", synth_doc(duration=22.5))
    if words is not None:
        rec.words[REC] = words
    urow(rec.wf, "r-2")
    s = run_understand(ustate("r-2", [ent(REC, 22.5)], edit_route=dict(ROUTE)))
    assert "recording" not in s and s["edit_route"] == {"route": "story", "was": "recording", "note": "fallback_story"} and not EI.is_recording(s)
    assert s["understand"]["ready"] == 1 and [(e["id"], e["s"]) for e in s["understand"]["entries"]] == [(REC, "ready")]   # its digest is still a good one: the story is told with its moments, as for any long video
    assert video_row(rec.wf, "r-2")["rec_note"] == "fallback_story"
    out = ustep("merge", s)
    assert [a["id"] for a in out["video_assets"]] == ["V1", "V2", "V3"] and out["edit_route"]["route"] == "story"


@pytest.mark.parametrize("kind,where", [("failed", "prepare"), ("paused", "prepare"), ("refused", "drop"), ("not_found", "drop")])
def test_a_recording_that_was_not_read_follows_todays_rules_for_that_source(rec, kind, where):
    rec.add(REC, kind)
    urow(rec.wf, "r-3")
    s = run_understand(ustate("r-3", [ent(REC, 22.5, start=0.0, sound=True)], edit_route=dict(ROUTE)))
    assert "recording" not in s and s["edit_route"]["route"] == "story" and s["edit_route"]["note"] == "fallback_story" and rec.word_gets == []
    if where == "prepare":
        assert s["prepare_media"] == [{"id": REC, "start": 0.0, "sound": True}]                                 # the clip path, exactly as without the digest
    else:
        assert "prepare_media" not in s and s["understand"]["drops"] and s["understand"]["drops"][0]["id"] == REC


def test_a_broken_step_or_a_missing_source_also_turns_the_route_back(rec):
    urow(rec.wf, "r-4")
    out = ustep("fallback", ustate("r-4", [ent(REC, 22.5)], edit_route=dict(ROUTE)))
    assert out["edit_route"]["route"] == "story" and out["prepare_media"] == [{"id": REC, "start": 0.0, "sound": False}] and video_row(rec.wf, "r-4")["rec_note"] == "fallback_story"
    other = "cd" * 8
    rec.add(other, "cached", synth_doc(duration=60.0))
    urow(rec.wf, "r-5")
    s = ustep("start", ustate("r-5", [ent(other, 60.0)], edit_route=dict(ROUTE)))                               # the route names a recording that is not among the videos to understand
    assert s["edit_route"]["route"] == "story" and rec.started[-1] == [{"ref": other, "library_item_id": other}]
    rec.items.clear()                                                                                          # the library item is gone when its facts are read
    rec.add(REC, "cached", synth_doc(duration=22.5))
    rec.words[REC] = words_doc()
    urow(rec.wf, "r-6")
    s = run_understand(ustate("r-6", [ent(REC, 22.5)], edit_route=dict(ROUTE)))
    assert "recording" not in s and s["edit_route"]["route"] == "story"


def test_a_request_without_the_route_asks_the_digest_exactly_as_before(rec):
    a = "a" * 16
    rec.add(a, "cached", synth_doc(duration=60.0))
    urow(rec.wf, "r-7")
    s = run_understand(ustate("r-7", [ent(a, 60.0)]))
    assert rec.started == [[{"ref": a, "library_item_id": a}]] and rec.word_gets == [] and "recording" not in s and "edit_route" not in s
    assert s["understand"]["ready"] == 1 and s["understand"]["entries"] == [{"id": a, "s": "ready", "keep_sound": True}] and "rec_note" not in video_row(rec.wf, "r-7")
    s2 = run_understand(ustate("r-8", [ent(a, 60.0)], edit_route={"route": "story"}))
    assert rec.started[-1] == [{"ref": a, "library_item_id": a}] and "recording" not in s2


def test_a_video_of_any_length_is_understood_when_it_is_the_recording():
    item = {"kind": "video", "raw": True, "hash": "h", "dur": 12.0}
    assert U.wants(item) is False and U.wants(item, any_length=True) is True and U.wants({**item, "dur": 45.0}) is True
    assert U.wants({**item, "raw": False}, any_length=True) is False and U.wants({**item, "dur": 0}, any_length=True) is False and U.wants(item, enabled=False, any_length=True) is False


# ================================================================================================ 4. the editor
def test_the_editor_refuses_a_recording_led_video_and_the_list_says_not_editable(aws):
    from engine.handlers import editor_common
    t = aws.Table("Videos")
    t.put_item(Item={"video_id": "ed-1", "user_id": "u-1", "status": "COMPLETE", "plan_key": "generation/v2/ed-1/plan_r1.json", "plan_kind": "recording"})
    t.put_item(Item={"video_id": "ed-2", "user_id": "u-1", "status": "COMPLETE", "plan_key": "generation/v2/ed-2/plan_r1.json"})
    ev = lambda vid, loc="en": {"pathParameters": {"user_id": "u-1", "video_id": vid}, "headers": {"X-Locale": loc}, "requestContext": {"authorizer": {"claims": {"sub": "u-1"}}}}   # noqa: E731
    item, err = editor_common.load_owned_video(ev("ed-1"))
    assert item is None and err["statusCode"] == 409 and json.loads(err["body"]) == {"code": "not_editable", "message": "A video that keeps your recording can't be edited yet."}
    assert json.loads(editor_common.load_owned_video(ev("ed-1", "es"))[1]["body"])["message"] == "Un video que conserva tu grabación aún no se puede editar."
    item, err = editor_common.load_owned_video(ev("ed-2"))
    assert err is None and item["video_id"] == "ed-2"
    import inspect

    import list_videos
    assert 'out["editable"] = bool(it.get("plan_key")) and it.get("plan_kind") != "recording"' in inspect.getsource(list_videos)
