import { expect, test, type Page } from "@playwright/test";

const ids = {
  service: "11111111-1111-4111-8111-111111111111",
  provider: "22222222-2222-4222-8222-222222222222",
  location: "33333333-3333-4333-8333-333333333333",
};
const instant = "2030-10-27T01:00:00Z";
const appointment = {
  id: "44444444-4444-4444-8444-444444444444",
  service_id: ids.service,
  provider_id: ids.provider,
  location_id: ids.location,
  starts_at: instant,
  ends_at: "2030-10-27T01:30:00Z",
  time_zone: "Europe/Berlin",
  status: "confirmed",
  approval_expires_at: null,
  version: 1,
};
const profile = {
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
      id: ids.location,
      name: { en: "Clinic", ar: "العيادة" },
      kind: "physical",
      time_zone: "Europe/Berlin",
      address: null,
      meeting_instructions: null,
    },
  ],
  services: [
    {
      id: ids.service,
      name: { en: "Consultation", ar: "استشارة" },
      description: { en: "", ar: "" },
      booking_model: "appointment",
      duration_minutes: 30,
      price_amount: "0.00",
      currency: "EUR",
    },
  ],
  providers: [
    {
      id: ids.provider,
      display_name: { en: "Dr. Ahmed", ar: "د. أحمد" },
      assignments: [{ service_id: ids.service, location_id: ids.location }],
    },
  ],
};

async function publicFixture(page: Page, accountEmail: string | null = null) {
  const bookings: Array<{ body: Record<string, unknown>; key: string }> = [];
  await page.route("**/v1/public/profiles/clinic", (route) =>
    route.fulfill({ json: profile }),
  );
  await page.route(
    "**/v1/public/profiles/clinic/appointment_booking",
    (route) =>
      route.fulfill({
        json: { allow_guest_booking: true, approval_required: !accountEmail },
      }),
  );
  await page.route(
    "**/v1/public/profiles/clinic/appointment_availability**",
    (route) =>
      route.fulfill({
        json: {
          service_id: ids.service,
          provider_id: ids.provider,
          location_id: ids.location,
          date: new URL(route.request().url()).searchParams.get("date"),
          time_zone: "Europe/Berlin",
          duration_minutes: 30,
          slots: [
            {
              starts_at: instant,
              ends_at: "2030-10-27T01:30:00Z",
              local_starts_at: "2030-10-27T02:00:00+01:00",
              local_ends_at: "2030-10-27T02:30:00+01:00",
            },
          ],
        },
      }),
  );
  await page.route("**/v1/identity/sessions/csrf", (route) =>
    route.fulfill({ json: { csrf_token: "synthetic" } }),
  );
  await page.route("**/v1/identity/sessions/current", (route) =>
    accountEmail
      ? route.fulfill({
          json: {
            account: { email: accountEmail },
            idle_expires_at: "2099-01-01T00:15:00Z",
            absolute_expires_at: "2099-01-01T08:00:00Z",
            server_time: "2099-01-01T00:00:00Z",
          },
        })
      : route.fulfill({
          status: 401,
          json: { code: "authentication_required" },
        }),
  );
  await page.route(
    "**/v1/public/profiles/clinic/appointments",
    async (route) => {
      const body = route.request().postDataJSON() as Record<string, unknown>;
      expect(route.request().headers()["x-csrftoken"]).toBe("synthetic");
      expect(route.request().headers()["idempotency-key"]).toMatch(
        /^[0-9a-f-]{36}$/,
      );
      bookings.push({
        body,
        key: route.request().headers()["idempotency-key"],
      });
      return route.fulfill({
        status: 201,
        json: {
          ...appointment,
          status: accountEmail ? "requested" : "confirmed",
          approval_expires_at: accountEmail ? "2030-10-27T00:30:00Z" : null,
        },
      });
    },
  );
  return bookings;
}

async function selectTime(page: Page) {
  await page.goto("/p/clinic");
  await page
    .getByTestId("public-booking-offering")
    .selectOption(`${ids.service}/${ids.provider}/${ids.location}`);
  await page.getByTestId("public-booking-check").click();
  await page.getByTestId("public-booking-slot-0").click();
}

test("guest books a public time and receives a separate private management code", async ({
  page,
}) => {
  const bookings = await publicFixture(page);
  await selectTime(page);
  await page.getByTestId("public-booking-name").fill("Layla Ahmed");
  await page.getByTestId("public-booking-email").fill("layla@example.test");
  await page.getByTestId("public-booking-submit").click();
  await expect(page.getByTestId("public-booking-receipt")).toContainText(
    "Appointment confirmed.",
  );
  await expect(page.getByTestId("public-booking-code")).toHaveText(
    /^[0-9a-f]{64}$/,
  );
  expect(bookings).toHaveLength(1);
  expect(bookings[0].body).toMatchObject({
    identity: "guest",
    full_name: "Layla Ahmed",
    email: "layla@example.test",
    starts_at: instant,
  });
  expect(bookings[0].body.management_code).toMatch(/^[0-9a-f]{64}$/);
  expect(bookings[0].key).not.toBe(bookings[0].body.management_code);
});

test("signed-in Arabic account receives a pending deadline and responsive RTL form", async ({
  page,
}) => {
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  const bookings = await publicFixture(page, "account@example.test");
  await page.setViewportSize({ width: 320, height: 800 });
  await selectTime(page);
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.getByText("account@example.test")).toBeVisible();
  await page.getByTestId("public-booking-name").fill("ليلى أحمد");
  await page.getByTestId("public-booking-submit").click();
  await expect(page.getByTestId("public-booking-receipt")).toContainText(
    "بانتظار الموافقة",
  );
  expect(bookings[0].body).toMatchObject({
    identity: "account",
    full_name: "ليلى أحمد",
  });
  expect(bookings[0].body).not.toHaveProperty("management_code");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );
});

test("guest disabled prompts a safe profile return sign-in link", async ({
  page,
}) => {
  await publicFixture(page);
  await page.route(
    "**/v1/public/profiles/clinic/appointment_booking",
    (route) =>
      route.fulfill({
        json: { allow_guest_booking: false, approval_required: true },
      }),
  );
  await selectTime(page);
  await expect(page.getByTestId("public-booking-sign-in")).toHaveAttribute(
    "href",
    "/sign-in?next=%2Fp%2Fclinic",
  );
});

test("guest retry reuses the same idempotency key and management code without storing them", async ({
  page,
}) => {
  const attempts: Array<{ body: Record<string, unknown>; key: string }> = [];
  await publicFixture(page);
  let count = 0;
  await page.route(
    "**/v1/public/profiles/clinic/appointments",
    async (route) => {
      const body = route.request().postDataJSON() as Record<string, unknown>;
      const key = route.request().headers()["idempotency-key"];
      attempts.push({ body, key });
      count += 1;
      if (count === 1) {
        return route.fulfill({
          status: 503,
          json: { code: "service_unavailable" },
        });
      }
      return route.fulfill({
        status: 201,
        json: appointment,
      });
    },
  );
  await selectTime(page);
  await page.getByTestId("public-booking-name").fill("Layla Ahmed");
  await page.getByTestId("public-booking-submit").click();
  await expect(page.getByRole("alert")).toContainText(
    "Booking is unavailable right now.",
  );
  await page.getByTestId("public-booking-submit").click();
  await expect(page.getByTestId("public-booking-receipt")).toContainText(
    "Appointment confirmed.",
  );
  expect(attempts).toHaveLength(2);
  expect(attempts[1].key).toBe(attempts[0].key);
  expect(attempts[1].body.management_code).toBe(
    attempts[0].body.management_code,
  );
  const code = String(attempts[0].body.management_code);
  expect(page.url()).not.toContain(code);
  const stored = await page.evaluate(() => ({
    local: JSON.stringify(localStorage),
    session: JSON.stringify(sessionStorage),
  }));
  expect(stored.local).not.toContain(code);
  expect(stored.session).not.toContain(code);
});

test("booking conflict refreshes available times", async ({ page }) => {
  await publicFixture(page);
  let availabilityCalls = 0;
  await page.route(
    "**/v1/public/profiles/clinic/appointment_availability**",
    (route) => {
      availabilityCalls += 1;
      return route.fulfill({
        json: {
          service_id: ids.service,
          provider_id: ids.provider,
          location_id: ids.location,
          date: new URL(route.request().url()).searchParams.get("date"),
          time_zone: "Europe/Berlin",
          duration_minutes: 30,
          slots:
            availabilityCalls === 1
              ? [
                  {
                    starts_at: instant,
                    ends_at: "2030-10-27T01:30:00Z",
                    local_starts_at: "2030-10-27T02:00:00+01:00",
                    local_ends_at: "2030-10-27T02:30:00+01:00",
                  },
                ]
              : [],
        },
      });
    },
  );
  await page.route("**/v1/public/profiles/clinic/appointments", (route) =>
    route.fulfill({
      status: 409,
      json: { code: "booking_conflict" },
    }),
  );
  await selectTime(page);
  await page.getByTestId("public-booking-name").fill("Layla Ahmed");
  await page.getByTestId("public-booking-submit").click();
  await expect(page.getByRole("alert")).toContainText(
    "This time was just booked. Available times were refreshed.",
  );
  await expect(
    page.getByText("No available appointments for this date."),
  ).toBeVisible();
  expect(availabilityCalls).toBe(2);
});
