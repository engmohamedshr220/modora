from django.urls import path

from apps.orders.api.menu_views import (
    menu_item_action_endpoint,
    menu_item_detail_endpoint,
    menu_items_collection_endpoint,
)
from apps.orders.api.order_views import (
    order_action_endpoint,
    order_detail_endpoint,
    orders_collection_endpoint,
)
from apps.orders.api.public_order_views import (
    public_menu_endpoint,
    public_order_recover_endpoint,
    public_order_status_endpoint,
    public_orders_endpoint,
)

urlpatterns = [
    path("menu_items", menu_items_collection_endpoint),
    path("menu_items/<uuid:item_id>", menu_item_detail_endpoint),
    path("menu_items/<uuid:item_id>/publish", menu_item_action_endpoint, {"action": "publish"}),
    path(
        "menu_items/<uuid:item_id>/unpublish",
        menu_item_action_endpoint,
        {"action": "unpublish"},
    ),
    path("menu_items/<uuid:item_id>/archive", menu_item_action_endpoint, {"action": "archive"}),
    path("orders", orders_collection_endpoint),
    path("orders/<uuid:order_id>", order_detail_endpoint),
    path("orders/<uuid:order_id>/confirm", order_action_endpoint, {"action": "confirm"}),
    path("orders/<uuid:order_id>/prepare", order_action_endpoint, {"action": "prepare"}),
    path("orders/<uuid:order_id>/ready", order_action_endpoint, {"action": "ready"}),
    path("orders/<uuid:order_id>/complete", order_action_endpoint, {"action": "complete"}),
    path("orders/<uuid:order_id>/cancel", order_action_endpoint, {"action": "cancel"}),
    path("public/profiles/<str:slug>/menu", public_menu_endpoint),
    path("public/profiles/<str:slug>/orders", public_orders_endpoint),
    path("public/profiles/<str:slug>/orders/<uuid:order_id>", public_order_status_endpoint),
    path(
        "public/profiles/<str:slug>/orders/<uuid:order_id>/recover",
        public_order_recover_endpoint,
    ),
]
