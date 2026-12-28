from django.http import JsonResponse

from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import source_address
from apps.orders.api.menu_serializers import parse_json_body
from apps.orders.api.transport import map_orders_error, orders_problem, reject_body
from apps.orders.bootstrap import menu_service, order_service


def public_menu_endpoint(request, slug):
    if request.method != "GET":
        return orders_problem(request, "method_not_allowed", allow="GET")
    if (
        request.headers.get("Authorization") is not None
        or request.headers.get("Modora-Workspace") is not None
    ):
        return orders_problem(request, "permission_denied")
    if request.GET:
        return orders_problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = reject_body(request)
    if rejected is not None:
        return rejected
    try:
        payload = menu_service().get_public_menu(slug, source=source_address(request))
        return JsonResponse(payload)
    except Exception as error:  # noqa: BLE001
        return map_orders_error(request, error)


def public_orders_endpoint(request, slug):
    if request.method == "GET":
        if (
            request.headers.get("Authorization") is not None
            or request.headers.get("Modora-Workspace") is not None
        ):
            return orders_problem(request, "permission_denied")
        if request.GET:
            return orders_problem(request, "validation_error", fields=[("query", "invalid")])
        rejected = reject_body(request)
        if rejected is not None:
            return rejected
        try:
            payload = order_service().list_recoverable_public_orders(
                slug,
                session_token=request.COOKIES.get("modora_session"),
                source=source_address(request),
            )
            response = JsonResponse(payload)
            response["Cache-Control"] = "private, no-store"
            return response
        except Exception as error:  # noqa: BLE001
            return map_orders_error(request, error)
    if request.method != "POST":
        return orders_problem(request, "method_not_allowed", allow="GET, POST")
    if (
        request.headers.get("Authorization") is not None
        or request.headers.get("Modora-Workspace") is not None
        or not permitted(request)
    ):
        return orders_problem(request, "permission_denied")
    if request.GET:
        return orders_problem(request, "validation_error", fields=[("query", "invalid")])
    idempotency_key = request.headers.get("Idempotency-Key")
    if idempotency_key is None:
        return orders_problem(request, "validation_error", fields=[("idempotency_key", "required")])
    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        body, replayed = order_service().submit_public_order(
            slug,
            data,
            source=source_address(request),
            idempotency_key=idempotency_key,
            request_id=request.modora_request_id,
            session_token=request.COOKIES.get("modora_session"),
        )
        response = JsonResponse(body, status=201)
        response["Cache-Control"] = "private, no-store"
        if replayed:
            response["Idempotent-Replayed"] = "true"
        return response
    except Exception as error:  # noqa: BLE001
        return map_orders_error(request, error)


def public_order_recover_endpoint(request, slug, order_id):
    if request.method != "POST":
        return orders_problem(request, "method_not_allowed", allow="POST")
    if (
        request.headers.get("Authorization") is not None
        or request.headers.get("Modora-Workspace") is not None
        or not permitted(request)
    ):
        return orders_problem(request, "permission_denied")
    if request.GET:
        return orders_problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = reject_body(request)
    if rejected is not None:
        return rejected
    try:
        payload = order_service().recover_public_order(
            slug,
            order_id,
            session_token=request.COOKIES.get("modora_session"),
            source=source_address(request),
        )
        response = JsonResponse(payload, status=200)
        response["Cache-Control"] = "private, no-store"
        return response
    except Exception as error:  # noqa: BLE001
        return map_orders_error(request, error)


def public_order_status_endpoint(request, slug, order_id):
    if request.method != "GET":
        return orders_problem(request, "method_not_allowed", allow="GET")
    if (
        request.headers.get("Authorization") is not None
        or request.headers.get("Modora-Workspace") is not None
    ):
        return orders_problem(request, "permission_denied")
    if request.GET:
        return orders_problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = reject_body(request)
    if rejected is not None:
        return rejected
    try:
        payload = order_service().get_public_status(
            slug,
            order_id,
            request.headers.get("X-Order-Token"),
            source=source_address(request),
        )
        response = JsonResponse(payload)
        response["Cache-Control"] = "private, no-store"
        return response
    except Exception as error:  # noqa: BLE001
        return map_orders_error(request, error)
