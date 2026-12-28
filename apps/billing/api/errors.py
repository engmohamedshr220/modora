from apps.identity.api.transport import locale_for
from modora.api.transport import problem_response

PROBLEMS = {
    "validation_error": (400, "Check the submitted fields.", "تحقق من الحقول المدخلة."),
    "authentication_required": (401, "Please sign in again.", "يرجى تسجيل الدخول مجدداً."),
    "permission_denied": (403, "This request is not permitted.", "هذا الطلب غير مسموح."),
    "entitlement_required": (
        403,
        "Billing is not enabled for this workspace.",
        "وحدة الفوترة غير مفعلة لمساحة العمل.",
    ),
    "not_found": (404, "Billing record not found.", "سجل الفوترة غير موجود."),
    "method_not_allowed": (405, "This method is not allowed.", "طريقة الطلب غير مسموحة."),
    "idempotency_key_reused": (
        409,
        "This attempt has different details.",
        "تختلف تفاصيل هذه المحاولة.",
    ),
    "idempotency_in_progress": (409, "This attempt is in progress.", "هذه المحاولة قيد التنفيذ."),
    "invalid_state_transition": (
        409,
        "This billing record state change is not allowed.",
        "تغيير حالة سجل الفوترة غير مسموح.",
    ),
    "stale_version": (
        409,
        "Reload and review the latest billing record.",
        "أعد تحميل سجل الفوترة الأخير وراجعه.",
    ),
    "payload_too_large": (413, "The request is too large.", "حجم الطلب كبير جداً."),
    "unsupported_media_type": (415, "Send JSON for this action.", "أرسل الطلب بصيغة JSON."),
    "precondition_required": (
        428,
        "Read the current billing record and retry with its ETag.",
        "اقرأ سجل الفوترة الحالي وأعد المحاولة باستخدام وسمه.",
    ),
    "rate_limited": (429, "Please wait before trying again.", "يرجى الانتظار قبل المحاولة مجدداً."),
    "internal_error": (500, "An unexpected error occurred.", "حدث خطأ غير متوقع."),
    "service_unavailable": (
        503,
        "Billing service is temporarily unavailable.",
        "خدمة الفوترة غير متاحة مؤقتاً.",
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


def billing_problem(request, code, *, fields=(), retry=None, allow=None, extensions=None):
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
