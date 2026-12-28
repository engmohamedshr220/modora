"""URL routes for provider-neutral payments and public inbound webhooks."""

from django.urls import path

from apps.payments.api.views import (
    attempt_detail_endpoint,
    attempt_reconcile_endpoint,
    attempt_refunds_endpoint,
    attempt_resolve_reconciliation_endpoint,
    attempts_collection_endpoint,
    checkout_endpoint,
    gateway_config_detail_endpoint,
    gateway_configs_collection_endpoint,
    payment_webhook_endpoint,
    refund_detail_endpoint,
    refund_reconcile_endpoint,
    refunds_collection_endpoint,
)

urlpatterns = [
    path("payment_gateways", gateway_configs_collection_endpoint),
    path("payment_gateways/<uuid:config_id>", gateway_config_detail_endpoint),
    path("payments/checkout", checkout_endpoint),
    path("payments/attempts", attempts_collection_endpoint),
    path("payments/attempts/<uuid:attempt_id>", attempt_detail_endpoint),
    path("payments/attempts/<uuid:attempt_id>/reconcile", attempt_reconcile_endpoint),
    path(
        "payments/attempts/<uuid:attempt_id>/resolve_reconciliation",
        attempt_resolve_reconciliation_endpoint,
    ),
    path("payments/attempts/<uuid:attempt_id>/refunds", attempt_refunds_endpoint),
    path("payments/refunds", refunds_collection_endpoint),
    path("payments/refunds/<uuid:refund_id>", refund_detail_endpoint),
    path("payments/refunds/<uuid:refund_id>/reconcile", refund_reconcile_endpoint),
    path("payment_webhooks/<str:provider>/<uuid:config_id>", payment_webhook_endpoint),
]
