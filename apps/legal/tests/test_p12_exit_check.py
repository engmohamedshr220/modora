from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone

from apps.customers.models import Customer
from apps.integrations.models import Event
from apps.legal.tests.test_cases_api import CASES_URL, ORIGIN, LegalTestBase
from apps.legal.tests.test_tasks_api import TASKS_QUEUE_URL


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class LegalP12ExitCheckTests(LegalTestBase):
    def test_full_legal_practice_workflow(self):
        associate, _, associate_client = self._make_member("provider")
        now = timezone.now()
        customer = Customer.objects.create(
            workspace_id=self.workspace_id,
            full_name="Layla Mansour",
            phone="+201221234567",
            email="layla@example.com",
            is_active=True,
            created_at=now,
            updated_at=now,
        )

        # 1. Create case
        created = self._create_case(
            {
                "title": "Mansour Estate Advisory",
                "case_type": "advisory",
                "summary": "Private wealth restructuring",
                "lead_account_id": str(associate.pk),
            }
        )
        self.assertEqual(created.status_code, 201)
        case_id = created.json()["id"]
        case_etag = created["ETag"]

        # 2. Add client party linked to customer
        party = self.client.post(
            f"{CASES_URL}/{case_id}/parties",
            data={
                "party_role": "client",
                "display_name": "Layla Mansour",
                "customer_id": str(customer.pk),
                "contact_email": "layla@example.com",
            },
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(party.status_code, 201)

        # 3. Upload restricted document (owner)
        raw_bytes = b"%PDF-1.4\nEstate Agreement Payload"
        uploaded = self.client.post(
            f"{CASES_URL}/{case_id}/documents",
            data={
                "file": SimpleUploadedFile(
                    "estate-agreement.pdf", raw_bytes, content_type="application/pdf"
                ),
                "title": "Estate Agreement",
                "visibility": "restricted",
            },
            **self._headers(),
        )
        self.assertEqual(uploaded.status_code, 201)
        doc_id = uploaded.json()["id"]

        # 4. Associate denied before grant
        self.assertEqual(
            associate_client.get(
                f"{CASES_URL}/{case_id}/documents/{doc_id}/download",
                **self._headers(client=associate_client),
            ).status_code,
            403,
        )

        # 5. Grant read -> download -> revoke -> denied again
        grant = self.client.post(
            f"{CASES_URL}/{case_id}/documents/{doc_id}/grants",
            data={"account_id": str(associate.pk), "permission": "read"},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(grant.status_code, 201)
        dl = associate_client.get(
            f"{CASES_URL}/{case_id}/documents/{doc_id}/download",
            **self._headers(client=associate_client),
        )
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(b"".join(dl.streaming_content), raw_bytes)

        self.assertEqual(
            self.client.delete(
                f"{CASES_URL}/{case_id}/documents/{doc_id}/grants/{grant.json()['id']}",
                **self._headers(),
            ).status_code,
            204,
        )
        self.assertEqual(
            associate_client.get(
                f"{CASES_URL}/{case_id}/documents/{doc_id}/download",
                **self._headers(client=associate_client),
            ).status_code,
            403,
        )

        # 6. Create task -> start -> complete
        task = self.client.post(
            f"{CASES_URL}/{case_id}/tasks",
            data={
                "title": "Review notarized draft",
                "description": "Verify signature blocks",
                "priority": "high",
                "due_at": (now + timedelta(days=3)).isoformat().replace("+00:00", "Z"),
                "assignee_account_id": str(associate.pk),
            },
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(task.status_code, 201)
        task_id = task.json()["id"]
        started = self._empty_post(
            f"{TASKS_QUEUE_URL}/{task_id}/start",
            **self._headers(if_match=task["ETag"]),
        )
        self.assertEqual(started.status_code, 200)
        completed = self._empty_post(
            f"{TASKS_QUEUE_URL}/{task_id}/complete",
            **self._headers(if_match=started["ETag"]),
        )
        self.assertEqual(completed.status_code, 200)

        # 7. Close case
        closed = self._empty_post(
            f"{CASES_URL}/{case_id}/close",
            **self._headers(if_match=case_etag),
        )
        self.assertEqual(closed.status_code, 200)
        self.assertEqual(closed.json()["status"], "closed")

        # 8. Verify minimal event types emitted with zero PII/filename/storage_key
        event_types = set(
            Event.objects.filter(workspace_id=self.workspace_id).values_list("type", flat=True)
        )
        self.assertTrue(
            {
                "case.created",
                "case_party.added",
                "case_document.uploaded",
                "case_document.access_granted",
                "case_document.access_revoked",
                "case_task.created",
                "case_task.updated",
                "case_task.completed",
                "case.status_changed",
            }
            <= event_types
        )
        forbidden = (
            "Mansour Estate Advisory",
            "Private wealth restructuring",
            "Layla Mansour",
            "layla@example.com",
            "estate-agreement.pdf",
            "Estate Agreement",
            "Review notarized draft",
            "Verify signature blocks",
            "storage_key",
        )
        for evt in Event.objects.filter(workspace_id=self.workspace_id):
            blob = str(evt.data)
            for s in forbidden:
                self.assertNotIn(s, blob)
