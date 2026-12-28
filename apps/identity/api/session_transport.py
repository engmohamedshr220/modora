import json
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import RequestDataTooBig, SuspiciousOperation
from django.http import HttpResponse
from django.utils.cache import patch_vary_headers
from django.views.csrf import csrf_failure as django_csrf_failure

from modora.api.transport import problem_response, resolve_request_id

PREFIX = "/v1/identity/sessions"
PROBLEMS = {
    "validation_error": (400, "Check the submitted fields.", "تحقق من الحقول المدخلة."),
    "invalid_credentials": (
        401,
        "Email or password is incorrect.",
        "البريد الإلكتروني أو كلمة المرور غير صحيحة.",
    ),
    "authentication_required": (401, "Please sign in again.", "يرجى تسجيل الدخول مجدداً."),
    "permission_denied": (403, "This request is not permitted.", "هذا الطلب غير مسموح."),
    "method_not_allowed": (405, "This method is not allowed.", "طريقة الطلب غير مسموحة."),
    "session_already_active": (409, "A session is already active.", "هناك جلسة نشطة بالفعل."),
    "payload_too_large": (413, "The request is too large.", "حجم الطلب كبير جداً."),
    "unsupported_media_type": (415, "Send JSON for this action.", "أرسل الطلب بصيغة JSON."),
    "rate_limited": (429, "Please wait before trying again.", "يرجى الانتظار قبل المحاولة مجدداً."),
    "service_unavailable": (
        503,
        "Sign-in is temporarily unavailable.",
        "تسجيل الدخول غير متاح مؤقتاً.",
    ),
    "internal_error": (500, "An unexpected error occurred.", "حدث خطأ غير متوقع."),
}


def request_id(request):
    return resolve_request_id(request)


class SessionResponseMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not is_identity_browser_path(request.path):
            return self.get_response(request)
        if not getattr(request, "modora_request_id", None):
            request.modora_request_id = request_id(request)
        response = self.get_response(request)
        response["Modora-Request-Id"] = request.modora_request_id
        if response.get("Cache-Control") != "private, no-store":
            response["Cache-Control"] = "no-store"
        if request.path == "/v1/api_credentials/self":
            patch_vary_headers(response, ["Authorization", "Accept-Language"])
        else:
            patch_vary_headers(response, ["Cookie", "Accept-Language"])
        if (
            request.path == "/v1/workspaces/current"
            or is_catalog_path(request.path)
            or is_customers_path(request.path)
            or is_crm_path(request.path)
            or is_billing_path(request.path)
            or is_payments_path(request.path)
            or is_orders_path(request.path)
            or is_legal_path(request.path)
            or is_onboarding_path(request.path)
            or request.path.startswith(
                ("/v1/memberships", "/v1/staff_invitations", "/v1/branches", "/v1/departments")
            )
        ):
            patch_vary_headers(response, ["Authorization", "Modora-Workspace"])
        elif is_credential_management_path(request.path) or is_webhook_path(request.path):
            patch_vary_headers(response, ["Modora-Workspace"])
        return response


def is_session_path(path):
    return path == PREFIX or path.startswith(PREFIX + "/")


def is_identity_browser_path(path):
    prefix = "/v1/identity/recovery"
    return (
        is_session_path(path)
        or path == prefix
        or path.startswith(prefix + "/")
        or is_workspace_path(path)
        or is_credential_path(path)
        or is_webhook_path(path)
        or is_catalog_path(path)
        or is_public_booking_path(path)
        or is_public_orders_path(path)
        or is_customers_path(path)
        or is_crm_path(path)
        or is_billing_path(path)
        or is_payments_path(path)
        or is_orders_path(path)
        or is_legal_path(path)
        or is_onboarding_path(path)
    )


def is_public_booking_path(path):
    segments = path.split("/")
    if (
        len(segments) == 6
        and segments[:4] == ["", "v1", "public", "profiles"]
        and bool(segments[4])
        and segments[5] in ("appointment_booking", "appointment_availability", "appointments")
    ):
        return True
    return (
        len(segments) == 8
        and segments[:4] == ["", "v1", "public", "profiles"]
        and bool(segments[4])
        and segments[5] == "appointments"
        and bool(segments[6])
        and segments[7] in ("reschedule", "cancel")
    )


def is_catalog_path(path):
    return (
        path == "/v1/profile"
        or path.startswith("/v1/profile/")
        or path == "/v1/locations"
        or path.startswith("/v1/locations/")
        or path == "/v1/resources"
        or path.startswith("/v1/resources/")
        or path == "/v1/services"
        or path.startswith("/v1/services/")
        or path == "/v1/providers"
        or path.startswith("/v1/providers/")
        or path == "/v1/provider_assignments"
        or path.startswith("/v1/provider_assignments/")
        or path == "/v1/department_provider_assignments"
        or path.startswith("/v1/department_provider_assignments/")
        or path.startswith("/v1/schedules/")
        or path.startswith("/v1/schedule_exceptions/")
        or path == "/v1/booking_policy"
        or path.startswith("/v1/appointment_buffers/")
        or path
        in (
            "/v1/appointment_offerings",
            "/v1/schedule_coordination",
            "/v1/room_coordination",
            "/v1/appointment_waitlist",
            "/v1/cross_workspace_free_busy",
            "/v1/appointment_availability",
            "/v1/appointment_calendar",
            "/v1/workspace_metrics",
        )
        or path == "/v1/free_busy_grants"
        or path.startswith("/v1/appointment_waitlist/")
        or path.startswith("/v1/free_busy_grants/")
        or path == "/v1/appointments"
        or path.startswith("/v1/appointments/")
        or path == "/v1/occurrences"
        or path.startswith("/v1/occurrences/")
        or path == "/v1/capacity_bookings"
        or path.startswith("/v1/capacity_bookings/")
    )


def is_customers_path(path):
    return (
        path == "/v1/customer_identity_policy"
        or path == "/v1/customers"
        or path.startswith("/v1/customers/")
    )


def is_crm_path(path):
    return (
        path == "/v1/leads"
        or path.startswith("/v1/leads/")
        or path == "/v1/lead_assignees"
        or path == "/v1/deals"
        or path.startswith("/v1/deals/")
        or path == "/v1/follow_ups"
        or path.startswith("/v1/follow_ups/")
        or path == "/v1/pipeline"
    )


def is_billing_path(path):
    return path == "/v1/billing_records" or path.startswith("/v1/billing_records/")


def is_payments_path(path):
    return (
        path == "/v1/payment_gateways"
        or path.startswith("/v1/payment_gateways/")
        or path.startswith("/v1/payments/")
    )


def is_orders_path(path):
    return (
        path == "/v1/menu_items"
        or path.startswith("/v1/menu_items/")
        or path == "/v1/orders"
        or path.startswith("/v1/orders/")
    )


def is_legal_path(path):
    return (
        path == "/v1/cases"
        or path.startswith("/v1/cases/")
        or path == "/v1/case_tasks"
        or path.startswith("/v1/case_tasks/")
    )


def is_public_orders_path(path):
    segments = path.split("/")
    if (
        len(segments) == 6
        and segments[:4] == ["", "v1", "public", "profiles"]
        and bool(segments[4])
        and segments[5] in ("menu", "orders")
    ):
        return True
    return (
        len(segments) == 7
        and segments[:4] == ["", "v1", "public", "profiles"]
        and bool(segments[4])
        and segments[5] == "orders"
        and bool(segments[6])
    )


def is_onboarding_path(path):
    return path in ("/v1/onboarding", "/v1/onboarding/confirm")


def is_workspace_path(path):
    return path in (
        "/v1/workspaces",
        "/v1/workspaces/owned",
        "/v1/workspaces/accessible",
        "/v1/workspaces/current",
        "/v1/workspace_plan_access",
        "/v1/workspace_audit_entries",
        "/v1/workspace_support_access/inspect",
    ) or path.startswith(
        ("/v1/memberships", "/v1/staff_invitations", "/v1/branches", "/v1/departments")
    )


def is_credential_path(path):
    return path == "/v1/api_credentials" or path.startswith("/v1/api_credentials/")


def is_credential_management_path(path):
    return is_credential_path(path) and path != "/v1/api_credentials/self"


def is_webhook_path(path):
    return (
        path == "/v1/webhook_endpoints"
        or path.startswith("/v1/webhook_endpoints/")
        or path == "/v1/webhook_deliveries"
        or path.startswith("/v1/webhook_deliveries/")
    )


RECOVERY_PROBLEMS = {
    "invalid_recovery_code": (
        400,
        "Check the code or request another one.",
        "تحقق من الرمز أو اطلب رمزاً آخر.",
    ),
    "password_confirmation_mismatch": (
        400,
        "The passwords do not match.",
        "كلمتا المرور غير متطابقتين.",
    ),
    "invalid_recovery_password": (
        400,
        "Choose a valid, different password.",
        "اختر كلمة مرور صالحة ومختلفة.",
    ),
    "service_unavailable": (
        503,
        "Recovery is temporarily unavailable.",
        "استعادة الحساب غير متاحة مؤقتاً.",
    ),
}


def problem(request, code, retry=None, allow=None):
    status, en, ar = (
        RECOVERY_PROBLEMS.get(code)
        if request.path.startswith("/v1/identity/recovery") and code in RECOVERY_PROBLEMS
        else PROBLEMS[code]
    )
    return problem_response(request, code, status, en, ar, retry=retry, allow=allow)


def csrf_failure(request, reason=""):
    if is_credential_path(request.path) or is_webhook_path(request.path):
        from apps.integrations.api.transport import problem as credential_problem

        return credential_problem(request, "permission_denied")
    if is_workspace_path(request.path) or is_onboarding_path(request.path):
        from apps.workspaces.api.transport import workspace_problem

        return workspace_problem(request, "permission_denied")
    if is_catalog_path(request.path):
        from apps.catalog.api.transport import profile_problem

        return profile_problem(request, "permission_denied")
    if is_customers_path(request.path):
        from apps.customers.api.transport import customer_problem

        return customer_problem(request, "permission_denied")
    if is_identity_browser_path(request.path):
        return problem(request, "permission_denied")
    return django_csrf_failure(request, reason=reason)


def permitted(request):
    if request.headers.get("Authorization") is not None or (
        request.headers.get("Modora-Workspace") is not None
        and request.path
        not in (
            "/v1/workspaces/current",
            "/v1/workspace_plan_access",
            "/v1/workspace_audit_entries",
            "/v1/workspace_support_access/inspect",
        )
        and not is_credential_management_path(request.path)
        and not is_webhook_path(request.path)
        and not is_catalog_path(request.path)
        and not is_customers_path(request.path)
        and not is_crm_path(request.path)
        and not is_billing_path(request.path)
        and not is_payments_path(request.path)
        and not is_orders_path(request.path)
        and not is_legal_path(request.path)
        and not is_onboarding_path(request.path)
        and not request.path.startswith(
            ("/v1/memberships", "/v1/staff_invitations", "/v1/branches", "/v1/departments")
        )
    ):
        return False
    origin = settings.REGISTRATION_ORIGIN
    parsed = urlsplit(origin)
    if parsed.scheme != "https" and not settings.PLATFORM_SESSION_LOOPBACK_HTTP:
        return False
    try:
        if request.get_host() != parsed.netloc:
            return False
    except SuspiciousOperation:
        return False
    if request.is_secure() != (parsed.scheme == "https"):
        return False
    supplied = request.headers.get("Origin")
    if request.method == "POST" or (
        request.method in ("PATCH", "DELETE")
        and (
            request.path in ("/v1/workspaces/current", "/v1/workspace_plan_access")
            or is_webhook_path(request.path)
            or is_catalog_path(request.path)
            or is_customers_path(request.path)
            or is_crm_path(request.path)
            or is_billing_path(request.path)
            or is_payments_path(request.path)
            or is_orders_path(request.path)
            or is_legal_path(request.path)
            or is_onboarding_path(request.path)
            or request.path.startswith(("/v1/memberships/", "/v1/branches/", "/v1/departments/"))
        )
    ):
        return supplied == origin
    return supplied in (None, origin)


def empty_response():
    return HttpResponse(status=204)


def guard(request, method):
    if request.method != method:
        return problem(request, "method_not_allowed", allow=method)
    if not permitted(request):
        return problem(request, "permission_denied")
    if request.GET:
        return problem(request, "validation_error")
    if method == "GET":
        try:
            if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
                return problem(request, "validation_error")
        except (ValueError, RequestDataTooBig):
            return problem(request, "validation_error")
        return None
    if request.content_type != "application/json":
        return problem(request, "unsupported_media_type")
    return None


def parse_body(request, serializer_class):
    from apps.identity.api.transport import unique_object

    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            return None, problem(request, "validation_error")
        if length > 8192:
            return None, problem(request, "payload_too_large")
        body = request.read(8193)
        if len(body) > 8192:
            return None, problem(request, "payload_too_large")
        data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, UnicodeError, RequestDataTooBig):
        return None, problem(request, "validation_error")
    serializer = serializer_class(data=data)
    if not serializer.is_valid():
        return None, problem(request, "validation_error")
    return serializer.validated_data, None
