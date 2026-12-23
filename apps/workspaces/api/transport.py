from uuid import UUID

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse

from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import locale_for

PROBLEMS = {
    "not_found": (404, "Workspace not found.", "مساحة العمل غير موجودة."),
    "precondition_failed": (
        412,
        "Reload and review the latest settings.",
        "أعد تحميل الإعدادات الأخيرة وراجعها.",
    ),
    "precondition_required": (
        428,
        "Read the current settings and retry with their ETag.",
        "اقرأ الإعدادات الحالية وأعد المحاولة باستخدام وسمها.",
    ),
    "validation_error": (400, "Check the submitted fields.", "تحقق من الحقول المدخلة."),
    "authentication_required": (401, "Please sign in again.", "يرجى تسجيل الدخول مجدداً."),
    "permission_denied": (403, "This request is not permitted.", "هذا الطلب غير مسموح."),
    "method_not_allowed": (405, "This method is not allowed.", "طريقة الطلب غير مسموحة."),
    "idempotency_in_progress": (409, "This attempt is in progress.", "هذه المحاولة قيد التنفيذ."),
    "idempotency_key_reused": (
        409,
        "This attempt has different details.",
        "تختلف تفاصيل هذه المحاولة.",
    ),
    "workspace_already_owned": (409, "You already own a workspace.", "لديك مساحة عمل بالفعل."),
    "payload_too_large": (413, "The request is too large.", "حجم الطلب كبير جداً."),
    "unsupported_media_type": (415, "Send JSON for this action.", "أرسل الطلب بصيغة JSON."),
    "rate_limited": (429, "Please wait before trying again.", "يرجى الانتظار قبل المحاولة مجدداً."),
    "internal_error": (500, "An unexpected error occurred.", "حدث خطأ غير متوقع."),
    "service_unavailable": (
        503,
        "Workspace setup is temporarily unavailable.",
        "إعداد مساحة العمل غير متاح مؤقتاً.",
    ),
}
FIELDS = {
    "required": ("This field is required.", "هذا الحقل مطلوب."),
    "invalid": ("Enter a valid value.", "أدخل قيمة صالحة."),
    "invalid_length": ("Use at most 120 characters.", "استخدم 120 حرفاً على الأكثر."),
}


def workspace_problem(request, code, *, fields=(), retry=None, allow=None):
    status, en, ar = PROBLEMS[code]
    arabic = locale_for(request) == "ar"
    detail = ar if arabic else en
    response = JsonResponse(
        {
            "type": f"/errors/{code}",
            "title": detail,
            "status": status,
            "code": code,
            "detail": detail,
            "request_id": request.modora_request_id,
            "errors": [
                {"field": field, "code": reason, "message": FIELDS[reason][int(arabic)]}
                for field, reason in fields
            ],
        },
        status=status,
        content_type="application/problem+json",
    )
    if retry:
        response["Retry-After"] = str(retry)
    if allow:
        response["Allow"] = allow
    return response


def guard(request, method):
    if request.method != method:
        return workspace_problem(request, "method_not_allowed", allow=method)
    if not permitted(request):
        return workspace_problem(request, "permission_denied")
    if request.GET:
        return workspace_problem(request, "validation_error", fields=[("body", "invalid")])
    if method == "GET":
        try:
            if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
                return workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        except (ValueError, RequestDataTooBig):
            return workspace_problem(request, "validation_error", fields=[("body", "invalid")])
    elif request.content_type != "application/json":
        return workspace_problem(request, "unsupported_media_type")
    return None


def settings_scope(request):
    value = request.headers.get("Modora-Workspace")
    if value is None:
        return None, workspace_problem(
            request, "validation_error", fields=[("modora_workspace", "required")]
        )
    try:
        identifier = UUID(value)
        if str(identifier) != value:
            raise ValueError
    except ValueError:
        return None, workspace_problem(
            request, "validation_error", fields=[("modora_workspace", "invalid")]
        )
    return identifier, None


def settings_guard(request):
    if request.method not in ("GET", "PATCH"):
        return workspace_problem(request, "method_not_allowed", allow="GET, PATCH")
    if not permitted(request):
        return workspace_problem(request, "permission_denied")
    if request.GET:
        return workspace_problem(request, "validation_error", fields=[("body", "invalid")])
    if request.method == "GET":
        try:
            if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
                return workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        except (ValueError, RequestDataTooBig):
            return workspace_problem(request, "validation_error", fields=[("body", "invalid")])
    return None
