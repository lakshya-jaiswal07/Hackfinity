"""Message signing (Phase 4).

* Phones sign every SOS/STATUS they create with an ECDSA P-256 key that lives in
  the Android Keystore. The server checks the signature and remembers the first
  key it sees for each device (trust on first use).
* The server signs every ACK, so phones can tell a real "help is coming" from a
  fake one injected into the mesh.

Both sides sign the same canonical bytes: a list of text fields, each written as a
netstring `<utf8-byte-length>:<value>,`. That is unambiguous whatever characters a
note contains, and trivial to reproduce in Kotlin.
Only fields that never change in transit are signed (relays edit hop_count/relay_path).
"""
import base64
import hashlib
import logging
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.config import get_settings

log = logging.getLogger(__name__)

SOS_PREFIX = "crisisnet-sos-v1"
ACK_PREFIX = "crisisnet-ack-v1"
_P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def canonical(fields: list[str]) -> bytes:
    """Netstring-encode fields: b'3:abc,0:,'."""
    out = bytearray()
    for f in fields:
        b = f.encode("utf-8")
        out += f"{len(b)}:".encode() + b + b","
    return bytes(out)


def _e6(x: float) -> str:
    """Coordinates as integer micro-degrees, so float formatting can't differ between languages."""
    return str(round(float(x) * 1_000_000))


def message_fields(m: Mapping[str, Any]) -> list[str]:
    """Signed fields of an SOS/STATUS message (contract JSON keys)."""
    urgency = m.get("urgency")
    return [
        SOS_PREFIX,
        str(m["id"]),
        str(m["type"]),
        str(m.get("ref_id") or ""),
        str(m["origin_device_id"]),
        _e6(m["lat"]),
        _e6(m["lng"]),
        "" if urgency is None else str(urgency),
        ",".join(sorted(set(m.get("needs") or []))),
        str(m.get("people_count", 1)),
        str(m.get("note") or ""),
        str(m["created_at"]),
        str(m["expires_at"]),
    ]


def ack_fields(ack: Mapping[str, Any]) -> list[str]:
    return [ACK_PREFIX, ack["id"], ack["ack_for"], ack["responder"], ack["message"],
            str(ack["created_at"]), str(ack["expires_at"])]


def verify(public_key_b64: str, signature_b64: str, data: bytes) -> bool:
    """True only for a valid ECDSA-P256/SHA-256 signature. Inputs are untrusted:
    any decoding problem simply means "not valid"."""
    try:
        key = serialization.load_der_public_key(base64.b64decode(public_key_b64, validate=True))
        if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != "secp256r1":
            return False
        key.verify(base64.b64decode(signature_b64, validate=True), data, ec.ECDSA(hashes.SHA256()))
        return True
    except Exception:  # noqa: BLE001 - InvalidSignature, bad base64, bad DER, ...
        return False


def message_signature_status(m: Mapping[str, Any]) -> str:
    """'unsigned' | 'verified' | 'invalid' (device-key pinning is checked separately)."""
    sig, key = m.get("signature"), m.get("public_key")
    if not sig:
        return "unsigned"
    if not key:
        return "invalid"
    return "verified" if verify(key, sig, canonical(message_fields(m))) else "invalid"


def public_key_b64(key: ec.EllipticCurvePrivateKey) -> str:
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return base64.b64encode(der).decode()


def sign(key: ec.EllipticCurvePrivateKey, data: bytes) -> str:
    """Base64 DER signature (what Java's SHA256withECDSA produces and expects)."""
    return base64.b64encode(key.sign(data, ec.ECDSA(hashes.SHA256()))).decode()


def key_from_seed(seed: str) -> ec.EllipticCurvePrivateKey:
    d = int.from_bytes(hashlib.sha256(seed.encode()).digest(), "big") % (_P256_ORDER - 1) + 1
    return ec.derive_private_key(d, ec.SECP256R1())


@lru_cache
def server_key() -> ec.EllipticCurvePrivateKey:
    """The server's ACK-signing key: from SERVER_KEY_SEED, else a PEM file (created if missing)."""
    s = get_settings()
    if s.server_key_seed:
        return key_from_seed(s.server_key_seed)
    path = Path(s.server_key_path)
    if path.exists():
        key = serialization.load_pem_private_key(path.read_bytes(), password=None)
        assert isinstance(key, ec.EllipticCurvePrivateKey)
        return key
    key = ec.generate_private_key(ec.SECP256R1())
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    log.warning("Generated a new server signing key at %s (set SERVER_KEY_SEED in production)", path.resolve())
    return key
