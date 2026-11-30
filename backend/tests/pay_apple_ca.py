"""A throw-away Apple-shaped CA for the payments tests (R282): root (P-384), intermediate (P-384, CA, Apple's WWDR marker OID), leaf (P-256, Apple's receipt-signing marker OID), built at test time with
`cryptography` (nothing secret is committed). `sign()` makes JWS strings exactly the way the App Store does (ES256, `x5c` leaf, intermediate, root), so the verifier is exercised for real: only the root differs
from production (the tests give the verifier THIS root, never Apple's)."""
import base64
import datetime as dt
import json
from typing import Any, Dict, List, Optional

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.x509.oid import NameOID

LEAF_OID = "1.2.840.113635.100.6.11.1"
INTERMEDIATE_OID = "1.2.840.113635.100.6.2.1"


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Test Apple Inc.")])


def _cert(subject: str, key, issuer_name: x509.Name, issuer_key, *, ca: bool, oid: Optional[str], nb: dt.datetime, na: dt.datetime, sha=None) -> x509.Certificate:
    b = (x509.CertificateBuilder().subject_name(_name(subject)).issuer_name(issuer_name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(nb).not_valid_after(na)
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
    if oid:
        b = b.add_extension(x509.UnrecognizedExtension(x509.ObjectIdentifier(oid), b"\x05\x00"), critical=False)
    return b.sign(issuer_key, sha or hashes.SHA384())


class TestCA:
    __test__ = False

    def __init__(self, name: str = "Test Apple Root", *, leaf_oid: Optional[str] = LEAF_OID, inter_oid: Optional[str] = INTERMEDIATE_OID, leaf_ca: bool = False, inter_ca: bool = True,
                 leaf_curve=ec.SECP256R1(), nb: Optional[dt.datetime] = None, na: Optional[dt.datetime] = None, leaf_nb: Optional[dt.datetime] = None, leaf_na: Optional[dt.datetime] = None):
        now = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
        nb, na = nb or now - dt.timedelta(days=365), na or now + dt.timedelta(days=3650)
        self.root_key = ec.generate_private_key(ec.SECP384R1())
        self.inter_key = ec.generate_private_key(ec.SECP384R1())
        self.leaf_key = ec.generate_private_key(leaf_curve)
        self.root = _cert(name, self.root_key, _name(name), self.root_key, ca=True, oid=None, nb=nb, na=na)
        self.inter = _cert(name + " WWDR", self.inter_key, self.root.subject, self.root_key, ca=inter_ca, oid=inter_oid, nb=nb, na=na)
        self.leaf = _cert(name + " leaf", self.leaf_key, self.inter.subject, self.inter_key, ca=leaf_ca, oid=leaf_oid, nb=leaf_nb or nb, na=leaf_na or na, sha=hashes.SHA256())

    @staticmethod
    def der(cert: x509.Certificate) -> bytes:
        return cert.public_bytes(serialization.Encoding.DER)

    @property
    def root_der(self) -> bytes:
        return self.der(self.root)

    def x5c(self) -> List[str]:
        return [base64.b64encode(self.der(c)).decode() for c in (self.leaf, self.inter, self.root)]

    def sign(self, payload: Dict[str, Any], *, header: Optional[Dict[str, Any]] = None, key=None, tamper: Optional[Dict[str, Any]] = None) -> str:
        """`tamper`: fields changed in the payload AFTER signing (the signature stays the old one), the attack of a client that edits a transaction."""
        head = header if header is not None else {"alg": "ES256", "x5c": self.x5c(), "typ": "JWT"}
        si = f"{b64u(json.dumps(head).encode())}.{b64u(json.dumps(payload).encode())}"
        r, s = decode_dss_signature((key or self.leaf_key).sign(si.encode(), ec.ECDSA(hashes.SHA256())))
        sig = b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
        if tamper:
            return f"{b64u(json.dumps(head).encode())}.{b64u(json.dumps({**payload, **tamper}).encode())}.{sig}"
        return f"{si}.{sig}"
