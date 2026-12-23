import uuid
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.identity.application.ports import (
    DependencyUnavailable,
    InvalidInput,
    InvalidRecoveryCode,
    InvalidRecoveryPassword,
    PasswordConfirmationMismatch,
    RateLimited,
)
from apps.identity.application.sessions import database_available
from apps.identity.domain.policies import normalize_password
from apps.identity.domain.recovery_policy import (
    NOTICE_LIFETIME,
    RECOVERY_LIFETIME,
    recovery_code_valid,
    recovery_live,
)
from apps.identity.models import PasswordRecoveryChallenge as Challenge
from apps.identity.models import PlatformAccount


@dataclass(frozen=True)
class AccountSnapshot:
    account_id: uuid.UUID
    credential_id: int
    email: str
    address: str
    encoded: str
    eligible: bool


def snapshot(address):
    account = (
        PlatformAccount.objects.select_related("credential").filter(canonical_email=address).first()
    )
    if not account:
        return None
    credential = account.credential
    return AccountSnapshot(
        account.pk,
        credential.pk,
        account.email,
        account.canonical_email,
        credential.password,
        bool(account.verified_at and credential.is_active and credential.has_usable_password()),
    )


def proof_context(generation):
    return f"recovery:{generation}"


class RecoveryService:
    def __init__(self, credentials, password_checker, admission, revoke_account, enabled):
        self.credentials = credentials
        self.password_checker = password_checker
        self.admission = admission
        self.revoke_account = revoke_account
        self.enabled = enabled

    def admit(self, operation, source, address):
        if not self.enabled:
            raise DependencyUnavailable
        result = self.admission.admit(operation, source, address)
        if not result.allowed:
            raise RateLimited(result.retry_after)

    @database_available
    def issue(self, email, locale, source):
        _, address = self.credentials.validate_email(email)
        initial = snapshot(address)
        self.admit("request", source, address)
        generation = uuid.uuid4()
        code = "r_" + self.credentials.new_code()
        ciphertext = self.credentials.protect(code, proof_context(generation), address)
        with transaction.atomic():
            if initial:
                get_user_model().objects.select_for_update().filter(
                    pk=initial.credential_id
                ).first()
            current = snapshot(address)
            row = None
            if initial:
                row = (
                    Challenge.objects.select_for_update()
                    .filter(account_id=initial.account_id, consumed_at__isnull=True)
                    .first()
                )
            if not initial or not initial.eligible or current != initial:
                return
            now = timezone.now()
            values = {
                "generation": generation,
                "email": current.email,
                "locale": locale,
                "encrypted_code": ciphertext,
                "issued_at": now,
                "expires_at": now + RECOVERY_LIFETIME,
                "consumed_at": None,
                "notice_expires_at": None,
                "delivery_state": "pending",
                "attempt_count": 0,
                "next_attempt_at": now,
                "lease_id": None,
                "lease_until": None,
            }
            if row:
                for key, value in values.items():
                    setattr(row, key, value)
                row.save(update_fields=list(values))
            else:
                Challenge.objects.create(account_id=current.account_id, **values)

    def valid_proof(self, row, account, code, address, now):
        return bool(
            row
            and account
            and account.eligible
            and row.account_id == account.account_id
            and row.email == account.email
            and row.encrypted_code
            and recovery_live(row.expires_at, row.consumed_at, now)
            and recovery_code_valid(code)
            and self.credentials.matches(
                row.encrypted_code, code, proof_context(row.generation), address
            )
        )

    @database_available
    def complete(self, email, code, password, password_confirmation, locale, source):
        _, address = self.credentials.validate_email(email)
        self.admit("complete", source, address)
        initial = snapshot(address)
        row = (
            Challenge.objects.filter(
                account_id=initial.account_id, consumed_at__isnull=True
            ).first()
            if initial
            else None
        )
        code = code.strip()
        if not self.valid_proof(row, initial, code, address, timezone.now()):
            raise InvalidRecoveryCode
        password = normalize_password(password)
        confirmation = normalize_password(password_confirmation)
        error = None
        encoded = None
        if password != confirmation:
            error = PasswordConfirmationMismatch
        else:
            try:
                password = self.credentials.validate_password(password, initial.email)
            except InvalidInput:
                error = InvalidRecoveryPassword
            else:
                if self.password_checker.verify_password(password, initial.encoded):
                    error = InvalidRecoveryPassword
                else:
                    encoded = self.credentials.hash_password(password)
        with transaction.atomic():
            credential = (
                get_user_model()
                .objects.select_for_update()
                .filter(pk=initial.credential_id)
                .first()
            )
            locked = Challenge.objects.select_for_update().filter(pk=row.pk).first()
            current = snapshot(address)
            now = timezone.now()
            if (
                not credential
                or current != initial
                or not locked
                or locked.generation != row.generation
                or locked.encrypted_code != row.encrypted_code
                or not self.valid_proof(locked, current, code, address, now)
            ):
                raise InvalidRecoveryCode
            if error:
                raise error
            credential.password = encoded
            credential.save(update_fields=["password"])
            self.revoke_account(initial.account_id)
            locked.consumed_at = now
            locked.notice_expires_at = now + NOTICE_LIFETIME
            locked.encrypted_code = ""
            locked.locale = locale
            locked.delivery_state = "pending"
            locked.attempt_count = 0
            locked.next_attempt_at = now
            locked.lease_id = locked.lease_until = None
            locked.save()
