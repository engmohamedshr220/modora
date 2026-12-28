import { expect, test, type Page } from "@playwright/test";
import type {
  CapacityBookingRecord,
  CapacityBookingStatus,
} from "../src/workspaces/capacityBookingApi";
import type { OccurrenceRecord } from "../src/workspaces/occurrenceApi";

const workspace = {
  id: "c1000000-0000-4000-8000-000000000001",
  name: "Red Sea Tours",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-26T10:00:00Z",
  updated_at: "2026-12-26T10:00:00Z",
};

const serviceId = "c2000000-0000-4000-8000-000000000001";
const locationId = "c3000000-0000-4000-8000-000000000001";
const customerId = "c4000000-0000-4000-8000-000000000001";
const occ1Id = "c5000000-0000-4000-8000-000000000001";
const occ2Id = "c5000000-0000-4000-8000-000000000002";
const branchId = "c6000000-0000-4000-8000-000000000001";
const departmentId = "c7000000-0000-4000-8000-000000000001";

function makeOccurrence(
  overrides: Partial<OccurrenceRecord> = {},
): OccurrenceRecord {
  const total = overrides.total_capacity ?? 10;
  const reserved = overrides.reserved_quantity ?? 2;
  return {
    id: overrides.id ?? occ1Id,
    workspace_id: workspace.id,
    service_id: serviceId,
    service_name: { en: "Desert Safari", ar: "رحلة سفاري" },
    location_id: locationId,
    location_name: { en: "Cairo Hub", ar: "مركز القاهرة" },
    provider_id: null,
    provider_name: null,
    title: { en: "Morning Departure", ar: "الرحلة الصباحية" },
    code: "safari-am",
    time_zone: "Africa/Cairo",
    starts_at: "2027-02-10T09:00:00Z",
    ends_at: "2027-02-10T12:00:00Z",
    local_starts_at: "2027-02-10T11:00:00+02:00",
    local_ends_at: "2027-02-10T14:00:00+02:00",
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

function makeHold(
  occ: OccurrenceRecord,
  overrides: Partial<CapacityBookingRecord> = {},
): CapacityBookingRecord {
  return {
    id: overrides.id ?? "c8000000-0000-4000-8000-000000000001",
    workspace_id: workspace.id,
    occurrence_id: occ.id,
    service_id: occ.service_id,
    service_name: occ.service_name,
    location_id: occ.location_id,
    location_name: occ.location_name,
    customer_id: customerId,
    customer_name: "Nadia Mansour",
    quantity: 2,
    status: "held",
    source: "dashboard",
    hold_expires_at: "2027-02-10T07:20:00Z",
    confirmed_at: null,
    cancelled_at: null,
    expired_at: null,
    occurrence_starts_at: occ.starts_at,
    occurrence_ends_at: occ.ends_at,
    occurrence_local_starts_at: occ.local_starts_at,
    occurrence_local_ends_at: occ.local_ends_at,
    occurrence_time_zone: occ.time_zone,
    occurrence_status: occ.status,
    occurrence_total_capacity: occ.total_capacity,
    occurrence_reserved_quantity: occ.reserved_quantity,
    occurrence_remaining_capacity: occ.remaining_capacity,
    branch_id: occ.branch_id,
    department_id: occ.department_id,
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
  initialHolds?: CapacityBookingRecord[];
  failNextPostStatus?: 503 | 409;
  failNextPostCode?: "capacity_exhausted" | "invalid_state_transition";
  failNextActionStatus?: 409 | 412;
  authorityLostOnReload?: boolean;
  withPagination?: boolean;
};

async function mockCapacityHoldsApi(page: Page, options: MockOptions = {}) {
  const {
    entitled = true,
    role = "owner",
    initialOccurrences = [makeOccurrence()],
    initialHolds = [],
    withPagination = false,
  } = options;

  const state = {
    occurrences: initialOccurrences.map((item) => ({ ...item })),
    holds: initialHolds.map((item) => ({ ...item })),
    failNextPostStatus: options.failNextPostStatus ?? null,
    failNextPostCode: options.failNextPostCode ?? null,
    failNextActionStatus: options.failNextActionStatus ?? null,
    authorityLostOnReload: Boolean(options.authorityLostOnReload),
    idempotencyKeys: [] as string[],
    actionHeaders: [] as Array<{ ifMatch: string | null; key: string | null }>,
    seq: initialHolds.length,
    occurrenceReloads: 0,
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
      case "/v1/customers":
        return route.fulfill({
          json: {
            results: [
              {
                id: customerId,
                workspace_id: workspace.id,
                full_name: "Nadia Mansour",
                email: "nadia@example.com",
                phone: null,
                preferred_locale: "en",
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
      case "/v1/occurrences": {
        if (!entitled) {
          return route.fulfill({
            status: 403,
            json: { code: "entitlement_required" },
          });
        }
        state.occurrenceReloads += 1;
        return route.fulfill({
          json: { results: state.occurrences, next: null, previous: null },
        });
      }
      case "/v1/capacity_bookings": {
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
            return route.fulfill({ status: 404, json: { code: "not_found" } });
          }
          const occFilter = url.searchParams.get("occurrence_id");
          const statusFilter = url.searchParams.get(
            "status",
          ) as CapacityBookingStatus | null;
          const cursorParam = url.searchParams.get("cursor");
          const filtered = state.holds.filter((item) => {
            if (occFilter && item.occurrence_id !== occFilter) return false;
            if (statusFilter && item.status !== statusFilter) return false;
            return true;
          });
          if (withPagination && filtered.length >= 2) {
            if (cursorParam === "page2") {
              return route.fulfill({
                json: {
                  results: filtered.slice(1, 2),
                  next: null,
                  previous: `${url.origin}/v1/capacity_bookings?limit=25&cursor=page1`,
                },
              });
            }
            return route.fulfill({
              json: {
                results: filtered.slice(0, 1),
                next: `${url.origin}/v1/capacity_bookings?limit=25&cursor=page2`,
                previous: null,
              },
            });
          }
          return route.fulfill({
            json: { results: filtered, next: null, previous: null },
          });
        }
        if (method === "POST") {
          const idemKey = request.headers()["idempotency-key"];
          expect(idemKey).toBeTruthy();
          state.idempotencyKeys.push(idemKey);
          expect(request.headers()["x-csrftoken"]).toBe("synthetic-csrf");

          if (state.failNextPostStatus === 503) {
            state.failNextPostStatus = null;
            return route.fulfill({
              status: 503,
              json: { code: "service_unavailable" },
            });
          }
          if (state.failNextPostStatus === 409 && state.failNextPostCode) {
            const code = state.failNextPostCode;
            state.failNextPostStatus = null;
            state.failNextPostCode = null;
            return route.fulfill({ status: 409, json: { code } });
          }

          const body = request.postDataJSON() as {
            occurrence_id: string;
            customer_id: string;
            quantity: number;
            hold_ttl_minutes?: number;
          };
          const occIdx = state.occurrences.findIndex(
            (item) => item.id === body.occurrence_id,
          );
          if (occIdx === -1) {
            return route.fulfill({ status: 404, json: { code: "not_found" } });
          }
          const occ = state.occurrences[occIdx];
          if (body.quantity > occ.remaining_capacity) {
            return route.fulfill({
              status: 409,
              json: { code: "capacity_exhausted" },
            });
          }
          const updatedOcc: OccurrenceRecord = {
            ...occ,
            reserved_quantity: occ.reserved_quantity + body.quantity,
            remaining_capacity: occ.remaining_capacity - body.quantity,
            version: occ.version + 1,
          };
          state.occurrences[occIdx] = updatedOcc;
          state.seq += 1;
          const created = makeHold(updatedOcc, {
            id: `c8000000-0000-4000-8000-${String(state.seq).padStart(12, "0")}`,
            quantity: body.quantity,
          });
          state.holds.push(created);
          return route.fulfill({
            status: 201,
            json: created,
            headers: { ETag: `"v${created.version}"` },
          });
        }
        return route.fulfill({ status: 405, json: {} });
      }
      case "/v1/services":
      case "/v1/locations":
      case "/v1/providers":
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
      case "/v1/appointment_offerings":
        return route.fulfill({
          json: { results: [], next: null, previous: null },
        });
      default: {
        const match = pathname.match(
          /^\/v1\/capacity_bookings\/([^/]+)\/(confirm|cancel)$/,
        );
        if (match && method === "POST") {
          const [, bookingId, action] = match;
          state.actionHeaders.push({
            ifMatch: request.headers()["if-match"] ?? null,
            key: request.headers()["idempotency-key"] ?? null,
          });
          if (state.failNextActionStatus === 412) {
            state.failNextActionStatus = null;
            return route.fulfill({
              status: 412,
              json: { code: "precondition_failed" },
            });
          }
          if (state.failNextActionStatus === 409) {
            state.failNextActionStatus = null;
            return route.fulfill({
              status: 409,
              json: { code: "invalid_state_transition" },
            });
          }
          const holdIdx = state.holds.findIndex((h) => h.id === bookingId);
          if (holdIdx === -1) {
            return route.fulfill({ status: 404, json: { code: "not_found" } });
          }
          const hold = state.holds[holdIdx];
          const occIdx = state.occurrences.findIndex(
            (o) => o.id === hold.occurrence_id,
          );
          const occ = occIdx >= 0 ? state.occurrences[occIdx] : null;
          if (action === "confirm") {
            const updated: CapacityBookingRecord = {
              ...hold,
              status: "confirmed",
              confirmed_at: "2027-02-10T07:05:00Z",
              version: hold.version + 1,
            };
            state.holds[holdIdx] = updated;
            return route.fulfill({
              status: 200,
              json: updated,
              headers: { ETag: `"v${updated.version}"` },
            });
          }
          if (occ && occIdx >= 0) {
            const nextOcc: OccurrenceRecord = {
              ...occ,
              reserved_quantity: Math.max(
                0,
                occ.reserved_quantity - hold.quantity,
              ),
              remaining_capacity: Math.min(
                occ.total_capacity,
                occ.remaining_capacity + hold.quantity,
              ),
              version: occ.version + 1,
            };
            state.occurrences[occIdx] = nextOcc;
          }
          const updated: CapacityBookingRecord = {
            ...hold,
            status: "cancelled",
            cancelled_at: "2027-02-10T07:06:00Z",
            occurrence_reserved_quantity: occ
              ? Math.max(0, occ.reserved_quantity - hold.quantity)
              : hold.occurrence_reserved_quantity,
            occurrence_remaining_capacity: occ
              ? Math.min(
                  occ.total_capacity,
                  occ.remaining_capacity + hold.quantity,
                )
              : hold.occurrence_remaining_capacity,
            version: hold.version + 1,
          };
          state.holds[holdIdx] = updated;
          return route.fulfill({
            status: 200,
            json: updated,
            headers: { ETag: `"v${updated.version}"` },
          });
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
  await mockCapacityHoldsApi(page, { entitled: false });
  await page.goto("/account/workspace");

  const section = page.locator("section.workspace-capacity-holds");
  await expect(section).toBeVisible();
  await expect(
    section.getByText("Capacity booking is not enabled for this workspace."),
  ).toBeVisible();
});

test("owner holds seats with retry-safe Idempotency-Key, refreshes occurrence capacity, handles 409/filters/pagination (EN)", async ({
  page,
}) => {
  const occ1 = makeOccurrence({
    id: occ1Id,
    total_capacity: 10,
    reserved_quantity: 2,
    remaining_capacity: 8,
  });
  const occ2 = makeOccurrence({
    id: occ2Id,
    title: { en: "Sunset Departure", ar: "رحلة الغروب" },
    code: "safari-pm",
    total_capacity: 6,
    reserved_quantity: 1,
    remaining_capacity: 5,
  });
  const state = await mockCapacityHoldsApi(page, {
    initialOccurrences: [occ1, occ2],
    initialHolds: [makeHold(occ1)],
    failNextPostStatus: 503,
    withPagination: true,
  });
  await page.goto("/account/workspace");

  const section = page.locator("section.workspace-capacity-holds");
  const occurrencesSection = page.locator("section.workspace-occurrences");
  await expect(section).toBeVisible();
  await expect(occurrencesSection.getByText("8 / 10")).toBeVisible();

  // Fill hold form (3 seats, TTL 20m)
  await section.getByLabel("Scheduled occurrence").selectOption(occ1Id);
  await section.getByLabel("Customer").selectOption(customerId);
  await section.getByLabel("Quantity (seats)").fill("3");
  await section.getByLabel("Hold duration (minutes)").fill("20");

  // First submit hits 503 -> retry preserves the exact same Idempotency-Key
  await section.getByRole("button", { name: "Place hold" }).click();
  await expect(
    section.getByText(
      "Capacity booking is temporarily unavailable. Retry to keep the same hold attempt.",
    ),
  ).toBeVisible();
  await section.getByRole("button", { name: "Retry hold" }).click();
  await expect(section.getByText("Hold created.")).toBeVisible();
  expect(state.idempotencyKeys.length).toBe(2);
  expect(state.idempotencyKeys[0]).toBe(state.idempotencyKeys[1]);

  // Live capacity refreshed in WorkspaceOccurrences
  await expect(occurrencesSection.getByText("5 / 10")).toBeVisible();

  // Pagination works across holds
  await section.getByRole("button", { name: "Next page" }).click();
  await expect(
    section.getByRole("button", { name: "Previous page" }),
  ).toBeEnabled();
  await section.getByRole("button", { name: "Previous page" }).click();

  // Trigger 409 capacity_exhausted & verify field edit resets Idempotency-Key
  await section.getByLabel("Scheduled occurrence").selectOption(occ1Id);
  await section.getByLabel("Customer").selectOption(customerId);
  await section.getByLabel("Quantity (seats)").fill("99");
  await section.getByRole("button", { name: "Place hold" }).click();
  await expect(
    section.getByText(
      "Not enough seats remain for this occurrence. Availability has been refreshed.",
    ),
  ).toBeVisible();
  expect(state.idempotencyKeys[2]).not.toBe(state.idempotencyKeys[1]);

  // Trigger 409 invalid_state_transition
  state.failNextPostStatus = 409;
  state.failNextPostCode = "invalid_state_transition";
  await section.getByLabel("Quantity (seats)").fill("1");
  await section.getByRole("button", { name: "Place hold" }).click();
  await expect(
    section.getByText(
      "This hold or booking can no longer transition from its current status. Live state has been refreshed.",
    ),
  ).toBeVisible();

  // Filter by status
  await section.getByLabel("Filter by status").selectOption("expired");
  await expect(
    section.getByText("No holds match the selected filters."),
  ).toBeVisible();
});

test("scoped staff places hold and conceals on 404 authority loss", async ({
  page,
}) => {
  const state = await mockCapacityHoldsApi(page, {
    role: "receptionist",
    initialOccurrences: [makeOccurrence()],
  });
  await page.goto("/account/workspace");

  const section = page.locator("section.workspace-capacity-holds");
  await expect(section).toBeVisible();
  await section.getByLabel("Scheduled occurrence").selectOption(occ1Id);
  await section.getByLabel("Customer").selectOption(customerId);
  await section.getByLabel("Quantity (seats)").fill("2");
  await section.getByRole("button", { name: "Place hold" }).click();
  await expect(section.getByText("Hold created.")).toBeVisible();

  state.authorityLostOnReload = true;
  await section.getByRole("button", { name: "Reload holds" }).click();
  await expect(section).toHaveCount(0);
});

test("Arabic RTL mobile 320px renders without horizontal overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 740 });
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  const occ = makeOccurrence();
  await mockCapacityHoldsApi(page, {
    initialOccurrences: [occ],
    initialHolds: [makeHold(occ)],
  });
  await page.goto("/account/workspace");

  const section = page.locator("section.workspace-capacity-holds");
  await expect(section).toBeVisible();
  await expect(
    section.getByRole("heading", { name: "حجوزات السعة المؤقتة" }),
  ).toBeVisible();
  await expect(
    section.locator("ul.location-list").getByText("Nadia Mansour"),
  ).toBeVisible();

  const overflow = await page.evaluate(() => {
    return (
      document.documentElement.scrollWidth >
      document.documentElement.clientWidth
    );
  });
  expect(overflow).toBe(false);
});

test("Training Session full lifecycle: confirm hold, cancel confirmed via dialog restoring seats, release hold, and 409/412 recovery (EN)", async ({
  page,
}) => {
  const occ = makeOccurrence({
    id: occ1Id,
    total_capacity: 10,
    reserved_quantity: 5,
    remaining_capacity: 5,
  });
  const holdConfirm = makeHold(occ, {
    id: "c8000000-0000-4000-8000-000000000101",
    quantity: 3,
    status: "held",
  });
  const holdRelease = makeHold(occ, {
    id: "c8000000-0000-4000-8000-000000000102",
    customer_name: "Karim Ali",
    quantity: 2,
    status: "held",
  });
  const state = await mockCapacityHoldsApi(page, {
    initialOccurrences: [occ],
    initialHolds: [holdConfirm, holdRelease],
    failNextActionStatus: 412,
  });
  await page.goto("/account/workspace");

  const section = page.locator("section.workspace-capacity-holds");
  const occSection = page.locator("section.workspace-occurrences");
  await expect(occSection.getByText("5 / 10")).toBeVisible();

  // First confirm attempt hits 412 stale conflict
  const firstCard = section.locator("li.location-card").first();
  await firstCard.getByRole("button", { name: "Confirm" }).click();
  await expect(
    section.getByText(
      "This booking changed elsewhere. Reloaded the latest status before retrying.",
    ),
  ).toBeVisible();
  expect(state.actionHeaders[0].ifMatch).toBe('"v1"');
  expect(state.actionHeaders[0].key).toBeTruthy();

  // Second confirm attempt hits 409 expired/invalid transition
  state.failNextActionStatus = 409;
  await firstCard.getByRole("button", { name: "Confirm" }).click();
  await expect(
    section.getByText(
      "This hold or booking can no longer transition from its current status. Live state has been refreshed.",
    ),
  ).toBeVisible();

  // Confirm succeeds (seats retained at 5 / 10)
  await firstCard.getByRole("button", { name: "Confirm" }).click();
  await expect(section.getByText("Booking confirmed.")).toBeVisible();
  await expect(firstCard.getByText("Confirmed").first()).toBeVisible();
  await expect(occSection.getByText("5 / 10")).toBeVisible();

  // Cancel confirmed booking via native <dialog> restores 3 seats -> 8 / 10
  await firstCard.getByRole("button", { name: "Cancel booking" }).click();
  const dialog = section.locator("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Confirm cancellation" }).click();
  await expect(
    section.getByText("Seats released and booking cancelled."),
  ).toBeVisible();
  await expect(firstCard.getByRole("button")).toHaveCount(0);
  await expect(occSection.getByText("8 / 10")).toBeVisible();

  // Release second held booking restores final 2 seats -> 10 / 10
  const secondCard = section.locator("li.location-card").nth(1);
  await secondCard.getByRole("button", { name: "Release hold" }).click();
  await expect(
    section.getByText("Seats released and booking cancelled."),
  ).toBeVisible();
  await expect(secondCard.getByRole("button")).toHaveCount(0);
  await expect(occSection.getByText("10 / 10")).toBeVisible();
});
