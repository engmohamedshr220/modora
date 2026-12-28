import json
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch
from uuid import uuid4

from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings

from apps.booking.api.metrics_views import workspace_metrics_endpoint
from apps.booking.application.authority import BookingNotFound
from apps.booking.domain.metrics import (
    FORBIDDEN_PII_KEYS,
    FunnelMilestones,
    build_onboarding_metrics_summary,
    compute_duration_seconds,
)
from apps.catalog.tests.test_schedules import BROWSER
from apps.integrations.tests.helpers import CredentialFixture
from apps.workspaces.models import Membership
from apps.workspaces.tests.helpers import make_account


def _collect_keys(obj):
    keys = set()
    if isinstance(obj, dict):
        for key, value in obj.items():
            keys.add(key)
            keys.update(_collect_keys(value))
    elif isinstance(obj, list):
        for item in obj:
            keys.update(_collect_keys(item))
    return keys


class MetricsDomainTests(SimpleTestCase):
    def test_duration_seconds_basic_and_clamped(self):
        t0 = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
        t1 = datetime(2026, 1, 1, 12, 30, tzinfo=UTC)
        self.assertEqual(compute_duration_seconds(t0, t1), 9000)
        self.assertEqual(compute_duration_seconds(t1, t0), 0)
        self.assertIsNone(compute_duration_seconds(t0, None))
        self.assertIsNone(compute_duration_seconds(None, t1))

    def test_summary_shape_and_zero_pii(self):
        workspace_id = str(uuid4())
        t0 = datetime(2026, 1, 1, 8, 0, tzinfo=UTC)
        t1 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
        t2 = datetime(2026, 1, 2, 8, 0, tzinfo=UTC)
        milestones = FunnelMilestones(
            workspace_created=t0,
            onboarding_confirmed=t1,
            profile_published=t1,
            first_appointment_created=t1,
            first_appointment_completed=t2,
            total_appointments=4,
            completed_appointments=2,
        )
        summary = build_onboarding_metrics_summary(workspace_id, milestones)

        self.assertEqual(summary["workspace_id"], workspace_id)
        self.assertEqual(summary["counts"], {"total_appointments": 4, "completed_appointments": 2})
        self.assertEqual(summary["durations"]["time_to_first_completed_booking_seconds"], 86400)
        self.assertEqual(summary["milestones"]["workspace_created"], "2026-01-01T08:00:00Z")
        self.assertTrue(summary["funnel_completed"]["first_appointment_completed"])

        all_keys = _collect_keys(summary)
        self.assertFalse(all_keys & FORBIDDEN_PII_KEYS)

    def test_summary_empty_funnel(self):
        workspace_id = str(uuid4())
        summary = build_onboarding_metrics_summary(workspace_id, FunnelMilestones())
        self.assertIsNone(summary["milestones"]["first_appointment_completed"])
        self.assertIsNone(summary["durations"]["time_to_first_completed_booking_seconds"])
        self.assertFalse(summary["funnel_completed"]["workspace_created"])


@override_settings(
    ALLOWED_HOSTS=["localhost"],
    REGISTRATION_ORIGIN="http://localhost",
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
)
class MetricsApiTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.workspace_id = str(uuid4())

    def test_method_not_allowed_returns_rfc9457(self):
        request = self.factory.post("/v1/workspace_metrics")
        request.modora_request_id = "req-123"
        response = workspace_metrics_endpoint(request)
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Allow"], "GET")
        self.assertEqual(response["Content-Type"], "application/problem+json")

    def test_missing_workspace_header_rejected(self):
        request = self.factory.get(
            "/v1/workspace_metrics",
            HTTP_HOST="localhost",
            HTTP_ORIGIN="http://localhost",
            HTTP_SEC_FETCH_SITE="same-origin",
        )
        request.modora_request_id = "req-456"
        response = workspace_metrics_endpoint(request)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response["Content-Type"], "application/problem+json")

    @patch("apps.booking.api.metrics_views._default_metrics_service")
    @patch("apps.booking.api.metrics_views._session_precheck")
    def test_owner_session_returns_metrics_with_no_store(self, mock_precheck, mock_service_fn):
        mock_precheck.return_value = (self.workspace_id, None)
        expected = build_onboarding_metrics_summary(self.workspace_id, FunnelMilestones())
        mock_service = MagicMock()
        mock_service.read.return_value = expected
        mock_service_fn.return_value = mock_service

        request = self.factory.get(
            "/v1/workspace_metrics",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
        )
        request.modora_request_id = "req-789"
        request.COOKIES = {"modora_session": "tok-123"}
        response = workspace_metrics_endpoint(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response["Modora-Request-Id"], "req-789")
        body = json.loads(response.content)
        self.assertEqual(body["workspace_id"], self.workspace_id)
        self.assertFalse(_collect_keys(body) & FORBIDDEN_PII_KEYS)

    @patch("apps.booking.api.metrics_views._default_metrics_service")
    @patch("apps.booking.api.metrics_views._session_precheck")
    def test_non_owner_returns_not_found(self, mock_precheck, mock_service_fn):
        mock_precheck.return_value = (self.workspace_id, None)
        mock_service = MagicMock()
        mock_service.read.side_effect = BookingNotFound
        mock_service_fn.return_value = mock_service

        request = self.factory.get(
            "/v1/workspace_metrics",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
        )
        request.modora_request_id = "req-000"
        request.COOKIES = {"modora_session": "tok-other"}
        response = workspace_metrics_endpoint(request)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response["Content-Type"], "application/problem+json")


@BROWSER
class MetricsAuthorizationTests(CredentialFixture, TestCase):
    path = "/v1/workspace_metrics"

    def test_session_requires_owner(self):
        owner_response = self.manage("get", self.path)
        self.assertEqual(owner_response.status_code, 200, owner_response.content)
        self.assertEqual(owner_response.json()["workspace_id"], str(self.workspace))

        receptionist, token, _ = make_account()
        Membership.objects.create(
            workspace_id=self.workspace, user=receptionist, role="receptionist", status="active"
        )
        self.client.cookies["modora_session"] = token
        self.assertEqual(self.manage("get", self.path).status_code, 404)

    def test_bearer_requires_dedicated_scope(self):
        client = Client(HTTP_HOST="localhost")
        for scope, expected in (("appointments:read", 403), ("workspace_metrics:read", 200)):
            with self.subTest(scope=scope):
                issued = self.issue(scopes=[scope], key=scope)
                self.assertEqual(issued.status_code, 201, issued.content)
                response = client.get(
                    self.path, HTTP_AUTHORIZATION=f"Bearer {issued.json()['secret']}", secure=True
                )
                self.assertEqual(response.status_code, expected, response.content)
                if expected == 200:
                    self.assertEqual(response.json()["workspace_id"], str(self.workspace))
