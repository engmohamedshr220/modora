import { expect, test, type Page } from "@playwright/test";

const workspace = {
  id: "c954be4e-e891-4345-9191-b4084a057bb3",
  name: "Medical Center",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-27T10:00:00Z",
  updated_at: "2026-12-27T10:00:00Z",
};

const session = {
  account: { email: "owner@example.com" },
  idle_expires_at: "2099-01-01T00:15:00Z",
  absolute_expires_at: "2099-01-01T08:00:00Z",
  server_time: "2099-01-01T00:00:00Z",
};

const BRANCH_CAIRO = "10000000-0000-4000-8000-000000000001";
const BRANCH_ALEX = "10000000-0000-4000-8000-000000000002";
const DEPT_CARDIO = "20000000-0000-4000-8000-000000000001";
const DEPT_INTERNAL = "20000000-0000-4000-8000-000000000002";
const DEPT_DENTAL = "20000000-0000-4000-8000-000000000003";
const PROV_SALMA = "30000000-0000-4000-8000-000000000001";
const PROV_OMAR = "30000000-0000-4000-8000-000000000002";

const sampleBranches = [
  {
    id: BRANCH_CAIRO,
    workspace_id: workspace.id,
    name: { en: "Cairo", ar: "القاهرة" },
    code: "cairo",
    status: "active",
    version: 1,
    created_at: "2026-12-27T10:00:00Z",
    updated_at: "2026-12-27T10:00:00Z",
  },
  {
    id: BRANCH_ALEX,
    workspace_id: workspace.id,
    name: { en: "Alexandria", ar: "الإسكندرية" },
    code: "alex",
    status: "active",
    version: 1,
    created_at: "2026-12-27T10:00:00Z",
    updated_at: "2026-12-27T10:00:00Z",
  },
];

const sampleDepartments = [
  {
    id: DEPT_CARDIO,
    workspace_id: workspace.id,
    branch_id: BRANCH_CAIRO,
    name: { en: "Cardiology", ar: "القلب" },
    code: "cardiology",
    status: "active",
    version: 1,
    created_at: "2026-12-27T10:00:00Z",
    updated_at: "2026-12-27T10:00:00Z",
  },
  {
    id: DEPT_INTERNAL,
    workspace_id: workspace.id,
    branch_id: BRANCH_CAIRO,
    name: { en: "Internal Medicine", ar: "الباطنة" },
    code: "internal-med",
    status: "active",
    version: 1,
    created_at: "2026-12-27T10:00:00Z",
    updated_at: "2026-12-27T10:00:00Z",
  },
  {
    id: DEPT_DENTAL,
    workspace_id: workspace.id,
    branch_id: BRANCH_ALEX,
    name: { en: "Dental", ar: "الأسنان" },
    code: "dental",
    status: "active",
    version: 1,
    created_at: "2026-12-27T10:00:00Z",
    updated_at: "2026-12-27T10:00:00Z",
  },
];

const sampleProviders = [
  {
    id: PROV_SALMA,
    workspace_id: workspace.id,
    membership_id: null,
    display_name: { en: "Dr. Salma", ar: "د. سلمى" },
    is_active: true,
    version: 1,
    created_at: "2026-12-27T10:00:00Z",
    updated_at: "2026-12-27T10:00:00Z",
  },
  {
    id: PROV_OMAR,
    workspace_id: workspace.id,
    membership_id: null,
    display_name: { en: "Dr. Omar", ar: "د. عمر" },
    is_active: true,
    version: 1,
    created_at: "2026-12-27T10:00:00Z",
    updated_at: "2026-12-27T10:00:00Z",
  },
];

type DeptAssignmentState = {
  id: string;
  workspace_id: string;
  provider_id: string;
  branch_id: string;
  department_id: string;
  is_primary: boolean;
  version: number;
  created_at: string;
  updated_at: string;
};

type FixtureOptions = {
  branches?: typeof sampleBranches;
  departments?: typeof sampleDepartments;
  initialDeptAssignments?: DeptAssignmentState[];
  providerListStatus?: number;
};

async function setupFixture(page: Page, options: FixtureOptions = {}) {
  const branches = options.branches ?? sampleBranches;
  const departments = options.departments ?? sampleDepartments;
  const deptAssignments = new Map<string, DeptAssignmentState>(
    (options.initialDeptAssignments ?? []).map((item) => [
      item.id,
      { ...item },
    ]),
  );
  const providerFilterQueries: string[] = [];
  const patchIfMatchHeaders: string[] = [];
  let nextSeq = deptAssignments.size + 1;

  await page.route("**/v1/identity/sessions/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    await route.fulfill({
      json: path.endsWith("/csrf") ? { csrf_token: "synthetic" } : session,
    });
  });

  await page.route("**/v1/workspaces/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/owned")) {
      await route.fulfill({ json: { workspace } });
      return;
    }
    await route.fulfill({
      json: workspace,
      headers: { ETag: `"workspace-v1:${workspace.id}:2026-12-27T10:00:00Z"` },
    });
  });

  await page.route("**/v1/profile", async (route) => {
    await route.fulfill({ status: 404, json: { code: "not_found" } });
  });
  await page.route("**/v1/services**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/locations**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/api_credentials**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/webhook_endpoints**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/webhook_deliveries**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/provider_assignments**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });

  await page.route("**/v1/branches**", async (route) => {
    await route.fulfill({
      json: { results: branches, next: null, previous: null },
    });
  });

  await page.route("**/v1/departments**", async (route) => {
    const url = new URL(route.request().url());
    const branchId = url.searchParams.get("branch_id");
    const results = branchId
      ? departments.filter((dept) => dept.branch_id === branchId)
      : departments;
    await route.fulfill({
      json: { results, next: null, previous: null },
    });
  });

  await page.route("**/v1/providers**", async (route) => {
    if (options.providerListStatus && options.providerListStatus !== 200) {
      await route.fulfill({
        status: options.providerListStatus,
        json: { code: "not_found" },
      });
      return;
    }
    const url = new URL(route.request().url());
    const branchId = url.searchParams.get("branch_id");
    const departmentId = url.searchParams.get("department_id");
    if (branchId || departmentId) {
      providerFilterQueries.push(url.search);
    }
    const results = sampleProviders.filter((provider) => {
      if (!branchId && !departmentId) return true;
      return Array.from(deptAssignments.values()).some(
        (item) =>
          item.provider_id === provider.id &&
          (!branchId || item.branch_id === branchId) &&
          (!departmentId || item.department_id === departmentId),
      );
    });
    await route.fulfill({
      json: { results, next: null, previous: null },
    });
  });

  await page.route("**/v1/department_provider_assignments**", async (route) => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    const path = url.pathname;

    if (path === "/v1/department_provider_assignments" && method === "GET") {
      await route.fulfill({
        json: {
          results: Array.from(deptAssignments.values()),
          next: null,
          previous: null,
        },
      });
      return;
    }

    if (path === "/v1/department_provider_assignments" && method === "POST") {
      const body = route.request().postDataJSON() as {
        provider_id: string;
        branch_id: string;
        department_id: string;
        is_primary?: boolean;
      };
      const duplicate = Array.from(deptAssignments.values()).some(
        (item) =>
          item.provider_id === body.provider_id &&
          item.department_id === body.department_id,
      );
      if (duplicate) {
        await route.fulfill({ status: 409, json: { code: "conflict" } });
        return;
      }
      if (body.is_primary) {
        for (const [key, item] of deptAssignments.entries()) {
          if (item.provider_id === body.provider_id && item.is_primary) {
            deptAssignments.set(key, {
              ...item,
              is_primary: false,
              version: item.version + 1,
              updated_at: "2026-12-27T11:00:00Z",
            });
          }
        }
      }
      const id = `40000000-0000-4000-8000-${String(nextSeq++).padStart(12, "0")}`;
      const record: DeptAssignmentState = {
        id,
        workspace_id: workspace.id,
        provider_id: body.provider_id,
        branch_id: body.branch_id,
        department_id: body.department_id,
        is_primary: Boolean(body.is_primary),
        version: 1,
        created_at: "2026-12-27T11:00:00Z",
        updated_at: "2026-12-27T11:00:00Z",
      };
      deptAssignments.set(id, record);
      await route.fulfill({
        status: 201,
        json: record,
        headers: { ETag: '"v1"' },
      });
      return;
    }

    const id = path.split("/").pop() ?? "";
    const existing = deptAssignments.get(id);
    if (!existing) {
      await route.fulfill({ status: 404, json: { code: "not_found" } });
      return;
    }

    if (method === "PATCH") {
      const ifMatch = route.request().headers()["if-match"] ?? "";
      patchIfMatchHeaders.push(ifMatch);
      if (ifMatch !== `"v${existing.version}"`) {
        await route.fulfill({
          status: 412,
          json: { code: "precondition_failed" },
        });
        return;
      }
      const body = route.request().postDataJSON() as { is_primary: boolean };
      if (body.is_primary) {
        for (const [key, item] of deptAssignments.entries()) {
          if (
            item.provider_id === existing.provider_id &&
            item.id !== existing.id &&
            item.is_primary
          ) {
            deptAssignments.set(key, {
              ...item,
              is_primary: false,
              version: item.version + 1,
              updated_at: "2026-12-27T11:05:00Z",
            });
          }
        }
      }
      const updated: DeptAssignmentState = {
        ...existing,
        is_primary: body.is_primary,
        version: existing.version + 1,
        updated_at: "2026-12-27T11:05:00Z",
      };
      deptAssignments.set(id, updated);
      await route.fulfill({
        json: updated,
        headers: { ETag: `"v${updated.version}"` },
      });
      return;
    }

    if (method === "DELETE") {
      deptAssignments.delete(id);
      await route.fulfill({ status: 204, body: "" });
    }
  });

  return {
    providerFilterQueries,
    patchIfMatchHeaders,
    externalBumpVersion: (id: string) => {
      const item = deptAssignments.get(id);
      if (!item) return;
      deptAssignments.set(id, {
        ...item,
        version: item.version + 1,
      });
    },
  };
}

async function expectNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => {
    const doc = document.documentElement;
    return doc.scrollWidth > doc.clientWidth;
  });
  expect(overflow).toBe(false);
}

test.describe("workspace department provider assignments", () => {
  test("assigns primary/secondary departments, handles 409 duplicate, promotes with If-Match, filters providers, handles 412 reload, and removes assignment in EN", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    const api = await setupFixture(page);

    await page.goto("/account/workspace");
    const section = page.getByRole("region", {
      name: "Providers & assignments",
    });
    await expect(section).toBeVisible();
    await expect(
      section.getByText("No department assignments yet."),
    ).toBeVisible();

    // Assign Dr. Salma to Cairo / Cardiology as primary
    await section.locator("#dept-assign-provider").selectOption(PROV_SALMA);
    await section.locator("#dept-assign-branch").selectOption(BRANCH_CAIRO);
    await section.locator("#dept-assign-department").selectOption(DEPT_CARDIO);
    await section.getByLabel("Primary department").check();
    await section.getByRole("button", { name: "Assign to department" }).click();

    await expect(
      section.getByText("Provider assigned to department."),
    ).toBeVisible();
    const deptList = section.getByRole("list", {
      name: "Department assignments",
    });
    const cardioItem = deptList.locator("li", {
      hasText: "Dr. Salma — Cairo / Cardiology",
    });
    await expect(cardioItem).toBeVisible();
    await expect(
      cardioItem.getByText("Primary", { exact: true }),
    ).toBeVisible();

    // Duplicate assignment returns 409 conflict alert
    await section.getByRole("button", { name: "Assign to department" }).click();
    await expect(
      section.getByText(
        "This provider is already assigned to that department.",
      ),
    ).toBeVisible();

    // Assign Dr. Salma to Cairo / Internal Medicine as secondary
    await section
      .locator("#dept-assign-department")
      .selectOption(DEPT_INTERNAL);
    await section.getByRole("button", { name: "Assign to department" }).click();
    const internalItem = deptList.locator("li", {
      hasText: "Dr. Salma — Cairo / Internal Medicine",
    });
    await expect(internalItem).toBeVisible();
    await expect(
      internalItem.getByText("Primary", { exact: true }),
    ).toHaveCount(0);

    // Filter providers by branch & department
    await section.locator("#provider-filter-branch").selectOption(BRANCH_CAIRO);
    await section
      .locator("#provider-filter-department")
      .selectOption(DEPT_CARDIO);
    await expect(
      section
        .getByRole("list", { name: "Providers & assignments" })
        .getByText("Dr. Salma"),
    ).toBeVisible();
    await expect(
      section
        .getByRole("list", { name: "Providers & assignments" })
        .getByText("Dr. Omar"),
    ).toHaveCount(0);
    expect(
      api.providerFilterQueries.some(
        (query) =>
          query.includes(`branch_id=${BRANCH_CAIRO}`) &&
          query.includes(`department_id=${DEPT_CARDIO}`),
      ),
    ).toBe(true);

    // Clear filter so both providers show again
    await section.getByRole("button", { name: "Clear filters" }).click();
    await expect(
      section
        .getByRole("list", { name: "Providers & assignments" })
        .getByText("Dr. Omar"),
    ).toBeVisible();

    // Promote Internal Medicine to primary (PATCH with If-Match: "v1")
    await internalItem.getByRole("button", { name: "Set as primary" }).click();
    await expect(
      section.getByText("Department assignment updated."),
    ).toBeVisible();
    await expect(
      internalItem.getByText("Primary", { exact: true }),
    ).toBeVisible();
    await expect(cardioItem.getByText("Primary", { exact: true })).toHaveCount(
      0,
    );
    expect(api.patchIfMatchHeaders[0]).toBe('"v1"');

    // Remove Cardiology assignment
    await cardioItem
      .getByRole("button", { name: "Remove", exact: true })
      .click();
    await cardioItem.getByRole("button", { name: "Confirm removal" }).click();
    await expect(
      section.getByText("Department assignment removed."),
    ).toBeVisible();
    await expect(cardioItem).toHaveCount(0);

    // Simulate 412 stale ETag on primary toggle and recover via Reload
    api.externalBumpVersion("40000000-0000-4000-8000-000000000002");
    await internalItem.getByRole("button", { name: "Remove primary" }).click();
    await expect(
      section.getByText(
        "This department assignment was updated elsewhere. Reload to see the latest version.",
      ),
    ).toBeVisible();
    await section.getByRole("button", { name: "Reload assignments" }).click();
    await internalItem.getByRole("button", { name: "Remove primary" }).click();
    await expect(
      internalItem.getByText("Primary", { exact: true }),
    ).toHaveCount(0);

    await expectNoHorizontalOverflow(page);
  });

  test("renders Arabic RTL layout at 320px and 1280px with zero horizontal overflow", async ({
    page,
  }) => {
    await page.addInitScript(() => {
      localStorage.setItem("modora.locale", "ar");
    });
    await setupFixture(page, {
      initialDeptAssignments: [
        {
          id: "40000000-0000-4000-8000-000000000010",
          workspace_id: workspace.id,
          provider_id: PROV_SALMA,
          branch_id: BRANCH_CAIRO,
          department_id: DEPT_CARDIO,
          is_primary: true,
          version: 1,
          created_at: "2026-12-27T10:00:00Z",
          updated_at: "2026-12-27T10:00:00Z",
        },
        {
          id: "40000000-0000-4000-8000-000000000011",
          workspace_id: workspace.id,
          provider_id: PROV_SALMA,
          branch_id: BRANCH_ALEX,
          department_id: DEPT_DENTAL,
          is_primary: false,
          version: 1,
          created_at: "2026-12-27T10:05:00Z",
          updated_at: "2026-12-27T10:05:00Z",
        },
      ],
    });

    for (const width of [320, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto("/account/workspace");
      await expect(page.locator("html")).toHaveAttribute("lang", "ar");
      await expect(page.locator("html")).toHaveAttribute("dir", "rtl");

      const section = page.getByRole("region", {
        name: "مقدّمو الخدمة والتعيينات",
      });
      await expect(section).toBeVisible();
      const deptList = section.getByRole("list", { name: "تعيينات الأقسام" });
      await expect(
        deptList.getByText("د. سلمى — القاهرة / القلب"),
      ).toBeVisible();
      await expect(deptList.getByText("أساسي", { exact: true })).toBeVisible();
      await expectNoHorizontalOverflow(page);
    }
  });

  test("degrades gracefully for solo workspace with zero branches or departments", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await setupFixture(page, { branches: [], departments: [] });

    await page.goto("/account/workspace");
    const section = page.getByRole("region", {
      name: "Providers & assignments",
    });
    await expect(section).toBeVisible();
    await expect(
      section.getByText(
        "No active branches or departments are configured yet. Create them in Organization settings to assign providers to departments.",
      ),
    ).toBeVisible();
    await expect(section.locator("#dept-assign-branch")).toHaveCount(0);
    await expect(section.locator("#provider-filter-branch")).toHaveCount(0);
  });

  test("conceals workspace providers immediately on 404 authority loss", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await setupFixture(page, { providerListStatus: 404 });

    await page.goto("/account/workspace");
    await expect(
      page.getByRole("region", { name: "Providers & assignments" }),
    ).toHaveCount(0);
  });
});
