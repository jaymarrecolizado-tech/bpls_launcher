"""Loading and saving the vault, plus the unlocked in-memory session."""
from __future__ import annotations

import json
import os
import shutil
import tempfile

from .models import LoginRecord
from .vault import (
    DEFAULT_KDF,
    VaultError,
    WrongPassword,
    decrypt_payload_with_key,
    derive_key,
    encrypt_with_key,
)

__all__ = ["Vault", "VaultError", "WrongPassword"]


class Vault:
    """An unlocked vault. Records live in memory; every change is saved at once.

    The Argon2id-derived key is cached after unlock/create, so saves only pay
    for a fresh GCM nonce, not a fresh derivation. The key is replaced (with a
    fresh salt) only when the master password changes.
    """

    def __init__(self, path: str, password: str, records: list[LoginRecord],
                 key: bytes | None = None, salt: bytes | None = None,
                 kdf: dict | None = None):
        self.path = path
        self._password = password
        self.records = records
        self._kdf = dict(kdf or DEFAULT_KDF)
        if key is None:
            salt = salt or os.urandom(16)
            key = derive_key(password, salt, self._kdf)
        self._key = key
        self._salt = salt if salt is not None else os.urandom(16)

    # -- lifecycle ----------------------------------------------------
    @classmethod
    def exists(cls, path: str) -> bool:
        return os.path.exists(path)

    @classmethod
    def create(cls, path: str, password: str) -> "Vault":
        if os.path.exists(path):
            raise VaultError("A vault already exists at that location.")
        vault = cls(path, password, [])
        vault.save()
        return vault

    @classmethod
    def _open_file(cls, path: str, password: str) -> "Vault":
        try:
            with open(path, "r", encoding="utf-8") as fh:
                document = json.load(fh)
        except ValueError as exc:  # JSONDecodeError / UnicodeDecodeError
            raise VaultError("The vault file is damaged.") from exc
        if not isinstance(document, dict):
            raise VaultError("The vault file is damaged.")
        payload, key, salt, kdf = decrypt_payload_with_key(password, document)
        records = [LoginRecord.from_dict(d) for d in payload.get("records", [])]
        return cls(path, password, records, key=key, salt=salt, kdf=kdf)

    @classmethod
    def open(cls, path: str, password: str) -> "Vault":
        """Open the vault, falling back to the last-known-good backup if damaged."""
        try:
            return cls._open_file(path, password)
        except WrongPassword:
            raise  # never fall back on a wrong password: the .bak may predate a password change
        except (VaultError, OSError) as main_exc:
            backup = path + ".bak"
            if os.path.exists(backup):
                try:
                    vault = cls._open_file(backup, password)
                except (VaultError, OSError):
                    pass
                else:
                    vault.path = path  # next save heals the main file
                    return vault
            raise main_exc

    def lock(self) -> None:
        """Drop the password, key, and all records from memory."""
        self._password = ""
        self._key = b""
        self._salt = b""
        self.records = []

    def change_password(self, current: str, new: str) -> None:
        if current != self._password:
            raise WrongPassword("That is not the current master password.")
        self._salt = os.urandom(16)
        self._key = derive_key(new, self._salt, self._kdf)
        self._password = new
        self.save()

    # -- persistence --------------------------------------------------
    def save(self) -> None:
        payload = {"records": [r.to_dict() for r in self.records]}
        document = encrypt_with_key(self._key, self._salt, payload, self._kdf)
        directory = os.path.dirname(os.path.abspath(self.path)) or "."
        os.makedirs(directory, exist_ok=True)  # first run: the folder may not exist yet
        fd, tmp = tempfile.mkstemp(prefix=".vault-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(document, fh, ensure_ascii=False)
            if os.path.exists(self.path):
                try:
                    shutil.copyfile(self.path, self.path + ".bak")
                except OSError:
                    pass  # backup is best-effort; the atomic replace below still protects us
            os.replace(tmp, self.path)  # atomic on Windows and macOS
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # -- record helpers -------------------------------------------------
    def add(self, record: LoginRecord) -> None:
        self.records.append(record)
        self.save()

    def update(self) -> None:
        self.save()

    def remove(self, record_id: str) -> None:
        self.records = [r for r in self.records if r.id != record_id]
        self.save()

    def get(self, record_id: str) -> LoginRecord | None:
        for record in self.records:
            if record.id == record_id:
                return record
        return None

    def categories(self) -> list[str]:
        return sorted({r.category for r in self.records if r.category})
