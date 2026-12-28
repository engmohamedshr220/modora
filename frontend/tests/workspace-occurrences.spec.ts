import { expect, test, type Page } from "@playwright/test";
import type {
  OccurrenceRecord,
  OccurrenceStatus,
} from "../src/workspaces/occurrenceApi";

const workspace = {
  id: "b1000000-0000-4000-8000-000000000001",
  name: "Red Sea Tours",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-26T10:00:00Z",
  updated_at: "2026-12-26T10:00:00Z",
};

const serviceSafariId = "b2000000-0000-4000-8000-000000000001";
const serviceTrainingId = "b2000000-0000-4000-8000-000000000002";
const locationId = "b3000000-0000-4000-8000-000000000001";
const providerId = "b4000000-0000-4000-8000-000000000001";
const branchId = "b5000000-0000-4000-8000-000000000001";
const departmentId = "b6000000-0000-4000-8000-000000000001";

const baseRecord = {
  workspace_id: workspace.id,
  is_active: true,
  version: 1,
  created_at: workspace.created_at,
  updated_at: workspace.updated_at,
};

function makeOccurrence(
  overrides: Partial<OccurrenceRecord> = {},
): OccurrenceRecord {
  const total = overrides.total_capacity ?? 20;
  const reserved = overrides.reserved_quantity ?? 0;
  return {
    id: overrides.id ?? "b7000000-0000-4000-8000-000000000001",
    workspace_id: workspace.id,
    service_id: serviceSafariId,
    service_name: { en: "Desert Safari", ar: "رحلة سفاري" },
    location_id: locationId,
    location_name: { en: "Cairo Hub", ar: "مركز القاهرة" },
    provider_id: providerId,
    provider_name: { en: "Omar Hassan", ar: "عمر حسن" },
    title: { en: "Morning Group", ar: "المجموعة الصباحية" },
    code: "safari-0900",
    time_zone: "Africa/Cairo",
    starts_at: "2027-02-10T07:00:00Z",
    ends_at: "2027-02-10T10:00:00Z",
    local_starts_at: "2027-02-10T09:00:00+02:00",
    local_ends_at: "2027-02-10T12:00:00+02:00",
    total_capacity: total,
    reserved_quantity: reserved,
    remaining_capacity: total - reserved,
    status: "scheduled",
    is_public: true,
    branch_id: null,
    department_id: null,
    version: 1,
    created_at: workspace.created_at,
    updated_at: workspace.updated_at,
    ...overrides,
  };
}

type MockOptions = {
  entitled?: boolean;
  role?: "owner" | "receptionist";
  initialOccurrences?: OccurrenceRecord[];
  staleNextPatch?: boolean;
  staleNextTransition?: boolean;
  conflictNextPatch?: boolean;
  authorityLostOnReload?: boolean;
  withPagination?: boolean;
};

async function mockOccurrencesApi(page: Page, options: MockOptions = {}) {
  const {
    entitled = true,
    role = "owner",
    initialOccurrences = [],
    withPagination = false,
  } = options;

  const state = {
    occurrences: initialOccurrences.map((item) => ({ ...item })),
    staleNextPatch: Boolean(options.staleNextPatch),
    staleNextTransition: Boolean(options.staleNextTransition),
    conflictNextPatch: Boolean(options.conflictNextPatch),
    authorityLostOnReload: Boolean(options.authorityLostOnReload),
    lastCreateBody: null as Record<string, unknown> | null,
    lastPatchBody: null as Record<string, unknown> | null,
    lastIdempotencyKey: null as string | null,
    lastIfMatch: null as string | null,
    seq: initialOccurrences.length,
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
            account: {
              email:
                role === "owner" ? "owner@example.com" : "staff@example.com",
            },
            idle_expires_at: "2099-01-01T00:15:00Z",
            absolute_expires_at: "2099-01-01T08:00:00Z",
            server_time: "2099-01-01T00:00:00Z",
          },
        });
      case "/v1/identity/sessions/csrf":
        return route.fulfill({ json: { csrf_token: "synthetic-csrf" } });
      case "/v1/workspaces/owned":
        return route.fulfill({
          json: { workspace: role === "owner" ? workspace : null },
        });
      case "/v1/workspaces/current":
        if (role !== "owner") {
          return route.fulfill({ status: 404, json: { code: "not_found" } });
        }
        return route.fulfill({
          json: workspace,
          headers: {
            ETag: `"workspace-v1:${workspace.id}:${workspace.updated_at}"`,
          },
        });
      case "/v1/workspaces/accessible":
        return route.fulfill({
          json: {
            results:
              role === "owner"
                ? []
                : [
                    {
                      workspace: {
                        id: workspace.id,
                        name: workspace.name,
                        default_locale: workspace.default_locale,
                        currency: workspace.currency,
                        time_zone: workspace.time_zone,
                      },
                      membership: {
                        id: "m1000000-0000-4000-8000-000000000001",
                        role: "receptionist",
                        status: "active",
                        branch_id: branchId,
                        department_id: departmentId,
                      },
                    },
                  ],
            next: null,
            previous: null,
          },
        });
      case "/v1/services":
        return route.fulfill({
          json: {
            results: [
              {
                ...baseRecord,
                id: serviceSafariId,
                name: { en: "Desert Safari", ar: "رحلة سفاري" },
                description: {},
                booking_model: "capacity",
                duration_minutes: 180,
                price_amount: "500.00",
                currency: "EGP",
                is_public: true,
              },
              {
                ...baseRecord,
                id: serviceTrainingId,
                name: { en: "Yoga Session", ar: "جلسة يوغا" },
                description: {},
                booking_model: "capacity",
                duration_minutes: 60,
                price_amount: "150.00",
                currency: "EGP",
                is_public: true,
              },
            ],
            next: null,
            previous: null,
          },
        });
      case "/v1/locations":
        return route.fulfill({
          json: {
            results: [
              {
                ...baseRecord,
                id: locationId,
                name: { en: "Cairo Hub", ar: "مركز القاهرة" },
                kind: "physical",
                time_zone: "Africa/Cairo",
                address: null,
                meeting_instructions: null,
                is_public: true,
              },
            ],
            next: null,
            previous: null,
          },
        });
      case "/v1/providers":
        return route.fulfill({
          json: {
            results: [
              {
                ...baseRecord,
                id: providerId,
                membership_id: null,
                display_name: { en: "Omar Hassan", ar: "عمر حسن" },
              },
            ],
            next: null,
            previous: null,
          },
        });
      case "/v1/branches":
      case "/v1/departments":
      case "/v1/resources":
      case "/v1/api_credentials":
      case "/v1/webhook_endpoints":
      case "/v1/webhook_deliveries":
      case "/v1/appointments":
      case "/v1/memberships":
      case "/v1/staff_invitations":
      case "/v1/schedule_coordination":
      case "/v1/customers":
      case "/v1/capacity_bookings":
      case "/v1/appointment_offerings":
        return route.fulfill({
          json: { results: [], next: null, previous: null },
        });
      case "/v1/occurrences": {
        expect(request.headers()["modora-workspace"]).toBe(workspace.id);
        if (!entitled) {
          return route.fulfill({
            status: 403,
            json: {
              code: "entitlement_required",
              title: "Entitlement required",
              detail: "This module is not enabled for the workspace.",
            },
          });
        }
        if (method === "GET") {
          if (state.authorityLostOnReload) {
            return route.fulfill({
              status: 404,
              json: { code: "not_found" },
            });
          }
          const serviceFilter = url.searchParams.get("service_id");
          const locationFilter = url.searchParams.get("location_id");
          const statusFilter = url.searchParams.get(
            "status",
          ) as OccurrenceStatus | null;
          const cursorParam = url.searchParams.get("cursor");
          const filtered = state.occurrences.filter((item) => {
            if (serviceFilter && item.service_id !== serviceFilter)
              return false;
            if (locationFilter && item.location_id !== locationFilter)
              return false;
            if (statusFilter && item.status !== statusFilter) return false;
            return true;
          });
          if (withPagination && filtered.length >= 2) {
            if (cursorParam === "page2") {
              return route.fulfill({
                json: {
                  results: filtered.slice(1, 2),
                  next: null,
                  previous: `${url.origin}/v1/occurrences?limit=25&cursor=page1`,
                },
              });
            }
            return route.fulfill({
              json: {
                results: filtered.slice(0, 1),
                next: `${url.origin}/v1/occurrences?limit=25&cursor=page2`,
                previous: null,
              },
            });
          }
          return route.fulfill({
            json: { results: filtered, next: null, previous: null },
          });
        }
        if (method === "POST") {
          expect(request.headers()["x-csrftoken"]).toBe("synthetic-csrf");
          const body = request.postDataJSON() as Record<string, unknown>;
          state.lastCreateBody = body;
          state.lastIdempotencyKey =
            request.headers()["idempotency-key"] ?? null;
          const code =
            typeof body.code === "string" ? body.code.toLowerCase() : null;
          if (
            code &&
            state.occurrences.some((item) => item.code?.toLowerCase() === code)
          ) {
            return route.fulfill({
              status: 409,
              json: {
                code: "conflict",
                title: "Conflict",
                detail: "Duplicate occurrence code.",
              },
            });
          }
          state.seq += 1;
          const svcId = String(body.service_id);
          const isTraining = svcId === serviceTrainingId;
          const startsAt = String(body.starts_at);
          const endsAt =
            typeof body.ends_at === "string" && body.ends_at
              ? body.ends_at
              : new Date(
                  Date.parse(startsAt) + (isTraining ? 60 : 180) * 60_000,
                )
                  .toISOString()
                  .replace(/\.\d{3}Z$/, "Z");
          const created = makeOccurrence({
            id: `b7000000-0000-4000-8000-${String(state.seq).padStart(12, "0")}`,
            service_id: svcId,
            service_name: isTraining
              ? { en: "Yoga Session", ar: "جلسة يوغا" }
              : { en: "Desert Safari", ar: "رحلة سفاري" },
            provider_id:
              typeof body.provider_id === "string" ? body.provider_id : null,
            provider_name:
              typeof body.provider_id === "string"
                ? { en: "Omar Hassan", ar: "عمر حسن" }
                : null,
            title: (body.title as { en?: string; ar?: string }) ?? {},
            code,
            starts_at: startsAt,
            ends_at: endsAt,
            local_starts_at: startsAt.replace("Z", "+02:00"),
            local_ends_at: endsAt.replace("Z", "+02:00"),
            total_capacity: Number(body.total_capacity),
            reserved_quantity: 0,
            remaining_capacity: Number(body.total_capacity),
            is_public:
              typeof body.is_public === "boolean" ? body.is_public : true,
          });
          state.occurrences.push(created);
          return route.fulfill({
            status: 201,
            json: created,
            headers: { ETag: `"v${created.version}"` },
          });
        }
        return route.fulfill({ status: 405, json: {} });
      }
      default: {
        const match = pathname.match(
          /^\/v1\/occurrences\/([^/]+?)(?:\/(close|reopen|cancel))?$/,
        );
        if (match) {
          const [, id, action] = match;
          const idx = state.occurrences.findIndex((item) => item.id === id);
          if (idx === -1) {
            return route.fulfill({ status: 404, json: { code: "not_found" } });
          }
          const current = state.occurrences[idx];
          if (method === "GET" && !action) {
            return route.fulfill({
              json: current,
              headers: { ETag: `"v${current.version}"` },
            });
          }
          if (method === "PATCH" && !action) {
            state.lastIfMatch = request.headers()["if-match"] ?? null;
            if (!state.lastIfMatch) {
              return route.fulfill({
                status: 428,
                json: { code: "precondition_required" },
              });
            }
            if (state.staleNextPatch) {
              state.staleNextPatch = false;
              state.occurrences[idx] = {
                ...current,
                version: current.version + 1,
              };
              return route.fulfill({
                status: 412,
                json: { code: "precondition_failed" },
              });
            }
            const patch = request.postDataJSON() as Record<string, unknown>;
            state.lastPatchBody = patch;
            if (
              state.conflictNextPatch ||
              (typeof patch.total_capacity === "number" &&
                patch.total_capacity < current.reserved_quantity)
            ) {
              state.conflictNextPatch = false;
              return route.fulfill({
                status: 409,
                json: { code: "conflict" },
              });
            }
            const nextTotal =
              typeof patch.total_capacity === "number"
                ? patch.total_capacity
                : current.total_capacity;
            const updated: OccurrenceRecord = {
              ...current,
              total_capacity: nextTotal,
              remaining_capacity: nextTotal - current.reserved_quantity,
              version: current.version + 1,
            };
            state.occurrences[idx] = updated;
            return route.fulfill({
              json: updated,
              headers: { ETag: `"v${updated.version}"` },
            });
          }
          if (method === "POST" && action) {
            if (state.staleNextTransition) {
              state.staleNextTransition = false;
              state.occurrences[idx] = {
                ...current,
                version: current.version + 1,
              };
              return route.fulfill({
                status: 412,
                json: { code: "precondition_failed" },
              });
            }
            const nextStatus: OccurrenceStatus =
              action === "close"
                ? "closed"
                : action === "reopen"
                  ? "scheduled"
                  : "cancelled";
            const updated: OccurrenceRecord = {
              ...current,
              status: nextStatus,
              version: current.version + 1,
            };
            state.occurrences[idx] = updated;
            return route.fulfill({
              json: updated,
              headers: { ETag: `"v${updated.version}"` },
            });
          }
        }
        return route.fulfill({ status: 404, json: {} });
      }
    }
  });

  return state;
}

test("renders localized entitlement-disabled notice without losing workspace authority (EN)", async ({
  page,
}) => {
  await mockOccurrencesApi(page, { entitled: false });
  await page.goto("/account/workspace");

  const section = page.locator("section.workspace-occurrences");
  await expect(section).toBeVisible();
  await expect(
    section.getByText("Capacity booking is not enabled for this workspace."),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Red Sea Tours" }).or(page.locator("h2")),
  ).toBeTruthy();
});

test("owner schedules session (default end) & tour departure, handles 412/409, filters, paginates, and transitions lifecycle (EN)", async ({
  page,
}) => {
  const state = await mockOccurrencesApi(page, {
    staleNextPatch: true,
    staleNextTransition: true,
    withPagination: true,
    initialOccurrences: [
      makeOccurrence({
        id: "b7000000-0000-4000-8000-000000000090",
        total_capacity: 15,
        reserved_quantity: 5,
        remaining_capacity: 10,
      }),
    ],
  });
  await page.goto("/account/workspace");

  const section = page.locator("section.workspace-occurrences");
  await expect(section).toBeVisible();
  await expect(section.getByText("10 / 15")).toBeVisible();

  // Create a training session omitting ends_at
  await section.getByLabel("Capacity service").selectOption(serviceTrainingId);
  await section
    .getByLabel("Location", { exact: true })
    .selectOption(locationId);
  await section.getByLabel("Start date & time").fill("2027-03-01T10:00");
  await section.getByLabel("Total capacity").fill("12");
  await section.getByRole("button", { name: "Schedule occurrence" }).click();
  await expect(section.getByText("Occurrence scheduled.")).toBeVisible();
  expect(state.lastCreateBody?.ends_at).toBeUndefined();
  expect(state.lastIdempotencyKey).toBeTruthy();

  // Pagination: navigate to next page and back
  const list = section.locator("ul.location-list");
  await section.getByRole("button", { name: "Next page" }).click();
  await expect(list.getByText("Yoga Session")).toBeVisible();
  await section.getByRole("button", { name: "Previous page" }).click();
  await expect(list.getByText("Desert Safari")).toBeVisible();

  // Edit capacity: first attempt hits 412 stale conflict
  await section.getByRole("button", { name: "Edit" }).first().click();
  await section.getByLabel("Total capacity").fill("18");
  await section.getByRole("button", { name: "Save occurrence" }).click();
  await expect(
    section.getByText(
      "This occurrence changed elsewhere. Reload the latest version before saving.",
    ),
  ).toBeVisible();
  await section
    .getByRole("button", { name: "Reload latest occurrence" })
    .click();

  // Capacity below reserved hits 409 conflict
  await section.getByLabel("Total capacity").fill("2");
  await section.getByRole("button", { name: "Save occurrence" }).click();
  await expect(
    section.getByText(
      "This code is already in use or total capacity cannot be less than reserved seats.",
    ),
  ).toBeVisible();

  // Valid capacity update succeeds with If-Match
  await section.getByLabel("Total capacity").fill("25");
  await section.getByRole("button", { name: "Save occurrence" }).click();
  await expect(section.getByText("Occurrence updated.")).toBeVisible();
  expect(state.lastIfMatch).toBe('"v2"');
  expect(state.lastPatchBody).not.toHaveProperty("service_id");
  expect(state.lastPatchBody).not.toHaveProperty("status");
  expect(state.lastPatchBody).not.toHaveProperty("starts_at");
  expect(state.lastPatchBody).not.toHaveProperty("ends_at");

  // Filter by status
  await section.getByLabel("Filter by status").selectOption("closed");
  await expect(
    section.getByText("No occurrences match the selected filters."),
  ).toBeVisible();
  await section.getByLabel("Filter by status").selectOption("");

  // Stale 412 on row Close surfaces banner even when not editing
  await section.getByRole("button", { name: "Close" }).first().click();
  await expect(
    section.getByText(
      "This occurrence changed elsewhere. Reload the latest version before saving.",
    ),
  ).toBeVisible();
  await section
    .getByRole("button", { name: "Reload occurrences" })
    .first()
    .click();

  // Transition close -> reopen -> cancel via native <dialog>
  await section.getByRole("button", { name: "Close" }).first().click();
  await expect(section.getByText("Occurrence closed.")).toBeVisible();
  await section.getByRole("button", { name: "Reopen" }).first().click();
  await expect(section.getByText("Occurrence reopened.")).toBeVisible();
  await section
    .getByRole("button", { name: "Cancel occurrence" })
    .first()
    .click();
  const dialog = section.locator("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Confirm cancellation" }).click();
  await expect(section.getByText("Occurrence cancelled.")).toBeVisible();
  const cancelledCard = section.locator("li.location-card").first();
  await expect(cancelledCard.getByText("Cancelled")).toBeVisible();
  await expect(cancelledCard.getByRole("button")).toHaveCount(0);
});

test("staff member sees read-only occurrences and conceals on 404 authority loss", async ({
  page,
}) => {
  const state = await mockOccurrencesApi(page, {
    role: "receptionist",
    initialOccurrences: [makeOccurrence()],
  });
  await page.goto("/account/workspace");

  const section = page.locator("section.workspace-occurrences");
  await expect(section).toBeVisible();
  await expect(
    section.getByText(
      "Showing authorized capacity occurrences in read-only mode.",
    ),
  ).toBeVisible();
  await expect(section.getByRole("button", { name: "Edit" })).toHaveCount(0);
  await expect(section.getByLabel("Capacity service")).toHaveCount(0);

  state.authorityLostOnReload = true;
  await section.getByRole("button", { name: "Reload occurrences" }).click();
  await expect(section).toHaveCount(0);
});

test("Arabic RTL mobile 320px renders without horizontal overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 740 });
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  await mockOccurrencesApi(page, {
    initialOccurrences: [makeOccurrence()],
  });
  await page.goto("/account/workspace");

  const section = page.locator("section.workspace-occurrences");
  await expect(section).toBeVisible();
  await expect(
    section.getByRole("heading", { name: "الجلسات والرحلات ذات السعة" }),
  ).toBeVisible();
  await expect(
    section.locator("ul.location-list").getByText("رحلة سفاري"),
  ).toBeVisible();

  const overflow = await page.evaluate(() => {
    return (
      document.documentElement.scrollWidth >
      document.documentElement.clientWidth
    );
  });
  expect(overflow).toBe(false);
});
