import json
import re
from uuid import UUID

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware

from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import locale_for, source_address, unique_object
from apps.integrations.api.credentials import BEARER, secure_transport
from apps.integrations.bootstrap import credential_authentication
from apps.legal.application.ports import LegalCredentialActor, LegalSessionActor
from modora.api.transport import problem_response

MAX_BODY_BYTES = 16384
MAX_CURSOR_LENGTH = 1024
LIMIT_PATTERN = re.compile(r"[0-9]{1,3}", re.ASCII)

PROBLEMS = {
    "validation_error": (400, "Check the submitted fields.", "تحقق من الحقول المدخلة."),
    "authentication_required": (401, "Please sign in again.", "يرجى تسجيل الدخول مجدداً."),
    "permission_denied": (403, "This request is not permitted.", "هذا الطلب غير مسموح."),
    "entitlement_required": (
        403,
        "Legal Practice is not enabled for this workspace.",
        "وحدة الشؤون القانونية غير مفعلة لمساحة العمل.",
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
    "precondition_failed": (
        412,
        "Reload and review the latest version.",
        "أعد تحميل أحدث نسخة وراجعها.",
    ),
    "payload_too_large": (413, "The request is too large.", "حجم الطلب كبير جداً."),
    "unsupported_media_type": (415, "Unsupported content type.", "نوع المحتوى غير مدعوم."),
    "precondition_required": (
        428,
        "Read the current resource and retry with its ETag.",
        "اقرأ المورد الحالي وأعد المحاولة باستخدام وسمه.",
    ),
    "rate_limited": (429, "Please wait before trying again.", "يرجى الانتظار قبل المحاولة مجدداً."),
    "internal_error": (500, "An unexpected error occurred.", "حدث خطأ غير متوقع."),
    "service_unavailable": (
        503,
        "Legal service is temporarily unavailable.",
        "الخدمة القانونية غير متاحة مؤقتاً.",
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


def legal_problem(request, code, *, fields=(), retry=None, allow=None, extensions=None):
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
    response = legal_problem(request, "authentication_required")
    response["WWW-Authenticate"] = "Bearer"
    return response


def map_legal_error(request, error):
    name = type(error).__name__
    if name in ("AuthenticationRequired", "CredentialAuthenticationRequired"):
        return bearer_unauthorized(request)
    if name == "LegalNotFound":
        return legal_problem(request, "not_found")
    if name in ("LegalPermissionDenied", "CredentialPermissionDenied"):
        return legal_problem(request, "permission_denied")
    if name == "LegalEntitlementRequired":
        return legal_problem(request, "entitlement_required")
    if name == "InvalidLegalInput":
        return legal_problem(request, "validation_error", fields=error.errors)
    if name in (
        "InvalidCaseTransition",
        "InvalidDocumentTransition",
        "InvalidTaskTransition",
    ):
        return legal_problem(request, "invalid_state_transition")
    if name == "LegalPreconditionRequired":
        return legal_problem(request, "precondition_required")
    if name == "LegalPreconditionFailed":
        return legal_problem(request, "precondition_failed")
    if name == "DocumentPayloadTooLarge":
        return legal_problem(request, "payload_too_large")
    if name == "DocumentUnsupportedMediaType":
        return legal_problem(request, "unsupported_media_type")
    if name == "IdempotencyKeyInvalid":
        return legal_problem(request, "validation_error", fields=[("idempotency_key", "invalid")])
    if name == "IdempotencyKeyReused":
        return legal_problem(request, "idempotency_key_reused")
    if name == "IdempotencyInProgress":
        return legal_problem(request, "idempotency_in_progress", retry=1)
    if name in ("LegalRateLimited", "CredentialRateLimited"):
        return legal_problem(request, "rate_limited", retry=error.retry_after)
    if name in ("LegalUnavailable", "CredentialUnavailable", "DependencyUnavailable"):
        return legal_problem(
            request, "service_unavailable", retry=getattr(error, "retry_after", None)
        )
    return legal_problem(request, "internal_error")


def session_workspace(request):
    raw = request.headers.get("Modora-Workspace")
    if raw is None:
        return None, legal_problem(
            request, "validation_error", fields=[("modora_workspace", "required")]
        )
    try:
        workspace_id = UUID(raw)
        if str(workspace_id) != raw:
            raise ValueError
    except (ValueError, TypeError):
        return None, legal_problem(
            request, "validation_error", fields=[("modora_workspace", "invalid")]
        )
    return workspace_id, None


def reject_body(request):
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            return legal_problem(request, "validation_error", fields=[("body", "invalid")])
    except (ValueError, RequestDataTooBig):
        return legal_problem(request, "validation_error", fields=[("body", "invalid")])
    return None


def _reject_nonstandard_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def _validate_json_unicode(value):
    pending = [value]
    while pending:
        current = pending.pop()
        if isinstance(current, str):
            if any(0xD800 <= ord(char) <= 0xDFFF for char in current):
                raise ValueError("JSON strings cannot contain unpaired surrogates.")
        elif isinstance(current, list):
            pending.extend(current)
        elif isinstance(current, dict):
            pending.extend(current.keys())
            pending.extend(current.values())


def parse_json_body(request, *, max_bytes=MAX_BODY_BYTES):
    if request.content_type != "application/json":
        return None, legal_problem(request, "unsupported_media_type")
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            return None, legal_problem(request, "validation_error", fields=[("body", "invalid")])
        if length > max_bytes:
            return None, legal_problem(request, "payload_too_large")
        body = request.read(max_bytes + 1)
        if len(body) > max_bytes:
            return None, legal_problem(request, "payload_too_large")
        data = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=_reject_nonstandard_constant,
        )
        _validate_json_unicode(data)
    except (ValueError, UnicodeError, RequestDataTooBig, RecursionError):
        return None, legal_problem(request, "validation_error", fields=[("body", "invalid")])
    return data, None


def authenticate_legal_request(request, *, required_scope: str, write: bool):
    if request.headers.get("Authorization") is not None:
        if (
            not secure_transport(request)
            or request.COOKIES.get("modora_session")
            or request.headers.get("Modora-Workspace") is not None
        ):
            return None, None, legal_problem(request, "permission_denied")
        match = BEARER.fullmatch(request.headers.get("Authorization", ""))
        if not match:
            return None, None, bearer_unauthorized(request)
        source = source_address(request)
        try:
            principal = credential_authentication().authenticate_credential(
                match.group(1), source=source
            )
        except Exception as error:  # noqa: BLE001
            return None, None, map_legal_error(request, error)
        if required_scope not in principal.scopes:
            return None, None, legal_problem(request, "permission_denied")
        actor = LegalCredentialActor(principal.credential_id, principal.workspace_id, source)
        return actor, principal.workspace_id, None

    if not permitted(request):
        return None, None, legal_problem(request, "permission_denied")
    if write:
        denied = CsrfViewMiddleware(lambda req: None).process_view(
            request, lambda req: None, (), {}
        )
        if denied is not None:
            return None, None, denied
    workspace_id, rejected = session_workspace(request)
    if rejected is not None:
        return None, None, rejected
    actor = LegalSessionActor(request.COOKIES.get("modora_session", ""), source_address(request))
    return actor, workspace_id, None


def snapshot_response(snapshot, *, status=200, replayed=False, location=None):
    response = JsonResponse(snapshot.body, status=status)
    response["ETag"] = snapshot.etag
    if replayed:
        response["Idempotent-Replayed"] = "true"
    if location is not None:
        response["Location"] = location
    return response


def parse_limit_and_cursor(request, *, default: int = 20, maximum: int = 50):
    raw_limit = request.GET.get("limit", str(default))
    if not LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= maximum:
        return None, legal_problem(request, "validation_error", fields=[("limit", "invalid")])
    cursor = request.GET.get("cursor")
    if cursor is not None and len(cursor) > MAX_CURSOR_LENGTH:
        return None, legal_problem(request, "validation_error", fields=[("cursor", "invalid")])
    return (int(raw_limit), cursor), None
