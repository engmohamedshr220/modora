import { expect, test, type Page } from "@playwright/test";

const workspaceId = "11111111-1111-4111-8111-111111111111";
const appointmentId = "22222222-2222-4222-8222-222222222222";
const serviceId = "33333333-3333-4333-8333-333333333333";
const providerId = "44444444-4444-4444-8444-444444444444";
const locationId = "55555555-5555-4555-8555-555555555555";

const workspace = {
  id: workspaceId,
  name: "Cairo Clinic",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-23T10:00:00Z",
  updated_at: "2026-12-23T10:00:00Z",
};

const calendarItem = {
  id: appointmentId,
  service_id: serviceId,
  service_name: { en: "Consultation", ar: "استشارة" },
  provider_id: providerId,
  provider_name: { en: "Dr. Ahmed", ar: "د. أحمد" },
  location_id: locationId,
  location_name: { en: "Maadi Branch", ar: "فرع المعادي" },
  customer_id: null,
  customer_name: "Layla Ahmed",
  starts_at: "2030-10-27T08:00:00Z",
  ends_at: "2030-10-27T08:30:00Z",
  local_starts_at: "2030-10-27T10:00:00+02:00",
  local_ends_at: "2030-10-27T10:30:00+02:00",
  time_zone: "Africa/Cairo",
  status: "confirmed",
  approval_expires_at: null,
  source: "dashboard",
  version: 1,
  created_at: "2030-10-26T12:00:00Z",
  updated_at: "2030-10-26T12:00:00Z",
};

async function mockDashboard(page: Page) {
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
      url.includes("/v1/appointment_calendar") ||
      url.includes("/v1/appointments")
    ) {
      return route.fallback();
    }
    return route.fulfill({
      json: { next: null, previous: null, results: [] },
    });
  });
}

test("displays calendar and records check-in and complete transitions in English", async ({
  page,
}) => {
  await mockDashboard(page);
  let status = "confirmed";
  await page.route("**/v1/appointments**", (route) => {
    const req = route.request();
    if (req.method() === "GET") {
      return route.fulfill({
        json: { next: null, previous: null, results: [] },
      });
    }
    if (req.url().endsWith("/check_in")) {
      status = "checked_in";
      return route.fulfill({
        status: 200,
        headers: { ETag: '"v2"' },
        json: { ...calendarItem, status: "checked_in", version: 2 },
      });
    }
    status = "completed";
    return route.fulfill({
      status: 200,
      headers: { ETag: '"v3"' },
      json: { ...calendarItem, status: "completed", version: 3 },
    });
  });
  await page.route("**/v1/appointment_calendar**", (route) =>
    route.fulfill({
      json: {
        next: null,
        previous: null,
        results: [{ ...calendarItem, status }],
      },
    }),
  );

  await page.goto("/account/workspace");
  await page
    .getByTestId("appointment-calendar-details")
    .locator("summary")
    .click();
  await expect(
    page.getByTestId(`calendar-item-${appointmentId}`),
  ).toBeVisible();
  await page.getByTestId(`appointment-check-in-${appointmentId}`).click();
  await expect(page.getByText("Appointment checked in.")).toBeVisible();
  await page.getByTestId(`appointment-complete-${appointmentId}`).click();
  await expect(page.getByText("Appointment completed.")).toBeVisible();
});

test("marks no-show conflict cleanly in Arabic RTL at 320px", async ({
  page,
}) => {
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  await page.setViewportSize({ width: 320, height: 800 });
  await mockDashboard(page);
  await page.route("**/v1/appointments**", (route) => {
    if (route.request().method() === "GET") {
      return route.fulfill({
        json: { next: null, previous: null, results: [] },
      });
    }
    return route.fulfill({
      status: 409,
      json: { code: "invalid_state_transition" },
    });
  });
  await page.route("**/v1/appointment_calendar**", (route) =>
    route.fulfill({
      json: { next: null, previous: null, results: [calendarItem] },
    }),
  );

  await page.goto("/account/workspace");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await page
    .getByTestId("appointment-calendar-details")
    .locator("summary")
    .click();
  await page.getByTestId(`appointment-no-show-${appointmentId}`).click();
  await expect(
    page.getByText("لم يعد هذا الموعد مؤهلاً لهذا الإجراء."),
  ).toBeVisible();
});
