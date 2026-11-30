"""Apple's root certificate for the StoreKit and App Store Server signatures (R282). PUBLIC data (a certificate, no secret).

Apple Root CA - G3 (ECDSA P-384, valid to 30 Apr 2039): the root every App Store signed transaction, renewal info and server notification chains to (leaf, Apple WWDR intermediate, this root).
It was copied from this Mac's system keychain and is PINNED by its SHA-256 fingerprint below, which is Apple's published value (https://www.apple.com/certificateauthority/): `load_roots()`
refuses to run if the bytes do not match, so a changed file cannot silently become the trust anchor. To add another Apple root, add its PEM and its fingerprint here, never a bare file.
"""
import base64
import hashlib
import re
from typing import List

APPLE_ROOT_CA_G3_SHA256 = "63343abfb89a6a03ebb57e9b3f5fa7be7c4f5c756f3017b3a8c488c3653e9179"
APPLE_ROOT_CA_G3_PEM = """-----BEGIN CERTIFICATE-----
MIICQzCCAcmgAwIBAgIILcX8iNLFS5UwCgYIKoZIzj0EAwMwZzEbMBkGA1UEAwwS
QXBwbGUgUm9vdCBDQSAtIEczMSYwJAYDVQQLDB1BcHBsZSBDZXJ0aWZpY2F0aW9u
IEF1dGhvcml0eTETMBEGA1UECgwKQXBwbGUgSW5jLjELMAkGA1UEBhMCVVMwHhcN
MTQwNDMwMTgxOTA2WhcNMzkwNDMwMTgxOTA2WjBnMRswGQYDVQQDDBJBcHBsZSBS
b290IENBIC0gRzMxJjAkBgNVBAsMHUFwcGxlIENlcnRpZmljYXRpb24gQXV0aG9y
aXR5MRMwEQYDVQQKDApBcHBsZSBJbmMuMQswCQYDVQQGEwJVUzB2MBAGByqGSM49
AgEGBSuBBAAiA2IABJjpLz1AcqTtkyJygRMc3RCV8cWjTnHcFBbZDuWmBSp3ZHtf
TjjTuxxEtX/1H7YyYl3J6YRbTzBPEVoA/VhYDKX1DyxNB0cTddqXl5dvMVztK517
IDvYuVTZXpmkOlEKMaNCMEAwHQYDVR0OBBYEFLuw3qFYM4iapIqZ3r6966/ayySr
MA8GA1UdEwEB/wQFMAMBAf8wDgYDVR0PAQH/BAQDAgEGMAoGCCqGSM49BAMDA2gA
MGUCMQCD6cHEFl4aXTQY2e3v9GwOAEZLuN+yRhHFD/3meoyhpmvOwgPUnPWTxnS4
at+qIxUCMG1mihDK1A3UT82NQz60imOlM27jbdoXt2QfyFMm+YhidDkLF1vLUagM
6BgD56KyKA==
-----END CERTIFICATE-----
"""

PINNED = ((APPLE_ROOT_CA_G3_PEM, APPLE_ROOT_CA_G3_SHA256),)


def load_roots() -> List[bytes]:
    """The trusted roots as DER, each checked against its pinned fingerprint."""
    out = []
    for pem, fingerprint in PINNED:
        der = base64.b64decode(re.sub(r"-----[A-Z ]+-----|\s", "", pem))
        if hashlib.sha256(der).hexdigest() != fingerprint:
            raise ValueError("an Apple root certificate does not match its pinned fingerprint")
        out.append(der)
    return out
