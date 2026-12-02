"""R364: the typed top-level request fields `cutout` (off|key|person) and `layout` (auto|split): validation, precedence over the request check's reading, no-recording note, pricing unchanged, capabilities.
Deterministic: no model, no AWS, no network. docs/EDIT_FIELDS_R364.md."""
import json

import pytest

from common import edit_fields, edit_intent, plans, pricing
import quote_api
from tests.test_hardening import launcher  # noqa: F401  (fixture)
from tests.test_media_videos import venv  # noqa: F401  (fixture)
from tests.test_media_videos_raw import world  # noqa: F401  (fixture)
from tests.test_plans import plans_on  # noqa: F401  (fixture)
from tests.test_prepare_after_create import wf  # noqa: F401  (fixture)
from tests.test_recording_create_r314 import WHOLE, facts, rec  # noqa: F401  (fixture)

PROMPT = {"prompt": "How do rainbows form in the sky?"}
LIVE = {"pricing_model": "v2", "credit_scale": 10, "credits_per_output_minute_long": 12, "credits_4k_per_minute_long": 60}


# ------------------------------------------------------------------------------------------ validation
def test_parse_off_auto_and_absent_are_no_choice_and_values_are_kept():
    assert edit_fields.parse({}) == {} and edit_fields.parse({"cutout": "off", "layout": "auto"}) == {} and edit_fields.parse({"cutout": None, "layout": None}) == {}
    assert edit_fields.parse({"cutout": "person", "layout": "split"}) == {"cutout": "person", "layout": "split"}
    assert edit_fields.parse({"cutout": "key"}) == {"cutout": "key"}


@pytest.mark.parametrize("field,bad", [("cutout", "on"), ("cutout", "PERSON"), ("cutout", ""), ("cutout", True), ("cutout", ["key"]), ("layout", "split_left"), ("layout", "full"), ("layout", False), ("layout", 1)])
def test_parse_rejects_unknown_values(field, bad):
    with pytest.raises(edit_fields.Invalid, match=f"'{field}' must be one of"):
        edit_fields.parse({field: bad})


def test_the_launcher_validates_like_music_and_off_auto_change_nothing():
    import sf_launcher
    base = sf_launcher.validate_options(dict(PROMPT))
    assert sf_launcher.validate_options({**PROMPT, "cutout": "off", "layout": "auto"}) == base
    got = sf_launcher.validate_options({**PROMPT, "cutout": "person", "layout": "split"})
    assert got["cutout"] == "person" and got["layout"] == "split"
    with pytest.raises(sf_launcher.BadRequest, match="'cutout' must be one of: off, key, person"):
        sf_launcher.validate_options({**PROMPT, "cutout": "x"})
    with pytest.raises(sf_launcher.BadRequest, match="'layout' must be one of: auto, split"):
        sf_launcher.validate_options({**PROMPT, "layout": "x"})


def test_a_client_still_cannot_send_the_typed_edit_object():
    import sf_launcher
    src = open(sf_launcher.__file__).read()
    assert 'options.pop("edit", None)' in src and '"edit"' not in sf_launcher.validate_options({**PROMPT, "edit": {"layout": "split_left"}})


# ------------------------------------------------------------------------------------------ precedence
def test_the_explicit_choice_wins_over_the_checks_reading_and_needs_a_recording():
    split = {"layout": "split"}
    e, note = edit_fields.overlay({"spine": "story", "layout": "full", "cutout": "key"}, {"layout": "split", "cutout": "person"}, True)
    assert (e["spine"], e["layout"], e["cutout"], note) == ("recording", "split_left", "person", None)                # user wins: layout, cut-out, and the recording is kept
    e, _ = edit_fields.overlay({"spine": "recording", "layout": "split_right"}, split, True)
    assert e["layout"] == "split_right"                                                                              # the side the words asked for stays
    assert edit_fields.overlay({"layout": "split_left", "cutout": "person"}, {}, True) == ({"layout": "split_left", "cutout": "person"}, None)   # no choice: the check's inference stands
    assert edit_fields.overlay({"spine": "story"}, {"layout": "split"}, False) == ({"spine": "story"}, edit_intent.NOTE_FIELDS_NO_RECORDING)
    assert edit_fields.overlay(None, {"cutout": "key"}, False) == (None, edit_intent.NOTE_FIELDS_NO_RECORDING)
    e, note = edit_fields.overlay({"spine": "recording"}, {"cutout": "person"}, True)                                # a cut-out alone has no split layout to be made on
    assert "cutout" not in e and note == edit_intent.NOTE_CUTOUT_NEEDS_SPLIT
    e, note = edit_fields.overlay({"spine": "recording", "layout": "split_left"}, {"cutout": "key"}, True)          # ... but on a split the words asked for it is made
    assert e["cutout"] == "key" and note is None
    for k in edit_intent.NOTES[-4:]:
        assert edit_intent.note_text(k, "en") and edit_intent.note_text(k, "es")


def test_the_route_and_the_price_line_come_from_the_same_code_as_the_typed_edit_fields():
    cfg = plans.config()
    e, _ = edit_fields.overlay(None, {"layout": "split", "cutout": "person"}, True)
    r = quote_api.edit_route(e, facts(WHOLE), {}, cfg, fixed_s=None, understands=True)
    assert r["route"] == "recording" and r["layout"] == "split_left" and r["cutout"] == "person" and r["split"]["supplement"] > 0 and quote_api.route_cutout(r) == 20
    assert edit_fields.price_key({"layout": "split", "cutout": "person"}, r) == "cutout=person;layout=split"
    assert edit_fields.price_key({}, r) == ""
    assert edit_fields.price_key({"layout": "split"}, {"route": "story"}) == ""


def test_the_choice_binds_the_price_token_and_no_choice_keeps_todays_fingerprint():
    cfg = plans.clean_config(LIVE)
    plain = quote_api.price_of(1, None, None, cfg)
    assert pricing.fingerprint(quote_api.price_of(1, None, None, cfg, fields="")) == pricing.fingerprint(plain)
    a = quote_api.price_of(1, None, None, cfg, cutout_ref=10, fields="cutout=key;layout=split")
    b = quote_api.price_of(1, None, None, cfg, cutout_ref=10, fields="cutout=person;layout=split")
    assert a["credits"] == b["credits"] and pricing.fingerprint(a) != pricing.fingerprint(b)                          # same price, another choice: re-reviewed (R340)


# ------------------------------------------------------------------------------------------ pricing unchanged
def test_price_samples_are_unchanged():
    cfg = plans.clean_config(LIVE)
    got = [pricing.price(0.5, cfg=cfg)["credits"], pricing.price(3, cfg=cfg)["credits"], pricing.price(5, cfg=cfg)["credits"],
           pricing.price(1, cfg=cfg, source_seconds=[64])["credits"], pricing.price(1, cfg=cfg, multiplier=6.0)["credits"]]
    assert got == [10, 30, 54, 13, 60]                                                                               # 30 s plain, 3 min, 5 min, 1 min from a 64 s recording, 4K 1 min
    assert [quote_api.price_of(m, None, None, cfg)["credits"] for m in (0.5, 3, 5)] == [10, 30, 54]
    # the cut-out is its own line (cutout_credits_per_minute), split uses the existing supplement; nothing else moves
    base = quote_api.price_of(2, None, None, cfg)["credits"]
    with_cut = quote_api.price_of(2, None, None, cfg, cutout_ref=20, fields="cutout=person")
    assert with_cut["credits"] == base + 20 and [x["key"] for x in with_cut["lines"]].count("edit_cutout") == 1


# ------------------------------------------------------------------------------------------ the launcher: quote and Create (moto, the check's reading set by the test)
def _journey(rec):
    from tests.test_recording_create_r314 import quote
    return quote


def test_the_quote_prices_the_choice_as_the_same_two_lines_and_a_changed_choice_re_reviews(rec):
    quote = _journey(rec)
    rec.read(None)                                                                                     # the request check read nothing about editing
    code, plain = quote(rec)
    assert code == 200 and "edit_cutout" not in plain and "edit_route" not in plain
    code, off = quote(rec, cutout="off", layout="auto")
    assert code == 200 and off["credits"] == plain["credits"] and off.get("edit_route") is None
    code, both = quote(rec, cutout="person", layout="split")
    assert code == 200 and both["edit_route"]["route"] == "recording" and both["edit_cutout"]["mode"] == "person" and both["edit_cutout"]["experimental"] is True
    assert both["edit_extra_scenes"]["credits"] > 0 and both["credits"] > plain["credits"]
    code, key = quote(rec, cutout="key", layout="split")
    assert key["credits"] == both["credits"] and key["price_token"] != both["price_token"] and key["edit_cutout"]["experimental"] is False   # same price, another choice: another token
    code, split_only = quote(rec, layout="split")
    assert split_only["credits"] < both["credits"] and "edit_cutout" not in split_only and split_only["edit_extra_scenes"]["credits"] == both["edit_extra_scenes"]["credits"]
    code, cut_only = quote(rec, cutout="person")                                                       # no split layout anywhere: ignored, one line, not charged
    assert code == 200 and cut_only["credits"] == plain["credits"] and cut_only["edit_fields_ignored"] == edit_intent.NOTE_CUTOUT_NEEDS_SPLIT and "edit_cutout" not in cut_only
    code, bad = quote(rec, cutout="nope")
    assert code == 400 and "'cutout' must be one of" in bad["message"]
    code, bad = quote(rec, layout="nope")
    assert code == 400 and "'layout' must be one of" in bad["message"]


def test_the_explicit_choice_wins_over_the_checks_full_screen_reading_in_the_quote(rec):
    quote = _journey(rec)
    from common import edit_memo
    from tests.test_recording_create_r314 import A, PROMPT
    edit_memo.put(A, PROMPT, {"spine": "recording", "voice": "own", "layout": "full", "cutout": "key"})   # what the request check kept for these words
    code, got = quote(rec, layout="split")
    assert code == 200 and got["edit_extra_scenes"]["credits"] > 0 and got["edit_cutout"]["mode"] == "key"   # split from the person; the cut-out is the check's (nothing chosen: unchanged)
    code, got = quote(rec, layout="split", cutout="person")
    assert got["edit_cutout"]["mode"] == "person"                                                      # the person's value wins
    code, inferred = quote(rec)
    assert "edit_extra_scenes" not in inferred                                                          # no choice: the check's own reading stands (full screen)


def test_create_applies_the_choice_charges_the_two_lines_and_never_sends_it_to_the_engine(rec):
    from tests.test_recording_create_r314 import create, video_row, sent
    rec.read(None)
    code, made = create(rec, layout="split", cutout="person", edit={"layout": "split_right", "cutout": "key"})   # a forged `edit` in the body is dropped, as before
    assert code == 202, made
    st = sent(rec)
    assert "cutout" not in st and "layout" not in st and "edit" not in st
    row = video_row(rec, st["video_id"])
    assert row["edit_cutout_mode"] == "person" and json.loads(row["edit"])["layout"] == "split_left" and int(row["edit_cutout"]) > 0 and int(row["edit_supplement"]) > 0


def test_create_without_a_recording_ignores_the_choice_with_one_plain_note_and_charges_nothing(rec):
    from tests.test_recording_create_r314 import create, video_row, sent
    rec.read(None)
    code, plain = create(rec, library=())
    assert code == 202, plain
    code, made = create(rec, library=(), layout="split", cutout="person")
    assert code == 202, made
    assert made["note"] == edit_intent.note_text(edit_intent.NOTE_FIELDS_NO_RECORDING, "en") and "edit_route" not in made
    st = sent(rec)
    assert "cutout" not in st and "layout" not in st
    row = video_row(rec, st["video_id"])
    assert "edit_cutout" not in row and "edit_supplement" not in row and "edit_route" not in row


# ------------------------------------------------------------------------------------------ capabilities
def test_capabilities_cutout_and_layout_in_english_and_spanish():
    en, es = edit_fields.capabilities("en"), edit_fields.capabilities("es")
    for caps in (en, es):
        assert [o["id"] for o in caps["cutout"]["options"]] == ["key", "person", "off"] and [o["id"] for o in caps["layout"]["options"]] == ["auto", "split"]
        assert all(o["label"] and o["note"] for c in ("cutout", "layout") for o in caps[c]["options"]) and caps["cutout"]["title"] and caps["layout"]["title"]
    assert en["layout"]["options"][1]["label"] != es["layout"]["options"][1]["label"] and en["cutout"]["title"] != es["cutout"]["title"]
    assert {o["id"]: o["experimental"] for o in en["cutout"]["options"]} == {"key": False, "person": True, "off": False}   # from the knob experimental_cutouts (default person)


def test_capabilities_endpoint_carries_them_and_the_experimental_list():
    import capabilities_api
    from tests.test_create_options import cap_event
    body = json.loads(capabilities_api.handler(cap_event(), None)["body"])
    assert body["cutout"]["param"] == "cutout" and body["layout"]["param"] == "layout" and "person" in body["experimental"]["cutouts"]
