import re
import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import DatabaseError, transaction
from django.utils import timezone

from apps.identity.application.ports import (
    AdmissionPort,
    CredentialsPort,
    DependencyUnavailable,
    InvalidVerification,
    PublisherPort,
    RateLimited,
)
from apps.identity.domain.policies import CODE_LIFETIME_SECONDS, verification_eligible
from apps.identity.models import EmailVerificationChallenge, PlatformAccount


class RegistrationService:
    def __init__(
        self,
        credentials: CredentialsPort,
        admission: AdmissionPort,
        publisher: PublisherPort,
        enabled: bool,
    ):
        self.credentials = credentials
        self.admission = admission
        self.publisher = publisher
        self.enabled = enabled

    def admit(self, operation, source, address):
        if not self.enabled:
            raise DependencyUnavailable
        result = self.admission.admit(operation, source, address)
        if not result.allowed:
            raise RateLimited(result.retry_after)

    def issue(self, email, locale, source, operation):
        if operation not in ("request", "resend"):
            raise ValueError("Invalid issuance operation")
        recipient, address = self.credentials.validate_email(email)
        self.admit(operation, source, address)
        generation = uuid.uuid4()
        ciphertext = self.credentials.protect(self.credentials.new_code(), str(generation), address)
        now = timezone.now()
        values = {
            "email": recipient,
            "locale": locale,
            "generation": generation,
            "encrypted_code": ciphertext,
            "issued_at": now,
            "expires_at": now + timedelta(seconds=CODE_LIFETIME_SECONDS),
            "consumed_at": None,
            "delivery_state": "pending",
            "attempt_count": 0,
            "next_attempt_at": now,
            "lease_id": None,
            "lease_until": None,
        }
        try:
            with transaction.atomic():
                # The unique address handles concurrent first inserts; existing rows are locked.
                row, created = EmailVerificationChallenge.objects.select_for_update().get_or_create(
                    canonical_email=address, defaults=values
                )
                if not created:
                    for key, value in values.items():
                        setattr(row, key, value)
                    row.save(update_fields=list(values))
                transaction.on_commit(lambda: self.wake(str(generation)))
        except DatabaseError as error:
            raise DependencyUnavailable from error

    def wake(self, generation):
        try:
            self.publisher.publish(generation)
        except DependencyUnavailable:
            # The periodic sweep owns recovery of committed work.
            return

    def valid_proof(self, row, code, address):
        if (
            not row
            or not verification_eligible(
                expires_at=row.expires_at, consumed_at=row.consumed_at, now=timezone.now()
            )
            or not row.encrypted_code
            or not re.fullmatch(r"[A-Za-z0-9_-]{24}", code)
        ):
            return False
        return self.credentials.matches(row.encrypted_code, code, str(row.generation), address)

    def complete(self, email, code, password, source):
        recipient, address = self.credentials.validate_email(email)
        self.admit("complete", source, address)
        try:
            row = EmailVerificationChallenge.objects.filter(canonical_email=address).first()
            if (
                not self.valid_proof(row, code, address)
                or PlatformAccount.objects.filter(canonical_email=address).exists()
            ):
                raise InvalidVerification
            generation = row.generation
            password = self.credentials.validate_password(password, recipient)
            password_hash = self.credentials.hash_password(password)
            with transaction.atomic():
                locked = (
                    EmailVerificationChallenge.objects.select_for_update()
                    .filter(canonical_email=address)
                    .first()
                )
                if (
                    not locked
                    or locked.generation != generation
                    or not self.valid_proof(locked, code, address)
                    or PlatformAccount.objects.filter(canonical_email=address).exists()
                ):
                    raise InvalidVerification
                now = timezone.now()
                credential = get_user_model().objects.create(
                    username=uuid.uuid4().hex, password=password_hash
                )
                PlatformAccount.objects.create(
                    credential=credential,
                    email=recipient,
                    canonical_email=address,
                    verified_at=now,
                    created_at=now,
                    updated_at=now,
                )
                locked.consumed_at = now
                locked.encrypted_code = ""
                locked.delivery_state = "suppressed"
                locked.lease_id = locked.lease_until = locked.next_attempt_at = None
                locked.save(
                    update_fields=[
                        "consumed_at",
                        "encrypted_code",
                        "delivery_state",
                        "lease_id",
                        "lease_until",
                        "next_attempt_at",
                    ]
                )
        except DatabaseError as error:
            raise DependencyUnavailable from error
