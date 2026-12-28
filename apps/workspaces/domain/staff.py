"""Pure domain rules for workspace staff invitations, membership revocation, and emails."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

OWNER_ROLE = "owner"
INVITABLE_ROLES = ("receptionist", "provider")
ALL_ROLES = ("owner", "receptionist", "provider")
INVITATION_STATUSES = ("pending", "accepted", "revoked", "expired")
MEMBERSHIP_STATUSES = ("active", "revoked")
DELIVERY_STATES = ("pending", "sending", "sent", "exhausted", "suppressed")

MAX_DELIVERY_ATTEMPTS = 5
DELIVERY_BACKOFF_SECONDS = (60, 300, 1800, 7200)
STALE_SENDING_SECONDS = 120
INVITATION_LIFETIME_DAYS = 7

TOKEN_PREFIX = "msi_"  # noqa: S105
TOKEN_PATTERN = re.compile(r"^msi_[A-Za-z0-9_-]{43}$", re.ASCII)

_ROLE_LABELS = {
    "en": {
        "owner": "Owner",
        "receptionist": "Receptionist",
        "provider": "Provider",
    },
    "ar": {
        "owner": "مالك",
        "receptionist": "موظف استقبال",
        "provider": "مقدم خدمة",
    },
}


def validate_invitable_role(value) -> str:
    if not isinstance(value, str) or value not in INVITABLE_ROLES:
        raise ValueError("role")
    return value


def validate_invitation_locale(value, default_locale: str) -> str:
    if value is None:
        if default_locale in ("ar", "en"):
            return default_locale
        return "en"
    if not isinstance(value, str) or value not in ("ar", "en"):
        raise ValueError("locale")
    return value


def validate_invitation_token_syntax(value) -> str:
    if not isinstance(value, str) or not TOKEN_PATTERN.fullmatch(value):
        raise ValueError("token")
    return value


def validate_membership_status_filter(value) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or value not in MEMBERSHIP_STATUSES:
        raise ValueError("status")
    return value


def validate_invitation_status_filter(value) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or value not in INVITATION_STATUSES:
        raise ValueError("status")
    return value


def effective_invitation_status(stored_status: str, expires_at: datetime, now: datetime) -> str:
    if stored_status == "pending" and now >= expires_at:
        return "expired"
    return stored_status


def ensure_invitation_revocable(stored_status: str, expires_at: datetime, now: datetime) -> None:
    if effective_invitation_status(stored_status, expires_at, now) != "pending":
        raise ValueError("invalid_state_transition")


def ensure_invitation_acceptable(stored_status: str, expires_at: datetime, now: datetime) -> None:
    if effective_invitation_status(stored_status, expires_at, now) != "pending":
        raise ValueError("invalid_state_transition")


def ensure_membership_revocable(role: str, status: str, *, is_workspace_owner: bool) -> None:
    if role == OWNER_ROLE or is_workspace_owner or status != "active":
        raise ValueError("invalid_state_transition")


def next_delivery_retry_at(attempt_count: int, now: datetime) -> datetime | None:
    if attempt_count < 1 or attempt_count >= MAX_DELIVERY_ATTEMPTS:
        return None
    index = min(attempt_count - 1, len(DELIVERY_BACKOFF_SECONDS) - 1)
    return now + timedelta(seconds=DELIVERY_BACKOFF_SECONDS[index])


def render_staff_invitation_email(
    locale: str,
    *,
    workspace_name: str,
    role: str,
    accept_url: str,
    token: str,
    expires_at_utc: str,
) -> tuple[str, str]:
    lang = "ar" if locale == "ar" else "en"
    role_label = _ROLE_LABELS[lang].get(role, role)
    if lang == "ar":
        subject = f"دعوة للانضمام إلى {workspace_name} على مودورا"
        body = (
            f"مرحباً،\n\n"
            f'تمت دعوتك للانضمام إلى مساحة العمل "{workspace_name}" بدور: {role_label}.\n\n'
            f"لقبول الدعوة، افتح الرابط التالي:\n{accept_url}\n\n"
            f"أو أدخل رمز الدعوة التالي يدوياً في صفحة قبول الدعوة:\n{token}\n\n"
            f"تنتهي صلاحية هذه الدعوة في: {expires_at_utc}\n"
            f"إذا لم تكن تتوقع هذه الدعوة، يمكنك تجاهل هذه الرسالة بأمان.\n"
        )
        return subject, body
    subject = f"Invitation to join {workspace_name} on Modora"
    body = (
        f"Hello,\n\n"
        f'You have been invited to join "{workspace_name}" as a {role_label}.\n\n'
        f"To accept this invitation, open the link below:\n{accept_url}\n\n"
        f"Or enter this invitation code manually on the accept invitation page:\n{token}\n\n"
        f"This invitation expires at: {expires_at_utc}\n"
        f"If you were not expecting this invitation, you can safely ignore this email.\n"
    )
    return subject, body
