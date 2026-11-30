"""The Apple edge (R282): the App Store Server Notifications V2 receiver (a bad, foreign or wrong-environment notification is refused or dropped and NOTHING is queued) and the App Store Server API client on a
fake transport (bearer token, verified answers, error mapping). REAL signatures from a test CA; no network, no Apple key (the API key is made here)."""
import base64
import json

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

import pay_apple_hook
from common import pay_apple, pay_apple_jws
from common.pay_stripe import PayError
from tests.pay_apple_ca import TestCA
from tests.pay_fakes import APPLE_APP_ID, APPLE_BUNDLE, APPLE_MAX_M, APPLE_PRO_M, apple_renewal, apple_tx

NOW = 1_800_000_060
USER = "11111111-aaaa-bbbb-cccc-222222222222"
SECRETS = {"issuer_id": "issuer-1", "key_id": "KEY1234567", "bundle_id": APPLE_BUNDLE, "app_apple_id": APPLE_APP_ID}


@pytest.fixture(scope="module")
def ca():
    return TestCA()


@pytest.fixture
def hook(monkeypatch, ca):
    class Q:
        def __init__(self):
            self.sent = []

        def send_message(self, **kw):
            if getattr(self, "fail", False):
                raise RuntimeError("sqs down")
            self.sent.append(kw)
    q = Q()
    dec = pay_apple.Decoder(pay_apple_jws.JwsVerifier([ca.root_der], clock=lambda: NOW), SECRETS)
    monkeypatch.setenv("APPLE_ENVIRONMENT", "Sandbox")
    monkeypatch.setenv("EVENT_QUEUE_URL", "https://sqs.example/q.fifo")
    monkeypatch.setattr(pay_apple, "load_secrets", lambda name=None: SECRETS)
    monkeypatch.setattr(pay_apple_hook, "_sqs", q)
    monkeypatch.setattr(pay_apple_hook, "_decoder", dec)
    q.ca = ca
    return q


def signed_note(ca, ntype="DID_RENEW", subtype=None, *, tx=None, renewal=None, env="Sandbox", app_id=APPLE_APP_ID, bundle=APPLE_BUNDLE, uuid="11111111-0000-0000-0000-000000000001", data=True, tamper_tx=False):
    d = {"environment": env, "bundleId": bundle, "bundleVersion": "1"}
    if app_id is not None:
        d["appAppleId"] = app_id
    tx = tx if tx is not None else apple_tx(token=USER, env=env)
    renewal = renewal if renewal is not None else apple_renewal(env=env)
    d["signedTransactionInfo"] = ca.sign(tx, tamper={"productId": APPLE_MAX_M} if tamper_tx else None)
    d["signedRenewalInfo"] = ca.sign(renewal)
    p = {"notificationType": ntype, "notificationUUID": uuid, "version": "2.0", "signedDate": (NOW - 5) * 1000}
    if subtype:
        p["subtype"] = subtype
    if data:
        p["data"] = d
    return ca.sign(p)


def post(body, *, raw=False, b64=False):
    text = body if raw else json.dumps(body)
    ev = {"body": base64.b64encode(text.encode()).decode() if b64 else text, "isBase64Encoded": b64, "headers": {}}
    r = pay_apple_hook.handler(ev, None)
    return r["statusCode"], json.loads(r["body"])


def test_a_good_notification_is_queued_with_the_subscription_as_group_and_the_uuid_as_dedup(hook, ca):
    status, b = post({"signedPayload": signed_note(ca, "SUBSCRIBED", "INITIAL_BUY")})
    assert status == 200 and b == {"received": True} and len(hook.sent) == 1
    m = hook.sent[0]
    assert m["MessageGroupId"] == "a_s_1000000000000001" and m["MessageDeduplicationId"] == "a-11111111-0000-0000-0000-000000000001" and m["QueueUrl"] == "https://sqs.example/q.fifo"
    body = json.loads(m["MessageBody"])
    n = body["notification"]
    assert body["channel"] == "apple" and body["message_id"] == "11111111-0000-0000-0000-000000000001" and n["notificationType"] == "SUBSCRIBED" and n["subtype"] == "INITIAL_BUY"
    assert n["data"]["transaction"]["productId"] == APPLE_PRO_M and n["data"]["renewal"]["autoRenewStatus"] == 1 and "signedTransactionInfo" not in n["data"]


def test_a_base64_body_works_too_and_a_test_notification_without_data_is_queued(hook, ca):
    assert post({"signedPayload": signed_note(ca, "TEST", data=False)}, b64=True)[0] == 200
    assert json.loads(hook.sent[0]["MessageBody"])["notification"]["notificationType"] == "TEST" and hook.sent[0]["MessageGroupId"] == "11111111-0000-0000-0000-000000000001"


def test_a_tampered_notification_or_a_tampered_inner_transaction_is_refused_and_nothing_is_queued(hook, ca):
    good = signed_note(ca)
    h, p, s = good.split(".")
    evil = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
    evil["notificationType"] = "REFUND"
    evil_p = base64.urlsafe_b64encode(json.dumps(evil).encode()).rstrip(b"=").decode()
    assert post({"signedPayload": f"{h}.{evil_p}.{s}"})[0] == 401
    assert post({"signedPayload": signed_note(ca, tamper_tx=True)})[0] == 401                # the outer is genuine, the signed transaction inside was edited
    assert post({"signedPayload": TestCA("Attacker").sign({"notificationType": "REFUND", "notificationUUID": "x", "data": {}})})[0] == 401
    assert hook.sent == []


@pytest.mark.parametrize("bad", ["", "{}", "[]", "not json", '{"signedPayload": 5}', '{"signedPayload": null}'])
def test_a_body_that_is_not_a_signed_payload_is_a_400(hook, bad):
    assert post(bad, raw=True)[0] == 400 and hook.sent == []


def test_a_garbage_signed_payload_is_a_401(hook):
    assert post({"signedPayload": "a.b.c"})[0] == 401 and post({"signedPayload": "nonsense"})[0] == 401 and hook.sent == []


def test_a_notification_that_apple_signed_but_is_not_ours_is_acknowledged_and_dropped(hook, ca):
    for kw in ({"bundle": "com.someone.else", "tx": apple_tx(bundle="com.someone.else", token=USER)}, {"env": "Production"}, {"env": "Xcode"}, {"app_id": "999"}):
        status, b = post({"signedPayload": signed_note(ca, **kw)})
        assert status == 200 and b["ignored"] in ("other_bundle", "wrong_environment", "other_app"), kw
    assert hook.sent == []


def test_a_production_notification_must_carry_our_app_apple_id(hook, ca, monkeypatch):
    monkeypatch.setenv("APPLE_ENVIRONMENT", "Production")
    assert post({"signedPayload": signed_note(ca, env="Production", app_id=None)})[1].get("ignored") == "other_app"
    assert post({"signedPayload": signed_note(ca, env="Production")})[0] == 200 and len(hook.sent) == 1
    assert post({"signedPayload": signed_note(ca, env="Sandbox", uuid="s1")})[1].get("ignored") == "wrong_environment"   # the sandbox URL points at QA: a Sandbox one at prod is dropped
    assert len(hook.sent) == 1


def test_the_inner_environment_must_match_the_outer(hook, ca):
    p = signed_note(ca, tx=apple_tx(token=USER, env="Production"))
    status, b = post({"signedPayload": p})   # a Production transaction under a Sandbox envelope is not ours either way
    assert status == 200 and b["ignored"] == "wrong_environment" and hook.sent == []


def test_if_the_secret_cannot_be_read_or_the_queue_is_down_apple_is_told_to_retry(hook, ca, monkeypatch):
    assert post({"signedPayload": signed_note(ca)})[0] == 200
    hook.fail = True
    assert post({"signedPayload": signed_note(ca, uuid="u2")})[0] == 500
    monkeypatch.setattr(pay_apple, "load_secrets", lambda name=None: (_ for _ in ()).throw(RuntimeError("no secret")))
    monkeypatch.setattr(pay_apple_hook, "_decoder", None)
    assert post({"signedPayload": signed_note(ca, uuid="u3")})[0] == 500


# ----------------------------------------------------------------------------- the App Store Server API client
@pytest.fixture
def key_pem():
    return ec.generate_private_key(ec.SECP256R1()).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()


class T:
    def __init__(self, status=200, body=None):
        self.status, self.body, self.calls = status, body, []

    def request(self, method, url, *, headers=None, data=None):
        self.calls.append((method, url, headers or {}))
        return self.status, self.body


def api_body(ca, *, otid="1000000000000001", status=1, tx=None, renewal=None, env="Sandbox", bundle=APPLE_BUNDLE, group=True):
    tx = tx or apple_tx(otid=otid, token=USER, env=env)
    last = {"originalTransactionId": otid, "status": status, "signedTransactionInfo": ca.sign(tx), "signedRenewalInfo": ca.sign(renewal or apple_renewal(otid=otid, env=env))}
    return {"environment": env, "bundleId": bundle, "appAppleId": 1, "data": [{"subscriptionGroupIdentifier": "21", "lastTransactions": [last]}] if group else []}


def client(ca, key_pem, transport):
    dec = pay_apple.Decoder(pay_apple_jws.JwsVerifier([ca.root_der], clock=lambda: NOW), SECRETS)
    return pay_apple.AppleClient({**SECRETS, "private_key": key_pem}, dec, transport, clock=lambda: NOW)


def test_the_client_reads_the_status_with_a_signed_bearer_token_from_the_right_host(ca, key_pem):
    t = T(200, api_body(ca))
    got = client(ca, key_pem, t).status_of("1000000000000001", "Sandbox")
    assert got["status"] == 1 and got["transaction"]["productId"] == APPLE_PRO_M and got["renewal"]["autoRenewStatus"] == 1
    method, url, headers = t.calls[0]
    assert method == "GET" and url == "https://api.storekit-sandbox.itunes.apple.com/inApps/v1/subscriptions/1000000000000001"
    tok = headers["Authorization"].split(" ", 1)[1]
    head, claims = (json.loads(pay_apple_jws.b64u_decode(x)) for x in tok.split(".")[:2])
    assert head["alg"] == "ES256" and head["kid"] == "KEY1234567" and claims["iss"] == "issuer-1" and claims["aud"] == "appstoreconnect-v1" and claims["bid"] == APPLE_BUNDLE


def test_the_client_uses_the_production_host_for_production(ca, key_pem, monkeypatch):
    monkeypatch.setenv("APPLE_ENVIRONMENT", "Production")
    t = T(200, api_body(ca, env="Production"))
    assert client(ca, key_pem, t).status_of("1000000000000001", "Production")["transaction"]["environment"] == "Production"
    assert t.calls[0][1].startswith("https://api.storekit.itunes.apple.com/")


def test_the_token_is_reused_and_dropped_after_a_401(ca, key_pem):
    t = T(200, api_body(ca))
    c = client(ca, key_pem, t)
    c.status_of("1000000000000001", "Sandbox")
    c.status_of("1000000000000001", "Sandbox")
    assert t.calls[0][2]["Authorization"] == t.calls[1][2]["Authorization"]
    t.status, t.body = 401, {"errorCode": 4010001}
    with pytest.raises(PayError) as e:
        c.status_of("1000000000000001", "Sandbox")
    assert e.value.status == 502 and e.value.code == "store_unavailable" and c._token is None


def test_an_unknown_transaction_is_none(ca, key_pem):
    assert client(ca, key_pem, T(404, {"errorCode": 4040010})).status_of("1", "Sandbox") is None


@pytest.mark.parametrize("status", [429, 500, 503, 400])
def test_a_server_error_or_throttle_is_a_retryable_502(ca, key_pem, status):
    with pytest.raises(PayError) as e:
        client(ca, key_pem, T(status, None)).status_of("1", "Sandbox")
    assert e.value.status == 502


def test_an_answer_for_another_bundle_or_environment_or_with_a_forged_inner_signature_is_refused(ca, key_pem):
    for body in (api_body(ca, bundle="com.someone.else"), api_body(ca, env="Production")):
        with pytest.raises(PayError) as e:
            client(ca, key_pem, T(200, body)).status_of("1000000000000001", "Sandbox")
        assert e.value.code == "verification_failed"
    forged = api_body(ca)
    forged["data"][0]["lastTransactions"][0]["signedTransactionInfo"] = TestCA("Forger").sign(apple_tx(token=USER))
    with pytest.raises(PayError) as e:
        client(ca, key_pem, T(200, forged)).status_of("1000000000000001", "Sandbox")
    assert e.value.code == "verification_failed"


def test_an_answer_without_our_subscription_is_none(ca, key_pem):
    assert client(ca, key_pem, T(200, api_body(ca, group=False))).status_of("1000000000000001", "Sandbox") is None
    assert client(ca, key_pem, T(200, api_body(ca, otid="999"))).status_of("1000000000000001", "Sandbox") is None


def test_the_test_notification_heartbeat_posts_to_apple(ca, key_pem):
    t = T(200, {"testNotificationToken": "x"})
    client(ca, key_pem, t).request_test_notification("Sandbox")
    assert t.calls[0][0] == "POST" and t.calls[0][1].endswith("/inApps/v1/notifications/test")
    with pytest.raises(PayError):
        client(ca, key_pem, T(400, None)).request_test_notification("Sandbox")


def test_the_client_needs_every_secret_field(ca, key_pem):
    dec = pay_apple.Decoder(pay_apple_jws.JwsVerifier([ca.root_der]), SECRETS)
    for missing in ("issuer_id", "key_id", "private_key", "bundle_id"):
        s = {**SECRETS, "private_key": key_pem}
        s.pop(missing)
        with pytest.raises(ValueError):
            pay_apple.AppleClient(s, dec)
