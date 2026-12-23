from django.conf import settings

from apps.identity.application.delivery import DeliveryService
from apps.identity.application.services import RegistrationService
from apps.identity.infrastructure.credentials import DjangoCredentials
from apps.identity.infrastructure.mail import DjangoMail
from apps.identity.infrastructure.queue import CeleryPublisher
from apps.identity.infrastructure.rate_limits import (
    configured_admission,
    configured_session_admission,
)


def credentials_and_enabled():
    try:
        credentials = DjangoCredentials(settings.REGISTRATION_CODE_KEY)
    except (ValueError, TypeError):
        credentials = DjangoCredentials("")
    return credentials, bool(credentials.cipher and settings.REGISTRATION_MAIL_ENABLED)


def registration_service():
    credentials, enabled = credentials_and_enabled()
    return RegistrationService(credentials, configured_admission(), CeleryPublisher(), enabled)


def delivery_service():
    credentials, _ = credentials_and_enabled()
    return DeliveryService(credentials, DjangoMail(), CeleryPublisher())


def session_service():
    from django.utils import timezone

    from apps.identity.application.sessions import SessionService
    from apps.identity.infrastructure.credentials import SignInCredentials
    from apps.identity.infrastructure.session_tokens import SessionTokens

    return SessionService(
        SignInCredentials(), SessionTokens(), configured_session_admission(), timezone.now
    )


def recovery_dependencies():
    from apps.identity.infrastructure.recovery_config import report_address

    credentials, enabled = credentials_and_enabled()
    return credentials, enabled and bool(report_address())


def recovery_service():
    from apps.identity.application.recovery import RecoveryService
    from apps.identity.infrastructure.credentials import SignInCredentials
    from apps.identity.infrastructure.rate_limits import configured_recovery_admission

    credentials, enabled = recovery_dependencies()
    return RecoveryService(
        credentials,
        SignInCredentials(),
        configured_recovery_admission(),
        session_service().revoke_account,
        enabled,
    )


def recovery_delivery_service():
    from apps.identity.application.recovery_delivery import RecoveryDeliveryService
    from apps.identity.infrastructure.queue import RecoveryPublisher

    credentials, enabled = recovery_dependencies()
    return RecoveryDeliveryService(credentials, DjangoMail(), RecoveryPublisher(), enabled)
