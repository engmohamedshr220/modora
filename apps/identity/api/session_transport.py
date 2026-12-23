import json
import uuid
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import RequestDataTooBig, SuspiciousOperation
from django.http import HttpResponse, JsonResponse
from django.utils.cache import patch_vary_headers
from django.views.csrf import csrf_failure as django_csrf_failure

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
    supplied = request.headers.get("Modora-Request-Id", "")
    try:
        if str(uuid.UUID(supplied)) == supplied:
            return supplied
    except ValueError:
        pass
    return str(uuid.uuid4())


class SessionResponseMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not is_identity_browser_path(request.path):
            return self.get_response(request)
        request.modora_request_id = request_id(request)
        response = self.get_response(request)
        response["Modora-Request-Id"] = request.modora_request_id
        response["Cache-Control"] = "no-store"
        patch_vary_headers(response, ["Cookie", "Accept-Language"])
        if request.path == "/v1/workspaces/current":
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
    )


def is_workspace_path(path):
    return path in ("/v1/workspaces", "/v1/workspaces/owned", "/v1/workspaces/current")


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
    from apps.identity.api.transport import locale_for

    detail = ar if locale_for(request) == "ar" else en
    response = JsonResponse(
        {
            "type": f"/problems/{code}",
            "title": detail,
            "status": status,
            "code": code,
            "detail": detail,
            "request_id": request.modora_request_id,
        },
        status=status,
        content_type="application/problem+json",
    )
    if retry:
        response["Retry-After"] = str(retry)
    if allow:
        response["Allow"] = allow
    return response


def csrf_failure(request, reason=""):
    if is_workspace_path(request.path):
        from apps.workspaces.api.transport import workspace_problem

        return workspace_problem(request, "permission_denied")
    if is_identity_browser_path(request.path):
        return problem(request, "permission_denied")
    return django_csrf_failure(request, reason=reason)


def permitted(request):
    if request.headers.get("Authorization") is not None or (
        request.headers.get("Modora-Workspace") is not None
        and request.path != "/v1/workspaces/current"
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
        request.method == "PATCH" and request.path == "/v1/workspaces/current"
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
