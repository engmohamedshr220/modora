from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.booking.application.authority import BookingCredential, BookingNotFound, BookingSession
from apps.booking.application.policies import (
    PolicyPreconditionRequired,
    PolicyValidation,
    StalePolicy,
)
from apps.booking.bootstrap import policy_service
from apps.catalog.api.provider_views import (
    _authenticate_bearer,
    _reject_empty_body_expected,
    _session_precheck,
)
from apps.catalog.api.serializers import _parse_json_body
from apps.catalog.api.transport import profile_problem
from apps.catalog.application.ports import RateLimited, Unavailable
from apps.identity.api.transport import source_address
from apps.identity.application.ports import AuthenticationRequired
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
)
from apps.workspaces.application.ports import EntitlementRequired
from modora.api.transport import problem_response


def policy_problem(request, code, **kwargs):
    messages = {
        "not_found": (
            404,
            "Booking policy or service not found.",
            "تعذّر العثور على سياسة الحجز أو الخدمة.",
        ),
        "precondition_failed": (
            412,
            "Reload the current booking settings.",
            "أعد تحميل إعدادات الحجز الحالية.",
        ),
        "precondition_required": (
            428,
            "Send the current booking settings ETag.",
            "أرسل وسم إصدار إعدادات الحجز الحالية.",
        ),
    }
    if code in messages:
        return problem_response(request, code, *messages[code], **kwargs)
    return profile_problem(request, code, **kwargs)


@csrf_exempt
def policy_endpoint(request, service_id=None):
    if request.method not in ("GET", "PATCH"):
        return policy_problem(request, "method_not_allowed", allow="GET, PATCH")

    if request.headers.get("Authorization") is not None:
        credential, rejected = _authenticate_bearer(
            request,
            required_scope="booking_policy:read"
            if request.method == "GET"
            else "booking_policy:write",
            problem_fn=policy_problem,
        )
        if rejected is not None:
            return rejected
        actor = BookingCredential(credential.credential_id)
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(
            request, allowed_methods=("GET", "PATCH"), problem_fn=policy_problem
        )
        if rejected is not None:
            return rejected
        actor = BookingSession(request.COOKIES.get("modora_session"), source_address(request))
    if request.GET:
        return policy_problem(request, "validation_error", fields=[("query", "invalid")])
    try:
        service = policy_service()
        if request.method == "GET":
            rejected = _reject_empty_body_expected(request, policy_problem)
            if rejected is not None:
                return rejected
            snapshot = service.read(actor, workspace_id, service_id)
        else:
            payload, rejected = _parse_json_body(request, policy_problem)
            if rejected is not None:
                return rejected
            snapshot = service.replace(
                actor,
                workspace_id,
                service_id,
                payload,
                request.headers.get("If-Match"),
                request.modora_request_id,
            )
    except BookingNotFound:
        return policy_problem(request, "not_found")
    except PolicyValidation as error:
        return policy_problem(request, "validation_error", fields=[(str(error), "invalid")])
    except PolicyPreconditionRequired:
        return policy_problem(request, "precondition_required")
    except StalePolicy:
        return policy_problem(request, "precondition_failed")
    except AuthenticationRequired:
        return policy_problem(request, "authentication_required")
    except CredentialAuthenticationRequired:
        response = policy_problem(request, "authentication_required")
        response["WWW-Authenticate"] = "Bearer"
        return response
    except CredentialPermissionDenied:
        return policy_problem(request, "permission_denied")
    except EntitlementRequired:
        return policy_problem(request, "entitlement_required")
    except RateLimited as error:
        return policy_problem(request, "rate_limited", retry=error.retry_after)
    except Unavailable as error:
        return policy_problem(request, "service_unavailable", retry=error.retry_after)
    response = JsonResponse(snapshot)
    response["ETag"] = f'"v{snapshot["version"]}"'
    return response
