from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.identity.bootstrap import session_service
from apps.identity.models import PlatformAccount, PlatformSession
from apps.workspaces.application.ports import Admission
from apps.workspaces.application.provisioning import ProvisioningService
from apps.workspaces.infrastructure.locks import PostgresLocks


class AllowAdmission:
    def admit(self, account_id, source):
        return Admission(True)


def make_account():
    now = timezone.now()
    identifier = uuid4().hex
    user = get_user_model().objects.create(username=identifier)
    user.set_password("synthetic password for tests")  # noqa: S106
    user.save(update_fields=["password"])
    account = PlatformAccount.objects.create(
        credential=user,
        email=identifier + "@example.com",
        canonical_email=identifier + "@example.com",
        verified_at=now,
        created_at=now,
        updated_at=now,
    )
    sessions = session_service()
    token, digest = sessions.tokens.create()
    session = PlatformSession.objects.create(
        account=account,
        token_digest=digest,
        issued_at=now,
        last_activity_at=now,
        idle_expires_at=now + timedelta(minutes=15),
        absolute_expires_at=now + timedelta(hours=8),
    )
    return account, token, session


def service():
    sessions = session_service()
    return ProvisioningService(
        sessions.current_account_id, sessions.locked_account_id, AllowAdmission(), PostgresLocks()
    )
