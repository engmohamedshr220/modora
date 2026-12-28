from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.orders.api.order_serializers import (
    parse_json_body,
    parse_optional_json_body,
    parse_order_list_query,
)
from apps.orders.api.transport import (
    authenticate_orders_request,
    map_orders_error,
    orders_problem,
    reject_body,
    snapshot_response,
)
from apps.orders.bootstrap import order_service

ORDERS_READ_SCOPE = "orders:read"
ORDERS_WRITE_SCOPE = "orders:write"


@csrf_exempt
def orders_collection_endpoint(request):
    if request.method not in ("GET", "POST"):
        return orders_problem(request, "method_not_allowed", allow="GET, POST")
    write = request.method == "POST"
    actor, workspace_id, rejected = authenticate_orders_request(
        request,
        required_scope=ORDERS_WRITE_SCOPE if write else ORDERS_READ_SCOPE,
        write=write,
    )
    if rejected is not None:
        return rejected
    if request.method == "GET":
        rejected = reject_body(request)
        if rejected is not None:
            return rejected
        parsed, rejected = parse_order_list_query(request)
        if rejected is not None:
            return rejected
        limit, cursor, filters = parsed
        try:
            page = order_service().list_orders(
                actor, workspace_id, limit=limit, cursor=cursor, filters=filters
            )
            return JsonResponse({"items": page.items, "next_cursor": page.next_cursor})
        except Exception as error:  # noqa: BLE001
            return map_orders_error(request, error)

    if request.GET:
        return orders_problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot, replayed = order_service().submit_order(
            actor,
            workspace_id,
            data,
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        return snapshot_response(
            snapshot,
            status=201,
            replayed=replayed,
            location=f"/v1/orders/{snapshot.body['id']}",
        )
    except Exception as error:  # noqa: BLE001
        return map_orders_error(request, error)


@csrf_exempt
def order_detail_endpoint(request, order_id):
    if request.method != "GET":
        return orders_problem(request, "method_not_allowed", allow="GET")
    actor, workspace_id, rejected = authenticate_orders_request(
        request,
        required_scope=ORDERS_READ_SCOPE,
        write=False,
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return orders_problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = reject_body(request)
    if rejected is not None:
        return rejected
    try:
        return snapshot_response(order_service().get_order(actor, workspace_id, order_id))
    except Exception as error:  # noqa: BLE001
        return map_orders_error(request, error)


@csrf_exempt
def order_action_endpoint(request, order_id, *, action):
    if request.method != "POST":
        return orders_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = authenticate_orders_request(
        request,
        required_scope=ORDERS_WRITE_SCOPE,
        write=True,
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return orders_problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = parse_optional_json_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot, replayed = order_service().transition_order(
            actor,
            workspace_id,
            order_id,
            action,
            expected_etag=request.headers.get("If-Match"),
            idempotency_key=request.headers.get("Idempotency-Key"),
            raw_payload=data,
            request_id=request.modora_request_id,
        )
        return snapshot_response(snapshot, status=200, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return map_orders_error(request, error)
