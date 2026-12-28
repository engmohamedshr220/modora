"""Fernet encryption store for workspace payment gateway credentials and webhook secrets."""

import json

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings

from apps.payments.domain.errors import PaymentUnavailableError


class FernetGatewaySecretStore:
    def __init__(self, key: str | bytes | None = None):
        self._key = key

    def _fernet(self) -> Fernet:
        raw = self._key if self._key is not None else settings.PAYMENT_GATEWAY_SECRET_KEY
        if not raw:
            raise PaymentUnavailableError("Missing payment gateway secret encryption key.")
        try:
            return Fernet(raw.encode("ascii") if isinstance(raw, str) else raw)
        except (ValueError, TypeError) as error:
            raise PaymentUnavailableError(
                "Invalid payment gateway secret encryption key."
            ) from error

    def encrypt_secret(self, plaintext: str) -> str:
        return self._fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt_secret(self, ciphertext: str) -> str:
        try:
            return self._fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError, TypeError) as error:
            raise PaymentUnavailableError("Unable to decrypt payment gateway secret.") from error

    def encrypt_credentials(self, credentials: dict[str, str]) -> str:
        payload = json.dumps(credentials, separators=(",", ":"), sort_keys=True)
        return self.encrypt_secret(payload)

    def decrypt_credentials(self, ciphertext: str) -> dict[str, str]:
        raw = self.decrypt_secret(ciphertext)
        try:
            data = json.loads(raw)
        except ValueError as error:
            raise PaymentUnavailableError("Corrupted payment gateway credentials.") from error
        if not isinstance(data, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in data.items()
        ):
            raise PaymentUnavailableError("Corrupted payment gateway credentials.")
        return data
