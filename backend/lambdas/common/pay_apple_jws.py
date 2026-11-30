"""Verification of Apple's signed data (R282, docs/PAYMENTS_SLICE3_2026-11-30.md): StoreKit 2 transactions (JWS), App Store Server Notifications V2 (`signedPayload`) and the signed answers of the
App Store Server API are all JWS compact strings of the same shape, checked here the way Apple's own server libraries check them.

THE DEPENDENCY. A real check needs ECDSA over P-256 AND P-384 and X.509 parsing. That is NOT done with the standard library: hand-written elliptic-curve code has no place in a payment gate. This module uses
`cryptography` (the layer `backend/layers/apple_deps`, `cryptography==43.0.3`, already built for linux x86_64 / Python 3.12 by `layers/build_layer.sh apple_deps` and attached to the four pay functions that
need it by `pay_stack.py`). `cryptography` is imported only inside the functions, so a function without the layer fails at the first call with a plain ImportError and never half-verifies. Nothing here ever
returns data it did not verify: an unverifiable string raises `JwsError` and the caller fails closed.

What is checked (all of it, in this order):
  1. three dot-separated base64url parts; header and payload are JSON objects;
  2. header `alg` is exactly ES256 (never `none`, never HS256: the algorithm is not taken from the attacker), `x5c` is a list of exactly three base64 (standard) DER certificates: leaf, intermediate, root;
  3. the root in the chain is byte-for-byte one of OUR trusted roots (Apple Root CA - G3, pinned by fingerprint in common/pay_apple_roots.py);
  4. the intermediate is directly issued by the root and the leaf directly issued by the intermediate (issuer name and signature, `Certificate.verify_directly_issued_by`);
  5. every certificate is inside its validity period at the EFFECTIVE time: the payload's `signedDate` when it has one (a transaction signed last year stays checkable), never later than now plus five
     minutes, else now. This is what Apple's libraries do when online revocation checks are off;
  6. Apple's marker extensions: leaf OID 1.2.840.113635.100.6.11.1 (the Mac App Store receipt signing leaf) and intermediate OID 1.2.840.113635.100.6.2.1 (Apple Worldwide Developer Relations G6),
     the intermediate is a CA (BasicConstraints) and the leaf is not, the leaf key is EC P-256;
  7. the ES256 signature (raw r||s, 64 bytes) over `header.payload` verifies with the leaf's public key.
NOT done: online revocation (OCSP) checks (off by default in Apple's libraries too). Why this is still safe: a notification or a client transaction is only a hint (the server re-reads the subscription from
the App Store Server API over TLS before it grants anything, docs 3.2), and a forged or replayed string cannot pass 3 to 7 without a leaf key signed by Apple.
"""
import base64
import json
import time
from typing import Any, Dict, List, Optional, Tuple

LEAF_OID = "1.2.840.113635.100.6.11.1"
INTERMEDIATE_OID = "1.2.840.113635.100.6.2.1"
FUTURE_SKEW_S = 300


class JwsError(Exception):
    """The string is not a valid, Apple-signed JWS. `code` is short and safe to log; never the string itself."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def b64u_decode(text: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except Exception:   # noqa: BLE001
        raise JwsError("bad_base64") from None


def b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _json_object(raw: bytes, what: str) -> Dict[str, Any]:
    try:
        v = json.loads(raw.decode("utf-8"))
    except Exception:   # noqa: BLE001
        raise JwsError(f"bad_{what}") from None
    if not isinstance(v, dict):
        raise JwsError(f"bad_{what}")
    return v


def split(jws: Any) -> Tuple[Dict[str, Any], Dict[str, Any], bytes, bytes]:
    """(header, payload, signing input, signature) without any check of trust."""
    if not isinstance(jws, str) or jws.count(".") != 2 or len(jws) > 60_000:
        raise JwsError("malformed")
    h, p, s = jws.split(".")
    return _json_object(b64u_decode(h), "header"), _json_object(b64u_decode(p), "payload"), f"{h}.{p}".encode("ascii"), b64u_decode(s)


class JwsVerifier:
    """`roots`: trusted root certificates as DER. `clock`: seconds since epoch (tests move it)."""

    def __init__(self, roots: List[bytes], *, clock=time.time):
        if not roots:
            raise ValueError("no trusted root")
        self._roots = [bytes(r) for r in roots]
        self._clock = clock

    def verify(self, jws: Any) -> Dict[str, Any]:
        """The payload of a JWS that passed every check above. Raises JwsError otherwise."""
        try:
            from cryptography import x509
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import ec
            from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
        except ImportError:   # the layer is missing: nothing can be verified, so nothing is accepted
            raise JwsError("crypto_unavailable") from None
        header, payload, signing_input, signature = split(jws)
        if header.get("alg") != "ES256":
            raise JwsError("bad_alg")
        x5c = header.get("x5c")
        if not isinstance(x5c, list) or len(x5c) != 3 or not all(isinstance(c, str) for c in x5c):
            raise JwsError("bad_chain")
        try:
            ders = [base64.b64decode(c, validate=True) for c in x5c]
            leaf, inter, root = (x509.load_der_x509_certificate(d) for d in ders)
        except Exception:   # noqa: BLE001
            raise JwsError("bad_chain") from None
        if ders[2] not in self._roots:
            raise JwsError("untrusted_root")
        now = self._clock()
        signed = payload.get("signedDate")
        effective = now
        if isinstance(signed, (int, float)) and not isinstance(signed, bool):
            if signed / 1000.0 > now + FUTURE_SKEW_S:
                raise JwsError("signed_in_future")
            effective = signed / 1000.0
        from datetime import datetime, timezone
        at = datetime.fromtimestamp(effective, timezone.utc)
        for cert in (leaf, inter, root):
            if not (cert.not_valid_before_utc <= at <= cert.not_valid_after_utc):
                raise JwsError("cert_expired")
        try:
            inter.verify_directly_issued_by(root)
            leaf.verify_directly_issued_by(inter)
        except Exception:   # noqa: BLE001
            raise JwsError("bad_chain_signature") from None
        try:
            leaf.extensions.get_extension_for_oid(x509.ObjectIdentifier(LEAF_OID))
            inter.extensions.get_extension_for_oid(x509.ObjectIdentifier(INTERMEDIATE_OID))
        except x509.ExtensionNotFound:
            raise JwsError("missing_apple_oid") from None
        try:
            if not inter.extensions.get_extension_for_class(x509.BasicConstraints).value.ca:
                raise JwsError("intermediate_not_ca")
        except x509.ExtensionNotFound:
            raise JwsError("intermediate_not_ca") from None
        try:
            if leaf.extensions.get_extension_for_class(x509.BasicConstraints).value.ca:
                raise JwsError("leaf_is_ca")
        except x509.ExtensionNotFound:
            pass
        key = leaf.public_key()
        if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != "secp256r1":
            raise JwsError("bad_leaf_key")
        if len(signature) != 64:
            raise JwsError("bad_signature")
        try:
            key.verify(encode_dss_signature(int.from_bytes(signature[:32], "big"), int.from_bytes(signature[32:], "big")), signing_input, ec.ECDSA(hashes.SHA256()))
        except Exception:   # noqa: BLE001
            raise JwsError("bad_signature") from None
        _ = serialization   # (imported for clarity of the dependency surface)
        return payload


def sign_es256_jwt(header: Dict[str, Any], claims: Dict[str, Any], pem: str) -> str:
    """The ES256 JWT that authenticates our calls to the App Store Server API (the In-App Purchase key, a P-256 `.p8`). Never logged."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    signing_input = f"{b64u_encode(json.dumps(header, separators=(',', ':')).encode())}.{b64u_encode(json.dumps(claims, separators=(',', ':')).encode())}"
    key = serialization.load_pem_private_key(pem.encode("utf-8"), password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or key.curve.name != "secp256r1":
        raise ValueError("the In-App Purchase key is not a P-256 key")
    r, s = decode_dss_signature(key.sign(signing_input.encode("ascii"), ec.ECDSA(hashes.SHA256())))
    return f"{signing_input}.{b64u_encode(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def api_token(issuer_id: str, key_id: str, pem: str, bundle_id: str, *, now: Optional[float] = None, ttl: int = 1800) -> str:
    """The bearer token of the App Store Server API: header {alg ES256, kid, typ JWT}, claims {iss issuer id, iat, exp (at most 60 minutes), aud appstoreconnect-v1, bid bundle id}."""
    t = int(time.time() if now is None else now)
    return sign_es256_jwt({"alg": "ES256", "kid": key_id, "typ": "JWT"}, {"iss": issuer_id, "iat": t, "exp": t + min(ttl, 3000), "aud": "appstoreconnect-v1", "bid": bundle_id}, pem)
