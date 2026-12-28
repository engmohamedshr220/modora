import { expect, test, type Page } from "@playwright/test";
import type { BillingRecord } from "../src/workspaces/billingApi";
import type {
  MerchantGatewayConfig,
  PaymentAttempt,
  PaymentProviderCatalogEntry,
  RefundRecord,
} from "../src/workspaces/paymentsApi";

const workspace = {
  id: "p1000000-0000-4000-8000-000000000001",
  name: "Nile Clinic",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-27T10:00:00Z",
  updated_at: "2026-12-27T10:00:00Z",
};

const defaultProviders: PaymentProviderCatalogEntry[] = [
  {
    provider: "sandbox",
    verification_status: "sandbox_verified",
    supported_capabilities: [
      "checkout",
      "refund",
      "verify",
      "verify_refund",
      "webhook",
    ],
    enabled: true,
  },
  {
    provider: "xcash",
    verification_status: "unverified_pending_official_docs",
    supported_capabilities: [],
    enabled: false,
  },
  {
    provider: "easy_cash",
    verification_status: "unverified_pending_official_docs",
    supported_capabilities: [],
    enabled: false,
  },
];

const defaultGateway: MerchantGatewayConfig = {
  id: "gw000000-0000-4000-8000-000000000001",
  provider: "sandbox",
  merchant_ref: "merch_demo_01",
  label: "Local Sandbox",
  is_active: true,
  is_default: true,
  has_credentials: true,
  webhook_secret_prefix: "whsec_ab",
  version: 1,
  created_at: "2026-12-27T10:00:00Z",
  updated_at: "2026-12-27T10:00:00Z",
};

function makeRecord(overrides: Partial<BillingRecord> = {}): BillingRecord {
  return {
    id: overrides.id ?? "br000000-0000-4000-8000-000000000001",
    record_type: "invoice",
    invoice_number: null,
    status: "draft",
    currency: "EGP",
    subtotal_minor: 25000,
    tax_minor: 3500,
    discount_minor: 1000,
    total_minor: 27500,
    paid_minor: 0,
    refunded_minor: 0,
    balance_due_minor: 27500,
    customer_id: null,
    branch_id: null,
    department_id: null,
    payable_ref_type: "appointment",
    payable_ref_id: null,
    due_at: "2027-01-15T23:59:59Z",
    issued_at: null,
    voided_at: null,
    version: 1,
    line_items: [
      {
        id: "li-1",
        description: "Consultation",
        quantity: 2,
        unit_amount_minor: 10000,
        line_total_minor: 20000,
        sort_order: 0,
      },
      {
        id: "li-2",
        description: "Lab fee",
        quantity: 1,
        unit_amount_minor: 5000,
        line_total_minor: 5000,
        sort_order: 1,
      },
    ],
    created_at: "2026-12-27T10:00:00Z",
    updated_at: "2026-12-27T10:00:00Z",
    ...overrides,
  };
}

function makeAttempt(overrides: Partial<PaymentAttempt> = {}): PaymentAttempt {
  return {
    id: overrides.id ?? "pa000000-0000-4000-8000-000000000001",
    billing_record_id: "br000000-0000-4000-8000-000000000001",
    gateway_config_id: defaultGateway.id,
    provider: "sandbox",
    merchant_ref: "merch_demo_01",
    internal_reference: "pay_demo_001",
    provider_tx_ref: "sb_tx_001",
    amount_minor: 27500,
    currency: "EGP",
    status: "pending",
    reconciliation_status: "none",
    checkout_url: "https://sandbox.modora.local/checkout/pay_demo_001",
    failure_code: null,
    version: 1,
    initiated_at: "2026-12-27T10:05:00Z",
    settled_at: null,
    failed_at: null,
    created_at: "2026-12-27T10:05:00Z",
    updated_at: "2026-12-27T10:05:00Z",
    ...overrides,
  };
}

type MockOptions = {
  billingEntitled?: boolean;
  paymentsEntitled?: boolean;
  records?: BillingRecord[];
  gateways?: MerchantGatewayConfig[];
  attempts?: PaymentAttempt[];
  refunds?: RefundRecord[];
};

async function mockP10Apis(page: Page, options: MockOptions = {}) {
  const state = {
    billingEntitled: options.billingEntitled ?? true,
    paymentsEntitled: options.paymentsEntitled ?? true,
    records: (options.records ?? []).map((r) => ({ ...r })),
    gateways: (options.gateways ?? [defaultGateway]).map((g) => ({ ...g })),
    attempts: (options.attempts ?? []).map((a) => ({ ...a })),
    refunds: (options.refunds ?? []).map((r) => ({ ...r })),
    seq: 1,
    issueHeaders: [] as Array<{
      key: string | null;
      ifMatch: string | null;
      contentType: string | null;
      body: string | null;
    }>,
    voidHeaders: [] as Array<{
      ifMatch: string | null;
      contentType: string | null;
      body: string | null;
    }>,
    checkoutKeys: [] as Array<string | null>,
    refundKeys: [] as Array<string | null>,
    reconciledIds: [] as string[],
    resolvedIds: [] as Array<{ id: string; ifMatch: string | null }>,
    nextCheckoutError: null as null | { status: number; code: string },
  };

  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const { pathname } = url;
    const method = request.method();

    if (pathname === "/v1/identity/sessions/current") {
      return route.fulfill({
        json: {
          account: { email: "owner@example.com" },
          idle_expires_at: "2099-01-01T00:15:00Z",
          absolute_expires_at: "2099-01-01T08:00:00Z",
          server_time: "2099-01-01T00:00:00Z",
        },
      });
    }
    if (pathname === "/v1/identity/sessions/csrf") {
      return route.fulfill({ json: { csrf_token: "synthetic-csrf" } });
    }
    if (pathname === "/v1/workspaces/owned") {
      return route.fulfill({ json: { workspace } });
    }
    if (pathname === "/v1/workspaces/current") {
      return route.fulfill({
        json: workspace,
        headers: {
          ETag: `"workspace-v1:${workspace.id}:${workspace.updated_at}"`,
        },
      });
    }
    if (pathname === "/v1/workspaces/accessible") {
      return route.fulfill({
        json: { results: [], next: null, previous: null },
      });
    }
    if (pathname === "/v1/workspace_plan_access") {
      return route.fulfill({
        json: {
          workspace_id: workspace.id,
          plan_tier: "pro",
          commercial_status: "active",
          commercial_notice: { en: "", ar: "" },
          version: "v1",
          limit_reached: false,
          upgrade_needed: false,
          modules: [
            {
              module_code: "billing",
              label: { en: "Billing", ar: "الفوترة" },
              is_enabled: state.billingEntitled,
              unit_limit: null,
              current_usage: null,
              remaining_units: null,
              usage_status: state.billingEntitled ? "unlimited" : "disabled",
              limit_reached: false,
              upgrade_needed: false,
            },
            {
              module_code: "payments",
              label: { en: "Payments", ar: "المدفوعات" },
              is_enabled: state.paymentsEntitled,
              unit_limit: null,
              current_usage: null,
              remaining_units: null,
              usage_status: state.paymentsEntitled ? "unlimited" : "disabled",
              limit_reached: false,
              upgrade_needed: false,
            },
          ],
        },
      });
    }

    // Billing endpoints
    if (pathname === "/v1/billing_records" && method === "GET") {
      if (!state.billingEntitled) {
        return route.fulfill({
          status: 403,
          json: { code: "entitlement_required" },
        });
      }
      return route.fulfill({
        json: { results: state.records, next: null, previous: null },
      });
    }
    if (pathname === "/v1/billing_records" && method === "POST") {
      const body = request.postDataJSON() as {
        record_type: BillingRecord["record_type"];
        currency: string;
        tax_minor: number;
        discount_minor: number;
        line_items: Array<{
          description: string;
          quantity: number;
          unit_amount_minor: number;
        }>;
      };
      const items = body.line_items.map((l, idx) => ({
        id: `li-new-${idx}`,
        description: l.description,
        quantity: l.quantity,
        unit_amount_minor: l.unit_amount_minor,
        line_total_minor: l.quantity * l.unit_amount_minor,
        sort_order: idx,
      }));
      const subtotal = items.reduce((s, l) => s + l.line_total_minor, 0);
      const total = subtotal + body.tax_minor - body.discount_minor;
      const created = makeRecord({
        id: `br-created-${state.seq++}`,
        record_type: body.record_type,
        currency: body.currency,
        subtotal_minor: subtotal,
        tax_minor: body.tax_minor,
        discount_minor: body.discount_minor,
        total_minor: total,
        balance_due_minor: total,
        line_items: items,
      });
      state.records.unshift(created);
      return route.fulfill({
        status: 201,
        json: created,
        headers: { ETag: `"${created.version}"` },
      });
    }
    const billingDetail = /^\/v1\/billing_records\/([^/]+)$/.exec(pathname);
    if (billingDetail && method === "GET") {
      const rec = state.records.find((r) => r.id === billingDetail[1]);
      if (!rec)
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      return route.fulfill({
        json: rec,
        headers: { ETag: `"${rec.version}"` },
      });
    }
    const billingIssue = /^\/v1\/billing_records\/([^/]+)\/issue$/.exec(
      pathname,
    );
    if (billingIssue && method === "POST") {
      state.issueHeaders.push({
        key: request.headers()["idempotency-key"] ?? null,
        ifMatch: request.headers()["if-match"] ?? null,
        contentType: request.headers()["content-type"] ?? null,
        body: request.postData(),
      });
      const rec = state.records.find((r) => r.id === billingIssue[1]);
      if (!rec)
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      rec.status = "issued";
      rec.invoice_number = "INV-2026-000001";
      rec.issued_at = "2026-12-27T11:00:00Z";
      rec.version += 1;
      return route.fulfill({
        json: rec,
        headers: { ETag: `"${rec.version}"` },
      });
    }
    const billingVoid = /^\/v1\/billing_records\/([^/]+)\/void$/.exec(pathname);
    if (billingVoid && method === "POST") {
      state.voidHeaders.push({
        ifMatch: request.headers()["if-match"] ?? null,
        contentType: request.headers()["content-type"] ?? null,
        body: request.postData(),
      });
      const rec = state.records.find((r) => r.id === billingVoid[1]);
      if (!rec)
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      rec.status = "void";
      rec.voided_at = "2026-12-27T11:05:00Z";
      rec.version += 1;
      return route.fulfill({
        json: rec,
        headers: { ETag: `"${rec.version}"` },
      });
    }

    // Payments endpoints
    if (pathname === "/v1/payment_gateways" && method === "GET") {
      if (!state.paymentsEntitled) {
        return route.fulfill({
          status: 403,
          json: { code: "entitlement_required" },
        });
      }
      return route.fulfill({
        json: { providers: defaultProviders, items: state.gateways },
      });
    }
    if (pathname === "/v1/payment_gateways" && method === "POST") {
      const body = request.postDataJSON() as {
        provider: MerchantGatewayConfig["provider"];
        merchant_ref: string;
        label: string;
        webhook_secret: string;
        is_default?: boolean;
      };
      const created: MerchantGatewayConfig = {
        id: `gw-new-${state.seq++}`,
        provider: body.provider,
        merchant_ref: body.merchant_ref,
        label: body.label,
        is_active: true,
        is_default: Boolean(body.is_default),
        has_credentials: true,
        webhook_secret_prefix: body.webhook_secret.slice(0, 8),
        version: 1,
        created_at: "2026-12-27T11:10:00Z",
        updated_at: "2026-12-27T11:10:00Z",
      };
      state.gateways.push(created);
      return route.fulfill({ status: 201, json: created });
    }
    if (pathname === "/v1/payments/checkout" && method === "POST") {
      if (state.nextCheckoutError) {
        const err = state.nextCheckoutError;
        state.nextCheckoutError = null;
        return route.fulfill({ status: err.status, json: { code: err.code } });
      }
      state.checkoutKeys.push(request.headers()["idempotency-key"] ?? null);
      const body = request.postDataJSON() as {
        billing_record_id: string;
        amount_minor?: number;
      };
      const attempt = makeAttempt({
        id: `pa-new-${state.seq++}`,
        billing_record_id: body.billing_record_id,
        internal_reference: `pay_checkout_${state.seq}`,
        amount_minor: body.amount_minor ?? 27500,
        checkout_url: `https://sandbox.modora.local/checkout/pay_checkout_${state.seq}`,
      });
      state.attempts.unshift(attempt);
      return route.fulfill({
        status: 201,
        json: attempt,
        headers: { ETag: `"${attempt.version}"` },
      });
    }
    if (pathname === "/v1/payments/attempts" && method === "GET") {
      if (!state.paymentsEntitled) {
        return route.fulfill({
          status: 403,
          json: { code: "entitlement_required" },
        });
      }
      return route.fulfill({
        json: { results: state.attempts, next: null, previous: null },
      });
    }
    const reconcileMatch =
      /^\/v1\/payments\/attempts\/([^/]+)\/reconcile$/.exec(pathname);
    if (reconcileMatch && method === "POST") {
      state.reconciledIds.push(reconcileMatch[1]);
      const attempt = state.attempts.find((a) => a.id === reconcileMatch[1]);
      if (!attempt)
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      attempt.status = "succeeded";
      attempt.settled_at = "2026-12-27T11:20:00Z";
      attempt.version += 1;
      return route.fulfill({ json: attempt });
    }
    const resolveMatch =
      /^\/v1\/payments\/attempts\/([^/]+)\/resolve_reconciliation$/.exec(
        pathname,
      );
    if (resolveMatch && method === "POST") {
      state.resolvedIds.push({
        id: resolveMatch[1],
        ifMatch: request.headers()["if-match"] ?? null,
      });
      const attempt = state.attempts.find((a) => a.id === resolveMatch[1]);
      if (!attempt)
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      attempt.reconciliation_status = "resolved";
      attempt.version += 1;
      return route.fulfill({ json: attempt });
    }
    const refundCreateMatch =
      /^\/v1\/payments\/attempts\/([^/]+)\/refunds$/.exec(pathname);
    if (refundCreateMatch && method === "POST") {
      state.refundKeys.push(request.headers()["idempotency-key"] ?? null);
      const body = request.postDataJSON() as {
        amount_minor?: number;
        reason_code: RefundRecord["reason_code"];
      };
      const attempt = state.attempts.find((a) => a.id === refundCreateMatch[1]);
      if (!attempt)
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      const created: RefundRecord = {
        id: `ref-new-${state.seq++}`,
        payment_attempt_id: attempt.id,
        billing_record_id: attempt.billing_record_id,
        provider: attempt.provider,
        merchant_ref: attempt.merchant_ref,
        internal_reference: `ref_sb_${state.seq}`,
        provider_refund_ref: `sb_ref_${state.seq}`,
        amount_minor: body.amount_minor ?? attempt.amount_minor,
        currency: attempt.currency,
        reason_code: body.reason_code,
        status: "succeeded",
        failure_code: null,
        created_at: "2026-12-27T11:25:00Z",
        settled_at: "2026-12-27T11:25:00Z",
        failed_at: null,
        updated_at: "2026-12-27T11:25:00Z",
      };
      state.refunds.unshift(created);
      return route.fulfill({ status: 201, json: created });
    }
    const refundReconcile =
      /^\/v1\/payments\/refunds\/([^/]+)\/reconcile$/.exec(pathname);
    if (refundReconcile && method === "POST") {
      expect(request.headers()["x-csrftoken"]).toBe("synthetic-csrf");
      const refund = state.refunds.find(
        (item) => item.id === refundReconcile[1],
      );
      if (!refund) {
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      }
      refund.status = "succeeded";
      refund.provider_refund_ref = "sb-ref-verified";
      return route.fulfill({ json: refund });
    }
    if (pathname === "/v1/payments/refunds" && method === "GET") {
      if (!state.paymentsEntitled) {
        return route.fulfill({
          status: 403,
          json: { code: "entitlement_required" },
        });
      }
      const attemptId = url.searchParams.get("payment_attempt_id");
      const rows = attemptId
        ? state.refunds.filter((r) => r.payment_attempt_id === attemptId)
        : state.refunds;
      return route.fulfill({
        json: { results: rows, next: null, previous: null },
      });
    }

    // Default empty responses for sibling workspace sections
    if (pathname === "/v1/api_credentials") {
      return route.fulfill({
        json: { results: [], next: null, previous: null },
      });
    }
    if (pathname === "/v1/webhook_endpoints") {
      return route.fulfill({
        json: { results: [], next: null, previous: null },
      });
    }
    return route.fulfill({ json: { results: [], next: null, previous: null } });
  });

  return state;
}

async function assertNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(1);
}

test("create, issue, start checkout, and void billing record in EN", async ({
  page,
}) => {
  const state = await mockP10Apis(page, { records: [] });
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/account/workspace");

  const billing = page.locator(".workspace-billing");
  await expect(billing).toBeVisible();
  await billing.getByLabel("Description").fill("Consultation");
  await billing.getByLabel("Qty").fill("2");
  await billing.getByLabel("Unit amount").fill("100.50");
  await billing.getByLabel("Tax").fill("15.00");
  await billing.getByLabel("Discount").fill("5.00");
  await expect(billing).toContainText("211.00 EGP");
  await billing.getByRole("button", { name: "Save draft" }).click();

  await expect(billing.getByText("Draft billing record saved.")).toBeVisible();
  await billing.getByRole("button", { name: "Issue invoice" }).click();
  await expect(billing.getByText("INV-2026-000001").first()).toBeVisible();
  expect(state.issueHeaders[0]?.key).toBeTruthy();
  expect(state.issueHeaders[0]?.ifMatch).toBe('"1"');
  expect(state.issueHeaders[0]?.contentType).toBeNull();
  expect(state.issueHeaders[0]?.body).toBeNull();

  // Start checkout pushes billingRecordId into WorkspacePayments
  await billing.getByRole("button", { name: "Start checkout" }).first().click();
  const payments = page.locator(".workspace-payments");
  await expect(payments.getByLabel("Billing record ID")).toHaveValue(
    state.records[0].id,
  );
  await payments.getByRole("button", { name: "Initiate checkout" }).click();
  await expect(payments.getByText(/Checkout initiated:/)).toBeVisible();
  expect(state.checkoutKeys[0]).toBeTruthy();

  // Void via native <dialog>
  await billing.getByRole("button", { name: "Void record" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Confirm void" }).click();
  await expect(billing.getByText("Billing record voided.")).toBeVisible();
  expect(state.voidHeaders[0]?.ifMatch).toBe('"2"');
  expect(state.voidHeaders[0]?.contentType).toBeNull();
  expect(state.voidHeaders[0]?.body).toBeNull();
  await assertNoHorizontalOverflow(page);
});

test("shows honest unverified badges, hides saved secrets, reconciles unknown, resolves late payment, and partial refund", async ({
  page,
}) => {
  const unknownAttempt = makeAttempt({
    id: "pa-unknown",
    internal_reference: "pay_unknown_01",
    status: "unknown",
  });
  const lateAttempt = makeAttempt({
    id: "pa-late",
    internal_reference: "pay_late_01",
    status: "succeeded",
    reconciliation_status: "late_payment_review_required",
  });
  const settledAttempt = makeAttempt({
    id: "pa-settled",
    internal_reference: "pay_settled_01",
    status: "succeeded",
    amount_minor: 20000,
  });
  const state = await mockP10Apis(page, {
    attempts: [unknownAttempt, lateAttempt, settledAttempt],
  });

  await page.goto("/account/workspace");
  const payments = page.locator(".workspace-payments");
  await expect(payments).toBeVisible();

  // Provider honesty check (badges in provider catalog list)
  await expect(
    payments.locator('[data-verification="sandbox_verified"]'),
  ).toHaveText("Sandbox verified");
  await expect(
    payments.locator('[data-verification="unverified_pending_official_docs"]'),
  ).toHaveCount(2);

  // Secret non-disclosure on gateway creation
  await payments.getByLabel("Configuration label").fill("Backup Sandbox");
  await payments.getByLabel("Merchant reference").fill("merch_backup_02");
  await payments.getByLabel(/API key/).fill("super_secret_api_key_999");
  await payments
    .getByLabel(/Webhook secret/)
    .fill("whsec_super_secret_value_999");
  await payments.getByRole("button", { name: "Save gateway config" }).click();
  await expect(
    payments.getByText("Gateway configuration saved securely."),
  ).toBeVisible();
  await expect(page.locator("body")).not.toContainText(
    "super_secret_api_key_999",
  );
  await expect(page.locator("body")).not.toContainText(
    "whsec_super_secret_value_999",
  );
  await expect(payments.getByText("whsec_su")).toBeVisible();

  // Reconcile unknown payment
  await payments.getByRole("button", { name: "Reconcile" }).click();
  await expect(payments.getByText("Payment attempt reconciled.")).toBeVisible();
  expect(state.reconciledIds).toContain("pa-unknown");

  // Late payment review banner & resolution
  await expect(
    payments.locator('[data-reconciliation="late_payment_review_required"]'),
  ).toHaveText("Late payment — manual review required");
  await payments.getByRole("button", { name: "Mark resolved" }).click();
  await expect(
    payments.getByText("Reconciliation flag marked resolved."),
  ).toBeVisible();
  expect(state.resolvedIds[0]?.id).toBe("pa-late");

  // Partial refund via <dialog> on pa-settled (200.00 EGP)
  const settledCard = payments.locator(".payments-card", {
    hasText: "pay_settled_01",
  });
  await settledCard.getByRole("button", { name: "Refund" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("200.00 EGP");
  await dialog.getByLabel(/Refund amount/).fill("75.00");
  await dialog.getByRole("button", { name: "Confirm refund" }).click();
  await expect(payments.getByText("Refund recorded.")).toBeVisible();
  expect(state.refundKeys[0]).toBeTruthy();
  await expect(payments).toContainText("75.00 EGP");
});

test("Arabic RTL layout at 320px and 1280px has zero horizontal overflow", async ({
  page,
}) => {
  await mockP10Apis(page, {
    records: [makeRecord({ status: "issued", invoice_number: "INV-2026-1" })],
    attempts: [
      makeAttempt({
        status: "succeeded",
        reconciliation_status: "late_payment_review_required",
      }),
    ],
  });

  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto("/account/workspace");
  await page.getByRole("button", { name: "العربية" }).click();

  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(
    page.getByRole("heading", { name: "الفوترة والفواتير" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "المدفوعات وبوابات الدفع" }),
  ).toBeVisible();
  await expect(
    page
      .locator('[data-verification="unverified_pending_official_docs"]')
      .first(),
  ).toHaveText("غير موثّق — بانتظار الوثائق الرسمية للمزود");
  await expect(
    page.locator('[data-reconciliation="late_payment_review_required"]'),
  ).toHaveText("دفعة متأخرة — تتطلب مراجعة يدوية");
  await assertNoHorizontalOverflow(page);

  await page.setViewportSize({ width: 1280, height: 900 });
  await assertNoHorizontalOverflow(page);
});

test("entitlement-disabled state and new scopes/webhook topics", async ({
  page,
}) => {
  await mockP10Apis(page, {
    billingEntitled: false,
    paymentsEntitled: false,
  });

  await page.goto("/account/workspace");
  await expect(
    page.getByText(/The Billing module is not enabled/),
  ).toBeVisible();
  await expect(
    page.getByText(/The Payments module is not enabled/),
  ).toBeVisible();

  await expect(
    page.getByLabel("Read billing records and invoices"),
  ).toBeVisible();
  await expect(page.getByLabel("Issue payment refunds")).toBeVisible();
  await expect(
    page.getByRole("checkbox", { name: "Billing record issued" }),
  ).toBeVisible();
  await expect(
    page.getByRole("checkbox", { name: "Payment refunded" }),
  ).toBeVisible();
});

test("sandbox_gateway_disabled 403 and checkout 404 show inline errors without wiping workspace, and unknown refunds reserve quota", async ({
  page,
}) => {
  const settledAttempt = makeAttempt({
    id: "pa-settled-unknown-ref",
    internal_reference: "pay_settled_u",
    status: "succeeded",
    amount_minor: 20000,
  });
  const unknownRefund: RefundRecord = {
    id: "ref-unknown-1",
    payment_attempt_id: settledAttempt.id,
    billing_record_id: settledAttempt.billing_record_id,
    provider: "sandbox",
    merchant_ref: "merch_demo_01",
    internal_reference: "ref_unknown_1",
    provider_refund_ref: null,
    amount_minor: 5000,
    currency: "EGP",
    reason_code: "customer_request",
    status: "unknown",
    failure_code: null,
    created_at: "2026-12-27T11:25:00Z",
    settled_at: null,
    failed_at: null,
    updated_at: "2026-12-27T11:25:00Z",
  };
  const state = await mockP10Apis(page, {
    attempts: [settledAttempt],
    refunds: [unknownRefund],
  });

  await page.goto("/account/workspace");
  const payments = page.locator(".workspace-payments");
  await expect(payments).toBeVisible();

  // Unknown refund badge renders in EN and reserves 50.00 EGP (leaving 150.00 EGP)
  await expect(payments.getByText("Unknown").last()).toBeVisible();
  await payments.getByRole("button", { name: "Refund" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("150.00 EGP");
  await dialog.getByRole("button", { name: "Cancel" }).click();

  const refundCard = payments
    .getByRole("listitem")
    .filter({ hasText: "ref_unknown_1" });
  await refundCard.getByRole("button", { name: "Reconcile" }).click();
  await expect(refundCard.locator("[data-status]")).toHaveAttribute(
    "data-status",
    "succeeded",
  );
  await expect(
    refundCard.getByRole("button", { name: "Reconcile" }),
  ).toHaveCount(0);

  // 403 sandbox_gateway_disabled shows inline error and keeps workspace mounted
  state.nextCheckoutError = { status: 403, code: "sandbox_gateway_disabled" };
  await payments.getByLabel("Billing record ID").fill("br-missing");
  await payments.getByRole("button", { name: "Initiate checkout" }).click();
  await expect(
    payments.getByText("Sandbox gateway is disabled in this environment."),
  ).toBeVisible();
  await expect(payments).toBeVisible();

  // 404 on checkout mutation shows inline error and keeps workspace mounted
  state.nextCheckoutError = { status: 404, code: "not_found" };
  await payments.getByRole("button", { name: "Initiate checkout" }).click();
  await expect(
    payments.getByText("Could not complete the payments request."),
  ).toBeVisible();
  await expect(payments).toBeVisible();
});
