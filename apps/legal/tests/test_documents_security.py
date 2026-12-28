import os
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings

from apps.integrations.application.credential_types import CredentialAdmission
from apps.integrations.models import Event
from apps.legal.domain.document_validation import build_storage_key
from apps.legal.infrastructure.storage import LocalPrivateDocumentStorage
from apps.legal.tests.test_cases_api import CASES_URL, ORIGIN, LegalTestBase
from apps.workspaces.models import WorkspaceAuditEntry


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class DocumentsSecurityTests(LegalTestBase):
    def _upload(
        self,
        case_id,
        *,
        visibility="restricted",
        client=None,
        content=b"secret-data",
        filename="secret.txt",
        content_type="text/plain",
        title="Top Secret Brief",
    ):
        target = client or self.client
        uploaded = SimpleUploadedFile(filename, content, content_type=content_type)
        return target.post(
            f"{CASES_URL}/{case_id}/documents",
            data={"file": uploaded, "title": title, "visibility": visibility},
            **self._headers(client=target),
        )

    def test_restricted_access_grant_revoke_and_api_credential_denial(self):
        case = self._create_case().json()
        staff_a, _, staff_a_client = self._make_member("receptionist")
        staff_b, _, staff_b_client = self._make_member("provider")

        # Staff A uploads a restricted document -> auto-receives manage grant
        res = self._upload(case["id"], visibility="restricted", client=staff_a_client)
        self.assertEqual(res.status_code, 201)
        doc_id = res.json()["id"]

        # Staff B without grant is DENIED detail/download and doc is OMITTED from list
        self.assertEqual(
            staff_b_client.get(
                f"{CASES_URL}/{case['id']}/documents/{doc_id}",
                **self._headers(client=staff_b_client),
            ).status_code,
            403,
        )
        self.assertEqual(
            staff_b_client.get(
                f"{CASES_URL}/{case['id']}/documents/{doc_id}/download",
                **self._headers(client=staff_b_client),
            ).status_code,
            403,
        )
        listed_b = staff_b_client.get(
            f"{CASES_URL}/{case['id']}/documents",
            **self._headers(client=staff_b_client),
        )
        self.assertEqual(listed_b.status_code, 200)
        self.assertEqual(listed_b.json()["items"], [])

        # Also upload a case_team document
        team_doc_id = self._upload(
            case["id"], visibility="case_team", filename="team.txt", title="Team Note"
        ).json()["id"]

        # API credential cannot upload restricted, cannot see restricted, cannot touch grants
        doc_token = self._issue_credential(["legal_documents:read", "legal_documents:write"])
        with patch(
            "apps.integrations.infrastructure.credential_admission.CredentialRateLimits.admit",
            return_value=CredentialAdmission(True, 0),
        ):
            cred_list = Client().get(
                f"{CASES_URL}/{case['id']}/documents",
                HTTP_AUTHORIZATION=f"Bearer {doc_token}",
                secure=True,
            )
            self.assertEqual(cred_list.status_code, 200)
            self.assertEqual([i["id"] for i in cred_list.json()["items"]], [team_doc_id])

            self.assertEqual(
                Client()
                .get(
                    f"{CASES_URL}/{case['id']}/documents/{doc_id}/download",
                    HTTP_AUTHORIZATION=f"Bearer {doc_token}",
                    secure=True,
                )
                .status_code,
                403,
            )
            self.assertEqual(
                Client()
                .post(
                    f"{CASES_URL}/{case['id']}/documents",
                    data={
                        "file": SimpleUploadedFile("x.txt", b"abc", content_type="text/plain"),
                        "title": "Nope",
                        "visibility": "restricted",
                    },
                    HTTP_AUTHORIZATION=f"Bearer {doc_token}",
                    secure=True,
                )
                .status_code,
                403,
            )
            self.assertEqual(
                Client()
                .get(
                    f"{CASES_URL}/{case['id']}/documents/{doc_id}/grants",
                    HTTP_AUTHORIZATION=f"Bearer {doc_token}",
                    secure=True,
                )
                .status_code,
                403,
            )

        # Staff A (uploader with auto manage grant) grants read to Staff B
        granted = staff_a_client.post(
            f"{CASES_URL}/{case['id']}/documents/{doc_id}/grants",
            data={"account_id": str(staff_b.pk), "permission": "read"},
            content_type="application/json",
            **self._headers(client=staff_a_client),
        )
        self.assertEqual(granted.status_code, 201)
        grant_id = granted.json()["id"]

        # Staff B can now download
        self.assertEqual(
            staff_b_client.get(
                f"{CASES_URL}/{case['id']}/documents/{doc_id}/download",
                **self._headers(client=staff_b_client),
            ).status_code,
            200,
        )

        # Revoke immediately denies Staff B
        revoked = staff_a_client.delete(
            f"{CASES_URL}/{case['id']}/documents/{doc_id}/grants/{grant_id}",
            **self._headers(client=staff_a_client),
        )
        self.assertEqual(revoked.status_code, 204)
        self.assertEqual(
            staff_b_client.get(
                f"{CASES_URL}/{case['id']}/documents/{doc_id}/download",
                **self._headers(client=staff_b_client),
            ).status_code,
            403,
        )

    def test_forbidden_mime_oversized_and_orphan_cleanup(self):
        case = self._create_case().json()
        # Forbidden MIME rejected with zero files written
        for fname, mime in (
            ("xss.html", "text/html"),
            ("evil.svg", "image/svg+xml"),
            ("bad.exe", "application/x-msdownload"),
        ):
            r = self._upload(case["id"], filename=fname, content_type=mime)
            self.assertEqual(r.status_code, 400)
        self.assertFalse(any(path.is_file() for path in Path(self.tmp_storage.name).rglob("*")))

        # Oversized payload returns 413 and leaves zero files
        with override_settings(LEGAL_DOCUMENT_MAX_BYTES=64):
            r = self._upload(case["id"], content=b"A" * 128)
            self.assertEqual(r.status_code, 413)
        self.assertFalse(any(path.is_file() for path in Path(self.tmp_storage.name).rglob("*")))

        # DB failure during transaction triggers orphan file cleanup
        with patch(
            "apps.legal.application.document_service.record_legal_audit",
            side_effect=RuntimeError("boom"),
        ):
            r = self._upload(case["id"], content=b"should-be-cleaned")
            self.assertEqual(r.status_code, 500)
        self.assertFalse(any(path.is_file() for path in Path(self.tmp_storage.name).rglob("*")))

    def test_storage_rejects_symlink(self):
        storage_options = {"encryption_key": self.document_key, "max_bytes": 200}
        storage = LocalPrivateDocumentStorage(self.tmp_storage.name, **storage_options)
        key = build_storage_key(uuid4(), uuid4(), uuid4())
        target = Path(self.tmp_storage.name) / key
        target.parent.mkdir(parents=True, exist_ok=True)
        outside = Path(self.tmp_storage.name).parent / f"outside-{uuid4()}.bin"
        outside.write_bytes(b"secret")
        self.addCleanup(lambda: outside.unlink(missing_ok=True))
        os.symlink(outside, target)
        with self.assertRaises(ValueError):
            storage.open_stream(key)

    def test_document_events_and_audit_contain_zero_pii_or_filename(self):
        case = self._create_case().json()
        res = self._upload(
            case["id"],
            filename="ultra-confidential-contract.txt",
            title="Ultra Confidential Settlement",
            content=b"top-secret-bytes",
        )
        self.assertEqual(res.status_code, 201)
        doc = res.json()
        forbidden = (
            "ultra-confidential-contract.txt",
            "Ultra Confidential Settlement",
            "top-secret-bytes",
            "text/plain",
            doc["sha256_digest"],
            "storage_key",
            ".bin",
        )
        for entry in WorkspaceAuditEntry.objects.filter(
            workspace_id=self.workspace_id, action__startswith="case_document"
        ):
            blob = str(entry.changed_fields)
            for s in forbidden:
                self.assertNotIn(s, blob)
        for evt in Event.objects.filter(
            workspace_id=self.workspace_id, type__startswith="case_document"
        ):
            blob = str(evt.data)
            for s in forbidden:
                self.assertNotIn(s, blob)
