from django.conf import settings
from django.utils import timezone

from apps.identity.application.sessions import current_account_id, locked_account_id
from apps.integrations.application.credential_auth import CredentialAuthentication
from apps.integrations.application.credentials import CredentialManagement
from apps.integrations.application.delivery import WebhookDeliveryService
from apps.integrations.application.delivery_history import build_delivery_history_service
from apps.integrations.application.webhooks import WebhookManagement
from apps.integrations.infrastructure.credential_admission import CredentialRateLimits
from apps.integrations.infrastructure.credentials import CredentialCursors, CredentialTokens
from apps.integrations.infrastructure.http_delivery import PinnedHttpWebhookSender
from apps.integrations.infrastructure.webhooks import (
    DestinationUrlValidator,
    WebhookCursors,
    WebhookRateLimits,
    WebhookSecretCipher,
    WebhookSecretTokens,
)
from apps.workspaces.application.permissions import (
    credential_owner_membership,
    owner_membership_for,
)
from apps.workspaces.infrastructure.locks import PostgresLocks


def credential_management():
    return CredentialManagement(
        current_account_id,
        locked_account_id,
        credential_owner_membership,
        CredentialRateLimits(settings.REGISTRATION_REDIS_URL),
        CredentialTokens(),
        CredentialCursors(),
        timezone.now,
        PostgresLocks().set_timeout,
    )


def credential_authentication():
    return CredentialAuthentication(
        CredentialTokens(), CredentialRateLimits(settings.REGISTRATION_REDIS_URL), timezone.now
    )


def webhook_management():
    return WebhookManagement(
        current_account_id,
        locked_account_id,
        owner_membership_for,
        WebhookRateLimits(settings.REGISTRATION_REDIS_URL),
        WebhookSecretTokens(),
        WebhookSecretCipher(),
        DestinationUrlValidator(),
        WebhookCursors(),
        timezone.now,
        PostgresLocks().set_timeout,
    )


def webhook_delivery_service():
    return WebhookDeliveryService(
        WebhookSecretCipher(),
        PinnedHttpWebhookSender(),
        timezone.now,
    )


def delivery_history_service():
    return build_delivery_history_service(
        current_account_id,
        locked_account_id,
        owner_membership_for,
        timezone.now,
        PostgresLocks().set_timeout,
    )
