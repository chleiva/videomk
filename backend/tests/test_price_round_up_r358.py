"""R358 (3 Dec 2026): the per-minute credits of each price class are rounded UP to whole numbers (owner: "round up to the next integer: when we say 2.11, make it 3").

Unit (read in common/pricing.py and common/price_floor.py): the table's `per_min` is in credits at the x1 ledger scale; the live price is per_min x credit_scale, rounded up once per video.
On production (credit_scale 10) whiteboard 3 is 30 credits a started minute, cartoon and real 2 are 20, recording-led and decks 1 are 10. A 30 s video is one started minute.
Deterministic: pure arithmetic and moto, no model, no network, USD 0."""
import json
import math
import uuid

import pytest

import quote_api
from common import deletion, plans, price_floor, pricing, wallet
from tests.test_hardening import _event, launcher  # noqa: F401  (launcher is a fixture)
from tests.test_media_library import A

PROMPT = "A short explainer about how black holes form"
QUOTE = "/users/{user_id}/videos/quote"
ON = {"price_floor": "on"}
PROD = {"pricing_model": "v2", "credit_scale": 10, "credits_per_output_minute_long": 12.0, "credits_4k_per_minute_long": 60.0}   # SSM /videomk/prod/plans/config, 3 Dec 2026
QA = {}                                                                                                                        # QA runs the code defaults: v1, scale 1
RATE = {"whiteboard": 3, "cartoon": 2, "real": 2, None: 1}                                                                     # base units (scale 1) per started minute, owner's rounded table
UNROUNDED = {"whiteboard": 2.11, "cartoon": 1.78, "real stock": 1.27, "montage": 1.14}                                         # the Haiku-floor agent's proposal (docs/COST_LEVERS section 8)


@pytest.fixture(autouse=True)
def key_and_config(monkeypatch):
    deletion.set_key(b"k" * 32)
    monkeypatch.setenv("DUPLICATE_WINDOW_S", "0")
    monkeypatch.setenv("READY_RESOLUTIONS", "720p,1080p,2160p")
    monkeypatch.setenv("WHITEBOARD", "1")
    monkeypatch.setenv("VECTOR_SCENES", "1")   # the cartoon look is offered on this stage (looks.SWITCHES)
    monkeypatch.setenv("PRESENTERS", "1")
    plans.set_config(None)
    yield
    plans.set_config(None)
    deletion.set_key(None)


def cfg(*layers, **over):
    out = {k: v[0] for k, v in plans.KNOBS.items()}
    for layer in layers:
        out.update(layer)
    out.update(over)
    return out


def p(minutes, res=None, look=None, c=None):
    return quote_api.price_of(minutes, res, None, c, look=look)


# ======================================================================== the table and its unit
def test_the_default_table_is_the_owners_rounded_up_whole_numbers_at_scale_one():
    t = plans.KNOBS["price_floor_table"][0]
    assert t == price_floor.DEFAULT_TABLE
    assert {k: v["per_min"] for k, v in t.items()} == {"whiteboard": 3.0, "cartoon": 2.0, "real": 2.0}
    for name, raw in (("whiteboard", UNROUNDED["whiteboard"]), ("cartoon", UNROUNDED["cartoon"]), ("real", max(UNROUNDED["real stock"], UNROUNDED["montage"]))):
        assert t[name]["per_min"] == math.ceil(raw) and float(t[name]["per_min"]).is_integer()   # ceil of the proposal: 2.11 -> 3, 1.78 -> 2, 1.27 and 1.14 -> 2
    assert plans.KNOBS["price_floor"][0] == "off"                                               # still dark by default: the knob is switched per stage
    assert plans._coerce("price_floor_table", json.dumps(t)) == t                               # the admin script can set it back as JSON


def test_the_ledger_unit_is_per_min_times_credit_scale():
    for scale, expect in ((1, {"whiteboard": 3, "cartoon": 2, "real": 2}), (10, {"whiteboard": 30, "cartoon": 20, "real": 20})):
        c = cfg(ON, credit_scale=scale, pricing_model="v2")
        for look, credits in expect.items():
            assert p(1, None, look, c)["credits"] == credits
        assert p(1, None, None, c)["credits"] == scale                                          # recording-led / decks: 1 x scale, unchanged


# ======================================================================== quote for 30 s, 60 s and 3 min of each class, before and after
@pytest.mark.parametrize("stage,layer,scale", [("prod", PROD, 10), ("qa", QA, 1)])
def test_quotes_before_and_after_for_30s_60s_and_3min(stage, layer, scale):
    before, after = cfg(layer), cfg(layer, ON)
    for look in ("whiteboard", "cartoon", "real", None):
        for seconds, started in ((30, 1), (60, 1), (180, 3)):
            minutes = seconds / 60.0
            b = p(minutes, "1080p", look, before)["credits"]
            a = p(minutes, "1080p", look, after)["credits"]
            assert b == started * scale                                                         # today: 1 credit a started minute (x scale)
            assert a == RATE[look] * started * scale, (stage, look, seconds)                    # after: the class rate, no long-rate premium inside 3 minutes
    assert p(0.5, "1080p", "whiteboard", after)["credits"] == p(1, "1080p", "whiteboard", after)["credits"]   # a 30 s video is one started minute
    assert p(1.01, "1080p", "cartoon", after)["credits"] == 2 * RATE["cartoon"] * scale        # 61 s = two started minutes


def test_recording_led_and_decks_are_unchanged():
    for layer in (PROD, QA):
        before, after = cfg(layer), cfg(layer, ON)
        for m in (0.5, 1, 3, 8, 12):
            for res in (None, "1080p", "2160p"):
                assert p(m, res, None, after) == p(m, res, None, before) | {"rates_version": pricing.rates_version(pricing.knobs(after))}
        r = p(3, "1080p", None, after)
        assert "floor" not in r and [x["key"] for x in r["lines"]] == ["video"]


def test_whole_numbers_and_never_a_lower_price_for_a_longer_video():
    for layer in (PROD, QA):
        c = cfg(layer, ON)
        for look in ("whiteboard", "cartoon", "real", None):
            last = 0
            for quarter in range(1, 49):
                credits = p(quarter / 4.0, "1080p", look, c)["credits"]
                assert isinstance(credits, int) and credits >= last
                last = credits
    for m in (0.5, 1, 3, 5, 12):   # a dearer class never costs less than a cheaper one
        c = cfg(PROD, ON)
        assert p(m, None, "whiteboard", c)["credits"] > p(m, None, "cartoon", c)["credits"] == p(m, None, "real", c)["credits"] > p(m, None, None, c)["credits"]


def test_rounding_up_never_prices_below_the_unrounded_proposal():
    c = cfg(PROD, ON)
    for look, raw in (("whiteboard", UNROUNDED["whiteboard"]), ("cartoon", UNROUNDED["cartoon"]), ("real", UNROUNDED["real stock"]), ("real", UNROUNDED["montage"])):
        for minutes in (1, 2, 3, 5, 8):
            assert p(minutes, None, look, c)["credits"] >= math.ceil(raw * 10 * minutes - 1e-9)


def test_4k_keeps_its_multiplier_and_every_class_floor_is_not_stacked_on_it():
    qa, prod = cfg(ON), cfg(PROD, ON)
    for m in (1, 3, 5):
        for look in (None, "whiteboard", "real"):
            assert p(m, "2160p", look, qa)["credits"] == 3 * m == 3 * p(m, "1080p", None, qa)["credits"]            # v1: 4K is still 3x today's credits
        assert p(m, "2160p", "cartoon", qa)["credits"] >= 3 * m                                                       # cartoon 4K is lifted by its measured cost (R358: 4K cartoon needs 4.9 a minute), never lowered
    for look in (None, "whiteboard", "cartoon", "real"):
        assert p(3, "2160p", look, prod)["credits"] == 180 == p(3, "2160p", None, cfg(PROD))["credits"]               # v2 at x10: 60 a minute flat, untouched
    assert pricing.multipliers("2160p", qa) == (3.0, 6.0) and pricing.multipliers("1080p", qa) == (1.0, 1.0)


def test_sources_and_attachments_are_added_on_top_of_the_class_rate():
    c = cfg(PROD, ON)
    plain = pricing.price(2, n_photos=84, source_seconds=[600.0], cfg=c, model="v2")
    sketch = pricing.price(2, n_photos=84, source_seconds=[600.0], cfg=c, model="v2", look="whiteboard")
    assert sketch["credits"] - plain["credits"] == 2 * 30 - 2 * 10          # only the video part moves
    assert sum(x["credits"] for x in sketch["lines"]) + sketch["rounding"] == pytest.approx(sketch["credits"])


def test_each_class_has_a_line_label_in_english_and_spanish():
    from common import pricing_labels
    for look in ("whiteboard", "cartoon", "real"):
        for lang in ("en", "es"):
            assert pricing_labels.labels()[lang][f"credits.line.look_{look}"]
    assert [x["key"] for x in p(3, None, "real", cfg(PROD, ON))["lines"]] == ["video", "look_real"]


# ======================================================================== which class a request is
def test_the_price_class_of_a_request():
    c = cfg(ON)
    assert price_floor.class_for_request(PROMPT, {"look": "whiteboard"}, c) == "whiteboard"
    assert price_floor.class_for_request(PROMPT, {"look": "cartoon"}, c) == "cartoon"
    assert price_floor.class_for_request(PROMPT, {"look": "real"}, c) == "real"
    assert price_floor.class_for_request(PROMPT, {}, c) == "real"                                   # Auto with no wish: the planner is held off the dearer looks (below)
    assert price_floor.class_for_request(PROMPT, {"deck": {"id": "d"}}, c) is None                  # a deck has its own pages as the look: 1 a minute
    assert price_floor.class_for_request(PROMPT, {}, c, first_video=True) is None                   # the free first video
    assert price_floor.class_for_request(PROMPT, {"look": "real"}, cfg()) is None                   # the knob is off: today's price
    assert price_floor.class_for_request(PROMPT, {"look": "real"}, cfg(ON, price_floor_table={"whiteboard": {"mult": 1.0, "per_min": 3.0, "hd": 0.3, "4k": 0.4}})) is None   # a class without a row keeps today's price
    assert price_floor.hold("real", {}, c) == ["whiteboard", "cartoon"]                             # Auto priced as real may not pick a look that costs more
    assert price_floor.hold("whiteboard", {}, c) == ["cartoon"]


# ======================================================================== quote = charge, and the price token binds the class
def qev(user=A, body=None):
    return {"resource": QUOTE, "httpMethod": "POST", "pathParameters": {"user_id": user}, "headers": {}, "body": json.dumps(body or {}), "requestContext": {"authorizer": {"claims": {"sub": user}}}}


def quote(launcher, **body):  # noqa: F811
    r = launcher.handler(qev(A, body), None)
    return r["statusCode"], json.loads(r["body"])


def create(launcher, prompt=PROMPT, **body):  # noqa: F811
    r = launcher.handler(_event(user=A, body={"prompt": prompt, "client_request_id": uuid.uuid4().hex, **body}), None)
    return r["statusCode"], json.loads(r["body"])


def funded(credits=1000):
    wallet.balance(A)
    wallet.give_credits(A, credits)
    return wallet.balance(A)["balance"]


def test_the_quote_and_the_charge_agree_for_every_class_and_the_token_binds_the_price(launcher):  # noqa: F811
    plans.set_config(ON)
    funded()
    expected = {"whiteboard": 3, "cartoon": 2, "real": 2}
    for look, credits in expected.items():
        status, q = quote(launcher, target_minutes=1, look=look)
        assert status == 200 and q["credits"] == credits and q["price_look"] == look, look
        before = wallet.balance(A)["balance"]
        status, made = create(launcher, target_minutes=1, look=look, price_token=q["price_token"])
        assert status in (200, 202), made
        assert before - wallet.balance(A)["balance"] == credits
    # 3 minutes of the sketch look: 9
    _, q3 = quote(launcher, target_minutes=3, look="whiteboard")
    assert q3["credits"] == 9
    # a token for the real class does not buy the sketch class: the price is re-shown (409 price_changed)
    _, qreal = quote(launcher, target_minutes=1, look="real")
    status, body = create(launcher, target_minutes=1, look="whiteboard", price_token=qreal["price_token"])
    assert status == 409 and body.get("code") == "price_changed" and body["credits"] == 3


def test_a_recording_free_plain_request_without_the_knob_is_still_one_credit_a_minute(launcher):  # noqa: F811
    plans.set_config(None)
    funded()
    status, q = quote(launcher, target_minutes=1, look="whiteboard")
    assert status == 200 and q["credits"] == 1 and "price_look" not in q


# ======================================================================== data-driven own-audio classes (lead, 3 Dec 2026)
BOARDS_ROW = {"recording_boards": {"mult": 1.0, "per_min": 2.0, "hd": 0.05, "4k": 0.1}}


def test_own_audio_classes_have_no_row_by_default_so_a_recording_led_video_stays_one_a_minute():
    c = cfg(ON)
    for route in ({"route": "recording"}, {"route": "recording", "split": {"supplement": 2}}, {"route": "recording", "director": {"cutaways": True}}):
        assert price_floor.recording_class(route, c) is None
    assert price_floor.recording_class({"route": "recording"}, cfg()) is None and price_floor.recording_class(None, c) is None and price_floor.recording_class({"route": "story"}, c) is None


def test_a_row_for_recording_boards_prices_own_audio_with_boards_as_its_own_class_and_plain_recordings_stay():
    from common import pricing_labels
    table = {**price_floor.DEFAULT_TABLE, **BOARDS_ROW}
    c = cfg(PROD, ON, price_floor_table=table)
    split, cut, plain = {"route": "recording", "split": {"supplement": 2}}, {"route": "recording", "director": {"cutaways": True}}, {"route": "recording"}
    assert price_floor.recording_class(split, c) == price_floor.recording_class(cut, c) == "recording_boards"
    assert price_floor.recording_class(plain, c) is None                                            # no `recording` row: plain stays 1 a minute
    assert p(3, "1080p", "recording_boards", c)["credits"] == 60 and p(3, "1080p", None, c)["credits"] == 30
    assert p(3, "2160p", "recording_boards", c)["credits"] == 180                                   # 4K untouched
    c2 = cfg(PROD, ON, price_floor_table={**table, "recording": {"per_min": 1.0, "hd": 0.03, "4k": 0.06}})
    assert price_floor.recording_class(plain, c2) == "recording" and price_floor.recording_class(split, c2) == "recording_boards"
    for look in ("recording", "recording_boards"):
        assert pricing_labels.labels()["en"][f"credits.line.look_{look}"] and pricing_labels.labels()["es"][f"credits.line.look_{look}"]
