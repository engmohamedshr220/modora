"""Live Nginx staging workflow probe for P10 payments, P11 orders, and P12 legal documents."""

import base64
import hashlib
import hmac
import http.cookiejar
import json
import secrets
import subprocess
import urllib.error
import urllib.request
from uuid import uuid4

_SEED_SCRIPT = """
import json
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from apps.catalog.models import ProfessionalProfile
from apps.identity.models import PlatformAccount
from apps.workspaces.application.entitlements import (
    grant_billing,
    grant_legal,
    grant_orders,
    grant_payments,
)
from apps.workspaces.models import Membership, Workspace

owner_email, owner_password, staff_email, staff_password, customer_email, customer_password = ARGS
now = timezone.now()

def ensure_verified(email, password):
    user = get_user_model().objects.create_user(username=email, password=password)
    return PlatformAccount.objects.create(
        credential=user,
        email=email,
        canonical_email=email,
        verified_at=now,
        created_at=now,
        updated_at=now,
    )

with transaction.atomic():
    owner = ensure_verified(owner_email, owner_password)
    staff = ensure_verified(staff_email, staff_password)
    ensure_verified(customer_email, customer_password)
    workspace = Workspace.objects.create(
        owner=owner,
        name="Staging Ops Studio",
        default_locale="en",
        currency="EGP",
        time_zone="Africa/Cairo",
        created_at=now,
        updated_at=now,
    )
    Membership.objects.create(
        workspace=workspace,
        user=owner,
        role="owner",
        status="active",
    )
    Membership.objects.create(
        workspace=workspace,
        user=staff,
        role="receptionist",
        status="active",
    )
    grant_billing(workspace.pk)
    grant_payments(workspace.pk)
    grant_orders(workspace.pk)
    grant_legal(workspace.pk)
    slug = "staging-bistro"
    ProfessionalProfile.objects.create(
        workspace=workspace,
        slug=slug,
        display_name={"en": "Staging Bistro", "ar": "بيسترو التجربة"},
        status="published",
        published_at=now,
        created_at=now,
        updated_at=now,
    )
print(json.dumps({
    "workspace_id": str(workspace.pk),
    "staff_account_id": str(staff.pk),
    "slug": slug,
}))
"""


class _StagingClient:
    def __init__(self, origin: str, reviewer_auth: str):
        self.origin = origin
        self.reviewer_auth = reviewer_auth
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body=None,
        raw_body: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: int = 30,
    ) -> tuple[int, dict[str, str], bytes]:
        req_headers = {
            "Authorization": f"Basic {self.reviewer_auth}",
            "Accept": "application/json",
        }
        if headers:
            req_headers.update(headers)
        data = raw_body
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
        if method in ("POST", "PATCH", "PUT", "DELETE"):
            req_headers.setdefault("Origin", self.origin)
        req = urllib.request.Request(  # noqa: S310
            self.origin + path, data=data, headers=req_headers, method=method
        )
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                return resp.status, dict(resp.headers.items()), resp.read()
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers.items()), err.read()

    def csrf(self) -> str:
        status, _, body = self.request("GET", "/v1/identity/sessions/csrf")
        if status != 200:
            raise ValueError(f"CSRF fetch failed: {status}")
        return json.loads(body)["csrf_token"]

    def sign_in(self, email: str, password: str) -> None:
        token = self.csrf()
        status, _, body = self.request(
            "POST",
            "/v1/identity/sessions",
            json_body={"email": email, "password": password},
            headers={"X-CSRFToken": token},
        )
        if status not in (200, 201):
            raise ValueError(f"Staging sign-in failed ({status}): {body[:200]!r}")


def _multipart_upload(fields: dict[str, str], filename: str, content_type: str, data: bytes):
    boundary = f"----ModoraBoundary{secrets.token_hex(12)}"
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode()
        )
    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n".encode()
        + data
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def run_live_p10_p12_workflows(compose, env, origin: str, username: str, password: str) -> None:
    owner_email = "p10-p12-owner@example.invalid"
    owner_password = secrets.token_urlsafe(24)
    staff_email = "p10-p12-staff@example.invalid"
    staff_password = secrets.token_urlsafe(24)
    customer_email = "p10-p12-customer@example.invalid"
    customer_password = secrets.token_urlsafe(24)

    args = (
        owner_email,
        owner_password,
        staff_email,
        staff_password,
        customer_email,
        customer_password,
    )
    seed_proc = subprocess.run(  # noqa: S603
        [
            *compose,
            "exec",
            "-T",
            "web",
            "python",
            "manage.py",
            "shell",
            "-c",
            "exec(__import__('sys').stdin.read())",
        ],
        input=f"ARGS = {args!r}\n{_SEED_SCRIPT}".encode(),
        env=env,
        capture_output=True,
        timeout=60,
        check=False,
    )
    _require(
        seed_proc.returncode == 0,
        f"P10-P12 staging seed failed: {seed_proc.stderr.decode(errors='replace')[-1000:]}",
    )
    seeded = json.loads(seed_proc.stdout.splitlines()[-1])
    ws_id = seeded["workspace_id"]
    staff_account_id = seeded["staff_account_id"]
    slug = seeded["slug"]

    reviewer_auth = base64.b64encode(f"{username}:{password}".encode()).decode()
    owner = _StagingClient(origin, reviewer_auth)
    owner.sign_in(owner_email, owner_password)
    staff = _StagingClient(origin, reviewer_auth)
    staff.sign_in(staff_email, staff_password)
    customer = _StagingClient(origin, reviewer_auth)
    customer.sign_in(customer_email, customer_password)

    def owner_headers(extra: dict[str, str] | None = None) -> dict[str, str]:
        hdrs = {"Modora-Workspace": ws_id, "X-CSRFToken": owner.csrf()}
        if extra:
            hdrs.update(extra)
        return hdrs

    # --- P10: Sandbox payment checkout, overlap rejection, and signed webhook ---
    webhook_secret = f"whsec_{secrets.token_hex(16)}"
    st, _, raw = owner.request(
        "POST",
        "/v1/payment_gateways",
        json_body={
            "provider": "sandbox",
            "label": "Staging Sandbox",
            "merchant_ref": "stg_merchant_01",
            "credentials": {"api_key": f"sk_test_{secrets.token_hex(12)}"},
            "webhook_secret": webhook_secret,
            "is_default": True,
        },
        headers=owner_headers(),
    )
    _require(st == 201, f"P10 gateway create failed: {st} {raw[:200]!r}")
    gateway = json.loads(raw)

    st, hdrs, raw = owner.request(
        "POST",
        "/v1/billing_records",
        json_body={
            "record_type": "invoice",
            "currency": "EGP",
            "line_items": [
                {
                    "description": "Consultation",
                    "quantity": 1,
                    "unit_amount_minor": 25000,
                }
            ],
        },
        headers=owner_headers({"Idempotency-Key": f"stg-bill-{uuid4().hex}"}),
    )
    _require(st == 201, f"P10 billing create failed: {st} {raw[:200]!r}")
    record = json.loads(raw)
    etag = hdrs.get("ETag") or hdrs.get("etag")

    st, _, raw = owner.request(
        "POST",
        f"/v1/billing_records/{record['id']}/issue",
        raw_body=b"",
        headers=owner_headers({"If-Match": etag, "Idempotency-Key": f"stg-issue-{uuid4().hex}"}),
    )
    _require(st == 200, f"P10 billing issue failed: {st} {raw[:200]!r}")

    st, _, raw = owner.request(
        "POST",
        "/v1/payments/checkout",
        json_body={"billing_record_id": record["id"], "gateway_config_id": gateway["id"]},
        headers=owner_headers({"Idempotency-Key": f"stg-chk-1-{uuid4().hex}"}),
    )
    _require(st == 201, f"P10 checkout create failed: {st} {raw[:200]!r}")
    attempt = json.loads(raw)

    # Overlapping full-balance checkout with different key must be rejected (QA-03)
    st, _, raw = owner.request(
        "POST",
        "/v1/payments/checkout",
        json_body={"billing_record_id": record["id"], "gateway_config_id": gateway["id"]},
        headers=owner_headers({"Idempotency-Key": f"stg-chk-2-{uuid4().hex}"}),
    )
    _require(st == 409, f"P10 overlapping checkout was not blocked: {st} {raw[:200]!r}")

    # Signed inbound sandbox webhook through Nginx settles the invoice
    webhook_payload = json.dumps(
        {
            "event_id": f"evt_{uuid4().hex[:12]}",
            "event_type": "payment.succeeded",
            "merchant_ref": gateway["merchant_ref"],
            "internal_reference": attempt["internal_reference"],
            "provider_tx_ref": attempt["provider_tx_ref"],
            "amount_minor": attempt["amount_minor"],
            "currency": attempt["currency"],
            "status": "succeeded",
        }
    ).encode("utf-8")
    sig = "sha256=" + hmac.new(webhook_secret.encode(), webhook_payload, hashlib.sha256).hexdigest()
    webhook_client = _StagingClient(origin, reviewer_auth)
    st, _, raw = webhook_client.request(
        "POST",
        f"/v1/payment_webhooks/sandbox/{gateway['id']}",
        raw_body=webhook_payload,
        headers={
            "Content-Type": "application/json",
            "X-Modora-Sandbox-Signature": sig,
        },
    )
    _require(st == 200, f"P10 sandbox webhook failed: {st} {raw[:200]!r}")

    st, _, raw = owner.request(
        "GET",
        f"/v1/billing_records/{record['id']}",
        headers={"Modora-Workspace": ws_id},
    )
    _require(
        st == 200 and json.loads(raw)["status"] == "paid",
        f"P10 billing record not paid after webhook: {st} {raw[:200]!r}",
    )
    print("Live staging P10 sandbox payment + webhook workflow passed.", flush=True)

    # --- P11: Menu publish, public order, verified-account recovery, completion ---
    st, hdrs, raw = owner.request(
        "POST",
        "/v1/menu_items",
        json_body={
            "name_en": "Shakshuka",
            "name_ar": "شكشوكة",
            "price_minor": 12500,
            "currency": "EGP",
        },
        headers=owner_headers(),
    )
    _require(st == 201, f"P11 menu create failed: {st} {raw[:200]!r}")
    item = json.loads(raw)
    item_etag = hdrs.get("ETag") or hdrs.get("etag")

    st, _, raw = owner.request(
        "POST",
        f"/v1/menu_items/{item['id']}/publish",
        raw_body=b"",
        headers=owner_headers({"If-Match": item_etag}),
    )
    _require(st == 200, f"P11 menu publish failed: {st} {raw[:200]!r}")

    st, _, raw = customer.request("GET", f"/v1/public/profiles/{slug}/menu")
    _require(
        st == 200 and len(json.loads(raw)["items"]) == 1,
        f"P11 public menu read failed: {st} {raw[:200]!r}",
    )

    order_key = f"stg-ord-{uuid4().hex}"
    order_payload = {
        "items": [{"menu_item_id": item["id"], "quantity": 2}],
        "guest_name": "Nadia",
        "guest_phone": "+201122334455",
        "account_recovery": True,
    }
    st, _, raw = customer.request(
        "POST",
        f"/v1/public/profiles/{slug}/orders",
        json_body=order_payload,
        headers={"X-CSRFToken": customer.csrf(), "Idempotency-Key": order_key},
    )
    _require(st == 201, f"P11 public order submit failed: {st} {raw[:200]!r}")
    order_body = json.loads(raw)
    token_1 = order_body["public_status_token"]

    # Same-key replay rotates status token for verified account (QA-07)
    st, hdrs, raw = customer.request(
        "POST",
        f"/v1/public/profiles/{slug}/orders",
        json_body=order_payload,
        headers={"X-CSRFToken": customer.csrf(), "Idempotency-Key": order_key},
    )
    _require(st == 201, f"P11 public order replay failed: {st} {raw[:200]!r}")
    replayed_body = json.loads(raw)
    token_2 = replayed_body["public_status_token"]
    _require(token_2 != token_1, "P11 replay did not rotate status token")

    st, hdrs, raw = owner.request(
        "GET",
        f"/v1/orders/{order_body['id']}",
        headers={"Modora-Workspace": ws_id},
    )
    _require(st == 200, f"P11 owner order get failed: {st}")
    ord_etag = hdrs.get("ETag") or hdrs.get("etag")
    for step in ("confirm", "prepare", "ready", "complete"):
        st, hdrs, raw = owner.request(
            "POST",
            f"/v1/orders/{order_body['id']}/{step}",
            raw_body=b"",
            headers=owner_headers({"If-Match": ord_etag}),
        )
        _require(st == 200, f"P11 order {step} failed: {st} {raw[:200]!r}")
        ord_etag = hdrs.get("ETag") or hdrs.get("etag")

    # Old token rejected; rotated token returns completed non-PII status
    anon = _StagingClient(origin, reviewer_auth)
    st, _, _ = anon.request(
        "GET",
        f"/v1/public/profiles/{slug}/orders/{order_body['id']}",
        headers={"X-Order-Token": token_1},
    )
    _require(st == 404, f"P11 rotated-out token still worked: {st}")
    st, _, raw = anon.request(
        "GET",
        f"/v1/public/profiles/{slug}/orders/{order_body['id']}",
        headers={"X-Order-Token": token_2},
    )
    _require(
        st == 200 and json.loads(raw)["status"] == "completed",
        f"P11 status check failed: {st} {raw[:200]!r}",
    )

    st, _, raw = customer.request(
        "POST",
        f"/v1/public/profiles/{slug}/orders/{order_body['id']}/recover",
        raw_body=b"",
        headers={"X-CSRFToken": customer.csrf()},
    )
    _require(st == 200, f"P11 explicit account recovery failed: {st} {raw[:200]!r}")
    token_3 = json.loads(raw)["public_status_token"]
    _require(token_3 != token_2, "P11 explicit recovery did not rotate token")
    print("Live staging P11 menu-to-order + account recovery workflow passed.", flush=True)

    # --- P12: Legal case, 5 MiB boundary upload, revocation, container recreation ---
    st, _, raw = owner.request(
        "POST",
        "/v1/cases",
        json_body={"title": "Staging Arbitration Matter", "case_type": "arbitration"},
        headers=owner_headers({"Idempotency-Key": f"stg-case-{uuid4().hex}"}),
    )
    _require(st == 201, f"P12 case create failed: {st} {raw[:200]!r}")
    case_id = json.loads(raw)["id"]

    # Just below 5 MiB limit (5,242,879 bytes) must succeed through Nginx + AES-GCM storage
    limit = 5 * 1024 * 1024
    pdf_payload = b"%PDF-1.4\n" + (b"Q" * (limit - 1 - 9))
    expected_sha = hashlib.sha256(pdf_payload).hexdigest()
    mp_body, mp_ct = _multipart_upload(
        {"title": "Boundary Filing", "visibility": "restricted"},
        "filing.pdf",
        "application/pdf",
        pdf_payload,
    )
    st, _, raw = owner.request(
        "POST",
        f"/v1/cases/{case_id}/documents",
        raw_body=mp_body,
        headers=owner_headers({"Content-Type": mp_ct, "Idempotency-Key": f"stg-doc-{uuid4().hex}"}),
        timeout=60,
    )
    _require(st == 201, f"P12 5MiB-1 upload failed: {st} {raw[:200]!r}")
    doc = json.loads(raw)
    _require(doc["sha256_digest"] == expected_sha, "P12 uploaded digest mismatch")

    # Above 5 MiB limit (5,242,881 bytes) must be rejected cleanly with 413
    oversize_body, oversize_ct = _multipart_upload(
        {"title": "Oversize Filing", "visibility": "restricted"},
        "oversize.pdf",
        "application/pdf",
        b"%PDF-1.4\n" + (b"X" * (limit + 1 - 9)),
    )
    st, _, _ = owner.request(
        "POST",
        f"/v1/cases/{case_id}/documents",
        raw_body=oversize_body,
        headers=owner_headers(
            {"Content-Type": oversize_ct, "Idempotency-Key": f"stg-over-{uuid4().hex}"}
        ),
        timeout=60,
    )
    _require(st == 413, f"P12 oversize upload expected 413, got {st}")

    # Staff without grant is denied; after grant can download; after revoke is denied again
    dl_path = f"/v1/cases/{case_id}/documents/{doc['id']}/download"
    st, _, _ = staff.request("GET", dl_path, headers={"Modora-Workspace": ws_id})
    _require(st == 403, f"P12 ungranted staff expected 403, got {st}")

    st, _, raw = owner.request(
        "POST",
        f"/v1/cases/{case_id}/documents/{doc['id']}/grants",
        json_body={"account_id": staff_account_id, "permission": "read"},
        headers=owner_headers(),
    )
    _require(st == 201, f"P12 grant failed: {st} {raw[:200]!r}")
    grant_id = json.loads(raw)["id"]

    st, _, dl_bytes = staff.request("GET", dl_path, headers={"Modora-Workspace": ws_id}, timeout=60)
    _require(
        st == 200 and hashlib.sha256(dl_bytes).hexdigest() == expected_sha,
        f"P12 granted staff download failed: {st}",
    )

    st, _, _ = owner.request(
        "DELETE",
        f"/v1/cases/{case_id}/documents/{doc['id']}/grants/{grant_id}",
        headers=owner_headers(),
    )
    _require(st == 204, f"P12 revoke failed: {st}")

    st, _, _ = staff.request("GET", dl_path, headers={"Modora-Workspace": ws_id})
    _require(st == 403, f"P12 revoked staff expected 403, got {st}")

    # Recreate web container and verify encrypted 5 MiB-1 document still downloads intact
    recreate = subprocess.run(  # noqa: S603
        [*compose, "up", "-d", "--wait", "--force-recreate", "--no-deps", "web"],
        env=env,
        capture_output=True,
        timeout=180,
        check=False,
    )
    _require(recreate.returncode == 0, "P12 web container recreation failed")

    st, _, dl_after = owner.request("GET", dl_path, headers={"Modora-Workspace": ws_id}, timeout=60)
    _require(
        st == 200 and hashlib.sha256(dl_after).hexdigest() == expected_sha,
        f"P12 download after web container recreation failed: {st}",
    )
    print(
        "Live staging P12 legal case, 5 MiB upload/rejection, revocation, and container-recreation persistence passed.",
        flush=True,
    )
