from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.booking.application.authority import (
    BookingCredential,
    BookingNotFound,
    BookingSession,
)
from apps.booking.application.metrics import METRICS_CREDENTIAL_SCOPE, OnboardingMetricsService
from apps.booking.bootstrap import _booking_authority
from apps.catalog.api.provider_views import (
    _authenticate_bearer,
    _reject_empty_body_expected,
    _session_precheck,
)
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


def metrics_problem(request, code, **kwargs):
    messages = {
        "not_found": (
            404,
            "Workspace metrics not found.",
            "تعذّر العثور على مؤشرات مساحة العمل.",
        ),
    }
    if code in messages:
        response = problem_response(request, code, *messages[code], **kwargs)
    else:
        response = profile_problem(request, code, **kwargs)
    response["Cache-Control"] = "no-store"
    return response


def _default_metrics_service():
    return OnboardingMetricsService(_booking_authority("modora:booking:metrics:v1"))


@csrf_exempt
def workspace_metrics_endpoint(request):
    if request.method != "GET":
        return metrics_problem(request, "method_not_allowed", allow="GET")

    if request.headers.get("Authorization") is not None:
        credential, rejected = _authenticate_bearer(
            request,
            required_scope=METRICS_CREDENTIAL_SCOPE,
            problem_fn=metrics_problem,
        )
        if rejected is not None:
            return rejected
        actor = BookingCredential(credential.credential_id)
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(
            request, allowed_methods=("GET",), problem_fn=metrics_problem
        )
        if rejected is not None:
            return rejected
        actor = BookingSession(request.COOKIES.get("modora_session"), source_address(request))

    if request.GET:
        return metrics_problem(request, "validation_error", fields=[("query", "invalid")])

    rejected = _reject_empty_body_expected(request, metrics_problem)
    if rejected is not None:
        return rejected

    try:
        service = _default_metrics_service()
        summary = service.read(actor, workspace_id)
    except BookingNotFound:
        return metrics_problem(request, "not_found")
    except AuthenticationRequired:
        return metrics_problem(request, "authentication_required")
    except CredentialAuthenticationRequired:
        response = metrics_problem(request, "authentication_required")
        response["WWW-Authenticate"] = "Bearer"
        return response
    except CredentialPermissionDenied:
        return metrics_problem(request, "permission_denied")
    except EntitlementRequired:
        return metrics_problem(request, "entitlement_required")
    except RateLimited as error:
        return metrics_problem(request, "rate_limited", retry=error.retry_after)
    except Unavailable as error:
        return metrics_problem(request, "service_unavailable", retry=error.retry_after)

    response = JsonResponse(summary)
    response["Cache-Control"] = "no-store"
    request_id = getattr(request, "modora_request_id", None)
    if request_id:
        response["Modora-Request-Id"] = request_id
    return response
