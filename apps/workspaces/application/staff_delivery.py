"""Two-phase lock-free delivery worker for staff invitation emails."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, timedelta
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from apps.workspaces.domain.staff import (
    MAX_DELIVERY_ATTEMPTS,
    STALE_SENDING_SECONDS,
    effective_invitation_status,
    next_delivery_retry_at,
    render_staff_invitation_email,
)
from apps.workspaces.models import StaffInvitation


class StaffMailDeliveryFailed(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _monotonic(now, current):
    return max(now, current + timedelta(microseconds=1))


@dataclass(frozen=True)
class _ClaimedInvitation:
    id: UUID
    recipient: str
    canonical_email: str
    workspace_name: str
    role: str
    locale: str
    expires_at_utc: str
    token: str
    attempt_count: int


class StaffInvitationDeliveryService:
    def __init__(self, *, token_cipher, mail_adapter, accept_origin: str, clock=None):
        self.token_cipher = token_cipher
        self.mail_adapter = mail_adapter
        self.accept_origin = accept_origin.rstrip("/")
        self.clock = clock or timezone.now

    def deliver(self, invitation_id: str | UUID) -> str:
        claim = self._claim(invitation_id)
        if isinstance(claim, str):
            return claim
        accept_url = f"{self.accept_origin}/accept-invitation#token={claim.token}"
        subject, body = render_staff_invitation_email(
            claim.locale,
            workspace_name=claim.workspace_name,
            role=claim.role,
            accept_url=accept_url,
            token=claim.token,
            expires_at_utc=claim.expires_at_utc,
        )
        try:
            self.mail_adapter.send(recipient=claim.recipient, subject=subject, body=body)
        except StaffMailDeliveryFailed as error:
            return self._record_failure(claim.id, claim.attempt_count, error.code)
        return self._record_success(claim.id)

    def _claim(self, invitation_id: str | UUID) -> _ClaimedInvitation | str:
        now = self.clock()
        with transaction.atomic():
            row = (
                StaffInvitation.objects.select_related("workspace")
                .select_for_update(of=("self",), skip_locked=True)
                .filter(pk=invitation_id)
                .first()
            )
            if row is None:
                return "skipped"
            if row.delivery_state != "pending":
                return "skipped"
            if row.next_delivery_at is not None and row.next_delivery_at > now:
                return "skipped"
            if effective_invitation_status(row.status, row.expires_at, now) != "pending":
                row.delivery_state = "suppressed"
                row.next_delivery_at = None
                row.encrypted_token = ""
                if row.status == "pending" and now >= row.expires_at:
                    row.status = "expired"
                row.updated_at = _monotonic(now, row.updated_at)
                row.save(
                    update_fields=[
                        "status",
                        "delivery_state",
                        "next_delivery_at",
                        "encrypted_token",
                        "updated_at",
                    ]
                )
                return "suppressed"
            try:
                token = self.token_cipher.reveal(
                    str(row.pk), row.canonical_email, row.encrypted_token
                )
            except ValueError:
                row.delivery_state = "exhausted"
                row.next_delivery_at = None
                row.encrypted_token = ""
                row.last_delivery_error_code = "token_unavailable"
                row.updated_at = _monotonic(now, row.updated_at)
                row.save(
                    update_fields=[
                        "delivery_state",
                        "next_delivery_at",
                        "encrypted_token",
                        "last_delivery_error_code",
                        "updated_at",
                    ]
                )
                return "exhausted"
            if row.delivery_attempt_count >= MAX_DELIVERY_ATTEMPTS:
                row.delivery_state = "exhausted"
                row.next_delivery_at = None
                row.encrypted_token = ""
                row.last_delivery_error_code = "attempts_exhausted"
                row.updated_at = _monotonic(now, row.updated_at)
                row.save(
                    update_fields=[
                        "delivery_state",
                        "next_delivery_at",
                        "encrypted_token",
                        "last_delivery_error_code",
                        "updated_at",
                    ]
                )
                return "exhausted"
            row.delivery_state = "sending"
            row.delivery_attempt_count += 1
            row.last_delivery_attempt_at = now
            row.next_delivery_at = None
            row.updated_at = _monotonic(now, row.updated_at)
            row.save(
                update_fields=[
                    "delivery_state",
                    "delivery_attempt_count",
                    "last_delivery_attempt_at",
                    "next_delivery_at",
                    "updated_at",
                ]
            )
            return _ClaimedInvitation(
                id=row.pk,
                recipient=row.email,
                canonical_email=row.canonical_email,
                workspace_name=row.workspace.name,
                role=row.role,
                locale=row.locale,
                expires_at_utc=row.expires_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                token=token,
                attempt_count=row.delivery_attempt_count,
            )

    def _record_success(self, invitation_id: UUID) -> str:
        now = self.clock()
        with transaction.atomic():
            row = (
                StaffInvitation.objects.select_for_update()
                .filter(pk=invitation_id, delivery_state="sending")
                .first()
            )
            if row is None:
                return "skipped"
            row.delivery_state = "sent"
            row.sent_at = now
            row.next_delivery_at = None
            row.encrypted_token = ""
            row.last_delivery_error_code = None
            row.updated_at = _monotonic(now, row.updated_at)
            row.save(
                update_fields=[
                    "delivery_state",
                    "sent_at",
                    "next_delivery_at",
                    "encrypted_token",
                    "last_delivery_error_code",
                    "updated_at",
                ]
            )
            return "sent"

    def _record_failure(self, invitation_id: UUID, attempt_count: int, error_code: str) -> str:
        now = self.clock()
        with transaction.atomic():
            row = (
                StaffInvitation.objects.select_for_update()
                .filter(pk=invitation_id, delivery_state="sending")
                .first()
            )
            if row is None:
                return "skipped"
            if effective_invitation_status(row.status, row.expires_at, now) != "pending":
                row.delivery_state = "suppressed"
                row.next_delivery_at = None
                row.encrypted_token = ""
                row.last_delivery_error_code = error_code[:64]
                if row.status == "pending" and now >= row.expires_at:
                    row.status = "expired"
                row.updated_at = _monotonic(now, row.updated_at)
                row.save(
                    update_fields=[
                        "status",
                        "delivery_state",
                        "next_delivery_at",
                        "encrypted_token",
                        "last_delivery_error_code",
                        "updated_at",
                    ]
                )
                return "suppressed"
            retry_at = next_delivery_retry_at(attempt_count, now)
            row.last_delivery_error_code = error_code[:64]
            if retry_at is None:
                row.delivery_state = "exhausted"
                row.next_delivery_at = None
                row.encrypted_token = ""
                outcome = "exhausted"
            else:
                row.delivery_state = "pending"
                row.next_delivery_at = retry_at
                outcome = "retry"
            row.updated_at = _monotonic(now, row.updated_at)
            row.save(
                update_fields=[
                    "delivery_state",
                    "next_delivery_at",
                    "encrypted_token",
                    "last_delivery_error_code",
                    "updated_at",
                ]
            )
            return outcome

    def sweep(self, *, batch_size: int = 100) -> int:
        now = self.clock()
        stale_cutoff = now - timedelta(seconds=STALE_SENDING_SECONDS)
        with transaction.atomic():
            stale_ids = list(
                StaffInvitation.objects.filter(
                    delivery_state="sending",
                    last_delivery_attempt_at__lte=stale_cutoff,
                )
                .order_by("last_delivery_attempt_at", "pk")
                .values_list("pk", flat=True)[:batch_size]
            )
            if stale_ids:
                StaffInvitation.objects.filter(pk__in=stale_ids, delivery_state="sending").update(
                    delivery_state="pending",
                    next_delivery_at=now,
                    updated_at=now,
                )
        due_ids = list(
            StaffInvitation.objects.filter(
                delivery_state="pending",
                next_delivery_at__lte=now,
            )
            .order_by("next_delivery_at", "pk")
            .values_list("pk", flat=True)[:batch_size]
        )
        processed = 0
        for inv_id in due_ids:
            if self.deliver(inv_id) != "skipped":
                processed += 1
        return processed
