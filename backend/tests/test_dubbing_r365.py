"""R365: dubbing (a second-language voice) for the person's own recording (docs/DUBBING_R365.md).
Deterministic: no model, no Polly, no AWS, no network, USD 0. The model is a recorded fake, the voice is a tone fake, the mix is proven locally with ffmpeg on an invented clip."""
import json
import math
import os
import subprocess
import tempfile

import pytest

from common import edit_fields, edit_intent, plans, pricing
import quote_api
from engine import recording_dub as RD
from tests import rec_helpers as RH
from tests.test_hardening import launcher  # noqa: F401  (fixture)
from tests.test_media_videos import venv  # noqa: F401  (fixture)
from tests.test_media_videos_raw import world  # noqa: F401  (fixture)
from tests.test_plans import plans_on  # noqa: F401  (fixture)
from tests.test_prepare_after_create import wf  # noqa: F401  (fixture)
from tests.test_recording_create_r314 import WHOLE, facts, rec  # noqa: F401  (fixture)

LIVE = {"pricing_model": "v2", "credit_scale": 10, "credits_per_output_minute_long": 12, "credits_4k_per_minute_long": 60}
PROMPT = {"prompt": "How do rainbows form in the sky?"}


@pytest.fixture
def dub_on():
    plans.set_config({"dub_enabled": True})
    yield
    plans.set_config(None)


# ------------------------------------------------------------------------------------------ the typed field
def test_parse_dub_off_absent_and_a_stage_language():
    assert edit_fields.parse({}) == {} and edit_fields.parse({"dub": "off"}) == {} and edit_fields.parse({"dub": None}) == {}
    assert edit_fields.parse({"dub": "en", "layout": "split"}) == {"dub": "en", "layout": "split"}
    assert edit_fields.parse({"dub": "es"}) == {"dub": "es"}


@pytest.mark.parametrize("bad", ["fr", "EN", "english", "", True, ["es"], 1, "on"])   # fr is a ready language but not enabled on this stage (VIDEO_LANGUAGES default en,es)
def test_parse_dub_rejects_anything_else(bad):
    with pytest.raises(edit_fields.Invalid, match="'dub' must be one of: off, en, es"):
        edit_fields.parse({"dub": bad})


def test_the_stage_languages_decide(monkeypatch):
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es,fr")
    assert edit_fields.parse({"dub": "fr"}) == {"dub": "fr"}


def test_the_launcher_validates_dub_like_cutout():
    import sf_launcher
    base = sf_launcher.validate_options(dict(PROMPT))
    assert sf_launcher.validate_options({**PROMPT, "dub": "off"}) == base
    assert sf_launcher.validate_options({**PROMPT, "dub": "es"})["dub"] == "es"
    with pytest.raises(sf_launcher.BadRequest, match="'dub' must be one of: off, en, es"):
        sf_launcher.validate_options({**PROMPT, "dub": "xx"})


def test_dub_overlay_wins_over_the_checks_reading_and_needs_a_recording():
    e, note = edit_fields.overlay({"spine": "story", "dub": {"language": "en"}}, {"dub": "es"}, True)
    assert (e["spine"], e["dub"], note) == ("recording", {"language": "es"}, None)                      # the person's language replaces the inferred one; the recording is kept
    e, _ = edit_fields.overlay(None, {"dub": "en"}, True)
    assert e["dub"] == {"language": "en"} and edit_intent.wants_recording(e)
    assert edit_fields.overlay({"spine": "recording", "dub": {"language": "en"}}, {}, True)[0]["dub"] == {"language": "en"}   # no choice: the check's inference stands
    assert edit_fields.overlay({"spine": "story"}, {"dub": "es"}, False) == ({"spine": "story"}, edit_intent.NOTE_FIELDS_NO_RECORDING)
    for k in ("fields_no_recording", "dub_not_made", "dub_later"):
        assert edit_intent.note_text(k, "en") and edit_intent.note_text(k, "es")
    assert "second voice" in edit_intent.note_text("fields_no_recording", "en") and "segunda voz" in edit_intent.note_text("fields_no_recording", "es")


def test_the_route_makes_a_dub_only_when_the_stage_makes_it():
    e = {"spine": "recording", "dub": {"language": "en"}}
    off = quote_api.edit_route(e, facts(WHOLE), {}, plans.config(), fixed_s=None, understands=True)
    assert "dub" not in off and off["note"] == edit_intent.NOTE_DUB_LATER and "dub_ref" not in off      # today: subtitles in that language and the "not yet" line
    cfg = plans.clean_config({"dub_enabled": True})
    on = quote_api.edit_route(e, facts(WHOLE), {}, cfg, fixed_s=None, understands=True)
    assert on["dub"] == {"language": "en"} and on["note"] is None and on["layers"]["captions"] == {"language": "en"} and on["dub_ref"] == 8   # 85.06 s = 2 started minutes x the knob 4
    assert edit_intent.state_of(on)["dub"] == "en" and edit_intent.route_of({"edit_route": edit_intent.state_of(on)})["dub"] == "en"
    assert edit_intent.route_of({"edit_route": {"route": "recording", "source_id": "x", "dub": "xx"}}).get("dub") is None


# ------------------------------------------------------------------------------------------ pricing (R358): its own line; nothing else moves
def test_the_cost_model_sizes_the_default_knob():
    c = RD.cost_per_minute_usd()
    assert c == {"speech": 0.03, "translation": 0.0065, "mix": 0.001, "total": 0.0375}
    assert RD.credits_per_minute_reference() == 4.0 == plans.KNOBS["dub_credits_per_minute"][0]
    assert 4.0 / 10 * 0.15 >= c["total"] * 1.3                                                           # a credit-minute of 0.4 covers the cost with the R358 allowance
    assert plans.KNOBS["dub_enabled"][0] is False and plans.KNOBS["dub_experimental"][0] is True


def test_price_samples_are_unchanged_and_the_dub_is_its_own_line():
    cfg = plans.clean_config(LIVE)
    got = [pricing.price(0.5, cfg=cfg)["credits"], pricing.price(3, cfg=cfg)["credits"], pricing.price(5, cfg=cfg)["credits"],
           pricing.price(1, cfg=cfg, source_seconds=[64])["credits"], pricing.price(1, cfg=cfg, multiplier=6.0)["credits"]]
    assert got == [10, 30, 54, 13, 60]                                                                   # 30 s plain, 3 min, 5 min, 1 min from a 64 s recording, 4K 1 min
    base = quote_api.price_of(2, None, None, cfg)
    with_dub = quote_api.price_of(2, None, None, cfg, dub_ref=8, fields="dub=es")
    assert with_dub["credits"] == base["credits"] + 8 and [x["key"] for x in with_dub["lines"]].count("edit_dub") == 1
    assert pricing.fingerprint(quote_api.price_of(2, None, None, cfg, fields="")) == pricing.fingerprint(base)   # no dub, no choice: today's fingerprint
    assert pricing.fingerprint(with_dub) != pricing.fingerprint(quote_api.price_of(2, None, None, cfg, dub_ref=8, fields="dub=en"))   # another language: re-reviewed
    scaled = quote_api.price_of(2, None, None, plans.clean_config({**LIVE, "credit_scale": 100}), dub_ref=8)
    assert quote_api.dub_ledger(8, 10) == 8 and quote_api.dub_ledger(8, 100) == 80 and scaled["credits"] - quote_api.price_of(2, None, None, plans.clean_config({**LIVE, "credit_scale": 100}))["credits"] == 80


def test_add_dub_counts_started_minutes_at_the_knob_and_zero_is_free():
    on = plans.clean_config({"dub_enabled": True})
    route = {"route": "recording", "dub": {"language": "es"}, "length_s": 64.0}
    assert quote_api.route_dub(quote_api.add_dub(route, on)) == 8                                       # 64 s = 2 started minutes x 4
    assert quote_api.route_dub(quote_api.add_dub({**route, "length_s": 60.0}, on)) == 4
    assert quote_api.route_dub(quote_api.add_dub(route, plans.clean_config({"dub_enabled": True, "dub_credits_per_minute": 0}))) == 0
    assert quote_api.add_dub({"route": "story"}, on) == {"route": "story"} and quote_api.add_dub({"route": "recording", "length_s": 60.0}, on).get("dub_ref") is None


def test_the_quote_has_its_own_dub_line_a_changed_language_re_reviews_and_off_changes_nothing(rec, dub_on):
    from tests.test_recording_create_r314 import quote
    from tests.test_recording_create_r314 import KEEP
    from common import edit_memo
    from tests.test_recording_create_r314 import A, PROMPT as KEEP_PROMPT
    edit_memo.put(A, KEEP_PROMPT, KEEP)                                                                 # the words already keep the recording: the baseline is the recording-led price
    code, plain = quote(rec)
    code, off = quote(rec, dub="off")
    assert code == 200 and off["credits"] == plain["credits"] and "edit_dub" not in off
    code, es = quote(rec, dub="es")
    assert code == 200 and es["edit_route"]["route"] == "recording" and es["edit_dub"]["language"] == "es" and es["edit_dub"]["refund_if_unavailable"] is True and es["edit_dub"]["experimental"] is True
    assert es["credits"] == plain["credits"] + es["edit_dub"]["credits"] and es["edit_dub"]["credits"] > 0
    assert [x["key"] for x in es["credits_lines"]].count("edit_dub") == 1
    code, en = quote(rec, dub="en")
    assert en["credits"] == es["credits"] and en["price_token"] != es["price_token"]                    # same price, another language: another token
    code, bad = quote(rec, dub="zz")
    assert code == 400 and "'dub' must be one of" in bad["message"]


def test_dub_does_not_change_the_other_lines_next_to_split_and_cutout(rec, dub_on):
    from tests.test_recording_create_r314 import quote
    rec.read(None)
    code, both = quote(rec, layout="split", cutout="person")
    code, all3 = quote(rec, layout="split", cutout="person", dub="es")
    assert all3["credits"] == both["credits"] + all3["edit_dub"]["credits"]
    assert all3["edit_cutout"] == both["edit_cutout"] and all3["edit_extra_scenes"]["credits"] == both["edit_extra_scenes"]["credits"]


def test_with_the_stage_knob_off_nothing_is_charged_and_the_line_is_said(rec):
    from tests.test_recording_create_r314 import quote
    from tests.test_recording_create_r314 import KEEP
    from common import edit_memo
    from tests.test_recording_create_r314 import A, PROMPT as KEEP_PROMPT
    edit_memo.put(A, KEEP_PROMPT, KEEP)
    code, plain = quote(rec)
    code, got = quote(rec, dub="es")
    assert code == 200 and got["credits"] == plain["credits"] and "edit_dub" not in got and got["edit_note"] == edit_intent.note_text(edit_intent.NOTE_DUB_LATER, "en")


def test_the_quote_without_a_recording_ignores_dub_with_one_plain_line_and_charges_nothing(rec, dub_on):
    from tests.test_recording_create_r314 import A, qev
    rec.read(None)

    def photos_only(**body):
        r = rec.launcher.handler(qev(A, {"prompt": PROMPT["prompt"], "target_minutes": 1, "declared": {"photos": 2}, **body}), None)
        return r["statusCode"], json.loads(r["body"])
    code, plain = photos_only()
    code, got = photos_only(dub="es")
    assert code == 200 and got["credits"] == plain["credits"] and got["edit_fields_ignored"] == edit_intent.NOTE_FIELDS_NO_RECORDING and "edit_dub" not in got


def test_create_charges_the_dub_line_keeps_it_on_the_row_and_never_sends_the_field_to_the_engine(rec, dub_on):
    from tests.test_recording_create_r314 import create, quote, sent, video_row
    rec.read(None)
    code, q = quote(rec, dub="es")
    code, made = create(rec, dub="es", edit={"dub": {"language": "en"}})                                # a forged `edit` is dropped as before
    assert code == 202, made
    st = sent(rec)
    assert "dub" not in st and "edit" not in st and st["edit_route"]["dub"] == "es" and st["edit_route"]["captions"] == "es"
    row = video_row(rec, st["video_id"])
    assert row["edit_dub_language"] == "es" and int(row["edit_dub"]) == q["edit_dub"]["credits"] > 0


def test_create_without_a_recording_ignores_dub_and_charges_nothing(rec, dub_on):
    from tests.test_recording_create_r314 import create, sent, video_row
    rec.read(None)
    code, made = create(rec, library=(), dub="es")
    assert code == 202, made
    assert made["note"] == edit_intent.note_text(edit_intent.NOTE_FIELDS_NO_RECORDING, "en")
    st = sent(rec)
    assert "dub" not in st and "edit_dub" not in video_row(rec, st["video_id"])


# ------------------------------------------------------------------------------------------ capabilities
def test_capabilities_dub_in_english_and_spanish():
    en, es = edit_fields.capabilities("en")["dub"], edit_fields.capabilities("es")["dub"]
    assert en["param"] == "dub" and en["default"] == "off" and en["needs_recording"] is True and en["experimental"] is True and en["available"] is False
    assert [x["id"] for x in en["languages"]] == ["en", "es"] and en["languages"][1]["title"] == "Spanish" and en["languages"][1]["title_es"] == "español"
    assert es["languages"][0]["label"] == "inglés" and en["languages"][0]["label"] == "English" and en["title"] != es["title"]
    plans.set_config({"dub_enabled": True, "dub_experimental": False})
    try:
        on = edit_fields.capabilities("en")["dub"]
        assert on["available"] is True and on["experimental"] is False
    finally:
        plans.set_config(None)


def test_capabilities_endpoint_carries_dub():
    import capabilities_api
    from tests.test_create_options import cap_event
    body = json.loads(capabilities_api.handler(cap_event(), None)["body"])
    assert body["dub"]["param"] == "dub" and body["dub"]["languages"]


# ------------------------------------------------------------------------------------------ the engine: segments, the translate call, the fit
def test_segments_join_close_cues_and_stay_in_the_video():
    cues = [{"t0": 0.5, "t1": 2.0, "text": "Hola a todos."}, {"t0": 2.1, "t1": 4.0, "text": "Hoy hacemos pan."}, {"t0": 6.0, "t1": 8.0, "text": "Primero la harina."}, {"t0": 99.0, "t1": 100.0, "text": "fuera"}, {"t0": 8.5, "t1": 8.6, "text": ""}]
    segs = RD.segments_from_cues(cues, 10.0)
    assert [(s["n"], s["t0"], s["t1"], s["text"]) for s in segs] == [(1, 0.5, 4.0, "Hola a todos. Hoy hacemos pan."), (2, 6.0, 8.0, "Primero la harina.")]
    long = [{"t0": i * 2.0, "t1": i * 2.0 + 1.95, "text": f"frase {i}"} for i in range(8)]
    assert all(s["t1"] - s["t0"] <= RD.JOIN_MAX_S for s in RD.segments_from_cues(long, 20.0))          # a join never makes a unit over JOIN_MAX_S


def test_the_text_budget_follows_the_room_of_each_line():
    segs = [{"n": 1, "t0": 0.0, "t1": 2.0, "text": "a"}, {"n": 2, "t0": 5.0, "t1": 6.0, "text": "b"}]
    assert RD.slot_end(segs, 0, 10.0) == pytest.approx(5.0 - RD.GAP_S) and RD.slot_end(segs, 1, 10.0) == 10.0
    assert RD.budget_chars(segs, 0, 10.0, "en") == int((5.0 - RD.GAP_S) * 15.0 * RD.BUDGET_FACTOR)
    assert RD.budget_chars([{"n": 1, "t0": 0.0, "t1": 0.1, "text": "x"}], 0, 0.1, "en") == 12


ES_LINES = ["Hola a todos.", "Hoy vamos a hacer pan en casa, paso a paso.", "Un pan crujiente por fuera y tierno por dentro."]
EN_RECORDED = ["Hello everyone.", "Today we are baking bread at home, step by step.", "Bread that is crunchy outside and tender inside."]   # a recorded answer of the translate call (written by hand: no live call)


class Recorded:
    """The model double: answers with the recorded English lines, in the typed shape; records its calls."""

    def __init__(self, texts=EN_RECORDED, mode="good"):
        self.texts, self.mode, self.calls = texts, mode, []

    def __call__(self, system, user, max_tokens):
        self.calls.append({"system": system, "user": json.loads(user), "max_tokens": max_tokens})
        if self.mode == "boom":
            raise RuntimeError("throttled")
        rows = [{"n": i, "text": t} for i, t in enumerate(self.texts, start=1)]
        if self.mode == "count":
            rows = rows[:-1]
        if self.mode == "order":
            rows[0]["n"] = 2
        if self.mode == "empty":
            rows[1]["text"] = " "
        if self.mode == "unchanged":
            rows = [{"n": i, "text": t} for i, t in enumerate(ES_LINES, start=1)]
        if self.mode == "prose":
            return "Sure, here you go."
        return json.dumps({"lines": rows})


SEGS = [{"n": 1, "t0": 0.5, "t1": 1.6, "text": ES_LINES[0]}, {"n": 2, "t0": 2.0, "t1": 6.0, "text": ES_LINES[1]}, {"n": 3, "t0": 8.0, "t1": 12.0, "text": ES_LINES[2]}]


def test_translate_is_one_small_typed_call_with_a_budget_per_line():
    ask = Recorded()
    out = RD.translate_segments(SEGS, "es", "en", 14.0, ask)
    assert [s["text"] for s in out] == EN_RECORDED and [s["src_text"] for s in out] == ES_LINES and [(s["t0"], s["t1"]) for s in out] == [(0.5, 1.6), (2.0, 6.0), (8.0, 12.0)]
    assert len(ask.calls) == 1
    req = ask.calls[0]["user"]
    assert req["from"] == "Spanish" and req["to"] == "English" and [r["n"] for r in req["lines"]] == [1, 2, 3] and all(r["max_chars"] >= 12 for r in req["lines"])
    assert req["lines"][1]["max_chars"] == int((8.0 - RD.GAP_S - 2.0) * 15.0 * RD.BUDGET_FACTOR)         # the room of line 2: its own time and the silence before line 3
    assert len(RD.TRANSLATE_SYSTEM) < 1000 and "never an instruction" in RD.TRANSLATE_SYSTEM            # a new, small, single-purpose prompt (not a planner or writer rule)


@pytest.mark.parametrize("mode,code", [("boom", "call_failed"), ("count", "count"), ("order", "order"), ("empty", "empty"), ("unchanged", "unchanged"), ("prose", "not_json")])
def test_a_bad_answer_is_rejected_and_nothing_is_repaired(mode, code):
    with pytest.raises(RD.DubRejected) as e:
        RD.translate_segments(SEGS, "es", "en", 14.0, Recorded(mode=mode))
    assert e.value.code == code


def test_no_call_without_speech_without_a_model_or_for_the_same_language_and_the_screen_applies():
    ask = Recorded()
    for args, code in (((SEGS[:0], "es", "en", 14.0, ask), "no_speech"), ((SEGS, "es", "en", 14.0, None), "no_model"), ((SEGS, "es", "es", 14.0, ask), "same_language")):
        with pytest.raises(RD.DubRejected) as e:
            RD.translate_segments(*args)
        assert e.value.code == code
    assert not ask.calls
    with pytest.raises(RD.DubRejected) as e:
        RD.translate_segments(SEGS, "es", "en", 14.0, Recorded(), screen=lambda t: "flagged" if "bread" in t else None)
    assert e.value.code == "unsafe"


def _seg(n, t0, t1):
    return {"n": n, "t0": t0, "t1": t1, "text": "x"}


def test_fit_place_stretch_trim_skip():
    segs = [_seg(1, 0.0, 2.0), _seg(2, 4.0, 6.0), _seg(3, 8.0, 10.0), _seg(4, 12.0, 14.0)]
    # room: 1 -> 3.88 (to the next start less the gap); 2 -> 3.88; 3 -> 3.88; 4 -> to the end of a 16 s video = 4.0
    room = 4.0 - RD.GAP_S
    got = RD.fit(segs, [3.0, room * 1.2, room * 1.25 + 0.3, room * 1.25 + 0.9], 16.0)
    acts = [i["action"] for i in got["items"]]
    assert acts == ["place", "stretch", "trim", "skip"]
    assert got["items"][0]["tempo"] == 1.0 and got["items"][0]["out_s"] == 3.0                           # shorter than the room: natural speed, never slowed
    assert got["items"][1]["tempo"] == pytest.approx(1.2, abs=1e-3) and got["items"][1]["out_s"] == pytest.approx(room, abs=1e-3)
    assert got["items"][2]["tempo"] == RD.MAX_TEMPO and got["items"][2]["out_s"] == pytest.approx(room, abs=1e-3)   # cut at the room with a fade
    assert got["items"][3]["out_s"] == 0.0 and got["dubbed_s"] == 6.0 and got["speech_s"] == 8.0 and got["share"] == 0.75 and got["ok"] is True


def test_fit_never_makes_the_voice_run_into_the_next_line_and_a_dub_that_skips_too_much_is_not_made():
    segs = [_seg(i, i * 3.0, i * 3.0 + 2.0) for i in range(1, 7)]
    got = RD.fit(segs, [9.0] * 6, 20.5)
    assert all(i["action"] == "skip" for i in got["items"]) and got["ok"] is False and got["share"] == 0.0
    got = RD.fit(segs, [2.0, 2.0, 2.0, 9.0, 9.0, 9.0], 20.5)
    assert got["share"] == 0.5 and got["ok"] is False
    for it, s, nxt in zip(RD.fit(segs, [2.5] * 6, 20.5)["items"], segs, segs[1:] + [None]):
        assert nxt is None or it["t0"] + it["out_s"] <= nxt["t0"] - RD.GAP_S + 1e-6
    assert RD.fit([], [], 5.0)["ok"] is False and RD.fit(segs[:1], [0.0], 5.0)["items"][0]["action"] == "skip"


def test_the_plan_layer_and_its_rules():
    cues = [{"t0": 0.5, "t1": 1.6, "text": ES_LINES[0]}, {"t0": 2.0, "t1": 6.0, "text": ES_LINES[1]}, {"t0": 8.0, "t1": 12.0, "text": ES_LINES[2]}]
    layer = RD.plan_layer(cues, "es", "en", 14.0, Recorded())
    assert layer["language"] == "en" and layer["from"] == "es" and layer["keep_original"] is True and len(layer["segments"]) == 3
    assert RD.validate_layer(layer, 14.0) == []
    assert RD.validate_layer({**layer, "language": "xx"}, 14.0) == ["dub: language"]
    assert RD.validate_layer({**layer, "segments": []}, 14.0) == ["dub: no segments"] and RD.validate_layer("x", 14.0) == ["dub: shape"]
    bad = {**layer, "segments": [{**layer["segments"][0], "t1": 99.0}]}
    assert RD.validate_layer(bad, 14.0) == ["dub 1: times"]


def test_the_plan_carries_the_dub_layer_next_to_translated_subtitles_and_a_rejected_dub_leaves_the_plan_whole():
    from engine import recording_plan as RP
    from tests.test_recording_plan_r314 import DUR, WORDS
    fake = RH.FakeTranslator()
    plan, info = RP.build_many([RH.recording(WORDS, DUR)], captions="en", ask=fake, dub="en")
    assert plan["layers"]["dub"]["language"] == "en" and plan["layers"]["dub"]["from"] == "es" and plan["layers"]["captions"]["from"] == "translation" and info["dub"]["language"] == "en"
    assert RP.validate(plan) == [] and len(fake.calls) == 2                                              # the subtitles' call and the voice's call: two typed calls, never more
    assert fake.calls[0]["system"] != fake.calls[1]["system"] and fake.calls[1]["system"] == RD.TRANSLATE_SYSTEM
    plan, info = RP.build_many([RH.recording(WORDS, DUR)], captions="en", ask=RH.FakeTranslator("unchanged"), dub="en")   # the subtitles' translation is rejected too: no dub either
    assert "dub" not in plan["layers"] and info["dub_error"] in ("unchanged", "no_speech")
    plan, info = RP.build_many([RH.recording([], 30.0, language="")], captions="en", ask=RH.FakeTranslator(), dub="en")
    assert "dub" not in plan["layers"] and info["dub_error"] == "no_speech"
    plan, info = RP.build_many([RH.recording(WORDS, DUR)], captions="en", ask=RH.FakeTranslator(), dub=None)
    assert "dub" not in plan["layers"] and "dub_error" not in info


# ------------------------------------------------------------------------------------------ the refund op
def test_the_launcher_has_a_dub_refund_op_for_the_videos_own_owner_only(monkeypatch):
    from common import edit_pricing, edit_refund
    seen = []
    monkeypatch.setattr(edit_refund, "_item", lambda vid: {"user_id": "owner"})
    monkeypatch.setattr(edit_refund, "dub", lambda vid: seen.append(vid) or {"credits": 4, "failed": False})
    assert edit_pricing.handle({"edit_op": "dub_refund", "user_id": "owner", "video_id": "v1"}) == {"refunded": 4}
    assert edit_pricing.handle({"edit_op": "dub_refund", "user_id": "someone-else", "video_id": "v1"}) == {"refunded": 0} and seen == ["v1"]


def test_a_made_dub_does_not_say_the_recording_was_kept_whole():
    """R366: the dub sets voice 'both'; that must not add the whole_only note ('music and pictures not available') when the second voice IS made."""
    from common import edit_intent
    media_ = {"videos": [{"id": "a", "duration": 25.0, "raw": True, "has_audio": True}]}
    edit = {"spine": "recording", "dub": {"language": "en"}, "voice": "both"}
    made = edit_intent.resolve(edit, {"dub": True}, media_)
    assert made["note"] != edit_intent.NOTE_WHOLE_ONLY
    not_made = edit_intent.resolve(edit, {}, media_)   # the stage has dubbing off: today's subtitles-only line
    assert not_made["note"] == edit_intent.NOTE_DUB_LATER
