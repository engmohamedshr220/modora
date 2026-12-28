from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.db import connection
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.integrations.application.credential_types import CredentialAdmission
from apps.integrations.models import Event
from apps.legal.tests.test_cases_api import CASES_URL, ORIGIN, LegalTestBase
from apps.workspaces.models import WorkspaceAuditEntry

TASKS_QUEUE_URL = "/v1/case_tasks"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class TasksApiTests(LegalTestBase):
    def _create_task(self, case_id, overrides=None, *, key=None):
        payload = {
            "title": "File response brief",
            "description": "Confidential court filing description",
            "priority": "high",
        }
        if overrides:
            payload.update(overrides)
        return self.client.post(
            f"{CASES_URL}/{case_id}/tasks",
            data=payload,
            content_type="application/json",
            **self._headers(key=key),
        )

    def test_tasks_crud_filters_transitions_and_privacy(self):
        case = self._create_case().json()
        now = timezone.now()
        overdue_due = (now - timedelta(days=2)).isoformat().replace("+00:00", "Z")
        future_due = (now + timedelta(days=5)).isoformat().replace("+00:00", "Z")

        t1 = self._create_task(
            case["id"],
            {
                "title": "Overdue Urgent Task",
                "priority": "urgent",
                "due_at": overdue_due,
                "assignee_account_id": str(self.owner.pk),
            },
        )
        self.assertEqual(t1.status_code, 201)
        t1_id = t1.json()["id"]

        t2 = self._create_task(
            case["id"],
            {"title": "Future Normal Task", "priority": "normal", "due_at": future_due},
        )
        self.assertEqual(t2.status_code, 201)
        t3 = self._create_task(case["id"], {"title": "No Due Date Task", "priority": "low"})
        self.assertEqual(t3.status_code, 201)

        # Ordering: due_at ASC NULLS LAST
        queue = self.client.get(TASKS_QUEUE_URL, **self._headers())
        self.assertEqual(queue.status_code, 200)
        ids = [item["id"] for item in queue.json()["items"]]
        self.assertEqual(ids, [t1_id, t2.json()["id"], t3.json()["id"]])

        # overdue filter returns only t1
        overdue = self.client.get(f"{TASKS_QUEUE_URL}?overdue=true", **self._headers())
        self.assertEqual([i["id"] for i in overdue.json()["items"]], [t1_id])

        # assigned_to_me filter works for session, rejected for API credential
        mine = self.client.get(f"{TASKS_QUEUE_URL}?assigned_to_me=true", **self._headers())
        self.assertEqual([i["id"] for i in mine.json()["items"]], [t1_id])

        task_token = self._issue_credential(["legal_tasks:read"])
        with patch(
            "apps.integrations.infrastructure.credential_admission.CredentialRateLimits.admit",
            return_value=CredentialAdmission(True, 0),
        ):
            cred_bad = Client().get(
                f"{TASKS_QUEUE_URL}?assigned_to_me=true",
                HTTP_AUTHORIZATION=f"Bearer {task_token}",
                secure=True,
            )
            self.assertEqual(cred_bad.status_code, 400)

        # Cursor pagination (limit=2 then next_cursor)
        p1 = self.client.get(f"{TASKS_QUEUE_URL}?limit=2", **self._headers()).json()
        self.assertEqual(len(p1["items"]), 2)
        self.assertIsNotNone(p1["next_cursor"])
        p2_res = self.client.get(
            f"{TASKS_QUEUE_URL}?limit=2&cursor={p1['next_cursor']}", **self._headers()
        )
        self.assertEqual(p2_res.status_code, 200, p2_res.content)
        p2 = p2_res.json()
        self.assertEqual([i["id"] for i in p2["items"]], [t3.json()["id"]])
        self.assertIsNone(p2["next_cursor"])

        # Transitions: todo -> in_progress -> completed
        started = self._empty_post(
            f"{TASKS_QUEUE_URL}/{t1_id}/start",
            **self._headers(if_match=t1["ETag"]),
        )
        self.assertEqual(started.status_code, 200)
        self.assertEqual(started.json()["status"], "in_progress")
        completed = self._empty_post(
            f"{TASKS_QUEUE_URL}/{t1_id}/complete",
            **self._headers(if_match=started["ETag"]),
        )
        self.assertEqual(completed.status_code, 200)
        self.assertEqual(completed.json()["status"], "completed")
        self.assertIsNotNone(completed.json()["completed_at"])

        # PII-free events & audit (no title/description)
        for entry in WorkspaceAuditEntry.objects.filter(
            workspace_id=self.workspace_id, action__startswith="case_task"
        ):
            blob = str(entry.changed_fields)
            self.assertNotIn("Overdue Urgent Task", blob)
            self.assertNotIn("Confidential court filing description", blob)
        for evt in Event.objects.filter(
            workspace_id=self.workspace_id, type__startswith="case_task"
        ):
            blob = str(evt.data)
            self.assertNotIn("Overdue Urgent Task", blob)
            self.assertNotIn("Confidential court filing description", blob)

    def test_workspace_task_queue_o1_query_count(self):
        c1 = self._create_case({"title": "Case A"}).json()
        c2 = self._create_case({"title": "Case B"}).json()
        for i in range(4):
            self._create_task(c1["id"], {"title": f"Task A{i}"})
            self._create_task(c2["id"], {"title": f"Task B{i}"})
        headers = self._headers()
        with CaptureQueriesContext(connection) as ctx:
            res = self.client.get(f"{TASKS_QUEUE_URL}?limit=20", **headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.json()["items"]), 8)
        self.assertLessEqual(len(ctx), 6)

    def test_cancel_and_archive_case_task_guard(self):
        case = self._create_case().json()
        task = self._create_task(case["id"], {"title": f"Task {uuid4()}"})
        cancelled = self._empty_post(
            f"{TASKS_QUEUE_URL}/{task.json()['id']}/cancel",
            **self._headers(if_match=task["ETag"]),
        )
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.json()["status"], "cancelled")
        # Editing cancelled task rejected
        self.assertEqual(
            self.client.patch(
                f"{TASKS_QUEUE_URL}/{task.json()['id']}",
                data={"title": "Nope"},
                content_type="application/json",
                **self._headers(if_match=cancelled["ETag"]),
            ).status_code,
            409,
        )
