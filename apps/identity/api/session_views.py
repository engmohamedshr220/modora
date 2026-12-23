from datetime import UTC

from django.conf import settings
from django.http import JsonResponse
from django.middleware.csrf import get_token, rotate_token

from apps.identity.api.serializers import SessionActionSerializer, SignInSerializer
from apps.identity.api.session_transport import empty_response, guard, parse_body, problem
from apps.identity.api.transport import source_address
from apps.identity.application.ports import (
    AuthenticationRequired,
    DependencyUnavailable,
    InvalidCredentials,
    InvalidInput,
    RateLimited,
    SessionAlreadyActive,
)
from apps.identity.bootstrap import session_service

COOKIE = "modora_session"


def timestamp(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def current_response(current):
    return JsonResponse(
        {
            "account": {"email": current.email},
            "idle_expires_at": timestamp(current.idle_expires_at),
            "absolute_expires_at": timestamp(current.absolute_expires_at),
            "server_time": timestamp(current.server_time),
        }
    )


def session_endpoint(request, operation):
    method = "GET" if operation in ("csrf", "current") else "POST"
    rejected = guard(request, method)
    if rejected is not None:
        return rejected
    if operation == "csrf":
        return JsonResponse({"csrf_token": get_token(request)})
    values = {}
    if method == "POST":
        values, rejected = parse_body(
            request, SignInSerializer if operation == "sign_in" else SessionActionSerializer
        )
        if rejected is not None:
            return rejected
    try:
        service = session_service()
        incoming = request.COOKIES.get(COOKIE)
        if operation == "sign_in":
            token = service.sign_in(
                values["email"], values["password"], source_address(request), incoming
            )
            rotate_token(request)
            response = JsonResponse({"status": "signed_in"}, status=201)
            response.set_cookie(
                COOKIE,
                token,
                path="/",
                httponly=True,
                samesite="Lax",
                secure=not settings.PLATFORM_SESSION_LOOPBACK_HTTP,
            )
            return response
        if operation in ("revoke_current", "revoke_all"):
            if operation == "revoke_current":
                service.revoke_current(incoming)
            else:
                service.revoke_all(incoming)
            response = empty_response()
            response.delete_cookie(COOKIE, path="/", samesite="Lax")
            response.cookies[COOKIE]["secure"] = not settings.PLATFORM_SESSION_LOOPBACK_HTTP
            response.cookies[COOKIE]["httponly"] = True
            return response
        if operation == "activity":
            return current_response(service.record_activity(incoming))
        if operation == "current":
            current = service.current(incoming)
            if current is None:
                raise AuthenticationRequired
            return current_response(current)
        raise ValueError("Unknown operation")
    except InvalidInput:
        return problem(request, "validation_error")
    except InvalidCredentials:
        return problem(request, "invalid_credentials")
    except AuthenticationRequired:
        return problem(request, "authentication_required")
    except SessionAlreadyActive:
        return problem(request, "session_already_active")
    except RateLimited as error:
        return problem(request, "rate_limited", retry=error.retry_after)
    except DependencyUnavailable:
        return problem(request, "service_unavailable")
    except Exception:  # noqa: BLE001
        return problem(request, "internal_error")
