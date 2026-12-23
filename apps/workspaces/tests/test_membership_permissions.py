from datetime import timedelta
from unittest.mock import Mock, patch
from uuid import uuid4

from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.identity.application.ports import DependencyUnavailable
from apps.identity.bootstrap import session_service
from apps.identity.models import PlatformSession
from apps.integrations.models import Event
from apps.workspaces.application.ports import Admission
from apps.workspaces.application.provisioning import read_owned_workspace
from apps.workspaces.infrastructure.rate_limits import SettingsAdmission
from apps.workspaces.models import Membership, Workspace
from apps.workspaces.tests.helpers import make_account, service
from apps.workspaces.tests.test_settings import settings_service

ORIGIN = "http://testserver"
OWNED = "/v1/workspaces/owned"
CURRENT = "/v1/workspaces/current"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class MembershipPermissionsTests(TestCase):
    def setUp(self):
        self.account, self.token, self.session = make_account()
        self.provisioning = service()
        self.created = self.provisioning.create(
            self.token, "Clinic", "en", "setup", "local", str(uuid4())
        ).body
        self.workspace_id = self.created["id"]
        self.original_workspace = Workspace.objects.values().get(pk=self.workspace_id)
        self.owner_membership = Membership.objects.get(
            workspace_id=self.workspace_id, user=self.account
        )
        self.browser = Client(enforce_csrf_checks=True)
        self.browser.cookies["modora_session"] = self.token
        self.csrf = self.browser.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        self.etag = f'"workspace-v1:{self.workspace_id}:{self.created["updated_at"]}"'

    def read_settings(self, workspace_id, locale="en"):
        return self.browser.get(
            CURRENT, HTTP_MODORA_WORKSPACE=str(workspace_id), HTTP_ACCEPT_LANGUAGE=locale
        )

    def save_settings(self, workspace_id, locale="en"):
        return self.browser.patch(
            CURRENT,
            data={"currency": "USD"},
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=str(workspace_id),
            HTTP_ACCEPT_LANGUAGE=locale,
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=self.csrf,
            HTTP_IF_MATCH=self.etag,
        )

    def test_owner_can_discover_read_and_edit_while_a_member_elsewhere(self):
        _, other_token, _ = make_account()
        other = self.provisioning.create(
            other_token, "Other workspace", "ar", "setup", "local", str(uuid4())
        ).body
        Membership.objects.create(
            workspace_id=other["id"], user=self.account, role="member", status="active"
        )

        discovery = self.browser.get(OWNED)
        self.assertEqual(discovery.status_code, 200)
        self.assertEqual(discovery.json(), {"workspace": self.created})
        initial = self.read_settings(self.workspace_id)
        self.assertEqual(initial.status_code, 200)
        self.assertEqual(initial.json(), self.created)
        self.assertEqual(initial["ETag"], self.etag)

        with patch.object(SettingsAdmission, "admit", return_value=Admission(True)):
            saved = self.save_settings(self.workspace_id)
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(saved.json()["currency"], "USD")
        self.assertEqual(self.read_settings(self.workspace_id).json(), saved.json())
        self.assertEqual(self.browser.get(OWNED).json(), {"workspace": saved.json()})
        event = Event.objects.get(type="workspace.updated")
        self.assertEqual(str(event.workspace_id), self.workspace_id)
        self.assertEqual(event.actor_type, "member")
        self.assertEqual(event.actor_id, self.owner_membership.pk)

        replay = self.provisioning.create(
            self.token, "Clinic", "en", "setup", "local", str(uuid4())
        )
        self.assertTrue(replay.replayed)
        self.assertEqual(replay.body, self.created)

    def test_member_without_owned_workspace_gets_creation_discovery(self):
        member, token, _ = make_account()
        Membership.objects.create(
            workspace_id=self.workspace_id, user=member, role="member", status="active"
        )
        self.browser.cookies["modora_session"] = token
        discovery = self.browser.get(OWNED)
        self.assertEqual(discovery.status_code, 200)
        self.assertEqual(discovery.json(), {"workspace": None})

    def test_discovery_and_settings_each_use_one_query_after_authentication(self):
        current_account_id = Mock(return_value=self.account.pk)
        settings = settings_service()
        settings.current_account_id = current_account_id
        with self.assertNumQueries(1):
            discovered = read_owned_workspace(self.token, current_account_id)
        with self.assertNumQueries(1):
            snapshot = settings.read(self.token, self.workspace_id)
        self.assertEqual(discovered, self.created)
        self.assertEqual(snapshot.body, self.created)
        self.assertEqual(snapshot.etag, self.etag)

    def assert_settings_hidden(self):
        unknown_workspace_id = uuid4()
        for locale in ("en", "ar"):
            for request in (self.read_settings, self.save_settings):
                with self.subTest(locale=locale, request=request.__name__):
                    unknown = request(unknown_workspace_id, locale)
                    hidden = request(self.workspace_id, locale)
                    for response in (unknown, hidden):
                        self.assertEqual(response.status_code, 404, response.content)
                        self.assertEqual(response.json()["code"], "not_found")
                        self.assertEqual(response["Content-Type"], "application/problem+json")
                        self.assertEqual(response["Cache-Control"], "no-store")
                        self.assertNotIn("ETag", response)
                    self.assertEqual(
                        {k: v for k, v in hidden.json().items() if k != "request_id"},
                        {k: v for k, v in unknown.json().items() if k != "request_id"},
                    )

    def assert_no_settings_change(self):
        self.assertEqual(
            Workspace.objects.values().get(pk=self.workspace_id), self.original_workspace
        )
        self.assertFalse(
            Event.objects.filter(workspace_id=self.workspace_id, type="workspace.updated").exists()
        )

    def test_other_account_has_no_settings_access_regardless_of_other_memberships(self):
        other, token, _ = make_account()
        self.browser.cookies["modora_session"] = token
        with patch.object(SettingsAdmission, "admit", return_value=Admission(True)) as admit:
            with self.subTest(relationship="unrelated"):
                self.assert_settings_hidden()
            self.provisioning.create(token, "Other workspace", "en", "setup", "local", str(uuid4()))
            with self.subTest(relationship="owner in another workspace"):
                self.assert_settings_hidden()
            Membership.objects.create(
                workspace_id=self.workspace_id, user=other, role="member", status="active"
            )
            with self.subTest(relationship="active non-owner"):
                self.assert_settings_hidden()
            admit.assert_not_called()
        self.assert_no_settings_change()

    def test_owned_workspace_stays_hidden_without_an_active_grant(self):
        with patch.object(SettingsAdmission, "admit", return_value=Admission(True)) as admit:
            for role, status in (
                ("owner", "inactive"),
                ("owner", "unknown"),
                ("unknown", "active"),
            ):
                with self.subTest(role=role, status=status):
                    Membership.objects.filter(pk=self.owner_membership.pk).update(
                        role=role, status=status
                    )
                    self.assert_settings_hidden()
                    discovery = self.browser.get(OWNED)
                    self.assertEqual(discovery.status_code, 404)
                    self.assertEqual(discovery.json()["code"], "not_found")
            self.owner_membership.delete()
            self.assert_settings_hidden()
            discovery = self.browser.get(OWNED)
            self.assertEqual(discovery.status_code, 404)
            self.assertEqual(discovery.json()["code"], "not_found")
            admit.assert_not_called()
        self.assert_no_settings_change()

    def test_owner_role_on_a_different_accounts_workspace_grants_no_settings_access(self):
        other, token, _ = make_account()
        self.owner_membership.delete()
        Membership.objects.create(
            workspace_id=self.workspace_id, user=other, role="owner", status="active"
        )
        self.browser.cookies["modora_session"] = token
        with patch.object(SettingsAdmission, "admit", return_value=Admission(True)) as admit:
            self.assert_settings_hidden()
            admit.assert_not_called()
        self.assert_no_settings_change()

    def assert_problem(self, response, status, code):
        self.assertEqual(response.status_code, status, response.content)
        self.assertEqual(response.json()["code"], code)
        self.assertNotIn("ETag", response)
        self.assertNotIn("currency", response.json())
        self.assertNotIn("workspace", response.json())

    def assert_authentication_required(self):
        for response in (
            self.browser.get(OWNED),
            self.read_settings(self.workspace_id),
            self.save_settings(self.workspace_id),
        ):
            self.assert_problem(response, 401, "authentication_required")

    def test_settings_require_a_current_eligible_session(self):
        with patch.object(SettingsAdmission, "admit", return_value=Admission(True)) as admit:
            with self.subTest(session="missing"):
                del self.browser.cookies["modora_session"]
                self.assert_authentication_required()
                self.browser.cookies["modora_session"] = self.token
            with self.subTest(session="expired"):
                now = timezone.now()
                issued_at = now - timedelta(minutes=20)
                deadlines = {
                    "issued_at": issued_at,
                    "last_activity_at": issued_at,
                    "idle_expires_at": now - timedelta(seconds=1),
                }
                PlatformSession.objects.filter(pk=self.session.pk).update(**deadlines)
                self.assert_authentication_required()
                self.session.save(update_fields=list(deadlines))
            with self.subTest(session="ineligible"):
                credential = self.account.credential
                credential.is_active = False
                credential.save(update_fields=["is_active"])
                self.assert_authentication_required()
                credential.is_active = True
                credential.save(update_fields=["is_active"])
            with self.subTest(session="revoked"):
                session_service().revoke_current(self.token)
                self.assert_authentication_required()
            admit.assert_not_called()
        self.assert_no_settings_change()

    def test_authorization_dependency_failure_is_reported_without_disclosing_settings(self):
        with (
            patch(
                "apps.workspaces.api.views.current_account_id", side_effect=DependencyUnavailable
            ),
            patch(
                "apps.workspaces.bootstrap.current_account_id", side_effect=DependencyUnavailable
            ),
            patch.object(SettingsAdmission, "admit", return_value=Admission(True)) as admit,
        ):
            for response in (
                self.browser.get(OWNED),
                self.read_settings(self.workspace_id),
                self.save_settings(self.workspace_id),
            ):
                self.assert_problem(response, 503, "service_unavailable")
            admit.assert_not_called()
        self.assert_no_settings_change()
