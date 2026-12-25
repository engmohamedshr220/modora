from django.urls import path

from apps.customers.api.views import (
    customer_detail_endpoint,
    customer_policy_endpoint,
    customers_collection_endpoint,
)

urlpatterns = [
    path("customer_identity_policy", customer_policy_endpoint),
    path("customers", customers_collection_endpoint),
    path("customers/<uuid:customer_id>", customer_detail_endpoint),
]
