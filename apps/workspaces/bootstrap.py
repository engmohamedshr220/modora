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


def plan_access_service():
    from apps.catalog.application.services import _count_active_services
    from apps.workspaces.application.plan_access import PlanAccessService

    return PlanAccessService(
        current_account_id, locked_account_id, count_services=_count_active_services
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


def staff_management_service():
    from django.conf import settings

    from apps.identity.application.sessions import locked_booking_account
    from apps.workspaces.application.staff import StaffManagementService
    from apps.workspaces.infrastructure.rate_limits import StaffAdmission
    from apps.workspaces.infrastructure.staff_delivery import (
        CeleryStaffInvitationBroker,
        StaffInvitationTokenCipher,
        StaffInvitationTokens,
        default_staff_invitation_key,
    )

    return StaffManagementService(
        current_account_id=current_account_id,
        locked_account_id=locked_account_id,
        locked_booking_account=locked_booking_account,
        admission=StaffAdmission(
            settings.REGISTRATION_REDIS_URL, settings.WORKSPACE_STAFF_RATE_NAMESPACE
        ),
        locks=PostgresLocks(),
        tokens=StaffInvitationTokens(),
        token_cipher=StaffInvitationTokenCipher(default_staff_invitation_key()),
        broker=CeleryStaffInvitationBroker(),
        lifetime_days=getattr(settings, "STAFF_INVITATION_LIFETIME_DAYS", 7),
    )


def staff_invitation_delivery_service():
    from django.conf import settings

    from apps.workspaces.application.staff_delivery import StaffInvitationDeliveryService
    from apps.workspaces.infrastructure.staff_delivery import (
        SmtpStaffInvitationMailAdapter,
        StaffInvitationTokenCipher,
        default_staff_invitation_key,
    )

    mail_enabled = bool(
        getattr(settings, "STAFF_INVITATION_MAIL_ENABLED", False)
        or getattr(settings, "REGISTRATION_MAIL_ENABLED", False)
    )
    return StaffInvitationDeliveryService(
        token_cipher=StaffInvitationTokenCipher(default_staff_invitation_key()),
        mail_adapter=SmtpStaffInvitationMailAdapter(
            enabled=mail_enabled,
            from_email=settings.DEFAULT_FROM_EMAIL,
        ),
        accept_origin=settings.REGISTRATION_ORIGIN,
    )


def organization_service():
    from django.conf import settings

    from apps.workspaces.application.organization import OrganizationService
    from apps.workspaces.infrastructure.rate_limits import OrganizationAdmission

    return OrganizationService(
        current_account_id=current_account_id,
        locked_account_id=locked_account_id,
        admission=OrganizationAdmission(
            settings.REGISTRATION_REDIS_URL, settings.WORKSPACE_ORG_RATE_NAMESPACE
        ),
        locks=PostgresLocks(),
    )
