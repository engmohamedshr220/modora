from apps.identity.api.transport import locale_for
from modora.api.transport import problem_response

PROBLEMS = {
    "assignee_unavailable": (422, "This assignee is unavailable.", "المكلف غير متاح."),
    "assignee_out_of_scope": (
        422,
        "This assignment is outside the active scope.",
        "هذا التكليف خارج النطاق النشط.",
    ),
    "follow_up_terminal": (409, "This follow-up is closed.", "هذه المتابعة مغلقة."),
    "follow_up_not_assigned": (
        403,
        "Only the assigned provider can complete this follow-up.",
        "يمكن لمقدم الخدمة المكلف فقط إكمال هذه المتابعة.",
    ),
    "nonexistent_local_time": (
        422,
        "This local time does not exist.",
        "هذا الوقت المحلي غير موجود.",
    ),
    "ambiguous_local_time": (
        422,
        "Choose an offset for this local time.",
        "اختر إزاحة لهذا الوقت المحلي.",
    ),
    "workspace_time_zone_changed": (
        409,
        "The workspace time zone changed.",
        "تغيرت المنطقة الزمنية لمساحة العمل.",
    ),
    "validation_error": (400, "Check the submitted fields.", "تحقق من الحقول المدخلة."),
    "authentication_required": (401, "Please sign in again.", "يرجى تسجيل الدخول مجدداً."),
    "permission_denied": (403, "This request is not permitted.", "هذا الطلب غير مسموح."),
    "entitlement_required": (
        403,
        "CRM is not enabled for this workspace.",
        "وحدة إدارة العملاء غير مفعلة لمساحة العمل.",
    ),
    "not_found": (404, "Lead not found.", "العميل المحتمل غير موجود."),
    "method_not_allowed": (405, "This method is not allowed.", "طريقة الطلب غير مسموحة."),
    "idempotency_key_reused": (
        409,
        "This attempt has different details.",
        "تختلف تفاصيل هذه المحاولة.",
    ),
    "idempotency_in_progress": (409, "This attempt is in progress.", "هذه المحاولة قيد التنفيذ."),
    "precondition_failed": (
        412,
        "Reload and review the latest lead.",
        "أعد تحميل العميل المحتمل الأخير وراجعه.",
    ),
    "payload_too_large": (413, "The request is too large.", "حجم الطلب كبير جداً."),
    "unsupported_media_type": (415, "Send JSON for this action.", "أرسل الطلب بصيغة JSON."),
    "precondition_required": (
        428,
        "Read the current lead and retry with its ETag.",
        "اقرأ العميل المحتمل الحالي وأعد المحاولة باستخدام وسمه.",
    ),
    "rate_limited": (429, "Please wait before trying again.", "يرجى الانتظار قبل المحاولة مجدداً."),
    "internal_error": (500, "An unexpected error occurred.", "حدث خطأ غير متوقع."),
    "service_unavailable": (
        503,
        "CRM service is temporarily unavailable.",
        "خدمة إدارة العملاء غير متاحة مؤقتاً.",
    ),
    "deal_already_exists": (
        409,
        "This lead already has a deal.",
        "لدى العميل المحتمل صفقة بالفعل.",
    ),
    "lead_scope_inactive": (
        409,
        "The lead scope is no longer active.",
        "نطاق العميل المحتمل لم يعد نشطاً.",
    ),
    "invalid_state_transition": (
        409,
        "This stage transition is not allowed.",
        "لا يُسمح بهذا الانتقال بين المراحل.",
    ),
    "stage_occupied": (409, "The stage still contains deals.", "لا تزال المرحلة تحتوي على صفقات."),
}
FIELDS = {
    "required": ("This field is required.", "هذا الحقل مطلوب."),
    "invalid": ("Enter a valid value.", "أدخل قيمة صالحة."),
    "invalid_length": (
        "This value exceeds the maximum length.",
        "تجاوزت هذه القيمة الحد الأقصى للطول.",
    ),
}


def crm_problem(request, code, *, fields=(), retry=None, allow=None, extensions=None):
    status, en, ar = PROBLEMS[code]
    arabic = locale_for(request) == "ar"
    errors = [
        {
            "field": field,
            "code": reason,
            "message": FIELDS[reason][int(arabic)],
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
