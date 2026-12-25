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

type ServiceState = {
  id: string;
  workspace_id: string;
  name: { ar?: string; en?: string };
  description: { ar?: string; en?: string };
  booking_model: "appointment" | "capacity";
  duration_minutes: number;
  price_amount: string | null;
  currency: string;
  is_active: boolean;
  is_public: boolean;
  version: number;
  created_at: string;
  updated_at: string;
};

async function setupFixture(page: Page, initialServices: ServiceState[]) {
  const services = new Map<string, ServiceState>(
    initialServices.map((svc) => [svc.id, { ...svc }]),
  );
  let nextSeq = initialServices.length + 1;
  let nextPostError: "entitlement_required" | "plan_limit_reached" | null =
    null;
  let nextPatchError: "precondition_required" | null = null;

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

  await page.route("**/v1/services**", async (route) => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    const path = url.pathname;

    if (path === "/v1/services" && method === "GET") {
      await route.fulfill({
        json: {
          results: Array.from(services.values()),
          next: null,
          previous: null,
        },
      });
      return;
    }

    if (path === "/v1/services" && method === "POST") {
      const err = nextPostError;
      nextPostError = null;
      if (err) {
        await route.fulfill({ status: 403, json: { code: err } });
        return;
      }
      const body = route.request().postDataJSON() as {
        name: { ar?: string; en?: string };
        description?: { ar?: string; en?: string };
        booking_model: "appointment" | "capacity";
        duration_minutes: number;
        price_amount: string | null;
        currency: string;
        is_active?: boolean;
        is_public?: boolean;
      };
      const id = `svc-${nextSeq++}`;
      const record: ServiceState = {
        id,
        workspace_id: workspace.id,
        name: body.name,
        description: body.description ?? {},
        booking_model: body.booking_model,
        duration_minutes: body.duration_minutes,
        price_amount: body.price_amount,
        currency: body.currency,
        is_active: body.is_active ?? true,
        is_public: body.is_public ?? true,
        version: 1,
        created_at: "2026-12-23T12:00:00Z",
        updated_at: "2026-12-23T12:00:00Z",
      };
      services.set(id, record);
      await route.fulfill({
        status: 201,
        json: record,
        headers: { ETag: '"v1"' },
      });
      return;
    }

    const id = path.split("/").pop() ?? "";
    const existing = services.get(id);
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
      const err = nextPatchError;
      nextPatchError = null;
      if (err === "precondition_required") {
        await route.fulfill({
          status: 428,
          json: { code: "precondition_required" },
        });
        return;
      }

      const ifMatch = route.request().headers()["if-match"];
      if (ifMatch !== `"v${existing.version}"`) {
        await route.fulfill({
          status: 412,
          json: { code: "precondition_failed" },
        });
        return;
      }

      const body = route.request().postDataJSON() as Partial<ServiceState>;
      const updated: ServiceState = {
        ...existing,
        ...body,
        version: existing.version + 1,
        updated_at: "2026-12-23T12:10:00Z",
      };
      services.set(id, updated);
      await route.fulfill({
        json: updated,
        headers: { ETag: `"v${updated.version}"` },
      });
    }
  });

  return {
    nextPostError: (value: typeof nextPostError) => {
      nextPostError = value;
    },
    nextPatchError: (value: typeof nextPatchError) => {
      nextPatchError = value;
    },
    externalUpdate: (id: string, updates: Partial<ServiceState>) => {
      const existing = services.get(id);
      if (!existing) return;
      services.set(id, {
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

test.describe("workspace catalog services", () => {
  test("creates appointment & capacity services, edits, handles 403 plan_limit_reached / entitlement_required and 412/428 stale ETag in EN at 1280px", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    const api = await setupFixture(page, []);

    await page.goto("/account/workspace");
    const section = page.getByRole("region", { name: "Services" });
    await expect(section).toBeVisible();
    await expect(section.getByText("No services yet.")).toBeVisible();

    // Client-side validation when name is empty
    await section.getByRole("button", { name: "Add service" }).click();
    await expect(
      section.getByText("Please fix the highlighted service fields."),
    ).toBeVisible();

    // Create appointment service
    await section.getByLabel("Service name (English)").fill("Consultation");
    await section.getByLabel("Service name (Arabic)").fill("استشارة");
    await section.getByLabel("Duration (minutes)").fill("45");
    await section.getByLabel("Price (optional)").fill("300.00");
    await section.getByRole("button", { name: "Add service" }).click();

    await expect(section.getByText("Service added.")).toBeVisible();
    await expect(section.getByText("Consultation")).toBeVisible();
    await expect(section.getByText("45 min · 300.00 EGP")).toBeVisible();

    // Create capacity service without price
    await section.getByLabel("Service name (English)").fill("Group Workshop");
    await section.getByLabel("Booking model").selectOption("capacity");
    await section.getByLabel("Duration (minutes)").fill("90");
    await section.getByRole("button", { name: "Add service" }).click();

    await expect(section.getByText("Group Workshop")).toBeVisible();
    await expect(section.getByRole("list").getByText("Capacity")).toBeVisible();
    await expect(section.getByText("90 min · Free / TBD")).toBeVisible();

    // Edit service and handle 412 stale ETag + reload
    await section.getByRole("button", { name: "Edit" }).first().click();
    api.externalUpdate("svc-1", {
      name: { en: "Consultation Updated" },
    });
    await section.getByLabel("Service name (English)").fill("My Local Edit");
    await section.getByRole("button", { name: "Save service" }).click();
    await expect(
      section.getByText(
        "This service was updated elsewhere. Reload the latest version before saving.",
      ),
    ).toBeVisible();

    await section.getByRole("button", { name: "Reload service" }).click();
    await expect(section.getByLabel("Service name (English)")).toHaveValue(
      "Consultation Updated",
    );

    // 428 precondition_required
    api.nextPatchError("precondition_required");
    await section.getByRole("button", { name: "Save service" }).click();
    await expect(
      section.getByText(
        "This service was updated elsewhere. Reload the latest version before saving.",
      ),
    ).toBeVisible();

    // Cancel edit and test 403 plan_limit_reached & entitlement_required
    await section.getByRole("button", { name: "Cancel" }).click();
    api.nextPostError("plan_limit_reached");
    await section.getByLabel("Service name (English)").fill("Extra Service");
    await section.getByRole("button", { name: "Add service" }).click();
    await expect(
      section.getByText(
        "You have reached the maximum number of active services allowed by your plan.",
      ),
    ).toBeVisible();

    api.nextPostError("entitlement_required");
    await section.getByRole("button", { name: "Add service" }).click();
    await expect(
      section.getByText(
        "Your current plan does not include the Service Catalog module.",
      ),
    ).toBeVisible();

    await expectNoHorizontalOverflow(page);
  });

  test("renders Arabic RTL layout at 320px and 1280px with zero horizontal overflow", async ({
    page,
  }) => {
    await page.addInitScript(() => {
      localStorage.setItem("modora.locale", "ar");
    });
    await setupFixture(page, [
      {
        id: "svc-1",
        workspace_id: workspace.id,
        name: { ar: "كشف عام", en: "General Checkup" },
        description: { ar: "فحص شامل", en: "Full checkup" },
        booking_model: "appointment",
        duration_minutes: 30,
        price_amount: "250.00",
        currency: "EGP",
        is_active: true,
        is_public: true,
        version: 1,
        created_at: "2026-12-23T10:00:00Z",
        updated_at: "2026-12-23T10:00:00Z",
      },
    ]);

    for (const width of [320, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto("/account/workspace");
      await expect(page.locator("html")).toHaveAttribute("lang", "ar");
      await expect(page.locator("html")).toHaveAttribute("dir", "rtl");

      const section = page.getByRole("region", { name: "الخدمات" });
      await expect(section).toBeVisible();
      await expect(section.getByText("كشف عام")).toBeVisible();
      await expect(
        section.getByRole("list").getByText("موعد", { exact: true }),
      ).toBeVisible();
      await expectNoHorizontalOverflow(page);
    }
  });
});
