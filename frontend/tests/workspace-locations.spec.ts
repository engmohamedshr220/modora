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

type LocationState = {
  id: string;
  workspace_id: string;
  name: { ar?: string; en?: string };
  kind: "physical" | "virtual";
  time_zone: string;
  address: { ar?: string; en?: string } | null;
  meeting_instructions: { ar?: string; en?: string } | null;
  is_active: boolean;
  is_public: boolean;
  version: number;
  created_at: string;
  updated_at: string;
};

async function setupFixture(page: Page, initialLocations: LocationState[]) {
  const locations = new Map<string, LocationState>(
    initialLocations.map((loc) => [loc.id, { ...loc }]),
  );
  let nextSeq = initialLocations.length + 1;
  let nextPatchError: "validation" | "precondition_required" | null = null;
  const requests: {
    method: string;
    path: string;
    body: unknown;
    ifMatch?: string;
    scope?: string;
  }[] = [];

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
  await page.route("**/v1/api_credentials**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/webhook_endpoints**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/webhook_deliveries**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });

  await page.route("**/v1/locations**", async (route) => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    const path = url.pathname;
    const scope = route.request().headers()["modora-workspace"];

    if (path === "/v1/locations" && method === "GET") {
      await route.fulfill({
        json: {
          results: Array.from(locations.values()),
          next: null,
          previous: null,
        },
      });
      return;
    }

    if (path === "/v1/locations" && method === "POST") {
      const body = route.request().postDataJSON() as {
        name: { ar?: string; en?: string };
        kind: "physical" | "virtual";
        time_zone: string;
        address?: { ar?: string; en?: string } | null;
        meeting_instructions?: { ar?: string; en?: string } | null;
        is_active?: boolean;
        is_public?: boolean;
      };
      requests.push({ method, path, body, scope });
      const id = `loc-${nextSeq++}`;
      const record: LocationState = {
        id,
        workspace_id: workspace.id,
        name: body.name,
        kind: body.kind,
        time_zone: body.time_zone,
        address: body.address ?? null,
        meeting_instructions: body.meeting_instructions ?? null,
        is_active: body.is_active ?? true,
        is_public: body.is_public ?? true,
        version: 1,
        created_at: "2026-12-23T12:00:00Z",
        updated_at: "2026-12-23T12:00:00Z",
      };
      locations.set(id, record);
      await route.fulfill({
        status: 201,
        json: record,
        headers: { ETag: '"v1"' },
      });
      return;
    }

    const id = path.split("/").pop() ?? "";
    const existing = locations.get(id);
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
      const body = route.request().postDataJSON() as Partial<LocationState>;
      const ifMatch = route.request().headers()["if-match"];
      requests.push({ method, path, body, ifMatch, scope });

      const err = nextPatchError;
      nextPatchError = null;
      if (err === "validation") {
        await route.fulfill({
          status: 400,
          json: {
            code: "validation_error",
            errors: [{ field: "name", message: "Invalid location name." }],
          },
        });
        return;
      }
      if (err === "precondition_required") {
        await route.fulfill({
          status: 428,
          json: { code: "precondition_required" },
        });
        return;
      }

      if (ifMatch !== `"v${existing.version}"`) {
        await route.fulfill({
          status: 412,
          json: { code: "precondition_failed" },
        });
        return;
      }

      const updated: LocationState = {
        ...existing,
        ...body,
        version: existing.version + 1,
        updated_at: "2026-12-23T12:10:00Z",
      };
      locations.set(id, updated);
      await route.fulfill({
        json: updated,
        headers: { ETag: `"v${updated.version}"` },
      });
    }
  });

  return {
    requests,
    nextPatchError: (value: typeof nextPatchError) => {
      nextPatchError = value;
    },
    externalUpdate: (id: string, updates: Partial<LocationState>) => {
      const existing = locations.get(id);
      if (!existing) return;
      locations.set(id, {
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

test.describe("workspace service locations", () => {
  test("creates physical & virtual locations, edits & clears optional fields, and handles 412/428 stale ETag in EN at 1280px", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    const api = await setupFixture(page, []);

    await page.goto("/account/workspace");
    const section = page.getByRole("region", { name: "Service locations" });
    await expect(section).toBeVisible();
    await expect(section.getByText("No service locations yet.")).toBeVisible();

    // Client-side validation when name is empty
    await section.getByRole("button", { name: "Add location" }).click();
    await expect(
      section.getByText("Please fix the highlighted location fields."),
    ).toBeVisible();

    // Create physical location
    await section.getByLabel("Location name (English)").fill("Maadi Branch");
    await section.getByLabel("Location name (Arabic)").fill("فرع المعادي");
    await section.getByLabel("Address (English)").fill("12 Road 9, Maadi");
    await section.getByRole("button", { name: "Add location" }).click();

    await expect(section.getByText("Service location added.")).toBeVisible();
    await expect(section.getByText("Maadi Branch")).toBeVisible();

    // Create virtual location
    await section.getByLabel("Location name (English)").fill("Online Clinic");
    await section.getByLabel("Location type").selectOption("virtual");
    await section
      .getByLabel("Meeting instructions (English)")
      .fill("Join video link 5 minutes early.");
    await section.getByRole("button", { name: "Add location" }).click();

    await expect(section.getByText("Online Clinic")).toBeVisible();
    await expect(section.getByRole("list").getByText("Virtual")).toBeVisible();

    // Edit physical location and clear optional address
    await section.getByRole("button", { name: "Edit" }).first().click();
    await expect(section.getByLabel("Location name (English)")).toHaveValue(
      "Maadi Branch",
    );
    await section.getByLabel("Address (English)").fill("");
    await section.getByRole("button", { name: "Save location" }).click();
    await expect(section.getByText("Service location saved.")).toBeVisible();

    const patchReq = api.requests.find((r) => r.method === "PATCH");
    expect(patchReq?.ifMatch).toBe('"v1"');
    expect((patchReq?.body as { address?: unknown }).address).toBeNull();

    // Stale ETag 412 conflict & reload recovery
    await section.getByRole("button", { name: "Edit" }).first().click();
    api.externalUpdate("loc-1", { name: { en: "Maadi Updated" } });
    await section.getByLabel("Location name (English)").fill("My Local Name");
    await section.getByRole("button", { name: "Save location" }).click();
    await expect(
      section.getByText(
        "This location was updated elsewhere. Reload the latest version before saving.",
      ),
    ).toBeVisible();

    await section.getByRole("button", { name: "Reload location" }).click();
    await expect(section.getByLabel("Location name (English)")).toHaveValue(
      "Maadi Updated",
    );

    // 428 precondition_required also shows stale conflict
    api.nextPatchError("precondition_required");
    await section.getByRole("button", { name: "Save location" }).click();
    await expect(
      section.getByText(
        "This location was updated elsewhere. Reload the latest version before saving.",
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
        id: "loc-1",
        workspace_id: workspace.id,
        name: { ar: "الفرع الرئيسي", en: "Main Branch" },
        kind: "physical",
        time_zone: "Africa/Cairo",
        address: { ar: "القاهرة", en: "Cairo" },
        meeting_instructions: null,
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

      const section = page.getByRole("region", { name: "مواقع تقديم الخدمة" });
      await expect(section).toBeVisible();
      await expect(section.getByText("الفرع الرئيسي")).toBeVisible();
      await expect(
        section.getByRole("list").getByText("حضوري", { exact: true }),
      ).toBeVisible();
      await expectNoHorizontalOverflow(page);
    }
  });
});
