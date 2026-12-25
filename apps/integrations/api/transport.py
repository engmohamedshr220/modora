from apps.identity.api.transport import locale_for
from modora.api.transport import problem_response

PROBLEMS = {
    "validation_error": (400, "Check the submitted fields.", "تحقق من الحقول المدخلة."),
    "authentication_required": (401, "Authentication is required.", "المصادقة مطلوبة."),
    "permission_denied": (403, "This request is not permitted.", "هذا الطلب غير مسموح."),
    "not_found": (404, "Resource not found.", "المورد غير موجود."),
    "method_not_allowed": (405, "This method is not allowed.", "طريقة الطلب غير مسموحة."),
    "idempotency_key_reused": (
        409,
        "This key was used for another request.",
        "استُخدم المفتاح لطلب آخر.",
    ),
    "invalid_state_transition": (
        409,
        "This credential is no longer active.",
        "لم يعد هذا الاعتماد نشطاً.",
    ),
    "payload_too_large": (413, "The request is too large.", "حجم الطلب كبير جداً."),
    "unsupported_media_type": (415, "Send JSON for this action.", "أرسل الطلب بصيغة JSON."),
    "rate_limited": (429, "Please wait before trying again.", "يرجى الانتظار قبل المحاولة مجدداً."),
    "service_unavailable": (
        503,
        "The service is temporarily unavailable.",
        "الخدمة غير متاحة مؤقتاً.",
    ),
    "internal_error": (500, "An unexpected error occurred.", "حدث خطأ غير متوقع."),
}


def problem(request, code, *, field=None, retry=None, allow=None):
    status, english, arabic = PROBLEMS[code]
    detail = arabic if locale_for(request) == "ar" else english
    errors = ({"field": field, "code": "invalid", "message": detail},) if field else ()
    headers = (
        {"WWW-Authenticate": "Bearer"}
        if code == "authentication_required" and request.path == "/v1/api_credentials/self"
        else None
    )
    return problem_response(
        request,
        code,
        status,
        english,
        arabic,
        errors=errors,
        retry=retry,
        allow=allow,
        headers=headers,
    )


def timestamp(value):
    from datetime import UTC

    return value.astimezone(UTC).isoformat().replace("+00:00", "Z") if value else None


def metadata_body(item):
    return {
        "id": str(item.id),
        "workspace_id": str(item.workspace_id),
        "label": item.label,
        "scopes": list(item.scopes),
        "status": item.status,
        "created_at": timestamp(item.created_at),
        "updated_at": timestamp(item.updated_at),
        "expires_at": timestamp(item.expires_at),
        "revoked_at": timestamp(item.revoked_at),
    }
