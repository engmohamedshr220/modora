import ipaddress

from django.conf import settings

from apps.identity.application.ports import DependencyUnavailable
from modora.api.transport import locale_for

__all__ = ["locale_for", "source_address", "unique_object"]


def source_address(request):
    value = request.META.get("REMOTE_ADDR", "")
    if settings.REGISTRATION_TRUST_PROXY:
        value = request.headers.get("X-Modora-Source", "")
    try:
        return str(ipaddress.ip_address(value))
    except ValueError as error:
        raise DependencyUnavailable from error


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate field")
        result[key] = value
    return result
