from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.utils.cache import patch_vary_headers
from django.views.decorators.csrf import csrf_exempt

from modora.api.openapi import build_openapi_document
from modora.api.transport import locale_for, problem_response


def _validation_problem(request, field):
    arabic = locale_for(request) == "ar"
    message = "أدخل قيمة صالحة." if arabic else "Enter a valid value."
    response = problem_response(
        request,
        "validation_error",
        400,
        "Check the submitted fields.",
        "تحقق من الحقول المدخلة.",
        errors=({"field": field, "code": "invalid", "message": message},),
    )
    response["Cache-Control"] = "no-cache"
    patch_vary_headers(response, ["Accept-Language"])
    return response


@csrf_exempt
def openapi_document(request):
    if request.method != "GET":
        response = problem_response(
            request,
            "method_not_allowed",
            405,
            "This method is not allowed.",
            "طريقة الطلب غير مسموحة.",
            allow="GET",
        )
        response["Cache-Control"] = "no-cache"
        patch_vary_headers(response, ["Accept-Language"])
        return response
    if request.GET:
        return _validation_problem(request, "query")
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            return _validation_problem(request, "body")
    except (ValueError, RequestDataTooBig):
        return _validation_problem(request, "body")
    response = JsonResponse(build_openapi_document(), status=200, content_type="application/json")
    response["Cache-Control"] = "no-cache"
    patch_vary_headers(response, ["Accept-Language"])
    return response
