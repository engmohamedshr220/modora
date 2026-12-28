"""Shared helpers for apps/payments integration and concurrency tests."""

import base64
import json
from unittest.mock import patch
from uuid import uuid4

from django.test import Client
from django.utils import timezone

from apps.billing.application.billing_service import BillingService
from apps.billing.application.ports import BillingSessionActor
from apps.billing.infrastructure.rate_limit import BillingRateLimiter
from apps.integrations.application.idempotency import IdempotencyService
from apps.payments.domain.transitions import sign_hmac_sha256
from apps.payments.gateways.sandbox import SIGNATURE_HEADER
from apps.workspaces.application.entitlements import grant_billing, grant_payments
from apps.workspaces.models import Membership
from apps.workspaces.tests.helpers import make_account
from apps.workspaces.tests.helpers import service as workspace_service

ORIGIN = "http://testserver"
TEST_FERNET_KEY = base64.urlsafe_b64encode(b"modora-pay-test-key-32-bytes-000").decode()
TEST_WEBHOOK_SECRET = "whsec_sandbox_test_secret_123456"  # noqa: S105


def make_workspace_with_payments(
    *, slug_prefix="pay-test", enable_payments=True, enable_billing=True
):
    owner_account, owner_token, _ = make_account()
    workspace_id = (
        workspace_service()
        .create(
            owner_token, "Clinic", "en", f"{slug_prefix}-{uuid4().hex[:8]}", "local", str(uuid4())
        )
        .body["id"]
    )
    if enable_billing:
        grant_billing(workspace_id)
    if enable_payments:
        grant_payments(workspace_id)
    return owner_account, owner_token, workspace_id


def add_member(workspace_id, role: str):
    account, token, _ = make_account()
    membership = Membership.objects.create(
        workspace_id=workspace_id,
        user=account,
        role=role,
        status="active",
        created_at=timezone.now(),
        updated_at=timezone.now(),
    )
    return account, token, membership


def session_client(token: str, workspace_id: str):
    client = Client(enforce_csrf_checks=True)
    client.cookies["modora_session"] = token
    csrf = client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
    return client, {
        "HTTP_MODORA_WORKSPACE": str(workspace_id),
        "HTTP_ORIGIN": ORIGIN,
        "HTTP_X_CSRFTOKEN": csrf,
    }


def patch_payments_rate_limiter():
    return patch(
        "apps.payments.infrastructure.rate_limit.PaymentRateLimiter.admit",
        return_value=None,
    )


def patch_payments_webhook_rate_limiter():
    return patch(
        "apps.payments.infrastructure.rate_limit.PaymentRateLimiter.admit_webhook",
        return_value=None,
    )


def patch_billing_rate_limiter():
    from apps.billing.application.ports import BillingAdmissionDecision

    return patch(
        "apps.billing.infrastructure.rate_limit.BillingRateLimiter.admit",
        return_value=BillingAdmissionDecision(True, 0),
    )


def create_issued_billing_record(
    owner_token: str,
    workspace_id: str,
    *,
    amount_minor: int = 25000,
    currency: str = "EGP",
    branch_id: str | None = None,
    department_id: str | None = None,
):
    from uuid import UUID

    from apps.billing.application.authority import BillingAuthority
    from apps.billing.models import BillingRecord

    billing_svc = BillingService(
        BillingAuthority(),
        BillingRateLimiter("redis://127.0.0.1:6379/0", "modora:billing:v1"),
        IdempotencyService(),
    )
    actor = BillingSessionActor(owner_token, "127.0.0.1")
    ws_uuid = UUID(str(workspace_id))
    payload = {
        "record_type": "invoice",
        "currency": currency,
        "line_items": [
            {
                "description": "Consultation",
                "quantity": 1,
                "unit_amount_minor": amount_minor,
            }
        ],
    }
    if branch_id is not None:
        payload["branch_id"] = str(branch_id)
    if department_id is not None:
        payload["department_id"] = str(department_id)
    with patch_billing_rate_limiter():
        draft, _ = billing_svc.create_record(
            actor,
            ws_uuid,
            payload,
            idempotency_key=f"bill-create-{uuid4().hex}",
            request_id=str(uuid4()),
        )
        issued, _ = billing_svc.issue_record(
            actor,
            ws_uuid,
            UUID(draft.body["id"]),
            expected_etag=draft.etag,
            idempotency_key=f"bill-issue-{uuid4().hex}",
            request_id=str(uuid4()),
        )
    return BillingRecord.objects.get(pk=issued.body["id"])


def signed_webhook_request(
    client: Client,
    config_id: str,
    payload: dict,
    *,
    secret=TEST_WEBHOOK_SECRET,
    provider="sandbox",
    signature_override=None,
):
    raw_body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    sig = (
        signature_override if signature_override is not None else sign_hmac_sha256(raw_body, secret)
    )
    header_key = f"HTTP_{SIGNATURE_HEADER.upper().replace('-', '_')}"
    return client.post(
        f"/v1/payment_webhooks/{provider}/{config_id}",
        data=raw_body,
        content_type="application/json",
        **{header_key: sig},
    )
