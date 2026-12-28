from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.orders.api.menu_serializers import parse_json_body, parse_menu_list_query
from apps.orders.api.transport import (
    authenticate_orders_request,
    map_orders_error,
    orders_problem,
    reject_body,
    snapshot_response,
)
from apps.orders.bootstrap import menu_service

MENU_READ_SCOPE = "menu:read"
MENU_WRITE_SCOPE = "menu:write"


@csrf_exempt
def menu_items_collection_endpoint(request):
    if request.method not in ("GET", "POST"):
        return orders_problem(request, "method_not_allowed", allow="GET, POST")
    write = request.method == "POST"
    actor, workspace_id, rejected = authenticate_orders_request(
        request,
        required_scope=MENU_WRITE_SCOPE if write else MENU_READ_SCOPE,
        write=write,
    )
    if rejected is not None:
        return rejected
    if request.method == "GET":
        rejected = reject_body(request)
        if rejected is not None:
            return rejected
        parsed, rejected = parse_menu_list_query(request)
        if rejected is not None:
            return rejected
        limit, cursor, filters = parsed
        try:
            page = menu_service().list_items(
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
        snapshot = menu_service().create_item(
            actor,
            workspace_id,
            data,
            request_id=request.modora_request_id,
        )
        return snapshot_response(
            snapshot,
            status=201,
            location=f"/v1/menu_items/{snapshot.body['id']}",
        )
    except Exception as error:  # noqa: BLE001
        return map_orders_error(request, error)


@csrf_exempt
def menu_item_detail_endpoint(request, item_id):
    if request.method not in ("GET", "PATCH"):
        return orders_problem(request, "method_not_allowed", allow="GET, PATCH")
    write = request.method == "PATCH"
    actor, workspace_id, rejected = authenticate_orders_request(
        request,
        required_scope=MENU_WRITE_SCOPE if write else MENU_READ_SCOPE,
        write=write,
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return orders_problem(request, "validation_error", fields=[("query", "invalid")])
    if request.method == "GET":
        rejected = reject_body(request)
        if rejected is not None:
            return rejected
        try:
            return snapshot_response(menu_service().get_item(actor, workspace_id, item_id))
        except Exception as error:  # noqa: BLE001
            return map_orders_error(request, error)

    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot = menu_service().update_item(
            actor,
            workspace_id,
            item_id,
            data,
            expected_etag=request.headers.get("If-Match"),
            request_id=request.modora_request_id,
        )
        return snapshot_response(snapshot)
    except Exception as error:  # noqa: BLE001
        return map_orders_error(request, error)


@csrf_exempt
def menu_item_action_endpoint(request, item_id, *, action):
    if request.method != "POST":
        return orders_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = authenticate_orders_request(
        request,
        required_scope=MENU_WRITE_SCOPE,
        write=True,
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return orders_problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = reject_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot = menu_service().transition_item(
            actor,
            workspace_id,
            item_id,
            action,
            expected_etag=request.headers.get("If-Match"),
            request_id=request.modora_request_id,
        )
        return snapshot_response(snapshot)
    except Exception as error:  # noqa: BLE001
        return map_orders_error(request, error)
