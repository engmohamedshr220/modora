"""Bilingual RFC 7807 problem responses for payments endpoints."""

from apps.identity.api.transport import locale_for
from modora.api.transport import problem_response

PROBLEMS = {
    "validation_error": (400, "Check the submitted fields.", "تحقق من الحقول المدخلة."),
    "idempotency_key_required": (
        400,
        "Idempotency-Key header is required.",
        "ترويسة Idempotency-Key مطلوبة.",
    ),
    "webhook_payload_mismatch": (
        400,
        "Webhook payload does not match payment record.",
        "بيانات الإشعار لا تطابق سجل الدفع.",
    ),
    "authentication_required": (401, "Please sign in again.", "يرجى تسجيل الدخول مجدداً."),
    "invalid_webhook_signature": (
        401,
        "Invalid webhook signature.",
        "توقيع الإشعار غير صالح.",
    ),
    "forbidden": (403, "This request is not permitted.", "هذا الطلب غير مسموح."),
    "entitlement_required": (
        403,
        "Payments module is not enabled for this workspace.",
        "وحدة المدفوعات غير مفعلة لمساحة العمل.",
    ),
    "sandbox_gateway_disabled": (
        403,
        "Sandbox payment gateway is disabled in this environment.",
        "بوابة الدفع التجريبية معطلة في هذه البيئة.",
    ),
    "not_found": (404, "Payment resource not found.", "مورد الدفع غير موجود."),
    "method_not_allowed": (405, "This method is not allowed.", "طريقة الطلب غير مسموحة."),
    "conflict": (409, "A conflicting resource already exists.", "يوجد مورد متعارض بالفعل."),
    "stale_version": (
        409,
        "Reload and review the latest version.",
        "أعد التحميل وراجع أحدث إصدار.",
    ),
    "invalid_state_transition": (
        409,
        "This state transition is not allowed.",
        "لا يُسمح بهذا الانتقال في الحالة.",
    ),
    "reconciliation_required": (
        409,
        "Reconcile the pending unknown payment before initiating a new checkout.",
        "يجب تسوية عملية الدفع غير المؤكدة قبل بدء عملية دفع جديدة.",
    ),
    "refund_limit_exceeded": (
        409,
        "Refund exceeds the remaining refundable amount.",
        "يتجاوز مبلغ الاسترداد الرصيد المتاح للاسترداد.",
    ),
    "idempotency_key_reused": (
        409,
        "This attempt has different details.",
        "تختلف تفاصيل هذه المحاولة.",
    ),
    "idempotency_in_progress": (409, "This attempt is in progress.", "هذه المحاولة قيد التنفيذ."),
    "payload_too_large": (413, "The request is too large.", "حجم الطلب كبير جداً."),
    "unsupported_media_type": (415, "Send JSON for this action.", "أرسل الطلب بصيغة JSON."),
    "precondition_required": (
        428,
        "Read the current resource and retry with its ETag.",
        "اقرأ المورد الحالي وأعد المحاولة باستخدام وسمه.",
    ),
    "rate_limited": (429, "Please wait before trying again.", "يرجى الانتظار قبل المحاولة مجدداً."),
    "gateway_rejected": (
        422,
        "Payment gateway rejected the request.",
        "رفضت بوابة الدفع الطلب.",
    ),
    "gateway_timeout": (
        504,
        "Payment gateway timed out; reconciliation is required.",
        "انتهت مهلة بوابة الدفع؛ يجب إجراء التسوية.",
    ),
    "gateway_contract_unverified": (
        501,
        "This payment gateway integration is pending official provider documentation.",
        "تكامل بوابة الدفع هذه بانتظار التوثيق الرسمي للمزود.",
    ),
    "internal_error": (500, "An unexpected error occurred.", "حدث خطأ غير متوقع."),
    "service_unavailable": (
        503,
        "Payments service is temporarily unavailable.",
        "خدمة المدفوعات غير متاحة مؤقتاً.",
    ),
}

FIELDS = {
    "required": ("This field is required.", "هذا الحقل مطلوب."),
    "invalid": ("Enter a valid value.", "أدخل قيمة صالحة."),
    "invalid_length": (
        "This value exceeds the allowed length.",
        "قيمة هذا الحقل خارج الطول المسموح.",
    ),
}


def payment_problem(request, code, *, fields=(), retry=None, allow=None, extensions=None):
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
