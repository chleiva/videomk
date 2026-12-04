"""Slice 1 of docs/AI_FLOW_REDESIGN.md: typed codes in place of free-text warnings, the delivery record, the API field. No model, no AWS."""
import copy
import json

import pytest

from common import ai_knobs, delivery, plans
from engine import plan as plan_mod
from engine.handlers import plan_handler


def _beat(scene, words=12):
    return {"narration": " ".join(["word"] * words) + ".", "scene": scene}


RAW = {"legit": True, "title": "Rain", "mood": "calm", "beats": [
    _beat({"type": "title", "props": {"title": "Rain", "subtitle": ""}}),
    _beat({"type": "no_such_scene", "props": {}}),
    _beat({"type": "image", "props": {"image_query": "rain on a window", "alt": "rain"}}),
    _beat({"type": "image", "props": {"image_query": "storm clouds", "alt": "clouds"}}),
]}


# ------------------------------------------------------------------------------ the notes are the same sentences, with a code
def test_a_note_is_the_same_string_and_carries_its_code():
    n = delivery.note("scene_replaced", "beat 3: scene replaced (bad chart)", scene=3, asked="chart")
    assert isinstance(n, str) and n == "beat 3: scene replaced (bad chart)" and "scene replaced" in n and n.startswith("beat 3")
    assert json.loads(json.dumps([n])) == ["beat 3: scene replaced (bad chart)"]
    assert delivery.classify(n) == {"code": "scene_replaced", "scene": 4, "asked": "chart"}   # 0-based in the sentence, 1-based in the record
    assert [w for w in [n, "x twice in a row"] if "twice in a row" not in w] == [n]            # the director's own filters keep working


def test_validate_plan_writes_typed_notes_and_the_sentences_did_not_change():
    plan, warnings = plan_mod.validate_plan(copy.deepcopy(RAW), max_images=1)
    assert any(w.startswith("beat 1: scene replaced (") for w in warnings)
    assert "beat 3: scene replaced (image budget of 1 reached)" in warnings
    by_code = {c["code"]: c for c in delivery.codes(warnings)}
    assert by_code["scene_replaced"]["scene"] == 2
    assert by_code["scene_over_image_budget"] == {"code": "scene_over_image_budget", "scene": 4, "asked": "image"}
    assert all(isinstance(w, delivery.Note) for w in warnings)
    assert plan["beats"][1]["scene"]["type"] == "title"


# every sentence a producer of the plan step writes today, and the code it must get (a new producer that is not here is `other`: counted, never lost)
LEGACY = [
    ("beat 0: not an object, dropped", "beat_dropped"), ("beat 2: narration too short, dropped", "beat_dropped"), ("beat 2: narration truncated", "narration_truncated"),
    ("beat 4: scene replaced (unknown scene type 'x')", "scene_replaced"), ("beat 4: scene replaced (image budget of 6 reached)", "scene_over_image_budget"),
    ("beat 5: chart replaced by a title card (at most 3 per video)", "scene_over_element_budget"), ("beat 5: chart twice in a row", "repeat_in_a_row"),
    ("beat 1: clip replaced by an image (no stock footage for current events)", "clip_to_image_news"),
    ("beat 1: clip replaced by an image (narration of 60 words is too long for stock footage)", "clip_to_image_long"),
    ("beat 1: montage reduced to one clip (narration too short)", "montage_reduced"), ("beat 1: montage reduced to 2 clips (narration too short)", "montage_reduced"),
    ("beat 3: gallery named photos that do not exist, replaced", "photo_missing"), ("beat 3: collage named a photo that does not exist, replaced", "photo_missing"),
    ("beat 6: silent beat dropped (a chart scene needs narration)", "beat_dropped"), ("beat 2: gallery trimmed to 3 photographs (image budget)", "gallery_trimmed"),
    ("beat 2: gallery reduced to one photograph (image budget)", "gallery_trimmed"), ("voices adjusted (more than 3 speakers)", "voices_adjusted"), ("voice: a British man, closest is Brian", "voices_adjusted"),
    ("look: the repair failed; the plan was left as written", "look_repair_failed"), ("look presenter: 2 scene(s) converted to keep the look (40% -> 90% of the time)", "look_converted"),
    ("polyglot: the language check failed; the plan was left as written", "polyglot_note"), ("language: beat 3 is in fr, not es; the rewrite failed, the line was kept", "language_line_kept"),
    ("beat 3: stat written on the board", "board_written"), ("whiteboard: 2 drawing(s) not in the library, written as labels", "board_labels"),
    ("whiteboard video: 1 beat(s) kept another scene type", "board_other_type"), ("board scenes: 2 beat(s) over the limits became normal scenes", "board_to_normal"),
    ("presenter: beat 3 became a presenter scene", "presenter_adjusted"),
    ("own media missing from the plan: repaired before the render (OWN_MEDIA_MISSING_REPAIRED)", "own_media_repaired"),
]


@pytest.mark.parametrize("sentence,code", LEGACY)
def test_every_older_sentence_has_a_code(sentence, code):
    assert delivery.classify(sentence)["code"] == code
    assert code in delivery.CODES


# R498: the length and fact notes are typed where they are made; as untyped sentences they are no longer matched by text (they made false lines in script mode)
TYPED_AT_SOURCE = [
    "grounding: 3 beats had unsupported specifics, 2 rewritten",
    "grounding: 1 beat(s) had the unverified sentence dropped by code, 2 unverified specific(s) stay in the narration (recorded in the plan)",
    "grounding: 0 beat(s) had the unverified sentence dropped by code, 2 unverified specific(s) stay in the narration (recorded in the plan)",
    "length: estimated 80 s for 60 s asked, cut 3 sentences and 1 beats (40 words) to 61 s",
    "length: estimated 40 s for 60 s asked, 3 of 4 beats lengthened by 30 words to 58 s",
    "length: the narration totals 90 words in 3 beats but a 33-second video needs about 65 (between 58 and 65). Cut about 25 words: 3 to 4 beats of about 21 words each",
]


@pytest.mark.parametrize("sentence", TYPED_AT_SOURCE)
def test_a_length_or_fact_sentence_without_its_type_is_never_read_by_its_words(sentence):
    assert delivery.classify(sentence) == {"code": "other"}
    assert delivery.from_warnings([sentence]) == []


def test_an_unknown_sentence_is_counted_never_lost():
    assert delivery.classify("something nobody typed yet") == {"code": "other"}
    assert delivery.codes(["something nobody typed yet", "another one"]) == [{"code": "other"}, {"code": "other"}]   # counted in the log (PLAN_NOTE_CODES)
    assert delivery.from_warnings(["something nobody typed yet", "another one"]) == []   # R493: never an entry the creator cannot read


def test_every_code_has_a_known_status_and_every_reason_has_both_languages():
    for code, (field, status, reason, _) in delivery.CODES.items():
        assert status is None or status in delivery.STATUSES, code
        if reason:
            assert reason in delivery.REASON_TEXT, code
    for key, texts in delivery.REASON_TEXT.items():
        assert set(texts) == {"en", "es", "ko", "ja"}, key   # (ko/ja: common/lines_koja.py, tests/test_lines_koja.py)


# ------------------------------------------------------------------------------ the record
def test_the_record_of_a_plan_from_what_already_happens():
    plan, warnings = plan_mod.validate_plan(copy.deepcopy(RAW), max_images=1)
    plan["captions"] = False
    plan["language"] = "es"
    event = {"music": "off", "captions": False, "language": "es"}
    info = {"look": {"chosen": "whiteboard", "applied": "real", "by": "words", "reason": "not_available"}, "grounding": {"checked": 2, "flagged": 0}}
    rec = delivery.build(event=event, plan=plan, warnings=warnings, info=info)
    by_field = {e["field"]: e for e in rec}
    assert by_field["music"] == {"field": "music", "status": "applied", "asked": "none", "delivered": "none", "source": "form"}
    assert by_field["captions"]["status"] == "applied" and by_field["language"]["status"] == "applied"
    assert by_field["look"] == {"field": "look", "status": "not_available", "asked": "whiteboard", "delivered": "real", "source": "words", "reason": "look_not_available"}
    swap = by_field["elements.scene"]   # the model's scene type was unknown, so the entry names no type; the finished plan shows a text card there: the scene is named
    assert swap["status"] == "adapted" and swap["delivered"] == "text card" and swap["reason"] == "scene_invalid" and swap["scene"] == 2 and swap["code"] == "scene_replaced"
    assert by_field["pictures"]["reason"] == "image_budget"
    assert all(e["status"] in delivery.STATUSES for e in rec)
    assert delivery.summary(rec)["applied"] == 3 and delivery.summary(rec)["not_available"] == 1


def test_a_repaired_scene_is_not_blamed_and_information_is_not_in_the_record():
    plan = {"beats": [{"scene": {"type": "chart"}}, {"scene": {"type": "chart"}}]}
    rec = delivery.from_warnings([delivery.note("scene_replaced", "beat 1: scene replaced (x)", scene=1, asked="chart"), delivery.note("repeat_in_a_row", "beat 1: chart twice in a row", scene=1)], plan)
    assert rec == [{"field": "elements.chart", "status": "adapted", "asked": "chart", "delivered": "text card", "reason": "scene_invalid", "code": "scene_replaced"}]   # no scene number: that scene is a chart in the finished plan


def test_what_the_fact_check_did_not_cover_is_said():
    beats = [{"narration": "x", "scene": {"type": "title"}}] * 20
    assert delivery.from_request({"media": ["p1"]}, {"beats": beats}, {}) == [{"field": "facts", "status": "not_checked", "reason": "fact_check_own_media"}]
    assert delivery.from_request({}, {"beats": beats}, {"grounding": {"checked": 14}}) == [{"field": "facts", "status": "not_checked", "reason": "fact_check_cap", "n": 6}]
    assert delivery.from_request({}, {"beats": beats[:5]}, {"grounding": {"checked": 3}}) == []
    assert delivery.from_request({}, {"beats": beats}, {"grounding": {"checked": 14, "unchecked": 3}}) == [{"field": "facts", "status": "not_checked", "reason": "fact_check_cap", "n": 3}]   # R461 counts them
    assert delivery.from_request({}, {"beats": beats}, {"grounding": {"checked": 17, "unchecked": 0}}) == []                                                                         # every scene checked (R461's setting)
    kept = delivery.from_request({}, {"beats": beats[:5], "unverified_claims": [{"beat": 2}]}, {"grounding": {"checked": 3, "unchecked": 0}})
    assert kept == [{"field": "facts.unverified", "status": "not_checked", "reason": "claims_unverified", "n": 1}] and delivery.line(kept[0], "en")
    assert delivery.from_request({}, {"beats": beats, "kind": "recording"}, {}) == []


def test_the_row_copy_is_compact_and_survives_a_round_trip():
    rec = [{"field": f"elements.{i}", "status": "adapted", "reason": "scene_invalid", "evidence": "x" * 500} for i in range(60)]
    raw = delivery.dumps(rec)
    assert len(raw) <= delivery.MAX_ROW_CHARS and len(delivery.loads(raw)) <= delivery.MAX_ENTRIES
    assert delivery.loads("not json") == [] and delivery.loads(None) == [] and delivery.loads([{"field": "music", "status": "nonsense"}]) == []


# ------------------------------------------------------------------------------ the knob and the plan step
def test_the_knob_is_off_by_default_and_travels_with_the_ai_knobs():
    assert plans.KNOBS[delivery.KNOB][:2] == (False, "bool") and delivery.KNOB in ai_knobs.BOOL
    assert delivery.KNOB not in ai_knobs.from_config(plans.clean_config({}))
    assert ai_knobs.from_config(plans.clean_config({delivery.KNOB: True}))[delivery.KNOB] is True


def test_the_plan_step_builds_a_record_only_with_the_knob():
    plan, warnings = plan_mod.validate_plan(copy.deepcopy(RAW))
    result = {"warnings": warnings}
    try:
        ai_knobs.set({})
        assert plan_handler._delivery_record({"music": "off"}, plan, result, {}) is None
        ai_knobs.set({delivery.KNOB: True})
        rec = plan_handler._delivery_record({"music": "off"}, plan, result, {"grounding": {"checked": 1}})
        assert rec and rec[0]["field"] == "music" and any(e.get("code") == "scene_replaced" for e in rec)
        assert plan_handler._delivery_record({}, {"beats": []}, {"warnings": []}, {}) is None   # nothing to say: nothing stored
    finally:
        ai_knobs.set({})


def test_the_plan_step_stores_the_record_with_the_plan_and_on_the_row():
    import inspect
    src = inspect.getsource(plan_handler.handler)
    assert 'plan["delivery"] = record' in src and '"delivery": delivery.dumps(record)' in src and '([] if record else ["delivery"])' in src   # a re-plan without a record leaves no stale one


# ------------------------------------------------------------------------------ the API
def test_the_api_view_is_only_for_a_finished_video_and_adds_a_plain_line():
    rec = [{"field": "music", "status": "applied", "asked": "none", "delivered": "none", "source": "form"},
           {"field": "elements.chart", "status": "adapted", "asked": "chart", "delivered": "text card", "reason": "scene_invalid", "code": "scene_replaced", "scene": 4},
           {"field": "other", "status": "adapted", "reason": "other", "code": "other"}]
    item = {"status": "COMPLETE", "delivery": delivery.dumps(rec)}
    out = delivery.view(item, "en")["delivery"]
    assert out[0]["line"] == "Music: none." and out[1]["line"] == "A chart scene could not be drawn correctly and is shown as a text card." and len(out) == 2   # R493: the unreadable `other` of an older row is left out
    assert delivery.view(item, "es-MX")["delivery"][1]["line"].startswith("Una escena de tipo gráfico")
    assert delivery.view({**item, "status": "ASSETS_CREATION"}, "en") == {} and delivery.view({"status": "COMPLETE"}, "en") == {} and delivery.view(None) == {}


def test_get_video_returns_the_record(monkeypatch):
    import get_video

    class _Table:
        def __init__(self, item):
            self.item = item

        def get_item(self, **kw):
            return {"Item": self.item}

    class _S3:
        def generate_presigned_url(self, *a, **k):
            return "https://example.org/v.mp4"

    user = "11111111-2222-3333-4444-555555555555"
    rec = [{"field": "captions", "status": "applied", "asked": "off", "delivered": "off", "source": "form"}]
    item = {"user_id": user, "video_id": "v1", "status": "COMPLETED", "video_uri": "s3://bucket/videos/v1.mp4", "title": "Rain", "delivery": delivery.dumps(rec)}
    ddb = type("D", (), {"Table": lambda self, n: _Table(item)})()
    monkeypatch.setattr(get_video.boto3, "resource", lambda *a, **k: ddb)
    monkeypatch.setattr(get_video.boto3, "client", lambda *a, **k: _S3())
    monkeypatch.setattr(get_video, "_bucket_region", lambda b: "us-east-1")
    monkeypatch.setenv("VIDEOS_TABLE", "Videos")
    monkeypatch.delenv("PLANS_CONFIG_PARAM", raising=False)
    ev = {"pathParameters": {"user_id": user, "video_id": "v1"}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": user}}}}
    r = get_video.handler(ev, None)
    body = json.loads(r["body"])
    assert r["statusCode"] == 200 and body["delivery"] == [{**rec[0], "line": "Captions: off.", "title": "No captions"}] and body["delivery_state"] == "as_asked"   # slice 5 adds `title` and the state (tests/test_understood_lines.py)
    item.pop("delivery")
    assert "delivery" not in json.loads(get_video.handler(ev, None)["body"])
