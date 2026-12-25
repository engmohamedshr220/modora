from uuid import UUID

from apps.identity.api.transport import locale_for
from modora.api.transport import problem_response

PROBLEMS = {
    "not_found": (404, "Customer not found.", "العميل غير موجود."),
    "conflict": (
        409,
        "A customer with these matching details already exists.",
        "يوجد عميل بهذه البيانات المطابقة بالفعل.",
    ),
    "precondition_failed": (
        412,
        "Reload and review the latest customer record.",
        "أعد تحميل سجل العميل الأخير وراجعه.",
    ),
    "precondition_required": (
        428,
        "Read the current customer record and retry with its ETag.",
        "اقرأ سجل العميل الحالي وأعد المحاولة باستخدام وسمه.",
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
    "payload_too_large": (413, "The request is too large.", "حجم الطلب كبير جداً."),
    "unsupported_media_type": (415, "Send JSON for this action.", "أرسل الطلب بصيغة JSON."),
    "rate_limited": (429, "Please wait before trying again.", "يرجى الانتظار قبل المحاولة مجدداً."),
    "internal_error": (500, "An unexpected error occurred.", "حدث خطأ غير متوقع."),
    "service_unavailable": (
        503,
        "Customer service is temporarily unavailable.",
        "خدمة العملاء غير متاحة مؤقتاً.",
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


def customer_problem(request, code, *, fields=(), retry=None, allow=None):
    status, en, ar = PROBLEMS[code]
    arabic = locale_for(request) == "ar"
    errors = [
        {"field": field, "code": reason, "message": FIELDS[reason][int(arabic)]}
        for field, reason in fields
    ]
    return problem_response(request, code, status, en, ar, errors=errors, retry=retry, allow=allow)


def customer_scope(request):
    value = request.headers.get("Modora-Workspace")
    if value is None:
        return None, customer_problem(
            request, "validation_error", fields=[("modora_workspace", "required")]
        )
    try:
        identifier = UUID(value)
        if str(identifier) != value:
            raise ValueError
    except ValueError:
        return None, customer_problem(
            request, "validation_error", fields=[("modora_workspace", "invalid")]
        )
    return identifier, None
