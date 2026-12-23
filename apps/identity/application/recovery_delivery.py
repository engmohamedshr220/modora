import uuid

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.identity.application.ports import DependencyUnavailable
from apps.identity.application.recovery import proof_context, snapshot
from apps.identity.domain.recovery_policy import LEASE_LIFETIME, RETENTION, next_delivery
from apps.identity.models import PasswordRecoveryChallenge as Challenge


def deadline(row):
    return row.notice_expires_at if row.consumed_at else row.expires_at


class RecoveryDeliveryService:
    def __init__(self, credentials, mail, publisher, enabled):
        self.credentials = credentials
        self.mail = mail
        self.publisher = publisher
        self.enabled = enabled

    @staticmethod
    def stop(row, state):
        row.delivery_state = state
        row.lease_id = row.lease_until = row.next_attempt_at = None
        row.save(
            update_fields=[
                "delivery_state",
                "lease_id",
                "lease_until",
                "next_attempt_at",
                "encrypted_code",
            ]
        )

    def claim(self, generation):
        with transaction.atomic():
            row = Challenge.objects.select_for_update().filter(generation=generation).first()
            now = timezone.now()
            if not row:
                return None
            due = (row.delivery_state == "pending" and row.next_attempt_at <= now) or (
                row.delivery_state == "leased" and row.lease_until <= now
            )
            if not due:
                return None
            if deadline(row) <= now:
                row.encrypted_code = ""
                self.stop(row, "suppressed")
                return None
            if not row.consumed_at:
                account = row.account
                current = snapshot(account.canonical_email)
                if (
                    not current
                    or not current.eligible
                    or current.account_id != row.account_id
                    or current.email != row.email
                ):
                    row.encrypted_code = ""
                    self.stop(row, "suppressed")
                    return None
            if row.attempt_count >= 3:
                self.stop(row, "failed")
                return None
            row.delivery_state = "leased"
            row.lease_id = uuid.uuid4()
            row.lease_until = now + LEASE_LIFETIME
            row.next_attempt_at = None
            row.attempt_count += 1
            row.save(
                update_fields=[
                    "delivery_state",
                    "lease_id",
                    "lease_until",
                    "next_attempt_at",
                    "attempt_count",
                ]
            )
            return row

    def deliver(self, generation):
        if not self.enabled:
            return
        row = self.claim(generation)
        if not row:
            return
        try:
            if row.consumed_at:
                self.mail.send_reset_notice(row.email, row.locale, row.consumed_at)
            else:
                address = row.account.canonical_email
                code = self.credentials.reveal(
                    row.encrypted_code, proof_context(row.generation), address
                )
                self.mail.send_recovery_code(row.email, code, row.locale)
        except DependencyUnavailable:
            succeeded = False
        else:
            succeeded = True
        self.finish(row, succeeded)

    def finish(self, claimed, succeeded):
        with transaction.atomic():
            row = (
                Challenge.objects.select_for_update()
                .filter(
                    generation=claimed.generation,
                    lease_id=claimed.lease_id,
                    delivery_state="leased",
                )
                .first()
            )
            if not row:
                return
            now = timezone.now()
            if deadline(row) <= now:
                row.encrypted_code = ""
                self.stop(row, "suppressed")
            elif succeeded:
                self.stop(row, "sent")
            else:
                retry = next_delivery(row.attempt_count, now, deadline(row))
                if retry is None:
                    self.stop(row, "failed")
                else:
                    row.delivery_state = "pending"
                    row.lease_id = row.lease_until = None
                    row.next_attempt_at = retry
                    row.save(
                        update_fields=[
                            "delivery_state",
                            "lease_id",
                            "lease_until",
                            "next_attempt_at",
                        ]
                    )

    def sweep(self):
        now = timezone.now()
        cutoff = now - RETENTION
        with transaction.atomic():
            stale = list(
                Challenge.objects.select_for_update(skip_locked=True)
                .filter(
                    Q(consumed_at__isnull=True, expires_at__lte=cutoff)
                    | Q(consumed_at__isnull=False, notice_expires_at__lte=cutoff)
                    | (Q(consumed_at__isnull=True, expires_at__lte=now) & ~Q(encrypted_code=""))
                )
                .order_by("expires_at", "pk")[:100]
            )
            for row in stale:
                if deadline(row) <= cutoff:
                    row.delete()
                else:
                    row.encrypted_code = ""
                    self.stop(row, "suppressed")
        if not self.enabled:
            return 0
        generations = list(
            Challenge.objects.filter(
                Q(delivery_state="pending", next_attempt_at__lte=now)
                | Q(delivery_state="leased", lease_until__lte=now)
            )
            .filter(
                Q(consumed_at__isnull=True, expires_at__gt=now)
                | Q(consumed_at__isnull=False, notice_expires_at__gt=now)
            )
            .order_by("issued_at", "pk")
            .values_list("generation", flat=True)[:100]
        )
        for generation in generations:
            try:
                self.publisher.publish(str(generation))
            except DependencyUnavailable:
                break
        return len(generations)
