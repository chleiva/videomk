"""R321 (docs/WHITEBOARD_PRICING_R321.md): the price floor (common/price_floor.py) and its first class, the sketch (whiteboard) look.

Owner, 1 Dec 2026: every video earns at least 2x its real cost; a sketch video costs at least 2x today's credits. Deterministic: moto, fixtures, no model, no network, USD 0.
The price table of the design doc as assertions, DARK by default (the knob off changes nothing, not even a fingerprint), the 2x property over lengths, resolutions, models and ledger scales,
quote = charge for every way a request can become a sketch video (picker, words, Auto), the refund, the retry, the knobs, and the admin console's 'unprofitable' arithmetic."""
import json
import uuid

import pytest

import quote_api
from common import deletion, experimental, plans, price_floor, pricing, pricing_labels, wallet
from engine import costs
from tests.test_hardening import _event, launcher  # noqa: F401  (launcher is a fixture)
from tests.test_media_library import A

PROMPT = "A short explainer about how black holes form"
SKETCH_WORDS = "Explain how black holes form as a whiteboard video"
QUOTE = "/users/{user_id}/videos/quote"
NET = 0.236   # a FIXED example net value of a credit (the tables below were derived from it); pinned in the config so the tests do not move when the live default of net_credit_value_usd does (0.354 since 1 Dec 2026)
LEGACY_TABLE = {"whiteboard": {"mult": 2.0, "hd": 0.29, "4k": 0.38}}   # the R321 table (2x rule, one class): R358 (3 Dec 2026) replaced the DEFAULT with per-minute whole numbers (tests/test_price_round_up_r358.py); these tests pin the R321 table so its arithmetic stays proved
ON = {"price_floor": "on", "net_credit_value_usd": NET, "price_floor_table": LEGACY_TABLE}
LENGTHS = (0.5, 1, 2, 3, 5, 8, 12)
# the table of the design doc (pricing v1, the ledger of today): today's credits and the sketch credits with the floor on
OLD_HD, NEW_HD = (1, 1, 2, 3, 5, 8, 12), (3, 3, 5, 8, 13, 20, 30)
OLD_4K, NEW_4K = (3, 3, 6, 9, 15, 24, 36), (6, 6, 12, 18, 30, 48, 72)


@pytest.fixture(autouse=True)
def key_and_config(monkeypatch):
    deletion.set_key(b"k" * 32)
    monkeypatch.setenv("DUPLICATE_WINDOW_S", "0")
    monkeypatch.setenv("READY_RESOLUTIONS", "720p,1080p,2160p")
    monkeypatch.setenv("WHITEBOARD", "1")
    plans.set_config(None)
    yield
    plans.set_config(None)
    deletion.set_key(None)


def cfg(**over):
    return {**{k: v[0] for k, v in plans.KNOBS.items()}, **over}


def p(minutes, res=None, look=None, c=None):
    return quote_api.price_of(minutes, res, None, c if c is not None else cfg(**ON), look=look)


def qev(user=A, body=None):
    return {"resource": QUOTE, "httpMethod": "POST", "pathParameters": {"user_id": user}, "headers": {}, "body": json.dumps(body or {}), "requestContext": {"authorizer": {"claims": {"sub": user}}}}


def quote(launcher, **body):  # noqa: F811
    r = launcher.handler(qev(A, body), None)
    return r["statusCode"], json.loads(r["body"])


def create(launcher, prompt=PROMPT, rid=None, **body):  # noqa: F811
    r = launcher.handler(_event(user=A, body={"prompt": prompt, "client_request_id": rid or uuid.uuid4().hex, **body}), None)
    return r["statusCode"], json.loads(r["body"])


def row(launcher, vid):  # noqa: F811
    return launcher._dynamodb.Table("Videos").get_item(Key={"video_id": vid})["Item"]


def funded(credits=1000):
    wallet.balance(A)
    wallet.give_credits(A, credits)
    return wallet.balance(A)["balance"]


def sent(launcher):  # noqa: F811
    return json.loads(launcher.fake.calls[-1]["input"])


# ======================================================================== dark by default
def test_the_floor_is_off_by_default_and_then_nothing_moves_not_even_a_fingerprint():
    assert plans.KNOBS["price_floor"][0] == "off" and plans.config()["price_floor"] == "off" and plans.KNOBS["price_floor_margin"][0] == 2.0
    assert plans.KNOBS["price_floor_table"][0] == price_floor.DEFAULT_TABLE and set(price_floor.DEFAULT_TABLE) == {"whiteboard", "cartoon", "real"}
    for model, scale in (("v1", 1), ("v2", 1), ("v2", 10)):
        c = cfg(pricing_model=model, credit_scale=scale)
        for m in LENGTHS:
            for res in (None, "720p", "1080p", "2160p"):
                plain, sketch = p(m, res, None, c), p(m, res, "whiteboard", c)
                assert plain == sketch and "floor" not in sketch and pricing.fingerprint(plain) == pricing.fingerprint(sketch)
    assert pricing.rates_version(pricing.knobs(cfg())) == pricing.rates_version(pricing.knobs(cfg(price_floor_margin=3.0)))   # the floor's numbers are not part of the list while it is off
    assert price_floor.class_for_request(SKETCH_WORDS, {"look": "whiteboard"}, cfg()) is None and price_floor.hold(None, {}, cfg(), ["cartoon"]) == ["cartoon"]


# ======================================================================== the table of the design doc
def test_the_sketch_price_table_and_every_other_look_unchanged():
    for i, m in enumerate(LENGTHS):
        for res in (None, "720p", "1080p"):
            assert p(m, res)["credits"] == OLD_HD[i] == p(m, res, c=cfg())["credits"]
            assert p(m, res, "whiteboard")["credits"] == NEW_HD[i], (m, res)
        assert p(m, "2160p")["credits"] == OLD_4K[i] and p(m, "2160p", "whiteboard")["credits"] == NEW_4K[i], m
        for other in ("real", "cartoon", "auto", "presenter_board", None):   # no row in the table: today's price, today's result
            for res in (None, "720p", "1080p", "2160p"):
                assert {**p(m, res, other), "rates_version": ""} == {**p(m, res, None, cfg()), "rates_version": ""}   # (the list's version says the floor exists; the price does not move)
    r = p(8, "1080p", "whiteboard")
    assert r["floor"] == {"class": "whiteboard", "base_credits": 8, "by": "cost", "need": pytest.approx(19.661, abs=1e-3), "per_minute": 0.0, "p90_usd_per_min": 0.29, "min_multiplier": 2.0, "margin": 2.0, "net_credit_usd": NET}
    assert [x["key"] for x in r["lines"]] == ["video", "look_whiteboard"] and r["inputs"]["look"] == "whiteboard" and r["breakdown"]["look"] == "whiteboard"
    assert sum(x["credits"] for x in r["lines"]) + r["rounding"] == pytest.approx(r["credits"]) == 20                # the lines and the single rounding add up to what is charged
    assert p(8, "2160p", "whiteboard")["floor"]["by"] == "multiplier"                                                # at 4K twice today's credits is already above 2x the P90 cost
    for lang in ("en", "es"):
        assert pricing_labels.labels()[lang]["credits.line.look_whiteboard"]


def test_the_v2_price_list_gets_the_same_floor_on_the_video_part_only():
    c10 = cfg(pricing_model="v2", credit_scale=10, **ON)
    assert p(1, None, None, c10)["credits"] == 10 and p(1, None, "whiteboard", c10)["credits"] == 25              # 2 x 0.29 / 0.0236 = 24.6 -> 25
    assert p(1, "2160p", None, c10)["credits"] == 60 and p(1, "2160p", "whiteboard", c10)["credits"] == 120
    plain = pricing.price(2, n_photos=84, source_seconds=[600.0], cfg=c10, model="v2")
    sketch = pricing.price(2, n_photos=84, source_seconds=[600.0], cfg=c10, model="v2", look="whiteboard")
    extras = plain["credits"] - 20
    assert extras > 0 and sketch["credits"] == 50 + extras                                                           # 2 minutes: 49.2 -> with the extras rounded up once
    assert [x["key"] for x in sketch["lines"]] == ["video", "look_whiteboard", "sources", "items"]
    assert sum(x["credits"] for x in sketch["lines"]) + sketch["rounding"] == pytest.approx(sketch["credits"])
    assert pricing.fingerprint(plain) != pricing.fingerprint(sketch)                                                 # a quote for one look cannot be spent on the other
    assert pricing.rates_version(pricing.knobs(c10)) != pricing.rates_version(pricing.knobs(cfg(pricing_model="v2", credit_scale=10)))


# ======================================================================== the 2x property
def test_every_sketch_price_is_at_least_twice_the_p90_cost_and_twice_todays_credits():
    table = LEGACY_TABLE["whiteboard"]
    for model, scale in (("v1", 1), ("v1", 10), ("v2", 1), ("v2", 10)):
        for long_rate in (0.0, 12.0):
            c = cfg(pricing_model=model, credit_scale=scale, credits_per_output_minute_long=long_rate, **ON)
            for quarter in range(1, 49):   # 15 s to 12 min
                m = quarter / 4.0
                for res in ("720p", "1080p", "2160p"):
                    old, new = p(m, res, None, c)["credits"], p(m, res, "whiteboard", c)["credits"]
                    started = pricing.started_minutes(m)
                    p90 = table["4k"] if res == "2160p" else table["hd"]
                    assert new * NET / scale >= 2.0 * p90 * started - 1e-9, (model, scale, m, res)
                    assert new >= 2 * old, (model, scale, m, res)
    # the rule is the table's, not the look's: another class with another cost gets its floor with no code change, and a margin of 3 is 3x
    other = cfg(**{**ON, "price_floor_table": {"whiteboard": {"mult": 2.0, "hd": 0.29, "4k": 0.38}, "cartoon": {"mult": 1.0, "hd": 0.24, "4k": 0.82}}})
    assert p(1, "1080p", "cartoon", other)["credits"] == 3 and p(1, "2160p", "cartoon", other)["credits"] == 7 and p(1, "1080p", "real", other)["credits"] == 1
    assert p(1, "1080p", "whiteboard", cfg(price_floor_margin=3.0, **ON))["credits"] == 4                         # 3 x 0.29 / 0.236 = 3.69


def test_the_measured_alert_case_now_earns_more_than_twice_its_cost():
    """The QA video of the alert: sketch look, 8 minutes, 1080p, 8 credits, tracked cost 1.775504 + render 0.141023 at the alert = 1.916527."""
    item = {"cost_usd": 1.775504, "c_render": 0.141023}
    total = costs.total_cost(item)
    assert total == pytest.approx(1.916527)
    old, new = p(8, "1080p")["credits"], p(8, "1080p", "whiteboard")["credits"]
    assert costs.revenue_of(old, 0, NET) == pytest.approx(1.888) and costs.revenue_of(old, 0, NET) < total           # what the console flagged: unprofitable
    assert costs.revenue_of(new, 0, NET) == pytest.approx(4.72) and 2.0 <= price_floor.expected_revenue_ratio(new, total, NET) == pytest.approx(2.4628, abs=1e-3)
    assert price_floor.expected_revenue_ratio(new, costs.total_cost({"cost_usd": 1.775504, "c_render": 0.148366}), NET) >= 2.0   # with the final render figure of the row
    assert costs.revenue_of(new, new, NET) == 0.0                                                                    # free credits are never revenue: the console's rule does not change


# ======================================================================== the knobs
def test_the_table_knob_is_cleaned_and_a_bad_value_keeps_the_default():
    good = plans._coerce("price_floor_table", '{"whiteboard": {"mult": 2.5, "hd": 0.3, "4k": 0.4}, "cartoon": {"hd": 0.24}}')
    assert good == {"whiteboard": {"mult": 2.5, "per_min": 0.0, "hd": 0.3, "4k": 0.4}, "cartoon": {"mult": 1.0, "per_min": 0.0, "hd": 0.24, "4k": 0.0}}
    for bad in ("not json", "[]", {"whiteboard": 2}, {"whiteboard": {"mult": 0.5}}, {"whiteboard": {"hd": -1}}, {"whiteboard": {"hd": True}}, {"whiteboard": {"other": 1}}, {"bad name!": {"hd": 1}}):
        with pytest.raises(ValueError):
            plans._coerce("price_floor_table", bad)
    assert plans._coerce("price_floor", "on") == "on"
    with pytest.raises(ValueError):
        plans._coerce("price_floor", "yes")
    with pytest.raises(ValueError):
        plans._coerce("price_floor_margin", 0.5)
    clean = plans.clean_config({"price_floor": "maybe", "price_floor_table": "broken", "price_floor_margin": 99})
    assert clean["price_floor"] == "off" and clean["price_floor_table"] == price_floor.DEFAULT_TABLE and clean["price_floor_margin"] == 2.0
    assert price_floor.rule("whiteboard", cfg(price_floor="on", price_floor_table={})) is None and p(1, None, "whiteboard", cfg(price_floor="on", price_floor_table={}))["credits"] == 1


# ======================================================================== which class a request is priced as
def test_the_price_class_of_a_request_and_what_auto_may_not_pick():
    c = cfg(**ON)
    f = price_floor.class_for_request
    assert f(PROMPT, {"look": "whiteboard"}, c) == "whiteboard" and f(PROMPT, {"style": "whiteboard"}, c) == "whiteboard"
    assert f(SKETCH_WORDS, {}, c) == "whiteboard" and f("Explica las mareas en una pizarra blanca", {}, c) == f("Explica las mareas en una pizarra blanca", {"style": "auto"}, c)
    assert f(PROMPT, {}, c, {"wish": "whiteboard", "serious": False}) == "whiteboard"                                # the request check's reading (Create only)
    assert f(PROMPT, {}, c) is None and f(PROMPT, {"look": "auto"}, c) is None and f(PROMPT, {"look": "real"}, c) is None and f(PROMPT, {"look": "cartoon", "extras": ["board"]}, c) is None
    assert f(SKETCH_WORDS, {"look": "real"}, c) is None                                                             # the picker wins over the words, as in the engine
    assert f(SKETCH_WORDS, {"look": "whiteboard"}, c, first_video=True) is None                                     # a first video is given away at today's price
    assert f(SKETCH_WORDS, {"deck": "d1"}, c) is None                                                               # a deck's own pages are the look
    assert f(SKETCH_WORDS, {"look": "whiteboard", "first_video": True, "fv_followup": "x"}, c) == "whiteboard"       # a field of the request never switches the floor off
    held = price_floor.hold
    assert held(None, {}, c, ["cartoon"]) == ["cartoon", "whiteboard"] and held(None, {}, c, []) == ["whiteboard"]   # Auto priced as today: the sketch look is not offered
    assert held("whiteboard", {}, c, ["cartoon"]) == ["cartoon"] and held(None, {}, c, ["cartoon"], first_video=True) == ["cartoon"]
    assert held(None, {}, cfg(price_floor="on", price_floor_table={"cartoon": {"mult": 2.0, "hd": 0.3, "4k": 0.9}}), []) == ["cartoon"]


def test_without_the_whiteboard_look_on_this_stage_nothing_is_priced_as_it(monkeypatch):
    monkeypatch.setenv("WHITEBOARD", "0")
    assert price_floor.class_for_request(SKETCH_WORDS, {"look": "whiteboard"}, cfg(**ON)) is None and price_floor.class_for_request(SKETCH_WORDS, {}, cfg(**ON)) is None


# ======================================================================== quote = charge, through the launcher
def test_a_chosen_sketch_look_is_quoted_and_charged_the_same_number(launcher):  # noqa: F811
    plans.set_config(ON)
    funded()
    for i, m in enumerate(LENGTHS):
        for res, new in (("1080p", NEW_HD[i]), ("2160p", NEW_4K[i])):
            for choice in ({"look": "whiteboard"}, {"style": "whiteboard"}):
                st, q = quote(launcher, target_minutes=m, resolution=res, **choice)
                assert st == 200 and q["credits"] == new and q["price_look"] == "whiteboard", (m, res, q)
            before = wallet.balance(A)["balance"]
            st2, made = create(launcher, target_minutes=m, resolution=res, look="whiteboard", price_token=q["price_token"])
            assert st2 == 202, made
            it = row(launcher, made["video_id"])
            assert before - wallet.balance(A)["balance"] == new == int(it["credits_charged"]) == int(it["quoted_credits"])
            assert it["price_rule"] == "quoted" and it["price_look"] == "whiteboard" and it["price_floor_by"] in ("cost", "multiplier") and float(it["net_credit_usd"]) == NET
            assert "whiteboard" not in (sent(launcher).get("auto_hold") or [])
    st, q = quote(launcher, target_minutes=1, look="real")
    assert q["credits"] == 1 and "price_look" not in q                                                               # every other look: today's quote


def test_the_words_of_the_request_price_it_as_a_sketch_when_the_quote_gets_them(launcher):  # noqa: F811
    plans.set_config(ON)
    funded()
    st, q = quote(launcher, target_minutes=2, prompt=SKETCH_WORDS)
    assert st == 200 and q["credits"] == 5 and q["price_look"] == "whiteboard"
    st2, made = create(launcher, prompt=SKETCH_WORDS, target_minutes=2, price_token=q["price_token"])
    assert st2 == 202 and int(row(launcher, made["video_id"])["credits_charged"]) == 5 and row(launcher, made["video_id"])["price_rule"] == "quoted"


def test_auto_without_a_sketch_wish_pays_todays_price_and_the_planner_is_not_offered_the_look(launcher):  # noqa: F811
    plans.set_config(ON)
    funded()
    st, q = quote(launcher, target_minutes=8)
    assert q["credits"] == 8 and "price_look" not in q
    before = wallet.balance(A)["balance"]
    st2, made = create(launcher, target_minutes=8, price_token=q["price_token"])
    it = row(launcher, made["video_id"])
    assert st2 == 202 and before - wallet.balance(A)["balance"] == 8 == int(it["credits_charged"]) and "price_look" not in it
    assert sent(launcher)["auto_hold"] == ["cartoon", "whiteboard"]                                                  # the alert's case: Auto can no longer turn an 8-credit quote into a sketch video
    plans.set_config(None)                                                                                           # the knob off: exactly the hold of before (R278)
    assert create(launcher, target_minutes=1)[0] == 202 and sent(launcher)["auto_hold"] == ["cartoon"]


def test_a_quote_that_did_not_know_the_look_never_becomes_a_silent_higher_charge(launcher):  # noqa: F811
    """Android and the web app do not send the look to the quote: Create answers 409 with the price (every app shows it and keeps the request); the same request sent again is charged that price."""
    plans.set_config(ON)
    funded()
    st, q = quote(launcher, target_minutes=1)
    assert q["credits"] == 1
    before = wallet.balance(A)["balance"]
    rid = uuid.uuid4().hex
    st2, changed = create(launcher, rid=rid, target_minutes=1, look="whiteboard", price_token=q["price_token"])
    assert st2 == 409 and changed["code"] == "price_changed" and changed["credits"] == 3 and changed["quoted"] == 1 and changed["reason"] == "changed"
    assert wallet.balance(A)["balance"] == before and len(launcher.fake.calls) == 0                                  # nothing charged, nothing started
    st3, other = create(launcher, target_minutes=2, look="whiteboard", price_token=q["price_token"])                # ANOTHER request (2 minutes) was never shown its price
    assert st3 == 409 and other["credits"] == 5 and wallet.balance(A)["balance"] == before
    _, q2 = quote(launcher, target_minutes=1)                                                                        # the app refreshes its quote: still without the look
    st4, made = create(launcher, rid=rid, target_minutes=1, look="whiteboard", price_token=q2["price_token"])       # the person tapped Create again after "The price is now 3 credits"
    it = row(launcher, made["video_id"])
    assert st4 == 202 and before - wallet.balance(A)["balance"] == 3 == int(it["credits_charged"]) and it["price_rule"] == "shown" and it["price_look"] == "whiteboard" and int(it["quoted_credits"]) == 1
    st5, again = create(launcher, target_minutes=1, look="whiteboard", price_token=q2["price_token"])               # shown once is spent once: a new request is told its price again
    assert st5 == 409 and again["credits"] == 3


def test_a_create_without_a_token_is_told_the_sketch_price_before_it_is_charged(launcher):  # noqa: F811
    plans.set_config(ON)
    funded()
    before = wallet.balance(A)["balance"]
    st, changed = create(launcher, prompt=SKETCH_WORDS, target_minutes=1)                                            # the phone showed 1 credit (its own arithmetic), the words ask for a sketch
    assert st == 409 and changed["code"] == "price_changed" and changed["credits"] == 3 and changed["quoted"] is None and changed["reason"] == "quote_required"
    assert wallet.balance(A)["balance"] == before
    st2, made = create(launcher, prompt=SKETCH_WORDS, target_minutes=1)
    assert st2 == 202 and before - wallet.balance(A)["balance"] == 3 and row(launcher, made["video_id"])["price_rule"] == "shown"
    assert create(launcher, target_minutes=1)[0] == 202 and before - wallet.balance(A)["balance"] == 4               # a plain request without a token: untouched, 1 credit, as a released app expects


def test_a_shown_price_that_cannot_be_remembered_is_asked_again_never_charged_silently(launcher, monkeypatch):  # noqa: F811
    plans.set_config(ON)
    funded()
    before = wallet.balance(A)["balance"]
    monkeypatch.setattr(quote_api, "_was_shown", lambda *a, **k: False)
    for _ in range(2):
        assert create(launcher, target_minutes=1, look="whiteboard")[0] == 409
    assert wallet.balance(A)["balance"] == before


# ======================================================================== refund and retry
def test_a_sketch_video_that_fails_gives_back_exactly_what_it_was_charged(launcher, monkeypatch):  # noqa: F811
    plans.set_config(ON)
    funded()
    _, q = quote(launcher, target_minutes=5, look="whiteboard")
    before = wallet.balance(A)["balance"]
    _, made = create(launcher, target_minutes=5, look="whiteboard", price_token=q["price_token"])
    assert before - wallet.balance(A)["balance"] == 13
    monkeypatch.setenv("VIDEOS_TABLE", "Videos")
    it = row(launcher, made["video_id"])
    assert wallet.refund_video(it) == 13 and wallet.balance(A)["balance"] == before
    assert wallet.refund_video(row(launcher, made["video_id"])) == 0 and wallet.balance(A)["balance"] == before      # once


def test_try_again_charges_what_the_sketch_row_paid_whatever_the_knob_says_now():
    paid = {"credits_charged": 13, "price_look": "whiteboard", "pricing_model": "v1", "credit_scale": 1}
    assert quote_api.retry_credits(paid, 5.0, "1080p") == 13
    plans.set_config(ON)
    assert quote_api.retry_credits(paid, 5.0, "1080p") == 13
    assert quote_api.retry_credits({"credits_charged": 5}, 5.0, "1080p") == 5                                       # a row without the stamp: the length, as always


def test_the_experimental_hold_is_untouched_by_the_floor():
    assert experimental.auto_hold(PROMPT, {}, cfg(**ON)) == ["cartoon"] == experimental.auto_hold(PROMPT, {}, cfg())
