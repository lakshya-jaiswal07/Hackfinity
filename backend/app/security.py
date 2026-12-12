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
import json
import logging
import os
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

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


def _load_or_create(seed: str, path_str: str, what: str) -> ec.EllipticCurvePrivateKey:
    if seed:
        return key_from_seed(seed)
    path = Path(path_str)
    if path.exists():
        key = serialization.load_pem_private_key(path.read_bytes(), password=None)
        assert isinstance(key, ec.EllipticCurvePrivateKey)
        return key
    key = ec.generate_private_key(ec.SECP256R1())
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    log.warning("Generated a new server %s key at %s (set SERVER_KEY_SEED in production)", what, path.resolve())
    return key


@lru_cache
def server_key() -> ec.EllipticCurvePrivateKey:
    """The server's ACK-signing key: from SERVER_KEY_SEED, else a PEM file (created if missing)."""
    s = get_settings()
    return _load_or_create(s.server_key_seed, s.server_key_path, "signing")


@lru_cache
def encryption_key() -> ec.EllipticCurvePrivateKey:
    """Separate key that phones encrypt SOS location + note to (never reuse the signing key for ECDH)."""
    s = get_settings()
    return _load_or_create(s.server_key_seed + "|enc" if s.server_key_seed else "", s.server_enc_key_path, "encryption")


# ---------- sealed fields (ECIES: P-256 ECDH + HKDF-SHA256 + AES-256-GCM) ----------
# blob = base64( 0x01 | ephemeral public point, uncompressed (65 bytes) | nonce (12) | ciphertext+tag )
# key  = HKDF-SHA256(ikm = ECDH x-coordinate, salt = ephemeral point, info = SEAL_INFO, 32 bytes)
# AAD  = the message id (UTF-8), so a sealed blob can't be moved onto another message.
# plaintext = JSON {"lat": .., "lng": .., "note": ..}. Must match android/.../security/Sealer.kt.
SEAL_INFO = b"crisisnet-seal-v1"
SEALED_FIELDS = ("lat", "lng", "note")


class SealError(ValueError):
    pass


def _seal_key(shared: bytes, point: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=point, info=SEAL_INFO).derive(shared)


def seal(server_public: ec.EllipticCurvePublicKey, msg_id: str, fields: Mapping[str, Any]) -> str:
    """Python twin of the phone's sealing (used by tests and the simulator)."""
    eph = ec.generate_private_key(ec.SECP256R1())
    point = eph.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    nonce = os.urandom(12)
    ct = AESGCM(_seal_key(eph.exchange(ec.ECDH(), server_public), point)).encrypt(
        nonce, json.dumps(dict(fields)).encode(), msg_id.encode())
    return base64.b64encode(b"\x01" + point + nonce + ct).decode()


def unseal(blob_b64: str, msg_id: str) -> dict[str, Any]:
    """Decrypt a sealed blob into {lat, lng, note}. Raises SealError on anything wrong."""
    try:
        raw = base64.b64decode(blob_b64, validate=True)
        if len(raw) < 1 + 65 + 12 + 16 or raw[0] != 1:
            raise SealError("bad sealed format")
        point, nonce, ct = raw[1:66], raw[66:78], raw[78:]
        peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
        key = _seal_key(encryption_key().exchange(ec.ECDH(), peer), point)
        data = json.loads(AESGCM(key).decrypt(nonce, ct, msg_id.encode()))
    except SealError:
        raise
    except Exception as e:  # noqa: BLE001 - InvalidTag, bad base64/point/JSON, ...
        raise SealError("cannot decrypt sealed fields") from e
    if not isinstance(data, dict):
        raise SealError("sealed payload is not an object")
    return {k: data.get(k) for k in SEALED_FIELDS}
