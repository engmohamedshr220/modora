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
  account: { email: "person@example.com" },
  idle_expires_at: "2099-01-01T00:15:00Z",
  absolute_expires_at: "2099-01-01T08:00:00Z",
  server_time: "2099-01-01T00:00:00Z",
};

const sampleService = {
  id: "svc-1",
  workspace_id: workspace.id,
  name: { ar: "استشارة", en: "Consultation" },
  description: {},
  booking_model: "appointment",
  duration_minutes: 30,
  price_amount: "300.00",
  currency: "EGP",
  is_active: true,
  is_public: true,
  version: 1,
  created_at: "2026-12-23T10:00:00Z",
  updated_at: "2026-12-23T10:00:00Z",
};

const sampleLocation = {
  id: "loc-1",
  workspace_id: workspace.id,
  name: { ar: "فرع المعادي", en: "Maadi Branch" },
  kind: "physical",
  time_zone: "Africa/Cairo",
  address: null,
  meeting_instructions: null,
  is_active: true,
  is_public: true,
  version: 1,
  created_at: "2026-12-23T10:00:00Z",
  updated_at: "2026-12-23T10:00:00Z",
};

type ProviderState = {
  id: string;
  workspace_id: string;
  membership_id: string | null;
  display_name: { ar?: string; en?: string };
  is_active: boolean;
  version: number;
  created_at: string;
  updated_at: string;
};

type AssignmentState = {
  id: string;
  workspace_id: string;
  provider_id: string;
  service_id: string;
  location_id: string;
  created_at: string;
};

async function setupFixture(
  page: Page,
  initialProviders: ProviderState[],
  initialAssignments: AssignmentState[],
) {
  const providers = new Map<string, ProviderState>(
    initialProviders.map((p) => [p.id, { ...p }]),
  );
  const assignments = new Map<string, AssignmentState>(
    initialAssignments.map((a) => [a.id, { ...a }]),
  );
  let nextProvSeq = initialProviders.length + 1;
  let nextAssignSeq = initialAssignments.length + 1;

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
      headers: { ETag: `"workspace-v1:${workspace.id}:2026-12-23T10:00:00Z"` },
    });
  });

  await page.route("**/v1/profile", async (route) => {
    await route.fulfill({ status: 404, json: { code: "not_found" } });
  });
  await page.route("**/v1/services**", async (route) => {
    await route.fulfill({
      json: { results: [sampleService], next: null, previous: null },
    });
  });
  await page.route("**/v1/locations**", async (route) => {
    await route.fulfill({
      json: { results: [sampleLocation], next: null, previous: null },
    });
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

  await page.route("**/v1/providers**", async (route) => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    const path = url.pathname;

    if (path === "/v1/providers" && method === "GET") {
      await route.fulfill({
        json: {
          results: Array.from(providers.values()),
          next: null,
          previous: null,
        },
      });
      return;
    }

    if (path === "/v1/providers" && method === "POST") {
      const body = route.request().postDataJSON() as {
        display_name: { ar?: string; en?: string };
        link_current_member?: boolean;
        is_active?: boolean;
      };
      const id = `prov-${nextProvSeq++}`;
      const record: ProviderState = {
        id,
        workspace_id: workspace.id,
        membership_id: body.link_current_member ? "mem-self-1" : null,
        display_name: body.display_name,
        is_active: body.is_active ?? true,
        version: 1,
        created_at: "2026-12-23T12:00:00Z",
        updated_at: "2026-12-23T12:00:00Z",
      };
      providers.set(id, record);
      await route.fulfill({
        status: 201,
        json: record,
        headers: { ETag: '"v1"' },
      });
      return;
    }

    const id = path.split("/").pop() ?? "";
    const existing = providers.get(id);
    if (!existing) {
      await route.fulfill({ status: 404, json: { code: "not_found" } });
      return;
    }

    if (method === "GET") {
      await route.fulfill({
        json: existing,
        headers: { ETag: `"v${existing.version}"` },
      });
      return;
    }

    if (method === "PATCH") {
      const ifMatch = route.request().headers()["if-match"];
      if (ifMatch !== `"v${existing.version}"`) {
        await route.fulfill({
          status: 412,
          json: { code: "precondition_failed" },
        });
        return;
      }
      const body = route.request().postDataJSON() as Partial<ProviderState>;
      const updated: ProviderState = {
        ...existing,
        ...body,
        version: existing.version + 1,
        updated_at: "2026-12-23T12:10:00Z",
      };
      providers.set(id, updated);
      await route.fulfill({
        json: updated,
        headers: { ETag: `"v${updated.version}"` },
      });
    }
  });

  await page.route("**/v1/provider_assignments**", async (route) => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    const path = url.pathname;

    if (path === "/v1/provider_assignments" && method === "GET") {
      await route.fulfill({
        json: {
          results: Array.from(assignments.values()),
          next: null,
          previous: null,
        },
      });
      return;
    }

    if (path === "/v1/provider_assignments" && method === "POST") {
      const body = route.request().postDataJSON() as {
        provider_id: string;
        service_id: string;
        location_id: string;
      };
      const duplicate = Array.from(assignments.values()).some(
        (a) =>
          a.provider_id === body.provider_id &&
          a.service_id === body.service_id &&
          a.location_id === body.location_id,
      );
      if (duplicate) {
        await route.fulfill({ status: 409, json: { code: "conflict" } });
        return;
      }
      const id = `assign-${nextAssignSeq++}`;
      const record: AssignmentState = {
        id,
        workspace_id: workspace.id,
        provider_id: body.provider_id,
        service_id: body.service_id,
        location_id: body.location_id,
        created_at: "2026-12-23T12:00:00Z",
      };
      assignments.set(id, record);
      await route.fulfill({ status: 201, json: record });
      return;
    }

    if (method === "DELETE") {
      const id = path.split("/").pop() ?? "";
      if (!assignments.has(id)) {
        await route.fulfill({ status: 404, json: { code: "not_found" } });
        return;
      }
      assignments.delete(id);
      await route.fulfill({ status: 204, body: "" });
    }
  });

  return {
    externalUpdateProvider: (id: string, updates: Partial<ProviderState>) => {
      const existing = providers.get(id);
      if (!existing) return;
      providers.set(id, {
        ...existing,
        ...updates,
        version: existing.version + 1,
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

test.describe("workspace providers & assignments", () => {
  test("adds self as provider, assigns to service & location, handles 409 duplicate, unassigns, and edits provider with 412 reload in EN at 1280px", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    const api = await setupFixture(page, [], []);

    await page.goto("/account/workspace");
    const section = page.getByRole("region", {
      name: "Providers & assignments",
    });
    await expect(section).toBeVisible();
    await expect(section.getByText("No providers yet.")).toBeVisible();

    // Add self as provider
    await section.getByLabel("Provider name (English)").fill("Dr. Ahmed");
    await section.getByLabel("Provider name (Arabic)").fill("د. أحمد");
    await section.getByLabel("Add myself as provider").check();
    await section.getByRole("button", { name: "Add provider" }).click();

    await expect(section.getByText("Provider added.")).toBeVisible();
    await expect(
      section
        .getByRole("list", { name: "Providers & assignments" })
        .getByText("Dr. Ahmed"),
    ).toBeVisible();
    await expect(section.getByText("Linked to my account")).toBeVisible();

    // Assign provider to service & location
    await section
      .getByLabel("Provider", { exact: true })
      .selectOption("prov-1");
    await section.getByLabel("Service", { exact: true }).selectOption("svc-1");
    await section.getByLabel("Location", { exact: true }).selectOption("loc-1");
    await section.getByRole("button", { name: "Assign", exact: true }).click();

    await expect(section.getByText("Provider assigned.")).toBeVisible();
    await expect(
      section
        .getByRole("list", { name: "Provider assignments" })
        .getByText("Dr. Ahmed — Consultation @ Maadi Branch"),
    ).toBeVisible();

    // Duplicate assignment 409 conflict
    await section.getByRole("button", { name: "Assign", exact: true }).click();
    await expect(
      section.getByText(
        "This provider is already assigned to that service and location.",
      ),
    ).toBeVisible();

    // Unassign with confirmation
    await section.getByRole("button", { name: "Unassign" }).click();
    await section.getByRole("button", { name: "Confirm unassign" }).click();
    await expect(section.getByText("Provider unassigned.")).toBeVisible();
    await expect(
      section.getByText("No provider assignments yet."),
    ).toBeVisible();

    // Edit provider and handle 412 stale ETag + reload
    await section.getByRole("button", { name: "Edit" }).first().click();
    api.externalUpdateProvider("prov-1", {
      display_name: { en: "Dr. Ahmed Updated" },
    });
    await section.getByLabel("Provider name (English)").fill("Local Edit");
    await section.getByRole("button", { name: "Save provider" }).click();
    await expect(
      section.getByText(
        "This provider was updated elsewhere. Reload the latest version before saving.",
      ),
    ).toBeVisible();

    await section.getByRole("button", { name: "Reload provider" }).click();
    await expect(section.getByLabel("Provider name (English)")).toHaveValue(
      "Dr. Ahmed Updated",
    );

    await expectNoHorizontalOverflow(page);
  });

  test("renders Arabic RTL layout at 320px and 1280px with zero horizontal overflow", async ({
    page,
  }) => {
    await page.addInitScript(() => {
      localStorage.setItem("modora.locale", "ar");
    });
    await setupFixture(
      page,
      [
        {
          id: "prov-1",
          workspace_id: workspace.id,
          membership_id: "mem-self-1",
          display_name: { ar: "د. سارة", en: "Dr. Sara" },
          is_active: true,
          version: 1,
          created_at: "2026-12-23T10:00:00Z",
          updated_at: "2026-12-23T10:00:00Z",
        },
      ],
      [
        {
          id: "assign-1",
          workspace_id: workspace.id,
          provider_id: "prov-1",
          service_id: "svc-1",
          location_id: "loc-1",
          created_at: "2026-12-23T10:05:00Z",
        },
      ],
    );

    for (const width of [320, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto("/account/workspace");
      await expect(page.locator("html")).toHaveAttribute("lang", "ar");
      await expect(page.locator("html")).toHaveAttribute("dir", "rtl");

      const section = page.getByRole("region", {
        name: "مقدّمو الخدمة والتعيينات",
      });
      await expect(section).toBeVisible();
      await expect(section.getByText("مرتبط بحسابي")).toBeVisible();
      await expect(
        section
          .getByRole("list", { name: "تعيينات مقدّمي الخدمة" })
          .getByText("د. سارة — استشارة @ فرع المعادي"),
      ).toBeVisible();
      await expectNoHorizontalOverflow(page);
    }
  });
});
