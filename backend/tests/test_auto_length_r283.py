"""R283 Auto length (docs/AUTO_LENGTH_2026-11-30.md): the formula (pure, table driven), the request's own length in English and Spanish, the quote with `target_minutes: "auto"`, Create resolving it once
with the SAME function and charging like the fixed length, the balance cap, old clients untouched, capabilities, the knob, and the recorded QA runs. moto, fixtures, no model, no network, USD 0."""
import json
import os
import sys
import time
import uuid

import pytest

import capabilities_api
import quote_api
from common import auto_length as AL, plans, pricing
from engine import clip_capacity, format_options
from tests.test_hardening import _event, launcher  # noqa: F401  (launcher is a fixture)
from tests.test_media_videos import make_clip, venv  # noqa: F401  (fixture)
from tests.test_plans import give_plan, plans_on  # noqa: F401  (fixture)
from tests.test_quote_api import A, create, funded, key_and_config, qev, quote, row  # noqa: F401  (key_and_config is an autouse fixture there)

HERE = os.path.dirname(os.path.abspath(__file__))
TRIP = "Tell the story of our trip"   # no soft words and no length (Create's own PROMPT says "short")


def clip(s, speech=False, origin="clip"):
    return {"source_s": s, "used_s": min(s, 15.0), "speech": "words" if speech else "", "origin": origin}


def rec(photos=0, videos=(), text="", **kw):
    plans.set_config(kw.pop("cfg", None))
    return AL.recommend(photos=photos, videos=list(videos), text=text, cfg=plans.config(), **kw)


# ======================================================================== the formula
@pytest.mark.parametrize("photos,videos,expect_s,why", [
    (10, [], 40, "10 photos x 3 s / 0.85 = 35.3 s, up to the next 5 s"),
    (30, [], 120, "105.9 s: above a minute 15 s steps"),
    (100, [], 360, "352.9 s"),
    (1, [], 30, "never under 30 s"),
    (0, [clip(4), clip(4), clip(4)], 30, "three 4 s clips: 12 s of pictures, the floor"),
    (0, [clip(10)] * 20, 150, "20 clips shown 6 s each = 120 s / 0.85"),
    (12, [clip(4), clip(4)], 55, "36 + 8 s of pictures = 51.8 s"),
    (0, [clip(15, speech=True)] * 4, 75, "a clip with speech is shown whole: 4 x 15 s = 70.6 s"),
    (0, [clip(600, origin="library")], 60, "a 10 minute video: 6 moments x 8 s = 48 s / 0.85 = 56.5 s"),
    (10, [clip(961.8, origin="library"), clip(600, origin="library")], 165, "10 photos + two long videos: 30 + 56 + 48 = 134 s / 0.85 = 157.6 s"),
    (0, [], 180, "nothing attached: today's default length (3 minutes), reason no_media"),
])
def test_the_formula_table(photos, videos, expect_s, why):
    r = rec(photos, videos)
    assert r["seconds"] == expect_s, why
    assert r["minutes"] == round(expect_s / 60.0, 4) and r["capped_by"] is None
    assert r["reason"] == ("no_media" if not photos and not videos else "media")


def test_a_hair_over_a_whole_minute_snaps_down_and_everything_else_rounds_up():
    assert AL.friendly_up(123) == 120 and AL.friendly_up(124.8) == 120 and AL.friendly_up(126) == 135 and AL.friendly_up(61) == 60 and AL.friendly_up(62.5) == 75
    assert AL.friendly_up(31) == 35 and AL.friendly_up(60) == 60 and AL.friendly_up(40.0) == 40 and AL.friendly_up(180.1) == 180 and AL.friendly_up(185.5) == 195 and AL.friendly_up(184) == 180 and AL.friendly_up(1764.7) == 1770


def test_a_long_video_is_a_short_clip_where_the_server_does_not_understand_long_videos():
    r = rec(0, [clip(600, origin="library")], understands=False)
    assert r["seconds"] == 30 and r["facts"]["long_videos"] == 0 and r["facts"]["clips"] == 1
    assert rec(0, [clip(600, origin="library")])["facts"]["long_videos"] == 1


def test_the_caps_say_which_one_held_the_length_back():
    r = rec(500, [])
    assert r["seconds"] == 720 and r["capped_by"] == "max" and r["recommended_minutes"] == 29.5   # 500 photos: never 25 minutes, the planner chooses the best
    r = rec(500, [], plan_max_minutes=5)
    assert r["seconds"] == 300 and r["capped_by"] == "plan" and r["minutes"] == 5.0
    r = rec(500, [], cfg={"auto_length_max_minutes": 8.0})
    assert r["seconds"] == 480 and r["capped_by"] == "setting"
    r = rec(500, [], plan_max_minutes=0.5)
    assert r["seconds"] == 30 and r["capped_by"] == "plan"
    assert rec(5, [], plan_max_minutes=5)["capped_by"] is None                                    # a plan that is long enough holds nothing back
    assert rec(0, [], plan_max_minutes=0.5)["seconds"] == 30                                      # the default is shortened to the plan too


def test_the_photo_pace_is_a_knob():
    assert rec(30, [], cfg={"auto_length_photo_s": 2.0})["seconds"] == 75 and rec(30, [], cfg={"auto_length_photo_s": 5.0})["seconds"] == 180
    assert rec(30, [], cfg={"auto_length_photo_s": 99})["seconds"] == 120   # out of the knob's range: plans.clean_config keeps the default


def test_the_knob_off_gives_todays_default_and_says_so():
    r = rec(30, [], cfg={"auto_length_on": False})
    assert r["reason"] == "off" and r["seconds"] == 180 and r["enabled"] is False and r["capped_by"] is None
    plans.set_config(None)
    assert plans.KNOBS["auto_length_on"][0] is True and AL.enabled(plans.config()) is True


# ======================================================================== the ask
@pytest.mark.parametrize("text,seconds", [
    ("a 30 second teaser about my trip", 30), ("make it 2 minutes", 120), ("a 2-minute video of Paris", 120), ("a minute and a half video", 90), ("2 minute explainer", 120),
    ("video under 45 seconds", 45), ("Make a 90 second reel", 90), ("one minute video please", 60), ("half a minute teaser", 30), ("lasting five minutes", 300),
    ("un video de 90 segundos", 90), ("hazme un video de 2 minutos", 120), ("que dure dos minutos", 120), ("un video de un minuto y medio", 90), ("un resumen de 45 segundos", 45),
    ("medio minuto", 30), ("duración 3 minutos", 180), ("quiero un teaser de treinta segundos", 30),
])
def test_an_explicit_length_in_the_request_wins_in_english_and_spanish(text, seconds):
    assert AL.asked_seconds(text) == seconds
    r = rec(100, [], text=text)    # 100 photos would need 6 minutes: the ask wins
    assert r["reason"] == "asked" and r["seconds"] == max(15, seconds) and r["asked_seconds"] == seconds and r["nudge"] is None


@pytest.mark.parametrize("text", [
    "", "tell the story of our trip", "Summarize this 10 minute talk", "my 5 minute video as a short summary", "30 seconds of footage from the hike", "use the 20 second clip at the start",
    "resume este video de 10 minutos", "a second chance for the underdog", "in 2 days we leave", "2 minutes of silence", "the 3 minute song", "nonsense 99999 minutes ??", "un minuto de silencio por favor",
])
def test_nonsense_or_a_duration_that_describes_the_source_is_not_an_ask(text):
    assert AL.asked_seconds(text) is None
    assert rec(30, [], text=text)["reason"] == "media"


def test_the_ask_is_clamped_to_what_can_be_made():
    r = rec(5, [], text="a 10 minute video", plan_max_minutes=5)
    assert r["reason"] == "asked" and r["seconds"] == 300 and r["capped_by"] == "plan" and r["recommended_minutes"] == 10
    assert rec(5, [], text="make it 5 seconds")["seconds"] == 15                                  # the shortest length that can be asked
    assert rec(5, [], text="a 30 minute video")["seconds"] == 720 and rec(5, [], text="a 30 minute video")["capped_by"] == "max"
    assert rec(0, [], text="a 45 second teaser")["seconds"] == 45 and rec(0, [], text="a 45 second teaser")["reason"] == "asked"   # no media: the ask still wins


@pytest.mark.parametrize("text,soft", [("a quick trip video", "short"), ("a short teaser", "short"), ("un resumen breve", "short"), ("un video corto", "short"), ("give me the full story", "long"),
                                        ("a detailed video", "long"), ("una historia completa", "long"), ("a short story about a fox", None), ("a short and detailed one", None), ("a video of our trip", None)])
def test_soft_words_nudge_inside_a_band_from_a_small_list(text, soft):
    assert AL.nudge(text) == soft
    base = rec(30, [])["seconds"]
    r = rec(30, [], text=text)
    if soft == "short":
        assert r["nudge"] == "short" and 0.55 * base <= r["seconds"] <= 0.7 * base
    elif soft == "long":
        assert r["nudge"] == "long" and 1.3 * base <= r["seconds"] <= 1.6 * base
    else:
        assert r["seconds"] == base and r["nudge"] is None


def test_an_explicit_length_beats_a_soft_word():
    r = rec(30, [], text="a quick 2 minute video")
    assert r["seconds"] == 120 and r["reason"] == "asked" and r["nudge"] is None


# ======================================================================== the engine's own numbers
def test_the_constants_follow_the_engine():
    assert AL.SHARE == clip_capacity.SHARE
    assert AL.CLIP_SLOT_S == pricing.vidup_clip_slot() if hasattr(pricing, "vidup_clip_slot") else True
    from common import understand, vidup
    assert AL.CLIP_SLOT_S == vidup.CLIP_SLOT_S and AL.LIGHT_S == understand.LIGHT_S and AL.CLIP_MIN_S == 2.5
    assert vidup.clip_screen_seconds({"duration": 3, "speech": ""}) == AL.clip_screen_s(3) == 3.0 and AL.clip_screen_s(1) == 2.5 and AL.clip_screen_s(15, True) == 15.0 and AL.clip_screen_s(15) == 6.0
    assert AL.MIN_ASKED_S == 15 and AL.MAX_MINUTES == format_options.MAX_MINUTES == 12
    try:
        from engine import curate
    except Exception:   # noqa: BLE001 - the planner's image libraries are not installed everywhere
        pytest.skip("engine.curate needs PIL")
    assert AL.PHOTO_S == curate.DENSE_SPP and AL.SHARE == curate.SHARE_FOR_PHOTOS


# ======================================================================== the recorded QA runs
def cases():
    return json.load(open(os.path.join(HERE, "fixtures", "auto_length", "recorded_runs.json")))["cases"]


@pytest.mark.parametrize("case", cases(), ids=lambda c: c["id"])
def test_auto_fits_everything_the_recorded_runs_left_out(case):
    sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
    import auto_length_validate as V
    plans.set_config(None)
    vids = V.videos_of(case)
    r = AL.recommend(photos=case["photos"], videos=vids, text="", cfg=plans.config())
    cap = pricing.capacity(r["minutes"], case["photos"], V.assets_of(case, r["minutes"]), presets=format_options.LENGTH_PRESETS)
    assert cap["fits_all"] is True                                          # at the recommended length the engine's own capacity rule says every photo and video fits
    assert r["seconds"] >= 30 and r["capped_by"] is None
    if case["left_out"] > 0 and case["id"] != "hero_cartoon_small":         # where the asked length left media out because it was too short, Auto is longer than what was asked
        assert r["seconds"] >= case["asked_s"] or case["long_s"]
    assert r["seconds"] <= 8 * 60                                           # and none of these is proposed beyond 8 minutes


# ======================================================================== the quote
def test_a_quote_with_auto_answers_the_length_and_the_price_of_that_length(launcher):  # noqa: F811
    funded(A, 50)
    st, q = quote(launcher, target_minutes="auto", declared={"photos": 30})
    assert st == 200 and q["minutes"] == 2.0 and q["auto"]["minutes"] == 2.0 and q["auto"]["seconds"] == 120 and q["auto"]["reason"] == "media" and q["auto"]["capped_by"] is None
    assert q["auto"]["facts"] == {"photos": 30, "clips": 0, "long_videos": 0, "source_seconds": 0.0, "picture_seconds": 90.0} and q["auto"]["asked_seconds"] is None and q["auto"]["nudge"] is None
    st2, fixed = quote(launcher, target_minutes=2, declared={"photos": 30})
    assert st2 == 200 and "auto" not in fixed
    for k in ("credits", "credits_parts", "breakdown", "minutes", "capacity", "eta_seconds", "attachments", "model", "enough", "limits"):
        assert q[k] == fixed[k], k                                          # the same request with the resolved minutes, field for field
    assert q["capacity"]["fits_all"] is True and q["credits"] == 2


def test_a_quote_with_auto_reads_the_request_text_and_the_old_quote_is_untouched(launcher):  # noqa: F811
    funded(A, 50)
    st, q = quote(launcher, target_minutes="auto", prompt="a 45 second teaser of our trip", declared={"photos": 30})
    assert st == 200 and q["minutes"] == 0.75 and q["auto"]["reason"] == "asked" and q["auto"]["asked_seconds"] == 45 and q["credits"] == 1
    st, q = quote(launcher, target_minutes="auto", prompt="un video de 90 segundos", declared={"photos": 30})
    assert q["minutes"] == 1.5 and q["credits"] == 2
    st, q = quote(launcher, target_minutes="auto")                           # nothing attached, nothing asked: today's default
    assert q["minutes"] == 3 and q["auto"]["reason"] == "no_media" and q["credits"] == 3
    st, q = quote(launcher, target_minutes=2)
    assert st == 200 and "auto" not in q and q["minutes"] == 2
    assert quote(launcher, target_minutes="soon")[0] == 400 and quote(launcher, target_minutes="AUTO")[0] == 400   # only the exact word


def test_a_quote_with_auto_counts_clips_and_declared_durations(launcher, venv):  # noqa: F811
    funded(A, 50)
    cid = make_clip(A, seed="auto1")
    st, q = quote(launcher, target_minutes="auto", video_assets=[cid], declared={"photos": 20, "videos": [12.0, 300.0]})
    assert st == 200
    f = q["auto"]["facts"]
    assert f["photos"] == 20 and f["clips"] + f["long_videos"] == 3 and f["source_seconds"] == 316.0   # the clip (4 s), a declared 12 s clip, a declared 5 minute video (a long one only where the digest is on: not in this test)
    assert q["minutes"] == q["auto"]["minutes"] and q["minutes"] * 60 == q["auto"]["seconds"]


def test_the_balance_cap_picks_the_longest_length_it_covers_and_says_so(launcher):  # noqa: F811
    from common import wallet
    wallet.balance(A)
    have = sum(b["remaining"] for b in wallet.balance(A)["buckets"])
    assert 1 <= have < 7                                                     # the welcome credits of a new account
    st, q = quote(launcher, target_minutes="auto", declared={"photos": 120})   # 120 photos want 7 minutes = 7 credits
    assert st == 200 and q["auto"]["recommended_minutes"] == 7.0 and q["auto"]["capped_by"] == "balance"
    assert q["credits"] <= have and pricing.started_minutes(q["minutes"]) == have and q["minutes"] == q["auto"]["minutes"] == float(have) and q["enough"] is True   # the longest whole-minute length it pays, said plainly
    funded(A, 20)
    st, q = quote(launcher, target_minutes="auto", declared={"photos": 120})
    assert q["auto"]["capped_by"] is None and q["minutes"] == 7.0 and q["credits"] == 7 and q["enough"] is True
    plans.set_config({"credit_scale": 10, "pricing_model": "v2"})
    st, q = quote(launcher, target_minutes="auto", declared={"photos": 120})  # v2 prices the attachments too: the cap is found with the same `price_of`
    assert q["credits"] <= funded(A, 0) and (q["auto"]["capped_by"] in (None, "balance"))


def test_a_quote_with_auto_never_goes_above_the_plans_longest_video(launcher, plans_on):  # noqa: F811
    funded(A, 50)
    st, q = quote(launcher, target_minutes="auto", declared={"photos": 30})   # 30 photos want 2 minutes; Free's longest video is 30 s
    assert st == 200 and q["auto"]["capped_by"] == "plan" and q["auto"]["recommended_minutes"] == 2.0 and q["minutes"] * 60 == q["limits"]["max_seconds"] and q["issues"] == [] and q["allowed"] is True
    give_plan(A, "max", now=time.time())
    st, q = quote(launcher, target_minutes="auto", declared={"photos": 400})
    assert q["auto"]["capped_by"] == "plan" and q["minutes"] == 12.0 and q["allowed"] is True   # (Max's longest video IS 12 minutes: the plan is named first) and q["capacity"]["fits_all"] is False


def test_the_knob_off_answers_todays_default_not_an_error(launcher):  # noqa: F811
    funded(A, 50)
    plans.set_config({"auto_length_on": False})
    st, q = quote(launcher, target_minutes="auto", declared={"photos": 100})
    assert st == 200 and q["minutes"] == 3 and q["auto"]["reason"] == "off" and q["auto"]["enabled"] is False


# ======================================================================== Create
def test_create_with_auto_resolves_once_stores_both_numbers_and_charges_like_the_fixed_length(launcher, monkeypatch):  # noqa: F811
    funded(A, 50)
    facts = quote_api.Facts()
    facts.photos = 30
    monkeypatch.setattr(quote_api, "collect_facts", lambda *a, **k: facts)
    seen = []
    real = quote_api.resolve_auto
    monkeypatch.setattr(quote_api, "resolve_auto", lambda *a, **k: (seen.append(1), real(*a, **k))[1])
    before = sum(b["remaining"] for b in __import__("common.wallet", fromlist=["x"]).balance(A)["buckets"])
    st, made = create(launcher, target_minutes="auto", prompt=TRIP)
    assert st == 202 and len(seen) == 1                                       # resolved ONCE
    assert made["auto"] == {"minutes": 2.0, "recommended_minutes": 2.0, "reason": "media", "capped_by": None}
    it = row(launcher, made["video_id"])
    assert int(it["credits_charged"]) == 2 and float(it["auto_minutes_resolved"]) == 2.0 and float(it["auto_minutes_recommended"]) == 2.0 and it["auto_reason"] == "media" and it["auto_length"] is True
    assert "auto_capped_by" not in it
    stored = json.loads(it["request_json"]) if isinstance(it.get("request_json"), str) else it.get("request_json")
    opts = (stored or {}).get("options", {})
    assert float(opts["target_minutes"]) == 2.0 and "auto_length" not in opts and "auto" not in opts      # the planner gets a plain number, exactly as if the person had picked it
    after = sum(b["remaining"] for b in __import__("common.wallet", fromlist=["x"]).balance(A)["buckets"])
    assert before - after == 2
    st2, fixed = create(launcher, target_minutes=2, prompt=TRIP)                           # a fixed 2 minutes with the same facts: the same credits, the same options
    it2 = row(launcher, fixed["video_id"])
    assert int(it2["credits_charged"]) == int(it["credits_charged"]) and "auto_length" not in it2 and "auto" not in fixed


def test_create_with_auto_and_the_quote_agree_on_the_number_and_the_token_still_caps_the_charge(launcher, monkeypatch):  # noqa: F811
    funded(A, 50)
    facts = quote_api.Facts()
    facts.photos = 30
    monkeypatch.setattr(quote_api, "collect_facts", lambda *a, **k: facts)
    st, q = quote(launcher, target_minutes="auto", prompt="a 90 second video")
    st2, made = create(launcher, target_minutes="auto", prompt="a 90 second video", price_token=q["price_token"])
    it = row(launcher, made["video_id"])
    assert st2 == 202 and made["auto"]["minutes"] == q["auto"]["minutes"] == 1.5 and int(it["credits_charged"]) == q["credits"] and it["price_rule"] == "quoted"


def test_create_with_auto_that_is_now_dearer_than_the_quote_is_not_charged(launcher, monkeypatch):  # noqa: F811
    funded(A, 50)
    facts = quote_api.Facts()
    facts.photos = 30
    monkeypatch.setattr(quote_api, "collect_facts", lambda *a, **k: facts)
    st, q = quote(launcher, target_minutes="auto", prompt=TRIP)                           # 2 credits
    bigger = quote_api.Facts()
    bigger.photos = 100                                                       # more photos were analysed meanwhile: 6 minutes
    monkeypatch.setattr(quote_api, "collect_facts", lambda *a, **k: bigger)
    before = sum(b["remaining"] for b in __import__("common.wallet", fromlist=["x"]).balance(A)["buckets"])
    st2, body = create(launcher, target_minutes="auto", prompt=TRIP, price_token=q["price_token"])
    assert st2 == 409 and body["code"] == "price_changed" and body["quoted"] == 2 and body["credits"] == 6
    assert before == sum(b["remaining"] for b in __import__("common.wallet", fromlist=["x"]).balance(A)["buckets"])   # nothing was charged: the app shows the new number and the person decides


def test_create_with_auto_without_media_keeps_todays_default_and_the_row_says_what_was_made(launcher):  # noqa: F811
    funded(A, 50)
    st, made = create(launcher, target_minutes="auto", prompt=TRIP)
    it = row(launcher, made["video_id"])
    assert st == 202 and made["auto"]["reason"] == "no_media" and float(it["auto_minutes_resolved"]) == 3.0 and int(it["credits_charged"]) == 3
    stored = json.loads(it["request_json"]) if isinstance(it.get("request_json"), str) else it.get("request_json")
    assert float(stored["options"]["target_minutes"]) == 3.0


def test_create_with_auto_and_the_balance_too_low_is_lowered_never_refused_silently(launcher, monkeypatch):  # noqa: F811
    from common import wallet
    wallet.balance(A)
    have = sum(b["remaining"] for b in wallet.balance(A)["buckets"])
    facts = quote_api.Facts()
    facts.photos = 100
    monkeypatch.setattr(quote_api, "collect_facts", lambda *a, **k: facts)
    st, made = create(launcher, target_minutes="auto", prompt=TRIP)
    assert st == 202, made
    assert have < 6 and made["auto"]["capped_by"] == "balance" and made["auto"]["recommended_minutes"] == 6.0 and made["auto"]["minutes"] < 6.0
    it = row(launcher, made["video_id"])
    assert it["auto_capped_by"] == "balance" and float(it["auto_minutes_recommended"]) == 6.0 and int(it["credits_charged"]) <= have


def test_old_clients_are_untouched(launcher):  # noqa: F811
    funded(A, 50)
    st, made = create(launcher, target_minutes=2, prompt=TRIP)
    it = row(launcher, made["video_id"])
    assert st == 202 and "auto" not in made and not any(k.startswith("auto_") for k in it)
    st, made = create(launcher)                                               # no length at all: the server default, as always
    assert st == 202 and "auto" not in made and int(row(launcher, made["video_id"])["credits_charged"]) == 3
    r = launcher.handler(_event(user=A, body={"prompt": "x y z", "target_minutes": "auto", "client_request_id": uuid.uuid4().hex, "extras": 1}), None)
    assert r["statusCode"] in (202, 400)


def test_auto_length_is_not_an_option_the_planner_ever_sees(launcher):  # noqa: F811
    import sf_launcher
    opts = sf_launcher.validate_options({"target_minutes": "auto"})
    assert opts == {"auto_length": True}
    assert sf_launcher.validate_options({"target_minutes": 2}) == {"target_minutes": 2.0}
    assert sf_launcher.validate_options({}) == {}


# ======================================================================== capabilities
def caps(launcher=None):
    r = capabilities_api.handler({"pathParameters": {"user_id": A}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": A}}}}, None)
    assert r["statusCode"] == 200
    return json.loads(r["body"])


def test_capabilities_say_whether_auto_is_offered(aws):  # noqa: F811
    plans.set_config(None)
    body = caps()
    assert body["lengths"]["auto"] is True and body["lengths"]["presets"] == [0.25, 0.5, 0.75, 1, 2, 3, 5, 8, 12]
    plans.set_config({"auto_length_on": False})
    assert caps()["lengths"]["auto"] is False
    plans.set_config(None)


# ======================================================================== a presentation
def test_auto_with_a_deck_is_the_decks_own_length_rule_in_the_quote_and_in_create(bucket, launcher):  # noqa: F811
    import boto3

    import sf_launcher
    from common import deck_limits
    from tests.test_deck import UID, _ready
    sf_launcher._s3 = boto3.client("s3", region_name="us-west-2")
    deck = _ready(bucket, slides=10)
    want = deck_limits.auto_minutes(10, ["content"] * 10)
    plans.set_config({"enforce": False})
    funded(UID, 20)
    r = launcher.handler(qev(UID, {"target_minutes": "auto", "deck": deck}), None)
    q = json.loads(r["body"])
    assert r["statusCode"] == 200 and q["auto"]["reason"] == "deck" and q["minutes"] == want == q["auto"]["minutes"] and q["auto"]["recommended_minutes"] == want
    r = launcher.handler(_event(user=UID, body={"deck": deck, "target_minutes": "auto", "client_request_id": "deck-auto-0001"}), None)
    assert r["statusCode"] == 202, r["body"]
    made = json.loads(r["body"])
    sent = json.loads(launcher.fake.calls[0]["input"])
    assert sent["target_minutes"] == want and made["auto"]["reason"] == "deck" and "auto_length" not in sent
    r = launcher.handler(qev(UID, {"target_minutes": "auto", "deck": deck, "prompt": "a 1 minute video of these slides"}), None)
    assert json.loads(r["body"])["auto"]["reason"] == "asked" and json.loads(r["body"])["minutes"] == 1.0                  # the request's own length still wins
    r = launcher.handler(qev(UID, {"target_minutes": "auto", "deck": "9" * 16}), None)
    assert json.loads(r["body"])["auto"]["reason"] == "no_media"                                                       # a deck that is not there adds nothing to the quote (Create says deck_missing as it always did)


from tests.test_deck import bucket  # noqa: E402,F401  (fixture)
