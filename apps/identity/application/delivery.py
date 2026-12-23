import uuid
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.identity.application.ports import DependencyUnavailable
from apps.identity.models import EmailVerificationChallenge as Challenge
from apps.identity.models import PlatformAccount


class DeliveryService:
    def __init__(self, credentials, mail, publisher):
        self.credentials = credentials
        self.mail = mail
        self.publisher = publisher

    def claim(self, generation):
        now = timezone.now()
        with transaction.atomic():
            row = Challenge.objects.select_for_update().filter(generation=generation).first()
            if not row:
                return None
            due = (
                row.delivery_state == "pending"
                and row.next_attempt_at
                and row.next_attempt_at <= now
            ) or (row.delivery_state == "leased" and row.lease_until <= now)
            if not due:
                return None
            if (
                row.expires_at <= now
                or row.consumed_at
                or PlatformAccount.objects.filter(canonical_email=row.canonical_email).exists()
            ):
                self.stop(row, "suppressed")
                return None
            if row.attempt_count >= 3:
                self.stop(row, "failed")
                return None
            row.delivery_state = "leased"
            row.lease_id = uuid.uuid4()
            row.lease_until = now + timedelta(seconds=30)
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

    @staticmethod
    def stop(row, state):
        row.delivery_state = state
        row.lease_id = row.lease_until = row.next_attempt_at = None
        if state == "suppressed":
            row.encrypted_code = ""
        row.save(
            update_fields=[
                "delivery_state",
                "lease_id",
                "lease_until",
                "next_attempt_at",
                "encrypted_code",
            ]
        )

    def deliver(self, generation):
        row = self.claim(generation)
        if not row:
            return
        try:
            code = self.credentials.reveal(
                row.encrypted_code, str(row.generation), row.canonical_email
            )
            self.mail.send(row.email, code, row.locale)
        except DependencyUnavailable:
            succeeded = False
        else:
            succeeded = True
        self.finish(row, succeeded)

    def finish(self, claimed, succeeded):
        now = timezone.now()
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
            if row.expires_at <= now or row.consumed_at:
                self.stop(row, "suppressed")
            elif succeeded:
                self.stop(row, "sent")
            else:
                delay = (15, 45)[min(row.attempt_count - 1, 1)]
                retry_at = now + timedelta(seconds=delay)
                if row.attempt_count >= 3 or retry_at >= row.expires_at:
                    self.stop(row, "failed")
                else:
                    row.delivery_state = "pending"
                    row.lease_id = row.lease_until = None
                    row.next_attempt_at = retry_at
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
        cutoff = now - timedelta(hours=1)
        # Lock and recheck rows before clearing or deleting; replacements retain their data.
        with transaction.atomic():
            stale = list(
                Challenge.objects.select_for_update(skip_locked=True)
                .filter(Q(expires_at__lte=now) | Q(consumed_at__isnull=False))
                .filter(
                    Q(expires_at__lte=cutoff) | Q(consumed_at__lte=cutoff) | ~Q(encrypted_code="")
                )
                .order_by("expires_at")[:100]
            )
            for row in stale:
                if row.expires_at <= cutoff or (row.consumed_at and row.consumed_at <= cutoff):
                    row.delete()
                elif row.expires_at <= now or row.consumed_at:
                    self.stop(row, "suppressed")
        generations = list(
            Challenge.objects.filter(
                Q(delivery_state="pending", next_attempt_at__lte=now)
                | Q(delivery_state="leased", lease_until__lte=now),
                expires_at__gt=now,
                consumed_at__isnull=True,
            )
            .order_by("issued_at")
            .values_list("generation", flat=True)[:100]
        )
        for generation in generations:
            try:
                self.publisher.publish(str(generation))
            except DependencyUnavailable:
                break
        return len(generations)
