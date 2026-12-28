from django.urls import path

from apps.crm.api.deal_views import (
    deal_activity_endpoint,
    deal_conversion_endpoint,
    deal_detail_endpoint,
    deal_stage_endpoint,
    deals_collection_endpoint,
)
from apps.crm.api.follow_up_views import (
    deal_follow_ups_endpoint,
    follow_up_assignees_endpoint,
    follow_up_detail_endpoint,
    follow_ups_collection_endpoint,
)
from apps.crm.api.lead_views import (
    lead_assignees_endpoint,
    lead_detail_endpoint,
    leads_collection_endpoint,
)
from apps.crm.api.pipeline_views import pipeline_endpoint

urlpatterns = [
    path("leads", leads_collection_endpoint),
    path("leads/<uuid:lead_id>", lead_detail_endpoint),
    path("lead_assignees", lead_assignees_endpoint),
    path("leads/<uuid:lead_id>/deal", deal_conversion_endpoint),
    path("deals", deals_collection_endpoint),
    path("deals/<uuid:deal_id>", deal_detail_endpoint),
    path("deals/<uuid:deal_id>/stage", deal_stage_endpoint),
    path("deals/<uuid:deal_id>/activity", deal_activity_endpoint),
    path("deals/<uuid:deal_id>/follow_up_assignees", follow_up_assignees_endpoint),
    path("deals/<uuid:deal_id>/follow_ups", deal_follow_ups_endpoint),
    path("follow_ups", follow_ups_collection_endpoint),
    path("follow_ups/<uuid:follow_up_id>", follow_up_detail_endpoint),
    path("pipeline", pipeline_endpoint),
]
