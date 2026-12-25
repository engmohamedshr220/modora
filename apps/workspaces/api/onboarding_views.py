from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.identity.api.transport import source_address
from apps.identity.application.ports import AuthenticationRequired
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
)
from apps.workspaces.api.serializers import parse_onboarding_json
from apps.workspaces.api.transport import (
    guard,
    settings_guard,
    settings_scope,
    workspace_problem,
)
from apps.workspaces.application.ports import (
    OnboardingNotFound,
    OnboardingPreconditionRequired,
    OnboardingStateConflict,
    OnboardingValidation,
    RateLimited,
    StaleOnboarding,
    Unavailable,
)
from apps.workspaces.bootstrap import onboarding_service


def _map_onboarding_error(request, error):
    if isinstance(error, AuthenticationRequired):
        return workspace_problem(request, "authentication_required")
    if isinstance(error, OnboardingNotFound):
        return workspace_problem(request, "not_found")
    if isinstance(error, OnboardingValidation):
        return workspace_problem(request, "validation_error", fields=error.errors)
    if isinstance(error, OnboardingStateConflict):
        return workspace_problem(request, "invalid_state_transition")
    if isinstance(error, OnboardingPreconditionRequired):
        return workspace_problem(request, "precondition_required")
    if isinstance(error, StaleOnboarding):
        return workspace_problem(request, "precondition_failed")
    if isinstance(error, IdempotencyKeyInvalid):
        return workspace_problem(
            request, "validation_error", fields=[("idempotency_key", "invalid")]
        )
    if isinstance(error, IdempotencyKeyReused):
        return workspace_problem(request, "idempotency_key_reused")
    if isinstance(error, IdempotencyInProgress):
        return workspace_problem(request, "idempotency_in_progress", retry=1)
    if isinstance(error, RateLimited):
        return workspace_problem(request, "rate_limited", retry=error.retry_after)
    if isinstance(error, Unavailable):
        return workspace_problem(request, "service_unavailable", retry=error.retry_after)
    return workspace_problem(request, "internal_error")


def _snapshot_response(snapshot, *, replayed=False):
    response = JsonResponse(snapshot.body)
    response["ETag"] = snapshot.etag
    if replayed:
        response["Idempotent-Replayed"] = "true"
    return response


@csrf_exempt
def onboarding_endpoint(request):
    if request.method == "PATCH":
        csrf_rejected = CsrfViewMiddleware(lambda r: None).process_view(
            request, lambda r: None, (), {}
        )
        if csrf_rejected is not None:
            return csrf_rejected

    rejected = settings_guard(request)
    if rejected is not None:
        return rejected
    workspace_id, rejected = settings_scope(request)
    if rejected is not None:
        return rejected

    parsed = None
    if request.method == "PATCH":
        parsed, rejected = parse_onboarding_json(request)
        if rejected is not None:
            return rejected

    try:
        service = onboarding_service()
        token = request.COOKIES.get("modora_session")
        if parsed is None:
            snapshot = service.read(token, workspace_id, source=source_address(request))
            return _snapshot_response(snapshot)
        data, expected_etag, idempotency_key = parsed
        snapshot, replayed = service.save_draft(
            token,
            workspace_id,
            data,
            expected_etag,
            source_address(request),
            request.modora_request_id,
            idempotency_key=idempotency_key,
        )
        return _snapshot_response(snapshot, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_onboarding_error(request, error)


def onboarding_confirm_endpoint(request):
    rejected = guard(request, "POST")
    if rejected is not None:
        return rejected
    workspace_id, rejected = settings_scope(request)
    if rejected is not None:
        return rejected

    parsed, rejected = parse_onboarding_json(request)
    if rejected is not None:
        return rejected
    data, _, idempotency_key = parsed

    try:
        snapshot, replayed = onboarding_service().confirm(
            request.COOKIES.get("modora_session"),
            workspace_id,
            data,
            source_address(request),
            request.modora_request_id,
            idempotency_key=idempotency_key,
        )
        return _snapshot_response(snapshot, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_onboarding_error(request, error)
