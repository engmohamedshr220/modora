import time

from django.http import JsonResponse

from apps.identity.api.serializers import RecoveryCompletionSerializer, RegistrationSerializer
from apps.identity.api.session_transport import guard, parse_body, problem
from apps.identity.api.transport import locale_for, source_address
from apps.identity.application.ports import (
    DependencyUnavailable,
    InvalidInput,
    InvalidRecoveryCode,
    InvalidRecoveryPassword,
    PasswordConfirmationMismatch,
    RateLimited,
)
from apps.identity.bootstrap import recovery_service


def recovery_endpoint(request, operation):
    started = time.monotonic()
    rejected = guard(request, "POST")
    if rejected is not None:
        return rejected
    values, rejected = parse_body(
        request, RecoveryCompletionSerializer if operation == "complete" else RegistrationSerializer
    )
    if rejected is not None:
        return rejected
    try:
        service = recovery_service()
        locale = locale_for(request)
        source = source_address(request)
        if operation == "complete":
            service.complete(
                values["email"],
                values["code"],
                values["password"],
                values["password_confirmation"],
                locale,
                source,
            )
            return JsonResponse({"status": "password_reset"})
        service.issue(values["email"], locale, source)
    except InvalidInput:
        return problem(request, "validation_error")
    except InvalidRecoveryCode:
        return problem(request, "invalid_recovery_code")
    except PasswordConfirmationMismatch:
        return problem(request, "password_confirmation_mismatch")
    except InvalidRecoveryPassword:
        return problem(request, "invalid_recovery_password")
    except RateLimited as error:
        return problem(request, "rate_limited", retry=error.retry_after)
    except DependencyUnavailable:
        return problem(request, "service_unavailable")
    except Exception:  # noqa: BLE001
        return problem(request, "internal_error")
    remaining = 0.150 - (time.monotonic() - started)
    if remaining > 0:
        time.sleep(remaining)
    return JsonResponse({"status": "accepted"}, status=202)
