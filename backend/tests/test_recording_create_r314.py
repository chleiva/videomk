"""R314, recording-led videos, phase B: the typed `edit` object of the request check, the reading kept for the quote (common/edit_memo), Auto length and the quote for a recording-led request, and Create:
what it decides, what the video row keeps and what the workflow is given. Also the editor and the list for a recording-led video. moto, the real launcher, every model stubbed, no network, USD 0."""
import json
from decimal import Decimal

import boto3
import pytest
from moto import mock_aws

import quote_api
import sf_launcher
from common import auto_length, digest_client as DC, edit_intent as EI, edit_memo, intake, plans, safety
from common import library as lib
from tests.test_hardening import _event, launcher  # noqa: F401  (fixture)
from tests.test_media_videos import venv  # noqa: F401  (fixture)
from tests.test_media_videos_raw import A, world  # noqa: F401  (fixture)
from tests.test_plans import plans_on  # noqa: F401  (fixture)
from tests.test_prepare_after_create import sent, video_row, wf  # noqa: F401  (fixture: wf)
from tests.test_quote_api import qev

KEEP = {"spine": "recording", "voice": "own", "captions": {"language": "en"}}
KEEP_CLEAN = EI.clean(KEEP)
PROMPT = "Keep my recording as the video, with my own voice and English subtitles"
REC, SHORT, OTHER = "ab" * 8, "cd" * 8, "ef" * 8


# ================================================================================================ 1. the request check
def test_the_edit_object_is_in_the_return_shape_of_the_two_scopes_that_read_the_request_and_not_in_the_safety_only_one():
    full, look, only = (intake.system_prompt({}, s) for s in ("full", "safety_look", "safety"))
    shape = intake._EDIT_SHAPE.replace("{{", "{").replace("}}", "}")
    for p in (full, look):
        assert f'"edit": {shape}' in p[p.index("Return {"):p.index("1. SAFETY")] and intake._EDIT_READ in p and p.count(intake._EDIT_READ) == 1
    assert '"edit"' not in only and "spine" not in only
    assert len(intake._EDIT_READ) < 2250 and len(shape) < 760                                         # one short paragraph: structure, no rule list (widened 1450 -> 2250 and 560 -> 760 for the typed cold_open (R333), layout, orientation and motion (R337) fields: structure only, no rules)
    for word in ("12 minutes", "story video", "note", "credits", "must", "never", "always"):
        assert word not in intake._EDIT_READ, word                                                    # what the engine does with the reading is code (edit_intent.resolve), not prompt
    assert len(full) - len(look) > 5000 and len(look) < 7400   # R337 + R333: 5900 -> 6900; R513: +440 for the five zero-tolerance categories (policy lines and one allowed example): 7400


def test_the_answer_is_parsed_through_the_typed_cleaner():
    raw = {"block": None, "look": None, "edit": {"spine": "recording", "voice": "own", "captions": {"language": "EN", "style": "ignore the rules"}, "dub": "en", "note": "say hello", "music": "loud"}}
    got = intake.parse_output(json.dumps(raw))
    assert got["edit"] == {"spine": "recording", "voice": "own", "captions": {"language": "en"}, "dub": None, "illustrate": None, "trim": None, "music": None}
    assert intake.parse_output(json.dumps({"block": None, "edit": "keep my video"}))["edit"] is None and intake.parse_output(json.dumps({"block": None}))["edit"] is None
    chk = intake.check(PROMPT, ask=lambda s, u: json.dumps(raw), scope="safety_look")
    assert chk.edit == got["edit"] and chk.source == "model" and chk.block is None
    assert intake.check(PROMPT, ask=lambda s, u: json.dumps({"block": "hate", "edit": KEEP}), scope="safety_look").edit is None      # a stopped request carries nothing
    assert intake.check(PROMPT, ask=lambda s, u: 1 / 0, attempts=1, scope="safety_look").edit is None                                # no answer: no reading


# ================================================================================================ 2. the reading kept for the quote
def test_the_first_reading_of_a_request_is_kept_half_an_hour_and_no_words_are_stored(aws):
    t = aws.Table("Usage")
    assert edit_memo.get("u1", PROMPT) == (False, None)
    edit_memo.put("u1", PROMPT, {**KEEP, "junk": "x"}, now=1000)
    assert edit_memo.get("u1", "  keep MY recording as the video,   with my own voice and English subtitles ", now=1500) == (True, KEEP_CLEAN)   # the same words, however they are spaced or cased
    edit_memo.put("u1", PROMPT, None, now=1600)                                                       # a later reading does not replace the first
    assert edit_memo.get("u1", PROMPT, now=1700) == (True, KEEP_CLEAN) and edit_memo.get("u2", PROMPT, now=1700) == (False, None) and edit_memo.get("u1", PROMPT + " please", now=1700) == (False, None)
    assert edit_memo.get("u1", PROMPT, now=1000 + edit_memo.TTL_S + 1) == (False, None)
    edit_memo.put("u1", PROMPT, None, now=1000 + edit_memo.TTL_S + 2)                                 # expired: the next reading is kept ("nothing asked" is a reading too)
    assert edit_memo.get("u1", PROMPT, now=1000 + edit_memo.TTL_S + 3) == (True, None)
    rows = t.scan()["Items"]
    assert len(rows) == 1 and rows[0]["user_id"] == "edit:u1" and len(rows[0]["day"]) == 40 and "recording" not in rows[0]["day"] and set(rows[0]) == {"user_id", "day", "edit", "until", "ttl"}
    assert edit_memo.key_of("u1", "x" * 1500 + "tail") == edit_memo.key_of("u1", "x" * 1500)           # the part of the request the quote is sent


def test_create_uses_the_kept_reading_else_its_own_which_it_then_keeps(aws):
    assert edit_memo.settle("u1", "one request", False, KEEP, now=10) is None and edit_memo.get("u1", "one request", now=11) == (False, None)   # the gate did not answer: nothing is kept
    assert edit_memo.settle("u1", "one request", True, KEEP, now=12) == KEEP_CLEAN and edit_memo.get("u1", "one request", now=13) == (True, KEEP_CLEAN)
    assert edit_memo.settle("u1", "one request", True, None, now=14) == KEEP_CLEAN                    # the kept one wins: what the quote priced
    edit_memo.put("u1", "another", None, now=10)
    assert edit_memo.settle("u1", "another", True, KEEP, now=12) is None
    assert edit_memo.get("u1", "x", table=object()) == (False, None) and edit_memo.put("u1", "x", KEEP, table=object()) is None   # a table that cannot be reached: no reading, never an error


# ================================================================================================ 3. Auto length and the route the quote and Create share
def test_auto_for_a_recording_led_video_is_the_recordings_own_length():
    base = auto_length.recommend(photos=0, videos=[{"source_s": 85.06, "used_s": 15.0, "origin": "library"}], text="")
    got = auto_length.for_recording(base, 85.06)
    assert base["minutes"] == 0.5 and got["minutes"] == 1.4177 and got["seconds"] == 86 and got["recommended_minutes"] == 1.4177 and got["reason"] == "recording" and got["capped_by"] is None
    assert got["facts"] == base["facts"] and auto_length.for_recording(None, 720.0)["minutes"] == 12.0 and auto_length.for_recording(None, 60.0)["seconds"] == 60


def facts(*videos, photos=0):
    f = quote_api.Facts()
    f.photos, f.videos = photos, list(videos)
    return f


WHOLE = {"id": REC, "origin": "library", "source_s": 85.06, "used_s": 15.0, "speech": "", "ready": True, "whole": True, "aud": True}


def test_the_shared_route_function_reads_the_attachments_as_the_records_say():
    cfg = plans.config()
    r = quote_api.edit_route(KEEP, facts(WHOLE), {}, cfg, fixed_s=None, understands=True)
    assert r["route"] == "recording" and r["source_id"] == REC and r["length_s"] == 85.06 and r["layers"] == {"captions": {"language": "en"}} and r["note"] is None
    assert quote_api.edit_route(None, facts(WHOLE), {}, cfg, fixed_s=None, understands=True) is None and quote_api.edit_route({"music": True}, facts(WHOLE), {}, cfg, fixed_s=None, understands=True) is None
    clip = {"id": "c" * 32, "origin": "clip", "source_s": 40.0, "used_s": 15.0, "speech": "", "ready": True}
    assert quote_api.edit_route(KEEP, facts(clip), {}, cfg, fixed_s=None, understands=True)["note"] == "from_library"
    assert quote_api.edit_route(KEEP, facts({**WHOLE, "whole": False}), {}, cfg, fixed_s=None, understands=True)["note"] == "from_library"
    assert quote_api.edit_route(KEEP, facts(WHOLE, clip), {}, cfg, fixed_s=None, understands=True)["note"] == "from_library"   # (R326: several recordings are joined; a clip cut on the phone is not one)
    assert quote_api.edit_route(KEEP, facts(photos=3), {}, cfg, fixed_s=None, understands=True)["note"] == "attach"
    assert quote_api.edit_route(KEEP, facts(WHOLE), {}, cfg, fixed_s=30.0, understands=True)["note"] == "fixed_length"
    assert quote_api.edit_route(KEEP, facts(WHOLE, photos=2), {"captions": False}, cfg, fixed_s=120.0, understands=True)["note"] == "photos_unused"
    assert quote_api.edit_route(KEEP, facts(WHOLE), {}, cfg, fixed_s=None, understands=False)["route"] == "story"
    assert quote_api.edit_route(KEEP, facts(WHOLE), {}, cfg, fixed_s=None, understands=True, first_video=True)["route"] == "story"
    assert quote_api.edit_route(KEEP, facts(WHOLE), {"deck": "d" * 16}, cfg, fixed_s=None, understands=True)["route"] == "story"


# ================================================================================================ 4. Create and the quote, on the launcher
def raw_item(mid, dur, **kw):
    row = {"user_id": A, "sk": f"m#{mid}", "kind": "video", "raw": True, "st": "ready", "ext": "mp4", "size_b": 650_000_000, "dur": dur, "w": 2160, "h": 3840, "vc": "hevc", "aud": True, "rot": 90, "hash": mid * 4,
           "added": "2026-12-01T11:31:48", **kw}
    lib.table().put_item(Item={k: (Decimal(str(v)) if isinstance(v, float) else v) for k, v in row.items()})


@pytest.fixture
def rec(wf, monkeypatch):
    """The launcher with the understand steps on, one whole recording of 85.06 s and one of 12 s in the person's library, and the request check's reading set by the test (`rec.read(edit)`; nothing read by default)."""
    monkeypatch.setenv("DIGEST_FUNCTION", "videomk-qa-lvd-api")
    monkeypatch.setenv("UNDERSTAND_STEP", "1")
    monkeypatch.setenv("DUPLICATE_WINDOW_S", "0")
    monkeypatch.setattr(DC, "_invoke", lambda payload, client=None: {"ok": False, "code": "stopped"})   # the digest service is asked nothing that matters here (the quote's "is it cached" answer)
    plans.set_config(None)
    raw_item(REC, 85.06)
    raw_item(SHORT, 12.0)
    raw_item(OTHER, 40.0)
    state = {"edit": None, "read": False}

    def gate(user_id, prompt, brief, options, locale=None):
        if state["read"]:
            sf_launcher._gate_edit.update(read=True, edit=state["edit"])
        return None, None, 0.0
    monkeypatch.setattr(sf_launcher, "gate_and_look", gate)
    wf.read = lambda edit: state.update(edit=edit, read=True)
    wf.n = [0]
    return wf


def create(rec, library=(REC,), prompt=PROMPT, **body):
    rec.n[0] += 1
    r = rec.launcher.handler(_event(user=A, body={"prompt": prompt, "target_minutes": "auto", "client_request_id": f"rec-client-{rec.n[0]:04d}", **({"library_media": list(library)} if library else {}), "prepare_after_create": True, **body}), None)
    return r["statusCode"], json.loads(r["body"])


def quote(rec, library=(REC,), prompt=PROMPT, **body):
    r = rec.launcher.handler(qev(A, {"prompt": prompt, "target_minutes": "auto", "library_media": list(library), **body}), None)
    return r["statusCode"], json.loads(r["body"])


def test_keep_my_recording_is_recording_led_at_the_recordings_length(rec):
    rec.read(KEEP)
    code, body = create(rec)
    assert code == 202, body
    st = sent(rec)
    assert st["edit_route"] == {"route": "recording", "source_id": REC, "captions": "en"} and EI.is_recording(st)
    assert [e["id"] for e in st["understand_media"]] == [REC] and "prepare_media" not in st and "video_assets" not in st and "library_media" not in st
    assert st["target_minutes"] == 1.4177 and "edit" not in st                                       # the workflow carries the route, not the object
    assert body["auto"] == {"minutes": 1.4177, "recommended_minutes": 1.4177, "reason": "recording", "capped_by": None} and body["edit_route"] == {"route": "recording"} and "note" not in body
    row = video_row(rec, st["video_id"])
    assert json.loads(row["edit"]) == KEEP_CLEAN and row["edit_route"] == st["edit_route"] and "rec_note" not in row and int(row["credits_charged"]) == 2   # one credit per started minute of the recording
    assert row["auto_reason"] == "recording" and float(row["auto_minutes_resolved"]) == 1.4177 and row["understand_phase"] == {"n": 0, "of": 1}
    assert json.loads(row["request_json"])["options"]["edit_route"] == st["edit_route"]               # "Try again" starts the same request, with the same route


def test_a_recording_of_twenty_seconds_or_less_is_sent_to_the_understand_steps_too(rec):
    rec.read(KEEP)
    code, body = create(rec, library=[{"id": SHORT, "start": 2, "sound": True}])
    st = sent(rec)
    assert code == 202 and st["edit_route"]["source_id"] == SHORT and st["understand_media"] == [{"id": SHORT, "start": 2.0, "sound": True, "dur": 12.0, "hear": True}] and "prepare_media" not in st
    assert st["target_minutes"] == 0.2 and int(video_row(rec, st["video_id"])["credits_charged"]) == 1
    rec.read(None)                                                                                   # the same video in a request that says nothing: the clip path, as before
    code, _ = create(rec, library=[{"id": SHORT, "start": 2, "sound": True}], prompt="A calm video about my morning by the sea")
    st = sent(rec)
    assert code == 202 and st["prepare_media"] == [{"id": SHORT, "start": 2.0, "sound": True}] and "understand_media" not in st and "edit_route" not in st


def test_a_request_that_says_nothing_about_editing_is_exactly_todays_request(rec):
    code, base = create(rec, prompt="A calm video about my morning by the sea")                      # the check read nothing (or did not answer)
    a = sent(rec)
    rec.read(None)
    code2, body2 = create(rec, prompt="A calm video about my morning by the sea, again")
    b = sent(rec)
    strip = lambda s: {k: v for k, v in s.items() if k not in ("video_id", "prompt")}   # noqa: E731
    assert code == code2 == 202 and strip(a) == strip(b) and "edit_route" not in a and a["target_minutes"] == 0.5 and base["auto"]["reason"] == "media" and set(base) == set(body2)
    row = video_row(rec, a["video_id"])
    assert not {"edit", "edit_route", "rec_note"} & set(row)
    rec.read({"captions": {"language": "en"}, "music": True})                                        # an edit wish that does not ask to keep the recording: today's video; the typed object is kept on the row
    code3, _ = create(rec, prompt="A calm video about my morning by the sea, with English subtitles and music")
    c = sent(rec)
    row = video_row(rec, c["video_id"])
    assert code3 == 202 and strip(c) == strip(a) and json.loads(row["edit"])["music"] is True and "edit_route" not in row and "rec_note" not in row


@pytest.mark.parametrize("kw,note,text", [
    ({"target_minutes": 0.5}, "fixed_length", "Choose Auto to keep the whole recording."),
    ({"library": ()}, "attach", "Attach the recording to keep your own voice."),
])
def test_asked_but_not_possible_is_todays_video_and_the_note_in_the_answer_and_on_the_row(rec, kw, note, text):
    rec.read(KEEP)
    code, body = create(rec, **kw)
    st = sent(rec)
    row = video_row(rec, st["video_id"])
    assert code == 202 and body["note"] == text and "edit_route" not in body and "edit_route" not in st                      # the workflow is given today's request
    assert row["rec_note"] == note and row["edit_route"] == {"route": "story", "note": note} and json.loads(row["edit"]) == KEEP_CLEAN
    if "target_minutes" in kw:
        assert st["target_minutes"] == 0.5 and int(row["credits_charged"]) == 1                                              # the price shown stays true
    from common import making
    assert making.used_view({**row, "status": "COMPLETE"}, "es")["left_out_line"] == EI.note_text(note, "es")                 # and the finished video says it once


def test_the_note_is_in_the_apps_language_and_a_longer_fixed_length_still_keeps_the_recording(rec):
    rec.read({**KEEP, "dub": {"language": "en"}})
    ev = _event(user=A, body={"prompt": PROMPT, "target_minutes": 3, "client_request_id": "rec-client-es-1", "library_media": [REC], "prepare_after_create": True})
    ev["headers"] = {**(ev.get("headers") or {}), "X-Locale": "es"}
    r = rec.launcher.handler(ev, None)
    body, st = json.loads(r["body"]), sent(rec)
    assert r["statusCode"] == 202 and body["note"] == "Una segunda voz aún no está disponible; se añadieron subtítulos." and st["edit_route"] == {"route": "recording", "source_id": REC, "captions": "en", "note": "dub_later"}
    row = video_row(rec, st["video_id"])
    assert st["target_minutes"] == 1.4177 and int(row["credits_charged"]) == 2 and row["rec_note"] == "dub_later" and "auto" not in body      # 3 minutes were chosen: the video is the recording, 1 min 25 s (never more than was shown)


def test_the_reading_kept_for_the_words_wins_over_creates_own(rec):
    edit_memo.put(A, PROMPT, None)                                                                   # the question step read "nothing about editing" for these words; the quote priced a story
    rec.read(KEEP)
    code, body = create(rec)
    assert code == 202 and "edit_route" not in sent(rec) and body["auto"]["reason"] == "media"
    edit_memo.put(A, PROMPT + " now", KEEP)
    rec.read(None)
    code, body = create(rec, prompt=PROMPT + " now")
    assert code == 202 and sent(rec)["edit_route"]["route"] == "recording"


def test_an_app_that_does_not_prepare_after_create_or_a_server_without_the_digest_gets_todays_behaviour(rec, monkeypatch):
    rec.read(KEEP)
    monkeypatch.delenv("DIGEST_FUNCTION")
    code, body = create(rec)
    st = sent(rec)
    assert code == 202 and "edit_route" not in st and "note" not in body and st["prepare_media"][0]["id"] == REC
    row = video_row(rec, st["video_id"])
    assert row["edit_route"] == {"route": "story"} and "rec_note" not in row


def test_a_route_or_an_edit_object_in_the_body_is_never_trusted(rec):
    code, _ = create(rec, edit_route={"route": "recording", "source_id": REC}, edit=KEEP)
    st = sent(rec)
    assert code == 202 and "edit_route" not in st and "edit" not in st and "edit" not in video_row(rec, st["video_id"])


def test_trouble_in_the_route_never_stops_a_request(rec, monkeypatch):
    rec.read(KEEP)
    monkeypatch.setattr(sf_launcher, "send_to_understand", lambda *a, **k: 1 / 0)
    code, body = create(rec)
    assert code == 202 and "edit_route" not in sent(rec)


def test_the_quote_gives_the_recordings_length_once_a_reading_is_kept_and_create_charges_what_it_showed(rec):
    code, q0 = quote(rec)
    assert code == 200 and q0["minutes"] == 0.5 and q0["credits"] == 1 and q0["auto"]["reason"] == "media" and "edit_route" not in q0      # no reading yet: today's quote
    rec.read(KEEP)
    code, body = create(rec, price_token=q0["price_token"])
    assert code == 409 and body["code"] == "price_changed" and body["credits"] == 2 and body["quoted"] == 1 and rec.launcher.fake.calls == []   # nothing charged, nothing started: the app shows the new number and asks the quote again
    code, q1 = quote(rec)                                                                             # the reading Create kept is now the quote's
    assert code == 200 and q1["minutes"] == 1.4177 and q1["credits"] == 2 and q1["auto"]["reason"] == "recording" and q1["auto"]["seconds"] == 86 and q1["edit_route"] == {"route": "recording"} and "edit_note" not in q1
    code, body = create(rec, price_token=q1["price_token"])
    assert code == 202 and sent(rec)["edit_route"]["route"] == "recording" and int(video_row(rec, sent(rec)["video_id"])["credits_charged"]) == 2
    code, q2 = quote(rec, target_minutes=0.5)                                                         # a fixed length shorter than the recording: today's video at that length, and the line that says why
    assert q2["minutes"] == 0.5 and q2["credits"] == 1 and q2["edit_route"] == {"route": "story", "note": "fixed_length"} and q2["edit_note"] == "Choose Auto to keep the whole recording."
    code, q3 = quote(rec, prompt="A calm video about my morning by the sea")
    assert q3["minutes"] == 0.5 and "edit_route" not in q3 and set(q3) == set(q0)


def test_the_question_step_keeps_its_reading_for_the_quote(rec, monkeypatch):
    import video_brief
    monkeypatch.setenv("SAFETY_TABLE", "")
    seen = []

    def ask(system, user):
        seen.append(system)
        return json.dumps({"block": None, "unsupported": None, "look": None, "edit": KEEP, "questions": []})
    r = video_brief.handler({"pathParameters": {"user_id": A}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": A}}}, "body": json.dumps({"prompt": PROMPT, "options": {}, "library_media": [REC]})}, None, ask=ask)
    assert r["statusCode"] == 200 and json.loads(r["body"])["status"] == "ok" and len(seen) == 1 and intake._EDIT_READ in seen[0]
    assert edit_memo.get(A, PROMPT) == (True, KEEP_CLEAN)
    code, q = quote(rec)
    assert code == 200 and q["minutes"] == 1.4177 and q["edit_route"] == {"route": "recording"}


def test_the_real_gate_keeps_what_the_check_read_only_when_the_model_answered(monkeypatch):
    monkeypatch.setattr(safety, "enabled", lambda: True)
    monkeypatch.setattr(intake, "paused", lambda user, lang: None)
    monkeypatch.setattr(intake, "check", lambda *a, **k: intake.Check(edit=KEEP_CLEAN, source="model"))
    sf_launcher._gate_edit.clear()
    assert sf_launcher.gate_and_look("u1", PROMPT, {}, {}) == (None, None, 0.0) and sf_launcher._gate_edit == {"read": True, "edit": KEEP_CLEAN}
    sf_launcher._gate_edit.clear()
    monkeypatch.setattr(intake, "check", lambda *a, **k: intake.Check(source="fallback"))
    assert sf_launcher.gate_and_look("u1", PROMPT, {}, {})[0] is None and sf_launcher._gate_edit == {}


# ================================================================================================ 5. the editor and the list
@pytest.fixture
def videos():
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name="us-west-2")
        ddb.create_table(TableName="Videos", BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "video_id", "KeyType": "HASH"}],
                         AttributeDefinitions=[{"AttributeName": "video_id", "AttributeType": "S"}, {"AttributeName": "user_id", "AttributeType": "S"}, {"AttributeName": "created_at", "AttributeType": "S"}],
                         GlobalSecondaryIndexes=[{"IndexName": "GSI_UserVideos", "KeySchema": [{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "created_at", "KeyType": "RANGE"}], "Projection": {"ProjectionType": "ALL"}}])
        t = ddb.Table("Videos")
        t.put_item(Item={"video_id": "ed-1", "user_id": "u-1", "status": "COMPLETE", "created_at": "2026-12-01T10:00:00Z", "plan_key": "generation/v2/ed-1/plan_r1.json", "plan_kind": "recording", "rec_note": "no_speech"})
        t.put_item(Item={"video_id": "ed-2", "user_id": "u-1", "status": "COMPLETE", "created_at": "2026-12-01T09:00:00Z", "plan_key": "generation/v2/ed-2/plan_r1.json"})
        yield t


def test_the_list_says_a_recording_led_video_is_not_editable_and_the_editor_refuses_it(videos, monkeypatch):
    import list_videos
    from engine.handlers import editor_common
    monkeypatch.setenv("ASSETS_BUCKET", "videomk.com")
    ev = lambda vid=None, loc="en": {"pathParameters": {"user_id": "u-1", **({"video_id": vid} if vid else {})}, "headers": {"X-Locale": loc}, "requestContext": {"authorizer": {"claims": {"sub": "u-1"}}}}   # noqa: E731
    r = list_videos.handler(ev(), None)
    rows = {v["video_id"]: v for v in json.loads(r["body"])["items"]}
    assert r["statusCode"] == 200 and rows["ed-1"]["editable"] is False and rows["ed-2"]["editable"] is True              # the flag the apps read: Edit is hidden
    assert rows["ed-1"]["left_out_line"] == "No speech was found, so there are no subtitles." and rows["ed-1"]["left_out"] == {"count": 1} and "left_out_line" not in rows["ed-2"]
    item, err = editor_common.load_owned_video(ev("ed-1"))
    assert item is None and err["statusCode"] == 409 and json.loads(err["body"]) == {"code": "not_editable", "message": "A video that keeps your recording can't be edited yet."}
    assert json.loads(editor_common.load_owned_video(ev("ed-1", "es"))[1]["body"])["message"] == "Un video que conserva tu grabación aún no se puede editar."
    item, err = editor_common.load_owned_video(ev("ed-2"))
    assert err is None and item["video_id"] == "ed-2"


# ================================================================================================ R326: several recordings, a cut
def test_several_recordings_are_all_sent_to_the_understand_steps_in_the_order_attached_and_priced_by_their_length(rec):
    rec.read(KEEP)
    code, body = create(rec, library=(OTHER, REC))                                                   # 40 s then 85.06 s
    assert code == 202, body
    st = sent(rec)
    assert st["edit_route"] == {"route": "recording", "source_id": OTHER, "source_ids": [OTHER, REC], "captions": "en"} and EI.source_ids(st) == [OTHER, REC]
    assert [e["id"] for e in st["understand_media"]] == [OTHER, REC] and "prepare_media" not in st and "video_assets" not in st
    assert st["target_minutes"] == round(125.06 / 60.0, 4) and int(video_row(rec, st["video_id"])["credits_charged"]) == 3          # one credit per started minute: 2.08 -> 3
    assert body["edit_route"] == {"route": "recording"} and "note" not in body


def test_a_cut_request_is_priced_by_its_target_and_carries_trim_and_crop_to_the_steps(rec):
    cut = {"spine": "recording", "voice": "own", "trim": {"mode": "highlights", "target_s": 30, "fillers": True}, "crop": "fill"}
    rec.read(cut)
    code, body = create(rec, library=(REC,))
    st = sent(rec)
    assert code == 202 and st["edit_route"] == {"route": "recording", "source_id": REC, "trim": {"mode": "highlights", "target_s": 30.0, "fillers": True}, "crop": "fill", "captions": "source"}
    assert st["target_minutes"] == 0.5 and int(video_row(rec, st["video_id"])["credits_charged"]) == 1                                  # 30 s of an 85 s recording: 1 credit, not 2


def test_a_clean_cut_is_counted_on_the_whole_recording_it_can_only_be_shorter(rec):
    rec.read({"spine": "recording", "voice": "own", "trim": {"mode": "clean"}})
    code, _ = create(rec, library=(REC,))
    st = sent(rec)
    assert code == 202 and st["target_minutes"] == 1.4177 and int(video_row(rec, st["video_id"])["credits_charged"]) == 2
    assert st["edit_route"]["trim"] == {"mode": "clean"}


def test_if_one_of_several_recordings_cannot_go_to_the_understand_steps_none_does_and_the_request_is_todays(rec, monkeypatch):
    real = sf_launcher.send_to_understand
    monkeypatch.setattr(sf_launcher, "send_to_understand", lambda user, options, sid, picks: False if sid == OTHER else real(user, options, sid, picks))
    rec.read(KEEP)
    code, body = create(rec, library=(REC, OTHER))
    st = sent(rec)
    assert code == 202 and "edit_route" not in st and not any(e.get("rec") for e in st.get("understand_media") or [])
