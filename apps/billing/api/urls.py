from django.urls import path

from apps.billing.api.views import (
    billing_record_detail_endpoint,
    billing_record_issue_endpoint,
    billing_record_void_endpoint,
    billing_records_collection_endpoint,
)

urlpatterns = [
    path("billing_records", billing_records_collection_endpoint),
    path("billing_records/<uuid:record_id>", billing_record_detail_endpoint),
    path("billing_records/<uuid:record_id>/issue", billing_record_issue_endpoint),
    path("billing_records/<uuid:record_id>/void", billing_record_void_endpoint),
]
