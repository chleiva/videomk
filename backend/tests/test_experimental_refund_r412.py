"""R412 (docs/EXPERIMENTAL_REFUND_AUDIT_R412.md): the experimental refund names and checks the REAL experimental feature of the video.
Owner's case (3 Dec 2026): a video made from his own recording with the 'Talking head on black' template showed 'Cartoon is still experimental' on the Info sheet. Now the server reads the
list of experimental features the video really used (look, person cut-out, second voice, Soften skin) from the video's own record; no feature, no offer and a typed refusal even when a client
shows the button; the sheet text names the feature. Invented fixtures, fake AWS (moto), no model call, nothing is paid."""
import json
import time

import get_video
import list_videos  # noqa: F401  (imported so a broken signature fails here)
from common import experimental, experimental_refund as xr, plans, wallet
from tests.test_experimental_refund_r277 import (NOW, balance, bucket, held, knobs, post, put_buckets, record, video)  # noqa: F401  (knobs: the autouse fixture)
from tests.test_video_retry import USER, _item, env  # noqa: F401  (the fixture)

TALKING_HEAD = {"route": "recording", "source_id": "src1", "captions": "es"}   # the owner's template: his own recording, sketchboards beside him, nothing experimental in the route


def talking_head(env, charge, **extra):  # noqa: F811
    return video(env, charge=charge, look="real", edit_route=dict(TALKING_HEAD), **extra)


def single(env, vid, monkeypatch, loc=None):  # noqa: F811
    monkeypatch.setattr(get_video.boto3, "client", lambda *a, **k: type("S", (), {"generate_presigned_url": lambda self, *a, **k: "https://x"})())
    monkeypatch.setattr(get_video, "_bucket_region", lambda b: "us-west-2")
    ev = {"pathParameters": {"user_id": USER, "video_id": vid}, "headers": {"X-Locale": loc} if loc else {}, "requestContext": {"authorizer": {"claims": {"sub": USER}}}}
    return json.loads(get_video.handler(ev, None)["body"])


# ======================================================================== the owner's case
def test_a_talking_head_video_with_no_experimental_feature_is_not_offered_and_is_refused_with_a_typed_error(env, monkeypatch):  # noqa: F811
    vid = talking_head(env, put_buckets(env, USER, [("plan", 4, 3)]))
    out = single(env, vid, monkeypatch)
    assert "experimental" not in out and "experimental_refund" not in out                  # no tag, no button
    assert experimental.features_of_item(_item(env, vid)) == []
    code, body = post(env, vid)                                                            # a stale or hacked client taps anyway
    assert code == 409 and body["code"] == "not_experimental" and "Experimental" in body["message"]
    assert "Cartoon" not in body["message"] and balance(env) == 4 and record(env) is None
    assert post(env, vid, body={"action": "experimental_refund", "preview": True})[1]["code"] == "not_experimental"
    code_es, body_es = post(env, vid, locale="es")
    assert code_es == 409 and body_es["code"] == "not_experimental" and "Animado" not in body_es["message"]


def test_the_same_video_with_the_person_cutout_is_offered_and_the_sheet_names_the_cutout_not_cartoon(env, monkeypatch):  # noqa: F811
    vid = talking_head(env, put_buckets(env, USER, [("plan", 4, 3)]), edit_cutout_mode="person")
    out = single(env, vid, monkeypatch)
    o = out["experimental_refund"]
    assert out["experimental"] is True and o["state"] == "offer" and o["credits"] == 3 and o["features"] == ["cutout_person"] and o["names"] == "Person cut-out"
    assert o["body"] == "Person cut-out is still experimental. We will give you the credits for this video back, one time."
    assert o["confirm_body"].startswith("This is a one-time courtesy for the experimental features this video used: Person cut-out. Your video stays in your library, marked as refunded.")
    assert "Cartoon" not in json.dumps(o)
    es = single(env, vid, monkeypatch, loc="es")["experimental_refund"]
    assert es["names"] == "Recorte de la persona" and es["body"] == "Recorte de la persona todavía es experimental. Te devolvemos los créditos de este video, una sola vez."
    assert "Animado" not in json.dumps(es)
    code, body = post(env, vid)
    assert code == 200 and body["credits"] == 3 and body["features"] == ["cutout_person"]
    assert "Person cut-out" in body["message"] and "Cartoon" not in body["message"]


def test_the_key_cutout_is_not_experimental_by_default_but_person_is(env):  # noqa: F811
    assert experimental.features_of_item({"edit_cutout_mode": "key"}) == []
    assert experimental.features_of_item({"edit_cutout_mode": "person"}) == ["cutout_person"]
    plans.set_config({"experimental_refund_on": True, "experimental_cutouts": ["key", "person"]})
    assert experimental.features_of_item({"edit_cutout_mode": "key"}) == ["cutout_key"]
    assert experimental.names_text(["cutout_key", "cutout_person"], "en") == "Person cut-out"   # one name, not twice


def test_a_cutout_that_fell_back_to_the_plain_video_and_was_returned_is_not_a_feature_the_video_used(env):  # noqa: F811
    assert experimental.features_of_item({"edit_cutout_mode": "person", "edit_scenes_refunded": True}) == []
    assert experimental.features_of_item({"edit_route": {"dub": "es"}, "edit_dub_refunded": True}) == []


# ======================================================================== each feature
def test_a_cartoon_video_names_cartoon(env):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]))
    o = xr.of_item(_item(env, vid), loc="en")["experimental_refund"]
    assert o["features"] == ["cartoon"] and o["body"] == "Cartoon is still experimental. We will give you the credits for this video back, one time."
    code, body = post(env, vid)
    assert code == 200 and body["message"] == "Done. 2 credits are back in your balance. Thank you for trying Cartoon while we improve it."
    assert xr.of_item(_item(env, vid), loc="en")["experimental_refund"]["features"] == ["cartoon"]


def test_soften_skin_and_the_second_voice_are_named(env):  # noqa: F811
    soft = video(env, charge=put_buckets(env, USER, [("paid", 8, 2)]), look="real", edit_route={**TALKING_HEAD, "soften": True})
    assert xr.of_item(_item(env, soft), loc="en")["experimental_refund"]["body"] == "Soften skin is still experimental. We will give you the credits for this video back, one time."
    both = video(env, charge=put_buckets(env, "u9", [("paid", 8, 2)]), user="u9", look="real", edit_cutout_mode="person", edit_route={**TALKING_HEAD, "soften": True, "dub": "en"})
    o = xr.of_item(_item(env, both), loc="en")["experimental_refund"]
    assert o["features"] == ["cutout_person", "dub", "soften"] and o["names"] == "Person cut-out, Second voice and Soften skin"
    assert o["body"].startswith("Person cut-out, Second voice and Soften skin are still experimental.")
    es = xr.of_item(_item(env, both), loc="es")["experimental_refund"]
    assert es["names"] == "Recorte de la persona, Segunda voz y Suavizar piel" and "todavía son experimentales" in es["body"]
    plans.set_config({"experimental_refund_on": True, "dub_experimental": False})   # the owner took the label off the second voice
    assert experimental.features_of_item(_item(env, both)) == ["cutout_person", "soften"]


def test_the_label_follows_the_features(env):  # noqa: F811
    assert experimental.of_item({"edit_route": {"soften": True}}) == {"experimental": True}
    assert experimental.of_item({"look": {"applied": "real"}, "edit_route": dict(TALKING_HEAD)}) == {}
    assert experimental.of_item({}) == {} and experimental.features_of_item(None) == []


# ======================================================================== once only
def test_a_double_claim_refunds_once_and_a_concurrent_claim_from_a_stale_read_is_stopped_by_the_transaction(env, monkeypatch):  # noqa: F811
    charge = put_buckets(env, USER, [("paid", 20, 6)])
    a = video(env, charge=[{**charge[0], "n": 3}], edit_cutout_mode="person", look="real")
    b = video(env, charge=[{**charge[0], "n": 3}], edit_cutout_mode="person", look="real")
    first, second = post(env, a), post(env, a)
    assert first[0] == second[0] == 200 and first[1]["already"] is False and second[1]["already"] is True and balance(env) == 23
    real, seen = xr.record, []

    def stale(user, **kw):   # a second device read the account before the first one wrote
        seen.append(1)
        return None if len(seen) == 1 else real(user, **kw)
    monkeypatch.setattr(xr, "record", stale)
    code, body = post(env, b)
    assert code == 409 and body["code"] == "already_used" and balance(env) == 23 and record(env)["video_id"] == a
    assert "Cartoon" not in body["message"]
    assert record(env)["features"] == ["cutout_person"] and list(_item(env, a)["exp_refund_features"]) == ["cutout_person"]


def test_an_edit_after_the_refund_changes_nothing_and_the_revision_cannot_be_refunded_again(env):  # noqa: F811
    charge = put_buckets(env, USER, [("paid", 20, 6)])
    vid = video(env, charge=[{**charge[0], "n": 4}], edit_cutout_mode="person", look="real")
    assert post(env, vid)[0] == 200 and balance(env) == 24
    # a paid revision (fix a word, R406) re-renders: new render time, new revision, an extra charge of its own; the original charge and the refund mark stay
    env.ddb.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET last_rendered_at = :t, #r = :r, edit_paid_rev = :r", ExpressionAttributeNames={"#r": "rev"}, ExpressionAttributeValues={":t": NOW, ":r": 2})
    again = post(env, vid)
    assert again[0] == 200 and again[1]["already"] is True and again[1]["credits"] == 4 and balance(env) == 24
    out = xr.of_item(_item(env, vid))["experimental_refund"]
    assert out["state"] == "refunded" and out["credits"] == 4 and out["features"] == ["cutout_person"]   # the sheet shows a fact, never a second offer
    other = video(env, charge=[{**charge[0], "n": 2}], edit_cutout_mode="person", look="real")
    assert post(env, other)[1]["code"] == "already_used" and balance(env) == 24


def test_a_charge_already_given_back_as_goodwill_is_not_given_back_again_by_the_failure_path(env):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 10, 4)]), edit_cutout_mode="person", look="real")
    assert post(env, vid)[0] == 200 and balance(env) == 14
    assert wallet.refund_video(_item(env, vid)) == 0 and balance(env) == 14        # a later failure of the same video would have returned the same charge twice
    assert "refunded" not in _item(env, vid)


def test_a_failure_refund_that_came_first_leaves_nothing_for_the_goodwill_refund(env):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 10, 4)]), edit_cutout_mode="person", look="real")
    assert wallet.refund_video(_item(env, vid)) == 4 and balance(env) == 14
    code, body = post(env, vid)
    assert code == 409 and body["code"] == "nothing_to_return" and balance(env) == 14


# ======================================================================== amounts and accounts
def test_the_amount_is_exactly_what_the_video_was_charged_in_the_ledger_unit_and_from_the_same_buckets(env):  # noqa: F811
    plans.set_config({"experimental_refund_on": True, "credit_scale": 10})
    charge = put_buckets(env, USER, [("plan", 40, 20), ("paid", 100, 10)])           # the ledger unit at scale 10: the video took 30 units
    vid = video(env, charge=charge, edit_cutout_mode="person", look="real")
    assert xr.of_item(_item(env, vid))["experimental_refund"]["credits"] == 30       # what the sheet says: the charge, not a recomputed price
    code, body = post(env, vid)
    assert code == 200 and body["credits"] == 30 and int(record(env)["credits"]) == 30 and int(_item(env, vid)["exp_refund_credits"]) == 30
    h = held(env)
    assert h[[k for k in h if k.startswith("plan")][0]] == 60 and h["paid:main"] == 110   # each part home: 20 and 10


def test_welcome_and_weekly_free_credits_go_back_to_the_free_bucket_they_came_from(env):  # noqa: F811
    charge = put_buckets(env, USER, [("welcome", 1, 3)])
    vid = video(env, charge=charge, edit_cutout_mode="person", look="real")
    before = balance(env)
    assert post(env, vid)[0] == 200 and balance(env) == before + 3
    h = held(env)
    assert [v for k, v in h.items() if k.startswith("welcome")] == [4] and not [k for k in h if k.startswith("refund")]   # never above what was granted


def test_an_unlimited_or_tester_account_charged_nothing_gets_no_offer_and_a_typed_refusal(env, monkeypatch):  # noqa: F811
    vid = video(env, charge=[], edit_cutout_mode="person", look="real")
    assert "experimental_refund" not in single(env, vid, monkeypatch)
    code, body = post(env, vid)
    assert code == 409 and body["code"] == "nothing_to_return" and record(env) is None
    assert post(env, vid, body={"action": "experimental_refund", "preview": True})[1]["code"] == "nothing_to_return"


def test_the_knob_off_is_unchanged_nothing_offered_and_a_polite_refusal(env, monkeypatch):  # noqa: F811
    plans.set_config({"experimental_refund_on": False})
    vid = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]), edit_cutout_mode="person", look="real")
    assert "experimental_refund" not in single(env, vid, monkeypatch)
    assert post(env, vid)[1]["code"] == "experimental_refund_off"


def test_a_retry_is_a_new_charge_and_the_old_goodwill_mark_does_not_block_its_failure_refund(env):  # noqa: F811
    import video_retry
    vid = video(env, charge=put_buckets(env, USER, [("paid", 10, 4)]), edit_cutout_mode="person", look="real")
    assert post(env, vid)[0] == 200
    item = _item(env, vid)
    video_retry._clear_attempt(vid, item, [{"sk": item["charge"] and json.loads(item["charge"])[0]["sk"], "n": 4}], 4, "2026-12-03", None, {})
    row = _item(env, vid)
    assert "exp_refund_at" not in row and "exp_refund_features" not in row
    assert record(env)["video_id"] == vid                                           # the account's once-only record still stands
    assert wallet.refund_video(row) == 4                                            # the new attempt, if it fails, is returned like any other
