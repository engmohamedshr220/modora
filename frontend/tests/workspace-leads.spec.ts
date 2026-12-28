import { expect, test, type Page } from "@playwright/test";

const workspace = {
  id: "c954be4e-e891-4345-9191-b4084a057bb3",
  name: "Clinic",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-23T10:00:00Z",
  updated_at: "2026-12-23T10:00:00Z",
};

const session = {
  account: { email: "owner@example.com" },
  idle_expires_at: "2099-01-01T00:15:00Z",
  absolute_expires_at: "2099-01-01T08:00:00Z",
  server_time: "2099-01-01T00:00:00Z",
};

type Lead = {
  id: string;
  workspace_id: string;
  branch_id: string | null;
  department_id: string | null;
  full_name: string;
  email: string | null;
  phone: string | null;
  source: "manual" | "referral" | "website" | "social" | "phone" | "other";
  notes: string | null;
  assignee_membership_id: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

async function setupFixture(
  page: Page,
  initial: Lead[] = [],
  role?: "provider",
  entitlementDisabled = false,
) {
  const leads = new Map(initial.map((lead) => [lead.id, { ...lead }]));
  let nextId = 1;
  let forceStale = false;
  let lastListQuery = "";
  let delayedMutation: {
    method: string;
    path: string;
    started: () => void;
    gate: Promise<void>;
  } | null = null;

  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const { pathname } = url;
    const method = request.method();
    if (
      delayedMutation &&
      delayedMutation.method === method &&
      delayedMutation.path === pathname
    ) {
      const pending = delayedMutation;
      pending.started();
      await pending.gate;
      if (delayedMutation === pending) delayedMutation = null;
    }

    if (pathname === "/v1/identity/sessions/current") {
      await route.fulfill({ json: session });
      return;
    }
    if (pathname === "/v1/identity/sessions/csrf") {
      await route.fulfill({ json: { csrf_token: "synthetic-csrf" } });
      return;
    }
    if (pathname === "/v1/workspaces/owned") {
      await route.fulfill({ json: { workspace } });
      return;
    }
    if (pathname === "/v1/workspaces/accessible") {
      await route.fulfill({
        json: {
          results: role
            ? [
                {
                  workspace,
                  membership: {
                    id: "membership-provider",
                    role,
                    branch_id: null,
                    department_id: null,
                    status: "active",
                  },
                },
              ]
            : [],
          next: null,
          previous: null,
        },
      });
      return;
    }
    if (pathname === "/v1/workspaces/current") {
      await route.fulfill({
        json: workspace,
        headers: { ETag: '"workspace-v1"' },
      });
      return;
    }
    if (pathname === "/v1/workspace_plan_access") {
      await route.fulfill({
        json: {
          workspace_id: workspace.id,
          plan_tier: "starter",
          commercial_status: "active",
          commercial_notice: { en: "", ar: "" },
          version: "v1",
          limit_reached: false,
          upgrade_needed: false,
          modules: [],
        },
        headers: { ETag: '"plan-v1"' },
      });
      return;
    }
    if (pathname === "/v1/pipeline") {
      await route.fulfill({
        json: {
          version: 0,
          stages: [
            {
              code: "qualified",
              label_en: "Qualified",
              label_ar: "مؤهلة",
              kind: "open",
              state: "active",
              position: 0,
            },
          ],
        },
        headers: { ETag: '"v0"' },
      });
      return;
    }
    if (pathname === "/v1/deals") {
      await route.fulfill({
        json: { results: [], next: null, previous: null },
      });
      return;
    }
    if (pathname === "/v1/leads" && method === "GET") {
      lastListQuery = url.search;
      if (entitlementDisabled) {
        await route.fulfill({
          status: 403,
          json: { code: "entitlement_required" },
        });
        return;
      }
      await route.fulfill({
        json: {
          results: Array.from(leads.values()),
          next: null,
          previous: null,
        },
      });
      return;
    }
    if (pathname === "/v1/leads" && method === "POST") {
      const input = request.postDataJSON() as Record<string, unknown>;
      const created: Lead = {
        id: `lead-${nextId++}`,
        workspace_id: workspace.id,
        branch_id: (input.branch_id as string | null) ?? null,
        department_id: (input.department_id as string | null) ?? null,
        full_name: input.full_name as string,
        email: (input.email as string | null) ?? null,
        phone: (input.phone as string | null) ?? null,
        source: (input.source as Lead["source"]) ?? "manual",
        notes: (input.notes as string | null) ?? null,
        assignee_membership_id:
          (input.assignee_membership_id as string | null) ?? null,
        version: 1,
        created_at: "2026-12-27T10:00:00Z",
        updated_at: "2026-12-27T10:00:00Z",
      };
      leads.set(created.id, created);
      await route.fulfill({
        status: 201,
        json: {
          id: created.id,
          workspace_id: workspace.id,
          version: 1,
          created_at: created.created_at,
          updated_at: created.updated_at,
        },
        headers: { ETag: '"v1"', Location: `/v1/leads/${created.id}` },
      });
      return;
    }
    if (pathname.startsWith("/v1/leads/")) {
      const id = pathname.split("/").at(-1) ?? "";
      const lead = leads.get(id);
      if (!lead) {
        await route.fulfill({ status: 404, json: { code: "not_found" } });
        return;
      }
      if (method === "GET") {
        await route.fulfill({
          json: lead,
          headers: { ETag: `"v${lead.version}"` },
        });
        return;
      }
      if (method === "PATCH") {
        if (forceStale) {
          forceStale = false;
          lead.full_name = "Updated elsewhere";
          lead.version += 1;
          leads.set(id, lead);
          await route.fulfill({
            status: 412,
            json: { code: "precondition_failed" },
          });
          return;
        }
        const input = request.postDataJSON() as Partial<Lead>;
        Object.assign(lead, input, {
          email: input.email ?? null,
          phone: input.phone ?? null,
          assignee_membership_id: input.assignee_membership_id ?? null,
          version: lead.version + 1,
          updated_at: "2026-12-27T10:05:00Z",
        });
        leads.set(id, lead);
        await route.fulfill({
          json: lead,
          headers: { ETag: `"v${lead.version}"` },
        });
        return;
      }
    }
    if (pathname === "/v1/lead_assignees") {
      const branchId = url.searchParams.get("branch_id");
      const departmentId = url.searchParams.get("department_id");
      const visible = url.searchParams.has("visible");
      const results = visible
        ? url.searchParams.has("cursor")
          ? [{ id: "membership-branch-2", label: "south@example.com" }]
          : [{ id: "membership-branch-1", label: "north@example.com" }]
        : branchId === "branch-2"
          ? [{ id: "membership-branch-2", label: "south@example.com" }]
          : departmentId === "department-1"
            ? [
                { id: "membership-branch-1", label: "north@example.com" },
                { id: "membership-department-1", label: "sales@example.com" },
              ]
            : [{ id: "membership-branch-1", label: "north@example.com" }];
      await route.fulfill({
        json: {
          results,
          next:
            visible && !url.searchParams.has("cursor")
              ? "/v1/lead_assignees?limit=100&visible=1&cursor=next-page"
              : null,
          previous: null,
        },
      });
      return;
    }
    if (pathname === "/v1/branches" || pathname === "/v1/departments") {
      await route.fulfill({
        json: {
          results:
            pathname === "/v1/branches"
              ? [
                  { id: "branch-1", name: { en: "North", ar: "الشمال" } },
                  { id: "branch-2", name: { en: "South", ar: "الجنوب" } },
                ]
              : [{ id: "department-1", name: { en: "Sales", ar: "المبيعات" } }],
          next: null,
          previous: null,
        },
      });
      return;
    }
    if (pathname === "/v1/customer_identity_policy") {
      await route.fulfill({ status: 404, json: { code: "not_found" } });
      return;
    }
    await route.fulfill({
      json: { results: [], next: null, previous: null },
    });
  });

  return {
    delayMutation(method: string, path: string) {
      let started!: () => void;
      let release!: () => void;
      const startedPromise = new Promise<void>((resolve) => {
        started = resolve;
      });
      const gate = new Promise<void>((resolve) => {
        release = resolve;
      });
      delayedMutation = { method, path, started, gate };
      return { started: startedPromise, release };
    },
    lastListQuery() {
      return lastListQuery;
    },
    externalUpdate(id: string) {
      forceStale = true;
      return id;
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

test.describe("workspace scoped sales leads", () => {
  test("retries branch choices after the shared read limit clears", async ({
    page,
  }) => {
    await setupFixture(page);
    let attempts = 0;
    const until = Date.now() + 600;
    await page.route("**/v1/branches?**", async (route) => {
      attempts += 1;
      if (Date.now() < until) {
        await route.fulfill({
          status: 429,
          headers: { "Retry-After": "1" },
          json: { code: "rate_limited" },
        });
      } else {
        await route.fallback();
      }
    });
    await page.goto("/account/workspace");
    const leadPanel = page.getByRole("region", { name: "Leads" });
    await expect(
      leadPanel
        .getByLabel("Branch")
        .first()
        .locator('option[value="branch-1"]'),
    ).toHaveCount(1);
    expect(attempts).toBeGreaterThan(1);
  });
  test("creates, opens, edits a lead and reloads a stale edit", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const api = await setupFixture(page);
    await page.goto("/account/workspace");

    const section = page.getByRole("region", { name: "Leads" });
    await expect(section).toBeVisible();
    await section.getByLabel("Full name").fill("Mona Hassan");
    await section.getByLabel("Email").fill("δοκιμή@example.com");
    await section
      .getByRole("textbox", { name: "Phone", exact: true })
      .fill("+201012345678");
    await section
      .locator("form")
      .first()
      .getByLabel("Assignee")
      .selectOption("membership-branch-1");
    await section.getByRole("button", { name: "Add lead" }).click();
    await expect(section.getByText("Lead added.")).toBeVisible();
    await expect(section.getByText("Mona Hassan").first()).toBeVisible();

    await section.getByLabel("Full name").last().fill("Mona Local Edit");
    api.externalUpdate("lead-1");
    await section.getByRole("button", { name: "Save changes" }).click();
    await expect(
      section.getByText(
        "This lead changed elsewhere. Reload it before saving.",
      ),
    ).toBeVisible();
    await section.getByRole("button", { name: "Reload lead" }).click();
    await expect(section.getByLabel("Full name").last()).toHaveValue(
      "Updated elsewhere",
    );
  });

  test("keeps the newer selection after a delayed edit response", async ({
    page,
  }) => {
    const first: Lead = {
      id: "lead-first",
      workspace_id: workspace.id,
      branch_id: null,
      department_id: null,
      full_name: "First inquiry",
      email: "first@example.com",
      phone: null,
      source: "manual",
      notes: null,
      assignee_membership_id: null,
      version: 1,
      created_at: "2026-12-27T10:00:00Z",
      updated_at: "2026-12-27T10:00:00Z",
    };
    const second = { ...first, id: "lead-second", full_name: "Second inquiry" };
    const api = await setupFixture(page, [first, second]);
    await page.goto(`/account/workspace?workspace=${workspace.id}`);

    const section = page.getByRole("region", { name: "Leads" });
    await section.getByRole("button", { name: "Open" }).first().click();
    await section.getByLabel("Full name").last().fill("First edited");
    const delayed = api.delayMutation("PATCH", "/v1/leads/lead-first");
    await section.getByRole("button", { name: "Save changes" }).click();
    await delayed.started;
    await section.getByRole("button", { name: "Open" }).nth(1).click();
    await expect(
      section.locator(".workspace-leads-detail").getByRole("heading", {
        name: "Second inquiry",
      }),
    ).toBeVisible();
    delayed.release();
    await expect(section.getByLabel("Full name").last()).toHaveValue(
      "Second inquiry",
    );
  });

  test("keeps the current selection after a delayed create response", async ({
    page,
  }) => {
    const existing: Lead = {
      id: "lead-existing",
      workspace_id: workspace.id,
      branch_id: null,
      department_id: null,
      full_name: "Existing inquiry",
      email: "existing@example.com",
      phone: null,
      source: "manual",
      notes: null,
      assignee_membership_id: null,
      version: 1,
      created_at: "2026-12-27T10:00:00Z",
      updated_at: "2026-12-27T10:00:00Z",
    };
    const api = await setupFixture(page, [existing]);
    await page.goto(`/account/workspace?workspace=${workspace.id}`);
    const section = page.getByRole("region", { name: "Leads" });
    await section.getByLabel("Full name").first().fill("Pending new inquiry");
    await section.getByLabel("Email").first().fill("pending@example.com");
    const delayed = api.delayMutation("POST", "/v1/leads");
    await section.getByRole("button", { name: "Add lead" }).click();
    await delayed.started;
    await section.getByRole("button", { name: "Open" }).click();
    await expect(
      section.locator(".workspace-leads-detail").getByRole("heading", {
        name: "Existing inquiry",
      }),
    ).toBeVisible();
    delayed.release();
    await expect(section.getByLabel("Full name").last()).toHaveValue(
      "Existing inquiry",
    );
  });

  test("renders Arabic RTL at 320px without horizontal overflow", async ({
    page,
  }) => {
    await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
    await setupFixture(page);
    for (const width of [320, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto("/account/workspace");
      await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
      await expect(
        page.getByRole("region", { name: "العملاء المحتملون" }),
      ).toBeVisible();
      await expectNoHorizontalOverflow(page);
    }
  });

  test("keeps provider lead details read-only", async ({ page }) => {
    await setupFixture(
      page,
      [
        {
          id: "lead-provider-view",
          workspace_id: workspace.id,
          branch_id: null,
          department_id: null,
          full_name: "Mona Hassan",
          email: "mona@example.com",
          phone: null,
          source: "referral",
          notes: "Asked about a consultation.",
          assignee_membership_id: "membership-branch-1",
          version: 1,
          created_at: "2026-12-27T10:00:00Z",
          updated_at: "2026-12-27T10:00:00Z",
        },
      ],
      "provider",
    );
    await page.goto(`/account/workspace?workspace=${workspace.id}`);

    const section = page.getByRole("region", { name: "Leads" });
    await expect(section).toBeVisible();
    await expect(
      section.getByRole("button", { name: "Add lead" }),
    ).not.toBeVisible();
    const assigneeFilter = section.getByLabel("Assignee").first();
    await expect(
      assigneeFilter.locator('option[value="unassigned"]'),
    ).toHaveCount(1);
    await expect(
      assigneeFilter.locator('option[value="membership-branch-1"]'),
    ).toHaveCount(1);
    await section.getByRole("button", { name: "Open" }).click();
    await expect(
      section.getByText("Asked about a consultation."),
    ).toBeVisible();
    await expect(
      section.getByRole("button", { name: "Save changes" }),
    ).not.toBeVisible();
  });

  test("filters by visible branch assignees independent of create scope", async ({
    page,
  }) => {
    const lead: Lead = {
      id: "lead-south",
      workspace_id: workspace.id,
      branch_id: "branch-2",
      department_id: null,
      full_name: "South inquiry",
      email: "south-lead@example.com",
      phone: null,
      source: "manual",
      notes: null,
      assignee_membership_id: "membership-branch-2",
      version: 1,
      created_at: "2026-12-27T10:00:00Z",
      updated_at: "2026-12-27T10:00:00Z",
    };
    const api = await setupFixture(page, [lead]);
    const visibleAssignees = page.waitForResponse((response) => {
      const url = new URL(response.url());
      return (
        url.pathname === "/v1/lead_assignees" && url.searchParams.has("visible")
      );
    });
    await page.goto(`/account/workspace?workspace=${workspace.id}`);
    expect((await (await visibleAssignees).json()).results).not.toContainEqual({
      id: "membership-branch-2",
      label: "south@example.com",
    });
    const section = page.getByRole("region", { name: "Leads" });
    const filter = section.getByLabel("Assignee").first();
    await section.getByRole("button", { name: "Load more assignees" }).click();
    await expect(
      filter.locator('option[value="membership-branch-2"]'),
    ).toHaveCount(1);
    const createBranch = section.locator("form").first().getByLabel("Branch");
    await expect(createBranch).toHaveValue("");

    const filtered = page.waitForResponse((response) => {
      const url = new URL(response.url());
      return (
        url.pathname === "/v1/leads" &&
        url.searchParams.get("assignee_membership_id") === "membership-branch-2"
      );
    });
    await filter.selectOption("membership-branch-2");
    await filtered;
    expect(api.lastListQuery()).toContain(
      "assignee_membership_id=membership-branch-2",
    );
  });

  test("keeps create scope and edit assignee scope independent", async ({
    page,
  }) => {
    const lead: Lead = {
      id: "lead-north",
      workspace_id: workspace.id,
      branch_id: "branch-1",
      department_id: "department-1",
      full_name: "North inquiry",
      email: "north@example.com",
      phone: null,
      source: "referral",
      notes: null,
      assignee_membership_id: "membership-department-1",
      version: 1,
      created_at: "2026-12-27T10:00:00Z",
      updated_at: "2026-12-27T10:00:00Z",
    };
    await setupFixture(page, [lead]);
    await page.goto(`/account/workspace?workspace=${workspace.id}`);

    const section = page.getByRole("region", { name: "Leads" });
    const createForm = section.locator("form").first();
    await createForm.getByLabel("Branch").selectOption("branch-2");
    await createForm.getByLabel("Assignee").selectOption("membership-branch-2");
    await section.getByRole("button", { name: "Open" }).click();

    await expect(createForm.getByLabel("Branch")).toHaveValue("branch-2");
    await expect(createForm.getByLabel("Assignee")).toHaveValue(
      "membership-branch-2",
    );
    const editForm = section.locator("form").last();
    await expect(editForm.getByLabel("Assignee")).toHaveValue(
      "membership-department-1",
    );
    await expect(editForm.getByLabel("Assignee")).toContainText(
      "north@example.com",
    );
  });

  test("shows disabled CRM entitlement and hides lead writes", async ({
    page,
  }) => {
    await setupFixture(page, [], undefined, true);
    await page.goto(`/account/workspace?workspace=${workspace.id}`);
    const section = page.getByRole("region", { name: "Leads" });
    await expect(
      section.getByText("Sales and CRM is not enabled for this workspace."),
    ).toBeVisible();
    await expect(section.getByRole("button", { name: "Add lead" })).toHaveCount(
      0,
    );
    await expect(section.getByLabel("Assignee", { exact: true })).toHaveCount(
      0,
    );
  });

  test("clears cached lead and assignee details after a denied reload", async ({
    page,
  }) => {
    const api = await setupFixture(page, [
      {
        id: "lead-1",
        workspace_id: workspace.id,
        branch_id: null,
        department_id: null,
        full_name: "Private Lead Name",
        email: "private-lead@example.com",
        phone: null,
        source: "manual",
        notes: "Private lead notes",
        assignee_membership_id: "membership-branch-1",
        version: 1,
        created_at: "2026-12-27T10:00:00Z",
        updated_at: "2026-12-27T10:00:00Z",
      } as Lead,
    ]);
    await page.goto(`/account/workspace?workspace=${workspace.id}`);
    const section = page.getByRole("region", { name: "Leads" });
    await section.getByRole("button", { name: "Open" }).click();
    await expect(section.getByLabel("Email").last()).toHaveValue(
      "private-lead@example.com",
    );
    await section.getByLabel("Full name").last().fill("Local edited value");
    api.externalUpdate("lead-1");
    await section.getByRole("button", { name: "Save changes" }).click();
    await expect(
      section.getByRole("button", { name: "Reload lead" }),
    ).toBeVisible();

    await page.route("**/v1/leads/lead-1", async (route) => {
      await route.fulfill({ status: 404, json: { code: "not_found" } });
    });
    await page.route("**/v1/leads", async (route) => {
      await route.fulfill({ status: 404, json: { code: "not_found" } });
    });
    await section.getByRole("button", { name: "Reload lead" }).click();

    await expect(section.getByText("Could not load leads.")).toBeVisible();
    await expect(section.getByText("Private Lead Name")).toHaveCount(0);
    await expect(section.locator("form")).toHaveCount(0);
  });

  test("clears cached lead data after an assignee page becomes inaccessible", async ({
    page,
  }) => {
    await setupFixture(page, [
      {
        id: "lead-1",
        workspace_id: workspace.id,
        branch_id: null,
        department_id: null,
        full_name: "Scoped Lead Name",
        email: "scoped-lead@example.com",
        phone: null,
        source: "manual",
        notes: null,
        assignee_membership_id: "membership-branch-1",
        version: 1,
        created_at: "2026-12-27T10:00:00Z",
        updated_at: "2026-12-27T10:00:00Z",
      } as Lead,
    ]);
    await page.goto(`/account/workspace?workspace=${workspace.id}`);
    const section = page.getByRole("region", { name: "Leads" });
    await section.getByRole("button", { name: "Open" }).click();
    await expect(section.getByLabel("Assignee").last()).toContainText(
      "north@example.com",
    );
    const loadMore = section
      .locator(".workspace-leads-filters")
      .getByRole("button", { name: "Load more assignees" });
    await expect(loadMore).toBeVisible();

    let assigneeRequestSeen = false;
    await page.route(/\/v1\/lead_assignees/, async (route) => {
      assigneeRequestSeen = true;
      await route.fulfill({ status: 404, json: { code: "not_found" } });
    });
    const deniedResponse = page.waitForResponse(
      (response) =>
        response.url().includes("/v1/lead_assignees") &&
        new URL(response.url()).searchParams.get("cursor") === "next-page",
    );
    await loadMore.click();
    await expect.poll(() => assigneeRequestSeen).toBe(true);
    expect((await deniedResponse).status()).toBe(404);

    await expect(section.getByText("north@example.com")).toHaveCount(0);
  });
});
