import ast
import base64
import tempfile
import unittest
from pathlib import Path
from secrets import token_bytes
from uuid import uuid4

from apps.legal.domain.case_validation import (
    format_case_number,
    format_etag,
    parse_etag,
    validate_case_create,
    validate_case_patch,
    validate_party_create,
)
from apps.legal.domain.document_validation import (
    build_content_disposition,
    build_storage_key,
    sanitize_filename,
    validate_document_file_metadata,
    validate_document_upload_fields,
    validate_storage_key,
)
from apps.legal.domain.errors import (
    DocumentPayloadTooLarge,
    InvalidCaseTransition,
    InvalidDocumentTransition,
    InvalidLegalInput,
    InvalidTaskTransition,
)
from apps.legal.domain.task_validation import parse_utc_datetime_or_none, validate_task_create
from apps.legal.domain.transitions import (
    next_case_status,
    next_document_status,
    next_task_status,
)
from apps.legal.infrastructure.storage import LocalPrivateDocumentStorage

LEGAL_ROOT = Path(__file__).resolve().parent.parent


class LegalDomainTests(unittest.TestCase):
    def test_domain_has_zero_django_or_drf_imports(self):
        forbidden = {"django", "rest_framework", "celery", "redis", "psycopg"}
        for path in (LEGAL_ROOT / "domain").glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, forbidden, f"{path}: forbidden import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, forbidden, f"{path}: forbidden import {node.module}")

    def test_api_has_zero_domain_model_or_infra_imports(self):
        forbidden_prefixes = (
            "apps.legal.domain",
            "apps.legal.models",
            "apps.legal.infrastructure",
        )
        for path in (LEGAL_ROOT / "api").glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        for prefix in forbidden_prefixes:
                            self.assertFalse(
                                alias.name.startswith(prefix),
                                f"{path}: forbidden import {alias.name}",
                            )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    for prefix in forbidden_prefixes:
                        self.assertFalse(
                            node.module.startswith(prefix),
                            f"{path}: forbidden import {node.module}",
                        )

    def test_case_transitions(self):
        self.assertEqual(next_case_status("open", "start"), "in_progress")
        self.assertEqual(next_case_status("in_progress", "hold"), "on_hold")
        self.assertEqual(next_case_status("on_hold", "start"), "in_progress")
        self.assertEqual(next_case_status("open", "close"), "closed")
        self.assertEqual(next_case_status("closed", "reopen"), "open")
        self.assertEqual(next_case_status("closed", "archive"), "archived")
        with self.assertRaises(InvalidCaseTransition):
            next_case_status("archived", "reopen")
        with self.assertRaises(InvalidCaseTransition):
            next_case_status("open", "reopen")

    def test_document_and_task_transitions(self):
        self.assertEqual(next_document_status("active", "archive"), "archived")
        with self.assertRaises(InvalidDocumentTransition):
            next_document_status("archived", "archive")

        self.assertEqual(next_task_status("todo", "start"), "in_progress")
        self.assertEqual(next_task_status("todo", "complete"), "completed")
        self.assertEqual(next_task_status("in_progress", "cancel"), "cancelled")
        with self.assertRaises(InvalidTaskTransition):
            next_task_status("completed", "start")
        with self.assertRaises(InvalidTaskTransition):
            next_task_status("cancelled", "complete")

    def test_etag_and_case_number_formatting(self):
        self.assertEqual(format_etag(3), '"3"')
        self.assertEqual(parse_etag('"3"'), 3)
        self.assertEqual(format_case_number(2026, 42), "CASE-2026-000042")
        for bad in ("3", '"0"', '"-1"', '"abc"', None):
            with self.assertRaises(InvalidLegalInput):
                parse_etag(bad)

    def test_case_and_party_validation(self):
        parsed = validate_case_create({"title": " Acme v. Globex ", "case_type": "Litigation"})
        self.assertEqual(parsed["title"], "Acme v. Globex")
        self.assertEqual(parsed["case_type"], "litigation")
        with self.assertRaises(InvalidLegalInput):
            validate_case_create(
                {"title": "X", "case_type": "litigation", "department_id": str(uuid4())}
            )
        with self.assertRaises(InvalidLegalInput):
            validate_case_patch({})
        party = validate_party_create(
            {"party_role": "client", "display_name": "Jane Doe", "contact_email": "j@example.com"}
        )
        self.assertEqual(party["party_role"], "client")
        with self.assertRaises(InvalidLegalInput):
            validate_party_create(
                {"party_role": "client", "display_name": "Jane", "contact_email": "not-an-email"}
            )

    def test_document_mime_extension_filename_and_disposition(self):
        name, mime = validate_document_file_metadata(
            "../evil/path\\contract.pdf", "application/pdf"
        )
        self.assertEqual(name, "contract.pdf")
        self.assertEqual(mime, "application/pdf")

        # Arabic Unicode filename preserved in RFC 5987 filename*
        disp = build_content_disposition("عقد التوكيل.pdf")
        self.assertTrue(disp.startswith('attachment; filename="'))
        self.assertIn("filename*=UTF-8''", disp)

        for bad_name, bad_mime in (
            ("page.html", "text/html"),
            ("icon.svg", "image/svg+xml"),
            ("run.exe", "application/x-msdownload"),
            ("mismatch.txt", "application/pdf"),
            ("bad.pdf", "application/octet-stream"),
        ):
            with self.assertRaises(InvalidLegalInput):
                validate_document_file_metadata(bad_name, bad_mime)

        with self.assertRaises(InvalidLegalInput):
            sanitize_filename("..")
        with self.assertRaises(InvalidLegalInput):
            validate_document_upload_fields("", "restricted")
        with self.assertRaises(InvalidLegalInput):
            validate_document_upload_fields("Title", "public")

    def test_storage_key_and_local_storage_traversal_guards(self):
        valid = build_storage_key(uuid4(), uuid4(), uuid4())
        self.assertEqual(validate_storage_key(valid), valid)
        for bad_key in (
            "../etc/passwd",
            "/etc/passwd",
            f"{uuid4()}/../../secret.bin",
            "not-a-uuid/not-a-uuid/file.pdf",
        ):
            with self.assertRaises(ValueError):
                validate_storage_key(bad_key)

        with tempfile.TemporaryDirectory() as tmp:
            storage = LocalPrivateDocumentStorage(
                tmp,
                encryption_key=base64.urlsafe_b64encode(token_bytes(32)).decode("ascii"),
                max_bytes=100,
            )
            key = build_storage_key(uuid4(), uuid4(), uuid4())
            size, digest = storage.write_stream(key, [b"hello ", b"world"], max_bytes=100)
            self.assertEqual(size, 11)
            self.assertEqual(len(digest), 64)
            stream = storage.open_stream(key)
            self.assertEqual(b"".join(stream.chunks), b"hello world")

            # Oversized write rejects and leaves no file behind
            big_key = build_storage_key(uuid4(), uuid4(), uuid4())
            with self.assertRaises(DocumentPayloadTooLarge):
                storage.write_stream(big_key, [b"x" * 20], max_bytes=10)
            self.assertFalse((Path(tmp) / big_key).exists())

            # Traversal rejected
            with self.assertRaises(ValueError):
                storage.write_stream("../escape.bin", [b"x"], max_bytes=10)

            storage.delete(key)
            self.assertFalse((Path(tmp) / key).exists())

    def test_task_validation(self):
        parsed = validate_task_create(
            {"title": "File brief", "priority": "urgent", "due_at": "2026-12-30T15:00:00Z"}
        )
        self.assertEqual(parsed["priority"], "urgent")
        self.assertIsNotNone(parsed["due_at"])
        dt, err = parse_utc_datetime_or_none("2026-12-30T15:00:00", "due_at")
        self.assertIsNone(dt)
        self.assertEqual(err, ("due_at", "invalid"))
