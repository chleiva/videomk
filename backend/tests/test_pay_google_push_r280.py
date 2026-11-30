"""The Google side that needs no table (R280): the pure-Python RS256 against OpenSSL and `cryptography`, the service-account sign-in, the Play Developer API client on a fake transport, and the Pub/Sub push
receiver (a wrongly signed, unauthenticated, mis-addressed or expired push is refused and nothing is queued). No network, no real key: the test keys are made here."""
import base64
import json
import os
import shutil
import subprocess
import time
import urllib.parse

import pytest

import pay_google_hook
from common import pay_google
from common.pay_stripe import PayError
from tests.pay_rsa import jwk, make_key

AUD = "https://pay.example/purchases/webhooks/google"
EMAIL = "push@videomk-billing.iam.gserviceaccount.com"
SECRETS = {"service_account": "{}", "link_key": "k" * 40, "push_audience": AUD, "push_email": EMAIL, "package_name": "com.videomk.app"}


@pytest.fixture(scope="module")
def keys():
    good, other = make_key(), make_key()
    return {"good": good, "other": other}


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def push_jwt(pem, *, kid="k1", alg="RS256", **claims):
    now = int(time.time())
    base = {"iss": "https://accounts.google.com", "aud": AUD, "email": EMAIL, "email_verified": True, "sub": "1234", "iat": now, "exp": now + 3600}
    base.update({k: v for k, v in claims.items() if v is not None})
    for k, v in claims.items():
        if v is None:
            base.pop(k, None)
    head = b64u(json.dumps({"alg": alg, "kid": kid, "typ": "JWT"}).encode())
    body = b64u(json.dumps(base).encode())
    if alg != "RS256":
        return f"{head}.{body}." + b64u(b"x" * 32)
    n, d = pay_google.parse_private_key(pem)
    return f"{head}.{body}." + b64u(pay_google.rs256_sign(n, d, f"{head}.{body}".encode()))


# ----------------------------------------------------------------------------- RS256 and the service-account sign-in
def test_the_pure_python_rs256_matches_openssl_and_cryptography(keys, tmp_path):
    pem, n, e, d = keys["good"]
    assert pay_google.parse_private_key(pem) == (n, d)
    data = b"header.payload"
    sig = pay_google.rs256_sign(n, d, data)
    assert pay_google.rs256_verify(n, e, data, sig) and not pay_google.rs256_verify(n, e, data + b"x", sig) and not pay_google.rs256_verify(n, e, data, sig[:-1] + bytes([sig[-1] ^ 1]))
    if shutil.which("openssl"):   # OpenSSL signs what we verify, and verifies what we sign
        key = tmp_path / "k.pem"
        key.write_text(pem)
        os.chmod(key, 0o600)
        ssl_sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key)], input=data, capture_output=True, check=True).stdout
        assert ssl_sig == sig and pay_google.rs256_verify(n, e, data, ssl_sig)
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
    except ImportError:
        return
    key = serialization.load_pem_private_key(pem.encode(), None)
    key.public_key().verify(sig, data, padding.PKCS1v15(), hashes.SHA256())
    assert key.sign(data, padding.PKCS1v15(), hashes.SHA256()) == sig


def test_the_service_account_assertion_is_a_signed_jwt_with_the_right_claims(keys):
    pem, n, e, _ = keys["good"]
    sa = {"client_email": "videomk-billing@videomk-billing.iam.gserviceaccount.com", "private_key": pem, "private_key_id": "kid1"}
    jwt = pay_google.service_account_assertion(sa, now=1_800_000_000)
    head, body, sig = jwt.split(".")
    assert json.loads(pay_google._unb64u(head)) == {"alg": "RS256", "typ": "JWT", "kid": "kid1"}
    claims = json.loads(pay_google._unb64u(body))
    assert claims == {"iss": sa["client_email"], "scope": pay_google.SCOPE, "aud": pay_google.TOKEN_URL, "iat": 1_800_000_000, "exp": 1_800_003_300}
    assert pay_google.rs256_verify(n, e, f"{head}.{body}".encode(), pay_google._unb64u(sig))


class FakeTransport:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def request(self, method, url, *, headers=None, data=None):
        self.calls.append({"method": method, "url": url, "headers": headers or {}, "data": data})
        return self.answers.pop(0)


def client_with(keys, answers, clock=lambda: 1_800_000_000.0):
    sa = {"client_email": "x@y.iam.gserviceaccount.com", "private_key": keys["good"][0]}
    t = FakeTransport(answers)
    return pay_google.GoogleClient({"service_account": json.dumps(sa), "package_name": "com.videomk.app"}, transport=t, clock=clock), t


def test_the_client_signs_in_once_caches_the_token_and_calls_the_documented_urls(keys):
    c, t = client_with(keys, [(200, {"access_token": "ya29.test", "expires_in": 3600}), (200, {"subscriptionState": "SUBSCRIPTION_STATE_ACTIVE"}), (200, {}), (200, {}), (200, {})])
    assert c.get_subscription("tok/with+odd=chars")["subscriptionState"] == "SUBSCRIPTION_STATE_ACTIVE"
    c.acknowledge("videomk_pro", "tok1")
    c.revoke("tok1")
    auth, get, ack, rev = t.calls[0], t.calls[1], t.calls[2], t.calls[3]
    form = urllib.parse.parse_qs(auth["data"].decode())
    assert auth["url"] == pay_google.TOKEN_URL and form["grant_type"] == ["urn:ietf:params:oauth:grant-type:jwt-bearer"] and form["assertion"][0].count(".") == 2
    base = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/com.videomk.app/purchases"
    assert get["url"] == f"{base}/subscriptionsv2/tokens/tok%2Fwith%2Bodd%3Dchars" and get["headers"]["Authorization"] == "Bearer ya29.test"
    assert ack["url"] == f"{base}/subscriptions/videomk_pro/tokens/tok1:acknowledge" and ack["method"] == "POST"
    assert rev["url"] == f"{base}/subscriptionsv2/tokens/tok1:revoke" and json.loads(rev["data"]) == {"revocationContext": {"fullRefund": {}}}
    assert sum(1 for x in t.calls if x["url"] == pay_google.TOKEN_URL) == 1


def test_the_client_maps_googles_refusals_to_stable_errors(keys):
    ok = (200, {"access_token": "a", "expires_in": 3600})
    c, _ = client_with(keys, [ok, (404, {"error": {"message": "not found"}})])
    with pytest.raises(PayError) as e:
        c.get_subscription("t")
    assert e.value.code == "verification_failed" and e.value.status == 400
    for status in (403, 429, 500, 503):
        c, _ = client_with(keys, [ok, (status, None)])
        with pytest.raises(PayError) as e:
            c.get_subscription("t")
        assert e.value.code == "store_unavailable" and e.value.status == 502
    c, _ = client_with(keys, [(401, {"error": "bad"})])
    with pytest.raises(PayError) as e:                                        # cannot sign in: the account is not invited, or the API is off
        c.get_subscription("t")
    assert e.value.code == "store_unavailable"
    c, _ = client_with(keys, [ok, (400, {"error": {"message": "The purchase has already been acknowledged"}})])
    c.acknowledge("videomk_pro", "t")                                          # already acknowledged is fine
    c, _ = client_with(keys, [ok, (400, {"error": {"message": "invalid"}})])
    with pytest.raises(PayError):
        c.acknowledge("videomk_pro", "t")


def test_the_client_needs_the_key_and_refuses_an_empty_one():
    with pytest.raises(ValueError):
        pay_google.GoogleClient({"service_account": "{}"})


# ----------------------------------------------------------------------------- the push check
@pytest.fixture
def jwks(keys, monkeypatch):
    pay_google._jwks_cache.update({"keys": None, "at": 0.0})
    pem, n, e, _ = keys["good"]
    calls = []
    monkeypatch.setattr(pay_google, "fetch_jwks", lambda: calls.append(1) or {"keys": [jwk(n, e, "k1")]})
    return calls


def verify(token, **kw):
    return pay_google.verify_push_token(f"Bearer {token}", audience=kw.pop("audience", AUD), email=kw.pop("email", EMAIL), **kw)


def test_a_good_push_token_is_accepted_and_googles_keys_are_cached(keys, jwks):
    assert verify(push_jwt(keys["good"][0]))["email"] == EMAIL and verify(push_jwt(keys["good"][0]))["sub"] == "1234"
    assert len(jwks) == 1


@pytest.mark.parametrize("name,mutate,code", [
    ("wrong key", lambda k: push_jwt(k["other"][0]), "bad_signature"),
    ("wrong audience", lambda k: push_jwt(k["good"][0], aud="https://evil.example/hook"), "bad_audience"),
    ("wrong email", lambda k: push_jwt(k["good"][0], email="attacker@evil.iam.gserviceaccount.com"), "bad_email"),
    ("email not verified", lambda k: push_jwt(k["good"][0], email_verified=False), "bad_email"),
    ("no email", lambda k: push_jwt(k["good"][0], email=None), "bad_email"),
    ("wrong issuer", lambda k: push_jwt(k["good"][0], iss="https://evil.example"), "bad_issuer"),
    ("expired", lambda k: push_jwt(k["good"][0], exp=int(time.time()) - 3600), "expired"),
    ("no expiry", lambda k: push_jwt(k["good"][0], exp=None), "no_expiry"),
    ("alg none", lambda k: push_jwt(k["good"][0], alg="none"), "bad_algorithm"),
    ("alg HS256", lambda k: push_jwt(k["good"][0], alg="HS256"), "bad_algorithm"),
    ("unknown key id", lambda k: push_jwt(k["good"][0], kid="not-googles"), "bad_signature"),
    ("garbage", lambda k: "not.a.jwt", "malformed"),
    ("two parts", lambda k: "aaa.bbb", "malformed"),
])
def test_a_bad_push_token_is_refused(keys, jwks, name, mutate, code):
    with pytest.raises(pay_google.PushAuthError) as e:
        verify(mutate(keys))
    assert e.value.code == code, name


def test_a_tampered_payload_and_a_missing_or_wrong_scheme_are_refused_and_nothing_configured_accepts_nothing(keys, jwks):
    good = push_jwt(keys["good"][0])
    h, b, s = good.split(".")
    forged = b64u(json.dumps({**json.loads(pay_google._unb64u(b)), "email": "x@evil.com"}).encode())
    for bad in (f"{h}.{forged}.{s}",):
        with pytest.raises(pay_google.PushAuthError):
            verify(bad)
    for header in ("", "Basic abc", "Bearer", good):
        with pytest.raises(pay_google.PushAuthError):
            pay_google.verify_push_token(header, audience=AUD, email=EMAIL)
    for kw in ({"audience": "", "email": EMAIL}, {"audience": AUD, "email": ""}):
        with pytest.raises(pay_google.PushAuthError) as e:
            pay_google.verify_push_token(f"Bearer {good}", **kw)
        assert e.value.code == "not_configured"


def test_google_keys_that_cannot_be_fetched_mean_refusal_not_acceptance(keys, monkeypatch):
    pay_google._jwks_cache.update({"keys": None, "at": 0.0})
    monkeypatch.setattr(pay_google, "fetch_jwks", lambda: (_ for _ in ()).throw(OSError("offline")))
    with pytest.raises(pay_google.PushAuthError) as e:
        verify(push_jwt(keys["good"][0]))
    assert e.value.code == "keys_unavailable"


def test_a_key_google_rotated_in_is_picked_up_with_one_refetch(keys, monkeypatch):
    pem, n, e, _ = keys["good"]
    pay_google._jwks_cache.update({"keys": {"keys": [jwk(n, e, "old")]}, "at": time.time()})
    fetched = []
    monkeypatch.setattr(pay_google, "fetch_jwks", lambda: fetched.append(1) or {"keys": [jwk(n, e, "old"), jwk(n, e, "k1")]})
    assert verify(push_jwt(pem))["sub"] == "1234" and len(fetched) == 1


# ----------------------------------------------------------------------------- the receiver
class FakeSqs:
    def __init__(self):
        self.sent = []

    def send_message(self, **kw):
        self.sent.append(kw)


def push_event(token, data, *, message_id="m-1", raw_data=None):
    inner = raw_data if raw_data is not None else base64.b64encode(json.dumps(data).encode()).decode()
    body = json.dumps({"message": {"data": inner, "messageId": message_id, "publishTime": "2027-01-15T08:00:00Z"}, "subscription": "projects/p/subscriptions/s"})
    return {"headers": ({"Authorization": f"Bearer {token}"} if token else {}), "body": body, "isBase64Encoded": False}


@pytest.fixture
def hook(monkeypatch, jwks):
    sqs = FakeSqs()
    monkeypatch.setattr(pay_google_hook, "_sqs", sqs)
    monkeypatch.setattr(pay_google, "load_secrets", lambda name=None: SECRETS)
    monkeypatch.setenv("EVENT_QUEUE_URL", "https://sqs.example/queue.fifo")
    return sqs


SUBN = {"version": "1.0", "packageName": "com.videomk.app", "eventTimeMillis": "1", "subscriptionNotification": {"version": "1.0", "notificationType": 4, "purchaseToken": "tok_abc_123456", "subscriptionId": "videomk_pro"}}


def test_an_authentic_push_is_queued_with_its_token_as_group_and_the_message_id_as_dedup(keys, hook):
    r = pay_google_hook.handler(push_event(push_jwt(keys["good"][0]), SUBN), None)
    assert r["statusCode"] == 200 and len(hook.sent) == 1
    sent = hook.sent[0]
    msg = json.loads(sent["MessageBody"])
    assert msg["channel"] == "google" and msg["message_id"] == "m-1" and msg["data"] == SUBN
    assert sent["MessageGroupId"] == pay_google.sub_id("tok_abc_123456") and sent["MessageDeduplicationId"] == "g-m-1"


@pytest.mark.parametrize("name,token", [("no header", None), ("wrong key", "other"), ("wrong audience", "aud"), ("wrong email", "email"), ("expired", "exp"), ("alg none", "none"), ("garbage", "garbage")])
def test_an_unauthenticated_or_wrongly_signed_push_is_refused_and_nothing_is_queued(keys, hook, name, token):
    tokens = {None: None, "other": push_jwt(keys["other"][0]), "aud": push_jwt(keys["good"][0], aud="https://evil.example"), "email": push_jwt(keys["good"][0], email="evil@evil.com"),
              "exp": push_jwt(keys["good"][0], exp=int(time.time()) - 7200), "none": push_jwt(keys["good"][0], alg="none"), "garbage": "abc"}
    r = pay_google_hook.handler(push_event(tokens[token], SUBN), None)
    assert r["statusCode"] == 401 and hook.sent == [], name


def test_nothing_is_accepted_when_the_secret_is_unreadable_or_the_push_check_is_not_configured(keys, hook, monkeypatch):
    good = push_event(push_jwt(keys["good"][0]), SUBN)
    monkeypatch.setattr(pay_google, "load_secrets", lambda name=None: (_ for _ in ()).throw(RuntimeError("no secret")))
    assert pay_google_hook.handler(good, None)["statusCode"] == 500 and hook.sent == []
    monkeypatch.setattr(pay_google, "load_secrets", lambda name=None: {**SECRETS, "push_audience": "", "push_email": ""})
    assert pay_google_hook.handler(good, None)["statusCode"] == 401 and hook.sent == []


def test_an_authentic_but_unreadable_message_or_another_app_is_acknowledged_and_dropped(keys, hook):
    jwt = push_jwt(keys["good"][0])
    for ev in (push_event(jwt, None, raw_data="@@not-base64@@"), push_event(jwt, ["a list"]), {"headers": {"Authorization": f"Bearer {jwt}"}, "body": "{not json"},
               push_event(jwt, {**SUBN, "packageName": "com.other.app"})):
        assert pay_google_hook.handler(ev, None)["statusCode"] == 200
    assert hook.sent == []


def test_a_queue_failure_is_a_500_so_pubsub_retries(keys, hook, monkeypatch):
    monkeypatch.setattr(hook, "send_message", lambda **kw: (_ for _ in ()).throw(RuntimeError("sqs down")))
    assert pay_google_hook.handler(push_event(push_jwt(keys["good"][0]), SUBN), None)["statusCode"] == 500


def test_a_test_message_is_queued_and_the_group_falls_back_to_the_message_id(keys, hook):
    pay_google_hook.handler(push_event(push_jwt(keys["good"][0]), {"version": "1.0", "packageName": "com.videomk.app", "testNotification": {"version": "1.0"}}, message_id="m-test"), None)
    assert hook.sent[0]["MessageGroupId"] == "m-test"
