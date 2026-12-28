import base64
import binascii
import contextlib
import hashlib
import os
import stat
import tempfile
from collections.abc import Iterable
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from apps.legal.application.ports import StoredDocumentStream
from apps.legal.domain.document_validation import validate_storage_key
from apps.legal.domain.errors import (
    DocumentPayloadTooLarge,
    InvalidLegalInput,
    LegalNotFound,
    LegalUnavailable,
)

_FILE_VERSION = b"MODORA-LEGAL\x01"
_NONCE_BYTES = 12
_AUTHENTICATION_TAG_BYTES = 16
_HEADER_BYTES = len(_FILE_VERSION) + _NONCE_BYTES
_ENCRYPTED_OVERHEAD = _HEADER_BYTES + _AUTHENTICATION_TAG_BYTES


class LocalPrivateDocumentStorage:
    """Private local storage with authenticated encryption for new documents."""

    def __init__(self, root: str | Path, *, encryption_key: str, max_bytes: int):
        self.root = Path(root)
        self._encryption_key = encryption_key
        self.max_bytes = max_bytes

    def _cipher(self) -> AESGCM:
        try:
            key = base64.b64decode(self._encryption_key, altchars=b"-_", validate=True)
            if len(key) != 32:
                raise ValueError("Expected a 32-byte legal document key.")
            return AESGCM(key)
        except (binascii.Error, ValueError) as error:
            raise LegalUnavailable from error

    def _root_resolved(self) -> Path:
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        return self.root.resolve(strict=True)

    def _reject_symlink_components(self, root_resolved: Path, storage_key: str) -> None:
        current = root_resolved
        for part in storage_key.split("/"):
            current = current / part
            if current.is_symlink():
                raise ValueError("Symlink detected in document storage path.")

    def _resolve_target(self, storage_key: str) -> Path:
        key = validate_storage_key(storage_key)
        root_resolved = self._root_resolved()
        self._reject_symlink_components(root_resolved, key)
        candidate = root_resolved / key
        if not candidate.resolve(strict=False).is_relative_to(root_resolved):
            raise ValueError("Document storage path escapes storage root.")
        return candidate

    def write_stream(
        self,
        storage_key: str,
        chunks: Iterable[bytes],
        *,
        max_bytes: int,
    ) -> tuple[int, str]:
        key = validate_storage_key(storage_key)
        if not key.endswith(".enc"):
            raise ValueError("New documents require an encrypted storage key.")
        cipher = self._cipher()
        plaintext = bytearray()
        byte_limit = min(max_bytes, self.max_bytes)
        try:
            for chunk in chunks:
                if len(plaintext) + len(chunk) > byte_limit:
                    raise DocumentPayloadTooLarge
                plaintext.extend(chunk)
            if not plaintext:
                raise InvalidLegalInput([("file", "invalid")])

            nonce = os.urandom(_NONCE_BYTES)
            ciphertext = cipher.encrypt(nonce, plaintext, _FILE_VERSION + key.encode("ascii"))

            target = self._resolve_target(key)
            parent = target.parent
            parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            # Repeat containment checks after creating parent directories.
            target = self._resolve_target(key)
            fd, tmp_path = tempfile.mkstemp(dir=parent, prefix=".tmp-")
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(_FILE_VERSION)
                    handle.write(nonce)
                    handle.write(ciphertext)
                os.replace(tmp_path, target)
            finally:
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(tmp_path)
        except OSError as error:
            raise LegalUnavailable from error
        return len(plaintext), hashlib.sha256(plaintext).hexdigest()

    def open_stream(
        self,
        storage_key: str,
        *,
        chunk_size: int = 65536,
    ) -> StoredDocumentStream:
        encrypted = storage_key.endswith(".enc")
        overhead = _ENCRYPTED_OVERHEAD if encrypted else 0
        cipher = self._cipher() if encrypted else None
        try:
            target = self._resolve_target(storage_key)
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            with os.fdopen(os.open(target, flags), "rb") as handle:
                stat_info = os.fstat(handle.fileno())
                if not stat.S_ISREG(stat_info.st_mode):
                    raise LegalNotFound
                if not overhead < stat_info.st_size <= self.max_bytes + overhead:
                    raise LegalUnavailable
                stored = handle.read(self.max_bytes + overhead + 1)
                if len(stored) != stat_info.st_size:
                    raise LegalUnavailable
        except FileNotFoundError as error:
            raise LegalNotFound from error
        except OSError as error:
            raise LegalUnavailable from error

        if cipher is None:
            plaintext = stored
        else:
            if not stored.startswith(_FILE_VERSION):
                raise LegalUnavailable
            nonce = stored[len(_FILE_VERSION) : _HEADER_BYTES]
            try:
                plaintext = cipher.decrypt(
                    nonce,
                    stored[_HEADER_BYTES:],
                    _FILE_VERSION + storage_key.encode("ascii"),
                )
            except InvalidTag as error:
                raise LegalUnavailable from error
        return StoredDocumentStream(
            chunks=(
                plaintext[offset : offset + chunk_size]
                for offset in range(0, len(plaintext), chunk_size)
            ),
            size_bytes=len(plaintext),
        )

    def delete(self, storage_key: str) -> None:
        with contextlib.suppress(OSError, ValueError):
            self._resolve_target(storage_key).unlink()
