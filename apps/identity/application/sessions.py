from dataclasses import dataclass, field
from datetime import datetime
from functools import wraps
from uuid import UUID

from django.contrib.auth import get_user_model
from django.db import DatabaseError, transaction

from apps.identity.application.ports import (
    AdmissionPort,
    AuthenticationRequired,
    DependencyUnavailable,
    InvalidCredentials,
    RateLimited,
    SessionAlreadyActive,
    SessionTokensPort,
    SignInCredentialsPort,
)
from apps.identity.domain.session_policy import (
    ABSOLUTE_LIFETIME,
    idle_deadline,
    session_live,
)
from apps.identity.models import PlatformAccount, PlatformSession


@dataclass(frozen=True)
class CurrentSession:
    email: str
    idle_expires_at: datetime
    absolute_expires_at: datetime
    server_time: datetime


@dataclass(frozen=True)
class VerifiedBookingAccount:
    id: UUID
    email: str = field(repr=False)
    canonical_email: str = field(repr=False)


def database_available(method):
    @wraps(method)
    def wrapped(*args, **kwargs):
        try:
            return method(*args, **kwargs)
        except DatabaseError as error:
            raise DependencyUnavailable from error

    return wrapped


class SessionService:
    def __init__(
        self,
        credentials: SignInCredentialsPort,
        tokens: SessionTokensPort,
        admission: AdmissionPort,
        clock,
    ):
        self.credentials = credentials
        self.tokens = tokens
        self.admission = admission
        self.clock = clock

    @database_available
    def sign_in(self, email, password, source, incoming):
        _, address = self.credentials.validate_email(email)
        admission = self.admission.admit("signin", source, address)
        if not admission.allowed:
            raise RateLimited(admission.retry_after)
        if self.current(incoming):
            raise SessionAlreadyActive
        account = (
            PlatformAccount.objects.select_related("credential")
            .filter(canonical_email=address)
            .first()
        )
        credential = account.credential if account else None
        encoded = credential.password if credential and credential.is_active else None
        if not self.credentials.verify_password(password, encoded):
            raise InvalidCredentials
        if not account or not credential:
            raise InvalidCredentials
        token, digest = self.tokens.create()
        with transaction.atomic():
            locked = get_user_model().objects.select_for_update().filter(pk=credential.pk).first()
            valid = locked and locked.is_active and locked.password == encoded
            if (
                not valid
                or not PlatformAccount.objects.filter(
                    pk=account.pk, credential_id=credential.pk, canonical_email=address
                ).exists()
            ):
                raise InvalidCredentials
            now = self.clock()
            absolute = now + ABSOLUTE_LIFETIME
            PlatformSession.objects.create(
                account=account,
                token_digest=digest,
                issued_at=now,
                last_activity_at=now,
                idle_expires_at=idle_deadline(now, absolute),
                absolute_expires_at=absolute,
            )
        return token

    @database_available
    def current(self, token):
        digest = self.tokens.digest(token)
        if not digest:
            return None
        session = (
            PlatformSession.objects.select_related("account__credential")
            .filter(token_digest=digest)
            .first()
        )
        now = self.clock()
        if not self.is_live(session, now):
            return None
        return CurrentSession(
            session.account.email, session.idle_expires_at, session.absolute_expires_at, now
        )

    @database_available
    def current_account_id(self, token):
        digest = self.tokens.digest(token)
        session = (
            PlatformSession.objects.select_related("account__credential")
            .filter(token_digest=digest)
            .first()
            if digest
            else None
        )
        if not self.is_live(session, self.clock()):
            raise AuthenticationRequired
        return session.account_id

    def _require_locked_current(self, token):
        from django.db import connection

        if not connection.in_atomic_block:
            raise RuntimeError("Account lock requires a transaction")
        session = self.locked_session(token)
        if not self.is_live(session, self.clock()):
            raise AuthenticationRequired
        return session

    @database_available
    def locked_account_id(self, token):
        return self._require_locked_current(token).account_id

    @database_available
    def locked_booking_account(self, token):
        account = self._require_locked_current(token).account
        return VerifiedBookingAccount(account.pk, account.email, account.canonical_email)

    @staticmethod
    def is_live(session, now):
        return bool(
            session
            and session.account.verified_at
            and session.account.credential.is_active
            and session.account.credential.has_usable_password()
            and session_live(session.idle_expires_at, session.absolute_expires_at, now)
        )

    def locked_session(self, token):
        digest = self.tokens.digest(token)
        if not digest:
            return None
        candidate = (
            PlatformSession.objects.filter(token_digest=digest)
            .values("account_id", "account__credential_id")
            .first()
        )
        if not candidate:
            return None
        credential_id = candidate["account__credential_id"]
        if not get_user_model().objects.select_for_update().filter(pk=credential_id).exists():
            return None
        return (
            PlatformSession.objects.select_related("account__credential")
            .filter(
                token_digest=digest,
                account_id=candidate["account_id"],
                account__credential_id=credential_id,
            )
            .first()
        )

    @database_available
    def record_activity(self, token):
        with transaction.atomic():
            session = self.locked_session(token)
            now = self.clock()
            if not self.is_live(session, now):
                raise AuthenticationRequired
            activity = max(now, session.last_activity_at)
            session.last_activity_at = activity
            session.idle_expires_at = max(
                session.idle_expires_at, idle_deadline(activity, session.absolute_expires_at)
            )
            session.save(update_fields=["last_activity_at", "idle_expires_at"])
            return CurrentSession(
                session.account.email, session.idle_expires_at, session.absolute_expires_at, now
            )

    @database_available
    def revoke_current(self, token):
        with transaction.atomic():
            session = self.locked_session(token)
            if session:
                PlatformSession.objects.filter(
                    pk=session.pk, account_id=session.account_id
                ).delete()

    @database_available
    def revoke_all(self, token):
        with transaction.atomic():
            session = self.locked_session(token)
            if not self.is_live(session, self.clock()):
                raise AuthenticationRequired
            self.revoke_account(session.account_id)

    @database_available
    def revoke_account(self, account_id):
        with transaction.atomic():
            credential_id = (
                PlatformAccount.objects.filter(pk=account_id)
                .values_list("credential_id", flat=True)
                .first()
            )
            if credential_id is None:
                return 0
            get_user_model().objects.select_for_update().get(pk=credential_id)
            count, _ = PlatformSession.objects.filter(
                account_id=account_id, account__credential_id=credential_id
            ).delete()
            return count

    @database_available
    def purge_expired(self):
        now = self.clock()
        ids = list(
            PlatformSession.objects.filter(idle_expires_at__lte=now)
            .order_by("idle_expires_at", "id")
            .values_list("id", flat=True)[:500]
        )
        count, _ = PlatformSession.objects.filter(id__in=ids, idle_expires_at__lte=now).delete()
        return count


def current_account_id(token):
    from apps.identity.bootstrap import session_service

    return session_service().current_account_id(token)


def locked_account_id(token):
    from apps.identity.bootstrap import session_service

    return session_service().locked_account_id(token)


def locked_booking_account(token):
    from apps.identity.bootstrap import session_service

    return session_service().locked_booking_account(token)
