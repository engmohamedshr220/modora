from apps.identity.application.sessions import current_account_id, locked_account_id
from apps.workspaces.application.provisioning import ProvisioningService
from apps.workspaces.infrastructure.locks import PostgresLocks
from apps.workspaces.infrastructure.rate_limits import WorkspaceAdmission


def provisioning_service():
    from django.conf import settings

    return ProvisioningService(
        current_account_id,
        locked_account_id,
        WorkspaceAdmission(settings.REGISTRATION_REDIS_URL, settings.WORKSPACE_RATE_NAMESPACE),
        PostgresLocks(),
    )


def settings_service():
    from django.conf import settings

    from apps.workspaces.application.settings import SettingsService
    from apps.workspaces.infrastructure.rate_limits import SettingsAdmission

    return SettingsService(
        current_account_id,
        locked_account_id,
        SettingsAdmission(
            settings.REGISTRATION_REDIS_URL, settings.WORKSPACE_SETTINGS_RATE_NAMESPACE
        ),
        PostgresLocks(),
    )


def onboarding_service():
    from django.conf import settings

    from apps.workspaces.application.onboarding import OnboardingService
    from apps.workspaces.infrastructure.rate_limits import OnboardingAdmission

    return OnboardingService(
        current_account_id,
        locked_account_id,
        OnboardingAdmission(
            settings.REGISTRATION_REDIS_URL, settings.WORKSPACE_ONBOARDING_RATE_NAMESPACE
        ),
        PostgresLocks(),
    )
