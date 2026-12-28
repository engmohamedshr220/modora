import { expect, test, type Page } from "@playwright/test";
import type {
  BookableResourceRecord,
  ResourceStatus,
  ResourceType,
} from "../src/workspaces/resourceApi";

const workspace = {
  id: "a1000000-0000-4000-8000-000000000001",
  name: "Cairo Venue",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-26T10:00:00Z",
  updated_at: "2026-12-26T10:00:00Z",
};

const locationId = "a2000000-0000-4000-8000-000000000001";
const branchId = "a3000000-0000-4000-8000-000000000001";
const departmentId = "a4000000-0000-4000-8000-000000000001";

const baseRecord = {
  workspace_id: workspace.id,
  is_active: true,
  version: 1,
  created_at: workspace.created_at,
  updated_at: workspace.updated_at,
};

type MockOptions = {
  entitled?: boolean;
  role?: "owner" | "receptionist";
  initialResources?: BookableResourceRecord[];
  staleNextPatch?: boolean;
  authorityLostOnReload?: boolean;
  withOrgScope?: boolean;
};

async function mockResourcesApi(page: Page, options: MockOptions = {}) {
  const {
    entitled = true,
    role = "owner",
    initialResources = [],
    withOrgScope = false,
  } = options;

  const state = {
    resources: initialResources.map((item) => ({ ...item })),
    staleNextPatch: Boolean(options.staleNextPatch),
    authorityLostOnReload: Boolean(options.authorityLostOnReload),
    writes: 0,
    lastIdempotencyKey: null as string | null,
    lastIfMatch: null as string | null,
    seq: initialResources.length,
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
      case "/v1/occurrences":
      case "/v1/capacity_bookings":
        return route.fulfill({
          json: { results: [], next: null, previous: null },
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
                        branch_id: withOrgScope ? branchId : null,
                        department_id: withOrgScope ? departmentId : null,
                      },
                    },
                  ],
            next: null,
            previous: null,
          },
        });
      case "/v1/branches":
        return route.fulfill({
          json: {
            results: withOrgScope
              ? [
                  {
                    id: branchId,
                    workspace_id: workspace.id,
                    name: { en: "Main Branch", ar: "الفرع الرئيسي" },
                    code: "main",
                    status: "active",
                    version: 1,
                    created_at: workspace.created_at,
                    updated_at: workspace.updated_at,
                  },
                ]
              : [],
            next: null,
            previous: null,
          },
        });
      case "/v1/departments":
        return route.fulfill({
          json: {
            results: withOrgScope
              ? [
                  {
                    id: departmentId,
                    workspace_id: workspace.id,
                    branch_id: branchId,
                    name: { en: "Courts Dept", ar: "قسم الملاعب" },
                    code: "courts",
                    status: "active",
                    version: 1,
                    created_at: workspace.created_at,
                    updated_at: workspace.updated_at,
                  },
                ]
              : [],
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
                name: { en: "Cairo Club", ar: "نادي القاهرة" },
                kind: "physical",
                time_zone: "Africa/Cairo",
                address: null,
                meeting_instructions: null,
                is_public: true,
                branch_id: withOrgScope ? branchId : null,
                department_id: null,
              },
            ],
            next: null,
            previous: null,
          },
        });
      case "/v1/resources": {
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
          const locationFilter = url.searchParams.get("location_id");
          const typeFilter = url.searchParams.get(
            "resource_type",
          ) as ResourceType | null;
          const statusFilter = url.searchParams.get(
            "status",
          ) as ResourceStatus | null;
          const filtered = state.resources.filter((item) => {
            if (locationFilter && item.location_id !== locationFilter) {
              return false;
            }
            if (typeFilter && item.resource_type !== typeFilter) return false;
            if (statusFilter && item.status !== statusFilter) return false;
            return true;
          });
          return route.fulfill({
            json: { results: filtered, next: null, previous: null },
          });
        }
        if (method === "POST") {
          expect(request.headers()["x-csrftoken"]).toBe("synthetic-csrf");
          state.lastIdempotencyKey =
            request.headers()["idempotency-key"] ?? null;
          const body = request.postDataJSON() as {
            location_id: string;
            name: { en?: string; ar?: string };
            code: string;
            resource_type: ResourceType;
            description?: { en?: string; ar?: string };
            branch_id?: string | null;
            department_id?: string | null;
          };
          const normalizedCode = body.code.trim().toLowerCase();
          if (
            state.resources.some(
              (r) =>
                r.location_id === body.location_id && r.code === normalizedCode,
            )
          ) {
            return route.fulfill({
              status: 409,
              json: {
                code: "conflict",
                detail: "Duplicate resource code at this location.",
              },
            });
          }
          state.seq += 1;
          state.writes += 1;
          const created: BookableResourceRecord = {
            id: `r${String(state.seq).padStart(7, "0")}-0000-4000-8000-000000000001`,
            workspace_id: workspace.id,
            location_id: body.location_id,
            name: body.name,
            code: normalizedCode,
            resource_type: body.resource_type,
            description: body.description ?? {},
            status: "active",
            branch_id: body.branch_id ?? null,
            department_id: body.department_id ?? null,
            version: 1,
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
          };
          state.resources.push(created);
          return route.fulfill({
            status: 201,
            headers: { ETag: `"v${created.version}"` },
            json: created,
          });
        }
        return route.fulfill({ status: 405, json: { code: "not_allowed" } });
      }
      case "/v1/api_credentials":
      case "/v1/webhook_endpoints":
      case "/v1/webhook_deliveries":
      case "/v1/appointments":
      case "/v1/providers":
      case "/v1/services":
      case "/v1/provider_assignments":
      case "/v1/memberships":
      case "/v1/staff_invitations":
      case "/v1/schedule_coordination":
      case "/v1/customers":
        return route.fulfill({
          json: { results: [], next: null, previous: null },
        });
      default: {
        const resourceMatch = pathname.match(
          /^\/v1\/resources\/([^/]+)(?:\/(activate|deactivate|archive))?$/,
        );
        if (resourceMatch) {
          const [, resourceId, action] = resourceMatch;
          const item = state.resources.find((r) => r.id === resourceId);
          if (!item) {
            return route.fulfill({
              status: 404,
              json: { code: "not_found" },
            });
          }
          if (!action && method === "GET") {
            return route.fulfill({
              headers: { ETag: `"v${item.version}"` },
              json: item,
            });
          }
          if (!action && method === "PATCH") {
            expect(request.headers()["x-csrftoken"]).toBe("synthetic-csrf");
            state.lastIfMatch = request.headers()["if-match"] ?? null;
            state.lastIdempotencyKey =
              request.headers()["idempotency-key"] ?? null;
            if (state.staleNextPatch) {
              state.staleNextPatch = false;
              item.version += 1;
              return route.fulfill({
                status: 412,
                json: { code: "precondition_failed" },
              });
            }
            if (state.lastIfMatch !== `"v${item.version}"`) {
              return route.fulfill({
                status: 412,
                json: { code: "precondition_failed" },
              });
            }
            const patch =
              request.postDataJSON() as Partial<BookableResourceRecord>;
            Object.assign(item, patch);
            item.version += 1;
            item.updated_at = new Date().toISOString();
            state.writes += 1;
            return route.fulfill({
              headers: { ETag: `"v${item.version}"` },
              json: item,
            });
          }
          if (action && method === "POST") {
            expect(request.headers()["x-csrftoken"]).toBe("synthetic-csrf");
            state.lastIfMatch = request.headers()["if-match"] ?? null;
            state.lastIdempotencyKey =
              request.headers()["idempotency-key"] ?? null;
            if (action === "deactivate" && item.status === "active") {
              item.status = "inactive";
            } else if (action === "activate" && item.status === "inactive") {
              item.status = "active";
            } else if (action === "archive" && item.status !== "archived") {
              item.status = "archived";
            } else {
              return route.fulfill({
                status: 409,
                json: { code: "invalid_state_transition" },
              });
            }
            item.version += 1;
            item.updated_at = new Date().toISOString();
            state.writes += 1;
            return route.fulfill({
              headers: { ETag: `"v${item.version}"` },
              json: item,
            });
          }
        }
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      }
    }
  });

  return state;
}

test("renders localized entitlement notice without authority loss when disabled", async ({
  page,
}) => {
  await page.addInitScript(() => localStorage.setItem("modora.locale", "en"));
  await mockResourcesApi(page, { entitled: false });
  await page.goto("/account/workspace");

  const section = page.locator(".workspace-resources");
  await expect(
    section.getByRole("heading", { name: "Bookable resources" }),
  ).toBeVisible();
  await expect(
    section.getByText("Resource management is not enabled for this workspace."),
  ).toBeVisible();
  // Workspace itself remains visible (no authority loss concealment)
  await expect(page.getByText("Cairo Venue")).toBeVisible();
  await expect(
    section.getByRole("button", { name: "Register resource" }),
  ).toHaveCount(0);
});

test("venue workflow: create court/room/equipment, recover 412 edit, filter, deactivate, activate, and archive via dialog", async ({
  page,
}) => {
  await page.addInitScript(() => localStorage.setItem("modora.locale", "en"));
  const state = await mockResourcesApi(page, {
    entitled: true,
    staleNextPatch: true,
  });
  await page.goto("/account/workspace");

  const section = page.locator(".workspace-resources");
  await expect(
    section.getByText("No bookable resources registered yet."),
  ).toBeVisible();

  // Create pitch-1 (court)
  await section
    .getByLabel("Location", { exact: true })
    .selectOption(locationId);
  await section.getByLabel("Name (English)").fill("Pitch 1");
  await section.getByLabel("Name (Arabic)").fill("ملعب 1");
  await section.getByLabel("Code").fill("pitch-1");
  await section.getByLabel("Resource type").selectOption("court");
  await section.getByRole("button", { name: "Register resource" }).click();
  await expect(
    section.getByText("Bookable resource registered."),
  ).toBeVisible();
  expect(state.lastIdempotencyKey).toBeTruthy();

  // Create room-a (room)
  await section
    .getByLabel("Location", { exact: true })
    .selectOption(locationId);
  await section.getByLabel("Name (English)").fill("Meeting Room A");
  await section.getByLabel("Code").fill("room-a");
  await section.getByLabel("Resource type").selectOption("room");
  await section.getByRole("button", { name: "Register resource" }).click();
  await expect(section.getByText("Meeting Room A")).toBeVisible();

  // Create proj-1 (equipment)
  await section
    .getByLabel("Location", { exact: true })
    .selectOption(locationId);
  await section.getByLabel("Name (English)").fill("Projector 1");
  await section.getByLabel("Code").fill("proj-1");
  await section.getByLabel("Resource type").selectOption("equipment");
  await section.getByRole("button", { name: "Register resource" }).click();
  await expect(section.getByText("Projector 1")).toBeVisible();

  expect(state.resources).toHaveLength(3);

  // Filter by type
  await section.getByLabel("Filter by type").selectOption("court");
  await expect(section.locator(".location-card")).toHaveCount(1);
  await expect(section.getByText("Pitch 1")).toBeVisible();
  await section.getByLabel("Filter by type").selectOption("");
  await expect(section.locator(".location-card")).toHaveCount(3);

  // Edit pitch-1 -> hits 412 stale conflict -> reload -> retry succeeds
  const pitchCard = section.locator(".location-card", { hasText: "Pitch 1" });
  await pitchCard.getByRole("button", { name: "Edit" }).click();
  await section.getByLabel("Name (English)").fill("Pitch 1 Turf");
  await section.getByRole("button", { name: "Save resource" }).click();
  await expect(
    section.getByText(
      "This resource changed elsewhere. Reload the latest version before saving.",
    ),
  ).toBeVisible();
  await section.getByRole("button", { name: "Reload latest resource" }).click();
  await section.getByLabel("Name (English)").fill("Pitch 1 Turf");
  await section.getByRole("button", { name: "Save resource" }).click();
  await expect(section.getByText("Bookable resource updated.")).toBeVisible();
  expect(state.lastIfMatch).toBe('"v2"');

  // Deactivate -> Activate -> Archive via dialog
  const updatedPitch = section.locator(".location-card", {
    hasText: "Pitch 1 Turf",
  });
  await updatedPitch.getByRole("button", { name: "Deactivate" }).click();
  await expect(
    section.getByText("Bookable resource deactivated."),
  ).toBeVisible();
  await expect(
    updatedPitch.getByRole("button", { name: "Activate" }),
  ).toBeVisible();

  await updatedPitch.getByRole("button", { name: "Activate" }).click();
  await expect(section.getByText("Bookable resource activated.")).toBeVisible();

  await updatedPitch.getByRole("button", { name: "Archive" }).click();
  const dialog = section.locator("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Confirm archive" }).click();
  await expect(section.getByText("Bookable resource archived.")).toBeVisible();

  // Archived row renders zero edit/transition buttons
  const archivedPitch = section.locator(".location-card", {
    hasText: "Pitch 1 Turf",
  });
  await expect(archivedPitch.getByText("Archived")).toBeVisible();
  await expect(archivedPitch.getByRole("button")).toHaveCount(0);
});

test("manages resources in Arabic RTL at 320px mobile width without overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 760 });
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  await mockResourcesApi(page, {
    entitled: true,
    withOrgScope: true,
    initialResources: [
      {
        id: "r0000001-0000-4000-8000-000000000001",
        workspace_id: workspace.id,
        location_id: locationId,
        name: { en: "Padel Court 1", ar: "ملعب بادل 1" },
        code: "padel-1",
        resource_type: "court",
        description: { ar: "ملعب مغطى" },
        status: "active",
        branch_id: branchId,
        department_id: departmentId,
        version: 1,
        created_at: workspace.created_at,
        updated_at: workspace.updated_at,
      },
    ],
  });
  await page.goto("/account/workspace");

  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  const section = page.locator(".workspace-resources");
  await expect(
    section.getByRole("heading", { name: "الموارد القابلة للحجز" }),
  ).toBeVisible();
  await expect(section.getByText("ملعب بادل 1")).toBeVisible();

  await section.getByRole("button", { name: "أرشفة" }).click();
  await section
    .locator("dialog")
    .getByRole("button", { name: "تأكيد الأرشفة" })
    .click();
  await expect(
    section.getByText("تمت أرشفة المورد القابل للحجز."),
  ).toBeVisible();

  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );
});

test("scoped staff member sees read-only resources and conceals on 404 authority loss", async ({
  page,
}) => {
  await page.addInitScript(() => localStorage.setItem("modora.locale", "en"));
  const state = await mockResourcesApi(page, {
    entitled: true,
    role: "receptionist",
    withOrgScope: true,
    initialResources: [
      {
        id: "r0000001-0000-4000-8000-000000000001",
        workspace_id: workspace.id,
        location_id: locationId,
        name: { en: "Court Alpha", ar: "ملعب ألفا" },
        code: "court-a",
        resource_type: "court",
        description: {},
        status: "active",
        branch_id: branchId,
        department_id: departmentId,
        version: 1,
        created_at: workspace.created_at,
        updated_at: workspace.updated_at,
      },
    ],
  });
  await page.goto("/account/workspace");

  const section = page.locator(".workspace-resources");
  await expect(
    section.getByText(
      "Showing authorized bookable resources in read-only mode.",
    ),
  ).toBeVisible();
  await expect(section.getByText("Court Alpha")).toBeVisible();
  // Read-only: zero mutation buttons inside resource card and no create form
  await expect(section.locator(".location-card button")).toHaveCount(0);
  await expect(
    section.getByRole("button", { name: "Register resource" }),
  ).toHaveCount(0);

  // Trigger authority loss (404 on reload)
  state.authorityLostOnReload = true;
  await section.getByRole("button", { name: "Reload resources" }).click();
  // Workspace authority lost revalidates and clears/conceals workspace content when denied
  await expect(section.getByText("Court Alpha")).toHaveCount(0);
});
