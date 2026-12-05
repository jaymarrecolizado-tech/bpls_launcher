"""Vault encryption: Argon2id key derivation + AES-256-GCM authenticated encryption.

The vault file on disk is a JSON document with no plaintext secrets. The key is
derived from the master password (never stored); a wrong password fails the GCM
integrity check, which also covers a corrupted or tampered file.

Version 2 binds the header (format/version/KDF params) as GCM associated data,
so tampering with the stored KDF parameters is detected. Version 1 documents
(no AAD) still decrypt, so existing vaults migrate on their next save. The KDF
parameters written in the document are honored on decrypt (bounds-checked),
not the current defaults.
"""
from __future__ import annotations

import base64
import json
import os

from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FORMAT = "portal-launcher-vault"
VERSION = 1        # legacy: no associated data
VERSION2 = 2       # header bound as GCM associated data

# Argon2id: 64 MiB, 3 passes, 2 lanes - fast enough to unlock interactively,
# expensive enough to make offline guessing costly.
DEFAULT_KDF = {"time_cost": 3, "memory_cost_kib": 65536, "parallelism": 2}

# Bounds for KDF parameters read back from a vault document.
_KDF_LIMITS = {"time_cost": (1, 20), "memory_cost_kib": (1024, 1048576),
               "parallelism": (1, 16)}


class VaultError(Exception):
    pass


class WrongPassword(VaultError):
    pass


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def derive_key(password: str, salt: bytes, kdf: dict | None = None) -> bytes:
    kdf = kdf or DEFAULT_KDF
    return hash_secret_raw(
        secret=password.encode("utf-8"),
        salt=salt,
        time_cost=int(kdf["time_cost"]),
        memory_cost=int(kdf["memory_cost_kib"]),
        parallelism=int(kdf["parallelism"]),
        hash_len=32,
        type=Type.ID,
    )


def _kdf_from_document(document: dict) -> dict:
    """KDF parameters stored in a vault document, validated against sane bounds."""
    try:
        stored = document["kdf"]
        params = {name: int(stored[key]) for name, key in (
            ("time_cost", "time_cost"),
            ("memory_cost_kib", "memory_cost_kib"),
            ("parallelism", "parallelism"),
        )}
    except (KeyError, TypeError, ValueError) as exc:
        raise VaultError("The vault file is damaged.") from exc
    for name, (lo, hi) in _KDF_LIMITS.items():
        if not lo <= params[name] <= hi:
            raise VaultError("The vault file is damaged.")
    return params


def _aad(format_: str, version: int, kdf_document: dict) -> bytes:
    header = {"format": format_, "version": version, "kdf": kdf_document}
    return json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")


def encrypt_with_key(key: bytes, salt: bytes, payload: dict,
                     kdf: dict | None = None) -> dict:
    """Build a version-2 vault document with an already-derived key."""
    kdf = kdf or DEFAULT_KDF
    kdf_document = {
        "type": "argon2id",
        "salt_b64": _b64(salt),
        "time_cost": int(kdf["time_cost"]),
        "memory_cost_kib": int(kdf["memory_cost_kib"]),
        "parallelism": int(kdf["parallelism"]),
    }
    nonce = os.urandom(12)
    plaintext = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    ciphertext = AESGCM(key).encrypt(
        nonce, plaintext, _aad(FORMAT, VERSION2, kdf_document))
    return {
        "format": FORMAT,
        "version": VERSION2,
        "kdf": kdf_document,
        "nonce_b64": _b64(nonce),
        "ciphertext_b64": _b64(ciphertext),
    }


def encrypt_payload(password: str, payload: dict) -> dict:
    """Build a vault document for `payload` (fresh salt, key derived from password)."""
    salt = os.urandom(16)
    return encrypt_with_key(derive_key(password, salt), salt, payload)


def decrypt_payload_with_key(password: str, document: dict) -> tuple[dict, bytes, bytes, dict]:
    """Decrypt and return (payload, key, salt, kdf params) so callers can cache the key."""
    if document.get("format") != FORMAT:
        raise VaultError("This file is not a Portal Launcher vault.")
    version = document.get("version", VERSION)
    if version not in (VERSION, VERSION2):
        raise VaultError("This vault was written by a newer version of Portal Launcher.")
    try:
        salt = _unb64(document["kdf"]["salt_b64"])
        nonce = _unb64(document["nonce_b64"])
        ciphertext = _unb64(document["ciphertext_b64"])
    except (KeyError, TypeError, ValueError) as exc:
        raise VaultError("The vault file is damaged.") from exc
    if len(salt) < 8 or len(nonce) != 12:
        raise VaultError("The vault file is damaged.")
    kdf = _kdf_from_document(document)
    key = derive_key(password, salt, kdf)
    aad = _aad(FORMAT, VERSION2, document["kdf"]) if version == VERSION2 else None
    try:
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, aad)
    except InvalidTag as exc:
        raise WrongPassword("Wrong password, or the vault file is corrupted.") from exc
    try:
        payload = json.loads(plaintext.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise VaultError("The vault file is damaged.") from exc
    if not isinstance(payload, dict):
        raise VaultError("The vault file is damaged.")
    return payload, key, salt, kdf


def decrypt_payload(password: str, document: dict) -> dict:
    payload, _key, _salt, _kdf = decrypt_payload_with_key(password, document)
    return payload
