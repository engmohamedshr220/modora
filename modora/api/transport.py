import uuid

from django.http import JsonResponse


def resolve_request_id(request):
    supplied = request.headers.get("Modora-Request-Id", "")
    try:
        if str(uuid.UUID(supplied)) == supplied:
            return supplied
    except ValueError:
        pass
    return str(uuid.uuid4())


def locale_for(request):
    first = request.headers.get("Accept-Language", "en").split(",")[0].split(";")[0].lower()
    return "ar" if first.split("-")[0] == "ar" else "en"


def problem_response(
    request,
    code,
    status,
    english,
    arabic,
    *,
    errors=(),
    retry=None,
    allow=None,
    headers=None,
    extensions=None,
):
    detail = arabic if locale_for(request) == "ar" else english
    request_id = getattr(request, "modora_request_id", None) or resolve_request_id(request)
    body = {
        "type": f"/errors/{code}",
        "title": detail,
        "status": status,
        "code": code,
        "detail": detail,
        "request_id": request_id,
        "errors": list(errors),
    }
    if extensions:
        body.update(extensions)
    response = JsonResponse(body, status=status, content_type="application/problem+json")
    if retry is not None:
        response["Retry-After"] = str(retry)
    if allow:
        response["Allow"] = allow
    if headers:
        for key, value in headers.items():
            response[key] = value
    return response


class V1ContractMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith("/v1/"):
            return self.get_response(request)
        request.modora_request_id = resolve_request_id(request)
        response = self.get_response(request)
        response["Modora-Request-Id"] = request.modora_request_id
        return response
