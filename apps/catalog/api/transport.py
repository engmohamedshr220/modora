from uuid import UUID

from django.core.exceptions import RequestDataTooBig

from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import locale_for
from modora.api.transport import problem_response

PROBLEMS = {
    "not_found": (404, "Profile not found.", "الملف المهني غير موجود."),
    "conflict": (
        409,
        "This profile URL slug is already in use.",
        "هذا المعرف المختصر مستخدم بالفعل.",
    ),
    "precondition_failed": (
        412,
        "Reload and review the latest profile.",
        "أعد تحميل الملف المهني الأخير وراجعه.",
    ),
    "precondition_required": (
        428,
        "Read the current profile and retry with its ETag.",
        "اقرأ الملف المهني الحالي وأعد المحاولة باستخدام وسمه.",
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
        "Catalog service is temporarily unavailable.",
        "خدمة الدليل غير متاحة مؤقتاً.",
    ),
    "entitlement_required": (
        403,
        "This module is not enabled for the workspace.",
        "هذه الوحدة غير مفعلة لمساحة العمل.",
    ),
    "invalid_state_transition": (
        409,
        "This profile cannot transition from its current status.",
        "لا يمكن تغيير حالة الملف المهني من حالته الحالية.",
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


def profile_problem(request, code, *, fields=(), retry=None, allow=None):
    status, en, ar = PROBLEMS[code]
    arabic = locale_for(request) == "ar"
    errors = [
        {"field": field, "code": reason, "message": FIELDS[reason][int(arabic)]}
        for field, reason in fields
    ]
    return problem_response(request, code, status, en, ar, errors=errors, retry=retry, allow=allow)


LOCATION_PROBLEM_OVERRIDES = {
    "not_found": (404, "Location not found.", "الموقع غير موجود."),
    "precondition_failed": (
        412,
        "Reload and review the latest location.",
        "أعد تحميل الموقع الأخير وراجعه.",
    ),
    "precondition_required": (
        428,
        "Read the current location and retry with its ETag.",
        "اقرأ الموقع الحالي وأعد المحاولة باستخدام وسمه.",
    ),
}


def location_problem(request, code, *, fields=(), retry=None, allow=None):
    status, en, ar = LOCATION_PROBLEM_OVERRIDES.get(code) or PROBLEMS[code]
    arabic = locale_for(request) == "ar"
    errors = [
        {"field": field, "code": reason, "message": FIELDS[reason][int(arabic)]}
        for field, reason in fields
    ]
    return problem_response(request, code, status, en, ar, errors=errors, retry=retry, allow=allow)


SERVICE_PROBLEM_OVERRIDES = {
    "not_found": (404, "Service not found.", "الخدمة غير موجودة."),
    "precondition_failed": (
        412,
        "Reload and review the latest service.",
        "أعد تحميل الخدمة الأخيرة وراجعها.",
    ),
    "precondition_required": (
        428,
        "Read the current service and retry with its ETag.",
        "اقرأ الخدمة الحالية وأعد المحاولة باستخدام وسمها.",
    ),
    "entitlement_required": (
        403,
        "This module is not enabled for the workspace.",
        "هذه الوحدة غير مفعلة لمساحة العمل.",
    ),
    "plan_limit_reached": (
        403,
        "Your plan limit for active services has been reached.",
        "تم الوصول إلى الحد الأقصى للخدمات النشطة في خطتك.",
    ),
}


def service_problem(request, code, *, fields=(), retry=None, allow=None):
    status, en, ar = SERVICE_PROBLEM_OVERRIDES.get(code) or PROBLEMS[code]
    arabic = locale_for(request) == "ar"
    errors = [
        {"field": field, "code": reason, "message": FIELDS[reason][int(arabic)]}
        for field, reason in fields
    ]
    return problem_response(request, code, status, en, ar, errors=errors, retry=retry, allow=allow)


PROVIDER_PROBLEM_OVERRIDES = {
    "not_found": (404, "Provider not found.", "مقدم الخدمة غير موجود."),
    "conflict": (
        409,
        "A provider for this membership already exists.",
        "يوجد مقدم خدمة لهذه العضوية بالفعل.",
    ),
    "precondition_failed": (
        412,
        "Reload and review the latest provider.",
        "أعد تحميل بيانات مقدم الخدمة الأخيرة وراجعها.",
    ),
    "precondition_required": (
        428,
        "Read the current provider and retry with its ETag.",
        "اقرأ بيانات مقدم الخدمة الحالية وأعد المحاولة باستخدام وسمها.",
    ),
}

ASSIGNMENT_PROBLEM_OVERRIDES = {
    "not_found": (404, "Provider assignment not found.", "تعيين مقدم الخدمة غير موجود."),
    "conflict": (
        409,
        "This provider is already assigned to that service and location.",
        "مقدم الخدمة معيّن بالفعل لهذه الخدمة والموقع.",
    ),
}


def provider_problem(request, code, *, fields=(), retry=None, allow=None):
    status, en, ar = PROVIDER_PROBLEM_OVERRIDES.get(code) or PROBLEMS[code]
    arabic = locale_for(request) == "ar"
    errors = [
        {"field": field, "code": reason, "message": FIELDS[reason][int(arabic)]}
        for field, reason in fields
    ]
    return problem_response(request, code, status, en, ar, errors=errors, retry=retry, allow=allow)


def assignment_problem(request, code, *, fields=(), retry=None, allow=None):
    status, en, ar = ASSIGNMENT_PROBLEM_OVERRIDES.get(code) or PROBLEMS[code]
    arabic = locale_for(request) == "ar"
    errors = [
        {"field": field, "code": reason, "message": FIELDS[reason][int(arabic)]}
        for field, reason in fields
    ]
    return problem_response(request, code, status, en, ar, errors=errors, retry=retry, allow=allow)


RESOURCE_PROBLEM_OVERRIDES = {
    "not_found": (404, "Bookable resource not found.", "المورد القابل للحجز غير موجود."),
    "conflict": (
        409,
        "A bookable resource with this code already exists at this location.",
        "يوجد مورد قابل للحجز بهذا الرمز بالفعل في هذا الموقع.",
    ),
    "invalid_state_transition": (
        409,
        "This bookable resource cannot transition from its current status.",
        "لا يمكن تغيير حالة هذا المورد من حالته الحالية.",
    ),
    "precondition_failed": (
        412,
        "Reload and review the latest bookable resource.",
        "أعد تحميل المورد الأخير وراجعه.",
    ),
    "precondition_required": (
        428,
        "Read the current bookable resource and retry with its ETag.",
        "اقرأ المورد الحالي وأعد المحاولة باستخدام وسمه.",
    ),
    "entitlement_required": (
        403,
        "This module is not enabled for the workspace.",
        "هذه الوحدة غير مفعلة لمساحة العمل.",
    ),
}


def resource_problem(request, code, *, fields=(), retry=None, allow=None):
    status, en, ar = RESOURCE_PROBLEM_OVERRIDES.get(code) or PROBLEMS[code]
    arabic = locale_for(request) == "ar"
    errors = [
        {"field": field, "code": reason, "message": FIELDS[reason][int(arabic)]}
        for field, reason in fields
    ]
    return problem_response(request, code, status, en, ar, errors=errors, retry=retry, allow=allow)


def profile_guard(request):
    if request.method not in ("GET", "PATCH"):
        return profile_problem(request, "method_not_allowed", allow="GET, PATCH")
    if not permitted(request):
        return profile_problem(request, "permission_denied")
    if request.GET:
        return profile_problem(request, "validation_error", fields=[("body", "invalid")])
    if request.method == "GET":
        try:
            if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
                return profile_problem(request, "validation_error", fields=[("body", "invalid")])
        except (ValueError, RequestDataTooBig):
            return profile_problem(request, "validation_error", fields=[("body", "invalid")])
    return None


def profile_scope(request):
    value = request.headers.get("Modora-Workspace")
    if value is None:
        return None, profile_problem(
            request, "validation_error", fields=[("modora_workspace", "required")]
        )
    try:
        identifier = UUID(value)
        if str(identifier) != value:
            raise ValueError
    except ValueError:
        return None, profile_problem(
            request, "validation_error", fields=[("modora_workspace", "invalid")]
        )
    return identifier, None
