import { expect, test, type Page } from "@playwright/test";

const workspaceId = "11111111-1111-4111-8111-111111111111";
const appointmentId = "22222222-2222-4222-8222-222222222222";
const serviceId = "33333333-3333-4333-8333-333333333333";
const providerId = "44444444-4444-4444-8444-444444444444";
const locationId = "55555555-5555-4555-8555-555555555555";

const pendingAppointment = {
  id: appointmentId,
  service_id: serviceId,
  provider_id: providerId,
  location_id: locationId,
  customer_id: null,
  starts_at: "2030-01-10T08:00:00Z",
  ends_at: "2030-01-10T08:30:00Z",
  time_zone: "Africa/Cairo",
  status: "requested",
  approval_expires_at: "2030-01-09T12:45:00Z",
  source: "public",
  version: 1,
  created_at: "2030-01-09T12:00:00Z",
  updated_at: "2030-01-09T12:00:00Z",
};

const workspace = {
  id: workspaceId,
  name: "Cairo Clinic",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-23T10:00:00Z",
  updated_at: "2026-12-23T10:00:00Z",
};

async function mockWorkspaceShell(page: Page) {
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
    route.fulfill({ json: { workspace } }),
  );
  await page.route("**/v1/workspaces/current", (route) =>
    route.fulfill({
      json: workspace,
      headers: {
        ETag: `"workspace-v1:${workspace.id}:${workspace.updated_at}"`,
      },
    }),
  );
  await page.route("**/v1/**", (route) => {
    const url = route.request().url();
    if (
      url.includes("/v1/identity/sessions/") ||
      url.includes("/v1/workspaces/owned") ||
      url.includes("/v1/workspaces/current") ||
      url.includes("/v1/appointments")
    ) {
      return route.fallback();
    }
    return route.fulfill({
      json: { next: null, previous: null, results: [] },
    });
  });
}

test("confirms a pending appointment request in English", async ({ page }) => {
  await mockWorkspaceShell(page);
  let calls = 0;
  let confirmKey = "";
  await page.route("**/v1/appointments**", (route) => {
    const req = route.request();
    if (req.method() === "GET") {
      calls += 1;
      return route.fulfill({
        json: {
          next: null,
          previous: null,
          results: calls === 1 ? [pendingAppointment] : [],
        },
      });
    }
    confirmKey = req.headers()["idempotency-key"] ?? "";
    expect(req.headers()["x-csrftoken"]).toBe("synthetic-csrf");
    return route.fulfill({
      status: 200,
      headers: { ETag: '"v2"' },
      json: {
        ...pendingAppointment,
        status: "confirmed",
        version: 2,
      },
    });
  });
  await page.goto("/account/workspace");
  await expect(
    page.getByTestId(`appointment-request-${appointmentId}`),
  ).toBeVisible();
  await page.getByTestId(`appointment-confirm-${appointmentId}`).click();
  await expect(page.getByText("Appointment request confirmed.")).toBeVisible();
  await expect(
    page.getByText("No pending appointment requests."),
  ).toBeVisible();
  expect(confirmKey).toMatch(/^[0-9a-f-]{36}$/);
});

test("declines a pending request in Arabic RTL at 320px", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  await page.setViewportSize({ width: 320, height: 800 });
  await mockWorkspaceShell(page);
  let calls = 0;
  await page.route("**/v1/appointments**", (route) => {
    const req = route.request();
    if (req.method() === "GET") {
      calls += 1;
      return route.fulfill({
        json: {
          next: null,
          previous: null,
          results: calls === 1 ? [pendingAppointment] : [],
        },
      });
    }
    return route.fulfill({
      status: 200,
      headers: { ETag: '"v2"' },
      json: {
        ...pendingAppointment,
        status: "declined",
        version: 2,
      },
    });
  });
  await page.goto("/account/workspace");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await page.getByTestId(`appointment-decline-${appointmentId}`).click();
  await expect(page.getByText("تم رفض طلب الموعد.")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );
});

test("retries with the same Idempotency-Key after transient 503 failure", async ({
  page,
}) => {
  await mockWorkspaceShell(page);
  const keys: string[] = [];
  let postCount = 0;
  let getCount = 0;
  await page.route("**/v1/appointments**", (route) => {
    const req = route.request();
    if (req.method() === "GET") {
      getCount += 1;
      return route.fulfill({
        json: {
          next: null,
          previous: null,
          results: getCount === 1 ? [pendingAppointment] : [],
        },
      });
    }
    keys.push(req.headers()["idempotency-key"] ?? "");
    postCount += 1;
    if (postCount === 1) {
      return route.fulfill({
        status: 503,
        json: { code: "service_unavailable" },
      });
    }
    return route.fulfill({
      status: 200,
      headers: { ETag: '"v2"' },
      json: { ...pendingAppointment, status: "confirmed", version: 2 },
    });
  });
  await page.goto("/account/workspace");
  await page.getByTestId(`appointment-confirm-${appointmentId}`).click();
  await expect(
    page.getByText("Could not complete the request. Please try again."),
  ).toBeVisible();
  await page.getByTestId(`appointment-confirm-${appointmentId}`).click();
  await expect(page.getByText("Appointment request confirmed.")).toBeVisible();
  expect(keys).toHaveLength(2);
  expect(keys[1]).toBe(keys[0]);
});

test("refreshes list on 409 invalid_state_transition conflict", async ({
  page,
}) => {
  await mockWorkspaceShell(page);
  let getCount = 0;
  await page.route("**/v1/appointments**", (route) => {
    const req = route.request();
    if (req.method() === "GET") {
      getCount += 1;
      return route.fulfill({
        json: {
          next: null,
          previous: null,
          results: getCount === 1 ? [pendingAppointment] : [],
        },
      });
    }
    return route.fulfill({
      status: 409,
      json: { code: "invalid_state_transition" },
    });
  });
  await page.goto("/account/workspace");
  await page.getByTestId(`appointment-confirm-${appointmentId}`).click();
  await expect(
    page.getByText(
      "This request is no longer eligible. The list was refreshed.",
    ),
  ).toBeVisible();
  await expect(
    page.getByText("No pending appointment requests."),
  ).toBeVisible();
});
