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

type PolicyState = {
  id: string | null;
  workspace_id: string;
  mode: "reuse_existing" | "allow_distinct";
  match_fields: ("email" | "phone")[];
  allow_guest_booking: boolean;
  version: number;
  created_at: string | null;
  updated_at: string | null;
};

type CustomerState = {
  id: string;
  workspace_id: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  preferred_locale: "ar" | "en" | null;
  notes: string;
  is_active: boolean;
  version: number;
  created_at: string;
  updated_at: string;
};

async function setupFixture(page: Page, initialCustomers: CustomerState[]) {
  let policy: PolicyState = {
    id: null,
    workspace_id: workspace.id,
    mode: "reuse_existing",
    match_fields: ["email", "phone"],
    allow_guest_booking: false,
    version: 0,
    created_at: null,
    updated_at: null,
  };
  const customers = new Map<string, CustomerState>(
    initialCustomers.map((c) => [c.id, { ...c }]),
  );
  let nextSeq = initialCustomers.length + 1;
  let nextPolicyConflict = false;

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
  await page.route("**/v1/services**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/providers**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/provider_assignments**", async (route) => {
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

  await page.route("**/v1/customer_identity_policy", async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({
        json: policy,
        headers: { ETag: `"v${policy.version}"` },
      });
      return;
    }

    if (nextPolicyConflict) {
      nextPolicyConflict = false;
      await route.fulfill({ status: 409, json: { code: "conflict" } });
      return;
    }

    const ifMatch = route.request().headers()["if-match"];
    if (policy.version > 0 && ifMatch !== `"v${policy.version}"`) {
      await route.fulfill({
        status: 412,
        json: { code: "precondition_failed" },
      });
      return;
    }

    const body = route.request().postDataJSON() as Partial<PolicyState>;
    policy = {
      ...policy,
      ...body,
      id: policy.id ?? "pol-1",
      version: policy.version + 1,
      created_at: policy.created_at ?? "2026-12-23T12:00:00Z",
      updated_at: "2026-12-23T12:05:00Z",
    };
    await route.fulfill({
      json: policy,
      headers: { ETag: `"v${policy.version}"` },
    });
  });

  await page.route("**/v1/customers**", async (route) => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    const path = url.pathname;

    if (path === "/v1/customers" && method === "GET") {
      const q = (url.searchParams.get("q") ?? "").toLowerCase();
      const results = Array.from(customers.values()).filter((c) => {
        if (!q) return true;
        return (
          c.full_name.toLowerCase().includes(q) ||
          (c.email ?? "").toLowerCase().includes(q) ||
          (c.phone ?? "").toLowerCase().includes(q)
        );
      });
      await route.fulfill({
        json: { results, next: null, previous: null },
      });
      return;
    }

    if (path === "/v1/customers" && method === "POST") {
      const body = route.request().postDataJSON() as {
        full_name: string;
        email?: string | null;
        phone?: string | null;
        preferred_locale?: "ar" | "en" | null;
        notes?: string;
        is_active?: boolean;
      };
      if (policy.mode === "reuse_existing") {
        const dup = Array.from(customers.values()).some(
          (c) =>
            (policy.match_fields.includes("email") &&
              body.email &&
              c.email?.toLowerCase() === body.email.toLowerCase()) ||
            (policy.match_fields.includes("phone") &&
              body.phone &&
              c.phone === body.phone),
        );
        if (dup) {
          await route.fulfill({ status: 409, json: { code: "conflict" } });
          return;
        }
      }
      const id = `cust-${nextSeq++}`;
      const record: CustomerState = {
        id,
        workspace_id: workspace.id,
        full_name: body.full_name,
        email: body.email ?? null,
        phone: body.phone ?? null,
        preferred_locale: body.preferred_locale ?? null,
        notes: body.notes ?? "",
        is_active: body.is_active ?? true,
        version: 1,
        created_at: "2026-12-23T12:00:00Z",
        updated_at: "2026-12-23T12:00:00Z",
      };
      customers.set(id, record);
      await route.fulfill({
        status: 201,
        json: record,
        headers: { ETag: '"v1"' },
      });
      return;
    }

    const id = path.split("/").pop() ?? "";
    const existing = customers.get(id);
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
      const body = route.request().postDataJSON() as Partial<CustomerState>;
      const updated: CustomerState = {
        ...existing,
        ...body,
        version: existing.version + 1,
        updated_at: "2026-12-23T12:10:00Z",
      };
      customers.set(id, updated);
      await route.fulfill({
        json: updated,
        headers: { ETag: `"v${updated.version}"` },
      });
    }
  });

  return {
    nextPolicyConflict: () => {
      nextPolicyConflict = true;
    },
    externalUpdateCustomer: (id: string, updates: Partial<CustomerState>) => {
      const existing = customers.get(id);
      if (!existing) return;
      customers.set(id, {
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

test.describe("workspace scoped customers & identity policy", () => {
  test("edits policy, handles 409 policy conflict, creates/searches/edits customers, handles 409 duplicate & 412 reload in EN at 1280px", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    const api = await setupFixture(page, []);

    await page.goto("/account/workspace");
    const section = page.getByRole("region", {
      name: "Customers & identity policy",
    });
    await expect(section).toBeVisible();

    // Update policy
    await section.getByLabel("Allow guest booking without an account").check();
    await section.getByRole("button", { name: "Save policy" }).click();
    await expect(
      section.getByText("Customer identity policy saved."),
    ).toBeVisible();

    // Policy 409 conflict when switching to reuse_existing with duplicates
    api.nextPolicyConflict();
    await section.getByRole("button", { name: "Save policy" }).click();
    await expect(
      section.getByText(
        "Cannot switch to reuse existing while duplicate customer contacts exist.",
      ),
    ).toBeVisible();

    // Create customer
    await section.getByLabel("Full name").fill("Mona Hassan");
    await section.getByLabel("Email (optional)").fill("mona@example.com");
    await section
      .getByLabel("Phone (optional, E.164 e.g. +201012345678)")
      .fill("+201012345678");
    await section.getByRole("button", { name: "Add customer" }).click();

    await expect(section.getByText("Customer added.")).toBeVisible();
    await expect(section.getByText("Mona Hassan")).toBeVisible();

    // Duplicate 409 conflict under reuse_existing
    await section.getByLabel("Full name").fill("Mona Duplicate");
    await section.getByLabel("Email (optional)").fill("mona@example.com");
    await section.getByRole("button", { name: "Add customer" }).click();
    await expect(
      section.getByText(
        "A customer with this email or phone already exists under the current identity policy.",
      ),
    ).toBeVisible();

    // Search customers
    await section.getByLabel("Search customers").fill("mona");
    await expect(section.getByText("Mona Hassan")).toBeVisible();

    // Edit customer and handle 412 stale ETag + reload
    await section.getByRole("button", { name: "Edit" }).first().click();
    api.externalUpdateCustomer("cust-1", { full_name: "Mona Hassan Updated" });
    await section.getByLabel("Full name").fill("Local Edit");
    await section.getByRole("button", { name: "Save customer" }).click();
    await expect(
      section.getByText(
        "This customer was updated elsewhere. Reload the latest version before saving.",
      ),
    ).toBeVisible();

    await section.getByRole("button", { name: "Reload customer" }).click();
    await expect(section.getByLabel("Full name")).toHaveValue(
      "Mona Hassan Updated",
    );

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
        id: "cust-1",
        workspace_id: workspace.id,
        full_name: "أحمد علي",
        email: "ahmed@example.com",
        phone: "+201012345678",
        preferred_locale: "ar",
        notes: "",
        is_active: true,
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

      const section = page.getByRole("region", {
        name: "العملاء وسياسة الهوية",
      });
      await expect(section).toBeVisible();
      await expect(section.getByText("أحمد علي")).toBeVisible();
      await expectNoHorizontalOverflow(page);
    }
  });
});
