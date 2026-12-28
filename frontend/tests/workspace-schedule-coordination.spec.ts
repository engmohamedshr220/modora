import { expect, test, type Page } from "@playwright/test";

const workspaceId = "11111111-1111-4111-8111-111111111111";
const providerId = "22222222-2222-4222-8222-222222222222";
const cairoLocId = "33333333-3333-4333-8333-333333333331";
const dubaiLocId = "33333333-3333-4333-8333-333333333332";
const staffMembershipId = "44444444-4444-4444-8444-444444444444";

const workspace = {
  id: workspaceId,
  name: "Cairo Clinic",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-25T09:00:00Z",
  updated_at: "2026-12-25T10:15:00Z",
};

const providerRecord = {
  id: providerId,
  workspace_id: workspaceId,
  membership_id: null,
  display_name: { en: "Dr. Ahmed", ar: "د. أحمد" },
  is_active: true,
  version: 1,
  created_at: "2026-12-25T09:00:00Z",
  updated_at: "2026-12-25T09:00:00Z",
};

async function mockCommonRoutes(page: Page, isOwner = true) {
  await page.route("**/v1/**", (route) => {
    const url = route.request().url();
    if (
      url.includes("/v1/identity/sessions/") ||
      url.includes("/v1/workspaces/owned") ||
      url.includes("/v1/workspaces/current") ||
      url.includes("/v1/workspaces/accessible") ||
      url.includes("/v1/providers") ||
      url.includes("/v1/schedule_coordination") ||
      url.includes("/v1/workspace_plan_access")
    ) {
      return route.fallback();
    }
    return route.fulfill({
      status: 200,
      json: { next: null, previous: null, results: [] },
    });
  });
  await page.route("**/v1/identity/sessions/current", (route) =>
    route.fulfill({
      json: {
        account: {
          email: isOwner ? "owner@example.test" : "staff@example.test",
        },
        idle_expires_at: "2099-01-01T00:15:00Z",
        absolute_expires_at: "2099-01-01T08:00:00Z",
        server_time: "2099-01-01T00:00:00Z",
      },
    }),
  );
  await page.route("**/v1/workspaces/owned", (route) =>
    route.fulfill({ json: { workspace: isOwner ? workspace : null } }),
  );
  await page.route("**/v1/workspaces/current", (route) =>
    route.fulfill({ headers: { ETag: '"v1"' }, json: workspace }),
  );
  await page.route("**/v1/workspaces/accessible**", (route) =>
    route.fulfill({
      json: {
        next: null,
        previous: null,
        results: [
          {
            workspace,
            membership: {
              id: staffMembershipId,
              role: isOwner ? "owner" : "receptionist",
              status: "active",
              branch_id: isOwner
                ? null
                : "aaaa1111-1111-4111-8111-111111111111",
              department_id: null,
              created_at: "2026-12-25T09:00:00Z",
              updated_at: "2026-12-25T09:00:00Z",
            },
          },
        ],
      },
    }),
  );
  await page.route("**/v1/workspace_plan_access", (route) =>
    route.fulfill({ status: 404, json: { code: "not_found" } }),
  );
  await page.route("**/v1/providers**", (route) =>
    route.fulfill({
      json: { next: null, previous: null, results: [providerRecord] },
    }),
  );
}

test("owner loads coordinated multi-location schedule with opaque busy block (EN LTR)", async ({
  page,
}) => {
  await mockCommonRoutes(page, true);
  await page.route("**/v1/schedule_coordination**", (route) =>
    route.fulfill({
      json: {
        provider_id: providerId,
        provider_display_name: { en: "Dr. Ahmed", ar: "د. أحمد" },
        start_date: "2027-01-12",
        end_date: "2027-01-14",
        locations: [
          {
            location_id: cairoLocId,
            location_name: { en: "Cairo Clinic", ar: "عيادة القاهرة" },
            branch_id: null,
            department_id: null,
            time_zone: "Africa/Cairo",
            days: [
              {
                local_date: "2027-01-12",
                effective_hours: [{ start: "09:00", end: "17:00" }],
                has_conflict: true,
              },
            ],
            appointments: [
              {
                id: "99990000-0000-4000-8000-000000000001",
                service_id: "55550000-0000-4000-8000-000000000001",
                status: "confirmed",
                starts_at: "2027-01-12T08:00:00Z",
                ends_at: "2027-01-12T08:30:00Z",
                occupied_start: "2027-01-12T08:00:00Z",
                occupied_end: "2027-01-12T08:30:00Z",
                local_starts_at: "2027-01-12T10:00:00+02:00",
                local_ends_at: "2027-01-12T10:30:00+02:00",
              },
            ],
          },
          {
            location_id: dubaiLocId,
            location_name: { en: "Dubai Clinic", ar: "عيادة دبي" },
            branch_id: null,
            department_id: null,
            time_zone: "Asia/Dubai",
            days: [
              {
                local_date: "2027-01-12",
                effective_hours: [{ start: "10:00", end: "18:00" }],
                has_conflict: false,
              },
            ],
            appointments: [],
          },
        ],
        opaque_busy_intervals: [
          {
            occupied_start: "2027-01-12T10:00:00Z",
            occupied_end: "2027-01-12T10:45:00Z",
            reason: "unavailable",
          },
        ],
      },
    }),
  );

  await page.goto("/account/workspace");
  const coord = page.locator(".workspace-schedule-coordination");
  await coord.getByLabel("Provider").selectOption(providerId);
  await coord
    .getByRole("button", { name: "Load coordinated schedule" })
    .click();

  await expect(coord.locator("bdi", { hasText: "Cairo Clinic" })).toBeVisible();
  await expect(coord.locator("bdi", { hasText: "Dubai Clinic" })).toBeVisible();
  await expect(coord.getByText("Africa/Cairo")).toBeVisible();
  await expect(coord.getByText("Asia/Dubai")).toBeVisible();
  await expect(coord.getByText("Conflict")).toBeVisible();
  await expect(
    coord.getByText("Unavailable (external commitment)"),
  ).toBeVisible();
});

test("Arabic RTL mobile (320px) scoped staff sees only authorized location and opaque block", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 740 });
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  await mockCommonRoutes(page, false);
  await page.route("**/v1/schedule_coordination**", (route) =>
    route.fulfill({
      json: {
        provider_id: providerId,
        provider_display_name: { en: "Dr. Ahmed", ar: "د. أحمد" },
        start_date: "2027-01-12",
        end_date: "2027-01-14",
        locations: [
          {
            location_id: cairoLocId,
            location_name: { en: "Cairo Clinic", ar: "عيادة القاهرة" },
            branch_id: "aaaa1111-1111-4111-8111-111111111111",
            department_id: null,
            time_zone: "Africa/Cairo",
            days: [
              {
                local_date: "2027-01-12",
                effective_hours: [{ start: "09:00", end: "17:00" }],
                has_conflict: true,
              },
            ],
            appointments: [],
          },
        ],
        opaque_busy_intervals: [
          {
            occupied_start: "2027-01-12T10:00:00Z",
            occupied_end: "2027-01-12T10:45:00Z",
            reason: "unavailable",
          },
        ],
      },
    }),
  );

  await page.goto(`/account/workspace?workspace=${workspaceId}`);
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  const coord = page.locator(".workspace-schedule-coordination");
  await coord.getByLabel("مقدم الخدمة").selectOption(providerId);
  await coord.getByRole("button", { name: "عرض الجدول المنسّق" }).click();

  await expect(coord.getByText("عيادة القاهرة")).toBeVisible();
  await expect(coord.getByText("غير متاح (التزام آخر)")).toBeVisible();
  const overflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth >
      document.documentElement.clientWidth,
  );
  expect(overflow).toBe(false);
});
