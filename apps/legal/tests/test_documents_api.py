import base64
import hashlib
import stat
from pathlib import Path
from secrets import token_bytes
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from apps.legal.models import CaseDocument
from apps.legal.tests.test_cases_api import CASES_URL, ORIGIN, LegalTestBase


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class DocumentsApiTests(LegalTestBase):
    def _upload(
        self,
        case_id,
        *,
        content=b"%PDF-1.4\nhello world",
        filename="engagement.pdf",
        content_type="application/pdf",
        title="Engagement Letter",
        visibility="restricted",
        client=None,
        key=None,
    ):
        target = client or self.client
        uploaded = SimpleUploadedFile(filename, content, content_type=content_type)
        data = {"file": uploaded, "title": title}
        if visibility is not None:
            data["visibility"] = visibility
        return target.post(
            f"{CASES_URL}/{case_id}/documents",
            data=data,
            **self._headers(client=target, key=key),
        )

    def test_multipart_upload_over_8kb_download_headers_and_archive(self):
        case = self._create_case().json()
        # > 8192 bytes proves DATA_UPLOAD_MAX_MEMORY_SIZE does NOT block multipart uploads.
        payload = b"%PDF-1.4\n" + (b"LEGAL-CONTENT-" * 900)
        self.assertGreater(len(payload), 12000)

        idem_key = f"doc-{uuid4()}"
        uploaded = self._upload(
            case["id"],
            content=payload,
            filename="عقد.pdf",
            title="Signed Engagement",
            key=idem_key,
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.content)
        doc = uploaded.json()
        self.assertNotIn("storage_key", doc)
        self.assertEqual(doc["size_bytes"], len(payload))
        self.assertEqual(doc["sha256_digest"], hashlib.sha256(payload).hexdigest())
        self.assertEqual(uploaded["ETag"], '"1"')

        # Idempotent replay returns same document and leaves only 1 file on disk
        replayed = self._upload(
            case["id"],
            content=payload,
            filename="عقد.pdf",
            title="Signed Engagement",
            key=idem_key,
        )
        self.assertEqual(replayed.status_code, 201)
        self.assertEqual(replayed["Idempotent-Replayed"], "true")
        self.assertEqual(replayed.json()["id"], doc["id"])
        files_on_disk = [file for file in Path(self.tmp_storage.name).rglob("*") if file.is_file()]
        self.assertEqual(len(files_on_disk), 1)
        (stored_file,) = files_on_disk
        self.assertEqual(stored_file.suffix, ".enc")
        self.assertEqual(stat.S_IMODE(stored_file.stat().st_mode), 0o600)
        self.assertNotIn(b"LEGAL-CONTENT-", stored_file.read_bytes())

        # Download streams exact bytes with strict security headers
        dl = self.client.get(
            f"{CASES_URL}/{case['id']}/documents/{doc['id']}/download",
            **self._headers(),
        )
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl["Content-Type"], "application/pdf")
        self.assertTrue(dl["Content-Disposition"].startswith("attachment;"))
        self.assertIn("filename*=UTF-8''", dl["Content-Disposition"])
        self.assertEqual(dl["X-Content-Type-Options"], "nosniff")
        self.assertEqual(dl["Cache-Control"], "private, no-store")
        body = b"".join(dl.streaming_content)
        self.assertEqual(body, payload)

        # Metadata update with If-Match
        patched = self.client.patch(
            f"{CASES_URL}/{case['id']}/documents/{doc['id']}",
            data={"title": "Updated Engagement"},
            content_type="application/json",
            **self._headers(if_match=uploaded["ETag"]),
        )
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched["ETag"], '"2"')

        # Archive blocks download and further patches
        archived = self._empty_post(
            f"{CASES_URL}/{case['id']}/documents/{doc['id']}/archive",
            **self._headers(if_match=patched["ETag"]),
        )
        self.assertEqual(archived.status_code, 200)
        self.assertEqual(archived.json()["status"], "archived")
        self.assertEqual(
            self.client.get(
                f"{CASES_URL}/{case['id']}/documents/{doc['id']}/download",
                **self._headers(),
            ).status_code,
            409,
        )
        self.assertEqual(CaseDocument.objects.filter(case_id=case["id"]).count(), 1)

    def test_upload_and_download_at_plaintext_size_boundaries(self):
        case_id = self._create_case().json()["id"]
        limit = settings.LEGAL_DOCUMENT_MAX_BYTES
        for size in (limit - 1, limit):
            with self.subTest(size=size):
                payload = b"x" * size
                uploaded = self._upload(case_id, content=payload)
                self.assertEqual(uploaded.status_code, 201)
                document_id = uploaded.json()["id"]
                downloaded = self.client.get(
                    f"{CASES_URL}/{case_id}/documents/{document_id}/download",
                    **self._headers(),
                )
                self.assertEqual(downloaded.status_code, 200)
                self.assertEqual(int(downloaded["Content-Length"]), size)
                self.assertEqual(b"".join(downloaded.streaming_content), payload)

        oversize = self._upload(case_id, content=b"x" * (limit + 1))
        self.assertEqual(oversize.status_code, 413)
        self.assertEqual(CaseDocument.objects.filter(case_id=case_id).count(), 2)
        self.assertEqual(len(list(Path(self.tmp_storage.name).rglob("*.enc"))), 2)

    def test_encrypted_storage_needs_a_key_and_a_writable_root(self):
        case_id = self._create_case().json()["id"]
        for configured_key in ("", "invalid-key"):
            with self.subTest(configured_key=configured_key):
                with override_settings(LEGAL_DOCUMENT_ENCRYPTION_KEY=configured_key):
                    uploaded = self._upload(case_id)
                self.assertEqual(uploaded.status_code, 503)
                self.assertEqual(uploaded.json()["code"], "service_unavailable")
        self.assertFalse(CaseDocument.objects.filter(case_id=case_id).exists())
        self.assertFalse(any(Path(self.tmp_storage.name).iterdir()))

        unwritable_root = Path(self.tmp_storage.name) / "existing-file"
        unwritable_root.touch()
        with override_settings(LEGAL_DOCUMENT_STORAGE_ROOT=unwritable_root):
            uploaded = self._upload(case_id)
        self.assertEqual(uploaded.status_code, 503)
        self.assertFalse(CaseDocument.objects.filter(case_id=case_id).exists())

        with patch(
            "apps.legal.infrastructure.storage.os.replace",
            side_effect=OSError("simulated publish error"),
        ):
            uploaded = self._upload(case_id)
        self.assertEqual(uploaded.status_code, 503)
        self.assertFalse(CaseDocument.objects.filter(case_id=case_id).exists())
        self.assertEqual(
            {path for path in Path(self.tmp_storage.name).rglob("*") if path.is_file()},
            {unwritable_root},
        )

    def test_encrypted_download_rejects_missing_wrong_keys_and_tampering(self):
        case_id = self._create_case().json()["id"]
        first_upload = self._upload(case_id, content=b"first confidential document")
        second_upload = self._upload(case_id, content=b"second confidential document")
        self.assertEqual(first_upload.status_code, 201)
        self.assertEqual(second_upload.status_code, 201)
        first = CaseDocument.objects.get(pk=first_upload.json()["id"])
        second = CaseDocument.objects.get(pk=second_upload.json()["id"])
        root = Path(self.tmp_storage.name)
        path = root / first.storage_key
        original = path.read_bytes()
        download_path = f"{CASES_URL}/{case_id}/documents/{first.id}/download"

        wrong_key = base64.urlsafe_b64encode(token_bytes(32)).decode("ascii")
        for configured_key in ("", wrong_key):
            with override_settings(LEGAL_DOCUMENT_ENCRYPTION_KEY=configured_key):
                response = self.client.get(download_path, **self._headers())
            self.assertEqual(response.status_code, 503)
            self.assertFalse(response.streaming)

        for invalid in (
            original[:-1],
            original[:-1] + bytes([original[-1] ^ 1]),
            (root / second.storage_key).read_bytes(),
        ):
            path.write_bytes(invalid)
            response = self.client.get(download_path, **self._headers())
            self.assertEqual(response.status_code, 503)
            self.assertFalse(response.streaming)

        path.with_suffix(".bin").write_bytes(b"plaintext decoy")
        path.unlink()
        response = self.client.get(download_path, **self._headers())
        self.assertEqual(response.status_code, 404)
        self.assertFalse(response.streaming)

    def test_authorized_legacy_document_remains_readable_without_a_key(self):
        case_id = self._create_case().json()["id"]
        payload = b"original legacy document"
        uploaded = self._upload(case_id, content=payload)
        self.assertEqual(uploaded.status_code, 201)
        doc = CaseDocument.objects.get(pk=uploaded.json()["id"])
        encrypted_path = Path(self.tmp_storage.name) / doc.storage_key
        encrypted_path.unlink()
        encrypted_path.with_suffix(".bin").write_bytes(payload)
        doc.storage_key = doc.storage_key.removesuffix(".enc") + ".bin"
        doc.save(update_fields=["storage_key"])

        download_path = f"{CASES_URL}/{case_id}/documents/{doc.id}/download"
        self.assertEqual(doc.visibility, "restricted")
        _, _, ungranted = self._make_member("provider")
        with override_settings(LEGAL_DOCUMENT_ENCRYPTION_KEY=""):
            denied = ungranted.get(download_path, **self._headers(client=ungranted))
            self.assertEqual(denied.status_code, 403)
            allowed = self.client.get(download_path, **self._headers())
            self.assertEqual(allowed.status_code, 200)
            self.assertEqual(b"".join(allowed.streaming_content), payload)
