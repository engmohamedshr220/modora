import { expect, test, type Page } from "@playwright/test";

const workspaceId = "11111111-1111-4111-8111-111111111111";
const branchId = "aaaa1111-1111-4111-8111-111111111111";
const deptId = "bbbb2222-2222-4222-8222-222222222222";
const ownerMembershipId = "22222222-2222-4222-8222-222222222221";
const staffMembershipId = "22222222-2222-4222-8222-222222222222";

const workspace = {
  id: workspaceId,
  name: "Cairo Clinic",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-25T09:00:00Z",
  updated_at: "2026-12-25T10:15:00Z",
};

async function mockOwnerBase(page: Page) {
  await page.route("**/v1/**", (route) => {
    const url = route.request().url();
    if (
      url.includes("/v1/identity/sessions/") ||
      url.includes("/v1/workspaces/owned") ||
      url.includes("/v1/workspaces/current") ||
      url.includes("/v1/workspaces/accessible") ||
      url.includes("/v1/branches") ||
      url.includes("/v1/departments") ||
      url.includes("/v1/memberships") ||
      url.includes("/v1/staff_invitations") ||
      url.includes("/v1/workspace_plan_access")
    ) {
      return route.fallback();
    }
    return route.fulfill({
      status: 200,
      json: { next: null, previous: null, results: [] },
    });
  });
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
              id: ownerMembershipId,
              role: "owner",
              status: "active",
              branch_id: null,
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
}

test("owner manages branches, departments, and scoped team membership (EN LTR)", async ({
  page,
}) => {
  const branches: Array<Record<string, unknown>> = [];
  const departments: Array<Record<string, unknown>> = [];
  const memberships: Array<Record<string, unknown>> = [
    {
      id: ownerMembershipId,
      workspace_id: workspaceId,
      user_id: "99999999-9999-4999-8999-999999999991",
      user_email: "owner@example.test",
      role: "owner",
      status: "active",
      branch_id: null,
      department_id: null,
      revoked_at: null,
      created_at: "2026-12-25T09:00:00Z",
      updated_at: "2026-12-25T09:00:00Z",
    },
    {
      id: staffMembershipId,
      workspace_id: workspaceId,
      user_id: "99999999-9999-4999-8999-999999999992",
      user_email: "desk@example.test",
      role: "receptionist",
      status: "active",
      branch_id: null,
      department_id: null,
      revoked_at: null,
      created_at: "2026-12-25T09:30:00Z",
      updated_at: "2026-12-25T09:30:00Z",
    },
  ];
  const invitations: Array<Record<string, unknown>> = [];

  await mockOwnerBase(page);
  await page.route("**/v1/branches**", (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (req.method() === "GET") {
      return route.fulfill({
        json: { next: null, previous: null, results: branches },
      });
    }
    if (req.method() === "POST" && url.pathname === "/v1/branches") {
      const body = req.postDataJSON() as {
        name: Record<string, string>;
        code: string;
      };
      const item = {
        id: branchId,
        workspace_id: workspaceId,
        name: body.name,
        code: body.code,
        status: "active",
        version: 1,
        created_at: "2026-12-26T10:00:00Z",
        updated_at: "2026-12-26T10:00:00Z",
      };
      branches.push(item);
      return route.fulfill({
        status: 201,
        headers: { ETag: '"v1"' },
        json: item,
      });
    }
    if (req.method() === "POST" && url.pathname.endsWith("/archive")) {
      const target = branches[0];
      target.status = "archived";
      target.version = Number(target.version) + 1;
      return route.fulfill({
        status: 200,
        headers: { ETag: `"v${target.version}"` },
        json: target,
      });
    }
    return route.fallback();
  });

  await page.route("**/v1/departments**", (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (req.method() === "GET") {
      return route.fulfill({
        json: { next: null, previous: null, results: departments },
      });
    }
    if (req.method() === "POST" && url.pathname === "/v1/departments") {
      const body = req.postDataJSON() as {
        branch_id: string;
        name: Record<string, string>;
        code: string;
      };
      const item = {
        id: deptId,
        workspace_id: workspaceId,
        branch_id: body.branch_id,
        name: body.name,
        code: body.code,
        status: "active",
        version: 1,
        created_at: "2026-12-26T10:05:00Z",
        updated_at: "2026-12-26T10:05:00Z",
      };
      departments.push(item);
      return route.fulfill({
        status: 201,
        headers: { ETag: '"v1"' },
        json: item,
      });
    }
    if (req.method() === "POST" && url.pathname.endsWith("/archive")) {
      const target = departments[0];
      target.status = "archived";
      target.version = Number(target.version) + 1;
      return route.fulfill({
        status: 200,
        headers: { ETag: `"v${target.version}"` },
        json: target,
      });
    }
    return route.fallback();
  });

  await page.route("**/v1/memberships**", (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (req.method() === "GET" && url.pathname === "/v1/memberships") {
      return route.fulfill({
        json: { next: null, previous: null, results: memberships },
      });
    }
    if (
      req.method() === "GET" &&
      url.pathname === `/v1/memberships/${staffMembershipId}`
    ) {
      return route.fulfill({
        headers: { ETag: '"membership-v1:staff:1"' },
        json: memberships[1],
      });
    }
    if (
      req.method() === "PATCH" &&
      url.pathname === `/v1/memberships/${staffMembershipId}`
    ) {
      const body = req.postDataJSON() as {
        branch_id?: string | null;
        department_id?: string | null;
      };
      expect(req.headers()["if-match"]).toBe('"membership-v1:staff:1"');
      memberships[1].branch_id = body.branch_id ?? null;
      memberships[1].department_id = body.department_id ?? null;
      return route.fulfill({
        headers: { ETag: '"membership-v1:staff:2"' },
        json: memberships[1],
      });
    }
    return route.fallback();
  });

  await page.route("**/v1/staff_invitations**", (route) =>
    route.fulfill({
      json: { next: null, previous: null, results: invitations },
    }),
  );

  await page.goto("/account/workspace");
  const org = page.locator(".workspace-organization");
  await expect(
    org.getByRole("heading", { name: "Branches & departments" }),
  ).toBeVisible();

  // Create branch
  await org.getByLabel("Name (English)").first().fill("Cairo Branch");
  await org.getByLabel("Code").first().fill("cairo");
  await org.getByRole("button", { name: "Create branch" }).click();
  await expect(org.getByText("Branch created.")).toBeVisible();
  await expect(org.getByText("Cairo Branch").first()).toBeVisible();

  // Create department under branch
  const deptForm = org.locator("form").nth(1);
  await deptForm.getByLabel("Branch").selectOption(branchId);
  await deptForm.getByLabel("Name (English)").fill("Dental");
  await deptForm.getByLabel("Code").fill("dental");
  await deptForm.getByRole("button", { name: "Create department" }).click();
  await expect(org.getByText("Department created.")).toBeVisible();

  // Reload team so branch selector is active and edit member scope
  const team = page.locator(".workspace-team");
  await team.getByRole("button", { name: "Reload team" }).click();
  await team.getByRole("button", { name: "Edit scope" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Branch").selectOption(branchId);
  await dialog.getByLabel("Department").selectOption(deptId);
  await dialog.getByRole("button", { name: "Save scope" }).click();
  await expect(team.getByText("Member scope updated.")).toBeVisible();
  await expect(team.getByText("Cairo Branch / Dental")).toBeVisible();
});

test("Arabic RTL mobile (320px) organization section has zero horizontal overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 740 });
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  await mockOwnerBase(page);
  await page.route("**/v1/branches**", (route) =>
    route.fulfill({
      json: {
        next: null,
        previous: null,
        results: [
          {
            id: branchId,
            workspace_id: workspaceId,
            name: { en: "Cairo Branch", ar: "فرع القاهرة" },
            code: "cairo",
            status: "active",
            version: 1,
            created_at: "2026-12-26T10:00:00Z",
            updated_at: "2026-12-26T10:00:00Z",
          },
        ],
      },
    }),
  );
  await page.route("**/v1/departments**", (route) =>
    route.fulfill({ json: { next: null, previous: null, results: [] } }),
  );
  await page.route("**/v1/memberships**", (route) =>
    route.fulfill({ json: { next: null, previous: null, results: [] } }),
  );
  await page.route("**/v1/staff_invitations**", (route) =>
    route.fulfill({ json: { next: null, previous: null, results: [] } }),
  );

  await page.goto("/account/workspace");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(
    page.getByRole("heading", { name: "الفروع والأقسام" }),
  ).toBeVisible();
  const overflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth >
      document.documentElement.clientWidth,
  );
  expect(overflow).toBe(false);
});

test("scoped staff sees scope badge on account and workspace pages", async ({
  page,
}) => {
  await page.route("**/v1/**", (route) => {
    const url = route.request().url();
    if (
      url.includes("/v1/identity/sessions/") ||
      url.includes("/v1/workspaces/owned") ||
      url.includes("/v1/workspaces/accessible")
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
        account: { email: "scoped@example.test" },
        idle_expires_at: "2099-01-01T00:15:00Z",
        absolute_expires_at: "2099-01-01T08:00:00Z",
        server_time: "2099-01-01T00:00:00Z",
      },
    }),
  );
  await page.route("**/v1/workspaces/owned", (route) =>
    route.fulfill({ json: { workspace: null } }),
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
              role: "receptionist",
              status: "active",
              branch_id: branchId,
              department_id: deptId,
              created_at: "2026-12-25T09:30:00Z",
              updated_at: "2026-12-25T09:30:00Z",
            },
          },
        ],
      },
    }),
  );

  await page.goto("/account");
  await expect(page.getByText("Department")).toBeVisible();
  await page.getByRole("link", { name: "Open workspace" }).click();
  await expect(
    page.getByText("You are viewing this workspace with staff access."),
  ).toBeVisible();
  await expect(page.getByText("Department")).toBeVisible();
});
