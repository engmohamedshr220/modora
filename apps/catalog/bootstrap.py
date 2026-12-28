from apps.catalog.application.locations import LocationService
from apps.catalog.application.profile import ProfileService
from apps.catalog.application.providers import ProviderService
from apps.catalog.application.publishing import PublishingService
from apps.catalog.application.resources import ResourceService
from apps.catalog.application.schedules import ScheduleService
from apps.catalog.application.services import CatalogServiceService
from apps.catalog.infrastructure.locks import PostgresLocks
from apps.catalog.infrastructure.rate_limits import (
    LocationAdmission,
    ProfileAdmission,
    ProviderAdmission,
    PublicProfileAdmission,
    ResourceAdmission,
    ServiceAdmission,
)
from apps.identity.application.sessions import current_account_id, locked_account_id


def profile_service():
    from django.conf import settings

    return ProfileService(
        current_account_id,
        locked_account_id,
        ProfileAdmission(settings.REGISTRATION_REDIS_URL, settings.CATALOG_PROFILE_RATE_NAMESPACE),
        PostgresLocks(),
    )


def location_service():
    from django.conf import settings

    return LocationService(
        current_account_id,
        locked_account_id,
        LocationAdmission(
            settings.REGISTRATION_REDIS_URL, settings.CATALOG_LOCATION_RATE_NAMESPACE
        ),
        PostgresLocks(),
    )


def catalog_service_service():
    from django.conf import settings

    return CatalogServiceService(
        current_account_id,
        locked_account_id,
        ServiceAdmission(settings.REGISTRATION_REDIS_URL, settings.CATALOG_SERVICE_RATE_NAMESPACE),
        PostgresLocks(),
    )


def provider_service():
    from django.conf import settings

    return ProviderService(
        current_account_id,
        locked_account_id,
        ProviderAdmission(
            settings.REGISTRATION_REDIS_URL, settings.CATALOG_PROVIDER_RATE_NAMESPACE
        ),
        PostgresLocks(),
    )


def publishing_service():
    from django.conf import settings

    return PublishingService(
        current_account_id,
        locked_account_id,
        ProfileAdmission(settings.REGISTRATION_REDIS_URL, settings.CATALOG_PROFILE_RATE_NAMESPACE),
        PublicProfileAdmission(
            settings.REGISTRATION_REDIS_URL, settings.CATALOG_PUBLIC_PROFILE_RATE_NAMESPACE
        ),
        PostgresLocks(),
    )


def schedule_service():
    from django.conf import settings

    return ScheduleService(
        current_account_id,
        locked_account_id,
        ProviderAdmission(
            settings.REGISTRATION_REDIS_URL, settings.CATALOG_PROVIDER_RATE_NAMESPACE
        ),
        PostgresLocks(),
    )


def resource_service():
    from django.conf import settings

    return ResourceService(
        current_account_id,
        locked_account_id,
        ResourceAdmission(
            settings.REGISTRATION_REDIS_URL, settings.CATALOG_RESOURCE_RATE_NAMESPACE
        ),
        PostgresLocks(),
    )
