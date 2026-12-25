import json
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import RequestDataTooBig, SuspiciousOperation
from django.http import JsonResponse
from django.utils.cache import patch_vary_headers
from django.views.decorators.csrf import csrf_exempt

from apps.identity.api.serializers import CompletionSerializer, RegistrationSerializer
from apps.identity.api.transport import locale_for, source_address, unique_object
from apps.identity.application.ports import (
    DependencyUnavailable,
    InvalidInput,
    InvalidVerification,
    RateLimited,
)
from apps.identity.bootstrap import registration_service
from modora.api.transport import problem_response, resolve_request_id

PROBLEMS = {
    "validation_error": (400, "Check the submitted fields.", "تحقق من الحقول المدخلة."),
    "invalid_verification": (
        400,
        "The code is invalid or expired. Request a new code.",
        "الرمز غير صالح أو منتهي الصلاحية. اطلب رمزاً جديداً.",
    ),
    "permission_denied": (403, "This request is not permitted.", "هذا الطلب غير مسموح."),
    "method_not_allowed": (405, "Use POST for this action.", "استخدم POST لهذا الإجراء."),
    "payload_too_large": (413, "The request is too large.", "حجم الطلب كبير جداً."),
    "unsupported_media_type": (415, "Send JSON for this action.", "أرسل الطلب بصيغة JSON."),
    "rate_limited": (429, "Please wait before trying again.", "يرجى الانتظار قبل المحاولة مجدداً."),
    "service_unavailable": (
        503,
        "Registration is temporarily unavailable.",
        "التسجيل غير متاح مؤقتاً.",
    ),
    "internal_error": (500, "An unexpected error occurred.", "حدث خطأ غير متوقع."),
}


def respond(payload, request_id, status=200):
    response = JsonResponse(payload, status=status, content_type="application/json")
    response["Modora-Request-Id"] = request_id
    response["Cache-Control"] = "no-store"
    patch_vary_headers(response, ["Accept-Language"])
    return response


def problem(request, code, field=None, retry=None):
    status, en, ar = PROBLEMS[code]
    detail = ar if locale_for(request) == "ar" else en
    errors = ({"field": field, "code": "invalid", "message": detail},) if field else ()
    response = problem_response(
        request,
        code,
        status,
        en,
        ar,
        errors=errors,
        retry=retry,
        allow="POST" if status == 405 else None,
        headers={"Cache-Control": "no-store"},
    )
    response["Modora-Request-Id"] = getattr(
        request, "modora_request_id", None
    ) or resolve_request_id(request)
    patch_vary_headers(response, ["Accept-Language"])
    return response


def permitted(request):
    if request.headers.get("Authorization") or request.headers.get("Modora-Workspace"):
        return False
    origin = settings.REGISTRATION_ORIGIN
    try:
        return (
            request.headers.get("Origin") == origin
            and request.get_host() == urlsplit(origin).netloc
        )
    except SuspiciousOperation:
        return False


@csrf_exempt
def registration(request, operation):
    request_id = getattr(request, "modora_request_id", None) or resolve_request_id(request)
    request.modora_request_id = request_id
    locale = locale_for(request)
    if request.method != "POST":
        return problem(request, "method_not_allowed")
    if not permitted(request):
        return problem(request, "permission_denied")
    if request.GET:
        return problem(request, "validation_error")
    if request.content_type != "application/json":
        return problem(request, "unsupported_media_type")
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            raise ValueError
        if length > 8192:
            return problem(request, "payload_too_large")
        body = request.read(8193)
        if len(body) > 8192:
            return problem(request, "payload_too_large")
        data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, UnicodeError, RequestDataTooBig):
        return problem(request, "validation_error")
    serializer = (CompletionSerializer if operation == "complete" else RegistrationSerializer)(
        data=data
    )
    if not serializer.is_valid():
        return problem(request, "validation_error")
    try:
        service = registration_service()
        values = serializer.validated_data
        if operation == "complete":
            service.complete(
                values["email"], values["code"].strip(), values["password"], source_address(request)
            )
            return respond({"status": "verified"}, request_id, 201)
        service.issue(values["email"], locale, source_address(request), operation)
        return respond({"status": "accepted"}, request_id, 202)
    except InvalidInput as error:
        return problem(request, "validation_error", error.field)
    except InvalidVerification:
        return problem(request, "invalid_verification")
    except RateLimited as error:
        return problem(request, "rate_limited", retry=error.retry_after)
    except DependencyUnavailable:
        return problem(request, "service_unavailable")
    except Exception:  # noqa: BLE001
        return problem(request, "internal_error")
