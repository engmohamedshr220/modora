import { expect, test, type Page } from "@playwright/test";

const workspaceId = "11111111-1111-4111-8111-111111111111";
const appointmentId = "22222222-2222-4222-8222-222222222222";
const serviceId = "33333333-3333-4333-8333-333333333333";
const providerId = "44444444-4444-4444-8444-444444444444";
const locationId = "55555555-5555-4555-8555-555555555555";
const newStart = "2030-10-27T02:00:00Z";
const managementCode = "a".repeat(64);

const workspace = {
  id: workspaceId,
  name: "Cairo Clinic",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-23T10:00:00Z",
  updated_at: "2026-12-23T10:00:00Z",
};

const pendingAppointment = {
  id: appointmentId,
  service_id: serviceId,
  provider_id: providerId,
  location_id: locationId,
  customer_id: null,
  starts_at: "2030-10-27T01:00:00Z",
  ends_at: "2030-10-27T01:30:00Z",
  time_zone: "Africa/Cairo",
  status: "requested",
  approval_expires_at: "2030-10-27T00:30:00Z",
  source: "public",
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
  await page.route("**/v1/appointment_availability**", (route) =>
    route.fulfill({
      json: {
        service_id: serviceId,
        provider_id: providerId,
        location_id: locationId,
        date: "2030-10-27",
        time_zone: "Africa/Cairo",
        duration_minutes: 30,
        slots: [
          {
            starts_at: newStart,
            ends_at: "2030-10-27T02:30:00Z",
            local_starts_at: "2030-10-27T04:00:00+02:00",
            local_ends_at: "2030-10-27T04:30:00+02:00",
          },
        ],
      },
    }),
  );
  await page.route("**/v1/**", (route) => {
    const url = route.request().url();
    if (
      url.includes("/v1/identity/sessions/") ||
      url.includes("/v1/workspaces/owned") ||
      url.includes("/v1/workspaces/current") ||
      url.includes("/v1/appointment_availability") ||
      url.includes("/v1/appointments")
    ) {
      return route.fallback();
    }
    return route.fulfill({
      json: { next: null, previous: null, results: [] },
    });
  });
}

test("reschedules an appointment from the dashboard and keeps original on conflict", async ({
  page,
}) => {
  await mockDashboard(page);
  let attempts = 0;
  await page.route("**/v1/appointments**", (route) => {
    const req = route.request();
    if (req.method() === "GET") {
      return route.fulfill({
        json: { next: null, previous: null, results: [pendingAppointment] },
      });
    }
    attempts += 1;
    if (attempts === 1) {
      return route.fulfill({
        status: 409,
        json: { code: "booking_conflict" },
      });
    }
    return route.fulfill({
      status: 200,
      headers: { ETag: '"v2"' },
      json: {
        ...pendingAppointment,
        starts_at: newStart,
        ends_at: "2030-10-27T02:30:00Z",
        version: 2,
      },
    });
  });

  await page.goto("/account/workspace");
  await page
    .getByTestId(`appointment-reschedule-open-${appointmentId}`)
    .click();
  await page
    .getByTestId(`appointment-reschedule-check-${appointmentId}`)
    .click();
  await page
    .getByTestId(`appointment-reschedule-slot-${appointmentId}-0`)
    .click();
  await page
    .getByTestId(`appointment-reschedule-submit-${appointmentId}`)
    .click();
  await expect(
    page.getByText("That time is unavailable. Your original time was kept."),
  ).toBeVisible();
  await page
    .getByTestId(`appointment-reschedule-submit-${appointmentId}`)
    .click();
  await expect(
    page.getByTestId(`appointment-reschedule-panel-${appointmentId}`),
  ).toHaveCount(0);
  expect(attempts).toBe(2);
});

test("reschedules a public guest booking in Arabic RTL without storing the management code", async ({
  page,
}) => {
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  await page.setViewportSize({ width: 320, height: 800 });
  const keys: string[] = [];
  let postCount = 0;

  await page.route("**/v1/public/profiles/clinic", (route) =>
    route.fulfill({
      json: {
        profile: {
          id: "profile-1",
          slug: "clinic",
          display_name: { en: "Cairo Clinic", ar: "عيادة القاهرة" },
          headline: { en: "Appointments", ar: "المواعيد" },
          bio: { en: "Care", ar: "الرعاية" },
          status: "published",
          published_at: "2029-01-01T00:00:00Z",
          updated_at: "2029-01-01T00:00:00Z",
        },
        locations: [
          {
            id: locationId,
            name: { en: "Clinic", ar: "العيادة" },
            kind: "physical",
            time_zone: "Africa/Cairo",
            address: null,
            meeting_instructions: null,
          },
        ],
        services: [
          {
            id: serviceId,
            name: { en: "Consultation", ar: "استشارة" },
            description: { en: "", ar: "" },
            booking_model: "appointment",
            duration_minutes: 30,
            price_amount: "0.00",
            currency: "EGP",
          },
        ],
        providers: [
          {
            id: providerId,
            display_name: { en: "Dr. Ahmed", ar: "د. أحمد" },
            assignments: [{ service_id: serviceId, location_id: locationId }],
          },
        ],
      },
    }),
  );
  await page.route(
    "**/v1/public/profiles/clinic/appointment_booking",
    (route) =>
      route.fulfill({
        json: { allow_guest_booking: true, approval_required: false },
      }),
  );
  await page.route(
    "**/v1/public/profiles/clinic/appointment_availability**",
    (route) =>
      route.fulfill({
        json: {
          service_id: serviceId,
          provider_id: providerId,
          location_id: locationId,
          date: "2030-10-27",
          time_zone: "Africa/Cairo",
          duration_minutes: 30,
          slots: [
            {
              starts_at: newStart,
              ends_at: "2030-10-27T02:30:00Z",
              local_starts_at: "2030-10-27T04:00:00+02:00",
              local_ends_at: "2030-10-27T04:30:00+02:00",
            },
          ],
        },
      }),
  );
  await page.route("**/v1/identity/sessions/csrf", (route) =>
    route.fulfill({ json: { csrf_token: "synthetic-csrf" } }),
  );
  await page.route("**/v1/identity/sessions/current", (route) =>
    route.fulfill({ status: 401, json: { code: "authentication_required" } }),
  );
  await page.route(
    `**/v1/public/profiles/clinic/appointments/${appointmentId}/reschedule`,
    async (route) => {
      keys.push(route.request().headers()["idempotency-key"] ?? "");
      postCount += 1;
      if (postCount === 1) {
        return route.fulfill({
          status: 503,
          json: { code: "service_unavailable" },
        });
      }
      return route.fulfill({
        status: 200,
        json: {
          id: appointmentId,
          service_id: serviceId,
          provider_id: providerId,
          location_id: locationId,
          starts_at: newStart,
          ends_at: "2030-10-27T02:30:00Z",
          time_zone: "Africa/Cairo",
          status: "confirmed",
          approval_expires_at: null,
          version: 2,
        },
      });
    },
  );

  await page.goto("/p/clinic");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await page
    .getByTestId("public-reschedule-details")
    .locator("summary")
    .click();
  await page.getByTestId("public-reschedule-reference").fill(appointmentId);
  await page.getByTestId("public-reschedule-code").fill(managementCode);
  await page
    .getByTestId("public-reschedule-offering")
    .selectOption(`${serviceId}/${providerId}/${locationId}`);
  await page.getByTestId("public-reschedule-date").fill("2030-10-27");
  await page.getByTestId("public-reschedule-check").click();
  await page.getByTestId("public-reschedule-slot-0").click();
  await page.getByTestId("public-reschedule-submit").click();
  await expect(page.getByRole("alert")).toContainText(
    "تعذرت إعادة جدولة هذا الحجز",
  );
  await page.getByTestId("public-reschedule-submit").click();
  await expect(page.getByTestId("public-reschedule-success")).toContainText(
    "تمت إعادة جدولة الحجز.",
  );
  expect(keys).toHaveLength(2);
  expect(keys[1]).toBe(keys[0]);
  expect(page.url()).not.toContain(managementCode);
  const stored = await page.evaluate(() => ({
    local: JSON.stringify(localStorage),
    session: JSON.stringify(sessionStorage),
  }));
  expect(stored.local).not.toContain(managementCode);
  expect(stored.session).not.toContain(managementCode);
});
