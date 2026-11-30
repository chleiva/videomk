"""The JWS verifier (R282, common/pay_apple_jws.py): REAL ES256 and X.509 chain checks with `cryptography`, against a test CA built at test time (the verifier is given THAT root). Every way a string can be
wrong must be refused; nothing is ever returned unverified. No network, no Apple key."""
import base64
import datetime as dt
import json
import time

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from common import pay_apple_jws as jws, pay_apple_roots
from tests.pay_apple_ca import INTERMEDIATE_OID, LEAF_OID, TestCA, b64u

NOW = dt.datetime(2026, 6, 1, tzinfo=dt.timezone.utc).timestamp()
PAYLOAD = {"transactionId": "1", "bundleId": "com.videomk.app", "signedDate": int(NOW * 1000) - 5000}


@pytest.fixture(scope="module")
def ca():
    return TestCA()


def verifier(ca, now=NOW):
    return jws.JwsVerifier([ca.root_der], clock=lambda: now)


def refused(v, s, code):
    with pytest.raises(jws.JwsError) as e:
        v.verify(s)
    assert e.value.code == code, e.value.code


def test_a_correctly_signed_string_gives_its_payload(ca):
    assert verifier(ca).verify(ca.sign(PAYLOAD)) == PAYLOAD


def test_a_changed_payload_is_refused(ca):
    refused(verifier(ca), ca.sign(PAYLOAD, tamper={"productId": "com.videomk.app.max.yearly"}), "bad_signature")


def test_a_signature_by_another_key_is_refused(ca):
    refused(verifier(ca), ca.sign(PAYLOAD, key=ec.generate_private_key(ec.SECP256R1())), "bad_signature")


def test_a_chain_to_a_root_that_is_not_ours_is_refused(ca):
    other = TestCA("Somebody Else")
    refused(verifier(ca), other.sign(PAYLOAD), "untrusted_root")


def test_the_root_in_the_header_cannot_vouch_for_itself(ca):
    """An attacker's own full chain (their root in x5c) is refused because only OUR roots are trusted, not whatever the header carries."""
    attacker = TestCA("Attacker Root")
    refused(verifier(ca), attacker.sign(PAYLOAD), "untrusted_root")


def test_a_leaf_not_issued_by_the_intermediate_is_refused(ca):
    other = TestCA("Same Root Name Other Keys")
    head = {"alg": "ES256", "x5c": [other.x5c()[0], ca.x5c()[1], ca.x5c()[2]]}   # a foreign leaf under our intermediate
    refused(verifier(ca), ca.sign(PAYLOAD, header=head, key=other.leaf_key), "bad_chain_signature")


def test_an_expired_chain_is_refused_and_a_signed_date_inside_the_validity_is_accepted_later(ca):
    old = dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc)
    short = TestCA("Short", leaf_nb=old, leaf_na=old + dt.timedelta(days=365), nb=old, na=old + dt.timedelta(days=4000))
    stale = {**PAYLOAD, "signedDate": int((old + dt.timedelta(days=400)).timestamp() * 1000)}
    refused(jws.JwsVerifier([short.root_der], clock=lambda: NOW), short.sign(stale), "cert_expired")   # signed after the leaf expired
    ok = {**PAYLOAD, "signedDate": int((old + dt.timedelta(days=100)).timestamp() * 1000)}
    assert jws.JwsVerifier([short.root_der], clock=lambda: NOW).verify(short.sign(ok)) == ok   # signed while it was valid: still checkable a year later
    no_date = {"transactionId": "1"}
    refused(jws.JwsVerifier([short.root_der], clock=lambda: NOW), short.sign(no_date), "cert_expired")   # no signedDate: checked now, and now it is expired


def test_a_chain_not_yet_valid_is_refused(ca):
    future = dt.datetime(2030, 1, 1, tzinfo=dt.timezone.utc)
    late = TestCA("Late", leaf_nb=future, leaf_na=future + dt.timedelta(days=100))
    refused(jws.JwsVerifier([late.root_der], clock=lambda: NOW), late.sign({"transactionId": "1"}), "cert_expired")


def test_a_signed_date_in_the_future_is_refused(ca):
    refused(verifier(ca), ca.sign({**PAYLOAD, "signedDate": int((NOW + 3600) * 1000)}), "signed_in_future")


@pytest.mark.parametrize("alg", ["none", "HS256", "ES384", "RS256", None])
def test_only_es256_is_accepted(ca, alg):
    head = {"alg": alg, "x5c": ca.x5c()} if alg else {"x5c": ca.x5c()}
    refused(verifier(ca), ca.sign(PAYLOAD, header=head), "bad_alg")


def test_the_chain_must_be_exactly_three_certificates(ca):
    x = ca.x5c()
    for chain in ([x[0]], x[:2], x + [x[2]], [], "x", None):
        refused(verifier(ca), ca.sign(PAYLOAD, header={"alg": "ES256", "x5c": chain}), "bad_chain")
    refused(verifier(ca), ca.sign(PAYLOAD, header={"alg": "ES256", "x5c": ["!!!notbase64", x[1], x[2]]}), "bad_chain")


def test_apples_marker_extensions_are_required():
    no_leaf = TestCA("NoLeafOid", leaf_oid=None)
    refused(jws.JwsVerifier([no_leaf.root_der], clock=lambda: NOW), no_leaf.sign(PAYLOAD), "missing_apple_oid")
    no_inter = TestCA("NoInterOid", inter_oid=None)
    refused(jws.JwsVerifier([no_inter.root_der], clock=lambda: NOW), no_inter.sign(PAYLOAD), "missing_apple_oid")
    assert LEAF_OID == jws.LEAF_OID and INTERMEDIATE_OID == jws.INTERMEDIATE_OID


def test_the_intermediate_must_be_a_ca_and_the_leaf_must_not():
    refused(jws.JwsVerifier([(c := TestCA("NotCA", inter_ca=False)).root_der], clock=lambda: NOW), c.sign(PAYLOAD), "intermediate_not_ca")
    refused(jws.JwsVerifier([(c := TestCA("LeafCA", leaf_ca=True)).root_der], clock=lambda: NOW), c.sign(PAYLOAD), "leaf_is_ca")


def test_the_leaf_key_must_be_p256():
    c = TestCA("P384Leaf", leaf_curve=ec.SECP384R1())
    refused(jws.JwsVerifier([c.root_der], clock=lambda: NOW), c.sign(PAYLOAD, key=ec.generate_private_key(ec.SECP256R1())), "bad_leaf_key")


@pytest.mark.parametrize("bad", ["", "a.b", "a.b.c.d", "....", "not a jws", None, 5, b"x.y.z"])
def test_malformed_strings_are_refused(ca, bad):
    with pytest.raises(jws.JwsError):
        verifier(ca).verify(bad)


def test_a_payload_that_is_not_an_object_or_a_short_signature_is_refused(ca):
    head = {"alg": "ES256", "x5c": ca.x5c()}
    si = f"{b64u(json.dumps(head).encode())}.{b64u(json.dumps([1, 2]).encode())}"
    refused(verifier(ca), f"{si}.{b64u(b'x' * 64)}", "bad_payload")
    good = ca.sign(PAYLOAD)
    h, p, _ = good.split(".")
    refused(verifier(ca), f"{h}.{p}.{b64u(b'short')}", "bad_signature")


def test_no_trusted_root_is_a_configuration_error():
    with pytest.raises(ValueError):
        jws.JwsVerifier([])


def test_the_pinned_apple_root_loads_and_a_changed_one_would_not(monkeypatch):
    roots = pay_apple_roots.load_roots()
    assert len(roots) == 1 and len(roots[0]) > 500
    monkeypatch.setattr(pay_apple_roots, "PINNED", ((pay_apple_roots.APPLE_ROOT_CA_G3_PEM, "00" * 32),))
    with pytest.raises(ValueError):
        pay_apple_roots.load_roots()


def test_the_real_apple_root_is_what_the_verifier_trusts_so_our_test_chain_fails_against_it(ca):
    v = jws.JwsVerifier(pay_apple_roots.load_roots(), clock=lambda: NOW)
    refused(v, ca.sign(PAYLOAD), "untrusted_root")


def test_the_api_token_is_a_valid_es256_jwt_with_apples_claims():
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    tok = jws.api_token("issuer-1", "KEYID12345", pem, "com.videomk.app", now=1_800_000_000)
    h, p, s = tok.split(".")
    head, claims = json.loads(jws.b64u_decode(h)), json.loads(jws.b64u_decode(p))
    assert head == {"alg": "ES256", "kid": "KEYID12345", "typ": "JWT"}
    assert claims == {"iss": "issuer-1", "iat": 1_800_000_000, "exp": 1_800_001_800, "aud": "appstoreconnect-v1", "bid": "com.videomk.app"}
    raw = jws.b64u_decode(s)
    key.public_key().verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")), f"{h}.{p}".encode(), ec.ECDSA(hashes.SHA256()))
    assert claims["exp"] - claims["iat"] <= 3600
    with pytest.raises(ValueError):   # an RSA or other-curve key is not an In-App Purchase key
        other = ec.generate_private_key(ec.SECP384R1()).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        jws.api_token("i", "k", other, "b")


def test_the_missing_layer_means_nothing_is_accepted(ca, monkeypatch):
    import builtins
    real = builtins.__import__
    signed = ca.sign(PAYLOAD)

    def no_crypto(name, *a, **k):
        if name.startswith("cryptography"):
            raise ImportError(name)
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_crypto)
    refused(verifier(ca), signed, "crypto_unavailable")
