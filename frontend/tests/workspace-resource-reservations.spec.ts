import { expect, test, type Page } from "@playwright/test";

const workspace = {
  id: "b1000000-0000-4000-8000-000000000001",
  name: "Cairo Sports Club",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-26T10:00:00Z",
  updated_at: "2026-12-26T10:00:00Z",
};

const locationId = "b2000000-0000-4000-8000-000000000001";
const serviceId = "b3000000-0000-4000-8000-000000000001";
const providerId = "b4000000-0000-4000-8000-000000000001";
const customerId = "b5000000-0000-4000-8000-000000000001";
const pitch1Id = "b6000000-0000-4000-8000-000000000001";
const pitch2Id = "b6000000-0000-4000-8000-000000000002";
const kitAId = "b6000000-0000-4000-8000-000000000003";
const appointmentId = "b7000000-0000-4000-8000-000000000001";

const resources = [
  {
    id: pitch1Id,
    workspace_id: workspace.id,
    location_id: locationId,
    name: { en: "Pitch 1", ar: "ملعب 1" },
    code: "pitch-1",
    resource_type: "court",
    description: {},
    status: "active",
    branch_id: null,
    department_id: null,
    version: 1,
    created_at: workspace.created_at,
    updated_at: workspace.updated_at,
  },
  {
    id: pitch2Id,
    workspace_id: workspace.id,
    location_id: locationId,
    name: { en: "Pitch 2", ar: "ملعب 2" },
    code: "pitch-2",
    resource_type: "court",
    description: {},
    status: "active",
    branch_id: null,
    department_id: null,
    version: 1,
    created_at: workspace.created_at,
    updated_at: workspace.updated_at,
  },
  {
    id: kitAId,
    workspace_id: workspace.id,
    location_id: locationId,
    name: { en: "Match Kit A", ar: "طقم مباراة أ" },
    code: "kit-a",
    resource_type: "equipment",
    description: {},
    status: "active",
    branch_id: null,
    department_id: null,
    version: 1,
    created_at: workspace.created_at,
    updated_at: workspace.updated_at,
  },
];

const slot1 = {
  starts_at: "2027-01-10T16:00:00Z",
  ends_at: "2027-01-10T17:00:00Z",
  local_starts_at: "2027-01-10T18:00:00+02:00",
  local_ends_at: "2027-01-10T19:00:00+02:00",
};
const slot2 = {
  starts_at: "2027-01-10T18:00:00Z",
  ends_at: "2027-01-10T19:00:00Z",
  local_starts_at: "2027-01-10T20:00:00+02:00",
  local_ends_at: "2027-01-10T21:00:00+02:00",
};

type State = {
  availabilityResourceQueries: (string | null)[];
  createdBodies: Array<{ resource_ids?: string[]; starts_at: string }>;
  calendarResourceQueries: (string | null)[];
  conflictNextCreate: boolean;
  conflictNextReschedule: boolean;
  appointments: Array<{
    id: string;
    service_id: string;
    provider_id: string;
    location_id: string;
    customer_id: string;
    resource_ids: string[];
    starts_at: string;
    ends_at: string;
    time_zone: string;
    status: string;
    approval_expires_at: string | null;
    source: string;
    version: number;
    created_at: string;
    updated_at: string;
  }>;
};

async function mockVenueApi(
  page: Page,
  options: {
    conflictNextCreate?: boolean;
    conflictNextReschedule?: boolean;
    seedAppointment?: boolean;
  } = {},
) {
  const state: State = {
    availabilityResourceQueries: [],
    createdBodies: [],
    calendarResourceQueries: [],
    conflictNextCreate: Boolean(options.conflictNextCreate),
    conflictNextReschedule: Boolean(options.conflictNextReschedule),
    appointments: options.seedAppointment
      ? [
          {
            id: appointmentId,
            service_id: serviceId,
            provider_id: providerId,
            location_id: locationId,
            customer_id: customerId,
            resource_ids: [pitch1Id, kitAId],
            starts_at: slot1.starts_at,
            ends_at: slot1.ends_at,
            time_zone: "Africa/Cairo",
            status: "confirmed",
            approval_expires_at: null,
            source: "dashboard",
            version: 1,
            created_at: workspace.created_at,
            updated_at: workspace.updated_at,
          },
        ]
      : [],
  };

  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const { pathname } = url;
    const method = request.method();

    switch (pathname) {
      case "/v1/identity/sessions/current":
        return route.fulfill({
          json: {
            account: { email: "owner@venue.example" },
            idle_expires_at: "2099-01-01T00:15:00Z",
            absolute_expires_at: "2099-01-01T08:00:00Z",
            server_time: "2099-01-01T00:00:00Z",
          },
        });
      case "/v1/identity/sessions/csrf":
        return route.fulfill({ json: { csrf_token: "synthetic-csrf" } });
      case "/v1/workspaces/owned":
        return route.fulfill({ json: { workspace } });
      case "/v1/workspaces/current":
        return route.fulfill({
          json: workspace,
          headers: {
            ETag: `"workspace-v1:${workspace.id}:${workspace.updated_at}"`,
          },
        });
      case "/v1/occurrences":
      case "/v1/capacity_bookings":
        return route.fulfill({
          json: { results: [], next: null, previous: null },
        });
      case "/v1/resources": {
        const loc = url.searchParams.get("location_id");
        const filtered = loc
          ? resources.filter((r) => r.location_id === loc)
          : resources;
        return route.fulfill({
          json: { results: filtered, next: null, previous: null },
        });
      }
      case "/v1/appointment_offerings":
        return route.fulfill({
          json: {
            results: [
              {
                service_id: serviceId,
                provider_id: providerId,
                location_id: locationId,
                service_name: { en: "1-Hour Match", ar: "مباراة ساعة" },
                provider_name: { en: "Coach Kareem", ar: "كابتن كريم" },
                location_name: {
                  en: "Cairo Sports Club",
                  ar: "نادي القاهرة الرياضي",
                },
                time_zone: "Africa/Cairo",
              },
            ],
            next: null,
            previous: null,
          },
        });
      case "/v1/appointment_availability": {
        const resourceIdsParam = url.searchParams.get("resource_ids");
        state.availabilityResourceQueries.push(resourceIdsParam);
        const date = url.searchParams.get("date") ?? "2027-01-10";
        return route.fulfill({
          json: {
            service_id: serviceId,
            provider_id: providerId,
            location_id: locationId,
            date,
            time_zone: "Africa/Cairo",
            duration_minutes: 60,
            resource_ids: resourceIdsParam ? resourceIdsParam.split(",") : [],
            slots: [slot1, slot2],
          },
        });
      }
      case "/v1/customers":
        return route.fulfill({
          json: {
            results: [
              {
                id: customerId,
                workspace_id: workspace.id,
                full_name: "Ali Hassan",
                email: "ali@example.com",
                phone: null,
                preferred_locale: null,
                notes: "",
                is_active: true,
                version: 1,
                created_at: workspace.created_at,
                updated_at: workspace.updated_at,
              },
            ],
            next: null,
            previous: null,
          },
        });
      case "/v1/appointments": {
        if (method === "GET") {
          return route.fulfill({
            json: {
              results: state.appointments,
              next: null,
              previous: null,
            },
          });
        }
        if (method === "POST") {
          const body = request.postDataJSON() as {
            service_id: string;
            provider_id: string;
            location_id: string;
            customer_id: string;
            starts_at: string;
            resource_ids?: string[];
          };
          state.createdBodies.push(body);
          if (state.conflictNextCreate) {
            state.conflictNextCreate = false;
            return route.fulfill({
              status: 409,
              json: {
                code: "booking_conflict",
                detail:
                  "This appointment time or selected resource is no longer available.",
              },
            });
          }
          const created = {
            id: appointmentId,
            service_id: body.service_id,
            provider_id: body.provider_id,
            location_id: body.location_id,
            customer_id: body.customer_id,
            resource_ids: body.resource_ids ?? [],
            starts_at: body.starts_at,
            ends_at:
              body.starts_at === slot1.starts_at
                ? slot1.ends_at
                : slot2.ends_at,
            time_zone: "Africa/Cairo",
            status: "confirmed",
            approval_expires_at: null,
            source: "dashboard",
            version: 1,
            created_at: workspace.created_at,
            updated_at: workspace.updated_at,
          };
          state.appointments.push(created);
          return route.fulfill({
            status: 201,
            headers: { ETag: '"v1"' },
            json: created,
          });
        }
        return route.fulfill({ status: 405, json: { code: "not_allowed" } });
      }
      case `/v1/appointments/${appointmentId}/reschedule`: {
        if (state.conflictNextReschedule) {
          state.conflictNextReschedule = false;
          return route.fulfill({
            status: 409,
            json: {
              code: "booking_conflict",
              detail: "That time or attached resource is unavailable.",
            },
          });
        }
        const body = request.postDataJSON() as { starts_at: string };
        const appt = state.appointments[0];
        appt.starts_at = body.starts_at;
        appt.ends_at =
          body.starts_at === slot2.starts_at ? slot2.ends_at : slot1.ends_at;
        appt.version += 1;
        return route.fulfill({
          headers: { ETag: `"v${appt.version}"` },
          json: appt,
        });
      }
      case "/v1/appointment_calendar": {
        const resourceFilter = url.searchParams.get("resource_id");
        state.calendarResourceQueries.push(resourceFilter);
        const filtered = resourceFilter
          ? state.appointments.filter((a) =>
              a.resource_ids.includes(resourceFilter),
            )
          : state.appointments;
        return route.fulfill({
          json: {
            results: filtered.map((appt) => ({
              ...appt,
              service_name: { en: "1-Hour Match", ar: "مباراة ساعة" },
              provider_name: { en: "Coach Kareem", ar: "كابتن كريم" },
              location_name: {
                en: "Cairo Sports Club",
                ar: "نادي القاهرة الرياضي",
              },
              customer_name: "Ali Hassan",
              local_starts_at: slot1.local_starts_at,
              local_ends_at: slot1.local_ends_at,
              resources: appt.resource_ids
                .map((rid) => resources.find((r) => r.id === rid))
                .filter((r): r is (typeof resources)[number] => Boolean(r))
                .map((r) => ({
                  id: r.id,
                  code: r.code,
                  resource_type: r.resource_type,
                  name: r.name,
                })),
            })),
            next: null,
            previous: null,
          },
        });
      }
      case "/v1/api_credentials":
      case "/v1/webhook_endpoints":
      case "/v1/webhook_deliveries":
      case "/v1/workspaces/accessible":
      case "/v1/branches":
      case "/v1/departments":
      case "/v1/memberships":
      case "/v1/staff_invitations":
      case "/v1/schedule_coordination":
      case "/v1/locations":
      case "/v1/providers":
      case "/v1/services":
      case "/v1/provider_assignments":
        return route.fulfill({
          json: { results: [], next: null, previous: null },
        });
      default:
        return route.fulfill({ status: 404, json: { code: "not_found" } });
    }
  });

  return state;
}

test("venue workflow: select Pitch 1 + Match Kit A, hit 409 conflict, book Pitch 2, and view calendar badges + filter", async ({
  page,
}) => {
  await page.addInitScript(() => localStorage.setItem("modora.locale", "en"));
  const state = await mockVenueApi(page, { conflictNextCreate: true });
  await page.goto("/account/workspace");

  const availability = page.locator(".workspace-appointment-availability");
  await availability.locator("summary").click();
  await availability
    .getByRole("combobox", { name: "Appointment offering" })
    .selectOption(`${providerId}/${serviceId}/${locationId}`);
  await availability.getByLabel("Local date").fill("2027-01-10");

  // Select Pitch 1 and Match Kit A
  const resourceGroup = availability.getByTestId("availability-resources");
  await expect(resourceGroup).toBeVisible();
  await resourceGroup.getByLabel(/Pitch 1/).check();
  await resourceGroup.getByLabel(/Match Kit A/).check();
  await availability
    .getByRole("button", { name: "Check availability" })
    .click();

  await expect(availability.getByTestId("appointment-slot-0")).toBeVisible();
  expect(state.availabilityResourceQueries).toContain(`${pitch1Id},${kitAId}`);

  // Attempt booking -> 409 conflict
  await availability.getByTestId("appointment-slot-0").click();
  await expect(
    availability.getByText(/Selected resources.*Pitch 1.*Match Kit A/),
  ).toBeVisible();
  await availability
    .getByTestId("appointment-customer")
    .selectOption(customerId);
  await availability.getByTestId("appointment-submit").click();
  await expect(availability.getByTestId("appointment-conflict")).toContainText(
    "selected resource",
  );
  expect(state.appointments).toHaveLength(0);

  // Switch to Pitch 2 and succeed
  await resourceGroup.getByLabel(/Pitch 1/).uncheck();
  await resourceGroup.getByLabel(/Match Kit A/).uncheck();
  await resourceGroup.getByLabel(/Pitch 2/).check();
  await availability
    .getByRole("button", { name: "Check availability" })
    .click();
  await availability.getByTestId("appointment-slot-0").click();
  await availability
    .getByTestId("appointment-customer")
    .selectOption(customerId);
  await availability.getByTestId("appointment-submit").click();
  await expect(
    availability.getByTestId("appointment-confirmation"),
  ).toBeVisible();
  expect(state.createdBodies.at(-1)?.resource_ids).toEqual([pitch2Id]);

  // Verify calendar displays resource badge and filters by resource
  const calendar = page.getByTestId("appointment-calendar-details");
  await calendar.locator("summary").click();
  await expect(
    calendar.getByTestId(`calendar-item-${appointmentId}`),
  ).toContainText("Pitch 2");
  await calendar.getByTestId("calendar-resource").selectOption(pitch1Id);
  await expect(
    calendar.getByText("No appointments in this date range."),
  ).toBeVisible();
  expect(state.calendarResourceQueries).toContain(pitch1Id);
});

test("reschedule passes attached resource_ids and recovers cleanly from 409 conflict", async ({
  page,
}) => {
  await page.addInitScript(() => localStorage.setItem("modora.locale", "en"));
  const state = await mockVenueApi(page, {
    seedAppointment: true,
    conflictNextReschedule: true,
  });
  await page.goto("/account/workspace");

  await page
    .getByTestId(`appointment-reschedule-open-${appointmentId}`)
    .click();
  const panel = page.getByTestId(
    `appointment-reschedule-panel-${appointmentId}`,
  );
  await expect(
    panel.getByText("Attached resources move with this appointment (2)"),
  ).toBeVisible();

  await page
    .getByTestId(`appointment-reschedule-date-${appointmentId}`)
    .fill("2027-01-10");
  await page
    .getByTestId(`appointment-reschedule-check-${appointmentId}`)
    .click();
  await expect(
    page.getByTestId(`appointment-reschedule-slot-${appointmentId}-1`),
  ).toBeVisible();
  expect(state.availabilityResourceQueries).toContain(`${pitch1Id},${kitAId}`);

  // First submit hits 409 -> original time preserved
  await page
    .getByTestId(`appointment-reschedule-slot-${appointmentId}-1`)
    .click();
  await page
    .getByTestId(`appointment-reschedule-submit-${appointmentId}`)
    .click();
  await expect(panel.getByRole("alert")).toContainText("attached resource");
  expect(state.appointments[0].starts_at).toBe(slot1.starts_at);

  // Retry succeeds
  await page
    .getByTestId(`appointment-reschedule-submit-${appointmentId}`)
    .click();
  await expect(panel).toHaveCount(0);
  expect(state.appointments[0].starts_at).toBe(slot2.starts_at);
});

test("renders resource booking & calendar badges in Arabic RTL at 320px without overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 760 });
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  await mockVenueApi(page, { seedAppointment: true });
  await page.goto("/account/workspace");

  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  const calendar = page.getByTestId("appointment-calendar-details");
  await calendar.locator("summary").click();
  await expect(
    calendar.getByTestId(`calendar-item-${appointmentId}`),
  ).toContainText("ملعب 1");
  await expect(
    calendar.getByTestId(`calendar-item-${appointmentId}`),
  ).toContainText("طقم مباراة أ");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );
});
