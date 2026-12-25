import { expect, test, type Page } from "@playwright/test";

const workspaceId = "11111111-1111-4111-8111-111111111111";
const membershipId = "22222222-2222-4222-8222-222222222222";
const entryCreatedId = "33333333-3333-4333-8333-333333333333";
const entryUpdatedId = "44444444-4444-4444-8444-444444444444";

const entries = [
  {
    id: entryUpdatedId,
    action: "workspace.settings_updated",
    actor_membership_id: membershipId,
    occurred_at: "2026-12-25T10:15:00Z",
    request_id: "55555555-5555-4555-8555-555555555555",
    changed_fields: {
      time_zone: "Africa/Cairo",
      owner_email: "[REDACTED]",
    },
  },
  {
    id: entryCreatedId,
    action: "workspace.created",
    actor_membership_id: membershipId,
    occurred_at: "2026-12-25T09:00:00Z",
    request_id: null,
    changed_fields: [],
  },
];

async function mockBase(page: Page) {
  const workspacePayload = {
    workspace: {
      id: workspaceId,
      name: "Cairo Clinic",
      default_locale: "en",
      currency: "EGP",
      time_zone: "Africa/Cairo",
      created_at: "2026-12-25T09:00:00Z",
      updated_at: "2026-12-25T10:15:00Z",
    },
  };
  await page.route("**/v1/**", (route) => {
    const url = route.request().url();
    if (
      url.includes("/v1/identity/sessions/") ||
      url.includes("/v1/workspaces/owned") ||
      url.includes("/v1/workspaces/current") ||
      url.includes("/v1/workspace_audit_entries") ||
      url.includes("/v1/workspace_support_access/") ||
      url.includes("/v1/workspace_plan_access")
    ) {
      return route.fallback();
    }
    return route.fulfill({
      status: 200,
      json: { next: null, previous: null, results: [] },
    });
  });
  await page.route("**/v1/identity/sessions/csrf", (route) =>
    route.fulfill({ json: { csrf_token: "synthetic-csrf" } }),
  );
  await page.route("**/v1/identity/sessions/current", (route) =>
    route.fulfill({
      json: {
        account: { email: "owner@example.test" },
        idle_expires_at: "2099-01-01T00:15:00Z",
        absolute_expires_at: "2099-01-01T08:00:00Z",
        server_time: "2099-01-01T00:00:00Z",
      },
    }),
  );
  await page.route("**/v1/workspaces/owned", (route) =>
    route.fulfill({ json: workspacePayload }),
  );
  await page.route("**/v1/workspaces/current", (route) =>
    route.fulfill({
      headers: { ETag: '"v1"' },
      json: workspacePayload.workspace,
    }),
  );
  await page.route("**/v1/workspace_plan_access", (route) =>
    route.fulfill({
      status: 404,
      json: { code: "not_found" },
    }),
  );
}

test("renders redacted audit entries and filters by action in EN LTR", async ({
  page,
}) => {
  await mockBase(page);
  await page.route("**/v1/workspace_audit_entries**", (route) => {
    const url = new URL(route.request().url());
    const action = url.searchParams.get("action");
    const filtered = action
      ? entries.filter((entry) => entry.action === action)
      : entries;
    return route.fulfill({
      json: {
        results: filtered,
        next_cursor: null,
        has_more: false,
        limit: 25,
      },
    });
  });

  await page.goto("/account/workspace");
  await expect(page.getByTestId("workspace-support-access")).toHaveAttribute(
    "dir",
    "ltr",
  );
  await expect(page.getByTestId(`audit-entry-${entryUpdatedId}`)).toContainText(
    "[REDACTED]",
  );
  await expect(page.getByTestId(`audit-entry-${entryCreatedId}`)).toBeVisible();

  await page
    .getByTestId("audit-action-filter")
    .selectOption("workspace.settings_updated");
  await expect(page.getByTestId(`audit-entry-${entryUpdatedId}`)).toBeVisible();
  await expect(page.getByTestId(`audit-entry-${entryCreatedId}`)).toHaveCount(
    0,
  );
});

test("renders audit history in Arabic RTL", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  await mockBase(page);
  await page.route("**/v1/workspace_audit_entries**", (route) =>
    route.fulfill({
      json: {
        results: entries,
        next_cursor: null,
        has_more: false,
        limit: 25,
      },
    }),
  );

  await page.goto("/account/workspace");
  await expect(page.getByTestId("workspace-support-access")).toHaveAttribute(
    "dir",
    "rtl",
  );
  await expect(page.getByTestId(`audit-entry-${entryUpdatedId}`)).toContainText(
    "تحديث الإعدادات",
  );
});

test("shows unauthorized alert when access is denied (403)", async ({
  page,
}) => {
  await mockBase(page);
  await page.route("**/v1/workspace_audit_entries**", (route) =>
    route.fulfill({
      status: 403,
      contentType: "application/problem+json",
      json: {
        type: "/errors/permission_denied",
        title: "This request is not permitted.",
        status: 403,
        code: "permission_denied",
        detail: "This request is not permitted.",
        request_id: "66666666-6666-4666-8666-666666666666",
        errors: [],
      },
    }),
  );

  await page.goto("/account/workspace");
  await expect(page.getByTestId("audit-unauthorized")).toBeVisible();
  await expect(page.getByTestId("support-inspect-form")).toHaveCount(0);
});
