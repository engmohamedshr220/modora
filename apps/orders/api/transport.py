from uuid import UUID

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware

from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import locale_for, source_address
from apps.integrations.api.credentials import BEARER, secure_transport
from apps.integrations.bootstrap import credential_authentication
from apps.orders.application.ports import OrdersCredentialActor, OrdersSessionActor
from modora.api.transport import problem_response

PROBLEMS = {
    "validation_error": (400, "Check the submitted fields.", "تحقق من الحقول المدخلة."),
    "authentication_required": (401, "Please sign in again.", "يرجى تسجيل الدخول مجدداً."),
    "permission_denied": (403, "This request is not permitted.", "هذا الطلب غير مسموح."),
    "entitlement_required": (
        403,
        "Orders is not enabled for this workspace.",
        "وحدة الطلبات غير مفعلة لمساحة العمل.",
    ),
    "not_found": (404, "Resource not found.", "العنصر غير موجود."),
    "method_not_allowed": (405, "This method is not allowed.", "طريقة الطلب غير مسموحة."),
    "idempotency_key_reused": (
        409,
        "This attempt has different details.",
        "تختلف تفاصيل هذه المحاولة.",
    ),
    "idempotency_in_progress": (409, "This attempt is in progress.", "هذه المحاولة قيد التنفيذ."),
    "invalid_state_transition": (
        409,
        "This state change is not allowed.",
        "تغيير الحالة هذا غير مسموح.",
    ),
    "menu_item_unavailable": (
        409,
        "One or more menu items are unavailable.",
        "عنصر أو أكثر من القائمة غير متاح حالياً.",
    ),
    "precondition_failed": (
        412,
        "Reload and review the latest version.",
        "أعد تحميل أحدث نسخة وراجعها.",
    ),
    "payload_too_large": (413, "The request is too large.", "حجم الطلب كبير جداً."),
    "unsupported_media_type": (415, "Send JSON for this action.", "أرسل الطلب بصيغة JSON."),
    "precondition_required": (
        428,
        "Read the current resource and retry with its ETag.",
        "اقرأ المورد الحالي وأعد المحاولة باستخدام وسمه.",
    ),
    "rate_limited": (429, "Please wait before trying again.", "يرجى الانتظار قبل المحاولة مجدداً."),
    "internal_error": (500, "An unexpected error occurred.", "حدث خطأ غير متوقع."),
    "service_unavailable": (
        503,
        "Orders service is temporarily unavailable.",
        "خدمة الطلبات غير متاحة مؤقتاً.",
    ),
}

FIELDS = {
    "required": ("This field is required.", "هذا الحقل مطلوب."),
    "invalid": ("Enter a valid value.", "أدخل قيمة صالحة."),
    "invalid_length": (
        "This value exceeds the maximum length.",
        "تجاوزت هذه القيمة الحد الأقصى للطول.",
    ),
}


def orders_problem(request, code, *, fields=(), retry=None, allow=None, extensions=None):
    status, en, ar = PROBLEMS[code]
    arabic = locale_for(request) == "ar"
    errors = [
        {
            "field": field,
            "code": reason,
            "message": FIELDS.get(reason, FIELDS["invalid"])[int(arabic)],
        }
        for field, reason in fields
    ]
    return problem_response(
        request,
        code,
        status,
        en,
        ar,
        errors=errors,
        retry=retry,
        allow=allow,
        extensions=extensions,
    )


def bearer_unauthorized(request):
    response = orders_problem(request, "authentication_required")
    response["WWW-Authenticate"] = "Bearer"
    return response


def map_orders_error(request, error):
    name = type(error).__name__
    if name in ("AuthenticationRequired", "CredentialAuthenticationRequired"):
        return bearer_unauthorized(request)
    if name == "OrdersNotFound":
        return orders_problem(request, "not_found")
    if name in ("OrdersPermissionDenied", "CredentialPermissionDenied"):
        return orders_problem(request, "permission_denied")
    if name == "OrdersEntitlementRequired":
        return orders_problem(request, "entitlement_required")
    if name == "InvalidOrdersInput":
        return orders_problem(request, "validation_error", fields=error.errors)
    if name in ("InvalidMenuItemTransition", "InvalidOrderTransition"):
        return orders_problem(request, "invalid_state_transition")
    if name == "MenuItemUnavailable":
        ext = {"item_ids": error.item_ids} if getattr(error, "item_ids", None) else None
        return orders_problem(request, "menu_item_unavailable", extensions=ext)
    if name == "OrdersPreconditionRequired":
        return orders_problem(request, "precondition_required")
    if name == "OrdersPreconditionFailed":
        return orders_problem(request, "precondition_failed")
    if name == "IdempotencyKeyInvalid":
        return orders_problem(request, "validation_error", fields=[("idempotency_key", "invalid")])
    if name == "IdempotencyKeyReused":
        return orders_problem(request, "idempotency_key_reused")
    if name == "IdempotencyInProgress":
        return orders_problem(request, "idempotency_in_progress", retry=1)
    if name in ("OrdersRateLimited", "CredentialRateLimited"):
        return orders_problem(request, "rate_limited", retry=error.retry_after)
    if name in ("OrdersUnavailable", "CredentialUnavailable", "DependencyUnavailable"):
        return orders_problem(
            request, "service_unavailable", retry=getattr(error, "retry_after", None)
        )
    return orders_problem(request, "internal_error")


def session_workspace(request):
    raw = request.headers.get("Modora-Workspace")
    if raw is None:
        return None, orders_problem(
            request, "validation_error", fields=[("modora_workspace", "required")]
        )
    try:
        workspace_id = UUID(raw)
        if str(workspace_id) != raw:
            raise ValueError
    except (ValueError, TypeError):
        return None, orders_problem(
            request, "validation_error", fields=[("modora_workspace", "invalid")]
        )
    return workspace_id, None


def reject_body(request):
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            return orders_problem(request, "validation_error", fields=[("body", "invalid")])
    except (ValueError, RequestDataTooBig):
        return orders_problem(request, "validation_error", fields=[("body", "invalid")])
    return None


def authenticate_orders_request(request, *, required_scope: str, write: bool):
    if request.headers.get("Authorization") is not None:
        if (
            not secure_transport(request)
            or request.COOKIES.get("modora_session")
            or request.headers.get("Modora-Workspace") is not None
        ):
            return None, None, orders_problem(request, "permission_denied")
        match = BEARER.fullmatch(request.headers.get("Authorization", ""))
        if not match:
            return None, None, bearer_unauthorized(request)
        source = source_address(request)
        try:
            principal = credential_authentication().authenticate_credential(
                match.group(1), source=source
            )
        except Exception as error:  # noqa: BLE001
            return None, None, map_orders_error(request, error)
        if required_scope not in principal.scopes:
            return None, None, orders_problem(request, "permission_denied")
        actor = OrdersCredentialActor(principal.credential_id, principal.workspace_id, source)
        return actor, principal.workspace_id, None

    if not permitted(request):
        return None, None, orders_problem(request, "permission_denied")
    if write:
        denied = CsrfViewMiddleware(lambda req: None).process_view(
            request, lambda req: None, (), {}
        )
        if denied is not None:
            return None, None, denied
    workspace_id, rejected = session_workspace(request)
    if rejected is not None:
        return None, None, rejected
    actor = OrdersSessionActor(request.COOKIES.get("modora_session", ""), source_address(request))
    return actor, workspace_id, None


def snapshot_response(snapshot, *, status=200, replayed=False, location=None):
    response = JsonResponse(snapshot.body, status=status)
    response["ETag"] = snapshot.etag
    if replayed:
        response["Idempotent-Replayed"] = "true"
    if location is not None:
        response["Location"] = location
    return response
