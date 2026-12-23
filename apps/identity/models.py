import uuid

from django.conf import settings
from django.db import models


class PlatformAccount(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    credential = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    email = models.EmailField(max_length=254)
    canonical_email = models.CharField(max_length=254, unique=True)
    verified_at = models.DateTimeField()
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    def __str__(self):
        return str(self.id)


class EmailVerificationChallenge(models.Model):
    class DeliveryState(models.TextChoices):
        PENDING = "pending"
        LEASED = "leased"
        SENT = "sent"
        FAILED = "failed"
        SUPPRESSED = "suppressed"

    canonical_email = models.CharField(max_length=254, unique=True)
    email = models.EmailField(max_length=254)
    locale = models.CharField(max_length=2)
    generation = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    encrypted_code = models.TextField(blank=True)
    issued_at = models.DateTimeField()
    expires_at = models.DateTimeField(db_index=True)
    consumed_at = models.DateTimeField(null=True, blank=True)
    delivery_state = models.CharField(max_length=12, choices=DeliveryState.choices)
    attempt_count = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    lease_id = models.UUIDField(null=True, blank=True)
    lease_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["delivery_state", "next_attempt_at"], name="identity_due_work"),
            models.Index(fields=["delivery_state", "lease_until"], name="identity_lease_work"),
        ]

        constraints = [
            models.CheckConstraint(
                condition=models.Q(attempt_count__lte=3), name="identity_attempt_bound"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        delivery_state="leased", lease_id__isnull=False, lease_until__isnull=False
                    )
                    | (
                        ~models.Q(delivery_state="leased")
                        & models.Q(lease_id__isnull=True, lease_until__isnull=True)
                    )
                ),
                name="identity_lease_consistent",
            ),
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("issued_at")),
                name="identity_expiry_after_issue",
            ),
        ]

    def __str__(self):
        return str(self.generation)


class PlatformSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(PlatformAccount, on_delete=models.CASCADE)
    token_digest = models.CharField(max_length=64, unique=True)
    issued_at = models.DateTimeField()
    last_activity_at = models.DateTimeField()
    idle_expires_at = models.DateTimeField(db_index=True)
    absolute_expires_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(issued_at__lte=models.F("last_activity_at"))
                    & models.Q(last_activity_at__lt=models.F("idle_expires_at"))
                    & models.Q(idle_expires_at__lte=models.F("absolute_expires_at"))
                ),
                name="identity_session_deadlines",
            )
        ]

    def __str__(self):
        return str(self.id)


class PasswordRecoveryChallenge(models.Model):
    account = models.ForeignKey(PlatformAccount, on_delete=models.CASCADE)
    generation = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    email = models.EmailField(max_length=254)
    locale = models.CharField(max_length=2)
    encrypted_code = models.TextField(blank=True)
    issued_at = models.DateTimeField()
    expires_at = models.DateTimeField(db_index=True)
    consumed_at = models.DateTimeField(null=True, blank=True)
    notice_expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    delivery_state = models.CharField(
        max_length=12, choices=EmailVerificationChallenge.DeliveryState.choices
    )
    attempt_count = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    lease_id = models.UUIDField(null=True, blank=True)
    lease_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["delivery_state", "next_attempt_at"], name="recovery_due_work"),
            models.Index(fields=["delivery_state", "lease_until"], name="recovery_lease_work"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["account"],
                condition=models.Q(consumed_at__isnull=True),
                name="recovery_active_slot",
            ),
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("issued_at")),
                name="recovery_expiry_order",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(consumed_at__isnull=True, notice_expires_at__isnull=True)
                    | models.Q(
                        consumed_at__isnull=False,
                        notice_expires_at__isnull=False,
                        notice_expires_at__gt=models.F("consumed_at"),
                        encrypted_code="",
                    )
                ),
                name="recovery_notice_consistent",
            ),
            models.CheckConstraint(
                condition=models.Q(locale__in=["en", "ar"]), name="recovery_locale"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    delivery_state__in=["pending", "leased", "sent", "failed", "suppressed"]
                ),
                name="recovery_state",
            ),
            models.CheckConstraint(
                condition=models.Q(attempt_count__lte=3), name="recovery_attempt_bound"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(delivery_state="pending", next_attempt_at__isnull=False)
                    | (~models.Q(delivery_state="pending") & models.Q(next_attempt_at__isnull=True))
                ),
                name="recovery_pending_consistent",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        delivery_state="leased", lease_id__isnull=False, lease_until__isnull=False
                    )
                    | (
                        ~models.Q(delivery_state="leased")
                        & models.Q(lease_id__isnull=True, lease_until__isnull=True)
                    )
                ),
                name="recovery_lease_consistent",
            ),
        ]

    def __str__(self):
        return str(self.generation)
