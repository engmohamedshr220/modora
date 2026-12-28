"""Thin HTTP endpoints for workspace staff invitations, membership listing, and revocation."""

from __future__ import annotations

import json
from uuid import UUID

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import source_address
from apps.identity.application.ports import AuthenticationRequired
from apps.integrations.api.credentials import BEARER, secure_transport
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialRateLimited,
    CredentialUnavailable,
)
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
)
from apps.integrations.bootstrap import credential_authentication
from apps.workspaces.api.transport import settings_scope, workspace_problem
from apps.workspaces.application.ports import RateLimited, StaleSettings, Unavailable
from apps.workspaces.application.staff import (
    READ_MEMBERSHIPS,
    WRITE_MEMBERSHIPS,
    InvalidStaffTransition,
    StaffConflict,
    StaffCredentialActor,
    StaffNotFound,
    StaffPermissionDenied,
    StaffPreconditionRequired,
    StaffSessionActor,
    StaffValidation,
)
from apps.workspaces.bootstrap import staff_management_service
from modora.api.pagination import build_page_link, page_envelope, parse_pagination

MAX_BODY_BYTES = 2048


def _no_store(response):
    response["Cache-Control"] = "no-store"
    return response


def _bearer_unauthorized(request):
    response = workspace_problem(request, "authentication_required")
    response["WWW-Authenticate"] = "Bearer"
    return _no_store(response)


def _check_csrf(request):
    return CsrfViewMiddleware(lambda r: None).process_view(request, lambda r: None, (), {})


def _reject_body_on_get(request):
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            return _no_store(
                workspace_problem(request, "validation_error", fields=[("body", "invalid")])
            )
    except (ValueError, RequestDataTooBig):
        return _no_store(
            workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        )
    return None


def _parse_json_object(
    request, *, allowed_keys: frozenset[str], required_keys: frozenset[str] = frozenset()
):
    if request.content_type != "application/json":
        return None, _no_store(workspace_problem(request, "unsupported_media_type"))
    try:
        raw = request.body
    except RequestDataTooBig:
        return None, _no_store(workspace_problem(request, "payload_too_large"))
    if len(raw) > MAX_BODY_BYTES:
        return None, _no_store(workspace_problem(request, "payload_too_large"))
    if not raw:
        return None, _no_store(
            workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        )
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError):
        return None, _no_store(
            workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        )
    if not isinstance(data, dict):
        return None, _no_store(
            workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        )
    unknown = set(data) - allowed_keys
    if unknown:
        return None, _no_store(
            workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        )
    missing = sorted(required_keys - set(data))
    if missing:
        return None, _no_store(
            workspace_problem(
                request, "validation_error", fields=[(key, "required") for key in missing]
            )
        )
    return data, None


def _parse_uuid(value: str) -> UUID | None:
    try:
        parsed = UUID(str(value))
        return parsed if str(parsed) == str(value) else None
    except ValueError:
        return None


def _parse_list_params(request, *, allow_status: bool):
    allowed = {"limit", "cursor"} | ({"status"} if allow_status else set())
    for key in request.GET:
        if key not in allowed or len(request.GET.getlist(key)) > 1:
            return (
                None,
                None,
                None,
                _no_store(
                    workspace_problem(request, "validation_error", fields=[("query", "invalid")])
                ),
            )
    status = request.GET.get("status") if allow_status else None
    # Reuse shared pagination validation by constructing a minimal GET copy without status.
    original_get = request.GET
    try:
        if allow_status and "status" in original_get:
            filtered = original_get.copy()
            del filtered["status"]
            request.GET = filtered
        limit, cursor = parse_pagination(request)
    except ValueError as error:
        return (
            None,
            None,
            None,
            _no_store(
                workspace_problem(request, "validation_error", fields=[(str(error), "invalid")])
            ),
        )
    finally:
        request.GET = original_get
    return limit, cursor, status, None


def _resolve_workspace_actor(request, required_scope: str):
    """Return (actor, workspace_id, error_response)."""
    if request.headers.get("Authorization") is not None:
        if (
            not secure_transport(request)
            or request.COOKIES.get("modora_session")
            or request.headers.get("Modora-Workspace") is not None
        ):
            return None, None, _no_store(workspace_problem(request, "permission_denied"))
        match = BEARER.fullmatch(request.headers.get("Authorization", ""))
        if not match:
            return None, None, _bearer_unauthorized(request)
        try:
            credential = credential_authentication().authenticate_credential(
                match.group(1), source=source_address(request)
            )
        except CredentialAuthenticationRequired:
            return None, None, _bearer_unauthorized(request)
        except CredentialRateLimited as error:
            return (
                None,
                None,
                _no_store(workspace_problem(request, "rate_limited", retry=error.retry_after)),
            )
        except CredentialUnavailable:
            return None, None, _no_store(workspace_problem(request, "service_unavailable"))
        if required_scope not in credential.scopes:
            return None, None, _no_store(workspace_problem(request, "permission_denied"))
        return (
            StaffCredentialActor(
                credential_id=credential.credential_id,
                workspace_id=credential.workspace_id,
                scopes=frozenset(credential.scopes),
                source=source_address(request),
            ),
            credential.workspace_id,
            None,
        )

    if request.method in ("POST", "PATCH"):
        csrf_rejected = _check_csrf(request)
        if csrf_rejected is not None:
            return None, None, _no_store(csrf_rejected)
    if not permitted(request):
        return None, None, _no_store(workspace_problem(request, "permission_denied"))
    workspace_id, rejected = settings_scope(request)
    if rejected is not None:
        return None, None, _no_store(rejected)
    return (
        StaffSessionActor(
            token=request.COOKIES.get("modora_session"),
            source=source_address(request),
        ),
        workspace_id,
        None,
    )


def _handle_staff_error(request, error):
    if isinstance(error, AuthenticationRequired):
        return _no_store(workspace_problem(request, "authentication_required"))
    if isinstance(error, StaffPermissionDenied):
        return _no_store(workspace_problem(request, "permission_denied"))
    if isinstance(error, StaffNotFound):
        return _no_store(workspace_problem(request, "not_found"))
    if isinstance(error, StaffValidation):
        return _no_store(workspace_problem(request, "validation_error", fields=error.errors))
    if isinstance(error, StaffConflict):
        return _no_store(workspace_problem(request, "conflict"))
    if isinstance(error, InvalidStaffTransition):
        return _no_store(workspace_problem(request, "invalid_state_transition"))
    if isinstance(error, StaffPreconditionRequired):
        return _no_store(workspace_problem(request, "precondition_required"))
    if isinstance(error, StaleSettings):
        return _no_store(workspace_problem(request, "precondition_failed"))
    if isinstance(error, IdempotencyKeyInvalid):
        return _no_store(
            workspace_problem(request, "validation_error", fields=[("idempotency_key", "invalid")])
        )
    if isinstance(error, IdempotencyKeyReused):
        return _no_store(workspace_problem(request, "idempotency_key_reused"))
    if isinstance(error, IdempotencyInProgress):
        return _no_store(workspace_problem(request, "idempotency_in_progress", retry=1))
    if isinstance(error, RateLimited):
        return _no_store(workspace_problem(request, "rate_limited", retry=error.retry_after))
    if isinstance(error, Unavailable):
        return _no_store(workspace_problem(request, "service_unavailable", retry=error.retry_after))
    return _no_store(workspace_problem(request, "internal_error"))


def _page_response(request, path: str, limit: int, page, *, extra_params=None):
    next_link = build_page_link(request, path, limit, page.next_cursor)
    prev_link = build_page_link(request, path, limit, page.previous_cursor)
    if extra_params:
        suffix = "&".join(f"{k}={v}" for k, v in extra_params.items() if v is not None)
        if suffix:
            if next_link:
                next_link = f"{next_link}&{suffix}"
            if prev_link:
                prev_link = f"{prev_link}&{suffix}"
    return _no_store(JsonResponse(page_envelope(page.results, next_link, prev_link)))


def _snapshot_response(snapshot, *, status: int = 200):
    response = JsonResponse(snapshot.body, status=status)
    response["ETag"] = snapshot.etag
    if snapshot.replayed:
        response["Idempotent-Replayed"] = "true"
    return _no_store(response)


@csrf_exempt
def accessible_workspaces_endpoint(request):
    if request.method != "GET":
        return _no_store(workspace_problem(request, "method_not_allowed", allow="GET"))
    if request.headers.get("Authorization") is not None:
        return _no_store(workspace_problem(request, "permission_denied"))
    if not permitted(request):
        return _no_store(workspace_problem(request, "permission_denied"))
    if request.headers.get("Modora-Workspace") is not None:
        return _no_store(
            workspace_problem(request, "validation_error", fields=[("modora_workspace", "invalid")])
        )
    rejected = _reject_body_on_get(request)
    if rejected is not None:
        return rejected
    limit, cursor, _, rejected = _parse_list_params(request, allow_status=False)
    if rejected is not None:
        return rejected
    try:
        page = staff_management_service().list_accessible_workspaces(
            request.COOKIES.get("modora_session"),
            source_address(request),
            limit=limit,
            cursor=cursor,
        )
        return _page_response(request, "/v1/workspaces/accessible", limit, page)
    except Exception as error:  # noqa: BLE001
        return _handle_staff_error(request, error)


@csrf_exempt
def memberships_endpoint(request):
    if request.method != "GET":
        return _no_store(workspace_problem(request, "method_not_allowed", allow="GET"))
    actor, workspace_id, rejected = _resolve_workspace_actor(request, READ_MEMBERSHIPS)
    if rejected is not None:
        return rejected
    rejected = _reject_body_on_get(request)
    if rejected is not None:
        return rejected
    limit, cursor, status, rejected = _parse_list_params(request, allow_status=True)
    if rejected is not None:
        return rejected
    try:
        page = staff_management_service().list_memberships(
            actor, workspace_id, status=status, limit=limit, cursor=cursor
        )
        return _page_response(
            request,
            "/v1/memberships",
            limit,
            page,
            extra_params={"status": status} if status else None,
        )
    except Exception as error:  # noqa: BLE001
        return _handle_staff_error(request, error)


@csrf_exempt
def membership_detail_endpoint(request, id):
    if request.method == "GET":
        actor, workspace_id, rejected = _resolve_workspace_actor(request, READ_MEMBERSHIPS)
        if rejected is not None:
            return rejected
        if request.GET:
            return _no_store(
                workspace_problem(request, "validation_error", fields=[("query", "invalid")])
            )
        rejected = _reject_body_on_get(request)
        if rejected is not None:
            return rejected
        membership_id = _parse_uuid(id)
        if membership_id is None:
            return _no_store(workspace_problem(request, "not_found"))
        try:
            snapshot = staff_management_service().get_membership(actor, workspace_id, membership_id)
            return _snapshot_response(snapshot, status=200)
        except Exception as error:  # noqa: BLE001
            return _handle_staff_error(request, error)

    if request.method == "PATCH":
        actor, workspace_id, rejected = _resolve_workspace_actor(request, WRITE_MEMBERSHIPS)
        if rejected is not None:
            return rejected
        if request.GET:
            return _no_store(
                workspace_problem(request, "validation_error", fields=[("query", "invalid")])
            )
        data, rejected = _parse_json_object(
            request, allowed_keys=frozenset({"branch_id", "department_id"})
        )
        if rejected is not None:
            return rejected
        membership_id = _parse_uuid(id)
        if membership_id is None:
            return _no_store(workspace_problem(request, "not_found"))
        try:
            snapshot = staff_management_service().update_membership_scope(
                actor,
                workspace_id,
                membership_id,
                patch=data,
                expected_etag=request.headers.get("If-Match"),
                idempotency_key=request.headers.get("Idempotency-Key"),
                request_id=request.modora_request_id,
            )
            return _snapshot_response(snapshot, status=200)
        except Exception as error:  # noqa: BLE001
            return _handle_staff_error(request, error)

    return _no_store(workspace_problem(request, "method_not_allowed", allow="GET, PATCH"))


@csrf_exempt
def membership_revoke_endpoint(request, id):
    if request.method != "POST":
        return _no_store(workspace_problem(request, "method_not_allowed", allow="POST"))
    actor, workspace_id, rejected = _resolve_workspace_actor(request, WRITE_MEMBERSHIPS)
    if rejected is not None:
        return rejected
    if request.GET:
        return _no_store(
            workspace_problem(request, "validation_error", fields=[("query", "invalid")])
        )
    _, rejected = _parse_json_object(request, allowed_keys=frozenset())
    if rejected is not None:
        return rejected
    membership_id = _parse_uuid(id)
    if membership_id is None:
        return _no_store(workspace_problem(request, "not_found"))
    try:
        snapshot = staff_management_service().revoke_membership(
            actor,
            workspace_id,
            membership_id,
            idempotency_key=request.headers.get("Idempotency-Key"),
            expected_etag=request.headers.get("If-Match"),
            request_id=request.modora_request_id,
        )
        return _snapshot_response(snapshot, status=200)
    except Exception as error:  # noqa: BLE001
        return _handle_staff_error(request, error)


@csrf_exempt
def staff_invitations_endpoint(request):
    if request.method == "GET":
        actor, workspace_id, rejected = _resolve_workspace_actor(request, READ_MEMBERSHIPS)
        if rejected is not None:
            return rejected
        rejected = _reject_body_on_get(request)
        if rejected is not None:
            return rejected
        limit, cursor, status, rejected = _parse_list_params(request, allow_status=True)
        if rejected is not None:
            return rejected
        try:
            page = staff_management_service().list_invitations(
                actor, workspace_id, status=status, limit=limit, cursor=cursor
            )
            return _page_response(
                request,
                "/v1/staff_invitations",
                limit,
                page,
                extra_params={"status": status} if status else None,
            )
        except Exception as error:  # noqa: BLE001
            return _handle_staff_error(request, error)

    if request.method == "POST":
        actor, workspace_id, rejected = _resolve_workspace_actor(request, WRITE_MEMBERSHIPS)
        if rejected is not None:
            return rejected
        if request.GET:
            return _no_store(
                workspace_problem(request, "validation_error", fields=[("query", "invalid")])
            )
        data, rejected = _parse_json_object(
            request,
            allowed_keys=frozenset({"email", "role", "locale", "branch_id", "department_id"}),
            required_keys=frozenset({"email", "role"}),
        )
        if rejected is not None:
            return rejected
        try:
            snapshot = staff_management_service().create_invitation(
                actor,
                workspace_id,
                email=data["email"],
                role=data["role"],
                locale=data.get("locale"),
                branch_id=data.get("branch_id"),
                department_id=data.get("department_id"),
                idempotency_key=request.headers.get("Idempotency-Key"),
                request_id=request.modora_request_id,
            )
            return _snapshot_response(snapshot, status=201)
        except Exception as error:  # noqa: BLE001
            return _handle_staff_error(request, error)

    return _no_store(workspace_problem(request, "method_not_allowed", allow="GET, POST"))


@csrf_exempt
def staff_invitation_revoke_endpoint(request, id):
    if request.method != "POST":
        return _no_store(workspace_problem(request, "method_not_allowed", allow="POST"))
    actor, workspace_id, rejected = _resolve_workspace_actor(request, WRITE_MEMBERSHIPS)
    if rejected is not None:
        return rejected
    if request.GET:
        return _no_store(
            workspace_problem(request, "validation_error", fields=[("query", "invalid")])
        )
    _, rejected = _parse_json_object(request, allowed_keys=frozenset())
    if rejected is not None:
        return rejected
    invitation_id = _parse_uuid(id)
    if invitation_id is None:
        return _no_store(workspace_problem(request, "not_found"))
    try:
        snapshot = staff_management_service().revoke_invitation(
            actor,
            workspace_id,
            invitation_id,
            idempotency_key=request.headers.get("Idempotency-Key"),
            expected_etag=request.headers.get("If-Match"),
            request_id=request.modora_request_id,
        )
        return _snapshot_response(snapshot, status=200)
    except Exception as error:  # noqa: BLE001
        return _handle_staff_error(request, error)


@csrf_exempt
def staff_invitation_accept_endpoint(request):
    if request.method != "POST":
        return _no_store(workspace_problem(request, "method_not_allowed", allow="POST"))
    if request.headers.get("Authorization") is not None:
        return _no_store(workspace_problem(request, "permission_denied"))
    csrf_rejected = _check_csrf(request)
    if csrf_rejected is not None:
        return _no_store(csrf_rejected)
    if not permitted(request):
        return _no_store(workspace_problem(request, "permission_denied"))
    if request.headers.get("Modora-Workspace") is not None:
        return _no_store(
            workspace_problem(request, "validation_error", fields=[("modora_workspace", "invalid")])
        )
    if request.GET:
        return _no_store(
            workspace_problem(request, "validation_error", fields=[("query", "invalid")])
        )
    data, rejected = _parse_json_object(
        request,
        allowed_keys=frozenset({"token"}),
        required_keys=frozenset({"token"}),
    )
    if rejected is not None:
        return rejected
    try:
        snapshot = staff_management_service().accept_invitation(
            request.COOKIES.get("modora_session"),
            source_address(request),
            invitation_token=data["token"],
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        return _snapshot_response(snapshot, status=200)
    except Exception as error:  # noqa: BLE001
        return _handle_staff_error(request, error)
