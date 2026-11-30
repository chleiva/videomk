"""R248 (docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md): POST /users/{user_id}/videos/quote and Create charging through the same function. Auth, own attachments only (another person's id is
simply not found), the plan's limits reported as `issues`, not enough credits, the price token (valid, tampered, expired, another account's, knob drift, changed request), v1 parity with the
charge of today for a matrix of lengths and resolutions, a released app's Create (no token) untouched, retry, late cancel, capabilities. moto, fixtures, no model, no network, USD 0."""
import json
import time
import types
import uuid
from decimal import Decimal

import pytest

import capabilities_api
import quote_api
import video_retry
from common import deletion, plans, pricing, usage, vidup as V, wallet
from tests.test_hardening import _event, launcher  # noqa: F401  (launcher is a fixture)
from tests.test_media_library import A, B
from tests.test_media_videos import make_clip, venv  # noqa: F401  (fixture)
from tests.test_plans import give_plan, plans_on  # noqa: F401  (fixture)
from tests.test_video_cancel_delete import _cancel, _video, stops  # noqa: F401  (fixtures)
from tests.test_video_retry import env  # noqa: F401  (fixture)

PROMPT = "A short explainer about how black holes form"
QUOTE = "/users/{user_id}/videos/quote"


@pytest.fixture(autouse=True)
def key_and_config(monkeypatch):
    deletion.set_key(b"k" * 32)
    monkeypatch.setenv("DUPLICATE_WINDOW_S", "0")
    monkeypatch.setenv("READY_RESOLUTIONS", "720p,1080p,2160p")
    plans.set_config(None)
    yield
    plans.set_config(None)
    deletion.set_key(None)


def qev(user=A, body=None, path_user=None, authed=True):
    return {"resource": QUOTE, "httpMethod": "POST", "pathParameters": {"user_id": path_user or user}, "headers": {}, "body": json.dumps(body if body is not None else {}),
            "requestContext": {"authorizer": {"claims": {"sub": user}}} if authed else {}}


def quote(launcher, user=A, **body):  # noqa: F811
    r = launcher.handler(qev(user, body), None)
    return r["statusCode"], json.loads(r["body"])


def create(launcher, user=A, **body):  # noqa: F811
    r = launcher.handler(_event(user=user, body={"prompt": PROMPT, "client_request_id": uuid.uuid4().hex, **body}), None)
    return r["statusCode"], json.loads(r["body"])


def row(launcher, vid):  # noqa: F811
    return launcher._dynamodb.Table("Videos").get_item(Key={"video_id": vid})["Item"]


def funded(user=A, credits=1000):
    wallet.balance(user)
    wallet.give_credits(user, credits)
    return sum(b["remaining"] for b in wallet.balance(user)["buckets"])


def long_clip(user, seed, source_s=1800.0):
    cid = make_clip(user, seed=seed)
    V.update_record(user, cid, {"source_duration": source_s})
    return cid


# ======================================================================== the route
def test_the_quote_needs_a_signed_in_caller_and_their_own_path(launcher):  # noqa: F811
    assert launcher.handler(qev(authed=False), None)["statusCode"] == 401
    assert launcher.handler(qev(A, path_user=B), None)["statusCode"] == 403
    bad = launcher.handler({**qev(), "body": "{not json"}, None)
    assert bad["statusCode"] == 400
    assert quote(launcher, target_minutes=99)[0] == 400 and quote(launcher, resolution="8k")[0] == 400 and quote(launcher, declared={"photos": -1})[0] == 400   # the validation Create has


def test_a_v1_quote_is_todays_number_plus_the_context(launcher):  # noqa: F811
    funded(A, 4)
    st, q = quote(launcher, target_minutes=2, resolution="2160p", style="whiteboard")
    assert st == 200 and q["credits"] == 6 and q["model"] == "v1" and q["credit_scale"] == 1 and q["minutes"] == 2 and q["resolution"] == "2160p"
    assert q["balance"] == 9 and q["enough"] is True and q["unlimited"] is False                     # 5 welcome + 4 given
    assert q["credits_parts"] == [{"kind": "video", "credits": 6.0}] and q["breakdown"]["multiplier"] == 3
    assert 0 < q["eta_seconds"]["low"] < q["eta_seconds"]["high"] and q["eta_model"]["upload"] == "excluded"
    assert q["capacity"] == {"fits_all": True, "photos_fit": 0, "clips_fit": 0, "would_leave_out": 0, "suggested_minutes": None, "plan_cap": 500, "limited_by": None}   # R254: the last two are additive
    assert q["limits"]["max_total"] == 500 and q["allowed"] is True and q["issues"] == [] and q["attachments"] == {"photos": 0, "videos": 0, "sources": 0}
    assert q["price_token"].startswith("q1.") and q["price_token_expires_at"].endswith("Z")
    assert quote(launcher)[1]["minutes"] == 3 and quote(launcher)[1]["credits"] == 3                    # no length: the server default, as Create


def test_a_v1_quote_equals_what_create_charges_for_a_matrix_of_lengths_and_resolutions(launcher):  # noqa: F811
    funded(A, 5000)
    for minutes in (0.25, 0.5, 1, 1.01, 2, 2.5, 3, 5, 12):
        for res in (None, "720p", "1080p", "2160p"):
            body = {"target_minutes": minutes, **({"resolution": res} if res else {})}
            st, q = quote(launcher, **body)
            assert st == 200
            before = wallet.balance(A)["balance"]
            st2, made = create(launcher, **body, price_token=q["price_token"])
            assert st2 == 202, made
            assert before - wallet.balance(A)["balance"] == q["credits"] == int(row(launcher, made["video_id"])["credits_charged"]) == wallet.credits_for_minutes(minutes, res)
            old = create(launcher, **body)   # a released app: no token, the same number
            assert before - q["credits"] - wallet.balance(A)["balance"] == q["credits"] and old[0] == 202


def test_a_released_app_without_a_token_in_v1_changes_nothing_on_the_row_and_reads_no_record(launcher, venv, monkeypatch):  # noqa: F811
    funded(A, 10)
    monkeypatch.setattr(quote_api, "collect_facts", lambda *a, **k: (_ for _ in ()).throw(AssertionError("v1 must not read the attachments' records")))
    cid = make_clip(A, seed="old")
    st, made = create(launcher, target_minutes=1, video_assets=[cid])
    assert st == 202
    it = row(launcher, made["video_id"])
    assert int(it["credits_charged"]) == 1
    assert not ({"pricing_model", "credit_scale", "net_credit_usd", "quoted_credits", "price_rule", "price_parts"} & set(it))
    assert float(it["est_extra_usd"]) == pytest.approx(1 * 0.00114) and int(it["n_attach"]) == 1       # the alarm's room for what is attached: the only addition


# ======================================================================== v2: sources and attachments
def test_a_v2_quote_prices_sources_and_attachments_and_create_charges_the_quote(launcher, venv):  # noqa: F811
    plans.set_config({"pricing_model": "v2", "credit_scale": 10})
    funded(A, 500)
    c1, c2 = long_clip(A, "s1"), long_clip(A, "s2", 600.0)
    st, q = quote(launcher, target_minutes=3, video_assets=[c1, c2], declared={"photos": 30, "videos": [15, 15]})
    assert st == 200 and q["model"] == "v2" and q["credit_scale"] == 10
    # 3 minutes = 30; sources 30 min + 10 min = 40; attachments: 2 clips + 30 photos + 2 declared videos = 34 -> 14 billed -> 2
    assert q["credits"] == 30 + 40 + 2 and [p["kind"] for p in q["credits_parts"]] == ["video", "long_sources", "attachments"]
    assert q["attachments"] == {"photos": 30, "videos": 4, "sources": 2}
    # Create sees the same facts without the declared ones (not uploaded): the price it computes is lower, never higher than quoted
    st2, made = create(launcher, target_minutes=3, video_assets=[c1, c2], price_token=q["price_token"])
    assert st2 == 202, made
    it = row(launcher, made["video_id"])
    assert int(it["credits_charged"]) == 30 + 40 + 0 and it["pricing_model"] == "v2" and int(it["credit_scale"]) == 10 and int(it["quoted_credits"]) == 72 and it["price_rule"] == "changed_lower"
    assert it["price_parts"] == "video=30.0,long_sources=40.0" and float(it["est_extra_usd"]) > 0.34 and float(it["net_credit_usd"]) == pytest.approx(0.236)


def test_the_same_facts_are_charged_exactly_the_quote_and_a_knob_raised_since_cannot_raise_it(launcher, venv):  # noqa: F811
    plans.set_config({"pricing_model": "v2", "credit_scale": 10})
    funded(A, 500)
    c1 = long_clip(A, "k1")
    st, q = quote(launcher, target_minutes=3, video_assets=[c1])
    assert q["credits"] == 30 + 30
    plans.set_config({"pricing_model": "v2", "credit_scale": 10, "source_minute_credits": 2.0})   # the lead raises the price after the person looked
    before = wallet.balance(A)["balance"]
    st2, made = create(launcher, target_minutes=3, video_assets=[c1], price_token=q["price_token"])
    assert st2 == 202 and before - wallet.balance(A)["balance"] == 60 and row(launcher, made["video_id"])["price_rule"] == "quoted"
    st3, nowp = quote(launcher, target_minutes=3, video_assets=[c1])
    assert nowp["credits"] == 30 + 60                                                                 # a new quote shows the new price
    before = wallet.balance(A)["balance"]
    assert create(launcher, target_minutes=3, video_assets=[c1])[0] == 202 and before - wallet.balance(A)["balance"] == 90   # a caller with no token pays the price now


def test_a_request_changed_after_the_quote_is_refused_when_dearer_and_charged_lower_when_cheaper(launcher, venv):  # noqa: F811
    plans.set_config({"pricing_model": "v2", "credit_scale": 10})
    funded(A, 500)
    c1, c2 = long_clip(A, "c1"), long_clip(A, "c2")
    q1 = quote(launcher, target_minutes=3, video_assets=[c1])[1]
    before = wallet.balance(A)["balance"]
    st, body = create(launcher, target_minutes=3, video_assets=[c1, c2], price_token=q1["price_token"])   # a second long source was added
    assert st == 409 and body["code"] == "price_changed" and body["credits"] == 30 + 60 and body["quoted"] == 60 and body["reason"] == "changed"
    assert wallet.balance(A)["balance"] == before and launcher.fake.calls == []                          # nothing charged, nothing started
    q2 = quote(launcher, target_minutes=3, video_assets=[c1, c2])[1]
    st, body = create(launcher, target_minutes=2, video_assets=[c1, c2], price_token=q2["price_token"])   # shorter than quoted: cheaper
    assert st == 202 and before - wallet.balance(A)["balance"] == 20 + 60 and body["video_id"]


def test_a_tampered_foreign_malformed_or_expired_token_never_charges_more_than_it_may(launcher, venv, monkeypatch):  # noqa: F811
    funded(A, 100)
    funded(B, 100)
    q = quote(launcher, target_minutes=2)[1]
    tok = q["price_token"]
    before = wallet.balance(A)["balance"]
    flip = tok[:-1] + ("0" if tok[-1] != "0" else "1")
    for bad in (flip, "q1.AAAA.BBBB", "nonsense", quote(launcher, B, target_minutes=2)[1]["price_token"]):
        st, body = create(launcher, target_minutes=2, price_token=bad)
        assert st == 409 and body["code"] == "price_changed" and body["reason"] == "token_invalid" and body["quoted"] is None and body["credits"] == 2, bad
    assert wallet.balance(A)["balance"] == before and launcher.fake.calls == []
    T = time.time()
    monkeypatch.setattr(pricing, "time", types.SimpleNamespace(time=lambda: T + 5000))                   # ten minutes have long passed
    st, body = create(launcher, target_minutes=2, price_token=tok)
    assert st == 202 and before - wallet.balance(A)["balance"] == 2 and row(launcher, body["video_id"])["price_rule"] == "changed_lower"   # same price: the stale quote only caps it
    plans.set_config({"credit_scale": 10})                                                               # a flip happened meanwhile: the price is 20 now, the stale quote said 2
    st, body = create(launcher, target_minutes=2, price_token=tok)
    assert st == 409 and body["credits"] == 20 and body["quoted"] == 2 and body["reason"] == "expired"


def test_a_v2_create_without_a_token_charges_the_price_now_and_records_how(launcher, venv):  # noqa: F811
    plans.set_config({"pricing_model": "v2", "credit_scale": 10})
    funded(A, 500)
    c1 = long_clip(A, "n1", 3600.0)
    st, made = create(launcher, target_minutes=1, video_assets=[c1])
    assert st == 202 and int(row(launcher, made["video_id"])["credits_charged"]) == 10 + 60 and "quoted_credits" not in row(launcher, made["video_id"])


def test_a_price_over_the_ceiling_is_refused_by_the_quote(launcher, venv):  # noqa: F811
    plans.set_config({"pricing_model": "v2", "credit_scale": 10, "quote_max_credits": 100})
    st, q = quote(launcher, target_minutes=12, declared={"videos": [4 * 3600]})
    assert st == 400 and q["code"] == "quote_too_big" and q["max_credits"] == 100.0 and "more than one video can hold" in q["message"]


# ======================================================================== own attachments only
def test_another_persons_ids_are_simply_not_found(launcher, venv):  # noqa: F811
    from common import library as lib
    theirs = make_clip(B, seed="theirs")
    mine = make_clip(A, seed="mine")
    lib.table().put_item(Item={"user_id": B, "sk": "m#" + "ab" * 8, "st": "ready", "kind": "video", "dur": Decimal("90"), "w": 1920, "h": 1080})
    lib.table().put_item(Item={"user_id": A, "sk": "m#" + "cd" * 8, "st": "ready", "kind": "video", "dur": Decimal("90"), "w": 1920, "h": 1080})
    lib.table().put_item(Item={"user_id": A, "sk": "m#" + "ef" * 8, "st": "ready", "kind": "photo", "w": 100, "h": 100})
    assert quote(launcher, video_assets=[mine], library_media=["cdcdcdcdcdcdcdcd", "efefefefefefefef"])[0] == 200
    miss = quote(launcher, video_assets=[theirs])
    nothing = quote(launcher, video_assets=["0" * 32])
    assert miss[0] == nothing[0] == 404 and miss[1] == {**nothing[1], "ids": [theirs]} and miss[1]["code"] == "attachment_not_found"       # another account's id looks exactly like a missing one
    assert quote(launcher, library_media=["abababababababab"])[0] == 404
    st, q = quote(launcher, video_assets=[mine], library_media=["cdcdcdcdcdcdcdcd", "efefefefefefefef"], target_minutes=1)
    assert q["attachments"] == {"photos": 1, "videos": 2, "sources": 1}                                  # the library video of 90 s is a source; the clip of 4 s and the photo are attachments


def test_a_clip_that_is_not_ready_is_counted_and_named(launcher, venv):  # noqa: F811
    V.put_record(A, "f" * 32, {"status": V.ANALYSING, "duration": 4.0, "source_duration": 4.0})
    st, q = quote(launcher, video_assets=["f" * 32])
    assert st == 200 and q["attachments"]["not_ready"] == ["f" * 32] and q["attachments"]["videos"] == 1


# ======================================================================== limits and money
def test_the_plans_limits_are_reported_as_issues_with_the_price_still_shown(launcher, plans_on):  # noqa: F811
    funded(A, 3)
    st, q = quote(launcher, resolution="2160p", target_minutes=0.5, declared={"photos": 60})
    assert st == 200 and q["allowed"] is False and q["credits"] == 3
    assert [i["code"] for i in q["issues"]][0] == "plan_resolution" and q["issues"][0]["requires_plan"] == "max"
    st, q = quote(launcher, declared={"photos": 60}, target_minutes=0.5)
    assert q["issues"][0]["code"] == "plan_photos" and q["limits"]["max_total"] == 30 and q["limits"]["plan"] == "free"
    st, q = quote(launcher, target_minutes=3)                                                            # Free's longest is 30 s
    assert q["issues"][0]["code"] == "plan_length" and q["limits"]["max_seconds"] == 30
    give_plan(A, "max", now=time.time())
    st, q = quote(launcher, resolution="2160p", target_minutes=12, declared={"photos": 400})
    assert st == 200 and q["allowed"] is True and q["limits"]["max_total"] == 500 and q["limits"]["plan"] == "max" and "2160p" in q["limits"]["resolutions"]


def test_more_than_the_technical_total_is_a_400_with_the_number(launcher, venv):  # noqa: F811
    st, q = quote(launcher, media=[f"{i:016x}" for i in range(501)])
    assert st == 400 and "500" in q["message"]
    st, q = quote(launcher, declared={"photos": 400, "videos": [10] * 101})
    assert st == 400


def test_not_enough_credits_and_unlimited_accounts(launcher, venv):  # noqa: F811
    st, q = quote(launcher, target_minutes=12)
    assert q["credits"] == 12 and q["balance"] == 0 and q["enough"] is False                             # a quote grants nothing: a person never seen has no credits yet
    funded(A, 1)
    assert quote(launcher, target_minutes=12)[1]["enough"] is False and quote(launcher, target_minutes=3)[1]["enough"] is True
    wallet.set_unlimited(B)
    st, q = quote(launcher, B, target_minutes=12)
    assert q["unlimited"] is True and q["enough"] is True


def test_the_quote_still_answers_while_new_videos_are_paused(launcher, venv):  # noqa: F811
    from common import ops_switches
    ops_switches.set_state({ops_switches.NEW_VIDEOS: True})
    try:
        assert quote(launcher, target_minutes=1)[0] == 200
        assert launcher.handler(_event(user=A), None)["statusCode"] == 503
    finally:
        ops_switches.set_state(None)


# ======================================================================== retry, late cancel, capabilities
def test_a_retry_charges_what_the_row_paid_under_v2_and_the_length_under_v1():
    v1 = {"credits_charged": 2}
    assert quote_api.retry_credits(v1, 2.0, "1080p") == 2 and quote_api.retry_credits(v1, 2.0, "2160p") == 6
    v2 = {"pricing_model": "v2", "credits_charged": 72, "credit_scale": 10}
    plans.set_config({"credit_scale": 10})
    assert quote_api.retry_credits(v2, 3.0, None) == 72
    plans.set_config({"credit_scale": 1})
    assert quote_api.retry_credits(v2, 3.0, None) == 7                                                   # a reverse migration in between: in today's unit, never more than it paid
    assert quote_api.retry_credits({"pricing_model": "v1", "credits_charged": 5}, 1.0, None) == 1


def test_a_late_cancel_refunds_in_full_while_the_policy_is_off_which_is_the_default(env, stops):  # noqa: F811
    vid = _video(env, credits=4, c_render=Decimal("0.05"))
    assert wallet.balance("u1")["balance"] == 1
    r = _cancel(env, vid)
    assert json.loads(r["body"])["refunded"] == 4 and "kept" not in json.loads(r["body"]) and wallet.balance("u1")["balance"] == 5


def test_a_late_cancel_after_the_free_ones_keeps_back_the_sunk_share(env, stops):  # noqa: F811
    plans.set_config({"late_cancel_policy": True, "late_cancel_free_per_day": 1, "late_cancel_keep_share": 0.5})
    wallet.balance("u1")
    wallet.give_credits("u1", 20)
    first = _video(env, credits=2, c_render=Decimal("0.05"))
    second = _video(env, credits=4, c_render=Decimal("0.05"))
    early = _video(env, credits=1)                                                                       # the render has not started: always in full
    assert json.loads(_cancel(env, first)["body"])["refunded"] == 2                                      # the day's free late cancel
    body = json.loads(_cancel(env, second)["body"])
    assert body["refunded"] == 2 and body["kept"] == 2 and int(env.ddb.Table("Videos").get_item(Key={"video_id": second})["Item"]["kept_credits"]) == 2
    body = json.loads(_cancel(env, early)["body"])
    assert body["refunded"] == 1 and "kept" not in body
    assert wallet.balance("u1")["balance"] == 25 - 2                                                     # welcome 5 + 20 given, 2 kept
    again = json.loads(_cancel(env, second)["body"])
    assert again["refunded"] == 0                                                                        # a second tap refunds nothing more


def test_the_late_cancel_rule_is_off_by_default_counts_per_account_and_fails_open(env, monkeypatch):  # noqa: F811
    item = {"video_id": "v", "credits_charged": 10, "c_render": Decimal("1")}
    assert video_retry.late_cancel_keep("u1", item, plans.clean_config({})) == 0
    on = plans.clean_config({"late_cancel_policy": True, "late_cancel_free_per_day": 0, "late_cancel_keep_share": 0.3})
    assert video_retry.late_cancel_keep("u1", item, on) == 3 and video_retry.late_cancel_keep("u1", {**item, "c_render": 0}, on) == 0     # before the render: nothing kept
    assert video_retry.late_cancel_keep("u1", {**item, "credits_charged": 0}, on) == 0
    monkeypatch.setattr(usage, "consume", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("table down")))
    assert video_retry.late_cancel_keep("u1", item, on) == 0                                             # a counter failure never costs the person


def test_capabilities_say_the_quote_exists_and_what_the_app_must_not_compute(monkeypatch):
    def caps():
        ev = {"pathParameters": {"user_id": A}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": A}}}}
        return json.loads(capabilities_api.handler(ev, None)["body"])
    body = caps()
    listed = body["pricing"].pop("list")   # R262: the public price list rides along; inactive while the model is v1 (tests/test_price_lines_r262.py)
    assert listed["active"] is False and body["usage"] is False
    assert body["quote"] is True and body["pricing"] == {"model": "v1", "credit_scale": 1, "quote_required": False, "quote_path": "videos/quote", "token_ttl_s": 600, "show": "credits"}
    plans.set_config({"pricing_model": "v2", "credit_scale": 10, "quote_token_ttl_s": 120})
    body = caps()
    assert body["pricing"]["model"] == "v2" and body["pricing"]["quote_required"] is True and body["pricing"]["credit_scale"] == 10 and body["pricing"]["token_ttl_s"] == 120 and body["pricing"]["list"]["active"] is True and body["pricing"]["list"]["credit_scale"] == 10


def test_a_quote_without_the_server_key_still_answers_and_create_charges_the_price_now(launcher, venv, monkeypatch):  # noqa: F811
    funded(A, 10)
    monkeypatch.setattr(deletion, "_KEY", None)
    monkeypatch.setenv("DELETION_KEY_SECRET", "")
    st, q = quote(launcher, target_minutes=2)
    assert st == 200 and q["credits"] == 2 and q["price_token"] is None and q["price_token_expires_at"] is None
    assert create(launcher, target_minutes=2)[0] == 202
