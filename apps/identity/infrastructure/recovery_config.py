from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email


def report_address():
    address = settings.PLATFORM_RECOVERY_REPORT_TO
    try:
        validate_email(address)
    except ValidationError:
        return None
    return address
