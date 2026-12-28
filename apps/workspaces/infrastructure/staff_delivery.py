"""Infrastructure adapters for staff invitation tokens, Fernet storage, SMTP, and Celery."""

from __future__ import annotations

import hashlib
import json
import secrets
from contextlib import suppress

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.mail import send_mail

from apps.workspaces.application.staff_delivery import StaffMailDeliveryFailed
from apps.workspaces.domain.staff import TOKEN_PREFIX, validate_invitation_token_syntax


class StaffInvitationTokens:
    @staticmethod
    def create() -> tuple[str, str]:
        token = f"{TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        return token, digest

    @staticmethod
    def digest(token: str) -> str:
        validated = validate_invitation_token_syntax(token)
        return hashlib.sha256(validated.encode("ascii")).hexdigest()


class StaffInvitationTokenCipher:
    def __init__(self, key: str):
        self.fernet = Fernet(key.encode("ascii")) if key else None

    def protect(self, invitation_id: str, canonical_email: str, token: str) -> str:
        if self.fernet is None:
            raise RuntimeError("Missing staff invitation encryption key.")
        payload = json.dumps(
            [str(invitation_id), canonical_email, token],
            separators=(",", ":"),
        ).encode("utf-8")
        return self.fernet.encrypt(payload).decode("ascii")

    def reveal(self, invitation_id: str, canonical_email: str, encrypted_token: str) -> str:
        if self.fernet is None or not encrypted_token:
            raise ValueError("token_unavailable")
        try:
            raw = self.fernet.decrypt(encrypted_token.encode("ascii"))
            stored_id, stored_email, token = json.loads(raw.decode("utf-8"))
        except (InvalidToken, ValueError, TypeError, UnicodeError) as error:
            raise ValueError("token_unavailable") from error
        if stored_id != str(invitation_id) or stored_email != canonical_email:
            raise ValueError("token_unavailable")
        return validate_invitation_token_syntax(token)


class SmtpStaffInvitationMailAdapter:
    def __init__(self, *, enabled: bool, from_email: str):
        self.enabled = enabled
        self.from_email = from_email

    def send(self, *, recipient: str, subject: str, body: str) -> None:
        if not self.enabled:
            raise StaffMailDeliveryFailed("mail_disabled")
        try:
            send_mail(
                subject=subject,
                message=body,
                from_email=self.from_email,
                recipient_list=[recipient],
                fail_silently=False,
            )
        except Exception as error:  # noqa: BLE001
            raise StaffMailDeliveryFailed("smtp_unavailable") from error


class CeleryStaffInvitationBroker:
    @staticmethod
    def enqueue(invitation_id: str) -> None:
        from apps.workspaces.tasks import deliver_staff_invitation

        with suppress(Exception):
            # Periodic sweep recovers missed broker publishes.
            deliver_staff_invitation.delay(str(invitation_id))


def default_staff_invitation_key() -> str:
    return getattr(settings, "STAFF_INVITATION_TOKEN_KEY", "") or getattr(
        settings, "REGISTRATION_CODE_KEY", ""
    )
